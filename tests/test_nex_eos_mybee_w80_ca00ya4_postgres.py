from __future__ import annotations

import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/db"))

import psycopg
import pytest
from nex_eos import (
    EOS_ORG_UNIT_TABLE,
    SqlAlchemyEosOrganizationHistoryRepository,
)
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
ENABLED = os.getenv("NEX_EOS_W80_CA00YA4_POSTGRES_SMOKE") == "1"


def _scoped_url(database_url: str, schema: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema},public"})
        .render_as_string(hide_password=False)
    )


@pytest.mark.skipif(
    not ENABLED or not DATABASE_URL,
    reason="W80-CA00Y-A.4 PostgreSQL smoke is not enabled",
)
def test_legacy_projection_backfill_is_partial_and_restart_safe_on_postgres() -> None:
    target = make_url(DATABASE_URL)
    assert (target.username, target.database) == ("nex_eos_user", "nex_eos_test")
    schema = f"mybee_w80_ca00ya4_{uuid.uuid4().hex}"
    postgres_url = psycopg_database_url(DATABASE_URL)
    with psycopg.connect(postgres_url, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

    scoped = _scoped_url(DATABASE_URL, schema)
    engine = None
    try:
        run_service_migrations("nex-eos", database_url=scoped, profile="test")
        engine = create_engine(scoped, pool_pre_ping=True)
        factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        now = datetime.now(UTC) - timedelta(days=1)
        with engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE eos_org_unit DISABLE TRIGGER "
                    "trg_eos_org_unit_history_required"
                )
            )
            connection.execute(
                EOS_ORG_UNIT_TABLE.insert().values(
                    tenant_id="Y4PG",
                    org_unit_id="40000000-0000-4000-8000-000000000001",
                    org_unit_code="LEGACY-Y4",
                    name="Legacy Y4",
                    org_unit_type="TEAM",
                    parent_org_unit_id=None,
                    status="ACTIVE",
                    effective_from=now - timedelta(days=365),
                    effective_until=None,
                    version=7,
                    created_at=now - timedelta(days=365),
                    updated_at=now,
                )
            )
            connection.execute(
                text(
                    "ALTER TABLE eos_org_unit ENABLE TRIGGER "
                    "trg_eos_org_unit_history_required"
                )
            )

        repository = SqlAlchemyEosOrganizationHistoryRepository(factory)
        first = repository.backfill_current_projection(tenant_id="Y4PG")
        engine.dispose()
        engine = create_engine(scoped, pool_pre_ping=True)
        repository = SqlAlchemyEosOrganizationHistoryRepository(
            sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        )
        second = repository.backfill_current_projection(tenant_id="Y4PG")
        history = repository.list_unit_history(tenant_id="Y4PG")

        assert first["counts"]["org_units"]["inserted"] == 1
        assert second["counts"]["org_units"]["replayed"] == 1
        assert len(history) == 1
        assert history[0]["source_version"] == 7
        assert history[0]["history_origin"] == "BACKFILL"
        assert history[0]["history_completeness"] == "PARTIAL_PRE_FOUNDATION"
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
