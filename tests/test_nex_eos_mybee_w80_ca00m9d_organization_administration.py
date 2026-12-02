from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from nex_eos import (
    EOS_METADATA,
    EosOrganizationError,
    OrganizationMembershipInput,
    OrgUnitInput,
    PositionAssignmentInput,
    PositionInput,
    SqlAlchemyEosOrganizationRepository,
)
from nex_eos.app import create_eos_app
from nex_runtime import issue_mock_service_token
from run_migrations import load_migrations
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
COMPANY_ID = "91000000-0000-4000-8000-000000000001"
TEAM_ID = "91000000-0000-4000-8000-000000000002"
POSITION_ID = "92000000-0000-4000-8000-000000000001"
MEMBERSHIP_ID = "93000000-0000-4000-8000-000000000001"
ASSIGNMENT_ID = "94000000-0000-4000-8000-000000000001"


@pytest.fixture
def repository() -> SqlAlchemyEosOrganizationRepository:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    return SqlAlchemyEosOrganizationRepository(
        sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    )


def _unit(unit_id=COMPANY_ID, code="VO00", kind="COMPANY", parent=None):
    return OrgUnitInput(
        tenant_id="VO00",
        org_unit_id=unit_id,
        org_unit_code=code,
        name=code,
        org_unit_type=kind,
        parent_org_unit_id=parent,
        effective_from=NOW,
    )


def _membership(**overrides):
    values = {
        "tenant_id": "VO00",
        "org_membership_id": MEMBERSHIP_ID,
        "org_unit_id": TEAM_ID,
        "principal_ref": {"type": "oa.user", "id": "employee-1"},
        "effective_from": NOW,
    }
    values.update(overrides)
    return OrganizationMembershipInput(**values)


def _seed(repository: SqlAlchemyEosOrganizationRepository) -> None:
    repository.create_org_unit(_unit())
    repository.create_org_unit(_unit(TEAM_ID, "FIN", "TEAM", COMPANY_ID))


def test_migration_adds_bounded_membership_without_overloading_positions() -> None:
    migration = next(
        item
        for item in load_migrations("nex-eos")
        if item.version == "2559_eos_org_membership"
    )
    compact = " ".join(migration.sql.lower().split())

    assert "create table if not exists eos_org_membership" in compact
    assert "membership_kind in ('primary', 'secondary')" in compact
    assert "ux_eos_org_membership_primary" in compact
    assert "on delete restrict" in compact
    assert "password" not in compact
    assert max(
        len(token.rstrip(";"))
        for line in migration.sql.splitlines()
        if "constraint " in line.lower() or "index if not exists " in line.lower()
        for token in [line.split()[-1]]
    ) < 63


def test_snapshot_separates_membership_and_leadership(
    repository: SqlAlchemyEosOrganizationRepository,
) -> None:
    _seed(repository)
    membership = repository.assign_membership(_membership())
    repository.create_position(
        PositionInput("VO00", POSITION_ID, "TEAM_LEAD", TEAM_ID)
    )
    assignment = repository.assign_position(
        PositionAssignmentInput(
            "VO00",
            ASSIGNMENT_ID,
            POSITION_ID,
            {"type": "oa.user", "id": "employee-2"},
            NOW,
        )
    )

    snapshot = repository.organization_snapshot(tenant_id="VO00")

    assert membership["principal_id"] == "employee-1"
    assert assignment["principal_id"] == "employee-2"
    assert len(snapshot["org_units"]) == 2
    assert snapshot["memberships"][0]["membership_kind"] == "PRIMARY"
    assert snapshot["position_assignments"][0]["position_assignment_id"] == ASSIGNMENT_ID
    assert snapshot["memberships"][0]["effective_from"].endswith("Z")
    assert repository.organization_snapshot(tenant_id="OTHER")["org_units"] == []


def test_primary_membership_conflict_and_lifecycle_are_fail_closed(
    repository: SqlAlchemyEosOrganizationRepository,
) -> None:
    _seed(repository)
    repository.assign_membership(_membership())

    with pytest.raises(EosOrganizationError) as conflict:
        repository.assign_membership(
            _membership(
                org_membership_id="93000000-0000-4000-8000-000000000002",
                org_unit_id=COMPANY_ID,
            )
        )
    assert conflict.value.error_code == "EOS_ORGANIZATION_CONFLICT"

    closed = repository.transition_membership(
        tenant_id="VO00",
        org_membership_id=MEMBERSHIP_ID,
        expected_version=1,
        status="INACTIVE",
    )
    assert closed["version"] == 2
    assert closed["status"] == "INACTIVE"
    repository.assign_membership(
        _membership(
            org_membership_id="93000000-0000-4000-8000-000000000002",
            org_unit_id=COMPANY_ID,
        )
    )
    with pytest.raises(EosOrganizationError) as stale:
        repository.transition_membership(
            tenant_id="VO00",
            org_membership_id=MEMBERSHIP_ID,
            expected_version=1,
            status="ACTIVE",
        )
    assert stale.value.error_code == "EOS_ORGANIZATION_VERSION_CONFLICT"


def test_unit_revision_rejects_cycles_and_nonempty_deactivation(
    repository: SqlAlchemyEosOrganizationRepository,
) -> None:
    _seed(repository)
    repository.assign_membership(_membership())

    with pytest.raises(EosOrganizationError) as cycle:
        repository.revise_org_unit(
            tenant_id="VO00",
            org_unit_id=COMPANY_ID,
            expected_version=1,
            parent_org_unit_id=TEAM_ID,
        )
    assert "cycle" in cycle.value.detail

    with pytest.raises(EosOrganizationError) as not_empty:
        repository.revise_org_unit(
            tenant_id="VO00",
            org_unit_id=TEAM_ID,
            expected_version=1,
            status="INACTIVE",
        )
    assert not_empty.value.error_code == "EOS_ORG_UNIT_NOT_EMPTY"

    renamed = repository.revise_org_unit(
        tenant_id="VO00",
        org_unit_id=TEAM_ID,
        expected_version=1,
        name="Finance Team",
    )
    assert renamed["name"] == "Finance Team"
    assert renamed["version"] == 2


def _context(*scopes: str, tenant_id: str = "VO00") -> str:
    payload = {
        "tenant_id": tenant_id,
        "subject_id": "tenant-admin",
        "roles": ["tenant_admin"],
        "scopes": list(scopes),
        "auth_method": "federated_oidc",
        "session_id_digest": "a" * 64,
    }
    return base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).decode().rstrip("=")


def _headers(*scopes: str, service_id: str = "nex-ae-api") -> dict[str, str]:
    token = issue_mock_service_token(service_id=service_id, audience="nex-eos")
    return {
        "Authorization": f"Bearer {token.access_token}",
        "X-NEX-Federated-Operator-Context": _context(*scopes),
    }


def _client(
    repository: SqlAlchemyEosOrganizationRepository | None,
) -> TestClient:
    app = create_eos_app(
        environ={
            "NEX_EOS_SERVICE_ID": "nex-eos",
            "NEX_PROFILE": "test",
            "NEX_VERSION": "2.1.0-w80-ca00m9d",
            "NEX_BUILD_SHA": "w80ca00m9d",
            "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "TEST_MOCK",
        }
    )
    if repository is not None:
        app.state.eos_organization = repository
    return TestClient(app)


def test_protected_admin_api_enforces_ae_caller_scope_and_tenant(
    repository: SqlAlchemyEosOrganizationRepository,
) -> None:
    client = _client(repository)
    path = "/internal/v1/admin/tenants/VO00/organization"

    assert client.get(path).status_code == 401
    assert client.get(
        path, headers=_headers("tenant:organization:read", service_id="nex-wc")
    ).status_code == 403
    assert client.get(
        path, headers=_headers("tenant:organization:admin")
    ).status_code == 403
    assert client.get(
        path,
        headers={
            **_headers("tenant:organization:read"),
            "X-NEX-Federated-Operator-Context": _context(
                "tenant:organization:read", tenant_id="OTHER"
            ),
        },
    ).status_code == 403

    created = client.post(
        f"{path}/units",
        headers=_headers("tenant:organization:admin"),
        json={
            "org_unit_id": COMPANY_ID,
            "org_unit_code": "VO00",
            "name": "VO00 Company",
            "org_unit_type": "COMPANY",
            "effective_from": NOW.isoformat(),
        },
    )
    assert created.status_code == 201
    snapshot = client.get(
        path, headers=_headers("tenant:organization:read")
    )
    assert snapshot.status_code == 200
    assert snapshot.json()["org_units"][0]["org_unit_code"] == "VO00"


def test_admin_api_supports_membership_and_leadership_lifecycle(
    repository: SqlAlchemyEosOrganizationRepository,
) -> None:
    client = _client(repository)
    path = "/internal/v1/admin/tenants/VO00/organization"
    headers = _headers("tenant:organization:admin")

    for payload in (
        {
            "org_unit_id": COMPANY_ID,
            "org_unit_code": "VO00",
            "name": "VO00 Company",
            "org_unit_type": "COMPANY",
            "effective_from": NOW.isoformat(),
        },
        {
            "org_unit_id": TEAM_ID,
            "org_unit_code": "FIN",
            "name": "Finance",
            "org_unit_type": "TEAM",
            "parent_org_unit_id": COMPANY_ID,
            "effective_from": NOW.isoformat(),
        },
    ):
        assert client.post(f"{path}/units", headers=headers, json=payload).status_code == 201

    revised = client.patch(
        f"{path}/units/{TEAM_ID}",
        headers=headers,
        json={"expected_version": 1, "name": "Finance Team"},
    )
    assert revised.status_code == 200
    assert revised.json()["result"]["version"] == 2

    position = client.post(
        f"{path}/positions",
        headers=headers,
        json={
            "position_id": POSITION_ID,
            "position_type": "TEAM_LEAD",
            "org_unit_id": TEAM_ID,
        },
    )
    assert position.status_code == 201

    membership = client.post(
        f"{path}/memberships",
        headers=headers,
        json={
            "org_membership_id": MEMBERSHIP_ID,
            "org_unit_id": TEAM_ID,
            "principal_ref": {"type": "oa.user", "id": "employee-1"},
            "membership_kind": "SECONDARY",
            "effective_from": NOW.isoformat(),
        },
    )
    assert membership.status_code == 201

    assignment = client.post(
        f"{path}/position-assignments",
        headers=headers,
        json={
            "position_assignment_id": ASSIGNMENT_ID,
            "position_id": POSITION_ID,
            "principal_ref": {"type": "oa.user", "id": "employee-2"},
            "effective_from": NOW.isoformat(),
        },
    )
    assert assignment.status_code == 201

    membership_closed = client.patch(
        f"{path}/memberships/{MEMBERSHIP_ID}/lifecycle",
        headers=headers,
        json={"expected_version": 1, "status": "INACTIVE"},
    )
    assert membership_closed.status_code == 200
    assert membership_closed.json()["result"]["status"] == "INACTIVE"

    assignment_closed = client.patch(
        f"{path}/position-assignments/{ASSIGNMENT_ID}/lifecycle",
        headers=headers,
        json={"expected_version": 1, "status": "INACTIVE"},
    )
    assert assignment_closed.status_code == 200
    assert assignment_closed.json()["result"]["status"] == "INACTIVE"

    snapshot = client.get(
        path, headers=_headers("tenant:organization:read")
    ).json()
    assert snapshot["memberships"][0]["status"] == "INACTIVE"
    assert snapshot["position_assignments"][0]["status"] == "INACTIVE"


def test_admin_api_rejects_malformed_context_and_payloads(
    repository: SqlAlchemyEosOrganizationRepository,
) -> None:
    client = _client(repository)
    path = "/internal/v1/admin/tenants/VO00/organization"
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-eos")
    auth = {"Authorization": f"Bearer {token.access_token}"}

    assert client.get(path, headers=auth).status_code == 403
    for encoded in (
        "%%%",
        base64.urlsafe_b64encode(b"[]").decode().rstrip("="),
        base64.urlsafe_b64encode(b'{"tenant_id":"VO00"}').decode().rstrip("="),
    ):
        response = client.get(
            path,
            headers={**auth, "X-NEX-Federated-Operator-Context": encoded},
        )
        assert response.status_code == 403

    headers = _headers("tenant:organization:admin")
    missing = client.post(f"{path}/units", headers=headers, json={})
    assert missing.status_code == 422
    malformed_time = client.post(
        f"{path}/units",
        headers=headers,
        json={
            "org_unit_id": COMPANY_ID,
            "org_unit_code": "VO00",
            "name": "VO00 Company",
            "org_unit_type": "COMPANY",
            "effective_from": "not-a-time",
        },
    )
    assert malformed_time.status_code == 422
    naive_time = client.post(
        f"{path}/units",
        headers=headers,
        json={
            "org_unit_id": COMPANY_ID,
            "org_unit_code": "VO00",
            "name": "VO00 Company",
            "org_unit_type": "COMPANY",
            "effective_from": "2026-12-02T09:00:00",
        },
    )
    assert naive_time.status_code == 422

    assert client.post(
        f"{path}/units",
        headers=headers,
        json={
            "org_unit_id": COMPANY_ID,
            "org_unit_code": "VO00",
            "name": "VO00 Company",
            "org_unit_type": "COMPANY",
        },
    ).status_code == 201
    invalid_principal = client.post(
        f"{path}/memberships",
        headers=headers,
        json={
            "org_membership_id": MEMBERSHIP_ID,
            "org_unit_id": COMPANY_ID,
            "principal_ref": "employee-1",
        },
    )
    assert invalid_principal.status_code == 422

    for expected_version in (True, "invalid", 0):
        response = client.patch(
            f"{path}/units/{COMPANY_ID}",
            headers=headers,
            json={"expected_version": expected_version, "name": "Changed"},
        )
        assert response.status_code == 422

    unavailable = _client(None).get(
        path, headers=_headers("tenant:organization:read")
    )
    assert unavailable.status_code == 503


@pytest.mark.parametrize(
    ("method", "suffix"),
    (
        ("post", "units"),
        ("patch", f"units/{COMPANY_ID}"),
        ("post", "positions"),
        ("post", "memberships"),
        ("patch", f"memberships/{MEMBERSHIP_ID}/lifecycle"),
        ("post", "position-assignments"),
        (
            "patch",
            f"position-assignments/{ASSIGNMENT_ID}/lifecycle",
        ),
    ),
)
def test_admin_mutations_reject_before_repository_access(
    repository: SqlAlchemyEosOrganizationRepository,
    method: str,
    suffix: str,
) -> None:
    client = _client(repository)
    response = getattr(client, method)(
        f"/internal/v1/admin/tenants/VO00/organization/{suffix}", json={}
    )

    assert response.status_code == 401
