from __future__ import annotations

import json
import os
from copy import deepcopy
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import mybee_m1_product_acceptance_support as support
import pytest
import run_mybee_w80_ca00m9_installed_administration as m9
import run_mybee_w80_ca00m10_tenant_to_journal as m10
import run_mybee_w80_ca00q1_product_provisioning as q1
import run_mybee_w80_ca00q2_project_reentry as q2
import run_mybee_w80_ca00q3_proposal_reentry as q3
import run_mybee_w80_ca00q4_three_stage_approval as q4
import run_mybee_w80_ca00q5_dinner_voucher as q5
import run_mybee_w80_ca00q6_taxi_voucher as q6
import run_mybee_w80_ca00q7a_project_pnl as q7
import run_mybee_w80_ca00q8_operational_closure as q8
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "contracts/examples/common/mybee_product_live_profile.synthetic.json"


class _Store:
    def __init__(self) -> None:
        self.completed: set[str] = set()

    def begin_stage(self, stage: str, **values):
        return {
            "stage_semantic_hash": semantic_sha256_hash_ref(
                {"stage": stage, "semantics": values["stage_semantics"]}
            ),
            "replay": stage in self.completed,
        }

    def complete_stage(self, stage: str, **values):
        self.completed.add(stage)
        return {"stage": stage, "status": values["terminal_status"]}


class _SqlResult:
    def __init__(self, rows=(), scalar=None) -> None:
        self.rows = list(rows)
        self.scalar = scalar

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def one_or_none(self):
        return self.rows[0] if len(self.rows) == 1 else None

    def scalar_one(self):
        return self.scalar

    def first(self):
        return self.rows[0] if self.rows else None

    def __iter__(self):
        return iter(self.rows)


class _SqlConnection:
    def __init__(self, dispatch) -> None:
        self.dispatch = dispatch

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def execute(self, statement, params=None):
        return self.dispatch(str(statement), params or {})

    def scalar(self, statement, params=None):
        return self.dispatch(str(statement), params or {}).scalar


class _SqlEngine:
    def __init__(self, dispatch) -> None:
        self.dispatch = dispatch
        self.disposed = False

    def connect(self):
        return _SqlConnection(self.dispatch)

    def dispose(self):
        self.disposed = True


def _profile():
    return json.loads(PROFILE.read_text(encoding="utf-8"))


def _admitted():
    return SimpleNamespace(
        profile=_profile(),
        profile_hash="sha256:" + "1" * 64,
        initial_password="protected-test-value",
    )


def _values(store: _Store | None = None):
    return {
        "admitted": _admitted(),
        "store": store or _Store(),
        "state": {
            "project": {
                "approved_project_id": "project-id",
                "approved_project_code": "TST0D270001",
                "company_id": "company-id",
            },
            "database": {
                "project": {"project_id": "project-id", "company_id": "company-id"}
            },
        },
        "browser_env": {"NEX_BROWSER_HEADLESS": "1"},
        "runtime_env": {},
        "runtime_dir": ROOT,
        "materials": {},
        "screenshot_dir": ROOT / "reports/mybee/unit-orchestration",
        "urls": {"nex-eos": "unused", "nex-ae-api": "unused"},
    }


def _proposal_database():
    return {
        "proposal": {"state": "APPROVED"},
        "revisions": [{"revision": 1}, {"revision": 2}],
        "approval_cases": [{"state": "REJECTED"}, {"state": "APPROVED"}],
        "decisions": [{"decision": "REJECT"}, {"decision": "APPROVE"}],
        "envelopes": [{"envelope_id": "approved-envelope"}],
        "checks": {"revision_append_only": True, "terminal_approval": True},
        "evidence_hash": "sha256:" + "2" * 64,
    }


def _three_stage_database():
    return {
        "proposal": {"state": "APPROVED"},
        "revisions": [{"revision": 1}],
        "approval_cases": [{"state": "APPROVED"}],
        "decisions": [
            {"stage": "TEAM_LEAD"},
            {"stage": "GROUP_LEAD"},
            {"stage": "CEO"},
        ],
        "envelopes": [{"envelope_id": "three-stage-envelope"}],
        "checks": {"ordered_stages": True, "terminal_approval": True},
        "evidence_hash": "sha256:" + "3" * 64,
    }


def _voucher_database(seed: str, amount: str):
    return {
        "lineage": {
            "spend_execution_id": f"spend-{seed}",
            "candidate_id": f"candidate-{seed}",
            "rejected_case_id": f"rejected-{seed}",
            "approved_case_id": f"approved-{seed}",
            "journal_id": f"journal-{seed}",
            "journal_no": f"journal-no-{seed}",
        },
        "candidate": {"candidate_id": f"candidate-{seed}", "current_revision_no": 3},
        "spend_execution": {
            "execution_id": f"spend-{seed}",
            "replay_key": f"replay-{seed}",
            "semantic_hash": "sha256:" + seed * 64,
            "executed_amount": amount,
        },
        "revisions": [{"revision_no": 1}, {"revision_no": 2}, {"revision_no": 3}],
        "spend_evidence": [
            {"evidence_hash": f"sha256:evidence-{seed}-1"},
            {"evidence_hash": f"sha256:evidence-{seed}-2"},
        ],
        "journal": {"journal_id": f"journal-{seed}", "state": "POSTED"},
        "counts": {"spend_evidence": 2},
        "checks": {"posted": True, "immutable": True},
        "evidence_hash": "sha256:" + (seed.upper() * 64),
    }


def _pnl_database():
    return {
        "projection": {
            "projection_id": "projection-id",
            "projection_version": 1,
            "projection_hash": "sha256:" + "9" * 64,
        },
        "counts": {
            "direct_source_pool": 2,
            "budget_projection": 2,
            "budget_consumption": 2,
        },
        "budget_reconciliation": {
            "approved_amount": "500000.0000",
            "reserved_amount": "0.0000",
            "committed_amount": "0.0000",
            "posted_amount": "165000.0000",
            "available_amount": "335000.0000",
            "consumed_amount": "165000.0000",
            "projection_count": 2,
            "consumption_count": 2,
            "authority_hashes": ["sha256:" + "6" * 64],
            "watermark_hashes": ["sha256:" + "7" * 64],
        },
        "work_intent": {"work_intent_id": "work-intent-id"},
        "checks": {"projection_verified": True, "lineage_complete": True},
        "evidence_hash": "sha256:" + "8" * 64,
    }


def _parent_execute(live_hook, restart_hook):
    values = _values()
    live = live_hook(**values)
    restarted = restart_hook(**values)
    return {"status": "PASS", "live": live, "post_restart": restarted}


def _patch_installed_acceptance(monkeypatch, module):
    monkeypatch.setattr(
        module.administration,
        "_prepare_test_database_isolation",
        lambda env, **_values: (
            dict(env),
            {"targets": [], "handles": [], "evidence": {"isolated": True}},
        ),
    )
    monkeypatch.setattr(
        module.administration,
        "_drop_isolated_schemas",
        lambda _handles: {"zero_residue": True},
    )
    monkeypatch.setattr(module.installed, "_compose", lambda *_a, **_k: None)
    monkeypatch.setattr(module.installed, "_assert_redacted", lambda *_a, **_k: None)
    monkeypatch.setattr(module.installed, "_write_report", lambda *_a, **_k: None)

    def execute(_env, *, live_hook, post_restart_hook, **_kwargs):
        values = {
            "urls": {
                "nex-oa": "unused-oa",
                "nex-eos": "unused-eos",
                "nex-ae-api": "unused-ae",
            },
            "runtime_env": {},
            "runtime_dir": ROOT,
            "materials": {},
        }
        return {
            "status": "PASS",
            "live": live_hook(**values),
            "post_restart": post_restart_hook(**values),
        }

    monkeypatch.setattr(
        module.installed, "execute_canonical_platform_acceptance", execute
    )


def _foundation_database():
    return {
        "tenant": {"tenant_id": "TST0"},
        "organizations": [{"organization_code": "EXCO"}],
        "employees": [{"employee_id": "EX-REQ"}],
        "checks": {"tenant_active": True, "authority_initialized": True},
        "evidence_hash": "sha256:" + "a" * 64,
    }


def _project_database():
    return {
        "project": {"project_id": "project-id", "project_code": "TST0D270001"},
        "approval_cases": [
            {"case_id": "case-rejected", "state": "REJECTED"},
            {"case_id": "case-approved", "state": "APPROVED"},
        ],
        "decision_summary": {"rejected": 1, "approved": 1},
        "checks": {"revision_scoped": True, "project_active": True},
        "evidence_hash": "sha256:" + "b" * 64,
    }


def test_q1_executes_product_provisioning_restart_and_cleanup(monkeypatch):
    _patch_installed_acceptance(monkeypatch, q1)
    admitted = _admitted()
    store = _Store()
    monkeypatch.setattr(q1, "admit_live_profile", lambda *_a, **_k: admitted)
    monkeypatch.setattr(q1, "ProductLiveJourneyCheckpointStore", lambda *_a, **_k: store)
    monkeypatch.setattr(
        q1,
        "load_tenant_business_foundation_profile",
        lambda _root: SimpleNamespace(profile_id="foundation", profile_digest="sha256:" + "c" * 64),
    )
    monkeypatch.setattr(q1, "_issue_service_token", lambda **_k: "signed-token")
    monkeypatch.setattr(
        q1,
        "_bootstrap_platform_administrator",
        lambda **_k: {"bootstrap_receipt_hash": "sha256:" + "0" * 64},
    )
    monkeypatch.setattr(
        q1,
        "_activate_credential",
        lambda **values: {
            "subject_id": values["subject_id"],
            "credential_status": "ACTIVE",
            "bootstrap_ref_hash": semantic_sha256_hash_ref(values["subject_id"]),
            "replay": True,
            "secret_included": False,
        },
    )
    monkeypatch.setattr(q1, "_database_evidence", lambda *_a, **_k: deepcopy(_foundation_database()))

    def browser(_env, *, phase):
        base = {"status": "PASS", "phase": phase}
        if phase == "provision":
            base.update(
                foundation_id="foundation-id",
                organization_count=len(admitted.profile["organizations"]),
                employee_profile_count=len(admitted.profile["actors"]),
                authority={"private": True},
                users=[{"private": True}],
            )
        elif phase == "post-restart":
            base["authenticated_actor_count"] = len(admitted.profile["actors"])
        return base

    monkeypatch.setattr(q1, "_run_browser", browser)
    monkeypatch.setattr(
        q1,
        "_post_restart_checks",
        lambda **_values: {"database_stable": True, "checkpoint_replay": True},
    )
    report_dir = ROOT / "reports/mybee/unit-orchestration/q1"
    env = {
        q1.CHECKPOINT_ROOT_ENV: str(report_dir / "checkpoints"),
        q1.RUN_ID_ENV: "unit-q1",
        "NEX_MYBEE_W80_CA00Q1_SCREENSHOT_DIR": str(report_dir / "screens"),
    }

    result = q1._execute(env, root=ROOT)

    assert result["status"] == "PASS"
    assert result["live"]["checkpoint"]["status"] == "PASSED"
    assert all(result["post_restart"]["checks"].values())
    assert result["zero_residue"] is True


def test_q2_executes_product_project_reentry_restart_and_extension(monkeypatch):
    _patch_installed_acceptance(monkeypatch, q2)
    admitted = _admitted()
    store = _Store()
    monkeypatch.setattr(q2, "admit_live_profile", lambda *_a, **_k: admitted)
    monkeypatch.setattr(q2, "ProductLiveJourneyCheckpointStore", lambda *_a, **_k: store)
    monkeypatch.setattr(
        q2,
        "load_tenant_business_foundation_profile",
        lambda _root: SimpleNamespace(profile_id="foundation", profile_digest="sha256:" + "c" * 64),
    )
    monkeypatch.setattr(q2.q1, "_issue_service_token", lambda **_k: "signed-token")
    monkeypatch.setattr(
        q2.q1,
        "_bootstrap_platform_administrator",
        lambda **_k: {"bootstrap_receipt_hash": "sha256:" + "0" * 64},
    )
    monkeypatch.setattr(
        q2.q1,
        "_activate_credential",
        lambda **values: {
            "subject_id": values["subject_id"],
            "bootstrap_ref_hash": semantic_sha256_hash_ref(values["subject_id"]),
            "secret_included": False,
        },
    )
    monkeypatch.setattr(q2.q1, "_database_evidence", lambda *_a, **_k: deepcopy(_foundation_database()))
    monkeypatch.setattr(q2.q1, "_redacted_provision_receipt", lambda value: {"foundation_id": value["foundation_id"]})
    monkeypatch.setattr(q2, "_project_database_evidence", lambda *_a, **_k: deepcopy(_project_database()))
    monkeypatch.setattr(
        q2,
        "_approved_project_authority",
        lambda *_a, **_k: {"project_id": "project-id", "project_code": "TST0D270001"},
    )
    monkeypatch.setattr(
        q2,
        "activate_project_business_readiness",
        lambda **_k: {"operation_id": "operation-id", "readiness_source_hash": "sha256:" + "d" * 64},
    )

    browser_profile_files = []

    def q1_browser(_env, *, phase):
        browser_profile_files.append(_env[q2.PROFILE_FILE_ENV])
        base = {"status": "PASS", "phase": phase}
        if phase == "provision":
            base.update(
                foundation_id="foundation-id",
                organization_count=len(admitted.profile["organizations"]),
                employee_profile_count=len(admitted.profile["actors"]),
            )
        return base

    def q2_browser(_env, *, phase):
        browser_profile_files.append(_env[q2.PROFILE_FILE_ENV])
        if phase == "policy":
            return {
                "status": "PASS", "phase": phase,
                "policy_hash": "sha256:" + "e" * 64,
                "project_manager_capability_hash": "sha256:" + "f" * 64,
            }
        if phase == "project":
            return {
                "status": "PASS", "phase": phase,
                "project_request_code": "TST0R270001",
                "approved_project_code": "TST0D270001",
                "approved_project_id": "project-id", "company_id": "company-id",
                "committee_stage_count": 2, "first_revision": 1, "second_revision": 2,
                "first_case_id": "case-rejected", "second_case_id": "case-approved",
            }
        return {"status": "PASS", "phase": phase, "current_revision": 2}

    monkeypatch.setattr(q2.q1, "_run_browser", q1_browser)
    monkeypatch.setattr(q2, "_run_browser", q2_browser)
    seen = []
    report_dir = ROOT / "reports/mybee/unit-orchestration/q2"
    relative_profile = Path(
        "contracts/examples/common/mybee_product_live_profile.synthetic.json"
    )
    env = {
        q2.CHECKPOINT_ROOT_ENV: str(report_dir / "checkpoints"),
        q2.PROFILE_FILE_ENV: str(relative_profile),
        q2.RUN_ID_ENV: "unit-q2",
    }

    result = q2._execute(
        env,
        root=ROOT,
        screenshot_dir=report_dir / "screens",
        report_path=report_dir / "report.json",
        browser_report_path=report_dir / "browser.json",
        extension_live_hook=lambda **_values: seen.append("live") or {"status": "PASS"},
        extension_post_restart_hook=lambda **_values: seen.append("restart") or {"status": "PASS"},
    )

    assert result["status"] == "PASS"
    assert all(result["post_restart"]["checks"].values())
    assert result["live"]["extension"]["status"] == "PASS"
    assert seen == ["live", "restart"]
    assert browser_profile_files
    assert set(browser_profile_files) == {str(relative_profile.resolve())}


def test_q2_database_evidence_admits_revision_scoped_project_activation(monkeypatch):
    application = {
        "application_id": "application-id", "project_request_code": "TST0R270001",
        "current_revision": 2, "state": "APPROVED", "approved_project_code": "TST0D270001",
    }
    cases = [
        {"approval_case_id": "case-r", "application_revision": 1, "state": "REJECTED", "stage_count": 2},
        {"approval_case_id": "case-a", "application_revision": 2, "state": "APPROVED", "stage_count": 2},
    ]
    decisions = [
        {"application_revision": 1, "decision": "REJECT", "count": 1},
        {"application_revision": 2, "decision": "APPROVE", "count": 2},
    ]
    approval_line_revisions = [
        {
            "line_revision_id": "line-r1",
            "document_revision": 1,
            "semantic_hash": "sha256:" + "1" * 64,
        },
        {
            "line_revision_id": "line-r2",
            "document_revision": 2,
            "semantic_hash": "sha256:" + "2" * 64,
        },
    ]
    project = {
        "project_id": "project-id", "company_id": "company-id",
        "project_code": "TST0D270001", "project_request_code": "TST0R270001",
        "status": "ACTIVE", "version": 1, "authorization_sync_state": "IN_SYNC",
        "agent_sync_state": "IN_SYNC",
    }

    def eos_dispatch(sql, _params):
        if "FROM eos_project_application" in sql:
            return _SqlResult([application])
        if "FROM eos_project_app_approval" in sql:
            return _SqlResult(cases)
        if "FROM eos_project_app_decision" in sql:
            return _SqlResult(decisions)
        if "FROM eos_project_app_revision" in sql:
            return _SqlResult(scalar=2)
        if "FROM eos_approval_line_revision" in sql:
            return _SqlResult(approval_line_revisions)
        if "FROM eos_approval_line_entry" in sql:
            return _SqlResult([])
        if "FROM eos_project p JOIN" in sql:
            return _SqlResult([project])
        if "FROM eos_project_work_code_set" in sql:
            return _SqlResult(scalar=1)
        raise AssertionError(sql)

    eos = _SqlEngine(eos_dispatch)
    ae = _SqlEngine(lambda sql, _params: _SqlResult(scalar=1) if "FROM ae_project_agent_sync" in sql else (_ for _ in ()).throw(AssertionError(sql)))
    wc = _SqlEngine(
        lambda sql, _params: _SqlResult([])
        if "FROM wc_approval_work_item" in sql
        else (_ for _ in ()).throw(AssertionError(sql))
    )
    monkeypatch.setattr(q2, "sqlalchemy_database_url", lambda value: value)
    monkeypatch.setattr(
        q2,
        "create_engine",
        lambda url, **_k: {"eos": eos, "ae": ae, "wc": wc}[url],
    )

    result = q2._project_database_evidence(
        {"nex-eos": "eos", "nex-ae-api": "ae", "nex-wc": "wc"}, tenant_id="TST0",
        project_request_code="TST0R270001", expected_stage_count=2,
        first_revision=1, second_revision=2,
    )

    assert all(result["checks"].values())
    assert result["project_agent_count"] == 1
    assert result["project_work_code_set_count"] == 1
    assert result["reference_work_items"] == []
    assert eos.disposed is ae.disposed is wc.disposed is True


def test_q3_executes_live_checkpoint_and_restart_replay(monkeypatch):
    monkeypatch.setattr(q3.q2, "_execute", lambda *_a, extension_live_hook, extension_post_restart_hook, **_k: _parent_execute(extension_live_hook, extension_post_restart_hook))
    monkeypatch.setattr(q3, "_proposal_database_evidence", lambda *_a, **_k: _proposal_database())

    def browser(_env, *, phase):
        if phase == "policy":
            return {"status": "PASS", "phase": phase, "policy_hash": "sha256:" + "4" * 64}
        if phase == "proposal":
            return {
                "status": "PASS",
                "phase": phase,
                "proposal_id": "proposal-id",
                "first_submitted_revision": 1,
                "corrected_revision": 2,
                "approved_envelope_id": "approved-envelope",
                "first_case_id": "case-rejected",
                "corrected_case_id": "case-approved",
                "approval_stage_count": 2,
                "consent_stage_count": 1,
                "first_line_revision_id": "line-revision-1",
                "corrected_line_revision_id": "line-revision-2",
                "first_reference_delivery_count": 1,
            }
        return {"status": "PASS", "phase": phase, "current_revision": 2}

    monkeypatch.setattr(q3, "_run_browser", browser)

    result = q3.run_proposal_reentry({q3.EXECUTION_ENV: "1"}, execute=True, root=ROOT)

    assert result["status"] == "PASS"
    assert result["live"]["checkpoint"]["status"] == "PASSED"
    assert all(result["post_restart"]["checks"].values())


def test_q4_executes_predecessor_three_stage_and_extension_hooks(monkeypatch):
    monkeypatch.setattr(q4.q2, "_execute", lambda *_a, extension_live_hook, extension_post_restart_hook, **_k: _parent_execute(extension_live_hook, extension_post_restart_hook))
    monkeypatch.setattr(q4.q3, "_proposal_database_evidence", lambda *_a, **_k: _proposal_database())
    monkeypatch.setattr(q4, "_three_stage_database_evidence", lambda *_a, **_k: _three_stage_database())

    def q3_browser(_env, *, phase):
        if phase == "policy":
            return {"status": "PASS", "phase": phase, "policy_hash": "sha256:" + "4" * 64}
        if phase == "proposal":
            return {
                "status": "PASS", "phase": phase, "proposal_id": "proposal-two",
                "first_submitted_revision": 1, "corrected_revision": 2,
                "approved_envelope_id": "envelope-two", "first_case_id": "case-r",
                "corrected_case_id": "case-a",
                "approval_stage_count": 2, "consent_stage_count": 1,
                "first_line_revision_id": "line-two-1",
                "corrected_line_revision_id": "line-two-2",
                "first_reference_delivery_count": 1,
            }
        return {"status": "PASS", "phase": phase, "current_revision": 2}

    def q4_browser(_env, *, phase):
        if phase == "policy":
            return {"status": "PASS", "phase": phase, "policy_hash": "sha256:" + "5" * 64}
        if phase == "approval":
            return {
                "status": "PASS", "phase": phase, "proposal_id": "proposal-three",
                "submitted_revision": 1, "approved_envelope_id": "envelope-three",
                "approval_case_id": "case-three",
                "approval_stage_count": 3, "consent_stage_count": 1,
                "line_revision_id": "line-three-1",
                "reference_delivery_count": 1,
            }
        return {
            "status": "PASS", "phase": phase, "current_revision": 1,
            "approved_envelope_id": "envelope-three",
        }

    monkeypatch.setattr(q4.q3, "_run_browser", q3_browser)
    monkeypatch.setattr(q4, "_run_browser", q4_browser)
    seen = []

    result = q4.run_three_stage_approval(
        {q4.EXECUTION_ENV: "1"}, execute=True, root=ROOT,
        extension_live_hook=lambda **_values: seen.append("live") or {"status": "PASS"},
        extension_post_restart_hook=lambda **_values: seen.append("restart") or {"status": "PASS"},
    )

    assert result["status"] == "PASS"
    assert result["live"]["predecessor"]["status"] == "PASS"
    assert result["live"]["extension"]["status"] == "PASS"
    assert all(result["post_restart"]["checks"].values())
    assert seen == ["live", "restart"]


def test_q3_database_evidence_admits_revision_scoped_rejection_and_approval(monkeypatch):
    proposal = {
        "proposal_id": "proposal-id", "proposal_no": "P-1", "state": "APPROVED",
        "current_revision_no": 2, "submitted_revision_no": 2,
        "approval_case_id": "case-approved", "approved_envelope_id": "envelope-id",
    }
    revisions = [
        {"revision_no": 1, "predecessor_revision_no": None, "content_hash": "h1", "attachment_manifest_hash": "a1"},
        {"revision_no": 2, "predecessor_revision_no": 1, "content_hash": "h2", "attachment_manifest_hash": "a2"},
    ]
    cases = [
        {"case_id": "case-rejected", "subject_revision": 1, "state": "REJECTED", "stage_count": 2},
        {"case_id": "case-approved", "subject_revision": 2, "state": "APPROVED", "stage_count": 2},
    ]
    decisions = [
        {"case_id": "case-rejected", "subject_revision": 1, "stage_order": 1, "decision": "REJECT", "decided_by": "lead-a"},
        {"case_id": "case-approved", "subject_revision": 2, "stage_order": 1, "decision": "APPROVE", "decided_by": "lead-a"},
        {"case_id": "case-approved", "subject_revision": 2, "stage_order": 2, "decision": "APPROVE", "decided_by": "lead-b"},
    ]
    envelopes = [{"envelope_id": "envelope-id", "approved_document_id": "proposal-id", "document_revision": 2, "state": "ACTIVE"}]

    def dispatch(sql, _params):
        if "FROM eos_business_proposal WHERE" in sql:
            return _SqlResult([proposal])
        if "FROM eos_business_proposal_revision" in sql:
            return _SqlResult(revisions)
        if "FROM eos_scoped_approval_case" in sql:
            return _SqlResult(cases)
        if "FROM eos_scoped_approval_decision" in sql:
            return _SqlResult(decisions)
        if "FROM eos_approved_document_envelope" in sql:
            return _SqlResult(envelopes)
        raise AssertionError(sql)

    engine = _SqlEngine(dispatch)
    monkeypatch.setattr(q3, "sqlalchemy_database_url", lambda value: value)
    monkeypatch.setattr(q3, "create_engine", lambda *_a, **_k: engine)
    monkeypatch.setattr(
        q3,
        "_business_proposal_line_evidence",
        lambda *_a, **_k: {"checks": {"complete": True}},
    )

    result = q3._proposal_database_evidence(
        {"nex-eos": "unused"}, tenant_id="TST0", proposal_id="proposal-id",
        first_submitted_revision=1, corrected_revision=2, expected_stage_count=2,
        expected_approval_count=2, expected_consent_count=0,
        expected_line_revision_ids=("line-1", "line-2"),
        expected_reference_count=0,
    )

    assert all(result["checks"].values())
    assert result["evidence_hash"].startswith("sha256:")
    assert engine.disposed is True


def test_q4_database_evidence_admits_ordered_three_stage_authority(monkeypatch):
    proposal = {
        "proposal_id": "proposal-id", "proposal_no": "P-2", "state": "APPROVED",
        "current_revision_no": 1, "submitted_revision_no": 1,
        "approval_case_id": "case-id", "approved_envelope_id": "envelope-id",
    }
    revisions = [{"revision_no": 1, "predecessor_revision_no": None, "content_hash": "h1", "attachment_manifest_hash": "a1"}]
    cases = [{
        "case_id": "case-id", "subject_revision": 1, "state": "APPROVED",
        "active_stage_order": None, "stage_count": 3, "approval_policy_hash": "sha256:" + "1" * 64,
    }]
    decisions = [
        {
            "case_id": "case-id", "stage_order": index, "decision": "APPROVE",
            "decided_by": f"approver-{index}", "decision_hash": f"decision-{index}",
            "authorization_revision_hash": "sha256:" + str(index) * 64,
        }
        for index in (1, 2, 3)
    ]
    envelopes = [{"envelope_id": "envelope-id", "approved_document_id": "proposal-id", "document_revision": 1, "state": "ACTIVE"}]

    def dispatch(sql, _params):
        if "FROM eos_business_proposal WHERE" in sql:
            return _SqlResult([proposal])
        if "FROM eos_business_proposal_revision" in sql:
            return _SqlResult(revisions)
        if "FROM eos_scoped_approval_case" in sql:
            return _SqlResult(cases)
        if "FROM eos_scoped_approval_decision" in sql:
            return _SqlResult(decisions)
        if "FROM eos_approved_document_envelope" in sql:
            return _SqlResult(envelopes)
        raise AssertionError(sql)

    browser = {
        "negative_authority_matrix": {
            "inactive_later_stages": [{"visible_gate_count": 0}, {"visible_gate_count": 0}],
            "self_approval_denied": {"detail_status": 403, "decision_status": 404},
            "non_nominated_authority_denied": {"detail_status": 404, "decision_status": 403},
            "requester_inbox_status": 200,
        },
        "decisions": [{"replay_status": 200} for _ in range(3)],
    }
    engine = _SqlEngine(dispatch)
    monkeypatch.setattr(q4, "sqlalchemy_database_url", lambda value: value)
    monkeypatch.setattr(q4, "create_engine", lambda *_a, **_k: engine)
    monkeypatch.setattr(
        q4.q3,
        "_business_proposal_line_evidence",
        lambda *_a, **_k: {"checks": {"complete": True}},
    )

    result = q4._three_stage_database_evidence(
        {"nex-eos": "unused"}, tenant_id="TST0", proposal_id="proposal-id",
        submitted_revision=1, expected_stage_count=3, browser=browser,
        expected_approval_count=3, expected_consent_count=0,
        expected_line_revision_id="line-1", expected_reference_count=0,
    )

    assert all(result["checks"].values())
    assert result["evidence_hash"].startswith("sha256:")
    assert engine.disposed is True


def _q4_composition(module, monkeypatch):
    def parent(_env, *, extension_live_hook, extension_post_restart_hook, **_kwargs):
        values = _values()
        return {
            "status": "PASS",
            "live": extension_live_hook(**values),
            "post_restart": extension_post_restart_hook(**values),
        }

    monkeypatch.setattr(module.q4, "run_three_stage_approval", parent)


def test_q5_executes_voucher_correction_checkpoint_and_restart(monkeypatch):
    _q4_composition(q5, monkeypatch)
    evidence = _voucher_database("a", "120000")
    monkeypatch.setattr(q5, "_database_evidence", lambda *_a, **_k: deepcopy(evidence))
    monkeypatch.setattr(
        q5,
        "_run_browser",
        lambda _env: {
            "status": "PASS",
            "scenarios": [{"interaction_id": "interaction-a", "candidate_id": "candidate-a"}],
        },
    )

    result = q5.run_dinner_voucher({q5.EXECUTION_ENV: "1"}, execute=True, root=ROOT)

    assert result["live"]["actual_remote_generation"] is True
    assert result["live"]["checkpoint"]["status"] == "PASSED"
    assert all(result["post_restart"]["checks"].values())


def test_q5_attaches_protected_runtime_diagnostic_to_browser_failure(monkeypatch):
    _q4_composition(q5, monkeypatch)
    monkeypatch.setattr(q5, "_run_browser", lambda _env: (_ for _ in ()).throw(q5.DinnerVoucherJourneyError("browser failed")))
    monkeypatch.setattr(q5, "_capture_runtime_failure_logs", lambda *_a, **_k: {"status": "CAPTURED"})

    with pytest.raises(q5.DinnerVoucherJourneyError, match="runtime_diagnostic"):
        q5.run_dinner_voucher({q5.EXECUTION_ENV: "1"}, execute=True, root=ROOT)


def test_q5_database_evidence_admits_correction_history_and_posted_journal(monkeypatch):
    candidate = {
        "candidate_id": "candidate-a", "state": "POSTED",
        "project_code": "TST0D270001", "current_revision_no": 3,
        "spend_execution_id": "spend-a", "source_kind": "CORPORATE_CARD",
    }
    spend = {
        "execution_id": "spend-a", "envelope_id": "envelope-a", "state": "POSTED",
        "execution_date": "2027-02-01", "original_currency": "KRW",
        "executed_amount": "120000", "source_type": "CORPORATE_CARD",
        "source_ref": "card-record", "replay_key": "replay-a",
        "semantic_hash": "sha256:" + "4" * 64,
    }
    revisions = [
        {"revision_no": 1, "candidate_hash": "c1", "evidence_set_hash": "e1", "evidence_snapshot": [{"id": "initial"}]},
        {"revision_no": 2, "candidate_hash": "c2", "evidence_set_hash": "e2", "evidence_snapshot": [{"id": "initial"}, {"id": "receipt"}]},
        {"revision_no": 3, "candidate_hash": "c3", "evidence_set_hash": "e3", "evidence_snapshot": [{"id": "initial"}, {"id": "receipt"}]},
    ]
    evidence = [
        {"evidence_id": "evidence-1", "evidence_hash": "hash-1", "display_name": "card.pdf", "content_sha256": "sha256:" + "5" * 64},
        {"evidence_id": "evidence-2", "evidence_hash": "hash-2", "display_name": "receipt.pdf", "content_sha256": "sha256:" + "6" * 64},
    ]
    cases = [
        {"case_id": "case-r", "subject_revision": 2, "state": "REJECTED"},
        {"case_id": "case-a", "subject_revision": 3, "state": "APPROVED"},
    ]
    journal = {"journal_id": "journal-a", "journal_no": "J-1", "candidate_id": "candidate-a", "state": "POSTED"}
    commitment_id = "commitment-a"
    consumption_id = "consumption-a"
    candidate_lines = [
        {"line_no": 1, "account_id": "account-debit", "account_code": "60101005", "account_name": "Employee Benefits", "debit_original": "120000", "credit_original": "0", "original_currency": "KRW", "budget_commitment_id": commitment_id, "semantic_keys": ["MB-COA-SGA-EMPLOYEE-BENEFIT"]},
        {"line_no": 2, "account_id": "account-credit", "account_code": "20102001", "account_name": "Other Payables", "debit_original": "0", "credit_original": "120000", "original_currency": "KRW", "budget_commitment_id": None, "semantic_keys": ["MB-COA-OTHER-PAYABLES"]},
    ]
    budget_lineage = [
        {"revision_no": revision_no, "line_no": item["line_no"], "account_id": item["account_id"], "project_code": "TST0D270001", "debit_original": item["debit_original"], "credit_original": item["credit_original"], "original_currency": item["original_currency"], "budget_commitment_id": item["budget_commitment_id"]}
        for revision_no in (1, 2, 3)
        for item in candidate_lines
    ]
    commitments = [{"commitment_id": commitment_id, "project_code": "TST0D270001", "account_id": "account-debit", "account_code": "60101005", "currency": "KRW", "authorized_amount": "120000", "consumed_amount": "120000", "state": "CONSUMED", "source_kind": "SPEND_VOUCHER_LINE", "source_ref": "spend-a:1", "semantic_hash": "sha256:" + "7" * 64}]
    consumptions = [{"consumption_id": consumption_id, "commitment_id": commitment_id, "journal_id": "journal-a", "journal_line_no": 1, "candidate_id": "candidate-a", "candidate_revision": 3, "consumed_amount": "120000", "currency": "KRW", "consumption_hash": "sha256:" + "8" * 64}]
    journal_lines = [
        {"line_no": item["line_no"], "candidate_source_line_no": item["line_no"], "account_id": item["account_id"], "account_code_snapshot": item["account_code"], "account_name_snapshot": item["account_name"], "debit_original": item["debit_original"], "credit_original": item["credit_original"]}
        for item in candidate_lines
    ]

    def eos_dispatch(sql, _params):
        if "FROM eos_voucher_candidate WHERE" in sql:
            return _SqlResult([candidate])
        if "FROM eos_spend_execution" in sql:
            return _SqlResult([spend])
        if "FROM eos_voucher_candidate_revision" in sql:
            return _SqlResult(revisions)
        if "FROM eos_spend_evidence" in sql:
            return _SqlResult(evidence)
        if "FROM eos_scoped_approval_case" in sql:
            return _SqlResult(cases)
        if "FROM eos_journal_header" in sql:
            return _SqlResult([journal])
        if "FROM eos_budget_commitment c" in sql:
            return _SqlResult(commitments)
        if "FROM eos_budget_journal_consumption" in sql:
            return _SqlResult(consumptions)
        if "FROM eos_voucher_candidate_line l" in sql:
            if "l.revision_no" in sql and "array_remove" not in sql:
                return _SqlResult(budget_lineage)
            return _SqlResult(candidate_lines)
        if "FROM eos_journal_line" in sql:
            return _SqlResult(journal_lines)
        raise AssertionError(sql)

    eos = _SqlEngine(eos_dispatch)
    ae = _SqlEngine(lambda sql, _params: _SqlResult(scalar=1) if "FROM ae_agent_result" in sql else (_ for _ in ()).throw(AssertionError(sql)))
    monkeypatch.setattr(q5, "sqlalchemy_database_url", lambda value: value)
    monkeypatch.setattr(q5, "create_engine", lambda url, **_k: eos if url == "eos" else ae)

    result = q5._database_evidence(
        {"nex-eos": "eos", "nex-ae-api": "ae"}, tenant_id="TST0",
        interaction_id="interaction-a", candidate_id="candidate-a",
        project_code="TST0D270001",
        expected_account_selection=q5.expected_account_selection(
            json.loads(PROFILE.read_text(encoding="utf-8"))["scenarios"]["expenses"]["dinner"]
        ),
    )

    assert all(result["checks"].values())
    assert result["counts"]["candidate_revision"] == 3
    assert result["lineage"]["latest_budget_commitment_ids"] == [commitment_id]
    assert result["lineage"]["budget_consumption_ids"] == [consumption_id]
    assert result["lineage"]["journal_id"] == "journal-a"
    assert eos.disposed is ae.disposed is True


def test_q5_database_evidence_rejects_missing_browser_bound_candidate(monkeypatch):
    engine = _SqlEngine(lambda _sql, _params: _SqlResult([]))
    monkeypatch.setattr(q5, "sqlalchemy_database_url", lambda value: value)
    monkeypatch.setattr(q5, "create_engine", lambda *_a, **_k: engine)

    with pytest.raises(q5.DinnerVoucherJourneyError, match="browser-bound"):
        q5._database_evidence(
            {"nex-eos": "eos", "nex-ae-api": "ae"}, tenant_id="TST0",
            interaction_id="interaction", candidate_id="missing",
            project_code="TST0D270001",
            expected_account_selection=q5.expected_account_selection(
                json.loads(PROFILE.read_text(encoding="utf-8"))["scenarios"]["expenses"]["dinner"]
            ),
        )


def test_q6_executes_two_independent_voucher_lineages_and_restart(monkeypatch):
    _q4_composition(q6, monkeypatch)
    monkeypatch.setattr(
        q6,
        "_generation_provider_readiness",
        lambda **_values: {"checks": {"live_canonical_route": True}},
    )

    def browser(env):
        scenario = json.loads(env["NEX_MYBEE_W80_CA00Q6_SCENARIOS_JSON"])[0]
        seed = "a" if scenario["scenario_id"] == "dinner-expense" else "b"
        return {
            "status": "PASS",
            "scenarios": [{
                "scenario_id": scenario["scenario_id"],
                "interaction_id": f"interaction-{seed}",
                "candidate_id": f"candidate-{seed}",
            }],
        }

    monkeypatch.setattr(q6, "_run_browser", browser)
    monkeypatch.setattr(
        q6.q5,
        "_database_evidence",
        lambda *_a, candidate_id, **_k: deepcopy(
            _voucher_database("a" if candidate_id.endswith("a") else "b", "120000" if candidate_id.endswith("a") else "45000")
        ),
    )
    seen = []

    result = q6.run_taxi_voucher(
        {q6.EXECUTION_ENV: "1", "NEX_MO_VLLM_API_KEY": "protected-test-value"},
        execute=True,
        root=ROOT,
        extension_live_hook=lambda **values: seen.append(tuple(values["q6_state"]["database"])) or {"status": "PASS"},
        extension_post_restart_hook=lambda **_values: seen.append("restart") or {"status": "PASS"},
    )

    assert all(result["live"]["independence_checks"].values())
    assert len(result["live"]["browser"]["scenarios"]) == 2
    assert all(result["post_restart"]["checks"].values())
    assert result["actual_remote_provider"] is True
    assert seen[-1] == "restart"


def test_q7_executes_natural_language_pnl_reconcile_and_restart(monkeypatch):
    evidence = _pnl_database()
    monkeypatch.setattr(q7, "_database_evidence", lambda *_a, **_k: deepcopy(evidence))

    def browser(env):
        phase = env["NEX_MYBEE_W80_CA00Q7A_PHASE"]
        return {"status": "PASS", "interaction_id": f"interaction-{phase}"}

    monkeypatch.setattr(q7, "_run_browser", browser)

    def parent(_env, *, extension_live_hook, extension_post_restart_hook, **_kwargs):
        values = _values()
        values["q6_state"] = {
            "database": {
                "TEST_MYBEE_005": {"lineage": {"journal_id": "journal-a"}},
                "TEST_MYBEE_006": {"lineage": {"journal_id": "journal-b"}},
            }
        }
        return {
            "status": "PASS",
            "live": extension_live_hook(**values),
            "post_restart": extension_post_restart_hook(**values),
        }

    monkeypatch.setattr(q7.q6, "run_taxi_voucher", parent)

    result = q7.run_project_pnl(
        {q7.EXECUTION_ENV: "1"},
        execute=True,
        root=ROOT,
        extension_live_hook=lambda **values: {
            "status": "PASS",
            "project_code": values["q7a_state"]["project_code"],
        },
        extension_post_restart_hook=lambda **values: {
            "status": "PASS",
            "project_code": values["q7a_state"]["project_code"],
        },
    )

    assert result["live"]["checkpoint"]["status"] == "PASSED"
    assert result["post_restart"]["checks"]["new_interaction_completed"] is True
    assert all(result["post_restart"]["checks"].values())
    assert result["live"]["extension"]["project_code"] == "TST0D270001"
    assert result["post_restart"]["extension"]["status"] == "PASS"


def test_q7_attaches_protected_runtime_diagnostic_to_browser_failure(monkeypatch):
    def parent(_env, *, extension_live_hook, **_kwargs):
        values = _values()
        values["q6_state"] = {
            "database": {
                "TEST_MYBEE_005": {"lineage": {"journal_id": "journal-a"}},
                "TEST_MYBEE_006": {"lineage": {"journal_id": "journal-b"}},
            }
        }
        return extension_live_hook(**values)

    monkeypatch.setattr(q7.q6, "run_taxi_voucher", parent)
    monkeypatch.setattr(q7, "_run_browser", lambda _env: (_ for _ in ()).throw(q7.ProjectPnlLiveJourneyError("browser failed")))
    monkeypatch.setattr(q7, "_capture_runtime_failure_logs", lambda *_a, **_k: {"status": "CAPTURED"})

    with pytest.raises(q7.ProjectPnlLiveJourneyError, match="runtime_diagnostic"):
        q7.run_project_pnl({q7.EXECUTION_ENV: "1"}, execute=True, root=ROOT)


def test_q7_database_evidence_admits_direct_sources_and_verified_projection(monkeypatch):
    scope = {"project_id": "project-id", "project_code": "TST0D270001", "company_id": "company-id", "period_id": "period-id"}
    pools = [
        {
            "pool_id": "pool-a", "journal_id": "journal-a", "journal_line_no": 1,
            "source_project_code": "TST0D270001", "allocation_mode": "DIRECT",
            "source_kind": "OTHER", "eligible_amount_functional": "120000",
            "source_hash": "sha256:" + "1" * 64,
        },
        {
            "pool_id": "pool-b", "journal_id": "journal-b", "journal_line_no": 1,
            "source_project_code": "TST0D270001", "allocation_mode": "DIRECT",
            "source_kind": "OTHER", "eligible_amount_functional": "45000",
            "source_hash": "sha256:" + "2" * 64,
        },
    ]
    projection = {
        "projection_id": "projection-id", "projection_version": 1,
        "project_code": "TST0D270001", "period_id": "period-id",
        "functional_currency": "KRW", "reconciliation_status": "VERIFIED",
        "freshness_status": "CURRENT", "posted_revenue": "0",
        "posted_direct_cost": "165000", "posted_allocated_cost": "0",
        "posted_operating_result": "-165000", "projection_hash": "sha256:" + "3" * 64,
    }
    budget_projections = [
        {
            "projection_id": "budget-projection-a", "budget_id": "budget-a",
            "budget_version": 1, "binding_id": "binding-a", "binding_version": 1,
            "project_id": "project-id", "project_code": "TST0D270001",
            "account_id": "account-a", "account_code": "60101005", "currency": "KRW",
            "approved_amount": "300000", "reserved_amount": "0",
            "committed_amount": "0", "posted_amount": "120000",
            "available_amount": "180000", "authority_hash": "sha256:" + "5" * 64,
            "watermark_hash": "sha256:" + "6" * 64,
        },
        {
            "projection_id": "budget-projection-b", "budget_id": "budget-b",
            "budget_version": 1, "binding_id": "binding-b", "binding_version": 1,
            "project_id": "project-id", "project_code": "TST0D270001",
            "account_id": "account-b", "account_code": "60102001", "currency": "KRW",
            "approved_amount": "200000", "reserved_amount": "0",
            "committed_amount": "0", "posted_amount": "45000",
            "available_amount": "155000", "authority_hash": "sha256:" + "7" * 64,
            "watermark_hash": "sha256:" + "8" * 64,
        },
    ]
    budget_consumptions = [
        {"consumption_id": "consumption-a", "commitment_id": "commitment-a",
         "journal_id": "journal-a", "journal_line_no": 1, "candidate_id": "candidate-a",
         "candidate_revision": 3, "consumed_amount": "120000", "currency": "KRW",
         "consumption_hash": "sha256:" + "9" * 64},
        {"consumption_id": "consumption-b", "commitment_id": "commitment-b",
         "journal_id": "journal-b", "journal_line_no": 1, "candidate_id": "candidate-b",
         "candidate_revision": 3, "consumed_amount": "45000", "currency": "KRW",
         "consumption_hash": "sha256:" + "a" * 64},
    ]
    work_intent = {
        "intent_label": "FINANCE.PROJECT_PNL.RECONCILE",
        "typed_operation_binding": {
            "capability_id": "FINANCE.PROJECT_PNL.RECONCILE",
            "binding_hash": "sha256:" + "4" * 64,
            "arguments": {"project_code": "TST0D270001", "fiscal_year": 2027, "period_no": 2},
        },
    }

    def eos_dispatch(sql, _params):
        if "FROM eos_project p JOIN" in sql:
            return _SqlResult([scope])
        if "FROM eos_cost_source_pool" in sql:
            return _SqlResult(pools)
        if "tenant_id<>:tenant" in sql:
            return _SqlResult(scalar=0)
        if "FROM eos_project_pnl_projection WHERE" in sql:
            return _SqlResult([projection])
        if "FROM eos_budget_execution_projection WHERE" in sql:
            return _SqlResult(budget_projections)
        if "FROM eos_budget_journal_consumption" in sql:
            return _SqlResult(budget_consumptions)
        raise AssertionError(sql)

    ae_row = {"work_intent_id": "intent-id", "intent_json": work_intent, "status": "SUCCEEDED"}
    eos = _SqlEngine(eos_dispatch)
    ae = _SqlEngine(lambda sql, _params: _SqlResult([ae_row]) if "FROM ae_agent_execution" in sql else (_ for _ in ()).throw(AssertionError(sql)))
    monkeypatch.setattr(q7, "sqlalchemy_database_url", lambda value: value)
    monkeypatch.setattr(q7, "create_engine", lambda url, **_k: eos if url == "eos" else ae)

    result = q7._database_evidence(
        {"nex-eos": "eos", "nex-ae-api": "ae"}, tenant_id="TST0",
        interaction_id="interaction", project_code="TST0D270001",
        fiscal_year=2027, period_no=2, journal_ids=("journal-a", "journal-b"),
    )

    assert all(result["checks"].values())
    assert result["counts"]["direct_source_pool"] == 2
    assert result["projection"]["posted_direct_cost"] == "165000"
    assert eos.disposed is ae.disposed is True


def test_q7_database_evidence_rejects_ambiguous_project_period(monkeypatch):
    engine = _SqlEngine(lambda _sql, _params: _SqlResult([]))
    monkeypatch.setattr(q7, "sqlalchemy_database_url", lambda value: value)
    monkeypatch.setattr(q7, "create_engine", lambda *_a, **_k: engine)

    with pytest.raises(q7.ProjectPnlLiveJourneyError, match="did not resolve"):
        q7._database_evidence(
            {"nex-eos": "eos", "nex-ae-api": "ae"}, tenant_id="TST0",
            interaction_id="interaction", project_code="TST0D270001",
            fiscal_year=2027, period_no=2, journal_ids=("journal-a", "journal-b"),
        )


def _acceptance_driver(module, monkeypatch):
    def execute(_env, *, live_hook, post_restart_hook, **_kwargs):
        values = {
            "urls": {
                "nex-oa": "unused-oa", "nex-ae-api": "unused-ae",
                "nex-wc": "unused-wc", "nex-eos": "unused-eos",
            },
            "runtime_env": {}, "runtime_dir": ROOT, "materials": {},
        }
        return {
            "status": "PASS",
            "live": live_hook(**values),
            "post_restart": post_restart_hook(**values),
        }

    monkeypatch.setattr(module.installed, "execute_canonical_platform_acceptance", execute)
    monkeypatch.setattr(module.installed, "_compose", lambda *_a, **_k: None)
    monkeypatch.setattr(module.installed, "_assert_redacted", lambda *_a, **_k: None)
    monkeypatch.setattr(module.installed, "_write_report", lambda *_a, **_k: None)


def test_m9_executes_installed_administration_restart_and_cleanup(monkeypatch):
    _acceptance_driver(m9, monkeypatch)
    monkeypatch.setattr(
        m9, "_prepare_test_database_isolation",
        lambda env: (dict(env), {"targets": [], "handles": [], "evidence": {"isolated": True}}),
    )
    monkeypatch.setattr(m9, "_drop_isolated_schemas", lambda _handles: {"zero_residue": True})
    monkeypatch.setattr(m9, "_seed_platform_administrator", lambda *_a, **_k: None)
    monkeypatch.setattr(m9, "_seed_existing_subject_credential", lambda *_a, **_k: None)
    database = {
        "checks": {
            "tenant_active": True,
            "profile_and_group_authority_present": True,
            "user_suspended": True,
            "auth_audit_present": True,
        }
    }
    monkeypatch.setattr(m9, "_database_evidence", lambda *_a, **_k: deepcopy(database))

    def browser(_env, *, phase):
        result = {}
        if phase == "platform":
            result = {
                "creation_status": 201, "replay_status": 200,
                "replay_same_tenant": True, "platform_control_visible": True,
            }
        elif phase == "tenant":
            result = {
                "user_creation_status": 201, "group_member_status": 201,
                "group_role_status": 201, "platform_menu_hidden": True,
                "platform_direct_route_denied": True, "cross_tenant_status": 403,
                "private_provider_detail_hidden": True,
            }
        elif phase == "post-restart":
            result = {"authority_restored": True, "audit_restored": True}
        return {"status": "PASS", "phase": phase, "result": result}

    monkeypatch.setattr(m9, "_run_playwright", browser)
    screen_dir = ROOT / "reports/mybee/unit-orchestration/m9"

    result = m9._execute(
        {"NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR": str(screen_dir)}, root=ROOT
    )

    assert result["status"] == "PASS"
    assert result["live"]["provider_contacted"] is False
    assert all(result["post_restart"]["checks"].values())
    assert result["zero_residue"] is True


def test_m9_database_evidence_checks_tenant_authority_suspension_and_audit(monkeypatch):
    scalars = iter((1, 1, 0, 3, 4, 4))
    engine = _SqlEngine(lambda _sql, _params: _SqlResult(scalar=next(scalars)))
    monkeypatch.setattr(m9, "create_engine", lambda *_a, **_k: engine)

    result = m9._database_evidence("unused", tenant_id="TST0", user_id="employee")

    assert all(result["checks"].values())
    assert result["schema_version"] == "mybee_w80_ca00m9_database_evidence.v1"
    assert engine.disposed is True


def test_m9_prepares_all_isolated_test_databases_and_migration_inventory(monkeypatch):
    env = {}
    identities = {}
    for service_id, _runtime_name, test_name, database, user in m9.TEST_DATABASES:
        url = f"postgresql+psycopg://{user}:password@127.0.0.1:5432/{database}"
        env[test_name] = url
        identities[m9.psycopg_database_url(url)] = (database, user)

    class _Cursor:
        def __init__(self, row=None):
            self.row = row

        def fetchone(self):
            return self.row

    class _Connection:
        def __init__(self, url):
            self.identity = identities[url]

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def execute(self, statement, _params=None):
            if str(statement) == "SELECT current_database(), current_user":
                return _Cursor(self.identity)
            return _Cursor()

    monkeypatch.setattr(m9.secrets, "token_hex", lambda _size: "abcdef123456")
    monkeypatch.setattr(m9.psycopg, "connect", lambda url, **_k: _Connection(url))
    monkeypatch.setattr(
        m9,
        "run_service_migrations",
        lambda service_id, **_k: SimpleNamespace(
            skipped=False,
            planned=(f"{service_id}-001", f"{service_id}-002"),
            applied=(f"{service_id}-001", f"{service_id}-002"),
        ),
    )

    runtime, isolation = m9._prepare_test_database_isolation(env)

    assert isolation["evidence"]["database_count"] == len(m9.TEST_DATABASES)
    assert isolation["evidence"]["migration_count"] == 2 * len(m9.TEST_DATABASES)
    assert len(isolation["handles"]) == len(m9.TEST_DATABASES)
    assert all("w80_ca00m9" in runtime[name] for _, name, *_rest in m9.TEST_DATABASES)


def test_m9_database_isolation_rejects_invalid_prefix_and_missing_identity():
    with pytest.raises(m9.InstalledAdministrationJourneyError, match="prefix"):
        m9._prepare_test_database_isolation({}, schema_prefix="bad-prefix!")
    with pytest.raises(m9.InstalledAdministrationJourneyError, match="missing"):
        m9._prepare_test_database_isolation({})


def test_m9_drops_isolated_schemas_in_reverse_without_residue(monkeypatch):
    dropped = []

    class _Cursor:
        def __init__(self, row=None):
            self.row = row

        def fetchone(self):
            return self.row

    class _Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def execute(self, statement, params=None):
            if params is None:
                dropped.append(str(statement))
                return _Cursor()
            return _Cursor((None,))

    monkeypatch.setattr(m9.psycopg, "connect", lambda *_a, **_k: _Connection())

    result = m9._drop_isolated_schemas(
        (
            {"database_url": "one", "schema_name": "schema_one"},
            {"database_url": "two", "schema_name": "schema_two"},
        )
    )

    assert result == {"zero_residue": True, "residue_count": 0}
    assert len(dropped) == 2


def test_m10_executes_tenant_project_journal_restart_and_cleanup(monkeypatch):
    _acceptance_driver(m10, monkeypatch)
    monkeypatch.setattr(m10, "_require_generation_provider_environment", lambda _env: None)
    monkeypatch.setattr(
        m10.administration, "_prepare_test_database_isolation",
        lambda env, **_values: (dict(env), {"targets": [], "handles": [], "evidence": {"isolated": True}}),
    )
    monkeypatch.setattr(m10.administration, "_drop_isolated_schemas", lambda _handles: {"zero_residue": True})
    monkeypatch.setattr(m10.administration, "_seed_platform_administrator", lambda *_a, **_k: None)
    monkeypatch.setattr(m10.administration, "_seed_existing_subject_credential", lambda *_a, **_k: None)
    monkeypatch.setattr(
        m10, "_seed_business_master",
        lambda *_a, **_k: {
            "projects": 0, "project_memberships": 0,
            "project_agents_expected": 0, "allocation_plans": 0,
        },
    )
    monkeypatch.setattr(m10, "_bind_approver_position_authority", lambda *_a, **_k: {"status": "PASS"})
    monkeypatch.setattr(m10, "_wait_for_installed_authority", lambda *_a, **_k: {"status": "PASS"})
    monkeypatch.setattr(m10, "_activate_project_business_readiness", lambda **_k: {"status": "PASS"})

    def rebind(baseline, _database_url, **_values):
        project = {
            **baseline["projects"][0],
            "project_id": "project-id", "project_code": "TST0D270001",
            "project_request_code": "TST0R270001", "status": "ACTIVE",
            "start_date": date(2027, 1, 1),
        }
        baseline["projects"] = [project]
        return project

    monkeypatch.setattr(m10, "_rebind_approved_project_identity", rebind)
    database = {
        "lineage": {"proposal": "proposal-id", "journal": "journal-id"},
        "counts": {"proposal": 1, "journal": 1},
        "checks": {"journal_posted": True, "lineage_complete": True},
    }
    monkeypatch.setattr(m10, "_database_evidence", lambda *_a, **_k: deepcopy(database))

    def browser(_env, *, phase):
        value = {"status": "PASS", "phase": phase}
        if phase == "platform":
            value["replay_same_tenant"] = True
        elif phase == "tenant-users":
            value.update(cross_tenant_status=403, sod={"requester_separated": True})
        elif phase == "project":
            value.update(project_request_code="TST0R270001", project_code="TST0D270001")
        elif phase == "journal":
            value["scenarios"] = [{"interaction_id": "interaction-id"}]
        elif phase == "post-restart":
            value.update(
                result_status="SUCCEEDED", result_surface_visible=True,
                access_history={"requester": True, "approver": True},
            )
        return value

    monkeypatch.setattr(m10, "_run_browser", browser)
    screen_dir = ROOT / "reports/mybee/unit-orchestration/m10"
    env = {
        "NEX_MYBEE_W80_CA00M10_SCREENSHOT_DIR": str(screen_dir),
        "NEX_MO_GENERATION_BASE_URL": "https://provider.invalid",
    }

    result = m10._execute(env, root=ROOT)

    assert result["status"] == "PASS"
    assert result["live"]["actual_remote_generation"] is True
    assert all(result["post_restart"]["checks"].values())
    assert result["zero_residue"] is True


def test_m10_database_evidence_admits_proposal_spend_voucher_and_journal_lineage(monkeypatch):
    envelope = "envelope-id"
    spend_hash = "sha256:" + "5" * 64
    proposal = {"proposal_id": "proposal-id", "state": "APPROVED", "approved_envelope_id": envelope}
    voucher = {
        "candidate_id": "candidate-id", "state": "POSTED", "document_envelope_id": envelope,
        "project_code": "TST0D270001", "current_revision_no": 1,
        "spend_execution_id": "spend-id", "spend_execution_hash": spend_hash,
    }
    spend = {"execution_id": "spend-id", "state": "POSTED", "envelope_id": envelope, "semantic_hash": spend_hash}
    evidence = {"evidence_id": "evidence-id", "execution_id": "spend-id", "object_ref": "s3://bucket/key", "content_sha256": "sha256:" + "6" * 64}
    journal = {"journal_id": "journal-id", "journal_no": "J-1", "candidate_id": "candidate-id", "source_document_id": envelope, "state": "POSTED"}

    def eos_dispatch(sql, _params):
        if "FROM eos_business_proposal" in sql:
            return _SqlResult([proposal])
        if "FROM eos_voucher_candidate" in sql:
            return _SqlResult([voucher])
        if "FROM eos_spend_execution" in sql:
            return _SqlResult([spend])
        if "FROM eos_spend_evidence" in sql:
            return _SqlResult([evidence])
        if "FROM eos_journal_header" in sql:
            return _SqlResult([journal])
        if "FROM eos_approval_decision" in sql:
            return _SqlResult([("business-1",), ("business-2",), ("accounting",)])
        raise AssertionError(sql)

    scalar_values = iter((1, 1))
    eos = _SqlEngine(eos_dispatch)
    ae = _SqlEngine(lambda _sql, _params: _SqlResult(scalar=next(scalar_values)))
    monkeypatch.setattr(m10, "sqlalchemy_database_url", lambda value: value)
    monkeypatch.setattr(m10, "create_engine", lambda url, **_k: eos if url == "eos" else ae)

    result = m10._database_evidence(
        {"nex-eos": "eos", "nex-ae-api": "ae"}, tenant_id="TST0",
        interaction_id="interaction-id", expected_project_code="TST0D270001",
    )

    assert all(result["checks"].values())
    assert result["decision_principal_count"] == 3
    assert result["lineage"]["journal_id"] == "journal-id"
    assert eos.disposed is ae.disposed is True


def test_m10_runtime_and_posting_diagnostics_are_bounded_and_non_blocking(monkeypatch):
    ae_rows = iter(
        (
            [("IA", "step-1", "FAILED", "error")],
            [("IA", "step-1", "FAILED", "error", "code", "UNKNOWN", "FAILED")],
            [("IA", "FAILED")],
        )
    )
    ae = _SqlEngine(lambda _sql, _params: _SqlResult(next(ae_rows)))
    monkeypatch.setattr(m10, "sqlalchemy_database_url", lambda value: value)
    monkeypatch.setattr(m10, "create_engine", lambda *_a, **_k: ae)

    summary = m10._runtime_step_result_failure_summary("ae", tenant_id="TST0")

    assert "steps=IA:step-1:FAILED:error" in summary
    assert "agent_results=IA:FAILED" in summary
    assert ae.disposed is True

    def eos_dispatch(sql, _params):
        if "FROM eos_business_operation" in sql:
            return _SqlResult([("FINANCE.JOURNAL.POST", "UNKNOWN")])
        if "FROM eos_voucher_candidate" in sql:
            return _SqlResult([("RETURNED_FOR_CORRECTION",)])
        if "COUNT(*) FROM eos_journal_header" in sql:
            return _SqlResult(scalar=0)
        raise AssertionError(sql)

    eos = _SqlEngine(eos_dispatch)
    monkeypatch.setattr(m10, "create_engine", lambda *_a, **_k: eos)

    posting = m10._eos_posting_failure_summary("eos", tenant_id="TST0")

    assert "operations=FINANCE.JOURNAL.POST:UNKNOWN" in posting
    assert "candidate=RETURNED_FOR_CORRECTION" in posting
    assert posting.endswith("journals=0")

    class _BrokenEngine:
        def connect(self):
            raise RuntimeError("database unavailable")

        def dispose(self):
            pass

    monkeypatch.setattr(m10, "create_engine", lambda *_a, **_k: _BrokenEngine())
    assert m10._runtime_step_result_failure_summary("ae", tenant_id="TST0") == "unavailable"
    assert m10._eos_posting_failure_summary("eos", tenant_id="TST0") == "unavailable"


def test_m10_project_agent_binding_and_signed_service_token_are_strict(monkeypatch):
    engine = _SqlEngine(
        lambda sql, _params: _SqlResult(
            [{
                "agent_id": "agent-id", "profile_policy_hash": "sha256:" + "7" * 64,
                "last_event_payload_hash": "sha256:" + "8" * 64,
            }]
        ) if "FROM ae_project_agent_sync" in sql else (_ for _ in ()).throw(AssertionError(sql))
    )
    monkeypatch.setattr(m10, "sqlalchemy_database_url", lambda value: value)
    monkeypatch.setattr(m10, "create_engine", lambda *_a, **_k: engine)

    binding = m10._project_agent_binding("ae", tenant_id="TST0", project_id="project-id")

    assert binding["agent_id"] == "agent-id"
    assert engine.disposed is True

    material = SimpleNamespace(credential_id="credential", client_secret="secret")
    monkeypatch.setattr(
        m10.installed, "_https_json",
        lambda *_a, **_k: (200, {"access_token": "signed-token"}),
    )
    assert m10._issue_eos_service_token(
        runtime_dir=ROOT, materials={"nex-ae-api": material}
    ) == "signed-token"

    monkeypatch.setattr(m10.installed, "_https_json", lambda *_a, **_k: (503, {}))
    with pytest.raises(m10.TenantToJournalJourneyError, match="token exchange"):
        m10._issue_eos_service_token(
            runtime_dir=ROOT, materials={"nex-ae-api": material}
        )


def test_m10_generation_configuration_and_diagnostic_rows_fail_closed():
    with pytest.raises(m10.TenantToJournalJourneyError, match="VLLM_API_KEY"):
        m10._require_generation_provider_environment({})
    m10._require_generation_provider_environment({"NEX_MO_VLLM_API_KEY": "protected"})
    assert m10._bounded_diagnostic_rows(()) == "none"


def _q8_predecessor(screenshot_count: int):
    return {
        "status": "PASS", "actual_compose": True, "actual_openbao": True,
        "actual_playwright": True, "actual_postgres": True, "actual_rustfs": True,
        "actual_test_postgres": True, "release_set_digest": "sha256:" + "a" * 64,
        "ae_runtime_image_id": "sha256:" + "b" * 64,
        "screenshot_count": screenshot_count, "zero_residue": True,
        "pre_activation_queue_counts": {"ae": 0, "wc": 0},
        "post_restart_queue_counts": {"ae": 0, "wc": 0},
        "database_isolation": {"migration_count": 234, "cleanup": {"residue_count": 0, "zero_residue": True}},
        "post_restart_acceptance": {"status": "PASS"},
        "extended_acceptance": {
            "checks": {name: True for name in q8._REQUIRED_LIVE_CHECKS},
            "provider_model_revision": q8.CANONICAL_GENERATION_BINDING.model_revision,
            "secret_included": False, "contact_values_included": False,
            "raw_prompt_included": False,
        },
        "secret_included": False, "contact_values_included": False,
        "raw_prompt_included": False, "token_value_included": False,
    }


def test_q8_executes_operational_evidence_checkpoint_and_report(monkeypatch, tmp_path):
    screen_dir = tmp_path / "screens"
    screen_dir.mkdir()
    (screen_dir / "01.png").write_bytes(b"protected-screen")
    predecessor = _q8_predecessor(1)
    store = q8.ProductLiveJourneyCheckpointStore(
        tmp_path / "checkpoints", run_id="q8-unit",
        scenario_manifest_hash="sha256:" + "c" * 64,
    )
    for index, stage in enumerate(q8.CANONICAL_STAGES[:-1], start=1):
        started = store.begin_stage(
            stage, stage_semantics={"sequence": index}, tenant_id="TST0",
            actor_aliases=("requester",),
        )
        store.complete_stage(
            stage, stage_semantic_hash=started["stage_semantic_hash"],
            terminal_status="PASSED",
        )
    monkeypatch.setattr(q8, "admit_live_profile", lambda *_a, **_k: _admitted())
    monkeypatch.setattr(q8, "ProductLiveJourneyCheckpointStore", lambda *_a, **_k: store)
    monkeypatch.setattr(q8.q7a, "run_project_pnl", lambda *_a, **_k: deepcopy(predecessor))
    monkeypatch.setattr(q8.q7a, "SCREENSHOT_DIR", screen_dir)
    monkeypatch.setattr(q8, "_source_revision", lambda _root: "d" * 40)
    monkeypatch.setattr(
        q8,
        "_run_resilience_matrix",
        lambda *_a, **_k: {
            "status": "PASS",
            "actual_postgres": True,
            "source_revision": "d" * 40,
            "checks": {"bounded_resilience": True},
            "receipt_hash": "sha256:" + "e" * 64,
        },
    )
    reports = []
    monkeypatch.setattr(q8.installed, "_write_report", lambda path, value: reports.append((path, value)))

    result = q8.run_operational_closure(
        {
            q8.EXECUTION_ENV: "1", q8.CHECKPOINT_ROOT_ENV: str(tmp_path),
            q8.RUN_ID_ENV: "q8-unit",
        },
        execute=True,
        root=ROOT,
    )

    assert result["status"] == "PASS"
    assert result["checkpoint"]["terminal_status"] == "PASSED"
    assert result["screen_manifest_hash"].startswith("sha256:")
    assert len(reports) == 3


def test_q8_records_missing_identity_and_failed_predecessor_as_protected_failures(monkeypatch, tmp_path):
    reports = []
    monkeypatch.setattr(q8.installed, "_write_report", lambda path, value: reports.append((path, value)))
    monkeypatch.setattr(q8, "admit_live_profile", lambda *_a, **_k: _admitted())

    missing = q8.run_operational_closure(
        {q8.EXECUTION_ENV: "1"}, execute=True, root=ROOT
    )

    assert missing["status"] == "FAIL"
    assert "checkpoint root" in missing["issues"][0]

    monkeypatch.setattr(
        q8.q7a, "run_project_pnl",
        lambda *_a, **_k: {"status": "FAIL", "issues": ["bounded failure"]},
    )
    failed = q8.run_operational_closure(
        {
            q8.EXECUTION_ENV: "1", q8.CHECKPOINT_ROOT_ENV: str(tmp_path),
            q8.RUN_ID_ENV: "failed-predecessor",
        },
        execute=True,
        root=ROOT,
    )

    assert failed["status"] == "FAIL"
    assert "predecessor did not pass" in failed["issues"][0]
    assert len(reports) == 2


def test_q8_screen_manifest_rejects_empty_capture(tmp_path):
    directory = tmp_path / "screens"
    directory.mkdir()
    (directory / "empty.png").write_bytes(b"")

    with pytest.raises(q8.OperationalClosureError, match="empty screenshot"):
        q8._build_screen_manifest(directory, expected_count=1)


@pytest.mark.parametrize(
    "mutate, message",
    (
        (lambda value: value.update(schema_version="wrong"), "schema drifted"),
        (lambda value: value.update(projects=[]), "two Projects"),
        (lambda value: value["projects"][0].update(allocation_ratio="0.100000000000"), "sum to one"),
        (lambda value: value["projects"][1].update(project_code=value["projects"][0]["project_code"]), "distinct"),
        (lambda value: value.update(principals={}), "three separated principals"),
        (lambda value: value["principals"]["accounting_approver"].update(subject_id=""), "non-empty and distinct"),
    ),
)
def test_m1_acceptance_baseline_fails_closed_for_contract_drift(tmp_path, mutate, message):
    value = support.load_acceptance_baseline()
    mutate(value)
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps(value), encoding="utf-8")

    with pytest.raises(support.M1ProductAcceptanceSupportError, match=message):
        support.load_acceptance_baseline(path)


def test_m1_acceptance_baseline_rejects_unreadable_json(tmp_path):
    path = tmp_path / "baseline.json"
    path.write_text("{", encoding="utf-8")

    with pytest.raises(support.M1ProductAcceptanceSupportError, match="unreadable"):
        support.load_acceptance_baseline(path)


def test_m1_acceptance_seed_wrapper_disposes_authority_engines(monkeypatch):
    baseline = support.load_acceptance_baseline()
    engines = []

    def engine(_url, **_values):
        value = _SqlEngine(lambda _sql, _params: _SqlResult())
        engines.append(value)
        return value

    calls = []
    monkeypatch.setattr(support, "create_engine", engine)
    monkeypatch.setattr(support, "_seed_oa", lambda *_a, **_k: calls.append("oa"))
    monkeypatch.setattr(support, "_seed_eos", lambda *_a, **_k: {"projects": 2})

    result = support.seed_acceptance_authority(
        {"nex-oa": "oa", "nex-eos": "eos"}, requester_password="r",
        business_approver_password="b", accounting_approver_password="a",
        baseline=baseline, business_approver_position_types=("TEAM_LEAD",),
    )

    assert result["authority_records"] == {"projects": 2}
    assert result["post_request_business_mutations"] == 0
    assert calls == ["oa"]
    assert all(value.disposed for value in engines)


def test_m1_acceptance_three_tier_approval_matrix_uses_admitted_roles(monkeypatch):
    baseline = support.load_acceptance_baseline()
    roles = list(support.W80_CA00G7_BUSINESS_POSITION_TYPES)
    engines = []
    projections = []

    class _Memberships:
        def __init__(self, *_a, **_k):
            pass

        def get_membership(self, **_values):
            return {"membership": {"roles": roles}}

    class _Policies:
        def __init__(self, _factory):
            pass

        def create_policy(self, value):
            projection = {"policy_key": value.policy_key, "stages": value.stages}
            projections.append(projection)
            return projection

    def create_engine(_url, **_values):
        engine = _SqlEngine(lambda _sql, _params: _SqlResult())
        engines.append(engine)
        return engine

    monkeypatch.setattr(support, "create_engine", create_engine)
    monkeypatch.setattr(support, "sessionmaker", lambda *_a, **_k: object())
    monkeypatch.setattr(support, "SqlAlchemyOaSubjectRegistry", lambda _factory: object())
    monkeypatch.setattr(support, "SqlAlchemyOaTenantMembershipRegistry", _Memberships)
    monkeypatch.setattr(support, "SqlAlchemyEosApprovalPolicyRepository", _Policies)

    result = support.seed_w80_ca00g7_approval_matrix(
        {"nex-oa": "oa", "nex-eos": "eos"}, baseline=baseline
    )

    assert result["policy_count"] == 3
    assert result["stage_counts"] == [1, 2, 3]
    assert len(projections) == 3
    assert all(engine.disposed for engine in engines)


def test_m1_acceptance_approval_matrix_rejects_missing_role(monkeypatch):
    baseline = support.load_acceptance_baseline()
    engines = []

    class _Memberships:
        def __init__(self, *_a, **_k):
            pass

        def get_membership(self, **_values):
            return {"membership": {"roles": []}}

    def create_engine(_url, **_values):
        engine = _SqlEngine(lambda _sql, _params: _SqlResult())
        engines.append(engine)
        return engine

    monkeypatch.setattr(support, "create_engine", create_engine)
    monkeypatch.setattr(support, "sessionmaker", lambda *_a, **_k: object())
    monkeypatch.setattr(support, "SqlAlchemyOaSubjectRegistry", lambda _factory: object())
    monkeypatch.setattr(support, "SqlAlchemyOaTenantMembershipRegistry", _Memberships)

    with pytest.raises(support.M1ProductAcceptanceSupportError, match="role admission"):
        support.seed_w80_ca00g7_approval_matrix(
            {"nex-oa": "oa", "nex-eos": "eos"}, baseline=baseline
        )

    assert all(engine.disposed for engine in engines)


def test_m1_membership_role_projection_is_strict():
    assert support._membership_roles(None) == set()
    assert support._membership_roles({}) == set()
    assert support._membership_roles({"membership": {"roles": "employee"}}) == set()
    assert support._membership_roles(
        {"membership": {"roles": ["TEAM_LEAD", "CEO"]}}
    ) == {"TEAM_LEAD", "CEO"}


def test_m1_installed_authority_waits_for_all_three_sors(monkeypatch):
    values = {"eos": 0, "ae": 2, "oa": 2}
    engines = {}

    def make_engine(url, **_values):
        key = url
        engine = _SqlEngine(lambda _sql, _params: _SqlResult(scalar=values[key]))
        engines[key] = engine
        return engine

    monkeypatch.setattr(support, "create_engine", make_engine)

    result = support.wait_for_installed_authority(
        {"nex-oa": "oa", "nex-ae-api": "ae", "nex-eos": "eos"},
        tenant_id="TST0", expected_project_count=2, timeout_seconds=1,
    )

    assert result == {"pending_outbox": 0, "project_agents": 2, "entitlement_events": 2}
    assert all(engine.disposed for engine in engines.values())


def test_m1_installed_authority_timeout_is_typed_and_disposes(monkeypatch):
    engines = []

    def make_engine(_url, **_values):
        engine = _SqlEngine(lambda _sql, _params: _SqlResult(scalar=1))
        engines.append(engine)
        return engine

    ticks = iter((0.0, 0.1, 2.0))
    monkeypatch.setattr(support, "create_engine", make_engine)
    monkeypatch.setattr(support.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(support.time, "sleep", lambda _seconds: None)

    with pytest.raises(support.M1ProductAcceptanceSupportError, match="timed out"):
        support.wait_for_installed_authority(
            {"nex-oa": "oa", "nex-ae-api": "ae", "nex-eos": "eos"},
            tenant_id="TST0", expected_project_count=2, timeout_seconds=1,
        )

    assert all(engine.disposed for engine in engines)


def test_m1_approval_authority_id_rejects_unknown_kind():
    with pytest.raises(support.M1ProductAcceptanceSupportError, match="not registered"):
        support._approval_org_unit_id("UNKNOWN")
    assert support._project_agent_id("TST0", "project-id") == support._project_agent_id(
        "TST0", "project-id"
    )


@pytest.mark.parametrize(
    "module,error_type,phase",
    (
        (q1, q1.ProductProvisioningJourneyError, "verify"),
        (q2, q2.ProjectReentryJourneyError, "project"),
        (q3, q3.ProposalReentryJourneyError, "proposal"),
        (q4, q4.ThreeStageApprovalJourneyError, "approval"),
        (m9, m9.InstalledAdministrationJourneyError, "tenant"),
        (m10, m10.TenantToJournalJourneyError, "journal"),
    ),
)
def test_phase_browser_subprocess_contract_accepts_pass_and_rejects_malformed(
    monkeypatch, module, error_type, phase
):
    runner = module._run_playwright if module is m9 else module._run_browser
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(
            stdout=json.dumps({"status": "PASS", "phase": phase}) + "\n",
            stderr="", returncode=0,
        ),
    )
    assert runner({}, phase=phase)["status"] == "PASS"

    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(stdout="not-json\n", stderr="bounded", returncode=1),
    )
    with pytest.raises(error_type):
        runner({}, phase=phase)

    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(
            stdout=json.dumps({"status": "FAIL", "failure_code": "DENIED"}) + "\n",
            stderr="bounded", returncode=1,
        ),
    )
    with pytest.raises(error_type):
        runner({}, phase=phase)


@pytest.mark.parametrize(
    "module,error_type",
    (
        (q5, q5.DinnerVoucherJourneyError),
        (q6, q6.TaxiVoucherJourneyError),
        (q7, q7.ProjectPnlLiveJourneyError),
    ),
)
def test_unphased_browser_subprocess_contract_is_fail_closed(monkeypatch, module, error_type):
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(
            stdout=json.dumps({"status": "PASS"}) + "\n", stderr="", returncode=0,
        ),
    )
    assert module._run_browser({})["status"] == "PASS"

    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(stdout="\n", stderr="bounded", returncode=1),
    )
    with pytest.raises(error_type):
        module._run_browser({})

    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(
            stdout=json.dumps({"status": "FAIL"}) + "\n", stderr="bounded", returncode=1,
        ),
    )
    with pytest.raises(error_type):
        module._run_browser({})


def test_q6_browser_failure_names_failed_acceptance_checks(monkeypatch):
    monkeypatch.setattr(
        q6.subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(
            stdout=json.dumps(
                {
                    "status": "FAIL",
                    "checks": {
                        "terminal_succeeded": True,
                        "accounting_domains_sequential": False,
                    },
                }
            )
            + "\n",
            stderr="",
            returncode=1,
        ),
    )

    with pytest.raises(
        q6.TaxiVoucherJourneyError,
        match="checks=accounting_domains_sequential",
    ):
        q6._run_browser({})


def test_m9_platform_and_existing_subject_seed_use_product_registries(monkeypatch):
    engine = _SqlEngine(lambda _sql, _params: _SqlResult())
    calls = []

    class _Credentials:
        def __init__(self, _factory, **_kwargs):
            pass

        def ensure_credential(self, value):
            calls.append(("credential", value["subject_id"]))

    class _Memberships:
        def __init__(self, _factory, **_kwargs):
            pass

        def ensure_membership(self, value):
            calls.append(("membership", value["subject_id"]))

    class _Service:
        def __init__(self, _repository):
            pass

        def bootstrap_platform_admin(self, command, *, context):
            calls.append(("bootstrap", command["subject_id"], context["bootstrap_authorized"]))

    monkeypatch.setattr(m9, "create_engine", lambda *_a, **_k: engine)
    monkeypatch.setattr(m9, "sessionmaker", lambda *_a, **_k: object())
    monkeypatch.setattr(m9, "SqlAlchemyOaSubjectRegistry", lambda _factory: object())
    monkeypatch.setattr(m9, "SqlAlchemyOaCredentialRegistry", _Credentials)
    monkeypatch.setattr(m9, "SqlAlchemyOaTenantMembershipRegistry", _Memberships)
    monkeypatch.setattr(m9, "SqlAlchemyOaTenantAdministrationRepository", lambda _factory: object())
    monkeypatch.setattr(m9, "OaTenantAdministrationService", _Service)

    m9._seed_platform_administrator(
        "oa", tenant_id="platform-home", subject_id="platform-admin",
        employee_id="platform-admin", password="protected",
    )
    m9._seed_existing_subject_credential(
        "oa", tenant_id="TST0", subject_id="employee",
        employee_id="employee", password="protected", display_name="Employee",
    )

    assert calls == [
        ("credential", "platform-admin"),
        ("membership", "platform-admin"),
        ("bootstrap", "platform-admin", True),
        ("credential", "employee"),
    ]
    assert engine.disposed is True


def test_q2_approved_project_authority_requires_complete_active_binding(monkeypatch):
    row = {
        "project_id": "project-id", "project_code": "TST0D270001",
        "project_request_code": "TST0R270001", "status": "ACTIVE",
        "start_date": date(2027, 1, 1), "project_manager_subject_id": "manager",
        "approval_evidence_hash": "sha256:" + "9" * 64,
    }
    engine = _SqlEngine(lambda _sql, _params: _SqlResult([row]))
    monkeypatch.setattr(q2, "sqlalchemy_database_url", lambda value: value)
    monkeypatch.setattr(q2, "create_engine", lambda *_a, **_k: engine)

    assert q2._approved_project_authority(
        "eos", tenant_id="TST0", project_request_code="TST0R270001"
    )["project_id"] == "project-id"

    missing = _SqlEngine(lambda _sql, _params: _SqlResult([]))
    monkeypatch.setattr(q2, "create_engine", lambda *_a, **_k: missing)
    with pytest.raises(q2.ProjectReentryJourneyError, match="incomplete"):
        q2._approved_project_authority(
            "eos", tenant_id="TST0", project_request_code="missing"
        )


def test_q1_signed_service_token_and_credential_activation_are_exactly_replayable(monkeypatch):
    material = SimpleNamespace(credential_id="credential", client_secret="secret")
    monkeypatch.setattr(
        q1.installed, "_https_json",
        lambda *_a, **_k: (200, {"access_token": "signed-token"}),
    )
    assert q1._issue_service_token(
        runtime_dir=ROOT, materials={"nex-ae-api": material}, audience="nex-oa"
    ) == "signed-token"

    response = {
        "response_schema_version": "oa_credential_activation.v1",
        "operation": "OA.CREDENTIAL.ACTIVATE", "command_id": "command",
        "tenant_id": "TST0", "subject_id": "employee", "employee_id": "employee",
        "credential_id": "credential", "credential_status": "ACTIVE",
        "bootstrap_ref_hash": "sha256:" + "1" * 64,
        "secret_included": False, "replay": False,
    }
    monkeypatch.setattr(q1.installed, "_https_json", lambda *_a, **_k: (200, dict(response)))

    result = q1._activate_credential(
        runtime_dir=ROOT, token="signed-token", tenant_id="TST0",
        actor_subject_id="admin", subject_id="employee", employee_id="employee",
        profile_id="profile", actor_alias="employee", password="protected",
    )

    assert result["credential_status"] == "ACTIVE"
    assert result["replay"] is True

    monkeypatch.setattr(q1.installed, "_https_json", lambda *_a, **_k: (503, {}))
    with pytest.raises(q1.ProductProvisioningJourneyError, match="token exchange"):
        q1._issue_service_token(
            runtime_dir=ROOT, materials={"nex-ae-api": material}, audience="nex-oa"
        )


def test_q7_numbers_screenshot_evidence_and_rewrites_nested_references(tmp_path):
    first = tmp_path / "01-platform-created.png"
    second = tmp_path / "mybee-result.png"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    os.utime(first, ns=(1_000_000_000, 1_000_000_000))
    os.utime(second, ns=(2_000_000_000, 2_000_000_000))

    references = q7._number_screenshot_evidence(tmp_path)

    assert sorted(path.name for path in tmp_path.glob("*.png")) == [
        "001_platform-created.png",
        "002_mybee-result.png",
    ]
    rewritten = q7._rewrite_screenshot_references(
        {
            "absolute": str(first),
            "relative": "reports/screens/01-platform-created.png",
            "nested": ["mybee-result.png"],
        },
        references,
    )
    assert rewritten == {
        "absolute": str(tmp_path / "001_platform-created.png"),
        "relative": "reports/screens/001_platform-created.png",
        "nested": ["002_mybee-result.png"],
    }

    q7._number_screenshot_evidence(tmp_path)

    assert sorted(path.name for path in tmp_path.glob("*.png")) == [
        "001_platform-created.png",
        "002_mybee-result.png",
    ]
    assert q7._numbered_screenshot_name(
        1, "001_001_001_platform-created.png"
    ) == "001_platform-created.png"
    assert q7._numbered_screenshot_name(
        2, "13a-terminal-result.png"
    ) == "002_terminal-result.png"
