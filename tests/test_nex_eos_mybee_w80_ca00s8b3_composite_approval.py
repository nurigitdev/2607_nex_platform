from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from nex_eos import (
    EOS_LEGAL_ENTITY_TABLE,
    EOS_METADATA,
    EOS_NVT_PROJECT_TABLE,
    EOS_PROJECT_TABLE,
    ApprovalPolicyInput,
    ApprovalPolicySelection,
    ApprovalPolicyStageInput,
    EosApprovalPolicyError,
    EosProjectApplicationApprovalError,
    EosProjectApplicationApprovalService,
    ProjectApplicationDraft,
    SqlAlchemyEosApprovalPolicyRepository,
    SqlAlchemyEosProjectApplicationRepository,
)
from nex_eos import approval_policies as approval_policy_module
from nex_eos import project_application_approvals as approval_module
from nex_eos.project_budget_intents import (
    EosProjectBudgetIntentError,
    authority_bind_project_budget_intent,
    normalize_project_budget_expert_advisory,
    normalize_project_budget_intent,
    project_budget_expert_advisory_hash,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from run_migrations import load_migrations
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "VO00"
COMPANY = "31000000-0000-4000-8000-000000000001"
NVT = "31000000-0000-4000-8000-000000000002"
APPLICATION = "31000000-0000-4000-8000-000000000003"
POLICY = "31000000-0000-4000-8000-000000000004"
APPLICANT = "employee"
MANAGER = "project-manager"
TEAM_LEAD = "team-lead"
FINANCE = "finance-approver-1"
NOW = datetime(2027, 1, 2, 9, tzinfo=UTC)


class AuthorizationSource:
    def __init__(self) -> None:
        self.finance_scopes = ["approval:decide", "finance:budget:approve"]

    def effective_authorization(self, *, tenant_id, subject_id):
        scopes = {
            APPLICANT: ["project:application:request-approval"],
            MANAGER: [],
            TEAM_LEAD: ["approval:decide"],
            FINANCE: self.finance_scopes,
        }[subject_id]
        return {
            "active": True,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": scopes,
            "roles": ["finance_approver"] if subject_id == FINANCE else [],
            "revision_hash": "sha256:" + "a" * 64,
            "decision_ref": f"oa-authz:{subject_id}",
        }


class WcClient:
    def __init__(self) -> None:
        self.items: dict[str, dict] = {}

    def create_or_get(self, item):
        existing = self.items.setdefault(item["approval_work_item_id"], dict(item))
        return {"work_item": dict(existing), "created": existing == item}


class ApproverResolver:
    def resolve_project_committee_stage(
        self,
        *,
        tenant_id,
        scope_subject_id,
        requester_subject_id,
        position_type,
        stage_order,
        stage_count,
    ):
        assert position_type == "TEAM_LEAD"
        namespace = uuid.UUID(APPLICATION)
        semantic = {
            "schema_version": "eos_project_committee_stage_resolution_binding.v1",
            "tenant_id": tenant_id,
            "scope_subject_id": scope_subject_id,
            "requester_subject_id": requester_subject_id,
            "position_type": position_type,
            "stage_order": stage_order,
            "stage_count": stage_count,
            "principal_ref": {"type": "oa.user", "id": TEAM_LEAD},
            "org_unit_ref": {
                "type": "eos.org_unit",
                "id": str(uuid.uuid5(namespace, "org")),
            },
            "org_unit_version": 1,
            "position_ref": {
                "type": "eos.position",
                "id": str(uuid.uuid5(namespace, "position")),
            },
            "position_assignment_ref": {
                "type": "eos.position_assignment",
                "id": str(uuid.uuid5(namespace, "assignment")),
            },
            "position_assignment_version": 1,
            "scope_membership_ref": {
                "type": "eos.org_membership",
                "id": str(uuid.uuid5(namespace, "membership")),
            },
            "scope_membership_version": 1,
            "ancestry_depth": 0,
        }
        digest = semantic_sha256_hash_ref(semantic)
        return {
            **semantic,
            "schema_version": "eos_project_committee_stage_resolution.v1",
            "resolution_ref": (
                "eos.project-committee-resolution:"
                + digest.removeprefix("sha256:")
            ),
            "resolution_hash": digest,
            "resolved_at": NOW.isoformat(),
            "security_authorization": False,
        }


def _budget_intent():
    return normalize_project_budget_intent(
        {
            "schema_version": "eos_project_budget_intent.v1",
            "mode": "ACCOUNT_DETAILED",
            "context_kind": "ANNUAL_MOTHER",
            "requested_posting_policy": "CHILD_ONLY",
            "fiscal_year": 2027,
            "effective_from": "2027-01-01",
            "effective_until": "2027-12-31",
            "rationale": "Annual operating plan",
            "rough": None,
            "account_lines": [
                {
                    "line_no": 1,
                    "account_code": "8110",
                    "currency": "KRW",
                    "amount": "1000000.0000",
                    "partition_intent": "UNALLOCATED_POOL",
                    "effective_from": "2027-01-01",
                    "effective_until": "2027-12-31",
                    "rationale": "External labor",
                }
            ],
        }
    )


def _runtime(*, include_finance_stage=True, expert_policy="OPTIONAL"):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with sessions.begin() as session:
        session.execute(
            EOS_LEGAL_ENTITY_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY,
                company_code="VO00",
                name="VO00 Company",
                functional_currency="KRW",
                presentation_currency="KRW",
                business_timezone="Asia/Seoul",
                status="ACTIVE",
                effective_from=date(2026, 1, 1),
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.execute(
            EOS_NVT_PROJECT_TABLE.insert().values(
                tenant_id=TENANT,
                nvt_project_id=NVT,
                nvt_project_code="DEFAULT",
                name="Default NVT",
                status="ACTIVE",
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
    stages = [ApprovalPolicyStageInput("TEAM_LEAD")]
    if include_finance_stage:
        stages.append(
            ApprovalPolicyStageInput(
                "GROUP_LEAD",
                routing_mode="AUTHORITY_ROLE",
                authority_role="finance_approver",
            )
        )
    SqlAlchemyEosApprovalPolicyRepository(sessions).create_policy(
        ApprovalPolicyInput(
            tenant_id=TENANT,
            approval_policy_id=POLICY,
            policy_key="PROJECT_INITIAL_BUDGET",
            name="Project and initial Budget",
            approval_domain="BUSINESS_FORMAL",
            effective_from=NOW - timedelta(days=1),
            stages=tuple(stages),
            transaction_type="PROJECT_APPLICATION",
        )
    )
    applications = SqlAlchemyEosProjectApplicationRepository(sessions)
    intent = _budget_intent()
    created = applications.create_draft(
        ProjectApplicationDraft(
            tenant_id=TENANT,
            application_id=APPLICATION,
            purpose_type="D",
            applicant_subject_id=APPLICANT,
            name="Composite Budget Project",
            project_owner_subject_id=APPLICANT,
            project_manager_subject_id=MANAGER,
            nvt_project_id=NVT,
            company_id=COMPANY,
            start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31),
            budget_intent=intent,
            budget_authority_context={
                "schema_version": "eos_project_budget_authority_context.v1",
                "context_kind": "ANNUAL_MOTHER",
                "fiscal_year": 2027,
                "budget_book_status": "PENDING_INITIAL_BOOK",
                "book_version": None,
                "mother_project_code": None,
                "posting_policy": None,
            },
        ),
        issued_at=NOW,
    )
    submitted = applications.submit(
        tenant_id=TENANT,
        project_request_code=created["project_request_code"],
        expected_version=1,
        actor_subject_id=APPLICANT,
    )
    authorization = AuthorizationSource()
    wc = WcClient()
    service = EosProjectApplicationApprovalService(
        session_factory=sessions,
        authorization_source=authorization,
        wc_client=wc,
        approver_resolver=ApproverResolver(),
        project_agent_profile_policy_ref="policy:project-agent:v1",
        expert_advisory_policy=expert_policy,
        clock=lambda: NOW,
    )
    return engine, sessions, submitted, authorization, wc, service, intent


def _delivery(item, *, principal, decision, suffix):
    decided_at = (NOW + timedelta(minutes=suffix)).isoformat()
    decision_id = str(uuid.uuid5(uuid.UUID(APPLICATION), f"decision-{suffix}"))
    terminal = {
        **item,
        "state": "APPROVED" if decision == "APPROVE" else "REJECTED",
        "version": item["version"] + 1,
    }
    return {
        "schema_version": "wc_approval_delivery.v1",
        "outbox_id": str(uuid.uuid5(uuid.UUID(APPLICATION), f"outbox-{suffix}")),
        "work_item": terminal,
        "decision": {
            "schema_version": "wc_approval_decision.v1",
            "tenant_id": TENANT,
            "decision_id": decision_id,
            "approval_work_item_id": item["approval_work_item_id"],
            "decision": decision,
            "decided_by": principal,
            "decision_comment": "review decision",
            "decision_version": 1,
            "authorized_by_oa": True,
            "oa_decision_ref": f"oa-wc:{principal}",
            "authorization_revision_hash": "sha256:" + "b" * 64,
            "authorization_checked_at": decided_at,
            "decided_at": decided_at,
        },
        "event": {
            "schema_version": "wc_approval_event.v1",
            "tenant_id": TENANT,
            "event_id": str(uuid.uuid5(uuid.UUID(APPLICATION), f"event-{suffix}")),
            "event_type": "BUSINESS_FORMAL_APPROVAL_DECIDED",
            "approval_work_item_id": item["approval_work_item_id"],
            "decision_id": decision_id,
            "approval_domain": "BUSINESS_FORMAL",
            "decision": decision,
            "decided_by": principal,
            "oa_decision_ref": f"oa-wc:{principal}",
            "occurred_at": decided_at,
            "correlation_id": f"correlation-{suffix}",
            "causation_id": f"causation-{suffix}",
        },
    }


def _advisory(submitted, intent):
    value = {
        "schema_version": "eos_project_budget_expert_advisory.v1",
        "evidence_ref": "expert-advisory:project-budget:1",
        "application_revision_hash": submitted["request_hash"],
        "budget_intent_hash": intent["intent_hash"],
        "recommendation": "SUPPORT",
        "summary": "Account mix and requested ceiling are supportable.",
        "generated_by_agent_ref": "agent:budget-expert",
        "created_at": (NOW - timedelta(minutes=5)).isoformat(),
        "expires_at": (NOW + timedelta(hours=1)).isoformat(),
    }
    return {**value, "evidence_hash": project_budget_expert_advisory_hash(value)}


def test_composite_case_advances_from_direct_committee_to_finance_role_pool():
    engine, sessions, submitted, _auth, _wc, service, _intent = _runtime()
    try:
        requested = service.request_approval(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            approval_policy_id=POLICY,
            expected_version=submitted["version"],
            requester_subject_id=APPLICANT,
        )
        first = requested["wc_publication"]["work_item"]
        assert first["target_approver_ref"] == TEAM_LEAD
        assert "routing_mode" not in first

        malformed = _delivery(
            first, principal=TEAM_LEAD, decision="APPROVE", suffix=99
        )
        malformed["work_item"]["source_ref"] = "eos.project-application:tampered"
        with pytest.raises(
            EosProjectApplicationApprovalError,
            match="work item source_ref differs",
        ):
            service.ingest_wc_delivery(malformed)

        advanced = service.ingest_wc_delivery(
            _delivery(first, principal=TEAM_LEAD, decision="APPROVE", suffix=1)
        )
        finance_item = advanced["wc_publication"]["work_item"]
        assert finance_item["routing_mode"] == "AUTHORITY_ROLE_POOL"
        assert finance_item["required_authority_role_ref"] == "finance_approver"
        assert finance_item["target_approver_ref"] is None
        assert finance_item["requester_subject_ref"] == APPLICANT

        rejected = service.ingest_wc_delivery(
            _delivery(finance_item, principal=FINANCE, decision="REJECT", suffix=2)
        )
        assert rejected["approval_state"] == "REJECTED"
        with sessions() as session:
            assert session.scalar(select(func.count()).select_from(EOS_PROJECT_TABLE)) == 0
    finally:
        engine.dispose()


def test_positive_budget_fails_closed_without_finance_stage():
    engine, _sessions, submitted, _auth, _wc, service, _intent = _runtime(
        include_finance_stage=False
    )
    try:
        with pytest.raises(
            EosProjectApplicationApprovalError,
            match="exactly one finance authority stage",
        ):
            service.request_approval(
                tenant_id=TENANT,
                project_request_code=submitted["project_request_code"],
                approval_policy_id=POLICY,
                expected_version=submitted["version"],
                requester_subject_id=APPLICANT,
            )
    finally:
        engine.dispose()


def test_positive_budget_final_approval_waits_for_atomic_budget_finalizer():
    engine, _sessions, submitted, _auth, _wc, service, _intent = _runtime()
    try:
        first = service.request_approval(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            approval_policy_id=POLICY,
            expected_version=submitted["version"],
            requester_subject_id=APPLICANT,
        )["wc_publication"]["work_item"]
        finance = service.ingest_wc_delivery(
            _delivery(first, principal=TEAM_LEAD, decision="APPROVE", suffix=1)
        )["wc_publication"]["work_item"]
        with pytest.raises(
            EosProjectApplicationApprovalError,
            match="composite finalizer is not activated",
        ):
            service.ingest_wc_delivery(
                _delivery(finance, principal=FINANCE, decision="APPROVE", suffix=2)
            )
    finally:
        engine.dispose()


def test_required_advisory_is_hash_bound_and_never_replaces_human_stage():
    engine, _sessions, submitted, _auth, _wc, service, intent = _runtime(
        expert_policy="REQUIRED"
    )
    try:
        with pytest.raises(
            EosProjectApplicationApprovalError,
            match="Required Expert advisory evidence",
        ):
            service.request_approval(
                tenant_id=TENANT,
                project_request_code=submitted["project_request_code"],
                approval_policy_id=POLICY,
                expected_version=submitted["version"],
                requester_subject_id=APPLICANT,
            )
        requested = service.request_approval(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            approval_policy_id=POLICY,
            expected_version=submitted["version"],
            requester_subject_id=APPLICANT,
            expert_advisory_evidence=_advisory(submitted, intent),
        )
        assert requested["active_stage_order"] == 1
        assert requested["approval_state"] == "PENDING"
        assert requested["wc_publication"]["work_item"]["target_approver_ref"] == (
            TEAM_LEAD
        )
    finally:
        engine.dispose()


def test_finance_role_requires_fresh_budget_scope_even_after_wc_authorization():
    engine, _sessions, submitted, auth, _wc, service, _intent = _runtime()
    try:
        first = service.request_approval(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            approval_policy_id=POLICY,
            expected_version=submitted["version"],
            requester_subject_id=APPLICANT,
        )["wc_publication"]["work_item"]
        finance_item = service.ingest_wc_delivery(
            _delivery(first, principal=TEAM_LEAD, decision="APPROVE", suffix=1)
        )["wc_publication"]["work_item"]
        auth.finance_scopes = ["approval:decide"]
        with pytest.raises(
            EosProjectApplicationApprovalError,
            match="initial Budget approval scope",
        ):
            service.ingest_wc_delivery(
                _delivery(finance_item, principal=FINANCE, decision="REJECT", suffix=2)
            )
    finally:
        engine.dispose()


def test_composite_approval_migration_is_additive_and_inventory_admitted():
    migration = Path(
        "database/nex-eos/migrations/2572_eos_project_budget_composite_approval.sql"
    ).read_text(encoding="utf-8")

    assert "2572_eos_project_budget_composite_approval" in {
        item.version for item in load_migrations("nex-eos")
    }
    assert "budget_intent_hash" in migration
    assert "composite_approval_hash" in migration
    assert "expert_advisory_hash" in migration
    assert "routing_mode = 'AUTHORITY_ROLE'" in migration
    assert "required_authority_role_ref" in migration
    assert "CREATE TABLE" not in migration
    assert "CREATE QUEUE" not in migration


def _advisory_value():
    value = {
        "schema_version": "eos_project_budget_expert_advisory.v1",
        "evidence_ref": "expert-advisory:coverage",
        "application_revision_hash": "sha256:" + "1" * 64,
        "budget_intent_hash": "sha256:" + "2" * 64,
        "recommendation": "SUPPORT",
        "summary": "Budget evidence is internally consistent.",
        "generated_by_agent_ref": "agent:budget-expert",
        "created_at": (NOW - timedelta(minutes=5)).isoformat(),
        "expires_at": (NOW + timedelta(hours=1)).isoformat(),
    }
    return {**value, "evidence_hash": project_budget_expert_advisory_hash(value)}


@pytest.mark.parametrize(
    ("overrides", "expected"),
    (
        ({"unexpected": True}, "fields are invalid"),
        ({"schema_version": "unsupported"}, "schema_version is unsupported"),
        ({"application_revision_hash": "sha256:" + "3" * 64}, "revision hash differs"),
        ({"budget_intent_hash": "sha256:" + "3" * 64}, "intent hash differs"),
        (
            {
                "created_at": NOW.isoformat(),
                "expires_at": (NOW - timedelta(seconds=1)).isoformat(),
            },
            "expiry must follow creation",
        ),
        (
            {
                "created_at": (NOW + timedelta(minutes=1)).isoformat(),
                "expires_at": (NOW + timedelta(hours=1)).isoformat(),
            },
            "not currently fresh",
        ),
        ({"evidence_hash": "sha256:" + "3" * 64}, "evidence hash differs"),
        ({"evidence_ref": "invalid evidence ref"}, "evidence_ref is invalid"),
        ({"created_at": 1}, "created_at must be an ISO datetime"),
        ({"created_at": "not-a-datetime"}, "created_at must be an ISO datetime"),
    ),
)
def test_expert_advisory_rejects_malformed_or_stale_evidence(overrides, expected):
    value = {**_advisory_value(), **overrides}
    with pytest.raises(EosProjectBudgetIntentError, match=expected):
        normalize_project_budget_expert_advisory(
            value,
            application_revision_hash="sha256:" + "1" * 64,
            budget_intent_hash="sha256:" + "2" * 64,
            effective_at=NOW,
        )


def test_expert_advisory_rejects_invalid_expected_hash_and_naive_clock():
    with pytest.raises(EosProjectBudgetIntentError, match="lowercase SHA-256"):
        normalize_project_budget_expert_advisory(
            _advisory_value(),
            application_revision_hash="invalid",
            budget_intent_hash="sha256:" + "2" * 64,
            effective_at=NOW,
        )
    with pytest.raises(EosProjectBudgetIntentError, match="timezone-aware"):
        normalize_project_budget_expert_advisory(
            _advisory_value(),
            application_revision_hash="sha256:" + "1" * 64,
            budget_intent_hash="sha256:" + "2" * 64,
            effective_at=NOW.replace(tzinfo=None),
        )


def test_business_budget_input_rejects_authority_owned_fields():
    intent = _budget_intent()
    business_input = {
        key: value
        for key, value in intent.items()
        if key not in {"context_kind", "intent_hash"}
    }
    business_input["context_kind"] = "ANNUAL_MOTHER"
    with pytest.raises(EosProjectBudgetIntentError, match="authority fields"):
        authority_bind_project_budget_intent(
            business_input, context_kind="ANNUAL_MOTHER"
        )


@pytest.mark.parametrize(
    "approval",
    (
        {"expert_advisory_json": 1},
        {"expert_advisory_json": "{"},
        {"expert_advisory_json": "[]"},
        {
            "expert_advisory_json": (
                '{"evidence_ref":"expert:other","evidence_hash":"sha256:'
                + "1" * 64
                + '"}'
            ),
            "expert_advisory_ref": "expert:expected",
            "expert_advisory_hash": "sha256:" + "1" * 64,
        },
    ),
)
def test_expert_advisory_projection_fails_closed_on_persisted_tamper(approval):
    with pytest.raises(
        EosProjectApplicationApprovalError,
        match="advisory evidence (is malformed|lineage differs)",
    ):
        approval_module._expert_advisory_projection(approval)


def test_expert_advisory_projection_accepts_exact_persisted_lineage():
    value = _advisory_value()
    assert approval_module._expert_advisory_projection(
        {
            "expert_advisory_json": approval_module.canonical_json(value),
            "expert_advisory_ref": value["evidence_ref"],
            "expert_advisory_hash": value["evidence_hash"],
        }
    ) == value


def test_legacy_disabled_invalid_and_replay_advisory_boundaries_fail_closed():
    with pytest.raises(
        EosProjectApplicationApprovalError,
        match="Legacy Project application",
    ):
        approval_module._initial_budget_approval_context(
            revision={
                "payload": {"schema_version": "eos_project_application_draft.v2"},
                "request_hash": "sha256:" + "4" * 64,
            },
            expert_advisory_policy="OPTIONAL",
            expert_advisory_evidence=_advisory_value(),
            effective_at=NOW,
        )

    engine, _sessions, submitted, _auth, _wc, disabled, intent = _runtime(
        expert_policy="DISABLED"
    )
    try:
        with pytest.raises(
            EosProjectApplicationApprovalError,
            match="disabled by policy",
        ):
            disabled.request_approval(
                tenant_id=TENANT,
                project_request_code=submitted["project_request_code"],
                approval_policy_id=POLICY,
                expected_version=submitted["version"],
                requester_subject_id=APPLICANT,
                expert_advisory_evidence=_advisory(submitted, intent),
            )
        admitted = disabled.request_approval(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            approval_policy_id=POLICY,
            expected_version=submitted["version"],
            requester_subject_id=APPLICANT,
        )
        assert admitted["approval_state"] == "PENDING"
    finally:
        engine.dispose()

    engine, _sessions, submitted, _auth, _wc, required, intent = _runtime(
        expert_policy="REQUIRED"
    )
    try:
        invalid = {
            **_advisory(submitted, intent),
            "budget_intent_hash": "sha256:" + "5" * 64,
        }
        with pytest.raises(
            EosProjectApplicationApprovalError,
            match="Budget intent hash differs",
        ):
            required.request_approval(
                tenant_id=TENANT,
                project_request_code=submitted["project_request_code"],
                approval_policy_id=POLICY,
                expected_version=submitted["version"],
                requester_subject_id=APPLICANT,
                expert_advisory_evidence=invalid,
            )
    finally:
        engine.dispose()

    engine, _sessions, submitted, _auth, _wc, optional, intent = _runtime()
    try:
        optional.request_approval(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            approval_policy_id=POLICY,
            expected_version=submitted["version"],
            requester_subject_id=APPLICANT,
        )
        with pytest.raises(
            EosProjectApplicationApprovalError,
            match="changed Budget authority semantics",
        ):
            optional.request_approval(
                tenant_id=TENANT,
                project_request_code=submitted["project_request_code"],
                approval_policy_id=POLICY,
                expected_version=submitted["version"],
                requester_subject_id=APPLICANT,
                expert_advisory_evidence=_advisory(submitted, intent),
            )
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "stage",
    (
        ApprovalPolicyStageInput(
            "GROUP_LEAD",
            routing_mode="ORGANIZATION_LADDER",
            authority_role="finance_approver",
        ),
        ApprovalPolicyStageInput("GROUP_LEAD", routing_mode="AUTHORITY_ROLE"),
    ),
)
def test_approval_policy_rejects_incoherent_routing(stage):
    with pytest.raises(EosApprovalPolicyError, match="authority_role"):
        approval_policy_module._policy_records(
            ApprovalPolicyInput(
                tenant_id=TENANT,
                approval_policy_id=POLICY,
                policy_key="PROJECT_INITIAL_BUDGET_INVALID",
                name="Invalid routing",
                approval_domain="BUSINESS_FORMAL",
                effective_from=NOW,
                stages=(stage,),
                transaction_type="PROJECT_APPLICATION",
            )
        )


def test_authority_stage_resolution_rejects_policy_lineage_and_hash_drift():
    application = {
        "tenant_id": TENANT,
        "project_manager_subject_id": MANAGER,
        "applicant_subject_id": APPLICANT,
    }
    approval = {
        "tenant_id": TENANT,
        "approval_case_id": APPLICATION,
        "application_id": APPLICATION,
        "application_revision": 1,
        "requester_subject_id": APPLICANT,
        "stage_count": 2,
    }
    stage = {
        "stage_order": 2,
        "position_type": "GROUP_LEAD",
        "routing_mode": "AUTHORITY_ROLE",
        "authority_role": "finance_approver",
    }
    resolution = approval_module._resolve_project_application_stage(
        approver_resolver=ApproverResolver(),
        application=application,
        stage=stage,
        stage_count=2,
        resolved_at=NOW,
    )
    with pytest.raises(EosProjectApplicationApprovalError, match="policy is malformed"):
        approval_module._authority_stage_binding_record(
            approval=approval,
            stage={**stage, "authority_role": None},
            scope_subject_id=MANAGER,
            resolution=resolution,
        )
    with pytest.raises(EosProjectApplicationApprovalError, match="lineage differs"):
        approval_module._authority_stage_binding_record(
            approval=approval,
            stage=stage,
            scope_subject_id=MANAGER,
            resolution={**resolution, "tenant_id": "other-tenant"},
        )
    with pytest.raises(EosProjectApplicationApprovalError, match="integrity differs"):
        approval_module._authority_stage_binding_record(
            approval=approval,
            stage=stage,
            scope_subject_id=MANAGER,
            resolution={**resolution, "resolution_hash": "sha256:" + "6" * 64},
        )


def test_policy_and_stage_resolution_reject_missing_or_unknown_role_routes():
    policy = {
        "approval_domain": "BUSINESS_FORMAL",
        "transaction_type": "PROJECT_APPLICATION",
        "project_id": None,
        "account_id": None,
        "status": "ACTIVE",
        "effective_from": NOW - timedelta(days=1),
        "effective_until": None,
    }
    malformed = {
        "stage_order": 1,
        "position_type": "TEAM_LEAD",
        "quorum_count": 1,
        "separation_policy": "REQUESTER_EXCLUDED",
        "routing_mode": "AUTHORITY_ROLE",
        "authority_role": None,
    }
    with pytest.raises(EosProjectApplicationApprovalError, match="missing its role"):
        approval_module._require_project_application_policy(
            policy,
            [malformed],
            NOW,
            composite_contract=None,
        )
    with pytest.raises(EosProjectApplicationApprovalError, match="routing is unsupported"):
        approval_module._resolve_project_application_stage(
            approver_resolver=ApproverResolver(),
            application={
                "tenant_id": TENANT,
                "project_manager_subject_id": MANAGER,
                "applicant_subject_id": APPLICANT,
            },
            stage={**malformed, "routing_mode": "UNKNOWN"},
            stage_count=1,
            resolved_at=NOW,
        )


def test_service_policy_and_approval_selector_configuration_fail_closed():
    engine, sessions, _submitted, authorization, wc, _service, _intent = _runtime()
    try:
        with pytest.raises(ValueError, match="expert_advisory_policy is unsupported"):
            EosProjectApplicationApprovalService(
                session_factory=sessions,
                authorization_source=authorization,
                wc_client=wc,
                approver_resolver=ApproverResolver(),
                project_agent_profile_policy_ref="policy:project-agent:v1",
                expert_advisory_policy="UNKNOWN",
                clock=lambda: NOW,
            )
        with sessions() as session, pytest.raises(
            EosProjectApplicationApprovalError,
            match="selector is incomplete",
        ):
            approval_module._load_approval(session, tenant_id=TENANT)
    finally:
        engine.dispose()


def test_authority_lineage_and_unscoped_policy_selection_fail_closed():
    engine, sessions, _submitted, _authorization, _wc, _service, _intent = _runtime()
    try:
        repository = SqlAlchemyEosApprovalPolicyRepository(sessions)
        selected = repository.resolve_policy(
            ApprovalPolicySelection(
                tenant_id=TENANT,
                approval_domain="BUSINESS_FORMAL",
                risk_level=None,
                amount=Decimal("1.00"),
                transaction_type="PROJECT_APPLICATION",
                effective_at=NOW,
            )
        )
        assert selected is not None
        assert selected["approval_policy_id"] == POLICY

        with pytest.raises(
            EosProjectApplicationApprovalError,
            match="lacks Project finance authority role",
        ):
            approval_module._require_approver_authorization(
                {
                    "active": True,
                    "tenant_id": TENANT,
                    "subject_id": FINANCE,
                    "roles": [],
                    "scopes": ["finance:budget:approve"],
                },
                tenant_id=TENANT,
                decided_by=FINANCE,
                stage_binding={
                    "routing_mode": "AUTHORITY_ROLE",
                    "required_authority_role_ref": "finance_approver",
                },
            )

        state = {
            "application": {
                "application_id": APPLICATION,
                "state": "SUBMITTED",
                "current_revision": 1,
            },
            "approval": {
                "application_id": str(uuid.uuid4()),
                "approval_case_id": APPLICATION,
                "application_revision": 1,
                "state": "PENDING",
                "active_stage_order": 1,
            },
        }
        with sessions() as session, pytest.raises(
            EosProjectApplicationApprovalError,
            match="approval case lineage differs",
        ):
            approval_module._load_state(
                session,
                state["application"],
                state["approval"],
            )

        aligned = {
            **state,
            "approval": {
                **state["approval"],
                "application_id": APPLICATION,
            },
        }
        admitted = {
            "approval_case_id": str(uuid.uuid4()),
            "application_revision": 1,
            "stage_order": 1,
        }
        with pytest.raises(
            EosProjectApplicationApprovalError,
            match="approval case lineage differs",
        ):
            approval_module._require_delivery_boundary(aligned, admitted)
    finally:
        engine.dispose()
