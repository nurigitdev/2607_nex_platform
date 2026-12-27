"""Typed administrative inputs; authority and tenant identity come from owners."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictBool, StrictInt, model_validator

from .hr_authority_contracts import AuthorityModel

HR_SETUP_ACTIONS = {
    "HR.WORK_CALENDAR.RELEASE": "hr:work-calendar:write",
    "HR.WORK_SCHEDULE.RELEASE": "hr:work-schedule:write",
    "HR.WORK_SCHEDULE.ASSIGN": "hr:work-schedule:write",
    "HR.ATTENDANCE_SOURCE.REGISTER": "hr:attendance-source:write",
    "HR.ATTENDANCE_SOURCE.MAP_IDENTITY": "hr:attendance-source:write",
    "HR.ATTENDANCE_EVENT.INGEST": "hr:attendance-event:ingest",
}
HR_CATALOG_SCOPE = "hr:document-catalog:manage"
HR_DAY_RECONCILE_SCOPE = "hr:attendance-day:reconcile"


class HrSetupCommand(AuthorityModel):
    operation_id: UUID
    company_id: UUID


class HrCalendarDay(AuthorityModel):
    calendar_date: date
    day_kind: Literal["WORKDAY", "WEEKEND", "PUBLIC_HOLIDAY", "COMPANY_HOLIDAY"]
    required_minutes: StrictInt = Field(ge=0, le=1440)
    label: str | None = Field(default=None, min_length=1, max_length=120)


class HrCalendarRelease(HrSetupCommand):
    calendar_year: StrictInt = Field(ge=2000, le=2200)
    revision: StrictInt = Field(ge=1, le=1000000)
    effective_from: date
    effective_until: date
    days: list[HrCalendarDay] = Field(min_length=1, max_length=366)


class HrSchedulePolicy(HrSetupCommand):
    policy_code: str = Field(min_length=1, max_length=128)
    revision: StrictInt = Field(ge=1, le=1000000)
    schedule_kind: Literal["STANDARD", "FLEXIBLE", "SHIFT"]
    required_minutes: StrictInt = Field(gt=0, le=1440)
    start_time: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    end_time: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    core_start: str | None = Field(
        default=None, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$"
    )
    core_end: str | None = Field(
        default=None, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$"
    )
    break_minutes: StrictInt = Field(default=0, ge=0, le=720)
    overnight_rule: Literal["START_DATE", "END_DATE"] = "START_DATE"
    effective_from: date
    effective_until: date | None = None


class HrScheduleAssignment(HrSetupCommand):
    employee_ref: str = Field(min_length=1, max_length=128)
    policy_id: UUID
    effective_from: date
    effective_until: date | None = None


class HrSourceRegistration(HrSetupCommand):
    source_system: str = Field(min_length=1, max_length=128)
    caller_service_id: str = Field(min_length=1, max_length=128)
    site_ref: str | None = Field(default=None, min_length=1, max_length=128)
    status: Literal["ACTIVE", "INACTIVE"] = "ACTIVE"


class HrSourceIdentityMapping(HrSetupCommand):
    source_id: UUID
    external_subject_ref: str = Field(min_length=1, max_length=128)
    employee_ref: str = Field(min_length=1, max_length=128)
    effective_from: AwareDatetime
    effective_until: AwareDatetime | None = None


class HrOperatorEvent(HrSetupCommand):
    source_id: UUID
    source_event_id: str = Field(min_length=1, max_length=160)
    external_subject_ref: str = Field(min_length=1, max_length=128)
    event_type: Literal["ACCESS_IN", "ACCESS_OUT"]
    occurred_at: AwareDatetime
    site_ref: str | None = Field(default=None, min_length=1, max_length=128)
    source_digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")


class HrDayReconcile(HrSetupCommand):
    employee_ref: str = Field(min_length=1, max_length=128)
    business_date: date


HR_SETUP_MODELS = {
    "HR.WORK_CALENDAR.RELEASE": HrCalendarRelease,
    "HR.WORK_SCHEDULE.RELEASE": HrSchedulePolicy,
    "HR.WORK_SCHEDULE.ASSIGN": HrScheduleAssignment,
    "HR.ATTENDANCE_SOURCE.REGISTER": HrSourceRegistration,
    "HR.ATTENDANCE_SOURCE.MAP_IDENTITY": HrSourceIdentityMapping,
    "HR.ATTENDANCE_EVENT.INGEST": HrOperatorEvent,
}


class HrCatalogDefinition(AuthorityModel):
    company_id: UUID
    definition_id: UUID
    document_type_code: Literal[
        "HR.LEAVE.REQUEST",
        "HR.ATTENDANCE.ADJUST",
        "HR.DIRECT_ATTENDANCE.REQUEST",
        "HR.FLEXIBLE_SCHEDULE.REQUEST",
    ]
    catalog_version: str = Field(min_length=1, max_length=64)
    definition_version: StrictInt = Field(gt=0)
    template_definition: dict
    renderer_compatibility_version: StrictInt = Field(default=1, gt=0)
    approval_policy_ref: UUID


class HrCatalogTransition(AuthorityModel):
    company_id: UUID
    expected_version: StrictInt = Field(gt=0)
    target_state: Literal["REVIEWED", "ADMITTED_INACTIVE", "ACTIVE", "RETIRED"]
    effective_from: AwareDatetime | None = None
    effective_until: AwareDatetime | None = None

    @model_validator(mode="after")
    def require_effective_period(self):
        if self.target_state == "ACTIVE" and self.effective_from is None:
            raise ValueError("Activation requires an explicit effective_from")
        if self.effective_until is not None and (
            self.effective_from is None or self.effective_until <= self.effective_from
        ):
            raise ValueError("Activation period must be ordered")
        if self.target_state == "RETIRED" and (
            self.effective_from is None or self.effective_until is None
        ):
            raise ValueError(
                "Retirement requires the current start and explicit finish"
            )
        if self.target_state in {"REVIEWED", "ADMITTED_INACTIVE"} and (
            self.effective_from is not None or self.effective_until is not None
        ):
            raise ValueError("Review and admission do not set activation dates")
        return self


class HrSetupResult(AuthorityModel):
    schema_version: Literal["hr.setup-command-result.v1"]
    tenant_id: str
    company_id: UUID
    actor_subject_id: str
    operation_id: UUID
    canonical_operation_id: str
    entity_id: UUID
    semantic_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    command_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    authority_revision_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    admission_state: Literal["APPLIED", "QUARANTINED"]
    replayed: StrictBool


class HrDayReconciliationResult(AuthorityModel):
    schema_version: Literal["eos.hr-day-command-result.v1"]
    tenant_id: str
    company_id: UUID
    actor_subject_id: str
    canonical_operation_id: Literal["HR.ATTENDANCE_DAY.RECONCILE"]
    operation_id: UUID
    employee_ref: str
    business_date: date
    day_revision_id: UUID
    revision: StrictInt = Field(gt=0)
    evidence_set_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    semantic_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    replayed: StrictBool
