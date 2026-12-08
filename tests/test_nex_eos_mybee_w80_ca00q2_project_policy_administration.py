from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from nex_eos.app import create_eos_app
from nex_eos.approval_policies import (
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    EosApprovalPolicyError,
    SqlAlchemyEosApprovalPolicyRepository,
)
from nex_eos.business_transactions import EOS_METADATA
from nex_runtime import issue_mock_service_token
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT_ID = "T001"
POLICY_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, "test://ca00q2/project-policy"))


@pytest.fixture
def policy_repository():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    repository = SqlAlchemyEosApprovalPolicyRepository(
        sessionmaker(engine, expire_on_commit=False)
    )
    yield repository, engine
    engine.dispose()


def _policy(*, name: str = "Project Committee") -> ApprovalPolicyInput:
    return ApprovalPolicyInput(
        tenant_id=TENANT_ID,
        approval_policy_id=POLICY_ID,
        policy_key="project.application.committee",
        name=name,
        approval_domain="BUSINESS_FORMAL",
        effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        transaction_type="PROJECT_APPLICATION",
        stages=(
            ApprovalPolicyStageInput("TEAM_LEAD"),
            ApprovalPolicyStageInput("GROUP_LEAD"),
        ),
    )


def _payload() -> dict[str, object]:
    return {
        "approval_policy_id": POLICY_ID,
        "policy_key": "project.application.committee",
        "name": "Project Committee",
        "approval_domain": "BUSINESS_FORMAL",
        "transaction_type": "PROJECT_APPLICATION",
        "effective_from": "2026-01-01T00:00:00Z",
        "stages": [
            {"position_type": "TEAM_LEAD"},
            {"position_type": "GROUP_LEAD"},
        ],
    }


def _context(*scopes: str, tenant_id: str = TENANT_ID) -> str:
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


def _headers(*scopes: str, tenant_id: str = TENANT_ID) -> dict[str, str]:
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-eos")
    return {
        "Authorization": f"Bearer {token.access_token}",
        "X-NEX-Federated-Operator-Context": _context(
            *scopes, tenant_id=tenant_id
        ),
    }


def test_policy_registration_is_exact_replay_and_rejects_semantic_drift(
    policy_repository,
) -> None:
    repository, engine = policy_repository

    created = repository.register_policy(_policy())
    replay = repository.register_policy(_policy())

    assert created["replay"] is False
    assert replay == {**created, "replay": True}
    with pytest.raises(EosApprovalPolicyError) as conflict:
        repository.register_policy(_policy(name="Changed Committee"))
    assert conflict.value.error_code == "EOS_APPROVAL_POLICY_CONFLICT"
    with engine.connect() as connection:
        assert connection.scalar(
            select(func.count()).select_from(
                EOS_METADATA.tables["eos_approval_policy"]
            )
        ) == 1


def test_policy_administration_api_is_scope_tenant_and_replay_protected(
    policy_repository,
) -> None:
    repository, _ = policy_repository
    app = create_eos_app(
        environ={
            "NEX_EOS_SERVICE_ID": "nex-eos",
            "NEX_PROFILE": "test",
            "NEX_VERSION": "2.1.0-w80-ca00q2",
            "NEX_BUILD_SHA": "w80ca00q2",
            "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "TEST_MOCK",
        }
    )
    app.state.eos_approval_policies = repository
    client = TestClient(app)
    path = f"/internal/v1/admin/tenants/{TENANT_ID}/approval-policies"

    assert client.post(path, json=_payload()).status_code == 401
    assert client.post(
        path,
        headers=_headers("tenant:foundation:read"),
        json=_payload(),
    ).status_code == 403
    assert client.post(
        path,
        headers=_headers("tenant:foundation:admin", tenant_id="OTHER"),
        json=_payload(),
    ).status_code == 403

    created = client.post(
        path,
        headers=_headers("tenant:foundation:admin"),
        json=_payload(),
    )
    replay = client.post(
        path,
        headers=_headers("tenant:foundation:admin"),
        json=_payload(),
    )
    drift = client.post(
        path,
        headers=_headers("tenant:foundation:admin"),
        json={**_payload(), "name": "Changed Committee"},
    )

    assert created.status_code == replay.status_code == 200
    assert created.json()["replay"] is False
    assert replay.json()["replay"] is True
    assert created.json()["policy_hash"] == replay.json()["policy_hash"]
    assert drift.status_code == 409
    assert drift.json()["error_code"] == "EOS_APPROVAL_POLICY_CONFLICT"
