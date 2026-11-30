from __future__ import annotations

import os
import uuid

import psycopg
import pytest
from nex_eos import EOS_JOURNAL_HEADER_TABLE, EOS_SPEND_EXECUTION_TABLE
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, make_url, select
from test_nex_eos_mybee_voucher_candidate import CANDIDATE_ID, _prepare_atomic_posting
from test_nex_eos_mybee_w80_ca00l6_journal_numbering import (
    EXECUTION_ID,
    _strict_runtime,
)

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_EOS_W80_CA00L6_POSTGRES_SMOKE") == "1"

pytestmark = pytest.mark.skipif(
    not DATABASE_URL or not SMOKE_ENABLED,
    reason="Protected W80-CA00L.6 EOS PostgreSQL smoke is disabled",
)


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )


def test_actual_postgres_atomic_number_settlement_replay_and_zero_residue() -> None:
    schema_name = f"w80_ca00l6_{uuid.uuid4().hex}"
    psycopg_url = psycopg_database_url(DATABASE_URL)
    with psycopg.connect(psycopg_url, autocommit=True) as connection:
        assert connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone() == ("nex_eos_test", "nex_eos_user")
        connection.execute(
            sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
        )

    engine = None
    try:
        scoped_url = _scoped_url(DATABASE_URL, schema_name)
        migration = run_service_migrations(
            "nex-eos", database_url=scoped_url, profile="test"
        )
        assert "2558_eos_voucher_execution_binding" in migration.applied
        engine = create_engine(scoped_url, pool_pre_ping=True, pool_size=4)
        _unused, sessions, repository, numbers = _strict_runtime(engine=engine)
        service, payload = _prepare_atomic_posting(
            sessions,
            repository,
            business_numbers=numbers,
            posting_write_policy="SPEND_BOUND_NUMBERED",
        )

        created = service.execute(CANDIDATE_ID, payload)
        replayed = service.execute(CANDIDATE_ID, payload)
        assert created["result"]["journal_no"] == "VO00-NVT0-JE-2026-000001"
        assert replayed["result"] == created["result"]
        with sessions() as session:
            assert session.execute(
                select(
                    EOS_JOURNAL_HEADER_TABLE.c.journal_no,
                    EOS_SPEND_EXECUTION_TABLE.c.state,
                ).join(
                    EOS_SPEND_EXECUTION_TABLE,
                    EOS_SPEND_EXECUTION_TABLE.c.tenant_id
                    == EOS_JOURNAL_HEADER_TABLE.c.tenant_id,
                )
                .where(EOS_SPEND_EXECUTION_TABLE.c.execution_id == EXECUTION_ID)
            ).one() == ("VO00-NVT0-JE-2026-000001", "POSTED")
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
