from copy import deepcopy
from datetime import timedelta

import pytest
from nex_hr.attendance_schedule import schedule_window
from nex_hr.daily_attendance import _derive
from test_nex_hr_mybee_w80_ca00za9d1_authority_composition import (
    COMPANY,
    DAY,
    EMPLOYEE,
    TENANT,
    invoke,
    wire_runtime,
)
from test_nex_hr_mybee_w80_ca00za9d2_schedule_windows import authorities


def evidence(**policy):
    commands, _ = wire_runtime()
    value = deepcopy(next(iter(commands.daily.source.values.values())))
    calendar, assignment, schedule = authorities(**policy)
    value["schedule"]["window"] = schedule_window(DAY, calendar, assignment, schedule)
    return value


def access(value, *pairs):
    start = value["schedule"]["window"]["scheduled_start"]
    value["events"] = [
        {
            "event_type": kind,
            "event_id": f"e-{index}-{kind}",
            "occurred_at": start + timedelta(minutes=minute),
        }
        for index, pair in enumerate(pairs)
        for kind, minute in zip(("ACCESS_IN", "ACCESS_OUT"), pair, strict=True)
    ]
    return value


@pytest.mark.parametrize(
    "pairs,minutes",
    [
        (((0, 540),), 480),
        (((0, 180), (240, 540)), 480),
        (((0, 180), (210, 540)), 480),
        (((-60, 600),), 480),
    ],
)
def test_pairing_and_breaks_do_not_count_presence_or_lunch_twice(pairs, minutes):
    result = _derive(access(evidence(), *pairs))
    assert (
        result["recognized_minutes"] == result["project_claimable_minutes"] == minutes
    )
    assert not result["unresolved_codes"]


@pytest.mark.parametrize(
    "pair,code,classification",
    [
        ((60, 540), "LATE_CANDIDATE", "LATE_CANDIDATE"),
        ((0, 480), "EARLY_LEAVE_CANDIDATE", "EARLY_LEAVE_CANDIDATE"),
        ((60, 480), "EARLY_LEAVE_CANDIDATE", "LATE_CANDIDATE"),
    ],
)
def test_late_and_early_are_review_candidates_not_payroll_decisions(
    pair, code, classification
):
    result = _derive(access(evidence(), pair))
    assert code in result["unresolved_codes"]
    assert result["schedule_class"] == classification
    assert result["review_state"] == "UNRESOLVED"


def test_flexible_window_uses_released_core_time():
    value = evidence(
        start_minute=420,
        end_minute=1320,
        core_start_minute=600,
        core_end_minute=900,
        schedule_kind="FLEXIBLE",
    )
    result = _derive(access(value, (120, 660)))
    assert result["recognized_minutes"] == 480
    assert result["schedule_class"] == "ON_TIME"


@pytest.mark.parametrize(
    "kind", ["missing-in", "missing-out", "duplicate-in", "long-span"]
)
def test_incomplete_or_ambiguous_access_never_becomes_confirmed_absence(kind):
    value = access(evidence(), (0, 540))
    if kind == "missing-in":
        value["events"].pop(0)
    elif kind == "missing-out":
        value["events"].pop()
    elif kind == "duplicate-in":
        value["events"].insert(
            1,
            {
                **value["events"][0],
                "event_id": "another",
                "occurred_at": value["events"][0]["occurred_at"]
                + timedelta(minutes=10),
            },
        )
    else:
        value["events"][0]["occurred_at"] -= timedelta(days=2)
    result = _derive(value)
    assert result["review_state"] == "UNRESOLVED"
    assert "UNEXCUSED_ABSENCE" not in str(result)


def test_adjacent_shift_access_is_not_project_capacity_for_this_day():
    value = access(
        evidence(start_minute=1320, end_minute=360, break_minutes=0),
        (0, 480),
        (-780, -240),
    )
    assert _derive(value)["recognized_minutes"] == 480
    assert _derive(value)["unresolved_codes"] == []


@pytest.mark.parametrize(
    "paid,unpaid,pair,code,claimable",
    [
        (480, 0, None, None, 0),
        (0, 480, None, None, 0),
        (240, 0, (240, 540), None, 240),
    (240, 0, (240, 480), None, 240),
        (480, 0, (0, 540), "WORK_LEAVE_OVERLAP", 0),
        (600, 0, None, "LEAVE_CAPACITY_CONFLICT", 0),
    ],
)
def test_work_and_leave_share_one_capacity_budget(paid, unpaid, pair, code, claimable):
    value = access(evidence(), *((pair,) if pair else ()))
    value["leave_events"] = [
        {"event_kind": "USE", "leave_class": klass, "quantity_minutes": minutes}
        for klass, minutes in (("ANNUAL_LEAVE", paid), ("UNPAID_LEAVE", unpaid))
        if minutes
    ]
    result = _derive(value)
    assert result["project_claimable_minutes"] == claimable
    assert (
        result["project_claimable_minutes"] + result["non_project_paid_minutes"] <= 480
    )
    assert (
        (code in result["unresolved_codes"]) if code else not result["unresolved_codes"]
    )


@pytest.mark.parametrize("worked", [False, True])
def test_non_workday_is_not_automatic_absence_or_approved_overtime(worked):
    value = access(evidence(), *((0, 540),) if worked else ())
    value["schedule"]["window"]["required_minutes"] = 0
    result = _derive(value)
    assert result["project_claimable_minutes"] == 0
    assert "ABSENCE_CANDIDATE" not in result["unresolved_codes"]
    assert ("NON_WORKDAY_ATTENDANCE_REVIEW" in result["unresolved_codes"]) == worked


@pytest.mark.parametrize("minutes", [None, 480, 300])
def test_offsite_needs_explicit_recognized_minutes(minutes):
    value = access(evidence())
    value["exceptions"] = [
        {"exception_kind": "DIRECT_TO_SITE", "recognized_minutes": minutes}
    ]
    result = _derive(value)
    assert bool(result["unresolved_codes"]) == (minutes != 480)


def test_new_algorithm_is_append_only_and_reorders_input_deterministically():
    commands, _ = wire_runtime()
    commands.daily.source.values[(TENANT, str(COMPANY), EMPLOYEE, DAY)] = access(
        evidence(), (0, 540)
    )
    first = invoke(commands)
    commands.daily.source.values[(TENANT, str(COMPANY), EMPLOYEE, DAY)]["events"] = (
        access(evidence(), (60, 540))["events"]
    )
    second = invoke(commands)
    assert second["revision"] == first["revision"] + 1
    assert second["supersedes_revision_id"] == first["day_revision_id"]
    assert commands.daily.store.values[0]["recognized_minutes"] == 480


@pytest.mark.parametrize("change", ["missing", "timezone"])
def test_authenticated_day_never_falls_back_to_unbound_legacy_math(change):
    commands, _ = wire_runtime()
    value = next(iter(commands.daily.source.values.values()))
    if change == "missing": value["schedule"].pop("window")
    else: value["schedule"]["policy"]["timezone_name"] = "UTC"
    from nex_hr.daily_attendance import DailyAttendanceError
    with pytest.raises(DailyAttendanceError) as rejected:
        invoke(commands)
    assert rejected.value.code == "SCHEDULE_OWNER_BINDING_REQUIRED"
