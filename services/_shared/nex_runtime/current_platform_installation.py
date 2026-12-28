from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from .current_topology_closure import (
    build_current_topology_closure,
)
from .deployment_artifacts import build_current_deployment_artifact_catalog
from .deployment_entrypoints import build_current_packaged_runtime_manifest

CURRENT_PLATFORM_INSTALLATION_SCHEMA_VERSION = "gb2_current_platform_installation.v1"
CURRENT_COMPOSE_PATHS = (
    "deployment/compose/s143-staging.compose.yaml",
    "deployment/compose/s146-object-storage.override.yaml",
    "deployment/compose/p9-wa.override.yaml",
    "deployment/compose/canonical-platform.override.yaml",
)
CURRENT_JOURNEY_PROCESS_TO_SERVICE = {
    "nex-oa-api": "nex-oa",
    "nex-mo-api": "nex-mo",
    "nex-ae-api": "nex-ae-api",
    "nex-wc-api": "nex-wc",
    "nex-eos-api": "nex-eos",
    "nex-ae-web": "nex-ae-web",
    "nex-ae-agent-runtime-worker": "nex-ae-agent-runtime-worker",
    "nex-wc-assignment-dispatch-worker": "nex-wc-assignment-dispatch-worker",
    "nex-wc-event-delivery-worker": "nex-wc-event-delivery-worker",
    "nex-eos-outbox-publisher": "nex-eos-outbox-publisher",
}
CURRENT_ADDITIVE_PROCESS_TO_SERVICE = {
    "nex-wa-api": "nex-wa",
    "nex-wa-evidence-consumer": "nex-wa-evidence-consumer",
    "nex-hr-api": "nex-hr",
}
CURRENT_JOURNEY_WORKERS = {
    "nex-ae-agent-runtime-worker": (
        "nex-ae-api",
        "ae-product-agent-runtime-1",
        "ae.agent_runtime.worker",
    ),
    "nex-wc-assignment-dispatch-worker": (
        "nex-wc",
        "wc-assignment-dispatch-worker-1",
        "wc.assignment.dispatch.worker",
    ),
    "nex-wc-event-delivery-worker": (
        "nex-wc",
        "wc-event-delivery-worker-1",
        "wc.event_delivery.worker",
    ),
    "nex-eos-outbox-publisher": (
        "nex-eos",
        "eos-outbox-publisher-1",
        "eos.outbox.publisher",
    ),
}


class CurrentPlatformInstallationError(ValueError):
    pass


def admit_current_platform_installation(root: Path) -> dict[str, Any]:
    """Admit the installed journey against current, not Demo, topology APIs."""

    closure = build_current_topology_closure(
        root,
        python_executable="python",
    )
    manifest = build_current_packaged_runtime_manifest(
        "local_mock",
        environ={},
        python_executable="python",
    )
    catalog = build_current_deployment_artifact_catalog()
    process_by_id = {item.process_id: item for item in manifest.processes}
    services, digests = _merged_compose_services(root)

    required_processes = {
        **CURRENT_JOURNEY_PROCESS_TO_SERVICE,
        **CURRENT_ADDITIVE_PROCESS_TO_SERVICE,
    }
    checks = {
        "current_topology_closed": closure["status"] == "PASS",
        "ten_artifacts_exact": len(catalog.artifacts) == 10,
        "twenty_two_processes_exact": len(process_by_id) == 22,
        "current_process_binding_exact": {
            item.process_id for item in catalog.process_bindings
        }
        == set(process_by_id),
        "journey_processes_installed": set(
            CURRENT_JOURNEY_PROCESS_TO_SERVICE.values()
        ).issubset(services),
        "additive_owner_processes_installed": set(
            CURRENT_ADDITIVE_PROCESS_TO_SERVICE.values()
        ).issubset(services),
        "packaged_commands_aligned": all(
            _compose_command_matches(
                process_by_id[process_id].command,
                services[service_id].get("command"),
            )
            for process_id, service_id in required_processes.items()
        ),
        "product_runtime_commands_only": all(
            "demo_runtime"
            not in json.dumps(services[service_id].get("command") or (), sort_keys=True)
            for service_id in required_processes.values()
        ),
        "product_ae_worker_profile": _product_ae_worker_profile(
            services["nex-ae-agent-runtime-worker"]
        ),
        "product_wc_assignment_dispatch_profile": (
            _product_wc_assignment_dispatch_profile(
                services.get("nex-wc-assignment-dispatch-worker")
            )
        ),
        "product_ae_image_contract_not_overridden": (
            _product_ae_image_contract_not_overridden(services["nex-ae-api"])
        ),
        "canonical_environment_contract": _canonical_environment_contract(
            services,
            root=root,
        ),
        "canonical_dependency_boundaries_present": all(
            (root / path).is_file()
            for path in (
                "services/_shared/nex_runtime/openbao_provisioning.py",
                "services/_shared/nex_runtime/object_storage_provisioning.py",
                "services/nex-mo/nex_mo/model_provider_admission.py",
            )
        ),
    }
    issues = tuple(name for name, passed in checks.items() if not passed)
    if issues:
        raise CurrentPlatformInstallationError(
            "current Platform installation admission failed: " + ",".join(issues)
        )
    return {
        "schema_version": CURRENT_PLATFORM_INSTALLATION_SCHEMA_VERSION,
        "status": "ADMITTED",
        "artifact_count": len(catalog.artifacts),
        "process_count": len(process_by_id),
        "journey_process_count": len(CURRENT_JOURNEY_PROCESS_TO_SERVICE),
        "additive_process_count": len(CURRENT_ADDITIVE_PROCESS_TO_SERVICE),
        "compose_layer_count": len(CURRENT_COMPOSE_PATHS),
        "compose_source_digests": digests,
        "checks": checks,
        "p8_demo_process_manifest_used": False,
        "manual_component_composition": False,
        "runtime_transition_fixture": False,
        "secret_included": False,
    }


def _merged_compose_services(root: Path) -> tuple[dict[str, Any], dict[str, str]]:
    services: dict[str, Any] = {}
    digests: dict[str, str] = {}
    for relative in CURRENT_COMPOSE_PATHS:
        path = root / relative
        try:
            text = path.read_text(encoding="utf-8")
            payload = yaml.safe_load(text)
        except (OSError, yaml.YAMLError) as exc:
            raise CurrentPlatformInstallationError(
                f"current Compose source is unavailable: {relative}"
            ) from exc
        if not isinstance(payload, Mapping) or not isinstance(
            payload.get("services"), Mapping
        ):
            raise CurrentPlatformInstallationError(
                f"current Compose services are invalid: {relative}"
            )
        for service_id, service in payload["services"].items():
            previous = services.get(str(service_id), {})
            services[str(service_id)] = _deep_merge(previous, service)
        from .semantic_hashes import sha256_text

        digests[relative] = f"sha256:{sha256_text(text)}"
    return services, digests


def _deep_merge(base: object, overlay: object) -> object:
    if not isinstance(base, Mapping) or not isinstance(overlay, Mapping):
        return overlay
    merged = dict(base)
    for key, value in overlay.items():
        merged[key] = _deep_merge(merged.get(key), value)
    return merged


def _compose_command_matches(packaged: tuple[str, ...], compose: object) -> bool:
    if packaged[:2] == ("npm", "start") and compose is None:
        return True
    if not isinstance(compose, list) or not all(
        isinstance(item, str) for item in compose
    ):
        return False
    observed = tuple(compose)
    if len(packaged) >= 4 and packaged[1:3] == ("-m", "uvicorn"):
        return len(observed) >= 4 and observed[1:4] == packaged[1:4]
    if packaged[:2] == ("npm", "start"):
        return observed[:2] == packaged[:2]
    if "--profile" in packaged and "--profile" in observed:
        packaged = packaged[: packaged.index("--profile")]
        observed = observed[: observed.index("--profile")]
    return observed == packaged


def _product_ae_worker_profile(service: Mapping[str, Any]) -> bool:
    command = tuple(service.get("command") or ())
    environment = service.get("environment")
    serialized = json.dumps(service, sort_keys=True)
    return (
        command[:3] == ("python", "-m", "nex_ae_api.agent_runtime_process")
        and command[-2:] == ("--profile", "staging_live")
        and isinstance(environment, Mapping)
        and "LOCAL_SKILL"
        in str(environment.get("NEX_AE_AGENT_WORKER_EXECUTOR_KINDS") or "")
        and "NEX_AE_DEMO_" not in serialized
        and "nex_ae_api.demo_runtime" not in serialized
    )


def _product_wc_assignment_dispatch_profile(service: object) -> bool:
    if not isinstance(service, Mapping):
        return False
    command = tuple(service.get("command") or ())
    entrypoint = tuple(service.get("entrypoint") or ())
    environment = service.get("environment")
    dependencies = service.get("depends_on")
    healthcheck = service.get("healthcheck")
    serialized = json.dumps(service, sort_keys=True).lower()
    required_dependencies = {"openbao", "nex-wc", "nex-ae-api", "nex-oa"}
    return (
        command
        == (
            "python",
            "-m",
            "nex_wc.assignment_dispatch_process",
            "--profile",
            "staging_live",
        )
        and entrypoint
        == (
            "python",
            "-m",
            "nex_runtime.production_container_bootstrap",
            "--owner",
            "nex-wc",
            "--",
        )
        and service.get("restart") == "unless-stopped"
        and service.get("read_only") is True
        and "ports" not in service
        and isinstance(healthcheck, Mapping)
        and tuple(healthcheck.get("test") or ())
        == ("CMD", "python", "-c", "import os; os.kill(1, 0)")
        and "ALL" in tuple(service.get("cap_drop") or ())
        and "no-new-privileges:true" in tuple(service.get("security_opt") or ())
        and isinstance(environment, Mapping)
        and environment.get("NEX_DEPLOYMENT_BOUNDARY") == "CANONICAL_PLATFORM"
        and environment.get("NEX_WC_ASSIGNMENT_DISPATCH_WORKER_ID")
        == "wc-assignment-dispatch-worker-1"
        and isinstance(dependencies, Mapping)
        and required_dependencies.issubset(dependencies)
        and all(
            isinstance(dependencies[name], Mapping)
            and dependencies[name].get("condition") == "service_healthy"
            for name in required_dependencies
        )
        and not any(
            marker in serialized
            for marker in ("demo", "fixture", "nex_p8_demo", "p8_demo", "m1_")
        )
    )


def _product_ae_image_contract_not_overridden(service: Mapping[str, Any]) -> bool:
    environment = service.get("environment")
    if not isinstance(environment, Mapping):
        return False
    return (
        "NEX_AE_FINANCE_GOLDEN_A_AUTHORITY_PROFILE_PATH" not in environment
        and "NEX_AE_PRODUCT_CAPABILITY_RETIREMENT_PATH" not in environment
        and "NEX_AE_NSL_BUNDLE_MANIFEST" not in environment
        and "NEX_AE_NSL_SKILL_ROOT" not in environment
        and environment.get("NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH")
        == (
            "/app/deployment/product/repository/deployment/environments/"
            "ae-product-capability-registry.mybee-m1.v16.json"
        )
    )


def _canonical_environment_contract(
    services: Mapping[str, Any],
    *,
    root: Path,
) -> bool:
    overlay = (root / "deployment/compose/canonical-platform.override.yaml").read_text(
        encoding="utf-8"
    )
    if "NEX_P8_DEMO_" in overlay or "p8_demo_" in overlay:
        return False
    required_names = (
        "NEX_SERVICE_TOKEN_BOOTSTRAP_PROFILE",
        "NEX_STARTUP_SERVICE_TOKEN_BOOTSTRAP",
        "NEX_CANONICAL_PLATFORM_SECRET_VERSION",
        "NEX_SERVICE_CREDENTIAL_ID_REF",
        "NEX_SERVICE_CLIENT_SECRET_REF",
    )
    if not all(name in overlay for name in required_names):
        return False
    runtime_services = (
        "nex-oa",
        "nex-ag",
        "nex-ae-api",
        "nex-cx",
        "nex-mo",
        "nex-wc",
        "nex-eos",
        "nex-wa",
        "nex-hr",
        "nex-ae-agent-runtime-worker",
        "nex-wc-assignment-dispatch-worker",
        "nex-wc-event-delivery-worker",
        "nex-eos-outbox-publisher",
        "nex-wa-evidence-consumer",
    )
    return all(
        isinstance(services.get(service_id), Mapping)
        and isinstance(services[service_id].get("environment"), Mapping)
        and services[service_id]["environment"].get("NEX_DEPLOYMENT_BOUNDARY")
        == "CANONICAL_PLATFORM"
        for service_id in runtime_services
    )
