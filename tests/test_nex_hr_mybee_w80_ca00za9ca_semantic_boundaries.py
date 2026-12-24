"""Current component semantics, including legacy receipt rejection/compatibility."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from nex_hr import approval_effects as effects
from nex_hr import attendance_events as events
from nex_hr import attendance_projection as projection
from nex_hr import daily_attendance as daily
from nex_hr import monthly_attendance as monthly
from nex_hr import work_authority as work
from nex_hr.config import HrConfigurationError, load_hr_settings
from test_nex_hr_mybee_w80_ca00za3_work_authority import _assignment, _calendar, _policy
from test_nex_hr_mybee_w80_ca00za4_attendance_events import _service as event_service
from test_nex_hr_mybee_w80_ca00za5_approval_effects import _leave, _payload, _services
from test_nex_hr_mybee_w80_ca00za6_daily_reconciliation import (
    DAY,
    KEY,
    _command,
    _evidence,
)
from test_nex_hr_mybee_w80_ca00za6_daily_reconciliation import (
    _service as day_service,
)
from test_nex_hr_mybee_w80_ca00za7_monthly_close import (
    END,
    NOW,
    START,
)
from test_nex_hr_mybee_w80_ca00za7_monthly_close import (
    _payload as month_payload,
)
from test_nex_hr_mybee_w80_ca00za7_monthly_close import (
    _service as month_service,
)

VALIDATORS = (
    (work._identity, work.HrWorkAuthorityError),
    (events._identity, events.AttendanceEventError),
    (effects._identity, effects.ApprovalEffectError),
    (daily._identity, daily.DailyAttendanceError),
    (monthly._identity, monthly.MonthlyAttendanceError),
    (projection._identity, projection.AttendanceProjectionError),
)


@pytest.mark.parametrize("validator,error", VALIDATORS)
@pytest.mark.parametrize("value", [None, "", " padded ", 12])
def test_invalid_identity_is_typed_and_never_normalized_into_another_subject(
    validator, error, value
):
    with pytest.raises(error):
        validator(value, "employee_ref")


@pytest.mark.parametrize(
    "module,error",
    [
        (work, work.HrWorkAuthorityError),
        (effects, effects.ApprovalEffectError),
        (daily, daily.DailyAttendanceError),
        (monthly, monthly.MonthlyAttendanceError),
        (projection, projection.AttendanceProjectionError),
    ],
)
def test_invalid_date_is_typed_and_dates_remain_dates(module, error):
    with pytest.raises(error):
        module._date("2026-02-30", "date")
    assert module._date(date(2026, 12, 1), "date") == date(2026, 12, 1)


@pytest.mark.parametrize(
    "module,error",
    [
        (effects, effects.ApprovalEffectError),
        (events, events.AttendanceEventError),
        (monthly, monthly.MonthlyAttendanceError),
    ],
)
@pytest.mark.parametrize("value", ["not-a-time", "2026-12-01T12:00:00"])
def test_timestamp_requires_valid_offset(module, error, value):
    with pytest.raises(error):
        module._instant(value, "at")


@pytest.mark.parametrize("value", [True, None, "not-an-integer", 0, 10_000_001])
def test_legacy_effect_integer_rejects_invalid_quantities(value):
    with pytest.raises(effects.ApprovalEffectError):
        effects._positive_int(value, "quantity_minutes")


@pytest.mark.parametrize("value", [True, None, "bad", 0])
def test_monthly_positive_integer_is_typed(value):
    with pytest.raises(monthly.MonthlyAttendanceError):
        monthly._positive_int(value, "revision")


@pytest.mark.parametrize("value", [True, "bad", 0, 1441])
def test_calendar_integer_bounds_are_enforced(value):
    with pytest.raises(work.HrWorkAuthorityError):
        work._integer(value, "minutes", 1, 1440)


@pytest.mark.parametrize(
    "env", [{"NEX_VERSION": "?"}, {"NEX_BUILD_SHA": " padded "}, {"NEX_PROFILE": ""}]
)
def test_configuration_rejects_malformed_public_identity(env):
    with pytest.raises(HrConfigurationError):
        load_hr_settings(env)


@pytest.mark.parametrize(
    "changes,code",
    [
        ({"effective_until": "2026-12-31"}, "CALENDAR_RANGE_INVALID"),
        ({"days": []}, "CALENDAR_DAYS_REQUIRED"),
        ({"days": [None]}, "CALENDAR_DAY_INVALID"),
        (
            {
                "days": [
                    {
                        "calendar_date": "2027-01-01",
                        "day_kind": "WEEKEND",
                        "required_minutes": 1,
                    }
                ]
            },
            "CALENDAR_DAY_MINUTES_INVALID",
        ),
        ({"policy_hash": "not-a-hash"}, "HR_HASH_INVALID"),
        ({"timezone_name": "Nowhere/Unknown"}, "HR_TIMEZONE_INVALID"),
    ],
)
def test_calendar_invalid_release_has_no_mutation(changes, code):
    service = work.WorkAuthorityService(work.InMemoryWorkAuthorityStore())
    with pytest.raises(work.HrWorkAuthorityError) as rejected:
        service.release_calendar({**_calendar(), **changes})
    assert rejected.value.code == code
    assert service.store.calendars == []


@pytest.mark.parametrize(
    "changes,code",
    [
        ({"core_start": "10:00", "core_end": None}, "SCHEDULE_CORE_INVALID"),
        ({"effective_until": "2026-01-01"}, "SCHEDULE_RANGE_INVALID"),
        ({"start_time": "bad"}, "HR_TIME_INVALID"),
        ({"start_time": "25:00"}, "HR_TIME_INVALID"),
        ({"end_time": "09:99"}, "HR_TIME_INVALID"),
        ({"schedule_kind": "unknown"}, "HR_ENUM_INVALID"),
    ],
)
def test_schedule_invalid_policy_has_no_mutation(changes, code):
    service = work.WorkAuthorityService(work.InMemoryWorkAuthorityStore())
    with pytest.raises(work.HrWorkAuthorityError) as rejected:
        service.release_policy(_policy(**changes))
    assert rejected.value.code == code
    assert service.store.policies == []


def test_calendar_policy_assignment_replay_conflict_and_lookup_isolation():
    service = work.WorkAuthorityService(work.InMemoryWorkAuthorityStore())
    calendar = service.release_calendar(_calendar())
    policy = service.release_policy(_policy(core_start="10:00", core_end="15:00"))
    assert service.release_policy(_policy(core_start="10:00", core_end="15:00"))[
        "replayed"
    ]
    assigned = service.assign_schedule(_assignment(policy["policy_id"]))
    assert (
        service.assign_schedule(_assignment(policy["policy_id"]))["assignment_id"]
        == assigned["assignment_id"]
    )
    with pytest.raises(work.HrWorkAuthorityError, match="different semantics"):
        service.assign_schedule(
            _assignment(policy["policy_id"], source_approval_ref="changed")
        )
    for operation in (
        lambda: service.release_calendar(_calendar("another-command")),
        lambda: service.release_policy(_policy("another-command")),
        lambda: service.assign_schedule(_assignment(policy["policy_id"], "overlap")),
        lambda: service.get_calendar(
            tenant_id="other", company_id=calendar["company_id"], on_date="2027-01-01"
        ),
        lambda: service.get_schedule(
            tenant_id="other",
            company_id=calendar["company_id"],
            employee_ref="someone",
            on_date="2027-01-01",
        ),
        lambda: service.assign_schedule(_assignment("missing-policy", "missing")),
        lambda: service.assign_schedule(
            _assignment(policy["policy_id"], "reversed", effective_until="2026-01-01")
        ),
    ):
        with pytest.raises(work.HrWorkAuthorityError):
            operation()
    assert (
        len(service.store.calendars)
        == len(service.store.policies)
        == len(service.store.assignments)
        == 1
    )
    assert work._optional_text("label", "label", 5) == "label"
    with pytest.raises(work.HrWorkAuthorityError):
        work._optional_text("too-long", "label", 2)


def test_source_mapping_replay_denial_and_event_range():
    service, store, source_id = event_service()
    source = store.sources[0]
    assert service.register_source(dict(source))["source_id"] == source_id
    with pytest.raises(events.AttendanceEventError, match="different semantics"):
        service.register_source({**source, "status": "INACTIVE"})
    mapping = store.mappings[0]
    assert service.map_identity(dict(mapping))["replayed"]
    for changes in (
        {"employee_ref": "another"},
        {"source_id": "missing"},
        {"effective_until": mapping["effective_from"]},
    ):
        with pytest.raises(events.AttendanceEventError):
            service.map_identity({**mapping, **changes})
    with pytest.raises(events.AttendanceEventError):
        service.list_employee_events(
            tenant_id=source["tenant_id"],
            employee_ref=mapping["employee_ref"],
            start_at="2027-01-01T00:00:00Z",
            end_at="2027-01-01T00:00:00Z",
        )
    with pytest.raises(events.AttendanceEventError):
        events._timezone("Nowhere/Unknown")
    with pytest.raises(events.AttendanceEventError):
        events._hash_ref("invalid-hash", "digest")
    assert len(store.sources) == len(store.mappings) == 1


def test_effect_legacy_validation_is_not_entitlement_admission():
    service, store, _ = _services()
    payload = _payload("credit", "HR.LEAVE.REQUEST", _leave("CREDIT", 480))
    service.apply(payload)
    with pytest.raises(effects.ApprovalEffectError, match="different semantics"):
        service.apply({**payload, "effect": _leave("CREDIT", 481)})
    with pytest.raises(effects.ApprovalEffectError, match="object"):
        service.apply(_payload("invalid-effect", "HR.LEAVE.REQUEST", None))
    with pytest.raises(effects.ApprovalEffectError):
        service.apply({})
    with pytest.raises(effects.ApprovalEffectError):
        effects._choice("unknown", "kind", effects.LEAVE_CLASSES)
    with pytest.raises(effects.ApprovalEffectError):
        effects._exception(
            {"effective_from": NOW, "effective_until": NOW}, {"materialized_at": NOW}
        )
    assert len(store.receipts) == len(store.leave) == 1


@pytest.mark.parametrize(
    "mutation,code",
    [
        ({}, "WORKFORCE_RECEIPT_REQUIRED"),
        ({"tenant_id": "another"}, "WORKFORCE_RECEIPT_SCOPE_MISMATCH"),
        ({"authority_revision": 0}, "WORKFORCE_RECEIPT_INVALID"),
    ],
)
def test_workforce_missing_scope_and_revision_are_not_authority(mutation, code):
    fields = {
        "tenant_id": KEY[0],
        "company_id": KEY[1],
        "employee_ref": KEY[2],
        "business_date": DAY,
        "active": True,
        "organization_ref": "team",
        "authority_revision": 1,
    }
    receipt = None if mutation == {} else {**fields, **mutation}
    with pytest.raises(daily.DailyAttendanceError) as rejected:
        daily.SignedWorkforceReceiptResolver().resolve(*KEY, receipt)
    assert rejected.value.code == code


def test_daily_missing_authority_evidence_and_lookup_are_typed():
    service, source, store = day_service()
    service.workforce = daily.StaticWorkforceAuthorityResolver({})
    with pytest.raises(daily.DailyAttendanceError, match="outside"):
        service.reconcile(_command())
    with pytest.raises(daily.DailyAttendanceError, match="not reconciled"):
        service.get_current(
            tenant_id=KEY[0], company_id=KEY[1], employee_ref=KEY[2], business_date=DAY
        )
    service, source, store = day_service()
    source.values[KEY] = {"calendar": None}
    with pytest.raises(daily.DailyAttendanceError, match="calendar"):
        service.reconcile(_command())
    source.values[KEY] = {"calendar": {}}
    with pytest.raises(daily.DailyAttendanceError, match="schedule"):
        service.reconcile(_command())
    assert store.values == []


@pytest.mark.parametrize("kind", ["INCOMPLETE", "UNPAID", "OFFSITE", "HOLIDAY"])
def test_daily_capacity_alternatives_preserve_current_classification(kind):
    evidence = _evidence()
    evidence["events"] = []
    if kind == "INCOMPLETE":
        evidence["events"] = [_evidence()["events"][0]]
    elif kind == "UNPAID":
        evidence["leave_events"] = [
            {
                "event_kind": "USE",
                "leave_class": "UNPAID_LEAVE",
                "quantity_minutes": 480,
            }
        ]
    elif kind == "OFFSITE":
        evidence["exceptions"] = [
            {"exception_kind": "BUSINESS_TRIP", "recognized_minutes": 300}
        ]
    else:
        evidence["calendar"]["day_required_minutes"] = 0
    result = daily._derive(evidence)
    assert result["project_claimable_minutes"] <= result["required_minutes"]
    assert (
        result["pay_class"]
        == {
            "INCOMPLETE": "UNRESOLVED",
            "UNPAID": "UNPAID",
            "OFFSITE": "PAID_WORK",
            "HOLIDAY": "UNRESOLVED",
        }[kind]
    )


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("tenant_id", "other", "PERIOD_AUTHORITY_SCOPE_MISMATCH"),
        ("active", False, "PERIOD_AUTHORITY_STALE"),
        (
            "issued_at",
            (NOW + timedelta(seconds=1)).isoformat(),
            "PERIOD_AUTHORITY_STALE",
        ),
        ("authority_hash", "sha256:" + "0" * 64, "PERIOD_AUTHORITY_HASH_MISMATCH"),
        ("canonical_operation_id", "unsupported", "ATTENDANCE_PERIOD_ENUM_INVALID"),
        ("permitted_employee_refs", [], "ATTENDANCE_PERIOD_FIELD_INVALID"),
        ("permitted_employee_refs", "employee", "ATTENDANCE_PERIOD_FIELD_INVALID"),
    ],
)
def test_monthly_authority_failures_do_not_create_close(field, value, code):
    service, _, store = month_service()
    payload = month_payload("HR.ATTENDANCE_PERIOD.CLOSE", "rejected")
    payload["authority_receipt"][field] = value
    with pytest.raises(monthly.MonthlyAttendanceError) as rejected:
        service.close(payload)
    assert rejected.value.code == code
    assert store.closes == []


def test_monthly_roster_and_missing_authority_fail_closed():
    service, _, store = month_service()
    for changes, code in (
        ({"authority_receipt": None}, "PERIOD_AUTHORITY_REQUIRED"),
        ({"roster_receipt": None}, "PERIOD_ROSTER_REQUIRED"),
        ({"period_start": "2027-03-02"}, "ATTENDANCE_PERIOD_RANGE_INVALID"),
        ({"policy_hash": "not-a-hash"}, "ATTENDANCE_PERIOD_HASH_INVALID"),
    ):
        with pytest.raises(monthly.MonthlyAttendanceError) as rejected:
            service.close(
                {**month_payload("HR.ATTENDANCE_PERIOD.CLOSE", "invalid"), **changes}
            )
        assert rejected.value.code == code
    for field, value, code in (
        ("company_id", "other", "PERIOD_ROSTER_SCOPE_MISMATCH"),
        ("roster_hash", "sha256:" + "0" * 64, "PERIOD_ROSTER_HASH_MISMATCH"),
    ):
        payload = month_payload("HR.ATTENDANCE_PERIOD.CLOSE", "invalid-roster")
        payload["roster_receipt"][field] = value
        with pytest.raises(monthly.MonthlyAttendanceError) as rejected:
            service.close(payload)
        assert rejected.value.code == code
    assert store.closes == []


def test_monthly_reopen_replay_conflict_capacity_and_close_state_guards():
    service, source, store = month_service()
    reopen = {
        **month_payload("HR.ATTENDANCE_PERIOD.REOPEN", "reopen"),
        "reason": "correction",
    }
    with pytest.raises(monthly.MonthlyAttendanceError, match="only the latest"):
        service.reopen(reopen)
    capacity = {
        **month_payload("HR.ATTENDANCE_CAPACITY.GET", "read"),
        "employee_ref": source.rows[0]["employee_ref"],
    }
    with pytest.raises(monthly.MonthlyAttendanceError, match="not found"):
        service.get_capacity(capacity)
    service.close(month_payload("HR.ATTENDANCE_PERIOD.CLOSE", "first"))
    with pytest.raises(monthly.MonthlyAttendanceError, match="must be reopened"):
        service.close(month_payload("HR.ATTENDANCE_PERIOD.CLOSE", "second"))
    saved = service.reopen(reopen)
    assert service.reopen(reopen)["close_id"] == saved["close_id"]
    with pytest.raises(monthly.MonthlyAttendanceError, match="different reopen"):
        service.reopen({**reopen, "reason": "changed"})
    assert len(store.closes) == 2


@pytest.mark.parametrize(
    "value",
    [
        None,
        [None],
        [{"business_date": "2027-03-01", "required_minutes": "bad"}],
        [{"business_date": "2027-03-01", "required_minutes": 0}],
        [{"business_date": "2027-03-01", "required_minutes": 1}] * 2,
    ],
)
def test_monthly_required_day_evidence_is_complete_and_nonconflicting(value):
    with pytest.raises(monthly.MonthlyAttendanceError):
        monthly._required_days(value)


def test_monthly_malformed_evidence_and_overtime_are_explicit():
    service, source, _ = month_service()

    class Invalid:
        def collect(self, *args):
            return {"required_days": [], "day_revisions": None}

    service.source = Invalid()
    with pytest.raises(monthly.MonthlyAttendanceError, match="must be a list"):
        service.preview(
            month_payload("HR.ATTENDANCE_PERIOD.PREVIEW_CLOSE", "bad-evidence")
        )
    service.source = source
    source.rows[0]["capacity_class"] = "OVERTIME_SEPARATE"
    preview = service.preview(
        month_payload("HR.ATTENDANCE_PERIOD.PREVIEW_CLOSE", "overtime")
    )
    assert preview["totals"]["approved_overtime_minutes"] == 480
    assert preview["totals"]["recognized_regular_work_minutes"] == 480


@pytest.mark.parametrize(
    "changes",
    [
        {"period_end": "2027-02-01"},
        {"page": "bad"},
        {"page": 0},
        {"page_size": 3},
        {"tenant_id": " "},
        {"period_start": "bad"},
    ],
)
def test_projection_invalid_range_page_and_subject_are_typed(changes):
    payload = {
        "tenant_id": "tenant",
        "company_id": "company",
        "period_start": START,
        "period_end": END,
        **changes,
    }
    with pytest.raises(projection.AttendanceProjectionError):
        projection._scope(payload)
        projection._page(payload)


def test_leave_projection_handles_release_adjust_and_unknown_history_without_private_fields():
    rows = [
        {"leave_class": "ANNUAL_LEAVE", "event_kind": kind, "quantity_minutes": minutes}
        for kind, minutes in (
            ("CREDIT", 100),
            ("RESERVE", 40),
            ("RELEASE", 20),
            ("USE", 20),
            ("ADJUST", -10),
            ("UNKNOWN", 999),
        )
    ]
    assert projection._leave_projection(rows) == [
        {
            "leave_class": "ANNUAL_LEAVE",
            "available_minutes": 70,
            "reserved_minutes": 0,
            "usable_minutes": 70,
        }
    ]
