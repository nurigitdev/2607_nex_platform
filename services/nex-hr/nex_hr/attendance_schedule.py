"""Effective local work-day windows shared by day and monthly reconciliation."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .daily_attendance import DailyAttendanceError


def _local(day, minute, zone):
    naive = datetime.combine(day, time.min) + timedelta(minutes=minute)
    value = naive.replace(tzinfo=zone)
    if (
        value.astimezone(UTC).astimezone(zone).replace(tzinfo=None) != naive
        or value.utcoffset() != value.replace(fold=1).utcoffset()
    ):
        raise DailyAttendanceError(
            "SCHEDULE_LOCAL_TIME_AMBIGUOUS",
            "Policy local time is nonexistent or ambiguous",
            409,
        )
    return value.astimezone(UTC)


def schedule_window(business_date, calendar, assignment, policy):
    for item in (calendar, assignment, policy):
        if not item["effective_from"] <= business_date or (
            item.get("effective_until") is not None
            and business_date > item["effective_until"]
        ):
            raise DailyAttendanceError(
                "SCHEDULE_NOT_EFFECTIVE",
                "Released authority is outside the business date",
                409,
            )
    if calendar["timezone_name"] != policy["timezone_name"]:
        raise DailyAttendanceError(
            "SCHEDULE_TIMEZONE_MISMATCH", "Calendar and schedule timezones differ", 409
        )
    zone = ZoneInfo(policy["timezone_name"])
    overnight = policy["end_minute"] <= policy["start_minute"]
    start_day = business_date - timedelta(
        days=int(overnight and policy["overnight_rule"] == "END_DATE")
    )
    end_day = start_day + timedelta(days=int(overnight))
    start = _local(start_day, policy["start_minute"], zone)
    end = _local(end_day, policy["end_minute"], zone)
    required = min(
        int(calendar["day_required_minutes"]), int(policy["required_minutes"])
    )
    if int((end - start).total_seconds() // 60) - policy["break_minutes"] < required:
        raise DailyAttendanceError(
            "SCHEDULE_DURATION_INVALID",
            "Required work exceeds the released window",
            409,
        )
    core_start, core_end = (
        policy.get("core_start_minute"),
        policy.get("core_end_minute"),
    )
    if core_start is not None:
        core_start_day = start_day + timedelta(
            days=int(overnight and core_start < policy["start_minute"])
        )
        core_end_day = start_day + timedelta(
            days=int(overnight and core_end <= policy["start_minute"])
        )
        core_from, core_until = (
            _local(core_start_day, core_start, zone),
            _local(core_end_day, core_end, zone),
        )
        if not start <= core_from < core_until <= end:
            raise DailyAttendanceError(
                "SCHEDULE_CORE_OUTSIDE_WINDOW",
                "Core time is outside the released work window",
                409,
            )
    else:
        core_from, core_until = start, end
    return {
        "business_date": business_date,
        "scheduled_start": start,
        "scheduled_end": end,
        "core_start": core_from,
        "core_end": core_until,
        "collection_start": start - timedelta(days=1),
        "collection_end": end + timedelta(days=1),
        "required_minutes": required,
        "schedule_kind": policy["schedule_kind"],
        "break_minutes": int(policy["break_minutes"]),
    }
