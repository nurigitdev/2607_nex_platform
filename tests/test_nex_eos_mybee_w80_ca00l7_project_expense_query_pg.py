from __future__ import annotations

import os
import uuid
from datetime import date

import psycopg
import pytest
from nex_eos import EOS_PROJECT_COMPANY_BINDING_TABLE
from nex_eos.project_expense_query import SqlAlchemyEosProjectExpenseQueryRepository
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, make_url
from test_nex_eos_mybee_voucher_candidate import (
    CANDIDATE_ID,
    COMPANY_ID,
    NOW,
    PROJECT_CODE,
    PROJECT_ID,
    _prepare_atomic_posting,
)
from test_nex_eos_mybee_w80_ca00l6_journal_numbering import _strict_runtime

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_EOS_W80_CA00L7_POSTGRES_SMOKE") == "1"

pytestmark = pytest.mark.skipif(
    not DATABASE_URL or not SMOKE_ENABLED,
    reason="Protected W80-CA00L.7 EOS PostgreSQL smoke is disabled",
)


def test_actual_postgres_business_number_lineage_and_zero_residue() -> None:
    schema_name = f"w80_ca00l7_{uuid.uuid4().hex}"
    psycopg_url = psycopg_database_url(DATABASE_URL)
    with psycopg.connect(psycopg_url, autocommit=True) as connection:
        assert connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone() == ("nex_eos_test", "nex_eos_user")
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name)))
    engine = None
    try:
        scoped_url = (
            make_url(DATABASE_URL)
            .update_query_dict({"options": f"-csearch_path={schema_name}"})
            .render_as_string(hide_password=False)
        )
        migration = run_service_migrations(
            "nex-eos", database_url=scoped_url, profile="test"
        )
        assert "2558_eos_voucher_execution_binding" in migration.applied
        engine = create_engine(scoped_url, pool_pre_ping=True, pool_size=4)
        _unused, sessions, candidate_repository, numbers = _strict_runtime(engine=engine)
        with sessions.begin() as session:
            session.execute(
                EOS_PROJECT_COMPANY_BINDING_TABLE.insert().values(
                    tenant_id="VO00",
                    binding_id=str(uuid.uuid4()),
                    project_id=PROJECT_ID,
                    company_id=COMPANY_ID,
                    valid_from=date(2026, 1, 1),
                    valid_until=None,
                    approved_proof_hash="sha256:" + "7" * 64,
                    state="APPROVED",
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        posting, payload = _prepare_atomic_posting(
            sessions,
            candidate_repository,
            business_numbers=numbers,
            posting_write_policy="SPEND_BOUND_NUMBERED",
        )
        posted = posting.execute(CANDIDATE_ID, payload)
        query = SqlAlchemyEosProjectExpenseQueryRepository(sessions)
        scope = query.resolve_scope(tenant_id="VO00", project_code=PROJECT_CODE)
        assert scope is not None
        result = query.read(
            tenant_id="VO00",
            project_id=scope["project_id"],
            project_code=PROJECT_CODE,
            company_id=scope["company_id"],
            fiscal_year=None,
            period_no=None,
            business_number=posted["result"]["journal_no"],
        )
        assert result["period"] is None
        assert result["operational_amounts"] == []
        assert result["lineage"] == [
            {
                "proposal_no": None,
                "spend_execution_no": "VO00-NVT0-SE-2026-000001",
                "voucher_no": "VO00-NVT0-VC-2026-000001",
                "journal_no": "VO00-NVT0-JE-2026-000001",
                "state": "POSTED",
                "amount": "10000.0000",
                "currency": "KRW",
                "posted_at": result["lineage"][0]["posted_at"],
            }
        ]
    finally:
        if engine is not None:
            engine.dispose()
        with psycopg.connect(psycopg_url, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema_name)
                )
            )
            assert connection.execute(
                "SELECT to_regnamespace(%s)", (schema_name,)
            ).fetchone() == (None,)
