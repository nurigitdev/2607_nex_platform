#!/usr/bin/env python3
"""Build the W80-CA00V.5 runtime admission and activation locks."""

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
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v7.json"
)
builder.REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v8.json"
)
builder.PREVIOUS_ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v7.json"
builder.PREVIOUS_ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v7.json"
builder.ROLLBACK = ROOT / "deployment/locks/ae-mybee-w80-ca00v5-read-wave-rollback.v1.json"
builder.ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v8.json"
builder.ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v8.json"
builder.ROLLBACK_ID = "W80-CA00V.5-REMAINING-READ-WAVE-ROLLBACK"
builder.DECISION_ID = "W80-CA00V.5-REMAINING-CANONICAL-READ-WAVE-ACTIVATION"
builder.DECIDED_AT = "2026-12-15T12:00:00Z"
builder.REMOVED_CAPABILITIES = [
    "FINANCE.COST_ALLOCATION.VERIFY",
    "FINANCE.FX_RATE.HISTORY",
    "FINANCE.FX_RATE.RESOLVE",
]
builder.STATUS_LABEL = "mybee_w80_ca00v5_runtime_release"


if __name__ == "__main__":
    raise SystemExit(builder.main())
