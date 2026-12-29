"""Focused transport/projection faults; no mocked authority is acceptance proof."""

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos import hr_leave_cancellation_entry as owner
from nex_eos.hr_leave_cancellation_api import register_hr_cancellation_routes
from nex_eos.hr_leave_cancellation_basis import EosHrLeaveBasisError
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_leave_cancellation_contracts import CANCELLATION_SCOPE
from nex_runtime.service_token_admission import ServiceTokenAdmissionRuntime
from sqlalchemy.exc import SQLAlchemyError
from test_nex_eos_mybee_w80_ca00j4_electronic_approval_api import (
    COMPANY_ID,
    DOCUMENT_ID,
    SUBJECT,
    TENANT,
    _client,
    _document,
)
from test_nex_hr_mybee_w80_ca00za9i3_cancellation import source_for
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import HASH, NOW
from test_nex_runtime_service_token_admission import _token, _verifier
from test_nex_runtime_service_token_admission import signing_runtime as _signing_runtime

signing_runtime = _signing_runtime


def signed_api(signing, *, entry=None, service="nex-ae-api", scope=CANCELLATION_SCOPE):
    app = FastAPI()
    app.state.service_token_admission = ServiceTokenAdmissionRuntime(
        expected_audience="nex-eos",
        rollout_profile="SIGNED_ONLY",
        signed_verifier=_verifier(signing),
        clock=lambda: 600,
    )
    app.state.eos_hr_cancellation_entry = entry
    register_hr_cancellation_routes(app)
    headers = {
        "Authorization": "Bearer "
        + _token(
            signing,
            aud="nex-eos",
            sub="service:" + service,
            service_id=service,
            scope="service:call " + scope,
        ),
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": SUBJECT,
    }
    return TestClient(app), headers


@pytest.mark.parametrize(
    "failure",
    ["missing", "wrong-service", "scope", "dependency", "typed", "sql", "invalid"],
)
def test_new_read_route_admission_and_dependency_refusals(signing_runtime, failure):
    def failed(**kwargs):
        raise {
            "typed": EosHrLeaveBasisError("UNIT_DENIED", "denied", 409),
            "sql": SQLAlchemyError("private DSN"),
            "invalid": ValueError("private malformed response"),
        }[failure]

    entry = (
        SimpleNamespace(list_originals=failed)
        if failure in {"typed", "sql", "invalid"}
        else None
    )
    api, headers = signed_api(
        signing_runtime,
        entry=entry,
        service="nex-hr" if failure == "wrong-service" else "nex-ae-api",
        scope="other:scope" if failure == "scope" else CANCELLATION_SCOPE,
    )
    reply = api.get(
        "/internal/v1/hr/leave-cancellations/originals",
        headers={k: v for k, v in headers.items() if k != "Authorization"}
        if failure == "missing"
        else headers,
    )
    assert (
        reply.status_code
        == {
            "missing": 401,
            "wrong-service": 403,
            "scope": 403,
            "dependency": 503,
            "typed": 409,
            "sql": 503,
            "invalid": 422,
        }[failure]
    ), reply.text
    assert "private" not in reply.text and reply.headers["Cache-Control"] == "no-store"


def test_mock_is_not_a_cancellation_service_identity():
    app = FastAPI()
    app.state.service_token_admission = ServiceTokenAdmissionRuntime(
        expected_audience="nex-eos", rollout_profile="TEST_MOCK"
    )
    register_hr_cancellation_routes(app)
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-eos",
        scopes=("service:call", CANCELLATION_SCOPE),
    ).access_token
    reply = TestClient(app).get(
        "/internal/v1/hr/leave-cancellations/originals",
        headers={
            "Authorization": "Bearer " + token,
            "X-NeX-Tenant-Id": TENANT,
            "X-NeX-Subject-Id": SUBJECT,
        },
    )
    assert reply.status_code == 403


@pytest.mark.parametrize("route", ["list", "get"])
@pytest.mark.parametrize(
    "failure", ["service-denied", "missing", "action", "owner", "allowed", "company"]
)
def test_generic_reads_do_not_leak_cancellation_when_current_authority_changes(
    monkeypatch, route, failure
):
    api, headers = _client()
    if failure == "service-denied":
        token = issue_mock_service_token(
            service_id="nex-ae-api",
            audience="nex-eos",
            scopes=("service:call", CANCELLATION_SCOPE),
        ).access_token
        headers["Authorization"] = "Bearer " + token
    value = {
        **_document(),
        "document_type_code": "HR.LEAVE.CANCEL",
        "company_id": COMPANY_ID,
    }
    api.app.state.eos_electronic_approval_documents = SimpleNamespace(
        list_owner=lambda **_: [value], get_owner=lambda **_: value
    )
    if failure != "service-denied":
        monkeypatch.setattr(
            "nex_eos.hr_leave_cancellation_api.admit_cancellation_caller",
            lambda *_: SimpleNamespace(),
        )

    def current(*_):
        if failure in {"action", "owner"}:
            raise EosHrLeaveBasisError(
                "UNIT_DENIED", "denied", 403 if failure == "action" else 503
            )
        return (str(uuid4()) if failure == "company" else COMPANY_ID), HASH

    api.app.state.eos_hr_cancellation_entry = (
        None if failure == "missing" else SimpleNamespace(current=current)
    )
    reply = api.get(
        "/internal/v1/electronic-approval/documents"
        + ("/" + DOCUMENT_ID if route == "get" else ""),
        headers=headers,
    )
    expected = (
        403
        if failure == "service-denied"
        or (route == "get" and failure in {"action", "company"})
        else 503
        if failure in {"missing", "owner"}
        else 200
    )
    assert reply.status_code == expected, reply.text
    if expected == 200 and failure in {"action", "company"}:
        assert reply.json()["items"] == []


@pytest.mark.parametrize("command", ["revise", "cancel", "select"])
def test_generic_commands_cannot_bypass_typed_cancellation_dispatch(
    monkeypatch, command
):
    api, headers = _client()
    api.app.state.eos_electronic_approval_documents.get_owner = lambda **_: {
        **_document(),
        "document_type_code": "HR.LEAVE.CANCEL",
    }
    monkeypatch.setattr(
        "nex_eos.hr_leave_cancellation_api.admit_cancellation_caller",
        lambda *_: SimpleNamespace(),
    )

    def denied(**_):
        raise EosHrLeaveBasisError("UNIT_EXACT_REVISION_DENIED", "stale", 409)

    api.app.state.eos_hr_cancellation_entry = SimpleNamespace(
        revise=denied, cancel=denied
    )
    path = "/internal/v1/electronic-approval/documents/" + DOCUMENT_ID
    reply = (
        api.patch(path, headers=headers, json={})
        if command == "revise"
        else api.post(
            path + (":cancel" if command == "cancel" else ":select-approval-line"),
            headers=headers,
            json={},
        )
    )
    assert reply.status_code == 409, reply.text


@pytest.mark.parametrize(
    "failure", ["unproven", "wrong-type", "wrong-company", "wrong-state"]
)
def test_original_selection_never_uses_unapproved_or_foreign_document(
    monkeypatch, failure
):
    entry = owner.EosHrCancellationEntry(None, None, None, None)
    entry.current = lambda *_: (COMPANY_ID, HASH)
    value = {
        **_document(),
        "company_id": COMPANY_ID,
        "document_type_code": "HR.LEAVE.REQUEST",
        "state": "APPROVED",
    }
    if failure == "wrong-type":
        value["document_type_code"] = "GENERAL.MEMO.PROPOSE"
    if failure == "wrong-company":
        value["company_id"] = str(uuid4())
    if failure == "wrong-state":
        value["state"] = "SUBMITTED"
    monkeypatch.setattr(
        owner,
        "SqlAlchemyEosElectronicApprovalDocumentRepository",
        lambda _: SimpleNamespace(get_owner=lambda **_: value),
    )
    if failure == "unproven":
        monkeypatch.setattr(
            owner,
            "SqlAlchemyEosElectronicApprovalCatalogRepository",
            lambda _: SimpleNamespace(get_definition=lambda **_: {}),
        )
        monkeypatch.setattr(owner, "effect_requests", lambda *_: [])
    with pytest.raises(EosHrLeaveBasisError):
        entry.original(
            tenant_id=TENANT, actor_subject_id=SUBJECT, document_id=DOCUMENT_ID
        )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"expected_version": True},
        {"expected_version": 0},
        {"expected_version": 1, "employee_ref": "injected"},
    ],
)
def test_cancel_draft_is_exact_cas_not_approved_leave_mutation(payload):
    with pytest.raises(ValueError):
        owner.EosHrCancellationEntry(None, None, None, None).cancel(
            tenant_id=TENANT,
            actor_subject_id=SUBJECT,
            document_id=DOCUMENT_ID,
            payload=payload,
        )


@pytest.mark.parametrize(
    "failure",
    [
        "state",
        "event",
        "delivery",
        "counter",
        "code",
        "history-limit",
        "not-ready",
        "cas",
    ],
)
def test_recovery_refuses_stale_unready_or_racing_commands_without_ledger_changes(
    monkeypatch, failure
):
    source = source_for()
    doc = {
        "document_id": str(source.authority.document_id),
        "company_id": str(source.authority.company_id),
        "submitted_revision_no": 1,
        "state": "DRAFT" if failure == "state" else "APPROVED",
    }
    sessions, session = MagicMock(), MagicMock()
    sessions.begin.return_value.__enter__.return_value = session
    session.execute.return_value.rowcount = 0
    entry = owner.EosHrCancellationEntry(
        sessions,
        None,
        None,
        SimpleNamespace(
            resolve=lambda _: SimpleNamespace(
                retry_ready=failure != "not-ready", source_hash=HASH
            )
        ),
        clock=lambda: NOW,
    )
    entry._document = lambda *_a, **_kw: (doc, HASH)
    entry._outbox = lambda *_a, **_kw: {
        "outbox_id": str(uuid4()),
        "recovery_history": [{}] * 32 if failure == "history-limit" else [],
        "delivery_state": "PUBLISHED" if failure == "delivery" else "BLOCKED",
        "attempt_count": 4 if failure == "counter" else 5,
        "last_error_code": "INVALID_SOURCE"
        if failure == "code"
        else "EOS_OUTBOX_ACK_UNCONFIRMED",
        "blocked_at": NOW,
    }
    if failure == "history-limit":
        entry._outbox = lambda *_a, **_kw: {
            "outbox_id": str(uuid4()),
            "recovery_history": [{"request_id": str(uuid4())} for _ in range(32)],
            "delivery_state": "BLOCKED",
            "attempt_count": 5,
            "last_error_code": "EOS_OUTBOX_ACK_UNCONFIRMED",
            "blocked_at": NOW,
        }
    monkeypatch.setattr(
        owner,
        "EosHrCancellationSource",
        lambda _: SimpleNamespace(get=lambda **_: source),
    )
    payload = {
        "request_id": str(uuid4()),
        "event_id": str(uuid4())
        if failure == "event"
        else str(source.delivery.event_id),
        "event_payload_hash": source.delivery.event_payload_hash,
        "expected_attempt_count": 5,
        "reason": "dependency rechecked",
    }
    with pytest.raises(EosHrLeaveBasisError):
        entry.retry(
            tenant_id=source.authority.tenant_id,
            actor_subject_id="operator",
            document_id=doc["document_id"],
            payload=payload,
        )
    if failure != "cas":
        session.execute.assert_not_called()


@pytest.mark.parametrize("failure", ["missing", "company", "owner", "operation"])
def test_current_document_lookup_never_widens_scope(failure):
    session, sessions = MagicMock(), MagicMock()
    sessions.return_value.__enter__.return_value = session
    value = {
        "document_type_code": "HR.LEAVE.CANCEL",
        "company_id": COMPANY_ID,
        "owner_subject_id": SUBJECT,
    }
    if failure == "company":
        value["company_id"] = str(uuid4())
    if failure == "owner":
        value["owner_subject_id"] = "other"
    if failure == "operation":
        value["document_type_code"] = "HR.LEAVE.REQUEST"
    session.execute.return_value.mappings.return_value.one_or_none.return_value = (
        None if failure == "missing" else value
    )
    entry = owner.EosHrCancellationEntry(sessions, None, None, None)
    entry.current = lambda *_: (COMPANY_ID, HASH)
    with pytest.raises(EosHrLeaveBasisError) as error:
        entry._document(TENANT, SUBJECT, DOCUMENT_ID)
    assert error.value.status_code == 404


@pytest.mark.parametrize("locked", [False, True])
def test_missing_outbox_is_not_an_implicit_applied_effect(locked):
    session = MagicMock()
    session.execute.return_value.mappings.return_value.one_or_none.return_value = None
    with pytest.raises(EosHrLeaveBasisError):
        owner.EosHrCancellationEntry._outbox(session, TENANT, DOCUMENT_ID, lock=locked)


def test_published_without_proven_hr_receipt_is_rejected(monkeypatch):
    source = source_for()
    sessions = MagicMock()
    entry = owner.EosHrCancellationEntry(
        sessions,
        None,
        None,
        SimpleNamespace(resolve=lambda _: SimpleNamespace(application_state="PENDING")),
    )
    entry._document = lambda *_a, **_kw: (
        {
            "document_id": str(source.authority.document_id),
            "company_id": str(source.authority.company_id),
            "current_revision_no": 1,
            "submitted_revision_no": 1,
            "state": "APPROVED",
        },
        HASH,
    )
    entry._outbox = lambda *_: {"delivery_state": "PUBLISHED"}
    monkeypatch.setattr(
        owner,
        "EosHrCancellationSource",
        lambda _: SimpleNamespace(get=lambda **_: source),
    )
    with pytest.raises(ValueError, match="no proven HR receipt"):
        entry.status(
            tenant_id=source.authority.tenant_id,
            actor_subject_id=SUBJECT,
            document_id=source.authority.document_id,
        )


def test_approval_preview_never_accepts_browser_authority_fields():
    with pytest.raises(ValueError):
        owner.EosHrCancellationEntry(None, None, None, None).approval_preview(
            tenant_id=TENANT,
            actor_subject_id=SUBJECT,
            document_id=DOCUMENT_ID,
            payload={"authority_hash": HASH},
        )


@pytest.mark.parametrize("failure", ["service", "dependency"])
def test_generic_create_never_falls_back_from_unavailable_cancellation_owner(
    monkeypatch, failure
):
    api, headers = _client()
    api.app.state.eos_electronic_approval_catalog.get_definition = lambda **_: {
        "document_type_code": "HR.LEAVE.CANCEL"
    }
    if failure == "dependency":
        monkeypatch.setattr(
            "nex_eos.hr_leave_cancellation_api.admit_cancellation_caller",
            lambda *_: SimpleNamespace(),
        )
    response = api.post(
        "/internal/v1/electronic-approval/documents",
        headers=headers,
        json={"definition_id": DOCUMENT_ID},
    )
    assert response.status_code == (401 if failure == "service" else 503)
