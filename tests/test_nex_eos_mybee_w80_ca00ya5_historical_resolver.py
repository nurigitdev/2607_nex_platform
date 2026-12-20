from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from nex_eos import (
    EOS_METADATA,
    EOS_ORG_MEMBERSHIP_TABLE,
    EOS_ORG_UNIT_TABLE,
    EOS_POSITION_ASSIGNMENT_TABLE,
    EOS_POSITION_TABLE,
    EosOrganizationHistoryError,
    SqlAlchemyEosOrganizationHistoryRepository,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "tenant-history-resolver"
COMPANY_ID = "50000000-0000-4000-8000-000000000001"
TEAM_ID = "50000000-0000-4000-8000-000000000002"
PART_ID = "50000000-0000-4000-8000-000000000003"
POSITION_ID = "50000000-0000-4000-8000-000000000004"
MEMBERSHIP_ID = "50000000-0000-4000-8000-000000000005"
ASSIGNMENT_ID = "50000000-0000-4000-8000-000000000006"
BASELINE = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)


def _runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, SqlAlchemyEosOrganizationHistoryRepository(factory)


def _seed_projection(engine) -> None:
    created = BASELINE - timedelta(days=365)
    with engine.begin() as connection:
        for unit_id, code, kind, parent in (
            (COMPANY_ID, "COMPANY", "COMPANY", None),
            (TEAM_ID, "TEAM-A", "TEAM", COMPANY_ID),
            (PART_ID, "PART-A", "PART", TEAM_ID),
        ):
            connection.execute(
                EOS_ORG_UNIT_TABLE.insert().values(
                    tenant_id=TENANT,
                    org_unit_id=unit_id,
                    org_unit_code=code,
                    name=code,
                    org_unit_type=kind,
                    parent_org_unit_id=parent,
                    status="ACTIVE",
                    effective_from=created,
                    effective_until=None,
                    version=2,
                    created_at=created,
                    updated_at=BASELINE,
                )
            )
        connection.execute(
            EOS_POSITION_TABLE.insert().values(
                tenant_id=TENANT,
                position_id=POSITION_ID,
                position_type="TEAM_LEAD",
                org_unit_id=TEAM_ID,
                status="ACTIVE",
                created_at=created,
                updated_at=BASELINE,
            )
        )
        connection.execute(
            EOS_ORG_MEMBERSHIP_TABLE.insert().values(
                tenant_id=TENANT,
                org_membership_id=MEMBERSHIP_ID,
                org_unit_id=PART_ID,
                principal_ref_type="oa.user",
                principal_id="member-a",
                membership_kind="PRIMARY",
                status="ACTIVE",
                effective_from=created,
                effective_until=None,
                version=3,
                created_at=created,
                updated_at=BASELINE,
            )
        )
        connection.execute(
            EOS_POSITION_ASSIGNMENT_TABLE.insert().values(
                tenant_id=TENANT,
                position_assignment_id=ASSIGNMENT_ID,
                position_id=POSITION_ID,
                principal_ref_type="oa.user",
                principal_id="team-leader",
                status="ACTIVE",
                effective_from=created,
                effective_until=None,
                version=2,
                created_at=created,
                updated_at=BASELINE,
            )
        )


def test_resolver_reconstructs_subtree_roster_and_leadership_at_one_time() -> None:
    engine, repository = _runtime()
    _seed_projection(engine)
    repository.backfill_current_projection(tenant_id=TENANT)

    observed = repository.resolve_observation(
        tenant_id=TENANT,
        root_org_unit_id=TEAM_ID,
        observation_time=BASELINE + timedelta(days=1),
    )
    replay = repository.resolve_observation(
        tenant_id=TENANT,
        root_org_unit_id=TEAM_ID,
        observation_time=BASELINE + timedelta(days=1),
    )

    assert observed["root"]["org_unit_code"] == "TEAM-A"
    assert [item["org_unit_code"] for item in observed["ancestors"]] == ["COMPANY"]
    assert {item["org_unit_code"] for item in observed["subtree_units"]} == {
        "TEAM-A",
        "PART-A",
    }
    assert observed["roster"][0]["principal_id"] == "member-a"
    assert observed["leadership"][0]["principal_id"] == "team-leader"
    assert observed["history_completeness"] == ["PARTIAL_PRE_FOUNDATION"]
    assert observed["evidence_hash"] == replay["evidence_hash"]


def test_resolver_fails_closed_before_partial_baseline() -> None:
    engine, repository = _runtime()
    _seed_projection(engine)
    repository.backfill_current_projection(tenant_id=TENANT)

    with pytest.raises(EosOrganizationHistoryError) as error:
        repository.resolve_observation(
            tenant_id=TENANT,
            root_org_unit_id=TEAM_ID,
            observation_time=BASELINE - timedelta(seconds=1),
        )
    assert error.value.error_code == "HISTORICAL_ORGANIZATION_EVIDENCE_INCOMPLETE"


def test_resolver_rejects_unknown_identity_future_and_invalid_selector() -> None:
    engine, repository = _runtime()
    _seed_projection(engine)
    repository.backfill_current_projection(tenant_id=TENANT)

    with pytest.raises(EosOrganizationHistoryError) as missing:
        repository.resolve_observation(
            tenant_id=TENANT,
            root_org_unit_id="50000000-0000-4000-8000-000000000099",
            observation_time=BASELINE + timedelta(days=1),
        )
    assert missing.value.error_code == "HISTORICAL_ORGANIZATION_NOT_FOUND"

    with pytest.raises(EosOrganizationHistoryError) as future:
        repository.resolve_observation(
            tenant_id=TENANT,
            root_org_unit_id=TEAM_ID,
            observation_time=datetime.now(UTC) + timedelta(days=1),
        )
    assert future.value.error_code == "HISTORICAL_ORGANIZATION_FUTURE_TIME"

    with pytest.raises(EosOrganizationHistoryError) as selector:
        repository.resolve_observation(
            tenant_id=TENANT,
            root_org_unit_id=TEAM_ID,
            observation_time=BASELINE + timedelta(days=1),
            membership_kinds=("OWNER",),
        )
    assert selector.value.error_code == "HISTORICAL_ORGANIZATION_SELECTOR_INVALID"


def test_resolver_does_not_leak_cross_tenant_history() -> None:
    engine, repository = _runtime()
    _seed_projection(engine)
    repository.backfill_current_projection(tenant_id=TENANT)

    with pytest.raises(EosOrganizationHistoryError) as error:
        repository.resolve_observation(
            tenant_id="other-tenant",
            root_org_unit_id=TEAM_ID,
            observation_time=BASELINE + timedelta(days=1),
        )
    assert error.value.error_code == "HISTORICAL_ORGANIZATION_NOT_FOUND"


def test_resolver_pages_roster_with_a_deterministic_opaque_cursor() -> None:
    engine, repository = _runtime()
    _seed_projection(engine)
    with engine.begin() as connection:
        connection.execute(
            EOS_ORG_MEMBERSHIP_TABLE.insert().values(
                tenant_id=TENANT,
                org_membership_id="50000000-0000-4000-8000-000000000007",
                org_unit_id=PART_ID,
                principal_ref_type="oa.user",
                principal_id="member-b",
                membership_kind="PRIMARY",
                status="ACTIVE",
                effective_from=BASELINE - timedelta(days=365),
                effective_until=None,
                version=1,
                created_at=BASELINE - timedelta(days=365),
                updated_at=BASELINE,
            )
        )
    repository.backfill_current_projection(tenant_id=TENANT)

    first = repository.resolve_observation(
        tenant_id=TENANT,
        root_org_unit_id=TEAM_ID,
        observation_time=BASELINE + timedelta(days=1),
        roster_limit=1,
    )
    second = repository.resolve_observation(
        tenant_id=TENANT,
        root_org_unit_id=TEAM_ID,
        observation_time=BASELINE + timedelta(days=1),
        roster_limit=1,
        roster_cursor=first["next_roster_cursor"],
    )

    assert [first["roster"][0]["principal_id"], second["roster"][0]["principal_id"]] == [
        "member-a",
        "member-b",
    ]
    assert first["next_roster_cursor"] is not None
    assert second["next_roster_cursor"] is None
    assert first["evidence_hash"] != second["evidence_hash"]

    with pytest.raises(EosOrganizationHistoryError) as invalid:
        repository.resolve_observation(
            tenant_id=TENANT,
            root_org_unit_id=TEAM_ID,
            observation_time=BASELINE + timedelta(days=1),
            roster_cursor="not-a-cursor",
        )
    assert invalid.value.error_code == "HISTORICAL_ORGANIZATION_SELECTOR_INVALID"

    for invalid_limit in (True, 0, 1.5, 101):
        with pytest.raises(EosOrganizationHistoryError) as invalid:
            repository.resolve_observation(
                tenant_id=TENANT,
                root_org_unit_id=TEAM_ID,
                observation_time=BASELINE + timedelta(days=1),
                roster_limit=invalid_limit,  # type: ignore[arg-type]
            )
        assert invalid.value.error_code == "HISTORICAL_ORGANIZATION_SELECTOR_INVALID"

    with pytest.raises(EosOrganizationHistoryError) as malformed_base64:
        repository.resolve_observation(
            tenant_id=TENANT,
            root_org_unit_id=TEAM_ID,
            observation_time=BASELINE + timedelta(days=1),
            roster_cursor="%%%%",
        )
    assert (
        malformed_base64.value.error_code
        == "HISTORICAL_ORGANIZATION_SELECTOR_INVALID"
    )
