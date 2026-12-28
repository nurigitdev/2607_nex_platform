#!/usr/bin/env python3
"""Promote reviewed contract metadata without changing signed Skill bytes."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.quality import build_mybee_w80_ca00za9g_read_release as previous
from scripts.quality.build_mybee_w80_ca00za9cc_read_admission import _write_once
from scripts.quality.build_mybee_w80_ca00za9h2_read_admission import (
    ADMISSION,
    DECIDED_AT,
)


def configured_builder():
    base = previous.configured_builder()
    paths = {
        "BASE_LOCK": "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v13.json",
        "BASE_REGISTRY": "deployment/environments/ae-product-capability-registry.mybee-m1.v14.json",
        "ARTIFACT_ADMISSION": ADMISSION,
        "SIGNED_RELEASE": "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v14.json",
        "REGISTRY": "deployment/environments/ae-product-capability-registry.mybee-m1.v15.json",
        "PREVIOUS_ADMISSION": "deployment/locks/ae-mybee-m1-runtime-admission.v14.json",
        "PREVIOUS_ACTIVATION": "deployment/locks/ae-mybee-m1-runtime-activation.v14.json",
        "ADMISSION": "deployment/locks/ae-mybee-m1-runtime-admission.v15.json",
        "ACTIVATION": "deployment/locks/ae-mybee-m1-runtime-activation.v15.json",
        "ROLLBACK": "deployment/locks/ae-mybee-w80-ca00za9h2-read-rollback.v1.json",
        "COORDINATOR_ACTIVATION": "deployment/locks/ae-mybee-m1-product-coordinator-activation.v15.json",
        "COORDINATOR_ROLLBACK": "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v15.json",
        "ALLOCATION_ACTIVATION": "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v9.json",
        "ALLOCATION_ROLLBACK": "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v9.json",
    }
    for key, path in paths.items():
        setattr(base, key, ROOT / path)
    base.RELEASE_ID = "nex-mybee-w80-ca00za9h2-history-source-v14"
    base.BUNDLE_REF = "deployment-lock://ae-mybee-m1-signed-skill-checkpoint.v14"
    base.RELEASE_VERSION, base.COORDINATOR_RELEASE_VERSION = 14, 15
    base.ADMITTED_AT = DECIDED_AT
    base.DECISION_ID = "W80-CA00Z-A.9H.2-READ-CONTRACT-ADMISSION"
    base.ROLLBACK_ID = "W80-CA00Z-A.9H.2-READ-CONTRACT-ROLLBACK"
    base.STATUS_LABEL = "mybee_w80_ca00za9h2_read_release"
    base.NEW_CAPABILITIES, base.REVERTED_CAPABILITIES = frozenset(), ()

    def write_immutable(artifacts):
        for path, value in artifacts.items():
            _write_once(path, value)

    base._write = write_immutable
    return base


if __name__ == "__main__":
    raise SystemExit(configured_builder().main())
