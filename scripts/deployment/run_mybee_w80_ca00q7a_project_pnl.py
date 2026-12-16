#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "scripts/deployment"):
    sys.path.insert(0, str(ROOT / relative))

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w80_ca00q5_dinner_voucher as q5
import run_mybee_w80_ca00q6_taxi_voucher as q6
from nex_runtime.canonical_generation_binding import CANONICAL_GENERATION_BINDING
from nex_runtime.database import sqlalchemy_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00Q7A_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00q7a_project_pnl_live.v1"
PLAYWRIGHT_RUNNER = ROOT / (
    "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q7aProjectPnl.mjs"
)
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00q7a-project-pnl.json"
DEFAULT_BROWSER_REPORT = ROOT / (
    "reports/deployment/mybee-w80-ca00q7a-browser-evidence.json"
)
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00q7a-project-pnl"
PRIVATE_FAILURE_LOG = ROOT / "reports/private/mybee-w80-ca00q7a-runtime-failure.log"


class ProjectPnlLiveJourneyError(RuntimeError):
    pass


def run_project_pnl(
    environ: Mapping[str, str] | None = None,
    *,
    execute: bool = False,
    root: Path = ROOT,
    extension_live_hook: Callable[..., Mapping[str, Any]] | None = None,
    extension_post_restart_hook: Callable[..., Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    source = _source_admission(root)
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {**source, "status": "SOURCE_ADMITTED", "executed": False}
    state: dict[str, Any] = {}

    def live_extension(**values: Any) -> Mapping[str, Any]:
        profile = values["admitted"].profile
        requester = q5._actor(
            profile, profile["scenarios"]["proposal_two_stage"]["requester_alias"]
        )
        tenant_id = str(profile["tenant"]["tenant_id"])
        project_code = str(values["state"]["project"]["approved_project_code"])
        fiscal_year, period_no = _expense_period(profile)
        journal_ids = _journal_ids(values["q6_state"])
        semantics = {
            "operation": "FINANCE.PROJECT_PNL.RECONCILE",
            "profile_hash": values["admitted"].profile_hash,
            "project_code": project_code,
            "fiscal_year": fiscal_year,
            "period_no": period_no,
            "journal_ids_hash": semantic_sha256_hash_ref(journal_ids),
        }
        started = values["store"].begin_stage(
            "TEST_MYBEE_007",
            stage_semantics=semantics,
            tenant_id=tenant_id,
            actor_aliases=(str(requester["alias"]),),
        )
        try:
            browser = _run_browser(
                _browser_environment(
                    values["browser_env"],
                    profile=profile,
                    initial_password=values["admitted"].initial_password,
                    requester=requester,
                    project_code=project_code,
                    fiscal_year=fiscal_year,
                    period_no=period_no,
                    phase="live",
                )
            )
        except ProjectPnlLiveJourneyError as exc:
            diagnostic = _capture_runtime_failure_logs(
                values["runtime_env"], root=root
            )
            raise ProjectPnlLiveJourneyError(
                f"{exc}; runtime_diagnostic={json.dumps(diagnostic, sort_keys=True)}"
            ) from exc
        database = _database_evidence(
            values["urls"],
            tenant_id=tenant_id,
            interaction_id=str(browser["interaction_id"]),
            project_code=project_code,
            fiscal_year=fiscal_year,
            period_no=period_no,
            journal_ids=journal_ids,
        )
        _require_checks(database["checks"], "live")
        completed = values["store"].complete_stage(
            "TEST_MYBEE_007",
            stage_semantic_hash=str(started["stage_semantic_hash"]),
            terminal_status="PASSED",
            authoritative_resource_refs={
                "project": "eos.project:" + project_code,
                "projection": "eos.project-pnl:"
                + str(database["projection"]["projection_id"]),
            },
            resource_versions={
                "projection_version": int(database["projection"]["projection_version"]),
                "direct_source_pool_count": int(database["counts"]["direct_source_pool"]),
                "budget_projection_count": int(database["counts"]["budget_projection"]),
                "budget_consumption_count": int(database["counts"]["budget_consumption"]),
            },
            authority_receipt_refs={
                "work_intent": str(database["work_intent"]["work_intent_id"]),
            },
            result_hashes={
                "browser": semantic_sha256_hash_ref(browser),
                "database": str(database["evidence_hash"]),
            },
            evidence_manifest_ref=str(DEFAULT_BROWSER_REPORT.relative_to(root)),
        )
        state.update(
            semantics=semantics,
            requester=requester,
            tenant_id=tenant_id,
            project_code=project_code,
            fiscal_year=fiscal_year,
            period_no=period_no,
            journal_ids=journal_ids,
            browser=browser,
            database=database,
        )
        extension = (
            dict(extension_live_hook(**values, q7a_state=state))
            if extension_live_hook is not None
            else None
        )
        return {
            "status": "PASS",
            "browser": browser,
            "database": database,
            "checkpoint": completed,
            "extension": extension,
            "actual_postgres": True,
            "actual_playwright": True,
            "actual_remote_generation": True,
            "provider_model_ref": CANONICAL_GENERATION_BINDING.model_name,
            "provider_model_revision": CANONICAL_GENERATION_BINDING.model_revision,
            "secret_included": False,
            "raw_prompt_included": False,
        }

    def post_restart_extension(**values: Any) -> Mapping[str, Any]:
        browser = _run_browser(
            _browser_environment(
                values["browser_env"],
                profile=values["admitted"].profile,
                initial_password=values["admitted"].initial_password,
                requester=state["requester"],
                project_code=state["project_code"],
                fiscal_year=state["fiscal_year"],
                period_no=state["period_no"],
                phase="post-restart",
            )
        )
        database = _database_evidence(
            values["urls"],
            tenant_id=state["tenant_id"],
            interaction_id=str(browser["interaction_id"]),
            project_code=state["project_code"],
            fiscal_year=state["fiscal_year"],
            period_no=state["period_no"],
            journal_ids=state["journal_ids"],
        )
        replay = values["store"].begin_stage(
            "TEST_MYBEE_007",
            stage_semantics=state["semantics"],
            tenant_id=state["tenant_id"],
            actor_aliases=(str(state["requester"]["alias"]),),
        )
        checks = {
            "database_checks_pass": all(database["checks"].values()),
            "checkpoint_exact_replay": replay.get("replay") is True,
            "projection_version_stable": database["projection"]["projection_version"]
            == state["database"]["projection"]["projection_version"],
            "projection_hash_stable": database["projection"]["projection_hash"]
            == state["database"]["projection"]["projection_hash"],
            "source_pool_count_stable": database["counts"]["direct_source_pool"]
            == state["database"]["counts"]["direct_source_pool"],
            "budget_projection_count_stable": database["counts"]["budget_projection"]
            == state["database"]["counts"]["budget_projection"],
            "budget_reconciliation_stable": database["budget_reconciliation"]
            == state["database"]["budget_reconciliation"],
            "new_interaction_completed": browser["interaction_id"]
            != state["browser"]["interaction_id"],
        }
        _require_checks(checks, "post-restart")
        extension = (
            dict(extension_post_restart_hook(**values, q7a_state=state))
            if extension_post_restart_hook is not None
            else None
        )
        return {
            "status": "PASS",
            "checks": checks,
            "browser": browser,
            "database": database,
            "checkpoint_replay": replay,
            "extension": extension,
            "secret_included": False,
            "raw_prompt_included": False,
        }

    runtime_env = {**env, q6.EXECUTION_ENV: "1"}
    result = q6.run_taxi_voucher(
        runtime_env,
        execute=True,
        root=root,
        extension_live_hook=live_extension,
        extension_post_restart_hook=post_restart_extension,
        schema_prefix="w80_ca00q7a",
        screenshot_dir=SCREENSHOT_DIR,
        report_path=DEFAULT_REPORT,
        browser_report_path=DEFAULT_BROWSER_REPORT,
    )
    screenshot_references = _number_screenshot_evidence(SCREENSHOT_DIR)
    result = _rewrite_screenshot_references(result, screenshot_references)
    final_result = {
        **source,
        **result,
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.7A",
        "stateful_parent": "W80-CA00Q.6",
        "executed": True,
    }
    installed._write_report(DEFAULT_REPORT, final_result)
    if DEFAULT_BROWSER_REPORT.is_file():
        browser_report = json.loads(DEFAULT_BROWSER_REPORT.read_text(encoding="utf-8"))
        installed._write_report(
            DEFAULT_BROWSER_REPORT,
            _rewrite_screenshot_references(browser_report, screenshot_references),
        )
    return final_result


def _number_screenshot_evidence(directory: Path) -> dict[str, str]:
    screenshots = sorted(
        directory.glob("*.png"),
        key=lambda path: (path.stat().st_mtime_ns, path.name),
    )
    staged: list[tuple[Path, Path, str]] = []
    for index, source in enumerate(screenshots, start=1):
        temporary = directory / f".ca00q-screen-{index:03d}.tmp"
        original_name = source.name
        source.rename(temporary)
        staged.append(
            (
                temporary,
                directory / _numbered_screenshot_name(index, original_name),
                original_name,
            )
        )

    references: dict[str, str] = {}
    for temporary, target, original_name in staged:
        temporary.rename(target)
        references[original_name] = target.name
        references[str(directory / original_name)] = str(target)
    return references


def _numbered_screenshot_name(index: int, original_name: str) -> str:
    logical_name = re.sub(r"^(?:\d{3}_)+", "", original_name)
    logical_name = re.sub(r"^\d+[a-zA-Z]*-", "", logical_name, count=1)
    return f"{index:03d}_{logical_name}"


def _rewrite_screenshot_references(value: Any, references: Mapping[str, str]) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _rewrite_screenshot_references(item, references)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_rewrite_screenshot_references(item, references) for item in value]
    if isinstance(value, tuple):
        return tuple(_rewrite_screenshot_references(item, references) for item in value)
    if isinstance(value, str):
        if value in references:
            return references[value]
        for original_name, numbered_name in references.items():
            if "/" not in original_name and value.endswith("/" + original_name):
                return value[: -len(original_name)] + numbered_name
    return value


def _browser_environment(
    base: Mapping[str, str],
    *,
    profile: Mapping[str, Any],
    initial_password: str,
    requester: Mapping[str, Any],
    project_code: str,
    fiscal_year: int,
    period_no: int,
    phase: str,
) -> dict[str, str]:
    return {
        **base,
        "NEX_MYBEE_W80_CA00Q7A_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00Q7A_SCREENSHOT_DIR": str(SCREENSHOT_DIR),
        "NEX_MYBEE_W80_CA00Q7A_TENANT_ID": str(profile["tenant"]["tenant_id"]),
        "NEX_MYBEE_W80_CA00Q7A_REQUESTER_EMPLOYEE_ID": str(
            requester["employee_id"]
        ),
        "NEX_MYBEE_W80_CA00Q7A_REQUESTER_PASSWORD": initial_password,
        "NEX_MYBEE_W80_CA00Q7A_PROJECT_CODE": project_code,
        "NEX_MYBEE_W80_CA00Q7A_FISCAL_YEAR": str(fiscal_year),
        "NEX_MYBEE_W80_CA00Q7A_PERIOD_NO": str(period_no),
        "NEX_MYBEE_W80_CA00Q7A_PHASE": phase,
    }


def _expense_period(profile: Mapping[str, Any]) -> tuple[int, int]:
    values = {
        date.fromisoformat(str(item["expense_date"]))
        for item in profile["scenarios"]["expenses"].values()
    }
    periods = {(item.year, item.month) for item in values}
    if len(periods) != 1:
        raise ProjectPnlLiveJourneyError(
            "CA00Q.7A expense evidence must belong to one accounting period"
        )
    return next(iter(periods))


def _journal_ids(q6_state: Mapping[str, Any]) -> tuple[str, ...]:
    values = tuple(
        sorted(
            str(item["lineage"]["journal_id"])
            for item in q6_state["database"].values()
        )
    )
    if len(values) != 2 or len(set(values)) != 2 or any(not item for item in values):
        raise ProjectPnlLiveJourneyError(
            "CA00Q.7A requires two independent posted Journal identities"
        )
    return values


def _database_evidence(
    urls: Mapping[str, str],
    *,
    tenant_id: str,
    interaction_id: str,
    project_code: str,
    fiscal_year: int,
    period_no: int,
    journal_ids: Sequence[str],
) -> dict[str, Any]:
    eos = create_engine(sqlalchemy_database_url(urls["nex-eos"]), poolclass=NullPool)
    ae = create_engine(sqlalchemy_database_url(urls["nex-ae-api"]), poolclass=NullPool)
    try:
        with eos.connect() as connection:
            scope = connection.execute(
                text(
                    "SELECT p.project_id::text, p.project_code, b.company_id::text, "
                    "a.period_id::text FROM eos_project p JOIN "
                    "eos_project_company_binding b ON b.tenant_id=p.tenant_id "
                    "AND b.project_id=p.project_id JOIN eos_accounting_period a ON "
                    "a.tenant_id=b.tenant_id AND a.company_id=b.company_id WHERE "
                    "p.tenant_id=:tenant AND p.project_code=:project_code AND "
                    "p.status='ACTIVE' AND a.fiscal_year=:fiscal_year AND "
                    "a.period_no=:period_no"
                ),
                {
                    "tenant": tenant_id,
                    "project_code": project_code,
                    "fiscal_year": fiscal_year,
                    "period_no": period_no,
                },
            ).mappings().all()
            if len(scope) != 1:
                raise ProjectPnlLiveJourneyError(
                    "CA00Q.7A Project/period scope did not resolve exactly once"
                )
            current_scope = dict(scope[0])
            pools = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT pool_id::text, journal_id::text, journal_line_no, "
                        "source_project_code, allocation_mode, source_kind, "
                        "eligible_amount_functional::text, source_hash FROM "
                        "eos_cost_source_pool WHERE tenant_id=:tenant AND "
                        "journal_id::text=ANY(:journal_ids) ORDER BY journal_id, "
                        "journal_line_no"
                    ),
                    {"tenant": tenant_id, "journal_ids": list(journal_ids)},
                ).mappings()
            ]
            projections = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT projection_id::text, projection_version, "
                        "project_code, period_id::text, functional_currency, "
                        "reconciliation_status, freshness_status, "
                        "posted_revenue::text, posted_direct_cost::text, "
                        "posted_allocated_cost::text, posted_operating_result::text, "
                        "projection_hash FROM eos_project_pnl_projection WHERE "
                        "tenant_id=:tenant AND company_id=:company_id AND "
                        "project_id=:project_id AND period_id=:period_id ORDER BY "
                        "projection_version"
                    ),
                    {
                        "tenant": tenant_id,
                        "company_id": current_scope["company_id"],
                        "project_id": current_scope["project_id"],
                        "period_id": current_scope["period_id"],
                    },
                ).mappings()
            ]
            budget_projections = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT projection_id::text, budget_id::text, "
                        "budget_version, binding_id::text, binding_version, "
                        "project_id::text, project_code, account_id::text, "
                        "account_code, currency, approved_amount::text, "
                        "reserved_amount::text, committed_amount::text, "
                        "posted_amount::text, available_amount::text, "
                        "authority_hash, watermark_hash FROM "
                        "eos_budget_execution_projection WHERE "
                        "tenant_id=:tenant AND company_id=:company_id AND "
                        "project_id=:project_id ORDER BY account_code, "
                        "binding_id, binding_version"
                    ),
                    {
                        "tenant": tenant_id,
                        "company_id": current_scope["company_id"],
                        "project_id": current_scope["project_id"],
                    },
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
                        "WHERE tenant_id=:tenant AND journal_id::text=ANY(:journal_ids) "
                        "ORDER BY journal_id, journal_line_no, consumption_id"
                    ),
                    {"tenant": tenant_id, "journal_ids": list(journal_ids)},
                ).mappings()
            ]
            cross_tenant = int(
                connection.execute(
                    text(
                        "SELECT count(*) FROM eos_project_pnl_projection WHERE "
                        "tenant_id<>:tenant AND project_code=:project_code"
                    ),
                    {"tenant": tenant_id, "project_code": project_code},
                ).scalar_one()
            )
        with ae.connect() as connection:
            rows = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT i.work_intent_id::text, i.intent_json, r.status "
                        "FROM ae_agent_execution e JOIN ae_work_intent i ON "
                        "i.tenant_id=e.tenant_id AND i.agent_execution_id="
                        "e.agent_execution_id LEFT JOIN ae_agent_result r ON "
                        "r.tenant_id=e.tenant_id AND r.agent_execution_id="
                        "e.agent_execution_id WHERE e.tenant_id=:tenant AND "
                        "e.legacy_interaction_id=:interaction ORDER BY "
                        "i.intent_revision DESC"
                    ),
                    {"tenant": tenant_id, "interaction": interaction_id},
                ).mappings()
            ]
    finally:
        eos.dispose()
        ae.dispose()
    if len(rows) != 1 or not projections:
        raise ProjectPnlLiveJourneyError(
            "CA00Q.7A WorkIntent or P&L projection evidence is missing"
        )
    work_intent = rows[0]["intent_json"]
    if isinstance(work_intent, str):
        work_intent = json.loads(work_intent)
    latest = projections[-1]
    direct_total = sum(
        Decimal(str(item["eligible_amount_functional"])) for item in pools
    )
    budget = _budget_reconciliation(
        projections=budget_projections,
        consumptions=budget_consumptions,
        direct_total=direct_total,
        journal_ids=journal_ids,
        project_code=project_code,
        functional_currency=str(latest["functional_currency"]),
    )
    binding = work_intent.get("typed_operation_binding") or {}
    arguments = binding.get("arguments") or {}
    checks = {
        "one_current_project_period_scope": len(scope) == 1,
        "two_direct_posted_journal_sources": len(pools) == 2
        and {item["journal_id"] for item in pools} == set(journal_ids),
        "source_pools_are_direct": all(
            item["allocation_mode"] == "DIRECT" for item in pools
        ),
        "source_pools_project_scoped": all(
            item["source_project_code"] == project_code for item in pools
        ),
        "projection_current_and_verified": latest["freshness_status"] == "CURRENT"
        and latest["reconciliation_status"] == "VERIFIED",
        "projection_matches_direct_cost": Decimal(latest["posted_direct_cost"])
        == direct_total,
        **budget["checks"],
        "project_pnl_intent_selected": work_intent.get("intent_label")
        == "FINANCE.PROJECT_PNL.RECONCILE",
        "typed_binding_matches_request": binding.get("capability_id")
        == "FINANCE.PROJECT_PNL.RECONCILE"
        and arguments.get("project_code") == project_code
        and arguments.get("fiscal_year") == fiscal_year
        and arguments.get("period_no") == period_no,
        "ia_result_succeeded": rows[0]["status"] == "SUCCEEDED",
        "cross_tenant_projection_absent": cross_tenant == 0,
        "payroll_sensitive_detail_absent": "PAYROLL_SENSITIVE"
        not in json.dumps(_plain(latest), sort_keys=True),
    }
    evidence = {
        "schema_version": "mybee_w80_ca00q7a_database_evidence.v1",
        "counts": {
            "direct_source_pool": len(pools),
            "projection": len(projections),
            "budget_projection": len(budget_projections),
            "budget_consumption": len(budget_consumptions),
            "work_intent": len(rows),
            "cross_tenant_projection": cross_tenant,
        },
        "scope": current_scope,
        "source_pools": pools,
        "projection": latest,
        "budget_reconciliation": budget["summary"],
        "budget_projections": budget_projections,
        "budget_consumptions": budget_consumptions,
        "work_intent": {
            "work_intent_id": rows[0]["work_intent_id"],
            "intent_label": work_intent.get("intent_label"),
            "binding_hash": binding.get("binding_hash"),
        },
        "checks": checks,
        "secret_included": False,
        "raw_prompt_included": False,
    }
    return {**_plain(evidence), "evidence_hash": semantic_sha256_hash_ref(evidence)}


def _budget_reconciliation(
    *,
    projections: Sequence[Mapping[str, Any]],
    consumptions: Sequence[Mapping[str, Any]],
    direct_total: Decimal,
    journal_ids: Sequence[str],
    project_code: str,
    functional_currency: str,
) -> dict[str, Any]:
    fields = ("approved", "reserved", "committed", "posted", "available")
    totals = {
        field: sum(
            (Decimal(str(item[f"{field}_amount"])) for item in projections),
            start=Decimal(0),
        )
        for field in fields
    }
    consumed = sum(
        (Decimal(str(item["consumed_amount"])) for item in consumptions),
        start=Decimal(0),
    )
    expected_journals = set(journal_ids)
    projection_journals = {str(item["journal_id"]) for item in consumptions}
    summary = {
        **{f"{field}_amount": format(value, ".4f") for field, value in totals.items()},
        "consumed_amount": format(consumed, ".4f"),
        "projection_count": len(projections),
        "consumption_count": len(consumptions),
        "authority_hashes": sorted(
            {str(item["authority_hash"]) for item in projections}
        ),
        "watermark_hashes": sorted(
            {str(item["watermark_hash"]) for item in projections}
        ),
    }
    checks = {
        "budget_projection_present": bool(projections),
        "budget_projection_project_scoped": bool(projections)
        and all(item["project_code"] == project_code for item in projections),
        "budget_projection_currency_matches_pnl": bool(projections)
        and {str(item["currency"]) for item in projections}
        == {functional_currency},
        "budget_authority_balances": totals["approved"]
        == totals["reserved"]
        + totals["committed"]
        + totals["posted"]
        + totals["available"],
        "budget_consumption_journals_match": bool(consumptions)
        and projection_journals == expected_journals,
        "budget_consumption_matches_posted": consumed == totals["posted"],
        "budget_posted_matches_pnl_direct_cost": totals["posted"] == direct_total,
        "budget_residual_non_negative": totals["available"] >= 0,
    }
    return {"summary": summary, "checks": checks}


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, Decimal):
        return format(value, ".4f")
    return value


def _run_browser(environ: Mapping[str, str]) -> dict[str, Any]:
    completed = subprocess.run(
        ("node", str(PLAYWRIGHT_RUNNER)),
        cwd=ROOT / "apps/nex-ae-web",
        env=dict(environ),
        capture_output=True,
        text=True,
        timeout=1800,
        check=False,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise ProjectPnlLiveJourneyError(
            "CA00Q.7A Playwright output is invalid: " + completed.stderr[-2000:]
        ) from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        raise ProjectPnlLiveJourneyError(
            "CA00Q.7A Playwright failed: " + completed.stderr[-2000:]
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
            "700",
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
        "schema_version": "mybee_w80_ca00q7a_runtime_failure_diagnostic.v1",
        "status": "CAPTURED" if completed.stdout.strip() else "EMPTY",
        "services": ["nex-ae-api", "nex-ae-agent-runtime-worker", "nex-mo"],
        "log_ref": str(PRIVATE_FAILURE_LOG.relative_to(root)),
        "log_bytes": len(completed.stdout.encode("utf-8")),
        "protected_evidence": True,
        "secret_included": False,
    }


def _require_checks(checks: Mapping[str, bool], phase: str) -> None:
    failed = sorted(name for name, passed in checks.items() if not passed)
    if failed:
        raise ProjectPnlLiveJourneyError(
            f"CA00Q.7A {phase} invariants failed: " + ",".join(failed)
        )


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        PLAYWRIGHT_RUNNER,
        root / "scripts/deployment/run_mybee_w80_ca00q6_taxi_voucher.py",
        root / "domains/mybee/skills/d04_accounting/project_pnl_reconcile.v1.ns",
        root / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v9.json",
        root / "deployment/environments/ae-product-capability-registry.mybee-m1.v10.json",
        root / "services/nex-eos/nex_eos/project_pnl_reconcile.py",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise ProjectPnlLiveJourneyError(
            "CA00Q.7A source artifacts are missing: " + ",".join(missing)
        )
    package = json.loads((root / "apps/nex-ae-web/package.json").read_text())
    if "smoke:mybee-w80-ca00q7a-project-pnl" not in package.get("scripts", {}):
        raise ProjectPnlLiveJourneyError(
            "CA00Q.7A Playwright command is not registered"
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.7A",
        "source_admitted": True,
        "stateful_parent": "W80-CA00Q.6",
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": True,
        "natural_language_ia_required": True,
        "scenario_specific_runtime_branch_admissible": False,
        "direct_business_database_writes_admissible": False,
        "secret_included": False,
        "raw_prompt_included": False,
    }


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00q7a_project_pnl=" + str(result["status"]).lower(),
            "actual_postgres=" + str(bool(result.get("actual_test_postgres"))).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the W80-CA00Q.7A installed natural-language Project P&L journey."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_project_pnl(execute=args.execute)
    if args.summary:
        print(summary_line(result))
    else:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result.get("status") in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
