from __future__ import annotations

import os
import uuid
from datetime import date
from decimal import Decimal

import psycopg
import pytest
from nex_eos import (
    D12_CATALOG_DIGEST,
    EOS_BUDGET_BOOK_TABLE,
    EOS_BUDGET_COMMITMENT_TABLE,
    EOS_BUDGET_EXECUTION_PROJECTION_TABLE,
    EOS_BUDGET_JOURNAL_CONSUMPTION_TABLE,
    EOS_BUDGET_TABLE,
    EOS_BUSINESS_OPERATION_TABLE,
    EOS_PROJECT_BUDGET_BINDING_TABLE,
    EOS_PROJECT_WORK_CODE_ENTRY_TABLE,
    EOS_PROJECT_WORK_CODE_SET_TABLE,
    MANDATORY_D12_CODES_HASH,
    MANDATORY_D12_WORK_CODE_IDS,
)
from nex_eos.budget_execution import EosBudgetExecutionService
from nex_eos.voucher_candidate_commands import voucher_candidate_payload_hash
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, func, make_url, select
from test_nex_eos_mybee_voucher_candidate import (
    CALLER,
    CANDIDATE_ID,
    COMPANY_ID,
    DEBIT_ID,
    NOW,
    PROJECT_CODE,
    PROJECT_ID,
    TENANT,
    _payload,
    _prepare_atomic_posting,
    _runtime,
)

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_EOS_W80_CA00S6_POSTGRES_SMOKE") == "1"
HASH = "sha256:" + "7" * 64

pytestmark = pytest.mark.skipif(
    not (DATABASE_URL and SMOKE_ENABLED),
    reason="Protected W80-CA00S.6 PostgreSQL smoke is disabled",
)


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )


def _operation(operation_id: str, suffix: str):
    return {
        "tenant_id": TENANT,
        "business_operation_id": operation_id,
        "idempotency_key": f"w80-ca00s6-{suffix}",
        "operation": "FINANCE.BUDGET_EXECUTION.SEED",
        "payload_hash": HASH,
        "commit_state": "COMMITTED",
        "result_json": {"seed": suffix},
        "created_at": NOW,
        "committed_at": NOW,
    }


def _seed_budget_authority(sessions) -> str:
    book_id = str(uuid.uuid4())
    budget_id = str(uuid.uuid4())
    binding_id = str(uuid.uuid4())
    commitment_id = str(uuid.uuid4())
    work_set_id = str(uuid.uuid4())
    operation_ids = [str(uuid.uuid4()) for _ in range(4)]
    with sessions.begin() as session:
        session.execute(
            EOS_PROJECT_WORK_CODE_SET_TABLE.insert().values(
                tenant_id=TENANT,
                project_id=PROJECT_ID,
                work_set_id=work_set_id,
                revision=1,
                catalog_id="mybee.fl.d12.project-governance",
                catalog_version="1.0.0",
                catalog_digest=D12_CATALOG_DIGEST,
                template_ref="mybee.project-template:w80-ca00s6",
                template_version="1.0.0",
                mandatory_codes_hash=MANDATORY_D12_CODES_HASH,
                approved_proof_hash=HASH,
                approved_by_subject_id="budget-approver",
                pm_subject_id="employee-manager",
                pa_agent_id="pa:w80-ca00s6",
                pa_identity_evidence_hash=HASH,
                state="APPROVED",
                effective_from=date(2026, 1, 1),
                work_set_hash=HASH,
                created_at=NOW,
            )
        )
        session.execute(
            EOS_PROJECT_WORK_CODE_ENTRY_TABLE.insert(),
            [
                {
                    "tenant_id": TENANT,
                    "project_id": PROJECT_ID,
                    "work_set_id": work_set_id,
                    "work_set_revision": 1,
                    "work_code_id": code_id,
                    "ordinal": ordinal,
                    "mandatory": True,
                }
                for ordinal, code_id in enumerate(MANDATORY_D12_WORK_CODE_IDS, start=1)
            ],
        )
        session.execute(
            EOS_BUSINESS_OPERATION_TABLE.insert(),
            [
                _operation(operation_id, suffix)
                for operation_id, suffix in zip(
                    operation_ids, ("book", "budget", "binding", "commitment")
                )
            ],
        )
        session.execute(
            EOS_BUDGET_BOOK_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY_ID,
                budget_book_id=book_id,
                book_version=1,
                fiscal_year=2026,
                mother_project_id=PROJECT_ID,
                mother_project_code=PROJECT_CODE,
                posting_policy="MOTHER_AND_CHILD",
                effective_from=date(2026, 1, 1),
                effective_until=None,
                approved_by="budget-approver",
                approved_proof="wc.proof:w80-ca00s6",
                source_ref="budget-book:w80-ca00s6",
                source_hash=HASH,
                book_hash=HASH,
                state="ACTIVE",
                business_operation_id=operation_ids[0],
                created_at=NOW,
            )
        )
        session.execute(
            EOS_BUDGET_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY_ID,
                budget_id=budget_id,
                budget_version=1,
                fiscal_year=2026,
                account_id=DEBIT_ID,
                budget_category="OPERATING_EXPENSE",
                approved_currency="KRW",
                approved_functional_amount=Decimal("20000.0000"),
                approved_by="budget-approver",
                approved_proof="wc.proof:w80-ca00s6",
                source_ref="budget:w80-ca00s6",
                source_hash=HASH,
                budget_hash="sha256:" + "8" * 64,
                state="APPROVED",
                business_operation_id=operation_ids[1],
                created_at=NOW,
            )
        )
        session.execute(
            EOS_PROJECT_BUDGET_BINDING_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY_ID,
                project_id=PROJECT_ID,
                binding_id=binding_id,
                binding_version=1,
                project_code=PROJECT_CODE,
                budget_id=budget_id,
                budget_version=1,
                allocation_mode="LIMIT_AMOUNT",
                allocation_limit_amount=Decimal("20000.0000"),
                allocation_percent=None,
                approved_work_set_revision=1,
                authority_basis_kind="D12_WORK_SET",
                authority_basis_ref=(
                    "eos.project-work-code-set:protected-smoke:revision:1"
                ),
                authority_basis_hash=HASH,
                approved_by="budget-approver",
                approved_proof="wc.proof:w80-ca00s6",
                valid_from=date(2026, 1, 1),
                valid_until=None,
                binding_hash="sha256:" + "9" * 64,
                state="APPROVED",
                business_operation_id=operation_ids[2],
                created_at=NOW,
            )
        )
        session.execute(
            EOS_BUDGET_COMMITMENT_TABLE.insert().values(
                tenant_id=TENANT,
                commitment_id=commitment_id,
                company_id=COMPANY_ID,
                budget_book_id=book_id,
                book_version=1,
                budget_id=budget_id,
                budget_version=1,
                binding_id=binding_id,
                binding_version=1,
                project_id=PROJECT_ID,
                project_code=PROJECT_CODE,
                account_id=DEBIT_ID,
                account_code="TRAVEL",
                currency="KRW",
                authorized_amount=Decimal("10000.0000"),
                consumed_amount=Decimal("0.0000"),
                state="COMMITTED",
                source_kind="VOUCHER_CANDIDATE",
                source_ref=f"voucher:{CANDIDATE_ID}:1",
                source_hash=HASH,
                semantic_hash="sha256:" + "6" * 64,
                authorization_revision_hash="5" * 64,
                expires_at=None,
                version=2,
                business_operation_id=operation_ids[3],
                created_at=NOW,
                updated_at=NOW,
                committed_at=NOW,
                released_at=None,
                expired_at=None,
                consumed_at=None,
            )
        )
    return commitment_id


def test_actual_postgres_atomically_consumes_budget_during_journal_posting() -> None:
    schema = f"w80_ca00s6_eos_{uuid.uuid4().hex[:12]}"
    engine = None
    with psycopg.connect(
        psycopg_database_url(DATABASE_URL), autocommit=True
    ) as connection:
        assert connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone() == ("nex_eos_test", "nex_eos_user")
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        scoped_url = _scoped_url(DATABASE_URL, schema)
        migration = run_service_migrations(
            "nex-eos", database_url=scoped_url, profile="test"
        )
        assert "2570_eos_budget_execution_projection" in migration.applied
        engine = create_engine(scoped_url, pool_pre_ping=True)
        _engine, sessions, candidates, command, _authorization = _runtime(engine=engine)
        commitment_id = _seed_budget_authority(sessions)
        candidate_payload = _payload()
        candidate_payload["candidate"]["lines"][0][
            "budget_commitment_id"
        ] = commitment_id
        candidate_payload["payload_hash"] = voucher_candidate_payload_hash(
            candidate_payload
        )
        command.execute(candidate_payload, caller=CALLER)
        service, payload = _prepare_atomic_posting(sessions, candidates)
        service._budget_execution = EosBudgetExecutionService(sessions)
        created = service.execute(CANDIDATE_ID, payload)
        replayed = service.execute(CANDIDATE_ID, payload)
        assert created["result"]["budget_consumption_ids"]
        assert replayed["result"] == created["result"]
        with sessions() as session:
            commitment = (
                session.execute(
                    select(EOS_BUDGET_COMMITMENT_TABLE).where(
                        EOS_BUDGET_COMMITMENT_TABLE.c.commitment_id == commitment_id
                    )
                )
                .mappings()
                .one()
            )
            assert commitment["state"] == "CONSUMED"
            assert commitment["consumed_amount"] == Decimal("10000.0000")
            assert (
                session.execute(
                    select(func.count()).select_from(
                        EOS_BUDGET_JOURNAL_CONSUMPTION_TABLE
                    )
                ).scalar_one()
                == 1
            )
            projection = (
                session.execute(select(EOS_BUDGET_EXECUTION_PROJECTION_TABLE))
                .mappings()
                .one()
            )
            assert projection["posted_amount"] == Decimal("10000.0000")
            assert projection["available_amount"] == Decimal("10000.0000")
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
