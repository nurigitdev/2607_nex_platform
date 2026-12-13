from __future__ import annotations

from datetime import UTC, datetime

import pytest
from nex_eos import (
    EOS_APPROVAL_MAX_DECISION_STAGES,
    EOS_BLOCKING_GATE_MAX,
    EOS_CONSENT_MAX_GATES,
    EOS_METADATA,
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    EosApprovalPolicyError,
    SqlAlchemyEosApprovalPolicyRepository,
)
from run_migrations import load_migrations
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


TENANT = "tenant-ca00t"
POLICY_ID = "ca00a001-0000-4000-8000-000000000001"
NOW = datetime(2026, 12, 13, tzinfo=UTC)


def _repository() -> SqlAlchemyEosApprovalPolicyRepository:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    return SqlAlchemyEosApprovalPolicyRepository(
        sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    )


def _policy(stages: tuple[ApprovalPolicyStageInput, ...]) -> ApprovalPolicyInput:
    return ApprovalPolicyInput(
        tenant_id=TENANT,
        approval_policy_id=POLICY_ID,
        policy_key="mybee.document.organizational-lines",
        name="MyBee organizational approval lines",
        approval_domain="BUSINESS_FORMAL",
        effective_from=NOW,
        transaction_type="MYBEE.DOCUMENT.SUBMIT",
        stages=stages,
    )


def _full_blocking_plan() -> tuple[ApprovalPolicyStageInput, ...]:
    approvals = tuple(
        ApprovalPolicyStageInput(position)
        for position in ("PART_LEAD", "TEAM_LEAD", "GROUP_LEAD", "CEO")
    )
    consents = tuple(
        ApprovalPolicyStageInput(
            routing_mode="AUTHORITY_ROLE",
            authority_role=role,
            line_type="CONSENT",
        )
        for role in (
            "hr_approver",
            "finance_approver",
            "legal_reviewer",
            "security_reviewer",
            "compliance_reviewer",
        )
    )
    return approvals + consents


def test_ca00t1_migration_reconciles_lines_and_preserves_existing_evidence() -> None:
    migration = next(
        item
        for item in load_migrations("nex-eos")
        if item.version == "2574_eos_approval_line_foundation"
    )
    compact = " ".join(migration.sql.lower().split())

    assert migration.version == "2574_eos_approval_line_foundation"
    assert "add column if not exists line_type" in compact
    assert "add column if not exists line_order" in compact
    assert "stage_order between 1 and 9" in compact
    assert "line_type in ('approval', 'consent')" in compact
    assert "line_type = 'approval' and line_order between 1 and 4" in compact
    assert "line_type = 'consent' and line_order between 1 and 5" in compact
    assert "where line_type = 'approval'" in compact
    assert "where line_type = 'consent'" in compact
    assert "eos_project_app_stage_binding" in compact
    assert "eos_project_app_decision" in compact
    assert "create trigger trg_eos_project_app_stage_binding_immutable" in compact
    assert "create trigger trg_eos_project_app_decision_immutable" in compact
    assert "create table" not in compact
    assert "drop table" not in compact


def test_ca00t1_policy_admits_four_approval_and_five_consent_gates() -> None:
    created = _repository().create_policy(_policy(_full_blocking_plan()))

    assert created["schema_version"] == "eos_approval_policy.v2"
    assert len(created["stages"]) == EOS_BLOCKING_GATE_MAX == 9
    assert EOS_APPROVAL_MAX_DECISION_STAGES == 4
    assert EOS_CONSENT_MAX_GATES == 5
    assert [item["execution_order"] for item in created["stages"]] == list(
        range(1, 10)
    )
    assert [
        (item["line_type"], item["line_order"])
        for item in created["stages"]
    ] == [
        ("APPROVAL", 1),
        ("APPROVAL", 2),
        ("APPROVAL", 3),
        ("APPROVAL", 4),
        ("CONSENT", 1),
        ("CONSENT", 2),
        ("CONSENT", 3),
        ("CONSENT", 4),
        ("CONSENT", 5),
    ]
    assert all(
        item["position_type"] is None
        and item["routing_mode"] == "AUTHORITY_ROLE"
        and item["authority_role"]
        for item in created["stages"][4:]
    )


def test_ca00t1_legacy_authority_role_input_is_normalized_to_consent() -> None:
    created = _repository().create_policy(
        _policy(
            (
                ApprovalPolicyStageInput("TEAM_LEAD"),
                ApprovalPolicyStageInput(
                    "GROUP_LEAD",
                    routing_mode="AUTHORITY_ROLE",
                    authority_role="finance_approver",
                ),
            )
        )
    )

    consent = created["stages"][1]
    assert consent == {
        "stage_order": 2,
        "execution_order": 2,
        "line_type": "CONSENT",
        "line_order": 1,
        "position_type": None,
        "quorum_count": 1,
        "separation_policy": "REQUESTER_EXCLUDED",
        "routing_mode": "AUTHORITY_ROLE",
        "authority_role": "finance_approver",
    }


@pytest.mark.parametrize(
    "stages,detail",
    (
        (
            tuple(
                ApprovalPolicyStageInput(position)
                for position in (
                    "PART_LEAD",
                    "TEAM_LEAD",
                    "GROUP_LEAD",
                    "CEO",
                    "CHAIRMAN",
                )
            ),
            "at most 4",
        ),
        (
            tuple(
                ApprovalPolicyStageInput(
                    routing_mode="AUTHORITY_ROLE",
                    authority_role=f"consent_role_{index}",
                )
                for index in range(6)
            ),
            "at most 5",
        ),
        (
            (
                ApprovalPolicyStageInput(
                    routing_mode="AUTHORITY_ROLE",
                    authority_role="finance_approver",
                ),
                ApprovalPolicyStageInput(
                    routing_mode="AUTHORITY_ROLE",
                    authority_role="finance_approver",
                ),
            ),
            "unique",
        ),
        (
            (
                ApprovalPolicyStageInput("TEAM_LEAD", line_order=2),
            ),
            "contiguous",
        ),
    ),
)
def test_ca00t1_line_limits_and_identity_fail_closed(stages, detail) -> None:
    with pytest.raises(EosApprovalPolicyError, match=detail):
        _repository().create_policy(_policy(stages))
