"""HTTP component boundaries; mock service tokens are not installed trust evidence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from nex_hr.app import create_hr_app
from nex_hr.approval_effects import ApprovalEffectError
from nex_hr.attendance_event_api import _jsonable
from nex_hr.attendance_events import AttendanceEventError
from nex_hr.attendance_projection import AttendanceProjectionError
from nex_hr.daily_attendance import DailyAttendanceError
from nex_hr.monthly_attendance import MonthlyAttendanceError
from nex_hr.work_authority import HrWorkAuthorityError
from nex_runtime import issue_mock_service_token


@dataclass(frozen=True)
class Surface:
    path: str
    state: str
    method: str
    scope: str
    caller: str
    error: type[ValueError]
    get: bool = False


SURFACES = (
    Surface(
        "work-calendars/releases",
        "hr_work_authority_service",
        "release_calendar",
        "hr:work-calendar:write",
        "nex-eos",
        HrWorkAuthorityError,
    ),
    Surface(
        "work-calendars/effective",
        "hr_work_authority_service",
        "get_calendar",
        "hr:work-calendar:read",
        "nex-eos",
        HrWorkAuthorityError,
        True,
    ),
    Surface(
        "work-schedules/policies",
        "hr_work_authority_service",
        "release_policy",
        "hr:work-schedule:write",
        "nex-eos",
        HrWorkAuthorityError,
    ),
    Surface(
        "work-schedules/assignments",
        "hr_work_authority_service",
        "assign_schedule",
        "hr:work-schedule:write",
        "nex-eos",
        HrWorkAuthorityError,
    ),
    Surface(
        "work-schedules/effective",
        "hr_work_authority_service",
        "get_schedule",
        "hr:work-schedule:read",
        "nex-eos",
        HrWorkAuthorityError,
        True,
    ),
    Surface(
        "attendance-sources",
        "hr_attendance_event_service",
        "register_source",
        "hr:attendance-source:write",
        "nex-eos",
        AttendanceEventError,
    ),
    Surface(
        "attendance-sources/identity-mappings",
        "hr_attendance_event_service",
        "map_identity",
        "hr:attendance-source:write",
        "nex-eos",
        AttendanceEventError,
    ),
    Surface(
        "attendance-events",
        "hr_attendance_event_service",
        "ingest",
        "hr:attendance-event:ingest",
        "nex-eos",
        AttendanceEventError,
    ),
    Surface(
        "attendance-events",
        "hr_attendance_event_service",
        "list_employee_events",
        "hr:attendance-event:read",
        "nex-ae-api",
        AttendanceEventError,
        True,
    ),
    Surface(
        "approval-effects",
        "hr_verified_approval_effect_service",
        "apply",
        "hr:approval-effect:write",
        "nex-eos",
        ApprovalEffectError,
    ),
    Surface(
        "leave-balances",
        "hr_leave_entitlement_service",
        "get_balance",
        "hr:leave-balance:read",
        "nex-ae-api",
        ApprovalEffectError,
        True,
    ),
    Surface(
        "attendance-days:reconcile",
        "hr_daily_attendance_service",
        "reconcile",
        "hr:attendance-day:reconcile",
        "nex-eos",
        DailyAttendanceError,
    ),
    Surface(
        "attendance-days/current",
        "hr_daily_attendance_service",
        "get_current",
        "hr:attendance-day:read",
        "nex-ae-api",
        DailyAttendanceError,
        True,
    ),
    Surface(
        "attendance-periods:preview-close",
        "hr_monthly_attendance_service",
        "preview",
        "hr:attendance-period:preview",
        "nex-ae-api",
        MonthlyAttendanceError,
    ),
    Surface(
        "attendance-periods:close",
        "hr_monthly_attendance_service",
        "close",
        "hr:attendance-period:close",
        "nex-ae-api",
        MonthlyAttendanceError,
    ),
    Surface(
        "attendance-periods:reopen",
        "hr_monthly_attendance_service",
        "reopen",
        "hr:attendance-period:reopen",
        "nex-ae-api",
        MonthlyAttendanceError,
    ),
    Surface(
        "attendance-capacity:resolve",
        "hr_monthly_attendance_service",
        "get_capacity",
        "hr:attendance-capacity:read",
        "nex-ae-api",
        MonthlyAttendanceError,
    ),
    Surface(
        "attendance-projections/self",
        "hr_attendance_projection_service",
        "self_overview",
        "hr:attendance-projection:read",
        "nex-ae-api",
        AttendanceProjectionError,
    ),
    Surface(
        "attendance-projections/review",
        "hr_attendance_projection_service",
        "review_queue",
        "hr:attendance-projection:read",
        "nex-ae-api",
        AttendanceProjectionError,
    ),
    Surface(
        "attendance-projections/period-closes",
        "hr_attendance_projection_service",
        "close_history",
        "hr:attendance-projection:read",
        "nex-ae-api",
        AttendanceProjectionError,
    ),
)

PARAMS = {
    "tenant_id": "component-tenant",
    "company_id": "company-one",
    "employee_ref": "employee-one",
    "on_date": "2026-12-01",
    "business_date": "2026-12-01",
    "leave_class": "ANNUAL_LEAVE",
    "start_at": "2026-12-01T00:00:00Z",
    "end_at": "2026-12-02T00:00:00Z",
}


def request(client, surface, *, caller=None, scopes=None, body=None, headers=None):
    if headers is None:
        token = issue_mock_service_token(
            service_id=caller or surface.caller,
            audience="nex-hr",
            scopes=("service:call", surface.scope) if scopes is None else scopes,
        ).access_token
        headers = {"Authorization": f"Bearer {token}"}
    path = "/internal/v1/" + surface.path
    if surface.get:
        return client.get(path, params=PARAMS, headers=headers)
    return client.post(path, json={} if body is None else body, headers=headers)


@pytest.mark.parametrize(
    "surface,outcome",
    [
        (surface, outcome)
        for surface in SURFACES
        for outcome in (
            "denied-token",
            "denied-caller",
            "missing",
            "typed-error",
            "success",
        )
        if not (surface.method == "ingest" and outcome == "denied-caller")
    ],
    ids=lambda value: value.method if isinstance(value, Surface) else value,
)
def test_every_hr_http_boundary_preserves_admission_dependency_and_typed_failure(
    surface, outcome
):
    app = create_hr_app(environ={})
    calls = []
    if surface.state in {"hr_daily_attendance_service", "hr_monthly_attendance_service", "hr_attendance_projection_service", "hr_work_authority_service", "hr_attendance_event_service"}:
        app.state.hr_component_compatibility_enabled = True

    def invoke(*args, **kwargs):
        calls.append((args, kwargs))
        if outcome == "typed-error":
            raise surface.error("HR_COMPONENT_REJECTED", "Component denial", 409)
        if surface.method == "ingest":
            return {"admission_state": "ADMITTED"}
        if surface.method == "list_employee_events":
            return []
        return {"boundary": surface.method}

    if outcome != "missing":
        setattr(app.state, surface.state, SimpleNamespace(**{surface.method: invoke}))
    response = request(
        TestClient(app),
        surface,
        caller="nex-cx" if outcome == "denied-caller" else None,
        headers={} if outcome == "denied-token" else None,
    )
    expected = {
        "denied-token": 401,
        "denied-caller": 403,
        "missing": 503,
        "typed-error": 409,
        "success": 200,
    }
    assert response.status_code == expected[outcome], response.text
    assert len(calls) == (1 if outcome in {"success", "typed-error"} else 0)
    if outcome == "typed-error":
        assert response.json()["title"] == "HR_COMPONENT_REJECTED"
    if outcome == "success" and surface.method == "list_employee_events":
        assert response.json()["raw_source_identity_included"] is False


def test_quarantined_ingest_has_accepted_status_and_safe_json_values():
    surface = next(s for s in SURFACES if s.method == "ingest")
    app = create_hr_app(environ={})
    now = datetime(2026, 12, 1, tzinfo=UTC)
    app.state.hr_attendance_event_service = SimpleNamespace(
        ingest=lambda *args, **kwargs: {"admission_state": "QUARANTINED", "at": now}
    )
    response = request(TestClient(app), surface)
    assert response.status_code == 202
    assert response.json()["at"] == now.isoformat()
    assert _jsonable([{"at": now, "value": 1}]) == [{"at": now.isoformat(), "value": 1}]


@pytest.mark.parametrize(
    "outcome", ["missing", "denied-caller", "typed-error", "success"]
)
def test_legacy_effect_http_compatibility_is_explicit_component_state(outcome):
    surface = next(s for s in SURFACES if s.method == "apply")
    app = create_hr_app(environ={})
    app.state.hr_component_compatibility_enabled = True

    def apply(payload):
        if outcome == "typed-error":
            raise ApprovalEffectError("LEGACY_COMPONENT_DENIED", "Denied", 409)
        return {"component_only": True}

    if outcome != "missing":
        app.state.hr_approval_effect_service = SimpleNamespace(apply=apply)
    result = request(
        TestClient(app),
        surface,
        caller="nex-cx" if outcome == "denied-caller" else None,
    )
    assert (
        result.status_code
        == {"missing": 503, "denied-caller": 403, "typed-error": 409, "success": 200}[
            outcome
        ]
    )


def test_installed_effect_rejects_malformed_service_result_without_legacy_fallback():
    surface = next(s for s in SURFACES if s.method == "apply")
    app = create_hr_app(environ={})

    def invalid(payload):
        raise ValueError("invalid typed request")

    app.state.hr_verified_approval_effect_service = SimpleNamespace(apply=invalid)
    response = request(TestClient(app), surface)
    assert response.status_code == 422
    assert response.json()["title"] == "APPROVAL_EFFECT_INVALID"
