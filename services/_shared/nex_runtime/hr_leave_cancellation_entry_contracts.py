"""Public cancellation selectors/CAS and safe owner projections, never authority."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictBool, StrictInt, model_validator

from .hr_authority_contracts import AuthorityModel
from .hr_effect_contracts import HrEffectDelivery
from .hr_leave_basis_contracts import HrLeaveBasisMonth
from .hr_leave_cancellation_contracts import HashRef, HrLeaveCancellationRequest
from .hr_setup_contracts import HrCatalogDefinition
from .semantic_hashes import semantic_sha256_hash_ref

HR_CANCELLATION_INSPECT_SCOPE = "hr:leave-cancellation-effect:read"
HR_CANCELLATION_INSPECT_PATH = "/internal/v1/leave-cancellation-effects:inspect"


class HrCancellationCatalogDefinition(HrCatalogDefinition):
    document_type_code: Literal["HR.LEAVE.CANCEL"] = "HR.LEAVE.CANCEL"
    renderer_compatibility_version: StrictInt = Field(default=2, ge=2)


class HrCancellationEffectInspection(AuthorityModel):
    schema_version: Literal["hr.leave-cancellation-effect-inspection.v1"] = (
        "hr.leave-cancellation-effect-inspection.v1"
    )
    delivery: HrEffectDelivery
    application_state: Literal["PENDING", "APPLIED"]
    effect_receipt_id: UUID | None = None
    original_application_state: Literal["PENDING", "APPLIED"]
    months: tuple[HrLeaveBasisMonth, ...] = Field(min_length=1, max_length=13)
    retry_ready: StrictBool
    checked_at: AwareDatetime
    expires_at: AwareDatetime
    source_hash: HashRef

    @model_validator(mode="after")
    def bound(self):
        from datetime import timedelta

        if (
            not timedelta(0)
            < self.expires_at - self.checked_at
            <= timedelta(seconds=60)
        ):
            raise ValueError("Owner observation is stale or unbounded")
        if (self.application_state == "APPLIED") != (
            self.effect_receipt_id is not None
        ):
            raise ValueError("Applied state requires an immutable HR receipt")
        ready = self.application_state == "APPLIED" or (
            self.original_application_state == "APPLIED"
            and not any(m.state == "CLOSED" for m in self.months)
        )
        if self.retry_ready != ready:
            raise ValueError("Recovery readiness differs from frozen-period facts")
        if self.source_hash != semantic_sha256_hash_ref(
            {
                "domain": self.schema_version,
                "inspection": self.model_dump(mode="json", exclude={"source_hash"}),
            }
        ):
            raise ValueError("Owner inspection hash differs")
        return self


class HrCancellationRetryResult(AuthorityModel):
    schema_version: Literal["eos.hr-leave-cancellation-retry.v1"] = (
        "eos.hr-leave-cancellation-retry.v1"
    )
    tenant_id: str
    actor_subject_id: str
    company_id: UUID
    document_id: UUID
    request_id: UUID
    event_id: UUID
    event_payload_hash: HashRef
    attempt_count: StrictInt = Field(ge=1)
    recovery_hash: HashRef
    accepted_state: Literal["PENDING"] = "PENDING"
    replayed: StrictBool


class HrCancellationDraft(AuthorityModel):
    document_id: UUID
    revision_id: UUID
    definition_id: UUID
    title: str = Field(min_length=1, max_length=300)
    payload: HrLeaveCancellationRequest


class HrCancellationRevision(AuthorityModel):
    revision_id: UUID
    title: str = Field(min_length=1, max_length=300)
    payload: HrLeaveCancellationRequest
    expected_version: StrictInt = Field(gt=0)
    expected_revision: StrictInt = Field(gt=0)


class HrCancellationApprover(AuthorityModel):
    stage_order: StrictInt = Field(gt=0, le=9)
    subject_id: str = Field(min_length=1, max_length=128)


class HrCancellationPreviewCommand(AuthorityModel):
    selected_approvers: tuple[HrCancellationApprover, ...] = Field(max_length=9)


class HrCancellationSubmit(HrCancellationPreviewCommand):
    expected_version: StrictInt = Field(gt=0)
    expected_revision: StrictInt = Field(gt=0)
    content_hash: HashRef
    preview_hash: HashRef


class HrCancellationRetry(AuthorityModel):
    request_id: UUID
    event_id: UUID
    event_payload_hash: HashRef
    expected_attempt_count: StrictInt = Field(ge=1)
    reason: str = Field(min_length=1, max_length=1000, pattern=r"^\S(?:[\s\S]*\S)?$")


class HrCancellationEffectStatus(AuthorityModel):
    schema_version: Literal["eos.hr-leave-cancellation-status.v1"] = (
        "eos.hr-leave-cancellation-status.v1"
    )
    tenant_id: str
    actor_subject_id: str
    document_id: UUID
    company_id: UUID
    document_revision: StrictInt = Field(gt=0)
    approval_state: Literal["DRAFT", "SUBMITTED", "APPROVED", "REJECTED", "CANCELLED"]
    effect_state: Literal[
        "NOT_REQUESTED",
        "AWAITING_APPROVAL",
        "REJECTED",
        "AWAITING_EFFECT",
        "BLOCKED",
        "APPLIED",
    ]
    delivery_state: Literal["NOT_REQUESTED", "PENDING", "BLOCKED", "PUBLISHED"] = (
        "NOT_REQUESTED"
    )
    event_id: UUID | None = None
    event_payload_hash: HashRef | None = None
    attempt_count: StrictInt = Field(ge=0)
    error_code: str | None = None
    reopen_required: StrictBool
    can_retry: StrictBool


class HrCancellationOriginalDay(AuthorityModel):
    effect_id: UUID
    leave_date: date
    leave_class: str
    original_minutes: StrictInt = Field(gt=0)
    committed_cancelled_minutes: StrictInt = Field(ge=0)
    remaining_minutes: StrictInt = Field(ge=0)
    application_state: Literal["APPLIED", "PENDING"]

    @model_validator(mode="after")
    def quantity_bound(self):
        if (
            self.committed_cancelled_minutes + self.remaining_minutes
            != self.original_minutes
        ):
            raise ValueError("Original quantity conservation differs")
        return self


class HrCancellationOriginal(AuthorityModel):
    tenant_id: str
    actor_subject_id: str
    document_id: UUID
    document_revision: StrictInt = Field(gt=0)
    document_content_hash: HashRef
    title: str
    days: tuple[HrCancellationOriginalDay, ...] = Field(min_length=1, max_length=366)
