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
for relative in ("services/_shared", "services/nex-eos", "scripts/deployment"):
    sys.path.insert(0, str(ROOT / relative))

import run_mybee_w80_ca00q2_project_reentry as q2
from mybee_product_live_journey import (
    CA00U_PROFILE_SCHEMA_VERSION,
    ProductLiveJourneyCheckpointStore,
)
from nex_runtime.database import sqlalchemy_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00Q3_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00q3_proposal_reentry.v1"
PLAYWRIGHT_RUNNER = (
    ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q3ProposalReentry.mjs"
)
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00q3-proposal-reentry.json"
DEFAULT_BROWSER_REPORT = (
    ROOT / "reports/deployment/mybee-w80-ca00q3-browser-evidence.json"
)
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00q3-proposal-reentry"
V2_PROFILE_SCHEMA = (
    ROOT / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json"
)


class ProposalReentryJourneyError(RuntimeError):
    pass


def run_proposal_reentry(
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
        store: ProductLiveJourneyCheckpointStore = values["store"]
        parent_state = values["state"]
        project = parent_state["project"]
        project_record = parent_state["database"]["project"]
        project_id = str(
            project.get("approved_project_id") or project_record["project_id"]
        )
        company_id = str(project.get("company_id") or project_record["company_id"])
        browser_env = {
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
        policy = _run_browser(browser_env, phase="policy")
        _require_pass(policy, "policy")
        semantics = {
            "operation": "proposal-rejection-revision-approval",
            "profile_hash": admitted.profile_hash,
            "project_code": str(project["approved_project_code"]),
            "policy_hash": str(policy["policy_hash"]),
            "input_hash": semantic_sha256_hash_ref(
                admitted.profile["scenarios"]["proposal_two_stage"]
            ),
        }
        started = store.begin_stage(
            "TEST_MYBEE_003",
            stage_semantics=semantics,
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            actor_aliases=tuple(
                str(actor["alias"])
                for actor in admitted.profile["actors"]
                if actor["alias"]
                == admitted.profile["scenarios"]["proposal_two_stage"][
                    "requester_alias"
                ]
                or "BUSINESS_APPROVER" in actor["authority_profiles"]
            ),
        )
        proposal = _run_browser(browser_env, phase="proposal")
        _require_pass(proposal, "proposal")
        database = _proposal_database_evidence(
            values["urls"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            proposal_id=str(proposal["proposal_id"]),
            first_submitted_revision=int(proposal["first_submitted_revision"]),
            corrected_revision=int(proposal["corrected_revision"]),
            expected_stage_count=3,
            expected_approval_count=int(proposal["approval_stage_count"]),
            expected_consent_count=int(proposal["consent_stage_count"]),
            expected_line_revision_ids=(
                str(proposal["first_line_revision_id"]),
                str(proposal["corrected_line_revision_id"]),
            ),
            expected_reference_count=int(
                proposal["first_reference_delivery_count"]
            ),
        )
        if not all(database["checks"].values()):
            failed = [key for key, passed in database["checks"].items() if not passed]
            raise ProposalReentryJourneyError(
                "CA00Q.3 database invariants failed: " + ",".join(failed)
            )
        completed = store.complete_stage(
            "TEST_MYBEE_003",
            stage_semantic_hash=str(started["stage_semantic_hash"]),
            terminal_status="PASSED",
            authoritative_resource_refs={
                "project": "eos.project:" + str(project["approved_project_code"]),
                "proposal": "eos.business-proposal:" + str(proposal["proposal_id"]),
                "approved_envelope": (
                    "eos.approved-document:" + str(proposal["approved_envelope_id"])
                ),
            },
            resource_versions={
                "first_submitted_revision": int(
                    proposal["first_submitted_revision"]
                ),
                "corrected_revision": int(proposal["corrected_revision"]),
            },
            authority_receipt_refs={
                "rejected_case": str(proposal["first_case_id"]),
                "approved_case": str(proposal["corrected_case_id"]),
            },
            result_hashes={
                "policy": str(policy["policy_hash"]),
                "database": str(database["evidence_hash"]),
            },
            evidence_manifest_ref=str(DEFAULT_BROWSER_REPORT.relative_to(root)),
        )
        browser_env["NEX_MYBEE_W80_CA00Q3_PROPOSAL_ID"] = str(
            proposal["proposal_id"]
        )
        state.update(
            browser_env=browser_env,
            semantics=semantics,
            proposal=proposal,
            database=database,
        )
        return {
            "status": "PASS",
            "policy": policy,
            "proposal": proposal,
            "database": database,
            "checkpoint": completed,
            "actual_postgres": True,
            "actual_playwright": True,
            "remote_provider_contacted": False,
            "secret_included": False,
            "contact_values_included": False,
        }

    def post_restart_extension(**values: Any) -> Mapping[str, Any]:
        recovered = _run_browser(state["browser_env"], phase="post-restart")
        _require_pass(recovered, "post-restart")
        admitted = values["admitted"]
        database = _proposal_database_evidence(
            values["urls"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            proposal_id=str(state["proposal"]["proposal_id"]),
            first_submitted_revision=int(
                state["proposal"]["first_submitted_revision"]
            ),
            corrected_revision=int(state["proposal"]["corrected_revision"]),
            expected_stage_count=3,
            expected_approval_count=int(state["proposal"]["approval_stage_count"]),
            expected_consent_count=int(state["proposal"]["consent_stage_count"]),
            expected_line_revision_ids=(
                str(state["proposal"]["first_line_revision_id"]),
                str(state["proposal"]["corrected_line_revision_id"]),
            ),
            expected_reference_count=int(
                state["proposal"]["first_reference_delivery_count"]
            ),
        )
        replay = values["store"].begin_stage(
            "TEST_MYBEE_003",
            stage_semantics=state["semantics"],
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            actor_aliases=tuple(
                str(actor["alias"])
                for actor in admitted.profile["actors"]
                if actor["alias"]
                == admitted.profile["scenarios"]["proposal_two_stage"][
                    "requester_alias"
                ]
                or "BUSINESS_APPROVER" in actor["authority_profiles"]
            ),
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
            == state["proposal"]["corrected_revision"],
            "checkpoint_exact_replay": replay.get("replay") is True,
        }
        if not all(checks.values()):
            failed = [key for key, passed in checks.items() if not passed]
            raise ProposalReentryJourneyError(
                "CA00Q.3 post-restart invariants failed: " + ",".join(failed)
            )
        return {
            "status": "PASS",
            "checks": checks,
            "browser": recovered,
            "database": database,
            "secret_included": False,
            "contact_values_included": False,
        }

    result = q2._execute(
        env,
        root=root,
        extension_live_hook=live_extension,
        extension_post_restart_hook=post_restart_extension,
        schema_prefix="w80_ca00q3",
        screenshot_dir=SCREENSHOT_DIR,
        report_path=DEFAULT_REPORT,
        browser_report_path=DEFAULT_BROWSER_REPORT,
        profile_schema_path=V2_PROFILE_SCHEMA,
        required_profile_schema_version=CA00U_PROFILE_SCHEMA_VERSION,
    )
    return {
        **source,
        **result,
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.3",
        "executed": True,
    }


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        root / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q3ProposalReentry.mjs",
        root / "scripts/deployment/run_mybee_w80_ca00q2_project_reentry.py",
        root / "apps/nex-ae-web/src/features/proposals/ProposalPage.tsx",
        root / "services/nex-eos/nex_eos/business_proposal_lifecycle.py",
        root / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise ProposalReentryJourneyError(
            "CA00Q.3 source artifacts are missing: " + ",".join(missing)
        )
    package = json.loads(
        (root / "apps/nex-ae-web/package.json").read_text(encoding="utf-8")
    )
    if "smoke:mybee-w80-ca00q3-proposal-reentry" not in package.get(
        "scripts", {}
    ):
        raise ProposalReentryJourneyError("CA00Q.3 Playwright command is not registered")
    ui_source = required[2].read_text(encoding="utf-8")
    if 'proposal.state === "DRAFT" || proposal.state === "REJECTED"' not in ui_source:
        raise ProposalReentryJourneyError(
            "CA00Q.3 rejected proposal correction is not installed"
        )
    markers = (
        '"policy"',
        '"proposal"',
        '"post-restart"',
        "ProposalCorrectionRevisionNotAppendOnly",
        "approved_envelope_id",
        "rejection_reason",
    )
    browser_source = required[0].read_text(encoding="utf-8")
    absent = [marker for marker in markers if marker not in browser_source]
    if absent:
        raise ProposalReentryJourneyError(
            "CA00Q.3 browser contract markers are missing: " + ",".join(absent)
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.3",
        "source_admitted": True,
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": False,
        "direct_business_database_writes_admissible": False,
        "stateful_parent": "W80-CA00Q.2",
        "profile_schema_version": CA00U_PROFILE_SCHEMA_VERSION,
        "revision_scoped_approval_required": True,
        "restart_replay_required": True,
        "secret_included": False,
        "contact_values_included": False,
    }


def _run_browser(env: Mapping[str, str], *, phase: str) -> dict[str, Any]:
    completed = subprocess.run(
        ("node", str(PLAYWRIGHT_RUNNER)),
        cwd=ROOT / "apps/nex-ae-web",
        env={**env, "NEX_MYBEE_W80_CA00Q3_PHASE": phase},
        capture_output=True,
        text=True,
        timeout=1200,
        check=False,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise ProposalReentryJourneyError(
            f"CA00Q.3 {phase} Playwright output is invalid: "
            + completed.stderr[-2000:]
        ) from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        raise ProposalReentryJourneyError(
            f"CA00Q.3 {phase} Playwright failed: "
            + str(result.get("failure_code") or completed.stderr[-2000:])
        )
    return result


def _require_pass(result: Mapping[str, Any], phase: str) -> None:
    if result.get("status") != "PASS" or result.get("phase") != phase:
        raise ProposalReentryJourneyError(
            f"CA00Q.3 {phase} browser receipt is invalid"
        )


def _proposal_database_evidence(
    urls: Mapping[str, str],
    *,
    tenant_id: str,
    proposal_id: str,
    first_submitted_revision: int,
    corrected_revision: int,
    expected_stage_count: int,
    expected_approval_count: int,
    expected_consent_count: int,
    expected_line_revision_ids: Sequence[str],
    expected_reference_count: int,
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
                raise ProposalReentryJourneyError(
                    "CA00Q.3 proposal evidence is missing"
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
                        "SELECT case_id::text, subject_revision, state, stage_count "
                        "FROM eos_scoped_approval_case WHERE tenant_id=:tenant "
                        "AND subject_ref LIKE :subject ORDER BY subject_revision"
                    ),
                    {
                        "tenant": tenant_id,
                        "subject": f"mybee.business-proposal:{proposal_id}:revision:%",
                    },
                ).mappings()
            ]
            decisions = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT d.case_id::text, c.subject_revision, d.stage_order, "
                        "d.decision, d.decided_by FROM eos_scoped_approval_decision d "
                        "JOIN eos_scoped_approval_case c ON c.tenant_id=d.tenant_id "
                        "AND c.case_id=d.case_id WHERE d.tenant_id=:tenant "
                        "AND c.subject_ref LIKE :subject "
                        "ORDER BY c.subject_revision, d.stage_order"
                    ),
                    {
                        "tenant": tenant_id,
                        "subject": f"mybee.business-proposal:{proposal_id}:revision:%",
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
    line_evidence = _business_proposal_line_evidence(
        urls,
        tenant_id=tenant_id,
        proposal_id=proposal_id,
        expected_revisions=(first_submitted_revision, corrected_revision),
        expected_approval_count=expected_approval_count,
        expected_consent_count=expected_consent_count,
        expected_reference_count=expected_reference_count,
        expected_line_revision_ids=expected_line_revision_ids,
    )
    first_case = next(
        (
            item
            for item in approval_cases
            if item["subject_revision"] == first_submitted_revision
        ),
        None,
    )
    corrected_case = next(
        (
            item
            for item in approval_cases
            if item["subject_revision"] == corrected_revision
        ),
        None,
    )
    first_decisions = [
        item for item in decisions if item["subject_revision"] == first_submitted_revision
    ]
    corrected_decisions = [
        item for item in decisions if item["subject_revision"] == corrected_revision
    ]
    checks = {
        "proposal_approved": proposal_value["state"] == "APPROVED",
        "latest_revision_approved": proposal_value["current_revision_no"]
        == corrected_revision,
        "submitted_revision_current": proposal_value["submitted_revision_no"]
        == corrected_revision,
        "correction_revision_consecutive": corrected_revision
        == first_submitted_revision + 1,
        "revision_history_append_only": len(revisions) == corrected_revision
        and [item["revision_no"] for item in revisions]
        == list(range(1, corrected_revision + 1)),
        "two_revision_scoped_cases": len(approval_cases) == 2,
        "first_case_rejected": first_case is not None
        and first_case["state"] == "REJECTED",
        "corrected_case_approved": corrected_case is not None
        and corrected_case["state"] == "APPROVED",
        "case_identity_distinct": first_case is not None
        and corrected_case is not None
        and first_case["case_id"] != corrected_case["case_id"],
        "first_case_one_rejection": len(first_decisions) == 1
        and first_decisions[0]["decision"] == "REJECT",
        "corrected_case_all_approved": len(corrected_decisions)
        == expected_stage_count
        and all(item["decision"] == "APPROVE" for item in corrected_decisions),
        "distinct_approvers": len(
            {item["decided_by"] for item in corrected_decisions}
        )
        == expected_stage_count,
        "one_latest_envelope": len(envelopes) == 1
        and envelopes[0]["document_revision"] == corrected_revision
        and envelopes[0]["state"] == "ACTIVE",
        "rejected_revision_has_no_envelope": all(
            item["document_revision"] != first_submitted_revision
            for item in envelopes
        ),
        "aggregate_envelope_matches": len(envelopes) == 1
        and proposal_value["approved_envelope_id"] == envelopes[0]["envelope_id"],
        **{
            f"three_line_{key}": value
            for key, value in line_evidence["checks"].items()
        },
    }
    evidence = {
        "schema_version": "mybee_w80_ca00q3_database_evidence.v1",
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


def _business_proposal_line_evidence(
    urls: Mapping[str, str],
    *,
    tenant_id: str,
    proposal_id: str,
    expected_revisions: Sequence[int],
    expected_approval_count: int,
    expected_consent_count: int,
    expected_reference_count: int,
    expected_line_revision_ids: Sequence[str],
) -> dict[str, Any]:
    eos = create_engine(sqlalchemy_database_url(urls["nex-eos"]), poolclass=NullPool)
    wc = create_engine(sqlalchemy_database_url(urls["nex-wc"]), poolclass=NullPool)
    try:
        with eos.connect() as connection:
            revisions = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT line_revision_id::text, document_revision, "
                        "approval_count, consent_count, reference_count, entry_count, "
                        "semantic_hash FROM eos_approval_line_revision "
                        "WHERE tenant_id=:tenant AND document_kind='BUSINESS_PROPOSAL' "
                        "AND document_id=:proposal ORDER BY document_revision"
                    ),
                    {"tenant": tenant_id, "proposal": proposal_id},
                ).mappings()
            ]
            entries = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT e.line_revision_id::text, e.line_type, e.line_order, "
                        "e.execution_order, e.routing_mode, e.principal_ref, "
                        "e.authority_role, e.authority_hash "
                        "FROM eos_approval_line_entry e JOIN eos_approval_line_revision r "
                        "ON r.tenant_id=e.tenant_id "
                        "AND r.line_revision_id=e.line_revision_id "
                        "WHERE r.tenant_id=:tenant "
                        "AND r.document_kind='BUSINESS_PROPOSAL' "
                        "AND r.document_id=:proposal "
                        "ORDER BY r.document_revision, e.line_type, e.line_order"
                    ),
                    {"tenant": tenant_id, "proposal": proposal_id},
                ).mappings()
            ]
        with wc.connect() as connection:
            references = [
                dict(row)
                for row in connection.execute(
                    text(
                        "SELECT approval_work_item_id::text, source_ref, routing_mode, "
                        "target_approver_ref, state, semantic_hash, protected_request_ref "
                        "FROM wc_approval_work_item WHERE tenant_id=:tenant "
                        "AND routing_mode='REFERENCE' "
                        "AND protected_request_ref LIKE :proposal_ref "
                        "ORDER BY source_ref"
                    ),
                    {
                        "tenant": tenant_id,
                        "proposal_ref": (
                            f"eos.business-proposal:{proposal_id}:revision:%"
                        ),
                    },
                ).mappings()
            ]
    finally:
        eos.dispose()
        wc.dispose()
    revision_ids = [item["line_revision_id"] for item in revisions]
    expected_ids = list(expected_line_revision_ids)
    expected_revision_numbers = list(expected_revisions)
    expected_entry_count = (
        expected_approval_count + expected_consent_count + expected_reference_count
    )
    checks = {
        "revision_identity_matches_receipt": revision_ids == expected_ids,
        "document_revisions_match": [item["document_revision"] for item in revisions]
        == expected_revision_numbers,
        "line_counts_match_policy": bool(revisions)
        and all(
            item["approval_count"] == expected_approval_count
            and item["consent_count"] == expected_consent_count
            and item["reference_count"] == expected_reference_count
            and item["entry_count"] == expected_entry_count
            for item in revisions
        ),
        "entry_inventory_complete": len(entries)
        == len(revisions) * expected_entry_count,
        "reference_delivery_once": len(references)
        == len(revisions) * expected_reference_count
        and len({item["source_ref"] for item in references}) == len(references),
        "reference_delivery_non_blocking": all(
            item["routing_mode"] == "REFERENCE"
            and item["target_approver_ref"] is not None
            for item in references
        ),
    }
    evidence = {
        "schema_version": "mybee_w80_ca00u5a_three_line_evidence.v1",
        "checks": checks,
        "line_revisions": revisions,
        "line_entries": entries,
        "reference_work_items": references,
        "secret_included": False,
        "contact_values_included": False,
    }
    return {**evidence, "evidence_hash": semantic_sha256_hash_ref(evidence)}


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00q3_proposal_reentry=" + str(result["status"]).lower(),
            "actual_postgres=" + str(bool(result.get("actual_test_postgres"))).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00Q.3 installed proposal rejection/re-entry acceptance."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_proposal_reentry(execute=args.execute)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True, default=str)
    )
    return 0 if result["status"] in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
