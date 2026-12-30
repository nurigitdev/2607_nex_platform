#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / path)
    for path in (
        "scripts/deployment",
        "services/_shared",
        "services/nex-ae-api",
        "domains/mybee",
    )
]

from build_canonical_platform_ae_runtime_image import (
    M1_ACTIVATION_LOCK,
    M1_ADMISSION_LOCK,
)
from nex_ae_api.product_capabilities import (
    PRODUCT_CAPABILITY_REGISTRY_PATH_ENV,
    load_product_capability_registry,
)
from nex_ae_api.product_runtime_profile import _verify_activation_lock
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

DEFAULT_REPORT = ROOT / "reports/quality/gb2-ca00-s17a-product-runtime.json"
CONTAINER_REPOSITORY = "/app/deployment/product/repository/"


def _reference_path(root: Path, reference: object) -> Path:
    if not isinstance(reference, str) or not reference or Path(reference).is_absolute():
        raise ValueError("deployment reference must be repository-relative")
    path = (root / reference).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(
            "deployment reference is unavailable or escapes the repository"
        )
    return path


def _hashed_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get(
        "content_hash"
    ) != semantic_sha256_hash_ref(
        {key: item for key, item in value.items() if key != "content_hash"}
    ):
        raise ValueError("deployment artifact semantic hash has drifted")
    return value


def current_product_runtime_references(root: Path = ROOT) -> dict[str, str]:
    """Use the image builder's explicit selection, never an inferred newest file."""
    admission_ref = M1_ADMISSION_LOCK.relative_to(ROOT).as_posix()
    activation_ref = M1_ACTIVATION_LOCK.relative_to(ROOT).as_posix()
    admission = _hashed_object(_reference_path(root, admission_ref))
    activation = _hashed_object(_reference_path(root, activation_ref))
    _verify_activation_lock(activation, admission=admission, repository_root=root)
    if activation["runtime_admission_ref"] != admission_ref:
        raise ValueError("active runtime admission reference has drifted")
    registry_ref = activation["product_registry_ref"]
    registry = load_product_capability_registry(
        {PRODUCT_CAPABILITY_REGISTRY_PATH_ENV: str(_reference_path(root, registry_ref))}
    )
    if (
        registry.registry_hash != activation["product_registry_hash"]
        or registry.registry_hash != admission["capability_registry_hash"]
        or registry.registry_id != admission["capability_registry_id"]
        or registry.registry_version != admission["capability_registry_version"]
        or [item.capability_id for item in registry.registrations]
        != admission["runtime_selectable_capabilities"]
    ):
        raise ValueError("active registry differs from its admitted capability set")
    release_ref = activation["signed_release_ref"]
    release = _hashed_object(_reference_path(root, release_ref))
    if release["content_hash"] != activation["signed_release_hash"]:
        raise ValueError("active signed release reference has drifted")
    tool_catalog_ref = release["tool_catalog"]["path"]
    tool_catalog_path = _reference_path(root, tool_catalog_ref)
    if (
        "sha256:" + hashlib.sha256(tool_catalog_path.read_bytes()).hexdigest()
        != release["tool_catalog"]["sha256"]
    ):
        raise ValueError("admitted tool catalog bytes have drifted")
    references = {
        "NEX_AE_PRODUCT_RUNTIME_ADMISSION_PATH": admission_ref,
        "NEX_AE_PRODUCT_RUNTIME_ACTIVATION_PATH": activation_ref,
        "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": registry_ref,
        "NEX_AE_M1_SIGNED_SKILL_LOCK": release_ref,
        "NEX_AE_PRODUCT_TOOL_CATALOG_PATH": tool_catalog_ref,
    }
    compose = yaml.safe_load((root / ACTIVE_DEPLOYMENT_PATHS[0]).read_text())
    worker = compose["services"]["nex-ae-agent-runtime-worker"]["environment"]
    coordinator_key = "NEX_AE_PRODUCT_COORDINATOR_ACTIVATION_PATH"
    coordinator_path = worker[coordinator_key]
    if not isinstance(coordinator_path, str) or not coordinator_path.startswith(
        CONTAINER_REPOSITORY
    ):
        raise ValueError("coordinator reference is outside the packaged repository")
    coordinator_ref = coordinator_path.removeprefix(CONTAINER_REPOSITORY)
    coordinator = _hashed_object(_reference_path(root, coordinator_ref))
    if (
        coordinator["product_capability_registry"]["registry_hash"]
        != registry.registry_hash
    ):
        raise ValueError("coordinator registry binding has drifted")
    rollback_ref = coordinator["rollback_receipt"]["receipt_ref"]
    rollback = _hashed_object(_reference_path(root, rollback_ref))
    if (
        rollback["content_hash"] != coordinator["rollback_receipt"]["receipt_hash"]
        or rollback["product_capability_registry_hash"] != registry.registry_hash
    ):
        raise ValueError("coordinator rollback binding has drifted")
    references[coordinator_key] = coordinator_ref
    references["NEX_AE_PRODUCT_COORDINATOR_ROLLBACK_PATH"] = rollback_ref
    return references


def validate_admitted_product_deployment(root: Path = ROOT) -> dict[str, str]:
    references = current_product_runtime_references(root)
    compose = yaml.safe_load((root / ACTIVE_DEPLOYMENT_PATHS[0]).read_text())
    container = (root / ACTIVE_DEPLOYMENT_PATHS[1]).read_text()
    container_environment: dict[str, str] = {}
    for line in container.replace("\\\n", " ").splitlines():
        instruction, _, operands = line.strip().partition(" ")
        if instruction.upper() == "ENV":
            for assignment in shlex.split(operands, comments=True):
                name, separator, value = assignment.partition("=")
                if not separator:
                    raise ValueError("canonical OCI ENV requires key=value syntax")
                container_environment[name] = value
    for name, reference in references.items():
        expected = CONTAINER_REPOSITORY + reference
        for service in ("nex-ae-api", "nex-ae-agent-runtime-worker"):
            if compose["services"][service]["environment"].get(name) != expected:
                raise ValueError(f"{service} active {name} has drifted")
        if container_environment.get(name) != expected:
            raise ValueError(f"OCI active {name} has drifted")
    return references


def reviewed_cancellation_service_scopes(root: Path = ROOT) -> tuple[str, ...]:
    from build_mybee_w80_ca00za9i4_compatibility import ACTIVATION

    activation = _hashed_object(_reference_path(root, ACTIVATION))
    path = _reference_path(root, activation["admission_ref"])
    if (
        "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
        != activation["admission_sha256"]
    ):
        raise ValueError("reviewed cancellation admission bytes have drifted")
    admission = _hashed_object(path)
    return tuple(admission["signed_service_grants"]["NEX_AE_TO_EOS_SERVICE_TOKEN"])


ACTIVE_DEPLOYMENT_PATHS = (
    "deployment/compose/canonical-platform.override.yaml",
    "deployment/oci/canonical-platform-ae-runtime.Containerfile",
    "scripts/deployment/build_canonical_platform_ae_runtime_image.py",
)
CANONICAL_DEPLOYMENT_ENTRYPOINTS = (
    "scripts/deployment/build_canonical_platform_images.py",
    "scripts/deployment/build_canonical_platform_ae_runtime_image.py",
    "scripts/deployment/check_canonical_platform_compose.py",
    "scripts/deployment/run_canonical_platform_database_guardrails.py",
    "scripts/deployment/run_canonical_platform_external_dependencies.py",
    "scripts/deployment/run_canonical_platform_migrations.py",
    "scripts/deployment/run_canonical_platform_trust_admission.py",
    "scripts/deployment/run_canonical_platform_installed_acceptance.py",
    "scripts/deployment/run_canonical_platform_golden_journey.py",
)
LEGACY_DEPLOYMENT_WRAPPERS = {
    "scripts/deployment/build_p8_demo_images.py": "build_canonical_platform_images",
    "scripts/deployment/build_p8_demo_ae_runtime_image.py": (
        "build_canonical_platform_ae_runtime_image"
    ),
    "scripts/deployment/check_p8_demo_compose.py": ("check_canonical_platform_compose"),
    "scripts/deployment/run_p8_demo_external_dependencies.py": (
        "run_canonical_platform_external_dependencies"
    ),
    "scripts/deployment/run_p8_demo_migrations.py": (
        "run_canonical_platform_migrations"
    ),
    "scripts/deployment/run_p8_demo_trust_admission.py": (
        "run_canonical_platform_trust_admission"
    ),
    "scripts/deployment/run_p8_demo_s10_installed_domain_acceptance.py": (
        "run_canonical_platform_installed_acceptance"
    ),
    "scripts/deployment/run_p8_demo_s11_chairman_golden_journey.py": (
        "run_canonical_platform_golden_journey"
    ),
}
PRODUCT_RUNTIME_PATHS = (
    "services/nex-ae-api/nex_ae_api/agent_runtime_process.py",
    "services/nex-ae-api/nex_ae_api/product_runtime_profile.py",
)


def audit_product_runtime_deployment(root: Path = ROOT) -> dict[str, Any]:
    issues: list[str] = []
    sources = {
        relative: (root / relative).read_text(encoding="utf-8")
        for relative in (
            *ACTIVE_DEPLOYMENT_PATHS,
            *CANONICAL_DEPLOYMENT_ENTRYPOINTS,
            *LEGACY_DEPLOYMENT_WRAPPERS,
            *PRODUCT_RUNTIME_PATHS,
        )
    }
    for relative in ACTIVE_DEPLOYMENT_PATHS:
        source = sources[relative]
        if "nex_ae_api.demo_runtime" in source:
            issues.append(f"active deployment uses Demo runtime: {relative}")
        if "NEX_AE_DEMO_" in source:
            issues.append(f"active deployment uses Demo AE environment: {relative}")
    for relative in PRODUCT_RUNTIME_PATHS:
        source = sources[relative]
        if "nex_ae_api.demo_runtime" in source or "NEX_AE_DEMO_" in source:
            issues.append(f"product runtime depends on Demo boundary: {relative}")
    for relative in CANONICAL_DEPLOYMENT_ENTRYPOINTS:
        if not sources[relative].strip():
            issues.append(f"canonical deployment entrypoint is empty: {relative}")
    for relative, target in LEGACY_DEPLOYMENT_WRAPPERS.items():
        source = sources[relative]
        if f'_TARGET = "{target}"' not in source:
            issues.append(f"legacy deployment wrapper target drift: {relative}")
        if "sys.modules[__name__] = importlib.import_module(_TARGET)" not in source:
            issues.append(f"legacy deployment wrapper is not transparent: {relative}")
    fixture_runtime_tokens = (
        "protected_input",
        "finance_golden_a_activation",
        "authority_profile_path",
        "NEX_AE_FINANCE_GOLDEN_A_AUTHORITY_PROFILE_PATH",
    )
    fixture_runtime_use = any(
        token in sources[relative]
        for relative in PRODUCT_RUNTIME_PATHS
        for token in fixture_runtime_tokens
    )
    if fixture_runtime_use:
        issues.append("product runtime reads protected fixture-like business input")

    compose = yaml.safe_load(
        sources["deployment/compose/canonical-platform.override.yaml"]
    )
    worker = compose["services"]["nex-ae-agent-runtime-worker"]
    expected_command = [
        "python",
        "-m",
        "nex_ae_api.agent_runtime_process",
        "--profile",
        "staging_live",
    ]
    if worker.get("command") != expected_command:
        issues.append("AE worker does not use the canonical product entrypoint")
    worker_environment = worker.get("environment")
    if not isinstance(worker_environment, Mapping):
        issues.append("AE worker environment is unavailable")
    else:
        if str(
            worker_environment.get("NEX_AE_AGENT_WORKER_EXECUTOR_KINDS") or ""
        ).split(",") != [
            "DETERMINISTIC_AGGREGATE",
            "DETERMINISTIC_REPORT",
            "LOCAL_SKILL",
            "P4_CHAT_RAG_COMPATIBILITY",
            "WC_DELEGATE_WORK",
        ]:
            issues.append("AE worker product executor profile is incomplete")
        if (
            str(worker_environment.get("NEX_AE_AGENT_WORKER_LEASE_SECONDS") or "")
            != "600"
        ):
            issues.append("AE worker product lease policy has drifted")

    container = sources["deployment/oci/canonical-platform-ae-runtime.Containerfile"]
    if "COPY --chown=65532:65532 fixtures" in container:
        issues.append("business fixtures are packaged into the product runtime image")
    if "NEX_AE_NSL_BUNDLE_MANIFEST" in container or "golden-a" in container:
        issues.append("historical Golden A bundle remains in active image")

    try:
        validate_admitted_product_deployment(root)
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
        issues.append(f"admitted current product deployment is invalid: {exc}")

    return {
        "schema_version": "gb2_product_runtime_deployment_audit.v1",
        "slice": "GB2-CA00-S17A",
        "status": "PASS" if not issues else "FAIL",
        "issues": issues,
        "entrypoint": "nex_ae_api.agent_runtime_process",
        "executor_profile": "PRODUCT_LOCAL_SKILL_CONTROLLED_WRITE",
        "business_fixture_runtime_use": fixture_runtime_use,
        "business_fixture_allowed_use": "PRE_REQUEST_DATABASE_SEED_ONLY",
        "authoritative_sources": [
            "PRODUCT_CAPABILITY_REGISTRY",
            "AE_POSTGRESQL",
            "OA",
            "WC",
            "EOS",
        ],
        "active_deployment_paths": list(ACTIVE_DEPLOYMENT_PATHS),
        "canonical_deployment_entrypoints": list(CANONICAL_DEPLOYMENT_ENTRYPOINTS),
        "legacy_deployment_wrappers": dict(LEGACY_DEPLOYMENT_WRAPPERS),
        "recorded_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "secret_included": False,
    }


def _write_report(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_text(
        json.dumps(dict(value), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        result = audit_product_runtime_deployment()
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
        result = {
            "schema_version": "gb2_product_runtime_deployment_audit.v1",
            "slice": "GB2-CA00-S17A",
            "status": "FAIL",
            "issues": [str(exc)],
            "secret_included": False,
        }
    _write_report(args.report, result)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
