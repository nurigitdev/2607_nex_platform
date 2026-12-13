from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from nex_eos import (
    EOS_METADATA,
    ApprovalLineEntryInput,
    ApprovalLineRevisionInput,
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    EosApprovalLineError,
    SqlAlchemyEosApprovalLineRevisionRepository,
    SqlAlchemyEosApprovalPolicyRepository,
)
from run_migrations import load_migrations
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "tenant-ca00t2"
POLICY_ID = "ca00a002-0000-4000-8000-000000000001"
LINE_REVISION_ID = "ca00a002-0000-4000-8000-000000000002"
NOW = datetime(2026, 12, 13, tzinfo=UTC)
HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64
HASH_C = "sha256:" + "c" * 64


def _repositories():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return (
        SqlAlchemyEosApprovalPolicyRepository(sessions),
        SqlAlchemyEosApprovalLineRevisionRepository(sessions),
    )


def _policy(policy_repository):
    return policy_repository.create_policy(
        ApprovalPolicyInput(
            tenant_id=TENANT,
            approval_policy_id=POLICY_ID,
            policy_key="mybee.document.ca00t2",
            name="CA00T2 organizational lines",
            approval_domain="BUSINESS_FORMAL",
            effective_from=NOW,
            transaction_type="MYBEE.DOCUMENT.SUBMIT",
            stages=(
                ApprovalPolicyStageInput("TEAM_LEAD"),
                ApprovalPolicyStageInput("GROUP_LEAD"),
                ApprovalPolicyStageInput(
                    routing_mode="AUTHORITY_ROLE",
                    authority_role="finance_approver",
                    line_type="CONSENT",
                ),
            ),
        )
    )


def _entries() -> tuple[ApprovalLineEntryInput, ...]:
    return (
        ApprovalLineEntryInput(
            line_type="APPROVAL",
            line_order=1,
            execution_order=1,
            routing_mode="ORGANIZATION_LADDER",
            position_type="TEAM_LEAD",
            principal_ref="employee-team-lead",
            authority_hash=HASH_A,
        ),
        ApprovalLineEntryInput(
            line_type="APPROVAL",
            line_order=2,
            execution_order=2,
            routing_mode="ORGANIZATION_LADDER",
            position_type="GROUP_LEAD",
            principal_ref="employee-group-lead",
            authority_hash=HASH_B,
            manually_changed=True,
            manual_change_reason="Requester selected the acting group lead",
        ),
        ApprovalLineEntryInput(
            line_type="CONSENT",
            line_order=1,
            execution_order=3,
            routing_mode="AUTHORITY_ROLE",
            authority_role="finance_approver",
            authority_hash=HASH_C,
        ),
        ApprovalLineEntryInput(
            line_type="REFERENCE",
            line_order=1,
            routing_mode="REFERENCE",
            principal_ref="employee-reference-1",
            mandatory=False,
            authority_hash=HASH_A,
        ),
    )


def _revision(policy: dict, **overrides) -> ApprovalLineRevisionInput:
    values = {
        "tenant_id": TENANT,
        "line_revision_id": LINE_REVISION_ID,
        "idempotency_key": "ca00t2-line-freeze-1",
        "document_kind": "BUSINESS.PROPOSAL",
        "document_id": "proposal-ca00t2-1",
        "document_revision": 1,
        "document_hash": HASH_A,
        "approval_policy_id": POLICY_ID,
        "policy_version": 1,
        "policy_hash": policy["policy_hash"],
        "requester_subject_id": "employee-requester",
        "requester_org_authority_hash": HASH_B,
        "entries": _entries(),
        "created_by": "employee-requester",
    }
    values.update(overrides)
    return ApprovalLineRevisionInput(**values)


def test_ca00t2_migration_adds_only_immutable_line_revision_storage() -> None:
    migration = load_migrations("nex-eos")[-1]
    compact = " ".join(migration.sql.lower().split())

    assert migration.version == "2575_eos_approval_line_revision"
    assert "create table if not exists eos_approval_line_revision" in compact
    assert "create table if not exists eos_approval_line_entry" in compact
    assert "approval_count between 0 and 4" in compact
    assert "consent_count between 0 and 5" in compact
    assert "reference_count between 0 and 5" in compact
    assert "trg_eos_approval_line_revision_immutable" in compact
    assert "trg_eos_approval_line_entry_immutable" in compact
    assert "create queue" not in compact


def test_ca00t2_freezes_three_lines_and_replays_exactly() -> None:
    policy_repository, repository = _repositories()
    policy = _policy(policy_repository)
    request = _revision(policy)

    created = repository.freeze(request)
    replay = repository.freeze(request)
    loaded = repository.get(tenant_id=TENANT, line_revision_id=LINE_REVISION_ID)

    assert created["schema_version"] == "eos_approval_line_revision.v1"
    assert created["counts"] == {"approval": 2, "consent": 1, "reference": 1}
    assert [item["line_type"] for item in created["entries"]] == [
        "APPROVAL",
        "APPROVAL",
        "CONSENT",
        "REFERENCE",
    ]
    assert created["entries"][1]["manual_change_reason"]
    assert created["entries"][3]["execution_order"] is None
    assert created["entries"][3]["mandatory"] is False
    assert replay["replay"] is True
    assert replay["semantic_hash"] == created["semantic_hash"]
    assert loaded is not None
    assert loaded["semantic_hash"] == created["semantic_hash"]
    assert (
        repository.get(tenant_id="another-tenant", line_revision_id=LINE_REVISION_ID)
        is None
    )


def test_ca00t2_replay_changed_semantics_conflicts() -> None:
    policy_repository, repository = _repositories()
    policy = _policy(policy_repository)
    request = _revision(policy)
    repository.freeze(request)

    changed = replace(
        request,
        entries=(
            *request.entries[:-1],
            replace(request.entries[-1], principal_ref="other"),
        ),
    )
    with pytest.raises(EosApprovalLineError) as caught:
        repository.freeze(changed)

    assert caught.value.error_code == "EOS_APPROVAL_LINE_CONFLICT"
    assert caught.value.status_code == 409


@pytest.mark.parametrize(
    "entry_index,changes",
    (
        (0, {"position_type": "CEO"}),
        (2, {"authority_role": "legal_reviewer"}),
    ),
)
def test_ca00t2_line_must_match_admitted_policy(entry_index, changes) -> None:
    policy_repository, repository = _repositories()
    policy = _policy(policy_repository)
    entries = list(_entries())
    entries[entry_index] = replace(entries[entry_index], **changes)

    with pytest.raises(EosApprovalLineError, match="differs from admitted policy"):
        repository.freeze(_revision(policy, entries=tuple(entries)))


def test_ca00t2_policy_hash_drift_fails_closed() -> None:
    policy_repository, repository = _repositories()
    policy = _policy(policy_repository)

    with pytest.raises(EosApprovalLineError, match="differs from frozen line"):
        repository.freeze(_revision(policy, policy_hash=HASH_C))


@pytest.mark.parametrize(
    "entries,detail",
    (
        (
            tuple(
                (
                    replace(entry, principal_ref="employee-requester")
                    if index == 0
                    else entry
                )
                for index, entry in enumerate(_entries())
            ),
            "requester cannot decide",
        ),
        (
            tuple(
                replace(entry, execution_order=4) if index == 2 else entry
                for index, entry in enumerate(_entries())
            ),
            "contiguous blocking order",
        ),
        (
            tuple(
                replace(entry, manual_change_reason=None) if index == 1 else entry
                for index, entry in enumerate(_entries())
            ),
            "required exactly",
        ),
        (
            (*_entries(), replace(_entries()[-1], line_order=2, mandatory=True)),
            "REFERENCE entry routing is invalid",
        ),
        (
            tuple(
                replace(entry, mandatory=False) if index == 0 else entry
                for index, entry in enumerate(_entries())
            ),
            "APPROVAL entry routing is invalid",
        ),
    ),
)
def test_ca00t2_invalid_line_revision_fails_closed(entries, detail) -> None:
    policy_repository, repository = _repositories()
    policy = _policy(policy_repository)

    with pytest.raises(EosApprovalLineError, match=detail):
        repository.freeze(_revision(policy, entries=entries))


def test_ca00t2_missing_policy_is_typed_not_found() -> None:
    _, repository = _repositories()
    missing = {
        "policy_hash": HASH_A,
    }

    with pytest.raises(EosApprovalLineError) as caught:
        repository.freeze(
            _revision(
                missing,
                approval_policy_id=str(uuid.uuid4()),
                policy_hash=HASH_A,
            )
        )

    assert caught.value.error_code == "EOS_APPROVAL_LINE_POLICY_NOT_FOUND"
    assert caught.value.status_code == 404


def test_ca00t2_document_revision_unique_conflict_is_typed() -> None:
    policy_repository, repository = _repositories()
    policy = _policy(policy_repository)
    repository.freeze(_revision(policy))

    with pytest.raises(EosApprovalLineError) as caught:
        repository.freeze(
            _revision(
                policy,
                line_revision_id=str(uuid.uuid4()),
                idempotency_key="ca00t2-line-freeze-2",
            )
        )

    assert caught.value.error_code == "EOS_APPROVAL_LINE_CONFLICT"
    assert "stored evidence" in caught.value.detail


def test_ca00t2_policy_blocking_gate_count_must_match() -> None:
    policy_repository, repository = _repositories()
    policy = _policy(policy_repository)
    entries = (
        _entries()[0],
        replace(_entries()[2], execution_order=2),
        _entries()[3],
    )

    with pytest.raises(EosApprovalLineError, match="gate count differs"):
        repository.freeze(_revision(policy, entries=entries))


@pytest.mark.parametrize(
    "entries,detail",
    (
        ("not-a-sequence", "must be a sequence"),
        ((object(),), "ApprovalLineEntryInput"),
        ((replace(_entries()[0], line_type="UNKNOWN"),), "must be one of"),
        ((replace(_entries()[0], line_order=2),), "contiguous within each line"),
        (
            tuple(
                ApprovalLineEntryInput(
                    line_type="APPROVAL",
                    line_order=index,
                    execution_order=index,
                    routing_mode="ORGANIZATION_LADDER",
                    position_type=f"POSITION_{index}",
                    principal_ref=f"principal-{index}",
                    authority_hash=HASH_A,
                )
                for index in range(1, 6)
            ),
            "exceeds 4 entries",
        ),
        (
            (
                _entries()[0],
                replace(_entries()[1], principal_ref="employee-team-lead"),
                _entries()[2],
            ),
            "blocking principals must be unique",
        ),
        (
            (
                _entries()[0],
                _entries()[1],
                _entries()[2],
                replace(
                    _entries()[2],
                    line_order=2,
                    execution_order=4,
                ),
            ),
            "consent roles must be unique",
        ),
        ((_entries()[3],), "contiguous blocking order"),
        (
            (
                _entries()[0],
                _entries()[1],
                replace(
                    _entries()[2],
                    routing_mode="DIRECT_PRINCIPAL",
                    principal_ref="direct-finance-approver",
                    authority_role=None,
                ),
            ),
            "differs from admitted policy",
        ),
    ),
)
def test_ca00t2_malformed_entry_shapes_fail_closed(entries, detail) -> None:
    policy_repository, repository = _repositories()
    policy = _policy(policy_repository)

    with pytest.raises(EosApprovalLineError, match=detail):
        repository.freeze(_revision(policy, entries=entries))


@pytest.mark.parametrize(
    "overrides,detail",
    (
        ({"line_revision_id": "not-a-uuid"}, "must be a UUID"),
        ({"tenant_id": "bad tenant"}, "scoped identity syntax"),
        ({"document_kind": "bad-kind"}, "document kind syntax"),
        ({"document_hash": "sha256:not-a-hash"}, "sha256 hash reference"),
        ({"document_revision": True}, "positive integer"),
        ({"created_by": ""}, "scoped identity syntax"),
    ),
)
def test_ca00t2_malformed_revision_identity_fails_closed(overrides, detail) -> None:
    policy_repository, repository = _repositories()
    policy = _policy(policy_repository)

    with pytest.raises(EosApprovalLineError, match=detail):
        repository.freeze(_revision(policy, **overrides))


@pytest.mark.parametrize(
    "changes,detail",
    (
        ({"mandatory": "yes"}, "must be a boolean"),
        ({"manually_changed": "yes"}, "must be a boolean"),
        (
            {"manually_changed": True, "manual_change_reason": "   "},
            "must contain 1..1000",
        ),
    ),
)
def test_ca00t2_malformed_manual_change_fields_fail_closed(changes, detail) -> None:
    policy_repository, repository = _repositories()
    policy = _policy(policy_repository)
    entries = list(_entries())
    entries[0] = replace(entries[0], **changes)

    with pytest.raises(EosApprovalLineError, match=detail):
        repository.freeze(_revision(policy, entries=tuple(entries)))
