from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from nex_eos import (
    EOS_METADATA,
    EOS_ORG_MEMBERSHIP_HISTORY_TABLE,
    EOS_ORG_UNIT_HISTORY_TABLE,
    EOS_POSITION_ASSIGNMENT_HISTORY_TABLE,
    OrganizationMembershipInput,
    OrgUnitInput,
    PositionAssignmentInput,
    PositionInput,
    SqlAlchemyEosOrganizationHistoryRepository,
    SqlAlchemyEosOrganizationRepository,
    append_org_membership_history,
    append_org_unit_history,
    append_position_assignment_history,
)
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
TENANT = "tenant-org-history"
UNIT_ID = "10000000-0000-4000-8000-000000000001"
POSITION_ID = "10000000-0000-4000-8000-000000000002"
ASSIGNMENT_ID = "10000000-0000-4000-8000-000000000003"
MEMBERSHIP_ID = "10000000-0000-4000-8000-000000000004"
AT = datetime(2026, 12, 20, 1, 2, 3, tzinfo=UTC)


def _runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, factory


def _current(factory):
    repository = SqlAlchemyEosOrganizationRepository(factory)
    unit = repository.create_org_unit(
        OrgUnitInput(TENANT, UNIT_ID, "TEAM-A", "Team A", "TEAM", AT)
    )
    repository.create_position(PositionInput(TENANT, POSITION_ID, "TEAM_LEAD", UNIT_ID))
    membership = repository.assign_membership(
        OrganizationMembershipInput(
            TENANT,
            MEMBERSHIP_ID,
            UNIT_ID,
            {"type": "oa.user", "id": "member-a"},
            AT,
        )
    )
    assignment = repository.assign_position(
        PositionAssignmentInput(
            TENANT,
            ASSIGNMENT_ID,
            POSITION_ID,
            {"type": "oa.user", "id": "leader-a"},
            AT,
        )
    )
    assignment = {
        **assignment,
        "position_type": "TEAM_LEAD",
        "org_unit_id": UNIT_ID,
    }
    return unit, membership, assignment


def test_typed_histories_append_and_replay_deterministically() -> None:
    _engine, factory = _runtime()
    unit, membership, assignment = _current(factory)

    with factory.begin() as session:
        unit_event = append_org_unit_history(
            session,
            unit=unit,
            event_kind="CREATED",
            actor_subject_id="tenant-admin",
            effective_at=AT,
        )
        member_event = append_org_membership_history(
            session,
            membership=membership,
            event_kind="ASSIGNED",
            actor_subject_id="tenant-admin",
            effective_at=AT,
        )
        leader_event = append_position_assignment_history(
            session,
            assignment=assignment,
            event_kind="ASSIGNED",
            actor_subject_id="tenant-admin",
            effective_at=AT,
        )

    history = SqlAlchemyEosOrganizationHistoryRepository(factory)
    assert (
        history.list_unit_history(tenant_id=TENANT)[0]["unit_history_id"]
        == unit_event["unit_history_id"]
    )
    assert (
        history.list_membership_history(tenant_id=TENANT)[0]["membership_history_id"]
        == member_event["membership_history_id"]
    )
    assert (
        history.list_assignment_history(tenant_id=TENANT)[0]["assignment_history_id"]
        == leader_event["assignment_history_id"]
    )
    assert all(
        event["source_event_hash"].startswith("sha256:")
        for event in (unit_event, member_event, leader_event)
    )

    with factory.begin() as session:
        replay = append_org_unit_history(
            session,
            unit=unit,
            event_kind="CREATED",
            actor_subject_id="tenant-admin",
            effective_at=AT,
        )
    assert replay["unit_history_id"] == unit_event["unit_history_id"]
    assert len(history.list_unit_history(tenant_id=TENANT)) == 1


def test_changed_replay_conflicts_without_duplicate_history() -> None:
    _engine, factory = _runtime()
    unit, _membership, _assignment = _current(factory)
    with factory.begin() as session:
        append_org_unit_history(
            session,
            unit=unit,
            event_kind="CREATED",
            actor_subject_id="tenant-admin",
            effective_at=AT,
        )

    with (
        factory.begin() as session,
        pytest.raises(ValueError, match="replay semantics conflict"),
    ):
        append_org_unit_history(
            session,
            unit=unit,
            event_kind="REVISED",
            actor_subject_id="tenant-admin",
            effective_at=AT,
        )

    with factory() as session:
        assert (
            session.scalar(select(func.count()).select_from(EOS_ORG_UNIT_HISTORY_TABLE))
            == 1
        )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    (
        ("event_kind", "UNKNOWN", "event_kind"),
        ("history_origin", "IMPORTED", "history_origin"),
        ("history_completeness", "GUESSED", "history_completeness"),
        ("effective_at", AT.replace(tzinfo=None), "timezone-aware"),
    ),
)
def test_history_contract_rejects_invalid_values(field, value, message) -> None:
    _engine, factory = _runtime()
    unit, _membership, _assignment = _current(factory)
    values = {
        "unit": unit,
        "event_kind": "CREATED",
        "actor_subject_id": "tenant-admin",
        "effective_at": AT,
        "history_origin": "LIVE",
        "history_completeness": "COMPLETE",
    }
    values[field] = value
    with factory.begin() as session, pytest.raises(ValueError, match=message):
        append_org_unit_history(session, **values)


def test_metadata_and_migration_define_three_immutable_typed_histories() -> None:
    assert {
        EOS_ORG_UNIT_HISTORY_TABLE.name,
        EOS_ORG_MEMBERSHIP_HISTORY_TABLE.name,
        EOS_POSITION_ASSIGNMENT_HISTORY_TABLE.name,
    } == {
        "eos_org_unit_history",
        "eos_org_membership_history",
        "eos_position_assignment_history",
    }
    migration = (
        ROOT / "database/nex-eos/migrations/2579_eos_organization_history.sql"
    ).read_text(encoding="utf-8")
    for table in (
        "eos_org_unit_history",
        "eos_org_membership_history",
        "eos_position_assignment_history",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in migration
        assert f"BEFORE UPDATE OR DELETE ON {table}" in migration
    assert "2579_eos_organization_history" in migration
    assert "PARTIAL_PRE_FOUNDATION" in migration
