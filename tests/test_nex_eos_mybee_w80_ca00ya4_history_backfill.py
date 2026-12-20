from __future__ import annotations

from datetime import UTC, datetime, timedelta

from nex_eos import (
    EOS_METADATA,
    EOS_ORG_MEMBERSHIP_TABLE,
    EOS_ORG_UNIT_TABLE,
    EOS_POSITION_ASSIGNMENT_TABLE,
    EOS_POSITION_TABLE,
    OrgUnitInput,
    SqlAlchemyEosOrganizationHistoryRepository,
    SqlAlchemyEosOrganizationRepository,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "tenant-history-backfill"
UNIT_ID = "30000000-0000-4000-8000-000000000001"
POSITION_ID = "30000000-0000-4000-8000-000000000002"
MEMBERSHIP_ID = "30000000-0000-4000-8000-000000000003"
ASSIGNMENT_ID = "30000000-0000-4000-8000-000000000004"
AT = datetime(2025, 1, 2, 3, 4, 5, tzinfo=UTC)


def _runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, factory


def _seed_legacy_projection(engine) -> None:
    with engine.begin() as connection:
        connection.execute(
            EOS_ORG_UNIT_TABLE.insert().values(
                tenant_id=TENANT,
                org_unit_id=UNIT_ID,
                org_unit_code="TEAM-LEGACY",
                name="Legacy Team",
                org_unit_type="TEAM",
                parent_org_unit_id=None,
                status="ACTIVE",
                effective_from=AT - timedelta(days=365),
                effective_until=None,
                version=4,
                created_at=AT - timedelta(days=365),
                updated_at=AT,
            )
        )
        connection.execute(
            EOS_POSITION_TABLE.insert().values(
                tenant_id=TENANT,
                position_id=POSITION_ID,
                position_type="TEAM_LEAD",
                org_unit_id=UNIT_ID,
                status="ACTIVE",
                created_at=AT - timedelta(days=365),
                updated_at=AT,
            )
        )
        connection.execute(
            EOS_ORG_MEMBERSHIP_TABLE.insert().values(
                tenant_id=TENANT,
                org_membership_id=MEMBERSHIP_ID,
                org_unit_id=UNIT_ID,
                principal_ref_type="oa.user",
                principal_id="legacy-member",
                membership_kind="PRIMARY",
                status="ACTIVE",
                effective_from=AT - timedelta(days=365),
                effective_until=None,
                version=3,
                created_at=AT - timedelta(days=365),
                updated_at=AT,
            )
        )
        connection.execute(
            EOS_POSITION_ASSIGNMENT_TABLE.insert().values(
                tenant_id=TENANT,
                position_assignment_id=ASSIGNMENT_ID,
                position_id=POSITION_ID,
                principal_ref_type="oa.user",
                principal_id="legacy-leader",
                status="INACTIVE",
                effective_from=AT - timedelta(days=300),
                effective_until=AT,
                version=2,
                created_at=AT - timedelta(days=300),
                updated_at=AT,
            )
        )


def test_backfill_is_deterministic_partial_and_replay_safe() -> None:
    engine, factory = _runtime()
    _seed_legacy_projection(engine)
    repository = SqlAlchemyEosOrganizationHistoryRepository(factory)

    first = repository.backfill_current_projection(tenant_id=TENANT)
    first_ids = {
        row["source_event_hash"]
        for row in (
            repository.list_unit_history(tenant_id=TENANT)
            + repository.list_membership_history(tenant_id=TENANT)
            + repository.list_assignment_history(tenant_id=TENANT)
        )
    }
    second = repository.backfill_current_projection(tenant_id=TENANT)

    assert [value["inserted"] for value in first["counts"].values()] == [1, 1, 1]
    assert [value["replayed"] for value in second["counts"].values()] == [1, 1, 1]
    assert first["report_hash"].startswith("sha256:")
    assert second["report_hash"].startswith("sha256:")
    assert first["earliest_proven_at"] == AT.isoformat(timespec="microseconds")
    histories = (
        repository.list_unit_history(tenant_id=TENANT)
        + repository.list_membership_history(tenant_id=TENANT)
        + repository.list_assignment_history(tenant_id=TENANT)
    )
    assert {row["source_event_hash"] for row in histories} == first_ids
    assert {row["history_origin"] for row in histories} == {"BACKFILL"}
    assert {row["history_completeness"] for row in histories} == {
        "PARTIAL_PRE_FOUNDATION"
    }
    assert {row["actor_subject_id"] for row in histories} == {
        "system:organization-history-backfill"
    }
    assert histories[-1]["event_kind"] == "BASELINE_INACTIVE"


def test_live_history_is_not_reclassified_by_backfill() -> None:
    _engine, factory = _runtime()
    SqlAlchemyEosOrganizationRepository(factory).create_org_unit(
        OrgUnitInput(TENANT, UNIT_ID, "TEAM-LIVE", "Live Team", "TEAM", AT),
        actor_subject_id="tenant-admin",
    )
    repository = SqlAlchemyEosOrganizationHistoryRepository(factory)

    report = repository.backfill_current_projection(tenant_id=TENANT)
    history = repository.list_unit_history(tenant_id=TENANT)

    assert report["counts"]["org_units"] == {
        "scanned": 1,
        "inserted": 0,
        "replayed": 1,
    }
    assert history[0]["event_kind"] == "CREATED"
    assert history[0]["history_origin"] == "LIVE"
    assert history[0]["history_completeness"] == "COMPLETE"
