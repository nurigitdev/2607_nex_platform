"""Opt-in four-owner PostgreSQL component proof, not installed signed payroll."""

import os
from calendar import monthrange
from datetime import UTC, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
import test_platform_mybee_w80_ca00za9h2_postgres as admission_gate
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.administration_facade import register_administration_facade_routes
from nex_ae_api.attendance_facade import HttpHrAttendanceClient
from nex_ae_api.attendance_period_facade import register_attendance_period_routes
from nex_ae_api.hr_setup_facade import register_hr_setup_facade
from nex_eos.approval_policies import SqlAlchemyEosApprovalPolicyRepository
from nex_eos.electronic_approval_catalog import (
    SqlAlchemyEosElectronicApprovalCatalogRepository,
)
from nex_eos.hr_product_api import register_hr_product_routes
from nex_eos.hr_product_commands import EosHrProductCommands
from nex_hr.app import create_hr_app
from nex_hr.attendance_authority import AuthenticatedAttendanceCommands
from nex_hr.attendance_events import (
    AttendanceEventService,
    SqlAlchemyAttendanceEventStore,
)
from nex_hr.daily_attendance import (
    DailyAttendanceService,
    SqlAlchemyDailyEvidenceSource,
    SqlAlchemyDayRevisionStore,
)
from nex_hr.monthly_attendance import (
    MonthlyAttendanceService,
    SqlAlchemyMonthlyAttendanceEvidenceSource,
    SqlAlchemyMonthlyAttendanceStore,
)
from nex_hr.owner_authority_client import HttpEosHrAuthorityClient
from nex_hr.payroll_attendance import (
    AuthenticatedPayrollAttendanceReader,
    PayrollAttendanceError,
)
from nex_hr.setup_authority import AuthenticatedHrSetupCommands
from nex_hr.work_authority import SqlAlchemyWorkAuthorityStore, WorkAuthorityService
from nex_oa.human_authority_profiles import resolve_human_authority_profile
from nex_oa.tenant_authorization_administration import (
    OaTenantAuthorizationAdministrationService,
    register_tenant_authorization_administration_routes,
)
from nex_runtime import SERVICE_SPECS, build_service_app, issue_mock_service_token
from nex_runtime.hr_authority_contracts import HR_PAYROLL_ATTENDANCE_SCOPE
from sqlalchemy import text
from test_nex_eos_mybee_w80_ca00za9h2_history_admission import headers
from test_nex_eos_mybee_w80_ca00za9h3_history_resolution import (
    approve_source,
    historical_input,
    history_runtime,
)
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import bridge
from test_platform_mybee_w80_ca00za9c_postgres import owner_schema


def prepare_product_month(runtime, sessions):
    now = datetime.now(UTC)
    local = now.astimezone(ZoneInfo("Asia/Seoul")).date()
    end = local.replace(day=1) - timedelta(days=1)
    if local.day == 1:
        end = end.replace(day=1) - timedelta(days=1)
    start = end.replace(day=1)
    day = start.replace(day=15)
    source, _ = historical_input(runtime)
    interval = {
        "valid_from": datetime.combine(
            start - timedelta(days=1), time.min, ZoneInfo("Asia/Seoul")
        ).isoformat(),
        "valid_until": datetime.combine(
            end + timedelta(days=2), time.min, ZoneInfo("Asia/Seoul")
        ).isoformat(),
    }
    source.update(interval)
    for row in (*source["organizations"], *source["memberships"]):
        row.update(interval)
    approve_source(runtime, source)
    owner = HttpEosHrAuthorityClient(
        "http://eos.component",
        issue_mock_service_token(
            service_id="nex-hr",
            audience="nex-eos",
            scopes=("service:call", "organization:attendance:resolve"),
        ).access_token,
        transport=bridge(runtime.eos.app),
    )
    store = SqlAlchemyMonthlyAttendanceStore(sessions)
    monthly = MonthlyAttendanceService(
        SqlAlchemyMonthlyAttendanceEvidenceSource(sessions), store
    )
    daily = DailyAttendanceService(
        SqlAlchemyDailyEvidenceSource(sessions),
        SqlAlchemyDayRevisionStore(sessions),
        None,
    )
    work = WorkAuthorityService(SqlAlchemyWorkAuthorityStore(sessions))
    events = AttendanceEventService(SqlAlchemyAttendanceEventStore(sessions))
    hr = create_hr_app(environ={})
    hr.state.hr_authenticated_setup_commands = AuthenticatedHrSetupCommands(
        owner, work, events
    )
    hr.state.hr_work_authority_service = work
    hr.state.hr_attendance_event_service = events
    hr.state.hr_authenticated_attendance_commands = AuthenticatedAttendanceCommands(
        owner, daily, monthly
    )
    scopes = tuple(runtime.scopes["custodian"])
    token = issue_mock_service_token(
        service_id="nex-ae-api", audience="nex-hr", scopes=("service:call", *scopes)
    ).access_token
    runtime.eos.app.state.eos_hr_product_commands = EosHrProductCommands(
        runtime.workforce,
        SqlAlchemyEosElectronicApprovalCatalogRepository(runtime.sessions),
        SqlAlchemyEosApprovalPolicyRepository(runtime.sessions),
        "http://hr.component",
        issue_mock_service_token(
            service_id="nex-eos",
            audience="nex-hr",
            scopes=("service:call", "hr:attendance-day:reconcile"),
        ).access_token,
        transport=bridge(hr),
    )
    register_hr_product_routes(runtime.eos.app)
    eos_api = TestClient(runtime.eos.app)
    eos_token = issue_mock_service_token(
        service_id="nex-ae-api", audience="nex-eos", scopes=("service:call", *scopes)
    ).access_token

    class EosBridge:
        def request(self, method, path, **values):
            response = eos_api.request(
                method,
                path,
                json=values.get("payload"),
                headers={
                    "Authorization": "Bearer " + eos_token,
                    "X-NeX-Tenant-Id": values["tenant_id"],
                    "X-NeX-Subject-Id": values["subject_id"],
                },
            )
            assert response.status_code == 200, response.text
            return response.json(), response.status_code

    facade = FastAPI()
    hr_client = HttpHrAttendanceClient(
        "http://hr.component", token, transport=bridge(hr)
    )
    register_hr_setup_facade(facade, hr_client=hr_client, eos_client=EosBridge())
    register_attendance_period_routes(
        facade, client=hr_client, oa_session_client=None, session_mode=None
    )
    api = TestClient(facade)

    def post(suffix, **fields):
        payload = {
            "company_id": runtime.company,
            "operation_id": str(uuid4()),
            **fields,
        }
        if suffix.endswith(":preview-close"):
            payload.pop("operation_id")
        response = api.post(
            "/api/v1/hr/" + suffix,
            json=payload,
            headers=headers(runtime.tenant, "custodian", scopes),
        )
        assert response.status_code == 200, response.text
        return response.json()

    post(
        "work-calendars/releases",
        calendar_year=start.year,
        revision=1,
        effective_from=str(start),
        effective_until=str(end),
        days=[
            {
                "calendar_date": str(start.replace(day=i)),
                "day_kind": "WORKDAY" if i == day.day else "COMPANY_HOLIDAY",
                "required_minutes": 480 if i == day.day else 0,
            }
            for i in range(1, monthrange(start.year, start.month)[1] + 1)
        ],
    )
    policy = post(
        "work-schedules/policies",
        policy_code="DAY",
        revision=1,
        schedule_kind="STANDARD",
        required_minutes=480,
        start_time="09:00",
        end_time="18:00",
        break_minutes=60,
        effective_from=str(start),
    )
    post(
        "work-schedules/assignments",
        employee_ref="worker",
        policy_id=policy["entity_id"],
        effective_from=str(start),
    )
    source_id = post(
        "attendance-sources",
        source_system="OPERATOR_IMPORT",
        caller_service_id="nex-ae-api",
    )["entity_id"]
    post(
        "attendance-sources/identity-mappings",
        employee_ref="worker",
        source_id=source_id,
        external_subject_ref="worker-input",
        effective_from=f"{start}T00:00:00+09:00",
    )
    for kind, clock in (("ACCESS_IN", "09:00:00"), ("ACCESS_OUT", "18:00:00")):
        post(
            "attendance-events",
            source_id=source_id,
            source_event_id=str(uuid4()),
            external_subject_ref="worker-input",
            event_type=kind,
            occurred_at=f"{day}T{clock}+09:00",
            source_digest="sha256:" + "1" * 64,
        )
    post("attendance-days:reconcile", employee_ref="worker", business_date=str(day))
    period = {"period_start": str(start), "period_end": str(end)}
    preview = post("attendance/periods:preview-close", **period)
    assert (
        preview["ready_to_close"]
        and preview["totals"]["scheduled_regular_minutes"] == 480
    )
    closed = post(
        "attendance/periods:close",
        **period,
        expected_preview_hash=preview["preview_hash"],
    )
    return owner, store, post, period, closed


def public_grant(runtime):
    # Reuse component bootstrap only for the initial administrator, never payroll.
    admin = resolve_human_authority_profile("TENANT_ADMIN")
    runtime.memberships.ensure_membership(
        {
            "tenant_id": runtime.tenant,
            "subject_id": "initial-admin",
            "roles": admin.roles,
            "scopes": admin.scopes,
        }
    )
    service = runtime.oa.service
    commands = OaTenantAuthorizationAdministrationService(
        service, service.repository, runtime.memberships
    )
    oa = build_service_app(SERVICE_SPECS["nex-oa"], include_oa_mock_auth_routes=False)
    register_tenant_authorization_administration_routes(oa, service=commands)
    scope = "tenant:authorization:admin"
    token = issue_mock_service_token(
        service_id="nex-ae-api", audience="nex-oa", scopes=("service:call", scope)
    ).access_token
    oa_api = TestClient(oa)

    class OaBridge:
        def request(self, authority, method, path, **values):
            assert authority == "oa"
            response = oa_api.request(
                method,
                path,
                json=values.get("payload"),
                headers={
                    "Authorization": "Bearer " + token,
                    "X-NeX-Actor-Tenant-Id": values["actor_tenant_id"],
                    "X-NeX-Actor-Subject-Id": values["actor_subject_id"],
                },
            )
            assert response.status_code == 200, response.text
            return response.json(), response.status_code

    ae = FastAPI()
    register_administration_facade_routes(ae, authority_client=OaBridge())
    api = TestClient(ae)

    def command(suffix, **fields):
        response = api.put(
            f"/api/v1/administration/tenants/{runtime.tenant}/authorization/" + suffix,
            json={"command_id": str(uuid4()), "expected_revision": 0, **fields},
            headers=headers(runtime.tenant, "initial-admin", (scope,)),
        )
        assert response.status_code == 200, response.text
        return response.json()

    return command


@pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9P1_POSTGRES") != "1",
    reason="Explicit four-owner payroll-foundation PostgreSQL gate is disabled",
)
def test_actual_current_authority_latest_close_replay_restart_and_no_mutation(
    monkeypatch, record_property
):
    def exercise(runtime):
        with owner_schema("nex-hr", record_property) as (engine, sessions):
            owner, store, post, period, closed = prepare_product_month(
                runtime, sessions
            )
            reader = AuthenticatedPayrollAttendanceReader(owner, store)
            payload = {
                "company_id": runtime.company,
                "employee_ref": "worker",
                **period,
            }

            def read(actor="worker", body=None, tenant=None):
                return reader.prepare(
                    tenant_id=tenant or runtime.tenant,
                    actor_subject_id=actor,
                    payload=body or payload,
                )

            with pytest.raises(PayrollAttendanceError) as denied:
                read()
            assert denied.value.status_code == 403
            command = public_grant(runtime)
            command("roles/payroll", scopes=[HR_PAYROLL_ATTENDANCE_SCOPE])
            command("groups/payroll")
            command("groups/payroll/roles/payroll")
            member = command("groups/payroll/members/worker")
            first = read().summary
            assert (
                first.recognized_regular_work_minutes == 480
                and first.close_id == closed["close_id"]
            )
            assert (
                read(
                    body={**payload, "expected_snapshot_hash": first.snapshot_hash}
                ).summary
                == first
            )
            engine.dispose()
            runtime.engine.dispose()
            reader.store = SqlAlchemyMonthlyAttendanceStore(sessions)
            assert read().summary == first
            for actor, body, tenant in (
                ("custodian", payload, None),
                ("worker", {**payload, "company_id": str(uuid4())}, None),
                ("worker", payload, "OTHER"),
            ):
                with pytest.raises(PayrollAttendanceError) as denied:
                    read(actor, body, tenant)
                assert denied.value.status_code == 403
            for where in (
                {**payload, "employee_ref": "absent"},
                {**payload, "expected_snapshot_hash": "sha256:" + "f" * 64},
            ):
                with pytest.raises(PayrollAttendanceError) as denied:
                    read(body=where)
                assert denied.value.status_code in {404, 409}
            post(
                "attendance/periods:reopen",
                **period,
                expected_close_id=closed["close_id"],
                reason="Component correction",
            )
            with pytest.raises(PayrollAttendanceError) as denied:
                read()
            assert denied.value.code == "HR_PAYROLL_PERIOD_NOT_CLOSED"
            preview = post("attendance/periods:preview-close", **period)
            post(
                "attendance/periods:close",
                **period,
                expected_preview_hash=preview["preview_hash"],
            )
            updated = read().summary
            assert (
                updated.close_revision == 3
                and updated.summary_hash != first.summary_hash
            )
            command(
                "groups/payroll/members/worker",
                expected_revision=member["record"]["revision"],
                status="DISABLED",
            )
            with pytest.raises(PayrollAttendanceError) as denied:
                read()
            assert denied.value.status_code == 403
            with sessions() as session:
                assert (
                    session.scalar(
                        text("SELECT count(*) FROM hr_attendance_period_close")
                    )
                    == 3
                )
                assert (
                    session.scalar(
                        text(
                            "SELECT count(*) FROM hr_monthly_attendance_capacity_snapshot"
                        )
                    )
                    == 2
                )
                assert (
                    session.scalar(
                        text(
                            "SELECT semantic_hash FROM hr_attendance_period_close WHERE close_id=:id"
                        ),
                        {"id": first.close_id},
                    )
                    == first.close_hash
                )
            record_property(
                "payroll_foundation",
                "PUBLIC_AE_INPUTS_REAL_WC_HISTORY_APPROVAL_CURRENT_OA_ROLE_GROUP_UNSIGNED_PREPARATION",
            )
            record_property("signed_payroll_acceptance", "NOT_GRANTED")

    monkeypatch.setattr(admission_gate, "build_runtime", history_runtime)
    monkeypatch.setattr(admission_gate, "exercise_public_approval", exercise)
    admission_gate.test_actual_postgres_public_history_review_reconnect_and_zero_residue(
        record_property, "approve"
    )
