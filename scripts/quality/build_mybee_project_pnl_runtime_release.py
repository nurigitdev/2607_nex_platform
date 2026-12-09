#!/usr/bin/env python3
"""Build or verify Project P&L runtime admission and activation locks."""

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

SIGNED_RELEASE = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v5.json"
REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v6.json"
)
ROLLBACK = ROOT / "deployment/locks/ae-mybee-m1-generalized-rollback.v3.json"
ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v6.json"
ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v6.json"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    admission = _admission()
    activation = _activation(admission)
    artifacts = {ADMISSION: admission, ACTIVATION: activation}
    drift: list[str] = []
    for path, payload in artifacts.items():
        expected = _json_bytes(payload)
        if args.write:
            path.write_bytes(expected)
        elif not path.is_file() or path.read_bytes() != expected:
            drift.append(path.relative_to(ROOT).as_posix())
    if drift:
        print("mybee_project_pnl_runtime_release=drift files=" + ",".join(drift))
        return 1
    print(
        "mybee_project_pnl_runtime_release=pass "
        f"mode={'write' if args.write else 'check'} "
        f"admission_hash={admission['content_hash']} "
        f"activation_hash={activation['content_hash']}"
    )
    return 0


def _admission() -> dict[str, object]:
    return build_mybee_m1_runtime_admission(
        {
            "NEX_AE_M1_SIGNED_SKILL_LOCK": str(SIGNED_RELEASE),
            "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(REGISTRY),
        }
    )


def _activation(admission: dict[str, object]) -> dict[str, object]:
    signed_release = _json(SIGNED_RELEASE)
    registry = _json(REGISTRY)
    rollback = _json(ROLLBACK)
    payload: dict[str, object] = {
        "schema_version": "ae.verified_product_runtime_activation.v2",
        "decision_id": "W80-CA00Q.7A-PROJECT-PNL-ACTIVATION",
        "decided_at": "2026-12-09T00:00:00Z",
        "activation_state": "ACTIVE_GENERALIZED",
        "runtime_profile": "VERIFIED_PRODUCT_RELEASE",
        "runtime_admission_ref": ADMISSION.relative_to(ROOT).as_posix(),
        "runtime_admission_hash": admission["content_hash"],
        "signed_release_ref": SIGNED_RELEASE.relative_to(ROOT).as_posix(),
        "signed_release_hash": signed_release["content_hash"],
        "product_registry_ref": REGISTRY.relative_to(ROOT).as_posix(),
        "product_registry_hash": registry["registry_hash"],
        "runtime_selectable_capabilities": admission[
            "runtime_selectable_capabilities"
        ],
        "rollback_target": {
            "profile": "VERIFIED_PRODUCT_RELEASE",
            "receipt_ref": ROLLBACK.relative_to(ROOT).as_posix(),
            "receipt_sha256": _sha256(ROLLBACK),
            "runtime_admission_hash": rollback["runtime_admission_hash"],
            "golden_a_dependency": False,
        },
        "readiness": {
            "exact_signed_release_required": True,
            "exact_registry_required": True,
            "exact_operation_registry_required": True,
            "actual_postgresql_gate_required": True,
            "remote_provider_required": True,
        },
    }
    payload["content_hash"] = semantic_sha256_hash_ref(payload)
    return payload


def _json(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"{path} must contain a JSON object")
    return value


def _sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
