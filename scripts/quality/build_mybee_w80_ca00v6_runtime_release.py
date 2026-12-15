#!/usr/bin/env python3
"""Build the W80-CA00V.6 runtime admission and activation locks."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "scripts/quality/build_mybee_w80_ca00v4_runtime_release.py"
SPEC = importlib.util.spec_from_file_location("mybee_w80_ca00v4_runtime", SOURCE)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("W80-CA00V.4 runtime builder could not be loaded")
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)

builder.SIGNED_RELEASE = ROOT / (
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v8.json"
)
builder.REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v9.json"
)
builder.PREVIOUS_ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v8.json"
builder.PREVIOUS_ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v8.json"
builder.ROLLBACK = ROOT / "deployment/locks/ae-mybee-w80-ca00v6-write-wave-rollback.v1.json"
builder.ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v9.json"
builder.ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v9.json"
builder.ROLLBACK_ID = "W80-CA00V.6-FIRST-GOVERNED-WRITE-ROLLBACK"
builder.DECISION_ID = "W80-CA00V.6-VOUCHER-CANDIDATE-WRITE-ACTIVATION"
builder.DECIDED_AT = "2026-12-15T18:00:00Z"
builder.REMOVED_CAPABILITIES = ["FINANCE.VOUCHER_CANDIDATE.CREATE_V2"]
builder.STATUS_LABEL = "mybee_w80_ca00v6_runtime_release"


if __name__ == "__main__":
    raise SystemExit(builder.main())
