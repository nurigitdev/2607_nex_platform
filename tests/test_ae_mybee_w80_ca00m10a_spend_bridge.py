from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import nex_ae_api.spend_execution_facade as facade
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mybee_ax.integrations.nex_spend_execution_client import (
    SpendExecutionConsumerError,
    spend_evidence_set_hash,
    spend_execution_voucher_binding,
)
from mybee_ax.integrations.nex_voucher_candidate_client import (
    VoucherCandidateDraft,
    VoucherCandidateProviderRequest,
    admit_candidate_create_result,
)
from nex_ae_api.product_planning_runtime import ProductPlanningRuntimeError
from nex_ae_api.spend_execution_facade import (
    register_spend_execution_facade_routes,
)
from nex_runtime import issue_mock_user_token

TENANT = "VO00"
SUBJECT = "employee-8101"
PROPOSAL_ID = "81000000-0000-4000-8000-000000000001"
ENVELOPE_ID = "81000000-0000-4000-8000-000000000002"
EXECUTION_ID = "81000000-0000-4000-8000-000000000003"
PROJECT_ID = "81000000-0000-4000-8000-000000000004"
EVIDENCE_ID = "81000000-0000-4000-8000-000000000005"
COMPANY_ID = "81000000-0000-4000-8000-000000000006"
HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64
HASH_C = "sha256:" + "c" * 64


def _projection(*, state: str = "EVIDENCE_READY") -> dict[str, Any]:
    return {
        "schema_version": "eos_spend_execution.v1",
        "tenant_id": TENANT,
        "execution_id": EXECUTION_ID,
        "company_id": COMPANY_ID,
        "envelope_id": ENVELOPE_ID,
        "recorder_subject_id": SUBJECT,
        "state": state,
        "executed_amount": "120000.0000",
        "original_currency": "KRW",
        "semantic_hash": HASH_A,
        "approved_document_hash": HASH_B,
        "project_set_hash": HASH_C,
        "allocations": [
            {
                "project_id": PROJECT_ID,
                "project_code": "VO00D260101",
                "allocated_amount": "120000.0000",
            }
        ],
        "evidence": [
            {
                "evidence_id": EVIDENCE_ID,
                "evidence_hash": HASH_C,
                "evidence_type": "CARD_RECEIPT",
                "object_ref": "ae-voucher-object://receipt-1",
                "display_name": "receipt.pdf",
                "media_type": "application/pdf",
                "size_bytes": 1024,
                "content_sha256": "d" * 64,
                "source_identity": "corporate-card:1234",
                "external_document_no": "CARD-20261202-1",
                "issue_date": "2026-12-02",
                "evidence_amount": "120000.0000",
                "evidence_currency": "KRW",
            }
        ],
    }


@dataclass
class FakeApprovals:
    calls: list[dict[str, Any]] = field(default_factory=list)

    def get_proposal(self, **values):
        self.calls.append({"operation": "get_proposal", **values})
        return {
            "tenant_id": TENANT,
            "proposal_id": PROPOSAL_ID,
            "requester_subject_id": SUBJECT,
            "company_id": COMPANY_ID,
            "state": "APPROVED",
            "submitted_revision_no": 1,
            "current_revision": {
                "document_type": "BUSINESS_PROPOSAL",
                "work_code": "FL0004011",
                "content_hash": HASH_A,
                "attachment_manifest_hash": HASH_C,
                "requested_amount": "120000.0000",
                "original_currency": "KRW",
            },
        }

    def get_approved_document_for_proposal(self, **values):
        self.calls.append({"operation": "get_document", **values})
        return {
            "envelope_id": ENVELOPE_ID,
            "approved_currency": "KRW",
            "approved_amount": "120000.0000",
            "payload_hash": HASH_B,
        }


@dataclass
class FakeSpendExecutions:
    error: SpendExecutionConsumerError | None = None
    initial_state: str = "DRAFT"
    projection_override: dict[str, Any] | None = None
    calls: list[tuple[str, Any]] = field(default_factory=list)

    def create(self, draft):
        self.calls.append(("create", draft))
        if self.error is not None:
            raise self.error
        return self.projection_override or _projection(state=self.initial_state)

    def record(self, **values):
        self.calls.append(("record", values))
        return _projection(state="RECORDED")

    def attach_evidence(self, **values):
        self.calls.append(("attach_evidence", values))
        return _projection()


@dataclass
class FakeReviewAdmission:
    error: Exception | None = None
    unmatched_attempts: int = 0
    calls: list[dict[str, Any]] = field(default_factory=list)

    def ingest(self, **values):
        self.calls.append(values)
        if self.error is not None:
            raise self.error
        if len(self.calls) <= self.unmatched_attempts:
            return {"matched": False}
        return {"matched": True, "resume_runtime_job_id": "resume-job-1"}


def _headers() -> dict[str, str]:
    token = issue_mock_user_token(tenant_id=TENANT, user_id=SUBJECT)
    return {"Authorization": f"Bearer {token.access_token}"}


def _payload() -> dict[str, Any]:
    return {
        "proposal_id": PROPOSAL_ID,
        "envelope_id": ENVELOPE_ID,
        "execution_id": EXECUTION_ID,
        "execution_date": "2026-12-02",
        "source_type": "CORPORATE_CARD",
        "source_ref": "card-slip-20261202-1",
        "allocations": [
            {
                "project_id": PROJECT_ID,
                "project_code": "VO00D260101",
                "allocated_amount": "120000.0000",
            }
        ],
        "evidence": {
            "evidence_id": EVIDENCE_ID,
            "evidence_type": "CARD_RECEIPT",
            "object_ref": "ae-voucher-object://receipt-1",
            "display_name": "receipt.pdf",
            "media_type": "application/pdf",
            "size_bytes": 1024,
            "content_sha256": "d" * 64,
            "source_identity": "corporate-card:1234",
            "external_document_no": "CARD-20261202-1",
            "issue_date": "2026-12-02",
            "evidence_amount": None,
            "evidence_currency": None,
        },
    }


def _client(
    *,
    spend: FakeSpendExecutions | None = None,
    review: FakeReviewAdmission | None = None,
    review_admission_attempts: int = 61,
    sleeper=lambda _seconds: None,
) -> tuple[TestClient, FakeSpendExecutions, FakeReviewAdmission]:
    app = FastAPI()
    selected = spend or FakeSpendExecutions()
    selected_review = review or FakeReviewAdmission()
    register_spend_execution_facade_routes(
        app,
        business_approvals=FakeApprovals(),
        spend_executions=selected,
        review_admission_attempts=review_admission_attempts,
        review_admission_interval_seconds=0,
        sleeper=sleeper,
    )
    app.state.ae_product_review_events = selected_review
    return TestClient(app), selected, selected_review


def test_spend_bridge_records_authoritative_execution_and_resumes_product_wait() -> (
    None
):
    client, spend, review = _client()

    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=_payload(),
    )

    assert response.status_code == 200
    assert response.json()["spend_execution"]["state"] == "EVIDENCE_READY"
    assert [operation for operation, _value in spend.calls] == [
        "create",
        "record",
        "attach_evidence",
    ]
    draft = spend.calls[0][1]
    assert draft.executed_amount == Decimal("120000.0000")
    assert draft.approved_document_hash == HASH_B
    evidence = spend.calls[-1][1]["evidence"]
    assert evidence.evidence_amount == Decimal("120000.0000")
    assert evidence.evidence_currency == "KRW"
    assert review.calls[0]["authority_kind"] == ("REQUESTER_SPEND_EVIDENCE_REVIEW")
    assert review.calls[0]["authority_ref"] == (f"eos.approved-document:{ENVELOPE_ID}")
    assert review.calls[0]["receipt"]["execution_id"] == EXECUTION_ID


def test_spend_bound_voucher_receipt_requires_and_admits_v3_contract() -> None:
    spend_execution = {
        "type": "eos.spend_execution",
        "id": EXECUTION_ID,
        "hash": HASH_A,
        "bound_amount": "120000.0000",
        "evidence_set_hash": HASH_C,
    }
    draft = VoucherCandidateDraft(
        tenant_id=TENANT,
        company_id=COMPANY_ID,
        preparer_subject_id=SUBJECT,
        project_id=PROJECT_ID,
        project_code="VO00D260101",
        approved_document={"envelope_id": ENVELOPE_ID},
        source_kind="EXPENSE_CLAIM",
        source_record_ref="mybee.proposal:test",
        business_work_code="FL0004011",
        transaction_currency="KRW",
        recognition_date=date(2026, 12, 2),
        lines=(),
        spend_execution=spend_execution,
    )
    request = VoucherCandidateProviderRequest(
        method="POST",
        path="/internal/v2/finance/voucher-candidates",
        operation_id="FINANCE.VOUCHER_CANDIDATE.CREATE_V2",
        tenant_id=TENANT,
        subject_id=SUBJECT,
        payload={
            "business_operation_id": "81000000-0000-4000-8000-000000000010",
            "idempotency_key": "spend-bound-voucher-test",
            "payload_hash": HASH_B,
        },
    )
    result = {
        "schema_version": "eos_voucher_candidate_create_result.v3",
        "tenant_id": TENANT,
        "business_operation_id": request.payload["business_operation_id"],
        "idempotency_key": request.payload["idempotency_key"],
        "payload_hash": request.payload["payload_hash"],
        "commit_state": "COMMITTED",
        "idempotency_disposition": "CREATED",
        "candidate_ref": {
            "type": "eos.voucher_candidate",
            "id": "81000000-0000-4000-8000-000000000011",
            "number": "VO00-M10C-VC-2026-000001",
        },
        "revision_ref": {
            "type": "eos.voucher_candidate_revision",
            "id": "81000000-0000-4000-8000-000000000012",
            "revision_no": 1,
            "hash": HASH_C,
        },
        "project_ref": {
            "type": "eos.project",
            "id": PROJECT_ID,
            "code": "VO00D260101",
        },
        "document_envelope_id": ENVELOPE_ID,
        "committed_at": "2026-12-02T03:00:00Z",
        "outbox_event_ref": {
            "type": "eos.outbox_event",
            "id": "81000000-0000-4000-8000-000000000013",
        },
        "spend_execution_ref": spend_execution,
    }

    admitted = admit_candidate_create_result(result, draft=draft, request=request)

    assert admitted["schema_version"] == "eos_voucher_candidate_create_result.v3"
    assert admitted["spend_execution_ref"] == spend_execution


def test_spend_bridge_rejects_unauthenticated_drift_and_provider_failure() -> None:
    client, _spend, _review = _client()
    assert (
        client.post(
            "/api/v1/spend-executions:record-evidence", json=_payload()
        ).status_code
        == 401
    )

    drifted = _payload()
    drifted["unexpected"] = True
    assert (
        client.post(
            "/api/v1/spend-executions:record-evidence",
            headers=_headers(),
            json=drifted,
        ).status_code
        == 422
    )

    failing = FakeSpendExecutions(
        error=SpendExecutionConsumerError(
            "EOS_SPEND_ALLOWANCE_EXCEEDED",
            "allowance exceeded",
            status_code=409,
        )
    )
    failed_client, _source, _review = _client(spend=failing)
    failed = failed_client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=_payload(),
    )
    assert failed.status_code == 409
    assert failed.json()["error_code"] == "EOS_SPEND_ALLOWANCE_EXCEEDED"


def test_spend_bridge_admits_explicit_evidence_money_and_nullable_metadata() -> None:
    client, spend, _review = _client()
    payload = _payload()
    payload["source_ref"] = None
    payload["evidence"].update(
        source_identity=None,
        external_document_no=None,
        issue_date=None,
        evidence_amount="120000.0000",
        evidence_currency="krw",
    )

    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=payload,
    )

    assert response.status_code == 200
    evidence = spend.calls[-1][1]["evidence"]
    assert evidence.issue_date is None
    assert evidence.evidence_amount == Decimal("120000.0000")
    assert evidence.evidence_currency == "KRW"


def test_spend_bridge_fails_closed_without_review_admission() -> None:
    client, _spend, _review = _client()
    client.app.state.ae_product_review_events = None

    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=_payload(),
    )

    assert response.status_code == 503
    assert response.json()["error_code"] == "ae.spend_execution_unavailable"


def test_spend_bridge_maps_product_resume_failure() -> None:
    client, _spend, _review = _client()
    client.app.state.ae_product_review_events = FakeReviewAdmission(
        error=ProductPlanningRuntimeError(
            "ae.product_planning_runtime_conflict", "resume conflict"
        )
    )

    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=_payload(),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "ae.product_planning_runtime_conflict"


def test_spend_bridge_waits_for_product_review_registration() -> None:
    sleeps: list[float] = []
    client, _spend, review = _client(
        review=FakeReviewAdmission(unmatched_attempts=2),
        review_admission_attempts=3,
        sleeper=sleeps.append,
    )

    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=_payload(),
    )

    assert response.status_code == 200
    assert response.json()["product_resume"]["matched"] is True
    assert len(review.calls) == 3
    assert sleeps == [0, 0]


def test_spend_bridge_fails_closed_when_product_review_wait_stays_pending() -> None:
    client, _spend, review = _client(
        review=FakeReviewAdmission(unmatched_attempts=3),
        review_admission_attempts=3,
    )

    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=_payload(),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == (
        "ae.spend_execution_review_wait_pending"
    )
    assert response.json()["retryable"] is True
    assert len(review.calls) == 3


def test_spend_bridge_requires_browser_context(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        facade,
        "authorize_ae_facade_route_request",
        lambda *_args, **_kwargs: SimpleNamespace(browser_context=None),
    )
    client, _spend, _review = _client()

    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=_payload(),
    )

    assert response.status_code == 403
    assert response.json()["error_code"] == (
        "ae.spend_execution_browser_session_required"
    )


def test_spend_voucher_binding_uses_project_amount_and_immutable_evidence_set() -> None:
    projection = _projection()

    binding = spend_execution_voucher_binding(projection, project_id=PROJECT_ID)

    assert binding == {
        "type": "eos.spend_execution",
        "id": EXECUTION_ID,
        "hash": HASH_A,
        "bound_amount": "120000.0000",
        "evidence_set_hash": spend_evidence_set_hash(
            EXECUTION_ID, projection["evidence"]
        ),
    }
    with pytest.raises(SpendExecutionConsumerError):
        spend_execution_voucher_binding(
            projection,
            project_id="81000000-0000-4000-8000-000000000099",
        )


def test_linked_spend_exact_replay_reuses_stable_authority_receipt() -> None:
    linked = FakeSpendExecutions(initial_state="VOUCHER_LINKED")
    client, spend, review = _client(spend=linked)

    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=_payload(),
    )

    assert response.status_code == 200
    assert [operation for operation, _value in spend.calls] == ["create"]
    assert response.json()["spend_execution"]["state"] == "EVIDENCE_READY"
    assert review.calls[0]["receipt"]["state"] == "EVIDENCE_READY"


def test_linked_spend_replay_rejects_changed_evidence() -> None:
    drifted = _projection(state="POSTED")
    drifted["evidence"][0]["content_sha256"] = "e" * 64
    client, spend, review = _client(
        spend=FakeSpendExecutions(projection_override=drifted)
    )

    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=_payload(),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "ae.spend_execution_replay_conflict"
    assert [operation for operation, _value in spend.calls] == ["create"]
    assert review.calls == []


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("evidence_id", "81000000-0000-4000-8000-000000000099"),
        ("evidence_type", "OTHER"),
        ("object_ref", "ae-voucher-object://changed"),
        ("display_name", "changed.pdf"),
        ("media_type", "text/plain"),
        ("size_bytes", 2048),
        ("source_identity", "corporate-card:9999"),
        ("external_document_no", "CHANGED"),
        ("issue_date", "2026-12-01"),
        ("evidence_amount", "1.0000"),
        ("evidence_currency", "USD"),
    ),
)
def test_linked_spend_replay_rejects_each_evidence_semantic(field, value) -> None:
    drifted = _projection(state="VOUCHER_LINKED")
    drifted["evidence"][0][field] = value
    client, _spend, _review = _client(
        spend=FakeSpendExecutions(projection_override=drifted)
    )

    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=_payload(),
    )

    assert response.status_code == 409


def test_linked_spend_replay_requires_one_evidence_record() -> None:
    invalid = _projection(state="VOUCHER_LINKED")
    invalid["evidence"] = []
    client, _spend, _review = _client(
        spend=FakeSpendExecutions(projection_override=invalid)
    )

    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=_payload(),
    )

    assert response.status_code == 409


@pytest.mark.parametrize(
    "mutation",
    (
        lambda value: value.update(allocations=[]),
        lambda value: value.update(allocations=[{"project_id": PROJECT_ID}]),
        lambda value: value["evidence"].update(size_bytes=True),
        lambda value: value["evidence"].update(size_bytes=-1),
        lambda value: value.update(execution_date=1),
    ),
)
def test_spend_bridge_rejects_malformed_nested_input(mutation) -> None:
    client, _spend, _review = _client()
    payload = _payload()
    mutation(payload)

    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=payload,
    )

    assert response.status_code == 422


def test_spend_facade_requires_a_complete_client_pair() -> None:
    with pytest.raises(ValueError, match="supplied together"):
        register_spend_execution_facade_routes(
            FastAPI(), business_approvals=FakeApprovals()
        )


def test_spend_facade_builds_default_eos_clients(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        facade,
        "resolve_ae_outbound_service_token",
        lambda *_args, **_kwargs: "signed-eos-token",
    )
    monkeypatch.setenv("NEX_EOS_BASE_URL", "http://eos.internal/")

    approvals, spend = facade._clients()

    assert approvals._transport._base_url == "http://eos.internal/"
    assert approvals._transport._service_token == "signed-eos-token"
    assert spend._transport._base_url == "http://eos.internal/"
    assert spend._transport._service_token == "signed-eos-token"


def test_spend_facade_maps_missing_eos_trust_to_retryable_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_trust(*_args, **_kwargs):
        raise facade.AeOutboundServiceTokenError(
            "ae.outbound_service_token_missing",
            "signed token required",
        )

    monkeypatch.setattr(facade, "resolve_ae_outbound_service_token", fail_trust)

    with pytest.raises(SpendExecutionConsumerError) as caught:
        facade._clients()

    assert caught.value.status_code == 503
    assert caught.value.retryable is True
    assert caught.value.error_code == "ae.spend_execution_unavailable"


def test_spend_bridge_rejects_non_mapping_evidence_and_overlong_text() -> None:
    client, _spend, _review = _client()
    malformed = _payload()
    malformed["evidence"] = []
    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=malformed,
    )
    assert response.status_code == 422

    overlong = _payload()
    overlong["source_type"] = "x" * 33
    response = client.post(
        "/api/v1/spend-executions:record-evidence",
        headers=_headers(),
        json=overlong,
    )
    assert response.status_code == 422
