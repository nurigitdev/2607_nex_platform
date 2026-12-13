from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Protocol
from uuid import NAMESPACE_URL, uuid5

from nex_runtime.semantic_hashes import canonical_json, semantic_sha256_hash_ref
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    or_,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .approval_line_authority import approval_subject_authority_hash
from .approval_line_wc import (
    ApprovalLineWcRoutingRequest,
    EosApprovalLineWcError,
    EosApprovalLineWcRouter,
)
from .approval_lines import (
    ApprovalLineEntryInput,
    ApprovalLineRevisionInput,
    EosApprovalLineError,
    SqlAlchemyEosApprovalLineRevisionRepository,
)
from .approval_policies import (
    EOS_APPROVAL_POLICY_STAGE_TABLE,
    EOS_APPROVAL_POLICY_TABLE,
    approval_stage_role_ref,
)
from .approver_resolution import EosApproverResolutionError
from .authorization import AuthorizationSource, AuthorizationSubjectDenied
from .budget_books import EosBudgetBookError
from .budget_requests import EosBudgetRequestError
from .budgets import EosBudgetError
from .business_formal_wc import WcApprovalWorkItemClient
from .business_transactions import (
    EOS_METADATA,
    EosBusinessOperationError,
    SqlAlchemyEosBusinessTransactionCoordinator,
)
from .legal_entities import (
    EosLegalEntityError,
    ProjectCompanyBindingInput,
    SqlAlchemyEosLegalEntityRepository,
)
from .project_applications import (
    EOS_PROJECT_APP_REVISION_TABLE,
    EOS_PROJECT_APPLICATION_TABLE,
    PROJECT_APPLICATION_READ_SCOPE,
    EosProjectApplicationError,
    SqlAlchemyEosProjectApplicationRepository,
)
from .project_budget_bindings import EosProjectBudgetBindingError
from .project_budget_intents import (
    PROJECT_BUDGET_EXPERT_ADVISORY_POLICIES,
    PROJECT_INITIAL_BUDGET_FINANCE_SCOPE,
    EosProjectBudgetIntentError,
    normalize_project_budget_expert_advisory,
    project_budget_intent_from_application,
    project_initial_budget_approval_contract,
)
from .project_entitlement_events import append_project_entitlement_snapshot
from .project_initial_budget_finalizer import (
    EosProjectInitialBudgetFinalizer,
    EosProjectInitialBudgetFinalizerError,
)
from .project_lifecycle_events import append_project_lifecycle_event
from .project_memberships import (
    ProjectMembershipInput,
    SqlAlchemyEosProjectMembershipRepository,
    deterministic_project_membership_id,
)
from .projects import ProjectInput, SqlAlchemyEosProjectRepository

PROJECT_APPLICATION_APPROVAL_SCOPE = "project:application:request-approval"
PROJECT_APPLICATION_APPROVAL_OPERATION = "PROJECT.APPLICATION.REQUEST_APPROVAL"
PROJECT_APPLICATION_APPROVAL_TRANSACTION_TYPE = "PROJECT_APPLICATION"
PROJECT_APPLICATION_APPROVAL_RESUME_PREFIX = "eos.project-application:"
PROJECT_INITIAL_BUDGET_FINANCE_ROLE = "finance_approver"

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}$")
_REQUEST_CODE = re.compile(r"^[A-Z0-9]{4}R[0-9]{6}$")
_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")
_AGENT_PREFIXES = ("agent:", "job:", "service:")


class ProjectCommitteeApproverResolver(Protocol):
    def resolve_project_committee_stage(
        self,
        *,
        tenant_id: str,
        scope_subject_id: str,
        requester_subject_id: str,
        position_type: str,
        stage_order: int,
        stage_count: int,
    ) -> Mapping[str, Any]: ...


EOS_PROJECT_APP_APPROVAL_TABLE = Table(
    "eos_project_app_approval",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("approval_case_id", Uuid(as_uuid=False), primary_key=True),
    Column("application_id", Uuid(as_uuid=False), nullable=False),
    Column("application_revision", Integer, nullable=False),
    Column("approval_policy_id", Uuid(as_uuid=False), nullable=False),
    Column("policy_version", Integer, nullable=False),
    Column("policy_hash", String(71), nullable=False),
    Column("approval_hash", String(71), nullable=False),
    Column("requester_subject_id", String(128), nullable=False),
    Column("state", String(16), nullable=False),
    Column("active_stage_order", Integer, nullable=True),
    Column("stage_count", Integer, nullable=False),
    Column("target_role_ref", String(64), nullable=True),
    Column("budget_intent_hash", String(71), nullable=True),
    Column("composite_approval_hash", String(71), nullable=True),
    Column("expert_advisory_policy", String(16), nullable=True),
    Column("expert_advisory_ref", String(128), nullable=True),
    Column("expert_advisory_hash", String(71), nullable=True),
    Column("expert_advisory_json", Text, nullable=True),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("decided_at", DateTime(timezone=True), nullable=True),
    ForeignKeyConstraint(
        ("tenant_id", "application_id"),
        (
            "eos_project_application.tenant_id",
            "eos_project_application.application_id",
        ),
        name="fk_eos_project_app_approval_application",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "approval_policy_id"),
        ("eos_approval_policy.tenant_id", "eos_approval_policy.approval_policy_id"),
        name="fk_eos_project_app_approval_policy",
    ),
    UniqueConstraint(
        "tenant_id",
        "application_id",
        "application_revision",
        name="ux_eos_project_app_approval_revision",
    ),
    UniqueConstraint(
        "tenant_id",
        "approval_case_id",
        "application_id",
        "application_revision",
        name="ux_eos_project_app_approval_case_lineage",
    ),
    CheckConstraint(
        "state IN ('PENDING', 'APPROVED', 'REJECTED')",
        name="ck_eos_project_app_approval_state",
    ),
    CheckConstraint(
        "stage_count BETWEEN 1 AND 9",
        name="ck_eos_project_app_approval_stage_count",
    ),
    CheckConstraint("version > 0", name="ck_eos_project_app_approval_version"),
    CheckConstraint(
        "application_revision > 0",
        name="ck_eos_project_app_approval_revision",
    ),
    CheckConstraint(
        "(budget_intent_hash IS NULL "
        "AND composite_approval_hash IS NULL "
        "AND expert_advisory_policy IS NULL "
        "AND expert_advisory_ref IS NULL "
        "AND expert_advisory_hash IS NULL "
        "AND expert_advisory_json IS NULL) OR "
        "(budget_intent_hash IS NOT NULL "
        "AND composite_approval_hash IS NOT NULL "
        "AND expert_advisory_policy IN ('DISABLED', 'OPTIONAL', 'REQUIRED') "
        "AND ((expert_advisory_ref IS NULL "
        "AND expert_advisory_hash IS NULL "
        "AND expert_advisory_json IS NULL) OR "
        "(expert_advisory_ref IS NOT NULL "
        "AND expert_advisory_hash IS NOT NULL "
        "AND expert_advisory_json IS NOT NULL)))",
        name="ck_eos_project_app_approval_budget_composite",
    ),
)

EOS_PROJECT_APP_STAGE_BINDING_TABLE = Table(
    "eos_project_app_stage_binding",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("approval_case_id", Uuid(as_uuid=False), primary_key=True),
    Column("application_id", Uuid(as_uuid=False), nullable=False),
    Column("application_revision", Integer, nullable=False),
    Column("stage_order", Integer, primary_key=True),
    Column("line_type", String(16), nullable=False, default="APPROVAL"),
    Column(
        "line_order",
        Integer,
        nullable=False,
        default=lambda context: int(context.get_current_parameters()["stage_order"]),
    ),
    Column("target_role_ref", String(64), nullable=False),
    Column("routing_mode", String(32), nullable=False, default="ORGANIZATION_LADDER"),
    Column("required_authority_role_ref", String(64), nullable=True),
    Column("target_approver_ref", String(128), nullable=True),
    Column("target_org_scope_ref", Uuid(as_uuid=False), nullable=True),
    Column("position_id", Uuid(as_uuid=False), nullable=True),
    Column("position_assignment_id", Uuid(as_uuid=False), nullable=True),
    Column("position_assignment_version", Integer, nullable=True),
    Column("org_unit_version", Integer, nullable=True),
    Column("scope_membership_id", Uuid(as_uuid=False), nullable=True),
    Column("scope_membership_version", Integer, nullable=True),
    Column("resolution_ref", String(128), nullable=False),
    Column("resolution_hash", String(71), nullable=False),
    Column("resolution_json", Text, nullable=False),
    Column("resolved_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        (
            "tenant_id",
            "approval_case_id",
            "application_id",
            "application_revision",
        ),
        (
            "eos_project_app_approval.tenant_id",
            "eos_project_app_approval.approval_case_id",
            "eos_project_app_approval.application_id",
            "eos_project_app_approval.application_revision",
        ),
        name="fk_eos_project_app_stage_binding_case",
    ),
    UniqueConstraint(
        "tenant_id",
        "approval_case_id",
        "target_approver_ref",
        name="ux_eos_project_app_stage_binding_approver",
    ),
    CheckConstraint(
        "stage_order BETWEEN 1 AND 9",
        name="ck_eos_project_app_stage_binding_stage",
    ),
    CheckConstraint(
        "(line_type = 'APPROVAL' AND line_order BETWEEN 1 AND 4) OR "
        "(line_type = 'CONSENT' AND line_order BETWEEN 1 AND 5)",
        name="ck_eos_project_app_stage_binding_line",
    ),
    CheckConstraint(
        "application_revision > 0",
        name="ck_eos_project_app_stage_binding_revision",
    ),
    CheckConstraint(
        "(line_type = 'APPROVAL' "
        "AND routing_mode = 'ORGANIZATION_LADDER' "
        "AND required_authority_role_ref IS NULL "
        "AND target_approver_ref IS NOT NULL "
        "AND target_org_scope_ref IS NOT NULL "
        "AND position_id IS NOT NULL "
        "AND position_assignment_id IS NOT NULL "
        "AND position_assignment_version > 0 "
        "AND org_unit_version > 0 "
        "AND scope_membership_id IS NOT NULL "
        "AND scope_membership_version > 0) OR "
        "(line_type = 'CONSENT' "
        "AND routing_mode = 'AUTHORITY_ROLE' "
        "AND required_authority_role_ref IS NOT NULL "
        "AND target_approver_ref IS NULL "
        "AND target_org_scope_ref IS NULL "
        "AND position_id IS NULL "
        "AND position_assignment_id IS NULL "
        "AND position_assignment_version IS NULL "
        "AND org_unit_version IS NULL "
        "AND scope_membership_id IS NULL "
        "AND scope_membership_version IS NULL)",
        name="ck_eos_project_app_stage_binding_versions",
    ),
)

EOS_PROJECT_APP_DECISION_TABLE = Table(
    "eos_project_app_decision",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("approval_case_id", Uuid(as_uuid=False), primary_key=True),
    Column("application_id", Uuid(as_uuid=False), nullable=False),
    Column("application_revision", Integer, nullable=False),
    Column("stage_order", Integer, primary_key=True),
    Column("line_type", String(16), nullable=False, default="APPROVAL"),
    Column(
        "line_order",
        Integer,
        nullable=False,
        default=lambda context: int(context.get_current_parameters()["stage_order"]),
    ),
    Column("wc_work_item_id", Uuid(as_uuid=False), nullable=False),
    Column("wc_decision_id", Uuid(as_uuid=False), nullable=False),
    Column("wc_event_id", Uuid(as_uuid=False), nullable=False),
    Column("wc_outbox_id", Uuid(as_uuid=False), nullable=False),
    Column("decision", String(16), nullable=False),
    Column("decision_version", Integer, nullable=False),
    Column("decided_by", String(128), nullable=False),
    Column("decision_comment", Text, nullable=True),
    Column("wc_oa_decision_ref", String(128), nullable=False),
    Column("wc_authorization_revision_hash", String(71), nullable=False),
    Column("oa_decision_ref", String(128), nullable=False),
    Column("authorization_revision_hash", String(71), nullable=False),
    Column("authorization_checked_at", DateTime(timezone=True), nullable=False),
    Column("decided_at", DateTime(timezone=True), nullable=False),
    Column("decision_hash", String(71), nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        (
            "tenant_id",
            "approval_case_id",
            "application_id",
            "application_revision",
        ),
        (
            "eos_project_app_approval.tenant_id",
            "eos_project_app_approval.approval_case_id",
            "eos_project_app_approval.application_id",
            "eos_project_app_approval.application_revision",
        ),
        name="fk_eos_project_app_decision_approval",
    ),
    UniqueConstraint(
        "tenant_id", "wc_work_item_id", name="ux_eos_project_app_decision_work_item"
    ),
    UniqueConstraint(
        "tenant_id", "wc_decision_id", name="ux_eos_project_app_decision_decision"
    ),
    UniqueConstraint(
        "tenant_id", "wc_event_id", name="ux_eos_project_app_decision_event"
    ),
    UniqueConstraint(
        "tenant_id", "decision_hash", name="ux_eos_project_app_decision_hash"
    ),
    CheckConstraint(
        "decision IN ('APPROVE', 'REJECT')",
        name="ck_eos_project_app_decision_action",
    ),
    CheckConstraint(
        "stage_order BETWEEN 1 AND 9",
        name="ck_eos_project_app_decision_stage",
    ),
    CheckConstraint(
        "(line_type = 'APPROVAL' AND line_order BETWEEN 1 AND 4) OR "
        "(line_type = 'CONSENT' AND line_order BETWEEN 1 AND 5)",
        name="ck_eos_project_app_decision_line",
    ),
    CheckConstraint("decision_version = 1", name="ck_eos_project_app_decision_version"),
    CheckConstraint(
        "application_revision > 0",
        name="ck_eos_project_app_decision_revision",
    ),
)


class EosProjectApplicationApprovalError(RuntimeError):
    def __init__(
        self,
        error_code: str,
        detail: str,
        *,
        status_code: int,
        retryable: bool = False,
    ) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        self.retryable = retryable
        super().__init__(detail)


def project_application_approval_case_id(
    application_id: str, application_revision: int
) -> str:
    identity = _uuid("application_id", application_id)
    revision = _positive_int("application_revision", application_revision)
    if revision == 1:
        return identity
    return str(uuid5(uuid.UUID(identity), f"approval-case:{revision}"))


def project_application_approval_line_revision_id(
    application_id: str, application_revision: int
) -> str:
    identity = _uuid("application_id", application_id)
    revision = _positive_int("application_revision", application_revision)
    return str(uuid5(uuid.UUID(identity), f"approval-line:{revision}"))


class EosProjectApplicationApprovalService:
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        authorization_source: AuthorizationSource,
        wc_client: WcApprovalWorkItemClient,
        approver_resolver: ProjectCommitteeApproverResolver,
        project_agent_profile_policy_ref: str,
        expert_advisory_policy: str = "OPTIONAL",
        initial_budget_finalizer: EosProjectInitialBudgetFinalizer | None = None,
        clock=None,
    ) -> None:
        self._session_factory = session_factory
        self._authorization_source = authorization_source
        self._wc_client = wc_client
        self._approver_resolver = approver_resolver
        self._project_agent_profile_policy_ref = _text(
            "project_agent_profile_policy_ref", project_agent_profile_policy_ref, 256
        )
        if expert_advisory_policy not in PROJECT_BUDGET_EXPERT_ADVISORY_POLICIES:
            raise ValueError("expert_advisory_policy is unsupported")
        self._expert_advisory_policy = expert_advisory_policy
        self._clock = clock or (lambda: datetime.now(UTC))
        self._applications = SqlAlchemyEosProjectApplicationRepository(session_factory)
        self._approval_lines = SqlAlchemyEosApprovalLineRevisionRepository(
            session_factory
        )
        self._reference_router = EosApprovalLineWcRouter(
            line_revisions=self._approval_lines,
            progress=None,
            wc_client=wc_client,
        )
        self._projects = SqlAlchemyEosProjectRepository(session_factory)
        self._memberships = SqlAlchemyEosProjectMembershipRepository(session_factory)
        self._legal_entities = SqlAlchemyEosLegalEntityRepository(session_factory)
        self._initial_budget_finalizer = initial_budget_finalizer or (
            EosProjectInitialBudgetFinalizer(
                session_factory=session_factory,
                coordinator=SqlAlchemyEosBusinessTransactionCoordinator(
                    session_factory,
                    clock=self._clock,
                ),
            )
        )

    def request_approval(
        self,
        *,
        tenant_id: str,
        project_request_code: str,
        approval_policy_id: str | None,
        expected_version: int,
        requester_subject_id: str,
        expert_advisory_evidence: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        tenant = _tenant_id(tenant_id)
        request_code = _request_code(project_request_code)
        policy_id = (
            _uuid("approval_policy_id", approval_policy_id)
            if approval_policy_id is not None
            else None
        )
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        expected = _positive_int("expected_version", expected_version)
        authorization = self._authorize(
            tenant_id=tenant,
            subject_id=requester,
            required_scope=PROJECT_APPLICATION_APPROVAL_SCOPE,
        )
        now = _aware_datetime("clock", self._clock())
        try:
            with self._session_factory.begin() as session:
                application = _load_application_by_code(
                    session,
                    tenant_id=tenant,
                    request_code=request_code,
                    for_update=True,
                )
                if application is None:
                    raise _not_found("Project application was not found")
                if application["applicant_subject_id"] != requester:
                    raise _denied("Only the Project applicant may request approval")
                if application["state"] != "SUBMITTED":
                    raise _conflict(
                        "Only a SUBMITTED Project application can request approval"
                    )
                if int(application["version"]) != expected:
                    raise _conflict("Project application version changed concurrently")
                revision = _load_current_revision(session, application)
                budget_context = _initial_budget_approval_context(
                    revision=revision,
                    expert_advisory_policy=self._expert_advisory_policy,
                    expert_advisory_evidence=expert_advisory_evidence,
                    effective_at=now,
                )
                existing = _load_approval(
                    session,
                    tenant_id=tenant,
                    application_id=str(application["application_id"]),
                    application_revision=int(application["current_revision"]),
                    for_update=True,
                )
                if existing is not None:
                    if (
                        policy_id is not None
                        and str(existing["approval_policy_id"]) != policy_id
                        or existing["requester_subject_id"] != requester
                    ):
                        raise _conflict(
                            "Approval request replay changed immutable semantics"
                        )
                    _require_budget_approval_replay(existing, budget_context)
                    state = _load_state(session, application, existing)
                else:
                    if policy_id is None:
                        policy_id = _resolve_project_application_policy_id(
                            session,
                            tenant_id=tenant,
                            effective_at=now,
                        )
                    policy, stages = _load_policy(session, tenant, policy_id)
                    _require_project_application_policy(
                        policy,
                        stages,
                        now,
                        composite_contract=budget_context["composite_contract"],
                    )
                    stage_bindings = self._resolve_stage_bindings(
                        application=application,
                        stages=stages,
                        resolved_at=now,
                    )
                    approval_identity = {
                        "tenant_id": tenant,
                        "approval_case_id": project_application_approval_case_id(
                            str(application["application_id"]),
                            int(application["current_revision"]),
                        ),
                        "application_id": str(application["application_id"]),
                        "application_revision": int(application["current_revision"]),
                        "requester_subject_id": requester,
                        "stage_count": len(stages),
                    }
                    stage_binding_records = [
                        _stage_binding_record(
                            approval=approval_identity,
                            stage=stage,
                            scope_subject_id=str(
                                application["project_manager_subject_id"]
                            ),
                            resolution=binding,
                        )
                        for stage, binding in zip(
                            stages, stage_bindings, strict=True
                        )
                    ]
                    line_revision = self._approval_lines.freeze_in_session(
                        session,
                        ApprovalLineRevisionInput(
                            tenant_id=tenant,
                            line_revision_id=project_application_approval_line_revision_id(
                                str(application["application_id"]),
                                int(application["current_revision"]),
                            ),
                            idempotency_key=(
                                "project-application-approval-line:"
                                f"{application['application_id']}:"
                                f"{application['current_revision']}"
                            ),
                            document_kind="PROJECT.APPLICATION",
                            document_id=str(application["application_id"]),
                            document_revision=int(application["current_revision"]),
                            document_hash=str(revision["request_hash"]),
                            approval_policy_id=policy_id,
                            policy_version=int(policy["version"]),
                            policy_hash=str(policy["policy_hash"]),
                            requester_subject_id=requester,
                            requester_org_authority_hash=_authorization_revision(
                                authorization
                            ),
                            entries=self._approval_line_entries(
                                tenant_id=tenant,
                                requester_subject_id=requester,
                                revision=revision,
                                stages=stages,
                                stage_binding_records=stage_binding_records,
                            ),
                            created_by=requester,
                        ),
                    )
                    approval_hash = semantic_sha256_hash_ref(
                        {
                            "schema_version": "eos_project_application_approval.v1",
                            "tenant_id": tenant,
                            "application_id": str(application["application_id"]),
                            "project_request_code": request_code,
                            "application_revision": application["current_revision"],
                            "application_request_hash": revision["request_hash"],
                            "approval_policy_id": policy_id,
                            "policy_version": policy["version"],
                            "policy_hash": policy["policy_hash"],
                            "stages": [
                                {
                                    "stage_order": stage["stage_order"],
                                    "position_type": stage["position_type"],
                                    "routing_mode": stage.get(
                                        "routing_mode", "ORGANIZATION_LADDER"
                                    ),
                                    "authority_role": stage.get("authority_role"),
                                    "quorum_count": stage["quorum_count"],
                                    "separation_policy": stage["separation_policy"],
                                    "approver_resolution_hash": binding[
                                        "resolution_hash"
                                    ],
                                }
                                for stage, binding in zip(
                                    stages, stage_bindings, strict=True
                                )
                            ],
                            "requester_subject_id": requester,
                            "authorization_revision_hash": _authorization_revision(
                                authorization
                            ),
                            "approval_line_revision_id": line_revision[
                                "line_revision_id"
                            ],
                            "approval_line_revision_hash": line_revision[
                                "semantic_hash"
                            ],
                            "composite_approval_contract": budget_context[
                                "composite_contract"
                            ],
                            "expert_advisory_hash": (
                                budget_context["expert_advisory"] or {}
                            ).get("evidence_hash"),
                        }
                    )
                    record = {
                        "tenant_id": tenant,
                        "approval_case_id": approval_identity["approval_case_id"],
                        "application_id": str(application["application_id"]),
                        "application_revision": int(application["current_revision"]),
                        "approval_policy_id": policy_id,
                        "policy_version": policy["version"],
                        "policy_hash": policy["policy_hash"],
                        "approval_hash": approval_hash,
                        "requester_subject_id": requester,
                        "state": "PENDING",
                        "active_stage_order": 1,
                        "stage_count": len(stages),
                        "target_role_ref": approval_stage_role_ref(stages[0]),
                        "budget_intent_hash": budget_context["budget_intent_hash"],
                        "composite_approval_hash": (
                            budget_context["composite_contract"] or {}
                        ).get("approval_contract_hash"),
                        "expert_advisory_policy": budget_context[
                            "expert_advisory_policy"
                        ],
                        "expert_advisory_ref": (
                            budget_context["expert_advisory"] or {}
                        ).get("evidence_ref"),
                        "expert_advisory_hash": (
                            budget_context["expert_advisory"] or {}
                        ).get("evidence_hash"),
                        "expert_advisory_json": (
                            canonical_json(budget_context["expert_advisory"])
                            if budget_context["expert_advisory"] is not None
                            else None
                        ),
                        "version": 1,
                        "created_at": now,
                        "updated_at": now,
                        "decided_at": None,
                    }
                    session.execute(
                        EOS_PROJECT_APP_APPROVAL_TABLE.insert().values(**record)
                    )
                    session.execute(
                        EOS_PROJECT_APP_STAGE_BINDING_TABLE.insert(),
                        stage_binding_records,
                    )
                    state = _load_state(session, application, record)
        except EosProjectApplicationApprovalError:
            raise
        except EosApprovalLineError as exc:
            if exc.status_code == 503:
                raise _unavailable(exc.detail) from exc
            if exc.status_code == 403:
                raise _denied(exc.detail) from exc
            raise _conflict(exc.detail) from exc
        except IntegrityError as exc:
            raise _conflict(
                "Project application approval changed concurrently"
            ) from exc
        except SQLAlchemyError as exc:
            raise _unavailable(
                "Project application approval persistence is unavailable"
            ) from exc
        return self._receipt(state, created=existing is None)

    def _approval_line_entries(
        self,
        *,
        tenant_id: str,
        requester_subject_id: str,
        revision: Mapping[str, Any],
        stages: list[Mapping[str, Any]],
        stage_binding_records: list[Mapping[str, Any]],
    ) -> tuple[ApprovalLineEntryInput, ...]:
        entries: list[ApprovalLineEntryInput] = []
        blocking_subjects = {requester_subject_id}
        for stage, binding in zip(stages, stage_binding_records, strict=True):
            line_type = str(binding["line_type"])
            routing_mode = str(binding["routing_mode"])
            principal_ref = binding.get("target_approver_ref")
            if principal_ref is not None:
                principal_ref = _scoped_id("target_approver_ref", principal_ref)
                blocking_subjects.add(principal_ref)
            entries.append(
                ApprovalLineEntryInput(
                    line_type=line_type,
                    line_order=int(stage.get("line_order") or stage["stage_order"]),
                    execution_order=int(stage["stage_order"]),
                    routing_mode=routing_mode,
                    position_type=(
                        str(stage["position_type"])
                        if line_type == "APPROVAL"
                        else None
                    ),
                    principal_ref=principal_ref,
                    authority_role=(
                        approval_stage_role_ref(stage)
                        if line_type == "CONSENT"
                        else None
                    ),
                    authority_hash=_hash_ref(
                        "resolution_hash", binding.get("resolution_hash")
                    ),
                )
            )
        references = revision["payload"].get("reference_subject_ids", [])
        if not isinstance(references, list) or len(references) > 5:
            raise _conflict("Project application reference line is malformed")
        seen = set(blocking_subjects)
        for line_order, raw_subject_id in enumerate(references, start=1):
            subject_id = _scoped_id("reference_subject_id", raw_subject_id)
            if subject_id in seen:
                raise _conflict(
                    "Project reference recipient duplicates a blocking principal"
                )
            authority = self._reference_authority(
                tenant_id=tenant_id,
                subject_id=subject_id,
            )
            entries.append(
                ApprovalLineEntryInput(
                    line_type="REFERENCE",
                    line_order=line_order,
                    routing_mode="REFERENCE",
                    principal_ref=subject_id,
                    mandatory=False,
                    authority_hash=approval_subject_authority_hash(authority),
                )
            )
            seen.add(subject_id)
        return tuple(entries)

    def _reference_authority(
        self, *, tenant_id: str, subject_id: str
    ) -> dict[str, Any]:
        try:
            value = self._authorization_source.effective_authorization(
                tenant_id=tenant_id,
                subject_id=subject_id,
            )
        except AuthorizationSubjectDenied as exc:
            raise _denied("OA denied a Project reference recipient") from exc
        except Exception as exc:
            raise _unavailable(
                "OA Project reference authority is unavailable"
            ) from exc
        if not isinstance(value, Mapping):
            raise _unavailable("OA Project reference authority is malformed")
        roles = value.get("roles")
        scopes = value.get("scopes")
        if (
            value.get("active") is not True
            or value.get("tenant_id") != tenant_id
            or value.get("subject_id") != subject_id
        ):
            raise _denied(
                "OA denied an inactive, unknown, or cross-tenant reference recipient"
            )
        if (
            isinstance(roles, (str, bytes))
            or not isinstance(roles, (list, tuple, set, frozenset))
            or isinstance(scopes, (str, bytes))
            or not isinstance(scopes, (list, tuple, set, frozenset))
        ):
            raise _unavailable("OA Project reference authority is malformed")
        return {
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "roles": sorted(str(item) for item in roles),
            "scopes": sorted(str(item) for item in scopes),
            "revision_hash": _authorization_revision(value),
        }

    def _resolve_stage_bindings(
        self,
        *,
        application: Mapping[str, Any],
        stages: list[Mapping[str, Any]],
        resolved_at: datetime,
    ) -> tuple[Mapping[str, Any], ...]:
        try:
            return tuple(
                _resolve_project_application_stage(
                    approver_resolver=self._approver_resolver,
                    application=application,
                    stage=stage,
                    stage_count=len(stages),
                    resolved_at=resolved_at,
                )
                for stage in stages
            )
        except EosApproverResolutionError as exc:
            if exc.status_code == 503:
                raise _unavailable(exc.detail) from exc
            raise _conflict(exc.detail) from exc

    def get_review_display(
        self,
        *,
        tenant_id: str,
        project_request_code: str,
    ) -> dict[str, Any]:
        tenant = _tenant_id(tenant_id)
        request_code = _request_code(project_request_code)
        try:
            with self._session_factory() as session:
                application = _load_application_by_code(
                    session,
                    tenant_id=tenant,
                    request_code=request_code,
                )
                if application is None:
                    raise _not_found("Project application was not found")
                approval = _load_approval(
                    session,
                    tenant_id=tenant,
                    application_id=str(application["application_id"]),
                    application_revision=int(application["current_revision"]),
                )
                if approval is None:
                    raise _not_found("Project application approval was not found")
                state = _load_state(session, application, approval)
                return _project_application_review_display(state)
        except EosProjectApplicationApprovalError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable(
                "Project application approval review is unavailable"
            ) from exc

    def resolve_requester_rejection_receipts(
        self,
        *,
        tenant_id: str,
        requester_subject_id: str,
        project_request_codes: list[str],
    ) -> dict[str, Any]:
        tenant = _tenant_id(tenant_id)
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        self._authorize(
            tenant_id=tenant,
            subject_id=requester,
            required_scope=PROJECT_APPLICATION_READ_SCOPE,
        )
        if not project_request_codes or len(project_request_codes) > 100:
            raise _invalid(
                "Project rejection receipt request must contain 1..100 codes"
            )
        request_codes = [_request_code(value) for value in project_request_codes]
        if len(set(request_codes)) != len(request_codes):
            raise _invalid("Project rejection receipt request contains duplicate codes")
        try:
            with self._session_factory() as session:
                rows = (
                    session.execute(
                        select(EOS_PROJECT_APPLICATION_TABLE).where(
                            EOS_PROJECT_APPLICATION_TABLE.c.tenant_id == tenant,
                            EOS_PROJECT_APPLICATION_TABLE.c.project_request_code.in_(
                                request_codes
                            ),
                        )
                    )
                    .mappings()
                    .all()
                )
                by_code = {str(row["project_request_code"]): row for row in rows}
                if set(by_code) != set(request_codes):
                    raise _not_found("Project application was not found")
                items = []
                for code in request_codes:
                    application = by_code[code]
                    if application["applicant_subject_id"] != requester:
                        raise _denied(
                            "Project rejection receipt is outside requester scope"
                        )
                    decision = (
                        session.execute(
                            select(EOS_PROJECT_APP_DECISION_TABLE)
                            .where(
                                EOS_PROJECT_APP_DECISION_TABLE.c.tenant_id == tenant,
                                EOS_PROJECT_APP_DECISION_TABLE.c.application_id
                                == application["application_id"],
                                EOS_PROJECT_APP_DECISION_TABLE.c.decision == "REJECT",
                            )
                            .order_by(
                                EOS_PROJECT_APP_DECISION_TABLE.c.application_revision.desc(),
                                EOS_PROJECT_APP_DECISION_TABLE.c.stage_order.desc(),
                            )
                        )
                        .mappings()
                        .first()
                    )
                    if decision is None:
                        if application["state"] == "REJECTED":
                            raise _unavailable(
                                "Project application rejection receipt is unavailable"
                            )
                        raise _conflict(
                            "Project application does not have a terminal rejection"
                        )
                    approval = _load_approval(
                        session,
                        tenant_id=tenant,
                        approval_case_id=str(decision["approval_case_id"]),
                    )
                    if approval is None or approval["state"] != "REJECTED":
                        raise _unavailable(
                            "Project application rejection case is unavailable"
                        )
                    reason = _optional_text(
                        "decision_comment", decision["decision_comment"], 2000
                    )
                    if reason is None:
                        raise _unavailable(
                            "Project application rejection reason is unavailable"
                        )
                    if approval["decided_at"] != decision["decided_at"]:
                        raise _unavailable(
                            "Project application rejection timestamp is inconsistent"
                        )
                    if (
                        application["state"] == "REJECTED"
                        and application["decided_at"] != decision["decided_at"]
                    ):
                        raise _unavailable(
                            "Project application rejection timestamp is inconsistent"
                        )
                    items.append(
                        {
                            "project_request_code": code,
                            "rejected_at": _timestamp(decision["decided_at"]),
                            "rejection_reason": reason,
                            "stage_order": int(decision["stage_order"]),
                        }
                    )
                return {
                    "schema_version": (
                        "eos_project_application_rejection_receipt_list.v1"
                    ),
                    "items": items,
                }
        except EosProjectApplicationApprovalError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable(
                "Project application rejection receipt is unavailable"
            ) from exc

    def ingest_wc_delivery(self, delivery: Mapping[str, Any]) -> dict[str, Any]:
        admitted = _admit_delivery(delivery)
        replay = self._load_replay(admitted)
        if replay is not None:
            return self._receipt(replay, created=False, admitted=admitted)
        authorization = self._authorize(
            tenant_id=admitted["tenant_id"],
            subject_id=admitted["decided_by"],
            required_scope="approval:decide",
        )
        recorded_at = _aware_datetime("clock", self._clock())
        try:
            with self._session_factory.begin() as session:
                application = _load_application_by_id(
                    session,
                    tenant_id=admitted["tenant_id"],
                    application_id=admitted["application_id"],
                    for_update=True,
                )
                approval = _load_approval(
                    session,
                    tenant_id=admitted["tenant_id"],
                    approval_case_id=admitted["approval_case_id"],
                    for_update=True,
                )
                if application is None or approval is None:
                    raise _not_found("Project application approval was not found")
                state = _load_state(session, application, approval)
                _require_delivery_boundary(state, admitted)
                _require_approver_authorization(
                    authorization,
                    tenant_id=admitted["tenant_id"],
                    decided_by=admitted["decided_by"],
                    stage_binding=state["stage_binding"],
                )
                if application["applicant_subject_id"] == admitted["decided_by"]:
                    raise _denied(
                        "Project applicant cannot approve the same application"
                    )
                if admitted["decision"] == "APPROVE" and admitted["stage_order"] == int(
                    approval["stage_count"]
                ):
                    revision = _load_current_revision(session, application)
                    self._require_active_project_parties(
                        tenant_id=admitted["tenant_id"],
                        parties=_project_parties(application, revision["payload"]),
                    )
                existing = _load_decision_by_identity(session, admitted)
                if existing is not None:
                    if existing["decision_hash"] != admitted["decision_hash"]:
                        raise _conflict(
                            "WC decision replay changed immutable semantics"
                        )
                    created = False
                else:
                    decision = _decision_record(
                        admitted,
                        stage_binding=state["stage_binding"],
                        authorization=authorization,
                        recorded_at=recorded_at,
                    )
                    session.execute(
                        EOS_PROJECT_APP_DECISION_TABLE.insert().values(**decision)
                    )
                    _advance_approval(
                        session,
                        applications=self._applications,
                        projects=self._projects,
                        memberships=self._memberships,
                        legal_entities=self._legal_entities,
                        application=application,
                        approval=approval,
                        admitted=admitted,
                        recorded_at=recorded_at,
                        project_agent_profile_policy_ref=(
                            self._project_agent_profile_policy_ref
                        ),
                        initial_budget_finalizer=self._initial_budget_finalizer,
                    )
                    created = True
            state = self._load_current_state(admitted)
        except EosProjectApplicationApprovalError:
            raise
        except (
            EosBudgetBookError,
            EosBudgetError,
            EosBudgetRequestError,
            EosBusinessOperationError,
            EosProjectBudgetBindingError,
            EosProjectInitialBudgetFinalizerError,
        ) as exc:
            raise EosProjectApplicationApprovalError(
                getattr(exc, "error_code", "EOS_PROJECT_INITIAL_BUDGET_FAILED"),
                getattr(exc, "detail", str(exc)),
                status_code=getattr(exc, "status_code", 409),
                retryable=getattr(exc, "retryable", False),
            ) from exc
        except (EosLegalEntityError, EosProjectApplicationError, IntegrityError) as exc:
            raise _conflict(
                "Project application approval changed concurrently"
            ) from exc
        except SQLAlchemyError as exc:
            raise _unavailable(
                "Project application approval persistence is unavailable"
            ) from exc
        return self._receipt(state, created=created, admitted=admitted)

    def _authorize(
        self, *, tenant_id: str, subject_id: str, required_scope: str
    ) -> Mapping[str, Any]:
        try:
            value = self._authorization_source.effective_authorization(
                tenant_id=tenant_id, subject_id=subject_id
            )
        except AuthorizationSubjectDenied as exc:
            raise _denied("OA denied Project application approval authority") from exc
        except Exception as exc:
            raise _unavailable(
                "OA Project application authority is unavailable"
            ) from exc
        if not isinstance(value, Mapping):
            raise _denied("OA Project application authority is malformed")
        scopes = value.get("scopes")
        if (
            value.get("active") is not True
            or value.get("tenant_id") != tenant_id
            or value.get("subject_id") != subject_id
            or not isinstance(scopes, (list, tuple, set, frozenset))
            or required_scope not in scopes
        ):
            raise _denied("OA denied Project application approval authority")
        _authorization_revision(value)
        return dict(value)

    def _require_active_project_parties(
        self,
        *,
        tenant_id: str,
        parties: tuple[tuple[str, str], ...],
    ) -> None:
        for subject_id, _member_role in parties:
            try:
                value = self._authorization_source.effective_authorization(
                    tenant_id=tenant_id,
                    subject_id=subject_id,
                )
            except AuthorizationSubjectDenied as exc:
                raise _denied("OA denied an inactive or unknown Project party") from exc
            except Exception as exc:
                raise _unavailable(
                    "OA Project party validation is unavailable"
                ) from exc
            if (
                not isinstance(value, Mapping)
                or value.get("active") is not True
                or value.get("tenant_id") != tenant_id
                or value.get("subject_id") != subject_id
            ):
                raise _denied(
                    "OA denied an inactive, unknown, or cross-tenant Project party"
                )

    def _load_replay(self, admitted: Mapping[str, Any]) -> dict[str, Any] | None:
        try:
            with self._session_factory() as session:
                existing = _load_decision_by_identity(session, admitted)
                if existing is None:
                    return None
                if existing["decision_hash"] != admitted["decision_hash"]:
                    raise _conflict("WC decision replay changed immutable semantics")
                application = _load_application_by_id(
                    session,
                    tenant_id=admitted["tenant_id"],
                    application_id=admitted["application_id"],
                )
                approval = _load_approval(
                    session,
                    tenant_id=admitted["tenant_id"],
                    approval_case_id=admitted["approval_case_id"],
                )
                if application is None or approval is None:
                    raise _not_found("Project application approval was not found")
                return _load_state(session, application, approval)
        except EosProjectApplicationApprovalError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable(
                "Project application approval persistence is unavailable"
            ) from exc

    def _load_current_state(self, admitted: Mapping[str, Any]) -> dict[str, Any]:
        with self._session_factory() as session:
            application = _load_application_by_id(
                session,
                tenant_id=admitted["tenant_id"],
                application_id=admitted["application_id"],
            )
            approval = _load_approval(
                session,
                tenant_id=admitted["tenant_id"],
                approval_case_id=admitted.get(
                    "approval_case_id", admitted["application_id"]
                ),
            )
            if application is None or approval is None:
                raise _not_found("Project application approval was not found")
            return _load_state(session, application, approval)

    def _receipt(
        self,
        state: Mapping[str, Any],
        *,
        created: bool,
        admitted: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        approval = state["approval"]
        publication = None
        if approval["state"] == "PENDING":
            expected = project_application_approval_work_item(state)
            try:
                publication = self._wc_client.create_or_get(expected)
            except Exception as exc:
                raise _unavailable(
                    "WC Project committee publication is unavailable"
                ) from exc
            _require_wc_publication(publication, expected)
        application = state["application"]
        line_revision_id = project_application_approval_line_revision_id(
            str(application["application_id"]),
            int(approval["application_revision"]),
        )
        try:
            line_revision = self._approval_lines.get(
                tenant_id=str(application["tenant_id"]),
                line_revision_id=line_revision_id,
            )
        except EosApprovalLineError as exc:
            raise _unavailable(
                "Project approval line persistence is unavailable"
            ) from exc
        reference_publication = None
        if line_revision is not None:
            try:
                reference_publication = self._reference_router.route_references(
                    ApprovalLineWcRoutingRequest(
                        tenant_id=str(application["tenant_id"]),
                        line_revision_id=line_revision_id,
                        business_operation_id=str(application["application_id"]),
                        protected_request_ref=(
                            "eos.project-application:"
                            f"{application['project_request_code']}"
                        ),
                        title="Project application reference",
                        display_safe_summary={
                            "project_request_code": application[
                                "project_request_code"
                            ],
                            "name": state["revision"]["payload"]["name"],
                            "purpose_type": application["purpose_type"],
                            "application_revision": approval[
                                "application_revision"
                            ],
                        },
                        target_org_scope_ref=str(
                            state["revision"]["payload"]["company_id"]
                        ),
                        target_project_scope_ref=str(
                            application["project_request_code"]
                        ),
                        created_at=_as_utc(approval["created_at"]),
                    )
                )
            except EosApprovalLineWcError as exc:
                if exc.status_code == 409:
                    raise _conflict(exc.detail) from exc
                raise _unavailable(exc.detail) from exc
        application_state = (
            "REJECTED" if approval["state"] == "REJECTED" else application["state"]
        )
        outbox_id = admitted["wc_outbox_id"] if admitted else None
        event_id = admitted["wc_event_id"] if admitted else None
        return {
            "schema_version": "eos_project_application_approval_receipt.v1",
            "created": created,
            "approval_domain": "BUSINESS_FORMAL",
            "approval_case_id": str(approval["approval_case_id"]),
            "project_request_code": application["project_request_code"],
            "application_revision": approval["application_revision"],
            "application_state": application_state,
            "approval_state": approval["state"],
            "active_stage_order": approval["active_stage_order"],
            "stage_count": approval["stage_count"],
            "approved_project_code": application["approved_project_code"],
            "outbox_id": outbox_id,
            "event_id": event_id,
            "wc_outbox_id": outbox_id,
            "wc_event_id": event_id,
            "wc_publication": publication,
            "approval_line_revision": line_revision,
            "reference_publication": reference_publication,
        }


def is_project_application_approval_delivery(payload: Mapping[str, Any]) -> bool:
    work_item = payload.get("work_item")
    if not isinstance(work_item, Mapping):
        return False
    target = work_item.get("resume_target_ref")
    return isinstance(target, str) and target.startswith(
        PROJECT_APPLICATION_APPROVAL_RESUME_PREFIX
    )


def project_application_approval_work_item(state: Mapping[str, Any]) -> dict[str, Any]:
    application = state["application"]
    approval = state["approval"]
    binding = state.get("stage_binding")
    stage = approval["active_stage_order"]
    if (
        approval["state"] != "PENDING"
        or stage is None
        or not isinstance(binding, Mapping)
    ):
        raise _conflict("Project application approval has no publishable stage")
    source_ref = _approval_resume_target(application, approval, int(stage))
    routing_mode = str(binding.get("routing_mode") or "ORGANIZATION_LADDER")
    semantic = {
        "schema_version": "eos_project_application_wc_binding.v1",
        "tenant_id": application["tenant_id"],
        "application_id": str(application["application_id"]),
        "project_request_code": application["project_request_code"],
        "application_revision": approval["application_revision"],
        "application_request_hash": state["revision"]["request_hash"],
        "approval_hash": approval["approval_hash"],
        "approval_policy_id": str(approval["approval_policy_id"]),
        "policy_hash": approval["policy_hash"],
        "active_stage_order": stage,
        "stage_count": approval["stage_count"],
        "target_role_ref": approval["target_role_ref"],
        "approver_resolution_ref": binding["resolution_ref"],
        "approver_resolution_hash": binding["resolution_hash"],
        "requester_subject_id": approval["requester_subject_id"],
    }
    if routing_mode == "AUTHORITY_ROLE":
        semantic.update(
            routing_mode="AUTHORITY_ROLE_POOL",
            required_authority_role_ref=binding["required_authority_role_ref"],
            target_approver_ref=None,
            target_org_scope_ref=None,
        )
    else:
        semantic.update(
            target_approver_ref=binding["target_approver_ref"],
            target_org_scope_ref=binding["target_org_scope_ref"],
            position_id=str(binding["position_id"]),
            position_assignment_id=str(binding["position_assignment_id"]),
            position_assignment_version=binding["position_assignment_version"],
            org_unit_version=binding["org_unit_version"],
            scope_membership_id=str(binding["scope_membership_id"]),
            scope_membership_version=binding["scope_membership_version"],
        )
    if not _is_legacy_revision_one_case(application, approval):
        semantic["approval_case_id"] = str(approval["approval_case_id"])
    summary = canonical_json(
        {
            "purpose": "PROJECT_APPLICATION",
            "project_request_code": application["project_request_code"],
            "name": state["revision"]["payload"]["name"],
            "purpose_type": application["purpose_type"],
            "requester_subject_id": approval["requester_subject_id"],
            "project_owner_subject_id": application["project_owner_subject_id"],
            "project_manager_subject_id": application["project_manager_subject_id"],
            "stage_order": stage,
            "stage_count": approval["stage_count"],
        }
    )
    work_item = {
        "schema_version": "wc_approval_work_item.v1",
        "tenant_id": application["tenant_id"],
        "approval_work_item_id": str(
            uuid5(
                NAMESPACE_URL,
                "https://nex-platform.local/wc/project-application/"
                f"{application['tenant_id']}/{approval['approval_case_id']}/{stage}",
            )
        ),
        "approval_domain": "BUSINESS_FORMAL",
        "source_ref": source_ref,
        "semantic_hash": semantic_sha256_hash_ref(semantic),
        "title": f"Approve Project application: {application['project_request_code']}",
        "display_safe_summary": summary,
        "approval_provider_type": "EOS",
        "approval_target_ref": (
            f"eos.project-application:{application['project_request_code']}"
        ),
        "target_approver_ref": binding["target_approver_ref"],
        "target_role_ref": approval["target_role_ref"],
        "target_org_scope_ref": (
            str(binding["target_org_scope_ref"])
            if binding["target_org_scope_ref"] is not None
            else None
        ),
        "target_project_scope_ref": None,
        "agent_execution_id": None,
        "executable_step_id": None,
        "nsl_execution_id": None,
        "business_operation_id": str(application["application_id"]),
        "approval_request_id": str(approval["approval_case_id"]),
        "protected_request_ref": application["project_request_code"],
        "resume_target_ref": source_ref,
        "state": "PENDING",
        "created_at": _timestamp(approval["updated_at"]),
        "expires_at": None,
        "version": approval["version"],
    }
    if routing_mode == "AUTHORITY_ROLE":
        work_item.update(
            requester_subject_ref=approval["requester_subject_id"],
            routing_mode="AUTHORITY_ROLE_POOL",
            required_authority_role_ref=binding["required_authority_role_ref"],
        )
    return work_item


def _approval_resume_target(
    application: Mapping[str, Any], approval: Mapping[str, Any], stage_order: int
) -> str:
    application_id = str(application["application_id"])
    approval_case_id = str(approval["approval_case_id"])
    application_revision = int(approval["application_revision"])
    if _is_legacy_revision_one_case(application, approval):
        return (
            f"{PROJECT_APPLICATION_APPROVAL_RESUME_PREFIX}{application_id}:"
            f"stage:{stage_order}"
        )
    return (
        f"{PROJECT_APPLICATION_APPROVAL_RESUME_PREFIX}{application_id}:"
        f"revision:{application_revision}:case:{approval_case_id}:stage:{stage_order}"
    )


def _is_legacy_revision_one_case(
    application: Mapping[str, Any], approval: Mapping[str, Any]
) -> bool:
    return int(approval["application_revision"]) == 1 and str(
        approval["approval_case_id"]
    ) == str(application["application_id"])


def _project_application_review_display(
    state: Mapping[str, Any],
) -> dict[str, Any]:
    application = state["application"]
    approval = state["approval"]
    payload = state["revision"]["payload"]
    manifest = payload.get("attachment_manifest")
    attachments: list[dict[str, Any]] = []
    attachment_batch_id = None
    attachment_manifest_hash = None
    if isinstance(manifest, Mapping):
        attachment_batch_id = manifest.get("attachment_batch_id")
        attachment_manifest_hash = manifest.get("attachment_manifest_hash")
        attachments = [
            {
                "attachment_id": item["attachment_id"],
                "object_ref": item["object_ref"],
                "display_name": item["display_name"],
                "media_type": item["media_type"],
                "size_bytes": item["size_bytes"],
                "content_sha256": item["content_sha256"],
            }
            for item in manifest["items"]
        ]
    application_revision = int(
        approval.get("application_revision", application["current_revision"])
    )
    budget_intent = (
        project_budget_intent_from_application(payload)
        if payload.get("schema_version") == "eos_project_application_draft.v3"
        else None
    )
    projection = {
        "schema_version": "eos_project_application_review_display.v1",
        "tenant_id": application["tenant_id"],
        "project_request_code": application["project_request_code"],
        "application_revision": application_revision,
        "application_request_hash": state["revision"]["request_hash"],
        "application_state": application["state"],
        "approval_state": approval["state"],
        "active_stage_order": approval["active_stage_order"],
        "stage_count": approval["stage_count"],
        "name": payload["name"],
        "overview": payload.get("overview", ""),
        "purpose_type": application["purpose_type"],
        "requester_subject_id": approval["requester_subject_id"],
        "project_owner_subject_id": application["project_owner_subject_id"],
        "project_manager_subject_id": application["project_manager_subject_id"],
        "company_id": payload["company_id"],
        "nvt_project_id": payload["nvt_project_id"],
        "start_date": payload.get("start_date"),
        "end_date": payload.get("end_date"),
        "currency": payload["currency"],
        "initial_members": payload["initial_members"],
        "reference_subject_ids": payload.get("reference_subject_ids", []),
        "attachment_batch_id": attachment_batch_id,
        "attachment_manifest_hash": attachment_manifest_hash,
        "attachments": attachments,
    }
    if budget_intent is None:
        return projection
    return {
        **projection,
        "schema_version": "eos_project_application_review_display.v2",
        "parent_project_id": payload.get("parent_project_id"),
        "nvt_project_id": payload.get("nvt_project_id"),
        "budget_intent": budget_intent,
        "budget_authority_context": payload["budget_authority_context"],
        "composite_approval_hash": approval.get("composite_approval_hash"),
        "expert_advisory_policy": approval.get("expert_advisory_policy"),
        "expert_advisory": _expert_advisory_projection(approval),
    }


def _expert_advisory_projection(
    approval: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    raw = approval.get("expert_advisory_json")
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise _unavailable("Project Budget advisory evidence is malformed")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise _unavailable("Project Budget advisory evidence is malformed") from exc
    if not isinstance(value, Mapping):
        raise _unavailable("Project Budget advisory evidence is malformed")
    if value.get("evidence_ref") != approval.get("expert_advisory_ref") or value.get(
        "evidence_hash"
    ) != approval.get("expert_advisory_hash"):
        raise _unavailable("Project Budget advisory evidence lineage differs")
    return dict(value)


def _advance_approval(
    session: Session,
    *,
    applications: SqlAlchemyEosProjectApplicationRepository,
    projects: SqlAlchemyEosProjectRepository,
    memberships: SqlAlchemyEosProjectMembershipRepository,
    legal_entities: SqlAlchemyEosLegalEntityRepository,
    application: Mapping[str, Any],
    approval: Mapping[str, Any],
    admitted: Mapping[str, Any],
    recorded_at: datetime,
    project_agent_profile_policy_ref: str,
    initial_budget_finalizer: EosProjectInitialBudgetFinalizer,
) -> None:
    if admitted["decision"] == "REJECT":
        _update_approval_terminal(
            session, approval, state="REJECTED", decided_at=admitted["decided_at"]
        )
        _update_application_terminal(
            session,
            application,
            state="REJECTED",
            decided_at=admitted["decided_at"],
        )
        return
    if admitted["stage_order"] < int(approval["stage_count"]):
        next_stage = admitted["stage_order"] + 1
        next_binding = _load_stage_binding(
            session,
            tenant_id=str(approval["tenant_id"]),
            approval_case_id=str(approval["approval_case_id"]),
            stage_order=next_stage,
        )
        if next_binding is None:
            raise _conflict("Project committee next stage binding is unavailable")
        result = session.execute(
            update(EOS_PROJECT_APP_APPROVAL_TABLE)
            .where(
                EOS_PROJECT_APP_APPROVAL_TABLE.c.tenant_id == approval["tenant_id"],
                EOS_PROJECT_APP_APPROVAL_TABLE.c.approval_case_id
                == approval["approval_case_id"],
                EOS_PROJECT_APP_APPROVAL_TABLE.c.state == "PENDING",
                EOS_PROJECT_APP_APPROVAL_TABLE.c.version == approval["version"],
            )
            .values(
                active_stage_order=next_stage,
                target_role_ref=next_binding["target_role_ref"],
                version=int(approval["version"]) + 1,
                updated_at=recorded_at,
            )
        )
        if result.rowcount != 1:
            raise _conflict("Project committee stage changed concurrently")
        return

    revision = _load_current_revision(session, application)
    project_parties = _project_parties(application, revision["payload"])
    project_code = applications.allocate_registration_code_in_session(
        session,
        tenant_id=application["tenant_id"],
        purpose_type=application["purpose_type"],
        issued_at=recorded_at,
    )
    project_id = str(uuid5(uuid.UUID(str(application["application_id"])), "project"))
    decision_hashes = list(
        session.execute(
            select(EOS_PROJECT_APP_DECISION_TABLE.c.decision_hash)
            .where(
                EOS_PROJECT_APP_DECISION_TABLE.c.tenant_id == application["tenant_id"],
                EOS_PROJECT_APP_DECISION_TABLE.c.approval_case_id
                == approval["approval_case_id"],
            )
            .order_by(EOS_PROJECT_APP_DECISION_TABLE.c.stage_order)
        ).scalars()
    )
    evidence_hash = semantic_sha256_hash_ref(
        {
            "schema_version": "eos_project_application_approval_evidence.v1",
            "tenant_id": application["tenant_id"],
            "application_id": str(application["application_id"]),
            "project_request_code": application["project_request_code"],
            "approval_hash": approval["approval_hash"],
            "decision_hashes": decision_hashes,
            "approved_project_code": project_code,
        }
    )
    payload = revision["payload"]
    projects.create_project_in_session(
        session,
        ProjectInput(
            tenant_id=application["tenant_id"],
            project_id=project_id,
            project_code=project_code,
            name=payload["name"],
            parent_project_id=payload.get("parent_project_id"),
            nvt_project_id=payload.get("nvt_project_id"),
            status="ACTIVE",
            start_date=_payload_date("start_date", payload.get("start_date")),
            end_date=_payload_date("end_date", payload.get("end_date")),
            currency=payload["currency"],
            project_request_code=application["project_request_code"],
            purpose_type=application["purpose_type"],
            origin="APPROVED_APPLICATION",
            approval_evidence_ref=(
                f"eos.project-application-approval:{application['project_request_code']}"
            ),
            approval_evidence_hash=evidence_hash,
            project_owner_subject_id=application["project_owner_subject_id"],
            project_manager_subject_id=application["project_manager_subject_id"],
            agent_sync_state="PENDING",
            authorization_sync_state="PENDING",
            authorization_version=1,
        ),
    )
    legal_entities.create_project_company_binding_in_session(
        session,
        ProjectCompanyBindingInput(
            tenant_id=application["tenant_id"],
            binding_id=str(
                uuid5(
                    uuid.UUID(str(application["application_id"])),
                    "company-binding",
                )
            ),
            project_id=project_id,
            company_id=payload["company_id"],
            valid_from=(
                _payload_date("start_date", payload.get("start_date"))
                or recorded_at.date()
            ),
            valid_until=_payload_date("end_date", payload.get("end_date")),
            approved_proof_hash=evidence_hash,
        ),
    )
    initial_budget_finalizer.finalize_in_session(
        session,
        application=application,
        revision=revision,
        approval=approval,
        admitted=admitted,
        finance_authorization=_finance_consent_authorization_evidence(
            session,
            approval=approval,
        ),
        decision_hashes=decision_hashes,
        project_id=project_id,
        project_code=project_code,
        finalized_at=recorded_at,
    )
    for subject_id, member_role in project_parties:
        memberships.add_membership_in_session(
            session,
            ProjectMembershipInput(
                application["tenant_id"],
                deterministic_project_membership_id(
                    application["tenant_id"], project_id, subject_id
                ),
                project_id,
                subject_id,
                member_role,
                admitted["decided_by"],
                valid_from=recorded_at,
            ),
        )
    append_project_lifecycle_event(
        session,
        tenant_id=application["tenant_id"],
        project_id=project_id,
        project_code=project_code,
        previous_state="SUBMITTED",
        current_state="ACTIVE",
        project_version=1,
        profile_policy_ref=project_agent_profile_policy_ref,
        correlation_id=str(admitted["wc_work_item_id"]),
        causation_id=str(admitted["wc_event_id"]),
        occurred_at=recorded_at,
    )
    append_project_entitlement_snapshot(
        session,
        tenant_id=application["tenant_id"],
        project_id=project_id,
        project_code=project_code,
        project_status="ACTIVE",
        source_version=1,
        members=(
            {"subject_id": subject_id, "project_role": member_role}
            for subject_id, member_role in project_parties
        ),
        correlation_id=str(admitted["wc_work_item_id"]),
        causation_id=str(admitted["wc_event_id"]),
        occurred_at=recorded_at,
    )
    _update_approval_terminal(
        session, approval, state="APPROVED", decided_at=admitted["decided_at"]
    )
    _update_application_terminal(
        session,
        application,
        state="APPROVED",
        decided_at=admitted["decided_at"],
        approved_project_id=project_id,
        approved_project_code=project_code,
    )


def _finance_consent_authorization_evidence(
    session: Session,
    *,
    approval: Mapping[str, Any],
) -> dict[str, Any]:
    if approval.get("budget_intent_hash") is None:
        return {}
    bindings = list(
        session.execute(
            select(EOS_PROJECT_APP_STAGE_BINDING_TABLE).where(
                EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.tenant_id
                == approval["tenant_id"],
                EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.approval_case_id
                == approval["approval_case_id"],
                EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.routing_mode
                == "AUTHORITY_ROLE",
                EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.required_authority_role_ref
                == PROJECT_INITIAL_BUDGET_FINANCE_ROLE,
            )
        ).mappings()
    )
    if len(bindings) != 1 or str(bindings[0].get("line_type")) != "CONSENT":
        raise _conflict(
            "Initial Budget finance consent binding is unavailable or ambiguous"
        )
    binding = bindings[0]
    decisions = list(
        session.execute(
            select(EOS_PROJECT_APP_DECISION_TABLE).where(
                EOS_PROJECT_APP_DECISION_TABLE.c.tenant_id
                == approval["tenant_id"],
                EOS_PROJECT_APP_DECISION_TABLE.c.approval_case_id
                == approval["approval_case_id"],
                EOS_PROJECT_APP_DECISION_TABLE.c.stage_order
                == binding["stage_order"],
            )
        ).mappings()
    )
    if (
        len(decisions) != 1
        or decisions[0]["decision"] != "APPROVE"
        or decisions[0]["line_type"] != "CONSENT"
    ):
        raise _conflict("Initial Budget finance consent decision is unavailable")
    decision = decisions[0]
    return {
        "active": True,
        "tenant_id": str(decision["tenant_id"]),
        "subject_id": str(decision["decided_by"]),
        "scopes": [PROJECT_INITIAL_BUDGET_FINANCE_SCOPE],
        "roles": [PROJECT_INITIAL_BUDGET_FINANCE_ROLE],
        "revision_hash": str(decision["authorization_revision_hash"]),
        "decision_ref": str(decision["oa_decision_ref"]),
        "approval_case_id": str(decision["approval_case_id"]),
        "stage_order": int(decision["stage_order"]),
        "line_type": str(decision["line_type"]),
        "decision_hash": str(decision["decision_hash"]),
    }


def _project_parties(
    application: Mapping[str, Any], payload: Mapping[str, Any]
) -> tuple[tuple[str, str], ...]:
    owner = _scoped_id(
        "project_owner_subject_id", application.get("project_owner_subject_id")
    )
    manager = _scoped_id(
        "project_manager_subject_id", application.get("project_manager_subject_id")
    )
    payload_owner = payload.get("project_owner_subject_id")
    payload_manager = payload.get("project_manager_subject_id")
    members = payload.get("initial_members")

    # Historical v1 revisions predate the explicit member list. The migration
    # backfills both parties from the applicant, preserving their old meaning.
    if (
        members is None
        and payload.get("schema_version") != "eos_project_application_draft.v2"
    ):
        legacy = {owner: "OWNER"}
        if manager != owner:
            legacy[manager] = "MANAGER"
        return tuple(sorted(legacy.items()))

    if (
        payload_owner != owner
        or payload_manager != manager
        or not isinstance(members, list)
    ):
        raise _unavailable("Project application parties are malformed")
    normalized: dict[str, str] = {}
    for item in members:
        if not isinstance(item, Mapping):
            raise _unavailable("Project application parties are malformed")
        subject_id = _scoped_id("initial_members.subject_id", item.get("subject_id"))
        role = str(item.get("member_role", "")).strip().upper()
        if role not in {"OWNER", "MANAGER", "MEMBER", "VIEWER"}:
            raise _unavailable("Project application parties are malformed")
        if subject_id in normalized:
            raise _unavailable("Project application parties are malformed")
        normalized[subject_id] = role
    if normalized.get(owner) != "OWNER":
        raise _unavailable("Project application owner role is malformed")
    if manager != owner and normalized.get(manager) != "MANAGER":
        raise _unavailable("Project application manager role is malformed")
    canonical = tuple(sorted(normalized.items()))
    if [
        {"subject_id": subject_id, "member_role": role}
        for subject_id, role in canonical
    ] != members:
        raise _unavailable("Project application parties are not canonical")
    return canonical


def _update_approval_terminal(
    session: Session,
    approval: Mapping[str, Any],
    *,
    state: str,
    decided_at: datetime,
) -> None:
    result = session.execute(
        update(EOS_PROJECT_APP_APPROVAL_TABLE)
        .where(
            EOS_PROJECT_APP_APPROVAL_TABLE.c.tenant_id == approval["tenant_id"],
            EOS_PROJECT_APP_APPROVAL_TABLE.c.approval_case_id
            == approval.get("approval_case_id", approval["application_id"]),
            EOS_PROJECT_APP_APPROVAL_TABLE.c.state == "PENDING",
            EOS_PROJECT_APP_APPROVAL_TABLE.c.version == approval["version"],
        )
        .values(
            state=state,
            active_stage_order=None,
            target_role_ref=None,
            version=int(approval["version"]) + 1,
            updated_at=decided_at,
            decided_at=decided_at,
        )
    )
    if result.rowcount != 1:
        raise _conflict("Project committee decision changed concurrently")


def _update_application_terminal(
    session: Session,
    application: Mapping[str, Any],
    *,
    state: str,
    decided_at: datetime,
    approved_project_id: str | None = None,
    approved_project_code: str | None = None,
) -> None:
    result = session.execute(
        update(EOS_PROJECT_APPLICATION_TABLE)
        .where(
            EOS_PROJECT_APPLICATION_TABLE.c.tenant_id == application["tenant_id"],
            EOS_PROJECT_APPLICATION_TABLE.c.application_id
            == application["application_id"],
            EOS_PROJECT_APPLICATION_TABLE.c.state == "SUBMITTED",
            EOS_PROJECT_APPLICATION_TABLE.c.version == application["version"],
        )
        .values(
            state=state,
            approved_project_id=approved_project_id,
            approved_project_code=approved_project_code,
            version=int(application["version"]) + 1,
            updated_at=decided_at,
            decided_at=decided_at,
        )
    )
    if result.rowcount != 1:
        raise _conflict("Project application decision changed concurrently")


def _admit_delivery(value: Mapping[str, Any]) -> dict[str, Any]:
    if (
        not isinstance(value, Mapping)
        or value.get("schema_version") != "wc_approval_delivery.v1"
    ):
        raise _invalid("WC approval delivery schema is invalid")
    work_item = _mapping("work_item", value.get("work_item"))
    decision = _mapping("decision", value.get("decision"))
    event = _mapping("event", value.get("event"))
    target = _text("resume_target_ref", work_item.get("resume_target_ref"), 256)
    if (
        not target.startswith(PROJECT_APPLICATION_APPROVAL_RESUME_PREFIX)
        or ":stage:" not in target
    ):
        raise _invalid("WC delivery does not target a Project application")
    (
        application_id,
        application_revision,
        approval_case_id,
        stage_order,
    ) = _parse_approval_resume_target(target)
    tenant_id = _tenant_id(event.get("tenant_id"))
    work_item_id = _uuid("approval_work_item_id", event.get("approval_work_item_id"))
    decision_id = _uuid("decision_id", event.get("decision_id"))
    action = decision.get("decision")
    expected = {
        "work_item.tenant_id": (work_item.get("tenant_id"), tenant_id),
        "decision.tenant_id": (decision.get("tenant_id"), tenant_id),
        "work_item.approval_domain": (
            work_item.get("approval_domain"),
            "BUSINESS_FORMAL",
        ),
        "event.approval_domain": (event.get("approval_domain"), "BUSINESS_FORMAL"),
        "event.event_type": (
            event.get("event_type"),
            "BUSINESS_FORMAL_APPROVAL_DECIDED",
        ),
        "work_item.approval_work_item_id": (
            work_item.get("approval_work_item_id"),
            work_item_id,
        ),
        "decision.approval_work_item_id": (
            decision.get("approval_work_item_id"),
            work_item_id,
        ),
        "decision.decision_id": (decision.get("decision_id"), decision_id),
        "event.decision": (event.get("decision"), action),
    }
    for field, (actual, bound) in expected.items():
        if actual != bound:
            raise _invalid(f"{field} lineage differs")
    if action not in {"APPROVE", "REJECT"}:
        raise _invalid("WC Project committee decision is invalid")
    if work_item.get("state") != ("APPROVED" if action == "APPROVE" else "REJECTED"):
        raise _invalid("WC Project committee terminal state differs")
    if decision.get("schema_version") != "wc_approval_decision.v1":
        raise _invalid("WC decision schema is invalid")
    if event.get("schema_version") != "wc_approval_event.v1":
        raise _invalid("WC event schema is invalid")
    if decision.get("authorized_by_oa") is not True:
        raise _invalid("WC decision lacks OA authorization")
    decided_by = _scoped_id("decided_by", decision.get("decided_by"))
    if event.get("decided_by") != decided_by:
        raise _invalid("WC event decision principal differs")
    if decided_by.lower().startswith(_AGENT_PREFIXES):
        raise _denied("Only an OA Human principal may approve a Project application")
    decided_at = _datetime("decided_at", decision.get("decided_at"))
    if event.get("occurred_at") != decision.get("decided_at"):
        raise _invalid("WC decision and event timestamps differ")
    admitted = {
        "tenant_id": tenant_id,
        "approval_case_id": approval_case_id,
        "application_id": application_id,
        "application_revision": application_revision,
        "stage_order": stage_order,
        "wc_work_item_id": work_item_id,
        "wc_decision_id": decision_id,
        "wc_event_id": _uuid("event_id", event.get("event_id")),
        "wc_outbox_id": _uuid("outbox_id", value.get("outbox_id")),
        "work_item": work_item,
        "decision": action,
        "decision_version": _positive_int(
            "decision_version", decision.get("decision_version")
        ),
        "decided_by": decided_by,
        "decision_comment": _optional_text(
            "decision_comment", decision.get("decision_comment"), 2000
        ),
        "wc_oa_decision_ref": _scoped_id(
            "oa_decision_ref", decision.get("oa_decision_ref")
        ),
        "wc_authorization_revision_hash": _hash_ref(
            "authorization_revision_hash",
            decision.get("authorization_revision_hash"),
        ),
        "wc_authorization_checked_at": _datetime(
            "authorization_checked_at", decision.get("authorization_checked_at")
        ),
        "decided_at": decided_at,
        "correlation_id": _scoped_id("correlation_id", event.get("correlation_id")),
        "causation_id": _scoped_id("causation_id", event.get("causation_id")),
    }
    if admitted["decision_version"] != 1:
        raise _invalid("WC decision version is unsupported")
    if admitted["decision"] == "REJECT" and admitted["decision_comment"] is None:
        raise _invalid("WC Project rejection requires a decision comment")
    decision_binding_fields = [
        "tenant_id",
        "application_id",
        "stage_order",
        "wc_work_item_id",
        "wc_decision_id",
        "wc_event_id",
        "wc_outbox_id",
        "decision",
        "decision_version",
        "decided_by",
        "decision_comment",
        "wc_oa_decision_ref",
        "wc_authorization_revision_hash",
        "correlation_id",
        "causation_id",
    ]
    if not (application_revision == 1 and approval_case_id == application_id):
        decision_binding_fields[1:1] = [
            "approval_case_id",
            "application_revision",
        ]
    admitted["decision_hash"] = semantic_sha256_hash_ref(
        {
            "schema_version": "eos_project_application_decision_binding.v1",
            **{key: admitted[key] for key in decision_binding_fields},
            "work_item_semantic_hash": work_item.get("semantic_hash"),
            "decided_at": decided_at.isoformat(),
        }
    )
    return admitted


def _parse_approval_resume_target(target: str) -> tuple[str, int, str, int]:
    suffix = target.removeprefix(PROJECT_APPLICATION_APPROVAL_RESUME_PREFIX)
    identity, separator, stage_text = suffix.rpartition(":stage:")
    if not separator:
        raise _invalid("WC Project committee target stage is invalid")
    stage_order = _positive_int("stage_order", stage_text)
    if ":revision:" not in identity:
        application_id = _uuid("application_id", identity)
        return application_id, 1, application_id, stage_order
    application_text, separator, case_binding = identity.partition(":revision:")
    revision_text, separator, case_text = case_binding.partition(":case:")
    if not separator:
        raise _invalid("WC Project committee target case is invalid")
    application_id = _uuid("application_id", application_text)
    application_revision = _positive_int("application_revision", revision_text)
    approval_case_id = _uuid("approval_case_id", case_text)
    expected_case_id = project_application_approval_case_id(
        application_id, application_revision
    )
    if approval_case_id != expected_case_id:
        raise _invalid("WC Project committee target case lineage differs")
    return application_id, application_revision, approval_case_id, stage_order


def _require_delivery_boundary(
    state: Mapping[str, Any], admitted: Mapping[str, Any]
) -> None:
    application = state["application"]
    approval = state["approval"]
    if application["state"] != "SUBMITTED" or approval["state"] != "PENDING":
        raise _conflict("Project application approval is terminal or unavailable")
    if (
        str(approval["approval_case_id"]) != admitted["approval_case_id"]
        or int(approval["application_revision"]) != admitted["application_revision"]
        or int(application["current_revision"]) != int(approval["application_revision"])
    ):
        raise _conflict("WC Project committee approval case lineage differs")
    if approval["active_stage_order"] != admitted["stage_order"]:
        raise _conflict("WC Project committee decision is delayed or out of order")
    expected = project_application_approval_work_item(state)
    for field in (
        "tenant_id",
        "approval_work_item_id",
        "approval_domain",
        "source_ref",
        "semantic_hash",
        "approval_provider_type",
        "approval_target_ref",
        "target_approver_ref",
        "target_role_ref",
        "target_org_scope_ref",
        "routing_mode",
        "required_authority_role_ref",
        "requester_subject_ref",
        "business_operation_id",
        "approval_request_id",
        "protected_request_ref",
        "resume_target_ref",
    ):
        if admitted["work_item"].get(field) != expected.get(field):
            raise _conflict(f"WC Project committee work item {field} differs")
    if admitted["work_item"].get("version") != expected["version"] + 1:
        raise _conflict("WC Project committee work item version is out of order")


def _require_approver_authorization(
    value: Mapping[str, Any],
    *,
    tenant_id: str,
    decided_by: str,
    stage_binding: Mapping[str, Any] | None = None,
    target_approver: str | None = None,
) -> None:
    if value.get("active") is not True:
        raise _denied("Active OA Human authorization is required")
    if value.get("tenant_id") != tenant_id or value.get("subject_id") != decided_by:
        raise _denied("OA tenant and Project approver identity do not match")
    binding = (
        stage_binding
        if stage_binding is not None
        else {
            "routing_mode": "ORGANIZATION_LADDER",
            "target_approver_ref": target_approver,
        }
    )
    routing_mode = str(binding.get("routing_mode") or "ORGANIZATION_LADDER")
    if routing_mode == "AUTHORITY_ROLE":
        role = str(binding.get("required_authority_role_ref") or "")
        roles = value.get("roles")
        scopes = value.get("scopes")
        if not isinstance(
            roles, (list, tuple, set, frozenset)
        ) or role.casefold() not in {str(item).casefold() for item in roles}:
            raise _denied("Current OA principal lacks Project finance authority role")
        if not isinstance(scopes, (list, tuple, set, frozenset)) or (
            PROJECT_INITIAL_BUDGET_FINANCE_SCOPE not in scopes
        ):
            raise _denied("Current OA principal lacks initial Budget approval scope")
        return
    resolved_approver = binding.get("target_approver_ref")
    if decided_by != resolved_approver:
        raise _denied("Current OA principal is not the resolved Project approver")


def _decision_record(
    admitted: Mapping[str, Any],
    *,
    stage_binding: Mapping[str, Any],
    authorization: Mapping[str, Any],
    recorded_at: datetime,
) -> dict[str, Any]:
    revision_hash = _authorization_revision(authorization)
    decision_ref = authorization.get("decision_ref") or (
        f"oa-authz:{revision_hash.removeprefix('sha256:')}"
    )
    return {
        **{
            key: admitted[key]
            for key in (
                "tenant_id",
                "approval_case_id",
                "application_id",
                "application_revision",
                "stage_order",
                "wc_work_item_id",
                "wc_decision_id",
                "wc_event_id",
                "wc_outbox_id",
                "decision",
                "decision_version",
                "decided_by",
                "decision_comment",
                "wc_oa_decision_ref",
                "wc_authorization_revision_hash",
                "decided_at",
                "decision_hash",
            )
        },
        "line_type": str(stage_binding.get("line_type") or "APPROVAL"),
        "line_order": int(
            stage_binding.get("line_order") or stage_binding["stage_order"]
        ),
        "oa_decision_ref": _scoped_id("oa_decision_ref", decision_ref),
        "authorization_revision_hash": revision_hash,
        "authorization_checked_at": recorded_at,
        "recorded_at": recorded_at,
    }


def _stage_binding_record(
    *,
    approval: Mapping[str, Any],
    stage: Mapping[str, Any],
    scope_subject_id: str,
    resolution: Mapping[str, Any],
) -> dict[str, Any]:
    if resolution.get("schema_version") == (
        "eos_project_authority_stage_resolution.v1"
    ):
        return _authority_stage_binding_record(
            approval=approval,
            stage=stage,
            scope_subject_id=scope_subject_id,
            resolution=resolution,
        )
    if resolution.get("schema_version") != (
        "eos_project_committee_stage_resolution.v1"
    ):
        raise _conflict("Project committee approver resolution is malformed")
    if (
        str(stage.get("line_type") or "APPROVAL") != "APPROVAL"
        or str(stage.get("routing_mode") or "ORGANIZATION_LADDER")
        != "ORGANIZATION_LADDER"
    ):
        raise _conflict("Project organization stage must use the approval line")
    principal_ref = _mapping("principal_ref", resolution.get("principal_ref"))
    org_unit_ref = _mapping("org_unit_ref", resolution.get("org_unit_ref"))
    position_ref = _mapping("position_ref", resolution.get("position_ref"))
    assignment_ref = _mapping(
        "position_assignment_ref", resolution.get("position_assignment_ref")
    )
    membership_ref = _mapping(
        "scope_membership_ref", resolution.get("scope_membership_ref")
    )
    if (
        principal_ref.get("type") != "oa.user"
        or org_unit_ref.get("type") != "eos.org_unit"
        or position_ref.get("type") != "eos.position"
        or assignment_ref.get("type") != "eos.position_assignment"
        or membership_ref.get("type") != "eos.org_membership"
    ):
        raise _conflict("Project committee approver resolution references differ")
    stage_order = _positive_int("stage_order", resolution.get("stage_order"))
    target_role = _text("position_type", resolution.get("position_type"), 32)
    expected_scope_subject = _scoped_id("scope_subject_id", scope_subject_id)
    expected_binding = {
        "tenant_id": str(approval["tenant_id"]),
        "requester_subject_id": str(approval["requester_subject_id"]),
        "scope_subject_id": expected_scope_subject,
        "stage_order": int(stage["stage_order"]),
        "stage_count": int(approval["stage_count"]),
        "position_type": str(stage["position_type"]),
    }
    if any(resolution.get(key) != value for key, value in expected_binding.items()):
        raise _conflict("Project committee approver resolution lineage differs")
    semantic = {
        "schema_version": "eos_project_committee_stage_resolution_binding.v1",
        **expected_binding,
        "principal_ref": dict(principal_ref),
        "org_unit_ref": dict(org_unit_ref),
        "org_unit_version": resolution.get("org_unit_version"),
        "position_ref": dict(position_ref),
        "position_assignment_ref": dict(assignment_ref),
        "position_assignment_version": resolution.get("position_assignment_version"),
        "scope_membership_ref": dict(membership_ref),
        "scope_membership_version": resolution.get("scope_membership_version"),
        "ancestry_depth": resolution.get("ancestry_depth"),
    }
    expected_hash = semantic_sha256_hash_ref(semantic)
    resolution_hash = _hash_ref("resolution_hash", resolution.get("resolution_hash"))
    expected_ref = "eos.project-committee-resolution:" + expected_hash.removeprefix(
        "sha256:"
    )
    if (
        resolution_hash != expected_hash
        or resolution.get("resolution_ref") != expected_ref
    ):
        raise _conflict("Project committee approver resolution integrity differs")
    return {
        "tenant_id": approval["tenant_id"],
        "approval_case_id": approval["approval_case_id"],
        "application_id": approval["application_id"],
        "application_revision": approval["application_revision"],
        "stage_order": stage_order,
        "line_type": str(stage.get("line_type") or "APPROVAL"),
        "line_order": int(stage.get("line_order") or stage_order),
        "target_role_ref": target_role,
        "routing_mode": "ORGANIZATION_LADDER",
        "required_authority_role_ref": None,
        "target_approver_ref": _scoped_id("principal_ref.id", principal_ref.get("id")),
        "target_org_scope_ref": _uuid("org_unit_ref.id", org_unit_ref.get("id")),
        "position_id": _uuid("position_ref.id", position_ref.get("id")),
        "position_assignment_id": _uuid(
            "position_assignment_ref.id", assignment_ref.get("id")
        ),
        "position_assignment_version": _positive_int(
            "position_assignment_version",
            resolution.get("position_assignment_version"),
        ),
        "org_unit_version": _positive_int(
            "org_unit_version", resolution.get("org_unit_version")
        ),
        "scope_membership_id": _uuid(
            "scope_membership_ref.id", membership_ref.get("id")
        ),
        "scope_membership_version": _positive_int(
            "scope_membership_version", resolution.get("scope_membership_version")
        ),
        "resolution_ref": _scoped_id("resolution_ref", expected_ref),
        "resolution_hash": resolution_hash,
        "resolution_json": canonical_json(dict(resolution)),
        "resolved_at": _datetime("resolved_at", resolution.get("resolved_at")),
    }


def _authority_stage_binding_record(
    *,
    approval: Mapping[str, Any],
    stage: Mapping[str, Any],
    scope_subject_id: str,
    resolution: Mapping[str, Any],
) -> dict[str, Any]:
    role = approval_stage_role_ref(stage)
    if (
        role is None
        or str(stage.get("routing_mode")) != "AUTHORITY_ROLE"
        or str(stage.get("line_type") or "CONSENT") != "CONSENT"
    ):
        raise _conflict("Project authority stage policy is malformed")
    expected = {
        "schema_version": "eos_project_authority_stage_resolution.v1",
        "tenant_id": str(approval["tenant_id"]),
        "scope_subject_id": _scoped_id("scope_subject_id", scope_subject_id),
        "requester_subject_id": str(approval["requester_subject_id"]),
        "stage_order": int(stage["stage_order"]),
        "stage_count": int(approval["stage_count"]),
        "routing_mode": "AUTHORITY_ROLE",
        "authority_role": role,
        "resolved_at": _timestamp(
            _datetime("resolved_at", resolution.get("resolved_at"))
        ),
    }
    if any(resolution.get(key) != value for key, value in expected.items()):
        raise _conflict("Project authority stage resolution lineage differs")
    resolution_hash = semantic_sha256_hash_ref(expected)
    resolution_ref = (
        "eos.project-authority-stage-resolution:"
        + resolution_hash.removeprefix("sha256:")
    )
    if (
        resolution.get("resolution_hash") != resolution_hash
        or resolution.get("resolution_ref") != resolution_ref
    ):
        raise _conflict("Project authority stage resolution integrity differs")
    return {
        "tenant_id": approval["tenant_id"],
        "approval_case_id": approval["approval_case_id"],
        "application_id": approval["application_id"],
        "application_revision": approval["application_revision"],
        "stage_order": int(stage["stage_order"]),
        "line_type": str(stage.get("line_type") or "CONSENT"),
        "line_order": int(stage.get("line_order") or stage["stage_order"]),
        "target_role_ref": role,
        "routing_mode": "AUTHORITY_ROLE",
        "required_authority_role_ref": role,
        "target_approver_ref": None,
        "target_org_scope_ref": None,
        "position_id": None,
        "position_assignment_id": None,
        "position_assignment_version": None,
        "org_unit_version": None,
        "scope_membership_id": None,
        "scope_membership_version": None,
        "resolution_ref": _scoped_id("resolution_ref", resolution_ref),
        "resolution_hash": _hash_ref("resolution_hash", resolution_hash),
        "resolution_json": canonical_json(dict(resolution)),
        "resolved_at": _datetime("resolved_at", resolution.get("resolved_at")),
    }


def _load_state(
    session: Session, application: Mapping[str, Any], approval: Mapping[str, Any]
) -> dict[str, Any]:
    if str(approval["application_id"]) != str(application["application_id"]):
        raise _conflict("Project application approval case lineage differs")
    active_stage = approval.get("active_stage_order")
    stage_binding = (
        _load_stage_binding(
            session,
            tenant_id=str(approval["tenant_id"]),
            approval_case_id=str(approval["approval_case_id"]),
            stage_order=int(active_stage),
        )
        if approval.get("state") == "PENDING" and active_stage is not None
        else None
    )
    if approval.get("state") == "PENDING" and stage_binding is None:
        raise _conflict("Project committee active stage binding is unavailable")
    return {
        "application": dict(application),
        "approval": dict(approval),
        "stage_binding": stage_binding,
        "revision": _load_revision(
            session, application, int(approval["application_revision"])
        ),
    }


def _load_stage_binding(
    session: Session,
    *,
    tenant_id: str,
    approval_case_id: str,
    stage_order: int,
) -> dict[str, Any] | None:
    row = (
        session.execute(
            select(EOS_PROJECT_APP_STAGE_BINDING_TABLE).where(
                EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.tenant_id == tenant_id,
                EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.approval_case_id
                == approval_case_id,
                EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.stage_order == stage_order,
            )
        )
        .mappings()
        .one_or_none()
    )
    return dict(row) if row is not None else None


def _load_current_revision(
    session: Session, application: Mapping[str, Any]
) -> dict[str, Any]:
    return _load_revision(session, application, int(application["current_revision"]))


def _load_revision(
    session: Session, application: Mapping[str, Any], application_revision: int
) -> dict[str, Any]:
    row = (
        session.execute(
            select(EOS_PROJECT_APP_REVISION_TABLE).where(
                EOS_PROJECT_APP_REVISION_TABLE.c.tenant_id == application["tenant_id"],
                EOS_PROJECT_APP_REVISION_TABLE.c.application_id
                == application["application_id"],
                EOS_PROJECT_APP_REVISION_TABLE.c.revision == application_revision,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise _conflict("Project application approval revision is unavailable")
    return {**dict(row), "payload": json.loads(row["payload_json"])}


def _load_application_by_code(
    session: Session, *, tenant_id: str, request_code: str, for_update: bool = False
):
    statement = select(EOS_PROJECT_APPLICATION_TABLE).where(
        EOS_PROJECT_APPLICATION_TABLE.c.tenant_id == tenant_id,
        EOS_PROJECT_APPLICATION_TABLE.c.project_request_code == request_code,
    )
    if for_update:
        statement = statement.with_for_update()
    row = session.execute(statement).mappings().one_or_none()
    return dict(row) if row is not None else None


def _load_application_by_id(
    session: Session, *, tenant_id: str, application_id: str, for_update: bool = False
):
    statement = select(EOS_PROJECT_APPLICATION_TABLE).where(
        EOS_PROJECT_APPLICATION_TABLE.c.tenant_id == tenant_id,
        EOS_PROJECT_APPLICATION_TABLE.c.application_id == application_id,
    )
    if for_update:
        statement = statement.with_for_update()
    row = session.execute(statement).mappings().one_or_none()
    return dict(row) if row is not None else None


def _load_approval(
    session: Session,
    *,
    tenant_id: str,
    application_id: str | None = None,
    application_revision: int | None = None,
    approval_case_id: str | None = None,
    for_update: bool = False,
):
    statement = select(EOS_PROJECT_APP_APPROVAL_TABLE).where(
        EOS_PROJECT_APP_APPROVAL_TABLE.c.tenant_id == tenant_id
    )
    if approval_case_id is not None:
        statement = statement.where(
            EOS_PROJECT_APP_APPROVAL_TABLE.c.approval_case_id == approval_case_id
        )
    elif application_id is not None and application_revision is not None:
        statement = statement.where(
            EOS_PROJECT_APP_APPROVAL_TABLE.c.application_id == application_id,
            EOS_PROJECT_APP_APPROVAL_TABLE.c.application_revision
            == application_revision,
        )
    else:
        raise _invalid("Project approval case selector is incomplete")
    if for_update:
        statement = statement.with_for_update()
    row = session.execute(statement).mappings().one_or_none()
    return dict(row) if row is not None else None


def _load_policy(session: Session, tenant_id: str, policy_id: str):
    policy = (
        session.execute(
            select(EOS_APPROVAL_POLICY_TABLE).where(
                EOS_APPROVAL_POLICY_TABLE.c.tenant_id == tenant_id,
                EOS_APPROVAL_POLICY_TABLE.c.approval_policy_id == policy_id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if policy is None:
        raise _not_found("Project application approval policy was not found")
    stages = list(
        session.execute(
            select(EOS_APPROVAL_POLICY_STAGE_TABLE)
            .where(
                EOS_APPROVAL_POLICY_STAGE_TABLE.c.tenant_id == tenant_id,
                EOS_APPROVAL_POLICY_STAGE_TABLE.c.approval_policy_id == policy_id,
            )
            .order_by(EOS_APPROVAL_POLICY_STAGE_TABLE.c.stage_order)
        ).mappings()
    )
    return dict(policy), [dict(stage) for stage in stages]


def _initial_budget_approval_context(
    *,
    revision: Mapping[str, Any],
    expert_advisory_policy: str,
    expert_advisory_evidence: Mapping[str, Any] | None,
    effective_at: datetime,
) -> dict[str, Any]:
    payload = revision["payload"]
    budget_intent = (
        project_budget_intent_from_application(payload)
        if payload.get("schema_version") == "eos_project_application_draft.v3"
        else None
    )
    if budget_intent is None:
        if expert_advisory_evidence is not None:
            raise _invalid("Legacy Project application cannot attach Budget advisory")
        return {
            "budget_intent_hash": None,
            "composite_contract": None,
            "expert_advisory_policy": None,
            "expert_advisory": None,
        }
    contract = project_initial_budget_approval_contract(
        application_revision_hash=str(revision["request_hash"]),
        budget_intent=budget_intent,
        expert_advisory_policy=expert_advisory_policy,
    )
    if expert_advisory_policy == "DISABLED":
        if expert_advisory_evidence is not None:
            raise _invalid("Expert advisory evidence is disabled by policy")
        advisory = None
    elif expert_advisory_evidence is None:
        if expert_advisory_policy == "REQUIRED":
            raise _conflict("Required Expert advisory evidence is unavailable")
        advisory = None
    else:
        try:
            advisory = normalize_project_budget_expert_advisory(
                expert_advisory_evidence,
                application_revision_hash=str(revision["request_hash"]),
                budget_intent_hash=str(budget_intent["intent_hash"]),
                effective_at=effective_at,
            )
        except EosProjectBudgetIntentError as exc:
            raise _invalid(exc.detail) from exc
    return {
        "budget_intent_hash": budget_intent["intent_hash"],
        "composite_contract": contract,
        "expert_advisory_policy": expert_advisory_policy,
        "expert_advisory": advisory,
    }


def _require_budget_approval_replay(
    existing: Mapping[str, Any], context: Mapping[str, Any]
) -> None:
    expected = {
        "budget_intent_hash": context["budget_intent_hash"],
        "composite_approval_hash": (context["composite_contract"] or {}).get(
            "approval_contract_hash"
        ),
        "expert_advisory_policy": context["expert_advisory_policy"],
        "expert_advisory_ref": (context["expert_advisory"] or {}).get("evidence_ref"),
        "expert_advisory_hash": (context["expert_advisory"] or {}).get("evidence_hash"),
    }
    if any(existing.get(key) != value for key, value in expected.items()):
        raise _conflict("Approval request replay changed Budget authority semantics")


def _resolve_project_application_stage(
    *,
    approver_resolver: ProjectCommitteeApproverResolver,
    application: Mapping[str, Any],
    stage: Mapping[str, Any],
    stage_count: int,
    resolved_at: datetime,
) -> Mapping[str, Any]:
    routing_mode = str(stage.get("routing_mode") or "ORGANIZATION_LADDER")
    if routing_mode == "ORGANIZATION_LADDER":
        return approver_resolver.resolve_project_committee_stage(
            tenant_id=str(application["tenant_id"]),
            scope_subject_id=str(application["project_manager_subject_id"]),
            requester_subject_id=str(application["applicant_subject_id"]),
            position_type=str(stage["position_type"]),
            stage_order=int(stage["stage_order"]),
            stage_count=stage_count,
        )
    authority_role = approval_stage_role_ref(stage)
    if routing_mode != "AUTHORITY_ROLE" or authority_role is None:
        raise _conflict("Project committee stage routing is unsupported")
    semantic = {
        "schema_version": "eos_project_authority_stage_resolution.v1",
        "tenant_id": str(application["tenant_id"]),
        "scope_subject_id": str(application["project_manager_subject_id"]),
        "requester_subject_id": str(application["applicant_subject_id"]),
        "stage_order": int(stage["stage_order"]),
        "stage_count": stage_count,
        "routing_mode": "AUTHORITY_ROLE",
        "authority_role": authority_role,
        "resolved_at": _timestamp(resolved_at),
    }
    resolution_hash = semantic_sha256_hash_ref(semantic)
    return {
        **semantic,
        "resolution_ref": (
            "eos.project-authority-stage-resolution:"
            + resolution_hash.removeprefix("sha256:")
        ),
        "resolution_hash": resolution_hash,
    }


def _resolve_project_application_policy_id(
    session: Session,
    *,
    tenant_id: str,
    effective_at: datetime,
) -> str:
    table = EOS_APPROVAL_POLICY_TABLE
    zero = Decimal(0)
    candidates = list(
        session.execute(
            select(table).where(
                table.c.tenant_id == tenant_id,
                table.c.approval_domain == "BUSINESS_FORMAL",
                table.c.transaction_type
                == PROJECT_APPLICATION_APPROVAL_TRANSACTION_TYPE,
                table.c.status == "ACTIVE",
                table.c.effective_from <= effective_at,
                or_(
                    table.c.effective_until.is_(None),
                    table.c.effective_until > effective_at,
                ),
                table.c.risk_level.is_(None),
                table.c.project_id.is_(None),
                table.c.account_id.is_(None),
                or_(table.c.minimum_amount.is_(None), table.c.minimum_amount <= zero),
                or_(table.c.maximum_amount.is_(None), table.c.maximum_amount > zero),
            )
        ).mappings()
    )
    if not candidates:
        raise _unavailable(
            "No active PROJECT_APPLICATION committee policy matches the request"
        )
    if len(candidates) != 1:
        raise _conflict(
            "Multiple active PROJECT_APPLICATION committee policies match the request"
        )
    return str(candidates[0]["approval_policy_id"])


def _require_project_application_policy(
    policy: Mapping[str, Any],
    stages: list[Mapping[str, Any]],
    now: datetime,
    *,
    composite_contract: Mapping[str, Any] | None,
) -> None:
    if (
        policy["approval_domain"] != "BUSINESS_FORMAL"
        or policy["transaction_type"] != PROJECT_APPLICATION_APPROVAL_TRANSACTION_TYPE
        or policy["project_id"] is not None
        or policy["account_id"] is not None
    ):
        raise _conflict(
            "Policy is not an unscoped PROJECT_APPLICATION committee policy"
        )
    if (
        policy["status"] != "ACTIVE"
        or _as_utc(policy["effective_from"]) > now
        or (
            policy["effective_until"] is not None
            and _as_utc(policy["effective_until"]) <= now
        )
    ):
        raise _conflict("Project application approval policy is not effective")
    if not stages or [stage["stage_order"] for stage in stages] != list(
        range(1, len(stages) + 1)
    ):
        raise _conflict("Project application approval policy stages are incomplete")
    if any(
        stage["quorum_count"] != 1 or stage["separation_policy"] != "REQUESTER_EXCLUDED"
        for stage in stages
    ):
        raise _conflict(
            "Project committee requires sequential requester-excluded stages"
        )
    approval_stages = [
        stage
        for stage in stages
        if str(stage.get("routing_mode") or "ORGANIZATION_LADDER")
        == "ORGANIZATION_LADDER"
    ]
    authority_stages = [
        stage
        for stage in stages
        if str(stage.get("routing_mode") or "ORGANIZATION_LADDER") == "AUTHORITY_ROLE"
    ]
    if any(
        str(stage.get("line_type") or "APPROVAL") != "APPROVAL"
        for stage in approval_stages
    ) or any(
        str(stage.get("line_type") or "CONSENT") != "CONSENT"
        for stage in authority_stages
    ):
        raise _conflict(
            "Project organization and authority stages must use approval and consent lines"
        )
    for stage in authority_stages:
        if approval_stage_role_ref(stage) is None:
            raise _conflict("Project authority-role stage is missing its role")
    finance_required = bool(
        composite_contract is not None
        and composite_contract.get("finance_stage_required") is True
    )
    finance_stages = [
        stage
        for stage in authority_stages
        if str(approval_stage_role_ref(stage)).casefold()
        == PROJECT_INITIAL_BUDGET_FINANCE_ROLE.casefold()
    ]
    if finance_required and len(finance_stages) != 1:
        raise _conflict(
            "Positive initial Budget requires exactly one finance authority stage"
        )


def _load_decision_by_identity(session: Session, admitted: Mapping[str, Any]):
    rows = list(
        session.execute(
            select(EOS_PROJECT_APP_DECISION_TABLE).where(
                EOS_PROJECT_APP_DECISION_TABLE.c.tenant_id == admitted["tenant_id"],
                or_(
                    EOS_PROJECT_APP_DECISION_TABLE.c.wc_work_item_id
                    == admitted["wc_work_item_id"],
                    EOS_PROJECT_APP_DECISION_TABLE.c.wc_decision_id
                    == admitted["wc_decision_id"],
                    EOS_PROJECT_APP_DECISION_TABLE.c.wc_event_id
                    == admitted["wc_event_id"],
                ),
            )
        ).mappings()
    )
    if len(rows) > 1:
        raise _conflict("WC decision identities resolve to conflicting records")
    return dict(rows[0]) if rows else None


def _require_wc_publication(value: object, expected: Mapping[str, Any]) -> None:
    if not isinstance(value, Mapping) or not isinstance(
        value.get("work_item"), Mapping
    ):
        raise _unavailable("WC Project committee publication response is invalid")
    actual = value["work_item"]
    for field in (
        "tenant_id",
        "approval_work_item_id",
        "source_ref",
        "semantic_hash",
        "resume_target_ref",
    ):
        if actual.get(field) != expected.get(field):
            raise _unavailable("WC Project committee publication lineage differs")


def _authorization_revision(value: Mapping[str, Any]) -> str:
    revision = value.get("revision_hash")
    if not isinstance(revision, str):
        raise _denied("OA authorization revision is invalid")
    normalized = revision if revision.startswith("sha256:") else f"sha256:{revision}"
    if _HASH_REF.fullmatch(normalized) is None:
        raise _denied("OA authorization revision is invalid")
    return normalized


def _mapping(field: str, value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid(f"{field} must be an object")
    return dict(value)


def _tenant_id(value: object) -> str:
    text = str(value).strip().upper()
    if re.fullmatch(r"[A-Z0-9]{4}", text) is None:
        raise _invalid("tenant_id must be exactly four uppercase letters or digits")
    return text


def _request_code(value: object) -> str:
    text = str(value).strip().upper()
    if _REQUEST_CODE.fullmatch(text) is None:
        raise _invalid("project_request_code is invalid")
    return text


def _scoped_id(field: str, value: object) -> str:
    text = str(value).strip()
    if _SCOPED_ID.fullmatch(text) is None:
        raise _invalid(f"{field} is invalid")
    return text


def _uuid(field: str, value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise _invalid(f"{field} must be a UUID") from exc


def _positive_int(field: str, value: object) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(f"{field} must be a positive integer") from exc
    if isinstance(value, bool) or result < 1 or str(result) != str(value):
        raise _invalid(f"{field} must be a positive integer")
    return result


def _text(field: str, value: object, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise _invalid(f"{field} is invalid")
    return value.strip()


def _optional_text(field: str, value: object, limit: int) -> str | None:
    return None if value is None else _text(field, value, limit)


def _hash_ref(field: str, value: object) -> str:
    if not isinstance(value, str) or _HASH_REF.fullmatch(value) is None:
        raise _invalid(f"{field} must be a sha256 hash reference")
    return value


def _datetime(field: str, value: object) -> datetime:
    if not isinstance(value, str):
        raise _invalid(f"{field} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise _invalid(f"{field} must be an ISO-8601 timestamp") from exc
    return _aware_datetime(field, parsed)


def _payload_date(field: str, value: object) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _conflict(f"Project application {field} is invalid")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise _conflict(f"Project application {field} is invalid") from exc


def _aware_datetime(field: str, value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid(f"{field} must be timezone-aware")
    return value.astimezone(UTC)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _timestamp(value: datetime) -> str:
    return _as_utc(value).isoformat()


def _invalid(detail: str) -> EosProjectApplicationApprovalError:
    return EosProjectApplicationApprovalError(
        "EOS_PROJECT_APPLICATION_APPROVAL_INVALID", detail, status_code=422
    )


def _denied(detail: str) -> EosProjectApplicationApprovalError:
    return EosProjectApplicationApprovalError(
        "EOS_PROJECT_APPLICATION_APPROVAL_DENIED", detail, status_code=403
    )


def _conflict(detail: str) -> EosProjectApplicationApprovalError:
    return EosProjectApplicationApprovalError(
        "EOS_PROJECT_APPLICATION_APPROVAL_CONFLICT", detail, status_code=409
    )


def _not_found(detail: str) -> EosProjectApplicationApprovalError:
    return EosProjectApplicationApprovalError(
        "EOS_PROJECT_APPLICATION_APPROVAL_NOT_FOUND", detail, status_code=404
    )


def _unavailable(detail: str) -> EosProjectApplicationApprovalError:
    return EosProjectApplicationApprovalError(
        "EOS_PROJECT_APPLICATION_APPROVAL_UNAVAILABLE",
        detail,
        status_code=503,
        retryable=True,
    )


__all__ = (
    "EOS_PROJECT_APP_APPROVAL_TABLE",
    "EOS_PROJECT_APP_DECISION_TABLE",
    "PROJECT_APPLICATION_APPROVAL_OPERATION",
    "PROJECT_APPLICATION_APPROVAL_RESUME_PREFIX",
    "PROJECT_APPLICATION_APPROVAL_SCOPE",
    "EosProjectApplicationApprovalError",
    "EosProjectApplicationApprovalService",
    "is_project_application_approval_delivery",
    "project_application_approval_work_item",
)
