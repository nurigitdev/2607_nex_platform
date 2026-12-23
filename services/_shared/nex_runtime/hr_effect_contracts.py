from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import Field, model_validator

from .hr_authority_contracts import HASH_PATTERN, AuthorityModel
from .semantic_hashes import semantic_sha256_hash_ref

HR_EFFECT_EVENT_TYPE = "HR.APPROVAL_EFFECT_APPROVED.v1"
HR_EFFECT_HANDLER = "nex_hr.approval_effect.v2"
HR_EFFECT_READ_SCOPE = "electronic-approval-effect:read"
HR_EFFECT_OPERATIONS = frozenset(
    {
        "HR.LEAVE.REQUEST",
        "HR.ATTENDANCE.ADJUST",
        "HR.DIRECT_ATTENDANCE.REQUEST",
        "HR.FLEXIBLE_SCHEDULE.REQUEST",
    }
)


class LeaveEffect(AuthorityModel):
    kind: Literal["LEAVE"]
    leave_class: Literal[
        "ANNUAL_LEAVE",
        "HALF_DAY_LEAVE",
        "HOURLY_LEAVE",
        "SUMMER_LEAVE",
        "CONGRATULATORY_LEAVE",
        "UNPAID_LEAVE",
        "OTHER_POLICY_LEAVE",
    ]
    effective_date: date
    reserve_from: date
    quantity_minutes: int = Field(gt=0, le=1440, strict=True)

    @model_validator(mode="after")
    def ordered(self):
        if self.reserve_from > self.effective_date:
            raise ValueError("reservation cannot follow use")
        return self


class ExceptionEffect(AuthorityModel):
    kind: Literal["EXCEPTION"]
    exception_kind: Literal[
        "DIRECT_TO_SITE",
        "BUSINESS_TRIP",
        "OFFSITE_WORK",
        "REMOTE_WORK",
        "MISSING_IN",
        "MISSING_OUT",
        "DEVICE_FAILURE",
        "ATTENDANCE_CORRECTION",
    ]
    effective_from: datetime
    effective_until: datetime
    recognized_minutes: int | None = Field(default=None, ge=0, le=1440, strict=True)

    @model_validator(mode="after")
    def ordered(self):
        if (
            self.effective_from.tzinfo is None
            or self.effective_until.tzinfo is None
            or self.effective_until <= self.effective_from
        ):
            raise ValueError("exception interval must be aware and ordered")
        return self


class ScheduleEffect(AuthorityModel):
    kind: Literal["SCHEDULE"]
    policy_id: str = Field(min_length=1, max_length=160)
    effective_from: date
    effective_until: date | None = None

    @model_validator(mode="after")
    def ordered(self):
        if (
            self.effective_until is not None
            and self.effective_until < self.effective_from
        ):
            raise ValueError("schedule interval is reversed")
        return self


class ApprovedHrDecision(AuthorityModel):
    stage_order: int = Field(gt=0)
    decision: Literal["APPROVE"]
    decided_by: str
    decision_hash: str = Field(pattern=HASH_PATTERN)
    wc_event_id: UUID
    wc_outbox_id: UUID
    wc_decision_id: UUID
    authorization_revision_hash: str = Field(pattern=HASH_PATTERN)


def hr_effect_identity(
    tenant_id: str, document_id: UUID | str, revision: int, operation: str, index: int
) -> UUID:
    return uuid5(
        NAMESPACE_URL,
        f"nex:hr:approved-effect:v2:{tenant_id}:{document_id}:{revision}:{operation}:{index}",
    )


class HrEffectAuthority(AuthorityModel):
    schema_version: Literal["eos.hr-approved-effect.v2"] = "eos.hr-approved-effect.v2"
    tenant_id: str
    company_id: UUID
    employee_ref: str
    employee_profile_version: int = Field(gt=0)
    employee_company_hash: str = Field(pattern=HASH_PATTERN)
    effect_id: UUID
    effect_index: int = Field(ge=0, le=365)
    canonical_operation_id: Literal[
        "HR.LEAVE.REQUEST",
        "HR.ATTENDANCE.ADJUST",
        "HR.DIRECT_ATTENDANCE.REQUEST",
        "HR.FLEXIBLE_SCHEDULE.REQUEST",
    ]
    document_id: UUID
    document_revision: int = Field(gt=0)
    document_content_hash: str = Field(pattern=HASH_PATTERN)
    definition_id: UUID
    definition_digest: str = Field(pattern=HASH_PATTERN)
    handler_key: Literal["nex_hr.approval_effect.v2"] = HR_EFFECT_HANDLER
    case_id: UUID
    approval_policy_id: UUID
    approval_policy_version: int = Field(gt=0)
    approval_policy_hash: str = Field(pattern=HASH_PATTERN)
    approval_line_hash: str = Field(pattern=HASH_PATTERN)
    decided_at: datetime
    decisions: list[ApprovedHrDecision] = Field(min_length=1, max_length=9)
    effect: Annotated[
        LeaveEffect | ExceptionEffect | ScheduleEffect, Field(discriminator="kind")
    ]
    effect_semantic_hash: str = Field(pattern=HASH_PATTERN)

    @model_validator(mode="after")
    def bound(self):
        if self.decided_at.tzinfo is None:
            raise ValueError("decision time must be aware")
        if [row.stage_order for row in self.decisions] != list(
            range(1, len(self.decisions) + 1)
        ):
            raise ValueError("all ordered approval/consent decisions are required")
        kind = self.effect.kind
        if (
            (self.canonical_operation_id == "HR.LEAVE.REQUEST" and kind != "LEAVE")
            or (
                self.canonical_operation_id == "HR.FLEXIBLE_SCHEDULE.REQUEST"
                and kind != "SCHEDULE"
            )
            or (
                self.canonical_operation_id
                in {"HR.ATTENDANCE.ADJUST", "HR.DIRECT_ATTENDANCE.REQUEST"}
                and kind != "EXCEPTION"
            )
        ):
            raise ValueError("effect kind differs from approved operation")
        if self.effect_id != hr_effect_identity(
            self.tenant_id,
            self.document_id,
            self.document_revision,
            self.canonical_operation_id,
            self.effect_index,
        ):
            raise ValueError("effect identity differs")
        expected = semantic_sha256_hash_ref(
            self.model_dump(mode="json", exclude={"effect_semantic_hash"})
        )
        if self.effect_semantic_hash != expected:
            raise ValueError("effect semantics differ")
        return self


class HrEffectReference(AuthorityModel):
    schema_version: Literal["eos.hr-effect-reference.v1"] = "eos.hr-effect-reference.v1"
    tenant_id: str
    business_operation_id: UUID
    effect_id: UUID
    effect_semantic_hash: str = Field(pattern=HASH_PATTERN)


class HrEffectDelivery(AuthorityModel):
    event_id: UUID
    tenant_id: str
    business_operation_id: UUID
    event_type: Literal["HR.APPROVAL_EFFECT_APPROVED.v1"]
    event_payload: HrEffectReference
    event_payload_hash: str = Field(pattern=HASH_PATTERN)

    @model_validator(mode="after")
    def bound(self):
        ref = self.event_payload
        if (
            self.tenant_id != ref.tenant_id
            or self.business_operation_id != ref.business_operation_id
            or ref.effect_id != self.business_operation_id
            or self.event_payload_hash
            != semantic_sha256_hash_ref(ref.model_dump(mode="json"))
        ):
            raise ValueError("delivery reference binding differs")
        return self


class HrEffectSource(AuthorityModel):
    delivery: HrEffectDelivery
    authority: HrEffectAuthority

    @model_validator(mode="after")
    def bound(self):
        ref = self.delivery.event_payload
        if (
            self.authority.tenant_id != self.delivery.tenant_id
            or self.authority.effect_id != ref.effect_id
            or self.authority.effect_semantic_hash != ref.effect_semantic_hash
        ):
            raise ValueError("source and delivery differ")
        return self


class HrEffectAck(AuthorityModel):
    schema_version: Literal["hr.approval-effect-ack.v2"] = "hr.approval-effect-ack.v2"
    event_id: UUID
    event_payload_hash: str = Field(pattern=HASH_PATTERN)
    effect_id: UUID
    effect_semantic_hash: str = Field(pattern=HASH_PATTERN)
    effect_receipt_id: UUID
