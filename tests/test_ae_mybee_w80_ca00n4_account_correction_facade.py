from __future__ import annotations

import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api import approval_facade
from nex_ae_api.approval_facade import (
    ApprovalFacadeError,
    HttpEosAccountingDisplayClient,
    register_approval_facade_routes,
)
from nex_eos.accounting_account_corrections import (
    accounting_account_correction_payload_hash,
)
from nex_runtime import issue_mock_user_token

TENANT = "tenant-ca00n"
SUBJECT = "accounting-approver"
GATE_ID = "20000000-0000-4000-8000-000000000001"
CASE_ID = "20000000-0000-4000-8000-000000000002"
CANDIDATE_ID = "20000000-0000-4000-8000-000000000003"
RETURN_EVENT_ID = "20000000-0000-4000-8000-000000000004"
CANDIDATE_HASH = "sha256:" + "a" * 64


def _detail():
    return {
        "schema_version": "wc_approval_gate_detail.v1",
        "gate": {
            "schema_version": "human_gate_view.p8.v1",
            "gate_id": GATE_ID,
            "approval_domain": "BUSINESS_FORMAL",
            "state": "PENDING",
            "title": "전표 승인",
            "summary": "회계 전표를 검토합니다.",
            "action_ref": f"/api/v1/approval-gates/{GATE_ID}",
            "approval_provider_type": "EOS",
            "approval_target_ref": f"eos.scoped-approval-case:{CASE_ID}",
            "business_operation_id": "operation-ca00n",
            "expires_at": None,
            "formal_approval": {
                "schema_version": "business_formal_gate_view.p8.v1",
                "current_stage": 1,
                "stage_count": 1,
                "requested_role": "FINANCE_MANAGER",
                "eos_target_ref": f"eos.scoped-approval-case:{CASE_ID}",
                "org_unit_id": None,
                "project_id": "VO00D260001",
                "terminal_state": None,
            },
        },
        "created_at": "2026-12-03T01:00:00Z",
        "version": 1,
        "decision_options": ["APPROVE", "REJECT"],
    }


def _document():
    return {
        "schema_version": "eos_accounting_document_projection.v1",
        "tenant_id": TENANT,
        "candidate_id": CANDIDATE_ID,
        "candidate_revision": 3,
        "candidate_hash": CANDIDATE_HASH,
        "company_id": "company-ca00n",
        "project_code": "VO00D260001",
        "approved_document_ref": "eos.approved-document-envelope:ca00n",
        "recognition_date": "2026-12-03",
        "currency": "KRW",
        "requester_subject_id": "requester-ca00n",
        "approval_case_id": CASE_ID,
        "approval_state": "PENDING",
        "lines": [
            {
                "line_no": 1,
                "account_code": "520100",
                "account_name": "외주인건비",
                "description": "외주 인건비",
                "debit": "125000.0000",
                "credit": "0.0000",
                "currency": "KRW",
            },
            {
                "line_no": 2,
                "account_code": "210200",
                "account_name": "미지급금",
                "description": None,
                "debit": "0.0000",
                "credit": "125000.0000",
                "currency": "KRW",
            },
        ],
        "totals": {
            "debit": "125000.0000",
            "credit": "125000.0000",
            "difference": "0.0000",
            "balanced": True,
        },
    }


class Wc:
    def __init__(self):
        self.decisions = []

    def get_gate(self, *_args, **_kwargs):
        return _detail()

    def list_gates(self, **_kwargs):
        raise AssertionError("not used")

    def decide_gate(self, gate_id, payload, **_kwargs):
        self.decisions.append((gate_id, dict(payload)))
        return (
            {
                "schema_version": "wc_approval_decision.v1",
                "approval_work_item_id": gate_id,
                "decision": "REJECT",
                "decision_comment": payload["decision_comment"],
            },
            201,
        )


class Eos:
    def __init__(self):
        self.command = None

    def get_case_display(self, case_id, **_kwargs):
        assert case_id == CASE_ID
        return _document()

    def get_candidate_display(self, *_args, **_kwargs):
        raise AssertionError("case display expected")

    def get_candidate_review(self, candidate_id, **_kwargs):
        assert candidate_id == CANDIDATE_ID
        return {
            "schema_version": "eos_candidate_review.v1",
            "tenant_id": TENANT,
            "candidate_id": CANDIDATE_ID,
            "state": "RETURNED_FOR_CORRECTION",
            "candidate_version": 4,
            "current_revision_no": 3,
            "events": [
                {
                    "event_id": RETURN_EVENT_ID,
                    "candidate_id": CANDIDATE_ID,
                    "candidate_revision": 3,
                    "candidate_hash": CANDIDATE_HASH,
                    "transition_kind": "RETURN",
                    "to_state": "RETURNED_FOR_CORRECTION",
                    "resulting_version": 4,
                    "actor_subject_id": SUBJECT,
                    "reason": "계정과목을 외주용역비로 변경합니다.",
                }
            ],
        }

    def correct_candidate_accounts(self, candidate_id, payload, **_kwargs):
        assert candidate_id == CANDIDATE_ID
        self.command = dict(payload)
        return (
            {
                "candidate_ref": {
                    "type": "eos.voucher_candidate",
                    "id": CANDIDATE_ID,
                    "state": "DRAFT",
                    "version": 5,
                },
                "revision_ref": {
                    "type": "eos.voucher_candidate_revision",
                    "id": "20000000-0000-4000-8000-000000000005",
                    "revision_no": 4,
                    "hash": "sha256:" + "b" * 64,
                },
                "next_action": "REQUESTER_RESUBMISSION_REQUIRED",
                "idempotency_disposition": "CREATED",
            },
            201,
        )


def _client():
    app = FastAPI()
    wc = Wc()
    eos = Eos()
    register_approval_facade_routes(
        app,
        wc_client=wc,
        eos_accounting_client=eos,
    )
    token = issue_mock_user_token(tenant_id=TENANT, user_id=SUBJECT)
    return (
        TestClient(app),
        {"Authorization": f"Bearer {token.access_token}"},
        wc,
        eos,
    )


def _request():
    return {
        "schema_version": "ae_accounting_account_correction.v1",
        "decision_comment": "계정과목을 외주용역비로 변경합니다.",
        "account_replacements": [{"line_no": 1, "account_code": "520200"}],
        "correlation_id": "correlation-ca00n",
        "causation_id": "causation-ca00n",
    }


def test_facade_rejects_then_binds_exact_return_receipt_to_account_correction():
    client, headers, wc, eos = _client()

    response = client.post(
        f"/api/v1/approval-gates/{GATE_ID}/account-corrections",
        headers=headers,
        json=_request(),
    )

    assert response.status_code == 201
    assert response.json()["next_action"] == "REQUESTER_RESUBMISSION_REQUIRED"
    assert wc.decisions[0][1]["decision"] == "REJECT"
    command = eos.command
    assert command["actor_subject_id"] == SUBJECT
    assert command["candidate_ref"]["expected_version"] == 4
    assert command["candidate_ref"]["expected_revision_no"] == 3
    assert command["return_event_ref"]["id"] == RETURN_EVENT_ID
    assert command["account_replacements"] == [
        {"line_no": 1, "account_code": "520200"}
    ]
    assert command["payload_hash"] == accounting_account_correction_payload_hash(
        command
    )


def test_facade_rejects_amount_field_and_missing_reason_before_side_effects():
    client, headers, wc, eos = _client()
    request = _request()
    request["account_replacements"][0]["debit"] = "1.0000"

    response = client.post(
        f"/api/v1/approval-gates/{GATE_ID}/account-corrections",
        headers=headers,
        json=request,
    )

    assert response.status_code == 422
    assert wc.decisions == []
    assert eos.command is None

    request = _request()
    request["decision_comment"] = ""
    response = client.post(
        f"/api/v1/approval-gates/{GATE_ID}/account-corrections",
        headers=headers,
        json=request,
    )
    assert response.status_code == 422
    assert wc.decisions == []


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value.update(extra=True),
        lambda value: value.update(schema_version="old"),
        lambda value: value.update(account_replacements=[]),
        lambda value: value.update(account_replacements=[{"line_no": 1}]),
        lambda value: value.update(
            account_replacements=[{"line_no": True, "account_code": "520200"}]
        ),
        lambda value: value.update(
            account_replacements=[
                {"line_no": 1, "account_code": "520200"},
                {"line_no": 1, "account_code": "520300"},
            ]
        ),
        lambda value: value.update(correlation_id=""),
    ],
)
def test_facade_fails_closed_for_malformed_account_correction_fields(mutate):
    client, headers, wc, eos = _client()
    request = _request()
    mutate(request)

    response = client.post(
        f"/api/v1/approval-gates/{GATE_ID}/account-corrections",
        headers=headers,
        json=request,
    )

    assert response.status_code == 422
    assert response.json()["error_code"] == "ae.accounting_account_correction_invalid"
    assert wc.decisions == []
    assert eos.command is None


def test_facade_requires_browser_identity_and_accounting_target():
    client, _headers, wc, eos = _client()
    unauthenticated = client.post(
        f"/api/v1/approval-gates/{GATE_ID}/account-corrections",
        json=_request(),
    )
    assert unauthenticated.status_code == 401

    class NonAccountingWc(Wc):
        def get_gate(self, *_args, **_kwargs):
            detail = _detail()
            detail["gate"]["approval_domain"] = "OTHER"
            return detail

    app = FastAPI()
    wc = NonAccountingWc()
    register_approval_facade_routes(app, wc_client=wc, eos_accounting_client=eos)
    token = issue_mock_user_token(tenant_id=TENANT, user_id=SUBJECT)
    response = TestClient(app).post(
        f"/api/v1/approval-gates/{GATE_ID}/account-corrections",
        headers={"Authorization": f"Bearer {token.access_token}"},
        json=_request(),
    )
    assert response.status_code == 409
    assert response.json()["error_code"] == "ae.accounting_correction_target_invalid"
    assert wc.decisions == []


def test_facade_supports_candidate_reference_and_propagates_eos_failure():
    class CandidateWc(Wc):
        def get_gate(self, *_args, **_kwargs):
            detail = _detail()
            detail["gate"].update(
                approval_domain="NSL_WRITE",
                approval_provider_type="NSL",
                approval_target_ref="nsl.write:journal",
                summary=json.dumps(
                    {
                        "accounting_document_ref": {
                            "schema_version": "ae_accounting_candidate_ref.v1",
                            "candidate_id": CANDIDATE_ID,
                            "candidate_revision": 3,
                            "candidate_hash": CANDIDATE_HASH,
                        }
                    }
                ),
            )
            return detail

    class CandidateEos(Eos):
        def get_case_display(self, *_args, **_kwargs):
            raise AssertionError("candidate display expected")

        def get_candidate_display(self, candidate_id, **kwargs):
            assert candidate_id == CANDIDATE_ID
            assert kwargs["expected_revision"] == 3
            assert kwargs["expected_hash"] == CANDIDATE_HASH
            return _document()

        def correct_candidate_accounts(self, *_args, **_kwargs):
            raise ApprovalFacadeError(
                409,
                "eos.account_correction_conflict",
                "Concurrent correction.",
            )

    app = FastAPI()
    wc = CandidateWc()
    eos = CandidateEos()
    register_approval_facade_routes(app, wc_client=wc, eos_accounting_client=eos)
    token = issue_mock_user_token(tenant_id=TENANT, user_id=SUBJECT)
    response = TestClient(app).post(
        f"/api/v1/approval-gates/{GATE_ID}/account-corrections",
        headers={"Authorization": f"Bearer {token.access_token}"},
        json=_request(),
    )
    assert response.status_code == 409
    assert response.json()["error_code"] == "eos.account_correction_conflict"
    assert wc.decisions[0][1]["decision"] == "REJECT"


def test_user_projection_resolves_case_candidate_and_diagnostic_paths():
    client, headers, _wc, _eos = _client()
    case_response = client.get(
        f"/api/v1/approval-gates/{GATE_ID}/user-projection",
        headers=headers,
    )
    assert case_response.status_code == 200
    assert case_response.json()["accounting_document"]["lineage"]["candidate_id"] == (
        CANDIDATE_ID
    )

    class CandidateWc(Wc):
        def get_gate(self, *_args, **_kwargs):
            detail = _detail()
            detail["gate"].update(
                approval_domain="NSL_WRITE",
                approval_provider_type="NSL",
                approval_target_ref="nsl.write:journal",
                summary=json.dumps(
                    {
                        "accounting_document_ref": {
                            "schema_version": "ae_accounting_candidate_ref.v1",
                            "candidate_id": CANDIDATE_ID,
                            "candidate_revision": 3,
                            "candidate_hash": CANDIDATE_HASH,
                        }
                    }
                ),
            )
            return detail

    class CandidateEos(Eos):
        def get_candidate_display(self, candidate_id, **_kwargs):
            assert candidate_id == CANDIDATE_ID
            return _document()

    app = FastAPI()
    register_approval_facade_routes(
        app,
        wc_client=CandidateWc(),
        eos_accounting_client=CandidateEos(),
    )
    candidate_response = TestClient(app).get(
        f"/api/v1/approval-gates/{GATE_ID}/user-projection",
        headers=headers,
    )
    assert candidate_response.status_code == 200
    assert candidate_response.json()["accounting_document"]["lineage"][
        "candidate_revision"
    ] == 3

    class UnavailableEos(Eos):
        def get_case_display(self, *_args, **_kwargs):
            raise ApprovalFacadeError(
                503,
                "ae.eos_accounting_display_unavailable",
                "EOS unavailable.",
                True,
            )

    app = FastAPI()
    register_approval_facade_routes(
        app,
        wc_client=Wc(),
        eos_accounting_client=UnavailableEos(),
    )
    diagnostic_response = TestClient(app).get(
        f"/api/v1/approval-gates/{GATE_ID}/user-projection",
        headers=headers,
    )
    assert diagnostic_response.status_code == 200
    assert diagnostic_response.json()["accounting_document"]["diagnostic_code"] == (
        "ae.eos_accounting_display_unavailable"
    )


@pytest.mark.parametrize(
    ("events", "expected_status", "expected_code"),
    [
        ("invalid", 502, "ae.accounting_return_event_invalid"),
        ([], 409, "ae.accounting_return_event_unavailable"),
        (
            [
                {
                    "event_id": "not-a-uuid",
                    "candidate_id": CANDIDATE_ID,
                    "candidate_revision": 3,
                    "candidate_hash": CANDIDATE_HASH,
                    "transition_kind": "RETURN",
                    "to_state": "RETURNED_FOR_CORRECTION",
                    "resulting_version": 4,
                    "actor_subject_id": SUBJECT,
                    "reason": "계정과목을 외주용역비로 변경합니다.",
                }
            ],
            502,
            "ae.accounting_return_event_invalid",
        ),
        (
            [
                {
                    "event_id": RETURN_EVENT_ID,
                    "candidate_id": CANDIDATE_ID,
                    "candidate_revision": 3,
                    "candidate_hash": CANDIDATE_HASH,
                    "transition_kind": "RETURN",
                    "to_state": "RETURNED_FOR_CORRECTION",
                    "resulting_version": 0,
                    "actor_subject_id": SUBJECT,
                    "reason": "계정과목을 외주용역비로 변경합니다.",
                }
            ],
            502,
            "ae.accounting_return_event_invalid",
        ),
    ],
)
def test_facade_fails_closed_for_missing_or_malformed_return_receipt(
    events, expected_status, expected_code
):
    class ReceiptEos(Eos):
        def get_candidate_review(self, *_args, **_kwargs):
            return {"events": events}

    app = FastAPI()
    wc = Wc()
    eos = ReceiptEos()
    register_approval_facade_routes(app, wc_client=wc, eos_accounting_client=eos)
    token = issue_mock_user_token(tenant_id=TENANT, user_id=SUBJECT)
    response = TestClient(app).post(
        f"/api/v1/approval-gates/{GATE_ID}/account-corrections",
        headers={"Authorization": f"Bearer {token.access_token}"},
        json=_request(),
    )
    assert response.status_code == expected_status
    assert response.json()["error_code"] == expected_code
    assert eos.command is None


def test_http_eos_accounting_client_uses_signed_service_contract(monkeypatch):
    captured = []
    correction_result = {
        "idempotency_disposition": "CREATED",
        "candidate_ref": {"id": CANDIDATE_ID},
        "revision_ref": {"revision_no": 4},
        "next_action": "REQUESTER_RESUBMISSION_REQUIRED",
    }
    responses = iter(
        (
            httpx.Response(200, json=_document()),
            httpx.Response(200, json=_document()),
            httpx.Response(200, json={"events": []}),
            httpx.Response(200, json=correction_result),
            httpx.Response(
                200,
                json={**correction_result, "idempotency_disposition": "REPLAYED"},
            ),
        )
    )

    def request(method, url, **kwargs):
        captured.append((method, url, kwargs))
        return next(responses)

    monkeypatch.setattr(approval_facade.httpx, "request", request)
    client = HttpEosAccountingDisplayClient(
        base_url="https://eos.local/", service_token="signed-token"
    )
    context = {
        "tenant_id": TENANT,
        "request_id": "request-ca00n",
        "trace_id": "1" * 32,
    }

    assert client.get_case_display(CASE_ID, **context)["candidate_id"] == CANDIDATE_ID
    assert (
        client.get_candidate_display(
            CANDIDATE_ID,
            expected_revision=3,
            expected_hash=CANDIDATE_HASH,
            **context,
        )["candidate_revision"]
        == 3
    )
    assert client.get_candidate_review(CANDIDATE_ID, **context) == {"events": []}
    assert client.correct_candidate_accounts(CANDIDATE_ID, {"command": True}, **context)[
        1
    ] == 201
    assert client.correct_candidate_accounts(CANDIDATE_ID, {"command": True}, **context)[
        1
    ] == 200
    assert captured[0][2]["headers"]["Authorization"] == "Bearer signed-token"
    assert captured[1][2]["params"] == {
        "expected_revision": 3,
        "expected_hash": CANDIDATE_HASH,
    }
    assert captured[3][0] == "POST"
    assert captured[3][2]["json"] == {"command": True}


@pytest.mark.parametrize(
    ("response", "expected_status", "expected_code"),
    [
        (
            httpx.Response(403, json={"detail": "private"}),
            403,
            "ae.eos_accounting_display_rejected",
        ),
        (
            httpx.Response(200, content=b"not-json"),
            502,
            "ae.eos_accounting_display_invalid",
        ),
        (
            httpx.Response(200, json={**_document(), "private": "data"}),
            502,
            "ae.eos_accounting_display_unsafe",
        ),
    ],
)
def test_http_eos_accounting_client_fails_closed_on_rejected_or_unsafe_response(
    monkeypatch, response, expected_status, expected_code
):
    monkeypatch.setattr(
        approval_facade.httpx, "request", lambda *_args, **_kwargs: response
    )
    client = HttpEosAccountingDisplayClient(service_token="signed-token")

    with pytest.raises(ApprovalFacadeError) as exc_info:
        client.get_case_display(
            CASE_ID,
            tenant_id=TENANT,
            request_id="request-ca00n",
            trace_id="2" * 32,
        )

    assert exc_info.value.status_code == expected_status
    assert exc_info.value.error_code == expected_code


@pytest.mark.parametrize("token", ["signed-token", " bad "])
def test_http_eos_accounting_client_fails_closed_on_transport_or_token(
    monkeypatch, token
):
    def unavailable(*_args, **_kwargs):
        raise httpx.ConnectError("private transport detail")

    monkeypatch.setattr(approval_facade.httpx, "request", unavailable)
    client = HttpEosAccountingDisplayClient(service_token=token)

    with pytest.raises(ApprovalFacadeError) as exc_info:
        client.get_case_display(
            CASE_ID,
            tenant_id=TENANT,
            request_id="request-ca00n",
            trace_id="3" * 32,
        )

    assert exc_info.value.status_code == 503
    assert exc_info.value.error_code == "ae.eos_accounting_display_unavailable"
    assert "private" not in exc_info.value.detail
