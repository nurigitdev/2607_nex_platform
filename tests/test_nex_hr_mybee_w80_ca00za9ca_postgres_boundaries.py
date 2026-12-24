"""Real PostgreSQL repository checks in generated schemas, not installed acceptance."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from types import SimpleNamespace

import pytest
from nex_hr import approval_effects as effects
from nex_hr import work_authority as work
from nex_hr.attendance_events import AttendanceEventError
from nex_hr.attendance_projection import SqlAlchemyAttendanceProjectionSource
from nex_hr.daily_attendance import DailyAttendanceError
from nex_hr.monthly_attendance import MonthlyAttendanceError
from nex_hr.verified_approval_effects import VerifiedHrApprovalEffectService
from sqlalchemy import text
from test_nex_hr_mybee_w80_ca00za3_work_authority import _assignment, _calendar, _policy
from test_nex_hr_mybee_w80_ca00za5_approval_effects import _leave, _payload
from test_nex_hr_mybee_w80_ca00za9_postgres import (
    DAY,
    NOW,
    _daily,
    _monthly,
    _period,
    _punch,
    _scenario,
    database,
)
from test_nex_hr_mybee_w80_ca00za9ca_effect_failures import approved_source

__all__ = ["approved_source", "database"]

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9_POSTGRES_SMOKE") != "1",
    reason="Actual HR PostgreSQL boundary hardening is opt-in",
)


def test_postgres_work_authority_conflict_rollback_replay_and_absent_lookup(database):
    _, sessions = database
    store = work.SqlAlchemyWorkAuthorityStore(sessions)
    service = work.WorkAuthorityService(store)
    calendar = service.release_calendar(_calendar())
    policy = service.release_policy(_policy())
    assigned = service.assign_schedule(_assignment(policy["policy_id"]))
    for operation, code in (
        (
            lambda: service.release_calendar(_calendar("duplicate-version")),
            "CALENDAR_REVISION_CONFLICT",
        ),
        (
            lambda: service.release_policy(_policy("duplicate-version")),
            "SCHEDULE_POLICY_REVISION_CONFLICT",
        ),
        (
            lambda: service.assign_schedule(
                _assignment(policy["policy_id"], "overlap")
            ),
            "SCHEDULE_ASSIGNMENT_OVERLAP",
        ),
        (
            lambda: service.assign_schedule(_assignment("missing", "missing")),
            "SCHEDULE_POLICY_NOT_FOUND",
        ),
    ):
        with pytest.raises(work.HrWorkAuthorityError) as conflict:
            operation()
        assert conflict.value.code == code
    assert service.release_calendar(_calendar())["release_id"] == calendar["release_id"]
    assert (
        service.assign_schedule(_assignment(policy["policy_id"]))["assignment_id"]
        == assigned["assignment_id"]
    )
    assert (
        store.resolve_calendar(
            calendar["tenant_id"], calendar["company_id"], date(2030, 1, 1)
        )
        is None
    )
    assert (
        store.resolve_schedule(
            calendar["tenant_id"],
            calendar["company_id"],
            "missing-employee",
            date(2027, 1, 1),
        )
        is None
    )
    bounded = service.assign_schedule(
        _assignment(
            policy["policy_id"],
            "bounded",
            employee_ref="another",
            effective_until="2027-12-31",
        )
    )
    assert (
        store.resolve_schedule(
            bounded["tenant_id"],
            bounded["company_id"],
            bounded["employee_ref"],
            date(2027, 3, 2),
        )["assignment"]["assignment_id"]
        == bounded["assignment_id"]
    )


def test_postgres_event_day_close_conflicts_preserve_original_rows(database):
    _, sessions = database
    scope, events, source_id, command = _scenario(sessions)
    _, first_event = _punch(events, source_id, scope["tenant_id"], "ACCESS_IN")
    _punch(events, source_id, scope["tenant_id"], "ACCESS_OUT")
    source = events.store.get_source(scope["tenant_id"], source_id)
    mapping = events.store.get_mapping_operation(
        # The mapping operation is an input-authored UUID; obtain only its key.
        _mapping_key(sessions, source_id)
    )
    for operation in (
        lambda: events.store.put_source(source),
        lambda: events.store.put_mapping(mapping),
        lambda: events.store.put_event(first_event),
    ):
        with pytest.raises(AttendanceEventError) as conflict:
            operation()
        assert conflict.value.status_code == 409
    day_service = _daily(sessions)
    day = day_service.reconcile(command)
    with pytest.raises(DailyAttendanceError) as conflict:
        day_service.store.put(day)
    assert conflict.value.code == "ATTENDANCE_DAY_CONFLICT"
    monthly = _monthly(sessions)
    closed = monthly.close(_period(scope, "HR.ATTENDANCE_PERIOD.CLOSE", "close"))
    with pytest.raises(MonthlyAttendanceError) as conflict:
        monthly.store.put_close(closed, closed["snapshots"])
    assert conflict.value.code == "ATTENDANCE_PERIOD_CONFLICT"
    assert (
        monthly.close(_period(scope, "HR.ATTENDANCE_PERIOD.CLOSE", "close"))["close_id"]
        == closed["close_id"]
    )
    assert day_service.reconcile(command)["day_revision_id"] == day["day_revision_id"]
    projected = SqlAlchemyAttendanceProjectionSource(sessions)
    rows, total = projected.period_closes(
        tenant_id=scope["tenant_id"], company_id=scope["company_id"], offset=0, limit=25
    )
    assert total == len(rows) == 1 and rows[0]["close_id"] == closed["close_id"]
    assert projected.leave_balances(**scope) == []
    assert monthly.source.collect(
        scope["tenant_id"], scope["company_id"], (), DAY, DAY
    ) == {"required_days": [], "day_revisions": []}


def _mapping_key(sessions, source_id):
    with sessions() as session:
        return session.scalar(
            text(
                "SELECT operation_id FROM hr_attendance_identity_mapping WHERE source_id=:source"
            ),
            {"source": source_id},
        )


def test_postgres_legacy_receipt_store_conflicts_remain_component_only(database):
    _, sessions = database
    store = effects.SqlAlchemyApprovalEffectStore(sessions)
    receipt = effects._receipt(
        _payload("component-credit", "HR.LEAVE.REQUEST", _leave("CREDIT", 480)), NOW
    )
    event = effects._leave_event(_leave("CREDIT", 480), receipt)
    store.put_leave_effect(receipt, event)
    with pytest.raises(effects.ApprovalEffectError) as conflict:
        store.put_leave_effect(receipt, event)
    assert conflict.value.code == "APPROVAL_EFFECT_CONFLICT"
    schedule_receipt = effects._receipt(
        _payload("component-schedule", "HR.FLEXIBLE_SCHEDULE.REQUEST", {}), NOW
    )
    store.put_schedule_effect(schedule_receipt, {"component_only": True})
    assert (
        store.get_receipt_operation("component-schedule")["effect_receipt_id"]
        == schedule_receipt["effect_receipt_id"]
    )
    assert (
        len(
            store.leave_events(
                receipt["tenant_id"],
                receipt["company_id"],
                receipt["employee_ref"],
                "ANNUAL_LEAVE",
            )
        )
        == 1
    )
    with sessions() as session:
        assert (
            session.scalar(
                text(
                    "SELECT count(*) FROM hr_approval_effect_receipt WHERE source_schema_version='eos.hr-approved-effect.v2'"
                )
            )
            == 0
        )


def test_postgres_verified_effect_lock_concurrent_replay_and_reconnect(
    database, approved_source, record_testsuite_property
):
    engine, sessions = database
    service = VerifiedHrApprovalEffectService(
        SimpleNamespace(resolve_effect=lambda _: approved_source),
        effects.SqlAlchemyApprovalEffectStore(sessions),
        work.SqlAlchemyWorkAuthorityStore(sessions),
        clock=lambda: NOW,
    )
    payload = approved_source.delivery.model_dump(mode="json")
    with ThreadPoolExecutor(max_workers=4) as pool:
        acknowledgements = list(pool.map(lambda _: service.apply(payload), range(8)))
    assert all(value == acknowledgements[0] for value in acknowledgements)
    engine.dispose()
    assert service.apply(payload) == acknowledgements[0]
    with sessions() as session:
        assert (
            session.scalar(text("SELECT count(*) FROM hr_approval_effect_receipt")) == 1
        )
        assert session.scalar(text("SELECT count(*) FROM hr_attendance_exception")) == 1
    record_testsuite_property("concurrent_deliveries", 8)
    record_testsuite_property("persisted_effects", 1)
