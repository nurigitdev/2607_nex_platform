from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from nex_hr.app import create_hr_app
from nex_hr.approval_effects import (
    APPROVAL_EFFECT_WRITE_SCOPE,
    ApprovalEffectError,
    ApprovalEffectService,
    InMemoryApprovalEffectStore,
    approval_authority_hash,
)
from nex_hr.work_authority import InMemoryWorkAuthorityStore, WorkAuthorityService
from nex_runtime import issue_mock_service_token

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2027, 1, 2, 0, 0, tzinfo=UTC)


def _services():
    authority = WorkAuthorityService(InMemoryWorkAuthorityStore())
    effects = InMemoryApprovalEffectStore()
    return ApprovalEffectService(effects, authority, clock=lambda: NOW), effects, authority


def _payload(operation_id: str, canonical_operation_id: str, effect: dict) -> dict:
    receipt = {
        "tenant_id": "VO00",
        "company_id": "NURI",
        "employee_ref": "employee:41063541",
        "canonical_operation_id": canonical_operation_id,
        "approval_case_ref": f"approval:{operation_id}",
        "approval_revision": 1,
        "decision": "APPROVED",
        "approver_ref": "employee:41063125",
        "decided_at": "2027-01-01T15:00:00+09:00",
    }
    return {
        "operation_id": operation_id,
        "tenant_id": receipt["tenant_id"],
        "company_id": receipt["company_id"],
        "employee_ref": receipt["employee_ref"],
        "canonical_operation_id": canonical_operation_id,
        "approval_receipt": {
            **{key: receipt[key] for key in (
                "approval_case_ref",
                "approval_revision",
                "decision",
                "approver_ref",
                "decided_at",
            )},
            "authority_hash": approval_authority_hash(receipt),
        },
        "effect": effect,
    }


def _leave(kind: str, quantity: int, **changes) -> dict:
    value = {
        "event_kind": kind,
        "leave_class": "ANNUAL_LEAVE",
        "quantity_minutes": quantity,
        "effective_date": "2027-01-02",
    }
    value.update(changes)
    return value


def test_leave_credit_reservation_usage_and_release_conserve_balance() -> None:
    service, _store, _authority = _services()
    service.apply(_payload("leave-credit", "HR.LEAVE.REQUEST", _leave("CREDIT", 4800)))
    service.apply(_payload("leave-reserve", "HR.LEAVE.REQUEST", _leave("RESERVE", 480)))
    reserved = service.get_leave_balance(
        tenant_id="VO00",
        company_id="NURI",
        employee_ref="employee:41063541",
        leave_class="ANNUAL_LEAVE",
    )
    assert reserved == {
        "leave_class": "ANNUAL_LEAVE",
        "available_minutes": 4800,
        "reserved_minutes": 480,
        "usable_minutes": 4320,
        "event_count": 2,
    }

    service.apply(
        _payload(
            "leave-use",
            "HR.LEAVE.REQUEST",
            _leave("USE", 480, prior_event_ref="leave-reserve"),
        )
    )
    used = service.get_leave_balance(
        tenant_id="VO00",
        company_id="NURI",
        employee_ref="employee:41063541",
        leave_class="ANNUAL_LEAVE",
    )
    assert used["available_minutes"] == 4320
    assert used["reserved_minutes"] == 0


def test_leave_over_reservation_fails_closed_and_exact_replay_is_stable() -> None:
    service, store, _authority = _services()
    payload = _payload("leave-credit", "HR.LEAVE.REQUEST", _leave("CREDIT", 480))
    created = service.apply(payload)
    replayed = service.apply(payload)
    assert replayed["effect_receipt_id"] == created["effect_receipt_id"]
    assert replayed["replayed"] is True

    with pytest.raises(ApprovalEffectError) as insufficient:
        service.apply(
            _payload("leave-reserve", "HR.LEAVE.REQUEST", _leave("RESERVE", 960))
        )
    assert insufficient.value.code == "LEAVE_BALANCE_INSUFFICIENT"
    assert len(store.leave) == 1


def test_direct_attendance_and_adjustment_materialize_typed_exceptions() -> None:
    service, store, _authority = _services()
    direct = service.apply(
        _payload(
            "direct-1",
            "HR.DIRECT_ATTENDANCE.REQUEST",
            {
                "exception_kind": "DIRECT_TO_SITE",
                "effective_from": "2027-01-03T09:00:00+09:00",
                "effective_until": "2027-01-03T18:00:00+09:00",
                "recognized_minutes": 480,
            },
        )
    )
    correction = service.apply(
        _payload(
            "adjust-1",
            "HR.ATTENDANCE.ADJUST",
            {
                "exception_kind": "MISSING_OUT",
                "effective_from": "2027-01-04T18:00:00+09:00",
                "effective_until": "2027-01-04T18:01:00+09:00",
            },
        )
    )
    assert direct["attendance_exception"]["recognized_minutes"] == 480
    assert correction["attendance_exception"]["exception_kind"] == "MISSING_OUT"
    assert len(store.exceptions) == 2


def test_flexible_schedule_approval_reuses_schedule_assignment_authority() -> None:
    service, store, authority = _services()
    policy = authority.release_policy(
        {
            "operation_id": "policy-1",
            "tenant_id": "VO00",
            "company_id": "NURI",
            "policy_code": "FLEX-1000",
            "revision": 1,
            "schedule_kind": "FLEXIBLE",
            "timezone_name": "Asia/Seoul",
            "required_minutes": 480,
            "start_time": "10:00",
            "end_time": "19:00",
            "core_start": "11:00",
            "core_end": "16:00",
            "break_minutes": 60,
            "effective_from": "2027-01-01",
            "approval_proof_ref": "approval:policy:1",
        }
    )
    result = service.apply(
        _payload(
            "flex-1",
            "HR.FLEXIBLE_SCHEDULE.REQUEST",
            {
                "policy_id": policy["policy_id"],
                "effective_from": "2027-02-01",
                "effective_until": "2027-12-31",
            },
        )
    )
    assert result["schedule_assignment"]["source_approval_ref"] == "approval:flex-1"
    assert len(store.schedule_effects) == 1


def test_rejected_or_tampered_receipt_never_materializes_effect() -> None:
    service, store, _authority = _services()
    tampered = _payload("leave-tamper", "HR.LEAVE.REQUEST", _leave("CREDIT", 480))
    tampered["approval_receipt"]["approver_ref"] = "employee:other"
    with pytest.raises(ApprovalEffectError) as mismatch:
        service.apply(tampered)
    assert mismatch.value.code == "APPROVAL_RECEIPT_HASH_MISMATCH"

    rejected = _payload("leave-rejected", "HR.LEAVE.REQUEST", _leave("CREDIT", 480))
    rejected["approval_receipt"]["decision"] = "REJECTED"
    with pytest.raises(ApprovalEffectError):
        service.apply(rejected)
    assert not store.leave


def test_migration_preserves_approval_receipt_leave_and_exception_history() -> None:
    migration = (
        ROOT / "database/nex-hr/migrations/2705_hr_leave_exception_effect.sql"
    ).read_text(encoding="utf-8")
    assert "HR.FLEXIBLE_SCHEDULE.REQUEST" in migration
    assert "BEFORE UPDATE OR DELETE ON hr_leave_balance_event" in migration
    assert "BEFORE UPDATE OR DELETE ON hr_attendance_exception" in migration


def test_signed_effect_api_accepts_only_eos_or_wc_authority() -> None:
    service, _store, _authority = _services()
    app = create_hr_app(environ={})
    app.state.hr_approval_effect_service = service
    app.state.hr_component_compatibility_enabled = True
    client = TestClient(app)
    token = issue_mock_service_token(
        service_id="nex-eos",
        audience="nex-hr",
        scopes=("service:call", APPROVAL_EFFECT_WRITE_SCOPE),
    ).access_token
    accepted = client.post(
        "/internal/v1/approval-effects",
        json=_payload("api-credit", "HR.LEAVE.REQUEST", _leave("CREDIT", 480)),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert accepted.status_code == 200

    denied_token = issue_mock_service_token(
        service_id="nex-ag",
        audience="nex-hr",
        scopes=("service:call", APPROVAL_EFFECT_WRITE_SCOPE),
    ).access_token
    denied = client.post(
        "/internal/v1/approval-effects",
        json=_payload("api-denied", "HR.LEAVE.REQUEST", _leave("CREDIT", 480)),
        headers={"Authorization": f"Bearer {denied_token}"},
    )
    assert denied.status_code == 403
