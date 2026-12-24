"""Real OA/WC/EOS/HR repositories and public AE; test JWTs are not installed trust."""

import os
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
import uvicorn
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from nex_ae_api.attendance_facade import (
    HttpHrAttendanceClient,
    register_attendance_facade_routes,
)
from nex_ae_api.route_auth import authorize_ae_facade_route_request
from nex_eos import (
    OrganizationMembershipInput,
    OrgUnitInput,
    PositionAssignmentInput,
    PositionInput,
    SqlAlchemyEosOrganizationRepository,
)
from nex_eos.employee_directory import (
    EmployeeProfileInput,
    SqlAlchemyEosEmployeeDirectoryRepository,
)
from nex_eos.hr_workforce_authority import EosHrWorkforceAuthorityService
from nex_hr.attendance_events import (
    AttendanceEventService,
    SqlAlchemyAttendanceEventStore,
)
from nex_hr.attendance_projection import (
    AttendanceProjectionService,
    SqlAlchemyAttendanceProjectionSource,
)
from nex_hr.attendance_review import AuthenticatedAttendanceReview
from nex_hr.work_authority import SqlAlchemyWorkAuthorityStore, WorkAuthorityService
from nex_runtime import issue_mock_service_token, issue_mock_user_token
from sqlalchemy import text
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import bridge
from test_nex_hr_mybee_w80_ca00za9cb_postgres import owner_component  # noqa: F401
from test_nex_hr_mybee_w80_ca00za9d7_postgres import (
    ACTIONS,
    EMPLOYEE,
    ISSUER,
    MONTH,
    NOW,
    TENANT,
    author_inputs,
    compose,
    reconcile,
    set_scopes,
)

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9E_POSTGRES_SMOKE") != "1",
    reason="Actual AE/owner attendance acceptance is opt-in",
)
ROOT = Path(__file__).resolve().parents[1]


def token(scopes):
    return issue_mock_user_token(
        tenant_id=TENANT,
        user_id=ISSUER,
        audience="nex-ae-api",
        scopes=("workspace:use", *scopes),
    ).access_token


def wire(runtime):
    set_scopes(runtime, ["workspace:use", "hr:attendance:self:read", *ACTIONS])
    runtime.wired.eos.state.eos_hr_workforce_authority = EosHrWorkforceAuthorityService(
        runtime.eos.sessions, runtime.eos.auth, clock=lambda: NOW
    )
    author_inputs(runtime, missing_out=False)
    commands = compose(runtime)
    for subject in (EMPLOYEE, ISSUER):
        reconcile(commands, subject)
    hr = runtime.wired.app
    hr.state.hr_authenticated_attendance_commands = commands
    projection = AttendanceProjectionService(
        SqlAlchemyAttendanceProjectionSource(
            runtime.owners["nex-hr"][1], clock=lambda: NOW
        )
    )
    hr.state.hr_authenticated_attendance_review = AuthenticatedAttendanceReview(
        commands.owner_client, projection, clock=lambda: NOW
    )
    service = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-hr",
        scopes=("service:call", "hr:attendance-projection:read", *ACTIONS),
    ).access_token
    ae = FastAPI()
    register_attendance_facade_routes(
        ae,
        hr_client=HttpHrAttendanceClient(
            "http://hr.component", service, transport=bridge(hr)
        ),
    )
    return ae, commands


def test_actual_public_ae_month_close_restart_replay_and_browser(
    request, record_testsuite_property
):
    runtime = request.getfixturevalue("owner_component")
    ae, _commands = wire(runtime)
    api = TestClient(ae)
    access = token(["hr:attendance:self:read", *ACTIONS])
    headers = {"Authorization": "Bearer " + access}
    context = api.get(
        "/api/v1/hr/attendance/context",
        params={"scope_kind": "COMPANY"},
        headers=headers,
    )
    assert context.status_code == 200, context.text
    assert context.json()["company_id"] == MONTH["company_id"]
    assert not any(
        key in context.json()
        for key in ("authorization", "actor_subject_id", "phone", "email")
    )
    review = api.get("/api/v1/hr/attendance/review", params=MONTH, headers=headers)
    assert review.status_code == 200 and review.json()["total_count"] == 0
    preview = api.post(
        "/api/v1/hr/attendance/periods:preview-close", json=MONTH, headers=headers
    )
    assert preview.status_code == 200, preview.text
    assert {row["employee_id"] for row in preview.json()["employee_snapshots"]} == {
        "EMP-1004",
        "HR-ISSUER",
    }
    command = {
        **MONTH,
        "operation_id": str(uuid4()),
        "expected_preview_hash": preview.json()["preview_hash"],
    }

    def close(_):
        return api.post(
            "/api/v1/hr/attendance/periods:close", json=command, headers=headers
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(close, range(8)))
    assert all(result.status_code == 200 for result in results), [
        r.text for r in results
    ]
    assert len({result.json()["close_id"] for result in results}) == 1
    runtime.owners["nex-hr"][0].dispose()
    runtime.wired.app.state.hr_authenticated_attendance_commands = compose(runtime)
    assert close(None).json()["replayed"]
    history = api.get(
        "/api/v1/hr/attendance/period-closes", params=MONTH, headers=headers
    )
    assert history.status_code == 200 and history.json()["total_count"] == 1
    reopen = {
        **MONTH,
        "operation_id": str(uuid4()),
        "expected_close_id": results[0].json()["close_id"],
        "reason": "Component correction review",
    }
    opened = api.post(
        "/api/v1/hr/attendance/periods:reopen", json=reopen, headers=headers
    )
    assert opened.status_code == 200, opened.text
    assert api.post(
        "/api/v1/hr/attendance/periods:reopen", json=reopen, headers=headers
    ).json()["replayed"]
    assert (
        api.get(
            "/api/v1/hr/attendance/review",
            params={**MONTH, "company_id": str(uuid4())},
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        api.post(
            "/api/v1/hr/attendance/periods:close",
            json={**command, "tenant_id": "OTHER"},
            headers=headers,
        ).status_code
        == 422
    )
    set_scopes(runtime, ["workspace:use"])
    assert close(None).status_code == 403
    set_scopes(runtime, ["workspace:use", "hr:attendance:self:read", *ACTIONS])

    if os.getenv("NEX_MYBEE_W80_CA00ZA9E_PLAYWRIGHT") == "1":

        @ae.get("/api/v1/auth/session")
        def browser_session(
            request: Request, authorization: str | None = Header(default=None)
        ):
            # Component identity bootstrap only; current authority is actual OA.
            admitted = authorize_ae_facade_route_request(
                request, authorization, required_user_scopes=("workspace:use",)
            )
            if isinstance(admitted, JSONResponse):
                return admitted
            context = admitted.browser_context
            auth = runtime.eos.auth.effective_authorization(
                tenant_id=context.tenant_id, subject_id=context.user_id
            )
            now = datetime.now(UTC)
            return {
                "browser_session_schema_version": "oa_browser_session.v1",
                "session_id": "component-" + context.user_id,
                "status": "ACTIVE",
                "issuer": "nex-oa",
                "audience": "nex-ae-api",
                "token_use": "user",
                "tenant_ref": {"type": "oa.tenant", "id": context.tenant_id},
                "subject_ref": {"type": "oa.user", "id": context.user_id},
                "display_name": "HR operator",
                "scopes": list(auth["scopes"]),
                "roles": list(auth["roles"]),
                "issued_at": now.isoformat(),
                "expires_at": (now + timedelta(minutes=10)).isoformat(),
                "auth_time": now.isoformat(),
                "metadata": {
                    "raw_token_included": False,
                    "service_token_included": False,
                    "password_included": False,
                    "browser_payload_owner_authoritative": False,
                    "claim_owner_authoritative": True,
                },
            }

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(ae, log_level="error", lifespan="off"))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and time.monotonic() < deadline:
                time.sleep(0.02)
            assert server.started
            result = subprocess.run(
                ["node", "scripts/runMyBeeW80Ca00Za9eAttendanceReview.mjs"],
                cwd=ROOT / "apps/nex-ae-web",
                env={
                    **os.environ,
                    "NEX_ATTENDANCE_COMPONENT_API": f"http://127.0.0.1:{port}",
                    "NEX_ATTENDANCE_COMPONENT_TOKEN": access,
                },
                capture_output=True,
                check=False,
                text=True,
                timeout=180,
            )
            assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
            record_testsuite_property(
                "playwright",
                "ACTUAL_AE_HTTP_OWNER_DB_COMPONENT_TEST_JWT_NOT_COMPOSE_TLS",
            )
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            sock.close()
            assert not thread.is_alive()
    with runtime.owners["nex-hr"][1]() as session:
        expected = 4 if os.getenv("NEX_MYBEE_W80_CA00ZA9E_PLAYWRIGHT") == "1" else 2
        assert (
            session.scalar(text("SELECT count(*) FROM hr_attendance_period_close"))
            == expected
        )
    record_testsuite_property(
        "evidence_level", "ACTUAL_FOUR_OWNER_POSTGRES_PUBLIC_AE_COMPONENT"
    )


def test_actual_team_scope_excludes_other_team_before_pagination(request):
    runtime = request.getfixturevalue("owner_component")
    ae, commands = wire(runtime)
    set_scopes(runtime, [*ACTIONS, "hr:attendance:team:read"])
    org = SqlAlchemyEosOrganizationRepository(runtime.eos.sessions)
    profiles = SqlAlchemyEosEmployeeDirectoryRepository(runtime.eos.sessions)
    team = profiles.get_profile(tenant_id=TENANT, subject_id=ISSUER)["org_unit_id"]
    root = org.resolve_subject_company_context(
        tenant_id=TENANT, subject_id=ISSUER, effective_at=NOW
    )["organization_lineage"][-1]["org_unit_id"]
    start = datetime(2026, 11, 1, tzinfo=UTC)
    position, assignment, other = [str(uuid4()) for _ in range(3)]
    org.create_position(PositionInput(TENANT, position, "TEAM_LEAD", team))
    org.assign_position(
        PositionAssignmentInput(
            TENANT, assignment, position, {"type": "oa.user", "id": ISSUER}, start
        )
    )
    org.create_org_unit(
        OrgUnitInput(
            TENANT, other, "OTHER", "Other team", "TEAM", start, parent_org_unit_id=root
        )
    )
    subject = "outside-" + uuid4().hex[:12]
    org.assign_membership(
        OrganizationMembershipInput(
            TENANT, str(uuid4()), other, {"type": "oa.user", "id": subject}, start
        )
    )
    profiles.create_or_replay(
        EmployeeProfileInput(
            TENANT,
            subject,
            subject,
            "Other employee",
            other,
            "Member",
            "other@example.test",
            "010-0000-0000",
        )
    )
    sessions = runtime.owners["nex-hr"][1]
    with sessions() as session:
        policy = session.scalar(text("SELECT policy_id FROM hr_work_schedule_policy"))
        source = session.scalar(text("SELECT source_id FROM hr_attendance_source"))
    WorkAuthorityService(SqlAlchemyWorkAuthorityStore(sessions)).assign_schedule(
        {
            "tenant_id": TENANT,
            "company_id": MONTH["company_id"],
            "employee_ref": subject,
            "operation_id": uuid4().hex,
            "policy_id": policy,
            "effective_from": "2026-11-01",
            "source_approval_ref": "component-input:assignment",
        }
    )
    events = AttendanceEventService(
        SqlAlchemyAttendanceEventStore(sessions), clock=lambda: NOW
    )
    events.map_identity(
        {
            "tenant_id": TENANT,
            "company_id": MONTH["company_id"],
            "employee_ref": subject,
            "operation_id": uuid4().hex,
            "source_id": source,
            "external_subject_ref": subject,
            "effective_from": "2026-11-01T00:00:00+09:00",
            "authority_ref": "component-input:identity",
        }
    )
    events.ingest(
        {
            "tenant_id": TENANT,
            "source_id": source,
            "source_event_id": uuid4().hex,
            "external_subject_ref": subject,
            "event_type": "ACCESS_IN",
            "occurred_at": "2026-11-12T09:00:00+09:00",
            "source_digest": "sha256:" + "9" * 64,
        },
        caller_service_id="nex-hr-attendance-collector",
    )
    assert reconcile(commands, subject)["review_state"] == "UNRESOLVED"
    api = TestClient(ae)
    company_headers = {"Authorization": "Bearer " + token(ACTIONS)}
    company = api.get(
        "/api/v1/hr/attendance/review",
        params={**MONTH, "scope_kind": "COMPANY"},
        headers=company_headers,
    )
    assert company.status_code == 200 and company.json()["total_count"] == 1
    headers = {"Authorization": "Bearer " + token(["hr:attendance:team:read"])}
    team_result = api.get(
        "/api/v1/hr/attendance/review",
        params={**MONTH, "scope_kind": "TEAM"},
        headers=headers,
    )
    assert team_result.status_code == 200, team_result.text
    assert team_result.json()["total_count"] == 0 and not team_result.json()["items"]
    roster = api.get(
        "/api/v1/hr/attendance/employees",
        params={**MONTH, "scope_kind": "TEAM"},
        headers=headers,
    )
    assert roster.status_code == 200, roster.text
    assert subject not in {row["employee_ref"] for row in roster.json()["items"]}
    assert (
        api.get(
            "/api/v1/hr/attendance/period-closes", params=MONTH, headers=headers
        ).status_code
        == 403
    )
