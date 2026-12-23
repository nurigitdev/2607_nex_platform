"""Actual owner-DB component gate; does not claim signed Compose acceptance."""

from __future__ import annotations

import os
from datetime import timedelta
from uuid import uuid4

import psycopg
import pytest
from nex_eos.hr_workforce_authority import (
    EosHrWorkforceAuthorityService,
    HrWorkforceAuthorityError,
)
from nex_runtime import psycopg_database_url
from nex_runtime.postgres_targets import resolve_postgres_test_targets
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import sessionmaker
from test_nex_eos_mybee_w80_ca00za9b_workforce_authority import (
    NOW,
    TENANT,
    assert_owner_consumer_wire_interop,
    prepare_owner,
    query,
    resolve,
)

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9B_POSTGRES_SMOKE") != "1",
    reason="Actual EOS authority PostgreSQL gate is opt-in",
)


@pytest.fixture
def owner_database(monkeypatch, record_testsuite_property):
    target = resolve_postgres_test_targets(os.environ, service_ids=("nex-eos",))[0]
    dsn = psycopg_database_url(target.database_url)
    schema = "w80_za9b_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as connection:
        assert connection.execute(
            "SELECT current_database(),current_user"
        ).fetchone() == ("nex_eos_test", "nex_eos_user")
        record_testsuite_property(
            "evidence_level", "ACTUAL_POSTGRES_COMPONENT_NOT_INSTALLED_E2E"
        )
        record_testsuite_property("database", "nex_eos_test")
        record_testsuite_property("role", "nex_eos_user")
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    engine = None
    try:
        scoped = (
            make_url(target.database_url)
            .update_query_dict({"options": f"-csearch_path={schema}"})
            .render_as_string(hide_password=False)
        )
        first = run_service_migrations("nex-eos", database_url=scoped, profile="test")
        second = run_service_migrations("nex-eos", database_url=scoped, profile="test")
        assert first.applied == second.skipped and not second.applied
        record_testsuite_property("migration_count", len(first.applied))
        record_testsuite_property("migration_replay", "PASS")
        engine = create_engine(make_url(scoped).set(drivername="postgresql+psycopg"))
        yield (
            prepare_owner(sessionmaker(engine, expire_on_commit=False), monkeypatch),
            engine,
        )
    finally:
        if engine is not None:
            engine.dispose()
        with psycopg.connect(dsn, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )
            assert not connection.execute(
                "SELECT 1 FROM information_schema.schemata WHERE schema_name=%s",
                (schema,),
            ).fetchone()
            record_testsuite_property("temporary_schema_residue", 0)


def test_real_postgres_paged_snapshot_restart_and_revocation(
    owner_database, monkeypatch
):
    owner, engine = owner_database
    original = owner.service._resolve

    def assert_snapshot(sessions, *args):
        with sessions() as session:
            assert (
                session.scalar(text("SHOW transaction_isolation")) == "repeatable read"
            )
            assert session.scalar(text("SHOW transaction_read_only")) == "on"
        return original(sessions, *args)

    monkeypatch.setattr(owner.service, "_resolve", assert_snapshot)
    assert_owner_consumer_wire_interop(owner)
    first = resolve(owner, query(owner, page_size=2))
    assert first["total_count"] == 5 and first["history_complete"]
    engine.dispose()
    owner.service = EosHrWorkforceAuthorityService(
        owner.sessions, owner.authorization, clock=lambda: NOW + timedelta(seconds=2)
    )
    second = resolve(
        owner, query(owner, page_size=2, page=2, source_hash=first["source_hash"])
    )
    assert second["source_hash"] == first["source_hash"]
    assert not {row["employee_ref"] for row in first["items"]} & {
        row["employee_ref"] for row in second["items"]
    }
    team = resolve(owner, query(owner, "TEAM"))
    assert "outsider" not in {row["employee_ref"] for row in team["items"]}
    owner.authorization.active = False
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(
            owner, query(owner, page_size=2, page=2, source_hash=first["source_hash"])
        )
    assert denied.value.status_code == 403
    owner.authorization.active = True
    with pytest.raises(HrWorkforceAuthorityError):
        resolve(owner, tenant="other-tenant")
    owner.clock[0] = NOW
    owner.org.transition_position_assignment(
        tenant_id=TENANT,
        position_assignment_id=owner.assignment,
        expected_version=1,
        status="INACTIVE",
    )
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(owner, query(owner, "TEAM"))
    assert denied.value.status_code == 403
