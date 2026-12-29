"""Governed cancellation preparation and terminal EOS authority, not HR application."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from nex_runtime.hr_authority_contracts import CurrentHrAuthorization
from nex_runtime.hr_leave_cancellation_contracts import (
    CANCELLATION_HANDLER,
    CANCELLATION_OPERATION,
    HrLeaveCancellationAuthority,
    HrLeaveCancellationBasis,
    HrLeaveCancellationPolicy,
    HrLeaveCancellationPreview,
    HrLeaveCancellationRequest,
    HrLeaveCancellationTarget,
    hr_leave_cancellation_event_identity,
    hr_leave_cancellation_identity,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from .approval_policies import SqlAlchemyEosApprovalPolicyRepository
from .business_transactions import EOS_BUSINESS_OPERATION_TABLE
from .electronic_approval_catalog import (
    SqlAlchemyEosElectronicApprovalCatalogRepository,
)
from .electronic_approval_documents import (
    EOS_EA_DOCUMENT_TABLE,
    ElectronicApprovalDocumentRevisionInput,
    SqlAlchemyEosElectronicApprovalDocumentRepository,
)
from .electronic_approval_workflow import EosElectronicApprovalWorkflowService, _stages
from .hr_leave_cancellation_basis import EosHrLeaveBasisError
from .organization import SqlAlchemyEosOrganizationRepository
from .projects import SqlAlchemyEosProjectRepository
from .scoped_approvals import SqlAlchemyEosScopedApprovalRepository
from .voucher_commands import EosServiceCaller

CALLER = EosServiceCaller("nex-eos-product", "nex-eos", ("service:call",))
MAX_CANCELLATIONS_PER_ORIGINAL_DOCUMENT = 4096


def require_cancellation_definition(sessions, tenant, definition_id):
    definition = SqlAlchemyEosElectronicApprovalCatalogRepository(
        sessions
    ).get_definition(tenant_id=tenant, definition_id=definition_id)
    if (
        definition is None
        or definition["handler_key"] != CANCELLATION_HANDLER
        or definition["activation"]["state"] not in {"ADMITTED_INACTIVE", "ACTIVE"}
    ):
        raise EosHrLeaveBasisError(
            "HR_CANCELLATION_DEFINITION_DENIED",
            "Cancellation definition is unavailable",
        )
    policy = HrLeaveCancellationPolicy.model_validate(
        definition["template_definition"]["handler_policy"]
    )
    approval = SqlAlchemyEosApprovalPolicyRepository(sessions).get_policy(
        tenant_id=tenant, approval_policy_id=str(policy.approval_policy_id)
    )
    stages = [] if approval is None else _stages(approval)
    if (
        approval is None
        or approval["status"] != "ACTIVE"
        or not any(row["line_type"] == "APPROVAL" for row in stages)
        or not any(
            row["line_type"] == "CONSENT" and row["authority_role"] == "hr_approver"
            for row in stages
        )
        or any(row["separation_policy"] != "REQUESTER_EXCLUDED" for row in stages)
    ):
        raise EosHrLeaveBasisError(
            "HR_CANCELLATION_POLICY_DENIED",
            "Independent organizational approval and HR consent are required",
        )
    return definition, policy, approval


def committed_quantities(session, *, tenant, request, lock):
    """Lock immutable originals, then include committed AND undelivered cancellations."""
    if (
        session.get_bind().dialect.name == "postgresql"
        and session.scalar(text("SHOW transaction_isolation")) != "read committed"
    ):
        raise EosHrLeaveBasisError(
            "HR_CANCELLATION_ISOLATION_UNSUPPORTED",
            "Cumulative cancellation requires READ COMMITTED",
            503,
        )
    originals = [str(item.original_effect_id) for item in request.targets]
    statement = (
        select(EOS_BUSINESS_OPERATION_TABLE.c.business_operation_id)
        .where(
            EOS_BUSINESS_OPERATION_TABLE.c.tenant_id == tenant,
            EOS_BUSINESS_OPERATION_TABLE.c.business_operation_id.in_(originals),
            EOS_BUSINESS_OPERATION_TABLE.c.operation == "HR.LEAVE.REQUEST",
            EOS_BUSINESS_OPERATION_TABLE.c.commit_state == "COMMITTED",
        )
        .order_by(EOS_BUSINESS_OPERATION_TABLE.c.business_operation_id)
    )
    rows = session.scalars(statement.with_for_update() if lock else statement).all()
    if len(rows) != len(originals):
        raise EosHrLeaveBasisError(
            "HR_CANCELLATION_ORIGINAL_MISSING", "Committed original set differs"
        )
    authorities = session.scalars(
        select(EOS_BUSINESS_OPERATION_TABLE.c.result_json)
        .where(
            EOS_BUSINESS_OPERATION_TABLE.c.tenant_id == tenant,
            EOS_BUSINESS_OPERATION_TABLE.c.operation == CANCELLATION_OPERATION,
            EOS_BUSINESS_OPERATION_TABLE.c.commit_state == "COMMITTED",
            EOS_BUSINESS_OPERATION_TABLE.c.result_json["hr_effect_authority"][
                "original_document_id"
            ].as_string()
            == str(request.original_document_id),
        )
        .limit(MAX_CANCELLATIONS_PER_ORIGINAL_DOCUMENT + 1)
    ).all()
    if len(authorities) > MAX_CANCELLATIONS_PER_ORIGINAL_DOCUMENT:
        raise EosHrLeaveBasisError(
            "HR_CANCELLATION_LOOKUP_LIMIT",
            "Cancellation history requires bounded owner review",
        )
    quantities = {item: 0 for item in originals}
    for raw in authorities:
        authority = HrLeaveCancellationAuthority.model_validate(
            raw["hr_effect_authority"]
        )
        if authority.tenant_id != tenant:
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_SOURCE_CONFLICT", "Cancellation tenant differs"
            )
        for target in authority.targets:
            key = str(target.original.effect_id)
            if key in quantities:
                quantities[key] += target.quantity_minutes
    return quantities


class EosHrLeaveCancellationService:
    """Internal owner kernel. Public catalog activation remains a separate admission."""

    def __init__(
        self,
        sessions,
        basis,
        candidates,
        scoped_approvals,
        *,
        clock=lambda: datetime.now(UTC),
    ):
        self._sessions, self._basis = sessions, basis
        self._candidates, self._scoped = candidates, scoped_approvals
        self._clock = clock

    def _workflow(self, sessions):
        return EosElectronicApprovalWorkflowService(
            documents=SqlAlchemyEosElectronicApprovalDocumentRepository(sessions),
            catalog=SqlAlchemyEosElectronicApprovalCatalogRepository(sessions),
            policies=SqlAlchemyEosApprovalPolicyRepository(sessions),
            candidates=self._candidates,
            scoped_approvals=self._scoped,
            projects=SqlAlchemyEosProjectRepository(sessions),
        )

    def create_draft(
        self,
        *,
        tenant_id,
        actor_subject_id,
        document_id,
        revision_id,
        definition_id,
        title,
        request,
    ):
        command = HrLeaveCancellationRequest.model_validate(request)
        facts = self._basis.resolve(
            tenant_id=tenant_id, actor_subject_id=actor_subject_id, request=command
        )
        require_cancellation_definition(self._sessions, tenant_id, definition_id)
        return SqlAlchemyEosElectronicApprovalDocumentRepository(
            self._sessions
        ).prepare_leave_cancellation(
            ElectronicApprovalDocumentRevisionInput(
                tenant_id,
                document_id,
                revision_id,
                definition_id,
                str(facts.query.company_id),
                actor_subject_id,
                title,
                command.model_dump(mode="json"),
            ),
            created_at=self._clock(),
        )

    def revise_draft(
        self,
        *,
        tenant_id,
        actor_subject_id,
        document_id,
        revision_id,
        title,
        request,
        expected_version,
        expected_revision,
    ):
        document = self._document(
            self._sessions, tenant_id, document_id, actor_subject_id
        )
        command = HrLeaveCancellationRequest.model_validate(request)
        self._basis.resolve(
            tenant_id=tenant_id, actor_subject_id=actor_subject_id, request=command
        )
        require_cancellation_definition(
            self._sessions, tenant_id, document["definition_id"]
        )
        return SqlAlchemyEosElectronicApprovalDocumentRepository(
            self._sessions
        ).revise_draft(
            ElectronicApprovalDocumentRevisionInput(
                tenant_id,
                document_id,
                revision_id,
                document["definition_id"],
                document["company_id"],
                actor_subject_id,
                title,
                command.model_dump(mode="json"),
            ),
            actor_subject_id=actor_subject_id,
            expected_version=expected_version,
            expected_revision=expected_revision,
            changed_at=self._clock(),
            _cancellation=True,
        )

    def _document(self, sessions, tenant, document_id, actor):
        document = SqlAlchemyEosElectronicApprovalDocumentRepository(
            sessions
        ).get_owner(
            tenant_id=tenant,
            document_id=document_id,
            owner_subject_id=actor,
        )
        if document is None or document["document_type_code"] != CANCELLATION_OPERATION:
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_NOT_FOUND", "Owner cancellation was not found", 404
            )
        return document

    def _preview(self, session, document, selected, *, lock):
        sessions = sessionmaker(
            bind=session.connection(), join_transaction_mode="rollback_only"
        )
        tenant, actor = document["tenant_id"], document["owner_subject_id"]
        request = HrLeaveCancellationRequest.model_validate(
            document["current_revision"]["payload"]
        )
        facts = self._basis.resolve(
            tenant_id=tenant, actor_subject_id=actor, request=request
        )
        if facts.entitlement is None or any(
            item.application_state != "APPLIED" for item in facts.targets
        ):
            raise EosHrLeaveBasisError(
                "ORIGINAL_EFFECT_PENDING", "Original HR application is pending"
            )
        definition, policy, approval = require_cancellation_definition(
            sessions, tenant, document["definition_id"]
        )
        if (
            definition["definition_digest"]
            != document["current_revision"]["definition_digest"]
        ):
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_DEFINITION_CHANGED", "Submitted definition differs"
            )
        workflow = self._workflow(sessions)
        approval_preview = workflow.preview(
            tenant_id=tenant,
            document_id=document["document_id"],
            owner_subject_id=actor,
            effective_at=self._clock(),
        )
        line = workflow.select_line(
            preview=approval_preview,
            preview_hash=approval_preview["preview_hash"],
            revision_no=document["current_revision_no"],
            selected_approvers=selected,
        )
        # Review CAS binds authority/choices, not the instant of an equivalent lookup.
        review_line_hash = semantic_sha256_hash_ref({"domain": "eos.hr-cancellation-review-line.v1",
            "line": {key: value for key, value in line.items() if key not in {"preview_hash", "approval_line_hash"}}})
        quantities = committed_quantities(
            session, tenant=tenant, request=request, lock=lock
        )
        return self._facts_preview(
            sessions,
            document,
            facts,
            request,
            policy,
            approval,
            review_line_hash,
            quantities,
        ), approval_preview

    def _facts_preview(
        self,
        sessions,
        document,
        facts,
        request,
        policy,
        approval,
        line_hash,
        quantities,
    ):
        tenant, actor, now = (
            document["tenant_id"],
            document["owner_subject_id"],
            self._clock(),
        )
        if not facts.checked_at <= now < facts.expires_at:
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_FACTS_STALE", "HR observation expired"
            )
        context = SqlAlchemyEosOrganizationRepository(
            sessions
        ).resolve_subject_company_context(
            tenant_id=tenant, subject_id=actor, effective_at=now
        )
        if (
            str(facts.query.company_id) != document["company_id"]
            or context["company_id"] != document["company_id"]
        ):
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_COMPANY_CHANGED",
                "Current employee company differs",
                403,
            )
        authorization = self._basis._authorize(tenant, actor)
        if not facts.checked_at <= self._clock() < facts.expires_at:
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_FACTS_STALE",
                "HR observation expired during authorization",
            )
        if any(
            quantities[str(item.selector.effect_id)] + selection.quantity_minutes
            > item.original.effect.quantity_minutes
            for item, selection in zip(facts.targets, request.targets, strict=True)
        ):
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_QUANTITY_EXCEEDED",
                "Committed cancellations exceed the remaining original quantity",
            )
        targets = [
            HrLeaveCancellationTarget(
                original=item.original,
                original_reserve_event_id=item.reserve.leave_event_id,
                original_use_event_id=item.use.leave_event_id,
                quantity_minutes=selection.quantity_minutes,
                committed_cancelled_minutes=quantities[str(item.selector.effect_id)],
            )
            for item, selection in zip(facts.targets, request.targets, strict=True)
        ]
        codes = []
        if any(month.state == "CLOSED" for month in facts.months):
            codes.append("PERIOD_CLOSED")
        if not policy.allow_retroactive and any(
            item.original.effect.effective_date
            <= now.astimezone(ZoneInfo(facts.query.business_timezone)).date()
            for item in targets
        ):
            codes.append("RETROACTIVE_DISABLED")
        body = {
            "tenant_id": tenant,
            "company_id": facts.query.company_id,
            "employee_ref": actor,
            "original_document_id": request.original_document_id,
            "original_document_revision": request.original_document_revision,
            "original_document_content_hash": request.original_document_content_hash,
            "leave_class": facts.query.leave_class,
            "entitlement_period_start": facts.entitlement.period_start,
            "entitlement_period_end": facts.entitlement.period_end,
            "business_timezone": facts.query.business_timezone,
            "policy": policy,
            "policy_hash": policy.semantic_hash,
            "approval_policy_version": approval["version"],
            "approval_policy_hash": approval["policy_hash"],
            "approval_line_hash": line_hash,
            "actor_subject_id": actor,
            "request": request,
            "targets": targets,
            "authorization": CurrentHrAuthorization(
                revision_hash=authorization,
                checked_at=now,
                expires_at=min(now + timedelta(seconds=60), facts.expires_at),
                company_authority_hash=semantic_sha256_hash_ref({"domain": "eos.hr-cancellation-company-binding.v1",
                    "authority": {key: value for key, value in context.items() if key not in {"effective_at", "authority_hash"}}}),
            ),
            "blocking_codes": sorted(codes),
            "ready_to_submit": not codes,
        }
        provisional = HrLeaveCancellationPreview.model_construct(**body)
        wire = provisional.model_dump(
            mode="json", exclude={"preview_hash", "authorization"}, warnings=False
        )
        wire["authorization"] = body["authorization"].model_dump(
            mode="json", exclude={"checked_at", "expires_at"}
        )
        body["preview_hash"] = semantic_sha256_hash_ref(
            {"domain": "eos.hr-leave-cancellation-preview.v1", "preview": wire}
        )
        return HrLeaveCancellationPreview.model_validate(body)

    def preview(self, *, tenant_id, actor_subject_id, document_id, selected_approvers):
        with self._sessions.begin() as session:
            document = self._document(
                self._sessions, tenant_id, document_id, actor_subject_id
            )
            preview, approval = self._preview(
                session, document, selected_approvers, lock=False
            )
            return {"preview": preview, "approval_preview": approval}

    def submit(
        self,
        *,
        tenant_id,
        actor_subject_id,
        document_id,
        selected_approvers,
        preview_hash,
        expected_version,
        expected_revision,
        content_hash,
    ):
        with self._sessions.begin() as session:
            session.execute(
                select(EOS_EA_DOCUMENT_TABLE)
                .where(
                    EOS_EA_DOCUMENT_TABLE.c.tenant_id == tenant_id,
                    EOS_EA_DOCUMENT_TABLE.c.document_id == document_id,
                )
                .with_for_update()
            ).all()
            sessions = sessionmaker(
                bind=session.connection(), join_transaction_mode="rollback_only"
            )
            document = self._document(
                sessions, tenant_id, document_id, actor_subject_id
            )
            if document["state"] == "DRAFT":
                preview, approval = self._preview(
                    session, document, selected_approvers, lock=True
                )
                if not preview.ready_to_submit or preview.preview_hash != preview_hash:
                    raise EosHrLeaveBasisError(
                        "HR_CANCELLATION_PREVIEW_CHANGED",
                        "Cancellation preview is blocked or stale",
                    )
                document = self._workflow(sessions).submit(
                    tenant_id=tenant_id,
                    document_id=document_id,
                    owner_subject_id=actor_subject_id,
                    expected_version=expected_version,
                    expected_revision=expected_revision,
                    content_hash=content_hash,
                    effective_at=datetime.fromisoformat(approval["effective_at"].replace("Z", "+00:00")),
                    preview_hash=approval["preview_hash"],
                    selected_approvers=selected_approvers,
                    session=session,
                )
            elif (
                document["submitted_revision_no"] != expected_revision
                or document["submitted_content_hash"] != content_hash
            ):
                raise EosHrLeaveBasisError(
                    "HR_CANCELLATION_REPLAY_CONFLICT", "Submission revision differs"
                )
            else:
                case = SqlAlchemyEosScopedApprovalRepository(sessions).get_case(
                    tenant_id=tenant_id, case_id=document["approval_case_id"]
                )
                expected = sorted(
                    (item["stage_order"], item["subject_id"])
                    for item in case["stage_nominations"]
                )
                actual = sorted(
                    (item["stage_order"], item["subject_id"])
                    for item in selected_approvers
                )
                if actual != expected:
                    raise EosHrLeaveBasisError(
                        "HR_CANCELLATION_REPLAY_CONFLICT", "Submitted approvers differ"
                    )
        self._basis._authorize(tenant_id, actor_subject_id)
        return {
            **document,
            "approval_receipt": self._scoped.publish_document_case(
                tenant_id=tenant_id,
                case_id=document["approval_case_id"],
                requester_subject_id=actor_subject_id,
                caller=CALLER,
            ),
        }

    def finalize_in_session(self, session, *, coordinator, case, document, admitted):
        from nex_runtime.hr_effect_contracts import HR_EFFECT_EVENT_TYPE
        from nex_runtime.hr_leave_cancellation_contracts import (
            HrLeaveCancellationDecision,
        )

        from .accounting_approval import EOS_SCOPED_APPROVAL_DECISION_TABLE
        from .business_transactions import EosBusinessOperationRequest

        effect_id = hr_leave_cancellation_identity(
            case["tenant_id"],
            document["document_id"],
            document["submitted_revision_no"],
        )
        existing = session.scalar(
            select(EOS_BUSINESS_OPERATION_TABLE.c.result_json).where(
                EOS_BUSINESS_OPERATION_TABLE.c.tenant_id == case["tenant_id"],
                EOS_BUSINESS_OPERATION_TABLE.c.business_operation_id == str(effect_id),
            )
        )
        if existing is not None:
            authority = HrLeaveCancellationAuthority.model_validate(
                existing["hr_effect_authority"]
            )
            if (
                str(authority.case_id) != str(case["case_id"])
                or authority.document_content_hash != document["submitted_content_hash"]
                or authority.effect_id != effect_id
            ):
                raise EosHrLeaveBasisError(
                    "HR_CANCELLATION_REPLAY_CONFLICT",
                    "Existing terminal authority differs",
                )
            return
        sessions = sessionmaker(
            bind=session.connection(), join_transaction_mode="rollback_only"
        )
        request = HrLeaveCancellationRequest.model_validate(
            document["current_revision"]["payload"]
        )
        quantities = committed_quantities(
            session, tenant=case["tenant_id"], request=request, lock=True
        )
        facts = self._basis.resolve(
            tenant_id=case["tenant_id"],
            actor_subject_id=document["owner_subject_id"],
            request=request,
        )
        if facts.entitlement is None or any(
            item.application_state != "APPLIED" for item in facts.targets
        ):
            raise EosHrLeaveBasisError(
                "ORIGINAL_EFFECT_PENDING", "Original HR application is pending"
            )
        definition, policy, approval = require_cancellation_definition(
            sessions, case["tenant_id"], document["definition_id"]
        )
        if (
            definition["definition_digest"]
            != document["current_revision"]["definition_digest"]
        ):
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_DEFINITION_CHANGED", "Submitted definition differs"
            )
        if (case["approval_policy_hash"], case["approval_policy_version"]) != (
            approval["policy_hash"],
            approval["version"],
        ):
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_POLICY_CHANGED",
                "Approval policy changed after submission",
            )
        preview = self._facts_preview(
            sessions,
            document,
            facts,
            request,
            policy,
            approval,
            document["approval_line_hash"],
            quantities,
        )
        if not preview.ready_to_submit:
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_BLOCKED", "Cancellation is no longer ready"
            )
        decisions = (
            session.execute(
                select(EOS_SCOPED_APPROVAL_DECISION_TABLE)
                .where(
                    EOS_SCOPED_APPROVAL_DECISION_TABLE.c.tenant_id == case["tenant_id"],
                    EOS_SCOPED_APPROVAL_DECISION_TABLE.c.case_id == case["case_id"],
                )
                .order_by(EOS_SCOPED_APPROVAL_DECISION_TABLE.c.stage_order)
            )
            .mappings()
            .all()
        )
        stages = _stages(approval)
        if len(decisions) != len(stages):
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_DECISIONS_INCOMPLETE",
                "All blocking decisions are required",
            )
        typed_decisions = [
            HrLeaveCancellationDecision.model_validate(
                {
                    **{
                        key: decision[key]
                        for key in HrLeaveCancellationDecision.model_fields
                        if key in decision
                    },
                    "line_type": stage["line_type"],
                    "authority_role": stage["authority_role"],
                }
            )
            for decision, stage in zip(decisions, stages, strict=True)
        ]
        body = {
            key: getattr(preview, key) for key in HrLeaveCancellationBasis.model_fields
        }
        day = (
            admitted["decided_at"]
            .astimezone(ZoneInfo(preview.business_timezone))
            .date()
        )
        targets = []
        for item in preview.targets:
            targets.append(
                {
                    **item.model_dump(mode="json"),
                    "release_event_id": hr_leave_cancellation_event_identity(
                        effect_id, item.original.effect_id, "RELEASE"
                    ),
                    "use_reversal_event_id": hr_leave_cancellation_event_identity(
                        effect_id, item.original.effect_id, "USE_REVERSAL"
                    ),
                    "release_effective_date": max(
                        item.original.effect.reserve_from,
                        min(day, item.original.effect.effective_date),
                    ),
                    "use_reversal_effective_date": item.original.effect.effective_date,
                }
            )
        body.update(
            effect_id=effect_id,
            document_id=document["document_id"],
            document_revision=document["submitted_revision_no"],
            document_content_hash=document["submitted_content_hash"],
            definition_id=document["definition_id"],
            definition_digest=document["current_revision"]["definition_digest"],
            case_id=case["case_id"],
            reason_hash=semantic_sha256_hash_ref({"reason": request.reason}),
            decided_at=admitted["decided_at"],
            decisions=typed_decisions,
            targets=targets,
        )
        provisional = HrLeaveCancellationAuthority.model_construct(**body)
        wire = provisional.model_dump(
            mode="json", exclude={"effect_semantic_hash"}, warnings=False
        )
        body["effect_semantic_hash"] = semantic_sha256_hash_ref(
            {"domain": provisional.schema_version, "authority": wire}
        )
        authority = HrLeaveCancellationAuthority.model_validate(body)
        coordinator.execute_in_session(
            session,
            EosBusinessOperationRequest(
                tenant_id=case["tenant_id"],
                business_operation_id=str(effect_id),
                idempotency_key=f"hr-effect:{effect_id}",
                operation=CANCELLATION_OPERATION,
                payload_hash=authority.effect_semantic_hash,
                event_type=HR_EFFECT_EVENT_TYPE,
            ),
            lambda _session: {"hr_effect_authority": authority.model_dump(mode="json")},
        )
