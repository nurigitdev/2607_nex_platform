from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import psycopg
import pytest
from nex_eos import (
    EOS_BUSINESS_OPERATION_TABLE,
    EOS_SPEND_ALLOCATION_TABLE,
    EOS_SPEND_EVIDENCE_TABLE,
    EOS_SPEND_EXECUTION_TABLE,
    BusinessNumberProfileInput,
    EosBusinessNumberService,
    EosVoucherCandidateError,
    SqlAlchemyEosVoucherCandidateRepository,
    spend_evidence_set_hash,
)
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import DBAPIError
from test_nex_eos_mybee_voucher_candidate import (
    COMPANY_ID,
    NOW,
    PAYLOAD_HASH,
    PROJECT_CODE,
    PROJECT_ID,
    TENANT,
    _runtime,
)
from test_nex_eos_mybee_w80_ca00l5_voucher_execution_binding import (
    EVIDENCE_HASH,
    EVIDENCE_ID,
    EXECUTION_ID,
    SPEND_HASH,
    _candidate,
)

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_EOS_W80_CA00L5_POSTGRES_SMOKE") == "1"

pytestmark = pytest.mark.skipif(
    not DATABASE_URL or not SMOKE_ENABLED,
    reason="Protected W80-CA00L.5 EOS PostgreSQL smoke is disabled",
)


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )


def test_actual_postgres_concurrent_binding_immutability_and_zero_residue() -> None:
    schema_name = f"w80_ca00l5_{uuid.uuid4().hex}"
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
        engine = create_engine(scoped_url, pool_pre_ping=True, pool_size=8)
        _unused, sessions, _legacy, _service, _authorization = _runtime(engine=engine)
        numbers = EosBusinessNumberService(sessions, clock=lambda: NOW)
        numbers.register_profile(
            BusinessNumberProfileInput(
                tenant_id=TENANT,
                company_id=COMPANY_ID,
                tenant_code="VO00",
                entity_code="NVT0",
                business_timezone="Asia/Seoul",
            ),
            created_at=NOW,
        )
        evidence = {
            "tenant_id": TENANT,
            "evidence_id": EVIDENCE_ID,
            "company_id": COMPANY_ID,
            "execution_id": EXECUTION_ID,
            "evidence_type": "TAX_INVOICE",
            "source_identity": "supplier-1001",
            "external_document_no": "INV-W80-L5-PG",
            "issue_date": NOW.date(),
            "evidence_amount": Decimal("10000.0000"),
            "evidence_currency": "KRW",
            "object_ref": "obj_w80_ca00l5_pg_000001",
            "storage_owner": "nex-ae-api",
            "object_version_ref": "version-pg-001",
            "display_name": "invoice.pdf",
            "media_type": "application/pdf",
            "size_bytes": 321,
            "content_sha256": "8" * 64,
            "source_fingerprint": "sha256:" + "9" * 64,
            "evidence_hash": EVIDENCE_HASH,
            "created_by_subject_id": "employee-1001",
            "created_at": NOW,
        }
        with sessions.begin() as session:
            session.execute(
                EOS_SPEND_EXECUTION_TABLE.insert().values(
                    tenant_id=TENANT,
                    execution_id=EXECUTION_ID,
                    company_id=COMPANY_ID,
                    envelope_id="32000000-0000-4000-8000-000000000004",
                    spend_execution_no="VO00-NVT0-SE-2026-000001",
                    recorder_subject_id="employee-1001",
                    state="EVIDENCE_READY",
                    execution_date=NOW.date(),
                    original_currency="KRW",
                    executed_amount=Decimal("10000.0000"),
                    source_type="SUPPLIER_INVOICE",
                    source_ref="supplier:invoice-pg",
                    replay_key="w80-ca00l5-pg-spend",
                    approved_document_hash=PAYLOAD_HASH,
                    project_set_hash="sha256:" + "a" * 64,
                    semantic_hash=SPEND_HASH,
                    authorization_hash="sha256:" + "b" * 64,
                    version=3,
                    created_at=NOW,
                    updated_at=NOW,
                    recorded_at=NOW,
                    cancelled_at=None,
                )
            )
            session.execute(
                EOS_SPEND_ALLOCATION_TABLE.insert().values(
                    tenant_id=TENANT,
                    execution_id=EXECUTION_ID,
                    project_id=PROJECT_ID,
                    project_code=PROJECT_CODE,
                    allocated_amount=Decimal("10000.0000"),
                    allocation_hash="sha256:" + "c" * 64,
                )
            )
            session.execute(EOS_SPEND_EVIDENCE_TABLE.insert().values(**evidence))
            for index in (1, 2):
                session.execute(
                    EOS_BUSINESS_OPERATION_TABLE.insert().values(
                        tenant_id=TENANT,
                        business_operation_id=(
                            f"c5000000-0000-4000-8003-{index:012d}"
                        ),
                        idempotency_key=f"w80-ca00l5-pg-candidate-{index}",
                        operation="FINANCE.VOUCHER_CANDIDATE.CREATE_V2",
                        payload_hash="sha256:" + str(index) * 64,
                        commit_state="COMMITTED",
                        result_json={},
                        created_at=NOW,
                        committed_at=NOW,
                    )
                )
        repository = SqlAlchemyEosVoucherCandidateRepository(
            sessions,
            business_numbers=numbers,
            write_policy="SPEND_BOUND_NUMBERED",
            clock=lambda: NOW,
        )
        evidence_set = spend_evidence_set_hash(EXECUTION_ID, (evidence,))

        def create(index: int):
            try:
                return repository.create(
                    _candidate(evidence_set, index=index, amount="6000.0000")
                )
            except EosVoucherCandidateError as exc:
                return exc

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = tuple(executor.map(create, (1, 2)))
        successes = [item for item in outcomes if isinstance(item, dict)]
        failures = [item for item in outcomes if isinstance(item, EosVoucherCandidateError)]
        assert len(successes) == 1
        assert [item.error_code for item in failures] == [
            "EOS_VOUCHER_SPEND_AMOUNT_EXCEEDED"
        ]
        winner = successes[0]
        assert winner["voucher_no"] == "VO00-NVT0-VC-2026-000001"

        with (
            pytest.raises(DBAPIError, match="is immutable"),
            engine.begin() as connection,
        ):
            connection.execute(
                text(
                    "UPDATE eos_voucher_candidate "
                    "SET voucher_no = 'VO00-NVT0-VC-2026-999999' "
                    "WHERE candidate_id = :candidate_id"
                ),
                {"candidate_id": winner["candidate_id"]},
            )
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
