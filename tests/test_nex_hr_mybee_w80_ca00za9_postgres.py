"""Real PostgreSQL component checks; synthetic receipts are NOT OA/WC E2E proof."""

from __future__ import annotations

import os
import subprocess
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from nex_hr.approval_effects import (
    ApprovalEffectError,
    ApprovalEffectService,
    SqlAlchemyApprovalEffectStore,
    approval_authority_hash,
)
from nex_hr.attendance_events import (
    AttendanceEventService,
    SqlAlchemyAttendanceEventStore,
)
from nex_hr.attendance_projection import SqlAlchemyAttendanceProjectionSource
from nex_hr.daily_attendance import (
    DailyAttendanceService,
    SignedWorkforceReceiptResolver,
    SqlAlchemyDailyEvidenceSource,
    SqlAlchemyDayRevisionStore,
    workforce_authority_hash,
)
from nex_hr.monthly_attendance import (
    MonthlyAttendanceService,
    SqlAlchemyMonthlyAttendanceEvidenceSource,
    SqlAlchemyMonthlyAttendanceStore,
    period_authority_hash,
    roster_authority_hash,
)
from nex_hr.work_authority import SqlAlchemyWorkAuthorityStore, WorkAuthorityService
from nex_runtime import psycopg_database_url
from nex_runtime.postgres_targets import resolve_postgres_test_targets
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

ENABLED = os.getenv("NEX_MYBEE_W80_CA00ZA9_POSTGRES_SMOKE") == "1"
pytestmark = pytest.mark.skipif(
    not ENABLED, reason="Protected NeX-HR PostgreSQL gate is opt-in"
)
DAY = date(2026, 11, 2)
NOW = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.fixture
def database():
    target = resolve_postgres_test_targets(os.environ, service_ids=("nex-hr",))[0]
    dsn = psycopg_database_url(target.database_url)
    schema = "w80_za9_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as connection:
        assert connection.execute(
            "SELECT current_database(),current_user"
        ).fetchone() == ("nex_hr_test", "nex_hr_user")
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    engine = None
    try:
        scoped = (
            make_url(target.database_url)
            .update_query_dict({"options": f"-csearch_path={schema}"})
            .render_as_string(hide_password=False)
        )
        first = run_service_migrations("nex-hr", database_url=scoped, profile="test")
        second = run_service_migrations("nex-hr", database_url=scoped, profile="test")
        assert first.applied == second.skipped
        assert not second.applied
        engine = create_engine(make_url(scoped).set(drivername="postgresql+psycopg"))
        yield engine, sessionmaker(engine, expire_on_commit=False)
    finally:
        if engine is not None:
            engine.dispose()
        with psycopg.connect(dsn, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )
            assert not connection.execute(
                "SELECT 1 FROM information_schema.schemata WHERE schema_name=%s",
                (schema,),
            ).fetchone()


def _scenario(sessions):
    tenant = "test-" + uuid4().hex[:12]
    scope = {
        "tenant_id": tenant,
        "company_id": "legal-entity",
        "employee_ref": "employee-1",
    }
    authority = WorkAuthorityService(SqlAlchemyWorkAuthorityStore(sessions))
    authority.release_calendar(
        {
            "operation_id": uuid4().hex,
            "tenant_id": tenant,
            "company_id": scope["company_id"],
            "timezone_name": "Asia/Seoul",
            "calendar_year": 2026,
            "revision": 1,
            "effective_from": "2026-01-01",
            "effective_until": "2026-12-31",
            "approval_proof_ref": "component-input:calendar-approval",
            "policy_hash": "sha256:" + "1" * 64,
            "days": [
                {
                    "calendar_date": DAY.isoformat(),
                    "day_kind": "WORKDAY",
                    "required_minutes": 480,
                }
            ],
        }
    )
    policy = authority.release_policy(
        {
            "operation_id": uuid4().hex,
            "tenant_id": tenant,
            "company_id": scope["company_id"],
            "policy_code": "STANDARD",
            "revision": 1,
            "schedule_kind": "STANDARD",
            "timezone_name": "Asia/Seoul",
            "required_minutes": 480,
            "start_time": "09:00",
            "end_time": "18:00",
            "break_minutes": 60,
            "overnight_rule": "START_DATE",
            "effective_from": "2026-01-01",
            "approval_proof_ref": "component-input:schedule-approval",
        }
    )
    authority.assign_schedule(
        {
            **scope,
            "operation_id": uuid4().hex,
            "policy_id": policy["policy_id"],
            "effective_from": "2026-01-01",
            "source_approval_ref": "component-input:assignment",
        }
    )
    events = AttendanceEventService(
        SqlAlchemyAttendanceEventStore(sessions), clock=lambda: NOW
    )
    source = events.register_source(
        {
            "operation_id": uuid4().hex,
            "tenant_id": tenant,
            "company_id": scope["company_id"],
            "source_system": "TEST_DEVICE",
            "caller_service_id": "nex-hr-attendance-collector",
            "site_ref": "site:one",
            "timezone_name": "Asia/Seoul",
            "authority_ref": "component-input:source",
        }
    )
    events.map_identity(
        {
            **scope,
            "operation_id": uuid4().hex,
            "source_id": source["source_id"],
            "external_subject_ref": "badge:one",
            "effective_from": "2026-01-01T00:00:00+09:00",
            "authority_ref": "component-input:identity",
        }
    )
    workforce = {
        **scope,
        "business_date": DAY.isoformat(),
        "active": True,
        "organization_ref": "org:one",
        "authority_revision": 1,
    }
    workforce["authority_hash"] = workforce_authority_hash(workforce)
    command = {
        **scope,
        "operation_id": uuid4().hex,
        "business_date": DAY.isoformat(),
        "workforce_receipt": workforce,
    }
    return scope, events, source["source_id"], command


def _punch(events, source_id, tenant, event_type):
    hour = "09" if event_type == "ACCESS_IN" else "18"
    payload = {
        "tenant_id": tenant,
        "source_id": source_id,
        "source_event_id": event_type,
        "external_subject_ref": "badge:one",
        "event_type": event_type,
        "occurred_at": f"2026-11-02T{hour}:00:00+09:00",
        "source_digest": "sha256:" + "2" * 64,
    }
    return payload, events.ingest(
        payload, caller_service_id="nex-hr-attendance-collector"
    )


def _daily(sessions):
    return DailyAttendanceService(
        SqlAlchemyDailyEvidenceSource(sessions),
        SqlAlchemyDayRevisionStore(sessions),
        SignedWorkforceReceiptResolver(),
        clock=lambda: NOW,
    )


def _monthly(sessions):
    return MonthlyAttendanceService(
        SqlAlchemyMonthlyAttendanceEvidenceSource(sessions),
        SqlAlchemyMonthlyAttendanceStore(sessions),
        clock=lambda: NOW,
    )


def _period(scope, action, operation_id):
    authority = {
        "tenant_id": scope["tenant_id"],
        "company_id": scope["company_id"],
        "canonical_operation_id": action,
        "actor_ref": "hr-operator",
        "active": True,
        "authority_revision": 1,
        "issued_at": (NOW - timedelta(minutes=1)).isoformat(),
        "expires_at": (NOW + timedelta(minutes=10)).isoformat(),
        "permitted_employee_refs": [scope["employee_ref"]],
    }
    authority["authority_hash"] = period_authority_hash(authority)
    roster = {
        "tenant_id": scope["tenant_id"],
        "company_id": scope["company_id"],
        "period_start": "2026-11-01",
        "period_end": "2026-11-30",
        "employee_refs": [scope["employee_ref"]],
        "authority_revision": 1,
    }
    roster["roster_hash"] = roster_authority_hash(roster)
    return {
        **roster,
        "operation_id": operation_id,
        "authority_receipt": authority,
        "roster_receipt": roster,
        "policy_hash": "sha256:" + "3" * 64,
    }


def test_postgres_commit_reconnect_replay_and_cross_tenant(database):
    engine, sessions = database
    scope, events, source, command = _scenario(sessions)
    payload, first = _punch(events, source, scope["tenant_id"], "ACCESS_IN")
    _punch(events, source, scope["tenant_id"], "ACCESS_OUT")
    day = _daily(sessions).reconcile(command)
    assert day["project_claimable_minutes"] == 480
    engine.dispose()
    restarted_events = AttendanceEventService(
        SqlAlchemyAttendanceEventStore(sessions), clock=lambda: NOW
    )
    assert (
        restarted_events.ingest(
            payload, caller_service_id="nex-hr-attendance-collector"
        )["event_id"]
        == first["event_id"]
    )
    replay = _daily(sessions).reconcile(command)
    assert replay["replayed"] is True
    assert replay["day_revision_id"] == day["day_revision_id"]
    projection = SqlAlchemyAttendanceProjectionSource(sessions)
    rows, total = projection.self_days(
        **scope, period_start=DAY, period_end=DAY, limit=25, offset=0
    )
    assert total == len(rows) == 1
    rows, total = projection.self_days(
        **{**scope, "tenant_id": "another-tenant"},
        period_start=DAY,
        period_end=DAY,
        limit=25,
        offset=0,
    )
    assert total == 0 and not rows


def test_review_queue_uses_latest_revision_before_filtering_unresolved(database):
    _engine, sessions = database
    scope, events, source, command = _scenario(sessions)
    _punch(events, source, scope["tenant_id"], "ACCESS_IN")
    unresolved = _daily(sessions).reconcile(command)
    assert unresolved["review_state"] == "UNRESOLVED"
    _punch(events, source, scope["tenant_id"], "ACCESS_OUT")
    resolved = _daily(sessions).reconcile({**command, "operation_id": uuid4().hex})
    assert resolved["revision"] == 2
    rows, total = SqlAlchemyAttendanceProjectionSource(sessions).unresolved_days(
        tenant_id=scope["tenant_id"],
        company_id=scope["company_id"],
        period_start=DAY,
        period_end=DAY,
        limit=25,
        offset=0,
    )
    assert total == 0 and rows == []


def test_period_close_replay_reconnect_and_reopen_invalidates_capacity(database):
    engine, sessions = database
    scope, events, source, command = _scenario(sessions)
    _punch(events, source, scope["tenant_id"], "ACCESS_IN")
    _punch(events, source, scope["tenant_id"], "ACCESS_OUT")
    _daily(sessions).reconcile(command)
    close_command = _period(scope, "HR.ATTENDANCE_PERIOD.CLOSE", uuid4().hex)
    first = _monthly(sessions).close(close_command)
    assert first["snapshots"][0]["project_claimable_minutes"] == 480
    engine.dispose()
    assert _monthly(sessions).close(close_command)["close_id"] == first["close_id"]
    reopen_command = _period(scope, "HR.ATTENDANCE_PERIOD.REOPEN", uuid4().hex)
    _monthly(sessions).reopen({**reopen_command, "reason": "late evidence correction"})
    current = SqlAlchemyMonthlyAttendanceStore(sessions).get_capacity(
        **scope, period_start=date(2026, 11, 1), period_end=date(2026, 11, 30)
    )
    assert current is None, (
        "A reopened period must not publish its older CLOSED capacity"
    )


def test_database_rejects_update_and_delete_without_disabling_triggers(database):
    engine, sessions = database
    scope, events, source, command = _scenario(sessions)
    _punch(events, source, scope["tenant_id"], "ACCESS_IN")
    _punch(events, source, scope["tenant_id"], "ACCESS_OUT")
    _daily(sessions).reconcile(command)
    _monthly(sessions).close(_period(scope, "HR.ATTENDANCE_PERIOD.CLOSE", uuid4().hex))
    for table in (
        "hr_attendance_event",
        "hr_attendance_day_revision",
        "hr_attendance_period_close",
        "hr_monthly_attendance_capacity_snapshot",
    ):
        for statement in (
            f"UPDATE {table} SET tenant_id=tenant_id",
            f"DELETE FROM {table}",
        ):
            with engine.connect() as connection, connection.begin():
                with pytest.raises(DBAPIError) as error:
                    connection.execute(text(statement))
                assert error.value.orig.sqlstate == "P0001"
                assert "append-only" in str(error.value.orig)


def test_approved_leave_component_replay_balance_and_tamper_denial(database):
    engine, sessions = database
    scope, _events, _source, _command = _scenario(sessions)
    service = ApprovalEffectService(
        SqlAlchemyApprovalEffectStore(sessions),
        WorkAuthorityService(SqlAlchemyWorkAuthorityStore(sessions)),
        clock=lambda: NOW,
    )
    for kind, quantity in (("CREDIT", 960), ("RESERVE", 480), ("USE", 480)):
        receipt = {
            **scope,
            "canonical_operation_id": "HR.LEAVE.REQUEST",
            "approval_case_ref": "component-input:" + uuid4().hex,
            "approval_revision": 1,
            "decision": "APPROVED",
            "approver_ref": "hr-approver",
            "decided_at": NOW.isoformat(),
        }
        receipt["authority_hash"] = approval_authority_hash(receipt)
        command = {
            **scope,
            "operation_id": uuid4().hex,
            "canonical_operation_id": "HR.LEAVE.REQUEST",
            "approval_receipt": receipt,
            "effect": {
                "leave_class": "ANNUAL_LEAVE",
                "event_kind": kind,
                "quantity_minutes": quantity,
                "effective_date": DAY.isoformat(),
            },
        }
        first = service.apply(command)
        engine.dispose()
        replay = service.apply(command)
        assert replay["effect_receipt_id"] == first["effect_receipt_id"]
        assert replay["replayed"] is True
        with pytest.raises(ApprovalEffectError, match="hash"):
            service.apply({**command, "tenant_id": "another-tenant"})
    balance = service.get_leave_balance(**scope, leave_class="ANNUAL_LEAVE")
    assert balance["event_count"] == 3
    assert balance["available_minutes"] == balance["usable_minutes"] == 480
    assert balance["reserved_minutes"] == 0


def test_schema_backup_restore_preserves_committed_hashes_and_replay(
    database, tmp_path
):
    engine, sessions = database
    scope, events, source, command = _scenario(sessions)
    payload, event = _punch(events, source, scope["tenant_id"], "ACCESS_IN")
    _punch(events, source, scope["tenant_id"], "ACCESS_OUT")
    day = _daily(sessions).reconcile(command)
    closed = _monthly(sessions).close(
        _period(scope, "HR.ATTENDANCE_PERIOD.CLOSE", uuid4().hex)
    )
    with engine.connect() as connection:
        schema = connection.execute(text("SELECT current_schema()")).scalar_one()
    assert schema.startswith("w80_za9_") and len(schema) == 40
    target = make_url(os.environ["NEX_HR_TEST_DATABASE_URL"])
    environment = {**os.environ, "PGPASSWORD": target.password or ""}
    dsn = target.set(drivername="postgresql", password=None).render_as_string(
        hide_password=False
    )
    archive = tmp_path / "attendance.dump"
    dumped = subprocess.run(
        [
            "pg_dump",
            "--dbname",
            dsn,
            "--schema",
            schema,
            "--format=custom",
            "--no-owner",
            "--file",
            str(archive),
        ],
        env=environment,
        capture_output=True,
        check=False,
        timeout=60,
    )
    assert dumped.returncode == 0, "pg_dump failed (connection details withheld)"
    engine.dispose()
    with psycopg.connect(dsn, autocommit=True, password=target.password) as connection:
        connection.execute(
            sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
        )
    restored = subprocess.run(
        [
            "pg_restore",
            "--dbname",
            dsn,
            "--no-owner",
            "--no-acl",
            "--exit-on-error",
            str(archive),
        ],
        env=environment,
        capture_output=True,
        check=False,
        timeout=60,
    )
    assert restored.returncode == 0, "pg_restore failed (connection details withheld)"
    assert _daily(sessions).reconcile(command)["semantic_hash"] == day["semantic_hash"]
    replay = AttendanceEventService(
        SqlAlchemyAttendanceEventStore(sessions), clock=lambda: NOW
    ).ingest(payload, caller_service_id="nex-hr-attendance-collector")
    assert replay["event_id"] == event["event_id"]
    assert (
        SqlAlchemyMonthlyAttendanceStore(sessions).latest_close(
            scope["tenant_id"],
            scope["company_id"],
            date(2026, 11, 1),
            date(2026, 11, 30),
        )["semantic_hash"]
        == closed["semantic_hash"]
    )
