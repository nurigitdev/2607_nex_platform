#!/usr/bin/env python3
"""Publish the next immutable runtime locks without modifying signed Skill bytes."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.quality import (
    build_mybee_w80_ca00yb7_organization_read_release as previous,
)
from scripts.quality.build_mybee_w80_ca00za9cc_read_admission import _write_once

base = previous.base
base.BASE_LOCK = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v10.json"
base.BASE_REGISTRY = (
    ROOT / "deployment/environments/ae-product-capability-registry.mybee-m1.v11.json"
)
base.ARTIFACT_ADMISSION = (
    ROOT
    / "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v2.json"
)
base.SIGNED_RELEASE = (
    ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v11.json"
)
base.REGISTRY = (
    ROOT / "deployment/environments/ae-product-capability-registry.mybee-m1.v12.json"
)
base.PREVIOUS_ADMISSION = (
    ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v11.json"
)
base.PREVIOUS_ACTIVATION = (
    ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v11.json"
)
base.ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v12.json"
base.ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v12.json"
base.ROLLBACK = ROOT / "deployment/locks/ae-mybee-w80-ca00za9cc-read-rollback.v1.json"
base.COORDINATOR_ACTIVATION = (
    ROOT / "deployment/locks/ae-mybee-m1-product-coordinator-activation.v12.json"
)
base.COORDINATOR_ROLLBACK = (
    ROOT / "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v12.json"
)
base.ALLOCATION_ACTIVATION = (
    ROOT
    / "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v6.json"
)
base.ALLOCATION_ROLLBACK = (
    ROOT
    / "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v6.json"
)
base.RELEASE_ID = "nex-mybee-w80-ca00za9cc-read-contract-reconciliation-v11"
base.BUNDLE_REF = "deployment-lock://ae-mybee-m1-signed-skill-checkpoint.v11"
base.RELEASE_VERSION = 11
base.COORDINATOR_RELEASE_VERSION = 12
base.ADMITTED_AT = "2026-12-24T00:00:00Z"
base.DECISION_ID = "W80-CA00Z-A.9C-C-READ-CONTRACT-ADMISSION"
base.ROLLBACK_ID = "W80-CA00Z-A.9C-C-READ-CONTRACT-ROLLBACK"
base.STATUS_LABEL = "mybee_w80_ca00za9cc_read_release"
base.NEW_CAPABILITIES = frozenset()
base.REVERTED_CAPABILITIES = ()


def _write_immutable(artifacts):
    for path, value in artifacts.items():
        _write_once(path, value)


base._write = _write_immutable


if __name__ == "__main__":
    raise SystemExit(base.main())
