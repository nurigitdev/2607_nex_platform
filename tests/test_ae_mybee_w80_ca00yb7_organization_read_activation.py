from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
import yaml
from mybee_ax.integrations import load_m1_signed_skill_release
from mybee_read_admission_history import historical_read_repository  # noqa: F401
from nex_ae_api.mybee_m1_skill_runtime import (
    build_mybee_m1_runtime_admission,
    build_mybee_m1_verified_skill_catalog,
)
from nex_ae_api.nsl_eos_read_wave import (
    EosCanonicalReadError,
    HttpEosOrganizationResourceReadAdapter,
    HttpEosTemporalProjectListAdapter,
)
from nex_ae_api.product_skill_catalog import ProductOperationAdapterContext
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_BUILDER = (
    ROOT / "scripts/quality/build_mybee_w80_ca00yb7_organization_read_artifacts.py"
)
RELEASE_BUILDER = (
    ROOT / "scripts/quality/build_mybee_w80_ca00yb7_organization_read_release.py"
)
ARTIFACT_ADMISSION = ROOT / (
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v1.json"
)
SIGNED_RELEASE = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v10.json"
REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v11.json"
)
ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v11.json"
ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v11.json"
ROLLBACK = ROOT / (
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-rollback.v1.json"
)

ORGANIZATION_READ_VERSIONS = {
    "PROJECT.PROJECT.LIST": "3.0.0",
    "PROJECT.PROJECT.GET": "3.0.0",
    "BUSINESS.PROPOSAL.LIST": "2.0.0",
    "BUSINESS.PROPOSAL.GET": "2.0.0",
    "FINANCE.VOUCHER.LIST": "1.0.0",
    "FINANCE.VOUCHER.GET": "1.0.0",
    "FINANCE.PROJECT_PNL.LIST": "2.0.0",
    "FINANCE.PROJECT_PNL.GET": "3.0.0",
}


def _json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def _environment() -> dict[str, str]:
    return {
        "NEX_AE_M1_SIGNED_SKILL_LOCK": str(SIGNED_RELEASE),
        "NEX_AE_M1_REPOSITORY_ROOT": str(ROOT),
        "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(REGISTRY),
    }


def _organization_result(*, operation_id: str, schema_version: str, item: bool) -> dict:
    payload = {
        "schema_version": schema_version,
        "operation_id": operation_id,
        "scope_mode": "LED_ORGANIZATION",
        "organization_scope": {
            "root_org_unit_id": "org-1",
            "roster_time_mode": "CURRENT",
        },
        "authority": {
            "fresh": True,
            "decided_at": "2026-12-20T00:30:00Z",
        },
        "query_hash": "sha256:" + "1" * 64,
        **({"item": {"resource_no": "VO00-1"}} if item else {"items": []}),
    }
    result = {
        key: value
        for key, value in payload.items()
        if key not in {"schema_version", "query_hash", "result_hash"}
    }
    payload["result_hash"] = semantic_sha256_hash_ref(result)
    return payload


def test_artifact_and_release_builders_are_reproducible(request) -> None:
    historical_root = request.getfixturevalue("historical_read_repository")
    historical = subprocess.run([sys.executable, str(ARTIFACT_BUILDER)], cwd=ROOT, check=False, capture_output=True, text=True)
    assert historical.returncode == 1
    assert historical.stdout.strip() == "mybee_w80_ca00yb7_organization_read_artifacts=drift openapi"
    for builder, marker in (
        (historical_root / "scripts/quality/build_mybee_w80_ca00za9cc_read_admission.py", "mybee_w80_ca00za9cc_read_admission=pass"),
        (historical_root / RELEASE_BUILDER.relative_to(ROOT), "mybee_w80_ca00yb7_organization_read_release=pass"),
    ):
        completed = subprocess.run(
            [sys.executable, str(builder)],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr
        assert marker in completed.stdout


def test_signed_release_registry_and_runtime_admission_are_exactly_bound() -> None:
    artifact = _json(ARTIFACT_ADMISSION)
    release = load_m1_signed_skill_release(SIGNED_RELEASE, repository_root=ROOT)
    registry = _json(REGISTRY)
    admission = _json(ADMISSION)
    activation = _json(ACTIVATION)
    skills = {item.capability_id: item for item in release.skills}

    assert len(skills) == 18
    assert registry["registry_version"] == 13
    assert {
        item["canonical_operation_id"]: item["skill_version"]
        for item in artifact["operations"]
    } == ORGANIZATION_READ_VERSIONS
    assert {
        capability_id: skills[capability_id].skill_version
        for capability_id in ORGANIZATION_READ_VERSIONS
    } == ORGANIZATION_READ_VERSIONS
    assert build_mybee_m1_runtime_admission(_environment()) == admission
    assert activation["runtime_admission_hash"] == admission["content_hash"]
    assert activation["signed_release_hash"] == release.content_hash
    assert activation["product_registry_hash"] == registry["registry_hash"]
    assert admission["remote_provider_required"] is False
    assert admission["database_migration_required"] is False


@pytest.mark.parametrize("capability_id", sorted(ORGANIZATION_READ_VERSIONS))
def test_verified_catalog_selects_each_organization_read(capability_id: str) -> None:
    selection = build_mybee_m1_verified_skill_catalog(_environment()).select(
        capability_id
    )
    adapter_set = selection.build_adapters(
        ProductOperationAdapterContext(
            environ={
                "NEX_EOS_BASE_URL": "https://eos.test",
                "NEX_AE_TO_EOS_SERVICE_TOKEN": "service-token",
            }
        )
    )
    assert set(adapter_set.tool_handlers) == {capability_id}


@pytest.mark.parametrize(
    ("operation_id", "path", "schema_version", "identity_field", "output_field"),
    (
        (
            "BUSINESS.PROPOSAL.LIST",
            "/internal/v2/business-proposals:temporal-list",
            "eos.organization-proposal-list.v1",
            None,
            "proposal_list_result_json",
        ),
        (
            "BUSINESS.PROPOSAL.GET",
            "/internal/v2/business-proposals:temporal-get",
            "eos.organization-proposal-get.v1",
            "proposal_no",
            "proposal_get_result_json",
        ),
        (
            "FINANCE.VOUCHER.LIST",
            "/internal/v2/vouchers:temporal-list",
            "eos.organization-voucher-list.v1",
            None,
            "voucher_list_result_json",
        ),
        (
            "FINANCE.VOUCHER.GET",
            "/internal/v2/vouchers:temporal-get",
            "eos.organization-voucher-get.v1",
            "voucher_no",
            "voucher_get_result_json",
        ),
    ),
)
def test_organization_resource_adapter_posts_exact_owner_contract(
    operation_id: str,
    path: str,
    schema_version: str,
    identity_field: str | None,
    output_field: str,
) -> None:
    response = _organization_result(
        operation_id=operation_id,
        schema_version=schema_version,
        item=identity_field is not None,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == path
        assert request.headers["X-NeX-Tenant-Id"] == "VO00"
        assert request.headers["X-NeX-Subject-Id"] == "leader-1"
        body = json.loads(request.content)
        assert body["resource_selector"] == {"submitted_from": "2026-01-01"}
        assert body["organization_scope"] == {
            "scope_mode": "LED_ORGANIZATION",
            "root_org_unit_id": "org-1",
            "roster_time_mode": "CURRENT",
        }
        if identity_field is None:
            assert body["limit"] == 50
            assert body["cursor"] is None
        else:
            assert body[identity_field] == "VO00-1"
        return httpx.Response(200, json=response)

    arguments = {
        "tenant_id": "VO00",
        "requester_subject_id": "leader-1",
        "resource_selector_json": '{"submitted_from":"2026-01-01"}',
        "organization_scope_json": (
            '{"scope_mode":"LED_ORGANIZATION","root_org_unit_id":"org-1",'
            '"roster_time_mode":"CURRENT"}'
        ),
    }
    if identity_field is None:
        arguments.update({"limit": 50, "cursor": ""})
    else:
        arguments[identity_field] = "VO00-1"
    adapter = HttpEosOrganizationResourceReadAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        operation_id=operation_id,
        path=path,
        schema_version=schema_version,
        output_field=output_field,
        identity_field=identity_field,
        transport=httpx.MockTransport(handler),
    )

    result = adapter(arguments)

    assert json.loads(result[output_field]) == response
    assert result["result_hash"] == semantic_sha256_hash_ref(response)


def test_project_adapter_supports_organization_selector_without_breaking_legacy() -> (
    None
):
    response = _organization_result(
        operation_id="PROJECT.PROJECT.LIST",
        schema_version="eos.organization-project-list.v1",
        item=False,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["selector"] == {"as_of_date": "2026-12-20"}
        assert body["organization_scope"]["root_org_unit_id"] == "org-1"
        return httpx.Response(200, json=response)

    adapter = HttpEosTemporalProjectListAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(handler),
    )
    result = adapter(
        {
            "tenant_id": "VO00",
            "requester_subject_id": "leader-1",
            "temporal_selector_json": '{"as_of_date":"2026-12-20"}',
            "organization_scope_json": (
                '{"scope_mode":"LED_ORGANIZATION","root_org_unit_id":"org-1"}'
            ),
            "limit": 50,
            "cursor": "",
        }
    )
    assert json.loads(result["project_list_result_json"]) == response


def test_organization_adapter_rejects_stale_or_tampered_owner_result() -> None:
    response = _organization_result(
        operation_id="FINANCE.VOUCHER.LIST",
        schema_version="eos.organization-voucher-list.v1",
        item=False,
    )
    response["authority"]["fresh"] = False
    adapter = HttpEosOrganizationResourceReadAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        operation_id="FINANCE.VOUCHER.LIST",
        path="/internal/v2/vouchers:temporal-list",
        schema_version="eos.organization-voucher-list.v1",
        output_field="voucher_list_result_json",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, json=response)
        ),
    )
    with pytest.raises(EosCanonicalReadError) as exc_info:
        adapter(
            {
                "tenant_id": "VO00",
                "requester_subject_id": "leader-1",
                "resource_selector_json": "{}",
                "organization_scope_json": '{"scope_mode":"LED_ORGANIZATION"}',
                "limit": 25,
                "cursor": "",
            }
        )
    assert exc_info.value.error_code == "ae.nsl_eos_read.response_invalid"


def test_openapi_and_rollback_preserve_the_product_boundary() -> None:
    spec = yaml.safe_load((ROOT / "contracts/openapi/nex-eos.openapi.yaml").read_text())
    for path in (
        "/internal/v2/business-proposals:temporal-list",
        "/internal/v2/business-proposals:temporal-get",
        "/internal/v2/vouchers:temporal-list",
        "/internal/v2/vouchers:temporal-get",
    ):
        assert spec["paths"][path]["post"]["x-nex-side-effect-free"] is True
    rollback = _json(ROLLBACK)
    assert rollback["removed_capabilities"] == [
        "BUSINESS.PROPOSAL.GET",
        "BUSINESS.PROPOSAL.LIST",
        "FINANCE.VOUCHER.GET",
        "FINANCE.VOUCHER.LIST",
    ]
    assert rollback["reverted_capabilities"] == [
        {
            "capability_id": "PROJECT.PROJECT.LIST",
            "from_version": "3.0.0",
            "to_version": "2.0.0",
        },
        {
            "capability_id": "PROJECT.PROJECT.GET",
            "from_version": "3.0.0",
            "to_version": "2.0.0",
        },
        {
            "capability_id": "FINANCE.PROJECT_PNL.LIST",
            "from_version": "2.0.0",
            "to_version": "1.0.0",
        },
        {
            "capability_id": "FINANCE.PROJECT_PNL.GET",
            "from_version": "3.0.0",
            "to_version": "2.0.0",
        },
    ]


def test_canonical_deployment_uses_exact_organization_read_release_set() -> None:
    compose = (ROOT / "deployment/compose/canonical-platform.override.yaml").read_text(
        encoding="utf-8"
    )
    assert compose.count("ae-mybee-m1-signed-skill-checkpoint.v12.json") == 2
    assert compose.count("ae-mybee-m1-runtime-admission.v13.json") == 2
    assert compose.count("ae-mybee-m1-runtime-activation.v13.json") == 2
    assert compose.count("ae-product-capability-registry.mybee-m1.v13.json") == 2
    assert compose.count("tool_catalog.v8.json") == 2
