#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "scripts/deployment"):
    sys.path.insert(0, str(ROOT / relative))

from mybee_product_live_journey import (
    CANONICAL_STAGES,
    CHECKPOINT_ROOT_ENV,
    ProductLiveJourneyCheckpointStore,
    ProductLiveJourneyError,
    admit_live_profile,
    validate_profile_contract,
)

SCHEMA_VERSION = "mybee_w80_ca00q_product_live_journey.v1"
EXECUTION_ENV = "NEX_MYBEE_W80_CA00Q_ADMISSION"
RUN_ID_ENV = "NEX_MYBEE_LIVE_RUN_ID"
PROFILE_SCHEMA = ROOT / "contracts/schemas/common/mybee_product_live_profile.v1.schema.json"
PROFILE_EXAMPLE = ROOT / "contracts/examples/common/mybee_product_live_profile.synthetic.json"
PROFILE_NEGATIVE = ROOT / "contracts/tests/negative/common/mybee_product_live_profile.secret_leak.json"
CONTRACT_DOCUMENT = ROOT / (
    "docs/transition/MyBee_Phase1/"
    "NeX_MyBee_W80_CA00Q_Product_Grade_Stateful_MyBee_Live_Journey_and_"
    "Rejection_Reentry_Boundary_v1.0.md"
)
PREDECESSOR_RUNNER = ROOT / (
    "scripts/deployment/run_mybee_w80_ca00m10_tenant_to_journal.py"
)


def run_source_admission(
    environ: Mapping[str, str] | None = None,
    *,
    execute: bool = False,
    root: Path = ROOT,
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    source = _source_admission(root)
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {**source, "status": "SOURCE_ADMITTED", "executed": False}
    try:
        admission = admit_live_profile(
            env,
            schema_path=root
            / "contracts/schemas/common/mybee_product_live_profile.v1.schema.json",
            expected_tenant_id="VO00",
        )
        checkpoint_root = str(env.get(CHECKPOINT_ROOT_ENV) or "").strip()
        if not checkpoint_root:
            raise ProductLiveJourneyError(
                "mybee_live_checkpoint.root_required",
                f"{CHECKPOINT_ROOT_ENV} is required for executable admission",
            )
        run_id = str(env.get(RUN_ID_ENV) or "").strip()
        store = ProductLiveJourneyCheckpointStore(
            Path(checkpoint_root),
            run_id=run_id,
            scenario_manifest_hash=admission.profile_hash,
        )
        return {
            **source,
            "status": "ADMISSION_READY",
            "executed": True,
            "profile": admission.receipt(),
            "checkpoint": store.summary(),
            "business_mutation_performed": False,
            "secret_included": False,
            "contact_values_included": False,
        }
    except ProductLiveJourneyError as exc:
        return {
            **source,
            "status": "FAIL",
            "executed": True,
            "error_code": exc.error_code,
            "issues": [exc.detail],
            "business_mutation_performed": False,
            "secret_included": False,
            "contact_values_included": False,
        }


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        root / "contracts/schemas/common/mybee_product_live_profile.v1.schema.json",
        root / "contracts/examples/common/mybee_product_live_profile.synthetic.json",
        root
        / "contracts/tests/negative/common/mybee_product_live_profile.secret_leak.json",
        root
        / "docs/transition/MyBee_Phase1/"
        "NeX_MyBee_W80_CA00Q_Product_Grade_Stateful_MyBee_Live_Journey_and_"
        "Rejection_Reentry_Boundary_v1.0.md",
        root / "scripts/deployment/run_mybee_w80_ca00m10_tenant_to_journal.py",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise ProductLiveJourneyError(
            "mybee_live_journey.source_missing",
            "required CA00Q source artifacts are missing: " + ",".join(missing),
        )
    contract = validate_profile_contract(
        schema_path=required[0], example_path=required[1], negative_path=required[2]
    )
    product_residue = _product_scenario_residue(root)
    if product_residue:
        raise ProductLiveJourneyError(
            "mybee_live_journey.product_residue",
            "CA00Q scenario identity leaked into product runtime",
        )
    predecessor_source = required[4].read_text(encoding="utf-8")
    legacy_helpers = sorted(
        marker
        for marker in ("_seed_business_master", "_seed_existing_subject_credential")
        if marker in predecessor_source
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.0",
        "source_admitted": True,
        "canonical_stage_ids": list(CANONICAL_STAGES),
        "profile_contract": contract,
        "legacy_business_seed_helpers": legacy_helpers,
        "legacy_seed_evidence_admissible": False,
        "direct_business_database_writes_admissible": False,
        "business_mutation_performed": False,
        "product_scenario_residue": product_residue,
        "secret_included": False,
        "contact_values_included": False,
    }


def _product_scenario_residue(root: Path) -> list[str]:
    roots = (
        root / "services/nex-ae-api",
        root / "services/nex-eos",
        root / "services/nex-oa",
        root / "services/nex-wc",
        root / "services/nex-wa",
        root / "domains/mybee/mybee_ax",
    )
    markers = ("TEST_MYBEE_", "W80-CA00Q", "w80-ca00q")
    return sorted(
        str(path.relative_to(root))
        for product_root in roots
        for path in product_root.rglob("*.py")
        if any(marker in path.read_text(encoding="utf-8") for marker in markers)
    )


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00q0_source_admission=" + str(result["status"]).lower(),
            f"stages={len(result.get('canonical_stage_ids') or ())}",
            "legacy_seed_admissible="
            + str(bool(result.get("legacy_seed_evidence_admissible"))).lower(),
            "business_mutation="
            + str(bool(result.get("business_mutation_performed"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Admit the W80-CA00Q product live-journey source and profile."
    )
    parser.add_argument(
        "--execute-admission",
        action="store_true",
        help="admit protected profile and initialize an empty checkpoint store",
    )
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_source_admission(execute=args.execute_admission)
    if args.summary:
        print(summary_line(result))
    else:
        print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] in {"SOURCE_ADMITTED", "ADMISSION_READY"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
