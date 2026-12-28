"""Authenticated owner boundary around the existing day and month engines."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from nex_runtime.hr_authority_contracts import HrRosterQuery, HrWorkforceQuery
from nex_runtime.hr_historical_authority_contracts import workforce_source_revision
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy.exc import SQLAlchemyError

from .attendance_commands import AttendancePeriodCommand
from .daily_attendance import DailyAttendanceError
from .monthly_attendance import (
    MonthlyAttendanceError,
    period_authority_hash,
    roster_authority_hash,
)
from .owner_authority_client import HrOwnerAuthorityError

MONTH_ACTIONS = {
    "preview": ("HR.ATTENDANCE_PERIOD.PREVIEW_CLOSE", "hr:attendance-period:preview"),
    "close": ("HR.ATTENDANCE_PERIOD.CLOSE", "hr:attendance-period:close"),
    "reopen": ("HR.ATTENDANCE_PERIOD.REOPEN", "hr:attendance-period:reopen"),
    "get_capacity": ("HR.ATTENDANCE_CAPACITY.GET", "hr:attendance-capacity:read"),
}
FORBIDDEN_AUTHORITY = frozenset(
    {
        "authority_receipt",
        "roster_receipt",
        "workforce_receipt",
        "actor_ref",
        "actor_subject_id",
        "authority_hash",
        "roster_hash",
        "employee_intervals",
    }
)


def _command(payload, tenant, actor, error):
    if not all(isinstance(v, str) and v and v == v.strip() for v in (tenant, actor)):
        raise error(
            "HR_ACTOR_CONTEXT_REQUIRED", "Admitted actor context is required", 403
        )
    if not isinstance(payload, dict) or FORBIDDEN_AUTHORITY.intersection(payload):
        raise error(
            "HR_CALLER_AUTHORITY_FORBIDDEN", "Owner authority is resolved by HR", 422
        )
    if payload.get("tenant_id", tenant) != tenant:
        raise error(
            "HR_ACTOR_TENANT_MISMATCH",
            "Body identity conflicts with service context",
            403,
        )
    return {**payload, "tenant_id": tenant}


def workforce_basis(pages):
    first = pages[0]
    return {
        "tenant_id": first.tenant_id,
        "company_id": str(first.company_id),
        "period_start": first.period_start.isoformat(),
        "period_end": first.period_end.isoformat(),
        "business_timezone": first.business_timezone,
        "observed_until": first.observed_until.isoformat(),
        "employees": sorted(
            (item.model_dump(mode="json", exclude={"display_name"}) for page in pages for item in page.items),
            key=lambda item: item["employee_ref"],
        ),
    }


@dataclass(frozen=True)
class OwnerBoundWorkforce:
    basis: dict[str, Any]
    expires_at: datetime
    clock: object

    def resolve(self, tenant_id, company_id, employee_ref, business_date, receipt=None):
        if self.clock() >= self.expires_at:
            raise DailyAttendanceError(
                "WORKFORCE_AUTHORITY_STALE",
                "Owner authority expired before day commit",
                403,
            )
        # This binding is constructed only after the authenticated owner call.
        return {
            "active": True,
            "authority_hash": semantic_sha256_hash_ref(
                {"domain": "nex.hr.owner-bound-day-workforce.v1", **self.basis}
            ),
            "business_evidence": self.basis,
        }


@dataclass
class AuthenticatedAttendanceCommands:
    owner_client: object
    daily: object
    monthly: object
    clock: object = lambda: datetime.now(UTC)

    def day(self, method, *, tenant_id, actor_subject_id, payload):
        error = DailyAttendanceError
        try:
            command = _command(payload, tenant_id, actor_subject_id, error)
            scope = (
                "COMPANY"
                if method == "reconcile"
                else command.pop("scope_kind", "SELF")
            )
            action = {
                "SELF": "hr:attendance:self:read",
                "TEAM": "hr:attendance:team:read",
                "COMPANY": "hr:attendance:review",
            }[scope]
            if method == "reconcile":
                action = "hr:attendance-day:reconcile"
            query = HrWorkforceQuery(
                company_id=command["company_id"],
                employee_ref=command["employee_ref"],
                business_date=command["business_date"],
                scope_kind=scope,
                action=action,
            )
            command["company_id"] = str(query.company_id)
            owner = self.owner_client.resolve_workforce(
                tenant_id=tenant_id,
                actor_subject_id=actor_subject_id,
                query=query,
                require_complete=method == "reconcile",
            )
            basis = workforce_basis((owner,))
            expires_at = owner.authorization.expires_at
            if method == "reconcile":
                from .attendance_capacity import clipped_intervals

                evidence = self.daily.source.collect(
                    tenant_id,
                    str(query.company_id),
                    query.employee_ref,
                    query.business_date,
                )
                window = (
                    evidence.get("schedule", {}).get("window")
                    if evidence.get("schedule")
                    else None
                )
                if window is None:
                    raise error(
                        "SCHEDULE_OWNER_BINDING_REQUIRED",
                        "Effective schedule window is required",
                        409,
                    )
                zone = ZoneInfo(owner.business_timezone)
                pages = self.owner_client.resolve_roster(
                    tenant_id=tenant_id,
                    actor_subject_id=actor_subject_id,
                    query=HrRosterQuery(
                        company_id=query.company_id,
                        scope_kind=scope,
                        action=action,
                        employee_ref=query.employee_ref,
                        period_start=window["scheduled_start"].astimezone(zone).date(),
                        period_end=window["scheduled_end"].astimezone(zone).date(),
                    ),
                    require_complete=False,
                )
                basis = workforce_basis(pages)
                expires_at = min(
                    expires_at, *(page.authorization.expires_at for page in pages)
                )
                if (
                    not all(page.history_complete for page in pages)
                    or pages[0].observed_until < window["scheduled_end"]
                    or pages[0].authorization.revision_hash
                    != owner.authorization.revision_hash
                ):
                    raise error(
                        "HR_AUTHORITY_INCOMPLETE",
                        "Complete work-window history is required",
                        409,
                    )
                for employee in basis["employees"]:
                    employee["intervals"] = clipped_intervals(
                        employee["intervals"],
                        window["scheduled_start"],
                        window["scheduled_end"],
                    )
            basis.pop("observed_until")
            engine = replace(
                self.daily,
                workforce=OwnerBoundWorkforce(basis, expires_at, self.clock),
                clock=self.clock,
            )
            if method == "reconcile":
                return engine.reconcile(command)
            return engine.get_current(
                **{
                    k: command[k]
                    for k in (
                        "tenant_id",
                        "company_id",
                        "employee_ref",
                        "business_date",
                    )
                }
            )
        except HrOwnerAuthorityError as exc:
            raise error(
                exc.code, "Owner authority denied or unavailable", exc.status_code
            ) from exc
        except SQLAlchemyError as exc:
            raise error(
                "HR_ATTENDANCE_UNAVAILABLE",
                "Attendance persistence is unavailable",
                503,
            ) from exc
        except error:
            raise
        except (ValueError, KeyError, TypeError) as exc:
            raise error(
                "HR_ATTENDANCE_COMMAND_INVALID", "Attendance selector is invalid", 422
            ) from exc

    def month(self, method, *, tenant_id, actor_subject_id, payload):
        error = MonthlyAttendanceError
        try:
            command = _command(payload, tenant_id, actor_subject_id, error)
            command = AttendancePeriodCommand.model_validate(command).model_dump(
                mode="json", exclude_none=True
            )
            if method == "close" and not command.get("expected_preview_hash"):
                raise error(
                    "PERIOD_PREVIEW_CONFIRMATION_REQUIRED",
                    "Explicit current preview confirmation is required",
                    422,
                )
            if method == "reopen" and not (
                command.get("expected_close_id") and command.get("reason")
            ):
                raise error(
                    "PERIOD_REOPEN_CONFIRMATION_REQUIRED",
                    "Latest close identity and reason are required",
                    422,
                )
            operation, action = MONTH_ACTIONS[method]
            query = HrRosterQuery(
                company_id=command["company_id"],
                scope_kind="COMPANY",
                action=action,
                period_start=command["period_start"],
                period_end=command["period_end"],
                employee_ref=command.get("employee_ref")
                if method == "get_capacity"
                else None,
            )
            command["company_id"] = str(query.company_id)
            owner_query = query.model_copy(
                update={
                    "period_start": query.period_start - timedelta(days=1),
                    "period_end": query.period_end + timedelta(days=1),
                }
            )
            pages = self.owner_client.resolve_roster(
                tenant_id=tenant_id,
                actor_subject_id=actor_subject_id,
                query=owner_query,
                require_complete=False,
            )
            period_end = datetime.combine(
                query.period_end + timedelta(days=1),
                time.min,
                ZoneInfo(pages[0].business_timezone),
            )
            if (
                not all(page.history_complete for page in pages)
                or not pages[0].items
                or pages[0].observed_until < period_end
            ):
                raise error(
                    "HR_AUTHORITY_INCOMPLETE",
                    "Complete period history is required",
                    409,
                )
            basis = workforce_basis(pages)
            employees = [item["employee_ref"] for item in basis["employees"]]
            first = pages[0]
            revision = max(
                workforce_source_revision(i)
                for page in pages
                for item in page.items
                for i in item.intervals
            )
            authority = {
                "tenant_id": tenant_id,
                "company_id": str(query.company_id),
                "canonical_operation_id": operation,
                "actor_ref": actor_subject_id,
                "active": True,
                "authority_revision": revision,
                "issued_at": first.authorization.checked_at,
                "expires_at": first.authorization.expires_at,
                "permitted_employee_refs": employees,
            }
            roster = {
                "tenant_id": tenant_id,
                "company_id": str(query.company_id),
                "period_start": query.period_start,
                "period_end": query.period_end,
                "employee_refs": employees,
                "authority_revision": revision,
            }
            command["authority_receipt"] = {
                **authority,
                "authority_hash": period_authority_hash(authority),
            }
            command["roster_receipt"] = {
                **roster,
                "roster_hash": roster_authority_hash(roster),
            }
            engine = replace(
                self.monthly,
                clock=self.clock,
                authority_binding_hash=semantic_sha256_hash_ref(
                    {
                        "domain": "nex.hr.period-command-actor.v1",
                        "tenant_id": tenant_id,
                        "company_id": str(query.company_id),
                        "actor_ref": actor_subject_id,
                        "operation": operation,
                    }
                ),
                roster_binding_hash=semantic_sha256_hash_ref(
                    {"domain": "nex.hr.owner-bound-roster.v1", **basis}
                ),
                roster_basis=basis,
                confirmed_preview_hash=command.get("expected_preview_hash"),
                expected_close_id=command.get("expected_close_id"),
            )
            result = getattr(engine, method)(command)
            if method == "preview":
                employees = {item.employee_ref: item for page in pages for item in page.items}
                for snapshot in result["employee_snapshots"]:
                    employee = employees[snapshot["employee_ref"]]
                    snapshot.update(employee_id=employee.employee_id, display_name=employee.display_name)
            return result
        except HrOwnerAuthorityError as exc:
            raise error(
                exc.code, "Owner authority denied or unavailable", exc.status_code
            ) from exc
        except SQLAlchemyError as exc:
            raise error(
                "HR_ATTENDANCE_UNAVAILABLE",
                "Attendance persistence is unavailable",
                503,
            ) from exc
        except error:
            raise
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise error(
                "HR_ATTENDANCE_COMMAND_INVALID",
                "Attendance period selector is invalid",
                422,
            ) from exc
