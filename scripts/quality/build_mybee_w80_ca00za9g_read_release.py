#!/usr/bin/env python3
"""Write-once deployment promotion; signed Skill bytes and capabilities unchanged."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.quality import build_mybee_w80_ca00za9ea_read_release as previous
from scripts.quality.build_mybee_w80_ca00za9cc_read_admission import _write_once
from scripts.quality.build_mybee_w80_ca00za9g_read_admission import (
    ADMISSION,
    DECIDED_AT,
)


def configured_builder():
    base = previous.configured_builder()
    paths = {
        "BASE_LOCK": "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v12.json",
        "BASE_REGISTRY": "deployment/environments/ae-product-capability-registry.mybee-m1.v13.json",
        "ARTIFACT_ADMISSION": ADMISSION,
        "SIGNED_RELEASE": "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v13.json",
        "REGISTRY": "deployment/environments/ae-product-capability-registry.mybee-m1.v14.json",
        "PREVIOUS_ADMISSION": "deployment/locks/ae-mybee-m1-runtime-admission.v13.json",
        "PREVIOUS_ACTIVATION": "deployment/locks/ae-mybee-m1-runtime-activation.v13.json",
        "ADMISSION": "deployment/locks/ae-mybee-m1-runtime-admission.v14.json",
        "ACTIVATION": "deployment/locks/ae-mybee-m1-runtime-activation.v14.json",
        "ROLLBACK": "deployment/locks/ae-mybee-w80-ca00za9g-read-rollback.v1.json",
        "COORDINATOR_ACTIVATION": "deployment/locks/ae-mybee-m1-product-coordinator-activation.v14.json",
        "COORDINATOR_ROLLBACK": "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v14.json",
        "ALLOCATION_ACTIVATION": "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v8.json",
        "ALLOCATION_ROLLBACK": "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v8.json",
    }
    for key, path in paths.items():
        setattr(base, key, ROOT / path)
    base.RELEASE_ID = "nex-mybee-w80-ca00za9g-hr-product-entry-v13"
    base.BUNDLE_REF = "deployment-lock://ae-mybee-m1-signed-skill-checkpoint.v13"
    base.RELEASE_VERSION, base.COORDINATOR_RELEASE_VERSION = 13, 14
    base.ADMITTED_AT = DECIDED_AT
    base.DECISION_ID = "W80-CA00Z-A.9G-READ-CONTRACT-ADMISSION"
    base.ROLLBACK_ID = "W80-CA00Z-A.9G-READ-CONTRACT-ROLLBACK"
    base.STATUS_LABEL = "mybee_w80_ca00za9g_read_release"
    base.NEW_CAPABILITIES, base.REVERTED_CAPABILITIES = frozenset(), ()

    def write_immutable(artifacts):
        for path, value in artifacts.items():
            _write_once(path, value)

    base._write = write_immutable
    return base


if __name__ == "__main__":
    raise SystemExit(configured_builder().main())
