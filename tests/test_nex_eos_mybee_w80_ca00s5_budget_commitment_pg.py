from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest
from nex_eos import (
    BudgetCommitmentReserveInput,
    EosBudgetCommitmentError,
    EosBudgetCommitmentService,
    SqlAlchemyEosBusinessTransactionCoordinator,
)
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, make_url
from test_nex_eos_mybee_w80_ca00s4_budget_approval import (
    BOOK,
    COMPANY,
    PROOF,
    REQUEST,
    TENANT,
    _prepare_submitted,
    _proof,
    _request_approval,
    _runtime,
)

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_EOS_W80_CA00S5_POSTGRES_SMOKE") == "1"
NOW = datetime(2026, 12, 11, 17, 0, tzinfo=UTC)
HASH = "sha256:" + "d" * 64

pytestmark = pytest.mark.skipif(
    not (DATABASE_URL and SMOKE_ENABLED),
    reason="Protected W80-CA00S.5 PostgreSQL smoke is disabled",
)


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )


def _reserve(activated, *, amount: str, suffix: str):
    budget = activated["result"]["budgets"][0]
    binding = activated["result"]["bindings"][0]
    return BudgetCommitmentReserveInput(
        tenant_id=TENANT,
        commitment_id=str(uuid.uuid4()),
        company_id=COMPANY,
        budget_book_id=BOOK,
        expected_book_version=1,
        budget_id=budget["budget_id"],
        expected_budget_version=1,
        binding_id=binding["binding_id"],
        expected_binding_version=1,
        project_code="VO00O260002",
        account_code="61010001",
        currency="KRW",
        amount=Decimal(amount),
        source_kind="VOUCHER_CANDIDATE",
        source_ref=f"voucher:concurrency:{suffix}",
        source_hash=HASH,
        requester_subject_id="employee-requester",
        business_operation_id=str(uuid.uuid4()),
        idempotency_key=f"w80-ca00s5-concurrency-{suffix}",
        expires_at=NOW + timedelta(hours=1),
    )


def test_actual_postgres_serializes_competing_budget_reservations() -> None:
    schema = f"w80_ca00s5_eos_{uuid.uuid4().hex[:12]}"
    engine = None
    with psycopg.connect(psycopg_database_url(DATABASE_URL), autocommit=True) as connection:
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
        assert "2569_eos_budget_commitment" in migration.applied
        engine = create_engine(
            _scoped_url(DATABASE_URL, schema),
            pool_pre_ping=True,
            pool_size=6,
            max_overflow=2,
        )
        runtime = _runtime(engine=engine)
        runtime.source.scopes.extend(["finance:budget:control", "finance:budget:read"])
        _prepare_submitted(runtime)
        approval = _request_approval(runtime)
        runtime.approval_service._load_approval = lambda *_args: _proof(approval)
        activated = runtime.approval_service.finalize(
            tenant_id=TENANT,
            request_id=REQUEST,
            revision_no=1,
            approval_proof_id=PROOF,
        )
        service = EosBudgetCommitmentService(
            runtime.sessions,
            coordinator=SqlAlchemyEosBusinessTransactionCoordinator(
                runtime.sessions, clock=lambda: NOW
            ),
            authorization_source=runtime.source,
            clock=lambda: NOW,
        )

        def attempt(suffix: str):
            try:
                return service.reserve(
                    _reserve(activated, amount="700.0000", suffix=suffix)
                )["idempotency_disposition"]
            except EosBudgetCommitmentError as exc:
                return exc.status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(attempt, ("a", "b")))
        assert sorted(outcomes, key=str) == [409, "CREATED"]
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
