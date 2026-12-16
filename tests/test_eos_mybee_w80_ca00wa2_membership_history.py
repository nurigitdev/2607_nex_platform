from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import nex_eos.project_membership_history as history_module
import pytest
from nex_eos import (
    EOS_METADATA,
    EOS_PROJECT_MEMBER_TABLE,
    NvtProjectInput,
    ProjectInput,
    ProjectMembershipInput,
    SqlAlchemyEosProjectMembershipHistoryRepository,
    SqlAlchemyEosProjectMembershipRepository,
    SqlAlchemyEosProjectRepository,
    append_project_membership_history,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
NVT_ID = "97000000-0000-4000-8000-000000000001"
PROJECT_ID = "98000000-0000-4000-8000-000000000001"
OWNER_ID = "99000000-0000-4000-8000-000000000001"
MEMBER_ID = "99000000-0000-4000-8000-000000000002"
LEGACY_ID = "99000000-0000-4000-8000-000000000003"


def _runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    projects = SqlAlchemyEosProjectRepository(factory)
    projects.create_nvt_project(
        NvtProjectInput("tenant-history", NVT_ID, "NVT-HISTORY", "NVT History")
    )
    projects.create_project(
        ProjectInput(
            "tenant-history",
            PROJECT_ID,
            "HISTD260001",
            "History Project",
            nvt_project_id=NVT_ID,
        )
    )
    return engine, factory


def _membership(
    membership_id: str,
    subject_id: str,
    role: str,
) -> ProjectMembershipInput:
    return ProjectMembershipInput(
        tenant_id="tenant-history",
        project_membership_id=membership_id,
        project_id=PROJECT_ID,
        subject_id=subject_id,
        member_role=role,
        created_by_subject_id="owner-history",
    )


def test_live_membership_changes_append_one_event_per_new_version() -> None:
    _engine, factory = _runtime()
    memberships = SqlAlchemyEosProjectMembershipRepository(factory)
    history = SqlAlchemyEosProjectMembershipHistoryRepository(factory)

    memberships.add_membership(_membership(OWNER_ID, "owner-history", "OWNER"))
    memberships.add_membership(_membership(MEMBER_ID, "member-history", "MEMBER"))
    with factory.begin() as session:
        memberships.change_membership_role_in_session(
            session,
            tenant_id="tenant-history",
            project_id=PROJECT_ID,
            subject_id="member-history",
            member_role="VIEWER",
            changed_by_subject_id="owner-history",
        )
    memberships.remove_membership(
        tenant_id="tenant-history",
        project_id=PROJECT_ID,
        subject_id="member-history",
        removed_by_subject_id="owner-history",
    )
    memberships.add_membership(_membership(MEMBER_ID, "member-history", "VIEWER"))
    memberships.add_membership(
        _membership(
            "99000000-0000-4000-8000-000000000099",
            "member-history",
            "VIEWER",
        )
    )

    rows = history.list_history(
        tenant_id="tenant-history",
        project_id=PROJECT_ID,
        subject_id="member-history",
    )
    assert [row["event_kind"] for row in rows] == [
        "ADDED",
        "ROLE_CHANGED",
        "REMOVED",
        "REACTIVATED",
    ]
    assert [row["source_version"] for row in rows] == [1, 2, 3, 4]
    assert all(row["history_origin"] == "LIVE" for row in rows)
    assert all(row["history_completeness"] == "COMPLETE" for row in rows)
    assert all(row["source_event_hash"].startswith("sha256:") for row in rows)
    assert len({row["membership_history_id"] for row in rows}) == 4


def test_backfill_marks_unrecoverable_pre_foundation_versions_partial() -> None:
    engine, factory = _runtime()
    now = datetime.now(UTC)
    with engine.begin() as connection:
        connection.execute(
            EOS_PROJECT_MEMBER_TABLE.insert().values(
                tenant_id="tenant-history",
                project_membership_id=LEGACY_ID,
                project_id=PROJECT_ID,
                subject_id="legacy-member",
                member_role="MEMBER",
                status="REMOVED",
                valid_from=now - timedelta(days=30),
                valid_to=now - timedelta(days=1),
                version=4,
                created_by_subject_id="legacy-admin",
                removed_by_subject_id="legacy-admin",
                created_at=now - timedelta(days=30),
                updated_at=now - timedelta(days=1),
            )
        )

    repository = SqlAlchemyEosProjectMembershipHistoryRepository(factory)
    assert repository.backfill_current_projection() == 1
    assert repository.backfill_current_projection() == 0

    row = repository.list_history(
        tenant_id="tenant-history", subject_id="legacy-member"
    )[0]
    assert row["event_kind"] == "BASELINE_REMOVED"
    assert row["history_origin"] == "BACKFILL"
    assert row["history_completeness"] == "PARTIAL_PRE_FOUNDATION"
    assert row["source_version"] == 4
    point = repository.resolve_point_evidence(
        tenant_id="tenant-history",
        project_id=PROJECT_ID,
        subject_id="legacy-member",
        as_of=now - timedelta(days=2),
    )
    assert point["outcome"] == "FOUND"
    assert point["intervals"][0]["project_role"] == "MEMBER"


def test_migration_adds_backfill_identity_and_database_immutability() -> None:
    migration = (
        ROOT / "database/nex-eos/migrations/2577_eos_project_membership_history.sql"
    ).read_text(encoding="utf-8")

    assert "CREATE TABLE IF NOT EXISTS eos_project_membership_history" in migration
    assert (
        "UNIQUE (\n        tenant_id, project_membership_id, source_version"
        in migration
    )
    assert "PARTIAL_PRE_FOUNDATION" in migration
    assert "sha256(convert_to(source.baseline_source_event_id, 'UTF8'))" in migration
    assert "BEFORE UPDATE OR DELETE ON eos_project_membership_history" in migration
    assert "2577_eos_project_membership_history" in migration


@pytest.mark.parametrize(
    ("overrides", "expected"),
    (
        ({"event_kind": "UNKNOWN"}, "event_kind"),
        ({"history_origin": "IMPORTED"}, "history_origin"),
        ({"history_completeness": "GUESSED"}, "history_completeness"),
        (
            {"effective_at": datetime.now(UTC).replace(tzinfo=None)},
            "effective_at",
        ),
    ),
)
def test_history_event_contract_rejects_invalid_values(overrides, expected) -> None:
    _engine, factory = _runtime()
    values = {
        "membership": {},
        "event_kind": "ADDED",
        "actor_subject_id": "operator",
        "effective_at": datetime.now(UTC),
        "history_origin": "LIVE",
        "history_completeness": "COMPLETE",
    }
    values.update(overrides)
    with factory.begin() as session, pytest.raises(ValueError, match=expected):
        append_project_membership_history(session, **values)


def test_history_replay_is_idempotent_and_semantic_conflict_fails_closed() -> None:
    _engine, factory = _runtime()
    memberships = SqlAlchemyEosProjectMembershipRepository(factory)
    history = SqlAlchemyEosProjectMembershipHistoryRepository(factory)
    memberships.add_membership(_membership(OWNER_ID, "owner-history", "OWNER"))
    current = memberships.get_membership(
        tenant_id="tenant-history", project_membership_id=OWNER_ID
    )
    first = history.list_history(tenant_id="tenant-history")[0]
    effective_at = first["effective_at"]
    if effective_at.tzinfo is None:
        effective_at = effective_at.replace(tzinfo=UTC)

    with factory.begin() as session:
        replay = append_project_membership_history(
            session,
            membership=current,
            event_kind="ADDED",
            actor_subject_id="owner-history",
            effective_at=effective_at,
        )
    assert replay["membership_history_id"] == first["membership_history_id"]

    with (
        factory.begin() as session,
        pytest.raises(ValueError, match="replay semantics conflict"),
    ):
        append_project_membership_history(
            session,
            membership=current,
            event_kind="ROLE_CHANGED",
            actor_subject_id="owner-history",
            effective_at=effective_at,
        )


def test_point_and_range_resolvers_reconstruct_role_and_membership_intervals() -> None:
    _engine, factory = _runtime()
    memberships = SqlAlchemyEosProjectMembershipRepository(factory)
    history = SqlAlchemyEosProjectMembershipHistoryRepository(factory)
    memberships.add_membership(_membership(OWNER_ID, "owner-history", "OWNER"))
    memberships.add_membership(_membership(MEMBER_ID, "member-history", "MEMBER"))
    with factory.begin() as session:
        memberships.change_membership_role_in_session(
            session,
            tenant_id="tenant-history",
            project_id=PROJECT_ID,
            subject_id="member-history",
            member_role="VIEWER",
            changed_by_subject_id="owner-history",
        )
    memberships.remove_membership(
        tenant_id="tenant-history",
        project_id=PROJECT_ID,
        subject_id="member-history",
        removed_by_subject_id="owner-history",
    )
    memberships.add_membership(_membership(MEMBER_ID, "member-history", "VIEWER"))

    events = history.list_history(
        tenant_id="tenant-history", subject_id="member-history"
    )
    timestamps = [
        row["effective_at"]
        if row["effective_at"].tzinfo is not None
        else row["effective_at"].replace(tzinfo=UTC)
        for row in events
    ]
    point = timestamps[1] + (timestamps[2] - timestamps[1]) / 2
    point_evidence = history.resolve_point_evidence(
        tenant_id="tenant-history",
        project_id=PROJECT_ID,
        subject_id="member-history",
        as_of=point,
    )
    assert point_evidence["outcome"] == "FOUND"
    assert point_evidence["intervals"][0]["project_role"] == "VIEWER"
    assert point_evidence["evidence_hash"].startswith("sha256:")

    range_evidence = history.resolve_range_evidence(
        tenant_id="tenant-history",
        project_id=PROJECT_ID,
        subject_id="member-history",
        range_start=timestamps[0] - timedelta(seconds=1),
        range_end=timestamps[-1] + timedelta(seconds=1),
    )
    assert range_evidence["outcome"] == "FOUND"
    assert [item["project_role"] for item in range_evidence["intervals"]] == [
        "MEMBER",
        "VIEWER",
        "VIEWER",
    ]

    before = history.resolve_point_evidence(
        tenant_id="tenant-history",
        project_id=PROJECT_ID,
        subject_id="member-history",
        as_of=timestamps[0] - timedelta(seconds=1),
    )
    assert before["outcome"] == "OUTSIDE_MEMBERSHIP"
    missing = history.resolve_point_evidence(
        tenant_id="tenant-history",
        project_id=PROJECT_ID,
        subject_id="missing-member",
        as_of=datetime.now(UTC),
    )
    assert missing["outcome"] == "MISSING_EVIDENCE"

    with pytest.raises(ValueError, match="range_end"):
        history.resolve_range_evidence(
            tenant_id="tenant-history",
            project_id=PROJECT_ID,
            subject_id="member-history",
            range_start=datetime.now(UTC),
            range_end=datetime.now(UTC) - timedelta(days=1),
        )


@pytest.mark.parametrize("event_kind", ("ROLE_CHANGED", "REMOVED", "UNKNOWN"))
def test_malformed_history_sequence_fails_closed(event_kind: str) -> None:
    now = datetime.now(UTC)
    row = {
        "event_kind": event_kind,
        "effective_at": now,
        "membership_valid_from": now,
        "membership_valid_to": None,
        "member_role": "MEMBER",
        "source_version": 1,
        "history_completeness": "COMPLETE",
        "source_event_id": "event-1",
        "source_event_hash": "sha256:" + "0" * 64,
    }
    with pytest.raises(ValueError, match="history"):
        history_module._reconstruct_intervals([row])
