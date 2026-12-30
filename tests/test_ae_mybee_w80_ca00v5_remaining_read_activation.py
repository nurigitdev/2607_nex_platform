from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from jsonschema import Draft202012Validator
from mybee_ax.integrations import load_m1_signed_skill_release
from nex_ae_api.mybee_m1_skill_runtime import (
    build_mybee_m1_runtime_admission,
    build_mybee_m1_verified_skill_catalog,
)
from nex_ae_api.nsl_eos_read_wave import (
    EosCanonicalReadError,
    HttpEosCostAllocationVerifyAdapter,
    HttpEosFxRateHistoryAdapter,
    HttpEosFxRateResolveAdapter,
)
from nex_ae_api.product_skill_catalog import ProductOperationAdapterContext
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

ROOT = Path(__file__).resolve().parents[1]
SIGNED_RELEASE = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v7.json"
REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v8.json"
)
ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v8.json"
ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v8.json"
ROLLBACK = ROOT / "deployment/locks/ae-mybee-w80-ca00v5-read-wave-rollback.v1.json"

REMAINING_READ = {
    "FINANCE.COST_ALLOCATION.VERIFY": HttpEosCostAllocationVerifyAdapter,
    "FINANCE.FX_RATE.HISTORY": HttpEosFxRateHistoryAdapter,
    "FINANCE.FX_RATE.RESOLVE": HttpEosFxRateResolveAdapter,
}


def _environment() -> dict[str, str]:
    return {
        "NEX_AE_M1_SIGNED_SKILL_LOCK": str(SIGNED_RELEASE),
        "NEX_AE_M1_REPOSITORY_ROOT": str(ROOT),
        "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(REGISTRY),
    }


def _with_hash(value: dict) -> dict:
    value["result_hash"] = semantic_sha256_hash_ref(value)
    return value


def test_signed_release_and_runtime_admit_exact_remaining_read_wave() -> None:
    release = load_m1_signed_skill_release(SIGNED_RELEASE, repository_root=ROOT)
    admission = json.loads(ADMISSION.read_text(encoding="utf-8"))
    activation = json.loads(ACTIVATION.read_text(encoding="utf-8"))
    rollback = json.loads(ROLLBACK.read_text(encoding="utf-8"))

    assert len(release.skills) == 10
    assert set(REMAINING_READ) <= {item.capability_id for item in release.skills}
    assert build_mybee_m1_runtime_admission(_environment()) == admission
    assert activation["runtime_admission_hash"] == admission["content_hash"]
    assert rollback["removed_capabilities"] == sorted(REMAINING_READ)
    assert admission["database_migration_required"] is False
    assert admission["remote_provider_required"] is False


@pytest.mark.parametrize(
    ("capability_id", "adapter_type"), sorted(REMAINING_READ.items())
)
def test_verified_catalog_builds_exact_owner_adapter(
    capability_id: str, adapter_type: type
) -> None:
    selection = build_mybee_m1_verified_skill_catalog(_environment()).select(
        capability_id
    )
    adapters = selection.build_adapters(
        ProductOperationAdapterContext(
            environ={
                "NEX_EOS_BASE_URL": "https://eos.test",
                "NEX_AE_TO_EOS_SERVICE_TOKEN": "service-token",
            }
        )
    )
    assert set(adapters.tool_handlers) == {capability_id}
    assert isinstance(adapters.tool_handlers[capability_id], adapter_type)


def test_cost_allocation_adapter_binds_subject_company_and_owner_hash() -> None:
    payload = _with_hash(
        {
            "schema_version": "eos_cost_allocation_reconciliation.v1",
            "operation": "FINANCE.COST_ALLOCATION.VERIFY",
            "tenant_id": "VO00",
            "business_operation_id": "73000000-0000-4000-8000-000000000006",
            "commit_state": "COMMITTED",
            "reconciliation_status": "COMMITTED_CONFIRMED",
            "verification_status": "VERIFIED",
            "retry_disposition": "DO_NOT_RERUN",
            "batch": {
                "company_id": "73000000-0000-4000-8000-000000000001",
                "batch_id": "73000000-0000-4000-8000-000000000005",
            },
            "conservation": [],
            "reversed_pool_ids": [],
            "outbox": None,
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-NeX-Subject-Id"] == "acct-user"
        assert request.headers["X-NeX-Company-Id"] == payload["batch"]["company_id"]
        return httpx.Response(200, json=payload)

    result = HttpEosCostAllocationVerifyAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(handler),
    )(
        {
            "tenant_id": "VO00",
            "company_id": payload["batch"]["company_id"],
            "requester_subject_id": "acct-user",
            "batch_id": payload["batch"]["batch_id"],
        }
    )
    assert json.loads(result["cost_allocation_verification_json"]) == payload


@pytest.mark.parametrize(
    "operation", ["FINANCE.FX_RATE.RESOLVE", "FINANCE.FX_RATE.HISTORY"]
)
def test_fx_adapters_reject_cross_tenant_or_hash_drift(operation: str) -> None:
    payload = _with_hash(
        {
            "schema_version": (
                "eos_fx_rate_resolution.v1"
                if operation.endswith("RESOLVE")
                else "eos_fx_rate_history.v1"
            ),
            "operation": operation,
            "tenant_id": "OTHER",
            "company_id": "73000000-0000-4000-8000-000000000001",
            "purpose": "TRANSACTION_SPOT",
            "base_currency": "USD",
            "quote_currency": "KRW",
            **(
                {"desired_rate_date": "2026-12-15"}
                if operation.endswith("RESOLVE")
                else {
                    "date_from": "2026-12-01",
                    "date_to": "2026-12-15",
                    "count": 0,
                    "snapshots": [],
                }
            ),
        }
    )
    adapter = (
        HttpEosFxRateResolveAdapter
        if operation.endswith("RESOLVE")
        else HttpEosFxRateHistoryAdapter
    )(
        base_url="https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, json=payload)
        ),
    )
    arguments = {
        "tenant_id": "VO00",
        "company_id": payload["company_id"],
        "requester_subject_id": "acct-user",
        "purpose": "TRANSACTION_SPOT",
        "base_currency": "USD",
        "quote_currency": "KRW",
        **(
            {"desired_rate_date": "2026-12-15", "as_of": ""}
            if operation.endswith("RESOLVE")
            else {"date_from": "2026-12-01", "date_to": "2026-12-15", "limit": "200"}
        ),
    }
    with pytest.raises(EosCanonicalReadError) as exc_info:
        adapter(arguments)
    assert exc_info.value.error_code == "ae.nsl_eos_read.response_invalid"


@pytest.mark.parametrize(
    ("adapter_type", "arguments"),
    (
        (HttpEosCostAllocationVerifyAdapter, {"tenant_id": "VO00"}),
        (HttpEosFxRateResolveAdapter, {"tenant_id": "VO00"}),
        (
            HttpEosFxRateResolveAdapter,
            {
                "tenant_id": "VO00",
                "company_id": "73000000-0000-4000-8000-000000000001",
                "requester_subject_id": "acct-user",
                "purpose": "INVALID",
                "base_currency": "USD",
                "quote_currency": "KRW",
                "desired_rate_date": "2026-12-15",
                "as_of": "",
            },
        ),
        (
            HttpEosFxRateResolveAdapter,
            {
                "tenant_id": "VO00",
                "company_id": "73000000-0000-4000-8000-000000000001",
                "requester_subject_id": "acct-user",
                "purpose": "TRANSACTION_SPOT",
                "base_currency": "USD",
                "quote_currency": "USD",
                "desired_rate_date": "2026-12-15",
                "as_of": "",
            },
        ),
        (
            HttpEosFxRateResolveAdapter,
            {
                "tenant_id": "VO00",
                "company_id": "73000000-0000-4000-8000-000000000001",
                "requester_subject_id": "acct-user",
                "purpose": "TRANSACTION_SPOT",
                "base_currency": "USD",
                "quote_currency": "KRW",
                "desired_rate_date": "",
                "as_of": "",
            },
        ),
        (
            HttpEosFxRateHistoryAdapter,
            {
                "tenant_id": "VO00",
                "company_id": "73000000-0000-4000-8000-000000000001",
                "requester_subject_id": "acct-user",
                "purpose": "TRANSACTION_SPOT",
                "base_currency": "USD",
                "quote_currency": "KRW",
                "date_from": "",
                "date_to": "2026-12-15",
                "limit": "200",
            },
        ),
        (
            HttpEosFxRateHistoryAdapter,
            {
                "tenant_id": "VO00",
                "company_id": "73000000-0000-4000-8000-000000000001",
                "requester_subject_id": "acct-user",
                "purpose": "TRANSACTION_SPOT",
                "base_currency": "USD",
                "quote_currency": "KRW",
                "date_from": "2026-12-16",
                "date_to": "2026-12-15",
                "limit": "200",
            },
        ),
    ),
)
def test_remaining_read_argument_contracts_fail_closed(
    adapter_type: type, arguments: dict
) -> None:
    adapter = adapter_type("https://eos.test", service_token="service-token")
    with pytest.raises(EosCanonicalReadError) as caught:
        adapter(arguments)
    assert caught.value.error_code == "ae.nsl_eos_read.arguments_invalid"


@pytest.mark.parametrize(
    ("adapter_type", "arguments", "payload", "result_key"),
    (
        (
            HttpEosFxRateResolveAdapter,
            {
                "tenant_id": "VO00",
                "company_id": "73000000-0000-4000-8000-000000000001",
                "requester_subject_id": "acct-user",
                "purpose": "TRANSACTION_SPOT",
                "base_currency": "USD",
                "quote_currency": "KRW",
                "desired_rate_date": "2026-12-15",
                "as_of": "2026-12-15T12:00:00Z",
            },
            {
                "schema_version": "eos_fx_rate_resolution.v1",
                "operation": "FINANCE.FX_RATE.RESOLVE",
                "tenant_id": "VO00",
                "company_id": "73000000-0000-4000-8000-000000000001",
                "purpose": "TRANSACTION_SPOT",
                "base_currency": "USD",
                "quote_currency": "KRW",
                "desired_rate_date": "2026-12-15",
            },
            "fx_rate_resolution_json",
        ),
        (
            HttpEosFxRateHistoryAdapter,
            {
                "tenant_id": "VO00",
                "company_id": "73000000-0000-4000-8000-000000000001",
                "requester_subject_id": "acct-user",
                "purpose": "TRANSACTION_SPOT",
                "base_currency": "USD",
                "quote_currency": "KRW",
                "date_from": "2026-12-01",
                "date_to": "2026-12-15",
                "limit": "200",
            },
            {
                "schema_version": "eos_fx_rate_history.v1",
                "operation": "FINANCE.FX_RATE.HISTORY",
                "tenant_id": "VO00",
                "company_id": "73000000-0000-4000-8000-000000000001",
                "purpose": "TRANSACTION_SPOT",
                "base_currency": "USD",
                "quote_currency": "KRW",
                "date_from": "2026-12-01",
                "date_to": "2026-12-15",
                "count": 0,
                "snapshots": [],
            },
            "fx_rate_history_json",
        ),
    ),
)
def test_remaining_fx_reads_accept_owner_hash(
    adapter_type: type, arguments: dict, payload: dict, result_key: str
) -> None:
    admitted = _with_hash(payload)
    adapter = adapter_type(
        "https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, json=admitted)
        ),
    )
    assert json.loads(adapter(arguments)[result_key]) == admitted


def test_allocation_verification_rejects_owner_lineage_drift() -> None:
    payload = _with_hash(
        {
            "schema_version": "eos_cost_allocation_reconciliation.v1",
            "operation": "FINANCE.COST_ALLOCATION.VERIFY",
            "tenant_id": "OTHER",
            "batch": None,
        }
    )
    adapter = HttpEosCostAllocationVerifyAdapter(
        "https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, json=payload)
        ),
    )
    with pytest.raises(EosCanonicalReadError) as caught:
        adapter(
            {
                "tenant_id": "VO00",
                "company_id": "73000000-0000-4000-8000-000000000001",
                "requester_subject_id": "acct-user",
                "batch_id": "73000000-0000-4000-8000-000000000005",
            }
        )
    assert caught.value.error_code == "ae.nsl_eos_read.response_invalid"


def test_new_owner_schemas_are_draft_2020_12_valid() -> None:
    for name in (
        "cost_allocation_reconciliation.v1.schema.json",
        "fx_rate_history.v1.schema.json",
        "fx_rate_resolution.v1.schema.json",
    ):
        schema = json.loads(
            (ROOT / "contracts/schemas/service/nex_eos" / name).read_text(
                encoding="utf-8"
            )
        )
        Draft202012Validator.check_schema(schema)


def test_canonical_deployment_retains_v7_after_governed_write_promotion() -> None:
    from run_product_runtime_deployment_audit import (
        validate_admitted_product_deployment,
    )

    references = validate_admitted_product_deployment(ROOT)
    compose = (ROOT / "deployment/compose/canonical-platform.override.yaml").read_text(
        encoding="utf-8"
    )
    for reference in references.values():
        assert compose.count(reference) == 2
    assert (
        ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v7.json"
    ).is_file()
    assert (ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v8.json").is_file()
