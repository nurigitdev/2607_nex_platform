"""Source/owner component checks, never installed historical admission proof."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from nex_eos import (
    EOS_METADATA,
    EosOrganizationHistoryError,
    OrganizationMembershipInput,
    OrgUnitInput,
    SqlAlchemyEosOrganizationHistoryRepository,
    SqlAlchemyEosOrganizationRepository,
)
from nex_eos.hr_workforce_authority import (
    EosHrWorkforceAuthorityService,
    HrWorkforceAuthorityError,
)
from nex_runtime.hr_authority_contracts import HrRosterQuery
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = (
    ROOT / "domains/mybee/config/organization_history/"
    "w80_ca00za9h1_historical_authority_entry.v1.json"
)


@pytest.fixture
def owners():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    try:
        yield (
            sessions,
            SqlAlchemyEosOrganizationRepository(sessions),
            SqlAlchemyEosOrganizationHistoryRepository(sessions),
        )
    finally:
        engine.dispose()


def test_history_entry_contract_allows_input_not_fixture_authority():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    assert contract["slice"] == "W80-CA00Z-A.9H.1"
    assert contract["status"] == "CONTRACT_CLOSED_H2_ADMITTED"
    assert contract["runtime_configuration"] is False
    assert contract["authority_receipt"] is False
    for source in contract["source_inventory"]:
        assert (ROOT / source["source"]).is_file()
        assert source["proves_pre_foundation_history"] is False
    assert contract["source_availability"]["admitted_historical_sources"] == []
    assert contract["storage_fit"]["new_table_or_migration_implemented"] is False
    assert contract["storage_fit"]["fake_projection_versions_allowed"] is False
    assert (
        contract["temporal_contract"]["historical_authority_revival_allowed"] is False
    )
    assert contract["receipt_contract"]["ttl_seconds"] == 60
    assert contract["receipt_contract"]["new_workforce_schema_admitted"] is False
    assert contract["entry_decision"]["parent_a9_installed_acceptance"] == "NOT_GRANTED"
    assert contract["entry_decision"]["stage_b_entry"] == "BLOCK"
    assert contract["source_availability"]["synthetic_input_allowed"] is True
    assert (
        contract["source_availability"]["synthetic_input_may_supply_authority"] is False
    )
    assert contract["entry_decision"]["h1_contract_closure"] == "CLOSED"
    assert (
        contract["entry_decision"]["h3"]
        == contract["entry_decision"]["h4"]
        == "NOT_STARTED"
    )


def test_real_writer_does_not_backdate_live_history_from_business_validity(owners):
    _sessions, organization, history = owners
    tenant, unit_id = "H1-LIVE", str(uuid4())
    before = datetime.now(UTC)
    valid_from = before - timedelta(days=60)
    unit = organization.create_org_unit(
        OrgUnitInput(tenant, unit_id, "HISTORY-H1", "Company", "COMPANY", valid_from),
        actor_subject_id="current-organization-admin",
    )
    organization.assign_membership(
        OrganizationMembershipInput(
            tenant,
            str(uuid4()),
            unit_id,
            {"type": "oa.user", "id": "employee"},
            valid_from,
        ),
        actor_subject_id="current-organization-admin",
    )
    rows = history.list_unit_history(tenant_id=tenant, org_unit_id=unit_id)
    memberships = history.list_membership_history(
        tenant_id=tenant, principal_id="employee"
    )
    assert len(rows) == len(memberships) == 1
    for row in (*rows, *memberships):
        assert row["effective_at"].replace(tzinfo=UTC) >= before
        assert row["recorded_at"].replace(tzinfo=UTC) >= before
        assert row["history_origin"] == "LIVE"
        assert row["history_completeness"] == "COMPLETE"
    assert rows[0]["effective_at"].replace(tzinfo=UTC) == unit["created_at"]
    with pytest.raises(EosOrganizationHistoryError) as error:
        history.resolve_interval_observation(
            tenant_id=tenant,
            root_org_unit_id=unit_id,
            period_start=valid_from,
            period_end=before - timedelta(days=1),
        )
    assert error.value.error_code == "HISTORICAL_ORGANIZATION_NOT_EFFECTIVE"
    assert error.value.status_code == 404
    assert history.list_unit_history(tenant_id=tenant, org_unit_id=unit_id) == rows
    assert (
        history.list_membership_history(tenant_id=tenant, principal_id="employee")
        == memberships
    )


def test_backfill_of_live_facts_is_a_noop_not_historical_admission(owners):
    _sessions, organization, history = owners
    tenant, unit_id = "H1-REPLAY", str(uuid4())
    command = OrgUnitInput(
        tenant,
        unit_id,
        "REPLAY-H1",
        "Company",
        "COMPANY",
        datetime.now(UTC) - timedelta(days=90),
    )
    organization.create_org_unit(command, actor_subject_id="original-actor")
    original = history.list_unit_history(tenant_id=tenant, org_unit_id=unit_id)
    organization.create_org_unit(command, actor_subject_id="different-replay-actor")
    for _ in range(2):
        result = history.backfill_current_projection(tenant_id=tenant)
        assert result["counts"]["org_units"] == {
            "scanned": 1,
            "inserted": 0,
            "replayed": 1,
        }
    assert history.list_unit_history(tenant_id=tenant, org_unit_id=unit_id) == original
    assert original[0]["actor_subject_id"] == "original-actor"


@pytest.mark.parametrize(
    ("authorization", "expected_code", "status"),
    [
        ({"active": False}, "HR_CURRENT_SCOPE_DENIED", 403),
        ({"scopes": []}, "HR_CURRENT_SCOPE_DENIED", 403),
        ({"tenant_id": "different-tenant"}, "HR_CURRENT_SCOPE_DENIED", 403),
        ({"subject_id": "former-leader"}, "HR_CURRENT_SCOPE_DENIED", 403),
        ({"revision_hash": "unverified"}, "HR_AUTHORIZATION_INVALID", 503),
        (RuntimeError("OA unavailable"), "HR_AUTHORIZATION_UNAVAILABLE", 503),
    ],
)
def test_current_authority_is_checked_before_missing_history(
    owners,
    authorization,
    expected_code,
    status,
):
    sessions, _organization, _history = owners
    calls = []

    class CurrentAuthorization:
        def effective_authorization(self, *, tenant_id, subject_id):
            calls.append((tenant_id, subject_id))
            if isinstance(authorization, Exception):
                raise authorization
            return {
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "active": True,
                "scopes": ["hr:attendance-period:close"],
                "revision_hash": "a" * 64,
                **authorization,
            }

    day = (datetime.now(UTC) - timedelta(days=60)).date()
    query = HrRosterQuery(
        company_id=uuid4(),
        scope_kind="COMPANY",
        action="hr:attendance-period:close",
        period_start=day,
        period_end=day,
    )
    service = EosHrWorkforceAuthorityService(sessions, CurrentAuthorization())
    with pytest.raises(HrWorkforceAuthorityError) as error:
        service.resolve_roster(
            tenant_id="H1-AUTH", actor_subject_id="current-actor", query=query
        )
    assert (error.value.code, error.value.status_code) == (expected_code, status)
    assert calls == [("H1-AUTH", "current-actor")]
