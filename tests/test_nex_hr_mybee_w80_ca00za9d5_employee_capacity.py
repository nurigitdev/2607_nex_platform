from dataclasses import replace
from datetime import date, datetime, timedelta

import httpx
import pytest
from nex_hr.attendance_capacity import covers_window, employee_requirements
from nex_hr.daily_attendance import DailyAttendanceError
from nex_hr.monthly_attendance import MonthlyAttendanceError
from test_nex_hr_mybee_w80_ca00za9d1_authority_composition import (
    COMPANY,
    EMPLOYEE,
    TENANT,
    invoke,
    month_payload,
    wire_runtime,
)


def mutate_owner(commands, change):
    upstream = commands.owner_client.transport.handle_request

    def handler(request):
        response = upstream(request)
        value = response.json()
        change(value)
        return httpx.Response(200, json=value)

    commands.owner_client = replace(
        commands.owner_client, transport=httpx.MockTransport(handler)
    )


def prepare():
    commands, calls = wire_runtime()
    source = commands.monthly.source
    second = date(2026, 11, 16)
    for row in source.calendar_days:
        if row["calendar_date"] == second:
            row["day_required_minutes"] = 480
    source.rows.append(
        {
            **source.rows[0],
            "business_date": second,
            "semantic_hash": "sha256:" + "2" * 64,
        }
    )
    return commands, calls


def preview(commands):
    return commands.month(
        "preview", tenant_id=TENANT, actor_subject_id="actor", payload=month_payload()
    )


@pytest.mark.parametrize("case", ["join", "leave", "transfer", "overlap"])
def test_employee_effective_intervals_not_company_days_define_capacity(case):
    commands, _ = prepare()

    def change(value):
        item = value["items"][0]
        first = item["intervals"][0]
        if case == "join":
            first["interval_start"] = "2026-11-15T15:00:00+00:00"
        elif case == "leave":
            first["interval_end"] = "2026-11-10T15:00:00+00:00"
        else:
            boundary = "2026-11-10T15:00:00+00:00"
            later = {**first, "source_version": 2, "interval_start": boundary}
            if case == "transfer":
                first["interval_end"] = boundary
            item["intervals"].append(later)

    mutate_owner(commands, change)
    value = preview(commands)
    assert value["ready_to_close"]
    expected = 480 if case in {"join", "leave"} else 960
    assert value["totals"]["scheduled_regular_minutes"] == expected
    assert value["totals"]["project_claimable_minutes"] == expected


def test_missing_employee_record_blocks_only_eligible_workdays():
    commands, _ = prepare()
    commands.monthly.source.rows.pop()
    result = preview(commands)
    assert not result["ready_to_close"]
    assert result["totals"]["unresolved_minutes"] == 480
    with pytest.raises(MonthlyAttendanceError):
        invoke(commands, "month")
    assert not commands.monthly.store.closes


@pytest.mark.parametrize(
    "case,code",
    [
        ("calendar", "PERIOD_CALENDAR_INCOMPLETE"),
        ("timezone", "PERIOD_TIMEZONE_MISMATCH"),
        ("schedule", "PERIOD_SCHEDULE_INCOMPLETE"),
        ("duplicate", "PERIOD_SCHEDULE_INCOMPLETE"),
        ("expired", "SCHEDULE_NOT_EFFECTIVE"),
    ],
)
def test_unproven_calendar_schedule_or_timezone_never_closes(case, code):
    commands, _ = prepare()
    source = commands.monthly.source
    if case == "calendar":
        source.calendar_days.pop(0)
    elif case == "timezone":
        source.calendar_days[0]["timezone_name"] = "UTC"
    elif case == "schedule":
        source.schedules.clear()
    elif case == "duplicate":
        source.schedules *= 2
    else:
        source.schedules[0]["policy"]["effective_until"] = date(2026, 10, 31)
    with pytest.raises(MonthlyAttendanceError) as rejected:
        preview(commands)
    assert rejected.value.code == code
    assert not commands.monthly.store.closes


def test_partial_employee_work_window_is_not_fabricated_as_full_capacity():
    commands, _ = prepare()
    mutate_owner(
        commands,
        lambda value: value["items"][0]["intervals"][0].update(
            interval_start="2026-11-02T03:00:00+00:00"
        ),
    )
    assert not preview(commands)["ready_to_close"]
    with pytest.raises(MonthlyAttendanceError):
        invoke(commands, "month")
    day = invoke(commands)
    assert day["review_state"] == "UNRESOLVED"
    assert "WORKFORCE_WINDOW_INCOMPLETE" in day["unresolved_codes"]


def test_overnight_month_end_requires_elapsed_window_not_just_midnight():
    commands, _ = prepare()
    source = commands.monthly.source
    # Source observation is intentionally incomplete despite current authorization.
    mutate_owner(commands, lambda value: value.update(history_complete=False))
    with pytest.raises((DailyAttendanceError, MonthlyAttendanceError)):
        preview(commands)
    assert source.rows


def test_schedule_revision_requires_reconciled_day_before_month_close():
    commands, _ = prepare()
    commands.monthly.source.schedules[0]["policy"]["required_minutes"] = 240
    with pytest.raises(MonthlyAttendanceError, match="differs"):
        preview(commands)
    for row in commands.monthly.source.rows:
        row.update(
            required_minutes=240, recognized_minutes=240, project_claimable_minutes=240
        )
    assert preview(commands)["totals"]["scheduled_regular_minutes"] == 480


def test_overnight_last_day_is_not_complete_until_its_actual_shift_ends():
    commands, _ = prepare()
    source = commands.monthly.source
    source.calendar_days[-1]["day_required_minutes"] = 480
    source.schedules[0]["policy"].update(
        start_minute=1320, end_minute=360, break_minutes=0
    )
    basis = {
        "business_timezone": "Asia/Seoul",
        "observed_until": "2026-11-30T16:00:00+00:00",
        "employees": [
            {
                "employee_ref": EMPLOYEE,
                "profile_version": 1,
                "intervals": [
                    {
                        "interval_start": "2026-10-31T15:00:00+00:00",
                        "interval_end": "2026-11-30T16:00:00+00:00",
                    }
                ],
            }
        ],
    }
    scope = {
        "tenant_id": TENANT,
        "company_id": str(COMPANY),
        "period_start": date(2026, 11, 1),
        "period_end": date(2026, 11, 30),
    }
    raw = source.collect(
        TENANT, str(COMPANY), (EMPLOYEE,), scope["period_start"], scope["period_end"]
    )
    with pytest.raises(MonthlyAttendanceError, match="not elapsed"):
        employee_requirements(scope, raw, basis)


def test_window_union_ignores_duplicate_membership_minutes_and_detects_gaps():
    start = datetime.fromisoformat("2026-11-02T00:00:00+00:00")
    end = start + timedelta(hours=9)
    rows = [{"interval_start": start.isoformat(), "interval_end": end.isoformat()}] * 2
    assert covers_window(rows, start, end)
    assert not covers_window([], start, end)
    assert not covers_window(
        [{**rows[0], "interval_start": (start + timedelta(hours=1)).isoformat()}],
        start,
        end,
    )


@pytest.mark.parametrize("missing", ["keys", "employee"])
def test_empty_or_unproven_company_is_not_successful_empty_capacity(missing):
    commands, _ = prepare()
    if missing == "keys":
        del commands.monthly.source.calendar_days
    else:
        mutate_owner(
            commands,
            lambda value: value["items"][0]["intervals"][0].update(
                interval_end="2026-10-31T15:00:00+00:00"
            ),
        )
    with pytest.raises(MonthlyAttendanceError, match="required|proven"):
        preview(commands)


def test_current_authorization_renewal_does_not_change_employee_capacity_identity():
    commands, _ = prepare()
    first = invoke(commands, "month")
    commands.clock = lambda: commands.monthly.clock() + timedelta(seconds=2)
    commands.owner_client = replace(commands.owner_client, clock=commands.clock)
    assert invoke(commands, "month")["close_id"] == first["close_id"]


def test_authority_change_between_day_and_work_window_resolution_is_fail_closed():
    commands, _ = prepare()

    def change(value):
        if value["schema_version"] == "eos.hr-roster-authority.v1":
            value["authorization"]["revision_hash"] = "sha256:" + "e" * 64

    mutate_owner(commands, change)
    with pytest.raises(DailyAttendanceError, match="history"):
        invoke(commands)
    assert not commands.daily.store.values
