from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.attendance_facade import (
    AttendanceFacadeError,
    register_attendance_facade_routes,
)
from nex_runtime import issue_mock_service_token, issue_mock_user_token
from test_nex_hr_mybee_w80_ca00za9cb_entitlements import command


class Client:
    def __init__(self, change=None, error=None):
        self.change = change or {}
        self.error = error
        self.calls = []

    def project(self, path, **values):
        self.calls.append((path, values))
        if self.error:
            raise self.error
        payload = values["payload"]
        return {
            "schema_version": "hr.leave-entitlement-result.v1",
            "tenant_id": values["tenant_id"],
            "company_id": payload["company_id"],
            "employee_ref": payload["employee_ref"],
            "command_id": payload["command_id"],
            "canonical_operation_id": "HR.LEAVE_ENTITLEMENT."
            + path.split(":")[-1].upper(),
            "effect_receipt_id": str(uuid4()),
            "leave_event_id": str(uuid4()),
            "effect_semantic_hash": "sha256:" + "a" * 64,
            "replayed": False,
            **self.change,
        }


def setup(client=None):
    app = FastAPI()
    client = client or Client()
    register_attendance_facade_routes(app, hr_client=client)
    return TestClient(app), client


def headers(*scopes):
    token = issue_mock_user_token(
        tenant_id="tenant-from-session",
        user_id="issuer-from-session",
        audience="nex-ae-api",
        scopes=("workspace:use", *scopes),
    ).access_token
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("operation", ["issue", "adjust"])
def test_public_commands_bind_session_identity_and_forward_only_typed_input(operation):
    api, client = setup()
    payload = command()
    if operation == "adjust":
        payload.update(
            source_kind="CORRECTION", prior_event_id=str(uuid4()), quantity_minutes=-10
        )
    result = api.post(
        "/api/v1/hr/leave-entitlements:" + operation,
        json=payload,
        headers=headers("hr:leave-entitlement:" + operation),
    )
    assert result.status_code == 200, result.text
    assert result.headers["Cache-Control"] == "no-store"
    assert client.calls[0][1]["tenant_id"] == "tenant-from-session"
    assert client.calls[0][1]["subject_id"] == "issuer-from-session"
    assert "actor_subject_id" not in client.calls[0][1]["payload"]


def test_anonymous_unprivileged_and_body_identity_forgery_do_not_reach_hr():
    api, client = setup()
    path = "/api/v1/hr/leave-entitlements:issue"
    assert api.post(path, json=command()).status_code == 401
    assert api.post(path, json=command(), headers=headers()).status_code == 403
    assert (
        api.post(
            path,
            json=command(tenant_id="forged"),
            headers=headers("hr:leave-entitlement:issue"),
        ).status_code
        == 422
    )
    assert (
        api.post(
            path,
            json=command(authority_receipt={}),
            headers=headers("hr:leave-entitlement:issue"),
        ).status_code
        == 422
    )
    token = issue_mock_service_token(
        service_id="nex-eos",
        audience="nex-ae-api",
        scopes=("service:call", "workspace:use", "hr:leave-entitlement:issue"),
    ).access_token
    assert (
        api.post(
            path, json=command(), headers={"Authorization": f"Bearer {token}"}
        ).status_code
        == 403
    )
    assert client.calls == []


@pytest.mark.parametrize(
    "change",
    [
        {"tenant_id": "wrong"},
        {"company_id": str(uuid4())},
        {"employee_ref": "wrong"},
        {"command_id": str(uuid4())},
        {"canonical_operation_id": "HR.LEAVE_ENTITLEMENT.ADJUST"},
        {"effect_receipt_id": "not-a-uuid"},
    ],
)
def test_wrong_or_malformed_hr_result_is_not_published(change):
    api, _ = setup(Client(change=change))
    result = api.post(
        "/api/v1/hr/leave-entitlements:issue",
        json=command(),
        headers=headers("hr:leave-entitlement:issue"),
    )
    assert result.status_code == 502


def test_hr_authority_denial_and_availability_preserve_status():
    for status in (403, 409, 503):
        api, _ = setup(
            Client(error=AttendanceFacadeError(status, "hr.denied", "Denied"))
        )
        result = api.post(
            "/api/v1/hr/leave-entitlements:issue",
            json=command(),
            headers=headers("hr:leave-entitlement:issue"),
        )
        assert result.status_code == status
