"""Actual owner-schema component acceptance; reconnect is not a process restart."""

from __future__ import annotations

import os
from datetime import UTC, datetime

import pytest
from nex_eos import (
    OrganizationMembershipInput,
    OrgUnitInput,
    SqlAlchemyEosOrganizationRepository,
)
from sqlalchemy import text
from test_platform_mybee_w80_ca00za9c_postgres import owner_schema

TENANT = "W80M9D"
COMPANY_ID = "95000000-0000-4000-8000-000000000001"
MEMBERSHIP_ID = "96000000-0000-4000-8000-000000000001"


def test_actual_postgres_membership_reconnect_and_zero_residue(
    record_testsuite_property,
) -> None:
    if not os.environ.get("NEX_EOS_TEST_DATABASE_URL"):
        pytest.skip("NEX_EOS_TEST_DATABASE_URL is required")
    now = datetime(2026, 12, 2, 5, 0, tzinfo=UTC)
    with owner_schema("nex-eos", record_testsuite_property) as (engine, sessions):
        repository = SqlAlchemyEosOrganizationRepository(sessions)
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

        engine.dispose()
        reconnected = SqlAlchemyEosOrganizationRepository(sessions)
        snapshot = reconnected.organization_snapshot(tenant_id=TENANT)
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
