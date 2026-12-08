#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import inspect
import json
import os
import secrets
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
for relative in (
    "services/_shared",
    "services/nex-ae-api",
    "services/nex-eos",
    "services/nex-oa",
    "domains/mybee",
    "scripts/deployment",
):
    sys.path.insert(0, str(ROOT / relative))

import mybee_m1_product_acceptance_support as support
import run_canonical_platform_installed_acceptance as installed
import run_mybee_w70_cp_m1_product_golden_journey as m1_acceptance
import run_mybee_w80_ca00m9_installed_administration as administration
from mybee_ax.domain.project_templates import load_d12_project_template
from nex_eos import (
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    BusinessNumberProfileInput,
    EosBusinessNumberService,
    OrgUnitInput,
    SqlAlchemyEosApprovalPolicyRepository,
    SqlAlchemyEosOrganizationRepository,
)
from nex_oa.memberships import SqlAlchemyOaTenantMembershipRegistry
from nex_runtime.canonical_generation_binding import CANONICAL_GENERATION_BINDING
from nex_runtime.current_platform_installation import CURRENT_JOURNEY_WORKERS
from nex_runtime.database import sqlalchemy_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00M10_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00m10_tenant_to_journal.v1"
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00m10-tenant-to-journal.json"
DEFAULT_BROWSER_REPORT = (
    ROOT / "reports/deployment/mybee-w80-ca00m10-browser-evidence.json"
)
DEFAULT_RESTART_REPORT = (
    ROOT / "reports/deployment/mybee-w80-ca00m10-restart-evidence.json"
)
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00m10-tenant-to-journal"
PLAYWRIGHT_RUNNER = (
    ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00M10TenantToJournal.mjs"
)
PROCESS_TIMEOUT_SECONDS = 5_400


class TenantToJournalJourneyError(RuntimeError):
    pass


def run_tenant_to_journal_journey(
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
        return {**source, **_execute(env, root=root), "executed": True}
    except Exception as exc:  # noqa: BLE001 - protected receipt records failure
        issue = str(exc)
        return {
            **source,
            "status": "FAIL",
            "executed": True,
            "issues": [issue],
            "zero_residue": "zero_residue=True" in issue,
            "secret_included": False,
            "raw_prompt_included": False,
        }


def _source_admission(root: Path) -> dict[str, Any]:
    installed_source = installed._source_admission(root)
    if not PLAYWRIGHT_RUNNER.is_file():
        raise TenantToJournalJourneyError("M10 Playwright runner is missing")
    package = json.loads(
        (root / "apps/nex-ae-web/package.json").read_text(encoding="utf-8")
    )
    command = "smoke:mybee-w80-ca00m10-tenant-to-journal"
    if command not in package.get("scripts", {}):
        raise TenantToJournalJourneyError("M10 Playwright command is not registered")
    source = PLAYWRIGHT_RUNNER.read_text(encoding="utf-8")
    required_markers = (
        "tenant-users",
        "organization",
        '"project"',
        "NEX_MYBEE_W80_CA00M10_PROJECT_NAME",
        "BUSINESS_APPROVER",
        "ACCOUNTING_APPROVER",
        "ProjectAttachmentContentUnavailable",
        "ProjectRejectionTimestampPresentationInvalid",
        "rejected_project_request_code",
        "Project 개요",
        "expectedScenarioCount: 1",
        "spend_evidence_ready_before_voucher",
        "post-restart",
        "AccessHistoryIdentityIncomplete",
    )
    missing = [marker for marker in required_markers if marker not in source]
    if missing:
        raise TenantToJournalJourneyError("M10 Playwright contract markers are missing")
    legacy_browser_shortcuts = tuple(
        marker
        for marker in (
            "projectReferenceAdmission(",
            'getByLabel("Project Manager 계정").fill',
            'getByLabel("사용자 계정").last().fill',
            'getByLabel("시작일").fill("2026-11-01")',
        )
        if marker in source
    )
    if legacy_browser_shortcuts:
        raise TenantToJournalJourneyError(
            "Legacy Project application browser shortcut detected: "
            + ",".join(legacy_browser_shortcuts)
        )
    product_roots = (root / "services/nex-ae-api", root / "domains/mybee")
    forbidden = ("W80-CA00M10", "w80-ca00m10")
    residue = sorted(
        str(path.relative_to(root))
        for product_root in product_roots
        for path in product_root.rglob("*.py")
        if any(value in path.read_text(encoding="utf-8") for value in forbidden)
    )
    if residue:
        raise TenantToJournalJourneyError("M10 identity leaked into product runtime")
    project_seed_shortcuts = _installed_project_seed_shortcuts()
    if project_seed_shortcuts:
        raise TenantToJournalJourneyError(
            "Installed Project seed shortcut detected: "
            + ",".join(project_seed_shortcuts)
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00M.10",
        "source_admitted": True,
        "installed_prerequisite": installed_source["source_admitted"],
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_openbao_required": True,
        "actual_rustfs_required": True,
        "actual_remote_generation_required": True,
        "actual_playwright_required": True,
        "restart_replay_required": True,
        "cross_tenant_denial_required": True,
        "zero_residue_required": True,
        "journey_count": 1,
        "installed_project_seed_profile": "MASTER_DATA_ONLY",
        "installed_project_seed_shortcuts": project_seed_shortcuts,
        "legacy_project_browser_shortcuts": legacy_browser_shortcuts,
        "scenario_product_residue": residue,
        "secret_included": False,
        "raw_prompt_included": False,
    }


def _installed_project_seed_shortcuts() -> list[str]:
    source = inspect.getsource(_seed_business_master)
    forbidden = (
        "include_project_outcomes=True",
        "create_project(",
        "add_membership(",
        "append_project_entitlement_snapshot(",
        "append_project_lifecycle_event(",
        "_seed_work_codes(",
        "_seed_allocation_plan(",
    )
    return sorted(marker for marker in forbidden if marker in source)


def _execute(env: Mapping[str, str], *, root: Path) -> dict[str, Any]:
    _require_generation_provider_environment(env)
    tenant_id = "T" + secrets.token_hex(2).upper()[:3]
    baseline, second_business = _dynamic_baseline(tenant_id)
    passwords = {
        "platform": secrets.token_urlsafe(28),
        "tenant_admin": secrets.token_urlsafe(28),
        "requester": secrets.token_urlsafe(28),
        "business_1": secrets.token_urlsafe(28),
        "business_2": secrets.token_urlsafe(28),
        "accounting": secrets.token_urlsafe(28),
    }
    users = (
        {
            **baseline["principals"]["requester"],
            "authority_profile": "ORDINARY_USER",
            "password": passwords["requester"],
        },
        {
            **baseline["principals"]["business_approver"],
            "authority_profile": "BUSINESS_APPROVER",
            "password": passwords["business_1"],
        },
        {
            **second_business,
            "authority_profile": "BUSINESS_APPROVER",
            "password": passwords["business_2"],
        },
        {
            **baseline["principals"]["accounting_approver"],
            "authority_profile": "ACCOUNTING_APPROVER",
            "password": passwords["accounting"],
        },
    )
    session_id = (
        "mybee-w80-ca00m10-"
        + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        + "-"
        + secrets.token_hex(4)
    )
    runtime_env = {
        **env,
        "NEX_AE_WEB_TENANT_ID": "platform-home",
        "NEX_DIAGNOSTIC_EVIDENCE_MODE": "LIVE_JOURNEY",
        "NEX_DIAGNOSTIC_EVIDENCE_SESSION_ID": session_id,
        "NEX_DIAGNOSTIC_EVIDENCE_INCLUDE_RAW": "true",
        "NEX_DIAGNOSTIC_EVIDENCE_RETENTION_DAYS": "7",
        "NEX_CANONICAL_PLATFORM_SEMANTIC_CALIBRATION_POLICIES_JSON": (
            m1_acceptance._semantic_calibration_json(
                model_ref=CANONICAL_GENERATION_BINDING.model_revision
            )
        ),
    }
    runtime_env, isolation = administration._prepare_test_database_isolation(
        runtime_env,
        schema_prefix="w80_ca00m10",
        evidence_schema_version="mybee_w80_ca00m10_test_database_set.v1",
    )
    screenshot_dir = Path(
        env.get("NEX_MYBEE_W80_CA00M10_SCREENSHOT_DIR") or SCREENSHOT_DIR
    )
    screenshot_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    for existing in screenshot_dir.glob("*"):
        if existing.is_file():
            existing.unlink()
    browser_env = {
        **runtime_env,
        "NEX_MYBEE_W80_CA00M10_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00M10_SCREENSHOT_DIR": str(screenshot_dir),
        "NEX_MYBEE_W80_CA00M10_TENANT_ID": tenant_id,
        "NEX_MYBEE_W80_CA00M10_PLATFORM_EMPLOYEE_ID": "M10-PLATFORM",
        "NEX_MYBEE_W80_CA00M10_PLATFORM_PASSWORD": passwords["platform"],
        "NEX_MYBEE_W80_CA00M10_TENANT_ADMIN_EMPLOYEE_ID": "M10-ADMIN",
        "NEX_MYBEE_W80_CA00M10_TENANT_ADMIN_PASSWORD": passwords["tenant_admin"],
        "NEX_MYBEE_W80_CA00M10_USERS_JSON": json.dumps(users),
        "NEX_MYBEE_W80_CA00M10_PROJECT_NAME": str(
            baseline["projects"][0]["name"]
        ),
        "NEX_MYBEE_W80_CA00M10_SCENARIO_JSON": "[]",
        "NEX_MYBEE_M1_GOLDEN_TIMEOUT_MS": "90000",
        "NEX_MYBEE_M1_GOLDEN_SEMANTIC_SUBMIT_TIMEOUT_MS": "180000",
        "NEX_MYBEE_M1_GOLDEN_RESULT_TIMEOUT_MS": "900000",
        "NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE": env.get(
            "NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE", "/usr/bin/google-chrome"
        ),
    }
    state: dict[str, Any] = {}

    def live_hook(**values: Any) -> Mapping[str, Any]:
        urls = dict(values["urls"])
        installed_runtime_env = values["runtime_env"]
        administration._seed_platform_administrator(
            urls["nex-oa"],
            tenant_id="platform-home",
            subject_id="M10-PLATFORM",
            employee_id="M10-PLATFORM",
            password=passwords["platform"],
        )
        platform = _run_browser(browser_env, phase="platform")
        _require_pass(platform, "platform")
        if platform.get("replay_same_tenant") is not True:
            raise TenantToJournalJourneyError("Tenant command replay drifted")

        administration._seed_existing_subject_credential(
            urls["nex-oa"],
            tenant_id=tenant_id,
            subject_id="M10-ADMIN",
            employee_id="M10-ADMIN",
            password=passwords["tenant_admin"],
            display_name="M10 Tenant Administrator",
        )
        installed_runtime_env["NEX_AE_WEB_TENANT_ID"] = tenant_id
        browser_env["NEX_AE_WEB_TENANT_ID"] = tenant_id
        installed._compose(
            installed_runtime_env,
            root=root,
            arguments=(
                "up",
                "-d",
                "--force-recreate",
                "--wait",
                "--wait-timeout",
                "120",
                "nex-ae-web",
            ),
        )

        tenant_users = _run_browser(browser_env, phase="tenant-users")
        _require_pass(tenant_users, "tenant-users")
        if tenant_users.get("cross_tenant_status") != 403 or not all(
            tenant_users.get("sod", {}).values()
        ):
            raise TenantToJournalJourneyError("Tenant user SoD admission failed")
        for user in users:
            administration._seed_existing_subject_credential(
                urls["nex-oa"],
                tenant_id=tenant_id,
                subject_id=str(user["subject_id"]),
                employee_id=str(user["employee_id"]),
                password=str(user["password"]),
                display_name=str(user["display_name"]),
            )

        master = _seed_business_master(urls["nex-eos"], baseline)
        if any(
            int(master[key]) != 0
            for key in (
                "projects",
                "project_memberships",
                "project_agents_expected",
                "allocation_plans",
            )
        ):
            raise TenantToJournalJourneyError(
                "Installed master-data seed created a Project outcome"
            )
        organization = _run_browser(browser_env, phase="organization")
        _require_pass(organization, "organization")
        approval_authority = _bind_approver_position_authority(
            urls["nex-oa"], tenant_id=tenant_id, users=users
        )
        project = _run_browser(browser_env, phase="project")
        _require_pass(project, "project")
        approved_project = _rebind_approved_project_identity(
            baseline,
            urls["nex-eos"],
            tenant_id=tenant_id,
            project_request_code=str(project["project_request_code"]),
            project_code=str(project["project_code"]),
        )
        browser_env["NEX_MYBEE_W80_CA00M10_SCENARIO_JSON"] = json.dumps(
            [_journal_scenario(baseline)]
        )
        initial_synchronization = _wait_for_installed_authority(
            urls,
            tenant_id=tenant_id,
            primary_project_code=approved_project["project_code"],
            expected_project_count=1,
            expected_primary_grant_count=4,
            expected_entitlement_event_count=1,
        )
        project_business_readiness = _activate_project_business_readiness(
            runtime_dir=Path(values["runtime_dir"]),
            materials=values["materials"],
            ae_database_url=urls["nex-ae-api"],
            tenant_id=tenant_id,
            approved_project=approved_project,
        )
        authority = {
            "source": "APPROVED_PROJECT_APPLICATION",
            "project_request_code": approved_project["project_request_code"],
            "project_code": approved_project["project_code"],
        }
        synchronized = dict(initial_synchronization)

        try:
            journal = _run_browser(browser_env, phase="journal")
        except TenantToJournalJourneyError as exc:
            ae_logs, ae_log_returncode = m1_acceptance._collect_ae_runtime_logs(
                installed_runtime_env,
                root=root,
            )
            diagnostics = {
                "ae_runtime": m1_acceptance._runtime_database_failure_summary(
                    urls["nex-ae-api"], tenant_id=tenant_id
                ),
                "ae_step_results": _runtime_step_result_failure_summary(
                    urls["nex-ae-api"], tenant_id=tenant_id
                ),
                "ae_runtime_log": m1_acceptance._wc_delivery_failure_summary(
                    ae_logs,
                    returncode=ae_log_returncode,
                ),
                "wc_delivery": m1_acceptance._wc_database_progress_summary(
                    urls["nex-wc"], tenant_id=tenant_id
                ),
                "eos_approval": m1_acceptance._eos_approval_authority_summary(
                    urls["nex-wc"],
                    urls["nex-eos"],
                    tenant_id=tenant_id,
                ),
                "eos_posting": _eos_posting_failure_summary(
                    urls["nex-eos"], tenant_id=tenant_id
                ),
            }
            failed = json.loads(DEFAULT_BROWSER_REPORT.read_text(encoding="utf-8"))
            installed._write_report(
                DEFAULT_BROWSER_REPORT,
                {**failed, "runtime_diagnostics": diagnostics},
            )
            raise TenantToJournalJourneyError(
                f"{exc}; "
                f"diagnostics={json.dumps(diagnostics, sort_keys=True)}"
            ) from exc
        _require_pass(journal, "journal")
        scenario_result = journal.get("scenarios", [{}])[0]
        interaction_id = str(scenario_result.get("interaction_id") or "")
        if not interaction_id:
            raise TenantToJournalJourneyError("Journal interaction identity missing")
        browser_env["NEX_MYBEE_W80_CA00M10_INTERACTION_ID"] = interaction_id
        database = _database_evidence(
            urls,
            tenant_id=tenant_id,
            interaction_id=interaction_id,
            expected_project_code=str(baseline["projects"][0]["project_code"]),
        )
        if not all(database["checks"].values()):
            raise TenantToJournalJourneyError(
                "Tenant-to-Journal database invariants failed: "
                + ",".join(
                    key for key, passed in database["checks"].items() if not passed
                )
            )
        state.update(
            interaction_id=interaction_id,
            database=database,
        )
        installed._write_report(DEFAULT_BROWSER_REPORT, journal)
        return {
            "status": "PASS",
            "platform": platform,
            "tenant_users": tenant_users,
            "organization": organization,
            "project": project,
            "approved_project": _approved_project_receipt(approved_project),
            "master_data": master,
            "approval_position_authority": approval_authority,
            "authority_extension": authority,
            "initial_authority_synchronization": initial_synchronization,
            "authority_synchronization": synchronized,
            "project_business_readiness": project_business_readiness,
            "journal": journal,
            "database": database,
            "actual_postgres": True,
            "actual_remote_generation": True,
            "actual_playwright": True,
            "provider_model_ref": CANONICAL_GENERATION_BINDING.model_name,
            "provider_model_revision": CANONICAL_GENERATION_BINDING.model_revision,
            "secret_included": False,
            "raw_prompt_included": False,
        }


    def post_restart_hook(**values: Any) -> Mapping[str, Any]:
        urls = dict(values["urls"])
        recovered = _run_browser(browser_env, phase="post-restart")
        _require_pass(recovered, "post-restart")
        database = _database_evidence(
            urls,
            tenant_id=tenant_id,
            interaction_id=str(state["interaction_id"]),
            expected_project_code=str(baseline["projects"][0]["project_code"]),
        )
        checks = {
            "lineage_stable": database["lineage"] == state["database"]["lineage"],
            "cardinality_stable": database["counts"] == state["database"]["counts"],
            "database_checks_pass": all(database["checks"].values()),
            "workspace_result_restored": (
                recovered.get("result_status") == "SUCCEEDED"
                and recovered.get("result_surface_visible") is True
            ),
            "access_history_restored": all(
                recovered.get("access_history", {}).values()
            ),
        }
        if not all(checks.values()):
            raise TenantToJournalJourneyError("post-restart M10 invariants failed")
        receipt = {
            "status": "PASS",
            "checks": checks,
            "browser": recovered,
            "database": database,
            "secret_included": False,
        }
        installed._write_report(DEFAULT_RESTART_REPORT, receipt)
        return receipt

    execution_error: Exception | None = None
    result: dict[str, Any] | None = None
    try:
        result = dict(
            installed.execute_canonical_platform_acceptance(
                runtime_env,
                root=root,
                image_report_path=installed.DEFAULT_IMAGE_REPORT,
                ae_image_report_path=installed.DEFAULT_AE_IMAGE_REPORT,
                additional_services=(
                    "nex-ag",
                    "nex-cx",
                    "nex-mo",
                    "nex-wa",
                    "nex-wa-evidence-consumer",
                    "nex-ae-web",
                ),
                live_hook=live_hook,
                restart_services=(
                    "nex-oa",
                    "nex-ae-api",
                    "nex-wc",
                    "nex-eos",
                    "nex-wa",
                    "nex-ag",
                    "nex-ae-web",
                    *CURRENT_JOURNEY_WORKERS,
                    "nex-wa-evidence-consumer",
                ),
                post_restart_hook=post_restart_hook,
                worker_inventory=CURRENT_JOURNEY_WORKERS,
                database_targets=isolation["targets"],
                database_profile="test",
            )
        )
    except Exception as exc:  # noqa: BLE001 - cleanup must always run
        execution_error = exc
    cleanup = administration._drop_isolated_schemas(isolation["handles"])
    if execution_error is not None:
        raise TenantToJournalJourneyError(
            f"{execution_error}; zero_residue={cleanup['zero_residue']}"
        ) from execution_error
    if result is None or not cleanup["zero_residue"]:
        raise TenantToJournalJourneyError("M10 cleanup did not converge")
    result.update(
        status="PASS",
        actual_test_postgres=True,
        actual_playwright=True,
        actual_remote_generation=True,
        database_isolation={**isolation["evidence"], "cleanup": cleanup},
        zero_residue=True,
        screenshot_directory=str(screenshot_dir.relative_to(root)),
        screenshot_count=len(tuple(screenshot_dir.glob("*.png"))),
        provider_contacted=True,
        secret_included=False,
        raw_prompt_included=False,
    )
    installed._assert_redacted(result, set(passwords.values()))
    return result


def _runtime_step_result_failure_summary(
    database_url: str,
    *,
    tenant_id: str,
) -> str:
    engine = create_engine(sqlalchemy_database_url(database_url), poolclass=NullPool)
    try:
        with engine.connect() as connection:
            steps = connection.execute(
                text(
                    "SELECT execution.agent_type, step.compiled_step_key, "
                    "step.state, step.error_ref FROM ae_executable_step AS step "
                    "JOIN ae_agent_execution AS execution "
                    "ON execution.tenant_id = step.tenant_id "
                    "AND execution.agent_execution_id::text = "
                    "step.agent_execution_id::text "
                    "WHERE step.tenant_id = :tenant "
                    "ORDER BY execution.created_at, step.step_index"
                ),
                {"tenant": tenant_id},
            ).all()
            results = connection.execute(
                text(
                    "SELECT execution.agent_type, result.compiled_step_key, "
                    "result.status, result.error_ref, "
                    "result.result_payload ->> 'failure_code', "
                    "result.result_payload ->> 'commit_state', "
                    "result.result_payload ->> 'verification_status' "
                    "FROM ae_step_result AS result "
                    "JOIN ae_agent_execution AS execution "
                    "ON execution.tenant_id = result.tenant_id "
                    "AND execution.agent_execution_id = result.agent_execution_id "
                    "WHERE result.tenant_id = :tenant "
                    "ORDER BY execution.created_at, result.completed_at"
                ),
                {"tenant": tenant_id},
            ).all()
            agent_results = connection.execute(
                text(
                    "SELECT execution.agent_type, result.status "
                    "FROM ae_agent_result AS result "
                    "JOIN ae_agent_execution AS execution "
                    "ON execution.tenant_id = result.tenant_id "
                    "AND execution.agent_execution_id = result.agent_execution_id "
                    "WHERE result.tenant_id = :tenant "
                    "ORDER BY result.created_at"
                ),
                {"tenant": tenant_id},
            ).all()
    except Exception:  # noqa: BLE001 - diagnostics must remain non-blocking
        return "unavailable"
    finally:
        engine.dispose()
    return ",".join(
        (
            "steps=" + _bounded_diagnostic_rows(steps),
            "results=" + _bounded_diagnostic_rows(results),
            "agent_results=" + _bounded_diagnostic_rows(agent_results),
        )
    )


def _eos_posting_failure_summary(database_url: str, *, tenant_id: str) -> str:
    engine = create_engine(sqlalchemy_database_url(database_url), poolclass=NullPool)
    try:
        with engine.connect() as connection:
            operations = connection.execute(
                text(
                    "SELECT operation, commit_state FROM eos_business_operation "
                    "WHERE tenant_id = :tenant ORDER BY created_at DESC LIMIT 4"
                ),
                {"tenant": tenant_id},
            ).all()
            candidate = connection.execute(
                text(
                    "SELECT state FROM eos_voucher_candidate "
                    "WHERE tenant_id = :tenant ORDER BY updated_at DESC LIMIT 1"
                ),
                {"tenant": tenant_id},
            ).first()
            journal_count = connection.execute(
                text(
                    "SELECT COUNT(*) FROM eos_journal_header WHERE tenant_id = :tenant"
                ),
                {"tenant": tenant_id},
            ).scalar_one()
    except Exception:  # noqa: BLE001 - diagnostics must remain non-blocking
        return "unavailable"
    finally:
        engine.dispose()
    candidate_rows = () if candidate is None else (candidate,)
    return ",".join(
        (
            "operations=" + _bounded_diagnostic_rows(operations),
            "candidate=" + _bounded_diagnostic_rows(candidate_rows),
            f"journals={int(journal_count)}",
        )
    )


def _bounded_diagnostic_rows(rows: Sequence[Sequence[object]]) -> str:
    admitted = tuple(rows)[:24]
    if not admitted:
        return "none"
    return "|".join(
        ":".join(m1_acceptance._diagnostic_token(value) for value in row)
        for row in admitted
    )


def _require_generation_provider_environment(env: Mapping[str, str]) -> None:
    required = ("NEX_MO_VLLM_API_KEY",)
    missing = [name for name in required if not str(env.get(name) or "").strip()]
    if missing:
        raise TenantToJournalJourneyError(
            "M10 protected generation configuration is missing: " + ",".join(missing)
        )


def _dynamic_baseline(tenant_id: str) -> tuple[dict[str, Any], dict[str, str]]:
    baseline = copy.deepcopy(support.load_acceptance_baseline())
    baseline["tenant"] = {
        "tenant_id": tenant_id,
        "display_name": "W80 CA00M10 Installed Tenant",
    }
    baseline["company"] = {
        **baseline["company"],
        "company_id": str(uuid5(NAMESPACE_URL, f"{tenant_id}:company")),
        "company_code": "M10C",
        "name": "M10 Installed Company",
    }
    principals = {
        "requester": {
            "employee_id": "M10-REQUESTER",
            "subject_id": "M10-REQUESTER",
            "display_name": "M10 Requester",
        },
        "business_approver": {
            "employee_id": "M10-BUSINESS-1",
            "subject_id": "M10-BUSINESS-1",
            "display_name": "M10 Business Approver 1",
        },
        "accounting_approver": {
            "employee_id": "M10-ACCOUNTING",
            "subject_id": "M10-ACCOUNTING",
            "display_name": "M10 Accounting Approver",
        },
    }
    second_business = {
        "employee_id": "M10-BUSINESS-2",
        "subject_id": "M10-BUSINESS-2",
        "display_name": "M10 Business Approver 2",
    }
    baseline["principals"] = principals
    for index, project in enumerate(baseline["projects"], start=1):
        project.update(
            project_id=str(uuid5(NAMESPACE_URL, f"{tenant_id}:project:{index}")),
            project_code=f"{tenant_id}D26000{index}",
            project_request_code=f"{tenant_id}R26000{index}",
            name=f"M10 Installed Project {index}",
        )
    baseline["transactions"][0].update(
        amount="15000000.00",
        currency="KRW",
        counterparty="M10-SUPPLIER",
        document_subject="M10 외부 용역비 품의",
    )
    return baseline, second_business


def _journal_scenario(baseline: Mapping[str, Any]) -> dict[str, Any]:
    transaction = baseline["transactions"][0]
    return {
        "scenario_id": "tenant-journal",
        "expected_business_stages": 2,
        "outcome": "JOURNAL_SUCCESS",
        "prompt": (
            f"회사 코드 {baseline['company']['company_code']} 기준으로 "
            f"{baseline['recognition_date']} 공급사 {transaction['counterparty']}의 "
            f"KRW {transaction['amount']} 외부 용역비를 Project "
            f"{baseline['projects'][0]['project_code']}의 품의서와 전표로 처리해줘. "
            f"품의 제목은 {transaction['document_subject']}이고 Project 원가 배부는 "
            "수행하지 마."
        ),
    }


def _rebind_approved_project_identity(
    baseline: dict[str, Any],
    eos_database_url: str,
    *,
    tenant_id: str,
    project_request_code: str,
    project_code: str,
) -> dict[str, Any]:
    engine = create_engine(
        sqlalchemy_database_url(eos_database_url), poolclass=NullPool
    )
    try:
        with engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        "SELECT project_id::text, project_code, "
                        "project_request_code, name, status, "
                        "project_owner_subject_id, project_manager_subject_id, "
                        "start_date, approval_evidence_hash "
                        "FROM eos_project WHERE tenant_id=:tenant "
                        "AND project_request_code=:request_code "
                        "AND project_code=:project_code"
                    ),
                    {
                        "tenant": tenant_id,
                        "request_code": project_request_code,
                        "project_code": project_code,
                    },
                )
                .mappings()
                .one_or_none()
            )
    finally:
        engine.dispose()
    if row is None or row["status"] != "ACTIVE":
        raise TenantToJournalJourneyError(
            "Approved ACTIVE Project identity is unavailable"
        )
    project = dict(row)
    baseline["projects"] = [project]
    return project


def _approved_project_receipt(value: Mapping[str, Any]) -> dict[str, Any]:
    return {**value, "start_date": value["start_date"].isoformat()}


def _activate_project_business_readiness(
    *,
    runtime_dir: Path,
    materials: Mapping[str, Any],
    ae_database_url: str,
    tenant_id: str,
    approved_project: Mapping[str, Any],
) -> dict[str, Any]:
    project_id = str(approved_project["project_id"])
    subject_id = str(approved_project["project_manager_subject_id"])
    agent = _project_agent_binding(
        ae_database_url,
        tenant_id=tenant_id,
        project_id=project_id,
    )
    template = load_d12_project_template()
    operation_id = str(
        uuid5(NAMESPACE_URL, f"{tenant_id}:{project_id}:d12-work-code-set:v1")
    )
    request = template.approval_request(
        tenant_id=tenant_id,
        project_id=project_id,
        subject_id=subject_id,
        business_operation_id=operation_id,
        idempotency_key=f"project-work-code-set:{project_id}:v1",
        work_set_id=str(
            uuid5(NAMESPACE_URL, f"{tenant_id}:{project_id}:d12-required-five:v1")
        ),
        revision=1,
        approved_proof_hash=str(approved_project["approval_evidence_hash"]),
        pm_subject_id=subject_id,
        pa_agent_id=str(agent["agent_id"]),
        pa_identity_evidence_hash=semantic_sha256_hash_ref(
            {
                "schema_version": "ae_project_agent_identity_evidence.v1",
                "tenant_id": tenant_id,
                "project_id": project_id,
                "agent_id": str(agent["agent_id"]),
                "profile_policy_hash": str(agent["profile_policy_hash"]),
                "lifecycle_event_payload_hash": str(
                    agent["last_event_payload_hash"]
                ),
            }
        ),
        effective_from=approved_project["start_date"],
    )
    token = _issue_eos_service_token(runtime_dir=runtime_dir, materials=materials)
    headers = {"Authorization": f"Bearer {token}"}
    status, response = installed._https_json(
        "eos.nex-staging.test",
        request.path,
        ca_file=runtime_dir / "tls/platform-ca.crt",
        method=request.method,
        headers=headers,
        body=request.payload,
    )
    if status not in {200, 201} or not isinstance(response.get("result"), Mapping):
        error_code = str(response.get("error_code") or "INVALID_RESPONSE")
        raise TenantToJournalJourneyError(
            "Approved Project D12 WorkCodeSet activation failed "
            f"(status={status}, error_code={error_code})"
        )
    work_set = template.admit_work_set(
        response["result"].get("work_set"),
        tenant_id=tenant_id,
        project_id=project_id,
    )
    replay_status, replay = installed._https_json(
        "eos.nex-staging.test",
        request.path,
        ca_file=runtime_dir / "tls/platform-ca.crt",
        method=request.method,
        headers=headers,
        body=request.payload,
    )
    replay_result = replay.get("result")
    if replay_status != 200 or not isinstance(replay_result, Mapping):
        error_code = str(replay.get("error_code") or "INVALID_RESPONSE")
        raise TenantToJournalJourneyError(
            "D12 WorkCodeSet replay did not converge "
            f"(status={replay_status}, error_code={error_code})"
        )
    replay_set = template.admit_work_set(
        replay_result.get("work_set"),
        tenant_id=tenant_id,
        project_id=project_id,
    )
    if replay_set["work_set_hash"] != work_set["work_set_hash"]:
        raise TenantToJournalJourneyError("D12 WorkCodeSet replay changed semantics")
    effective_on = approved_project["start_date"].isoformat()
    readiness_status, readiness_payload = installed._https_json(
        "eos.nex-staging.test",
        f"/internal/v2/projects/{project_id}/business-readiness"
        f"?effective_on={effective_on}",
        ca_file=runtime_dir / "tls/platform-ca.crt",
        headers={
            **headers,
            "X-NeX-Tenant-Id": tenant_id,
            "X-NeX-Subject-Id": subject_id,
        },
    )
    if readiness_status != 200:
        error_code = str(readiness_payload.get("error_code") or "INVALID_RESPONSE")
        raise TenantToJournalJourneyError(
            "Approved Project business readiness lookup failed "
            f"(status={readiness_status}, error_code={error_code})"
        )
    readiness = template.require_business_ready(
        readiness_payload,
        tenant_id=tenant_id,
        project_id=project_id,
    )
    return {
        "status": "PASS",
        "operation_id": request.operation_id,
        "project_id": project_id,
        "work_set_hash": readiness.work_set_hash,
        "readiness_source_hash": readiness.source_hash,
        "replay_status": replay_status,
        "secret_included": False,
    }


def _project_agent_binding(
    ae_database_url: str, *, tenant_id: str, project_id: str
) -> dict[str, Any]:
    engine = create_engine(
        sqlalchemy_database_url(ae_database_url), poolclass=NullPool
    )
    try:
        with engine.connect() as connection:
            rows = list(
                connection.execute(
                    text(
                        "SELECT agent_id::text, profile_policy_hash, "
                        "last_event_payload_hash FROM ae_project_agent_sync "
                        "WHERE tenant_id=:tenant AND project_id=:project "
                        "AND project_state='ACTIVE' AND agent_status='ACTIVE'"
                    ),
                    {"tenant": tenant_id, "project": project_id},
                ).mappings()
            )
    finally:
        engine.dispose()
    if len(rows) != 1:
        raise TenantToJournalJourneyError(
            "Approved Project has no unique active Project Agent binding"
        )
    return dict(rows[0])


def _issue_eos_service_token(
    *, runtime_dir: Path, materials: Mapping[str, Any]
) -> str:
    material = materials["nex-ae-api"]
    status, payload = installed._https_json(
        "oa.nex-staging.test",
        "/api/v1/auth/service-token",
        ca_file=runtime_dir / "tls/platform-ca.crt",
        method="POST",
        body={
            "grant_type": "client_credentials",
            "credential_id": material.credential_id,
            "client_secret": material.client_secret,
            "audience": "nex-eos",
            "scope": "service:call",
        },
    )
    token = payload.get("access_token")
    if status != 200 or not isinstance(token, str) or not token:
        raise TenantToJournalJourneyError("EOS signed service token exchange failed")
    return token


def _seed_business_master(
    eos_database_url: str, baseline: Mapping[str, Any]
) -> dict[str, Any]:
    engine = create_engine(
        sqlalchemy_database_url(eos_database_url), poolclass=NullPool
    )
    try:
        seeded = dict(
            support._seed_eos(
                engine,
                baseline,
                include_project_outcomes=False,
                business_approval_position_types=("TEAM_LEAD", "CEO"),
            )
        )
        company = baseline["company"]
        organization_authority = _bind_single_company_organization_authority(
            SqlAlchemyEosOrganizationRepository(
                sessionmaker(engine, expire_on_commit=False)
            ),
            tenant_id=str(baseline["tenant"]["tenant_id"]),
            company=company,
            effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        )
        policies = SqlAlchemyEosApprovalPolicyRepository(
            sessionmaker(engine, expire_on_commit=False)
        )
        policies.create_policy(
            ApprovalPolicyInput(
                tenant_id=str(baseline["tenant"]["tenant_id"]),
                approval_policy_id=str(
                    uuid5(
                        NAMESPACE_URL,
                        f"{baseline['tenant']['tenant_id']}:project-application-policy",
                    )
                ),
                policy_key="mybee.project-application.committee",
                name="MyBee Project Application Committee",
                approval_domain="BUSINESS_FORMAL",
                effective_from=datetime(2026, 1, 1, tzinfo=UTC),
                transaction_type="PROJECT_APPLICATION",
                stages=(
                    ApprovalPolicyStageInput("TEAM_LEAD"),
                    ApprovalPolicyStageInput("CEO"),
                ),
            )
        )
        policies.create_policy(
            ApprovalPolicyInput(
                tenant_id=str(baseline["tenant"]["tenant_id"]),
                approval_policy_id=str(
                    uuid5(
                        NAMESPACE_URL,
                        f"{baseline['tenant']['tenant_id']}:accounting-posting-policy",
                    )
                ),
                policy_key="mybee.accounting-posting.default",
                name="MyBee Accounting Posting Approval",
                approval_domain="BUSINESS_FORMAL",
                effective_from=datetime(2026, 1, 1, tzinfo=UTC),
                transaction_type="ACCOUNTING_POSTING",
                stages=(
                    ApprovalPolicyStageInput(
                        support.M1_ACCOUNTING_APPROVAL_POSITION_TYPE,
                        routing_mode="AUTHORITY_ROLE",
                        authority_role="finance_approver",
                    ),
                ),
            )
        )
        profile = EosBusinessNumberService(
            sessionmaker(engine, expire_on_commit=False)
        ).register_profile(
            BusinessNumberProfileInput(
                tenant_id=str(baseline["tenant"]["tenant_id"]),
                company_id=str(company["company_id"]),
                tenant_code=str(baseline["tenant"]["tenant_id"]),
                entity_code=str(company["company_code"]),
                business_timezone=str(company.get("business_timezone") or "Asia/Seoul"),
            )
        )
        return {
            **seeded,
            "business_number_profile": profile,
            "organization_company_authority": organization_authority,
        }
    finally:
        engine.dispose()


def _bind_single_company_organization_authority(
    repository: Any,
    *,
    tenant_id: str,
    company: Mapping[str, Any],
    effective_from: datetime,
) -> dict[str, Any]:
    company_code = str(company["company_code"])
    snapshot = repository.organization_snapshot(tenant_id=tenant_id)
    active_units = [
        dict(value)
        for value in snapshot["org_units"]
        if value.get("status") == "ACTIVE"
    ]
    company_units = [
        value for value in active_units if value.get("org_unit_type") == "COMPANY"
    ]
    matching_company_units = [
        value
        for value in company_units
        if value.get("org_unit_code") == company_code
    ]
    if len(company_units) > 1 or (
        company_units and not matching_company_units
    ):
        raise TenantToJournalJourneyError(
            "Installed organization company authority is ambiguous"
        )
    created = not matching_company_units
    if created:
        company_unit = repository.create_org_unit(
            OrgUnitInput(
                tenant_id=tenant_id,
                org_unit_id=str(
                    uuid5(
                        NAMESPACE_URL,
                        f"{tenant_id}:company-org-unit:{company_code}",
                    )
                ),
                org_unit_code=company_code,
                name=str(company["name"]),
                org_unit_type="COMPANY",
                effective_from=effective_from,
            )
        )
    else:
        company_unit = matching_company_units[0]

    company_unit_id = str(company_unit["org_unit_id"])
    linked: list[str] = []
    for unit in active_units:
        if unit.get("org_unit_type") == "COMPANY":
            continue
        if unit.get("parent_org_unit_id") is not None:
            continue
        updated = repository.revise_org_unit(
            tenant_id=tenant_id,
            org_unit_id=str(unit["org_unit_id"]),
            expected_version=int(unit["version"]),
            parent_org_unit_id=company_unit_id,
        )
        linked.append(str(updated["org_unit_id"]))
    return {
        "company_org_unit_id": company_unit_id,
        "company_org_unit_code": company_code,
        "created": created,
        "linked_root_unit_count": len(linked),
        "linked_root_unit_ids": sorted(linked),
    }


def _bind_approver_position_authority(
    oa_database_url: str,
    *,
    tenant_id: str,
    users: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    engine = create_engine(sqlalchemy_database_url(oa_database_url), poolclass=NullPool)
    registry = SqlAlchemyOaTenantMembershipRegistry(
        sessionmaker(engine, expire_on_commit=False)
    )
    bindings = _approval_position_bindings(tenant_id=tenant_id, users=users)
    updated: list[dict[str, Any]] = []
    try:
        for binding in bindings:
            snapshot = registry.get_membership(
                tenant_id=binding["tenant_id"],
                subject_id=binding["subject_id"],
            )
            if snapshot is None:
                raise TenantToJournalJourneyError(
                    "M10 approver OA membership is unavailable"
                )
            membership = snapshot["membership"]
            revised = registry.replace_authority(
                tenant_id=binding["tenant_id"],
                subject_id=binding["subject_id"],
                payload={
                    "expected_revision": int(membership["revision"]),
                    "roles": sorted(
                        {
                            *(str(item) for item in membership["roles"]),
                            binding["position_type"],
                        }
                    ),
                    "scopes": list(membership["scopes"]),
                },
            )
            updated.append(
                {
                    "subject_id": binding["subject_id"],
                    "position_type": binding["position_type"],
                    "revision": int(revised["membership"]["revision"]),
                }
            )
        return {"binding_count": len(updated), "bindings": updated}
    finally:
        engine.dispose()


def _approval_position_bindings(
    *,
    tenant_id: str,
    users: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, str], ...]:
    business = [
        value
        for value in users
        if value.get("authority_profile") == "BUSINESS_APPROVER"
    ]
    if len(business) != 2:
        raise TenantToJournalJourneyError("M10 requires exactly two business approvers")
    accounting = [
        value
        for value in users
        if value.get("authority_profile") == "ACCOUNTING_APPROVER"
    ]
    if len(accounting) != 1:
        raise TenantToJournalJourneyError(
            "M10 requires exactly one accounting approver"
        )
    business_bindings = tuple(
        {
            "tenant_id": str(tenant_id),
            "subject_id": str(value["subject_id"]),
            "position_type": position_type,
        }
        for value, position_type in zip(business, ("TEAM_LEAD", "CEO"), strict=True)
    )
    accounting_binding = {
        "tenant_id": str(tenant_id),
        "subject_id": str(accounting[0]["subject_id"]),
        "position_type": "GROUP_LEAD",
    }
    return (*business_bindings, accounting_binding)


def _wait_for_installed_authority(
    urls: Mapping[str, str],
    *,
    tenant_id: str,
    primary_project_code: str,
    expected_project_count: int,
    expected_primary_grant_count: int,
    expected_entitlement_event_count: int,
    timeout_seconds: float = 120.0,
) -> dict[str, int]:
    engines = {
        service: create_engine(
            sqlalchemy_database_url(urls[service]), poolclass=NullPool
        )
        for service in ("nex-oa", "nex-ae-api", "nex-eos")
    }
    latest: dict[str, int] = {}
    try:
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            with engines["nex-eos"].connect() as connection:
                latest["pending_outbox"] = int(
                    connection.execute(
                        text(
                            "SELECT count(*) FROM eos_outbox WHERE tenant_id=:tenant "
                            "AND delivery_state <> 'PUBLISHED'"
                        ),
                        {"tenant": tenant_id},
                    ).scalar_one()
                )
            with engines["nex-ae-api"].connect() as connection:
                latest["project_agents"] = int(
                    connection.execute(
                        text(
                            "SELECT count(*) FROM ae_project_agent_sync "
                            "WHERE tenant_id=:tenant AND project_state='ACTIVE'"
                        ),
                        {"tenant": tenant_id},
                    ).scalar_one()
                )
            with engines["nex-oa"].connect() as connection:
                latest["project_grants"] = int(
                    connection.execute(
                        text(
                            "SELECT count(*) FROM oa_project_grant "
                            "WHERE tenant_id=:tenant AND project_code=:project "
                            "AND grant_status='ACTIVE'"
                        ),
                        {"tenant": tenant_id, "project": primary_project_code},
                    ).scalar_one()
                )
                latest["entitlement_events"] = int(
                    connection.execute(
                        text(
                            "SELECT count(*) FROM oa_project_entitlement_inbox "
                            "WHERE tenant_id=:tenant"
                        ),
                        {"tenant": tenant_id},
                    ).scalar_one()
                )
            if (
                latest["pending_outbox"] == 0
                and latest["project_agents"] == expected_project_count
                and latest["project_grants"] == expected_primary_grant_count
                and latest["entitlement_events"] >= expected_entitlement_event_count
            ):
                return latest
            time.sleep(0.5)
        raise TenantToJournalJourneyError(
            f"M10 authority synchronization timed out: {latest}"
        )
    finally:
        for engine in engines.values():
            engine.dispose()


def _database_evidence(
    urls: Mapping[str, str],
    *,
    tenant_id: str,
    interaction_id: str,
    expected_project_code: str,
) -> dict[str, Any]:
    eos = create_engine(sqlalchemy_database_url(urls["nex-eos"]), poolclass=NullPool)
    ae = create_engine(sqlalchemy_database_url(urls["nex-ae-api"]), poolclass=NullPool)
    try:
        with eos.connect() as connection:
            proposal = (
                connection.execute(
                    text(
                        "SELECT proposal_id::text, state, approved_envelope_id::text "
                        "FROM eos_business_proposal WHERE tenant_id=:tenant"
                    ),
                    {"tenant": tenant_id},
                )
                .mappings()
                .all()
            )
            voucher = (
                connection.execute(
                    text(
                        "SELECT candidate_id::text, state, document_envelope_id::text, "
                        "project_code, current_revision_no, spend_execution_id::text, "
                        "spend_execution_hash FROM eos_voucher_candidate "
                        "WHERE tenant_id=:tenant"
                    ),
                    {"tenant": tenant_id},
                )
                .mappings()
                .all()
            )
            spend_execution = (
                connection.execute(
                    text(
                        "SELECT execution_id::text, state, envelope_id::text, "
                        "semantic_hash FROM eos_spend_execution WHERE tenant_id=:tenant"
                    ),
                    {"tenant": tenant_id},
                )
                .mappings()
                .all()
            )
            spend_evidence = (
                connection.execute(
                    text(
                        "SELECT evidence_id::text, execution_id::text, object_ref, "
                        "content_sha256 FROM eos_spend_evidence WHERE tenant_id=:tenant"
                    ),
                    {"tenant": tenant_id},
                )
                .mappings()
                .all()
            )
            journal = (
                connection.execute(
                    text(
                        "SELECT journal_id::text, journal_no, candidate_id::text, "
                        "source_document_id::text, state FROM eos_journal_header "
                        "WHERE tenant_id=:tenant"
                    ),
                    {"tenant": tenant_id},
                )
                .mappings()
                .all()
            )
            decision_principals = {
                str(row[0])
                for row in connection.execute(
                    text(
                        "SELECT decided_by_id AS subject_id "
                        "FROM eos_approval_decision "
                        "WHERE tenant_id=:tenant AND decision='APPROVE' "
                        "UNION ALL "
                        "SELECT decided_by AS subject_id "
                        "FROM eos_scoped_approval_decision "
                        "WHERE tenant_id=:tenant AND decision='APPROVE'"
                    ),
                    {"tenant": tenant_id},
                ).all()
            }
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
            workspace_delivery_count = int(
                connection.execute(
                    text(
                        "SELECT count(DISTINCT d.delivery_id) FROM ae_result_delivery d "
                        "JOIN ae_agent_result r ON r.tenant_id=d.tenant_id "
                        "AND r.result_id=d.result_id "
                        "JOIN ae_agent_context c ON c.tenant_id=r.tenant_id "
                        "AND c.agent_execution_id=r.agent_execution_id "
                        "WHERE d.tenant_id=:tenant AND c.interaction_id=:interaction "
                        "AND d.target_type='WORKSPACE_RESULT' "
                        "AND d.state='ACKNOWLEDGED'"
                    ),
                    {"tenant": tenant_id, "interaction": interaction_id},
                ).scalar_one()
            )
        proposal_row = dict(proposal[0]) if len(proposal) == 1 else {}
        voucher_row = dict(voucher[0]) if len(voucher) == 1 else {}
        spend_row = dict(spend_execution[0]) if len(spend_execution) == 1 else {}
        journal_row = dict(journal[0]) if len(journal) == 1 else {}
        lineage = {
            "proposal_id": proposal_row.get("proposal_id"),
            "approved_envelope_id": proposal_row.get("approved_envelope_id"),
            "spend_execution_id": spend_row.get("execution_id"),
            "candidate_id": voucher_row.get("candidate_id"),
            "journal_id": journal_row.get("journal_id"),
            "journal_no": journal_row.get("journal_no"),
        }
        checks = {
            "one_approved_proposal": len(proposal) == 1
            and proposal_row.get("state") == "APPROVED",
            "one_voucher_candidate": len(voucher) == 1,
            "one_evidence_ready_spend_execution": len(spend_execution) == 1
            and spend_row.get("state")
            in {"EVIDENCE_READY", "VOUCHER_LINKED", "POSTED"},
            "one_immutable_spend_evidence": len(spend_evidence) == 1
            and bool(spend_evidence[0].get("object_ref"))
            and bool(spend_evidence[0].get("content_sha256")),
            "one_immutable_posted_journal": len(journal) == 1
            and journal_row.get("state") == "POSTED",
            "project_attribution_preserved": voucher_row.get("project_code")
            == expected_project_code,
            "proposal_voucher_envelope_linked": proposal_row.get("approved_envelope_id")
            == voucher_row.get("document_envelope_id"),
            "proposal_spend_envelope_linked": proposal_row.get("approved_envelope_id")
            == spend_row.get("envelope_id"),
            "spend_voucher_authority_linked": spend_row.get("execution_id")
            == voucher_row.get("spend_execution_id")
            and spend_row.get("semantic_hash")
            == voucher_row.get("spend_execution_hash"),
            "voucher_journal_candidate_linked": voucher_row.get("candidate_id")
            == journal_row.get("candidate_id"),
            "proposal_journal_document_linked": proposal_row.get("approved_envelope_id")
            == journal_row.get("source_document_id"),
            "three_distinct_approval_principals_observed": len(decision_principals)
            >= 3,
            "ia_result_published": result_count >= 1,
            "workspace_delivery_acknowledged": workspace_delivery_count >= 1,
        }
        return {
            "schema_version": "mybee_w80_ca00m10_database_evidence.v1",
            "counts": {
                "proposal": len(proposal),
                "spend_execution": len(spend_execution),
                "spend_evidence": len(spend_evidence),
                "voucher": len(voucher),
                "journal": len(journal),
                "succeeded_result": result_count,
                "workspace_delivery": workspace_delivery_count,
            },
            "lineage": lineage,
            "decision_principal_count": len(decision_principals),
            "checks": checks,
        }
    finally:
        eos.dispose()
        ae.dispose()


def _run_browser(env: Mapping[str, str], *, phase: str) -> dict[str, Any]:
    timeout = PROCESS_TIMEOUT_SECONDS if phase == "journal" else 300
    completed = subprocess.run(
        ("node", str(PLAYWRIGHT_RUNNER)),
        cwd=ROOT / "apps/nex-ae-web",
        env={**env, "NEX_MYBEE_W80_CA00M10_PHASE": phase},
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise TenantToJournalJourneyError(
            f"M10 {phase} Playwright output is invalid"
        ) from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        installed._write_report(DEFAULT_BROWSER_REPORT, result)
        raise TenantToJournalJourneyError(
            f"M10 {phase} Playwright failed: "
            f"{result.get('failure_code', 'unknown')}"
        )
    return dict(result)


def _require_pass(result: Mapping[str, Any], phase: str) -> None:
    if result.get("status") != "PASS":
        raise TenantToJournalJourneyError(f"M10 {phase} receipt is invalid")


def summary_line(result: Mapping[str, Any]) -> str:
    return (
        "mybee_w80_ca00m10_tenant_to_journal="
        f"{str(result.get('status', 'FAIL')).lower()} "
        f"postgres={str(bool(result.get('actual_test_postgres', result.get('actual_postgres')))).lower()} "
        f"provider={str(bool(result.get('provider_contacted'))).lower()} "
        f"playwright={str(bool(result.get('actual_playwright'))).lower()} "
        f"screens={int(result.get('screenshot_count', 0))} "
        f"zero_residue={str(bool(result.get('zero_residue'))).lower()}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00M.10 installed Tenant-to-Journal journey"
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    result = run_tenant_to_journal_journey(execute=args.execute)
    installed._write_report(args.report, result)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True)
    )
    return 0 if result.get("status") in {"PASS", "SOURCE_ADMITTED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
