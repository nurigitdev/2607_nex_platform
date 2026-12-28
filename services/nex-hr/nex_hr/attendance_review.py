"""Fresh owner-bound read projection; historical roster is never a current grant."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from nex_runtime.hr_authority_contracts import HrAttendanceContextQuery, HrRosterQuery
from sqlalchemy.exc import SQLAlchemyError

from .attendance_authority import _command
from .attendance_projection import AttendanceProjectionError, _page
from .owner_authority_client import HrOwnerAuthorityError


@dataclass
class AuthenticatedAttendanceReview:
    owner_client: object
    projection: object
    clock: object = lambda: datetime.now(UTC)

    def invoke(self, method, *, tenant_id, actor_subject_id, payload):
        error = AttendanceProjectionError
        try:
            command = _command(payload, tenant_id, actor_subject_id, error)
            command.pop("tenant_id")
            if method == "context":
                query = HrAttendanceContextQuery.model_validate(command)
                value = self.owner_client.resolve_context(
                    tenant_id=tenant_id, actor_subject_id=actor_subject_id, query=query
                )
                return {
                    "schema_version": "hr.attendance-context.v1",
                    "tenant_id": tenant_id,
                    "company_id": str(value.company_id),
                    "company_code": value.company_code,
                    "company_name": value.company_name,
                    "business_timezone": value.business_timezone,
                    "employee_id": value.employee_id,
                    "display_name": value.display_name,
                }
            # Identity and all query selectors are typed before any database access.
            page, page_size = _page(command)
            request = {
                k: v for k, v in command.items() if k not in {"page", "page_size"}
            }
            query = HrRosterQuery.model_validate(request)
            if method == "self_overview" and (
                query.scope_kind != "SELF" or query.employee_ref != actor_subject_id
            ):
                raise error("HR_SELF_SUBJECT_MISMATCH", "Self view is owner-only", 403)
            if method == "roster" and query.scope_kind == "SELF":
                raise error(
                    "HR_REVIEW_SCOPE_DENIED",
                    "Roster requires team or company scope",
                    403,
                )
            if method == "review_queue" and query.scope_kind not in {"TEAM", "COMPANY"}:
                raise error(
                    "HR_REVIEW_SCOPE_DENIED",
                    "Review requires team or company scope",
                    403,
                )
            if (
                method == "review_queue"
                and query.scope_kind == "COMPANY"
                and query.action != "hr:attendance:review"
            ):
                raise error(
                    "HR_REVIEW_SCOPE_DENIED",
                    "Company review authority is required",
                    403,
                )
            if method == "close_history" and (
                query.scope_kind != "COMPANY"
                or query.action
                not in {
                    "hr:attendance:review",
                    "hr:attendance-period:preview",
                    "hr:attendance-period:close",
                    "hr:attendance-period:reopen",
                }
            ):
                raise error(
                    "HR_HISTORY_SCOPE_DENIED",
                    "Company period authority is required",
                    403,
                )
            scoped = {
                "tenant_id": tenant_id,
                "company_id": str(query.company_id),
                "period_start": query.period_start,
                "period_end": query.period_end,
                "page": page,
                "page_size": page_size,
            }
            if method == "close_history":
                # Reading a stored close is not new historical source consumption.
                context = self.owner_client.resolve_context(
                    tenant_id=tenant_id,
                    actor_subject_id=actor_subject_id,
                    query=HrAttendanceContextQuery(
                        scope_kind="COMPANY", action=query.action
                    ),
                )
                if context.company_id != query.company_id:
                    raise error(
                        "HR_COMPANY_SCOPE_DENIED",
                        "Stored history belongs to another company",
                        403,
                    )
                if self.clock() >= context.authorization.expires_at:
                    raise error("HR_AUTHORITY_STALE", "Owner authority expired", 403)
                return self.projection.close_history(scoped)
            pages = self.owner_client.resolve_roster(
                tenant_id=tenant_id,
                actor_subject_id=actor_subject_id,
                query=query,
                require_complete=False,
            )
            if not all(item.history_complete for item in pages):
                raise error(
                    "HR_AUTHORITY_INCOMPLETE", "Historical roster is not complete", 409
                )
            zone = ZoneInfo(pages[0].business_timezone)
            intervals, employees = [], {}
            for owner in pages:
                for employee in owner.items:
                    employees[employee.employee_ref] = employee
                    for interval in employee.intervals:
                        intervals.append(
                            {
                                "employee_ref": employee.employee_ref,
                                "start_date": interval.interval_start.astimezone(zone)
                                .date()
                                .isoformat(),
                                "end_date": (
                                    interval.interval_end.astimezone(zone)
                                    - timedelta(microseconds=1)
                                )
                                .date()
                                .isoformat(),
                            }
                        )
            if self.clock() >= min(item.authorization.expires_at for item in pages):
                raise error("HR_AUTHORITY_STALE", "Owner authority expired", 403)
            if method == "roster":
                return {
                    "schema_version": "hr.attendance-employees.v1",
                    "tenant_id": tenant_id,
                    "company_id": str(query.company_id),
                    "scope_kind": query.scope_kind,
                    "items": [
                        {
                            "employee_ref": item.employee_ref,
                            "employee_id": item.employee_id,
                            "display_name": item.display_name,
                        }
                        for item in employees.values()
                    ],
                }
            if method == "self_overview":
                return self.projection.self_overview(
                    {
                        **scoped,
                        "employee_ref": actor_subject_id,
                        "authorized_intervals": intervals,
                    }
                )
            result = self.projection.review_queue(
                {**scoped, "authorized_intervals": intervals}
            )
            result["scope_kind"] = query.scope_kind
            for item in result["items"]:
                employee = employees[item["employee_ref"]]
                item.update(
                    employee_id=employee.employee_id, display_name=employee.display_name
                )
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
        except (ValueError, KeyError, TypeError) as exc:
            if isinstance(exc, error):
                raise
            raise error(
                "HR_REVIEW_SELECTOR_INVALID", "Attendance selector is invalid", 422
            ) from exc
