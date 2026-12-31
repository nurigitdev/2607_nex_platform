"""Payroll-relevant attendance facts, not signed delivery or salary calculation."""

from calendar import monthrange
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from .hr_authority_contracts import HASH_PATTERN, AuthorityModel
from .semantic_hashes import semantic_sha256_hash_ref

PAYROLL_ATTENDANCE_OPERATION = "HR.PAYROLL_ATTENDANCE.GET"
PAYROLL_ATTENDANCE_SUMMARY_DOMAIN = "nex.hr.payroll-attendance-summary.v1"
Identity = Annotated[
    str, Field(strict=True, min_length=1, max_length=128, pattern=r"^\S(?:.*\S)?$")
]
HashRef = Annotated[str, Field(strict=True, pattern=HASH_PATTERN)]
Minutes = Annotated[int, Field(strict=True, ge=0)]


class HrPayrollAttendancePeriod(AuthorityModel):
    company_id: UUID
    employee_ref: Identity
    period_start: date
    period_end: date

    @field_validator("period_start", "period_end", mode="before")
    @classmethod
    def calendar_date(cls, value):
        if type(value) is date:
            return value
        if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
            raise ValueError("An ISO calendar date is required")
        return value

    @model_validator(mode="after")
    def complete_month(self):
        if self.period_start.day != 1 or self.period_end != date(
            self.period_start.year,
            self.period_start.month,
            monthrange(self.period_start.year, self.period_start.month)[1],
        ):
            raise ValueError("A complete single calendar month is required")
        return self


class HrPayrollAttendanceQuery(HrPayrollAttendancePeriod):
    expected_snapshot_hash: HashRef | None = None


class HrPayrollAttendanceFacts(HrPayrollAttendancePeriod):
    schema_version: Literal["hr.payroll-attendance-summary.v1"]
    tenant_id: Identity
    close_id: Identity
    close_revision: int = Field(strict=True, gt=0)
    close_hash: HashRef
    snapshot_id: Identity
    snapshot_hash: HashRef
    day_revision_set_hash: HashRef
    policy_hash: HashRef
    scheduled_regular_minutes: Minutes
    recognized_regular_work_minutes: Minutes
    paid_non_project_minutes: Minutes
    paid_leave_minutes: Minutes
    unpaid_classified_minutes: Minutes
    approved_overtime_minutes: Minutes
    completeness_state: Literal["COMPLETE"]
    unresolved_minutes: int = Field(strict=True, ge=0, le=0)


class HrPayrollAttendanceSummary(HrPayrollAttendanceFacts):
    summary_hash: HashRef

    @model_validator(mode="after")
    def require_semantic_binding(self):
        expected = semantic_sha256_hash_ref(
            {
                "domain": PAYROLL_ATTENDANCE_SUMMARY_DOMAIN,
                **self.model_dump(mode="json", exclude={"summary_hash"}),
            }
        )
        if self.summary_hash != expected:
            raise ValueError("Payroll attendance summary hash differs")
        return self

    @classmethod
    def from_facts(cls, value):
        facts = HrPayrollAttendanceFacts.model_validate(value).model_dump(mode="json")
        return cls.model_validate(
            {
                **facts,
                "summary_hash": semantic_sha256_hash_ref(
                    {"domain": PAYROLL_ATTENDANCE_SUMMARY_DOMAIN, **facts}
                ),
            }
        )
