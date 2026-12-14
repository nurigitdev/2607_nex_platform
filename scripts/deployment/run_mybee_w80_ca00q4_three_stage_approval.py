#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "services/nex-eos", "scripts/deployment"):
    sys.path.insert(0, str(ROOT / relative))

import run_mybee_w80_ca00q2_project_reentry as q2
import run_mybee_w80_ca00q3_proposal_reentry as q3
from mybee_product_live_journey import (
    CA00U_PROFILE_SCHEMA_VERSION,
    ProductLiveJourneyCheckpointStore,
)
from nex_runtime.database import sqlalchemy_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00Q4_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00q4_three_stage_approval.v1"
PLAYWRIGHT_RUNNER = (
    ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q4ThreeStageApproval.mjs"
)
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00q4-three-stage-approval.json"
DEFAULT_BROWSER_REPORT = (
    ROOT / "reports/deployment/mybee-w80-ca00q4-browser-evidence.json"
)
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00q4-three-stage-approval"
V2_PROFILE_SCHEMA = (
    ROOT / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json"
)


class ThreeStageApprovalJourneyError(RuntimeError):
    pass


def run_three_stage_approval(
    environ: Mapping[str, str] | None = None,
    *,
    execute: bool = False,
    root: Path = ROOT,
    extension_live_hook: Callable[..., Mapping[str, Any]] | None = None,
    extension_post_restart_hook: Callable[..., Mapping[str, Any]] | None = None,
    schema_prefix: str = "w80_ca00q4",
    screenshot_dir: Path = SCREENSHOT_DIR,
    report_path: Path = DEFAULT_REPORT,
    browser_report_path: Path = DEFAULT_BROWSER_REPORT,
    additional_services: Sequence[str] = ("nex-ae-web",),
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    source = _source_admission(root)
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {**source, "status": "SOURCE_ADMITTED", "executed": False}
    state: dict[str, Any] = {}

    def actor_aliases(profile: Mapping[str, Any]) -> tuple[str, ...]:
        scenario = profile["scenarios"]["proposal_three_stage"]
        return tuple(
            str(actor["alias"])
            for actor in profile["actors"]
            if actor["alias"] == scenario["requester_alias"]
            or "BUSINESS_APPROVER" in actor["authority_profiles"]
        )

    def live_extension(**values: Any) -> Mapping[str, Any]:
        admitted = values["admitted"]
        store: ProductLiveJourneyCheckpointStore = values["store"]
        parent_state = values["state"]
        project = parent_state["project"]
        project_record = parent_state["database"]["project"]
        project_id = str(
            project.get("approved_project_id") or project_record["project_id"]
        )
        company_id = str(project.get("company_id") or project_record["company_id"])
        q3_browser_env = {
            **values["browser_env"],
            "NEX_MYBEE_W80_CA00Q3_WEB_URL": "https://ae.nex-staging.test:8443",
            "NEX_MYBEE_W80_CA00Q3_SCREENSHOT_DIR": str(values["screenshot_dir"]),
            "NEX_MYBEE_W80_CA00Q3_TENANT_ID": str(
                admitted.profile["tenant"]["tenant_id"]
            ),
            "NEX_MYBEE_W80_CA00Q3_PROJECT_ID": project_id,
            "NEX_MYBEE_W80_CA00Q3_PROJECT_CODE": str(
                project["approved_project_code"]
            ),
            "NEX_MYBEE_W80_CA00Q3_COMPANY_ID": company_id,
            "NEX_MYBEE_W80_CA00Q3_TRANSACTION_TYPE": "DOCUMENT_SIGNOFF",
            "NEX_MYBEE_W80_CA00Q3_WORK_CODE": "FL0004001",
        }
        q3_policy = q3._run_browser(q3_browser_env, phase="policy")
        q3._require_pass(q3_policy, "policy")
        q3_semantics = {
            "operation": "proposal-rejection-revision-approval",
            "profile_hash": admitted.profile_hash,
            "project_code": str(project["approved_project_code"]),
            "policy_hash": str(q3_policy["policy_hash"]),
            "input_hash": semantic_sha256_hash_ref(
                admitted.profile["scenarios"]["proposal_two_stage"]
            ),
        }
        q3_started = store.begin_stage(
            "TEST_MYBEE_003",
            stage_semantics=q3_semantics,
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            actor_aliases=actor_aliases(admitted.profile),
        )
        q3_proposal = q3._run_browser(q3_browser_env, phase="proposal")
        q3._require_pass(q3_proposal, "proposal")
        q3_database = q3._proposal_database_evidence(
            values["urls"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            proposal_id=str(q3_proposal["proposal_id"]),
            first_submitted_revision=int(q3_proposal["first_submitted_revision"]),
            corrected_revision=int(q3_proposal["corrected_revision"]),
            expected_stage_count=3,
            expected_approval_count=int(q3_proposal["approval_stage_count"]),
            expected_consent_count=int(q3_proposal["consent_stage_count"]),
            expected_line_revision_ids=(
                str(q3_proposal["first_line_revision_id"]),
                str(q3_proposal["corrected_line_revision_id"]),
            ),
            expected_reference_count=int(
                q3_proposal["first_reference_delivery_count"]
            ),
        )
        if not all(q3_database["checks"].values()):
            failed = [
                key for key, passed in q3_database["checks"].items() if not passed
            ]
            raise ThreeStageApprovalJourneyError(
                "CA00Q.4 predecessor invariants failed: " + ",".join(failed)
            )
        q3_completed = store.complete_stage(
            "TEST_MYBEE_003",
            stage_semantic_hash=str(q3_started["stage_semantic_hash"]),
            terminal_status="PASSED",
            authoritative_resource_refs={
                "project": "eos.project:" + str(project["approved_project_code"]),
                "proposal": "eos.business-proposal:"
                + str(q3_proposal["proposal_id"]),
                "approved_envelope": "eos.approved-document:"
                + str(q3_proposal["approved_envelope_id"]),
            },
            resource_versions={
                "first_submitted_revision": int(
                    q3_proposal["first_submitted_revision"]
                ),
                "corrected_revision": int(q3_proposal["corrected_revision"]),
            },
            authority_receipt_refs={
                "rejected_case": str(q3_proposal["first_case_id"]),
                "approved_case": str(q3_proposal["corrected_case_id"]),
            },
            result_hashes={
                "policy": str(q3_policy["policy_hash"]),
                "database": str(q3_database["evidence_hash"]),
            },
            evidence_manifest_ref=str(browser_report_path.relative_to(root)),
        )
        q3_browser_env["NEX_MYBEE_W80_CA00Q3_PROPOSAL_ID"] = str(
            q3_proposal["proposal_id"]
        )

        browser_env = {
            **values["browser_env"],
            "NEX_MYBEE_W80_CA00Q4_WEB_URL": "https://ae.nex-staging.test:8443",
            "NEX_MYBEE_W80_CA00Q4_SCREENSHOT_DIR": str(values["screenshot_dir"]),
            "NEX_MYBEE_W80_CA00Q4_TENANT_ID": str(
                admitted.profile["tenant"]["tenant_id"]
            ),
            "NEX_MYBEE_W80_CA00Q4_PROJECT_ID": project_id,
            "NEX_MYBEE_W80_CA00Q4_PROJECT_CODE": str(
                project["approved_project_code"]
            ),
            "NEX_MYBEE_W80_CA00Q4_COMPANY_ID": company_id,
            "NEX_MYBEE_W80_CA00Q4_TRANSACTION_TYPE": "DOCUMENT_SIGNOFF",
            "NEX_MYBEE_W80_CA00Q4_WORK_CODE": "FL0004001",
        }
        policy = _run_browser(browser_env, phase="policy")
        _require_pass(policy, "policy")
        semantics = {
            "operation": "independent-three-stage-business-approval",
            "profile_hash": admitted.profile_hash,
            "project_code": str(project["approved_project_code"]),
            "policy_hash": str(policy["policy_hash"]),
            "input_hash": semantic_sha256_hash_ref(
                admitted.profile["scenarios"]["proposal_three_stage"]
            ),
        }
        started = store.begin_stage(
            "TEST_MYBEE_004",
            stage_semantics=semantics,
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            actor_aliases=actor_aliases(admitted.profile),
        )
        approval = _run_browser(browser_env, phase="approval")
        _require_pass(approval, "approval")
        database = _three_stage_database_evidence(
            values["urls"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            proposal_id=str(approval["proposal_id"]),
            submitted_revision=int(approval["submitted_revision"]),
            expected_stage_count=4,
            expected_approval_count=int(approval["approval_stage_count"]),
            expected_consent_count=int(approval["consent_stage_count"]),
            expected_line_revision_id=str(approval["line_revision_id"]),
            expected_reference_count=int(approval["reference_delivery_count"]),
            browser=approval,
        )
        if not all(database["checks"].values()):
            failed = [key for key, passed in database["checks"].items() if not passed]
            raise ThreeStageApprovalJourneyError(
                "CA00Q.4 database invariants failed: " + ",".join(failed)
            )
        completed = store.complete_stage(
            "TEST_MYBEE_004",
            stage_semantic_hash=str(started["stage_semantic_hash"]),
            terminal_status="PASSED",
            authoritative_resource_refs={
                "project": "eos.project:" + str(project["approved_project_code"]),
                "proposal": "eos.business-proposal:" + str(approval["proposal_id"]),
                "approved_envelope": (
                    "eos.approved-document:" + str(approval["approved_envelope_id"])
                ),
            },
            resource_versions={
                "submitted_revision": int(approval["submitted_revision"]),
                "approval_stage_count": 3,
            },
            authority_receipt_refs={
                "approval_case": str(approval["approval_case_id"]),
            },
            result_hashes={
                "policy": str(policy["policy_hash"]),
                "database": str(database["evidence_hash"]),
            },
            evidence_manifest_ref=str(browser_report_path.relative_to(root)),
        )
        browser_env["NEX_MYBEE_W80_CA00Q4_PROPOSAL_ID"] = str(
            approval["proposal_id"]
        )
        state.update(
            q3_browser_env=q3_browser_env,
            q3_semantics=q3_semantics,
            q3_proposal=q3_proposal,
            q3_database=q3_database,
            browser_env=browser_env,
            semantics=semantics,
            approval=approval,
            database=database,
        )
        extension = (
            dict(extension_live_hook(**values))
            if extension_live_hook is not None
            else None
        )
        return {
            "status": "PASS",
            "predecessor": {
                "status": "PASS",
                "policy": q3_policy,
                "proposal": q3_proposal,
                "database": q3_database,
                "checkpoint": q3_completed,
            },
            "policy": policy,
            "approval": approval,
            "database": database,
            "checkpoint": completed,
            "extension": extension,
            "actual_postgres": True,
            "actual_playwright": True,
            "remote_provider_contacted": False,
            "secret_included": False,
            "contact_values_included": False,
        }

    def post_restart_extension(**values: Any) -> Mapping[str, Any]:
        q3_recovered = q3._run_browser(
            state["q3_browser_env"], phase="post-restart"
        )
        q3._require_pass(q3_recovered, "post-restart")
        admitted = values["admitted"]
        q3_database = q3._proposal_database_evidence(
            values["urls"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            proposal_id=str(state["q3_proposal"]["proposal_id"]),
            first_submitted_revision=int(
                state["q3_proposal"]["first_submitted_revision"]
            ),
            corrected_revision=int(state["q3_proposal"]["corrected_revision"]),
            expected_stage_count=3,
            expected_approval_count=int(
                state["q3_proposal"]["approval_stage_count"]
            ),
            expected_consent_count=int(
                state["q3_proposal"]["consent_stage_count"]
            ),
            expected_line_revision_ids=(
                str(state["q3_proposal"]["first_line_revision_id"]),
                str(state["q3_proposal"]["corrected_line_revision_id"]),
            ),
            expected_reference_count=int(
                state["q3_proposal"]["first_reference_delivery_count"]
            ),
        )
        q3_replay = values["store"].begin_stage(
            "TEST_MYBEE_003",
            stage_semantics=state["q3_semantics"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            actor_aliases=actor_aliases(admitted.profile),
        )
        q3_checks = {
            "proposal_state_stable": q3_database["proposal"]
            == state["q3_database"]["proposal"],
            "revision_history_stable": q3_database["revisions"]
            == state["q3_database"]["revisions"],
            "approval_history_stable": q3_database["approval_cases"]
            == state["q3_database"]["approval_cases"],
            "decision_history_stable": q3_database["decisions"]
            == state["q3_database"]["decisions"],
            "envelope_stable": q3_database["envelopes"]
            == state["q3_database"]["envelopes"],
            "database_checks_pass": all(q3_database["checks"].values()),
            "browser_revision_recovered": q3_recovered.get("current_revision")
            == state["q3_proposal"]["corrected_revision"],
            "checkpoint_exact_replay": q3_replay.get("replay") is True,
        }
        if not all(q3_checks.values()):
            failed = [key for key, passed in q3_checks.items() if not passed]
            raise ThreeStageApprovalJourneyError(
                "CA00Q.4 predecessor post-restart invariants failed: "
                + ",".join(failed)
            )
        recovered = _run_browser(state["browser_env"], phase="post-restart")
        _require_pass(recovered, "post-restart")
        database = _three_stage_database_evidence(
            values["urls"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            proposal_id=str(state["approval"]["proposal_id"]),
            submitted_revision=int(state["approval"]["submitted_revision"]),
            expected_stage_count=4,
            expected_approval_count=int(state["approval"]["approval_stage_count"]),
            expected_consent_count=int(state["approval"]["consent_stage_count"]),
            expected_line_revision_id=str(state["approval"]["line_revision_id"]),
            expected_reference_count=int(
                state["approval"]["reference_delivery_count"]
            ),
            browser=state["approval"],
        )
        replay = values["store"].begin_stage(
            "TEST_MYBEE_004",
            stage_semantics=state["semantics"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            actor_aliases=actor_aliases(admitted.profile),
        )
        checks = {
            "proposal_state_stable": database["proposal"]
            == state["database"]["proposal"],
            "revision_history_stable": database["revisions"]
            == state["database"]["revisions"],
            "approval_history_stable": database["approval_cases"]
            == state["database"]["approval_cases"],
            "decision_history_stable": database["decisions"]
            == state["database"]["decisions"],
            "envelope_stable": database["envelopes"]
            == state["database"]["envelopes"],
            "database_checks_pass": all(database["checks"].values()),
            "browser_revision_recovered": recovered.get("current_revision")
            == state["approval"]["submitted_revision"],
            "browser_envelope_recovered": recovered.get("approved_envelope_id")
            == state["approval"]["approved_envelope_id"],
            "checkpoint_exact_replay": replay.get("replay") is True,
        }
        if not all(checks.values()):
            failed = [key for key, passed in checks.items() if not passed]
            raise ThreeStageApprovalJourneyError(
                "CA00Q.4 post-restart invariants failed: " + ",".join(failed)
            )
        extension = (
            dict(extension_post_restart_hook(**values))
            if extension_post_restart_hook is not None
            else None
        )
        return {
            "status": "PASS",
            "predecessor": {
                "status": "PASS",
                "checks": q3_checks,
                "browser": q3_recovered,
                "database": q3_database,
            },
            "checks": checks,
            "browser": recovered,
            "database": database,
            "extension": extension,
            "secret_included": False,
            "contact_values_included": False,
        }

    result = q2._execute(
        env,
        root=root,
        extension_live_hook=live_extension,
        extension_post_restart_hook=post_restart_extension,
        schema_prefix=schema_prefix,
        screenshot_dir=screenshot_dir,
        report_path=report_path,
        browser_report_path=browser_report_path,
        additional_services=additional_services,
        profile_schema_path=V2_PROFILE_SCHEMA,
        required_profile_schema_version=CA00U_PROFILE_SCHEMA_VERSION,
    )
    return {
        **source,
        **result,
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.4",
        "executed": True,
    }


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        root / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q4ThreeStageApproval.mjs",
        root / "scripts/deployment/run_mybee_w80_ca00q2_project_reentry.py",
        root / "scripts/deployment/run_mybee_w80_ca00q3_proposal_reentry.py",
        root / "apps/nex-ae-web/src/features/proposals/ProposalPage.tsx",
        root / "services/nex-eos/nex_eos/business_proposal_lifecycle.py",
        root / "services/nex-eos/nex_eos/document_signoff.py",
        root / "tests/test_nex_eos_mybee_document_signoff_finalization.py",
        root / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise ThreeStageApprovalJourneyError(
            "CA00Q.4 source artifacts are missing: " + ",".join(missing)
        )
    package = json.loads(
        (root / "apps/nex-ae-web/package.json").read_text(encoding="utf-8")
    )
    if "smoke:mybee-w80-ca00q4-three-stage-approval" not in package.get(
        "scripts", {}
    ):
        raise ThreeStageApprovalJourneyError("CA00Q.4 Playwright command is not registered")
    browser_source = required[0].read_text(encoding="utf-8")
    markers = (
        '"policy"',
        '"approval"',
        '"post-restart"',
        'const STAGES = ["TEAM_LEAD", "GROUP_LEAD", "CEO"]',
        "RequesterApprovalGateVisible",
        "NonNominatedApprovalGateVisible",
        "LaterApprovalStageActivatedEarly",
    )
    absent = [marker for marker in markers if marker not in browser_source]
    if absent:
        raise ThreeStageApprovalJourneyError(
            "CA00Q.4 browser contract markers are missing: " + ",".join(absent)
        )
    stale_test = required[6].read_text(encoding="utf-8")
    stale_marker = (
        "test_document_signoff_rejects_stale_organization_position_even_with_oa_role"
    )
    if stale_marker not in stale_test:
        raise ThreeStageApprovalJourneyError(
            "CA00Q.4 stale organization authority regression is missing"
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.4",
        "source_admitted": True,
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": False,
        "direct_business_database_writes_admissible": False,
        "stateful_parent": "W80-CA00Q.3",
        "profile_schema_version": CA00U_PROFILE_SCHEMA_VERSION,
        "approval_stage_count": 3,
        "ordered_stage_activation_required": True,
        "negative_authority_matrix_required": True,
        "stale_authority_product_regression_required": True,
        "restart_replay_required": True,
        "secret_included": False,
        "contact_values_included": False,
    }


def _run_browser(env: Mapping[str, str], *, phase: str) -> dict[str, Any]:
    completed = subprocess.run(
        ("node", str(PLAYWRIGHT_RUNNER)),
        cwd=ROOT / "apps/nex-ae-web",
        env={**env, "NEX_MYBEE_W80_CA00Q4_PHASE": phase},
        capture_output=True,
        text=True,
        timeout=1200,
        check=False,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise ThreeStageApprovalJourneyError(
            f"CA00Q.4 {phase} Playwright output is invalid: "
            + completed.stderr[-2000:]
        ) from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        raise ThreeStageApprovalJourneyError(
            f"CA00Q.4 {phase} Playwright failed: "
            + str(result.get("failure_code") or completed.stderr[-2000:])
        )
    return result


def _require_pass(result: Mapping[str, Any], phase: str) -> None:
    if result.get("status") != "PASS" or result.get("phase") != phase:
        raise ThreeStageApprovalJourneyError(
            f"CA00Q.4 {phase} browser receipt is invalid"
        )


def _three_stage_database_evidence(
    urls: Mapping[str, str],
    *,
    tenant_id: str,
    proposal_id: str,
    submitted_revision: int,
    expected_stage_count: int,
    expected_approval_count: int,
    expected_consent_count: int,
    expected_line_revision_id: str,
    expected_reference_count: int,
    browser: Mapping[str, Any],
) -> dict[str, Any]:
    engine = create_engine(
        sqlalchemy_database_url(urls["nex-eos"]), poolclass=NullPool
    )
    try:
        with engine.connect() as connection:
            proposal = connection.execute(
                text(
                    "SELECT proposal_id::text, proposal_no, state, "
                    "current_revision_no, submitted_revision_no, "
                    "approval_case_id::text, approved_envelope_id::text "
                    "FROM eos_business_proposal WHERE tenant_id=:tenant "
                    "AND proposal_id=:proposal"
                ),
                {"tenant": tenant_id, "proposal": proposal_id},
            ).mappings().one_or_none()
            if proposal is None:
                raise ThreeStageApprovalJourneyError(
                    "CA00Q.4 proposal evidence is missing"
                )
            revisions = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT revision_no, predecessor_revision_no, content_hash, "
                        "attachment_manifest_hash FROM eos_business_proposal_revision "
                        "WHERE tenant_id=:tenant AND proposal_id=:proposal "
                        "ORDER BY revision_no"
                    ),
                    {"tenant": tenant_id, "proposal": proposal_id},
                ).mappings()
            ]
            approval_cases = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT case_id::text, subject_revision, state, "
                        "active_stage_order, stage_count, approval_policy_hash "
                        "FROM eos_scoped_approval_case WHERE tenant_id=:tenant "
                        "AND subject_ref=:subject ORDER BY subject_revision"
                    ),
                    {
                        "tenant": tenant_id,
                        "subject": (
                            f"mybee.business-proposal:{proposal_id}:"
                            f"revision:{submitted_revision}"
                        ),
                    },
                ).mappings()
            ]
            decisions = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT d.case_id::text, d.stage_order, d.decision, "
                        "d.decided_by, d.decision_hash, "
                        "d.authorization_revision_hash "
                        "FROM eos_scoped_approval_decision d "
                        "JOIN eos_scoped_approval_case c ON c.tenant_id=d.tenant_id "
                        "AND c.case_id=d.case_id WHERE d.tenant_id=:tenant "
                        "AND c.subject_ref=:subject ORDER BY d.stage_order"
                    ),
                    {
                        "tenant": tenant_id,
                        "subject": (
                            f"mybee.business-proposal:{proposal_id}:"
                            f"revision:{submitted_revision}"
                        ),
                    },
                ).mappings()
            ]
            envelopes = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT envelope_id::text, approved_document_id, "
                        "document_revision, state FROM eos_approved_document_envelope "
                        "WHERE tenant_id=:tenant AND approved_document_id=:proposal "
                        "ORDER BY document_revision"
                    ),
                    {"tenant": tenant_id, "proposal": proposal_id},
                ).mappings()
            ]
    finally:
        engine.dispose()
    proposal_value = dict(proposal)
    line_evidence = q3._business_proposal_line_evidence(
        urls,
        tenant_id=tenant_id,
        proposal_id=proposal_id,
        expected_revisions=(submitted_revision,),
        expected_approval_count=expected_approval_count,
        expected_consent_count=expected_consent_count,
        expected_reference_count=expected_reference_count,
        expected_line_revision_ids=(expected_line_revision_id,),
    )
    negative = browser.get("negative_authority_matrix", {})
    inactive = negative.get("inactive_later_stages", [])
    self_denial = negative.get("self_approval_denied", {})
    outsider_denial = negative.get("non_nominated_authority_denied", {})
    replay_statuses = [item.get("replay_status") for item in browser.get("decisions", [])]
    case = approval_cases[0] if len(approval_cases) == 1 else None
    checks = {
        "proposal_approved": proposal_value["state"] == "APPROVED",
        "submitted_revision_current": proposal_value["submitted_revision_no"]
        == submitted_revision
        == proposal_value["current_revision_no"],
        "revision_history_append_only": len(revisions) == submitted_revision
        and [item["revision_no"] for item in revisions]
        == list(range(1, submitted_revision + 1)),
        "one_revision_scoped_case": case is not None,
        "case_three_stage_approved": case is not None
        and case["state"] == "APPROVED"
        and case["stage_count"] == expected_stage_count
        and case["active_stage_order"] is None,
        "ordered_three_approvals": [item["stage_order"] for item in decisions]
        == list(range(1, expected_stage_count + 1))
        and all(item["decision"] == "APPROVE" for item in decisions),
        "three_distinct_approvers": len({item["decided_by"] for item in decisions})
        == expected_stage_count,
        "immutable_decision_evidence": len(
            {item["decision_hash"] for item in decisions}
        )
        == expected_stage_count
        and all(str(item["authorization_revision_hash"]).startswith("sha256:") for item in decisions),
        "self_approval_denied": set(self_denial) == {
            "detail_status",
            "decision_status",
        }
        and set(self_denial.values()).issubset({403, 404}),
        "requester_inbox_denied_or_empty": negative.get(
            "requester_inbox_status"
        )
        in {200, 403},
        "non_nominated_authority_denied": set(outsider_denial) == {
            "detail_status",
            "decision_status",
        }
        and set(outsider_denial.values()).issubset({403, 404}),
        "later_stages_inactive_until_predecessor": len(inactive) == 2
        and all(item.get("visible_gate_count") == 0 for item in inactive),
        "all_decisions_exact_replay": replay_statuses
        == [200] * expected_stage_count,
        "one_active_envelope": len(envelopes) == 1
        and envelopes[0]["document_revision"] == submitted_revision
        and envelopes[0]["state"] == "ACTIVE",
        "aggregate_envelope_matches": len(envelopes) == 1
        and proposal_value["approved_envelope_id"] == envelopes[0]["envelope_id"],
        **{
            f"three_line_{key}": value
            for key, value in line_evidence["checks"].items()
        },
    }
    evidence = {
        "schema_version": "mybee_w80_ca00q4_database_evidence.v1",
        "checks": checks,
        "proposal": proposal_value,
        "revisions": revisions,
        "approval_cases": approval_cases,
        "decisions": decisions,
        "envelopes": envelopes,
        "three_line": line_evidence,
        "secret_included": False,
        "contact_values_included": False,
    }
    return {**evidence, "evidence_hash": semantic_sha256_hash_ref(evidence)}


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00q4_three_stage_approval="
            + str(result["status"]).lower(),
            "actual_postgres=" + str(bool(result.get("actual_test_postgres"))).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00Q.4 installed three-stage approval acceptance."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_three_stage_approval(execute=args.execute)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True, default=str)
    )
    return 0 if result["status"] in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
