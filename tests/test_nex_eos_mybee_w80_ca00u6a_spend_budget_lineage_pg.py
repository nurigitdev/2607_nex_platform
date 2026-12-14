from __future__ import annotations

import os
import uuid

import psycopg
import pytest
from nex_eos import (
    EosBudgetCommitmentService,
    SqlAlchemyEosBusinessTransactionCoordinator,
)
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, make_url
from test_nex_eos_mybee_w80_ca00s4_budget_approval import (
    PROOF,
    REQUEST,
    TENANT,
    _prepare_submitted,
    _proof,
    _request_approval,
    _runtime,
)
from test_nex_eos_mybee_w80_ca00u6a_spend_budget_lineage import (
    _bind,
    _lines,
    _previous,
    _seed_spend,
)

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_EOS_W80_CA00U6A_POSTGRES_SMOKE") == "1"

pytestmark = pytest.mark.skipif(
    not (DATABASE_URL and SMOKE_ENABLED),
    reason="Protected W80-CA00U.6A PostgreSQL smoke is disabled",
)


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )


def _service(runtime):
    return EosBudgetCommitmentService(
        runtime.sessions,
        coordinator=SqlAlchemyEosBusinessTransactionCoordinator(
            runtime.sessions, clock=lambda: runtime.approval_service._clock()
        ),
        authorization_source=runtime.source,
        clock=lambda: runtime.approval_service._clock(),
    )


def test_actual_postgres_rebind_and_restart_replay_are_durable() -> None:
    schema = f"w80_ca00u6a_eos_{uuid.uuid4().hex[:12]}"
    engine = None
    with psycopg.connect(
        psycopg_database_url(DATABASE_URL), autocommit=True
    ) as connection:
        assert connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone() == ("nex_eos_test", "nex_eos_user")
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        migration = run_service_migrations(
            "nex-eos",
            database_url=_scoped_url(DATABASE_URL, schema),
            profile="test",
        )
        assert migration.applied
        engine = create_engine(
            _scoped_url(DATABASE_URL, schema),
            pool_pre_ping=True,
            pool_size=4,
            max_overflow=2,
        )
        runtime = _runtime(engine=engine)
        runtime.source.scopes.extend(
            ["finance:budget:control", "finance:budget:read"]
        )
        _prepare_submitted(runtime)
        approval = _request_approval(runtime)
        runtime.approval_service._load_approval = lambda *_args: _proof(approval)
        runtime.approval_service.finalize(
            tenant_id=TENANT,
            request_id=REQUEST,
            revision_no=1,
            approval_proof_id=PROOF,
        )
        _seed_spend(runtime)
        service = _service(runtime)
        first_lines = _lines("400.0000")
        first = _bind(
            service,
            operation_id="b6000000-0000-4000-8000-000000000041",
            revision=1,
            lines=first_lines,
        )
        first_id = first.result["commitment_id"]
        operation_id = "b6000000-0000-4000-8000-000000000042"
        second = _bind(
            service,
            operation_id=operation_id,
            revision=2,
            lines=_lines("600.0000"),
            previous=_previous(first_lines, first_id),
        )

        restarted = _service(runtime)
        replay = _bind(
            restarted,
            operation_id=operation_id,
            revision=2,
            lines=_lines("600.0000"),
            previous=_previous(first_lines, first_id),
        )
        assert replay.created is False
        assert replay.result == second.result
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
