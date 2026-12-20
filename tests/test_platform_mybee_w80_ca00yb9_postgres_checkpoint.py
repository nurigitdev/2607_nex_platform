from __future__ import annotations

import json
import os
import time
import uuid

import psycopg
import pytest
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import make_url

ENABLED = os.getenv("NEX_MYBEE_W80_CA00YB9_POSTGRES_GATE") == "1"
DATABASES = {
    "nex-eos": ("NEX_EOS_TEST_DATABASE_URL", "nex_eos_user", "nex_eos_test"),
    "nex-oa": ("NEX_OA_TEST_DATABASE_URL", "nex_oa_user", "nex_oa_test"),
    "nex-ae-api": ("NEX_AE_TEST_DATABASE_URL", "nex_ae_user", "nex_ae_test"),
}
EOS_READ_TABLES = (
    "eos_project",
    "eos_project_membership_history",
    "eos_scoped_approval_case",
    "eos_business_proposal",
    "eos_voucher_candidate",
    "eos_project_pnl_projection",
)
EXPECTED_EOS_INDEXES = {
    "ix_eos_project_membership_history_subject",
    "ix_eos_scoped_approval_requester_time",
    "ix_eos_business_proposal_owner",
    "ix_eos_candidate_project",
    "ix_eos_project_pnl_lookup",
}


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name},public"})
        .render_as_string(hide_password=False)
    )


def _create_schema(database_url: str, schema_name: str) -> None:
    with psycopg.connect(
        psycopg_database_url(database_url), autocommit=True
    ) as connection:
        connection.execute(
            sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
        )


def _drop_schema(database_url: str, schema_name: str) -> None:
    with psycopg.connect(
        psycopg_database_url(database_url), autocommit=True
    ) as connection:
        connection.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                sql.Identifier(schema_name)
            )
        )
        assert connection.execute(
            "SELECT to_regnamespace(%s)", (schema_name,)
        ).fetchone() == (None,)


def _table_counts(connection: psycopg.Connection) -> dict[str, int]:
    return {
        table: int(
            connection.execute(
                sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))
            ).fetchone()[0]
        )
        for table in EOS_READ_TABLES
    }


def _plan(connection: psycopg.Connection, statement: str) -> str:
    value = connection.execute("EXPLAIN (FORMAT JSON) " + statement).fetchone()[0]
    return json.dumps(value, sort_keys=True)


@pytest.mark.skipif(
    not ENABLED
    or any(not os.getenv(env_name) for env_name, _, _ in DATABASES.values()),
    reason="Protected W80-CA00Y-B.9 PostgreSQL checkpoint is disabled",
)
def test_actual_three_database_migration_query_plan_and_zero_mutation() -> None:
    suffix = uuid.uuid4().hex
    schemas: dict[str, tuple[str, str]] = {}
    try:
        for service, (env_name, expected_user, expected_database) in DATABASES.items():
            database_url = os.environ[env_name]
            target = make_url(database_url)
            assert (target.username, target.database) == (
                expected_user,
                expected_database,
            )
            with psycopg.connect(psycopg_database_url(database_url)) as connection:
                assert connection.execute(
                    "SELECT current_database(), current_user"
                ).fetchone() == (expected_database, expected_user)
            schema_name = f"w80_ca00yb9_{service.replace('-', '_')}_{suffix}"
            _create_schema(database_url, schema_name)
            schemas[service] = (database_url, schema_name)
            migration = run_service_migrations(
                service,
                database_url=_scoped_url(database_url, schema_name),
                profile="test",
            )
            assert migration.applied[-1] == load_migrations(service)[-1].version

        eos_url, eos_schema = schemas["nex-eos"]
        started = time.monotonic()
        with psycopg.connect(
            psycopg_database_url(_scoped_url(eos_url, eos_schema))
        ) as connection:
            indexes = {
                row[0]
                for row in connection.execute(
                    "SELECT indexname FROM pg_indexes WHERE schemaname = %s",
                    (eos_schema,),
                )
            }
            assert EXPECTED_EOS_INDEXES <= indexes
            before = _table_counts(connection)
            connection.execute("SET LOCAL enable_seqscan = off")
            plans = {
                "organization_roster": _plan(
                    connection,
                    "SELECT membership_history_id "
                    "FROM eos_project_membership_history "
                    "WHERE tenant_id='YB90' AND subject_id='employee-1' "
                    "AND effective_at <= TIMESTAMPTZ '2026-12-20T00:00:00Z' "
                    "ORDER BY effective_at DESC, source_version DESC LIMIT 101",
                ),
                "approval_authorship": _plan(
                    connection,
                    "SELECT case_id FROM eos_scoped_approval_case "
                    "WHERE tenant_id='YB90' AND purpose='DOCUMENT_SIGNOFF' "
                    "AND requester_id='employee-1' "
                    "AND created_at >= TIMESTAMPTZ '2026-01-01T00:00:00Z' "
                    "AND created_at < TIMESTAMPTZ '2027-01-01T00:00:00Z' "
                    "ORDER BY created_at DESC, case_id LIMIT 51",
                ),
                "project_pnl": _plan(
                    connection,
                    "SELECT projection_id FROM eos_project_pnl_projection "
                    "WHERE tenant_id='YB90' "
                    "AND company_id='70000000-0000-4000-8000-000000000001' "
                    "AND project_id='70000000-0000-4000-8000-000000000002' "
                    "AND period_id='70000000-0000-4000-8000-000000000003' "
                    "ORDER BY projection_version DESC LIMIT 1",
                ),
            }
            assert "ix_eos_project_membership_history_subject" in plans[
                "organization_roster"
            ]
            assert "ix_eos_scoped_approval_requester_time" in plans[
                "approval_authorship"
            ]
            assert "ix_eos_project_pnl_lookup" in plans["project_pnl"]
            assert _table_counts(connection) == before
        assert time.monotonic() - started < 5.0
    finally:
        for database_url, schema_name in reversed(tuple(schemas.values())):
            _drop_schema(database_url, schema_name)

