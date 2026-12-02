from __future__ import annotations

import os
from datetime import UTC, datetime

import pytest
from nex_eos import OrganizationMembershipInput, OrgUnitInput, SqlAlchemyEosOrganizationRepository
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

TENANT = "W80M9D"
COMPANY_ID = "95000000-0000-4000-8000-000000000001"
MEMBERSHIP_ID = "96000000-0000-4000-8000-000000000001"


def _url() -> str:
    raw = os.environ.get("NEX_EOS_TEST_DATABASE_URL", "")
    if not raw:
        pytest.skip("NEX_EOS_TEST_DATABASE_URL is required")
    parsed = make_url(raw)
    assert parsed.database == "nex_eos_test"
    assert parsed.username == "nex_eos_user"
    return raw.replace("postgresql://", "postgresql+psycopg://", 1)


def test_actual_postgres_membership_restart_and_zero_residue() -> None:
    engine = create_engine(_url(), pool_pre_ping=True)
    sessions = sessionmaker(engine, expire_on_commit=False)
    now = datetime(2026, 12, 2, 5, 0, tzinfo=UTC)
    repository = SqlAlchemyEosOrganizationRepository(sessions)
    try:
        repository.create_org_unit(
            OrgUnitInput(TENANT, COMPANY_ID, "M9D", "M9D Company", "COMPANY", now)
        )
        repository.assign_membership(
            OrganizationMembershipInput(
                TENANT,
                MEMBERSHIP_ID,
                COMPANY_ID,
                {"type": "oa.user", "id": "employee-m9d"},
                now,
            )
        )

        restarted = SqlAlchemyEosOrganizationRepository(sessions)
        snapshot = restarted.organization_snapshot(tenant_id=TENANT)
        assert snapshot["org_units"][0]["org_unit_code"] == "M9D"
        assert snapshot["memberships"][0]["principal_id"] == "employee-m9d"
        with engine.connect() as connection:
            indexes = {
                row[0]
                for row in connection.execute(
                    text(
                        "SELECT indexname FROM pg_indexes "
                        "WHERE schemaname=current_schema() "
                        "AND tablename='eos_org_membership'"
                    )
                )
            }
        assert "ux_eos_org_membership_primary" in indexes
        assert "ux_eos_org_membership_active" in indexes
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM eos_org_membership WHERE tenant_id=:tenant"),
                {"tenant": TENANT},
            )
            connection.execute(
                text("DELETE FROM eos_org_unit WHERE tenant_id=:tenant"),
                {"tenant": TENANT},
            )
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT count(*) FROM eos_org_membership WHERE tenant_id=:tenant"),
                {"tenant": TENANT},
            ).scalar_one() == 0
        engine.dispose()
