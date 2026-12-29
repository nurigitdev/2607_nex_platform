from __future__ import annotations

from datetime import UTC, date, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from nex_runtime.hr_effect_contracts import (
    HR_EFFECT_EVENT_TYPE,
    HR_EFFECT_HANDLER,
    HR_EFFECT_OPERATIONS,
    ApprovedHrDecision,
    ExceptionEffect,
    HrEffectAuthority,
    HrEffectDelivery,
    HrEffectSource,
    LeaveEffect,
    ScheduleEffect,
    hr_effect_identity,
)
from nex_runtime.hr_leave_cancellation_contracts import (
    HrLeaveCancellationAuthority,
    HrLeaveCancellationSource,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .accounting_approval import EOS_SCOPED_APPROVAL_DECISION_TABLE
from .business_transactions import (
    EOS_BUSINESS_OPERATION_TABLE,
    EOS_OUTBOX_TABLE,
    EosBusinessOperationRequest,
)
from .electronic_approval_catalog import EOS_EA_DOCUMENT_DEFINITION_TABLE
from .electronic_approval_documents import (
    EOS_EA_DOCUMENT_REVISION_TABLE,
    EOS_EA_DOCUMENT_TABLE,
)
from .employee_directory import SqlAlchemyEosEmployeeDirectoryRepository
from .legal_entities import SqlAlchemyEosLegalEntityRepository
from .organization import SqlAlchemyEosOrganizationRepository
from .scoped_approvals import EOS_SCOPED_APPROVAL_CASE_TABLE


class EosHrEffectError(ValueError):
    def __init__(self, code: str, detail: str, status_code: int = 409):
        self.error_code = code
        self.detail = detail
        self.status_code = status_code
        self.retryable = status_code >= 500
        super().__init__(detail)


def require_effect_template(definition):
    fields = {row["key"]: row for row in definition["template_definition"]["fields"]}
    if set(fields) & {
        "employee_ref",
        "company_id",
        "event_kind",
        "effect",
        "approval_receipt",
    }:
        raise ValueError("Owner-derived authority cannot be a template input")
    operation = definition["document_type_code"]
    required = (
        {
            "leave_dates": "DATE_RANGE",
            "leave_class": "SELECT",
            "quantity_minutes": "NUMBER",
        }
        if operation == "HR.LEAVE.REQUEST"
        else {"policy_id": "TEXT", "effective_from": "DATE"}
        if operation == "HR.FLEXIBLE_SCHEDULE.REQUEST"
        else {
            "exception_kind": "SELECT",
            "effective_from": "TEXT",
            "effective_until": "TEXT",
        }
    )
    for key, control in required.items():
        if (
            key not in fields
            or fields[key]["control"] != control
            or not fields[key]["required"]
        ):
            raise ValueError("Typed HR template requires explicit fields")


def effect_requests(
    definition: dict[str, Any],
    payload: dict[str, Any],
    approval_date: date | None = None,
):
    """Decode only the explicitly admitted handler; no applicant-authored ledger kinds."""
    if definition.get("handler_key") != HR_EFFECT_HANDLER:
        return []
    operation = definition["document_type_code"]
    if operation not in HR_EFFECT_OPERATIONS:
        raise ValueError("HR handler operation is not admitted")
    if operation == "HR.LEAVE.REQUEST":
        dates = payload["leave_dates"]
        start = date.fromisoformat(dates["start"])
        end = date.fromisoformat(dates["end"])
        count = (end - start).days + 1
        if not 1 <= count <= 366:
            raise ValueError("leave interval must contain 1 to 366 dates")
        quantity = _minutes(payload["quantity_minutes"])
        return [
            LeaveEffect(
                kind="LEAVE",
                leave_class=payload["leave_class"],
                effective_date=day,
                reserve_from=min(day, approval_date or day),
                quantity_minutes=quantity,
            )
            for day in (start + timedelta(days=index) for index in range(count))
        ]
    if operation == "HR.FLEXIBLE_SCHEDULE.REQUEST":
        return [
            ScheduleEffect(
                kind="SCHEDULE",
                policy_id=payload["policy_id"],
                effective_from=payload["effective_from"],
                effective_until=payload.get("effective_until"),
            )
        ]
    effect = ExceptionEffect(
        kind="EXCEPTION",
        exception_kind=payload["exception_kind"],
        effective_from=payload["effective_from"],
        effective_until=payload["effective_until"],
        recognized_minutes=_minutes(payload["recognized_minutes"], minimum=0)
        if payload.get("recognized_minutes") is not None
        else None,
    )
    direct = effect.exception_kind in {
        "DIRECT_TO_SITE",
        "BUSINESS_TRIP",
        "OFFSITE_WORK",
        "REMOTE_WORK",
    }
    if (operation == "HR.DIRECT_ATTENDANCE.REQUEST") != direct:
        raise ValueError("exception kind differs from HR operation")
    return [effect]


def _minutes(value, *, minimum=1):
    number = Decimal(str(value))
    if not number.is_finite() or number != int(number) or not minimum <= number <= 1440:
        raise ValueError("minutes must be an explicit integral day quantity")
    return int(number)


class EosHrApprovalEffectObserver:
    def __init__(self, coordinator, *, cancellation=None):
        self._coordinator = coordinator
        self._cancellation = cancellation

    def apply_in_session(self, session: Session, *, case, document, admitted):
        definition = (
            session.execute(
                select(EOS_EA_DOCUMENT_DEFINITION_TABLE).where(
                    EOS_EA_DOCUMENT_DEFINITION_TABLE.c.tenant_id
                    == document["tenant_id"],
                    EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_id
                    == document["definition_id"],
                )
            )
            .mappings()
            .one()
        )
        from nex_runtime.hr_leave_cancellation_contracts import CANCELLATION_HANDLER

        if definition["handler_key"] == CANCELLATION_HANDLER:
            if case["state"] != "APPROVED":
                return
            if self._cancellation is None:
                raise EosHrEffectError(
                    "HR_CANCELLATION_UNAVAILABLE",
                    "Cancellation owner is unavailable",
                    503,
                )
            self._cancellation.finalize_in_session(
                session,
                coordinator=self._coordinator,
                case=case,
                document=document,
                admitted=admitted,
            )
            return
        if definition["handler_key"] != HR_EFFECT_HANDLER:
            return
        if case["state"] != "APPROVED":
            return
        if (
            definition["definition_digest"]
            != document["current_revision"]["definition_digest"]
        ):
            raise EosHrEffectError(
                "HR_EFFECT_DEFINITION_CHANGED", "Submitted definition differs"
            )
        sessions = sessionmaker(
            bind=session.connection(), join_transaction_mode="rollback_only"
        )
        profile = SqlAlchemyEosEmployeeDirectoryRepository(sessions).get_profile(
            tenant_id=document["tenant_id"], subject_id=document["owner_subject_id"]
        )
        if profile is None or profile["status"] != "ACTIVE":
            raise EosHrEffectError(
                "HR_EMPLOYEE_MAPPING_UNPROVEN", "Active employee mapping is required"
            )
        company_context = SqlAlchemyEosOrganizationRepository(
            sessions
        ).resolve_subject_company_context(
            tenant_id=document["tenant_id"],
            subject_id=document["owner_subject_id"],
            effective_at=admitted["decided_at"],
        )
        if company_context["company_id"] != document["company_id"]:
            raise EosHrEffectError(
                "HR_EMPLOYEE_COMPANY_MISMATCH",
                "Employee company differs from submitted document",
            )
        company = SqlAlchemyEosLegalEntityRepository(sessions).get_legal_entity(
            tenant_id=document["tenant_id"], company_id=document["company_id"]
        )
        decisions = [
            ApprovedHrDecision.model_validate(
                {key: row[key] for key in ApprovedHrDecision.model_fields}
            )
            for row in session.execute(
                select(EOS_SCOPED_APPROVAL_DECISION_TABLE)
                .where(
                    EOS_SCOPED_APPROVAL_DECISION_TABLE.c.tenant_id == case["tenant_id"],
                    EOS_SCOPED_APPROVAL_DECISION_TABLE.c.case_id == case["case_id"],
                )
                .order_by(EOS_SCOPED_APPROVAL_DECISION_TABLE.c.stage_order)
            ).mappings()
        ]
        if len(decisions) != case["stage_count"]:
            raise EosHrEffectError(
                "HR_EFFECT_DECISIONS_INCOMPLETE", "Every blocking decision is required"
            )
        effects = effect_requests(
            dict(definition),
            document["current_revision"]["payload"],
            admitted["decided_at"]
            .astimezone(ZoneInfo(company["business_timezone"]))
            .date(),
        )
        for index, effect in enumerate(effects):
            effect_id = hr_effect_identity(
                document["tenant_id"],
                document["document_id"],
                document["submitted_revision_no"],
                document["document_type_code"],
                index,
            )
            provisional = HrEffectAuthority.model_construct(
                tenant_id=document["tenant_id"],
                company_id=company["company_id"],
                employee_ref=document["owner_subject_id"],
                employee_profile_version=profile["version"],
                employee_company_hash=company_context["authority_hash"],
                effect_id=effect_id,
                effect_index=index,
                canonical_operation_id=document["document_type_code"],
                document_id=document["document_id"],
                document_revision=document["submitted_revision_no"],
                document_content_hash=document["submitted_content_hash"],
                definition_id=document["definition_id"],
                definition_digest=definition["definition_digest"],
                case_id=case["case_id"],
                approval_policy_id=case["approval_policy_id"],
                approval_policy_version=case["approval_policy_version"],
                approval_policy_hash=case["approval_policy_hash"],
                approval_line_hash=document["approval_line_hash"],
                decided_at=admitted["decided_at"].astimezone(UTC),
                decisions=decisions,
                effect=effect,
            )
            body = provisional.model_dump(
                mode="json", exclude={"effect_semantic_hash"}, warnings=False
            )
            body["effect_semantic_hash"] = semantic_sha256_hash_ref(body)
            authority = HrEffectAuthority.model_validate(body)
            self._coordinator.execute_in_session(
                session,
                EosBusinessOperationRequest(
                    tenant_id=document["tenant_id"],
                    business_operation_id=str(effect_id),
                    idempotency_key=f"hr-effect:{effect_id}",
                    operation=document["document_type_code"],
                    payload_hash=authority.effect_semantic_hash,
                    event_type=HR_EFFECT_EVENT_TYPE,
                ),
                lambda _session, authority=authority: {
                    "hr_effect_authority": authority.model_dump(mode="json")
                },
            )


class EosHrEffectSource:
    authority_model = HrEffectAuthority
    source_model = HrEffectSource

    def __init__(self, sessions):
        self._sessions = sessions

    def get(self, *, tenant_id, effect_id):
        try:
            with self._sessions() as session:
                row = (
                    session.execute(
                        select(
                            EOS_BUSINESS_OPERATION_TABLE,
                            EOS_OUTBOX_TABLE.c.event_id,
                            EOS_OUTBOX_TABLE.c.event_type,
                            EOS_OUTBOX_TABLE.c.event_payload,
                            EOS_OUTBOX_TABLE.c.event_payload_hash,
                        )
                        .join(
                            EOS_OUTBOX_TABLE,
                            (
                                EOS_OUTBOX_TABLE.c.tenant_id
                                == EOS_BUSINESS_OPERATION_TABLE.c.tenant_id
                            )
                            & (
                                EOS_OUTBOX_TABLE.c.business_operation_id
                                == EOS_BUSINESS_OPERATION_TABLE.c.business_operation_id
                            ),
                        )
                        .where(
                            EOS_BUSINESS_OPERATION_TABLE.c.tenant_id == tenant_id,
                            EOS_BUSINESS_OPERATION_TABLE.c.business_operation_id
                            == str(effect_id),
                            EOS_BUSINESS_OPERATION_TABLE.c.commit_state == "COMMITTED",
                            EOS_OUTBOX_TABLE.c.event_type == HR_EFFECT_EVENT_TYPE,
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if row is None:
                    raise EosHrEffectError(
                        "HR_EFFECT_NOT_FOUND", "Approved HR effect was not found", 404
                    )
                authority = self.authority_model.model_validate(
                    row["result_json"]["hr_effect_authority"]
                )
                case = (
                    session.execute(
                        select(EOS_SCOPED_APPROVAL_CASE_TABLE).where(
                            EOS_SCOPED_APPROVAL_CASE_TABLE.c.tenant_id == tenant_id,
                            EOS_SCOPED_APPROVAL_CASE_TABLE.c.case_id
                            == str(authority.case_id),
                        )
                    )
                    .mappings()
                    .one()
                )
                document = (
                    session.execute(
                        select(EOS_EA_DOCUMENT_TABLE).where(
                            EOS_EA_DOCUMENT_TABLE.c.tenant_id == tenant_id,
                            EOS_EA_DOCUMENT_TABLE.c.document_id
                            == str(authority.document_id),
                        )
                    )
                    .mappings()
                    .one()
                )
                decisions = (
                    session.execute(
                        select(EOS_SCOPED_APPROVAL_DECISION_TABLE)
                        .where(
                            EOS_SCOPED_APPROVAL_DECISION_TABLE.c.tenant_id == tenant_id,
                            EOS_SCOPED_APPROVAL_DECISION_TABLE.c.case_id
                            == str(authority.case_id),
                        )
                        .order_by(EOS_SCOPED_APPROVAL_DECISION_TABLE.c.stage_order)
                    )
                    .mappings()
                    .all()
                )
                from nex_runtime.hr_leave_cancellation_contracts import (
                    HrLeaveCancellationDecision,
                )

                decision_model = ApprovedHrDecision
                stages = None
                approval_policy_id = (
                    authority.policy.approval_policy_id
                    if isinstance(authority, HrLeaveCancellationAuthority)
                    else authority.approval_policy_id
                )
                if isinstance(authority, HrLeaveCancellationAuthority):
                    from .approval_policies import SqlAlchemyEosApprovalPolicyRepository
                    from .electronic_approval_workflow import _stages

                    policy = SqlAlchemyEosApprovalPolicyRepository(
                        sessionmaker(
                            bind=session.connection(),
                            join_transaction_mode="rollback_only",
                        )
                    ).get_policy(
                        tenant_id=tenant_id, approval_policy_id=str(approval_policy_id)
                    )
                    if policy is None:
                        raise EosHrEffectError(
                            "HR_EFFECT_SOURCE_CONFLICT",
                            "Cancellation policy is missing",
                        )
                    stages = _stages(policy)
                    if len(stages) != len(decisions):
                        raise EosHrEffectError(
                            "HR_EFFECT_SOURCE_CONFLICT", "Cancellation decisions differ"
                        )
                    decision_model = HrLeaveCancellationDecision
                approved = [
                    decision_model.model_validate(
                        {
                            **{
                                key: item[key]
                                for key in decision_model.model_fields
                                if key in item
                            },
                            **(
                                {
                                    "line_type": stages[index]["line_type"],
                                    "authority_role": stages[index]["authority_role"],
                                }
                                if stages is not None
                                else {}
                            ),
                        }
                    )
                    for index, item in enumerate(decisions)
                ]
                revision = (
                    session.execute(
                        select(EOS_EA_DOCUMENT_REVISION_TABLE).where(
                            EOS_EA_DOCUMENT_REVISION_TABLE.c.tenant_id == tenant_id,
                            EOS_EA_DOCUMENT_REVISION_TABLE.c.document_id
                            == str(authority.document_id),
                            EOS_EA_DOCUMENT_REVISION_TABLE.c.revision_no
                            == authority.document_revision,
                        )
                    )
                    .mappings()
                    .one()
                )
                if (
                    case["state"] != "APPROVED"
                    or document["state"] != "APPROVED"
                    or document["submitted_content_hash"]
                    != authority.document_content_hash
                    or document["approval_case_id"] != str(authority.case_id)
                    or document["submitted_revision_no"] != authority.document_revision
                    or document["approval_line_hash"] != authority.approval_line_hash
                    or document["owner_subject_id"] != authority.employee_ref
                    or str(document["company_id"]) != str(authority.company_id)
                    or str(document["definition_id"]) != str(authority.definition_id)
                    or revision["definition_digest"] != authority.definition_digest
                    or row["payload_hash"] != authority.effect_semantic_hash
                    or str(case["approval_policy_id"]) != str(approval_policy_id)
                    or case["approval_policy_version"]
                    != authority.approval_policy_version
                    or case["approval_policy_hash"] != authority.approval_policy_hash
                    or list(approved) != list(authority.decisions)
                    or len(decisions) != case["stage_count"]
                    or str(authority.effect_id) != str(effect_id)
                    or authority.tenant_id != tenant_id
                    or authority.canonical_operation_id != row["operation"]
                ):
                    raise EosHrEffectError(
                        "HR_EFFECT_SOURCE_CONFLICT", "Terminal effect lineage differs"
                    )
                delivery = HrEffectDelivery.model_validate(
                    {key: row[key] for key in HrEffectDelivery.model_fields}
                )
                if isinstance(authority, HrLeaveCancellationAuthority):
                    from nex_runtime.hr_leave_cancellation_contracts import (
                        HrLeaveCancellationPolicy,
                        HrLeaveCancellationRequest,
                    )

                    definition = (
                        session.execute(
                            select(EOS_EA_DOCUMENT_DEFINITION_TABLE).where(
                                EOS_EA_DOCUMENT_DEFINITION_TABLE.c.tenant_id
                                == tenant_id,
                                EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_id
                                == str(authority.definition_id),
                            )
                        )
                        .mappings()
                        .one()
                    )
                    request = HrLeaveCancellationRequest.model_validate(
                        revision["payload"]
                    )
                    rules = HrLeaveCancellationPolicy.model_validate(
                        definition["template_definition"]["handler_policy"]
                    )
                    if (
                        rules != authority.policy
                        or semantic_sha256_hash_ref({"reason": request.reason})
                        != authority.reason_hash
                        or [
                            (item.original_effect_id, item.quantity_minutes)
                            for item in request.targets
                        ]
                        != [
                            (item.original.effect_id, item.quantity_minutes)
                            for item in authority.targets
                        ]
                        or request.original_document_id
                        != authority.original_document_id
                        or request.original_document_revision
                        != authority.original_document_revision
                        or request.original_document_content_hash
                        != authority.original_document_content_hash
                        or policy["policy_hash"] != authority.approval_policy_hash
                    ):
                        raise EosHrEffectError(
                            "HR_EFFECT_SOURCE_CONFLICT",
                            "Cancellation source request differs",
                        )
                return self.source_model(delivery=delivery, authority=authority)
        except EosHrEffectError:
            raise
        except (ValueError, KeyError) as exc:
            raise EosHrEffectError(
                "HR_EFFECT_SOURCE_INVALID", "Stored effect source is invalid"
            ) from exc
        except SQLAlchemyError as exc:
            raise EosHrEffectError(
                "HR_EFFECT_SOURCE_UNAVAILABLE",
                "Approved effect source is unavailable",
                503,
            ) from exc


class EosHrCancellationSource(EosHrEffectSource):
    """Explicit cancellation source; legacy v2 reader remains strict."""

    authority_model = HrLeaveCancellationAuthority
    source_model = HrLeaveCancellationSource


class EosHrApprovalEffectSource(EosHrEffectSource):
    """Owner API dispatches by the committed operation, never by a parse failure."""

    def get(self, *, tenant_id, effect_id):
        try:
            with self._sessions() as session:
                operation = session.scalar(
                    select(EOS_BUSINESS_OPERATION_TABLE.c.operation).where(
                        EOS_BUSINESS_OPERATION_TABLE.c.tenant_id == tenant_id,
                        EOS_BUSINESS_OPERATION_TABLE.c.business_operation_id
                        == str(effect_id),
                        EOS_BUSINESS_OPERATION_TABLE.c.commit_state == "COMMITTED",
                    )
                )
        except SQLAlchemyError as exc:
            raise EosHrEffectError(
                "HR_EFFECT_SOURCE_UNAVAILABLE", "Effect owner is unavailable", 503
            ) from exc
        from nex_runtime.hr_leave_cancellation_contracts import CANCELLATION_OPERATION

        if operation == CANCELLATION_OPERATION:
            return EosHrCancellationSource(self._sessions).get(
                tenant_id=tenant_id, effect_id=effect_id
            )
        return super().get(tenant_id=tenant_id, effect_id=effect_id)
