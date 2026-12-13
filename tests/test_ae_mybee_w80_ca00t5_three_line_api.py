from __future__ import annotations

import pytest

import nex_ae_api.approval_facade as approval_facade


def _gate(*, reference: bool) -> dict:
    routing_mode = "REFERENCE" if reference else "DIRECT_PRINCIPAL"
    return {
        "schema_version": "human_gate_view.p8.v1",
        "gate_id": "42000000-0000-4000-8000-000000000091",
        "approval_domain": "AGENT_FORMAL",
        "state": "PENDING",
        "title": "참조 알림" if reference else "업무 결정",
        "summary": "사용자에게 안전한 상세입니다.",
        "action_ref": "/api/v1/approval-gates/42000000-0000-4000-8000-000000000091",
        "approval_provider_type": "AGENT",
        "approval_target_ref": "target-1",
        "business_operation_id": None,
        "expires_at": None,
        "participation_type": "REFERENCE" if reference else "DECISION",
        "assignment": {
            "routing_mode": routing_mode,
            "required_role": None if reference else "agent_approver",
            "claim_state": "UNCLAIMED",
            "claimed_by": None,
            "claimed_at": None,
        },
    }


def test_ca00t5_admits_reference_detail_without_decision_options() -> None:
    body = {
        "schema_version": "wc_approval_gate_detail.v1",
        "gate": _gate(reference=True),
        "created_at": "2026-12-13T01:00:00Z",
        "version": 1,
        "decision_options": [],
    }

    approval_facade._require_safe_approval_detail(body)


def test_ca00t5_rejects_reference_decision_controls_and_mismatched_type() -> None:
    body = {
        "schema_version": "wc_approval_gate_detail.v1",
        "gate": _gate(reference=True),
        "created_at": "2026-12-13T01:00:00Z",
        "version": 1,
        "decision_options": ["APPROVE", "REJECT"],
    }
    with pytest.raises(approval_facade.ApprovalFacadeError):
        approval_facade._require_safe_approval_detail(body)

    body["decision_options"] = []
    body["gate"]["participation_type"] = "DECISION"
    with pytest.raises(approval_facade.ApprovalFacadeError):
        approval_facade._require_safe_approval_detail(body)


def test_ca00t5_keeps_legacy_decision_compatibility() -> None:
    gate = _gate(reference=False)
    gate.pop("participation_type")
    body = {
        "schema_version": "wc_approval_gate_detail.v1",
        "gate": gate,
        "created_at": "2026-12-13T01:00:00Z",
        "version": 1,
        "decision_options": ["APPROVE", "REJECT"],
    }

    approval_facade._require_safe_approval_detail(body)
