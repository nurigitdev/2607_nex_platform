#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "scripts/deployment"):
    sys.path.insert(0, str(ROOT / relative))

import run_mybee_w80_ca00q6_taxi_voucher as q6
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00R6_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00r6_protected_acceptance.v1"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00r6-protected-acceptance.json"
BROWSER_REPORT = ROOT / ("reports/deployment/mybee-w80-ca00r6-browser-evidence.json")
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00r6-protected-acceptance"
SCREEN_MANIFEST = SCREENSHOT_DIR / "screen-manifest.json"


class ProtectedAcceptanceError(RuntimeError):
    pass


def run_protected_acceptance(
    environ: Mapping[str, str] | None = None,
    *,
    execute: bool = False,
    root: Path = ROOT,
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    source = _source_admission(root)
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {**source, "status": "SOURCE_ADMITTED", "executed": False}

    result = q6.run_taxi_voucher(
        {**env, q6.EXECUTION_ENV: "1"},
        execute=True,
        root=root,
        schema_prefix="w80_ca00r6",
        screenshot_dir=SCREENSHOT_DIR,
        report_path=REPORT,
        browser_report_path=BROWSER_REPORT,
    )
    checks = {
        "installed_journey_passed": result.get("status") == "PASS",
        "actual_test_postgres": result.get("actual_test_postgres") is True,
        "actual_playwright": result.get("actual_playwright") is True,
        "actual_remote_provider": result.get("actual_remote_provider") is True,
        "restart_acceptance": result.get("restarted_readiness") is not None,
        "zero_residue": result.get("zero_residue") is True,
    }
    if not all(checks.values()):
        raise ProtectedAcceptanceError(
            "W80-CA00R.6 acceptance failed: "
            + ",".join(name for name, passed in checks.items() if not passed)
        )
    screens = build_numbered_screen_manifest(SCREENSHOT_DIR)
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00R.6",
        "status": "PASS",
        "checks": checks,
        "screen_evidence": screens,
        "report_ref": _path_ref(REPORT, root),
        "browser_report_ref": _path_ref(BROWSER_REPORT, root),
        "secret_included": False,
        "raw_prompt_included": False,
        "contact_values_included": False,
    }
    receipt["receipt_hash"] = semantic_sha256_hash_ref(receipt)
    _write_private_json(REPORT.with_name(REPORT.stem + "-receipt.json"), receipt)
    return receipt


def build_numbered_screen_manifest(directory: Path) -> dict[str, Any]:
    sources = sorted(
        (path for path in directory.glob("*.png") if path.is_file()),
        key=lambda path: (path.stat().st_mtime_ns, path.name),
    )
    if not sources:
        raise ProtectedAcceptanceError("W80-CA00R.6 screen evidence is empty")
    canonical = directory / "numbered"
    if canonical.exists():
        shutil.rmtree(canonical)
    canonical.mkdir(parents=True, mode=0o700)
    items: list[dict[str, Any]] = []
    for index, source in enumerate(sources, start=1):
        target = canonical / f"{index:03d}-{source.name}"
        shutil.copyfile(source, target)
        target.chmod(0o600)
        payload = target.read_bytes()
        items.append(
            {
                "sequence": index,
                "file": str(target.relative_to(directory)),
                "size_bytes": len(payload),
                "sha256": "sha256:" + hashlib.sha256(payload).hexdigest(),
            }
        )
    manifest = {
        "schema_version": "mybee_w80_ca00r6_screen_manifest.v1",
        "screen_count": len(items),
        "screens": items,
        "secret_included": False,
    }
    manifest["manifest_hash"] = semantic_sha256_hash_ref(manifest)
    _write_private_json(SCREEN_MANIFEST, manifest)
    return {
        "screen_count": len(items),
        "manifest_ref": (
            str(SCREEN_MANIFEST.relative_to(ROOT))
            if SCREEN_MANIFEST.is_relative_to(ROOT)
            else str(SCREEN_MANIFEST)
        ),
        "manifest_hash": manifest["manifest_hash"],
        "first_sequence": items[0]["sequence"],
        "last_sequence": items[-1]["sequence"],
    }


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        root / "scripts/deployment/run_mybee_w80_ca00q6_taxi_voucher.py",
        root / "contracts/schemas/common/mybee_product_live_profile.v1.schema.json",
        root / "domains/mybee/config/expense_account_semantic_policy.v1.json",
        root / "apps/nex-ae-web/scripts/runMyBeeW80Ca00G7ProtectedMatrix.mjs",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise ProtectedAcceptanceError(
            "W80-CA00R.6 source artifacts are missing: " + ",".join(missing)
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00R.6",
        "source_admitted": True,
        "actual_test_postgres_required": True,
        "actual_playwright_required": True,
        "actual_remote_provider_required": True,
        "restart_replay_required": True,
        "zero_residue_required": True,
        "numbered_screen_evidence_required": True,
        "direct_business_database_writes_admissible": False,
        "scenario_specific_product_branches_admissible": False,
        "secret_included": False,
    }


def _write_private_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )
    path.chmod(0o600)


def _path_ref(path: Path, root: Path) -> str:
    return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00R.6 installed dinner/taxi protected acceptance."
    )
    parser.add_argument("--execute", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_protected_acceptance(execute=args.execute)
    print(json.dumps(result, indent=2, sort_keys=True, default=str))
    return 0 if result["status"] in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
