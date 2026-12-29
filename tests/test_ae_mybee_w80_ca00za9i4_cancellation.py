"""Facade fault vectors, not installed OA-session or owner acceptance."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.electronic_approval_facade import ElectronicApprovalFacadeError
from nex_ae_api.hr_leave_cancellation_facade import register_hr_cancellation_facade
from nex_runtime import issue_mock_user_token

ID = str(uuid4())
BASE = "/api/v1/hr/leave-cancellations/"


def api(body=None, *, scopes=("hr:leave:cancel",), error=None):
    calls = []

    def request(*args, **kwargs):
        calls.append((args, kwargs))
        if error:
            raise error
        return body, 200

    app = FastAPI()
    register_hr_cancellation_facade(app, client=SimpleNamespace(request=request))
    token = issue_mock_user_token(
        tenant_id="T100",
        user_id="owner",
        audience="nex-ae-api",
        scopes=("workspace:use", *scopes),
    ).access_token
    return TestClient(app), {"Authorization": "Bearer " + token}, calls


@pytest.mark.parametrize(
    "path", ["originals", "originals/" + ID, ID, ID + "/effect-status"]
)
def test_missing_or_wrong_action_never_reaches_owner(path):
    client, headers, calls = api(scopes=())
    assert client.get(BASE + path).status_code == 401
    assert client.get(BASE + path, headers=headers).status_code == 403
    assert not calls


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        {},
        {"tenant_id": "other", "actor_subject_id": "owner", "items": []},
        {"tenant_id": "T100", "actor_subject_id": "other", "items": []},
        {
            "tenant_id": "T100",
            "actor_subject_id": "owner",
            "items": [{"document_id": ID, "title": 10}],
        },
        {
            "tenant_id": "T100",
            "actor_subject_id": "owner",
            "items": [],
            "next_cursor": "invalid",
        },
    ],
)
def test_malformed_or_cross_owner_list_fails_closed(body):
    client, headers, _ = api(body)
    reply = client.get(BASE + "originals", headers=headers)
    assert reply.status_code == 502
    assert reply.headers["Cache-Control"] == "no-store"


def test_list_selector_and_current_identity_only():
    body = {
        "tenant_id": "T100",
        "actor_subject_id": "owner",
        "items": [{"document_id": ID, "title": "Annual leave"}],
        "next_cursor": ID,
    }
    client, headers, calls = api(body)
    reply = client.get(BASE + "originals?cursor=" + ID, headers=headers)
    assert reply.status_code == 200
    assert calls[0][1]["subject_id"] == "owner"
    assert calls[0][1]["params"] == [("cursor", ID)]
    assert reply.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    "field", ["actor_subject_id", "company_id", "authority", "period_start"]
)
def test_browser_cannot_supply_owner_authority(field):
    client, headers, calls = api()
    reply = client.post(
        BASE + ID + ":retry-effect",
        headers=headers,
        json={
            "request_id": str(uuid4()),
            "event_id": str(uuid4()),
            "event_payload_hash": "sha256:" + "a" * 64,
            "expected_attempt_count": 5,
            "reason": "dependency recovered",
            field: "injected",
        },
    )
    assert reply.status_code == 422 and not calls


def test_typed_owner_error_is_not_malformed_response():
    client, headers, _ = api(
        error=ElectronicApprovalFacadeError(409, "owner.closed", "Period closed")
    )
    reply = client.get(BASE + "originals", headers=headers)
    assert reply.status_code == 409 and reply.json()["error_code"] == "owner.closed"


@pytest.mark.parametrize(
    "field",
    [
        "tenant_id",
        "actor_subject_id",
        "document_id",
        "company_id",
        "state",
        "document_type_code",
    ],
)
def test_draft_receipt_must_be_owner_and_command_bound(field):
    request = {
        "original_document_id": str(uuid4()),
        "original_document_revision": 1,
        "original_document_content_hash": "sha256:" + "a" * 64,
        "targets": [{"original_effect_id": str(uuid4()), "quantity_minutes": 120}],
        "reason": "Schedule changed",
    }
    payload = {
        "document_id": ID,
        "revision_id": str(uuid4()),
        "definition_id": str(uuid4()),
        "title": "Cancellation",
        "payload": request,
    }
    body = {
        "tenant_id": "T100",
        "owner_subject_id": "owner",
        "document_id": ID,
        "company_id": str(uuid4()),
        "state": "DRAFT",
        "document_type_code": "HR.LEAVE.CANCEL",
    }
    key = "owner_subject_id" if field == "actor_subject_id" else field
    body[key] = "invalid"
    client, headers, _ = api(body)
    reply = client.post(
        "/api/v1/electronic-approval/leave-cancellations", headers=headers, json=payload
    )
    assert reply.status_code == 502
