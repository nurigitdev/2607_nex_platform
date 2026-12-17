#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "scripts/deployment"):
    sys.path.insert(0, str(ROOT / relative))

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w80_ca00q7a_project_pnl as q7a
from nex_runtime.canonical_generation_binding import CANONICAL_GENERATION_BINDING
from nex_runtime.database import sqlalchemy_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00WB9_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00wb9_temporal_read_acceptance.v1"
EXTENSION_SCHEMA_VERSION = "mybee_w80_ca00wb9_temporal_read_extension.v1"
PLAYWRIGHT_RUNNER = ROOT / (
    "apps/nex-ae-web/scripts/runMyBeeW80Ca00Wb9TemporalRead.mjs"
)
REPORT = ROOT / "reports/deployment/mybee-w80-ca00wb9-temporal-read.json"
BROWSER_REPORT = ROOT / (
    "reports/deployment/mybee-w80-ca00wb9-temporal-read-browser.json"
)
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00wb9-temporal-read"
PRIVATE_FAILURE_LOG = ROOT / ("reports/private/mybee-w80-ca00wb9-runtime-failure.log")
PRIVATE_FAILURE_STATE = ROOT / (
    "reports/private/mybee-w80-ca00wb9-runtime-failure-state.json"
)
EXPECTED_OPERATIONS = frozenset(
    {
        "PROJECT.PROJECT.LIST",
        "PROJECT.PROJECT.GET",
        "FINANCE.PROJECT_PNL.LIST",
        "FINANCE.PROJECT_PNL.GET",
    }
)


class TemporalReadAcceptanceError(RuntimeError):
    pass


def run_temporal_read_acceptance(
    environ: Mapping[str, str] | None = None,
    *,
    execute: bool = False,
    root: Path = ROOT,
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    source = _source_admission(root)
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {**source, "status": "SOURCE_ADMITTED", "executed": False}
    _prepare_screenshot_directory(SCREENSHOT_DIR)
    state: dict[str, Any] = {}

    def live_extension(**values: Any) -> Mapping[str, Any]:
        q7a_state = values["q7a_state"]
        try:
            browser = _run_browser(
                _browser_environment(values, q7a_state=q7a_state, phase="live")
            )
        except TemporalReadAcceptanceError as exc:
            diagnostic = _capture_runtime_failure_logs(
                values["runtime_env"], root=root
            )
            diagnostic["state"] = _capture_runtime_failure_state(
                values["urls"],
                tenant_id=str(q7a_state["tenant_id"]),
                root=root,
            )
            raise TemporalReadAcceptanceError(
                f"{exc}; runtime_diagnostic={json.dumps(diagnostic, sort_keys=True)}"
            ) from exc
        database = _database_evidence(
            values["urls"],
            tenant_id=str(q7a_state["tenant_id"]),
            project_code=str(q7a_state["project_code"]),
            interaction_ids=tuple(
                str(item["interaction_id"]) for item in browser["outcomes"]
            ),
            expected_operations=EXPECTED_OPERATIONS,
            expected_projection=q7a_state["database"]["projection"],
        )
        _require_checks(database["checks"], "live")
        state.update(browser=browser, database=database)
        return {
            "schema_version": EXTENSION_SCHEMA_VERSION,
            "phase": "live",
            "status": "PASS",
            "browser": browser,
            "database": database,
            "actual_postgres": True,
            "actual_playwright": True,
            "actual_remote_generation": True,
            "menu_ia_equivalence": True,
            "secret_included": False,
            "raw_prompt_included": False,
        }

    def post_restart_extension(**values: Any) -> Mapping[str, Any]:
        q7a_state = values["q7a_state"]
        try:
            browser = _run_browser(
                _browser_environment(
                    values, q7a_state=q7a_state, phase="post-restart"
                )
            )
        except TemporalReadAcceptanceError as exc:
            diagnostic = _capture_runtime_failure_logs(
                values["runtime_env"], root=root
            )
            diagnostic["state"] = _capture_runtime_failure_state(
                values["urls"],
                tenant_id=str(q7a_state["tenant_id"]),
                root=root,
            )
            raise TemporalReadAcceptanceError(
                f"{exc}; runtime_diagnostic={json.dumps(diagnostic, sort_keys=True)}"
            ) from exc
        database = _database_evidence(
            values["urls"],
            tenant_id=str(q7a_state["tenant_id"]),
            project_code=str(q7a_state["project_code"]),
            interaction_ids=tuple(
                str(item["interaction_id"]) for item in browser["outcomes"]
            ),
            expected_operations=frozenset({"PROJECT.PROJECT.LIST"}),
            expected_projection=q7a_state["database"]["projection"],
        )
        checks = {
            **database["checks"],
            "projection_hash_restart_stable": (
                database["projection"]["projection_hash"]
                == state["database"]["projection"]["projection_hash"]
            ),
            "projection_version_restart_stable": (
                database["projection"]["projection_version"]
                == state["database"]["projection"]["projection_version"]
            ),
            "fresh_interaction_after_restart": (
                browser["outcomes"][0]["interaction_id"]
                not in {item["interaction_id"] for item in state["browser"]["outcomes"]}
            ),
        }
        _require_checks(checks, "post-restart")
        return {
            "schema_version": EXTENSION_SCHEMA_VERSION,
            "phase": "post-restart",
            "status": "PASS",
            "browser": browser,
            "database": database,
            "checks": checks,
            "actual_restart": True,
            "secret_included": False,
            "raw_prompt_included": False,
        }

    try:
        result = q7a.run_project_pnl(
            {**env, q7a.EXECUTION_ENV: "1"},
            execute=True,
            root=root,
            extension_live_hook=live_extension,
            extension_post_restart_hook=post_restart_extension,
        )
    except Exception as exc:
        diagnostic = _preserve_or_capture_runtime_failure_logs(
            exc, env, root=root
        )
        raise TemporalReadAcceptanceError(
            f"W80-CA00W-B.9 live acceptance failed: {exc}; "
            f"runtime_diagnostic={json.dumps(diagnostic, sort_keys=True)}"
        ) from exc

    live_evidence = _find_temporal_extension(result, phase="live")
    post_restart_evidence = _find_temporal_extension(
        result, phase="post-restart"
    )
    references = q7a._number_screenshot_evidence(SCREENSHOT_DIR)
    final_result = {
        **source,
        **q7a._rewrite_screenshot_references(result, references),
        "live": {
            "extension": q7a._rewrite_screenshot_references(
                live_evidence, references
            )
        },
        "post_restart": {
            "extension": q7a._rewrite_screenshot_references(
                post_restart_evidence, references
            )
        },
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00W-B.9",
        "status": "PASS",
        "executed": True,
        "actual_test_postgres": True,
        "actual_compose": True,
        "actual_playwright": True,
        "actual_remote_generation": True,
        "provider_model_ref": CANONICAL_GENERATION_BINDING.model_name,
        "provider_model_revision": CANONICAL_GENERATION_BINDING.model_revision,
        "screenshot_count": len(references) // 2,
        "zero_residue": bool(result.get("zero_residue")),
    }
    installed._write_report(REPORT, final_result)
    browser_evidence = {
        "schema_version": "mybee_w80_ca00wb9_browser_evidence.v1",
        "status": "PASS",
        "live": final_result["live"]["extension"]["browser"],
        "post_restart": final_result["post_restart"]["extension"]["browser"],
        "screenshot_count": final_result["screenshot_count"],
        "evidence_hash": semantic_sha256_hash_ref(
            {
                "live": final_result["live"]["extension"]["browser"],
                "post_restart": final_result["post_restart"]["extension"]["browser"],
            }
        ),
        "secret_included": False,
        "raw_prompt_included": False,
    }
    installed._write_report(BROWSER_REPORT, browser_evidence)
    return final_result


def _find_temporal_extension(
    value: Any,
    *,
    phase: str,
) -> dict[str, Any]:
    matches: dict[str, dict[str, Any]] = {}

    def visit(candidate: Any) -> None:
        if isinstance(candidate, Mapping):
            if (
                candidate.get("schema_version") == EXTENSION_SCHEMA_VERSION
                and candidate.get("phase") == phase
            ):
                projected = dict(candidate)
                matches[semantic_sha256_hash_ref(projected)] = projected
            for nested in candidate.values():
                visit(nested)
        elif isinstance(candidate, Sequence) and not isinstance(
            candidate, (str, bytes)
        ):
            for nested in candidate:
                visit(nested)

    visit(value)
    if len(matches) != 1:
        raise TemporalReadAcceptanceError(
            "Temporal READ parent extension evidence is missing or ambiguous: "
            + phase
        )
    return next(iter(matches.values()))


def _prepare_screenshot_directory(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    for existing in directory.iterdir():
        if existing.is_file() and (
            existing.suffix == ".png"
            or existing.name.endswith("-screen-manifest.json")
        ):
            existing.unlink()


def _browser_environment(
    values: Mapping[str, Any],
    *,
    q7a_state: Mapping[str, Any],
    phase: str,
) -> dict[str, str]:
    admitted = values["admitted"]
    return {
        **values["browser_env"],
        "NEX_MYBEE_W80_CA00WB9_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00WB9_SCREENSHOT_DIR": str(SCREENSHOT_DIR),
        "NEX_MYBEE_W80_CA00WB9_TENANT_ID": str(q7a_state["tenant_id"]),
        "NEX_MYBEE_W80_CA00WB9_EMPLOYEE_ID": str(q7a_state["requester"]["employee_id"]),
        "NEX_MYBEE_W80_CA00WB9_PASSWORD": admitted.initial_password,
        "NEX_MYBEE_W80_CA00WB9_PROJECT_CODE": str(q7a_state["project_code"]),
        "NEX_MYBEE_W80_CA00WB9_FISCAL_YEAR": str(q7a_state["fiscal_year"]),
        "NEX_MYBEE_W80_CA00WB9_PERIOD_NO": str(q7a_state["period_no"]),
        "NEX_MYBEE_W80_CA00WB9_PHASE": phase,
    }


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
        raise TemporalReadAcceptanceError(
            "Temporal READ Playwright output is invalid: " + completed.stderr[-2000:]
        ) from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        raise TemporalReadAcceptanceError(
            "Temporal READ Playwright failed: " + completed.stderr[-4000:]
        )
    return result


def _database_evidence(
    urls: Mapping[str, str],
    *,
    tenant_id: str,
    project_code: str,
    interaction_ids: Sequence[str],
    expected_operations: frozenset[str],
    expected_projection: Mapping[str, Any],
) -> dict[str, Any]:
    ae = create_engine(sqlalchemy_database_url(urls["nex-ae-api"]), poolclass=NullPool)
    eos = create_engine(sqlalchemy_database_url(urls["nex-eos"]), poolclass=NullPool)
    try:
        with ae.connect() as connection:
            rows = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT e.legacy_interaction_id, i.intent_json, r.status, "
                        "r.structured_result_json FROM ae_agent_execution e JOIN "
                        "ae_work_intent i ON i.tenant_id=e.tenant_id AND "
                        "i.agent_execution_id=e.agent_execution_id JOIN "
                        "ae_agent_result r ON r.tenant_id=e.tenant_id AND "
                        "r.agent_execution_id=e.agent_execution_id WHERE "
                        "e.tenant_id=:tenant AND e.legacy_interaction_id=ANY(:ids) "
                        "ORDER BY e.legacy_interaction_id"
                    ),
                    {"tenant": tenant_id, "ids": list(interaction_ids)},
                ).mappings()
            ]
        with eos.connect() as connection:
            projections = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT projection_id::text, projection_version, "
                        "project_code, projection_hash, freshness_status, "
                        "reconciliation_status FROM eos_project_pnl_projection "
                        "WHERE tenant_id=:tenant AND project_code=:project_code "
                        "ORDER BY projection_version DESC"
                    ),
                    {"tenant": tenant_id, "project_code": project_code},
                ).mappings()
            ]
    finally:
        ae.dispose()
        eos.dispose()
    if not projections:
        raise TemporalReadAcceptanceError("Temporal READ P&L projection is missing")
    latest = projections[0]
    admitted_rows = []
    for row in rows:
        intent = _json_object(row["intent_json"])
        structured = _json_object(row["structured_result_json"])
        summary = structured.get("business_summary")
        admitted_rows.append(
            {
                "interaction_id": str(row["legacy_interaction_id"]),
                "status": str(row["status"]),
                "operation_id": str(intent.get("intent_label") or ""),
                "result_type": (
                    str(summary.get("result_type") or "")
                    if isinstance(summary, Mapping)
                    else ""
                ),
                "source_result_hash": (
                    str(summary.get("summary", {}).get("source_result_hash") or "")
                    if isinstance(summary, Mapping)
                    and isinstance(summary.get("summary"), Mapping)
                    else ""
                ),
                "internal_identity_absent": (
                    "project_id" not in json.dumps(summary, sort_keys=True)
                    and "company_id" not in json.dumps(summary, sort_keys=True)
                    and "current_authorization_revision"
                    not in json.dumps(summary, sort_keys=True)
                ),
            }
        )
    operations = {item["operation_id"] for item in admitted_rows}
    source_hashes_valid = True
    for item in admitted_rows:
        try:
            validate_hash_ref(item["source_result_hash"])
        except (TypeError, ValueError):
            source_hashes_valid = False
    checks = {
        "one_result_per_interaction": len(rows) == len(interaction_ids),
        "all_results_succeeded": bool(admitted_rows)
        and all(item["status"] == "SUCCEEDED" for item in admitted_rows),
        "expected_operations_executed": operations == set(expected_operations),
        "temporal_summary_only": all(
            item["result_type"] == "MYBEE.TEMPORAL_READ" for item in admitted_rows
        ),
        "owner_hashes_valid": source_hashes_valid,
        "owner_internal_identity_absent": all(
            item["internal_identity_absent"] for item in admitted_rows
        ),
        "pnl_projection_not_mutated": (
            str(latest["projection_hash"])
            == str(expected_projection["projection_hash"])
            and int(latest["projection_version"])
            == int(expected_projection["projection_version"])
        ),
        "pnl_projection_current_verified": (
            latest["freshness_status"] == "CURRENT"
            and latest["reconciliation_status"] == "VERIFIED"
        ),
    }
    evidence = {
        "schema_version": "mybee_w80_ca00wb9_database_evidence.v1",
        "interactions": admitted_rows,
        "projection": latest,
        "checks": checks,
        "secret_included": False,
        "raw_prompt_included": False,
    }
    return {**evidence, "evidence_hash": semantic_sha256_hash_ref(evidence)}


def _json_object(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, Mapping):
        raise TemporalReadAcceptanceError("Temporal READ evidence is invalid")
    return dict(value)


def _require_checks(checks: Mapping[str, bool], phase: str) -> None:
    failed = sorted(name for name, passed in checks.items() if not passed)
    if failed:
        raise TemporalReadAcceptanceError(
            f"W80-CA00W-B.9 {phase} checks failed: " + ",".join(failed)
        )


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
            "900",
            "nex-ae-api",
            "nex-ae-agent-runtime-worker",
            "nex-eos",
            "nex-oa",
            "nex-mo",
        ),
        check=False,
    )
    PRIVATE_FAILURE_LOG.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    PRIVATE_FAILURE_LOG.write_text(completed.stdout, encoding="utf-8")
    PRIVATE_FAILURE_LOG.chmod(0o600)
    return {
        "status": "CAPTURED" if completed.stdout.strip() else "EMPTY",
        "log_ref": str(PRIVATE_FAILURE_LOG.relative_to(root)),
        "log_bytes": len(completed.stdout.encode("utf-8")),
        "protected_evidence": True,
    }


def _capture_runtime_failure_state(
    urls: Mapping[str, str], *, tenant_id: str, root: Path
) -> dict[str, Any]:
    engine = create_engine(
        sqlalchemy_database_url(urls["nex-ae-api"]), poolclass=NullPool
    )
    try:
        with engine.connect() as connection:
            execution = connection.execute(
                text(
                    "SELECT agent_execution_id::text, legacy_interaction_id::text, "
                    "state, phase, result_id::text FROM ae_agent_execution "
                    "WHERE tenant_id=:tenant AND agent_type='IA' "
                    "AND source_type='PROMPT' ORDER BY updated_at DESC LIMIT 1"
                ),
                {"tenant": tenant_id},
            ).mappings().first()
            if execution is None:
                payload = {"status": "NO_EXECUTION", "tenant_id": tenant_id}
            else:
                execution_id = str(execution["agent_execution_id"])
                steps = [
                    dict(row)
                    for row in connection.execute(
                        text(
                            "SELECT step.compiled_step_key, step.required_capability, "
                            "step.state, step.error_ref, "
                            "result.status AS result_status, result.error_ref AS result_error_ref "
                            "FROM ae_executable_step step LEFT JOIN ae_step_result result "
                            "ON result.tenant_id=step.tenant_id AND "
                            "result.executable_step_id=step.executable_step_id "
                            "WHERE step.tenant_id=:tenant AND "
                            "step.agent_execution_id=:execution_id "
                            "ORDER BY step.compiled_step_key"
                        ),
                        {"tenant": tenant_id, "execution_id": execution_id},
                    ).mappings()
                ]
                result = connection.execute(
                    text(
                        "SELECT status FROM ae_agent_result WHERE tenant_id=:tenant "
                        "AND agent_execution_id=:execution_id"
                    ),
                    {"tenant": tenant_id, "execution_id": execution_id},
                ).mappings().first()
                payload = {
                    "status": "CAPTURED",
                    "tenant_id": tenant_id,
                    "execution": dict(execution),
                    "steps": steps,
                    "agent_result_status": None if result is None else result["status"],
                    "raw_prompt_included": False,
                    "result_payload_included": False,
                    "secret_included": False,
                }
    except Exception as exc:  # noqa: BLE001 - diagnostics must not mask live failure.
        payload = {
            "status": "UNAVAILABLE",
            "tenant_id": tenant_id,
            "failure_type": type(exc).__name__[:96],
            "raw_prompt_included": False,
            "result_payload_included": False,
            "secret_included": False,
        }
    finally:
        engine.dispose()
    PRIVATE_FAILURE_STATE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    PRIVATE_FAILURE_STATE.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    PRIVATE_FAILURE_STATE.chmod(0o600)
    return {
        "status": str(payload["status"]),
        "state_ref": str(PRIVATE_FAILURE_STATE.relative_to(root)),
        "protected_evidence": True,
    }


def _preserve_or_capture_runtime_failure_logs(
    error: Exception,
    runtime_env: Mapping[str, str],
    *,
    root: Path,
) -> dict[str, Any]:
    if (
        "runtime_diagnostic=" in str(error)
        and PRIVATE_FAILURE_LOG.is_file()
        and PRIVATE_FAILURE_LOG.stat().st_size > 0
    ):
        return {
            "status": "PRESERVED",
            "log_ref": str(PRIVATE_FAILURE_LOG.relative_to(root)),
            "log_bytes": PRIVATE_FAILURE_LOG.stat().st_size,
            "protected_evidence": True,
        }
    return _capture_runtime_failure_logs(runtime_env, root=root)


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        PLAYWRIGHT_RUNNER,
        root / "scripts/deployment/run_mybee_w80_ca00q7a_project_pnl.py",
        root
        / "deployment/environments/ae-product-capability-registry.mybee-m1.v10.json",
        root / "deployment/locks/ae-mybee-m1-runtime-admission.v10.json",
        root / "deployment/locks/ae-mybee-m1-runtime-activation.v10.json",
        root / "deployment/locks/ae-mybee-w80-ca00wb7-temporal-read-rollback.v1.json",
        root / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v9.json",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise TemporalReadAcceptanceError(
            "W80-CA00W-B.9 source artifacts are missing: " + ",".join(missing)
        )
    package = json.loads((root / "apps/nex-ae-web/package.json").read_text())
    if "smoke:mybee-w80-ca00wb9-temporal-read" not in package.get("scripts", {}):
        raise TemporalReadAcceptanceError(
            "W80-CA00W-B.9 Playwright command is not registered"
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00W-B.9",
        "source_admitted": True,
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": True,
        "canonical_registry_version": 10,
        "rollback_lock_present": True,
        "new_process_or_queue_admissible": False,
        "direct_business_database_writes_admissible": False,
        "secret_included": False,
        "raw_prompt_included": False,
    }


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00wb9_temporal_read=" + str(result["status"]).lower(),
            "actual_postgres=" + str(bool(result.get("actual_test_postgres"))).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "live_generation="
            + str(bool(result.get("actual_remote_generation"))).lower(),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00W-B.9 temporal Project/P&L protected acceptance."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_temporal_read_acceptance(execute=args.execute)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, ensure_ascii=False, sort_keys=True)
    )
    return 0 if result.get("status") in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
