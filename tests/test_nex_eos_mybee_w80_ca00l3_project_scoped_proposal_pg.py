from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import psycopg
import pytest
from nex_eos import (
    EOS_LEGAL_ENTITY_TABLE,
    EOS_NVT_PROJECT_TABLE,
    EOS_PROJECT_COMPANY_BINDING_TABLE,
    EOS_PROJECT_TABLE,
    BusinessNumberProfileInput,
    BusinessProposalRevisionInput,
    EosBusinessNumberService,
    SqlAlchemyEosBusinessProposalRepository,
)
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_EOS_W80_CA00L3_POSTGRES_SMOKE") == "1"
NOW = datetime(2026, 11, 30, 1, 2, 3, tzinfo=UTC)

pytestmark = pytest.mark.skipif(
    not DATABASE_URL or not SMOKE_ENABLED,
    reason="Protected W80-CA00L.3 EOS PostgreSQL smoke is disabled",
)


def _schema_database_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )


def test_actual_postgres_project_admission_numbering_and_zero_residue() -> None:
    schema_name = f"w80_ca00l3_{uuid.uuid4().hex}"
    psycopg_url = psycopg_database_url(DATABASE_URL)
    with psycopg.connect(psycopg_url, autocommit=True) as connection:
        assert connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone() == ("nex_eos_test", "nex_eos_user")
        connection.execute(
            sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
        )

    scoped_url = _schema_database_url(DATABASE_URL, schema_name)
    engine = None
    try:
        migration = run_service_migrations(
            "nex-eos", database_url=scoped_url, profile="test"
        )
        assert "2556_eos_business_proposal_number" in migration.applied

        engine = create_engine(scoped_url, pool_pre_ping=True, pool_size=16)
        sessions = sessionmaker(bind=engine, expire_on_commit=False)
        tenant_id = f"w80-ca00l3-{uuid.uuid4().hex}"
        company_id = str(uuid.uuid4())
        nvt_project_id = str(uuid.uuid4())
        project_id = str(uuid.uuid4())
        with sessions.begin() as session:
            session.execute(
                EOS_LEGAL_ENTITY_TABLE.insert().values(
                    tenant_id=tenant_id,
                    company_id=company_id,
                    company_code="L3PG",
                    name="W80 CA00L3 PostgreSQL Company",
                    functional_currency="KRW",
                    presentation_currency="KRW",
                    business_timezone="Asia/Seoul",
                    status="ACTIVE",
                    effective_from=date(2026, 1, 1),
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.execute(
                EOS_NVT_PROJECT_TABLE.insert().values(
                    tenant_id=tenant_id,
                    nvt_project_id=nvt_project_id,
                    nvt_project_code="NVT-L3-PG",
                    name="W80 CA00L3 Root",
                    status="ACTIVE",
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.execute(
                EOS_PROJECT_TABLE.insert().values(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    project_code="VO00D260001",
                    project_request_code="VO00R260001",
                    purpose_type="D",
                    origin="APPROVED_APPLICATION",
                    approval_evidence_ref="eos.approval:w80-ca00l3-pg",
                    approval_evidence_hash="sha256:" + "a" * 64,
                    project_owner_subject_id="employee-owner",
                    project_manager_subject_id="employee-pm",
                    agent_sync_state="IN_SYNC",
                    authorization_sync_state="IN_SYNC",
                    authorization_version=1,
                    name="W80 CA00L3 Project",
                    parent_project_id=None,
                    nvt_project_id=nvt_project_id,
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
                    tenant_id=tenant_id,
                    binding_id=str(uuid.uuid4()),
                    project_id=project_id,
                    company_id=company_id,
                    valid_from=date(2026, 1, 1),
                    valid_until=None,
                    approved_proof_hash="sha256:" + "b" * 64,
                    state="APPROVED",
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )

        numbers = EosBusinessNumberService(sessions, clock=lambda: NOW)
        numbers.register_profile(
            BusinessNumberProfileInput(
                tenant_id=tenant_id,
                company_id=company_id,
                tenant_code="L3PG",
                entity_code="NVT0",
                business_timezone="Asia/Seoul",
            ),
            created_at=NOW,
        )
        repository = SqlAlchemyEosBusinessProposalRepository(
            sessions,
            business_numbers=numbers,
            write_policy="PROJECT_SCOPED_NUMBERED",
        )

        def draft(index: int) -> BusinessProposalRevisionInput:
            return BusinessProposalRevisionInput(
                tenant_id=tenant_id,
                proposal_id=str(uuid.UUID(int=index + 1)),
                revision_id=str(uuid.UUID(int=index + 101)),
                company_id=company_id,
                requester_subject_id="employee-1001",
                document_type="EXPENSE_PROPOSAL",
                work_code="FL0000001",
                title=f"Project expense proposal {index}",
                purpose="Project-scoped expense authorization",
                business_justification="Protected PostgreSQL admission evidence",
                transaction_type="EXTERNAL_LABOR",
                requested_amount=Decimal("100000.0000") + index,
                original_currency="KRW",
                valid_from=NOW,
                scope_type="PROJECT",
                project_ids=(project_id,),
                project_codes=("VO00D260001",),
            )

        def create(index: int):
            return repository.create_draft(draft(index), created_at=NOW)

        with ThreadPoolExecutor(max_workers=8) as executor:
            created = tuple(executor.map(create, range(8)))

        assert sorted(item["proposal_no"] for item in created) == [
            f"L3PG-NVT0-BP-2026-{serial:06d}" for serial in range(1, 9)
        ]
        replay = repository.create_draft(
            replace(draft(0), revision_id=str(uuid.uuid4())), created_at=NOW
        )
        assert replay == created[0]
        assert repository.get_by_number(
            tenant_id=tenant_id,
            proposal_no=str(created[0]["proposal_no"]),
            requester_subject_id="employee-1001",
        ) == created[0]

        with engine.connect() as connection:
            assert connection.execute(
                text(
                    "SELECT "
                    "(SELECT count(*) FROM eos_business_proposal), "
                    "(SELECT count(*) FROM eos_number_issue)"
                )
            ).one() == (8, 8)
        with pytest.raises(DBAPIError, match="immutable"):
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE eos_business_proposal "
                        "SET proposal_no = 'L3PG-NVT0-BP-2026-999999' "
                        "WHERE proposal_id = :proposal_id"
                    ),
                    {"proposal_id": created[0]["proposal_id"]},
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
