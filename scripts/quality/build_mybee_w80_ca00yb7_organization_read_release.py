#!/usr/bin/env python3
"""Build the immutable W80-CA00Y-B.7 organization READ runtime release."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.quality import (
    build_mybee_w80_ca00wb7_temporal_read_release as base,
)

base.BASE_LOCK = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v9.json"
base.BASE_REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v10.json"
)
base.ARTIFACT_ADMISSION = ROOT / (
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v1.json"
)
base.SIGNED_RELEASE = (
    ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v10.json"
)
base.REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v11.json"
)
base.PREVIOUS_ADMISSION = (
    ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v10.json"
)
base.PREVIOUS_ACTIVATION = (
    ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v10.json"
)
base.ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v11.json"
base.ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v11.json"
base.ROLLBACK = ROOT / (
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-rollback.v1.json"
)
base.COORDINATOR_ACTIVATION = ROOT / (
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v11.json"
)
base.COORDINATOR_ROLLBACK = ROOT / (
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v11.json"
)
base.ALLOCATION_ACTIVATION = ROOT / (
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v5.json"
)
base.ALLOCATION_ROLLBACK = ROOT / (
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v5.json"
)

base.RELEASE_ID = "nex-mybee-w80-ca00yb-organization-read-checkpoint-v10"
base.BUNDLE_REF = "deployment-lock://ae-mybee-m1-signed-skill-checkpoint.v10"
base.RELEASE_VERSION = 10
base.ADMITTED_AT = "2026-12-20T00:30:00Z"
base.DECISION_ID = "W80-CA00Y-B.7-ORGANIZATION-READ-ACTIVATION"
base.ROLLBACK_ID = "W80-CA00Y-B.7-ORGANIZATION-READ-ROLLBACK"
base.STATUS_LABEL = "mybee_w80_ca00yb7_organization_read_release"
base.COORDINATOR_RELEASE_VERSION = 11

base.TEMPORAL_CAPABILITIES = frozenset(
    {
        "PROJECT.PROJECT.LIST",
        "PROJECT.PROJECT.GET",
        "BUSINESS.PROPOSAL.LIST",
        "BUSINESS.PROPOSAL.GET",
        "FINANCE.VOUCHER.LIST",
        "FINANCE.VOUCHER.GET",
        "FINANCE.PROJECT_PNL.LIST",
        "FINANCE.PROJECT_PNL.GET",
    }
)
base.NEW_CAPABILITIES = frozenset(
    {
        "BUSINESS.PROPOSAL.LIST",
        "BUSINESS.PROPOSAL.GET",
        "FINANCE.VOUCHER.LIST",
        "FINANCE.VOUCHER.GET",
    }
)
base.REVERTED_CAPABILITIES = (
    {
        "capability_id": "PROJECT.PROJECT.LIST",
        "from_version": "3.0.0",
        "to_version": "2.0.0",
    },
    {
        "capability_id": "PROJECT.PROJECT.GET",
        "from_version": "3.0.0",
        "to_version": "2.0.0",
    },
    {
        "capability_id": "FINANCE.PROJECT_PNL.LIST",
        "from_version": "2.0.0",
        "to_version": "1.0.0",
    },
    {
        "capability_id": "FINANCE.PROJECT_PNL.GET",
        "from_version": "3.0.0",
        "to_version": "2.0.0",
    },
)


if __name__ == "__main__":
    raise SystemExit(base.main())
