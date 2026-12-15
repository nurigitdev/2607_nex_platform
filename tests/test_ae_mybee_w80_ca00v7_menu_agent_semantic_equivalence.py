from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from types import MappingProxyType

import httpx
from mybee_ax.integrations.nex_voucher_candidate_client import (
    CREATE_OPERATION,
    CREATE_PATH,
    NexVoucherCandidateClient,
    VoucherCandidateLine,
    VoucherCandidateProviderRequest,
    build_voucher_candidate_draft,
)
from nex_ae_api import nsl_eos_voucher_candidate_create as agent_adapter

TENANT = "VO00"
COMPANY_ID = "76000000-0000-4000-8000-000000000001"
PROJECT_ID = "76000000-0000-4000-8000-000000000002"
PROJECT_CODE = "VO00D260001"
ENVELOPE_ID = "76000000-0000-4000-8000-000000000003"
OPERATION_ID = "76000000-0000-4000-8000-000000000004"
CANDIDATE_ID = "76000000-0000-4000-8000-000000000005"
REVISION_ID = "76000000-0000-4000-8000-000000000006"
OUTBOX_ID = "76000000-0000-4000-8000-000000000007"
DEBIT_ACCOUNT_ID = "76000000-0000-4000-8000-000000000008"
CREDIT_ACCOUNT_ID = "76000000-0000-4000-8000-000000000009"
HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64
HASH_C = "sha256:" + "c" * 64
HASH_D = "sha256:" + "d" * 64
HASH_E = "sha256:" + "e" * 64


def _draft():
    document = {
        "schema_version": "eos_approved_document_envelope.v2",
        "tenant_id": TENANT,
        "envelope_id": ENVELOPE_ID,
        "company_id": COMPANY_ID,
        "approved_document_id": "proposal-ca00v7-001",
        "document_revision": 1,
        "document_type": "BUSINESS_PROPOSAL",
        "work_code": "FL0004011",
        "document_content_hash": HASH_A,
        "attachment_manifest_hash": HASH_B,
        "business_approval_proof_id": "76000000-0000-4000-8000-000000000010",
        "business_proof_hash": HASH_C,
        "approval_policy_id": "76000000-0000-4000-8000-000000000011",
        "approval_policy_version": 1,
        "approval_policy_hash": HASH_D,
        "scope_type": "PROJECT",
        "project_set_hash": HASH_E,
        "allowed_project_ids": [PROJECT_ID],
        "allowed_project_codes": [PROJECT_CODE],
        "approved_amount": "10000.0000",
        "approved_currency": "KRW",
        "remaining_amount": "10000.0000",
        "tolerance_policy_hash": None,
        "valid_from": "2026-12-01T00:00:00Z",
        "valid_until": "2026-12-31T00:00:00Z",
        "state": "ACTIVE",
        "usable": True,
        "approved_at": "2026-12-14T00:00:00Z",
        "approved_by_principal_ref": {"type": "oa.user", "id": "approver-001"},
        "source_work_item_ref": "wc.approval-work-item:ca00v7-001",
        "payload_hash": HASH_A,
        "created_business_operation_id": OPERATION_ID,
        "created_at": "2026-12-14T00:00:00Z",
    }
    lines = (
        VoucherCandidateLine(
            account_id=DEBIT_ACCOUNT_ID,
            debit_original=Decimal("10000.0000"),
            credit_original=Decimal("0.0000"),
            source_record_line_ref="expense-ca00v7-001:1",
            description="Meal expense",
            evidence_hash=HASH_A,
        ),
        VoucherCandidateLine(
            account_id=CREDIT_ACCOUNT_ID,
            debit_original=Decimal("0.0000"),
            credit_original=Decimal("10000.0000"),
            source_record_line_ref="expense-ca00v7-001:2",
            description="Cash offset",
            evidence_hash=HASH_B,
        ),
    )
    return build_voucher_candidate_draft(
        tenant_id=TENANT,
        company_id=COMPANY_ID,
        preparer_subject_id="employee-001",
        project_id=PROJECT_ID,
        project_code=PROJECT_CODE,
        approved_document=document,
        source_kind="EXPENSE_CLAIM",
        source_record_ref="mybee.expense:ca00v7-001",
        business_work_code="FL0004011",
        transaction_currency="KRW",
        recognition_date=date(2026, 12, 15),
        lines=lines,
    )


def _receipt(command: dict, *, disposition: str) -> dict:
    return {
        "schema_version": "eos_voucher_candidate_create_result.v2",
        "tenant_id": TENANT,
        "business_operation_id": OPERATION_ID,
        "idempotency_key": command["idempotency_key"],
        "payload_hash": command["payload_hash"],
        "commit_state": "COMMITTED",
        "idempotency_disposition": disposition,
        "candidate_ref": {"type": "eos.voucher_candidate", "id": CANDIDATE_ID},
        "revision_ref": {
            "type": "eos.voucher_candidate_revision",
            "id": REVISION_ID,
            "revision_no": 1,
            "hash": HASH_C,
        },
        "project_ref": {
            "type": "eos.project",
            "id": PROJECT_ID,
            "code": PROJECT_CODE,
        },
        "document_envelope_id": ENVELOPE_ID,
        "committed_at": "2026-12-15T00:00:00Z",
        "outbox_event_ref": {"type": "eos.outbox_event", "id": OUTBOX_ID},
    }


def _projection(command: dict) -> dict:
    return {
        "schema_version": "eos_voucher_candidate.v2",
        "tenant_id": TENANT,
        "candidate_id": CANDIDATE_ID,
        "version": 1,
        "company_id": COMPANY_ID,
        "project_id": command["project_ref"]["id"],
        "project_code": command["project_ref"]["code"],
        "document_envelope_id": ENVELOPE_ID,
        "preparer_subject_id": "employee-001",
        "created_business_operation_id": OPERATION_ID,
        "state": "DRAFT",
        "revision": {
            "revision_id": REVISION_ID,
            "revision_no": 1,
            "candidate_hash": HASH_C,
        },
    }


class _MenuTransport:
    def __init__(self) -> None:
        self.request: VoucherCandidateProviderRequest | None = None

    def send(self, request: VoucherCandidateProviderRequest):
        self.request = request
        return _receipt(dict(request.payload or {}), disposition="CREATED")


def test_menu_and_agent_converge_on_one_owner_command_and_receipt() -> None:
    menu_transport = _MenuTransport()
    menu_result = NexVoucherCandidateClient(menu_transport).create(
        _draft(),
        business_operation_id=OPERATION_ID,
        idempotency_key="ca00v7-exact-command-001",
        trace_id="trace-ca00v7-001",
        correlation_id="correlation-ca00v7-001",
        causation_id="causation-ca00v7-001",
    )
    request = menu_transport.request
    assert request is not None and request.payload is not None
    command = dict(request.payload)

    def eos_handler(http_request: httpx.Request) -> httpx.Response:
        if http_request.method == "POST":
            assert json.loads(http_request.content) == command
            return httpx.Response(200, json=_receipt(command, disposition="REPLAYED"))
        return httpx.Response(200, json=_projection(command))

    agent_result = agent_adapter.HttpEosVoucherCandidateCreateAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(eos_handler),
    )({"voucher_candidate_command_json": json.dumps(command)})
    envelope = json.loads(agent_result["voucher_candidate_result_json"])

    assert request.operation_id == CREATE_OPERATION == (
        agent_adapter.EOS_VOUCHER_CANDIDATE_CREATE_OPERATION
    )
    assert request.path == CREATE_PATH == agent_adapter._CREATE_PATH
    assert menu_result["candidate_ref"] == envelope["receipt"]["candidate_ref"]
    assert menu_result["revision_ref"] == envelope["receipt"]["revision_ref"]
    assert menu_result["outbox_event_ref"] == envelope["receipt"]["outbox_event_ref"]
    assert menu_result["payload_hash"] == envelope["payload_hash"]
    assert menu_result["idempotency_disposition"] == "CREATED"
    assert envelope["receipt"]["idempotency_disposition"] == "REPLAYED"
    assert envelope["verification"]["candidate_id"] == CANDIDATE_ID


def test_menu_payload_is_immutable_before_agent_handoff() -> None:
    menu_transport = _MenuTransport()
    NexVoucherCandidateClient(menu_transport).create(
        _draft(),
        business_operation_id=OPERATION_ID,
        idempotency_key="ca00v7-exact-command-002",
        trace_id="trace-ca00v7-002",
        correlation_id="correlation-ca00v7-002",
        causation_id="causation-ca00v7-002",
    )
    assert isinstance(menu_transport.request.payload, MappingProxyType)
