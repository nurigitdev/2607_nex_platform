from __future__ import annotations

from datetime import UTC, datetime

import pytest
from nex_wc.approvals import (
    ApprovalDecisionError,
    ApprovalDecisionService,
    ApprovalDetailService,
    ApprovalInboxService,
    ApprovalWorkItemError,
    ApprovalWorkItemService,
    InMemoryApprovalWorkItemRepository,
    validate_approval_work_item,
)
from run_migrations import load_migrations

TENANT = "tenant-ca00t4"
WORK_ID = "ca00a004-0000-4000-8000-000000000011"
NOW = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)


def _reference(**overrides):
    value = {
        "schema_version": "wc_approval_work_item.v1",
        "tenant_id": TENANT,
        "approval_work_item_id": WORK_ID,
        "approval_domain": "BUSINESS_FORMAL",
        "source_ref": "eos.approval-line:revision:reference:1",
        "semantic_hash": "sha256:" + "a" * 64,
        "title": "Proposal reference notification",
        "display_safe_summary": '{"document":"proposal-ca00t4"}',
        "approval_provider_type": "EOS",
        "approval_target_ref": "eos.approval-line:revision:reference:1",
        "routing_mode": "REFERENCE",
        "required_authority_role_ref": None,
        "requester_subject_ref": "requester",
        "target_approver_ref": "observer",
        "target_role_ref": None,
        "target_org_scope_ref": "org-ca00t4",
        "target_project_scope_ref": "project-ca00t4",
        "agent_execution_id": None,
        "executable_step_id": None,
        "nsl_execution_id": None,
        "business_operation_id": "operation-ca00t4",
        "approval_request_id": None,
        "protected_request_ref": "eos.proposal:proposal-ca00t4",
        "resume_target_ref": "eos.approval-line:revision",
        "state": "PENDING",
        "created_at": "2026-12-13T09:00:00Z",
        "expires_at": None,
        "version": 1,
    }
    value.update(overrides)
    return value


class _Authority:
    def effective_authorization(self, *, tenant_id, subject_id):
        return {
            "active": True,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": ["approval:read", "approval:decide"],
            "roles": [],
            "revision_hash": "b" * 64,
        }


def test_ca00t4_reference_uses_existing_inbox_without_decision_action() -> None:
    repository = InMemoryApprovalWorkItemRepository()
    service = ApprovalWorkItemService(repository)
    first = service.create_or_get(_reference())
    replay = service.create_or_get(_reference())
    inbox = ApprovalInboxService(
        repository, authorization_source=_Authority(), clock=lambda: NOW
    ).list_pending(tenant_id=TENANT, subject_id="observer")
    detail = ApprovalDetailService(
        repository, authorization_source=_Authority(), clock=lambda: NOW
    ).get(
        tenant_id=TENANT,
        subject_id="observer",
        approval_work_item_id=WORK_ID,
    )

    assert first["created"] is True
    assert replay["created"] is False
    assert inbox["gates"][0]["participation_type"] == "REFERENCE"
    assert inbox["gates"][0]["assignment"]["routing_mode"] == "REFERENCE"
    assert detail["decision_options"] == []


def test_ca00t4_reference_cannot_be_claimed_or_decided() -> None:
    repository = InMemoryApprovalWorkItemRepository()
    repository.insert(_reference())
    service = ApprovalDecisionService(
        repository,
        authorizer=object(),
        clock=lambda: NOW,
    )

    with pytest.raises(ApprovalDecisionError) as caught:
        service.decide(
            tenant_id=TENANT,
            approval_work_item_id=WORK_ID,
            decision="APPROVE",
            decided_by="observer",
        )

    assert caught.value.error_code == "wc.approval_decision_invalid"
    assert "does not admit" in caught.value.detail


@pytest.mark.parametrize(
    "overrides,detail",
    (
        ({"target_approver_ref": None}, "requires target_approver_ref"),
        (
            {"required_authority_role_ref": "finance_approver"},
            "cannot require a decision role",
        ),
        ({"requester_subject_ref": None}, "requires requester lineage"),
    ),
)
def test_ca00t4_reference_contract_fails_closed(overrides, detail) -> None:
    with pytest.raises(ApprovalWorkItemError) as caught:
        validate_approval_work_item(_reference(**overrides))

    assert detail in caught.value.detail


def test_ca00t4_wc_migration_admits_reference_without_new_queue() -> None:
    migration = next(
        item
        for item in load_migrations("nex-wc")
        if item.version == "1009_wc_reference_participation_routing"
    )
    compact = " ".join(migration.sql.lower().split())

    assert "routing_mode = 'reference'" in compact
    assert "required_authority_role_ref is null" in compact
    assert "create table" not in compact


def test_ca00t4_business_formal_projection_supports_nine_blocking_gates() -> None:
    repository = InMemoryApprovalWorkItemRepository()
    repository.insert(
        _reference(
            routing_mode="LEGACY_TARGETS",
            display_safe_summary='{"stage_order":9,"stage_count":9}',
        )
    )

    inbox = ApprovalInboxService(
        repository, authorization_source=_Authority(), clock=lambda: NOW
    ).list_pending(tenant_id=TENANT, subject_id="observer")

    assert inbox["gates"][0]["formal_approval"] == {
        "schema_version": "business_formal_gate_view.p8.v1",
        "current_stage": 9,
        "stage_count": 9,
        "requested_role": None,
        "eos_target_ref": "eos.approval-line:revision:reference:1",
        "org_unit_id": "org-ca00t4",
        "project_id": "project-ca00t4",
        "terminal_state": None,
    }
