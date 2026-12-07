from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from nex_eos.app import create_eos_app
from nex_eos.business_transactions import EOS_METADATA
from nex_eos.tenant_business_foundation import (
    EosTenantBusinessFoundationCoordinator,
    TenantBusinessFoundationError,
    _provision_request,
)
from nex_eos.tenant_business_foundation_coa import (
    TenantBusinessFoundationCoaError,
    _accounts,
    _load_candidate,
    _source,
    _verify_release,
)
from nex_eos.tenant_business_foundation_profile import (
    TenantBusinessFoundationProfile,
    TenantBusinessFoundationProfileError,
    _admit_source_assets,
    _load_object,
    admit_tenant_business_foundation_profile,
    load_tenant_business_foundation_profile,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from test_nex_eos_mybee_w80_ca00q1_tenant_business_foundation import (
    ROOT,
    _headers,
    _payload,
)


@pytest.fixture
def branch_foundation_runtime():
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


def _profile_value() -> dict[str, object]:
    return json.loads(
        (
            ROOT
            / "domains/mybee/config/tenant_business_foundation/profile.v1.json"
        ).read_text(encoding="utf-8")
    )


def _set_path(value: dict[str, object], path: str, replacement: object) -> None:
    parts = path.split(".")
    target = value
    for part in parts[:-1]:
        child = target[part]
        assert isinstance(child, dict)
        target = child
    target[parts[-1]] = replacement


@pytest.mark.parametrize(
    ("path", "replacement", "code"),
    (
        ("schema_version", "drift", "EOS_FOUNDATION_PROFILE_SCHEMA_INVALID"),
        ("status", "DRAFT", "EOS_FOUNDATION_PROFILE_STATUS_INVALID"),
        ("profile_id", "", "EOS_FOUNDATION_PROFILE_BOUNDARY_INVALID"),
        ("profile_version", True, "EOS_FOUNDATION_PROFILE_VERSION_INVALID"),
        ("profile_version", 0, "EOS_FOUNDATION_PROFILE_VERSION_INVALID"),
        ("supported_currencies", "KRW", "EOS_FOUNDATION_PROFILE_CURRENCIES_INVALID"),
        ("supported_currencies", ["KRW", "KRW"], "EOS_FOUNDATION_PROFILE_CURRENCIES_INVALID"),
        ("legal_entity_defaults.status", "DRAFT", "EOS_FOUNDATION_PROFILE_BOUNDARY_INVALID"),
        ("numbering.serial_width", 5, "EOS_FOUNDATION_PROFILE_BOUNDARY_INVALID"),
        ("default_nvt.code", "DRIFT", "EOS_FOUNDATION_PROFILE_BOUNDARY_INVALID"),
        ("accounting_period.initial_state", "CLOSED", "EOS_FOUNDATION_PROFILE_BOUNDARY_INVALID"),
        (
            "approval_policy_boundary.requester_excluded",
            False,
            "EOS_FOUNDATION_PROFILE_BOUNDARY_INVALID",
        ),
        ("profile_digest", "sha256:" + "0" * 64, "EOS_FOUNDATION_PROFILE_DIGEST_MISMATCH"),
    ),
)
def test_profile_admission_rejects_contract_drift(
    path: str, replacement: object, code: str
) -> None:
    value = _profile_value()
    _set_path(value, path, replacement)

    with pytest.raises(TenantBusinessFoundationProfileError) as exc:
        admit_tenant_business_foundation_profile(value)

    assert exc.value.code == code


def test_profile_admission_rejects_root_field_and_non_object(tmp_path: Path) -> None:
    value = _profile_value()
    value.pop("numbering")
    with pytest.raises(TenantBusinessFoundationProfileError) as fields:
        admit_tenant_business_foundation_profile(value)
    assert fields.value.code == "EOS_FOUNDATION_PROFILE_FIELDS_INVALID"

    relative = Path("profile.json")
    (tmp_path / relative).write_text("[]", encoding="utf-8")
    with pytest.raises(TenantBusinessFoundationProfileError) as non_object:
        load_tenant_business_foundation_profile(tmp_path, profile_path=relative)
    assert non_object.value.code == "EOS_FOUNDATION_PROFILE_INVALID"

    with pytest.raises(TenantBusinessFoundationProfileError) as escaped:
        load_tenant_business_foundation_profile(
            tmp_path, profile_path=Path("../escaped.json")
        )
    assert escaped.value.code == "EOS_FOUNDATION_PROFILE_PATH_INVALID"


@pytest.mark.parametrize(
    ("path", "replacement", "code"),
    (
        ("source_admissions", {}, "EOS_FOUNDATION_PROFILE_BOUNDARY_INVALID"),
        ("source_admissions.coa.source_hash", "sha256:" + "0" * 64, "EOS_FOUNDATION_COA_SOURCE_DRIFT"),
        ("source_admissions.coa.dataset_hash", "sha256:" + "0" * 64, "EOS_FOUNDATION_COA_DATASET_DRIFT"),
        ("source_admissions.coa.approval_proof_hash", "sha256:" + "0" * 64, "EOS_FOUNDATION_PROFILE_BOUNDARY_INVALID"),
        ("source_admissions.fx.policy_hash", "sha256:" + "0" * 64, "EOS_FOUNDATION_FX_POLICY_DRIFT"),
        ("source_admissions.fx.profile_id", "drift", "EOS_FOUNDATION_PROFILE_BOUNDARY_INVALID"),
        ("source_admissions.d12.catalog_digest", "sha256:" + "0" * 64, "EOS_FOUNDATION_D12_SOURCE_DRIFT"),
    ),
)
def test_profile_source_admission_rejects_asset_drift(
    path: str, replacement: object, code: str
) -> None:
    admitted = load_tenant_business_foundation_profile(ROOT)
    value = copy.deepcopy(dict(admitted.value))
    _set_path(value, path, replacement)
    profile = TenantBusinessFoundationProfile(
        profile_id=admitted.profile_id,
        profile_version=admitted.profile_version,
        profile_digest=admitted.profile_digest,
        value=value,
    )

    with pytest.raises(TenantBusinessFoundationProfileError) as exc:
        _admit_source_assets(ROOT, profile)

    assert exc.value.code == code


def test_profile_source_loader_rejects_invalid_references(tmp_path: Path) -> None:
    with pytest.raises(TenantBusinessFoundationProfileError):
        _load_object(tmp_path, None)
    with pytest.raises(TenantBusinessFoundationProfileError):
        _load_object(tmp_path, "../escaped.json")
    with pytest.raises(TenantBusinessFoundationProfileError) as unreadable:
        _load_object(tmp_path, "missing.json")
    assert unreadable.value.code == "EOS_FOUNDATION_SOURCE_UNREADABLE"

    (tmp_path / "list.json").write_text("[]", encoding="utf-8")
    with pytest.raises(TenantBusinessFoundationProfileError):
        _load_object(tmp_path, "list.json")


def test_coa_helpers_reject_unadmitted_or_drifted_sources(tmp_path: Path) -> None:
    admitted = load_tenant_business_foundation_profile(ROOT)
    no_coa = TenantBusinessFoundationProfile(
        admitted.profile_id,
        admitted.profile_version,
        admitted.profile_digest,
        {**admitted.value, "source_admissions": {}},
    )
    with pytest.raises(TenantBusinessFoundationCoaError):
        _source(no_coa)
    with pytest.raises(TenantBusinessFoundationCoaError):
        _load_candidate(tmp_path, {"dataset_reference": None})
    with pytest.raises(TenantBusinessFoundationCoaError):
        _load_candidate(tmp_path, {"dataset_reference": "../escaped.json"})
    with pytest.raises(TenantBusinessFoundationCoaError):
        _load_candidate(tmp_path, {"dataset_reference": "missing.json"})

    (tmp_path / "list.json").write_text("[]", encoding="utf-8")
    with pytest.raises(TenantBusinessFoundationCoaError):
        _load_candidate(
            tmp_path,
            {"dataset_reference": "list.json", "dataset_hash": "ignored"},
        )
    (tmp_path / "object.json").write_text('{"accounts": []}', encoding="utf-8")
    with pytest.raises(TenantBusinessFoundationCoaError):
        _load_candidate(
            tmp_path,
            {"dataset_reference": "object.json", "dataset_hash": "drift"},
        )
    with pytest.raises(TenantBusinessFoundationCoaError):
        _accounts({"accounts": "invalid"})
    with pytest.raises(TenantBusinessFoundationCoaError):
        _accounts({"accounts": []})


def test_coa_release_verifier_rejects_projection_and_semantic_drift() -> None:
    source = load_tenant_business_foundation_profile(ROOT).source_admissions["coa"]
    assert isinstance(source, dict)
    with pytest.raises(TenantBusinessFoundationCoaError):
        _verify_release({}, source, ())
    with pytest.raises(TenantBusinessFoundationCoaError):
        _verify_release({"release": {}, "entries": []}, source, ())

    release = {
        key: source[value]
        for key, value in {
            "source_reference": "source_reference",
            "source_hash": "source_hash",
            "approved_proof_ref": "approval_proof_hash",
            "content_hash": "node_contract_hash",
        }.items()
    }
    expected = (
        SimpleNamespace(
            account_code="1000",
            semantic_key="ASSET.TEST",
            source_row_hash="sha256:" + "1" * 64,
        ),
    )
    with pytest.raises(TenantBusinessFoundationCoaError):
        _verify_release({"release": release, "entries": []}, source, expected)
    _verify_release(
        {
            "release": release,
            "entries": [
                {
                    "account_code": "1000",
                    "semantic_key": "ASSET.TEST",
                    "source_row_hash": "sha256:" + "1" * 64,
                }
            ],
        },
        source,
        expected,
    )


@pytest.mark.parametrize(
    ("field", "replacement"),
    (
        ("foundation_id", "not-a-uuid"),
        ("company_code", "bad code"),
        ("company_name", ""),
        ("functional_currency", "K1"),
        ("tenant_code", "BAD"),
        ("entity_code", "BAD"),
        ("effective_from", "not-a-date"),
        ("business_timezone", "UTC"),
        ("approval_proof_hash", "bad-hash"),
    ),
)
def test_provision_request_rejects_malformed_product_input(
    field: str, replacement: object
) -> None:
    profile = load_tenant_business_foundation_profile(ROOT)
    payload = _payload()
    payload[field] = replacement
    with pytest.raises(TenantBusinessFoundationError):
        _provision_request(
            tenant_id="T001",
            requester_subject_id="tenant-admin",
            payload=payload,
            profile=profile,
        )


@pytest.mark.parametrize(
    ("field", "replacement"),
    (
        ("fiscal_year", True),
        ("fiscal_year", object()),
        ("period_no", 0),
    ),
)
def test_provision_request_rejects_invalid_period_values(
    field: str, replacement: object
) -> None:
    profile = load_tenant_business_foundation_profile(ROOT)
    payload = _payload()
    period = dict(payload["initial_period"])
    period[field] = replacement
    payload["initial_period"] = period
    with pytest.raises(TenantBusinessFoundationError):
        _provision_request(
            tenant_id="T001",
            requester_subject_id="tenant-admin",
            payload=payload,
            profile=profile,
        )


def test_provision_request_rejects_contract_and_period_drift() -> None:
    profile = load_tenant_business_foundation_profile(ROOT)
    missing = _payload()
    missing.pop("company_name")
    wrong_profile = _payload(profile_digest="sha256:" + "0" * 64)
    unsupported = _payload(functional_currency="GBP")
    malformed_period = _payload(initial_period=[])
    reversed_period = _payload()
    reversed_period["initial_period"] = {
        **reversed_period["initial_period"],
        "start_date": "2026-02-01",
        "end_date": "2026-01-01",
    }
    for payload in (
        missing,
        wrong_profile,
        unsupported,
        malformed_period,
        reversed_period,
    ):
        with pytest.raises(TenantBusinessFoundationError):
            _provision_request(
                tenant_id="T001",
                requester_subject_id="tenant-admin",
                payload=payload,
                profile=profile,
            )

    with pytest.raises(TenantBusinessFoundationError):
        _provision_request(
            tenant_id="bad tenant",
            requester_subject_id="tenant-admin",
            payload=_payload(),
            profile=profile,
        )


def test_repository_rejects_identity_state_and_step_conflicts(
    branch_foundation_runtime,
) -> None:
    coordinator, _ = branch_foundation_runtime
    payload = _payload()
    created = coordinator.provision(
        tenant_id="T001", requester_subject_id="tenant-admin", payload=payload
    )
    repository = coordinator._repository

    with pytest.raises(TenantBusinessFoundationError):
        repository.begin(
            tenant_id="T001",
            foundation_id="00000000-0000-0000-0000-000000000099",
            company_id=payload["company_id"],
            profile=coordinator._profile,
            request_hash="sha256:" + "9" * 64,
        )
    with pytest.raises(TenantBusinessFoundationError):
        repository.record_step(
            tenant_id="T001",
            foundation_id=payload["foundation_id"],
            step_code="UNKNOWN",
            resource_ref="unknown",
            receipt={},
        )
    first = created["steps"][0]
    repository.record_step(
        tenant_id="T001",
        foundation_id=payload["foundation_id"],
        step_code=first["step_code"],
        resource_ref=first["resource_ref"],
        receipt=first["receipt_json"],
    )
    with pytest.raises(TenantBusinessFoundationError):
        repository.record_step(
            tenant_id="T001",
            foundation_id=payload["foundation_id"],
            step_code=first["step_code"],
            resource_ref=first["resource_ref"],
            receipt={"drift": True},
        )
    with pytest.raises(TenantBusinessFoundationError):
        repository.mark_state(
            tenant_id="T001", foundation_id=payload["foundation_id"], state="BAD"
        )
    with pytest.raises(TenantBusinessFoundationError):
        repository.mark_state(
            tenant_id="T001",
            foundation_id=payload["foundation_id"],
            state="PARTIAL",
        )
    with pytest.raises(TenantBusinessFoundationError) as missing:
        repository.get(
            tenant_id="T001",
            foundation_id="00000000-0000-0000-0000-000000000088",
        )
    assert missing.value.status_code == 404


def test_coordinator_preserves_typed_failure_and_rejects_incomplete(
    branch_foundation_runtime, monkeypatch
) -> None:
    coordinator, factory = branch_foundation_runtime
    typed = TenantBusinessFoundationError(
        "EOS_FOUNDATION_TEST_DENIED", "denied", status_code=409
    )
    monkeypatch.setattr(
        coordinator,
        "_steps",
        lambda _request: (("LEGAL_ENTITY", "test", lambda: (_ for _ in ()).throw(typed)),),
    )
    with pytest.raises(TenantBusinessFoundationError) as denied:
        coordinator.provision(
            tenant_id="T001", requester_subject_id="tenant-admin", payload=_payload()
        )
    assert denied.value is typed

    coordinator2 = EosTenantBusinessFoundationCoordinator(
        session_factory=factory,
        repository_root=ROOT,
        profile=load_tenant_business_foundation_profile(ROOT),
    )
    monkeypatch.setattr(coordinator2._repository, "record_step", lambda **_kwargs: None)
    with pytest.raises(TenantBusinessFoundationError) as incomplete:
        coordinator2.provision(
            tenant_id="T002", requester_subject_id="tenant-admin", payload=_payload("T002")
        )
    assert incomplete.value.error_code == "EOS_FOUNDATION_INCOMPLETE"


def test_foundation_api_reports_unavailable_and_typed_failures(
    branch_foundation_runtime,
) -> None:
    env = {
        "NEX_EOS_SERVICE_ID": "nex-eos",
        "NEX_PROFILE": "test",
        "NEX_VERSION": "2.1.0-w80-ca00q1b",
        "NEX_BUILD_SHA": "w80ca00q1b",
        "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "TEST_MOCK",
    }
    app = create_eos_app(environ=env)
    client = TestClient(app)
    path = "/internal/v1/admin/tenants/T001/business-foundations"
    assert (
        client.post(
            path,
            headers=_headers("tenant:foundation:admin"),
            json=_payload(),
        ).status_code
        == 503
    )
    assert (
        client.get(
            f"{path}/00000000-0000-0000-0000-000000000001",
            headers=_headers("tenant:foundation:read"),
        ).status_code
        == 503
    )

    coordinator, _ = branch_foundation_runtime
    app.state.eos_tenant_business_foundation = coordinator
    assert (
        client.post(
            path,
            headers=_headers("tenant:foundation:admin"),
            json={},
        ).status_code
        == 400
    )
    assert (
        client.get(
            f"{path}/00000000-0000-0000-0000-000000000001",
            headers=_headers("tenant:foundation:read"),
        ).status_code
        == 404
    )
