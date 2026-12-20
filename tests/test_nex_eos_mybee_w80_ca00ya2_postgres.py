from __future__ import annotations

import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/db"))

import psycopg
import pytest
from nex_eos import (
    OrgUnitInput,
    SqlAlchemyEosOrganizationRepository,
    append_org_unit_history,
)
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
ENABLED = os.getenv("NEX_EOS_W80_CA00YA2_POSTGRES_SMOKE") == "1"


def _scoped_url(database_url: str, schema: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema},public"})
        .render_as_string(hide_password=False)
    )


@pytest.mark.skipif(
    not ENABLED or not DATABASE_URL,
    reason="W80-CA00Y-A.2 PostgreSQL smoke is not enabled",
)
def test_organization_history_migration_and_immutability_on_postgres() -> None:
    target = make_url(DATABASE_URL)
    assert (target.username, target.database) == ("nex_eos_user", "nex_eos_test")
    schema = f"mybee_w80_ca00ya2_{uuid.uuid4().hex}"
    postgres_url = psycopg_database_url(DATABASE_URL)
    with psycopg.connect(postgres_url, autocommit=True) as connection:
        assert connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone() == ("nex_eos_test", "nex_eos_user")
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

    scoped = _scoped_url(DATABASE_URL, schema)
    engine = None
    try:
        migration = run_service_migrations(
            "nex-eos", database_url=scoped, profile="test"
        )
        assert migration.applied[-1] == "2579_eos_organization_history"
        engine = create_engine(scoped, pool_pre_ping=True)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        unit = SqlAlchemyEosOrganizationRepository(factory).create_org_unit(
            OrgUnitInput(
                "Y2PG",
                "20000000-0000-4000-8000-000000000001",
                "TEAM-Y2",
                "Team Y2",
                "TEAM",
                datetime.now(UTC),
            )
        )
        with factory.begin() as session:
            append_org_unit_history(
                session,
                unit=unit,
                event_kind="CREATED",
                actor_subject_id="tenant-admin-y2",
                effective_at=unit["effective_from"],
            )
        with engine.connect() as connection:
            assert (
                connection.scalar(text("SELECT count(*) FROM eos_org_unit_history"))
                == 1
            )
            with pytest.raises(DBAPIError, match="append-only"):
                connection.execute(
                    text("UPDATE eos_org_unit_history SET name = 'changed'")
                )
        engine.dispose()
        engine = create_engine(scoped, pool_pre_ping=True)
        with engine.connect() as connection:
            assert (
                connection.scalar(text("SELECT count(*) FROM eos_org_unit_history"))
                == 1
            )
    finally:
        if engine is not None:
            engine.dispose()
        with psycopg.connect(postgres_url, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema)
                )
            )
            assert connection.execute(
                "SELECT to_regnamespace(%s)", (schema,)
            ).fetchone() == (None,)
