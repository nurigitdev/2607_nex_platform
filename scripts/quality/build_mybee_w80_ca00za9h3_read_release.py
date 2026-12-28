#!/usr/bin/env python3
"""Promote reviewed contract metadata without changing signed Skill bytes."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.quality import build_mybee_w80_ca00za9h2_read_release as previous
from scripts.quality.build_mybee_w80_ca00za9cc_read_admission import _write_once
from scripts.quality.build_mybee_w80_ca00za9h3_read_admission import (
    ADMISSION,
    DECIDED_AT,
)


def configured_builder():
    base = previous.configured_builder()
    paths = {
        "BASE_LOCK": "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v14.json",
        "BASE_REGISTRY": "deployment/environments/ae-product-capability-registry.mybee-m1.v15.json",
        "ARTIFACT_ADMISSION": ADMISSION,
        "SIGNED_RELEASE": "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v15.json",
        "REGISTRY": "deployment/environments/ae-product-capability-registry.mybee-m1.v16.json",
        "PREVIOUS_ADMISSION": "deployment/locks/ae-mybee-m1-runtime-admission.v15.json",
        "PREVIOUS_ACTIVATION": "deployment/locks/ae-mybee-m1-runtime-activation.v15.json",
        "ADMISSION": "deployment/locks/ae-mybee-m1-runtime-admission.v16.json",
        "ACTIVATION": "deployment/locks/ae-mybee-m1-runtime-activation.v16.json",
        "ROLLBACK": "deployment/locks/ae-mybee-w80-ca00za9h3-read-rollback.v1.json",
        "COORDINATOR_ACTIVATION": "deployment/locks/ae-mybee-m1-product-coordinator-activation.v16.json",
        "COORDINATOR_ROLLBACK": "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v16.json",
        "ALLOCATION_ACTIVATION": "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v10.json",
        "ALLOCATION_ROLLBACK": "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v10.json",
    }
    for key, path in paths.items():
        setattr(base, key, ROOT / path)
    base.RELEASE_ID = "nex-mybee-w80-ca00za9h3-historical-workforce-v15"
    base.BUNDLE_REF = "deployment-lock://ae-mybee-m1-signed-skill-checkpoint.v15"
    base.RELEASE_VERSION, base.COORDINATOR_RELEASE_VERSION = 15, 16
    base.ADMITTED_AT = DECIDED_AT
    base.DECISION_ID = "W80-CA00Z-A.9H.3-READ-CONTRACT-ADMISSION"
    base.ROLLBACK_ID = "W80-CA00Z-A.9H.3-READ-CONTRACT-ROLLBACK"
    base.STATUS_LABEL = "mybee_w80_ca00za9h3_read_release"
    base.NEW_CAPABILITIES, base.REVERTED_CAPABILITIES = frozenset(), ()

    def write_immutable(artifacts):
        for path, value in artifacts.items():
            _write_once(path, value)

    base._write = write_immutable
    return base


if __name__ == "__main__":
    raise SystemExit(configured_builder().main())
