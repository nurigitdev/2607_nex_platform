from __future__ import annotations

import json
from pathlib import Path

import build_canonical_platform_ae_runtime_image as canonical_build
import pytest
import yaml
from mybee_ax.integrations import load_m1_signed_skill_release
from nex_ae_api.mybee_m1_skill_runtime import (
    build_mybee_m1_runtime_admission,
    build_mybee_m1_verified_skill_catalog,
)
from nex_ae_api.nsl_eos_read_wave import (
    HttpEosProjectBusinessReadinessAdapter,
    HttpEosProjectPnlGetAdapter,
    HttpEosProjectWorkAssignmentListAdapter,
)
from nex_ae_api.product_skill_catalog import (
    ProductOperationAdapterContext,
    ProductSkillCatalogError,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

ROOT = Path(__file__).resolve().parents[1]
SIGNED_RELEASE = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v6.json"
REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v7.json"
)
ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v7.json"
ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v7.json"
ROLLBACK = ROOT / "deployment/locks/ae-mybee-w80-ca00v4-read-wave-rollback.v1.json"

READ_WAVE = {
    "FINANCE.PROJECT_PNL.GET": HttpEosProjectPnlGetAdapter,
    "PROJECT.BUSINESS_READINESS.GET": HttpEosProjectBusinessReadinessAdapter,
    "PROJECT.WORK_ASSIGNMENT.LIST": HttpEosProjectWorkAssignmentListAdapter,
}


def _environment() -> dict[str, str]:
    return {
        "NEX_AE_M1_SIGNED_SKILL_LOCK": str(SIGNED_RELEASE),
        "NEX_AE_M1_REPOSITORY_ROOT": str(ROOT),
        "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(REGISTRY),
    }


def test_signed_release_admits_exact_first_read_wave() -> None:
    release = load_m1_signed_skill_release(SIGNED_RELEASE, repository_root=ROOT)
    capabilities = {item.capability_id for item in release.skills}

    assert len(capabilities) == 7
    assert set(READ_WAVE) <= capabilities
    assert release.release_id == "nex-mybee-m1-d04-d12-read-wave-checkpoint-v6"


def test_runtime_admission_and_activation_are_hash_bound() -> None:
    admission = json.loads(ADMISSION.read_text(encoding="utf-8"))
    activation = json.loads(ACTIVATION.read_text(encoding="utf-8"))
    rollback = json.loads(ROLLBACK.read_text(encoding="utf-8"))

    assert build_mybee_m1_runtime_admission(_environment()) == admission
    assert set(admission["runtime_selectable_capabilities"]) >= set(READ_WAVE)
    assert admission["remote_provider_required"] is False
    assert activation["runtime_admission_hash"] == admission["content_hash"]
    assert activation["readiness"]["remote_provider_required"] is False
    assert rollback["removed_capabilities"] == sorted(READ_WAVE)
    assert rollback["database_rollback_required"] is False
    for document in (admission, activation, rollback):
        supplied = document["content_hash"]
        unsigned = {
            key: value for key, value in document.items() if key != "content_hash"
        }
        assert supplied == semantic_sha256_hash_ref(unsigned)


@pytest.mark.parametrize(("capability_id", "adapter_type"), sorted(READ_WAVE.items()))
def test_verified_catalog_builds_one_exact_owner_adapter(
    capability_id: str, adapter_type: type
) -> None:
    catalog = build_mybee_m1_verified_skill_catalog(_environment())
    selection = catalog.select(capability_id)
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
    assert adapters.write_port is None
    assert adapters.verification_port is None
    assert adapters.reconciliation_port is None


def test_read_wave_fails_closed_without_owner_service_configuration() -> None:
    catalog = build_mybee_m1_verified_skill_catalog(_environment())

    with pytest.raises(ProductSkillCatalogError) as exc_info:
        catalog.select("FINANCE.PROJECT_PNL.GET").build_adapters(
            ProductOperationAdapterContext(environ={})
        )

    assert exc_info.value.error_code == "PRODUCT_OPERATION_CONFIGURATION_REQUIRED"


def test_canonical_compose_retains_v6_as_history_after_next_promotion() -> None:
    compose = (ROOT / "deployment/compose/canonical-platform.override.yaml").read_text(
        encoding="utf-8"
    )
    activation = json.loads(canonical_build.M1_ACTIVATION_LOCK.read_text())
    assert activation["content_hash"] == semantic_sha256_hash_ref(
        {key: value for key, value in activation.items() if key != "content_hash"}
    )
    admission = json.loads((ROOT / activation["runtime_admission_ref"]).read_text())
    assert activation["runtime_admission_hash"] == admission["content_hash"]
    assert admission["content_hash"] == semantic_sha256_hash_ref(
        {key: value for key, value in admission.items() if key != "content_hash"}
    )
    services = yaml.safe_load(compose)["services"]
    for service_id in ("nex-ae-api", "nex-ae-agent-runtime-worker"):
        environment = services[service_id]["environment"]
        for variable, reference in (
            ("NEX_AE_M1_SIGNED_SKILL_LOCK", activation["signed_release_ref"]),
            (
                "NEX_AE_PRODUCT_RUNTIME_ADMISSION_PATH",
                activation["runtime_admission_ref"],
            ),
            (
                "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH",
                activation["product_registry_ref"],
            ),
        ):
            assert (ROOT / reference).is_file()
            assert (
                environment[variable]
                == "/app/deployment/product/repository/" + reference
            )
    assert "ae-mybee-m1-signed-skill-checkpoint.v6.json" not in compose
    assert SIGNED_RELEASE.is_file()
    assert ADMISSION.is_file()
    assert ACTIVATION.is_file()


def test_runtime_release_is_reproducible_without_signing_material() -> None:
    # Runtime admission contains no private signing material and is rebuilt directly
    # from the checked-in signed release and capability registry.
    assert build_mybee_m1_runtime_admission(_environment()) == json.loads(
        ADMISSION.read_text(encoding="utf-8")
    )
