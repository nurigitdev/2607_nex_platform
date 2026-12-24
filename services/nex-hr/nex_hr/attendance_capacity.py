"""Per-employee effective work windows; organization intervals are not additive."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from .attendance_schedule import schedule_window
from .daily_attendance import DailyAttendanceError
from .monthly_attendance import MonthlyAttendanceError


def _dates(item):
    return {
        key: date.fromisoformat(value)
        if key in {"effective_from", "effective_until", "calendar_date"}
        and isinstance(value, str)
        else value
        for key, value in item.items()
    }


def clipped_intervals(intervals, start, end):
    return [
        {
            **row,
            "interval_start": max(
                datetime.fromisoformat(row["interval_start"]), start
            ).isoformat(),
            "interval_end": min(
                datetime.fromisoformat(row["interval_end"]), end
            ).isoformat(),
        }
        for row in intervals
        if datetime.fromisoformat(row["interval_start"]) < end
        and datetime.fromisoformat(row["interval_end"]) > start
    ]


def covers_window(intervals, start, end):
    cursor = start
    for row in sorted(
        intervals, key=lambda row: datetime.fromisoformat(row["interval_start"])
    ):
        left, right = (
            datetime.fromisoformat(row["interval_start"]),
            datetime.fromisoformat(row["interval_end"]),
        )
        if left > cursor:
            return False
        cursor = max(cursor, right)
    return cursor >= end


def employee_requirements(scope, evidence, basis):
    if "calendar_days" not in evidence or "schedules" not in evidence:
        raise MonthlyAttendanceError(
            "PERIOD_EMPLOYEE_SOURCE_REQUIRED",
            "Employee-effective calendar and schedules are required",
            409,
        )
    calendar = {
        date.fromisoformat(str(row["calendar_date"])): _dates(row)
        for row in evidence["calendar_days"]
    }
    schedules = [
        (_dates(row["assignment"]), _dates(row["policy"]))
        for row in evidence["schedules"]
    ]
    zone = ZoneInfo(basis["business_timezone"])
    selected, bindings, incomplete = {}, [], set()
    for employee in basis["employees"]:
        days, proof = {}, []
        day = scope["period_start"]
        while day <= scope["period_end"]:
            left = datetime.combine(day, time.min, zone)
            right = left + timedelta(days=1)
            active = clipped_intervals(employee["intervals"], left, right)
            if not active:
                day += timedelta(days=1)
                continue
            cal = calendar.get(day)
            if cal is None:
                raise MonthlyAttendanceError(
                    "PERIOD_CALENDAR_INCOMPLETE",
                    "Effective employee day lacks a released calendar",
                    409,
                )
            if cal["timezone_name"] != basis["business_timezone"]:
                raise MonthlyAttendanceError(
                    "PERIOD_TIMEZONE_MISMATCH",
                    "Calendar differs from owner business timezone",
                    409,
                )
            matches = [
                (assignment, policy)
                for assignment, policy in schedules
                if assignment["employee_ref"] == employee["employee_ref"]
                and assignment["effective_from"] <= day
                and (
                    assignment["effective_until"] is None
                    or day <= assignment["effective_until"]
                )
            ]
            minutes = int(cal["day_required_minutes"])
            if minutes:
                if len(matches) != 1:
                    raise MonthlyAttendanceError(
                        "PERIOD_SCHEDULE_INCOMPLETE",
                        "Exactly one employee schedule is required",
                        409,
                    )
                assignment, policy = matches[0]
                try:
                    window = schedule_window(day, cal, assignment, policy)
                except DailyAttendanceError as exc:
                    raise MonthlyAttendanceError(
                        exc.code, exc.detail, exc.status_code
                    ) from exc
                if window["scheduled_end"] > datetime.fromisoformat(
                    basis["observed_until"]
                ):
                    raise MonthlyAttendanceError(
                        "PERIOD_WORK_WINDOW_INCOMPLETE",
                        "Overnight work window has not elapsed",
                        409,
                    )
                active = clipped_intervals(
                    employee["intervals"],
                    window["scheduled_start"],
                    window["scheduled_end"],
                )
                if not covers_window(
                    active, window["scheduled_start"], window["scheduled_end"]
                ):
                    incomplete.add(employee["employee_ref"])
                minutes = window["required_minutes"]
                policy_hash = policy["semantic_hash"]
                row = next(
                    (
                        row
                        for row in evidence["day_revisions"]
                        if row["employee_ref"] == employee["employee_ref"]
                        and date.fromisoformat(str(row["business_date"])) == day
                    ),
                    None,
                )
                if row is not None and (
                    row.get("calendar_release_id") != cal["release_id"]
                    or row.get("schedule_policy_id") != policy["policy_id"]
                ):
                    incomplete.add(employee["employee_ref"])
            else:
                policy_hash = None
            days[day] = minutes
            proof.append(
                {
                    "day": day.isoformat(),
                    "intervals": active,
                    "calendar_hash": cal["semantic_hash"],
                    "policy_hash": policy_hash,
                }
            )
            day += timedelta(days=1)
        if days:
            selected[employee["employee_ref"]] = days
            bindings.append(
                {
                    "employee_ref": employee["employee_ref"],
                    "profile_version": employee["profile_version"],
                    "days": proof,
                }
            )
    if not selected:
        raise MonthlyAttendanceError(
            "PERIOD_EMPLOYEE_SOURCE_REQUIRED",
            "No effective employee period is proven",
            409,
        )
    binding_hash = semantic_sha256_hash_ref(
        {
            "domain": "nex.hr.employee-period-workforce.v1",
            "scope": {
                key: str(scope[key])
                for key in ("tenant_id", "company_id", "period_start", "period_end")
            },
            "bindings": bindings,
        }
    )
    return selected, binding_hash, incomplete
