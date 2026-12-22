from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from nex_runtime import issue_mock_service_token

from nex_hr.app import create_hr_app
from nex_hr.attendance_events import (
    ATTENDANCE_EVENT_INGEST_SCOPE,
    ATTENDANCE_SOURCE_WRITE_SCOPE,
    AttendanceEventError,
    AttendanceEventService,
    InMemoryAttendanceEventStore,
)

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2027, 3, 2, 0, 0, tzinfo=UTC)


def _service() -> tuple[AttendanceEventService, InMemoryAttendanceEventStore, str]:
    store = InMemoryAttendanceEventStore()
    service = AttendanceEventService(store, clock=lambda: NOW)
    source = service.register_source(
        {
            "operation_id": "source-op-1",
            "tenant_id": "VO00",
            "company_id": "NURI",
            "source_system": "HQ_ACCESS_GATEWAY",
            "caller_service_id": "nex-hr-attendance-collector",
            "site_ref": "site:hq",
            "timezone_name": "Asia/Seoul",
            "authority_ref": "authority:hr-source:1",
        }
    )
    service.map_identity(
        {
            "operation_id": "mapping-op-1",
            "tenant_id": "VO00",
            "company_id": "NURI",
            "source_id": source["source_id"],
            "external_subject_ref": "badge:41063541",
            "employee_ref": "employee:41063541",
            "effective_from": "2027-01-01T00:00:00+09:00",
            "authority_ref": "authority:employee-map:1",
        }
    )
    return service, store, source["source_id"]


def _event(source_id: str, event_id: str, occurred_at: str, **changes) -> dict:
    value = {
        "tenant_id": "VO00",
        "source_id": source_id,
        "source_event_id": event_id,
        "external_subject_ref": "badge:41063541",
        "event_type": "ACCESS_IN",
        "occurred_at": occurred_at,
        "source_digest": "sha256:" + "2" * 64,
    }
    value.update(changes)
    return value


def test_event_ingestion_supports_exact_replay_late_and_out_of_order() -> None:
    service, store, source_id = _service()
    first = service.ingest(
        _event(source_id, "evt-2", "2027-03-01T09:00:00+09:00"),
        caller_service_id="nex-hr-attendance-collector",
    )
    replay = service.ingest(
        _event(source_id, "evt-2", "2027-03-01T09:00:00+09:00"),
        caller_service_id="nex-hr-attendance-collector",
    )
    older = service.ingest(
        _event(source_id, "evt-1", "2027-02-27T18:00:00+09:00"),
        caller_service_id="nex-hr-attendance-collector",
    )

    assert first["admission_state"] == "ADMITTED"
    assert replay["replayed"] is True
    assert older["is_late"] is True
    assert older["is_out_of_order"] is True
    assert len(store.events) == 2


def test_unknown_employee_wrong_caller_and_future_time_are_quarantined() -> None:
    service, store, source_id = _service()
    unknown = service.ingest(
        _event(
            source_id,
            "evt-unknown",
            "2027-03-01T09:00:00+09:00",
            external_subject_ref="badge:unknown",
        ),
        caller_service_id="nex-hr-attendance-collector",
    )
    caller = service.ingest(
        _event(source_id, "evt-caller", "2027-03-01T09:00:00+09:00"),
        caller_service_id="another-gateway",
    )
    future = service.ingest(
        _event(source_id, "evt-future", "2027-03-02T09:00:00+00:00"),
        caller_service_id="nex-hr-attendance-collector",
    )

    assert [unknown["reason_code"], caller["reason_code"], future["reason_code"]] == [
        "EMPLOYEE_MAPPING_NOT_FOUND",
        "SOURCE_CALLER_MISMATCH",
        "EVENT_TIME_IN_FUTURE",
    ]
    assert not store.events
    assert len(store.quarantine) == 3


def test_changed_duplicate_is_rejected_and_audited_without_mutation() -> None:
    service, store, source_id = _service()
    service.ingest(
        _event(source_id, "evt-conflict", "2027-03-01T09:00:00+09:00"),
        caller_service_id="nex-hr-attendance-collector",
    )
    changed = _event(
        source_id,
        "evt-conflict",
        "2027-03-01T09:00:00+09:00",
        event_type="ACCESS_OUT",
    )
    with pytest.raises(AttendanceEventError) as conflict:
        service.ingest(
            changed, caller_service_id="nex-hr-attendance-collector"
        )
    assert conflict.value.code == "EVENT_SEMANTIC_REPLAY_CONFLICT"
    assert len(store.events) == 1
    assert store.quarantine[-1]["existing_event_id"] == store.events[0]["event_id"]


def test_restricted_projection_excludes_source_digest_and_external_identity() -> None:
    service, _store, source_id = _service()
    service.ingest(
        _event(source_id, "evt-read", "2027-03-01T09:00:00+09:00"),
        caller_service_id="nex-hr-attendance-collector",
    )
    rows = service.list_employee_events(
        tenant_id="VO00",
        employee_ref="employee:41063541",
        start_at="2027-03-01T00:00:00+09:00",
        end_at="2027-03-02T00:00:00+09:00",
    )
    assert len(rows) == 1
    assert "source_digest" not in rows[0]
    assert "external_subject_ref" not in rows[0]


def test_signed_push_requires_bound_caller_and_scope() -> None:
    service, _store, source_id = _service()
    app = create_hr_app(environ={})
    app.state.hr_attendance_event_service = service
    client = TestClient(app)
    token = issue_mock_service_token(
        service_id="nex-hr-attendance-collector",
        audience="nex-hr",
        scopes=("service:call", ATTENDANCE_EVENT_INGEST_SCOPE),
    ).access_token
    admitted = client.post(
        "/internal/v1/attendance-events",
        json=_event(source_id, "evt-api", "2027-03-01T09:00:00+09:00"),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert admitted.status_code == 200

    missing_scope = issue_mock_service_token(
        service_id="nex-hr-attendance-collector",
        audience="nex-hr",
        scopes=("service:call", ATTENDANCE_SOURCE_WRITE_SCOPE),
    ).access_token
    denied = client.post(
        "/internal/v1/attendance-events",
        json=_event(source_id, "evt-denied", "2027-03-01T09:00:00+09:00"),
        headers={"Authorization": f"Bearer {missing_scope}"},
    )
    assert denied.status_code == 403


def test_migration_makes_source_event_and_quarantine_append_only() -> None:
    text = (
        ROOT
        / "database/nex-hr/migrations/2704_hr_attendance_event_admission.sql"
    ).read_text(encoding="utf-8")
    assert "UNIQUE (tenant_id, source_id, source_event_id)" in text
    assert "BEFORE UPDATE OR DELETE ON hr_attendance_event" in text
    assert "BEFORE UPDATE OR DELETE ON hr_attendance_event_quarantine" in text
