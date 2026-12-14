from __future__ import annotations

from datetime import UTC, datetime

import pytest
from nex_eos.business_voucher_drafts import (
    EosBusinessVoucherDraftError,
    EosBusinessVoucherDraftService,
)
from nex_eos.scoped_approvals import scoped_approval_work_item

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)
HASH = "sha256:" + "a" * 64
POLICY = {
    "approval_policy_id": "86000000-0000-4000-8000-000000000001",
    "policy_hash": HASH,
    "stages": [
        {
            "stage_order": 1,
            "position_type": "TEAM_LEAD",
            "quorum_count": 1,
            "separation_policy": "REQUESTER_EXCLUDED",
            "routing_mode": "AUTHORITY_ROLE",
            "authority_role": "finance_approver",
        }
    ],
}


class Candidates:
    def __init__(self, subject_ids):
        self.subject_ids = subject_ids

    def list_eligible_candidates(self, **kwargs):
        return [
            {
                "subject_id": subject_id,
                "display_name": subject_id,
                "position_type": kwargs["position_type"],
                "active": True,
                "authority_hash": HASH,
            }
            for subject_id in self.subject_ids
        ]


def _resolve(subject_ids):
    service = object.__new__(EosBusinessVoucherDraftService)
    service._approval_candidate_authority = Candidates(subject_ids)
    return service._resolve_accounting_route(
        tenant_id="tenant-q5b",
        company_id="86000000-0000-4000-8000-000000000002",
        project_id="86000000-0000-4000-8000-000000000003",
        requester_subject_id="requester-q5b",
        policy=POLICY,
        effective_at=NOW,
    )


def test_single_finance_approver_resolves_to_direct_nomination() -> None:
    result = _resolve(["finance-a"])
    assert result[0]["subject_id"] == "finance-a"
    assert result[0]["stage_order"] == 1
    assert result[0]["line_order"] == 1
    assert result[0]["line_type"] == "CONSENT"
    assert result[0]["routing_mode"] == "DIRECT_PRINCIPAL"
    assert result[0]["authority_role"] == "finance_approver"
    assert "position_type" not in result[0]
    assert result[0]["approval_line_hash"].startswith("sha256:")


def test_multiple_finance_approvers_publish_an_unclaimed_role_pool() -> None:
    assert _resolve(["finance-b", "finance-a"]) == []


def test_legacy_policy_projection_without_stages_keeps_existing_routing() -> None:
    service = object.__new__(EosBusinessVoucherDraftService)
    service._approval_candidate_authority = None

    assert service._resolve_accounting_route(
        tenant_id="tenant-q5b",
        company_id="86000000-0000-4000-8000-000000000002",
        project_id="86000000-0000-4000-8000-000000000003",
        requester_subject_id="requester-q5b",
        policy={"approval_policy_id": POLICY["approval_policy_id"]},
        effective_at=NOW,
    ) == []


def test_missing_or_requester_only_finance_approver_fails_closed() -> None:
    with pytest.raises(EosBusinessVoucherDraftError) as missing:
        _resolve([])
    assert missing.value.error_code == "EOS_ACCOUNTING_APPROVER_NOT_FOUND"
    with pytest.raises(EosBusinessVoucherDraftError):
        _resolve(["requester-q5b"])


def test_named_document_approver_remains_on_legacy_target_routing() -> None:
    work_item = scoped_approval_work_item(
        {
            "tenant_id": "tenant-q5b",
            "case_id": "86000000-0000-4000-8000-000000000010",
            "case_hash": HASH,
            "company_id": "86000000-0000-4000-8000-000000000002",
            "purpose": "DOCUMENT_SIGNOFF",
            "scope_type": "PROJECT",
            "project_set_hash": HASH,
            "project_ids": ["86000000-0000-4000-8000-000000000003"],
            "subject_ref": "eos.approved-document-envelope:proposal-q5b",
            "subject_revision": 1,
            "subject_hash": HASH,
            "requester_ref": {"type": "oa.user", "id": "requester-q5b"},
            "approval_policy_ref": {
                "approval_policy_id": POLICY["approval_policy_id"],
                "policy_hash": HASH,
            },
            "active_stage_order": 1,
            "stage_count": 2,
            "target_role_ref": "TEAM_LEAD",
            "target_approver_ref": "business-approver-q5b",
            "authorization_revision_hash": HASH,
            "created_business_operation_id": (
                "86000000-0000-4000-8000-000000000011"
            ),
            "state": "PENDING",
            "created_at": NOW,
            "expires_at": None,
            "version": 1,
        }
    )

    assert work_item["routing_mode"] == "LEGACY_TARGETS"
    assert work_item["required_authority_role_ref"] is None
    assert work_item["target_approver_ref"] == "business-approver-q5b"
