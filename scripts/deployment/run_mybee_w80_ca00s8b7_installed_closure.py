#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "scripts/deployment"):
    sys.path.insert(0, str(ROOT / relative))

import run_mybee_w80_ca00q2_project_reentry as q2
from nex_runtime.database import sqlalchemy_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00S8B7_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00s8b7_installed_closure.v1"
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00s8b7-installed-closure.json"
SCREENSHOT_ROOT = ROOT / "reports/mybee/w80-ca00s8b7-project-budget"

REQUIRED_FILES = (
    "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q2ProjectReentry.mjs",
    "apps/nex-ae-web/src/features/projects/ProjectApplicationPage.tsx",
    "scripts/deployment/run_mybee_w80_ca00q2_project_reentry.py",
    "services/nex-eos/nex_eos/project_initial_budget_detail_admission.py",
    "services/nex-eos/nex_eos/project_initial_budget_finalizer.py",
    "services/nex-eos/nex_eos/budget_request_approvals.py",
    "services/nex-oa/nex_oa/human_authority_profiles.py",
    "tests/test_nex_eos_mybee_w80_ca00s8b3_composite_approval.py",
    "docs/slices/mybee_phase1_w80_ca00s8b6_ia_pa_installed_activation.md",
)


class InstalledBudgetClosureError(RuntimeError):
    pass


def run_installed_budget_closure(
    environ: Mapping[str, str] | None = None,
    *,
    execute: bool = False,
    root: Path = ROOT,
    journey_runner: Callable[..., Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    source = _source_admission(root)
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {**source, "status": "SOURCE_ADMITTED", "executed": False}

    profile = Path(
        env.get("NEX_MYBEE_LIVE_PROFILE_FILE")
        or root / "reports/private/mybee_product_live_profile.vo00.json"
    )
    password = Path(env.get("NEX_MYBEE_LIVE_INITIAL_PASSWORD_FILE") or "")
    if not profile.is_file() or not password.is_file():
        raise InstalledBudgetClosureError(
            "protected live profile and initial password files are required"
        )
    env["NEX_MYBEE_LIVE_PROFILE_FILE"] = str(profile.resolve())
    env["NEX_MYBEE_LIVE_INITIAL_PASSWORD_FILE"] = str(password.resolve())
    checkpoint_root = Path(
        env.get("NEX_MYBEE_LIVE_CHECKPOINT_ROOT")
        or root / "reports/private/mybee-live-checkpoints"
    )
    checkpoint_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    run_id = str(
        env.get("NEX_MYBEE_LIVE_RUN_ID")
        or "w80-ca00s8b7-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    )
    runner = journey_runner or q2._execute

    detailed = _run_mode(
        runner,
        env,
        root=root,
        mode="ACCOUNT_DETAILED",
        run_id=f"{run_id}-detailed",
        checkpoint_root=checkpoint_root,
        screenshot_dir=SCREENSHOT_ROOT / "account-detailed",
        report_path=root
        / "reports/deployment/mybee-w80-ca00s8b7-account-detailed.json",
        browser_report_path=root
        / "reports/deployment/mybee-w80-ca00s8b7-account-detailed-browser.json",
    )
    rough = _run_mode(
        runner,
        env,
        root=root,
        mode="ROUGH",
        run_id=f"{run_id}-rough",
        checkpoint_root=checkpoint_root,
        screenshot_dir=SCREENSHOT_ROOT / "rough-detail",
        report_path=root / "reports/deployment/mybee-w80-ca00s8b7-rough-detail.json",
        browser_report_path=root
        / "reports/deployment/mybee-w80-ca00s8b7-rough-detail-browser.json",
    )
    result = {
        **source,
        "status": "PASS",
        "executed": True,
        "detailed_journey": detailed,
        "rough_detail_journey": rough,
        "actual_test_postgres": True,
        "actual_compose": True,
        "actual_playwright": True,
        "remote_ia_evidence": "docs/slices/mybee_phase1_w80_ca00s8b6_ia_pa_installed_activation.md",
        "restart_replay": True,
        "zero_residue": bool(
            detailed.get("zero_residue") and rough.get("zero_residue")
        ),
        "screenshot_count": int(detailed.get("screenshot_count", 0))
        + int(rough.get("screenshot_count", 0)),
        "secret_included": False,
        "contact_values_included": False,
    }
    if not result["zero_residue"]:
        raise InstalledBudgetClosureError("installed Budget cleanup left residue")
    report = Path(env.get("NEX_MYBEE_W80_CA00S8B7_REPORT") or DEFAULT_REPORT)
    report.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    report.write_text(
        json.dumps(result, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )
    return result


def _run_mode(
    runner: Callable[..., Mapping[str, Any]],
    env: Mapping[str, str],
    *,
    root: Path,
    mode: str,
    run_id: str,
    checkpoint_root: Path,
    screenshot_dir: Path,
    report_path: Path,
    browser_report_path: Path,
) -> dict[str, Any]:
    mode_env = {
        **env,
        "NEX_MYBEE_W80_CA00Q2_BUDGET_MODE": mode,
        "NEX_MYBEE_W80_CA00Q2_BUDGET_AMOUNT": str(
            env.get("NEX_MYBEE_W80_CA00S8B7_BUDGET_AMOUNT") or "1000000"
        ),
        "NEX_MYBEE_LIVE_RUN_ID": run_id,
        "NEX_MYBEE_LIVE_CHECKPOINT_ROOT": str(checkpoint_root),
    }

    def live_hook(**values: Any) -> Mapping[str, Any]:
        browser_env = _browser_env(
            mode_env,
            values,
            screenshot_dir=screenshot_dir,
        )
        phase = "budget-amendment" if mode == "ACCOUNT_DETAILED" else "budget-detail"
        browser = q2._run_browser(browser_env, phase=phase)
        q2._require_pass(browser, phase)
        spending_authority = str(browser.get("spending_authority") or "")
        if spending_authority not in {"AVAILABLE", "BLOCKED"}:
            raise InstalledBudgetClosureError(
                f"{mode} browser omitted authoritative spending authority"
            )
        binding_required = spending_authority == "AVAILABLE"
        project = values["state"]["project"]
        database = _budget_database_evidence(
            values["urls"]["nex-eos"],
            tenant_id=str(values["admitted"].profile["tenant"]["tenant_id"]),
            project_request_code=str(project["project_request_code"]),
            project_code=str(project["approved_project_code"]),
            expected_mode=mode,
            amendment_required=mode == "ACCOUNT_DETAILED",
            binding_required=binding_required,
        )
        if not all(database["checks"].values()):
            failed = [key for key, passed in database["checks"].items() if not passed]
            raise InstalledBudgetClosureError(
                f"{mode} live database invariants failed: " + ",".join(failed)
            )
        values["state"]["budget_extension"] = database
        return {"browser": browser, "database": database}

    def post_restart_hook(**values: Any) -> Mapping[str, Any]:
        project = values["state"]["project"]
        previous = values["state"]["budget_extension"]
        database = _budget_database_evidence(
            values["urls"]["nex-eos"],
            tenant_id=str(values["admitted"].profile["tenant"]["tenant_id"]),
            project_request_code=str(project["project_request_code"]),
            project_code=str(project["approved_project_code"]),
            expected_mode=mode,
            amendment_required=mode == "ACCOUNT_DETAILED",
            binding_required=bool(previous["binding_required"]),
        )
        checks = {
            "database_checks_pass": all(database["checks"].values()),
            "initial_request_stable": database["initial_requests"]
            == previous["initial_requests"],
            "budget_stable": database["budgets"] == previous["budgets"],
            "binding_stable": database["bindings"] == previous["bindings"],
            "amendment_stable": database["amendment_requests"]
            == previous["amendment_requests"],
        }
        if not all(checks.values()):
            raise InstalledBudgetClosureError(
                f"{mode} restart invariants failed"
            )
        return {"status": "PASS", "checks": checks, "database": database}

    result = dict(
        runner(
            mode_env,
            root=root,
            extension_live_hook=live_hook,
            extension_post_restart_hook=post_restart_hook,
            schema_prefix=(
                "w80_ca00s8b7_detailed"
                if mode == "ACCOUNT_DETAILED"
                else "w80_ca00s8b7_rough"
            ),
            screenshot_dir=screenshot_dir,
            report_path=report_path,
            browser_report_path=browser_report_path,
        )
    )
    if result.get("status") != "PASS":
        raise InstalledBudgetClosureError(f"{mode} installed journey failed")
    return result


def _browser_env(
    env: Mapping[str, str],
    values: Mapping[str, Any],
    *,
    screenshot_dir: Path,
) -> dict[str, str]:
    admitted = values["admitted"]
    return {
        **values["browser_env"],
        **env,
        "NEX_MYBEE_W80_CA00Q2_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00Q2_SCREENSHOT_DIR": str(screenshot_dir),
        "NEX_MYBEE_W80_CA00Q2_TENANT_ID": str(
            admitted.profile["tenant"]["tenant_id"]
        ),
    }


def _budget_database_evidence(
    database_url: str,
    *,
    tenant_id: str,
    project_request_code: str,
    project_code: str,
    expected_mode: str,
    amendment_required: bool,
    binding_required: bool,
) -> dict[str, Any]:
    engine = create_engine(sqlalchemy_database_url(database_url), poolclass=NullPool)
    try:
        with engine.connect() as connection:
            initial_requests = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT r.request_id::text, r.state, r.amendment_kind, "
                        "v.source_kind, v.source_project_request_code, "
                        "v.source_application_revision, v.source_budget_intent_hash, "
                        "v.authority_kind "
                        "FROM eos_budget_request r JOIN eos_budget_request_revision v "
                        "ON v.tenant_id=r.tenant_id AND v.request_id=r.request_id "
                        "AND v.revision_no=r.current_revision_no "
                        "WHERE r.tenant_id=:tenant AND r.amendment_kind='INITIAL' "
                        "AND v.source_project_request_code=:request_code "
                        "ORDER BY r.request_id"
                    ),
                    {"tenant": tenant_id, "request_code": project_request_code},
                ).mappings()
            ]
            budgets = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT b.budget_id::text, b.budget_version, b.state, "
                        "b.approved_proof, b.source_ref, b.source_hash "
                        "FROM eos_budget b JOIN eos_budget_request r "
                        "ON r.tenant_id=b.tenant_id "
                        "AND b.source_ref=('eos.budget-request:' || "
                        "r.request_id::text || ':revision:' || "
                        "r.current_revision_no::text) "
                        "JOIN eos_budget_request_revision v "
                        "ON v.tenant_id=r.tenant_id AND v.request_id=r.request_id "
                        "AND v.revision_no=r.current_revision_no "
                        "WHERE r.tenant_id=:tenant AND r.amendment_kind='INITIAL' "
                        "AND v.source_project_request_code=:request_code "
                        "ORDER BY b.budget_id, b.budget_version"
                    ),
                    {"tenant": tenant_id, "request_code": project_request_code},
                ).mappings()
            ]
            bindings = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT binding_id::text, binding_version, project_code, "
                        "budget_id::text, budget_version, allocation_limit_amount::text, "
                        "authority_basis_kind, authority_basis_ref, state "
                        "FROM eos_project_budget_binding WHERE tenant_id=:tenant "
                        "AND project_code=:project ORDER BY binding_id, binding_version"
                    ),
                    {"tenant": tenant_id, "project": project_code},
                ).mappings()
            ]
            amendment_requests = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT r.request_id::text, r.state, r.amendment_kind, "
                        "v.rationale, l.project_code, l.account_code, "
                        "l.amount::text, l.change_direction "
                        "FROM eos_budget_request r JOIN eos_budget_request_revision v "
                        "ON v.tenant_id=r.tenant_id AND v.request_id=r.request_id "
                        "AND v.revision_no=r.current_revision_no "
                        "JOIN eos_budget_request_line l ON l.tenant_id=v.tenant_id "
                        "AND l.request_id=v.request_id AND l.revision_no=v.revision_no "
                        "WHERE r.tenant_id=:tenant AND r.amendment_kind<>'INITIAL' "
                        "AND l.project_code=:project ORDER BY r.request_id, l.line_no"
                    ),
                    {"tenant": tenant_id, "project": project_code},
                ).mappings()
            ]
    finally:
        engine.dispose()
    checks = {
        "single_initial_request": len(initial_requests) == 1,
        "initial_request_approved": bool(
            initial_requests and initial_requests[0]["state"] == "APPROVED"
        ),
        "initial_source_bound": bool(
            initial_requests
            and initial_requests[0]["source_project_request_code"]
            == project_request_code
            and initial_requests[0]["source_budget_intent_hash"]
        ),
        "initial_budget_available": bool(
            budgets and all(row["state"] == "APPROVED" for row in budgets)
        ),
        "budget_binding_matches_partition": (
            len(bindings) >= 1 if binding_required else not bindings
        ),
        "committee_authority_basis": bool(
            initial_requests
            and all(
                row["authority_kind"] == "PROJECT_COMMITTEE_INITIAL"
                for row in initial_requests
            )
            and all(
                row["authority_basis_kind"] == "PROJECT_COMMITTEE_INITIAL"
                for row in bindings
            )
        ),
        "amendment_submission": (
            bool(amendment_requests)
            and all(row["state"] == "SUBMITTED" for row in amendment_requests)
            if amendment_required
            else not amendment_requests
        ),
    }
    evidence = {
        "schema_version": "mybee_w80_ca00s8b7_budget_database_evidence.v1",
        "tenant_id": tenant_id,
        "project_request_code": project_request_code,
        "project_code": project_code,
        "expected_mode": expected_mode,
        "binding_required": binding_required,
        "checks": checks,
        "initial_requests": initial_requests,
        "budgets": budgets,
        "bindings": bindings,
        "amendment_requests": amendment_requests,
        "secret_included": False,
    }
    return {**evidence, "evidence_hash": semantic_sha256_hash_ref(evidence)}


def _source_admission(root: Path) -> dict[str, Any]:
    missing = [path for path in REQUIRED_FILES if not (root / path).is_file()]
    if missing:
        raise InstalledBudgetClosureError(
            "W80-CA00S.8B.7 source artifacts are missing: " + ",".join(missing)
        )
    browser = (root / REQUIRED_FILES[0]).read_text(encoding="utf-8")
    page = (root / REQUIRED_FILES[1]).read_text(encoding="utf-8")
    required_markers = (
        "budget-detail",
        "budget-amendment",
        "NEX_MYBEE_W80_CA00Q2_BUDGET_MODE",
        "상세 예산 확정",
        'authority_role: "finance_approver"',
        'name: "담당하기"',
    )
    source = browser + "\n" + page
    absent = [marker for marker in required_markers if marker not in source]
    if absent:
        raise InstalledBudgetClosureError(
            "installed Budget journey markers are missing: " + ",".join(absent)
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00S.8B.7",
        "source_admitted": True,
        "actual_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "detailed_journey_required": True,
        "rough_detail_journey_required": True,
        "later_amendment_required": True,
        "remote_ia_evidence_reused_from": "W80-CA00S.8B.6",
        "canonical_full_gate_profile": "ca00i7",
        "repository_full_gate_required": True,
        "new_database_migration": False,
        "new_queue_or_table": False,
        "secret_included": False,
    }


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00s8b7=" + str(result["status"]).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "screenshots=" + str(result.get("screenshot_count", 0)),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00S.8B.7 installed Budget closure."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_installed_budget_closure(execute=args.execute)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True, default=str)
    )
    return 0 if result["status"] in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
