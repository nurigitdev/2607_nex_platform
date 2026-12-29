"""Owner-scoped selectors, actual HR inspection and audited same-event recovery."""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import httpx
from nex_runtime.hr_effect_contracts import HR_EFFECT_EVENT_TYPE, hr_effect_identity
from nex_runtime.hr_leave_cancellation_contracts import (
    CANCELLATION_OPERATION,
    CANCELLATION_RETRY_SCOPE,
    CANCELLATION_SCOPE,
    HrLeaveCancellationRequest,
    hr_leave_cancellation_identity,
)
from nex_runtime.hr_leave_cancellation_entry_contracts import (
    HR_CANCELLATION_INSPECT_PATH,
    HrCancellationEffectInspection,
    HrCancellationEffectStatus,
    HrCancellationOriginal,
    HrCancellationRetry,
    HrCancellationRetryResult,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import select, update

from .authorization import AuthorizationSubjectDenied
from .business_transactions import EOS_OUTBOX_TABLE
from .electronic_approval_catalog import (
    SqlAlchemyEosElectronicApprovalCatalogRepository,
)
from .electronic_approval_documents import (
    EOS_EA_DOCUMENT_TABLE,
    SqlAlchemyEosElectronicApprovalDocumentRepository,
)
from .employee_directory import SqlAlchemyEosEmployeeDirectoryRepository
from .hr_approval_effects import (
    EosHrCancellationSource,
    EosHrEffectSource,
    effect_requests,
)
from .hr_leave_cancellation import committed_quantities
from .hr_leave_cancellation_basis import (
    EosHrLeaveBasisError,
    HttpHrLeaveCancellationBasisClient,
)
from .organization import SqlAlchemyEosOrganizationRepository
from .organization_historical_authorization import (
    normalize_effective_authorization_revision,
)

RETRYABLE_CODES = frozenset(
    {
        "HR_LEAVE_PERIOD_CLOSED",
        "EOS_OUTBOX_ACK_UNCONFIRMED",
        "EOS_HR_EFFECT_DELIVERY_UNCONFIRMED",
        "HR_EFFECT_PERSISTENCE_UNAVAILABLE",
        "HR_OWNER_TRUST_UNAVAILABLE",
    }
)


@dataclass(frozen=True)
class HttpHrCancellationInspectionClient(HttpHrLeaveCancellationBasisClient):
    def resolve(self, delivery):
        try:
            with (
                httpx.Client(
                    transport=self.transport,
                    timeout=self.timeout_seconds,
                    follow_redirects=False,
                ) as client,
                client.stream(
                    "POST",
                    self.base_url.rstrip("/") + HR_CANCELLATION_INSPECT_PATH,
                    headers={
                        "Authorization": "Bearer " + self.service_token,
                        "Cache-Control": "no-store",
                    },
                    json=delivery.model_dump(mode="json"),
                ) as response,
            ):
                if response.status_code != 200:
                    raise EosHrLeaveBasisError(
                        "HR_CANCELLATION_INSPECTION_DENIED",
                        "HR inspection denied or unavailable",
                        response.status_code
                        if response.status_code in {403, 404, 409, 422, 503}
                        else 502,
                    )
                if not response.headers.get("content-type", "").startswith(
                    "application/json"
                ):
                    raise ValueError("HR inspection must be JSON")
                data, count = [], 0
                for chunk in response.iter_bytes():
                    count += len(chunk)
                    if count > 1024 * 1024:
                        raise ValueError("Inspection exceeds owner response bound")
                    data.append(chunk)
            result = HrCancellationEffectInspection.model_validate_json(b"".join(data))
            if (
                result.delivery != delivery
                or not result.checked_at <= self.clock() < result.expires_at
            ):
                raise ValueError("HR inspection is not fresh and request-bound")
            return result
        except httpx.HTTPError as exc:
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_INSPECTION_UNAVAILABLE",
                "HR inspection unavailable",
                503,
            ) from exc
        except (ValueError, TypeError, AttributeError) as exc:
            if isinstance(exc, EosHrLeaveBasisError):
                raise
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_INSPECTION_INVALID", "Invalid HR inspection", 502
            ) from exc


class EosHrCancellationEntry:
    def __init__(
        self,
        sessions,
        authorization,
        cancellation,
        inspection,
        *,
        clock=lambda: datetime.now(UTC),
    ):
        (
            self._sessions,
            self._authorization,
            self.cancellation,
            self._inspection,
            self._clock,
        ) = sessions, authorization, cancellation, inspection, clock

    def _active(self, tenant, definition_id):
        definition = SqlAlchemyEosElectronicApprovalCatalogRepository(
            self._sessions
        ).get_definition(tenant_id=tenant, definition_id=str(definition_id))
        activation = None if definition is None else definition["activation"]
        if (
            definition is None
            or definition["document_type_code"] != CANCELLATION_OPERATION
            or definition["renderer_compatibility_version"] < 2
            or activation["state"] != "ACTIVE"
            or activation["effective_from"] is None
        ):
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_NOT_ACTIVE",
                "Reviewed active cancellation definition required",
                409,
            )

        def instant(value):
            return (
                datetime.fromisoformat(value.replace("Z", "+00:00"))
                if isinstance(value, str)
                else value
            )

        if instant(activation["effective_from"]) > self._clock() or (
            activation["effective_until"] is not None
            and instant(activation["effective_until"]) <= self._clock()
        ):
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_NOT_ACTIVE",
                "Cancellation definition is outside its active interval",
                409,
            )

    def create(self, *, tenant_id, actor_subject_id, payload):
        from nex_runtime.hr_leave_cancellation_entry_contracts import (
            HrCancellationDraft,
        )

        command = HrCancellationDraft.model_validate(payload)
        self.current(tenant_id, actor_subject_id, CANCELLATION_SCOPE)
        self._active(tenant_id, command.definition_id)
        return self.cancellation.create_draft(
            tenant_id=tenant_id,
            actor_subject_id=actor_subject_id,
            document_id=str(command.document_id),
            revision_id=str(command.revision_id),
            definition_id=str(command.definition_id),
            title=command.title,
            request=command.payload,
        )

    def approval_preview(self, *, tenant_id, actor_subject_id, document_id, payload):
        if set(payload) - {"effective_at"}:
            raise ValueError("Only approval-preview input is admitted")
        doc, _ = self._document(tenant_id, actor_subject_id, document_id)
        self._active(tenant_id, doc["definition_id"])
        return self.cancellation._workflow(self._sessions).preview(
            tenant_id=tenant_id,
            document_id=str(document_id),
            owner_subject_id=actor_subject_id,
            effective_at=self._clock(),
        )

    def cancel(self, *, tenant_id, actor_subject_id, document_id, payload):
        if (
            set(payload) != {"expected_version"}
            or type(payload["expected_version"]) is not int
            or payload["expected_version"] < 1
        ):
            raise ValueError("Draft cancellation requires an exact version")
        self._document(tenant_id, actor_subject_id, document_id)
        return SqlAlchemyEosElectronicApprovalDocumentRepository(
            self._sessions
        ).cancel_draft(
            tenant_id=tenant_id,
            document_id=str(document_id),
            owner_subject_id=actor_subject_id,
            expected_version=payload["expected_version"],
        )

    def revise(self, *, tenant_id, actor_subject_id, document_id, payload):
        from nex_runtime.hr_leave_cancellation_entry_contracts import (
            HrCancellationRevision,
        )

        command = HrCancellationRevision.model_validate(payload)
        doc, _ = self._document(tenant_id, actor_subject_id, document_id)
        self._active(tenant_id, doc["definition_id"])
        return self.cancellation.revise_draft(
            tenant_id=tenant_id,
            actor_subject_id=actor_subject_id,
            document_id=str(document_id),
            revision_id=str(command.revision_id),
            title=command.title,
            request=command.payload,
            expected_version=command.expected_version,
            expected_revision=command.expected_revision,
        )

    def preview(self, *, tenant_id, actor_subject_id, document_id, payload):
        from nex_runtime.hr_leave_cancellation_entry_contracts import (
            HrCancellationPreviewCommand,
        )

        command = HrCancellationPreviewCommand.model_validate(payload)
        doc, _ = self._document(tenant_id, actor_subject_id, document_id)
        self._active(tenant_id, doc["definition_id"])
        return self.cancellation.preview(
            tenant_id=tenant_id,
            actor_subject_id=actor_subject_id,
            document_id=str(document_id),
            selected_approvers=[
                item.model_dump() for item in command.selected_approvers
            ],
        )

    def submit(self, *, tenant_id, actor_subject_id, document_id, payload):
        from nex_runtime.hr_leave_cancellation_entry_contracts import (
            HrCancellationSubmit,
        )

        command = HrCancellationSubmit.model_validate(payload)
        doc, _ = self._document(tenant_id, actor_subject_id, document_id)
        self._active(tenant_id, doc["definition_id"])
        return self.cancellation.submit(
            tenant_id=tenant_id,
            actor_subject_id=actor_subject_id,
            document_id=str(document_id),
            selected_approvers=[
                item.model_dump() for item in command.selected_approvers
            ],
            preview_hash=command.preview_hash,
            expected_version=command.expected_version,
            expected_revision=command.expected_revision,
            content_hash=command.content_hash,
        )

    def current(self, tenant, actor, action):
        try:
            auth = self._authorization.effective_authorization(
                tenant_id=tenant, subject_id=actor
            )
        except AuthorizationSubjectDenied as exc:
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_ACTOR_DENIED", "Current OA subject denied", 403
            ) from exc
        except Exception as exc:
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_AUTHORITY_UNAVAILABLE",
                "Current OA authority unavailable",
                503,
            ) from exc
        if (
            not isinstance(auth, dict)
            or (auth.get("tenant_id"), auth.get("subject_id")) != (tenant, actor)
            or auth.get("active") is not True
            or not isinstance(auth.get("scopes"), (list, tuple, set, frozenset))
            or action not in auth["scopes"]
        ):
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_ACTION_DENIED",
                "Explicit current action is required",
                403,
            )
        try:
            revision = normalize_effective_authorization_revision(
                auth.get("revision_hash")
            )
        except ValueError as exc:
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_AUTHORITY_UNAVAILABLE", "OA revision is invalid", 503
            ) from exc
        profile = SqlAlchemyEosEmployeeDirectoryRepository(self._sessions).get_profile(
            tenant_id=tenant, subject_id=actor
        )
        if profile is None or profile["status"] != "ACTIVE":
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_EMPLOYEE_DENIED",
                "Active company employee required",
                403,
            )
        context = SqlAlchemyEosOrganizationRepository(
            self._sessions
        ).resolve_subject_company_context(
            tenant_id=tenant, subject_id=actor, effective_at=self._clock()
        )
        return context["company_id"], revision

    def list_originals(self, *, tenant_id, actor_subject_id, cursor=None):
        company, _ = self.current(tenant_id, actor_subject_id, CANCELLATION_SCOPE)
        statement = (
            select(EOS_EA_DOCUMENT_TABLE.c.document_id)
            .where(
                EOS_EA_DOCUMENT_TABLE.c.tenant_id == tenant_id,
                EOS_EA_DOCUMENT_TABLE.c.company_id == company,
                EOS_EA_DOCUMENT_TABLE.c.owner_subject_id == actor_subject_id,
                EOS_EA_DOCUMENT_TABLE.c.document_type_code == "HR.LEAVE.REQUEST",
                EOS_EA_DOCUMENT_TABLE.c.state == "APPROVED",
            )
            .order_by(EOS_EA_DOCUMENT_TABLE.c.document_id)
            .limit(51)
        )
        if cursor is not None:
            statement = statement.where(
                EOS_EA_DOCUMENT_TABLE.c.document_id > str(UUID(str(cursor)))
            )
        with self._sessions() as session:
            ids = session.scalars(statement).all()
        repository = SqlAlchemyEosElectronicApprovalDocumentRepository(self._sessions)
        items = []
        for identity in ids[:50]:
            doc = repository.get_owner(
                tenant_id=tenant_id,
                document_id=identity,
                owner_subject_id=actor_subject_id,
            )
            items.append(
                {"document_id": identity, "title": doc["current_revision"]["title"]}
            )
        return {
            "tenant_id": tenant_id,
            "actor_subject_id": actor_subject_id,
            "items": items,
            "next_cursor": ids[49] if len(ids) > 50 else None,
        }

    def original(self, *, tenant_id, actor_subject_id, document_id):
        company, _ = self.current(tenant_id, actor_subject_id, CANCELLATION_SCOPE)
        doc = SqlAlchemyEosElectronicApprovalDocumentRepository(
            self._sessions
        ).get_owner(
            tenant_id=tenant_id,
            document_id=str(document_id),
            owner_subject_id=actor_subject_id,
        )
        if (
            doc is None
            or doc["document_type_code"] != "HR.LEAVE.REQUEST"
            or doc["state"] != "APPROVED"
            or doc["company_id"] != company
        ):
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_ORIGINAL_NOT_FOUND",
                "Approved owner leave not found",
                404,
            )
        definition = SqlAlchemyEosElectronicApprovalCatalogRepository(
            self._sessions
        ).get_definition(tenant_id=tenant_id, definition_id=doc["definition_id"])
        requests = effect_requests(definition, doc["current_revision"]["payload"])
        if not requests:
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_ORIGINAL_UNPROVEN", "Typed original leave required"
            )
        reader = EosHrEffectSource(self._sessions)
        originals = [
            reader.get(
                tenant_id=tenant_id,
                effect_id=hr_effect_identity(
                    tenant_id,
                    doc["document_id"],
                    doc["submitted_revision_no"],
                    "HR.LEAVE.REQUEST",
                    i,
                ),
            ).authority
            for i in range(len(requests))
        ]
        request = HrLeaveCancellationRequest(
            original_document_id=doc["document_id"],
            original_document_revision=doc["submitted_revision_no"],
            original_document_content_hash=doc["submitted_content_hash"],
            targets=[
                {"original_effect_id": a.effect_id, "quantity_minutes": 1}
                for a in originals
            ],
            reason="Owner selection read",
        )
        with self._sessions.begin() as session:
            amounts = committed_quantities(
                session, tenant=tenant_id, request=request, lock=False
            )
            days = []
            for original in originals:
                row = self._outbox(session, tenant_id, str(original.effect_id))
                quantity = amounts[str(original.effect_id)]
                if quantity > original.effect.quantity_minutes:
                    raise ValueError("Committed cancellation exceeds original")
                days.append(
                    {
                        "effect_id": original.effect_id,
                        "leave_date": original.effect.effective_date,
                        "leave_class": original.effect.leave_class,
                        "original_minutes": original.effect.quantity_minutes,
                        "committed_cancelled_minutes": quantity,
                        "remaining_minutes": original.effect.quantity_minutes
                        - quantity,
                        "application_state": "APPLIED"
                        if row["delivery_state"] == "PUBLISHED"
                        else "PENDING",
                    }
                )
        return HrCancellationOriginal(
            tenant_id=tenant_id,
            actor_subject_id=actor_subject_id,
            document_id=doc["document_id"],
            document_revision=doc["submitted_revision_no"],
            document_content_hash=doc["submitted_content_hash"],
            title=doc["current_revision"]["title"],
            days=days,
        )

    @staticmethod
    def _outbox(session, tenant, effect_id, *, lock=False):
        query = select(EOS_OUTBOX_TABLE).where(
            EOS_OUTBOX_TABLE.c.tenant_id == tenant,
            EOS_OUTBOX_TABLE.c.business_operation_id == effect_id,
            EOS_OUTBOX_TABLE.c.event_type == HR_EFFECT_EVENT_TYPE,
        )
        row = (
            session.execute(query.with_for_update() if lock else query)
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_EFFECT_NOT_FOUND",
                "Committed effect delivery not found",
                409,
            )
        return row

    def _document(self, tenant, actor, document_id, *, operator=False):
        company, revision = self.current(
            tenant, actor, CANCELLATION_RETRY_SCOPE if operator else CANCELLATION_SCOPE
        )
        with self._sessions() as session:
            doc = (
                session.execute(
                    select(EOS_EA_DOCUMENT_TABLE).where(
                        EOS_EA_DOCUMENT_TABLE.c.tenant_id == tenant,
                        EOS_EA_DOCUMENT_TABLE.c.document_id == str(document_id),
                    )
                )
                .mappings()
                .one_or_none()
            )
        if (
            doc is None
            or doc["document_type_code"] != CANCELLATION_OPERATION
            or doc["company_id"] != company
            or (not operator and doc["owner_subject_id"] != actor)
        ):
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_NOT_FOUND",
                "Current authorized cancellation not found",
                404,
            )
        return doc, revision

    def status(self, *, tenant_id, actor_subject_id, document_id, operator=False):
        doc, _ = self._document(
            tenant_id, actor_subject_id, document_id, operator=operator
        )
        state = {
            "DRAFT": "NOT_REQUESTED",
            "CANCELLED": "NOT_REQUESTED",
            "SUBMITTED": "AWAITING_APPROVAL",
            "REJECTED": "REJECTED",
        }.get(doc["state"], "AWAITING_EFFECT")
        result = {
            "tenant_id": tenant_id,
            "actor_subject_id": actor_subject_id,
            "document_id": doc["document_id"],
            "company_id": doc["company_id"],
            "document_revision": doc["current_revision_no"],
            "approval_state": doc["state"],
            "effect_state": state,
            "attempt_count": 0,
            "reopen_required": False,
            "can_retry": False,
        }
        if doc["state"] == "APPROVED":
            source = EosHrCancellationSource(self._sessions).get(
                tenant_id=tenant_id,
                effect_id=hr_leave_cancellation_identity(
                    tenant_id, doc["document_id"], doc["submitted_revision_no"]
                ),
            )
            inspection = self._inspection.resolve(source.delivery)
            with self._sessions() as session:
                row = self._outbox(session, tenant_id, str(source.authority.effect_id))
            state = (
                "APPLIED"
                if inspection.application_state == "APPLIED"
                else (
                    "BLOCKED"
                    if row["delivery_state"] == "BLOCKED"
                    else "AWAITING_EFFECT"
                )
            )
            if row["delivery_state"] == "PUBLISHED" and state != "APPLIED":
                raise ValueError("Published effect has no proven HR receipt")
            result.update(
                effect_state=state,
                delivery_state=row["delivery_state"],
                event_id=row["event_id"],
                event_payload_hash=row["event_payload_hash"],
                attempt_count=row["attempt_count"],
                error_code=row["last_error_code"],
                reopen_required=inspection.application_state != "APPLIED"
                and any(m.state == "CLOSED" for m in inspection.months),
                can_retry=operator
                and inspection.retry_ready
                and row["delivery_state"] == "BLOCKED"
                and row["last_error_code"] in RETRYABLE_CODES
                and len(row["recovery_history"]) < 32,
            )
        return HrCancellationEffectStatus.model_validate(result)

    def retry(self, *, tenant_id, actor_subject_id, document_id, payload):
        command = HrCancellationRetry.model_validate(payload)
        doc, revision = self._document(
            tenant_id, actor_subject_id, document_id, operator=True
        )
        if doc["state"] != "APPROVED":
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_RETRY_DENIED",
                "Only approved cancellation effects may be recovered",
            )
        source = EosHrCancellationSource(self._sessions).get(
            tenant_id=tenant_id,
            effect_id=hr_leave_cancellation_identity(
                tenant_id, doc["document_id"], doc["submitted_revision_no"]
            ),
        )
        if (
            source.delivery.event_id != command.event_id
            or source.delivery.event_payload_hash != command.event_payload_hash
        ):
            raise EosHrLeaveBasisError(
                "HR_CANCELLATION_RETRY_CONFLICT", "Recovery event differs"
            )
        command_hash = semantic_sha256_hash_ref(
            {
                "domain": "eos.hr-cancellation-retry-command.v1",
                "tenant_id": tenant_id,
                "actor_subject_id": actor_subject_id,
                "document_id": str(document_id),
                "command": command.model_dump(mode="json"),
            }
        )
        with self._sessions.begin() as session:
            row = self._outbox(
                session, tenant_id, str(source.authority.effect_id), lock=True
            )
            history = row["recovery_history"]
            for record in history:
                if record["request_id"] == str(command.request_id):
                    if record["command_hash"] != command_hash:
                        raise EosHrLeaveBasisError(
                            "HR_CANCELLATION_RETRY_CONFLICT",
                            "Recovery identity was reused",
                        )
                    return HrCancellationRetryResult.model_validate(
                        {**record["receipt"], "replayed": True}
                    )
            if (
                row["delivery_state"] != "BLOCKED"
                or row["attempt_count"] != command.expected_attempt_count
                or row["last_error_code"] not in RETRYABLE_CODES
                or len(history) >= 32
            ):
                raise EosHrLeaveBasisError(
                    "HR_CANCELLATION_RETRY_CONFLICT",
                    "Blocked delivery or recovery budget changed",
                )
            inspection = self._inspection.resolve(source.delivery)
            if not inspection.retry_ready:
                raise EosHrLeaveBasisError(
                    "HR_CANCELLATION_RETRY_NOT_READY",
                    "Explicit month reopen or original delivery recovery is required",
                )
            record = {
                "request_id": str(command.request_id),
                "command_hash": command_hash,
                "authority_revision_hash": revision,
                "inspection_hash": inspection.source_hash,
                "at": self._clock().isoformat(),
                "prior_error_code": row["last_error_code"],
                "prior_blocked_at": None
                if row["blocked_at"] is None
                else row["blocked_at"].isoformat(),
                "attempt_count": row["attempt_count"],
                "reason_hash": semantic_sha256_hash_ref(
                    {
                        "domain": "eos.hr-cancellation-recovery-reason.v1",
                        "reason": command.reason,
                    }
                ),
                "previous_recovery_hash": None
                if not history
                else history[-1]["receipt"]["recovery_hash"],
            }
            recovery_hash = semantic_sha256_hash_ref(
                {"domain": "eos.hr-cancellation-recovery.v1", "record": record}
            )
            receipt = HrCancellationRetryResult(
                tenant_id=tenant_id,
                actor_subject_id=actor_subject_id,
                company_id=doc["company_id"],
                document_id=document_id,
                request_id=command.request_id,
                event_id=command.event_id,
                event_payload_hash=command.event_payload_hash,
                attempt_count=row["attempt_count"],
                recovery_hash=recovery_hash,
                replayed=False,
            )
            record["receipt"] = receipt.model_dump(mode="json")
            result = session.execute(
                update(EOS_OUTBOX_TABLE)
                .where(
                    EOS_OUTBOX_TABLE.c.outbox_id == row["outbox_id"],
                    EOS_OUTBOX_TABLE.c.tenant_id == tenant_id,
                    EOS_OUTBOX_TABLE.c.delivery_state == "BLOCKED",
                    EOS_OUTBOX_TABLE.c.attempt_count == command.expected_attempt_count,
                )
                .values(
                    delivery_state="PENDING",
                    updated_at=self._clock(),
                    next_attempt_at=None,
                    recovery_history=[*history, record],
                )
            )
            if result.rowcount != 1:
                raise EosHrLeaveBasisError(
                    "HR_CANCELLATION_RETRY_CONFLICT", "Delivery changed during recovery"
                )
            return receipt
