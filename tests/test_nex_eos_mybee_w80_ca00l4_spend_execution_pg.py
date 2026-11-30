from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest
from nex_eos import (
    EOS_PROJECT_COMPANY_BINDING_TABLE,
    EOS_PROJECT_TABLE,
    BusinessNumberProfileInput,
    EosBusinessNumberService,
    EosSpendExecutionError,
    EosSpendExecutionService,
    ResolvedObjectRef,
    SpendAllocationInput,
    SpendEvidenceInput,
    SpendExecutionDraftInput,
    SqlAlchemyEosApprovedDocumentRepository,
    SqlAlchemyEosSpendExecutionRepository,
)
from nex_eos.project_authorization import EosProjectAuthorizationEvidence
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import DBAPIError
from test_nex_eos_mybee_document_envelope import (
    COMPANY_ID,
    NVT_ID,
    TENANT,
    _build_runtime,
    _value,
)

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_EOS_W80_CA00L4_POSTGRES_SMOKE") == "1"
NOW = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
RECORDER = "employee-w80-ca00l4"
PROJECT_ID = "c4400000-0000-4000-8000-000000000001"
PROJECT_CODE = "VO00D260041"

pytestmark = pytest.mark.skipif(
    not DATABASE_URL or not SMOKE_ENABLED,
    reason="Protected W80-CA00L.4 EOS PostgreSQL smoke is disabled",
)


class Resolver:
    def resolve_object_ref(self, **kwargs):
        return ResolvedObjectRef(
            object_ref=kwargs["object_ref"],
            storage_owner="nex-ae-api",
            tenant_id=kwargs["tenant_id"],
            purpose=kwargs["required_purpose"],
            status="READY",
            content_sha256="b" * 64,
            size_bytes=321,
            media_type="application/pdf",
            authenticated=True,
            immutable=True,
            version_ref="w80-ca00l4-pg-v1",
        )


class Authorizer:
    def authorize(self, **kwargs):
        return EosProjectAuthorizationEvidence(
            decision_ref=f"oa:decision:{kwargs['project_id']}",
            project_code=kwargs["expected_project_code"],
            project_role="MEMBER",
            project_status="ACTIVE",
            source_version=1,
            projection_event_hash="sha256:" + "c" * 64,
            authorization_revision_hash="sha256:" + "d" * 64,
            decided_at=NOW.isoformat(),
        )


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )


def _draft(index: int) -> SpendExecutionDraftInput:
    return SpendExecutionDraftInput(
        tenant_id=TENANT,
        execution_id=f"c4400000-0000-4000-8001-{index:012d}",
        company_id=COMPANY_ID,
        envelope_id="21000000-0000-4000-8000-000000000008",
        recorder_subject_id=RECORDER,
        execution_date=NOW.date(),
        original_currency="KRW",
        executed_amount=Decimal("600.0000"),
        allocations=(
            SpendAllocationInput(PROJECT_ID, PROJECT_CODE, Decimal("600.0000")),
        ),
        replay_key=f"w80-ca00l4-pg:{index}",
        approved_document_hash="",
        source_type="SUPPLIER_INVOICE",
        source_ref=f"supplier:{index}",
    )


def test_actual_postgres_allowance_lock_evidence_and_zero_residue() -> None:
    schema_name = f"w80_ca00l4_{uuid.uuid4().hex}"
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
        assert "2557_eos_spend_execution_evidence" in migration.applied
        engine = create_engine(scoped_url, pool_pre_ping=True, pool_size=8)
        _, sessions, document = _build_runtime(
            engine=engine,
            value=_value(
                approved_amount=Decimal("1000.0000"),
                valid_from=NOW - timedelta(days=1),
                valid_until=NOW + timedelta(days=30),
                allowed_project_ids=(PROJECT_ID,),
                allowed_project_codes=(PROJECT_CODE,),
            ),
        )
        with sessions.begin() as session:
            session.execute(
                EOS_PROJECT_TABLE.insert().values(
                    tenant_id=TENANT,
                    project_id=PROJECT_ID,
                    project_code=PROJECT_CODE,
                    project_request_code="VO00R260041",
                    purpose_type="D",
                    origin="APPROVED_APPLICATION",
                    approval_evidence_ref="eos.approval:w80-ca00l4-pg",
                    approval_evidence_hash="sha256:" + "e" * 64,
                    project_owner_subject_id="employee-owner",
                    project_manager_subject_id="employee-pm",
                    agent_sync_state="IN_SYNC",
                    authorization_sync_state="IN_SYNC",
                    authorization_version=1,
                    name="W80 CA00L4 PostgreSQL Project",
                    parent_project_id=None,
                    nvt_project_id=NVT_ID,
                    hierarchy_depth=1,
                    status="ACTIVE",
                    start_date=date(2026, 1, 1),
                    end_date=None,
                    currency="KRW",
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.execute(
                EOS_PROJECT_COMPANY_BINDING_TABLE.insert().values(
                    tenant_id=TENANT,
                    binding_id=str(uuid.uuid4()),
                    project_id=PROJECT_ID,
                    company_id=COMPANY_ID,
                    valid_from=date(2026, 1, 1),
                    valid_until=None,
                    approved_proof_hash="sha256:" + "f" * 64,
                    state="APPROVED",
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        envelope, created = SqlAlchemyEosApprovedDocumentRepository(
            sessions, clock=lambda: NOW
        ).create(document)
        assert created is True

        numbers = EosBusinessNumberService(sessions, clock=lambda: NOW)
        numbers.register_profile(
            BusinessNumberProfileInput(
                tenant_id=TENANT,
                company_id=COMPANY_ID,
                tenant_code="S204",
                entity_code="NVT0",
                business_timezone="Asia/Seoul",
            ),
            created_at=NOW,
        )
        repository = SqlAlchemyEosSpendExecutionRepository(
            sessions,
            business_numbers=numbers,
            evidence_resolver=Resolver(),
        )
        service = EosSpendExecutionService(
            repository=repository,
            project_authorizer=Authorizer(),  # type: ignore[arg-type]
        )
        drafts = tuple(
            replace(_draft(index), approved_document_hash=envelope["payload_hash"])
            for index in (1, 2)
        )
        for draft in drafts:
            service.create_draft(draft)

        def record(value: SpendExecutionDraftInput):
            try:
                return service.record(
                    tenant_id=TENANT,
                    execution_id=value.execution_id,
                    actor_subject_id=RECORDER,
                    correlation_id=f"pg:{value.execution_id}",
                )
            except EosSpendExecutionError as exc:
                return exc

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = tuple(executor.map(record, drafts))
        successes = [item for item in outcomes if isinstance(item, dict)]
        failures = [item for item in outcomes if isinstance(item, EosSpendExecutionError)]
        assert len(successes) == 1
        assert [item.error_code for item in failures] == [
            "EOS_SPEND_ALLOWANCE_EXCEEDED"
        ]
        winner = successes[0]
        assert winner["available_amount"] == "400.0000"
        assert winner["spend_execution_no"] == "S204-NVT0-SE-2026-000001"

        evidence = service.attach_evidence(
            tenant_id=TENANT,
            execution_id=winner["execution_id"],
            actor_subject_id=RECORDER,
            value=SpendEvidenceInput(
                evidence_id=str(uuid.uuid4()),
                evidence_type="TAX_INVOICE",
                object_ref="obj_w80_ca00l4_pg_000001",
                display_name="tax-invoice.pdf",
                media_type="application/pdf",
                size_bytes=321,
                content_sha256="b" * 64,
                external_document_no="PG-INV-001",
            ),
            created_at=NOW,
        )
        assert evidence["state"] == "EVIDENCE_READY"
        cancelled = service.cancel(
            tenant_id=TENANT,
            execution_id=winner["execution_id"],
            actor_subject_id=RECORDER,
            cancelled_at=NOW,
        )
        assert cancelled["available_amount"] == "1000.0000"
        loser = next(value for value in drafts if value.execution_id != winner["execution_id"])
        recorded_after_release = record(loser)
        assert isinstance(recorded_after_release, dict)
        assert recorded_after_release["spend_execution_no"] == (
            "S204-NVT0-SE-2026-000002"
        )

        with (
            pytest.raises(DBAPIError, match="append-only"),
            engine.begin() as connection,
        ):
            connection.execute(
                text("UPDATE eos_spend_evidence SET display_name = 'tampered.pdf'")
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
