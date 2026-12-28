#!/usr/bin/env python3
"""Re-admit unchanged READ artifacts after the historical-source API addition."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.quality import build_mybee_w80_ca00za9cc_read_admission as common
from scripts.quality import build_mybee_w80_ca00za9h2_read_admission as previous

PREVIOUS = previous.ADMISSION
ADMISSION = Path(
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v6.json"
)
BASELINE = Path(
    "contracts/admissions/nex_eos/w80_historical_workforce_read_equivalence_baseline.v1.json"
)
SOURCE_REVISION = "ae1da63af0cc46cc9a35f413860ab0264f223b9f"
DECIDED_AT = "2026-12-28T01:04:39Z"
OWNER = "W80-CA00Z-A.9H.3"
MANIFESTS = (
    (
        "domains/mybee/skills/d04_accounting/organization_read_manifest.v8.json",
        "D04_ACCOUNTING",
        "MYBEE.D04.ACCOUNTING",
    ),
    (
        "domains/mybee/skills/d12_project/organization_read_manifest.v8.json",
        "D12_PROJECT",
        "MYBEE.D12.PROJECT",
    ),
)


def build_admission(root=ROOT):
    return common.build_admission(
        root,
        previous_path=PREVIOUS,
        baseline_path=BASELINE,
        artifact_set_id="nex-mybee-w80-ca00za9h3-historical-workforce-read-v6",
        artifact_set_version=6,
        decided_at=DECIDED_AT,
        activation_owner=OWNER,
    )


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze-baseline", action="store_true")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    if args.freeze_baseline:
        common.freeze_baseline(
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
    base.ADMISSION, base.D04_MANIFEST, base.D12_MANIFEST = (
        ROOT / ADMISSION,
        ROOT / MANIFESTS[0][0],
        ROOT / MANIFESTS[1][0],
    )
    base.PACK_VERSION, base.ACTIVATION_OWNER = "3.0.5", OWNER
    if not base.OPENAPI_HASH_STRICT:
        raise ValueError("Strict OpenAPI admission is required")
    documents = {base.ADMISSION: value}
    documents.update(
        {
            ROOT / path: base._pack_manifest(value, domain_code=domain, pack_id=pack)
            for path, domain, pack in MANIFESTS
        }
    )
    if args.write:
        for path, document in documents.items():
            common._write_once(path, document)
    if any(
        not path.is_file() or path.read_bytes() != common._bytes(document)
        for path, document in documents.items()
    ):
        raise ValueError("Current READ admission/manifests drift")
    catalog = base._tool_catalog()
    errors = base._verify(catalog, base._compile(catalog))
    if errors:
        raise ValueError("READ artifact admission failed: " + ",".join(errors))
    print(
        "mybee_w80_ca00za9h3_read_admission=pass unchanged_operations=8 immutable_package=true"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
