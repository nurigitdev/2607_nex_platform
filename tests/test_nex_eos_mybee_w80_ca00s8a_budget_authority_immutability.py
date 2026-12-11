from __future__ import annotations

import os
import uuid
from pathlib import Path

import psycopg
import pytest
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from test_nex_eos_mybee_w80_ca00s6_budget_execution_pg import (
    _runtime,
    _seed_budget_authority,
)

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = (
    ROOT
    / "database/nex-eos/migrations/2571_eos_budget_authority_immutability.sql"
)
DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_EOS_W80_CA00S8A_POSTGRES_SMOKE") == "1"

IMMUTABLE_TABLES = (
    "eos_budget_book",
    "eos_budget",
    "eos_project_budget_binding",
)


def _scoped_url(database_url: str, schema_name: str) -> str:
    from sqlalchemy import make_url

    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )


def test_ca00s8a_migration_freezes_all_approved_authority_tables() -> None:
    source = MIGRATION.read_text(encoding="utf-8")

    assert "2571_eos_budget_authority_immutability" in {
        migration.version for migration in load_migrations("nex-eos")
    }
    assert "eos_reject_approved_budget_authority_mutation" in source
    for table in IMMUTABLE_TABLES:
        assert f"BEFORE UPDATE OR DELETE ON {table}" in source
    assert "CREATE TABLE" not in source
    assert "CREATE QUEUE" not in source


@pytest.mark.skipif(
    not (DATABASE_URL and SMOKE_ENABLED),
    reason="Protected W80-CA00S.8A PostgreSQL smoke is disabled",
)
def test_actual_postgres_rejects_budget_authority_update_and_delete() -> None:
    schema = f"w80_ca00s8a_eos_{uuid.uuid4().hex[:12]}"
    engine = None
    with psycopg.connect(psycopg_database_url(DATABASE_URL), autocommit=True) as connection:
        assert connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone() == ("nex_eos_test", "nex_eos_user")
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        scoped_url = _scoped_url(DATABASE_URL, schema)
        migration = run_service_migrations(
            "nex-eos", database_url=scoped_url, profile="test"
        )
        assert "2571_eos_budget_authority_immutability" in migration.applied
        engine = create_engine(scoped_url, pool_pre_ping=True)
        _engine, sessions, _candidates, _command, _authorization = _runtime(
            engine=engine
        )
        _seed_budget_authority(sessions)

        mutations = (
            "UPDATE eos_budget_book SET state = 'CLOSING'",
            "DELETE FROM eos_budget_book",
            "UPDATE eos_budget SET approved_functional_amount = 1.0000",
            "DELETE FROM eos_budget",
            "UPDATE eos_project_budget_binding SET allocation_limit_amount = 1.0000",
            "DELETE FROM eos_project_budget_binding",
        )
        for statement in mutations:
            with (
                pytest.raises(DBAPIError, match="Approved Budget authority table"),
                sessions.begin() as session,
            ):
                session.execute(text(statement))

        with sessions() as session:
            for table in IMMUTABLE_TABLES:
                assert session.execute(
                    text(f"SELECT count(*) FROM {table}")
                ).scalar_one() == 1
    finally:
        if engine is not None:
            engine.dispose()
        with psycopg.connect(
            psycopg_database_url(DATABASE_URL), autocommit=True
        ) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema)
                )
            )
            assert connection.execute(
                "SELECT to_regnamespace(%s)", (schema,)
            ).fetchone() == (None,)
