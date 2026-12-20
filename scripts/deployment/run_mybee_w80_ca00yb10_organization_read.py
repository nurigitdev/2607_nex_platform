from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "services/nex-oa", "scripts/deployment"):
    sys.path.insert(0, str(ROOT / relative))

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w80_ca00q7a_project_pnl as q7a
import run_mybee_w80_ca00wb9_temporal_read as wb9
from nex_oa.human_authority_profiles import (
    OA_AUTHORITY_PROFILE_BUSINESS_APPROVER,
    resolve_human_authority_profile,
)
from nex_runtime.canonical_generation_binding import CANONICAL_GENERATION_BINDING
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00YB10_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00yb10_organization_read_acceptance.v1"
EXTENSION_SCHEMA_VERSION = "mybee_w80_ca00yb10_organization_read_extension.v1"
PLAYWRIGHT_RUNNER = ROOT / (
    "apps/nex-ae-web/scripts/runMyBeeW80Ca00Yb10OrganizationRead.mjs"
)
REPORT = ROOT / "reports/deployment/mybee-w80-ca00yb10-organization-read.json"
BROWSER_REPORT = ROOT / (
    "reports/deployment/mybee-w80-ca00yb10-organization-read-browser.json"
)
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00yb10-organization-read"
PRIVATE_FAILURE_LOG = ROOT / ("reports/private/mybee-w80-ca00yb10-runtime-failure.log")
EXPECTED_OPERATIONS = frozenset(
    {
        "PROJECT.PROJECT.LIST",
        "PROJECT.PROJECT.GET",
        "BUSINESS.PROPOSAL.LIST",
        "BUSINESS.PROPOSAL.GET",
        "FINANCE.VOUCHER.LIST",
        "FINANCE.VOUCHER.GET",
        "FINANCE.PROJECT_PNL.LIST",
        "FINANCE.PROJECT_PNL.GET",
    }
)
REQUIRED_LEADER_SCOPES = frozenset(
    {
        "tenant:organization:read",
        "business:proposal:read",
        "finance:voucher:read",
    }
)


class OrganizationReadAcceptanceError(RuntimeError):
    pass


def run_organization_read_acceptance(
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
    journey_observed_from = datetime.now(UTC)
    state: dict[str, Any] = {}

    def live_extension(**values: Any) -> Mapping[str, Any]:
        q7a_state = values["q7a_state"]
        browser = _run_browser_with_diagnostics(
            _browser_environment(
                values,
                q7a_state=q7a_state,
                phase="live",
                observed_from=journey_observed_from,
            ),
            values["runtime_env"],
            root=root,
        )
        interaction_ids = tuple(
            str(item["interaction_id"]) for item in browser["outcomes"]
        )
        database = wb9._database_evidence(
            values["urls"],
            tenant_id=str(q7a_state["tenant_id"]),
            project_code=str(q7a_state["project_code"]),
            interaction_ids=interaction_ids,
            expected_operations=EXPECTED_OPERATIONS,
            expected_projection=q7a_state["database"]["projection"],
        )
        checks = {
            **database["checks"],
            "all_eight_operations_executed": {
                item["operation_id"] for item in browser["outcomes"]
            }
            == EXPECTED_OPERATIONS,
            "all_owner_projections_equivalent": all(
                item["owner_projection_equivalent"] is True
                for item in browser["outcomes"]
            ),
            "all_public_projections_privacy_safe": all(
                item["privacy_safe"] is True for item in browser["outcomes"]
            ),
            "cross_tenant_injection_denied": browser.get(
                "cross_tenant_injection_denied"
            )
            is True,
        }
        wb9._require_checks(checks, "organization-live")
        state.update(browser=browser, database=database)
        return {
            "schema_version": EXTENSION_SCHEMA_VERSION,
            "phase": "live",
            "status": "PASS",
            "browser": browser,
            "database": database,
            "checks": checks,
            "actual_postgres": True,
            "actual_playwright": True,
            "actual_remote_generation": True,
            "menu_api_ia_equivalence": True,
            "secret_included": False,
            "raw_prompt_included": False,
        }

    def post_restart_extension(**values: Any) -> Mapping[str, Any]:
        q7a_state = values["q7a_state"]
        browser = _run_browser_with_diagnostics(
            _browser_environment(
                values,
                q7a_state=q7a_state,
                phase="post-restart",
                observed_from=journey_observed_from,
            ),
            values["runtime_env"],
            root=root,
        )
        database = wb9._database_evidence(
            values["urls"],
            tenant_id=str(q7a_state["tenant_id"]),
            project_code=str(q7a_state["project_code"]),
            interaction_ids=tuple(
                str(item["interaction_id"]) for item in browser["outcomes"]
            ),
            expected_operations=frozenset({"PROJECT.PROJECT.LIST"}),
            expected_projection=q7a_state["database"]["projection"],
        )
        live_current = next(
            item
            for item in state["browser"]["outcomes"]
            if item["id"] == "current-team-projects"
        )
        restart_current = browser["outcomes"][0]
        checks = {
            **database["checks"],
            "owner_hash_restart_stable": restart_current["source_result_hash"]
            == live_current["source_result_hash"],
            "fresh_interaction_after_restart": restart_current["interaction_id"]
            not in {item["interaction_id"] for item in state["browser"]["outcomes"]},
            "cross_tenant_injection_denied": browser.get(
                "cross_tenant_injection_denied"
            )
            is True,
        }
        wb9._require_checks(checks, "organization-post-restart")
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
        raise OrganizationReadAcceptanceError(
            f"W80-CA00Y-B.10 live acceptance failed: {exc}"
        ) from exc

    live_evidence = _find_extension(result, phase="live")
    post_restart_evidence = _find_extension(result, phase="post-restart")
    references = q7a._number_screenshot_evidence(SCREENSHOT_DIR)
    final_result = {
        **source,
        **q7a._rewrite_screenshot_references(result, references),
        "live": {
            "extension": q7a._rewrite_screenshot_references(live_evidence, references)
        },
        "post_restart": {
            "extension": q7a._rewrite_screenshot_references(
                post_restart_evidence, references
            )
        },
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Y-B.10",
        "status": "PASS",
        "executed": True,
        "source_revision": _source_revision(root),
        "actual_test_postgres": True,
        "actual_compose": True,
        "actual_playwright": True,
        "actual_remote_generation": True,
        "provider_model_ref": CANONICAL_GENERATION_BINDING.model_name,
        "provider_model_revision": CANONICAL_GENERATION_BINDING.model_revision,
        "screenshot_count": len(references) // 2,
        "zero_residue": bool(result.get("zero_residue")),
        "secret_included": False,
        "raw_prompt_included": False,
    }
    installed._write_report(REPORT, final_result)
    browser_evidence = {
        "schema_version": "mybee_w80_ca00yb10_browser_evidence.v1",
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


def _browser_environment(
    values: Mapping[str, Any],
    *,
    q7a_state: Mapping[str, Any],
    phase: str,
    observed_at: datetime | None = None,
    observed_from: datetime | None = None,
) -> dict[str, str]:
    admitted = values["admitted"]
    profile = admitted.profile
    leader = _profile_entry(profile["actors"], alias="research_team_lead")
    member = _profile_entry(profile["actors"], alias="requester")
    organization = _profile_entry(
        profile["organizations"], alias=str(leader["organization_alias"])
    )
    period_start = date.fromisoformat(
        str(profile["scenarios"]["project"]["start_date"])
    )
    fiscal_year = int(q7a_state["fiscal_year"])
    period_no = int(q7a_state["period_no"])
    accounting_period_end = _next_month_start(fiscal_year, period_no)
    observation_time = observed_at or datetime.now(UTC)
    if observation_time.tzinfo is None:
        raise OrganizationReadAcceptanceError(
            "Protected organization observation time must be timezone-aware"
        )
    observation_time = observation_time.astimezone(UTC)
    history_observed_from = observed_from or observation_time - timedelta(seconds=5)
    if history_observed_from.tzinfo is None:
        raise OrganizationReadAcceptanceError(
            "Protected organization history start must be timezone-aware"
        )
    history_observed_from = history_observed_from.astimezone(UTC)
    if history_observed_from >= observation_time:
        raise OrganizationReadAcceptanceError(
            "Protected organization history requires an elapsed interval"
        )
    period_end = min(
        accounting_period_end,
        observation_time.date() + timedelta(days=1),
    )
    if period_end <= period_start:
        raise OrganizationReadAcceptanceError(
            "Protected organization history requires an elapsed interval"
        )
    return {
        **values["browser_env"],
        "NEX_MYBEE_W80_CA00YB10_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00YB10_SCREENSHOT_DIR": str(SCREENSHOT_DIR),
        "NEX_MYBEE_W80_CA00YB10_TENANT_ID": str(q7a_state["tenant_id"]),
        "NEX_MYBEE_W80_CA00YB10_LEADER_EMPLOYEE_ID": str(leader["employee_id"]),
        "NEX_MYBEE_W80_CA00YB10_PASSWORD": admitted.initial_password,
        "NEX_MYBEE_W80_CA00YB10_ORGANIZATION_NAME": str(organization["display_name"]),
        "NEX_MYBEE_W80_CA00YB10_MEMBER_NAME": str(member["display_name"]),
        "NEX_MYBEE_W80_CA00YB10_PROJECT_CODE": str(q7a_state["project_code"]),
        "NEX_MYBEE_W80_CA00YB10_PERIOD_START": period_start.isoformat(),
        "NEX_MYBEE_W80_CA00YB10_PERIOD_END": period_end.isoformat(),
        "NEX_MYBEE_W80_CA00YB10_HISTORY_OBSERVED_FROM": (
            history_observed_from.isoformat(timespec="microseconds")
        ),
        "NEX_MYBEE_W80_CA00YB10_HISTORY_OBSERVED_UNTIL": (
            observation_time.isoformat(timespec="microseconds")
        ),
        "NEX_MYBEE_W80_CA00YB10_FISCAL_YEAR": str(fiscal_year),
        "NEX_MYBEE_W80_CA00YB10_PERIOD_NO": str(period_no),
        "NEX_MYBEE_W80_CA00YB10_PHASE": phase,
    }


def _profile_entry(
    values: Sequence[Mapping[str, Any]], *, alias: str
) -> Mapping[str, Any]:
    matches = [item for item in values if item.get("alias") == alias]
    if len(matches) != 1:
        raise OrganizationReadAcceptanceError(
            f"Protected live profile alias is missing or ambiguous: {alias}"
        )
    return matches[0]


def _next_month_start(year: int, month: int) -> date:
    return date(year + (1 if month == 12 else 0), 1 if month == 12 else month + 1, 1)


def _run_browser_with_diagnostics(
    environ: Mapping[str, str],
    runtime_env: Mapping[str, str],
    *,
    root: Path,
) -> dict[str, Any]:
    completed = subprocess.run(
        ("node", str(PLAYWRIGHT_RUNNER)),
        cwd=root / "apps/nex-ae-web",
        env=dict(environ),
        capture_output=True,
        text=True,
        timeout=3600,
        check=False,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        diagnostic = _capture_runtime_failure_logs(runtime_env, root=root)
        raise OrganizationReadAcceptanceError(
            "Organization READ Playwright output is invalid: "
            + completed.stderr[-2000:]
            + f"; diagnostic={diagnostic}"
        ) from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        diagnostic = _capture_runtime_failure_logs(runtime_env, root=root)
        raise OrganizationReadAcceptanceError(
            "Organization READ Playwright failed: "
            + completed.stderr[-4000:]
            + f"; diagnostic={diagnostic}"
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


def _find_extension(value: Any, *, phase: str) -> dict[str, Any]:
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
        raise OrganizationReadAcceptanceError(
            "Organization READ extension evidence is missing or ambiguous: " + phase
        )
    return next(iter(matches.values()))


def _prepare_screenshot_directory(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    for existing in directory.iterdir():
        if existing.is_file() and existing.suffix == ".png":
            existing.unlink()


def _source_revision(root: Path) -> str:
    completed = subprocess.run(
        ("git", "rev-parse", "HEAD"),
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        PLAYWRIGHT_RUNNER,
        root / "scripts/deployment/run_mybee_w80_ca00q7a_project_pnl.py",
        root
        / "deployment/environments/ae-product-capability-registry.mybee-m1.v11.json",
        root / "deployment/locks/ae-mybee-m1-runtime-admission.v11.json",
        root / "deployment/locks/ae-mybee-m1-runtime-activation.v11.json",
        root / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v10.json",
        root
        / "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v1.json",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise OrganizationReadAcceptanceError(
            "W80-CA00Y-B.10 source artifacts are missing: " + ",".join(missing)
        )
    package = json.loads((root / "apps/nex-ae-web/package.json").read_text())
    if "smoke:mybee-w80-ca00yb10-organization-read" not in package.get("scripts", {}):
        raise OrganizationReadAcceptanceError(
            "W80-CA00Y-B.10 Playwright command is not registered"
        )
    profile = resolve_human_authority_profile(OA_AUTHORITY_PROFILE_BUSINESS_APPROVER)
    if not REQUIRED_LEADER_SCOPES <= set(profile.scopes):
        raise OrganizationReadAcceptanceError(
            "BUSINESS_APPROVER organization READ scopes are incomplete"
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Y-B.10",
        "source_admitted": True,
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": True,
        "canonical_registry_version": 13,
        "operation_count": len(EXPECTED_OPERATIONS),
        "business_approver_leader_scopes": sorted(REQUIRED_LEADER_SCOPES),
        "new_process_or_queue_admissible": False,
        "direct_business_database_writes_admissible": False,
        "provider_model_ref": CANONICAL_GENERATION_BINDING.model_name,
        "provider_model_revision": CANONICAL_GENERATION_BINDING.model_revision,
        "secret_included": False,
        "raw_prompt_included": False,
    }


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00yb10_organization_read=" + str(result["status"]).lower(),
            "operations=" + str(result.get("operation_count", 0)),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "live_generation="
            + str(bool(result.get("actual_remote_generation"))).lower(),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00Y-B.10 organization READ protected acceptance."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)
    result = run_organization_read_acceptance(execute=args.execute)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, ensure_ascii=False, sort_keys=True)
    )
    return 0 if result.get("status") in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
