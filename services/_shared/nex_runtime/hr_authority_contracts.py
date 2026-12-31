from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from .semantic_hashes import semantic_sha256_hash_ref

HR_WORKFORCE_SERVICE_SCOPE = "organization:attendance:resolve"
HR_SELF_SCOPE = "hr:attendance:self:read"
HR_TEAM_SCOPE = "hr:attendance:team:read"
HR_PAYROLL_ATTENDANCE_SCOPE = "hr:payroll-attendance:read"
HR_COMPANY_ACTIONS = frozenset(
    {
        "hr:attendance:review",
        "hr:attendance-period:preview",
        "hr:attendance-period:close",
        "hr:attendance-period:reopen",
        "hr:attendance-capacity:read",
        "hr:leave-entitlement:issue",
        "hr:leave-entitlement:adjust",
        "hr:work-calendar:write",
        "hr:work-schedule:write",
        "hr:attendance-source:write",
        "hr:attendance-event:ingest",
        "hr:document-catalog:manage",
        "hr:attendance-day:reconcile",
    }
)
HASH_PATTERN = r"^sha256:[0-9a-f]{64}$"


class AuthorityModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class HrAttendanceContextQuery(AuthorityModel):
    scope_kind: Literal["SELF", "TEAM", "COMPANY"]
    action: str

    @model_validator(mode="after")
    def require_action(self):
        allowed = {"SELF": {HR_SELF_SCOPE}, "TEAM": {HR_TEAM_SCOPE}, "COMPANY": HR_COMPANY_ACTIONS | {HR_PAYROLL_ATTENDANCE_SCOPE}}
        if self.action not in allowed[self.scope_kind]:
            raise ValueError("action is not admitted for the requested scope")
        return self


class HrRosterQuery(AuthorityModel):
    company_id: UUID
    scope_kind: Literal["SELF", "TEAM", "COMPANY"]
    action: str
    period_start: date
    period_end: date
    employee_ref: str | None = Field(default=None, min_length=1, max_length=128)
    organization_hint: str | None = Field(default=None, min_length=1, max_length=128)
    observation_time: datetime | None = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=100)
    source_hash: str | None = Field(default=None, pattern=HASH_PATTERN)

    @model_validator(mode="after")
    def require_scope_and_period(self):
        allowed = {
            "SELF": {HR_SELF_SCOPE},
            "TEAM": {HR_TEAM_SCOPE},
            "COMPANY": HR_COMPANY_ACTIONS,
        }
        if self.action not in allowed[self.scope_kind]:
            raise ValueError("action is not admitted for the requested scope")
        if not 0 <= (self.period_end - self.period_start).days <= 365:
            raise ValueError("period must be ordered and bounded to 366 days")
        if self.page > 1 and self.source_hash is None:
            raise ValueError("subsequent pages require source_hash")
        if self.scope_kind != "TEAM" and self.organization_hint is not None:
            raise ValueError("organization_hint is admitted only for TEAM scope")
        if self.observation_time is not None and self.observation_time.tzinfo is None:
            raise ValueError("observation_time must be timezone-aware")
        return self


class HrWorkforceQuery(AuthorityModel):
    company_id: UUID
    scope_kind: Literal["SELF", "TEAM", "COMPANY"]
    action: str
    business_date: date
    employee_ref: str = Field(min_length=1, max_length=128)
    organization_hint: str | None = Field(default=None, min_length=1, max_length=128)

    def roster_query(self) -> HrRosterQuery:
        fields = self.model_dump(exclude={"business_date"})
        return HrRosterQuery(
            **fields, period_start=self.business_date, period_end=self.business_date
        )

    @model_validator(mode="after")
    def require_scope(self):
        self.roster_query()
        return self


class WorkforceInterval(AuthorityModel):
    org_unit_id: UUID
    membership_id: UUID
    source_version: int = Field(gt=0)
    interval_start: datetime
    interval_end: datetime
    source_event_hash: str = Field(pattern=HASH_PATTERN)

    @model_validator(mode="after")
    def require_order(self):
        if (
            self.interval_start.tzinfo is None
            or self.interval_end.tzinfo is None
            or self.interval_end <= self.interval_start
        ):
            raise ValueError("effective interval must be timezone-aware and ordered")
        return self


class WorkforceEmployee(AuthorityModel):
    employee_ref: str = Field(min_length=1, max_length=128)
    employee_id: str = Field(min_length=1, max_length=64)
    profile_version: int = Field(gt=0)
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    intervals: list[WorkforceInterval] = Field(min_length=1)


class CurrentHrAuthorization(AuthorityModel):
    revision_hash: str = Field(pattern=HASH_PATTERN)
    checked_at: datetime
    expires_at: datetime
    company_authority_hash: str = Field(pattern=HASH_PATTERN)

    @model_validator(mode="after")
    def require_freshness_shape(self):
        if (
            self.checked_at.tzinfo is None
            or self.expires_at.tzinfo is None
            or self.expires_at <= self.checked_at
        ):
            raise ValueError("authorization lifetime is invalid")
        return self


class HrAttendanceContext(AuthorityModel):
    schema_version: Literal["eos.hr-attendance-context.v1"]
    tenant_id: str
    actor_subject_id: str
    scope_kind: Literal["SELF", "TEAM", "COMPANY"]
    action: str
    company_id: UUID
    company_code: str = Field(min_length=1, max_length=128)
    company_name: str = Field(min_length=1, max_length=200)
    business_timezone: str
    employee_id: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=200)
    authorization: CurrentHrAuthorization


class HrRosterAuthority(AuthorityModel):
    schema_version: Literal[
        "eos.hr-roster-authority.v1", "eos.hr-workforce-authority.v1"
    ]
    tenant_id: str
    actor_subject_id: str
    company_id: UUID
    scope_kind: Literal["SELF", "TEAM", "COMPANY"]
    action: str
    period_start: date
    period_end: date
    query_hash: str = Field(pattern=HASH_PATTERN)
    source_hash: str = Field(pattern=HASH_PATTERN)
    business_timezone: str
    observed_until: datetime
    history_complete: StrictBool
    period_complete: StrictBool
    authorization: CurrentHrAuthorization
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total_count: int = Field(ge=0)
    has_next: StrictBool
    items: list[WorkforceEmployee]

    @model_validator(mode="after")
    def require_observation_shape(self):
        try:
            ZoneInfo(self.business_timezone)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("business_timezone is invalid") from exc
        if self.observed_until.tzinfo is None:
            raise ValueError("observed_until must be timezone-aware")
        return self


def hr_authority_query_hash(
    tenant_id: str, actor_subject_id: str, query: HrRosterQuery
) -> str:
    return semantic_sha256_hash_ref(
        {
            "domain": "nex.hr.owner-authority-query.v1",
            "tenant_id": tenant_id,
            "actor_subject_id": actor_subject_id,
            "selector": query.model_dump(
                mode="json",
                exclude={"page", "page_size", "source_hash", "observation_time"},
            ),
        }
    )
