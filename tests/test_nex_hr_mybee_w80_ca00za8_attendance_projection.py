from __future__ import annotations

from datetime import UTC, date, datetime

from fastapi.testclient import TestClient
from nex_hr.app import create_hr_app
from nex_hr.attendance_projection import (
    ATTENDANCE_PROJECTION_READ_SCOPE,
    AttendanceProjectionService,
    InMemoryAttendanceProjectionSource,
)
from nex_runtime import issue_mock_service_token


def _day(
    employee_ref: str,
    business_date: date,
    *,
    revision: int = 1,
    review_state: str = "AUTOMATIC",
) -> dict:
    return {
        "tenant_id": "VO00",
        "company_id": "NURI",
        "employee_ref": employee_ref,
        "business_date": business_date,
        "revision": revision,
        "presence_class": "ONSITE",
        "schedule_class": "ON_TIME",
        "pay_class": "PAID_WORK",
        "capacity_class": "PROJECT_CLAIMABLE",
        "review_state": review_state,
        "required_minutes": 480,
        "recognized_minutes": 480,
        "paid_leave_minutes": 0,
        "unpaid_minutes": 0,
        "project_claimable_minutes": 480,
        "non_project_paid_minutes": 0,
        "unresolved_codes": ["INCOMPLETE_EVIDENCE"] if review_state == "UNRESOLVED" else [],
        "semantic_hash": "sha256:" + str(revision) * 64,
        "raw_event_payload": "must-not-project",
    }


def _service() -> AttendanceProjectionService:
    source = InMemoryAttendanceProjectionSource(
        days=[
            _day("employee-1", date(2027, 4, 1)),
            _day("employee-1", date(2027, 4, 2), review_state="UNRESOLVED"),
            _day("employee-2", date(2027, 4, 2), review_state="UNRESOLVED"),
        ],
        leave=[
            {
                "tenant_id": "VO00",
                "company_id": "NURI",
                "employee_ref": "employee-1",
                "leave_class": "ANNUAL_LEAVE",
                "event_kind": "CREDIT",
                "quantity_minutes": 960,
                "reason": "private",
            },
            {
                "tenant_id": "VO00",
                "company_id": "NURI",
                "employee_ref": "employee-1",
                "leave_class": "ANNUAL_LEAVE",
                "event_kind": "RESERVE",
                "quantity_minutes": 480,
                "reason": "private",
            },
        ],
        closes=[
            {
                "tenant_id": "VO00",
                "company_id": "NURI",
                "close_id": "close-1",
                "period_start": date(2027, 4, 1),
                "period_end": date(2027, 4, 30),
                "revision": 1,
                "close_state": "CLOSED",
                "employee_count": 2,
                "unresolved_count": 0,
                "project_claimable_minutes": 960,
                "paid_non_project_minutes": 0,
                "unresolved_minutes": 0,
                "decided_by": "employee:hr-1",
                "recorded_at": datetime(2027, 5, 1, tzinfo=UTC),
                "semantic_hash": "sha256:" + "c" * 64,
                "authority_receipt": {"private": True},
            }
        ],
    )
    return AttendanceProjectionService(source)


def test_self_projection_is_owner_scoped_paginated_and_privacy_minimized() -> None:
    result = _service().self_overview(
        {
            "tenant_id": "VO00",
            "company_id": "NURI",
            "employee_ref": "employee-1",
            "period_start": "2027-04-01",
            "period_end": "2027-04-30",
            "page": 1,
            "page_size": 25,
        }
    )

    assert result["total_count"] == 2
    assert {item["business_date"] for item in result["items"]} == {
        date(2027, 4, 1),
        date(2027, 4, 2),
    }
    assert result["leave_balances"] == [
        {
            "leave_class": "ANNUAL_LEAVE",
            "available_minutes": 960,
            "reserved_minutes": 480,
            "usable_minutes": 480,
        }
    ]
    assert "raw_event_payload" not in str(result)
    assert "reason" not in str(result)


def test_operator_projections_include_only_unresolved_and_immutable_close_metadata() -> None:
    service = _service()
    review = service.review_queue(
        {
            "tenant_id": "VO00",
            "company_id": "NURI",
            "period_start": "2027-04-01",
            "period_end": "2027-04-30",
            "page": 1,
            "page_size": 25,
        }
    )
    history = service.close_history(
        {"tenant_id": "VO00", "company_id": "NURI", "page": 1, "page_size": 25}
    )

    assert review["total_count"] == 2
    assert all(item["review_state"] == "UNRESOLVED" for item in review["items"])
    assert history["items"][0]["close_state"] == "CLOSED"
    assert "authority_receipt" not in str(history)


def test_projection_api_accepts_only_signed_ae_service_claim() -> None:
    app = create_hr_app(environ={})
    app.state.hr_attendance_projection_service = _service()
    app.state.hr_component_compatibility_enabled = True
    client = TestClient(app)
    payload = {
        "tenant_id": "VO00",
        "company_id": "NURI",
        "employee_ref": "employee-1",
        "period_start": "2027-04-01",
        "period_end": "2027-04-30",
    }
    ae_token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-hr",
        scopes=("service:call", ATTENDANCE_PROJECTION_READ_SCOPE),
    ).access_token
    eos_token = issue_mock_service_token(
        service_id="nex-eos",
        audience="nex-hr",
        scopes=("service:call", ATTENDANCE_PROJECTION_READ_SCOPE),
    ).access_token

    accepted = client.post(
        "/internal/v1/attendance-projections/self",
        json=payload,
        headers={"Authorization": f"Bearer {ae_token}"},
    )
    denied = client.post(
        "/internal/v1/attendance-projections/self",
        json=payload,
        headers={"Authorization": f"Bearer {eos_token}"},
    )

    assert accepted.status_code == 200
    assert denied.status_code == 403


def test_memory_projection_selects_latest_revision_before_review_filter() -> None:
    unresolved = _day("employee-1", date(2027, 4, 2), review_state="UNRESOLVED")
    resolved = _day("employee-1", date(2027, 4, 2), revision=2)
    source = InMemoryAttendanceProjectionSource(days=[unresolved, resolved])
    query = {
        "tenant_id": "VO00", "company_id": "NURI",
        "period_start": date(2027, 4, 1), "period_end": date(2027, 4, 30),
        "limit": 25, "offset": 0,
    }
    assert source.unresolved_days(**query) == ([], 0)
    rows, count = source.self_days(**query, employee_ref="employee-1")
    assert count == 1 and rows[0]["revision"] == 2

