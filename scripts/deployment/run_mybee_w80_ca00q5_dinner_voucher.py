#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "scripts/deployment", "domains/mybee"):
    sys.path.insert(0, str(ROOT / relative))

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w70_cp_m1_product_golden_journey as m1_acceptance
import run_mybee_w80_ca00q4_three_stage_approval as q4
from mybee_ax.orchestration.expense_account_policy import (
    ExpenseAccountSelection,
    load_expense_account_policy,
)
from nex_runtime.canonical_generation_binding import CANONICAL_GENERATION_BINDING
from nex_runtime.database import sqlalchemy_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00Q5_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00q5_dinner_voucher.v1"
PLAYWRIGHT_RUNNER = ROOT / (
    "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q5DinnerVoucher.mjs"
)
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00q5-dinner-voucher.json"
DEFAULT_BROWSER_REPORT = ROOT / (
    "reports/deployment/mybee-w80-ca00q5-browser-evidence.json"
)
PRIVATE_FAILURE_LOG = ROOT / ("reports/private/mybee-w80-ca00q5-runtime-failure.log")
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00q5-dinner-voucher"


class DinnerVoucherJourneyError(RuntimeError):
    pass


def expense_scenario(
    *,
    expense: Mapping[str, Any],
    scenario_id: str,
    project_code: str,
    company_code: str,
) -> dict[str, Any]:
    return {
        "scenario_id": scenario_id,
        "prompt": (
            f"회사 코드 {company_code} 기준으로 {expense['expense_date']} 공급사 "
            f"{expense['counterparty']}의 {expense['currency']} {expense['amount']} "
            f"{expense['title']} 비용을 Project {project_code}의 품의서와 전표로 "
            f"처리해줘. 비용 목적은 {expense['expense_purpose']}, 정산 방식은 "
            f"{expense['settlement_method']}, 증빙 종류는 {expense['evidence_kind']}이고 "
            f"비용 원천은 {expense['source_kind']}이야. 품의 제목은 "
            f"{expense['title']} 비용 품의이고 Project 원가 배부는 수행하지 마."
        ),
        "expected_business_stages": 2,
        "outcome": "ACCOUNTING_CORRECTION",
    }


def expected_account_selection(
    expense: Mapping[str, Any],
) -> ExpenseAccountSelection:
    return load_expense_account_policy().select(
        {
            "expense_purpose": expense["expense_purpose"],
            "settlement_method": expense["settlement_method"],
            "evidence_kind": expense["evidence_kind"],
            "currency": expense["currency"],
        }
    )


def run_dinner_voucher(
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
        profile = admitted.profile
        requester = _actor(
            profile, profile["scenarios"]["proposal_two_stage"]["requester_alias"]
        )
        approvers = _business_approvers(profile, requester, count=2)
        accounting = _authority_actor(profile, "ACCOUNTING_APPROVER")
        tenant_admin = _actor(profile, "tenant_admin")
        expense = profile["scenarios"]["expenses"]["dinner"]
        project_code = str(values["state"]["project"]["approved_project_code"])
        company_code = str(profile["tenant"]["legal_entity"]["company_code"])
        scenario = expense_scenario(
            expense=expense,
            scenario_id="dinner-expense",
            project_code=project_code,
            company_code=company_code,
        )
        account_selection = expected_account_selection(expense)
        semantics = {
            "operation": "dinner-voucher-accounting-correction-posting",
            "profile_hash": admitted.profile_hash,
            "project_code": project_code,
            "expense_hash": semantic_sha256_hash_ref(expense),
        }
        actors = (requester, *approvers, accounting)
        started = values["store"].begin_stage(
            "TEST_MYBEE_005",
            stage_semantics=semantics,
            tenant_id=str(profile["tenant"]["tenant_id"]),
            actor_aliases=tuple(str(actor["alias"]) for actor in actors),
        )
        browser_env = {
            **values["browser_env"],
            "NEX_MYBEE_W80_CA00Q5_WEB_URL": "https://ae.nex-staging.test:8443",
            "NEX_MYBEE_W80_CA00Q5_SCREENSHOT_DIR": str(values["screenshot_dir"]),
            "NEX_MYBEE_W80_CA00Q5_TENANT_ID": str(profile["tenant"]["tenant_id"]),
            "NEX_MYBEE_W80_CA00Q5_SCENARIOS_JSON": json.dumps(
                [scenario], separators=(",", ":")
            ),
            "NEX_MYBEE_W80_CA00Q5_REQUESTER_EMPLOYEE_ID": str(requester["employee_id"]),
            "NEX_MYBEE_W80_CA00Q5_REQUESTER_SUBJECT_ID": str(requester["employee_id"]),
            "NEX_MYBEE_W80_CA00Q5_REQUESTER_DISPLAY_NAME": str(
                requester["display_name"]
            ),
            "NEX_MYBEE_W80_CA00Q5_REQUESTER_PASSWORD": admitted.initial_password,
            "NEX_MYBEE_W80_CA00Q5_BUSINESS_EMPLOYEE_ID": str(
                approvers[0]["employee_id"]
            ),
            "NEX_MYBEE_W80_CA00Q5_BUSINESS_SUBJECT_ID": str(
                approvers[0]["employee_id"]
            ),
            "NEX_MYBEE_W80_CA00Q5_BUSINESS_PASSWORD": admitted.initial_password,
            "NEX_MYBEE_W80_CA00Q5_BUSINESS_APPROVERS_JSON": json.dumps(
                [
                    {
                        "employee_id": actor["employee_id"],
                        "subject_id": actor["employee_id"],
                        "password": admitted.initial_password,
                    }
                    for actor in approvers
                ],
                separators=(",", ":"),
            ),
            "NEX_MYBEE_W80_CA00Q5_ACCOUNTING_EMPLOYEE_ID": str(
                accounting["employee_id"]
            ),
            "NEX_MYBEE_W80_CA00Q5_ACCOUNTING_PASSWORD": admitted.initial_password,
            "NEX_MYBEE_W80_CA00Q5_TENANT_ADMIN_EMPLOYEE_ID": str(
                tenant_admin["employee_id"]
            ),
            "NEX_MYBEE_W80_CA00Q5_TENANT_ADMIN_PASSWORD": admitted.initial_password,
            "NEX_MYBEE_W80_CA00Q5_ACCOUNTING_POSITION_TYPE": str(
                accounting["position_type"]
            ),
            "NEX_MYBEE_W80_CA00Q5_POLICY_EFFECTIVE_FROM": str(expense["expense_date"]),
        }
        try:
            browser = _run_browser(browser_env)
        except DinnerVoucherJourneyError as exc:
            diagnostic = _capture_runtime_failure_logs(values["runtime_env"], root=root)
            raise DinnerVoucherJourneyError(
                f"{exc}; runtime_diagnostic={json.dumps(diagnostic, sort_keys=True)}"
            ) from exc
        database = _database_evidence(
            values["urls"],
            tenant_id=str(profile["tenant"]["tenant_id"]),
            interaction_id=str(browser["scenarios"][0]["interaction_id"]),
            candidate_id=str(browser["scenarios"][0]["candidate_id"]),
            project_code=project_code,
            expected_account_selection=account_selection,
        )
        if not all(database["checks"].values()):
            failed = sorted(
                name for name, passed in database["checks"].items() if not passed
            )
            raise DinnerVoucherJourneyError(
                "CA00Q.5 database invariants failed: " + ",".join(failed)
            )
        completed = values["store"].complete_stage(
            "TEST_MYBEE_005",
            stage_semantic_hash=str(started["stage_semantic_hash"]),
            terminal_status="PASSED",
            authoritative_resource_refs={
                "spend_execution": "eos.spend-execution:"
                + database["lineage"]["spend_execution_id"],
                "voucher_candidate": "eos.voucher-candidate:"
                + database["lineage"]["candidate_id"],
                "journal": "eos.journal:" + database["lineage"]["journal_id"],
            },
            resource_versions={
                "candidate_revision": int(database["candidate"]["current_revision_no"]),
                "evidence_count": int(database["counts"]["spend_evidence"]),
            },
            authority_receipt_refs={
                "accounting_rejected_case": database["lineage"]["rejected_case_id"],
                "accounting_approved_case": database["lineage"]["approved_case_id"],
            },
            result_hashes={
                "browser": semantic_sha256_hash_ref(browser),
                "database": str(database["evidence_hash"]),
            },
            evidence_manifest_ref=str(DEFAULT_BROWSER_REPORT.relative_to(root)),
        )
        state.update(
            semantics=semantics,
            actor_aliases=tuple(str(actor["alias"]) for actor in actors),
            browser=browser,
            database=database,
            browser_env=browser_env,
        )
        return {
            "status": "PASS",
            "browser": browser,
            "database": database,
            "checkpoint": completed,
            "actual_postgres": True,
            "actual_playwright": True,
            "actual_remote_generation": True,
            "provider_model_ref": CANONICAL_GENERATION_BINDING.model_name,
            "provider_model_revision": CANONICAL_GENERATION_BINDING.model_revision,
            "secret_included": False,
            "raw_prompt_included": False,
        }

    def post_restart_extension(**values: Any) -> Mapping[str, Any]:
        admitted = values["admitted"]
        current = _database_evidence(
            values["urls"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            interaction_id=str(state["browser"]["scenarios"][0]["interaction_id"]),
            candidate_id=str(state["browser"]["scenarios"][0]["candidate_id"]),
            project_code=str(values["state"]["project"]["approved_project_code"]),
            expected_account_selection=expected_account_selection(
                admitted.profile["scenarios"]["expenses"]["dinner"]
            ),
        )
        replay = values["store"].begin_stage(
            "TEST_MYBEE_005",
            stage_semantics=state["semantics"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            actor_aliases=state["actor_aliases"],
        )
        checks = {
            "database_checks_pass": all(current["checks"].values()),
            "candidate_stable": current["candidate"] == state["database"]["candidate"],
            "spend_execution_stable": current["spend_execution"]
            == state["database"]["spend_execution"],
            "revisions_stable": current["revisions"] == state["database"]["revisions"],
            "evidence_stable": current["spend_evidence"]
            == state["database"]["spend_evidence"],
            "journal_stable": current["journal"] == state["database"]["journal"],
            "checkpoint_exact_replay": replay.get("replay") is True,
        }
        if not all(checks.values()):
            raise DinnerVoucherJourneyError(
                "CA00Q.5 post-restart invariants failed: "
                + ",".join(name for name, passed in checks.items() if not passed)
            )
        return {
            "status": "PASS",
            "checks": checks,
            "database": current,
            "secret_included": False,
            "raw_prompt_included": False,
        }

    runtime_env = {
        **env,
        q4.EXECUTION_ENV: "1",
        "NEX_CANONICAL_PLATFORM_SEMANTIC_CALIBRATION_POLICIES_JSON": (
            m1_acceptance._semantic_calibration_json(
                model_ref=CANONICAL_GENERATION_BINDING.model_revision
            )
        ),
    }
    result = q4.run_three_stage_approval(
        runtime_env,
        execute=True,
        root=root,
        extension_live_hook=live_extension,
        extension_post_restart_hook=post_restart_extension,
        schema_prefix="w80_ca00q5",
        screenshot_dir=SCREENSHOT_DIR,
        report_path=DEFAULT_REPORT,
        browser_report_path=DEFAULT_BROWSER_REPORT,
        additional_services=("nex-ae-web", "nex-mo"),
    )
    return {
        **source,
        **result,
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.5",
    }


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        PLAYWRIGHT_RUNNER,
        root / "apps/nex-ae-web/scripts/runMyBeeW80Ca00G7ProtectedMatrix.mjs",
        root / "scripts/deployment/run_mybee_w80_ca00q4_three_stage_approval.py",
        root / "services/nex-eos/nex_eos/business_voucher_drafts.py",
        root / "services/nex-eos/nex_eos/spend_executions.py",
        root / "services/nex-eos/nex_eos/voucher_candidates.py",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise DinnerVoucherJourneyError(
            "CA00Q.5 source artifacts are missing: " + ",".join(missing)
        )
    package = json.loads((root / "apps/nex-ae-web/package.json").read_text())
    if "smoke:mybee-w80-ca00q5-dinner-voucher" not in package.get("scripts", {}):
        raise DinnerVoucherJourneyError("CA00Q.5 Playwright command is not registered")
    browser_source = required[1].read_text(encoding="utf-8")
    markers = (
        "ACCOUNTING_CORRECTION",
        "protectedCorrectionEvidenceFile",
        'getByLabel("보완 증빙 파일"',
        "VOUCHER_CORRECTION_SUBMITTED",
        "NSL_WRITE",
    )
    absent = [marker for marker in markers if marker not in browser_source]
    if absent:
        raise DinnerVoucherJourneyError(
            "CA00Q.5 browser contract markers are missing: " + ",".join(absent)
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.5",
        "source_admitted": True,
        "stateful_parent": "W80-CA00Q.4",
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": True,
        "accounting_policy_product_provisioning_required": True,
        "accounting_rejection_required": True,
        "revision_scoped_evidence_required": True,
        "immutable_posting_required": True,
        "direct_business_database_writes_admissible": False,
        "secret_included": False,
        "raw_prompt_included": False,
    }


def _run_browser(env: Mapping[str, str]) -> dict[str, Any]:
    completed = subprocess.run(
        ("node", str(PLAYWRIGHT_RUNNER)),
        cwd=ROOT / "apps/nex-ae-web",
        env=dict(env),
        capture_output=True,
        text=True,
        timeout=5400,
        check=False,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise DinnerVoucherJourneyError(
            "CA00Q.5 Playwright output is invalid: " + completed.stderr[-2000:]
        ) from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        raise DinnerVoucherJourneyError(
            "CA00Q.5 Playwright failed: "
            + str(result.get("failure_code") or completed.stderr[-2000:])
        )
    return result


def _capture_runtime_failure_logs(
    runtime_env: Mapping[str, str], *, root: Path
) -> dict[str, Any]:
    completed = installed._compose(
        runtime_env,
        root=root,
        arguments=(
            "logs",
            "--no-color",
            "--tail",
            "500",
            "nex-ae-api",
            "nex-ae-agent-runtime-worker",
            "nex-mo",
        ),
        check=False,
    )
    PRIVATE_FAILURE_LOG.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    PRIVATE_FAILURE_LOG.write_text(completed.stdout, encoding="utf-8")
    PRIVATE_FAILURE_LOG.chmod(0o600)
    return {
        "schema_version": "mybee_w80_ca00q5_runtime_failure_diagnostic.v1",
        "status": "CAPTURED" if completed.stdout.strip() else "EMPTY",
        "services": [
            "nex-ae-api",
            "nex-ae-agent-runtime-worker",
            "nex-mo",
        ],
        "log_ref": str(PRIVATE_FAILURE_LOG.relative_to(root)),
        "log_bytes": len(completed.stdout.encode("utf-8")),
        "protected_evidence": True,
        "secret_included": False,
    }


def _database_evidence(
    urls: Mapping[str, str],
    *,
    tenant_id: str,
    interaction_id: str,
    candidate_id: str,
    project_code: str,
    expected_account_selection: ExpenseAccountSelection,
) -> dict[str, Any]:
    eos = create_engine(sqlalchemy_database_url(urls["nex-eos"]), poolclass=NullPool)
    ae = create_engine(sqlalchemy_database_url(urls["nex-ae-api"]), poolclass=NullPool)
    try:
        with eos.connect() as connection:
            candidates = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT candidate_id::text, state, project_code, "
                        "current_revision_no, spend_execution_id::text, source_kind "
                        "FROM eos_voucher_candidate WHERE tenant_id=:tenant "
                        "AND candidate_id=:candidate"
                    ),
                    {"tenant": tenant_id, "candidate": candidate_id},
                ).mappings()
            ]
            if len(candidates) != 1:
                raise DinnerVoucherJourneyError(
                    "CA00Q.5 expected the browser-bound VoucherCandidate"
                )
            candidate = candidates[0]
            if str(candidate["candidate_id"]) != candidate_id:
                raise DinnerVoucherJourneyError("CA00Q.5 Candidate identity drift")
            spend_rows = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT execution_id::text, envelope_id::text, state, "
                        "execution_date::text, original_currency, "
                        "executed_amount::text, "
                        "source_type, source_ref, replay_key, semantic_hash "
                        "FROM eos_spend_execution WHERE tenant_id=:tenant "
                        "AND execution_id=:execution"
                    ),
                    {
                        "tenant": tenant_id,
                        "execution": str(candidate["spend_execution_id"]),
                    },
                ).mappings()
            ]
            revisions = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT revision_no, candidate_hash, evidence_set_hash, "
                        "evidence_snapshot FROM eos_voucher_candidate_revision "
                        "WHERE tenant_id=:tenant AND candidate_id=:candidate "
                        "ORDER BY revision_no"
                    ),
                    {"tenant": tenant_id, "candidate": candidate_id},
                ).mappings()
            ]
            spend_evidence = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT evidence_id::text, evidence_hash, display_name, "
                        "content_sha256 FROM eos_spend_evidence "
                        "WHERE tenant_id=:tenant AND execution_id=:execution "
                        "ORDER BY evidence_id"
                    ),
                    {
                        "tenant": tenant_id,
                        "execution": str(candidate["spend_execution_id"]),
                    },
                ).mappings()
            ]
            cases = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT case_id::text, subject_revision, state FROM "
                        "eos_scoped_approval_case WHERE tenant_id=:tenant "
                        "AND purpose='ACCOUNTING_POSTING' "
                        "AND subject_ref LIKE :candidate ORDER BY subject_revision"
                    ),
                    {"tenant": tenant_id, "candidate": f"%{candidate_id}%"},
                ).mappings()
            ]
            journal_rows = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT journal_id::text, journal_no, candidate_id::text, state "
                        "FROM eos_journal_header WHERE tenant_id=:tenant "
                        "AND candidate_id=:candidate"
                    ),
                    {"tenant": tenant_id, "candidate": candidate_id},
                ).mappings()
            ]
            candidate_lines = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT l.line_no, l.account_id::text, a.account_code, "
                        "a.name AS account_name, l.debit_original::text, "
                        "l.credit_original::text, l.original_currency, "
                        "l.budget_commitment_id::text, "
                        "array_remove(array_agg(DISTINCT "
                        "e.semantic_key), NULL) AS semantic_keys "
                        "FROM eos_voucher_candidate_line l "
                        "JOIN eos_account a ON a.tenant_id=l.tenant_id "
                        "AND a.account_id=l.account_id "
                        "LEFT JOIN eos_coa_account_binding b ON "
                        "b.tenant_id=l.tenant_id AND b.account_id=l.account_id "
                        "LEFT JOIN eos_coa_entry e ON e.entry_id=b.entry_id "
                        "WHERE l.tenant_id=:tenant AND l.candidate_id=:candidate "
                        "AND l.revision_no=:revision "
                        "GROUP BY l.line_no, l.account_id, a.account_code, a.name, "
                        "l.debit_original, l.credit_original, l.original_currency, "
                        "l.budget_commitment_id ORDER BY l.line_no"
                    ),
                    {
                        "tenant": tenant_id,
                        "candidate": candidate_id,
                        "revision": candidate["current_revision_no"],
                    },
                ).mappings()
            ]
            budget_lineage = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT l.revision_no, l.line_no, l.account_id::text, "
                        "l.project_code, l.debit_original::text, "
                        "l.credit_original::text, l.original_currency, "
                        "l.budget_commitment_id::text "
                        "FROM eos_voucher_candidate_line l "
                        "WHERE l.tenant_id=:tenant AND l.candidate_id=:candidate "
                        "ORDER BY l.revision_no, l.line_no"
                    ),
                    {"tenant": tenant_id, "candidate": candidate_id},
                ).mappings()
            ]
            budget_commitments = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT c.commitment_id::text, c.project_code, "
                        "c.account_id::text, c.account_code, c.currency, "
                        "c.authorized_amount::text, c.consumed_amount::text, "
                        "c.state, c.source_kind, c.source_ref, c.semantic_hash "
                        "FROM eos_budget_commitment c WHERE c.tenant_id=:tenant "
                        "AND c.commitment_id IN (SELECT DISTINCT "
                        "l.budget_commitment_id FROM eos_voucher_candidate_line l "
                        "WHERE l.tenant_id=:tenant AND l.candidate_id=:candidate "
                        "AND l.budget_commitment_id IS NOT NULL) "
                        "ORDER BY c.created_at, c.commitment_id"
                    ),
                    {"tenant": tenant_id, "candidate": candidate_id},
                ).mappings()
            ]
            budget_consumptions = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT consumption_id::text, commitment_id::text, "
                        "journal_id::text, journal_line_no, candidate_id::text, "
                        "candidate_revision, consumed_amount::text, currency, "
                        "consumption_hash FROM eos_budget_journal_consumption "
                        "WHERE tenant_id=:tenant AND candidate_id=:candidate "
                        "ORDER BY journal_line_no, consumption_id"
                    ),
                    {"tenant": tenant_id, "candidate": candidate_id},
                ).mappings()
            ]
            journal_lines = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT line_no, candidate_source_line_no, account_id::text, "
                        "account_code_snapshot, account_name_snapshot, "
                        "debit_original::text, credit_original::text "
                        "FROM eos_journal_line WHERE tenant_id=:tenant "
                        "AND journal_id=:journal ORDER BY line_no"
                    ),
                    {
                        "tenant": tenant_id,
                        "journal": (
                            journal_rows[0]["journal_id"]
                            if len(journal_rows) == 1
                            else "00000000-0000-0000-0000-000000000000"
                        ),
                    },
                ).mappings()
            ]
        with ae.connect() as connection:
            result_count = int(
                connection.execute(
                    text(
                        "SELECT count(DISTINCT r.result_id) FROM ae_agent_result r "
                        "JOIN ae_agent_context c ON c.tenant_id=r.tenant_id "
                        "AND c.agent_execution_id=r.agent_execution_id "
                        "WHERE r.tenant_id=:tenant AND r.status='SUCCEEDED' "
                        "AND c.interaction_id=:interaction"
                    ),
                    {"tenant": tenant_id, "interaction": interaction_id},
                ).scalar_one()
            )
    finally:
        eos.dispose()
        ae.dispose()
    initial_snapshot = revisions[0].get("evidence_snapshot") if revisions else None
    latest_snapshot = revisions[-1].get("evidence_snapshot") if revisions else None
    rejected = [item for item in cases if item["state"] == "REJECTED"]
    approved = [item for item in cases if item["state"] == "APPROVED"]
    journal = journal_rows[0] if len(journal_rows) == 1 else {}
    spend = spend_rows[0] if len(spend_rows) == 1 else {}
    debit_lines = [
        item for item in candidate_lines if Decimal(item["debit_original"]) > 0
    ]
    credit_lines = [
        item for item in candidate_lines if Decimal(item["credit_original"]) > 0
    ]
    expected_semantic_keys = {
        expected_account_selection.debit_semantic_key,
        expected_account_selection.credit_semantic_key,
    }
    observed_semantic_keys = {
        str(key)
        for item in candidate_lines
        for key in (item.get("semantic_keys") or [])
    }
    candidate_by_line = {item["line_no"]: item for item in candidate_lines}
    commitment_by_id = {
        str(item["commitment_id"]): item for item in budget_commitments
    }
    latest_commitment_ids = {
        str(item["budget_commitment_id"])
        for item in candidate_lines
        if item.get("budget_commitment_id") is not None
    }
    historical_commitment_ids = {
        str(item["budget_commitment_id"])
        for item in budget_lineage
        if item.get("budget_commitment_id") is not None
    }
    debit_total = sum(Decimal(item["debit_original"]) for item in debit_lines)
    checks = {
        "browser_bound_candidate_resolved": str(candidate["candidate_id"])
        == candidate_id,
        "one_bound_spend_execution": len(spend_rows) == 1
        and spend.get("state") == "POSTED",
        "candidate_posted": candidate["state"] == "POSTED",
        "project_attribution_preserved": candidate["project_code"] == project_code,
        "revision_history_append_only": len(revisions) >= 3
        and [item["revision_no"] for item in revisions]
        == list(range(1, len(revisions) + 1)),
        "historical_evidence_snapshot_preserved": isinstance(initial_snapshot, list)
        and len(initial_snapshot) == 1,
        "corrected_revision_has_two_evidence_items": isinstance(latest_snapshot, list)
        and len(latest_snapshot) == 2,
        "revision_evidence_hash_changed": len(revisions) >= 2
        and revisions[0]["evidence_set_hash"] != revisions[-1]["evidence_set_hash"],
        "two_immutable_spend_evidence_rows": len(spend_evidence) == 2
        and len({item["evidence_hash"] for item in spend_evidence}) == 2,
        "rejected_case_immutable": len(rejected) == 1,
        "latest_case_approved": len(approved) == 1
        and approved[0]["subject_revision"] == candidate["current_revision_no"],
        "one_immutable_posted_journal": len(journal_rows) == 1
        and journal.get("state") == "POSTED",
        "journal_latest_candidate_linked": journal.get("candidate_id") == candidate_id,
        "semantic_account_pair_selected": len(debit_lines) == 1
        and len(credit_lines) == 1
        and expected_account_selection.debit_semantic_key
        in set(debit_lines[0].get("semantic_keys") or [])
        and expected_account_selection.credit_semantic_key
        in set(credit_lines[0].get("semantic_keys") or []),
        "semantic_account_set_exact": observed_semantic_keys == expected_semantic_keys,
        "foreign_accounts_payable_not_selected": (
            "MB-COA-ACCOUNTS-PAYABLE-FX" not in observed_semantic_keys
        ),
        "journal_account_snapshots_match_candidate": len(journal_lines)
        == len(candidate_lines)
        and all(
            item["candidate_source_line_no"] in candidate_by_line
            and item["account_id"]
            == candidate_by_line[item["candidate_source_line_no"]]["account_id"]
            and item["account_code_snapshot"]
            == candidate_by_line[item["candidate_source_line_no"]]["account_code"]
            and item["account_name_snapshot"]
            == candidate_by_line[item["candidate_source_line_no"]]["account_name"]
            for item in journal_lines
        ),
        "expense_lines_budget_bound": bool(debit_lines)
        and all(item.get("budget_commitment_id") for item in debit_lines),
        "nonexpense_lines_not_budget_bound": all(
            item.get("budget_commitment_id") is None for item in credit_lines
        ),
        "budget_commitment_history_preserved": bool(historical_commitment_ids)
        and historical_commitment_ids == set(commitment_by_id),
        "latest_budget_commitment_consumed": bool(latest_commitment_ids)
        and all(
            commitment_by_id.get(identity, {}).get("state") == "CONSUMED"
            for identity in latest_commitment_ids
        ),
        "budget_consumption_latest_revision_only": bool(budget_consumptions)
        and all(
            item["candidate_id"] == candidate_id
            and item["candidate_revision"] == candidate["current_revision_no"]
            for item in budget_consumptions
        ),
        "budget_consumption_journal_linked": bool(journal)
        and all(
            item["journal_id"] == journal.get("journal_id")
            for item in budget_consumptions
        ),
        "budget_consumption_matches_latest_expense": len(budget_consumptions)
        == len(debit_lines)
        and {item["commitment_id"] for item in budget_consumptions}
        == latest_commitment_ids
        and sum(
            Decimal(item["consumed_amount"]) for item in budget_consumptions
        )
        == debit_total
        and {
            item["currency"] for item in budget_consumptions
        }
        == {item["original_currency"] for item in debit_lines},
        "ia_result_published": result_count == 1,
    }
    evidence = {
        "schema_version": "mybee_w80_ca00q5_database_evidence.v1",
        "counts": {
            "candidate": len(candidates),
            "spend_execution": len(spend_rows),
            "candidate_revision": len(revisions),
            "spend_evidence": len(spend_evidence),
            "accounting_case": len(cases),
            "journal": len(journal_rows),
            "budget_commitment": len(budget_commitments),
            "budget_consumption": len(budget_consumptions),
            "succeeded_result": result_count,
        },
        "lineage": {
            "spend_execution_id": str(candidate["spend_execution_id"]),
            "candidate_id": candidate_id,
            "rejected_case_id": str(rejected[0]["case_id"]) if rejected else "",
            "approved_case_id": str(approved[0]["case_id"]) if approved else "",
            "journal_id": str(journal.get("journal_id") or ""),
            "journal_no": str(journal.get("journal_no") or ""),
            "latest_budget_commitment_ids": sorted(latest_commitment_ids),
            "budget_consumption_ids": sorted(
                str(item["consumption_id"]) for item in budget_consumptions
            ),
        },
        "candidate": candidate,
        "spend_execution": spend,
        "revisions": revisions,
        "spend_evidence": spend_evidence,
        "accounting_cases": cases,
        "journal": journal,
        "candidate_lines": candidate_lines,
        "budget_lineage": budget_lineage,
        "budget_commitments": budget_commitments,
        "budget_consumptions": budget_consumptions,
        "journal_lines": journal_lines,
        "expected_account_selection": {
            "debit_semantic_key": expected_account_selection.debit_semantic_key,
            "credit_semantic_key": expected_account_selection.credit_semantic_key,
            "rule_id": expected_account_selection.rule_id,
            "selection_mode": expected_account_selection.selection_mode,
            "policy_hash": expected_account_selection.policy_hash,
        },
        "checks": checks,
        "secret_included": False,
        "raw_prompt_included": False,
    }
    return {**evidence, "evidence_hash": semantic_sha256_hash_ref(evidence)}


def _actor(profile: Mapping[str, Any], alias: str) -> Mapping[str, Any]:
    matches = [item for item in profile["actors"] if item["alias"] == alias]
    if len(matches) != 1:
        raise DinnerVoucherJourneyError(f"CA00Q.5 actor resolution failed: {alias}")
    return matches[0]


def _authority_actor(profile: Mapping[str, Any], authority: str) -> Mapping[str, Any]:
    matches = [
        item for item in profile["actors"] if authority in item["authority_profiles"]
    ]
    if len(matches) != 1:
        raise DinnerVoucherJourneyError(
            f"CA00Q.5 authority actor resolution failed: {authority}"
        )
    return matches[0]


def _business_approvers(
    profile: Mapping[str, Any], requester: Mapping[str, Any], *, count: int
) -> tuple[Mapping[str, Any], ...]:
    parents = {
        str(item["alias"]): item.get("parent_alias")
        for item in profile["organizations"]
    }
    ancestry: set[str] = set()
    current: str | None = str(requester["organization_alias"])
    while current is not None:
        ancestry.add(current)
        parent = parents.get(current)
        current = str(parent) if parent is not None else None
    rank = {"PART_LEAD": 1, "TEAM_LEAD": 2, "GROUP_LEAD": 3, "CEO": 4}
    matches = sorted(
        (
            item
            for item in profile["actors"]
            if "BUSINESS_APPROVER" in item["authority_profiles"]
            and str(item["organization_alias"]) in ancestry
            and str(item["position_type"]) in rank
        ),
        key=lambda item: rank[str(item["position_type"])],
    )
    if len(matches) < count:
        raise DinnerVoucherJourneyError("CA00Q.5 business approver route is incomplete")
    return tuple(matches[:count])


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00q5_dinner_voucher=" + str(result["status"]).lower(),
            "actual_postgres=" + str(bool(result.get("actual_test_postgres"))).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00Q.5 installed dinner voucher correction journey."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_dinner_voucher(execute=args.execute)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True, default=str)
    )
    return 0 if result["status"] in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
