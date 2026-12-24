"""AE to real HR handlers over component transport; no installed trust claim."""

import json
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.attendance_facade import (
    HttpHrAttendanceClient,
    register_attendance_facade_routes,
)
from nex_hr.app import create_hr_app
from nex_hr.attendance_projection import (
    AttendanceProjectionService,
    InMemoryAttendanceProjectionSource,
)
from nex_hr.attendance_review import AuthenticatedAttendanceReview
from nex_runtime import issue_mock_service_token, issue_mock_user_token
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import bridge
from test_nex_hr_mybee_w80_ca00za9d1_authority_composition import (
    NOW,
    TENANT,
    month_payload,
    wire_runtime,
)
from test_nex_hr_mybee_w80_ca00za9e_review import context_value

ACTIONS = [
    "hr:attendance:self:read",
    "hr:attendance:team:read",
    "hr:attendance:review",
    "hr:attendance-period:preview",
    "hr:attendance-period:close",
    "hr:attendance-period:reopen",
]


def setup(scopes=ACTIONS):
    commands, calls = wire_runtime()
    native = commands.owner_client.transport.handle_request

    def send(request):
        if request.url.path.endswith("attendance-context:resolve"):
            query = json.loads(request.content)
            return httpx.Response(
                200,
                json=context_value(
                    **query, actor_subject_id=request.headers["X-NeX-Subject-Id"]
                ),
            )
        return native(request)

    commands.owner_client = replace(
        commands.owner_client, transport=httpx.MockTransport(send)
    )
    hr = create_hr_app(environ={})
    hr.state.hr_authenticated_attendance_commands = commands
    hr.state.hr_authenticated_attendance_review = AuthenticatedAttendanceReview(
        commands.owner_client,
        AttendanceProjectionService(InMemoryAttendanceProjectionSource()),
        clock=lambda: NOW,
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
    user = issue_mock_user_token(
        tenant_id=TENANT,
        user_id="actor",
        audience="nex-ae-api",
        scopes=("workspace:use", *scopes),
    ).access_token
    return TestClient(ae), {"Authorization": "Bearer " + user}, commands, calls


def period():
    return {
        key: value for key, value in month_payload().items() if key != "operation_id"
    }


def post(api, headers, operation, payload):
    return api.post(
        "/api/v1/hr/attendance/periods:" + operation, json=payload, headers=headers
    )


def test_preview_close_replay_reopen_and_strict_browser_confirmation():
    api, headers, commands, _ = setup()
    preview = post(api, headers, "preview-close", period())
    assert preview.status_code == 200, preview.text
    assert preview.json()["employee_snapshots"][0]["employee_id"]
    payload = {
        **period(),
        "operation_id": str(uuid4()),
        "expected_preview_hash": preview.json()["preview_hash"],
    }
    closed = post(api, headers, "close", payload)
    assert (
        closed.status_code == 200 and closed.headers["cache-control"] == "no-store"
    ), closed.text
    assert post(api, headers, "close", payload).json()["replayed"]
    reopen = {
        **period(),
        "operation_id": str(uuid4()),
        "expected_close_id": closed.json()["close_id"],
        "reason": "Correction input " * 30 + "confirmed",
    }
    opened = post(api, headers, "reopen", reopen)
    assert opened.status_code == 200 and opened.json()["close_state"] == "REOPENED"
    assert post(api, headers, "reopen", reopen).json()["replayed"]
    assert len(commands.monthly.store.closes) == 2
    assert "authority_hash" not in closed.text and "snapshots" not in closed.json()


@pytest.mark.parametrize(
    "operation,payload",
    [
        ("preview-close", {**period(), "tenant_id": "other"}),
        ("preview-close", {**period(), "roster_receipt": {}}),
        ("preview-close", {**period(), "period_end": "2026-11-29"}),
        ("close", period()),
        ("close", {**period(), "expected_preview_hash": "wrong"}),
        (
            "reopen",
            {
                **period(),
                "operation_id": str(uuid4()),
                "expected_close_id": str(uuid4()),
                "reason": "   ",
            },
        ),
    ],
)
def test_browser_cannot_forge_owner_receipts_or_skip_confirmation(operation, payload):
    api, headers, commands, calls = setup()
    assert post(api, headers, operation, payload).status_code == 422
    assert not calls and not commands.monthly.store.closes


@pytest.mark.parametrize("operation", ["preview-close", "close", "reopen"])
def test_period_actions_require_the_exact_user_scope(operation):
    api, headers, commands, calls = setup(["hr:attendance:team:read"])
    payload = {
        **period(),
        **(
            {
                "operation_id": str(uuid4()),
                "expected_preview_hash": "sha256:" + "a" * 64,
            }
            if operation == "close"
            else {
                "operation_id": str(uuid4()),
                "expected_close_id": str(uuid4()),
                "reason": "Correction",
            }
            if operation == "reopen"
            else {}
        ),
    }
    assert post(api, headers, operation, payload).status_code == 403
    assert not calls and not commands.monthly.store.closes


def test_stale_preview_and_upstream_denial_are_not_successful_empty_results():
    api, headers, commands, _ = setup()
    preview = post(api, headers, "preview-close", period()).json()
    commands.monthly.source.rows[0]["semantic_hash"] = "sha256:" + "9" * 64
    result = post(
        api,
        headers,
        "close",
        {
            **period(),
            "operation_id": str(uuid4()),
            "expected_preview_hash": preview["preview_hash"],
        },
    )
    assert result.status_code == 409
    commands.owner_client = replace(
        commands.owner_client,
        transport=httpx.MockTransport(lambda _: httpx.Response(403)),
    )
    assert post(api, headers, "preview-close", period()).status_code == 403
    assert not commands.monthly.store.closes


def test_team_view_never_reads_company_history_or_company_queue():
    api, headers, _, _ = setup(["hr:attendance:team:read"])
    assert (
        api.get(
            "/api/v1/hr/attendance/review", params=period(), headers=headers
        ).status_code
        == 200
    )
    assert (
        api.get(
            "/api/v1/hr/attendance/employees", params=period(), headers=headers
        ).status_code
        == 200
    )
    assert (
        api.get(
            "/api/v1/hr/attendance/review",
            params={**period(), "scope_kind": "COMPANY"},
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        api.get(
            "/api/v1/hr/attendance/period-closes", params=period(), headers=headers
        ).status_code
        == 403
    )
    assert (
        api.get(
            "/api/v1/hr/attendance/context",
            params={"scope_kind": "TEAM"},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        api.get(
            "/api/v1/hr/attendance/context",
            params={"scope_kind": "COMPANY"},
            headers=headers,
        ).status_code
        == 403
    )


def test_context_self_denial_and_history_bound_period():
    api, headers, _, _ = setup()
    assert api.get("/api/v1/hr/attendance/context", headers=headers).status_code == 200
    assert (
        api.get(
            "/api/v1/hr/attendance/context",
            params={"scope_kind": "invalid"},
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        api.get(
            "/api/v1/hr/attendance/period-closes", params=period(), headers=headers
        ).status_code
        == 200
    )
    assert (
        api.get("/api/v1/hr/attendance/period-closes", params=period()).status_code
        == 401
    )
    api, headers, _, _ = setup([])
    assert api.get("/api/v1/hr/attendance/context", headers=headers).status_code == 403


@pytest.mark.parametrize(
    "change",
    [
        {"tenant_id": "other"},
        {"operation_id": "other"},
        {"decided_by": "other"},
        {"close_id": None},
    ],
)
def test_cross_scope_or_malformed_period_response_is_rejected(change):
    api, headers, commands, _ = setup()
    preview = post(api, headers, "preview-close", period()).json()
    close = commands.monthly.close

    def changed(payload):
        return {**close(payload), **change}

    commands.monthly.close = changed
    # dataclasses.replace intentionally rebinds the engine; use the HTTP consumer
    # directly for malformed-owner-response isolation instead of bypassing it.
    app = FastAPI()
    body = {
        **period(),
        "tenant_id": TENANT,
        "operation_id": str(uuid4()),
        "decided_by": "actor",
        **change,
    }
    source = HttpHrAttendanceClient(
        "http://hr.component",
        "component-token",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body)),
    )
    register_attendance_facade_routes(app, hr_client=source)
    result = post(
        TestClient(app),
        headers,
        "close",
        {
            **period(),
            "operation_id": body["operation_id"]
            if change.get("operation_id") is None
            else str(uuid4()),
            "expected_preview_hash": preview["preview_hash"],
        },
    )
    assert result.status_code == 502
