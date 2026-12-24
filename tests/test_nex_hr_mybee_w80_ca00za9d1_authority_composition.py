"""Wire/component tests; real owner databases are verified in D.7."""

from calendar import monthrange
from dataclasses import replace
from datetime import date, timedelta
from uuid import NAMESPACE_URL, uuid5

import httpx
import pytest
from fastapi.testclient import TestClient
from nex_hr.app import create_hr_app
from nex_hr.attendance_authority import AuthenticatedAttendanceCommands
from nex_hr.attendance_schedule import schedule_window
from nex_hr.daily_attendance import (
    DailyAttendanceError,
    DailyAttendanceService,
    InMemoryDailyEvidenceSource,
    InMemoryDayRevisionStore,
)
from nex_hr.monthly_attendance import (
    InMemoryMonthlyAttendanceEvidenceSource,
    InMemoryMonthlyAttendanceStore,
    MonthlyAttendanceError,
    MonthlyAttendanceService,
)
from nex_hr.owner_authority_client import HttpEosHrAuthorityClient
from nex_runtime import issue_mock_service_token
from test_nex_hr_mybee_w80_ca00za6_daily_reconciliation import _evidence
from test_nex_hr_mybee_w80_ca00za7_monthly_close import _row
from test_nex_hr_mybee_w80_ca00za9b_owner_authority_client import (
    COMPANY,
    NOW,
    response_for,
)
from test_nex_hr_mybee_w80_ca00za9d2_schedule_windows import authorities

TENANT = "authority-component"
EMPLOYEE = "subject-0"
DAY = date(2026, 11, 2)


def wire_runtime(status=200, total=1):
    calls = []

    def handler(request):
        calls.append(request)
        if status != 200:
            return httpx.Response(status)
        value = response_for(request, total=total)
        value["authorization"]["checked_at"] = commands.clock().isoformat()
        value["authorization"]["expires_at"] = (
            commands.clock() + timedelta(seconds=60)
        ).isoformat()
        for item in value["items"]:
            item["display_name"] = "Component employee"
            interval = item["intervals"][0]
            interval["org_unit_id"] = str(uuid5(NAMESPACE_URL, "unit-org"))
            interval["membership_id"] = str(uuid5(NAMESPACE_URL, item["employee_ref"]))
        return httpx.Response(200, json=value)

    owner = HttpEosHrAuthorityClient(
        "http://eos.test",
        "unit-token",
        transport=httpx.MockTransport(handler),
        clock=lambda: NOW,
    )
    evidence = _evidence()
    evidence["schedule"]["window"] = schedule_window(DAY, *authorities())
    for event in evidence["events"]:
        event["occurred_at"] = event["occurred_at"].replace(year=2026, month=11, day=2)
    daily = DailyAttendanceService(
        InMemoryDailyEvidenceSource({(TENANT, str(COMPANY), EMPLOYEE, DAY): evidence}),
        InMemoryDayRevisionStore(),
        None,
        clock=lambda: NOW,
    )
    row = {
        **_row(DAY, semantic="1"),
        "tenant_id": TENANT,
        "company_id": str(COMPANY),
        "employee_ref": EMPLOYEE,
        "calendar_release_id": "unit-calendar",
        "schedule_policy_id": "unit-policy",
    }
    monthly = MonthlyAttendanceService(
        InMemoryMonthlyAttendanceEvidenceSource((DAY,), [row]),
        InMemoryMonthlyAttendanceStore(),
        clock=lambda: NOW,
    )
    calendar, assignment, policy = authorities()
    calendar["release_id"] = "unit-calendar"
    policy["policy_id"] = "unit-policy"
    calendar["semantic_hash"] = policy["semantic_hash"] = "sha256:" + "c" * 64
    monthly.source.calendar_days = [
        {
            **calendar,
            "calendar_date": date(2026, 11, index),
            "day_required_minutes": 480 if index == DAY.day else 0,
        }
        for index in range(1, monthrange(2026, 11)[1] + 1)
    ]
    monthly.source.schedules = [
        {"assignment": {**assignment, "employee_ref": EMPLOYEE}, "policy": policy}
    ]
    commands = AuthenticatedAttendanceCommands(owner, daily, monthly, clock=lambda: NOW)
    return commands, calls


def day_payload():
    return {
        "company_id": str(COMPANY),
        "employee_ref": EMPLOYEE,
        "business_date": DAY.isoformat(),
        "operation_id": "unit-day",
    }


def month_payload():
    return {
        "company_id": str(COMPANY),
        "period_start": "2026-11-01",
        "period_end": "2026-11-30",
        "operation_id": "unit-close",
    }


def invoke(commands, kind="day", payload=None, actor="actor"):
    if kind == "day":
        return commands.day(
            "reconcile",
            tenant_id=TENANT,
            actor_subject_id=actor,
            payload=day_payload() if payload is None else payload,
        )
    if payload is None:
        payload = confirmed_month_payload(commands, actor)
    return commands.month(
        "close",
        tenant_id=TENANT,
        actor_subject_id=actor,
        payload=payload,
    )


def confirmed_month_payload(commands, actor="actor"):
    payload = month_payload()
    preview = commands.month(
        "preview", tenant_id=TENANT, actor_subject_id=actor, payload=payload
    )
    return {**payload, "expected_preview_hash": preview["preview_hash"]}


@pytest.mark.parametrize("kind", ["day", "month"])
def test_owner_authority_is_fresh_but_business_replay_is_stable(kind):
    commands, calls = wire_runtime()
    first = invoke(commands, kind)
    commands.clock = lambda: NOW + timedelta(seconds=1)
    commands.owner_client = replace(
        commands.owner_client, clock=lambda: NOW + timedelta(seconds=1)
    )
    replay = invoke(commands, kind)
    identity = "day_revision_id" if kind == "day" else "close_id"
    assert replay[identity] == first[identity]
    assert replay["replayed"] is True
    assert len(calls) == 4
    assert all(call.headers["X-NeX-Subject-Id"] == "actor" for call in calls)
    assert "Cache-Control" in calls[0].headers


@pytest.mark.parametrize("kind", ["day", "month"])
@pytest.mark.parametrize(
    "change",
    [
        {"authority_receipt": {}},
        {"roster_receipt": {}},
        {"workforce_receipt": {}},
        {"tenant_id": "other"},
        {"actor_ref": "other"},
    ],
)
def test_caller_authority_and_conflicting_tenant_never_reach_owner(kind, change):
    commands, calls = wire_runtime()
    payload = day_payload() if kind == "day" else month_payload()
    with pytest.raises((DailyAttendanceError, MonthlyAttendanceError)):
        invoke(commands, kind, {**payload, **change})
    assert calls == []


@pytest.mark.parametrize("kind", ["day", "month"])
@pytest.mark.parametrize("actor", [None, "", " padded "])
def test_missing_actor_is_not_inferred_from_body(kind, actor):
    commands, calls = wire_runtime()
    with pytest.raises((DailyAttendanceError, MonthlyAttendanceError)) as rejected:
        invoke(commands, kind, actor=actor)
    assert rejected.value.status_code == 403
    assert not calls


@pytest.mark.parametrize("kind", ["day", "month"])
@pytest.mark.parametrize("status", [403, 503])
def test_denial_and_outage_remain_distinct_without_mutation(kind, status):
    commands, _ = wire_runtime(status)
    with pytest.raises((DailyAttendanceError, MonthlyAttendanceError)) as rejected:
        invoke(commands, kind)
    assert rejected.value.status_code == status
    assert commands.daily.store.values == commands.monthly.store.closes == []


@pytest.mark.parametrize("kind", ["day", "month"])
def test_invalid_selector_is_typed(kind):
    commands, _ = wire_runtime()
    with pytest.raises((DailyAttendanceError, MonthlyAttendanceError)) as rejected:
        invoke(commands, kind, {"company_id": "not-uuid"})
    assert rejected.value.status_code == 422


def test_current_day_read_has_separate_user_scope_and_month_methods_reuse_engine():
    commands, calls = wire_runtime()
    invoke(commands)
    current = commands.day(
        "get_current",
        tenant_id=TENANT,
        actor_subject_id=EMPLOYEE,
        payload={**day_payload(), "scope_kind": "SELF"},
    )
    assert current["employee_ref"] == EMPLOYEE
    preview = commands.month(
        "preview", tenant_id=TENANT, actor_subject_id="actor", payload=month_payload()
    )
    assert preview["ready_to_close"]
    closed = invoke(commands, "month")
    capacity = commands.month(
        "get_capacity",
        tenant_id=TENANT,
        actor_subject_id="actor",
        payload={**month_payload(), "employee_ref": EMPLOYEE},
    )
    assert capacity["project_claimable_minutes"] == 480
    reopened = commands.month(
        "reopen",
        tenant_id=TENANT,
        actor_subject_id="actor",
        payload={
            **month_payload(),
            "operation_id": "unit-reopen",
            "reason": "correction",
            "expected_close_id": closed["close_id"],
        },
    )
    assert reopened["close_state"] == "REOPENED"
    assert len(calls) == 8


@pytest.mark.parametrize(
    "kind,path,scope,caller",
    [
        (
            "day",
            "/internal/v1/attendance-days:reconcile",
            "hr:attendance-day:reconcile",
            "nex-eos",
        ),
        (
            "month",
            "/internal/v1/attendance-periods:close",
            "hr:attendance-period:close",
            "nex-ae-api",
        ),
    ],
)
def test_installed_http_has_no_legacy_fallback_and_binds_actor(
    kind, path, scope, caller
):
    commands, _ = wire_runtime()
    app = create_hr_app(environ={})
    app.state.hr_daily_attendance_service = commands.daily
    app.state.hr_monthly_attendance_service = commands.monthly
    headers = {
        "Authorization": "Bearer "
        + issue_mock_service_token(
            service_id=caller, audience="nex-hr", scopes=("service:call", scope)
        ).access_token,
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": "actor",
    }
    client = TestClient(app)
    payload = day_payload() if kind == "day" else month_payload()
    if kind == "month":
        payload = confirmed_month_payload(commands)
    assert client.post(path, json=payload, headers=headers).status_code == 503
    app.state.hr_authenticated_attendance_commands = commands
    accepted = client.post(path, json=payload, headers=headers)
    assert accepted.status_code == 200, accepted.text
    assert accepted.headers["Cache-Control"] == "no-store"
    rejected = client.post(
        path, json={**payload, "authority_receipt": {}}, headers=headers
    )
    assert rejected.status_code == 422


def test_installed_current_day_get_uses_context_headers():
    commands, _ = wire_runtime()
    invoke(commands)
    app = create_hr_app(environ={})
    app.state.hr_authenticated_attendance_commands = commands
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-hr",
        scopes=("service:call", "hr:attendance-day:read"),
    ).access_token
    headers = {
        "Authorization": "Bearer " + token,
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": EMPLOYEE,
    }
    response = TestClient(app).get(
        "/internal/v1/attendance-days/current",
        params={**day_payload(), "tenant_id": TENANT},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["employee_ref"] == EMPLOYEE
