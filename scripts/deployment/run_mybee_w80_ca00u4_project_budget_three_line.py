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

import run_mybee_w80_ca00q2_project_reentry as q2
import run_mybee_w80_ca00s8b7_installed_closure as budget_closure
from mybee_product_live_journey import CA00U_PROFILE_SCHEMA_VERSION

EXECUTION_ENV = "NEX_MYBEE_W80_CA00U4_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00u4_project_budget_three_line.v1"
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00u4-project-budget-three-line.json"
DEFAULT_BROWSER_REPORT = ROOT / (
    "reports/deployment/mybee-w80-ca00u4-project-budget-three-line-browser.json"
)
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00u4-project-budget-three-line"
V2_SCHEMA = ROOT / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json"


class Ca00u4ClosureError(RuntimeError):
    pass


def run_ca00u4_closure(
    environ: Mapping[str, str] | None = None,
    *,
    execute: bool = False,
    root: Path = ROOT,
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    source = _source_admission(root)
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {**source, "status": "SOURCE_ADMITTED", "executed": False}

    state: dict[str, Any] = {}

    def live_extension(**values: Any) -> Mapping[str, Any]:
        admitted = values["admitted"]
        project_profile = admitted.profile["scenarios"]["project"]
        mode = str(project_profile["budget_intent"]["mode"])
        project = values["state"]["project"]
        browser = None
        if mode == "ROUGH":
            browser_env = {
                **values["browser_env"],
                **env,
                "NEX_MYBEE_W80_CA00Q2_WEB_URL": "https://ae.nex-staging.test:8443",
                "NEX_MYBEE_W80_CA00Q2_SCREENSHOT_DIR": str(values["screenshot_dir"]),
                "NEX_MYBEE_W80_CA00Q2_TENANT_ID": str(
                    admitted.profile["tenant"]["tenant_id"]
                ),
            }
            browser = q2._run_browser(browser_env, phase="budget-detail")
            q2._require_pass(browser, "budget-detail")
        spending_authority = (
            str(browser.get("spending_authority"))
            if browser is not None
            else str(project.get("spending_authority"))
        )
        if spending_authority not in {"AVAILABLE", "BLOCKED"}:
            raise Ca00u4ClosureError("authoritative spending readiness is missing")
        database = budget_closure._budget_database_evidence(
            values["urls"]["nex-eos"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            project_request_code=str(project["project_request_code"]),
            project_code=str(project["approved_project_code"]),
            expected_mode=mode,
            amendment_required=False,
            binding_required=spending_authority == "AVAILABLE",
        )
        if not all(database["checks"].values()):
            failed = [key for key, passed in database["checks"].items() if not passed]
            raise Ca00u4ClosureError(
                "initial Budget invariants failed: " + ",".join(failed)
            )
        line_checks = {
            key: bool(values["state"]["database"]["checks"].get(key))
            for key in (
                "approval_line_revision_per_case",
                "approval_line_revisions_match_cases",
                "reference_line_bound_to_each_revision",
                "reference_delivery_non_blocking",
            )
        }
        if not all(line_checks.values()):
            raise Ca00u4ClosureError("three-line Project evidence is incomplete")
        state["budget"] = database
        return {
            "status": "PASS",
            "profile_schema_version": admitted.profile["schema_version"],
            "budget_mode": mode,
            "spending_authority": spending_authority,
            "browser": browser,
            "database": database,
            "three_line_checks": line_checks,
        }

    def restart_extension(**values: Any) -> Mapping[str, Any]:
        admitted = values["admitted"]
        project = values["state"]["project"]
        previous = state["budget"]
        database = budget_closure._budget_database_evidence(
            values["urls"]["nex-eos"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            project_request_code=str(project["project_request_code"]),
            project_code=str(project["approved_project_code"]),
            expected_mode=str(
                admitted.profile["scenarios"]["project"]["budget_intent"]["mode"]
            ),
            amendment_required=False,
            binding_required=bool(previous["binding_required"]),
        )
        checks = {
            "database_checks_pass": all(database["checks"].values()),
            "initial_request_stable": database["initial_requests"]
            == previous["initial_requests"],
            "budget_stable": database["budgets"] == previous["budgets"],
            "binding_stable": database["bindings"] == previous["bindings"],
        }
        if not all(checks.values()):
            raise Ca00u4ClosureError("restart changed Project Budget authority")
        return {"status": "PASS", "checks": checks, "database": database}

    result = dict(
        q2._execute(
            env,
            root=root,
            extension_live_hook=live_extension,
            extension_post_restart_hook=restart_extension,
            schema_prefix="w80_ca00u4",
            screenshot_dir=SCREENSHOT_DIR,
            report_path=DEFAULT_REPORT,
            browser_report_path=DEFAULT_BROWSER_REPORT,
            profile_schema_path=V2_SCHEMA,
            required_profile_schema_version=CA00U_PROFILE_SCHEMA_VERSION,
        )
    )
    result.update(
        source,
        status="PASS",
        executed=True,
        profile_schema_version=CA00U_PROFILE_SCHEMA_VERSION,
        three_line_revision=True,
        reference_delivery_non_blocking=True,
        initial_budget_atomic_activation=True,
    )
    report = Path(env.get("NEX_MYBEE_W80_CA00U4_REPORT") or DEFAULT_REPORT)
    report.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    report.write_text(
        json.dumps(result, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )
    return result


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        root / "scripts/deployment/run_mybee_w80_ca00q2_project_reentry.py",
        root / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q2ProjectReentry.mjs",
        root / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json",
        root / "services/nex-eos/nex_eos/project_application_approvals.py",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise Ca00u4ClosureError("CA00U.4 source is incomplete: " + ",".join(missing))
    browser = required[1].read_text(encoding="utf-8")
    markers = (
        "projectReferenceActors",
        "requireProjectApprovalLine",
        "ProjectApprovalReferenceLineMismatch",
        "reference_subject_ids",
        "budget_intent?.mode",
    )
    absent = [marker for marker in markers if marker not in browser]
    if absent:
        raise Ca00u4ClosureError(
            "CA00U.4 browser contract markers are missing: " + ",".join(absent)
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00U.4",
        "source_admitted": True,
        "profile_schema_version": CA00U_PROFILE_SCHEMA_VERSION,
        "actual_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": False,
        "new_database_migration": False,
        "new_queue_or_table": False,
        "direct_business_database_writes_admissible": False,
        "secret_included": False,
        "contact_values_included": False,
    }


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00u4=" + str(result["status"]).lower(),
            "actual_postgres=" + str(bool(result.get("actual_test_postgres"))).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00U.4 Project/Budget/three-line installed closure."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_ca00u4_closure(execute=args.execute)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True, default=str)
    )
    return 0 if result["status"] in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
