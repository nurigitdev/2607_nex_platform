#!/usr/bin/env python3
"""Re-admit unchanged READ contracts against the attendance review owner API."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.quality import build_mybee_w80_ca00za9cc_read_admission as previous

PREVIOUS = previous.ADMISSION
ADMISSION = Path(
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v3.json"
)
BASELINE = Path(
    "contracts/admissions/nex_eos/w80_attendance_review_read_equivalence_baseline.v1.json"
)
SOURCE_REVISION = "342a903228f51ea552fd07b10e9d1e5c22704ef9"
OWNER = "W80-CA00Z-A.9E-A"
DECIDED_AT = "2026-12-24T08:00:00Z"
MANIFESTS = (
    (
        "domains/mybee/skills/d04_accounting/organization_read_manifest.v5.json",
        "D04_ACCOUNTING",
        "MYBEE.D04.ACCOUNTING",
    ),
    (
        "domains/mybee/skills/d12_project/organization_read_manifest.v5.json",
        "D12_PROJECT",
        "MYBEE.D12.PROJECT",
    ),
)


def build_admission(root=ROOT):
    return previous.build_admission(
        root,
        previous_path=PREVIOUS,
        baseline_path=BASELINE,
        artifact_set_id="nex-mybee-w80-ca00za9ea-attendance-read-artifacts-v3",
        artifact_set_version=3,
        decided_at=DECIDED_AT,
        activation_owner=OWNER,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze-baseline", action="store_true")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.freeze_baseline:
        previous.freeze_baseline(
            ROOT,
            previous_path=PREVIOUS,
            baseline_path=BASELINE,
            source_revision=SOURCE_REVISION,
        )
    value = build_admission()
    from scripts.quality import (
        build_mybee_w80_ca00yb7_organization_read_artifacts as artifacts,
    )

    base = artifacts.base
    base.ADMISSION = ROOT / ADMISSION
    base.D04_MANIFEST = ROOT / MANIFESTS[0][0]
    base.D12_MANIFEST = ROOT / MANIFESTS[1][0]
    base.PACK_VERSION = "3.0.2"
    base.ACTIVATION_OWNER = OWNER
    if not base.OPENAPI_HASH_STRICT:
        raise ValueError("Strict OpenAPI admission is required")
    documents = {base.ADMISSION: value}
    for relative, domain, pack in MANIFESTS:
        documents[ROOT / relative] = base._pack_manifest(
            value, domain_code=domain, pack_id=pack
        )
    if args.write:
        for path, document in documents.items():
            previous._write_once(path, document)
    if any(
        not path.is_file() or path.read_bytes() != previous._bytes(document)
        for path, document in documents.items()
    ):
        raise ValueError("Current READ admission/manifests drift")
    catalog = base._tool_catalog()
    errors = base._verify(catalog, base._compile(catalog))
    if errors:
        raise ValueError("READ artifact admission failed: " + ",".join(errors))
    print(
        "mybee_w80_ca00za9ea_read_admission=pass unchanged_operations=8 immutable_package=true"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
