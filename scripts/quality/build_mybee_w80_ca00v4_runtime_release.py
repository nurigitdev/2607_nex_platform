#!/usr/bin/env python3
"""Build or verify W80-CA00V.4 runtime admission and activation locks."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "services/_shared"),
    str(ROOT / "services/nex-ae-api"),
    str(ROOT / "domains/mybee"),
]

from nex_ae_api.mybee_m1_skill_runtime import build_mybee_m1_runtime_admission
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

SIGNED_RELEASE = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v6.json"
REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v7.json"
)
PREVIOUS_ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v6.json"
PREVIOUS_ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v6.json"
ROLLBACK = ROOT / "deployment/locks/ae-mybee-w80-ca00v4-read-wave-rollback.v1.json"
ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v7.json"
ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v7.json"
ROLLBACK_ID = "W80-CA00V.4-FIRST-READ-WAVE-ROLLBACK"
DECISION_ID = "W80-CA00V.4-FIRST-CANONICAL-READ-WAVE-ACTIVATION"
DECIDED_AT = "2026-12-15T00:00:00Z"
REMOVED_CAPABILITIES = [
    "FINANCE.PROJECT_PNL.GET",
    "PROJECT.BUSINESS_READINESS.GET",
    "PROJECT.WORK_ASSIGNMENT.LIST",
]
STATUS_LABEL = "mybee_w80_ca00v4_runtime_release"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    admission = build_mybee_m1_runtime_admission(
        {
            "NEX_AE_M1_SIGNED_SKILL_LOCK": str(SIGNED_RELEASE),
            "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(REGISTRY),
        }
    )
    rollback = _rollback()
    activation = _activation(admission, rollback)
    artifacts = {
        ROLLBACK: rollback,
        ADMISSION: admission,
        ACTIVATION: activation,
    }
    drift = []
    for path, payload in artifacts.items():
        expected = _json_bytes(payload)
        if args.write:
            path.write_bytes(expected)
        elif not path.is_file() or path.read_bytes() != expected:
            drift.append(path.relative_to(ROOT).as_posix())
    if drift:
        print(STATUS_LABEL + "=drift files=" + ",".join(drift))
        return 1
    print(
        STATUS_LABEL + "=pass "
        f"mode={'write' if args.write else 'check'} "
        f"admission_hash={admission['content_hash']} "
        f"activation_hash={activation['content_hash']}"
    )
    return 0


def _rollback() -> dict[str, object]:
    previous_admission = _json(PREVIOUS_ADMISSION)
    previous_activation = _json(PREVIOUS_ACTIVATION)
    result: dict[str, object] = {
        "schema_version": "ae.verified_product_runtime_rollback.v1",
        "rollback_id": ROLLBACK_ID,
        "prepared_at": DECIDED_AT,
        "target_runtime_admission_ref": PREVIOUS_ADMISSION.relative_to(ROOT).as_posix(),
        "target_runtime_admission_hash": previous_admission["content_hash"],
        "target_runtime_activation_ref": PREVIOUS_ACTIVATION.relative_to(
            ROOT
        ).as_posix(),
        "target_runtime_activation_hash": previous_activation["content_hash"],
        "retained_capabilities": previous_admission["runtime_selectable_capabilities"],
        "removed_capabilities": sorted(REMOVED_CAPABILITIES),
        "database_rollback_required": False,
        "process_topology_change_required": False,
    }
    result["content_hash"] = semantic_sha256_hash_ref(result)
    return result


def _activation(
    admission: dict[str, object], rollback: dict[str, object]
) -> dict[str, object]:
    signed_release = _json(SIGNED_RELEASE)
    registry = _json(REGISTRY)
    result: dict[str, object] = {
        "schema_version": "ae.verified_product_runtime_activation.v2",
        "decision_id": DECISION_ID,
        "decided_at": DECIDED_AT,
        "activation_state": "ACTIVE_GENERALIZED",
        "runtime_profile": "VERIFIED_PRODUCT_RELEASE",
        "runtime_admission_ref": ADMISSION.relative_to(ROOT).as_posix(),
        "runtime_admission_hash": admission["content_hash"],
        "signed_release_ref": SIGNED_RELEASE.relative_to(ROOT).as_posix(),
        "signed_release_hash": signed_release["content_hash"],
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


def _json(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"{path} must contain a JSON object")
    return value


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
