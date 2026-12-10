from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from nex_eos.app import create_eos_app
from nex_eos.employee_directory import (
    EmployeeProfileDisplayNameUpdate,
    EmployeeProfileInput,
    EosEmployeeDirectoryError,
    SqlAlchemyEosEmployeeDirectoryRepository,
    employee_projection,
)
from nex_eos.organization import (
    EOS_METADATA,
    OrgUnitInput,
    SqlAlchemyEosOrganizationRepository,
)
from nex_runtime import issue_mock_service_token
from run_migrations import load_migrations
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
ORG_ID = "91000000-0000-4000-8000-000000000002"


@pytest.fixture
def repositories():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    organization = SqlAlchemyEosOrganizationRepository(factory)
    organization.create_org_unit(
        OrgUnitInput(
            tenant_id="VO00",
            org_unit_id=ORG_ID,
            org_unit_code="RND",
            name="Research",
            org_unit_type="TEAM",
            effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    yield organization, SqlAlchemyEosEmployeeDirectoryRepository(factory)
    engine.dispose()


def _profile(**overrides) -> EmployeeProfileInput:
    values = {
        "tenant_id": "VO00",
        "subject_id": "subject-1",
        "employee_id": "41063541",
        "display_name": "Synthetic User",
        "org_unit_id": ORG_ID,
        "position_name": "Team Member",
        "work_responsibility": "Research",
        "email": "synthetic.user@example.invalid",
        "phone": "010-0000-0001",
    }
    values.update(overrides)
    return EmployeeProfileInput(**values)


def test_employee_profile_migration_is_tenant_scoped_and_bounded() -> None:
    migration = next(
        value
        for value in load_migrations("nex-eos")
        if value.version == "2561_eos_employee_profile"
    )
    compact = " ".join(migration.sql.lower().split())

    assert "create table if not exists eos_employee_profile" in compact
    assert "primary key (tenant_id, subject_id)" in compact
    assert "unique (tenant_id, employee_id)" in compact
    assert "references eos_org_unit (tenant_id, org_unit_id)" in compact
    assert "on delete restrict" in compact
    assert "password" not in compact
    assert (
        max(
            len(line.split()[-1].rstrip(";"))
            for line in migration.sql.splitlines()
            if "constraint " in line.lower() or "index if not exists " in line.lower()
        )
        < 63
    )


def test_employee_profile_replay_privacy_and_tenant_isolation(repositories) -> None:
    _, repository = repositories
    created = repository.create_or_replay(_profile())
    replay = repository.create_or_replay(_profile())

    assert created["replay"] is False
    assert replay["replay"] is True
    assert len(repository.list_profiles(tenant_id="VO00")) == 1
    assert repository.list_profiles(tenant_id="OTHER") == []
    redacted = employee_projection(created)
    assert redacted["contact_redacted"] is True
    assert redacted["contact"]["email"] == "s***@example.invalid"
    assert redacted["contact"]["phone"] == "***-****-0001"
    assert "synthetic.user@example.invalid" not in json.dumps(redacted)


def test_employee_profile_conflicts_and_invalid_contact_fail_closed(
    repositories,
) -> None:
    _, repository = repositories
    repository.create_or_replay(_profile())

    with pytest.raises(EosEmployeeDirectoryError) as drift:
        repository.create_or_replay(_profile(position_name="Team Lead"))
    assert drift.value.error_code == "EOS_EMPLOYEE_PROFILE_CONFLICT"

    with pytest.raises(EosEmployeeDirectoryError) as invalid:
        repository.create_or_replay(
            _profile(subject_id="subject-2", employee_id="41063542", email="bad")
        )
    assert invalid.value.error_code == "EOS_EMPLOYEE_PROFILE_INVALID"


def test_employee_profile_display_name_update_is_versioned_and_replay_safe(
    repositories,
) -> None:
    _, repository = repositories
    repository.create_or_replay(_profile())
    command = EmployeeProfileDisplayNameUpdate(
        tenant_id="VO00",
        subject_id="subject-1",
        expected_version=1,
        display_name="\uc7a5\uc218\ube48",
    )

    updated = repository.update_display_name(command)
    replay = repository.update_display_name(command)

    assert updated["display_name"] == "\uc7a5\uc218\ube48"
    assert updated["version"] == 2
    assert updated["replay"] is False
    assert replay["version"] == 2
    assert replay["replay"] is True
    with pytest.raises(EosEmployeeDirectoryError) as stale:
        repository.update_display_name(
            EmployeeProfileDisplayNameUpdate(
                tenant_id="VO00",
                subject_id="subject-1",
                expected_version=1,
                display_name="Different Name",
            )
        )
    assert stale.value.error_code == "EOS_EMPLOYEE_PROFILE_CONFLICT"


def _context(*scopes: str, tenant_id: str = "VO00") -> str:
    value = {
        "tenant_id": tenant_id,
        "subject_id": "tenant-admin",
        "roles": ["tenant_admin"],
        "scopes": list(scopes),
        "auth_method": "federated_oidc",
        "session_id_digest": "a" * 64,
    }
    return (
        base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode())
        .decode()
        .rstrip("=")
    )


def _headers(*scopes: str, service_id: str = "nex-ae-api") -> dict[str, str]:
    token = issue_mock_service_token(service_id=service_id, audience="nex-eos")
    return {
        "Authorization": f"Bearer {token.access_token}",
        "X-NEX-Federated-Operator-Context": _context(*scopes),
    }


def _client(repository: SqlAlchemyEosEmployeeDirectoryRepository) -> TestClient:
    app = create_eos_app(
        environ={
            "NEX_EOS_SERVICE_ID": "nex-eos",
            "NEX_PROFILE": "test",
            "NEX_VERSION": "2.1.0-w80-ca00q1",
            "NEX_BUILD_SHA": "w80ca00q1",
            "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "TEST_MOCK",
        }
    )
    app.state.eos_employee_directory = repository
    return TestClient(app)


def test_protected_employee_directory_api_masks_contact_by_default(
    repositories,
) -> None:
    _, repository = repositories
    client = _client(repository)
    path = "/internal/v1/admin/tenants/VO00/employee-directory"
    payload = {
        "subject_id": "subject-1",
        "employee_id": "41063541",
        "display_name": "Synthetic User",
        "org_unit_id": ORG_ID,
        "position_name": "Team Member",
        "work_responsibility": "Research",
        "contact": {
            "email": "synthetic.user@example.invalid",
            "phone": "010-0000-0001",
        },
    }

    assert client.post(path, json=payload).status_code == 401
    assert (
        client.post(
            path,
            headers=_headers("tenant:organization:admin", service_id="nex-wc"),
            json=payload,
        ).status_code
        == 403
    )
    created = client.post(
        path, headers=_headers("tenant:organization:admin"), json=payload
    )
    assert created.status_code == 201
    assert created.json()["result"]["contact_redacted"] is True
    assert "synthetic.user@example.invalid" not in created.text

    listed = client.get(path, headers=_headers("tenant:organization:read"))
    revealed = client.get(
        path + "?include_contact=true",
        headers=_headers("tenant:organization:read"),
    )
    assert listed.status_code == 200
    assert listed.json()["contact_redacted"] is True
    assert revealed.json()["items"][0]["contact"]["email"].endswith("@example.invalid")

    profile_path = path + "/subject-1"
    fetched = client.get(
        profile_path, headers=_headers("tenant:organization:read")
    )
    updated = client.patch(
        profile_path,
        headers=_headers("tenant:organization:admin"),
        json={"expected_version": 1, "display_name": "\uc7a5\uc218\ube48"},
    )
    replay = client.patch(
        profile_path,
        headers=_headers("tenant:organization:admin"),
        json={"expected_version": 1, "display_name": "\uc7a5\uc218\ube48"},
    )

    assert fetched.status_code == 200
    assert fetched.json()["result"]["contact_redacted"] is True
    assert updated.status_code == 200
    assert updated.json()["result"]["display_name"] == "\uc7a5\uc218\ube48"
    assert replay.json()["result"]["replay"] is True


def test_employee_directory_api_rejects_cross_tenant_context(repositories) -> None:
    _, repository = repositories
    client = _client(repository)
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-eos")
    response = client.get(
        "/internal/v1/admin/tenants/VO00/employee-directory",
        headers={
            "Authorization": f"Bearer {token.access_token}",
            "X-NEX-Federated-Operator-Context": _context(
                "tenant:organization:read", tenant_id="OTHER"
            ),
        },
    )
    assert response.status_code == 403
