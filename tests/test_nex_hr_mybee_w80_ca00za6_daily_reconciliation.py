from __future__ import annotations

from copy import deepcopy
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from nex_runtime import issue_mock_service_token

from nex_hr.app import create_hr_app
from nex_hr.daily_attendance import (
    DAY_RECONCILE_SCOPE,
    DailyAttendanceError,
    DailyAttendanceService,
    InMemoryDailyEvidenceSource,
    InMemoryDayRevisionStore,
    SignedWorkforceReceiptResolver,
    StaticWorkforceAuthorityResolver,
    workforce_authority_hash,
)

ROOT = Path(__file__).resolve().parents[1]
DAY = date(2027, 3, 2)
KEY = ("VO00", "NURI", "employee:41063541", DAY)


def _evidence() -> dict:
    return {
        "calendar": {
            "release_id": "calendar:2027:1",
            "day_required_minutes": 480,
            "day_kind": "WORKDAY",
            "semantic_hash": "sha256:" + "1" * 64,
        },
        "schedule": {
            "assignment": {
                "assignment_id": "assignment:1",
                "semantic_hash": "sha256:" + "2" * 64,
            },
            "policy": {
                "policy_id": "policy:1",
                "timezone_name": "Asia/Seoul",
                "break_minutes": 60,
                "semantic_hash": "sha256:" + "3" * 64,
            },
        },
        "events": [
            {
                "event_id": "event:in",
                "event_type": "ACCESS_IN",
                "occurred_at": datetime(2027, 3, 2, 0, 0, tzinfo=UTC),
                "semantic_hash": "sha256:" + "4" * 64,
            },
            {
                "event_id": "event:out",
                "event_type": "ACCESS_OUT",
                "occurred_at": datetime(2027, 3, 2, 9, 0, tzinfo=UTC),
                "semantic_hash": "sha256:" + "5" * 64,
            },
        ],
        "leave_events": [],
        "exceptions": [],
    }


def _service(evidence: dict | None = None):
    source = InMemoryDailyEvidenceSource({KEY: evidence or _evidence()})
    store = InMemoryDayRevisionStore()
    workforce = StaticWorkforceAuthorityResolver(
        {
            KEY: {
                "active": True,
                "authority_hash": "sha256:" + "6" * 64,
                "organization_ref": "org:lab",
            }
        }
    )
    return DailyAttendanceService(source, store, workforce), source, store


def _command(operation_id: str = "reconcile:1") -> dict:
    return {
        "operation_id": operation_id,
        "tenant_id": KEY[0],
        "company_id": KEY[1],
        "employee_ref": KEY[2],
        "business_date": DAY.isoformat(),
    }


def test_onsite_day_is_deterministic_multidimensional_and_replayable() -> None:
    service, _source, store = _service()
    result = service.reconcile(_command())
    replay = service.reconcile(_command("reconcile:replay"))

    assert result["presence_class"] == "ONSITE"
    assert result["pay_class"] == "PAID_WORK"
    assert result["capacity_class"] == "PROJECT_CLAIMABLE"
    assert result["recognized_minutes"] == 480
    assert result["project_claimable_minutes"] == 480
    assert replay["day_revision_id"] == result["day_revision_id"]
    assert replay["replayed"] is True
    assert len(store.values) == 1


def test_no_event_is_absence_candidate_not_confirmed_absence() -> None:
    evidence = _evidence()
    evidence["events"] = []
    service, _source, _store = _service(evidence)
    result = service.reconcile(_command())

    assert result["presence_class"] == "NO_EVIDENCE"
    assert result["pay_class"] == "UNRESOLVED"
    assert result["review_state"] == "UNRESOLVED"
    assert result["unresolved_codes"] == ["ABSENCE_CANDIDATE"]
    assert "UNEXCUSED_ABSENCE" not in str(result)


def test_approved_leave_resolves_no_event_without_project_capacity() -> None:
    evidence = _evidence()
    evidence["events"] = []
    evidence["leave_events"] = [
        {
            "leave_event_id": "leave:1",
            "leave_class": "ANNUAL_LEAVE",
            "event_kind": "USE",
            "quantity_minutes": 480,
            "semantic_hash": "sha256:" + "7" * 64,
        }
    ]
    service, _source, _store = _service(evidence)
    result = service.reconcile(_command())
    assert result["pay_class"] == "PAID_LEAVE"
    assert result["capacity_class"] == "NON_PROJECT_PAID"
    assert result["project_claimable_minutes"] == 0
    assert result["non_project_paid_minutes"] == 480
    assert result["unresolved_codes"] == []


def test_late_evidence_creates_new_revision_without_rewriting_history() -> None:
    service, source, store = _service()
    first = service.reconcile(_command())
    corrected = deepcopy(_evidence())
    corrected["events"][1]["occurred_at"] = datetime(
        2027, 3, 2, 8, 0, tzinfo=UTC
    )
    corrected["events"][1]["semantic_hash"] = "sha256:" + "8" * 64
    source.values[KEY] = corrected
    second = service.reconcile(_command("reconcile:2"))

    assert second["revision"] == 2
    assert second["supersedes_revision_id"] == first["day_revision_id"]
    assert second["evidence_set_hash"] != first["evidence_set_hash"]
    assert len(store.values) == 2
    assert store.values[0]["recognized_minutes"] == 480


def test_workforce_receipt_is_scope_and_hash_bound() -> None:
    fields = {
        "tenant_id": KEY[0],
        "company_id": KEY[1],
        "employee_ref": KEY[2],
        "business_date": DAY.isoformat(),
        "active": True,
        "organization_ref": "org:lab",
        "authority_revision": 3,
    }
    receipt = {**fields, "authority_hash": workforce_authority_hash(fields)}
    resolved = SignedWorkforceReceiptResolver().resolve(*KEY, receipt)
    assert resolved["authority_hash"] == receipt["authority_hash"]

    tampered = {**receipt, "organization_ref": "org:other"}
    with pytest.raises(DailyAttendanceError) as mismatch:
        SignedWorkforceReceiptResolver().resolve(*KEY, tampered)
    assert mismatch.value.code == "WORKFORCE_RECEIPT_HASH_MISMATCH"


def test_signed_reconciliation_api_allows_only_eos() -> None:
    evidence = _evidence()
    source = InMemoryDailyEvidenceSource({KEY: evidence})
    store = InMemoryDayRevisionStore()
    fields = {
        "tenant_id": KEY[0],
        "company_id": KEY[1],
        "employee_ref": KEY[2],
        "business_date": DAY.isoformat(),
        "active": True,
        "organization_ref": "org:lab",
        "authority_revision": 1,
    }
    app = create_hr_app(environ={})
    app.state.hr_component_compatibility_enabled = True
    app.state.hr_daily_attendance_service = DailyAttendanceService(
        source, store, SignedWorkforceReceiptResolver()
    )
    client = TestClient(app)
    token = issue_mock_service_token(
        service_id="nex-eos",
        audience="nex-hr",
        scopes=("service:call", DAY_RECONCILE_SCOPE),
    ).access_token
    accepted = client.post(
        "/internal/v1/attendance-days:reconcile",
        json={
            **_command(),
            "workforce_receipt": {
                **fields,
                "authority_hash": workforce_authority_hash(fields),
            },
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert accepted.status_code == 200


def test_migration_keeps_day_revisions_append_only_and_evidence_unique() -> None:
    migration = (
        ROOT / "database/nex-hr/migrations/2706_hr_attendance_day_revision.sql"
    ).read_text(encoding="utf-8")
    assert "UNIQUE (tenant_id, company_id, employee_ref, business_date, evidence_set_hash)" in migration
    assert "BEFORE UPDATE OR DELETE ON hr_attendance_day_revision" in migration
    assert "UNEXCUSED_ABSENCE" not in migration
