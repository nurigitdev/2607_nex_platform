from __future__ import annotations

import base64
import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from nex_eos.app import create_eos_app
from nex_eos.business_transactions import EOS_METADATA
from nex_eos.tenant_business_foundation import (
    FOUNDATION_STEPS,
    EosTenantBusinessFoundationCoordinator,
    TenantBusinessFoundationError,
)
from nex_eos.tenant_business_foundation_profile import (
    TenantBusinessFoundationProfileError,
    load_tenant_business_foundation_profile,
)
from nex_runtime import issue_mock_service_token
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from run_migrations import load_migrations
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def foundation_runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    coordinator = EosTenantBusinessFoundationCoordinator(
        session_factory=factory,
        repository_root=ROOT,
        profile=load_tenant_business_foundation_profile(ROOT),
    )
    yield coordinator, factory
    engine.dispose()


def _id(namespace: str, tenant_id: str = "T001") -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"test://foundation/{tenant_id}/{namespace}"))


def _payload(tenant_id: str = "T001", **overrides):
    profile = load_tenant_business_foundation_profile(ROOT)
    values = {
        "foundation_id": _id("foundation", tenant_id),
        "company_id": _id("company", tenant_id),
        "company_code": "COMPANY",
        "company_name": "Synthetic Company",
        "functional_currency": "KRW",
        "presentation_currency": "KRW",
        "business_timezone": "Asia/Seoul",
        "tenant_code": tenant_id,
        "entity_code": "NV01",
        "effective_from": "2026-01-01",
        "initial_period": {
            "period_id": _id("period", tenant_id),
            "fiscal_year": 2026,
            "period_no": 1,
            "start_date": "2026-01-01",
            "end_date": "2026-01-31",
        },
        "finance_authority_subject_id": "finance-authority",
        "approval_proof_hash": semantic_sha256_hash_ref(
            {"tenant_id": tenant_id, "authority": "finance-authority"}
        ),
        "profile_id": profile.profile_id,
        "profile_digest": profile.profile_digest,
    }
    values.update(overrides)
    return values


def test_foundation_profile_and_migration_are_immutable_and_bounded(tmp_path) -> None:
    profile = load_tenant_business_foundation_profile(ROOT)
    schema = json.loads(
        (
            ROOT
            / "domains/mybee/config/tenant_business_foundation/profile.v1.schema.json"
        ).read_text(encoding="utf-8")
    )
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(profile.value)
    migration = next(
        item
        for item in load_migrations("nex-eos")
        if item.version == "2562_eos_tenant_business_foundation"
    )
    compact = " ".join(migration.sql.lower().split())

    assert profile.profile_id == "mybee.tenant-business-foundation.standard"
    assert profile.supported_currencies == ("KRW", "USD", "JPY", "CNY", "VND", "EUR")
    assert "create table if not exists eos_tenant_business_foundation" in compact
    assert "create table if not exists eos_tenant_foundation_step" in compact
    assert "on delete restrict" in compact
    assert "fixture" not in json.dumps(profile.value).lower()
    assert "vo00" not in json.dumps(profile.value).lower()

    copied = tmp_path / "repository"
    copied.mkdir()
    with pytest.raises(
        TenantBusinessFoundationProfileError,
        match="EOS_FOUNDATION_PROFILE_UNREADABLE",
    ):
        load_tenant_business_foundation_profile(copied)


def test_foundation_static_api_and_oci_packaging_contract_are_admitted() -> None:
    eos_openapi = (ROOT / "contracts/openapi/nex-eos.openapi.yaml").read_text(
        encoding="utf-8"
    )
    ae_openapi = (ROOT / "contracts/openapi/nex-ae-api.openapi.yaml").read_text(
        encoding="utf-8"
    )
    deployment_artifacts = (
        ROOT / "services/_shared/nex_runtime/deployment_artifacts.py"
    ).read_text(encoding="utf-8")
    containerfile = (ROOT / "deployment/oci/python-service.Containerfile").read_text(
        encoding="utf-8"
    )

    assert "/internal/v1/admin/tenants/{tenant_id}/business-foundations:" in (
        eos_openapi
    )
    assert "TENANT.BUSINESS_FOUNDATION.PROVISION" in eos_openapi
    assert "TENANT.BUSINESS_FOUNDATION.GET" in eos_openapi
    assert "tenant:foundation:admin" in eos_openapi
    assert "tenant:foundation:read" in eos_openapi
    assert "/api/v1/administration/tenants/{tenant_id}/business-foundations:" in (
        ae_openapi
    )
    assert "domains/mybee/config" in deployment_artifacts
    assert "domains/mybee/catalog" in deployment_artifacts
    assert "domains/mybee/templates" in deployment_artifacts
    assert "NEX_EOS_MYBEE_REPOSITORY_ROOT=/app" in containerfile
    assert "load_tenant_business_foundation_profile" in containerfile


def test_foundation_provisions_authoritative_data_and_replays_exactly(
    foundation_runtime,
) -> None:
    coordinator, factory = foundation_runtime
    payload = _payload()

    created = coordinator.provision(
        tenant_id="T001", requester_subject_id="tenant-admin", payload=payload
    )
    replay = coordinator.provision(
        tenant_id="T001", requester_subject_id="tenant-admin", payload=payload
    )

    assert created["state"] == "FOUNDATION_READY"
    assert replay["state"] == "FOUNDATION_READY"
    assert created["missing_steps"] == []
    assert [item["step_code"] for item in created["steps"]] == list(
        FOUNDATION_STEPS
    )
    coa = next(item for item in created["steps"] if item["step_code"] == "APPROVED_COA")
    assert coa["receipt_json"]["entry_count"] == 166
    assert coa["receipt_json"]["account_count"] == 88
    d12 = next(
        item for item in created["steps"] if item["step_code"] == "D12_SOURCE_ADMISSION"
    )
    assert d12["receipt_json"]["activation_state"] == (
        "ADMITTED_PENDING_ACTIVE_PROJECT"
    )
    policy = next(
        item
        for item in created["steps"]
        if item["step_code"] == "APPROVAL_POLICY_BOUNDARY"
    )
    assert policy["receipt_json"]["business_ready_claimed"] is False

    with factory() as session:
        account_count = session.scalar(
            select(func.count()).select_from(EOS_METADATA.tables["eos_account"])
        )
    assert account_count == 88

    with pytest.raises(TenantBusinessFoundationError) as drift:
        coordinator.provision(
            tenant_id="T001",
            requester_subject_id="tenant-admin",
            payload={**payload, "company_name": "Drifted Company"},
        )
    assert drift.value.status_code == 409


def test_foundation_preserves_partial_receipts_and_resumes(
    foundation_runtime, monkeypatch
) -> None:
    coordinator, _ = foundation_runtime
    payload = _payload("T002")
    module = __import__(
        "nex_eos.tenant_business_foundation", fromlist=["provision_approved_coa"]
    )
    real = module.provision_approved_coa
    monkeypatch.setattr(
        module,
        "provision_approved_coa",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("injected failure")),
    )

    with pytest.raises(TenantBusinessFoundationError) as failed:
        coordinator.provision(
            tenant_id="T002", requester_subject_id="tenant-admin", payload=payload
        )
    assert failed.value.error_code == "EOS_FOUNDATION_STEP_FAILED"
    partial = coordinator.get(
        tenant_id="T002", foundation_id=payload["foundation_id"]
    )
    assert partial["state"] == "PARTIAL"
    assert [item["step_code"] for item in partial["steps"]] == list(
        FOUNDATION_STEPS[:4]
    )

    monkeypatch.setattr(module, "provision_approved_coa", real)
    resumed = coordinator.provision(
        tenant_id="T002", requester_subject_id="tenant-admin", payload=payload
    )
    assert resumed["state"] == "FOUNDATION_READY"
    assert resumed["missing_steps"] == []


def _context(*scopes: str, tenant_id: str = "T001") -> str:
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


def _headers(*scopes: str, tenant_id: str = "T001") -> dict[str, str]:
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-eos")
    return {
        "Authorization": f"Bearer {token.access_token}",
        "X-NEX-Federated-Operator-Context": _context(
            *scopes, tenant_id=tenant_id
        ),
    }


def test_foundation_api_is_scope_and_tenant_protected(foundation_runtime) -> None:
    coordinator, _ = foundation_runtime
    app = create_eos_app(
        environ={
            "NEX_EOS_SERVICE_ID": "nex-eos",
            "NEX_PROFILE": "test",
            "NEX_VERSION": "2.1.0-w80-ca00q1",
            "NEX_BUILD_SHA": "w80ca00q1",
            "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "TEST_MOCK",
        }
    )
    app.state.eos_tenant_business_foundation = coordinator
    client = TestClient(app)
    path = "/internal/v1/admin/tenants/T001/business-foundations"

    assert client.post(path, json=_payload()).status_code == 401
    assert (
        client.post(
            path,
            headers=_headers("tenant:foundation:read"),
            json=_payload(),
        ).status_code
        == 403
    )
    created = client.post(
        path,
        headers=_headers("tenant:foundation:admin"),
        json=_payload(),
    )
    assert created.status_code == 200
    foundation_id = created.json()["foundation_id"]
    fetched = client.get(
        f"{path}/{foundation_id}",
        headers=_headers("tenant:foundation:read"),
    )
    cross_tenant = client.get(
        f"{path}/{foundation_id}",
        headers=_headers("tenant:foundation:read", tenant_id="OTHER"),
    )
    assert fetched.status_code == 200
    assert fetched.json()["state"] == "FOUNDATION_READY"
    assert cross_tenant.status_code == 403
