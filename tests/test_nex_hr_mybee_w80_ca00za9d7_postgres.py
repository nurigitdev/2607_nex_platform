"""Real four-owner DBs; in-process HTTP/test tokens are not installed TLS evidence."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from nex_eos import OrganizationMembershipInput, SqlAlchemyEosOrganizationRepository
from nex_eos.employee_directory import (
    EmployeeProfileInput,
    SqlAlchemyEosEmployeeDirectoryRepository,
)
from nex_eos.hr_workforce_authority import EosHrWorkforceAuthorityService
from nex_hr.attendance_authority import AuthenticatedAttendanceCommands
from nex_hr.attendance_events import (
    AttendanceEventService,
    SqlAlchemyAttendanceEventStore,
)
from nex_hr.daily_attendance import (
    DailyAttendanceError,
    DailyAttendanceService,
    SqlAlchemyDailyEvidenceSource,
    SqlAlchemyDayRevisionStore,
)
from nex_hr.monthly_attendance import (
    MonthlyAttendanceError,
    MonthlyAttendanceService,
    SqlAlchemyMonthlyAttendanceEvidenceSource,
    SqlAlchemyMonthlyAttendanceStore,
)
from nex_hr.owner_authority_client import (
    HrOwnerAuthorityError,
    HttpEosHrAuthorityClient,
)
from nex_hr.work_authority import SqlAlchemyWorkAuthorityStore, WorkAuthorityService
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_authority_contracts import HrRosterQuery
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from test_nex_eos_mybee_document_signoff_finalization import COMPANY_ID, TENANT
from test_nex_eos_mybee_w80_ca00za9c_terminal_effect import effect_rows, submit_document
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import bridge, event
from test_nex_hr_mybee_w80_ca00za9cb_postgres import (
    ISSUER,
    owner_component,  # noqa: F401
)
from test_platform_mybee_w80_ca00za9c_postgres import persisted_wc_delivery

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9D_POSTGRES_SMOKE") != "1",
    reason="Actual owner-backed attendance close is opt-in",
)
NOW = datetime(2026, 12, 2, tzinfo=UTC)
DAY = date(2026, 11, 12)
EMPLOYEE = "employee-1004"
ACTIONS = [
    "hr:attendance:review",
    "hr:attendance-day:reconcile",
    "hr:attendance-period:preview",
    "hr:attendance-period:close",
    "hr:attendance-period:reopen",
    "hr:attendance-capacity:read",
]
MONTH = {
    "company_id": COMPANY_ID,
    "period_start": "2026-11-01",
    "period_end": "2026-11-30",
}


def set_scopes(runtime, scopes):
    current = runtime.memberships.get_membership(tenant_id=TENANT, subject_id=ISSUER)
    runtime.memberships.replace_authority(
        tenant_id=TENANT,
        subject_id=ISSUER,
        payload={
            "expected_revision": current["membership"]["revision"],
            "roles": ["hr_operator"],
            "scopes": scopes,
        },
    )


def compose(runtime):
    sessions = runtime.owners["nex-hr"][1]
    owner = HttpEosHrAuthorityClient(
        "http://eos.component",
        issue_mock_service_token(
            service_id="nex-hr",
            audience="nex-eos",
            scopes=("service:call", "organization:attendance:resolve"),
        ).access_token,
        transport=bridge(runtime.wired.eos),
        clock=lambda: NOW,
    )
    return AuthenticatedAttendanceCommands(
        owner,
        DailyAttendanceService(
            SqlAlchemyDailyEvidenceSource(sessions),
            SqlAlchemyDayRevisionStore(sessions),
            workforce=None,
        ),
        MonthlyAttendanceService(
            SqlAlchemyMonthlyAttendanceEvidenceSource(sessions),
            SqlAlchemyMonthlyAttendanceStore(sessions),
        ),
        clock=lambda: NOW,
    )


def month(commands, method, payload=None):
    return commands.month(
        method,
        tenant_id=TENANT,
        actor_subject_id=ISSUER,
        payload=MONTH if payload is None else payload,
    )


def reconcile(commands, employee=EMPLOYEE):
    return commands.day(
        "reconcile",
        tenant_id=TENANT,
        actor_subject_id=ISSUER,
        payload={
            "company_id": COMPANY_ID,
            "employee_ref": employee,
            "business_date": DAY.isoformat(),
            "operation_id": uuid4().hex,
        },
    )


def test_pre_foundation_native_roster_is_not_invented_for_month_authority(request):
    runtime = request.getfixturevalue("owner_component")
    set_scopes(runtime, ACTIONS)
    runtime.wired.eos.state.eos_hr_workforce_authority = EosHrWorkforceAuthorityService(
        runtime.eos.sessions, runtime.eos.auth, clock=lambda: NOW
    )
    commands = compose(runtime)
    query = HrRosterQuery(
        company_id=COMPANY_ID,
        scope_kind="COMPANY",
        action="hr:attendance:review",
        period_start=date(2026, 10, 1),
        period_end=date(2026, 11, 30),
    )
    observed = commands.owner_client.resolve_roster(
        tenant_id=TENANT,
        actor_subject_id=ISSUER,
        query=query,
        require_complete=False,
    )
    assert observed and not all(page.history_complete for page in observed)
    with pytest.raises(HrOwnerAuthorityError) as denied:
        commands.owner_client.resolve_roster(
            tenant_id=TENANT,
            actor_subject_id=ISSUER,
            query=query,
        )
    assert denied.value.code == "HR_AUTHORITY_INCOMPLETE"
    assert denied.value.status_code == 409


def author_inputs(runtime, *, employees=(EMPLOYEE, ISSUER), missing_out=True):
    """Business inputs only; current workforce/authority comes from real EOS/OA."""
    sessions = runtime.owners["nex-hr"][1]
    authority = WorkAuthorityService(SqlAlchemyWorkAuthorityStore(sessions))
    base = {"tenant_id": TENANT, "company_id": COMPANY_ID}
    authority.release_calendar(
        {
            **base,
            "operation_id": uuid4().hex,
            "timezone_name": "Asia/Seoul",
            "calendar_year": 2026,
            "revision": 1,
            "effective_from": "2026-11-01",
            "effective_until": "2026-11-30",
            "approval_proof_ref": "component-input:calendar",
            "policy_hash": "sha256:" + "1" * 64,
            "days": [
                {
                    "calendar_date": date(2026, 11, day).isoformat(),
                    "day_kind": "WORKDAY" if day == DAY.day else "COMPANY_HOLIDAY",
                    "required_minutes": 480 if day == DAY.day else 0,
                }
                for day in range(1, 31)
            ],
        }
    )
    policy = authority.release_policy(
        {
            **base,
            "operation_id": uuid4().hex,
            "policy_code": "COMPONENT_STANDARD",
            "revision": 1,
            "schedule_kind": "STANDARD",
            "timezone_name": "Asia/Seoul",
            "required_minutes": 480,
            "start_time": "09:00",
            "end_time": "18:00",
            "break_minutes": 60,
            "overnight_rule": "START_DATE",
            "effective_from": "2026-11-01",
            "approval_proof_ref": "component-input:policy",
        }
    )
    events = AttendanceEventService(
        SqlAlchemyAttendanceEventStore(sessions), clock=lambda: NOW
    )
    source = events.register_source(
        {
            **base,
            "operation_id": uuid4().hex,
            "source_system": "COMPONENT_DEVICE",
            "caller_service_id": "nex-hr-attendance-collector",
            "site_ref": "component-site",
            "timezone_name": "Asia/Seoul",
            "authority_ref": "component-input:device",
        }
    )
    for employee in employees:
        authority.assign_schedule(
            {
                **base,
                "employee_ref": employee,
                "operation_id": uuid4().hex,
                "policy_id": policy["policy_id"],
                "effective_from": "2026-11-01",
                "source_approval_ref": "component-input:assignment",
            }
        )
        events.map_identity(
            {
                **base,
                "employee_ref": employee,
                "operation_id": uuid4().hex,
                "source_id": source["source_id"],
                "external_subject_ref": employee,
                "effective_from": "2026-11-01T00:00:00+09:00",
                "authority_ref": "component-input:identity",
            }
        )
        for kind, hour in (("ACCESS_IN", "09"), ("ACCESS_OUT", "18")):
            if missing_out and employee == EMPLOYEE and kind == "ACCESS_OUT":
                continue
            events.ingest(
                {
                    "tenant_id": TENANT,
                    "source_id": source["source_id"],
                    "source_event_id": employee + kind,
                    "external_subject_ref": employee,
                    "event_type": kind,
                    "occurred_at": f"2026-11-12T{hour}:00:00+09:00",
                    "source_digest": "sha256:" + "2" * 64,
                },
                caller_service_id="nex-hr-attendance-collector",
            )
    return events, source["source_id"]


def approved_correction(runtime):
    submitted = submit_document(
        runtime.eos,
        "HR.ATTENDANCE.ADJUST",
        {
            "exception_kind": "ATTENDANCE_CORRECTION",
            "effective_from": "2026-11-12T09:00:00+09:00",
            "effective_until": "2026-11-12T18:00:00+09:00",
            "recognized_minutes": "480",
        },
    )
    first = runtime.eos.finalizer.ingest_wc_delivery(
        persisted_wc_delivery(
            runtime.wc,
            runtime.claims,
            runtime.decisions,
            submitted["approval_receipt"]["wc_publication"]["work_item"],
            "approver-2001",
        )
    )
    assert first["case_state"] == "PENDING" and not effect_rows(runtime.eos)
    result = runtime.eos.finalizer.ingest_wc_delivery(
        persisted_wc_delivery(
            runtime.wc,
            runtime.claims,
            runtime.decisions,
            first["next_stage_publication"]["work_item"],
            "hr-reviewer",
        )
    )
    assert result["case_state"] == "APPROVED"
    message = event(effect_rows(runtime.eos)[0])
    receipt = runtime.wired.transport.publish(message)
    assert runtime.wired.transport.publish(message) == receipt


def test_actual_authority_correction_concurrent_close_restart_and_revocation(
    request,
    record_testsuite_property,
):
    record_testsuite_property(
        "evidence_level", "ACTUAL_FOUR_OWNER_POSTGRES_COMPONENT_NOT_INSTALLED_E2E"
    )
    runtime = request.getfixturevalue("owner_component")
    set_scopes(runtime, ACTIONS)
    runtime.wired.eos.state.eos_hr_workforce_authority = EosHrWorkforceAuthorityService(
        runtime.eos.sessions,
        runtime.eos.auth,
        clock=lambda: NOW,
    )
    events, source_id = author_inputs(runtime)
    commands = compose(runtime)
    missing = reconcile(commands)
    assert missing["review_state"] == "UNRESOLVED"
    assert reconcile(commands, ISSUER)["project_claimable_minutes"] == 480
    before = month(commands, "preview")
    assert not before["ready_to_close"]
    with pytest.raises(MonthlyAttendanceError) as denied:
        month(
            commands,
            "close",
            {
                **MONTH,
                "operation_id": uuid4().hex,
                "expected_preview_hash": before["preview_hash"],
            },
        )
    assert denied.value.code == "ATTENDANCE_PERIOD_UNRESOLVED"
    approved_correction(runtime)
    corrected = reconcile(commands)
    assert corrected["revision"] == 2 and corrected["review_state"] == "HR_CONFIRMED"
    assert corrected["supersedes_revision_id"] == missing["day_revision_id"]
    assert reconcile(commands)["day_revision_id"] == corrected["day_revision_id"]
    with pytest.raises(MonthlyAttendanceError) as stale:
        month(
            commands,
            "close",
            {
                **MONTH,
                "operation_id": uuid4().hex,
                "expected_preview_hash": before["preview_hash"],
            },
        )
    assert stale.value.code == "ATTENDANCE_PREVIEW_STALE"
    preview = month(commands, "preview")
    assert preview["ready_to_close"] and preview["employee_count"] == 2
    assert preview["totals"]["project_claimable_minutes"] == 960
    payload = {
        **MONTH,
        "operation_id": uuid4().hex,
        "expected_preview_hash": preview["preview_hash"],
    }
    sessions = runtime.owners["nex-hr"][1]

    class FailBeforeCommit(SqlAlchemyMonthlyAttendanceStore):
        def put_close(self, close, snapshots):
            super().put_close(close, snapshots)
            raise SQLAlchemyError("Component fault after snapshot inserts")

    faulted = replace(
        commands, monthly=replace(commands.monthly, store=FailBeforeCommit(sessions))
    )
    with pytest.raises(MonthlyAttendanceError) as rolled_back:
        month(faulted, "close", payload)
    assert rolled_back.value.status_code == 503
    with sessions() as session:
        assert (
            session.scalar(text("SELECT count(*) FROM hr_attendance_period_close")) == 0
        )
        assert (
            session.scalar(
                text("SELECT count(*) FROM hr_monthly_attendance_capacity_snapshot")
            )
            == 0
        )
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: month(commands, "close", payload), range(8)))
    assert len({item["close_id"] for item in results}) == 1
    assert sum(not item["replayed"] for item in results) == 1
    first = results[0]
    assert len(first["snapshots"]) == 2
    assert all(item["semantic_hash"] == first["semantic_hash"] for item in results)
    with sessions() as session:
        assert (
            session.scalar(text("SELECT count(*) FROM hr_attendance_period_close")) == 1
        )
        assert (
            session.scalar(
                text("SELECT count(*) FROM hr_monthly_attendance_capacity_snapshot")
            )
            == 2
        )
    runtime.owners["nex-hr"][0].dispose()
    commands = compose(runtime)
    assert month(commands, "close", payload)["close_id"] == first["close_id"]
    capacity = month(commands, "get_capacity", {**MONTH, "employee_ref": EMPLOYEE})
    assert capacity["project_claimable_minutes"] == 480
    events.ingest(
        {
            "tenant_id": TENANT,
            "source_id": source_id,
            "source_event_id": "corrected-device-out",
            "external_subject_ref": EMPLOYEE,
            "event_type": "ACCESS_OUT",
            "occurred_at": "2026-11-12T18:00:00+09:00",
            "source_digest": "sha256:" + "3" * 64,
        },
        caller_service_id="nex-hr-attendance-collector",
    )
    with pytest.raises(DailyAttendanceError) as closed_day:
        reconcile(commands)
    assert closed_day.value.code == "ATTENDANCE_PERIOD_CLOSED"
    reopen = {
        **MONTH,
        "operation_id": uuid4().hex,
        "expected_close_id": first["close_id"],
        "reason": "Approved correction review",
    }
    opened = month(commands, "reopen", reopen)
    assert opened["revision"] == 2
    assert month(commands, "reopen", reopen)["close_id"] == opened["close_id"]
    assert month(commands, "close", payload)["close_id"] == first["close_id"]
    with pytest.raises(MonthlyAttendanceError) as unavailable:
        month(commands, "get_capacity", {**MONTH, "employee_ref": EMPLOYEE})
    assert unavailable.value.status_code == 404
    with ThreadPoolExecutor(max_workers=4) as pool:
        days = list(pool.map(lambda _: reconcile(commands), range(8)))
    assert len({item["day_revision_id"] for item in days}) == 1
    assert days[0]["revision"] == 3
    assert sum(not item["replayed"] for item in days) == 1
    second = month(
        commands,
        "close",
        {
            **MONTH,
            "operation_id": uuid4().hex,
            "expected_preview_hash": month(commands, "preview")["preview_hash"],
        },
    )
    assert (
        second["revision"] == 3 and second["supersedes_close_id"] == opened["close_id"]
    )
    for table in (
        "hr_attendance_day_revision",
        "hr_attendance_period_close",
        "hr_monthly_attendance_capacity_snapshot",
    ):
        for statement in (
            f"DELETE FROM {table}",
            f"UPDATE {table} SET tenant_id='other'",
        ):
            with pytest.raises(DBAPIError), sessions.begin() as session:
                session.execute(text(statement))
    runtime.wired.app.state.hr_authenticated_attendance_commands = commands
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-hr",
        scopes=("service:call", "hr:attendance-period:close"),
    ).access_token
    headers = {
        "Authorization": "Bearer " + token,
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": ISSUER,
    }
    api = TestClient(runtime.wired.app)
    response = api.post(
        "/internal/v1/attendance-periods:close", json=payload, headers=headers
    )
    assert (
        response.status_code == 200 and response.headers["cache-control"] == "no-store"
    )
    assert (
        api.post(
            "/internal/v1/attendance-periods:close",
            json={**payload, "tenant_id": "OTHER"},
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        api.post(
            "/internal/v1/attendance-periods:close",
            json={**payload, "company_id": str(uuid4())},
            headers=headers,
        ).status_code
        == 403
    )
    set_scopes(runtime, ["workspace:use"])
    assert (
        api.post(
            "/internal/v1/attendance-periods:close", json=payload, headers=headers
        ).status_code
        == 403
    )
    with pytest.raises(DailyAttendanceError) as revoked:
        reconcile(commands)
    assert revoked.value.status_code == 403
    record_testsuite_property("new_migrations", 0)
    record_testsuite_property("concurrent_closes", 8)
    record_testsuite_property("close_revisions", 3)


@pytest.mark.parametrize("join_hour,complete", [(8, True), (12, False)])
def test_actual_effective_employee_interval_is_not_full_company_capacity(
    request,
    join_hour,
    complete,
):
    runtime = request.getfixturevalue("owner_component")
    set_scopes(runtime, ACTIONS)
    runtime.wired.eos.state.eos_hr_workforce_authority = EosHrWorkforceAuthorityService(
        runtime.eos.sessions,
        runtime.eos.auth,
        clock=lambda: NOW,
    )
    profiles = SqlAlchemyEosEmployeeDirectoryRepository(runtime.eos.sessions)
    team = profiles.get_profile(tenant_id=TENANT, subject_id=EMPLOYEE)["org_unit_id"]
    subject = "interval-" + uuid4().hex
    SqlAlchemyEosOrganizationRepository(runtime.eos.sessions).assign_membership(
        OrganizationMembershipInput(
            TENANT,
            str(uuid4()),
            team,
            {"type": "oa.user", "id": subject},
            datetime.fromisoformat(f"2026-11-12T{join_hour:02}:00:00+09:00"),
            datetime.fromisoformat("2026-11-20T18:00:00+09:00"),
        )
    )
    profiles.create_or_replay(
        EmployeeProfileInput(
            TENANT,
            subject,
            subject,
            "Interval component input",
            team,
            "Member",
            "interval@example.test",
            "010-0000-0000",
        )
    )
    author_inputs(runtime, employees=(EMPLOYEE, ISSUER, subject), missing_out=False)
    commands = compose(runtime)
    for employee in (EMPLOYEE, ISSUER):
        assert reconcile(commands, employee)["review_state"] == "AUTOMATIC"
    result = reconcile(commands, subject)
    assert (result["review_state"] == "AUTOMATIC") == complete
    preview = month(commands, "preview")
    assert preview["ready_to_close"] == complete
    assert preview["employee_count"] == 3
    if complete:
        closed = month(
            commands,
            "close",
            {
                **MONTH,
                "operation_id": uuid4().hex,
                "expected_preview_hash": preview["preview_hash"],
            },
        )
        assert closed["scheduled_regular_minutes"] == 1440
    else:
        assert "WORKFORCE_WINDOW_INCOMPLETE" in result["unresolved_codes"]
        with pytest.raises(MonthlyAttendanceError) as rejected:
            month(
                commands,
                "close",
                {
                    **MONTH,
                    "operation_id": uuid4().hex,
                    "expected_preview_hash": preview["preview_hash"],
                },
            )
        assert rejected.value.code == "ATTENDANCE_PERIOD_UNRESOLVED"
