from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from mybee_ax.integrations import load_m1_signed_skill_release
from nex_ae_api.accounting_allocation_product_coordinator import (
    load_accounting_allocation_coordinator_activation,
)
from nex_ae_api.mybee_m1_skill_runtime import (
    build_mybee_m1_runtime_admission,
    build_mybee_m1_verified_skill_catalog,
)
from nex_ae_api.nsl_eos_read_wave import (
    EosCanonicalReadError,
    HttpEosTemporalProjectGetAdapter,
    HttpEosTemporalProjectListAdapter,
    HttpEosTemporalProjectPnlGetAdapter,
    HttpEosTemporalProjectPnlListAdapter,
)
from nex_ae_api.product_capabilities import load_product_capability_registry
from nex_ae_api.product_coordinator_activation import (
    load_product_coordinator_activation,
)
from nex_ae_api.product_skill_catalog import ProductOperationAdapterContext
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

ROOT = Path(__file__).resolve().parents[1]
SIGNED_RELEASE = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v9.json"
REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v10.json"
)
ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v10.json"
ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v10.json"
ROLLBACK = ROOT / (
    "deployment/locks/ae-mybee-w80-ca00wb7-temporal-read-rollback.v1.json"
)

TEMPORAL_READ = {
    "PROJECT.PROJECT.LIST": HttpEosTemporalProjectListAdapter,
    "PROJECT.PROJECT.GET": HttpEosTemporalProjectGetAdapter,
    "FINANCE.PROJECT_PNL.LIST": HttpEosTemporalProjectPnlListAdapter,
    "FINANCE.PROJECT_PNL.GET": HttpEosTemporalProjectPnlGetAdapter,
}


def _environment() -> dict[str, str]:
    return {
        "NEX_AE_M1_SIGNED_SKILL_LOCK": str(SIGNED_RELEASE),
        "NEX_AE_M1_REPOSITORY_ROOT": str(ROOT),
        "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(REGISTRY),
    }


def _with_hash(value: dict) -> dict:
    value["result_hash"] = semantic_sha256_hash_ref(
        {
            key: item
            for key, item in value.items()
            if key not in {"schema_version", "query_hash"}
        }
    )
    return value


def test_release_registry_activation_and_rollback_are_exactly_bound() -> None:
    release = load_m1_signed_skill_release(SIGNED_RELEASE, repository_root=ROOT)
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    admission = json.loads(ADMISSION.read_text(encoding="utf-8"))
    activation = json.loads(ACTIVATION.read_text(encoding="utf-8"))
    rollback = json.loads(ROLLBACK.read_text(encoding="utf-8"))

    skills = {item.capability_id: item for item in release.skills}
    assert len(skills) == 14
    assert set(TEMPORAL_READ) <= skills.keys()
    assert skills["FINANCE.PROJECT_PNL.GET"].skill_version == "2.0.0"
    assert registry["registry_version"] == 12
    assert build_mybee_m1_runtime_admission(_environment()) == admission
    assert activation["runtime_admission_hash"] == admission["content_hash"]
    assert rollback["removed_capabilities"] == [
        "FINANCE.PROJECT_PNL.LIST",
        "PROJECT.PROJECT.GET",
        "PROJECT.PROJECT.LIST",
    ]
    assert rollback["reverted_capabilities"] == [
        {
            "capability_id": "FINANCE.PROJECT_PNL.GET",
            "from_version": "2.0.0",
            "to_version": "1.0.0",
        }
    ]
    assert admission["remote_provider_required"] is False
    assert admission["database_migration_required"] is False


def test_installed_coordinator_locks_are_rebound_to_temporal_registry() -> None:
    capabilities = load_product_capability_registry(_environment())
    product = load_product_coordinator_activation(
        product_capabilities=capabilities,
        environ={
            "NEX_AE_PRODUCT_COORDINATOR_ACTIVATION_PATH": str(
                ROOT
                / "deployment/locks/ae-mybee-m1-product-coordinator-activation.v10.json"
            ),
            "NEX_AE_PRODUCT_COORDINATOR_ROLLBACK_PATH": str(
                ROOT
                / "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v10.json"
            ),
        },
        repository_root=ROOT,
    )
    allocation = load_accounting_allocation_coordinator_activation(
        product_capabilities=capabilities,
        environ={
            "NEX_AE_ACCOUNTING_ALLOCATION_COORDINATOR_ACTIVATION_PATH": str(
                ROOT / "deployment/locks/"
                "ae-accounting-allocation-product-coordinator-activation.v4.json"
            ),
            "NEX_AE_ACCOUNTING_ALLOCATION_COORDINATOR_ROLLBACK_PATH": str(
                ROOT / "deployment/locks/"
                "ae-accounting-allocation-product-coordinator-rollback.v4.json"
            ),
        },
    )
    assert product.readiness["product_capability_registry_hash"] == (
        capabilities.registry_hash
    )
    assert allocation.activation_lock["product_capability_registry_hash"] == (
        capabilities.registry_hash
    )


@pytest.mark.parametrize(
    ("capability_id", "adapter_type"), sorted(TEMPORAL_READ.items())
)
def test_verified_catalog_selects_exact_temporal_owner_adapter(
    capability_id: str, adapter_type: type
) -> None:
    adapter_set = (
        build_mybee_m1_verified_skill_catalog(_environment())
        .select(capability_id)
        .build_adapters(
            ProductOperationAdapterContext(
                environ={
                    "NEX_EOS_BASE_URL": "https://eos.test",
                    "NEX_AE_TO_EOS_SERVICE_TOKEN": "service-token",
                }
            )
        )
    )
    assert set(adapter_set.tool_handlers) == {capability_id}
    assert isinstance(adapter_set.tool_handlers[capability_id], adapter_type)


@pytest.mark.parametrize(
    ("adapter_type", "arguments", "path", "operation_id", "schema_version", "field"),
    (
        (
            HttpEosTemporalProjectListAdapter,
            {
                "tenant_id": "VO00",
                "requester_subject_id": "employee-1",
                "temporal_selector_json": '{"as_of_date":"2026-12-16"}',
                "limit": 25,
                "cursor": "",
            },
            "/internal/v2/projects:temporal-list",
            "PROJECT.PROJECT.LIST",
            "eos.temporal-project-list.v1",
            "project_list_result_json",
        ),
        (
            HttpEosTemporalProjectGetAdapter,
            {
                "tenant_id": "VO00",
                "requester_subject_id": "employee-1",
                "project_code": "VO00D260001",
                "temporal_selector_json": '{"as_of_date":"2026-12-16"}',
            },
            "/internal/v2/projects:temporal-get",
            "PROJECT.PROJECT.GET",
            "eos.temporal-project-get.v1",
            "project_get_result_json",
        ),
        (
            HttpEosTemporalProjectPnlListAdapter,
            {
                "tenant_id": "VO00",
                "company_id": "73000000-0000-4000-8000-000000000001",
                "requester_subject_id": "employee-1",
                "temporal_selector_json": '{"fiscal_year":2026}',
                "limit": 25,
                "cursor": "",
            },
            "/internal/v2/finance/project-pnl:temporal-list",
            "FINANCE.PROJECT_PNL.LIST",
            "eos.temporal-project-pnl-list.v1",
            "project_pnl_list_result_json",
        ),
        (
            HttpEosTemporalProjectPnlGetAdapter,
            {
                "tenant_id": "VO00",
                "company_id": "73000000-0000-4000-8000-000000000001",
                "requester_subject_id": "employee-1",
                "project_code": "VO00D260001",
                "temporal_selector_json": '{"fiscal_year":2026}',
                "projection_version": "",
            },
            "/internal/v2/finance/project-pnl:temporal-get",
            "FINANCE.PROJECT_PNL.GET",
            "eos.temporal-project-pnl-get.v2",
            "project_pnl_get_result_json",
        ),
    ),
)
def test_temporal_adapters_post_owner_scope_and_preserve_authoritative_result(
    adapter_type: type,
    arguments: dict,
    path: str,
    operation_id: str,
    schema_version: str,
    field: str,
) -> None:
    selector_field = (
        "selector" if operation_id.startswith("PROJECT.") else "applied_selector"
    )
    payload = _with_hash(
        {
            "schema_version": schema_version,
            "operation_id": operation_id,
            selector_field: {"as_of_date": "2026-12-16"},
            "authority": {"fresh": True, "decided_at": "2026-12-16T06:00:00Z"},
            "query_hash": "sha256:" + "1" * 64,
            **(
                {"items": [], "next_cursor": None, "omission_reason_codes": []}
                if operation_id == "PROJECT.PROJECT.LIST"
                else {"items": [], "next_cursor": None}
                if operation_id.endswith(".LIST")
                else {"item": None}
                if operation_id == "PROJECT.PROJECT.GET"
                else {"item": {"project_code": "VO00D260001"}}
            ),
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == path
        assert request.headers["X-NeX-Tenant-Id"] == "VO00"
        assert request.headers["X-NeX-Subject-Id"] == "employee-1"
        assert request.headers.get("X-NeX-Company-Id") == arguments.get("company_id")
        assert request.method == "POST"
        body = json.loads(request.content)
        assert isinstance(body["selector"], dict)
        return httpx.Response(200, json=payload)

    result = adapter_type(
        base_url="https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(handler),
    )(arguments)
    assert json.loads(result[field]) == payload
    assert result["result_hash"] == semantic_sha256_hash_ref(payload)


@pytest.mark.parametrize(
    "arguments",
    (
        {
            "tenant_id": "VO00",
            "requester_subject_id": "employee-1",
            "temporal_selector_json": "[]",
            "limit": 25,
            "cursor": "",
        },
        {
            "tenant_id": "VO00",
            "requester_subject_id": "employee-1",
            "temporal_selector_json": "not-json",
            "limit": 25,
            "cursor": "",
        },
    ),
)
def test_temporal_adapter_fails_closed_for_non_object_selector(arguments: dict) -> None:
    adapter = HttpEosTemporalProjectListAdapter(
        base_url="https://eos.test", service_token="service-token"
    )
    with pytest.raises(EosCanonicalReadError) as exc_info:
        adapter(arguments)
    assert exc_info.value.error_code == "ae.nsl_eos_read.arguments_invalid"


def test_temporal_adapter_admits_hash_bound_empty_owner_response_without_decision() -> (
    None
):
    payload = _with_hash(
        {
            "schema_version": "eos.temporal-project-list.v1",
            "operation_id": "PROJECT.PROJECT.LIST",
            "selector": {},
            "authority": {"fresh": False, "decided_at": None},
            "query_hash": "sha256:" + "2" * 64,
            "items": [],
            "next_cursor": None,
            "omission_reason_codes": [],
        }
    )
    adapter = HttpEosTemporalProjectListAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, json=payload)
        ),
    )
    result = adapter(
        {
            "tenant_id": "VO00",
            "requester_subject_id": "employee-1",
            "temporal_selector_json": "{}",
            "limit": 25,
            "cursor": "",
        }
    )
    assert json.loads(result["project_list_result_json"]) == payload


def test_temporal_adapter_rejects_stale_owner_response_with_items() -> None:
    payload = _with_hash(
        {
            "schema_version": "eos.temporal-project-list.v1",
            "operation_id": "PROJECT.PROJECT.LIST",
            "selector": {},
            "authority": {"fresh": False, "decided_at": None},
            "query_hash": "sha256:" + "2" * 64,
            "items": [{"project_code": "VO00D260001"}],
            "next_cursor": None,
            "omission_reason_codes": [],
        }
    )
    adapter = HttpEosTemporalProjectListAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, json=payload)
        ),
    )
    with pytest.raises(EosCanonicalReadError) as exc_info:
        adapter(
            {
                "tenant_id": "VO00",
                "requester_subject_id": "employee-1",
                "temporal_selector_json": "{}",
                "limit": 25,
                "cursor": "",
            }
        )
    assert exc_info.value.error_code == "ae.nsl_eos_read.response_invalid"


def test_temporal_adapter_rejects_legacy_full_envelope_result_hash() -> None:
    payload = {
        "schema_version": "eos.temporal-project-list.v1",
        "operation_id": "PROJECT.PROJECT.LIST",
        "selector": {},
        "authority": {
            "current_authorization_revision": "sha256:" + "3" * 64,
            "fresh": True,
            "decided_at": "2026-12-16T06:00:00Z",
        },
        "query_hash": "sha256:" + "4" * 64,
        "items": [],
        "next_cursor": None,
        "omission_reason_codes": [],
    }
    payload["result_hash"] = semantic_sha256_hash_ref(payload)
    adapter = HttpEosTemporalProjectListAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, json=payload)
        ),
    )

    with pytest.raises(EosCanonicalReadError) as exc_info:
        adapter(
            {
                "tenant_id": "VO00",
                "requester_subject_id": "employee-1",
                "temporal_selector_json": "{}",
                "limit": 25,
                "cursor": "",
            }
        )

    assert exc_info.value.error_code == "ae.nsl_eos_read.response_invalid"


def test_canonical_deployment_uses_exact_temporal_release_set() -> None:
    compose = (ROOT / "deployment/compose/canonical-platform.override.yaml").read_text(
        encoding="utf-8"
    )
    assert compose.count("ae-mybee-m1-signed-skill-checkpoint.v10.json") == 2
    assert compose.count("ae-mybee-m1-runtime-admission.v11.json") == 2
    assert compose.count("ae-mybee-m1-runtime-activation.v11.json") == 2
    assert compose.count("ae-product-capability-registry.mybee-m1.v11.json") == 2
    assert compose.count("tool_catalog.v8.json") == 2
    assert "ae-mybee-m1-signed-skill-checkpoint.v8.json" not in compose
