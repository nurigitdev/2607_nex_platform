from calendar import monthrange
from datetime import date
from uuid import UUID

from nex_runtime.hr_authority_contracts import HASH_PATTERN, AuthorityModel
from pydantic import Field, model_validator


class AttendancePeriodCommand(AuthorityModel):
    tenant_id: str | None = Field(default=None, min_length=1, max_length=128)
    company_id: UUID
    period_start: date
    period_end: date
    operation_id: str | None = Field(default=None, min_length=1, max_length=160)
    expected_preview_hash: str | None = Field(default=None, pattern=HASH_PATTERN)
    expected_close_id: str | None = Field(default=None, min_length=1, max_length=160)
    employee_ref: str | None = Field(default=None, min_length=1, max_length=128)
    reason: str | None = Field(default=None, min_length=1, max_length=1000)

    @model_validator(mode="after")
    def require_one_month(self):
        if self.period_start.day != 1 or self.period_end != self.period_start.replace(
            day=monthrange(self.period_start.year, self.period_start.month)[1]
        ):
            raise ValueError("Attendance periods must be complete calendar months")
        return self
