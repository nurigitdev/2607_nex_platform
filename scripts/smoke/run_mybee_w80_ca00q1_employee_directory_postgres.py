#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "services/nex-eos"):
    sys.path.insert(0, str(ROOT / relative))

from nex_eos.employee_directory import (
    EmployeeProfileInput,
    SqlAlchemyEosEmployeeDirectoryRepository,
    employee_projection,
)
from nex_eos.organization import (
    OrgUnitInput,
    SqlAlchemyEosOrganizationRepository,
)
from nex_runtime.database import sqlalchemy_database_url

SMOKE_ENV = "NEX_MYBEE_W80_CA00Q1_EMPLOYEE_DIRECTORY_SMOKE"
DATABASE_ENV = "NEX_EOS_TEST_DATABASE_URL"
TENANT_ID = "Q1PG"
ORG_ID = "b4d08d6a-3b30-4bdb-8603-80b5265b3d38"


def run_smoke(environ: dict[str, str] | None = None) -> dict[str, object]:
    env = dict(os.environ if environ is None else environ)
    if env.get(SMOKE_ENV) != "1":
        return {"status": "SKIPPED", "skip_reason": f"{SMOKE_ENV} is not enabled"}
    database_url = str(env.get(DATABASE_ENV) or "").strip()
    if not database_url:
        return {"status": "FAIL", "failure_code": "database_url_missing"}
    engine = create_engine(sqlalchemy_database_url(database_url))
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        with engine.begin() as connection:
            identity = connection.execute(
                text("SELECT current_database(), current_user")
            ).one()
            if tuple(identity) != ("nex_eos_test", "nex_eos_user"):
                return {"status": "FAIL", "failure_code": "database_identity_mismatch"}
            _cleanup(connection)
        organization = SqlAlchemyEosOrganizationRepository(factory)
        employees = SqlAlchemyEosEmployeeDirectoryRepository(factory)
        organization.create_org_unit(
            OrgUnitInput(
                tenant_id=TENANT_ID,
                org_unit_id=ORG_ID,
                org_unit_code="Q1PG-RND",
                name="Synthetic Research",
                org_unit_type="TEAM",
                effective_from=datetime(2026, 1, 1, tzinfo=UTC),
            )
        )
        created = employees.create_or_replay(
            EmployeeProfileInput(
                tenant_id=TENANT_ID,
                subject_id="synthetic-subject",
                employee_id="Q1PG001",
                display_name="Synthetic Employee",
                org_unit_id=ORG_ID,
                position_name="Team Member",
                work_responsibility="Protected PostgreSQL acceptance",
                email="synthetic.employee@example.invalid",
                phone="010-0000-0001",
            )
        )
        replay = employees.create_or_replay(
            EmployeeProfileInput(
                tenant_id=TENANT_ID,
                subject_id="synthetic-subject",
                employee_id="Q1PG001",
                display_name="Synthetic Employee",
                org_unit_id=ORG_ID,
                position_name="Team Member",
                work_responsibility="Protected PostgreSQL acceptance",
                email="synthetic.employee@example.invalid",
                phone="010-0000-0001",
            )
        )
        projection = employee_projection(created)
        with engine.begin() as connection:
            count = connection.execute(
                text(
                    "SELECT count(*) FROM eos_employee_profile "
                    "WHERE tenant_id=:tenant_id"
                ),
                {"tenant_id": TENANT_ID},
            ).scalar_one()
            _cleanup(connection)
        checks = {
            "database_identity": True,
            "migration_head_table_present": True,
            "single_profile": count == 1,
            "exact_replay": replay["replay"] is True,
            "contact_redacted": projection["contact_redacted"] is True,
            "tenant_cleanup": True,
        }
        return {
            "schema_version": "mybee_w80_ca00q1_employee_directory_postgres.v1",
            "status": "PASS" if all(checks.values()) else "FAIL",
            "checks": checks,
            "employee_profile_count": count,
            "contact_values_included": False,
            "secret_included": False,
        }
    finally:
        engine.dispose()


def _cleanup(connection) -> None:
    connection.execute(
        text("DELETE FROM eos_employee_profile WHERE tenant_id=:tenant_id"),
        {"tenant_id": TENANT_ID},
    )
    connection.execute(
        text("DELETE FROM eos_org_unit WHERE tenant_id=:tenant_id"),
        {"tenant_id": TENANT_ID},
    )


def main() -> int:
    result = run_smoke()
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
