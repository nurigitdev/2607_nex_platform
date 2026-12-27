"""Actual four-owner PostgreSQL; component HTTP is not installed TLS evidence."""

import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.attendance_facade import HttpHrAttendanceClient
from nex_ae_api.attendance_period_facade import register_attendance_period_routes
from nex_ae_api.electronic_approval_facade import ElectronicApprovalFacadeError
from nex_ae_api.hr_setup_facade import register_hr_setup_facade
from nex_eos.approval_policies import SqlAlchemyEosApprovalPolicyRepository
from nex_eos.electronic_approval_catalog import (
    SqlAlchemyEosElectronicApprovalCatalogRepository,
)
from nex_eos.hr_product_api import register_hr_product_routes
from nex_eos.hr_product_commands import EosHrProductCommands
from nex_eos.hr_workforce_authority import EosHrWorkforceAuthorityService
from nex_hr.attendance_events import (
    AttendanceEventService,
    SqlAlchemyAttendanceEventStore,
)
from nex_hr.setup_authority import AuthenticatedHrSetupCommands
from nex_hr.work_authority import SqlAlchemyWorkAuthorityStore, WorkAuthorityService
from nex_runtime import issue_mock_service_token, issue_mock_user_token
from nex_runtime.hr_setup_contracts import (
    HR_CATALOG_SCOPE,
    HR_DAY_RECONCILE_SCOPE,
    HR_SETUP_ACTIONS,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import text
from test_nex_eos_mybee_document_signoff_finalization import (
    COMPANY_ID,
    POLICY_ID,
    TENANT,
)
from test_nex_eos_mybee_w80_ca00za9g_product_commands import definition
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import bridge
from test_nex_hr_mybee_w80_ca00za9cb_postgres import (  # noqa: F401
    ISSUER,
    owner_component,
)
from test_nex_hr_mybee_w80_ca00za9d7_postgres import (
    ACTIONS,
    EMPLOYEE,
    NOW,
    compose,
    set_scopes,
)

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9G_POSTGRES_SMOKE") != "1",
    reason="Protected four-owner HR product entry is opt-in",
)


def test_public_setup_catalog_day_close_restart_replay_and_revocation(
    request, record_testsuite_property
):
    record_testsuite_property(
        "evidence_level", "ACTUAL_FOUR_OWNER_POSTGRES_PUBLIC_AE_COMPONENT_NOT_INSTALLED"
    )
    runtime = request.getfixturevalue("owner_component")
    scopes = [
        "workspace:use",
        *set(HR_SETUP_ACTIONS.values()),
        HR_CATALOG_SCOPE,
        HR_DAY_RECONCILE_SCOPE,
        *ACTIONS,
    ]
    scopes = sorted(set(scopes))
    set_scopes(runtime, scopes)
    workforce = EosHrWorkforceAuthorityService(
        runtime.eos.sessions, runtime.eos.auth, clock=lambda: NOW
    )
    runtime.wired.eos.state.eos_hr_workforce_authority = workforce
    hr_sessions = runtime.owners["nex-hr"][1]
    commands = compose(runtime)
    work = WorkAuthorityService(SqlAlchemyWorkAuthorityStore(hr_sessions))
    events = AttendanceEventService(
        SqlAlchemyAttendanceEventStore(hr_sessions), clock=lambda: NOW
    )
    runtime.wired.app.state.hr_work_authority_service = work
    runtime.wired.app.state.hr_attendance_event_service = events
    runtime.wired.app.state.hr_authenticated_setup_commands = (
        AuthenticatedHrSetupCommands(
            commands.owner_client, work, events, clock=lambda: NOW
        )
    )
    runtime.wired.app.state.hr_authenticated_attendance_commands = commands
    hr_token = issue_mock_service_token(
        service_id="nex-eos",
        audience="nex-hr",
        scopes=("service:call", HR_DAY_RECONCILE_SCOPE),
    ).access_token
    runtime.wired.eos.state.eos_hr_product_commands = EosHrProductCommands(
        workforce,
        SqlAlchemyEosElectronicApprovalCatalogRepository(runtime.eos.sessions),
        SqlAlchemyEosApprovalPolicyRepository(runtime.eos.sessions),
        "http://hr.component",
        hr_token,
        transport=bridge(runtime.wired.app),
        clock=lambda: NOW,
    )
    register_hr_product_routes(runtime.wired.eos)
    eos_api = TestClient(runtime.wired.eos)
    eos_token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-eos",
        scopes=("service:call", HR_CATALOG_SCOPE, HR_DAY_RECONCILE_SCOPE),
    ).access_token

    class EosBridge:
        def request(self, method, path, **kwargs):
            response = eos_api.request(
                method,
                path,
                json=kwargs["payload"],
                headers={
                    "Authorization": "Bearer " + eos_token,
                    "X-NeX-Tenant-Id": kwargs["tenant_id"],
                    "X-NeX-Subject-Id": kwargs["subject_id"],
                },
            )
            if response.status_code != 200:
                raise ElectronicApprovalFacadeError(
                    response.status_code, "owner.denied", "Owner denied or unavailable"
                )
            return response.json(), response.status_code

    ae = FastAPI()
    client = HttpHrAttendanceClient(
        "http://hr.component",
        issue_mock_service_token(
            service_id="nex-ae-api", audience="nex-hr", scopes=("service:call", *scopes)
        ).access_token,
        transport=bridge(runtime.wired.app),
    )
    register_hr_setup_facade(ae, hr_client=client, eos_client=EosBridge())
    register_attendance_period_routes(
        ae, client=client, oa_session_client=None, session_mode=None
    )
    api = TestClient(ae)
    headers = {
        "Authorization": "Bearer "
        + issue_mock_user_token(
            tenant_id=TENANT, user_id=ISSUER, audience="nex-ae-api", scopes=scopes
        ).access_token
    }

    def post(path, payload):
        response = api.post("/api/v1/hr" + path, json=payload, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    def command(**kwargs):
        return {"operation_id": str(uuid4()), "company_id": COMPANY_ID, **kwargs}

    calendar = command(
        calendar_year=2026,
        revision=1,
        effective_from="2026-11-01",
        effective_until="2026-11-30",
        days=[
            {
                "calendar_date": f"2026-11-{day:02d}",
                "day_kind": "WORKDAY" if day == 12 else "COMPANY_HOLIDAY",
                "required_minutes": 480 if day == 12 else 0,
            }
            for day in range(1, 31)
        ],
    )
    with ThreadPoolExecutor(max_workers=4) as pool:
        releases = list(
            pool.map(lambda _: post("/work-calendars/releases", calendar), range(8))
        )
    assert len({row["entity_id"] for row in releases}) == 1
    policy = post(
        "/work-schedules/policies",
        command(
            policy_code="STANDARD",
            revision=1,
            schedule_kind="STANDARD",
            required_minutes=480,
            start_time="09:00",
            end_time="18:00",
            break_minutes=60,
            effective_from="2026-11-01",
        ),
    )
    source = post(
        "/attendance-sources",
        command(source_system="OPERATOR_IMPORT", caller_service_id="nex-ae-api"),
    )
    for employee in (EMPLOYEE, ISSUER):
        post(
            "/work-schedules/assignments",
            command(
                employee_ref=employee,
                policy_id=policy["entity_id"],
                effective_from="2026-11-01",
            ),
        )
        post(
            "/attendance-sources/identity-mappings",
            command(
                employee_ref=employee,
                source_id=source["entity_id"],
                external_subject_ref=employee,
                effective_from="2026-11-01T00:00:00+09:00",
            ),
        )
        for kind, at in (("ACCESS_IN", "09:00"), ("ACCESS_OUT", "18:00")):
            payload = command(
                source_id=source["entity_id"],
                source_event_id=employee + kind,
                external_subject_ref=employee,
                event_type=kind,
                occurred_at=f"2026-11-12T{at}:00+09:00",
                source_digest=semantic_sha256_hash_ref([employee, kind]),
            )
            first = post("/attendance-events", payload)
            assert (
                post("/attendance-events", payload)["entity_id"] == first["entity_id"]
            )
        day = command(employee_ref=employee, business_date="2026-11-12")
        first = post("/attendance-days:reconcile", day)
        assert (
            post("/attendance-days:reconcile", day)["day_revision_id"]
            == first["day_revision_id"]
        )

    published = post(
        "/document-definitions",
        definition(COMPANY_ID, {"approval_policy_id": POLICY_ID}),
    )
    for state in ("REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"):
        transition = {
            "company_id": COMPANY_ID,
            "expected_version": published["activation"]["version"],
            "target_state": state,
            **({"effective_from": NOW.isoformat()} if state == "ACTIVE" else {}),
        }
        published = post(
            f"/document-definitions/{published['definition_id']}:transition", transition
        )
        assert post(
            f"/document-definitions/{published['definition_id']}:transition", transition
        )["replayed"]
    runtime.owners["nex-hr"][0].dispose()
    assert (
        post("/work-calendars/releases", calendar)["entity_id"]
        == releases[0]["entity_id"]
    )
    period = {
        "company_id": COMPANY_ID,
        "period_start": "2026-11-01",
        "period_end": "2026-11-30",
    }
    preview = post("/attendance/periods:preview-close", period)
    assert (
        preview["ready_to_close"]
        and preview["totals"]["project_claimable_minutes"] == 960
    )
    close = {
        **period,
        "operation_id": str(uuid4()),
        "expected_preview_hash": preview["preview_hash"],
    }
    first = post("/attendance/periods:close", close)
    assert post("/attendance/periods:close", close)["close_id"] == first["close_id"]
    set_scopes(runtime, ["workspace:use"])
    assert (
        api.post(
            "/api/v1/hr/work-calendars/releases", headers=headers, json=calendar
        ).status_code
        == 403
    )
    assert (
        api.post(
            "/api/v1/hr/document-definitions",
            headers=headers,
            json=definition(COMPANY_ID, {"approval_policy_id": POLICY_ID}),
        ).status_code
        == 403
    )
    with hr_sessions() as session:
        assert (
            session.scalar(text("SELECT count(*) FROM hr_work_calendar_release")) == 1
        )
        assert session.scalar(text("SELECT count(*) FROM hr_attendance_event")) == 4
        assert (
            session.scalar(text("SELECT count(*) FROM hr_attendance_day_revision")) == 2
        )
    record_testsuite_property("public_setup_catalog_day_period_replay", "PASS")
