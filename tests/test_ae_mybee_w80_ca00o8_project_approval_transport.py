from __future__ import annotations

import json

import pytest
from nex_ae_api.approval_decision_event_api import (
    ApprovalDecisionEventError,
    HttpEosBusinessApprovalDecisionClient,
)

OUTBOX_ID = "6875d742-0858-4f47-a04e-7c58dc7a15f1"
EVENT_ID = "d04a36a1-c0b1-44f4-bd22-530ee47651a5"
APPROVAL_CASE_ID = "bd2a00f9-a9b4-4cf5-bec7-4bd682bdf06e"


class _Response:
    def __init__(self, payload: object) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self) -> bytes:
        return self._body


def _delivery() -> dict[str, object]:
    work_item_id = "c28b25f0-5484-4b2d-abd9-18afc08090de"
    decision_id = "6330c925-9b16-48b7-9a92-f8c6c28c5374"
    return {
        "schema_version": "wc_approval_delivery.v1",
        "outbox_id": OUTBOX_ID,
        "work_item": {
            "tenant_id": "VO00",
            "approval_work_item_id": work_item_id,
            "approval_domain": "BUSINESS_FORMAL",
            "resume_target_ref": (
                "eos.project-application:application-id:stage:2"
            ),
        },
        "decision": {
            "tenant_id": "VO00",
            "approval_work_item_id": work_item_id,
            "decision_id": decision_id,
            "decision": "APPROVE",
        },
        "event": {
            "tenant_id": "VO00",
            "approval_work_item_id": work_item_id,
            "decision_id": decision_id,
            "event_id": EVENT_ID,
        },
    }


def _receipt(**overrides: object) -> dict[str, object]:
    value: dict[str, object] = {
        "schema_version": "eos_project_application_approval_receipt.v1",
        "created": True,
        "approval_domain": "BUSINESS_FORMAL",
        "approval_case_id": APPROVAL_CASE_ID,
        "project_request_code": "VO00R260001",
        "application_revision": 1,
        "application_state": "APPROVED",
        "approval_state": "APPROVED",
        "active_stage_order": None,
        "stage_count": 2,
        "approved_project_code": "VO00D260001",
        "wc_outbox_id": OUTBOX_ID,
        "wc_event_id": EVENT_ID,
        "wc_publication": None,
    }
    value.update(overrides)
    return value


def _client(receipt: dict[str, object]) -> HttpEosBusinessApprovalDecisionClient:
    return HttpEosBusinessApprovalDecisionClient(
        base_url="https://eos.example",
        service_token="token",
        opener=lambda *_args, **_kwargs: _Response(receipt),
    )


def test_project_approval_receipt_admits_legacy_wc_identity_aliases() -> None:
    admitted = _client(_receipt()).ingest(_delivery())

    assert admitted["outbox_id"] == OUTBOX_ID
    assert admitted["event_id"] == EVENT_ID
    assert admitted["approved_project_code"] == "VO00D260001"


def test_project_approval_receipt_admits_canonical_identity() -> None:
    admitted = _client(
        _receipt(
            outbox_id=OUTBOX_ID,
            event_id=EVENT_ID,
            wc_outbox_id=None,
            wc_event_id=None,
            application_state="SUBMITTED",
            approval_state="PENDING",
            approved_project_code=None,
        )
    ).ingest(_delivery())

    assert admitted["approval_state"] == "PENDING"


@pytest.mark.parametrize(
    ("overrides", "message"),
    (
        ({"application_state": "ACTIVE"}, "application state"),
        ({"approval_state": "UNKNOWN"}, "approval state"),
        ({"approved_project_code": None}, "approved_project_code"),
        ({"wc_outbox_id": "wrong"}, "receipt binding"),
    ),
)
def test_project_approval_receipt_rejects_invalid_contract(
    overrides: dict[str, object], message: str
) -> None:
    with pytest.raises(ApprovalDecisionEventError, match=message):
        _client(_receipt(**overrides)).ingest(_delivery())
