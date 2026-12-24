from datetime import UTC, date, datetime

import pytest
from nex_hr.attendance_schedule import schedule_window
from nex_hr.daily_attendance import DailyAttendanceError

DAY = date(2026, 11, 2)


def authorities(**changes):
    effective = {
        "effective_from": date(2026, 1, 1),
        "effective_until": date(2026, 12, 31),
    }
    calendar = {**effective, "timezone_name": "Asia/Seoul", "day_required_minutes": 480}
    assignment = dict(effective)
    policy = {
        **effective,
        "timezone_name": "Asia/Seoul",
        "start_minute": 540,
        "end_minute": 1080,
        "required_minutes": 480,
        "break_minutes": 60,
        "schedule_kind": "STANDARD",
        "overnight_rule": "START_DATE",
        **changes,
    }
    return calendar, assignment, policy


@pytest.mark.parametrize(
    "rule,first,last",
    [
        (
            "START_DATE",
            datetime(2026, 11, 2, 13, tzinfo=UTC),
            datetime(2026, 11, 2, 21, tzinfo=UTC),
        ),
        (
            "END_DATE",
            datetime(2026, 11, 1, 13, tzinfo=UTC),
            datetime(2026, 11, 1, 21, tzinfo=UTC),
        ),
    ],
)
def test_overnight_policy_owns_its_business_date(rule, first, last):
    window = schedule_window(
        DAY,
        *authorities(
            start_minute=1320,
            end_minute=360,
            break_minutes=0,
            overnight_rule=rule,
            schedule_kind="SHIFT",
        ),
    )
    assert (window["scheduled_start"], window["scheduled_end"]) == (first, last)
    assert window["collection_end"] > window["scheduled_end"]
    assert window["required_minutes"] == 480


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize("boundary", ["effective_from", "effective_until"])
def test_each_authority_must_cover_the_business_date(index, boundary):
    values = authorities()
    values[index][boundary] = (
        date(2026, 11, 3) if boundary == "effective_from" else date(2026, 11, 1)
    )
    with pytest.raises(DailyAttendanceError, match="outside"):
        schedule_window(DAY, *values)


def test_calendar_and_policy_capacity_are_both_bounds():
    values = authorities(required_minutes=240)
    assert schedule_window(DAY, *values)["required_minutes"] == 240
    values[0]["day_required_minutes"] = 0
    assert schedule_window(DAY, *values)["required_minutes"] == 0
    values[2]["effective_until"] = None
    assert schedule_window(DAY, *values)["required_minutes"] == 0


@pytest.mark.parametrize(
    "changes,code",
    [
        ({"timezone_name": "UTC"}, "SCHEDULE_TIMEZONE_MISMATCH"),
        ({"required_minutes": 600}, "SCHEDULE_DURATION_INVALID"),
        (
            {"core_start_minute": 500, "core_end_minute": 900},
            "SCHEDULE_CORE_OUTSIDE_WINDOW",
        ),
    ],
)
def test_invalid_policy_window_is_not_guessed(changes, code):
    values = authorities(**changes)
    if code == "SCHEDULE_DURATION_INVALID":
        values[0]["day_required_minutes"] = 600
    with pytest.raises(DailyAttendanceError) as rejected:
        schedule_window(DAY, *values)
    assert rejected.value.code == code


@pytest.mark.parametrize("day", [date(2026, 3, 29), date(2026, 10, 25)])
def test_dst_nonexistent_and_ambiguous_boundary_fail_closed(day):
    values = authorities(
        timezone_name="Europe/Berlin", start_minute=150, end_minute=720
    )
    values[0]["timezone_name"] = "Europe/Berlin"
    with pytest.raises(DailyAttendanceError, match="ambiguous"):
        schedule_window(day, *values)


@pytest.mark.parametrize("overnight", [False, True])
def test_core_window_is_resolved_without_a_default_schedule(overnight):
    changes = {
        "schedule_kind": "FLEXIBLE",
        "core_start_minute": 600,
        "core_end_minute": 900,
    }
    if overnight:
        changes.update(
            start_minute=1320,
            end_minute=420,
            core_start_minute=60,
            core_end_minute=300,
            break_minutes=60,
        )
    result = schedule_window(DAY, *authorities(**changes))
    assert (
        result["scheduled_start"]
        <= result["core_start"]
        < result["core_end"]
        <= result["scheduled_end"]
    )
