#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "services/nex-eos", "scripts/deployment"):
    sys.path.insert(0, str(ROOT / relative))

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w80_ca00m9_installed_administration as administration
import run_mybee_w80_ca00q1_product_provisioning as q1
from mybee_product_live_journey import (
    CHECKPOINT_ROOT_ENV,
    PROFILE_FILE_ENV,
    PROFILE_SCHEMA_VERSION,
    ProductLiveJourneyCheckpointStore,
    admit_live_profile,
)
from mybee_project_business_readiness_activation import (
    activate_project_business_readiness,
)
from nex_eos.tenant_business_foundation_profile import (
    load_tenant_business_foundation_profile,
)
from nex_runtime.current_platform_installation import CURRENT_JOURNEY_WORKERS
from nex_runtime.database import sqlalchemy_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00Q2_LIVE"
RUN_ID_ENV = "NEX_MYBEE_LIVE_RUN_ID"
SCHEMA_VERSION = "mybee_w80_ca00q2_project_reentry.v1"
PLAYWRIGHT_RUNNER = (
    ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q2ProjectReentry.mjs"
)
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00q2-project-reentry.json"
DEFAULT_BROWSER_REPORT = (
    ROOT / "reports/deployment/mybee-w80-ca00q2-browser-evidence.json"
)
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00q2-project-reentry"


class ProjectReentryJourneyError(RuntimeError):
    pass


def run_project_reentry(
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
    except Exception as exc:  # noqa: BLE001 - protected runner records failure
        return {
            **source,
            "status": "FAIL",
            "executed": True,
            "issues": [str(exc)],
            "secret_included": False,
            "contact_values_included": False,
        }


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        root / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q2ProjectReentry.mjs",
        root / "scripts/deployment/run_mybee_w80_ca00q1_product_provisioning.py",
        root / "scripts/deployment/mybee_project_business_readiness_activation.py",
        root / "services/nex-eos/nex_eos/approval_policy_administration_api.py",
        root / "contracts/schemas/common/mybee_product_live_profile.v1.schema.json",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise ProjectReentryJourneyError(
            "CA00Q.2 source artifacts are missing: " + ",".join(missing)
        )
    package = json.loads(
        (root / "apps/nex-ae-web/package.json").read_text(encoding="utf-8")
    )
    if "smoke:mybee-w80-ca00q2-project-reentry" not in package.get("scripts", {}):
        raise ProjectReentryJourneyError(
            "CA00Q.2 Playwright command is not registered"
        )
    source = required[0].read_text(encoding="utf-8")
    markers = (
        '"policy"',
        '"project"',
        '"post-restart"',
        "approval-policies",
        'name: "보완"',
        "application_revision",
        "approval_case_id",
        "project:work-code:approve",
        "project_manager_capability_isolated",
    )
    absent = [marker for marker in markers if marker not in source]
    if absent:
        raise ProjectReentryJourneyError(
            "CA00Q.2 Playwright contract markers are missing: " + ",".join(absent)
        )
    product_residue = q1._product_scenario_residue(root)
    if product_residue:
        raise ProjectReentryJourneyError(
            "CA00Q.2 scenario identity leaked into product runtime"
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.2",
        "source_admitted": True,
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": False,
        "direct_business_database_writes_admissible": False,
        "profile_driven": True,
        "revision_scoped_approval_required": True,
        "project_business_readiness_required": True,
        "restart_replay_required": True,
        "product_scenario_residue": product_residue,
        "secret_included": False,
        "contact_values_included": False,
    }


def _execute(
    env: Mapping[str, str],
    *,
    root: Path,
    extension_live_hook: Callable[..., Mapping[str, Any]] | None = None,
    extension_post_restart_hook: Callable[..., Mapping[str, Any]] | None = None,
    schema_prefix: str = "w80_ca00q2",
    screenshot_dir: Path | None = None,
    report_path: Path = DEFAULT_REPORT,
    browser_report_path: Path = DEFAULT_BROWSER_REPORT,
    additional_services: Sequence[str] = ("nex-ae-web",),
    profile_schema_path: Path | None = None,
    required_profile_schema_version: str = PROFILE_SCHEMA_VERSION,
) -> dict[str, Any]:
    schema_path = profile_schema_path or (
        root / "contracts/schemas/common/mybee_product_live_profile.v1.schema.json"
    )
    admitted = admit_live_profile(
        env,
        schema_path=schema_path,
        expected_tenant_id="VO00",
        required_schema_version=required_profile_schema_version,
    )
    checkpoint_root = str(env.get(CHECKPOINT_ROOT_ENV) or "").strip()
    run_id = str(env.get(RUN_ID_ENV) or "").strip()
    if not checkpoint_root or not run_id:
        raise ProjectReentryJourneyError(
            "protected checkpoint root and live run identity are required"
        )
    store = ProductLiveJourneyCheckpointStore(
        Path(checkpoint_root),
        run_id=run_id,
        scenario_manifest_hash=admitted.profile_hash,
    )
    tenant_id = str(admitted.profile["tenant"]["tenant_id"])
    tenant_admin = q1._actor(admitted.profile, "tenant_admin")
    foundation_profile = load_tenant_business_foundation_profile(root)
    session_id = (
        "mybee-w80-ca00q2-"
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
    }
    runtime_env, isolation = administration._prepare_test_database_isolation(
        runtime_env,
        schema_prefix=schema_prefix,
        evidence_schema_version="mybee_w80_ca00q2_test_database_set.v1",
    )
    screenshot_dir = screenshot_dir or Path(
        env.get("NEX_MYBEE_W80_CA00Q2_SCREENSHOT_DIR") or SCREENSHOT_DIR
    )
    screenshot_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    for existing in screenshot_dir.glob("*"):
        if existing.is_file():
            existing.unlink()
    common_browser_env = {
        **runtime_env,
        "NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE": env.get(
            "NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE", "/usr/bin/google-chrome"
        ),
    }
    profile_file = str(env.get(PROFILE_FILE_ENV) or "").strip()
    if profile_file:
        common_browser_env[PROFILE_FILE_ENV] = str(Path(profile_file).resolve())
    q1_browser_env = {
        **common_browser_env,
        "NEX_MYBEE_W80_CA00Q1_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00Q1_SCREENSHOT_DIR": str(screenshot_dir),
        "NEX_MYBEE_W80_CA00Q1_TENANT_ID": tenant_id,
        "NEX_MYBEE_W80_CA00Q1_EFFECTIVE_DATE": datetime.now(UTC).date().isoformat(),
        "NEX_MYBEE_W80_CA00Q1_PLATFORM_EMPLOYEE_ID": "CA00Q2-PLATFORM",
        "NEX_MYBEE_W80_CA00Q1_FOUNDATION_PROFILE_ID": foundation_profile.profile_id,
        "NEX_MYBEE_W80_CA00Q1_FOUNDATION_PROFILE_DIGEST": (
            foundation_profile.profile_digest
        ),
    }
    q2_browser_env = {
        **common_browser_env,
        "NEX_MYBEE_W80_CA00Q2_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00Q2_SCREENSHOT_DIR": str(screenshot_dir),
        "NEX_MYBEE_W80_CA00Q2_TENANT_ID": tenant_id,
    }
    provisioning_semantics = {
        "operation": "tenant-product-provisioning",
        "profile_hash": admitted.profile_hash,
        "foundation_profile_digest": foundation_profile.profile_digest,
    }
    state: dict[str, Any] = {}

    def live_hook(**values: Any) -> Mapping[str, Any]:
        urls = dict(values["urls"])
        installed_runtime_env = values["runtime_env"]
        runtime_dir = Path(values["runtime_dir"])
        materials = values["materials"]
        provisioning_started = store.begin_stage(
            "TEST_MYBEE_001",
            stage_semantics=provisioning_semantics,
            tenant_id=tenant_id,
            actor_aliases=tuple(
                str(actor["alias"]) for actor in admitted.profile["actors"]
            ),
        )
        token = q1._issue_service_token(
            runtime_dir=runtime_dir, materials=materials, audience="nex-oa"
        )
        platform_bootstrap = q1._bootstrap_platform_administrator(
            runtime_dir=runtime_dir,
            token=token,
            tenant_id="platform-home",
            subject_id="CA00Q2-PLATFORM",
            employee_id="CA00Q2-PLATFORM",
            display_name="Installed Platform Administrator",
            password=admitted.initial_password,
            command_id=f"ca00u3:{admitted.profile['profile_id']}:platform-admin",
        )
        platform = q1._run_browser(q1_browser_env, phase="platform")
        q1._require_pass(platform, "platform")
        admin_activation = q1._activate_credential(
            runtime_dir=runtime_dir,
            token=token,
            tenant_id=tenant_id,
            actor_subject_id=str(tenant_admin["employee_id"]),
            subject_id=str(tenant_admin["employee_id"]),
            employee_id=str(tenant_admin["employee_id"]),
            profile_id=str(admitted.profile["profile_id"]),
            actor_alias="tenant_admin",
            password=admitted.initial_password,
        )
        installed_runtime_env["NEX_AE_WEB_TENANT_ID"] = tenant_id
        q1_browser_env["NEX_AE_WEB_TENANT_ID"] = tenant_id
        q2_browser_env["NEX_AE_WEB_TENANT_ID"] = tenant_id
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
        provision = q1._run_browser(q1_browser_env, phase="provision")
        q1._require_pass(provision, "provision")
        activations = [admin_activation]
        for actor in admitted.profile["actors"]:
            if actor["alias"] == "tenant_admin":
                continue
            activations.append(
                q1._activate_credential(
                    runtime_dir=runtime_dir,
                    token=token,
                    tenant_id=tenant_id,
                    actor_subject_id=str(tenant_admin["employee_id"]),
                    subject_id=str(actor["employee_id"]),
                    employee_id=str(actor["employee_id"]),
                    profile_id=str(admitted.profile["profile_id"]),
                    actor_alias=str(actor["alias"]),
                    password=admitted.initial_password,
                )
            )
        verify = q1._run_browser(q1_browser_env, phase="verify")
        q1._require_pass(verify, "verify")
        foundation_database = q1._database_evidence(
            urls,
            tenant_id=tenant_id,
            expected_actor_count=len(admitted.profile["actors"]),
            expected_org_count=len(admitted.profile["organizations"]),
        )
        if not all(foundation_database["checks"].values()):
            raise ProjectReentryJourneyError("CA00Q.1 prerequisite invariants failed")
        provisioning_completed = store.complete_stage(
            "TEST_MYBEE_001",
            stage_semantic_hash=str(provisioning_started["stage_semantic_hash"]),
            terminal_status="PASSED",
            authoritative_resource_refs={
                "tenant": f"oa.tenant:{tenant_id}",
                "foundation": f"eos.foundation:{provision['foundation_id']}",
            },
            resource_versions={
                "tenant": 1,
                "organization_count": int(provision["organization_count"]),
                "employee_profile_count": int(provision["employee_profile_count"]),
            },
            authority_receipt_refs={
                "platform_admin_bootstrap": str(
                    platform_bootstrap["bootstrap_receipt_hash"]
                ),
                "tenant_admin_bootstrap": str(
                    admin_activation["bootstrap_ref_hash"]
                )
            },
            result_hashes={
                "profile": admitted.profile_hash,
                "foundation_profile": foundation_profile.profile_digest,
                "database": str(foundation_database["evidence_hash"]),
            },
            evidence_manifest_ref=str(browser_report_path.relative_to(root)),
        )

        policy = _run_browser(q2_browser_env, phase="policy")
        _require_pass(policy, "policy")
        project_semantics = {
            "operation": "project-rejection-revision-approval",
            "profile_hash": admitted.profile_hash,
            "policy_hash": str(policy["policy_hash"]),
            "project_manager_capability_hash": str(
                policy["project_manager_capability_hash"]
            ),
            "project_input_hash": semantic_sha256_hash_ref(
                admitted.profile["scenarios"]["project"]
            ),
        }
        project_started = store.begin_stage(
            "TEST_MYBEE_002",
            stage_semantics=project_semantics,
            tenant_id=tenant_id,
            actor_aliases=tuple(
                str(actor["alias"])
                for actor in admitted.profile["actors"]
                if (
                    actor["alias"]
                    == admitted.profile["scenarios"]["project"]["owner_alias"]
                    or "PROJECT_COMMITTEE_APPROVER" in actor["authority_profiles"]
                )
            ),
        )
        project = _run_browser(q2_browser_env, phase="project")
        _require_pass(project, "project")
        approved_project = _approved_project_authority(
            urls["nex-eos"],
            tenant_id=tenant_id,
            project_request_code=str(project["project_request_code"]),
        )
        project_business_readiness = activate_project_business_readiness(
            runtime_dir=runtime_dir,
            materials=materials,
            ae_database_url=urls["nex-ae-api"],
            tenant_id=tenant_id,
            approved_project=approved_project,
        )
        database = _project_database_evidence(
            urls,
            tenant_id=tenant_id,
            project_request_code=str(project["project_request_code"]),
            expected_stage_count=int(project["committee_stage_count"]),
            first_revision=int(project["first_revision"]),
            second_revision=int(project["second_revision"]),
            expected_reference_subject_ids=tuple(
                str(item)
                for item in project.get("reference_subject_ids", ())
            ),
        )
        if not all(database["checks"].values()):
            failed = [key for key, passed in database["checks"].items() if not passed]
            raise ProjectReentryJourneyError(
                "CA00Q.2 database invariants failed: " + ",".join(failed)
            )
        project_completed = store.complete_stage(
            "TEST_MYBEE_002",
            stage_semantic_hash=str(project_started["stage_semantic_hash"]),
            terminal_status="PASSED",
            authoritative_resource_refs={
                "project_application": (
                    "eos.project-application:" + str(project["project_request_code"])
                ),
                "project": "eos.project:" + str(project["approved_project_code"]),
            },
            resource_versions={
                "application_revision": int(project["second_revision"]),
                "project": 1,
            },
            authority_receipt_refs={
                "rejected_case": str(project["first_case_id"]),
                "approved_case": str(project["second_case_id"]),
                "project_manager_capability": str(
                    policy["project_manager_capability_hash"]
                ),
                "project_work_code_operation": str(
                    project_business_readiness["operation_id"]
                ),
            },
            result_hashes={
                "policy": str(policy["policy_hash"]),
                "database": str(database["evidence_hash"]),
                "project_business_readiness": str(
                    project_business_readiness["readiness_source_hash"]
                ),
            },
            evidence_manifest_ref=str(browser_report_path.relative_to(root)),
        )
        state.update(
            foundation_database=foundation_database,
            database=database,
            project=project,
            project_semantics=project_semantics,
            project_business_readiness=project_business_readiness,
        )
        browser_receipt = {
            "schema_version": "mybee_w80_ca00q2_browser_evidence.v1",
            "platform": platform,
            "provision": q1._redacted_provision_receipt(provision),
            "verify": verify,
            "policy": policy,
            "project": project,
            "project_business_readiness": project_business_readiness,
            "activation_count": len(activations),
            "secret_included": False,
            "contact_values_included": False,
        }
        extension = (
            dict(
                extension_live_hook(
                    urls=urls,
                    runtime_env=installed_runtime_env,
                    runtime_dir=runtime_dir,
                    materials=materials,
                    admitted=admitted,
                    store=store,
                    state=state,
                    screenshot_dir=screenshot_dir,
                    browser_env=common_browser_env,
                )
            )
            if extension_live_hook is not None
            else None
        )
        if extension is not None:
            browser_receipt["extension"] = extension
        installed._write_report(browser_report_path, browser_receipt)
        return {
            "status": "PASS",
            "provisioning_checkpoint": provisioning_completed,
            "project_checkpoint": project_completed,
            "browser": browser_receipt,
            "database": database,
            "extension": extension,
            "actual_postgres": True,
            "actual_playwright": True,
            "remote_provider_contacted": False,
            "secret_included": False,
            "contact_values_included": False,
        }

    def post_restart_hook(**values: Any) -> Mapping[str, Any]:
        recovered = _run_browser(q2_browser_env, phase="post-restart")
        _require_pass(recovered, "post-restart")
        urls = dict(values["urls"])
        database = _project_database_evidence(
            urls,
            tenant_id=tenant_id,
            project_request_code=str(state["project"]["project_request_code"]),
            expected_stage_count=int(state["project"]["committee_stage_count"]),
            first_revision=int(state["project"]["first_revision"]),
            second_revision=int(state["project"]["second_revision"]),
            expected_reference_subject_ids=tuple(
                str(item)
                for item in state["project"].get("reference_subject_ids", ())
            ),
        )
        replay = store.begin_stage(
            "TEST_MYBEE_002",
            stage_semantics=state["project_semantics"],
            tenant_id=tenant_id,
            actor_aliases=tuple(
                str(actor["alias"])
                for actor in admitted.profile["actors"]
                if (
                    actor["alias"]
                    == admitted.profile["scenarios"]["project"]["owner_alias"]
                    or "PROJECT_COMMITTEE_APPROVER" in actor["authority_profiles"]
                )
            ),
        )
        checks = {
            "project_identity_stable": (
                database["project"] == state["database"]["project"]
            ),
            "approval_history_stable": (
                database["approval_cases"] == state["database"]["approval_cases"]
            ),
            "decision_history_stable": (
                database["decision_summary"]
                == state["database"]["decision_summary"]
            ),
            "database_checks_pass": all(database["checks"].values()),
            "browser_revision_recovered": recovered.get("current_revision")
            == state["project"]["second_revision"],
            "checkpoint_exact_replay": replay.get("replay") is True,
        }
        if not all(checks.values()):
            failed = [key for key, passed in checks.items() if not passed]
            raise ProjectReentryJourneyError(
                "CA00Q.2 post-restart invariants failed: " + ",".join(failed)
            )
        extension = (
            dict(
                extension_post_restart_hook(
                    urls=urls,
                    runtime_env=values["runtime_env"],
                    runtime_dir=Path(values["runtime_dir"]),
                    materials=values["materials"],
                    admitted=admitted,
                    store=store,
                    state=state,
                    screenshot_dir=screenshot_dir,
                    browser_env=common_browser_env,
                )
            )
            if extension_post_restart_hook is not None
            else None
        )
        return {
            "status": "PASS",
            "checks": checks,
            "browser": recovered,
            "database": database,
            "extension": extension,
            "secret_included": False,
            "contact_values_included": False,
        }

    execution_error: Exception | None = None
    failure_diagnostic: dict[str, Any] | None = None
    result: dict[str, Any] | None = None
    try:
        result = dict(
            installed.execute_canonical_platform_acceptance(
                runtime_env,
                root=root,
                image_report_path=installed.DEFAULT_IMAGE_REPORT,
                ae_image_report_path=installed.DEFAULT_AE_IMAGE_REPORT,
                additional_services=tuple(additional_services),
                live_hook=live_hook,
                restart_services=(
                    "nex-oa",
                    "nex-ae-api",
                    "nex-wc",
                    "nex-eos",
                    *additional_services,
                    *installed.CURRENT_DOMAIN_PROCESSES,
                ),
                post_restart_hook=post_restart_hook,
                worker_inventory=CURRENT_JOURNEY_WORKERS,
                database_targets=isolation["targets"],
                database_profile="test",
            )
        )
    except Exception as exc:  # noqa: BLE001 - cleanup must always run
        execution_error = exc
        failure_diagnostic = _failure_database_diagnostic(
            {
                item.target.service_id: item.database_url
                for item in isolation["targets"]
            },
            tenant_id=tenant_id,
            actors=admitted.profile["actors"],
        )
    cleanup = administration._drop_isolated_schemas(isolation["handles"])
    if execution_error is not None:
        raise ProjectReentryJourneyError(
            f"{execution_error}; diagnostic="
            f"{json.dumps(failure_diagnostic, sort_keys=True)}; "
            f"zero_residue={cleanup['zero_residue']}"
        ) from execution_error
    if result is None or not cleanup["zero_residue"]:
        raise ProjectReentryJourneyError(
            "CA00Q.2 installed cleanup did not converge"
        )
    result.update(
        status="PASS",
        actual_test_postgres=True,
        actual_playwright=True,
        actual_remote_provider=False,
        database_isolation={**isolation["evidence"], "cleanup": cleanup},
        zero_residue=True,
        screenshot_directory=str(screenshot_dir.relative_to(root)),
        screenshot_count=len(tuple(screenshot_dir.glob("*.png"))),
        secret_included=False,
        contact_values_included=False,
    )
    installed._assert_redacted(result, {admitted.initial_password})
    installed._write_report(report_path, result)
    return result


def _run_browser(env: Mapping[str, str], *, phase: str) -> dict[str, Any]:
    completed = subprocess.run(
        ("node", str(PLAYWRIGHT_RUNNER)),
        cwd=ROOT / "apps/nex-ae-web",
        env={**env, "NEX_MYBEE_W80_CA00Q2_PHASE": phase},
        capture_output=True,
        text=True,
        timeout=1200,
        check=False,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise ProjectReentryJourneyError(
            f"CA00Q.2 {phase} Playwright output is invalid: "
            + completed.stderr[-2000:]
        ) from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        raise ProjectReentryJourneyError(
            f"CA00Q.2 {phase} Playwright failed: " + completed.stderr[-2000:]
        )
    return result


def _failure_database_diagnostic(
    urls: Mapping[str, str],
    *,
    tenant_id: str,
    actors: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Capture bounded authority state before isolated acceptance cleanup."""
    diagnostic: dict[str, Any] = {
        "schema_version": "mybee_w80_ca00q2_failure_diagnostic.v1",
        "approval_cases": [],
        "wc_work_items": [],
        "actor_authority": [],
    }
    alias_by_subject = {
        str(actor["employee_id"]): str(actor["alias"])
        for actor in actors
    }
    try:
        eos = create_engine(
            sqlalchemy_database_url(urls["nex-eos"]), poolclass=NullPool
        )
        with eos.connect() as connection:
            diagnostic["approval_cases"] = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT a.application_revision, a.state, "
                        "a.active_stage_order, a.stage_count, a.target_role_ref "
                        "FROM eos_project_app_approval a "
                        "JOIN eos_project_application p "
                        "ON p.tenant_id=a.tenant_id "
                        "AND p.application_id=a.application_id "
                        "WHERE a.tenant_id=:tenant "
                        "ORDER BY a.application_revision"
                    ),
                    {"tenant": tenant_id},
                ).mappings()
            ]
        eos.dispose()
    except Exception as exc:  # noqa: BLE001 - diagnostic must not mask failure
        diagnostic["eos_diagnostic_error"] = type(exc).__name__
    try:
        wc = create_engine(
            sqlalchemy_database_url(urls["nex-wc"]), poolclass=NullPool
        )
        with wc.connect() as connection:
            diagnostic["wc_work_items"] = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT state, target_role_ref, "
                        "target_approver_ref IS NOT NULL AS has_target_approver, "
                        "target_org_scope_ref IS NOT NULL AS has_org_scope "
                        "FROM wc_approval_work_item "
                        "WHERE tenant_id=:tenant AND approval_domain='BUSINESS_FORMAL' "
                        "ORDER BY created_at"
                    ),
                    {"tenant": tenant_id},
                ).mappings()
            ]
        wc.dispose()
    except Exception as exc:  # noqa: BLE001 - diagnostic must not mask failure
        diagnostic["wc_diagnostic_error"] = type(exc).__name__
    try:
        oa = create_engine(
            sqlalchemy_database_url(urls["nex-oa"]), poolclass=NullPool
        )
        with oa.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT subject_id, status, roles FROM oa_tenant_memberships "
                    "WHERE tenant_id=:tenant AND subject_id = ANY(:subjects) "
                    "ORDER BY subject_id"
                ),
                {"tenant": tenant_id, "subjects": list(alias_by_subject)},
            ).mappings()
            diagnostic["actor_authority"] = [
                {
                    "actor_alias": alias_by_subject.get(str(row["subject_id"]), "unknown"),
                    "status": row["status"],
                    "roles": sorted(str(role) for role in (row["roles"] or [])),
                }
                for row in rows
            ]
        oa.dispose()
    except Exception as exc:  # noqa: BLE001 - diagnostic must not mask failure
        diagnostic["oa_diagnostic_error"] = type(exc).__name__
    return diagnostic


def _require_pass(result: Mapping[str, Any], phase: str) -> None:
    if result.get("status") != "PASS" or result.get("phase") != phase:
        raise ProjectReentryJourneyError(
            f"CA00Q.2 {phase} browser receipt is invalid"
        )


def _project_database_evidence(
    urls: Mapping[str, str],
    *,
    tenant_id: str,
    project_request_code: str,
    expected_stage_count: int,
    first_revision: int,
    second_revision: int,
    expected_reference_subject_ids: tuple[str, ...] = (),
) -> dict[str, Any]:
    eos = create_engine(sqlalchemy_database_url(urls["nex-eos"]), poolclass=NullPool)
    ae = create_engine(sqlalchemy_database_url(urls["nex-ae-api"]), poolclass=NullPool)
    wc = create_engine(sqlalchemy_database_url(urls["nex-wc"]), poolclass=NullPool)
    try:
        with eos.connect() as connection:
            application = connection.execute(
                text(
                    "SELECT application_id::text, project_request_code, "
                    "current_revision, state, approved_project_code "
                    "FROM eos_project_application WHERE tenant_id=:tenant "
                    "AND project_request_code=:code"
                ),
                {"tenant": tenant_id, "code": project_request_code},
            ).mappings().one_or_none()
            if application is None:
                raise ProjectReentryJourneyError(
                    "CA00Q.2 Project application evidence is missing"
                )
            approval_cases = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT approval_case_id::text, application_revision, "
                        "state, stage_count FROM eos_project_app_approval "
                        "WHERE tenant_id=:tenant AND application_id=:application "
                        "ORDER BY application_revision"
                    ),
                    {
                        "tenant": tenant_id,
                        "application": application["application_id"],
                    },
                ).mappings()
            ]
            decision_summary = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT application_revision, decision, count(*)::int AS count "
                        "FROM eos_project_app_decision WHERE tenant_id=:tenant "
                        "AND application_id=:application "
                        "GROUP BY application_revision, decision "
                        "ORDER BY application_revision, decision"
                    ),
                    {
                        "tenant": tenant_id,
                        "application": application["application_id"],
                    },
                ).mappings()
            ]
            revision_count = int(
                connection.scalar(
                    text(
                        "SELECT count(*) FROM eos_project_app_revision "
                        "WHERE tenant_id=:tenant AND application_id=:application"
                    ),
                    {
                        "tenant": tenant_id,
                        "application": application["application_id"],
                    },
                )
                or 0
            )
            approval_line_revisions = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT line_revision_id::text, document_revision, "
                        "semantic_hash FROM eos_approval_line_revision "
                        "WHERE tenant_id=:tenant AND document_kind='PROJECT.APPLICATION' "
                        "AND document_id=:application ORDER BY document_revision"
                    ),
                    {
                        "tenant": tenant_id,
                        "application": application["application_id"],
                    },
                ).mappings()
            ]
            approval_line_entries = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT r.document_revision, e.line_type, "
                        "e.principal_ref, e.mandatory FROM eos_approval_line_entry e "
                        "JOIN eos_approval_line_revision r "
                        "ON r.tenant_id=e.tenant_id "
                        "AND r.line_revision_id=e.line_revision_id "
                        "WHERE r.tenant_id=:tenant "
                        "AND r.document_kind='PROJECT.APPLICATION' "
                        "AND r.document_id=:application "
                        "ORDER BY r.document_revision, e.execution_order, e.line_order"
                    ),
                    {
                        "tenant": tenant_id,
                        "application": application["application_id"],
                    },
                ).mappings()
            ]
            project = connection.execute(
                text(
                    "SELECT p.project_id::text, b.company_id::text, p.project_code, "
                    "p.project_request_code, p.status, p.version, "
                    "p.authorization_sync_state, p.agent_sync_state "
                    "FROM eos_project p JOIN eos_project_company_binding b "
                    "ON b.tenant_id=p.tenant_id AND b.project_id=p.project_id "
                    "AND b.state='APPROVED' WHERE p.tenant_id=:tenant "
                    "AND p.project_request_code=:code"
                ),
                {"tenant": tenant_id, "code": project_request_code},
            ).mappings().one_or_none()
            work_code_set_count = int(
                connection.scalar(
                    text(
                        "SELECT count(*) FROM eos_project_work_code_set "
                        "WHERE tenant_id=:tenant AND project_id=:project "
                        "AND state='APPROVED'"
                    ),
                    {
                        "tenant": tenant_id,
                        "project": None if project is None else project["project_id"],
                    },
                )
                or 0
            )
        with ae.connect() as connection:
            project_agent_count = int(
                connection.scalar(
                    text(
                        "SELECT count(*) FROM ae_project_agent_sync "
                        "WHERE tenant_id=:tenant AND project_id=:project "
                        "AND project_state='ACTIVE' AND agent_status='ACTIVE'"
                    ),
                    {
                        "tenant": tenant_id,
                        "project": None if project is None else project["project_id"],
                    },
                )
                or 0
            )
        with wc.connect() as connection:
            reference_work_items = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT target_approver_ref, state, routing_mode "
                        "FROM wc_approval_work_item WHERE tenant_id=:tenant "
                        "AND target_project_scope_ref=:project_request_code "
                        "AND routing_mode='REFERENCE' ORDER BY created_at"
                    ),
                    {
                        "tenant": tenant_id,
                        "project_request_code": project_request_code,
                    },
                ).mappings()
            ]
    finally:
        eos.dispose()
        ae.dispose()
        wc.dispose()
    application_value = dict(application)
    project_value = None if project is None else dict(project)
    checks = {
        "single_application": application_value["project_request_code"]
        == project_request_code,
        "latest_revision_matches_approved_case": application_value[
            "current_revision"
        ]
        == second_revision,
        "application_approved": application_value["state"] == "APPROVED",
        "two_revision_cases": len(approval_cases) == 2,
        "first_case_rejected": bool(
            approval_cases
            and approval_cases[0]["application_revision"] == first_revision
            and approval_cases[0]["state"] == "REJECTED"
        ),
        "second_case_approved": bool(
            len(approval_cases) == 2
            and approval_cases[1]["application_revision"] == second_revision
            and approval_cases[1]["state"] == "APPROVED"
        ),
        "case_identity_distinct": bool(
            len(approval_cases) == 2
            and approval_cases[0]["approval_case_id"]
            != approval_cases[1]["approval_case_id"]
        ),
        "approval_revisions_are_consecutive": second_revision
        == first_revision + 1,
        "revision_history_immutable": revision_count == second_revision,
        "first_revision_one_rejection": any(
            item["application_revision"] == first_revision
            and item["decision"] == "REJECT"
            and item["count"] == 1
            for item in decision_summary
        ),
        "second_revision_all_approved": any(
            item["application_revision"] == second_revision
            and item["decision"] == "APPROVE"
            and item["count"] == expected_stage_count
            for item in decision_summary
        ),
        "single_active_project": bool(
            project_value
            and project_value["status"] == "ACTIVE"
            and project_value["project_code"]
            == application_value["approved_project_code"]
        ),
        "authorization_in_sync": bool(
            project_value
            and project_value["authorization_sync_state"] == "IN_SYNC"
        ),
        "project_agent_in_sync": bool(
            project_value
            and project_value["agent_sync_state"] == "IN_SYNC"
            and project_agent_count == 1
        ),
        "project_business_readiness_activated": work_code_set_count == 1,
        "approval_line_revision_per_case": len(approval_line_revisions) == 2,
        "approval_line_revisions_match_cases": [
            item["document_revision"] for item in approval_line_revisions
        ]
        == [first_revision, second_revision],
        "reference_line_bound_to_each_revision": all(
            sorted(
                str(item["principal_ref"])
                for item in approval_line_entries
                if item["document_revision"] == revision
                and item["line_type"] == "REFERENCE"
            )
            == sorted(expected_reference_subject_ids)
            for revision in (first_revision, second_revision)
        ),
        "reference_delivery_non_blocking": (
            len(reference_work_items)
            == len(expected_reference_subject_ids) * 2
            and all(
                item["routing_mode"] == "REFERENCE"
                and item["target_approver_ref"] in expected_reference_subject_ids
                and item["state"] in {"PENDING", "COMPLETED"}
                for item in reference_work_items
            )
        ),
    }
    evidence = {
        "schema_version": "mybee_w80_ca00q2_database_evidence.v1",
        "checks": checks,
        "application": application_value,
        "approval_cases": approval_cases,
        "decision_summary": decision_summary,
        "revision_count": revision_count,
        "approval_line_revisions": approval_line_revisions,
        "approval_line_entries": approval_line_entries,
        "reference_work_items": reference_work_items,
        "project": project_value,
        "project_agent_count": project_agent_count,
        "project_work_code_set_count": work_code_set_count,
        "secret_included": False,
        "contact_values_included": False,
    }
    return {
        **evidence,
        "evidence_hash": semantic_sha256_hash_ref(evidence),
    }


def _approved_project_authority(
    eos_database_url: str,
    *,
    tenant_id: str,
    project_request_code: str,
) -> dict[str, Any]:
    engine = create_engine(
        sqlalchemy_database_url(eos_database_url), poolclass=NullPool
    )
    try:
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT project_id::text, project_code, project_request_code, "
                    "status, start_date, project_manager_subject_id, "
                    "approval_evidence_hash FROM eos_project "
                    "WHERE tenant_id=:tenant AND project_request_code=:code"
                ),
                {"tenant": tenant_id, "code": project_request_code},
            ).mappings().one_or_none()
    finally:
        engine.dispose()
    if (
        row is None
        or row["status"] != "ACTIVE"
        or row["start_date"] is None
        or not row["project_manager_subject_id"]
        or not row["approval_evidence_hash"]
    ):
        raise ProjectReentryJourneyError(
            "CA00Q.2 approved Project authority is incomplete"
        )
    return dict(row)


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00q2_project_reentry=" + str(result["status"]).lower(),
            "actual_postgres=" + str(bool(result.get("actual_test_postgres"))).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00Q.2 installed Project rejection/re-entry acceptance."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_project_reentry(execute=args.execute)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True, default=str)
    )
    return 0 if result["status"] in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
