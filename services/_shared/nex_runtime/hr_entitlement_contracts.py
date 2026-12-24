from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from .hr_authority_contracts import HASH_PATTERN, AuthorityModel

ENTITLEMENT_SCHEMA = "hr.leave-entitlement-authority.v1"
ENTITLEMENT_ISSUE_SCOPE = "hr:leave-entitlement:issue"
ENTITLEMENT_ADJUST_SCOPE = "hr:leave-entitlement:adjust"
ENTITLEMENT_ACTIONS = {
    "ISSUE": ENTITLEMENT_ISSUE_SCOPE,
    "ADJUST": ENTITLEMENT_ADJUST_SCOPE,
}


class HrEntitlementCommand(AuthorityModel):
    command_id: UUID
    company_id: UUID
    employee_ref: str = Field(min_length=1, max_length=128, pattern=r"^\S(?:.*\S)?$")
    leave_class: Literal[
        "ANNUAL_LEAVE",
        "HALF_DAY_LEAVE",
        "HOURLY_LEAVE",
        "SUMMER_LEAVE",
        "CONGRATULATORY_LEAVE",
        "UNPAID_LEAVE",
        "OTHER_POLICY_LEAVE",
    ]
    period_start: date
    period_end: date
    effective_date: date
    quantity_minutes: int = Field(strict=True, ge=-527040, le=527040)
    source_kind: Literal["OPENING_BALANCE", "CORRECTION"]
    source_reference: str = Field(
        min_length=1, max_length=160, pattern=r"^\S(?:.*\S)?$"
    )
    source_revision: int = Field(strict=True, gt=0)
    source_hash: str = Field(pattern=HASH_PATTERN)
    policy_reference: str = Field(
        min_length=1, max_length=160, pattern=r"^\S(?:.*\S)?$"
    )
    policy_version: int = Field(strict=True, gt=0)
    policy_hash: str = Field(pattern=HASH_PATTERN)
    reason: str = Field(min_length=1, max_length=1000, pattern=r"^\S(?:[\s\S]*\S)?$")
    prior_event_id: UUID | None = None

    @model_validator(mode="after")
    def bound(self):
        if not 0 <= (self.period_end - self.period_start).days <= 365:
            raise ValueError("entitlement period must contain 1 to 366 days")
        if not self.period_start <= self.effective_date <= self.period_end:
            raise ValueError("effective date must be inside entitlement period")
        if self.quantity_minutes == 0:
            raise ValueError("entitlement quantity must not be zero")
        if self.source_kind == "OPENING_BALANCE":
            if self.quantity_minutes < 0 or self.prior_event_id is not None:
                raise ValueError("opening balance must be positive without prior event")
        elif self.prior_event_id is None:
            raise ValueError("correction requires an authoritative prior event")
        return self


class HrEntitlementResult(AuthorityModel):
    schema_version: Literal["hr.leave-entitlement-result.v1"] = (
        "hr.leave-entitlement-result.v1"
    )
    tenant_id: str
    company_id: UUID
    employee_ref: str
    command_id: UUID
    canonical_operation_id: Literal[
        "HR.LEAVE_ENTITLEMENT.ISSUE", "HR.LEAVE_ENTITLEMENT.ADJUST"
    ]
    effect_receipt_id: UUID
    leave_event_id: UUID
    effect_semantic_hash: str = Field(pattern=HASH_PATTERN)
    replayed: bool
