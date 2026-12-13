from __future__ import annotations

import os
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from nex_eos import (
    EOS_ACCOUNT_CATALOG_RELEASE_TABLE,
    EOS_ACCOUNT_TABLE,
    EOS_BUDGET_BOOK_TABLE,
    EOS_BUDGET_REQUEST_TABLE,
    EOS_BUDGET_TABLE,
    EOS_COMPANY_ACCOUNT_POLICY_TABLE,
    EOS_LEGAL_ENTITY_TABLE,
    EOS_METADATA,
    EOS_NVT_PROJECT_TABLE,
    EOS_POSTING_RULE_RELEASE_TABLE,
    EOS_PROJECT_BUDGET_BINDING_TABLE,
    EOS_PROJECT_TABLE,
    ApprovalPolicyInput,
    ApprovalPolicySelection,
    ApprovalPolicyStageInput,
    EosApprovalPolicyError,
    EosProjectApplicationApprovalError,
    EosProjectApplicationApprovalService,
    ProjectApplicationDraft,
    SqlAlchemyEosApprovalPolicyRepository,
    SqlAlchemyEosBudgetRequestRepository,
    SqlAlchemyEosProjectApplicationRepository,
)
from nex_eos import approval_policies as approval_policy_module
from nex_eos import project_application_approvals as approval_module
from nex_eos import project_initial_budget_detail_admission as detail_admission_module
from nex_eos.authorization import AuthorizationSubjectDenied
from nex_eos.budget_books import BudgetBookCommitCommand
from nex_eos.budget_requests import EosBudgetRequestError, _source_lineage
from nex_eos.project_budget_intents import (
    PROJECT_INITIAL_BUDGET_FINANCE_SCOPE,
    EosProjectBudgetIntentError,
    authority_bind_project_budget_intent,
    normalize_project_budget_expert_advisory,
    normalize_project_budget_intent,
    project_budget_expert_advisory_hash,
)
from nex_eos.project_initial_budget_finalizer import (
    EosProjectInitialBudgetFinalizer,
    EosProjectInitialBudgetFinalizerError,
    _budget_attachments,
)
from nex_eos.project_initial_budget_detail_admission import (
    EosProjectInitialBudgetDetailAdmissionError,
    EosProjectInitialBudgetDetailAdmissionService,
)
from nex_runtime import psycopg_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "VO00"
COMPANY = "31000000-0000-4000-8000-000000000001"
NVT = "31000000-0000-4000-8000-000000000002"
APPLICATION = "31000000-0000-4000-8000-000000000003"
CHILD_APPLICATION = "31000000-0000-4000-8000-000000000009"
POLICY = "31000000-0000-4000-8000-000000000004"
ACCOUNT = "31000000-0000-4000-8000-000000000005"
ACCOUNT_POLICY = "31000000-0000-4000-8000-000000000006"
CATALOG = "31000000-0000-4000-8000-000000000007"
POSTING_RULE = "31000000-0000-4000-8000-000000000008"
APPLICANT = "employee"
MANAGER = "project-manager"
TEAM_LEAD = "team-lead"
FINANCE = "finance-approver-1"
NOW = datetime(2027, 1, 2, 9, tzinfo=UTC)
HASH = "sha256:" + "a" * 64
DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
POSTGRES_SMOKE = os.getenv("NEX_EOS_MYBEE_W80_CA00S8B4_POSTGRES_SMOKE") == "1"
POSTGRES_DETAIL_SMOKE = (
    os.getenv("NEX_EOS_MYBEE_W80_CA00S8B5_POSTGRES_SMOKE") == "1"
)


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
                "eos.project-committee-resolution:" + digest.removeprefix("sha256:")
            ),
            "resolution_hash": digest,
            "resolved_at": NOW.isoformat(),
            "security_authorization": False,
        }


def _budget_intent(*, mother_direct=False):
    return normalize_project_budget_intent(
        {
            "schema_version": "eos_project_budget_intent.v1",
            "mode": "ACCOUNT_DETAILED",
            "context_kind": "ANNUAL_MOTHER",
            "requested_posting_policy": (
                "MOTHER_AND_CHILD" if mother_direct else "CHILD_ONLY"
            ),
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
                    "partition_intent": (
                        "MOTHER_DIRECT" if mother_direct else "UNALLOCATED_POOL"
                    ),
                    "effective_from": "2027-01-01",
                    "effective_until": "2027-12-31",
                    "rationale": "External labor",
                }
            ],
        }
    )


def _rough_budget_intent():
    return normalize_project_budget_intent(
        {
            "schema_version": "eos_project_budget_intent.v1",
            "mode": "ROUGH",
            "context_kind": "ANNUAL_MOTHER",
            "requested_posting_policy": "CHILD_ONLY",
            "fiscal_year": 2027,
            "effective_from": "2027-01-01",
            "effective_until": "2027-12-31",
            "rationale": "Detail requires later owner review",
            "rough": {"currency": "KRW", "total_amount": "1000000.0000"},
            "account_lines": [],
        }
    )


def _child_budget_intent():
    return normalize_project_budget_intent(
        {
            "schema_version": "eos_project_budget_intent.v1",
            "mode": "ACCOUNT_DETAILED",
            "context_kind": "CHILD_PROJECT",
            "requested_posting_policy": None,
            "fiscal_year": 2027,
            "effective_from": "2027-01-01",
            "effective_until": "2027-12-31",
            "rationale": "Child allocation",
            "rough": None,
            "account_lines": [
                {
                    "line_no": 1,
                    "account_code": "8110",
                    "currency": "KRW",
                    "amount": "600000.0000",
                    "partition_intent": None,
                    "effective_from": "2027-01-01",
                    "effective_until": "2027-12-31",
                    "rationale": "Child external labor",
                }
            ],
        }
    )


def _runtime(
    *,
    include_finance_stage=True,
    finance_stage_first=False,
    expert_policy="OPTIONAL",
    mother_direct=False,
    budget_mode="ACCOUNT_DETAILED",
    engine=None,
):
    if engine is None:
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
        session.execute(
            EOS_ACCOUNT_CATALOG_RELEASE_TABLE.insert().values(
                tenant_id=TENANT,
                release_id=CATALOG,
                source_reference="test://mybee/coa",
                source_version="2027.1",
                source_hash="sha256:" + "d" * 64,
                effective_from=date(2027, 1, 1),
                published_by=FINANCE,
                approved_proof_ref="sha256:" + "e" * 64,
                status="PUBLISHED",
                created_at=NOW,
            )
        )
        session.execute(
            EOS_POSTING_RULE_RELEASE_TABLE.insert().values(
                tenant_id=TENANT,
                posting_rule_id=POSTING_RULE,
                company_id=COMPANY,
                catalog_release_id=CATALOG,
                rule_code="INITIAL_BUDGET_TEST",
                rule_version=1,
                rule_hash="sha256:" + "f" * 64,
                effective_date=date(2027, 1, 1),
                account_mapping_hash="sha256:" + "1" * 64,
                approved_proof_ref="sha256:" + "2" * 64,
                status="PUBLISHED",
                created_at=NOW,
            )
        )
        session.execute(
            EOS_ACCOUNT_TABLE.insert().values(
                tenant_id=TENANT,
                account_id=ACCOUNT,
                account_code="8110",
                name="External labor",
                category="EXPENSE",
                account_type="OPERATING_EXPENSE",
                status="ACTIVE",
                effective_from=date(2027, 1, 1),
                effective_until=None,
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.execute(
            EOS_COMPANY_ACCOUNT_POLICY_TABLE.insert().values(
                tenant_id=TENANT,
                policy_id=ACCOUNT_POLICY,
                company_id=COMPANY,
                account_id=ACCOUNT,
                catalog_release_id=CATALOG,
                posting_rule_id=POSTING_RULE,
                parent_account_id=None,
                is_postable_leaf=True,
                is_monetary=True,
                statement_line_ref="OPERATING_EXPENSE",
                allowed_currencies=["KRW"],
                valid_from=date(2027, 1, 1),
                valid_until=None,
                rule_revision=1,
                approved_proof_ref="sha256:" + "c" * 64,
                state="APPROVED",
                created_at=NOW,
            )
        )
    finance_stage = ApprovalPolicyStageInput(
        "GROUP_LEAD",
        routing_mode="AUTHORITY_ROLE",
        authority_role="finance_approver",
    )
    stages = (
        [finance_stage, ApprovalPolicyStageInput("TEAM_LEAD")]
        if include_finance_stage and finance_stage_first
        else [ApprovalPolicyStageInput("TEAM_LEAD")]
    )
    if include_finance_stage and not finance_stage_first:
        stages.append(finance_stage)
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
    intent = (
        _rough_budget_intent()
        if budget_mode == "ROUGH"
        else _budget_intent(mother_direct=mother_direct)
    )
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

        malformed = _delivery(first, principal=TEAM_LEAD, decision="APPROVE", suffix=99)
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
        with sessions() as session:
            bindings = list(
                session.execute(
                    select(
                        approval_module.EOS_PROJECT_APP_STAGE_BINDING_TABLE
                    ).order_by(
                        approval_module.EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.stage_order
                    )
                ).mappings()
            )
        assert [item["line_type"] for item in bindings] == [
            "APPROVAL",
            "CONSENT",
        ]
        assert [item["line_order"] for item in bindings] == [1, 1]

        rejected = service.ingest_wc_delivery(
            _delivery(finance_item, principal=FINANCE, decision="REJECT", suffix=2)
        )
        assert rejected["approval_state"] == "REJECTED"
        with sessions() as session:
            assert (
                session.scalar(select(func.count()).select_from(EOS_PROJECT_TABLE)) == 0
            )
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


def test_positive_budget_final_approval_atomically_activates_initial_authority():
    engine, sessions, submitted, _auth, _wc, service, _intent = _runtime(
        mother_direct=True
    )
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
        delivery = _delivery(finance, principal=FINANCE, decision="APPROVE", suffix=2)
        finalized = service.ingest_wc_delivery(delivery)
        replay = service.ingest_wc_delivery(delivery)
        assert finalized["approval_state"] == "APPROVED"
        assert finalized["application_state"] == "APPROVED"
        assert replay["created"] is False
        projected = SqlAlchemyEosProjectApplicationRepository(
            sessions
        ).get_by_request_code(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
        )
        assert projected["handoff_readiness"]["budget_readiness"] == (
            "BUDGET_APPROVED"
        )
        assert projected["handoff_readiness"]["spending_authority"] == "AVAILABLE"
        with sessions() as session:
            for table in (
                EOS_PROJECT_TABLE,
                EOS_BUDGET_BOOK_TABLE,
                EOS_BUDGET_REQUEST_TABLE,
                EOS_BUDGET_TABLE,
                EOS_PROJECT_BUDGET_BINDING_TABLE,
            ):
                assert session.scalar(select(func.count()).select_from(table)) == 1
            binding = (
                session.execute(select(EOS_PROJECT_BUDGET_BINDING_TABLE))
                .mappings()
                .one()
            )
            assert binding["authority_basis_kind"] == "PROJECT_COMMITTEE_INITIAL"
            assert binding["approved_work_set_revision"] is None
            request = session.execute(select(EOS_BUDGET_REQUEST_TABLE)).mappings().one()
            assert str(request["approval_case_id"]) == APPLICATION
            request_id = str(request["request_id"])

        requests = SqlAlchemyEosBudgetRequestRepository(sessions)
        with sessions.begin() as session:
            assert (
                requests.mark_approved_in_session(
                    session,
                    tenant_id=TENANT,
                    request_id=request_id,
                    approval_case_id=APPLICATION,
                    decided_at=NOW,
                )["state"]
                == "APPROVED"
            )
            with pytest.raises(EosBudgetRequestError, match="does not belong"):
                requests.mark_approved_in_session(
                    session,
                    tenant_id=TENANT,
                    request_id=request_id,
                    approval_case_id=str(uuid.uuid4()),
                    decided_at=NOW,
                )
            with pytest.raises(EosBudgetRequestError, match="exact current"):
                requests.load_for_activation_in_session(
                    session,
                    tenant_id=TENANT,
                    request_id=request_id,
                    revision_no=2,
                )
            session.execute(
                update(EOS_BUDGET_REQUEST_TABLE)
                .where(EOS_BUDGET_REQUEST_TABLE.c.request_id == request_id)
                .values(state="REJECTED")
            )
            with pytest.raises(EosBudgetRequestError, match="Only a SUBMITTED"):
                requests.mark_approved_in_session(
                    session,
                    tenant_id=TENANT,
                    request_id=request_id,
                    approval_case_id=APPLICATION,
                    decided_at=NOW,
                )
    finally:
        engine.dispose()


def test_finance_consent_can_precede_terminal_organization_approval():
    engine, sessions, submitted, _auth, _wc, service, _intent = _runtime(
        finance_stage_first=True
    )
    try:
        finance = service.request_approval(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            approval_policy_id=POLICY,
            expected_version=submitted["version"],
            requester_subject_id=APPLICANT,
        )["wc_publication"]["work_item"]
        assert finance["required_authority_role_ref"] == "finance_approver"

        organization = service.ingest_wc_delivery(
            _delivery(finance, principal=FINANCE, decision="APPROVE", suffix=1)
        )["wc_publication"]["work_item"]
        assert organization["target_approver_ref"] == TEAM_LEAD

        finalized = service.ingest_wc_delivery(
            _delivery(
                organization,
                principal=TEAM_LEAD,
                decision="APPROVE",
                suffix=2,
            )
        )
        assert finalized["approval_state"] == "APPROVED"
        with sessions() as session:
            assert session.scalar(select(func.count()).select_from(EOS_PROJECT_TABLE)) == 1
            assert session.scalar(select(func.count()).select_from(EOS_BUDGET_TABLE)) == 1
    finally:
        engine.dispose()


def test_rough_budget_approval_activates_project_without_spend_authority():
    engine, sessions, submitted, _auth, _wc, service, _intent = _runtime(
        budget_mode="ROUGH"
    )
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
        finalized = service.ingest_wc_delivery(
            _delivery(finance, principal=FINANCE, decision="APPROVE", suffix=2)
        )
        assert finalized["application_state"] == "APPROVED"
        with sessions() as session:
            assert (
                session.scalar(select(func.count()).select_from(EOS_PROJECT_TABLE)) == 1
            )
            for table in (
                EOS_BUDGET_BOOK_TABLE,
                EOS_BUDGET_REQUEST_TABLE,
                EOS_BUDGET_TABLE,
                EOS_PROJECT_BUDGET_BINDING_TABLE,
            ):
                assert session.scalar(select(func.count()).select_from(table)) == 0
    finally:
        engine.dispose()


def _approved_rough_detail_runtime(*, engine_override=None):
    engine, sessions, submitted, authorization, _wc, approval, _intent = _runtime(
        budget_mode="ROUGH", engine=engine_override
    )
    first = approval.request_approval(
        tenant_id=TENANT,
        project_request_code=submitted["project_request_code"],
        approval_policy_id=POLICY,
        expected_version=submitted["version"],
        requester_subject_id=APPLICANT,
    )["wc_publication"]["work_item"]
    finance = approval.ingest_wc_delivery(
        _delivery(first, principal=TEAM_LEAD, decision="APPROVE", suffix=1)
    )["wc_publication"]["work_item"]
    approval.ingest_wc_delivery(
        _delivery(finance, principal=FINANCE, decision="APPROVE", suffix=2)
    )
    detail = EosProjectInitialBudgetDetailAdmissionService(
        session_factory=sessions,
        applications=SqlAlchemyEosProjectApplicationRepository(sessions),
        finalizer=approval._initial_budget_finalizer,
        authorization_source=authorization,
        clock=lambda: NOW + timedelta(minutes=3),
    )
    business_detail = {
        key: value
        for key, value in _budget_intent().items()
        if key not in {"context_kind", "intent_hash"}
    }
    return engine, sessions, submitted, detail, business_detail


def test_rough_budget_detail_admission_is_exact_replay_safe_and_unlocks_spend():
    engine, sessions, submitted, service, business_detail = (
        _approved_rough_detail_runtime()
    )
    try:
        first = service.admit(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            detailed_budget_intent=business_detail,
            admitted_by=FINANCE,
        )
        replay = service.admit(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            detailed_budget_intent=business_detail,
            admitted_by=FINANCE,
        )
        implicit_policy_replay = service.admit(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            detailed_budget_intent={
                **business_detail,
                "requested_posting_policy": None,
            },
            admitted_by=FINANCE,
        )
        assert replay["detail_admission_hash"] == first["detail_admission_hash"]
        assert implicit_policy_replay["detail_admission_hash"] == first[
            "detail_admission_hash"
        ]
        assert replay["budget_request_id"] == first["budget_request_id"]
        assert replay["budget_readiness"] == "BUDGET_APPROVED"
        assert replay["spending_authority"] == "BLOCKED"
        application = SqlAlchemyEosProjectApplicationRepository(
            sessions
        ).get_by_request_code(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
        )
        assert application["handoff_readiness"]["budget_readiness"] == (
            "BUDGET_APPROVED"
        )
        assert application["handoff_readiness"]["spending_authority"] == "BLOCKED"
        with sessions() as session:
            for table in (
                EOS_BUDGET_BOOK_TABLE,
                EOS_BUDGET_REQUEST_TABLE,
                EOS_BUDGET_TABLE,
            ):
                assert session.scalar(select(func.count()).select_from(table)) == 1
            assert (
                session.scalar(
                    select(func.count()).select_from(
                        EOS_PROJECT_BUDGET_BINDING_TABLE
                    )
                )
                == 0
            )
    finally:
        engine.dispose()


def test_rough_budget_detail_admission_rejects_sod_and_ceiling_expansion():
    engine, _sessions, submitted, service, business_detail = (
        _approved_rough_detail_runtime()
    )
    try:
        with pytest.raises(
            EosProjectInitialBudgetDetailAdmissionError,
            match="Fresh finance authority",
        ):
            service.admit(
                tenant_id=TENANT,
                project_request_code=submitted["project_request_code"],
                detailed_budget_intent=business_detail,
                admitted_by=TEAM_LEAD,
            )
        expanded = {
            **business_detail,
            "account_lines": [
                {**business_detail["account_lines"][0], "amount": "1000001.0000"}
            ],
        }
        with pytest.raises(
            EosProjectInitialBudgetDetailAdmissionError,
            match="must equal the approved ROUGH ceiling",
        ):
            service.admit(
                tenant_id=TENANT,
                project_request_code=submitted["project_request_code"],
                detailed_budget_intent=expanded,
                admitted_by=FINANCE,
            )
    finally:
        engine.dispose()


class _DetailAdmissionApplicationSource:
    def __init__(self, value=None, *, error=None) -> None:
        self.value = value
        self.error = error

    def get_by_request_code(self, **_kwargs):
        return self.value

    def admit_budget_intent(self, **_kwargs):
        if self.error is not None:
            raise self.error
        raise AssertionError("detail admission was not expected")


class _DetailAdmissionAuthorizationSource:
    def __init__(self, value=None, *, error=None) -> None:
        self.value = value
        self.error = error

    def effective_authorization(self, **_kwargs):
        if self.error is not None:
            raise self.error
        return self.value


def _detail_authorization(*, subject_id=FINANCE):
    return {
        "active": True,
        "tenant_id": TENANT,
        "subject_id": subject_id,
        "scopes": [PROJECT_INITIAL_BUDGET_FINANCE_SCOPE],
        "roles": ["finance_approver"],
        "revision_hash": HASH,
    }


def _detail_application(*, state="APPROVED", payload=None, applicant=APPLICANT):
    return {
        "tenant_id": TENANT,
        "application_id": APPLICATION,
        "current_revision": 1,
        "state": state,
        "applicant_subject_id": applicant,
        "approved_project_id": NVT,
        "approved_project_code": "VO00O270001",
        "payload": payload
        if payload is not None
        else {
            "schema_version": "eos_project_application_draft.v3",
            "company_id": COMPANY,
            "nvt_project_id": NVT,
            "budget_intent": _rough_budget_intent(),
            "budget_authority_context": {
                "schema_version": "eos_project_budget_authority_context.v1",
                "context_kind": "ANNUAL_MOTHER",
                "fiscal_year": 2027,
                "budget_book_status": None,
                "book_version": None,
                "mother_project_code": None,
                "posting_policy": None,
            },
        },
    }


def _detail_service(*, application=None, authorization=None, application_error=None):
    return EosProjectInitialBudgetDetailAdmissionService(
        session_factory=None,
        applications=_DetailAdmissionApplicationSource(
            application, error=application_error
        ),
        finalizer=None,
        authorization_source=_DetailAdmissionAuthorizationSource(
            authorization or _detail_authorization()
        ),
        clock=lambda: NOW,
    )


@pytest.mark.parametrize(
    ("application", "subject_id", "match"),
    [
        (None, FINANCE, "not found"),
        (
            _detail_application(
                payload={
                    "schema_version": "eos_project_application_draft.v2",
                }
            ),
            FINANCE,
            "not awaiting",
        ),
        (_detail_application(state="SUBMITTED"), FINANCE, "must be approved"),
        (_detail_application(applicant=FINANCE), FINANCE, "cannot admit"),
    ],
)
def test_detail_admission_rejects_ineligible_project_sources(
    application, subject_id, match
):
    service = _detail_service(application=application)
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError, match=match):
        service.admit(
            tenant_id=TENANT,
            project_request_code="VO00R270001",
            detailed_budget_intent={},
            admitted_by=subject_id,
        )


@pytest.mark.parametrize(
    ("source", "match", "status_code"),
    [
        (
            _DetailAdmissionAuthorizationSource(
                error=AuthorizationSubjectDenied("inactive")
            ),
            "OA denied",
            403,
        ),
        (
            _DetailAdmissionAuthorizationSource(error=RuntimeError("offline")),
            "unavailable",
            503,
        ),
        (
            _DetailAdmissionAuthorizationSource(value={"active": True}),
            "Fresh finance authority",
            403,
        ),
    ],
)
def test_detail_admission_authority_is_typed_and_fail_closed(
    source, match, status_code
):
    service = EosProjectInitialBudgetDetailAdmissionService(
        session_factory=None,
        applications=_DetailAdmissionApplicationSource(None),
        finalizer=None,
        authorization_source=source,
    )
    with pytest.raises(
        EosProjectInitialBudgetDetailAdmissionError, match=match
    ) as raised:
        service._authorize(tenant_id=TENANT, subject_id=FINANCE)
    assert raised.value.status_code == status_code


def test_detail_admission_wraps_application_contract_error_and_invalid_replay():
    contract_error = EosProjectBudgetIntentError("EOS_BUDGET_INVALID", "bad detail")
    service = _detail_service(
        application=_detail_application(), application_error=contract_error
    )
    service._source_detail_hashes = lambda **_kwargs: set()
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError) as raised:
        service.admit(
            tenant_id=TENANT,
            project_request_code="VO00R270001",
            detailed_budget_intent={},
            admitted_by=FINANCE,
        )
    assert raised.value.error_code == "EOS_PROJECT_INITIAL_BUDGET_DETAIL_INVALID"
    assert raised.value.status_code == 422

    class ApplicationAdmissionError(RuntimeError):
        error_code = "EOS_PROJECT_APPLICATION_DETAIL_DENIED"
        status_code = 409
        detail = "application detail denied"
        retryable = False

    service._applications.error = ApplicationAdmissionError()
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError) as mapped:
        service.admit(
            tenant_id=TENANT,
            project_request_code="VO00R270001",
            detailed_budget_intent={},
            admitted_by=FINANCE,
        )
    assert mapped.value.error_code == "EOS_PROJECT_APPLICATION_DETAIL_DENIED"

    original_error = EosProjectInitialBudgetDetailAdmissionError(
        "EOS_DETAIL_ALREADY_TYPED", "already typed"
    )
    service._applications.error = original_error
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError) as unchanged:
        service.admit(
            tenant_id=TENANT,
            project_request_code="VO00R270001",
            detailed_budget_intent={},
            admitted_by=FINANCE,
        )
    assert unchanged.value is original_error

    service._source_detail_hashes = lambda **_kwargs: {HASH}
    with pytest.raises(
        EosProjectInitialBudgetDetailAdmissionError,
        match="must not contain authority fields",
    ):
        service.admit(
            tenant_id=TENANT,
            project_request_code="VO00R270001",
            detailed_budget_intent={},
            admitted_by=FINANCE,
        )


@pytest.mark.parametrize(
    ("detailed_patch", "context_patch", "match"),
    [
        ({"mode": "ROUGH"}, {}, "requires ACCOUNT_DETAILED"),
        ({"fiscal_year": 2028}, {}, "changed the approved ROUGH scope"),
        ({}, {"fiscal_year": 2028}, "authority context changed"),
        (
            {"account_lines": [{**_budget_intent()["account_lines"][0], "currency": "USD"}]},
            {},
            "currency differs",
        ),
    ],
)
def test_detail_admission_exact_scope_rejects_drift(
    detailed_patch, context_patch, match
):
    original = _rough_budget_intent()
    detailed = {**_budget_intent(), **detailed_patch}
    context = _detail_application()["payload"]["budget_authority_context"]
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError, match=match):
        detail_admission_module._require_exact_detail(
            original=original,
            detailed=detailed,
            original_context=context,
            admitted_context={**context, **context_patch},
        )


class _DetailAdmissionResult:
    def __init__(self, value=None, *, scalars=()) -> None:
        self.value = value
        self.scalar_values = scalars

    def mappings(self):
        return self

    def one_or_none(self):
        return self.value

    def scalars(self):
        return self.scalar_values


class _DetailAdmissionSession:
    def __init__(self, values) -> None:
        self.values = iter(values)

    def execute(self, _statement):
        value = next(self.values)
        if isinstance(value, _DetailAdmissionResult):
            return value
        return _DetailAdmissionResult(value)


def test_detail_admission_persistence_guards_reject_missing_or_drifted_sources():
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError, match="not found"):
        detail_admission_module._load_application(
            _DetailAdmissionSession([None]),
            tenant_id=TENANT,
            project_request_code="VO00R270001",
        )
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError, match="not approved"):
        detail_admission_module._load_application(
            _DetailAdmissionSession([{"state": "SUBMITTED"}]),
            tenant_id=TENANT,
            project_request_code="VO00R270001",
        )
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError, match="revision"):
        detail_admission_module._load_revision(
            _DetailAdmissionSession([None]), _detail_application()
        )
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError, match="proof"):
        detail_admission_module._load_approval(
            _DetailAdmissionSession([None]), _detail_application()
        )
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError, match="not ACTIVE"):
        detail_admission_module._require_active_project(
            _DetailAdmissionSession([None]), _detail_application()
        )
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError, match="changed"):
        detail_admission_module._require_unchanged_source(
            application={"current_revision": 1},
            revision={"payload": {"schema_version": "eos_project_application_draft.v2"}},
            approval={
                "budget_intent_hash": HASH,
                "application_revision": 1,
                "composite_approval_hash": HASH,
            },
            original_intent_hash=HASH,
        )


def test_detail_admission_rejects_different_replay_and_naive_clock():
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError, match="different"):
        detail_admission_module._require_single_detail_semantics(
            _DetailAdmissionSession(
                [_DetailAdmissionResult(scalars=["sha256:" + "c" * 64])]
            ),
            tenant_id=TENANT,
            application_id=APPLICATION,
            application_revision=1,
            detailed_intent_hash="sha256:" + "b" * 64,
        )
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError, match="timezone"):
        detail_admission_module._aware(datetime(2027, 1, 1))


def test_detail_admission_source_lookup_database_failure_is_retryable():
    class FailingSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _statement):
            raise SQLAlchemyError("source lookup failed")

    service = _detail_service(application=_detail_application())
    service._session_factory = lambda: FailingSession()
    with pytest.raises(EosProjectInitialBudgetDetailAdmissionError) as raised:
        service._source_detail_hashes(
            tenant_id=TENANT,
            application_id=APPLICATION,
            application_revision=1,
        )
    assert raised.value.status_code == 503
    assert raised.value.retryable is True


def test_detail_admission_maps_finalizer_and_database_failures():
    engine, _sessions, submitted, service, business_detail = (
        _approved_rough_detail_runtime()
    )

    class FailingFinalizer:
        def __init__(self, error) -> None:
            self.error = error

        def admit_rough_detail_in_session(self, *_args, **_kwargs):
            raise self.error

    try:
        service._finalizer = FailingFinalizer(
            EosProjectInitialBudgetFinalizerError("EOS_DETAIL_FINALIZER", "failed")
        )
        with pytest.raises(EosProjectInitialBudgetDetailAdmissionError) as finalizer:
            service.admit(
                tenant_id=TENANT,
                project_request_code=submitted["project_request_code"],
                detailed_budget_intent=business_detail,
                admitted_by=FINANCE,
            )
        assert finalizer.value.error_code == "EOS_DETAIL_FINALIZER"

        service._finalizer = FailingFinalizer(SQLAlchemyError("database failed"))
        with pytest.raises(
            EosProjectInitialBudgetDetailAdmissionError, match="persistence"
        ) as database:
            service.admit(
                tenant_id=TENANT,
                project_request_code=submitted["project_request_code"],
                detailed_budget_intent=business_detail,
                admitted_by=FINANCE,
            )
        assert database.value.status_code == 503
        assert database.value.retryable is True

        typed = EosProjectInitialBudgetDetailAdmissionError(
            "EOS_DETAIL_TYPED", "typed failure"
        )
        service._finalizer = FailingFinalizer(typed)
        with pytest.raises(EosProjectInitialBudgetDetailAdmissionError) as unchanged:
            service.admit(
                tenant_id=TENANT,
                project_request_code=submitted["project_request_code"],
                detailed_budget_intent=business_detail,
                admitted_by=FINANCE,
            )
        assert unchanged.value is typed
    finally:
        engine.dispose()


def test_initial_budget_failure_rolls_back_final_decision_and_all_authority():
    class FailingFinalizer:
        def finalize_in_session(self, *_args, **_kwargs):
            raise EosProjectInitialBudgetFinalizerError(
                "EOS_PROJECT_INITIAL_BUDGET_INJECTED",
                "Injected finalizer failure",
            )

    engine, sessions, submitted, _auth, _wc, service, _intent = _runtime(
        mother_direct=True
    )
    service._initial_budget_finalizer = FailingFinalizer()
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
            match="Injected finalizer failure",
        ):
            service.ingest_wc_delivery(
                _delivery(finance, principal=FINANCE, decision="APPROVE", suffix=2)
            )
        with sessions() as session:
            for table in (
                EOS_PROJECT_TABLE,
                EOS_BUDGET_BOOK_TABLE,
                EOS_BUDGET_REQUEST_TABLE,
                EOS_BUDGET_TABLE,
                EOS_PROJECT_BUDGET_BINDING_TABLE,
            ):
                assert session.scalar(select(func.count()).select_from(table)) == 0
            assert (
                session.scalar(
                    select(func.count()).select_from(
                        approval_module.EOS_PROJECT_APP_DECISION_TABLE
                    )
                )
                == 1
            )
    finally:
        engine.dispose()


def test_child_project_reuses_exact_account_budget_and_adds_only_binding():
    engine, sessions, submitted, _auth, _wc, service, _intent = _runtime()
    try:
        mother_first = service.request_approval(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            approval_policy_id=POLICY,
            expected_version=submitted["version"],
            requester_subject_id=APPLICANT,
        )["wc_publication"]["work_item"]
        mother_finance = service.ingest_wc_delivery(
            _delivery(
                mother_first,
                principal=TEAM_LEAD,
                decision="APPROVE",
                suffix=1,
            )
        )["wc_publication"]["work_item"]
        mother = service.ingest_wc_delivery(
            _delivery(
                mother_finance,
                principal=FINANCE,
                decision="APPROVE",
                suffix=2,
            )
        )
        with sessions() as session:
            mother_project_id = str(
                session.scalar(
                    select(EOS_PROJECT_TABLE.c.project_id).where(
                        EOS_PROJECT_TABLE.c.project_code
                        == mother["approved_project_code"]
                    )
                )
            )
        intent = _child_budget_intent()
        applications = SqlAlchemyEosProjectApplicationRepository(sessions)
        child = applications.create_draft(
            ProjectApplicationDraft(
                tenant_id=TENANT,
                application_id=CHILD_APPLICATION,
                purpose_type="D",
                applicant_subject_id=APPLICANT,
                name="Child Budget Project",
                project_owner_subject_id=APPLICANT,
                project_manager_subject_id=MANAGER,
                parent_project_id=mother_project_id,
                nvt_project_id=None,
                company_id=COMPANY,
                start_date=date(2027, 1, 1),
                end_date=date(2027, 12, 31),
                budget_intent=intent,
                budget_authority_context={
                    "schema_version": "eos_project_budget_authority_context.v1",
                    "context_kind": "CHILD_PROJECT",
                    "fiscal_year": 2027,
                    "budget_book_status": "ACTIVE",
                    "book_version": 1,
                    "mother_project_code": mother["approved_project_code"],
                    "posting_policy": "CHILD_ONLY",
                },
            ),
            issued_at=NOW,
        )
        child_submitted = applications.submit(
            tenant_id=TENANT,
            project_request_code=child["project_request_code"],
            expected_version=child["version"],
            actor_subject_id=APPLICANT,
        )
        child_first = service.request_approval(
            tenant_id=TENANT,
            project_request_code=child_submitted["project_request_code"],
            approval_policy_id=POLICY,
            expected_version=child_submitted["version"],
            requester_subject_id=APPLICANT,
        )["wc_publication"]["work_item"]
        child_finance = service.ingest_wc_delivery(
            _delivery(
                child_first,
                principal=TEAM_LEAD,
                decision="APPROVE",
                suffix=11,
            )
        )["wc_publication"]["work_item"]
        finalized = service.ingest_wc_delivery(
            _delivery(
                child_finance,
                principal=FINANCE,
                decision="APPROVE",
                suffix=12,
            )
        )
        assert finalized["application_state"] == "APPROVED"
        with sessions() as session:
            assert (
                session.scalar(select(func.count()).select_from(EOS_BUDGET_BOOK_TABLE))
                == 1
            )
            assert (
                session.scalar(select(func.count()).select_from(EOS_BUDGET_TABLE)) == 1
            )
            assert (
                session.scalar(
                    select(func.count()).select_from(EOS_BUDGET_REQUEST_TABLE)
                )
                == 2
            )
            binding = (
                session.execute(select(EOS_PROJECT_BUDGET_BINDING_TABLE))
                .mappings()
                .one()
            )
            child_project_id = str(
                session.scalar(
                    select(EOS_PROJECT_TABLE.c.project_id).where(
                        EOS_PROJECT_TABLE.c.project_code
                        == finalized["approved_project_code"]
                    )
                )
            )
            assert str(binding["project_id"]) == child_project_id
            assert Decimal(binding["allocation_limit_amount"]) == Decimal(600000)
            assert binding["authority_basis_kind"] == "PROJECT_COMMITTEE_INITIAL"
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


def test_initial_budget_authority_migration_preserves_immutable_binding_guard():
    migration = Path(
        "database/nex-eos/migrations/2573_eos_initial_budget_authority_basis.sql"
    ).read_text(encoding="utf-8")

    assert "2573_eos_initial_budget_authority_basis" in {
        item.version for item in load_migrations("nex-eos")
    }
    assert "PROJECT_COMMITTEE_INITIAL" in migration
    assert "PROJECT_APPLICATION_BUDGET_INTENT" in migration
    assert "DROP TRIGGER IF EXISTS trg_eos_project_budget_binding_immutable" in (
        migration
    )
    assert "CREATE TRIGGER trg_eos_project_budget_binding_immutable" in migration
    assert "CREATE TABLE" not in migration
    assert "CREATE QUEUE" not in migration


def test_initial_budget_finalizer_rejects_authority_and_attachment_drift():
    approval = {
        "approval_case_id": APPLICATION,
        "application_revision": 1,
        "budget_intent_hash": HASH,
        "composite_approval_hash": HASH,
        "stage_count": 2,
    }
    admitted = {
        "decision": "APPROVE",
        "stage_order": 2,
        "decided_by": FINANCE,
    }
    finance_authorization = {
        "active": True,
        "tenant_id": TENANT,
        "subject_id": FINANCE,
        "scopes": [PROJECT_INITIAL_BUDGET_FINANCE_SCOPE],
        "roles": ["finance_approver"],
        "approval_case_id": APPLICATION,
        "line_type": "CONSENT",
        "decision_hash": "sha256:" + "1" * 64,
    }
    application = {"tenant_id": TENANT, "current_revision": 1}
    intent = {"intent_hash": HASH}

    with pytest.raises(
        EosProjectInitialBudgetFinalizerError,
        match="composite approval lineage differs",
    ):
        EosProjectInitialBudgetFinalizer._require_composite_authority(
            application=application,
            revision={"request_hash": HASH},
            approval={**approval, "composite_approval_hash": None},
            admitted=admitted,
            finance_authorization=finance_authorization,
            decision_hashes=("sha256:" + "1" * 64, "sha256:" + "2" * 64),
            intent=intent,
        )

    with pytest.raises(
        EosProjectInitialBudgetFinalizerError,
        match="Admitted finance consent authority",
    ):
        EosProjectInitialBudgetFinalizer._require_composite_authority(
            application=application,
            revision={"request_hash": HASH},
            approval=approval,
            admitted=admitted,
            finance_authorization={**finance_authorization, "active": False},
            decision_hashes=("sha256:" + "1" * 64, "sha256:" + "2" * 64),
            intent=intent,
        )

    attachment = {
        "object_ref": "s3://project-application/evidence.pdf",
        "size_bytes": 128,
        "media_type": "application/pdf",
        "content_sha256": HASH.removeprefix("sha256:"),
    }
    assert _budget_attachments({"attachment_manifest": {"items": [attachment]}}) == (
        {
            "object_ref": attachment["object_ref"],
            "size": 128,
            "media_type": attachment["media_type"],
            "content_hash": HASH,
        },
    )
    assert _budget_attachments(
        {
            "attachment_manifest": {
                "items": [{**attachment, "content_sha256": HASH}]
            }
        }
    )[0]["content_hash"] == HASH
    with pytest.raises(
        EosProjectInitialBudgetFinalizerError,
        match="attachment content hash is malformed",
    ):
        _budget_attachments(
            {
                "attachment_manifest": {
                    "items": [{**attachment, "content_sha256": "not-a-hash"}]
                }
            }
        )
    with pytest.raises(
        EosProjectInitialBudgetFinalizerError,
        match="attachment manifest is malformed",
    ):
        _budget_attachments({"attachment_manifest": {"items": "invalid"}})

    lineage = {
        "source_kind": "PROJECT_APPLICATION_BUDGET_INTENT",
        "source_application_id": APPLICATION,
        "source_project_request_code": "VO00R270001",
        "source_application_revision": 1,
        "source_application_request_hash": HASH,
        "source_budget_intent_hash": HASH,
        "authority_kind": "PROJECT_COMMITTEE_INITIAL",
    }
    assert _source_lineage(lineage)["source_application_id"] == APPLICATION
    with pytest.raises(EosBudgetRequestError, match="fields are invalid"):
        _source_lineage({**lineage, "unexpected": True})
    with pytest.raises(EosBudgetRequestError, match="kind is unsupported"):
        _source_lineage({**lineage, "authority_kind": "D12_WORK_SET"})


def test_initial_budget_materializer_rejects_stale_book_and_missing_budget():
    engine, sessions, _submitted, _auth, _wc, service, _intent = _runtime()
    finalizer = service._initial_budget_finalizer
    application = {"tenant_id": TENANT, "application_id": APPLICATION}
    revision = {"payload": {"company_id": COMPANY}}
    try:
        with sessions.begin() as session:
            with pytest.raises(
                EosProjectInitialBudgetFinalizerError,
                match="authority context changed",
            ):
                finalizer._resolve_or_create_book(
                    session,
                    application=application,
                    revision=revision,
                    intent=_budget_intent(),
                    authority_context={"context_kind": "ANNUAL_MOTHER"},
                    project_id=APPLICATION,
                    project_code="VO00D270001",
                    authority_ref="eos.project-application-approval:test",
                    authority_hash=HASH,
                    approval={},
                    finalized_at=NOW,
                )

            with pytest.raises(
                EosProjectInitialBudgetFinalizerError,
                match="Exact active annual Budget Book revision is unavailable",
            ):
                finalizer._resolve_or_create_book(
                    session,
                    application=application,
                    revision=revision,
                    intent=_child_budget_intent(),
                    authority_context={
                        "context_kind": "CHILD_PROJECT",
                        "fiscal_year": 2027,
                        "book_version": 1,
                        "mother_project_code": "VO00O270001",
                        "posting_policy": "CHILD_ONLY",
                    },
                    project_id=CHILD_APPLICATION,
                    project_code="VO00D270002",
                    authority_ref="eos.project-application-approval:test",
                    authority_hash=HASH,
                    approval={},
                    finalized_at=NOW,
                )

            invalid_book = BudgetBookCommitCommand(
                tenant_id=TENANT,
                company_id=COMPANY,
                business_operation_id=str(uuid.uuid4()),
                idempotency_key="invalid-initial-book",
                payload_hash=HASH,
                approval_proof_id=APPLICATION,
                budget_book_id=str(uuid.uuid4()),
                book_version=2,
                fiscal_year=2027,
                mother_project_id=APPLICATION,
                mother_project_code="VO00O270001",
                posting_policy="CHILD_ONLY",
                effective_from=date(2027, 1, 1),
                effective_until=date(2027, 12, 31),
                state="ACTIVE",
                source_ref="eos.project-application:test",
                source_hash=HASH,
            )
            with pytest.raises(EosBudgetRequestError, match="revision 1"):
                finalizer._materializer.create_initial_book(
                    session,
                    command=invalid_book,
                    approval={},
                    created_at=NOW,
                )

            with pytest.raises(EosBudgetRequestError, match="approved Account Budget"):
                finalizer._materializer._approved_budget_reference(
                    session,
                    request={
                        "tenant_id": TENANT,
                        "company_id": COMPANY,
                        "budget_book_id": str(uuid.uuid4()),
                    },
                    account_id=ACCOUNT,
                    currency="KRW",
                )
    finally:
        engine.dispose()


@pytest.mark.skipif(
    not DATABASE_URL or not POSTGRES_SMOKE,
    reason="Protected W80-CA00S.8B.4 EOS PostgreSQL smoke is disabled",
)
def test_actual_postgres_atomic_project_and_initial_budget_finalization():
    schema_name = f"mybee_w80ca00s8b4_{uuid.uuid4().hex}"
    psycopg_url = psycopg_database_url(DATABASE_URL)
    with (
        psycopg.connect(psycopg_url, autocommit=True) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute("SELECT current_database(), current_user")
        assert cursor.fetchone() == ("nex_eos_test", "nex_eos_user")
        cursor.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name)))
    scoped_url = (
        make_url(DATABASE_URL)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )
    engine = create_engine(scoped_url)
    try:
        migrated = run_service_migrations(
            "nex-eos", database_url=scoped_url, profile="test"
        )
        assert "2573_eos_initial_budget_authority_basis" in migrated.applied
        (
            _runtime_engine,
            sessions,
            submitted,
            _auth,
            _wc,
            service,
            _intent,
        ) = _runtime(mother_direct=True, engine=engine)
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
        delivery = _delivery(finance, principal=FINANCE, decision="APPROVE", suffix=2)
        receipt = service.ingest_wc_delivery(delivery)
        replay = service.ingest_wc_delivery(delivery)
        assert receipt["application_state"] == "APPROVED"
        assert replay["created"] is False
        with sessions() as session:
            for table in (
                EOS_PROJECT_TABLE,
                EOS_BUDGET_BOOK_TABLE,
                EOS_BUDGET_REQUEST_TABLE,
                EOS_BUDGET_TABLE,
                EOS_PROJECT_BUDGET_BINDING_TABLE,
            ):
                assert session.scalar(select(func.count()).select_from(table)) == 1
            binding = (
                session.execute(select(EOS_PROJECT_BUDGET_BINDING_TABLE))
                .mappings()
                .one()
            )
            assert binding["authority_basis_kind"] == "PROJECT_COMMITTEE_INITIAL"
            assert binding["approved_work_set_revision"] is None
        with engine.connect() as connection:
            trigger = connection.exec_driver_sql(
                "SELECT count(*) FROM pg_trigger "
                "WHERE tgname = 'trg_eos_project_budget_binding_immutable' "
                "AND NOT tgisinternal"
            ).scalar_one()
            assert trigger == 1
    finally:
        engine.dispose()
        with (
            psycopg.connect(psycopg_url, autocommit=True) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema_name)
                )
            )


@pytest.mark.skipif(
    not DATABASE_URL or not POSTGRES_DETAIL_SMOKE,
    reason="Protected W80-CA00S.8B.5 ROUGH detail PostgreSQL smoke is disabled",
)
def test_actual_postgres_rough_detail_admission_replay_and_readiness():
    schema_name = f"mybee_w80ca00s8b5_{uuid.uuid4().hex}"
    psycopg_url = psycopg_database_url(DATABASE_URL)
    with (
        psycopg.connect(psycopg_url, autocommit=True) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute("SELECT current_database(), current_user")
        assert cursor.fetchone() == ("nex_eos_test", "nex_eos_user")
        cursor.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name)))
    scoped_url = (
        make_url(DATABASE_URL)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )
    engine = create_engine(scoped_url)
    try:
        run_service_migrations("nex-eos", database_url=scoped_url, profile="test")
        _runtime_engine, sessions, submitted, service, business_detail = (
            _approved_rough_detail_runtime(engine_override=engine)
        )
        first = service.admit(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            detailed_budget_intent=business_detail,
            admitted_by=FINANCE,
        )
        replay = service.admit(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            detailed_budget_intent=business_detail,
            admitted_by=FINANCE,
        )
        assert replay["budget_request_id"] == first["budget_request_id"]
        assert replay["spending_authority"] == "BLOCKED"
        projected = SqlAlchemyEosProjectApplicationRepository(
            sessions
        ).get_by_request_code(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
        )
        assert projected["handoff_readiness"]["budget_readiness"] == (
            "BUDGET_APPROVED"
        )
        assert projected["handoff_readiness"]["spending_authority"] == "BLOCKED"
        with sessions() as session:
            assert (
                session.scalar(
                    select(func.count()).select_from(EOS_BUDGET_REQUEST_TABLE)
                )
                == 1
            )
            assert (
                session.scalar(
                    select(func.count()).select_from(
                        EOS_PROJECT_BUDGET_BINDING_TABLE
                    )
                )
                == 0
            )
    finally:
        engine.dispose()
        with (
            psycopg.connect(psycopg_url, autocommit=True) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema_name)
                )
            )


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
    assert (
        approval_module._expert_advisory_projection(
            {
                "expert_advisory_json": approval_module.canonical_json(value),
                "expert_advisory_ref": value["evidence_ref"],
                "expert_advisory_hash": value["evidence_hash"],
            }
        )
        == value
    )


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
    with pytest.raises(
        EosProjectApplicationApprovalError,
        match="approval and consent lines",
    ):
        approval_module._require_project_application_policy(
            policy,
            [
                {
                    **malformed,
                    "routing_mode": "ORGANIZATION_LADDER",
                    "authority_role": None,
                    "line_type": "CONSENT",
                    "position_type": "TEAM_LEAD",
                }
            ],
            NOW,
            composite_contract=None,
        )
    with pytest.raises(
        EosProjectApplicationApprovalError, match="routing is unsupported"
    ):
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
        with (
            sessions() as session,
            pytest.raises(
                EosProjectApplicationApprovalError,
                match="selector is incomplete",
            ),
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
        with (
            sessions() as session,
            pytest.raises(
                EosProjectApplicationApprovalError,
                match="approval case lineage differs",
            ),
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
