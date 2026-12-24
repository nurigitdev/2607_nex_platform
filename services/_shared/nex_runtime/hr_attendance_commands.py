"""Shared strict period selectors; confirmation hashes bind content, not permission."""

from calendar import monthrange
from datetime import date
from uuid import UUID

from pydantic import Field, model_validator

from .hr_authority_contracts import HASH_PATTERN, AuthorityModel


class AttendancePeriodSelector(AuthorityModel):
    company_id: UUID
    period_start: date
    period_end: date

    @model_validator(mode="after")
    def require_one_month(self):
        if self.period_start.day != 1 or self.period_end != self.period_start.replace(
            day=monthrange(self.period_start.year, self.period_start.month)[1]
        ):
            raise ValueError("Attendance periods must be complete calendar months")
        return self


class AttendanceCloseCommand(AttendancePeriodSelector):
    operation_id: UUID
    expected_preview_hash: str = Field(pattern=HASH_PATTERN)


class AttendanceReopenCommand(AttendancePeriodSelector):
    operation_id: UUID
    expected_close_id: UUID
    reason: str = Field(min_length=1, max_length=1000, pattern=r"\S")


class AttendancePeriodCommand(AttendancePeriodSelector):
    tenant_id: str | None = Field(default=None, min_length=1, max_length=128)
    operation_id: str | None = Field(default=None, min_length=1, max_length=160)
    expected_preview_hash: str | None = Field(default=None, pattern=HASH_PATTERN)
    expected_close_id: str | None = Field(default=None, min_length=1, max_length=160)
    employee_ref: str | None = Field(default=None, min_length=1, max_length=128)
    reason: str | None = Field(default=None, min_length=1, max_length=1000)
