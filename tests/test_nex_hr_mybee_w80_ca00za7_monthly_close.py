from __future__ import annotations

from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from nex_hr.app import create_hr_app
from nex_hr.monthly_attendance import (
    PERIOD_CLOSE_SCOPE,
    InMemoryMonthlyAttendanceEvidenceSource,
    InMemoryMonthlyAttendanceStore,
    MonthlyAttendanceError,
    MonthlyAttendanceService,
    period_authority_hash,
    roster_authority_hash,
)
from nex_runtime import issue_mock_service_token

ROOT = Path(__file__).resolve().parents[1]
START = date(2027, 3, 1)
END = date(2027, 3, 31)
NOW = datetime(2027, 4, 1, 1, 0, tzinfo=UTC)
EMPLOYEE = "employee:41063541"


def _row(day: date, *, semantic: str, unresolved: bool = False) -> dict:
    return {
        "tenant_id": "VO00",
        "company_id": "NURI",
        "employee_ref": EMPLOYEE,
        "business_date": day,
        "capacity_class": "UNRESOLVED" if unresolved else "PROJECT_CLAIMABLE",
        "review_state": "UNRESOLVED" if unresolved else "AUTOMATIC",
        "required_minutes": 480,
        "recognized_minutes": 0 if unresolved else 480,
        "project_claimable_minutes": 0 if unresolved else 480,
        "non_project_paid_minutes": 0,
        "paid_leave_minutes": 0,
        "unpaid_minutes": 0,
        "semantic_hash": "sha256:" + semantic * 64,
    }


def _authority(action: str, *, employees: list[str] | None = None) -> dict:
    fields = {
        "tenant_id": "VO00",
        "company_id": "NURI",
        "canonical_operation_id": action,
        "actor_ref": "employee:hr-operator",
        "active": True,
        "authority_revision": 7,
        "issued_at": (NOW - timedelta(minutes=1)).isoformat(),
        "expires_at": (NOW + timedelta(minutes=10)).isoformat(),
        "permitted_employee_refs": employees or [EMPLOYEE],
    }
    return {**fields, "authority_hash": period_authority_hash(fields)}


def _roster() -> dict:
    fields = {
        "tenant_id": "VO00",
        "company_id": "NURI",
        "period_start": START.isoformat(),
        "period_end": END.isoformat(),
        "employee_refs": [EMPLOYEE],
        "authority_revision": 4,
    }
    return {**fields, "roster_hash": roster_authority_hash(fields)}


def _payload(action: str, operation_id: str) -> dict:
    return {
        "operation_id": operation_id,
        "tenant_id": "VO00",
        "company_id": "NURI",
        "period_start": START.isoformat(),
        "period_end": END.isoformat(),
        "policy_hash": "sha256:" + "9" * 64,
        "authority_receipt": _authority(action),
        "roster_receipt": _roster(),
    }


def _service(*, unresolved: bool = False):
    rows = [
        _row(date(2027, 3, 2), semantic="1"),
        _row(date(2027, 3, 3), semantic="2", unresolved=unresolved),
    ]
    source = InMemoryMonthlyAttendanceEvidenceSource(
        (date(2027, 3, 2), date(2027, 3, 3)), rows
    )
    store = InMemoryMonthlyAttendanceStore()
    return MonthlyAttendanceService(source, store, clock=lambda: NOW), source, store


def test_preview_and_close_freeze_capacity_without_raw_evidence() -> None:
    service, _source, store = _service()
    preview = service.preview(
        _payload("HR.ATTENDANCE_PERIOD.PREVIEW_CLOSE", "preview:1")
    )
    closed = service.close(_payload("HR.ATTENDANCE_PERIOD.CLOSE", "close:1"))

    assert preview["ready_to_close"] is True
    assert preview["totals"]["scheduled_regular_minutes"] == 960
    assert preview["totals"]["project_claimable_minutes"] == 960
    assert closed["close_state"] == "CLOSED"
    assert closed["revision"] == 1
    assert len(closed["snapshots"]) == 1
    assert len(store.closes) == 1
    assert "events" not in str(closed)


def test_unresolved_or_missing_day_blocks_close_fail_closed() -> None:
    service, _source, store = _service(unresolved=True)
    preview = service.preview(
        _payload("HR.ATTENDANCE_PERIOD.PREVIEW_CLOSE", "preview:unresolved")
    )
    assert preview["ready_to_close"] is False
    assert preview["unresolved_count"] == 1
    assert preview["totals"]["unresolved_minutes"] == 480
    with pytest.raises(MonthlyAttendanceError) as error:
        service.close(_payload("HR.ATTENDANCE_PERIOD.CLOSE", "close:blocked"))
    assert error.value.code == "ATTENDANCE_PERIOD_UNRESOLVED"
    assert store.closes == []


def test_close_replay_reopen_and_correction_are_revisioned() -> None:
    service, source, store = _service()
    first_payload = _payload("HR.ATTENDANCE_PERIOD.CLOSE", "close:1")
    first = service.close(first_payload)
    replay = service.close(first_payload)
    reopened = service.reopen(
        {
            **_payload("HR.ATTENDANCE_PERIOD.REOPEN", "reopen:1"),
            "reason": "late approved attendance evidence",
        }
    )
    source.rows[1] = _row(date(2027, 3, 3), semantic="3")
    second = service.close(_payload("HR.ATTENDANCE_PERIOD.CLOSE", "close:2"))

    assert replay["close_id"] == first["close_id"]
    assert replay["replayed"] is True
    assert reopened["revision"] == 2
    assert reopened["close_state"] == "REOPENED"
    assert second["revision"] == 3
    assert second["supersedes_close_id"] == reopened["close_id"]
    assert store.closes[0]["semantic_hash"] == first["semantic_hash"]


def test_capacity_projection_is_employee_bound_and_privacy_minimized() -> None:
    service, _source, _store = _service()
    service.close(_payload("HR.ATTENDANCE_PERIOD.CLOSE", "close:1"))
    result = service.get_capacity(
        {
            "tenant_id": "VO00",
            "company_id": "NURI",
            "period_start": START.isoformat(),
            "period_end": END.isoformat(),
            "employee_ref": EMPLOYEE,
            "authority_receipt": _authority("HR.ATTENDANCE_CAPACITY.GET"),
        }
    )
    assert result["project_claimable_minutes"] == 960
    assert result["completeness_state"] == "COMPLETE"
    assert "presence_class" not in result
    assert "recognized_at" not in result

    denied = deepcopy(_authority("HR.ATTENDANCE_CAPACITY.GET"))
    denied["permitted_employee_refs"] = ["employee:other"]
    denied["authority_hash"] = period_authority_hash(denied)
    with pytest.raises(MonthlyAttendanceError) as error:
        service.get_capacity(
            {
                "tenant_id": "VO00",
                "company_id": "NURI",
                "period_start": START.isoformat(),
                "period_end": END.isoformat(),
                "employee_ref": EMPLOYEE,
                "authority_receipt": denied,
            }
        )
    assert error.value.code == "ATTENDANCE_CAPACITY_AUTHORITY_DENIED"


def test_stale_authority_and_semantic_operation_reuse_are_rejected() -> None:
    service, _source, _store = _service()
    stale = _payload("HR.ATTENDANCE_PERIOD.CLOSE", "close:stale")
    stale["authority_receipt"]["expires_at"] = (NOW - timedelta(seconds=1)).isoformat()
    stale["authority_receipt"]["authority_hash"] = period_authority_hash(
        stale["authority_receipt"]
    )
    with pytest.raises(MonthlyAttendanceError) as expired:
        service.close(stale)
    assert expired.value.code == "PERIOD_AUTHORITY_STALE"

    accepted = _payload("HR.ATTENDANCE_PERIOD.CLOSE", "close:1")
    service.close(accepted)
    changed = deepcopy(accepted)
    changed["policy_hash"] = "sha256:" + "8" * 64
    with pytest.raises(MonthlyAttendanceError) as conflict:
        service.close(changed)
    assert conflict.value.code == "ATTENDANCE_PERIOD_OPERATION_CONFLICT"


def test_signed_close_api_is_restricted_to_ae() -> None:
    service, _source, _store = _service()
    app = create_hr_app(environ={})
    app.state.hr_component_compatibility_enabled = True
    app.state.hr_monthly_attendance_service = service
    client = TestClient(app)
    ae_token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-hr",
        scopes=("service:call", PERIOD_CLOSE_SCOPE),
    ).access_token
    accepted = client.post(
        "/internal/v1/attendance-periods:close",
        json=_payload("HR.ATTENDANCE_PERIOD.CLOSE", "close:api"),
        headers={"Authorization": f"Bearer {ae_token}"},
    )
    assert accepted.status_code == 200

    eos_token = issue_mock_service_token(
        service_id="nex-eos",
        audience="nex-hr",
        scopes=("service:call", PERIOD_CLOSE_SCOPE),
    ).access_token
    denied = client.post(
        "/internal/v1/attendance-periods:close",
        json=_payload("HR.ATTENDANCE_PERIOD.CLOSE", "close:eos"),
        headers={"Authorization": f"Bearer {eos_token}"},
    )
    assert denied.status_code == 403


def test_migration_protects_close_and_capacity_as_append_only() -> None:
    migration = (
        ROOT / "database/nex-hr/migrations/2707_hr_attendance_period_close.sql"
    ).read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS hr_attendance_period_close" in migration
    assert "CREATE TABLE IF NOT EXISTS hr_monthly_attendance_capacity_snapshot" in migration
    assert "BEFORE UPDATE OR DELETE ON hr_attendance_period_close" in migration
    assert "BEFORE UPDATE OR DELETE ON hr_monthly_attendance_capacity_snapshot" in migration
    assert "UNIQUE (tenant_id, company_id, period_start, period_end, revision)" in migration


def test_reopened_period_withholds_historical_capacity_until_reclosed() -> None:
    service, _source, store = _service()
    service.close(_payload("HR.ATTENDANCE_PERIOD.CLOSE", "close:before-reopen"))
    query = {
        "tenant_id": "VO00", "company_id": "NURI", "employee_ref": EMPLOYEE,
        "period_start": START, "period_end": END,
    }
    assert store.get_capacity(**query) is not None
    service.reopen({
        **_payload("HR.ATTENDANCE_PERIOD.REOPEN", "reopen:correction"),
        "reason": "late evidence",
    })
    assert store.get_capacity(**query) is None
    latest = service.close(_payload("HR.ATTENDANCE_PERIOD.CLOSE", "close:corrected"))
    assert store.get_capacity(**query)["close_id"] == latest["close_id"]
