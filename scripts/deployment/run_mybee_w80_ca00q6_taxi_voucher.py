#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "scripts/deployment"):
    sys.path.insert(0, str(ROOT / relative))

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w70_cp_m1_product_golden_journey as m1_acceptance
import run_mybee_w80_ca00m10_tenant_to_journal as m10
import run_mybee_w80_ca00q1_product_provisioning as q1
import run_mybee_w80_ca00q4_three_stage_approval as q4
import run_mybee_w80_ca00q5_dinner_voucher as q5
from nex_runtime.canonical_generation_binding import CANONICAL_GENERATION_BINDING
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00Q6_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00q6_taxi_voucher.v1"
PLAYWRIGHT_RUNNER = ROOT / ("apps/nex-ae-web/scripts/runMyBeeW80Ca00Q6TaxiVoucher.mjs")
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00q6-taxi-voucher.json"
DEFAULT_BROWSER_REPORT = ROOT / (
    "reports/deployment/mybee-w80-ca00q6-browser-evidence.json"
)
PRIVATE_FAILURE_LOG = ROOT / ("reports/private/mybee-w80-ca00q6-runtime-failure.log")
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00q6-taxi-voucher"


class TaxiVoucherJourneyError(RuntimeError):
    pass


def run_taxi_voucher(
    environ: Mapping[str, str] | None = None,
    *,
    execute: bool = False,
    root: Path = ROOT,
    extension_live_hook: Callable[..., Mapping[str, Any]] | None = None,
    extension_post_restart_hook: Callable[..., Mapping[str, Any]] | None = None,
    schema_prefix: str = "w80_ca00q6",
    screenshot_dir: Path = SCREENSHOT_DIR,
    report_path: Path = DEFAULT_REPORT,
    browser_report_path: Path = DEFAULT_BROWSER_REPORT,
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    source = _source_admission(root)
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {**source, "status": "SOURCE_ADMITTED", "executed": False}
    _require_generation_provider_environment(env)
    state: dict[str, Any] = {}

    def live_extension(**values: Any) -> Mapping[str, Any]:
        admitted = values["admitted"]
        profile = admitted.profile
        requester = q5._actor(
            profile, profile["scenarios"]["proposal_two_stage"]["requester_alias"]
        )
        approvers = q5._business_approvers(profile, requester, count=2)
        accounting = q5._authority_actor(profile, "ACCOUNTING_APPROVER")
        tenant_admin = q5._actor(profile, "tenant_admin")
        project_code = str(values["state"]["project"]["approved_project_code"])
        company_code = str(profile["tenant"]["legal_entity"]["company_code"])
        expense_specs = (
            ("TEST_MYBEE_005", "dinner", "dinner-expense"),
            ("TEST_MYBEE_006", "night_taxi", "night-taxi-expense"),
        )
        actors = (requester, *approvers, accounting)
        actor_aliases = tuple(str(actor["alias"]) for actor in actors)
        semantics = {
            stage: {
                "operation": "voucher-accounting-correction-posting",
                "profile_hash": admitted.profile_hash,
                "project_code": project_code,
                "scenario_id": scenario_id,
                "expense_hash": semantic_sha256_hash_ref(
                    profile["scenarios"]["expenses"][expense_key]
                ),
            }
            for stage, expense_key, scenario_id in expense_specs
        }
        database: dict[str, dict[str, Any]] = {}
        checkpoints: dict[str, dict[str, Any]] = {}
        browsers: dict[str, dict[str, Any]] = {}
        browser_scenarios: list[dict[str, Any]] = []
        provider_readiness = _generation_provider_readiness(
            runtime_dir=Path(values["runtime_dir"]),
            materials=values["materials"],
        )
        if not all(provider_readiness["checks"].values()):
            raise TaxiVoucherJourneyError(
                "CA00Q.6 generation provider admission failed: "
                + json.dumps(provider_readiness, sort_keys=True)
            )
        for stage, expense_key, scenario_id in expense_specs:
            started = values["store"].begin_stage(
                stage,
                stage_semantics=semantics[stage],
                tenant_id=str(profile["tenant"]["tenant_id"]),
                actor_aliases=actor_aliases,
            )
            scenario = _scenario(
                expense=profile["scenarios"]["expenses"][expense_key],
                scenario_id=scenario_id,
                project_code=project_code,
                company_code=company_code,
            )
            browser_env = _browser_environment(
                values["browser_env"],
                profile=profile,
                initial_password=admitted.initial_password,
                requester=requester,
                approvers=approvers,
                accounting=accounting,
                tenant_admin=tenant_admin,
                scenarios=(scenario,),
                screenshot_dir=values["screenshot_dir"],
            )
            try:
                browser = _run_browser(browser_env)
            except TaxiVoucherJourneyError as exc:
                diagnostic = _capture_runtime_failure_logs(
                    values["runtime_env"], root=root
                )
                step_diagnostic = m10._runtime_step_result_failure_summary(
                    values["urls"]["nex-ae-api"],
                    tenant_id=str(profile["tenant"]["tenant_id"]),
                )
                raise TaxiVoucherJourneyError(
                    f"{exc}; ae_step_diagnostic={step_diagnostic}; "
                    f"runtime_diagnostic={json.dumps(diagnostic, sort_keys=True)}"
                ) from exc
            if len(browser["scenarios"]) != 1:
                raise TaxiVoucherJourneyError(
                    f"CA00Q.6 browser scenario count drifted: {scenario_id}"
                )
            scenario_result = browser["scenarios"][0]
            if str(scenario_result["scenario_id"]) != scenario_id:
                raise TaxiVoucherJourneyError(
                    f"CA00Q.6 browser scenario identity drifted: {scenario_id}"
                )
            evidence = q5._database_evidence(
                values["urls"],
                tenant_id=str(profile["tenant"]["tenant_id"]),
                interaction_id=str(scenario_result["interaction_id"]),
                candidate_id=str(scenario_result["candidate_id"]),
                project_code=project_code,
                expected_account_selection=q5.expected_account_selection(
                    profile["scenarios"]["expenses"][expense_key]
                ),
            )
            if not all(evidence["checks"].values()):
                failed = sorted(
                    name for name, passed in evidence["checks"].items() if not passed
                )
                raise TaxiVoucherJourneyError(
                    f"CA00Q.6 {stage} database invariants failed: " + ",".join(failed)
                )
            database[stage] = evidence
            browsers[stage] = browser
            browser_scenarios.append(dict(scenario_result))
            checkpoints[stage] = _complete_stage(
                values["store"],
                stage=stage,
                started=started,
                browser=browser,
                database=evidence,
                root=root,
            )
        independence = _independence_checks(database, browser_scenarios)
        if not all(independence.values()):
            failed = sorted(name for name, passed in independence.items() if not passed)
            raise TaxiVoucherJourneyError(
                "CA00Q.6 independent lineage invariants failed: " + ",".join(failed)
            )
        state.update(
            semantics=semantics,
            actor_aliases=actor_aliases,
            browsers=browsers,
            browser_scenarios=browser_scenarios,
            database=database,
            independence=independence,
        )
        extension = (
            dict(extension_live_hook(**values, q6_state=state))
            if extension_live_hook is not None
            else None
        )
        return {
            "status": "PASS",
            "browser": {
                "status": "PASS",
                "scenarios": browser_scenarios,
                "stage_runs": browsers,
            },
            "database": database,
            "checkpoints": checkpoints,
            "independence_checks": independence,
            "extension": extension,
            "actual_postgres": True,
            "actual_playwright": True,
            "actual_remote_generation": True,
            "provider_readiness": provider_readiness,
            "provider_model_ref": CANONICAL_GENERATION_BINDING.model_name,
            "provider_model_revision": CANONICAL_GENERATION_BINDING.model_revision,
            "secret_included": False,
            "raw_prompt_included": False,
        }

    def post_restart_extension(**values: Any) -> Mapping[str, Any]:
        admitted = values["admitted"]
        project_code = str(values["state"]["project"]["approved_project_code"])
        current: dict[str, dict[str, Any]] = {}
        browser_by_scenario = {
            str(item["scenario_id"]): item for item in state["browser_scenarios"]
        }
        stage_scenarios = {
            "TEST_MYBEE_005": "dinner-expense",
            "TEST_MYBEE_006": "night-taxi-expense",
        }
        replays: dict[str, dict[str, Any]] = {}
        checks: dict[str, bool] = {}
        for stage, scenario_id in stage_scenarios.items():
            scenario_result = browser_by_scenario[scenario_id]
            evidence = q5._database_evidence(
                values["urls"],
                tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
                interaction_id=str(scenario_result["interaction_id"]),
                candidate_id=str(scenario_result["candidate_id"]),
                project_code=project_code,
                expected_account_selection=q5.expected_account_selection(
                    admitted.profile["scenarios"]["expenses"][
                        "dinner" if stage == "TEST_MYBEE_005" else "night_taxi"
                    ]
                ),
            )
            current[stage] = evidence
            replay = values["store"].begin_stage(
                stage,
                stage_semantics=state["semantics"][stage],
                tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
                actor_aliases=state["actor_aliases"],
            )
            replays[stage] = replay
            checks[f"{stage.lower()}_database_checks_pass"] = all(
                evidence["checks"].values()
            )
            checks[f"{stage.lower()}_candidate_stable"] = (
                evidence["candidate"] == state["database"][stage]["candidate"]
            )
            checks[f"{stage.lower()}_spend_stable"] = (
                evidence["spend_execution"]
                == state["database"][stage]["spend_execution"]
            )
            checks[f"{stage.lower()}_revisions_stable"] = (
                evidence["revisions"] == state["database"][stage]["revisions"]
            )
            checks[f"{stage.lower()}_evidence_stable"] = (
                evidence["spend_evidence"] == state["database"][stage]["spend_evidence"]
            )
            checks[f"{stage.lower()}_journal_stable"] = (
                evidence["journal"] == state["database"][stage]["journal"]
            )
            checks[f"{stage.lower()}_checkpoint_exact_replay"] = (
                replay.get("replay") is True
            )
        checks["independent_lineage_stable"] = all(
            _independence_checks(current, state["browser_scenarios"]).values()
        )
        if not all(checks.values()):
            raise TaxiVoucherJourneyError(
                "CA00Q.6 post-restart invariants failed: "
                + ",".join(name for name, passed in checks.items() if not passed)
            )
        extension = (
            dict(extension_post_restart_hook(**values, q6_state=state))
            if extension_post_restart_hook is not None
            else None
        )
        return {
            "status": "PASS",
            "checks": checks,
            "database": current,
            "checkpoint_replays": replays,
            "extension": extension,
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
        schema_prefix=schema_prefix,
        screenshot_dir=screenshot_dir,
        report_path=report_path,
        browser_report_path=browser_report_path,
        additional_services=("nex-ae-web", "nex-mo"),
    )
    return {
        **source,
        **result,
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.6",
        "actual_remote_provider": True,
    }


def _scenario(
    *,
    expense: Mapping[str, Any],
    scenario_id: str,
    project_code: str,
    company_code: str,
) -> dict[str, Any]:
    return q5.expense_scenario(
        expense=expense,
        scenario_id=scenario_id,
        project_code=project_code,
        company_code=company_code,
    )


def _require_generation_provider_environment(env: Mapping[str, str]) -> None:
    required = ("NEX_MO_VLLM_API_KEY",)
    missing = [name for name in required if not str(env.get(name) or "").strip()]
    if missing:
        raise TaxiVoucherJourneyError(
            "CA00Q.6 protected generation configuration is missing: "
            + ",".join(missing)
        )


def _generation_provider_readiness(
    *,
    runtime_dir: Path,
    materials: Mapping[str, Any],
) -> dict[str, Any]:
    token = q1._issue_service_token(
        runtime_dir=runtime_dir,
        materials=materials,
        audience="nex-mo",
    )
    status, payload = installed._https_json(
        "mo.nex-staging.test",
        "/api/v1/provider-route-health?capability=generation",
        ca_file=runtime_dir / "tls/platform-ca.crt",
        headers={"Authorization": f"Bearer {token}"},
    )
    routes = payload.get("routes")
    generation_routes = [
        route
        for route in (routes if isinstance(routes, list) else [])
        if isinstance(route, dict)
        and route.get("provider_capability") == "generation"
    ]
    route = generation_routes[0] if len(generation_routes) == 1 else {}
    evidence = {
        "schema_version": "mybee_w80_ca00q6_generation_readiness.v1",
        "http_status": status,
        "provider_mode": payload.get("provider_mode"),
        "readiness_status": payload.get("readiness_status"),
        "cache_status": payload.get("cache_status"),
        "failure_code": payload.get("failure_code"),
        "route_status": route.get("status"),
        "route_source": route.get("source"),
        "route_degraded": route.get("degraded"),
        "route_failure_code": route.get("failure_code"),
        "model_revision": route.get("model_revision"),
        "checks": {
            "http_ok": status == 200,
            "live_ready": (
                payload.get("provider_mode") == "live"
                and payload.get("readiness_status") == "READY"
                and payload.get("ok") is True
            ),
            "single_generation_route": len(generation_routes) == 1,
            "active_preflight_ready": (
                route.get("status") == "READY"
                and route.get("source") == "active_preflight"
                and route.get("degraded") is False
            ),
            "canonical_revision": (
                route.get("model_revision")
                == CANONICAL_GENERATION_BINDING.model_revision
            ),
        },
        "secret_included": False,
        "endpoint_included": False,
    }
    return evidence


def _browser_environment(
    base: Mapping[str, str],
    *,
    profile: Mapping[str, Any],
    initial_password: str,
    requester: Mapping[str, Any],
    approvers: Sequence[Mapping[str, Any]],
    accounting: Mapping[str, Any],
    tenant_admin: Mapping[str, Any],
    scenarios: Sequence[Mapping[str, Any]],
    screenshot_dir: Path,
) -> dict[str, str]:
    return {
        **base,
        "NEX_MYBEE_W80_CA00Q6_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00Q6_SCREENSHOT_DIR": str(screenshot_dir),
        "NEX_MYBEE_W80_CA00Q6_SCREEN_PREFIX": "w80-ca00q6-"
        + str(scenarios[0]["scenario_id"]),
        "NEX_MYBEE_W80_CA00Q6_TENANT_ID": str(profile["tenant"]["tenant_id"]),
        "NEX_MYBEE_W80_CA00Q6_SCENARIOS_JSON": json.dumps(
            list(scenarios), separators=(",", ":")
        ),
        "NEX_MYBEE_W80_CA00Q6_REQUESTER_EMPLOYEE_ID": str(requester["employee_id"]),
        "NEX_MYBEE_W80_CA00Q6_REQUESTER_SUBJECT_ID": str(requester["employee_id"]),
        "NEX_MYBEE_W80_CA00Q6_REQUESTER_DISPLAY_NAME": str(requester["display_name"]),
        "NEX_MYBEE_W80_CA00Q6_REQUESTER_PASSWORD": initial_password,
        "NEX_MYBEE_W80_CA00Q6_BUSINESS_EMPLOYEE_ID": str(approvers[0]["employee_id"]),
        "NEX_MYBEE_W80_CA00Q6_BUSINESS_SUBJECT_ID": str(approvers[0]["employee_id"]),
        "NEX_MYBEE_W80_CA00Q6_BUSINESS_PASSWORD": initial_password,
        "NEX_MYBEE_W80_CA00Q6_BUSINESS_APPROVERS_JSON": json.dumps(
            [
                {
                    "employee_id": actor["employee_id"],
                    "subject_id": actor["employee_id"],
                    "password": initial_password,
                }
                for actor in approvers
            ],
            separators=(",", ":"),
        ),
        "NEX_MYBEE_W80_CA00Q6_ACCOUNTING_EMPLOYEE_ID": str(accounting["employee_id"]),
        "NEX_MYBEE_W80_CA00Q6_ACCOUNTING_PASSWORD": initial_password,
        "NEX_MYBEE_W80_CA00Q6_TENANT_ADMIN_EMPLOYEE_ID": str(
            tenant_admin["employee_id"]
        ),
        "NEX_MYBEE_W80_CA00Q6_TENANT_ADMIN_PASSWORD": initial_password,
        "NEX_MYBEE_W80_CA00Q6_ACCOUNTING_POSITION_TYPE": str(
            accounting["position_type"]
        ),
        "NEX_MYBEE_W80_CA00Q6_POLICY_EFFECTIVE_FROM": min(
            str(item["expense_date"])
            for item in profile["scenarios"]["expenses"].values()
        ),
    }


def _complete_stage(
    store: Any,
    *,
    stage: str,
    started: Mapping[str, Any],
    browser: Mapping[str, Any],
    database: Mapping[str, Any],
    root: Path,
) -> dict[str, Any]:
    return store.complete_stage(
        stage,
        stage_semantic_hash=str(started["stage_semantic_hash"]),
        terminal_status="PASSED",
        authoritative_resource_refs={
            "spend_execution": "eos.spend-execution:"
            + str(database["lineage"]["spend_execution_id"]),
            "voucher_candidate": "eos.voucher-candidate:"
            + str(database["lineage"]["candidate_id"]),
            "journal": "eos.journal:" + str(database["lineage"]["journal_id"]),
        },
        resource_versions={
            "candidate_revision": int(database["candidate"]["current_revision_no"]),
            "evidence_count": int(database["counts"]["spend_evidence"]),
        },
        authority_receipt_refs={
            "accounting_rejected_case": str(database["lineage"]["rejected_case_id"]),
            "accounting_approved_case": str(database["lineage"]["approved_case_id"]),
        },
        result_hashes={
            "browser": semantic_sha256_hash_ref(browser),
            "database": str(database["evidence_hash"]),
        },
        evidence_manifest_ref=str(DEFAULT_BROWSER_REPORT.relative_to(root)),
    )


def _independence_checks(
    database: Mapping[str, Mapping[str, Any]],
    browser_scenarios: Sequence[Mapping[str, Any]],
) -> dict[str, bool]:
    evidence = list(database.values())
    identity_keys = (
        "spend_execution_id",
        "candidate_id",
        "rejected_case_id",
        "approved_case_id",
        "journal_id",
        "journal_no",
    )
    checks = {
        f"distinct_{key}": len({str(item["lineage"][key]) for item in evidence})
        == len(evidence)
        for key in identity_keys
    }
    checks.update(
        {
            "two_database_lineages_present": len(evidence) == 2,
            "two_browser_scenarios_present": len(browser_scenarios) == 2,
            "distinct_interactions": len(
                {str(item["interaction_id"]) for item in browser_scenarios}
            )
            == len(browser_scenarios),
            "distinct_spend_replay_keys": len(
                {str(item["spend_execution"]["replay_key"]) for item in evidence}
            )
            == len(evidence),
            "distinct_spend_semantic_hashes": len(
                {str(item["spend_execution"]["semantic_hash"]) for item in evidence}
            )
            == len(evidence),
            "distinct_evidence_hash_sets": len(
                {
                    tuple(row["evidence_hash"] for row in item["spend_evidence"])
                    for item in evidence
                }
            )
            == len(evidence),
            "different_expense_amounts": len(
                {
                    Decimal(str(item["spend_execution"]["executed_amount"]))
                    for item in evidence
                }
            )
            == len(evidence),
        }
    )
    return checks


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        PLAYWRIGHT_RUNNER,
        root / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q5DinnerVoucher.mjs",
        root / "apps/nex-ae-web/scripts/runMyBeeW80Ca00G7ProtectedMatrix.mjs",
        root / "scripts/deployment/run_mybee_w80_ca00q5_dinner_voucher.py",
        root / "services/nex-eos/nex_eos/spend_executions.py",
        root / "services/nex-eos/nex_eos/voucher_candidates.py",
        root / "services/nex-eos/nex_eos/journal_posting.py",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise TaxiVoucherJourneyError(
            "CA00Q.6 source artifacts are missing: " + ",".join(missing)
        )
    package = json.loads((root / "apps/nex-ae-web/package.json").read_text())
    if "smoke:mybee-w80-ca00q6-taxi-voucher" not in package.get("scripts", {}):
        raise TaxiVoucherJourneyError("CA00Q.6 Playwright command is not registered")
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.6",
        "source_admitted": True,
        "stateful_parent": "W80-CA00Q.5",
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": True,
        "two_independent_product_journeys_required": True,
        "lineage_collision_admissible": False,
        "scenario_specific_runtime_branch_admissible": False,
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
        timeout=7200,
        check=False,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise TaxiVoucherJourneyError(
            "CA00Q.6 Playwright output is invalid: " + completed.stderr[-2000:]
        ) from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        failed_checks = sorted(
            str(name)
            for name, passed in (result.get("checks") or {}).items()
            if passed is not True
        )
        detail = str(result.get("failure_code") or "").strip()
        if not detail and failed_checks:
            detail = "checks=" + ",".join(failed_checks)
        scenarios = result.get("scenarios") or []
        terminal_observations = [
            "/".join(
                (
                    str(item.get("scenario_id") or "unknown"),
                    str(item.get("terminal_status") or "UNKNOWN"),
                    str(item.get("terminal_execution_state") or "UNKNOWN"),
                    str(item.get("terminal_execution_phase") or "UNKNOWN"),
                    ",".join(str(value) for value in item.get("terminal_warnings") or [])
                    or "none",
                )
            )
            for item in scenarios
            if isinstance(item, Mapping)
        ]
        if terminal_observations:
            detail = detail + ";terminal=" + "|".join(terminal_observations)
        if not detail:
            detail = completed.stderr[-2000:].strip() or "unknown"
        raise TaxiVoucherJourneyError(
            "CA00Q.6 Playwright failed: " + detail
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
            "nex-eos",
            "nex-wc",
        ),
        check=False,
    )
    PRIVATE_FAILURE_LOG.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    PRIVATE_FAILURE_LOG.write_text(completed.stdout, encoding="utf-8")
    PRIVATE_FAILURE_LOG.chmod(0o600)
    return {
        "schema_version": "mybee_w80_ca00q6_runtime_failure_diagnostic.v1",
        "status": "CAPTURED" if completed.stdout.strip() else "EMPTY",
        "services": [
            "nex-ae-api",
            "nex-ae-agent-runtime-worker",
            "nex-mo",
            "nex-eos",
            "nex-wc",
        ],
        "log_ref": str(PRIVATE_FAILURE_LOG.relative_to(root)),
        "log_bytes": len(completed.stdout.encode("utf-8")),
        "protected_evidence": True,
        "secret_included": False,
    }


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00q6_taxi_voucher=" + str(result["status"]).lower(),
            "actual_postgres=" + str(bool(result.get("actual_test_postgres"))).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00Q.6 independent dinner and taxi voucher journeys."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_taxi_voucher(execute=args.execute)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True, default=str)
    )
    return 0 if result["status"] in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
