from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from nex_runtime import issue_mock_service_token

from nex_hr.app import create_hr_app
from nex_hr.work_authority import (
    CALENDAR_READ_SCOPE,
    CALENDAR_WRITE_SCOPE,
    SCHEDULE_READ_SCOPE,
    SCHEDULE_WRITE_SCOPE,
    HrWorkAuthorityError,
    InMemoryWorkAuthorityStore,
    WorkAuthorityService,
)

ROOT = Path(__file__).resolve().parents[1]


def _calendar(operation_id: str = "calendar-op-1") -> dict:
    return {
        "operation_id": operation_id,
        "tenant_id": "VO00",
        "company_id": "NURI",
        "timezone_name": "Asia/Seoul",
        "calendar_year": 2027,
        "revision": 1,
        "effective_from": "2027-01-01",
        "effective_until": "2027-12-31",
        "approval_proof_ref": "approval:calendar:2027:1",
        "policy_hash": "sha256:" + "1" * 64,
        "days": [
            {
                "calendar_date": "2027-01-01",
                "day_kind": "PUBLIC_HOLIDAY",
                "required_minutes": 0,
                "label": "New year",
            },
            {
                "calendar_date": "2027-01-04",
                "day_kind": "WORKDAY",
                "required_minutes": 480,
            },
        ],
    }


def _policy(operation_id: str = "policy-op-1", **changes) -> dict:
    value = {
        "operation_id": operation_id,
        "tenant_id": "VO00",
        "company_id": "NURI",
        "policy_code": "FLEX-0900",
        "revision": 1,
        "schedule_kind": "FLEXIBLE",
        "timezone_name": "Asia/Seoul",
        "required_minutes": 480,
        "start_time": "09:00",
        "end_time": "18:00",
        "core_start": "10:00",
        "core_end": "16:00",
        "break_minutes": 60,
        "overnight_rule": "START_DATE",
        "effective_from": "2027-01-01",
        "approval_proof_ref": "approval:schedule:1",
    }
    value.update(changes)
    return value


def _assignment(policy_id: str, operation_id: str = "assignment-op-1", **changes) -> dict:
    value = {
        "operation_id": operation_id,
        "tenant_id": "VO00",
        "company_id": "NURI",
        "employee_ref": "employee:41063541",
        "policy_id": policy_id,
        "effective_from": "2027-01-01",
        "effective_until": "2027-06-30",
        "source_approval_ref": "approval:flex:employee:1",
    }
    value.update(changes)
    return value


def test_calendar_release_is_versioned_hash_bound_and_exactly_replayable() -> None:
    service = WorkAuthorityService(InMemoryWorkAuthorityStore())

    created = service.release_calendar(_calendar())
    replayed = service.release_calendar(_calendar())
    resolved = service.get_calendar(
        tenant_id="VO00", company_id="NURI", on_date="2027-01-04"
    )

    assert created["replayed"] is False
    assert replayed["replayed"] is True
    assert replayed["release_id"] == created["release_id"]
    assert resolved["semantic_hash"] == created["semantic_hash"]
    assert len(resolved["days"]) == 2


def test_calendar_rejects_changed_replay_invalid_day_and_unknown_timezone() -> None:
    service = WorkAuthorityService(InMemoryWorkAuthorityStore())
    service.release_calendar(_calendar())
    changed = _calendar()
    changed["days"][1]["required_minutes"] = 420

    with pytest.raises(HrWorkAuthorityError, match="different semantics") as replay:
        service.release_calendar(changed)
    assert replay.value.code == "CALENDAR_OPERATION_CONFLICT"

    invalid = _calendar("calendar-op-2")
    invalid["days"][0]["required_minutes"] = 60
    with pytest.raises(HrWorkAuthorityError) as day:
        service.release_calendar(invalid)
    assert day.value.code == "CALENDAR_DAY_MINUTES_INVALID"

    timezone = _calendar("calendar-op-3")
    timezone["timezone_name"] = "Mars/Olympus"
    with pytest.raises(HrWorkAuthorityError) as zone:
        service.release_calendar(timezone)
    assert zone.value.code == "HR_TIMEZONE_INVALID"


def test_schedule_policy_assignment_overlap_and_missing_default_fail_closed() -> None:
    service = WorkAuthorityService(InMemoryWorkAuthorityStore())
    policy = service.release_policy(_policy())
    assignment = service.assign_schedule(_assignment(policy["policy_id"]))

    resolved = service.get_schedule(
        tenant_id="VO00",
        company_id="NURI",
        employee_ref="employee:41063541",
        on_date="2027-03-15",
    )
    assert assignment["replayed"] is False
    assert resolved["policy"]["schedule_kind"] == "FLEXIBLE"
    assert resolved["policy"]["start_minute"] == 540

    with pytest.raises(HrWorkAuthorityError) as overlap:
        service.assign_schedule(
            _assignment(
                policy["policy_id"],
                "assignment-op-2",
                effective_from="2027-06-01",
                effective_until="2027-12-31",
            )
        )
    assert overlap.value.code == "SCHEDULE_ASSIGNMENT_OVERLAP"

    with pytest.raises(HrWorkAuthorityError) as absent:
        service.get_schedule(
            tenant_id="VO00",
            company_id="NURI",
            employee_ref="employee:unknown",
            on_date="2027-03-15",
        )
    assert absent.value.code == "SCHEDULE_NOT_FOUND"


def test_shift_policy_preserves_overnight_business_date_rule() -> None:
    service = WorkAuthorityService(InMemoryWorkAuthorityStore())
    policy = service.release_policy(
        _policy(
            "policy-op-night",
            policy_code="SHIFT-2200",
            schedule_kind="SHIFT",
            start_time="22:00",
            end_time="06:00",
            core_start=None,
            core_end=None,
            overnight_rule="END_DATE",
        )
    )
    assert policy["start_minute"] == 1320
    assert policy["end_minute"] == 360
    assert policy["overnight_rule"] == "END_DATE"


def test_signed_api_enforces_scope_caller_and_product_service() -> None:
    app = create_hr_app(environ={})
    # Legacy authority strings are component inputs, never installed setup.
    app.state.hr_component_compatibility_enabled = True
    app.state.hr_work_authority_service = WorkAuthorityService(
        InMemoryWorkAuthorityStore()
    )
    client = TestClient(app)
    write = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-hr",
        scopes=("service:call", CALENDAR_WRITE_SCOPE),
    ).access_token
    response = client.post(
        "/internal/v1/work-calendars/releases",
        json=_calendar(),
        headers={"Authorization": f"Bearer {write}"},
    )
    assert response.status_code == 200

    read = issue_mock_service_token(
        service_id="nex-wc",
        audience="nex-hr",
        scopes=("service:call", CALENDAR_READ_SCOPE),
    ).access_token
    resolved = client.get(
        "/internal/v1/work-calendars/effective",
        params={"tenant_id": "VO00", "company_id": "NURI", "on_date": "2027-01-04"},
        headers={"Authorization": f"Bearer {read}"},
    )
    assert resolved.status_code == 200

    wrong_caller = issue_mock_service_token(
        service_id="nex-ag",
        audience="nex-hr",
        scopes=("service:call", CALENDAR_WRITE_SCOPE),
    ).access_token
    denied = client.post(
        "/internal/v1/work-calendars/releases",
        json=_calendar("calendar-op-denied"),
        headers={"Authorization": f"Bearer {wrong_caller}"},
    )
    assert denied.status_code == 403


def test_migration_protects_released_authorities_at_database_level() -> None:
    migration = (
        ROOT / "database/nex-hr/migrations/2703_hr_work_calendar_schedule.sql"
    ).read_text(encoding="utf-8")
    assert "hr_reject_schedule_assignment_overlap" in migration
    assert migration.count("hr_reject_immutable_record_change()") >= 5
    assert "BEFORE UPDATE OR DELETE ON hr_work_calendar_release" in migration
    assert "BEFORE UPDATE OR DELETE ON hr_employee_schedule_assignment" in migration
