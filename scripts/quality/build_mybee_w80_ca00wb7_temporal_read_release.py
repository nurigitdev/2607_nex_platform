#!/usr/bin/env python3
"""Build the immutable temporal Project/P&L READ release and runtime locks."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "services/_shared"),
    str(ROOT / "services/nex-ae-api"),
    str(ROOT / "domains/mybee"),
]

from nex_ae_api.accounting_allocation_product_coordinator import (
    build_accounting_allocation_activation_documents,
)
from nex_ae_api.mybee_m1_skill_runtime import build_mybee_m1_runtime_admission
from nex_ae_api.product_capabilities import load_product_capability_registry
from nex_ae_api.product_coordinator_activation import (
    build_product_coordinator_activation_documents,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

BASE_LOCK = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v8.json"
BASE_REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v9.json"
)
ARTIFACT_ADMISSION = ROOT / (
    "deployment/locks/ae-mybee-w80-ca00wb-temporal-read-artifact-admission.v1.json"
)
SIGNED_RELEASE = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v9.json"
REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v10.json"
)
PREVIOUS_ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v9.json"
PREVIOUS_ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v9.json"
ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v10.json"
ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v10.json"
ROLLBACK = ROOT / (
    "deployment/locks/ae-mybee-w80-ca00wb7-temporal-read-rollback.v1.json"
)
COORDINATOR_ACTIVATION = ROOT / (
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v10.json"
)
COORDINATOR_ROLLBACK = ROOT / (
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v10.json"
)
ALLOCATION_ACTIVATION = ROOT / (
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v4.json"
)
ALLOCATION_ROLLBACK = ROOT / (
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v4.json"
)

RELEASE_ID = "nex-mybee-w80-ca00wb-temporal-read-checkpoint-v9"
BUNDLE_REF = "deployment-lock://ae-mybee-m1-signed-skill-checkpoint.v9"
RELEASE_VERSION = 9
ADMITTED_AT = "2026-12-16T06:00:00Z"
DECISION_ID = "W80-CA00W-B.7-TEMPORAL-READ-ACTIVATION"
ROLLBACK_ID = "W80-CA00W-B.7-TEMPORAL-READ-ROLLBACK"
STATUS_LABEL = "mybee_w80_ca00wb7_temporal_read_release"
COORDINATOR_RELEASE_VERSION = 10

TEMPORAL_CAPABILITIES = frozenset(
    {
        "PROJECT.PROJECT.LIST",
        "PROJECT.PROJECT.GET",
        "FINANCE.PROJECT_PNL.LIST",
        "FINANCE.PROJECT_PNL.GET",
    }
)
NEW_CAPABILITIES = frozenset(
    {
        "PROJECT.PROJECT.LIST",
        "PROJECT.PROJECT.GET",
        "FINANCE.PROJECT_PNL.LIST",
    }
)
REVERTED_CAPABILITIES = (
    {
        "capability_id": "FINANCE.PROJECT_PNL.GET",
        "from_version": "2.0.0",
        "to_version": "1.0.0",
    },
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    _require_admission_not_in_future(ADMITTED_AT)

    artifact_admission = _json(ARTIFACT_ADMISSION)
    registry = _registry(artifact_admission)
    release = _release(artifact_admission, registry)
    initial = {REGISTRY: registry, SIGNED_RELEASE: release}
    if args.write:
        _write(initial)
    elif _drift(initial):
        return 1

    admission = build_mybee_m1_runtime_admission(
        {
            "NEX_AE_M1_SIGNED_SKILL_LOCK": str(SIGNED_RELEASE),
            "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(REGISTRY),
        }
    )
    rollback = _rollback()
    activation = _activation(admission, rollback)
    capabilities = load_product_capability_registry(
        {"NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(REGISTRY)}
    )
    coordinator_activation, coordinator_rollback = (
        build_product_coordinator_activation_documents(
            product_capabilities=capabilities,
            repository_root=ROOT,
            release_version=COORDINATOR_RELEASE_VERSION,
        )
    )
    allocation_activation, allocation_rollback = (
        build_accounting_allocation_activation_documents(
            product_capabilities=capabilities
        )
    )
    runtime = {
        ADMISSION: admission,
        ROLLBACK: rollback,
        ACTIVATION: activation,
        COORDINATOR_ACTIVATION: coordinator_activation,
        COORDINATOR_ROLLBACK: coordinator_rollback,
        ALLOCATION_ACTIVATION: allocation_activation,
        ALLOCATION_ROLLBACK: allocation_rollback,
    }
    if args.write:
        _write(runtime)
    elif _drift(runtime):
        return 1

    print(
        STATUS_LABEL
        + "=pass "
        + f"mode={'write' if args.write else 'check'} "
        + f"capabilities={len(admission['runtime_selectable_capabilities'])} "
        + f"release_hash={release['content_hash']} "
        + f"activation_hash={activation['content_hash']}"
    )
    return 0


def _require_admission_not_in_future(value: str) -> None:
    admitted_at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if admitted_at > datetime.now(UTC):
        raise ValueError("Runtime release timestamp must not be in the future.")


def _registry(admission: dict[str, object]) -> dict[str, object]:
    previous = _json(BASE_REGISTRY)
    registrations = [
        deepcopy(item)
        for item in previous["registrations"]
        if item["capability"]["capability_id"] not in TEMPORAL_CAPABILITIES
    ]
    for item in registrations:
        artifact = item["skill_artifact"]
        artifact["bundle_manifest_ref"] = BUNDLE_REF
        artifact["bundle_id"] = RELEASE_ID
        item["registration_hash"] = semantic_sha256_hash_ref(
            {"capability": item["capability"], "skill_artifact": artifact}
        )
    for operation in admission["operations"]:
        capability_id = operation["canonical_operation_id"]
        capability = {
            "capability_id": capability_id,
            "capability_version": operation["skill_version"],
            "status": "ACTIVE",
            "allowed_logical_step_types": ["LOCAL_CAPABILITY"],
            "executable_step_type": "LOCAL_SKILL",
            "executor_kind": "LOCAL_SKILL",
            "input_contract_ref": operation["request_schema"]["path"],
            "output_contract_ref": operation["response_schema"]["path"],
            "operation_semantics": "READ",
            "local_skill_binding": {
                "skill_id": operation["skill_id"],
                "exact_skill_version": operation["skill_version"],
                "skill_semantic_hash": operation["semantic_hash"],
                "runtime_contract_ref": "contract://nex/nsl/read-runtime/v0.2",
                "trust_policy_id": _trust_policy_id(capability_id),
                "backend_profile": "NSL_V02_IN_PROCESS",
                "package_requirement": "SIGNED_TRUSTED_ACTIVE",
                "capability_id": capability_id,
            },
        }
        artifact = {
            "bundle_manifest_ref": BUNDLE_REF,
            "bundle_id": RELEASE_ID,
            "skill_id": operation["skill_id"],
            "exact_skill_version": operation["skill_version"],
            "skill_semantic_hash": operation["semantic_hash"],
        }
        registration = {"capability": capability, "skill_artifact": artifact}
        registration["registration_hash"] = semantic_sha256_hash_ref(registration)
        registrations.append(registration)
    registrations.sort(key=lambda item: item["capability"]["capability_id"])
    result: dict[str, object] = {
        "schema_version": "ae.product_capability_registry.v1",
        "registry_id": previous["registry_id"],
        "registry_version": int(previous["registry_version"]) + 1,
        "registrations": registrations,
    }
    result["registry_hash"] = semantic_sha256_hash_ref(result)
    return result


def _release(
    admission: dict[str, object], registry: dict[str, object]
) -> dict[str, object]:
    previous = _json(BASE_LOCK)
    skills = [
        deepcopy(item)
        for item in previous["skills"]
        if item["capability_id"] not in TEMPORAL_CAPABILITIES
    ]
    admission_ref = ARTIFACT_ADMISSION.relative_to(ROOT).as_posix()
    for index, operation in enumerate(admission["operations"]):
        capability_id = operation["canonical_operation_id"]
        skills.append(
            {
                "domain_code": operation["domain_code"],
                "skill_id": operation["skill_id"],
                "skill_version": operation["skill_version"],
                "semantic_hash": operation["semantic_hash"],
                "artifact_hash": operation["artifact_hash"],
                "source_ref": operation["source"]["path"],
                "source_sha256": operation["source"]["sha256"],
                "capability_id": capability_id,
                "operation_semantics": "READ",
                "approval_requirement": "NONE",
                "oa_action": operation["oa_action"],
                "service_scope": "service:call",
                "input_contract_ref": operation["request_schema"]["path"],
                "output_contract_ref": operation["response_schema"]["path"],
                "contract_admission_ref": f"{admission_ref}#/operations/{index}",
                "contract_admission_hash": admission["content_hash"],
                "trust_policy_id": _trust_policy_id(capability_id),
            }
        )
    skills.sort(key=lambda item: item["capability_id"])
    result = deepcopy(previous)
    result.update(
        {
            "release_id": RELEASE_ID,
            "release_version": RELEASE_VERSION,
            "admitted_at": ADMITTED_AT,
            "package": deepcopy(admission["package"]),
            "tool_catalog": deepcopy(admission["tool_catalog"]),
            "skills": skills,
            "product_capability_registry": {
                "path": REGISTRY.relative_to(ROOT).as_posix(),
                "file_sha256": "sha256:"
                + hashlib.sha256(_json_bytes(registry)).hexdigest(),
                "registry_id": registry["registry_id"],
                "registry_version": registry["registry_version"],
                "registry_hash": registry["registry_hash"],
            },
        }
    )
    result["activation_boundary"]["canonical_compose_registry_unchanged"] = False
    result.pop("content_hash", None)
    result["content_hash"] = semantic_sha256_hash_ref(result)
    return result


def _rollback() -> dict[str, object]:
    admission = _json(PREVIOUS_ADMISSION)
    activation = _json(PREVIOUS_ACTIVATION)
    result: dict[str, object] = {
        "schema_version": "ae.verified_product_runtime_rollback.v1",
        "rollback_id": ROLLBACK_ID,
        "prepared_at": ADMITTED_AT,
        "target_runtime_admission_ref": PREVIOUS_ADMISSION.relative_to(ROOT).as_posix(),
        "target_runtime_admission_hash": admission["content_hash"],
        "target_runtime_activation_ref": PREVIOUS_ACTIVATION.relative_to(
            ROOT
        ).as_posix(),
        "target_runtime_activation_hash": activation["content_hash"],
        "retained_capabilities": admission["runtime_selectable_capabilities"],
        "removed_capabilities": sorted(NEW_CAPABILITIES),
        "reverted_capabilities": list(REVERTED_CAPABILITIES),
        "database_rollback_required": False,
        "process_topology_change_required": False,
    }
    result["content_hash"] = semantic_sha256_hash_ref(result)
    return result


def _activation(
    admission: dict[str, object], rollback: dict[str, object]
) -> dict[str, object]:
    release = _json(SIGNED_RELEASE)
    registry = _json(REGISTRY)
    result: dict[str, object] = {
        "schema_version": "ae.verified_product_runtime_activation.v2",
        "decision_id": DECISION_ID,
        "decided_at": ADMITTED_AT,
        "activation_state": "ACTIVE_GENERALIZED",
        "runtime_profile": "VERIFIED_PRODUCT_RELEASE",
        "runtime_admission_ref": ADMISSION.relative_to(ROOT).as_posix(),
        "runtime_admission_hash": admission["content_hash"],
        "signed_release_ref": SIGNED_RELEASE.relative_to(ROOT).as_posix(),
        "signed_release_hash": release["content_hash"],
        "product_registry_ref": REGISTRY.relative_to(ROOT).as_posix(),
        "product_registry_hash": registry["registry_hash"],
        "runtime_selectable_capabilities": admission["runtime_selectable_capabilities"],
        "rollback_target": {
            "profile": "VERIFIED_PRODUCT_RELEASE",
            "receipt_ref": ROLLBACK.relative_to(ROOT).as_posix(),
            "receipt_sha256": "sha256:"
            + hashlib.sha256(_json_bytes(rollback)).hexdigest(),
            "runtime_admission_hash": rollback["target_runtime_admission_hash"],
            "golden_a_dependency": False,
        },
        "readiness": {
            "exact_signed_release_required": True,
            "exact_registry_required": True,
            "exact_operation_registry_required": True,
            "actual_postgresql_gate_required": True,
            "remote_provider_required": False,
        },
    }
    result["content_hash"] = semantic_sha256_hash_ref(result)
    return result


def _trust_policy_id(capability_id: str) -> str:
    slug = capability_id.lower().replace(".", "-").replace("_", "-")
    return f"policy://nex/ae/mybee/{slug}/w80/v1"


def _write(artifacts: dict[Path, dict[str, object]]) -> None:
    for path, value in artifacts.items():
        path.write_bytes(_json_bytes(value))


def _drift(artifacts: dict[Path, dict[str, object]]) -> bool:
    paths = [
        path.relative_to(ROOT).as_posix()
        for path, value in artifacts.items()
        if not path.is_file() or path.read_bytes() != _json_bytes(value)
    ]
    if paths:
        print(STATUS_LABEL + "=drift files=" + ",".join(paths))
        return True
    return False


def _json(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"{path} must contain a JSON object")
    return value


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
