from __future__ import annotations

import os
import uuid
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from nex_eos import (
    ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY,
    EOS_EA_DOCUMENT_ACTIVATION_TABLE,
    EOS_EA_DOCUMENT_DEFINITION_TABLE,
    EOS_EA_DOCUMENT_REVISION_TABLE,
    EOS_EA_DOCUMENT_TABLE,
    EOS_LEGAL_ENTITY_TABLE,
    ElectronicApprovalDocumentRevisionInput,
    SqlAlchemyEosElectronicApprovalCatalogRepository,
    SqlAlchemyEosElectronicApprovalDocumentRepository,
    candidate_definition_input,
)
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_EOS_W80_CA00J3_POSTGRES_SMOKE") == "1"
TENANT = "w80-ca00j3-pg"
COMPANY_ID = "31100000-0000-4000-8000-000000000001"
OWNER = "employee-w80-ca00j3"
NOW = datetime(2026, 11, 29, 11, 0, tzinfo=UTC)

pytestmark = pytest.mark.skipif(
    not DATABASE_URL or not SMOKE_ENABLED,
    reason="Protected W80-CA00J.3 PostgreSQL smoke is disabled",
)


def _cleanup(factory) -> None:
    with factory.begin() as session:
        session.execute(
            text(
                "ALTER TABLE eos_ea_document_revision "
                "DISABLE TRIGGER trg_eos_ea_document_revision_immutable"
            )
        )
        session.execute(
            text(
                "ALTER TABLE eos_ea_document "
                "DISABLE TRIGGER trg_eos_ea_document_identity"
            )
        )
        session.execute(
            text(
                "ALTER TABLE eos_ea_doc_activation "
                "DISABLE TRIGGER trg_eos_ea_doc_activation_identity"
            )
        )
        session.execute(
            text(
                "ALTER TABLE eos_ea_doc_definition "
                "DISABLE TRIGGER trg_eos_ea_doc_definition_immutable"
            )
        )
        for table in (
            EOS_EA_DOCUMENT_REVISION_TABLE,
            EOS_EA_DOCUMENT_TABLE,
            EOS_EA_DOCUMENT_ACTIVATION_TABLE,
            EOS_EA_DOCUMENT_DEFINITION_TABLE,
            EOS_LEGAL_ENTITY_TABLE,
        ):
            session.execute(table.delete().where(table.c.tenant_id == TENANT))
        session.execute(
            text(
                "ALTER TABLE eos_ea_document_revision "
                "ENABLE TRIGGER trg_eos_ea_document_revision_immutable"
            )
        )
        session.execute(
            text(
                "ALTER TABLE eos_ea_document "
                "ENABLE TRIGGER trg_eos_ea_document_identity"
            )
        )
        session.execute(
            text(
                "ALTER TABLE eos_ea_doc_activation "
                "ENABLE TRIGGER trg_eos_ea_doc_activation_identity"
            )
        )
        session.execute(
            text(
                "ALTER TABLE eos_ea_doc_definition "
                "ENABLE TRIGGER trg_eos_ea_doc_definition_immutable"
            )
        )


def _active_definition(catalog):
    item = next(
        item
        for item in ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY
        if item.document_type_code == "HR.LEAVE.REQUEST"
    )
    candidate = replace(
        candidate_definition_input(
            item,
            tenant_id=TENANT,
            catalog_version="2026.11",
            actor_subject_id="catalog-admin",
        ),
        definition_id=str(uuid.uuid4()),
        activation_blockers=(),
        handler_key="eos.electronic_approval_document.v1",
        oa_action="document:leave:submit",
        approval_policy_ref="approval-policy:leave:v1",
    )
    current = catalog.append_definition(candidate, created_at=NOW)
    for state in ("REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"):
        current = catalog.transition(
            tenant_id=TENANT,
            definition_id=current["definition_id"],
            expected_version=current["activation"]["version"],
            target_state=state,
            actor_subject_id="catalog-operator",
            remaining_blockers=(),
            effective_from=NOW - timedelta(days=1) if state == "ACTIVE" else None,
            changed_at=NOW,
        )
    return current


def test_actual_postgres_migration_restart_replay_immutability_and_zero_residue() -> (
    None
):
    target = make_url(DATABASE_URL)
    assert target.username == "nex_eos_user"
    assert target.database == "nex_eos_test"
    run_service_migrations("nex-eos", database_url=DATABASE_URL, profile="test")
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    _cleanup(factory)
    try:
        with engine.connect() as connection:
            assert tuple(
                connection.execute(
                    text("SELECT current_database(), current_user")
                ).one()
            ) == ("nex_eos_test", "nex_eos_user")
            assert (
                connection.scalar(
                    text(
                        "SELECT count(*) FROM schema_migrations "
                        "WHERE version = '2554_eos_electronic_approval_document'"
                    )
                )
                == 1
            )

        with factory.begin() as session:
            session.execute(
                EOS_LEGAL_ENTITY_TABLE.insert().values(
                    tenant_id=TENANT,
                    company_id=COMPANY_ID,
                    company_code="W8J3",
                    name="W80 CA00J3 PostgreSQL Company",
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
        definition = _active_definition(
            SqlAlchemyEosElectronicApprovalCatalogRepository(factory)
        )
        value = ElectronicApprovalDocumentRevisionInput(
            tenant_id=TENANT,
            document_id=str(uuid.uuid4()),
            revision_id=str(uuid.uuid4()),
            definition_id=definition["definition_id"],
            company_id=COMPANY_ID,
            owner_subject_id=OWNER,
            title="PostgreSQL 휴가 신청",
            payload={"details": "실제 PostgreSQL protected smoke"},
        )
        first = SqlAlchemyEosElectronicApprovalDocumentRepository(factory).create_draft(
            value, created_at=NOW
        )

        engine.dispose()
        restarted_engine = create_engine(DATABASE_URL, pool_pre_ping=True)
        restarted_factory = sessionmaker(
            bind=restarted_engine, autoflush=False, expire_on_commit=False
        )
        replay = SqlAlchemyEosElectronicApprovalDocumentRepository(
            restarted_factory
        ).create_draft(value, created_at=NOW + timedelta(minutes=1))
        assert replay == first
        with restarted_factory() as session:
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(EOS_EA_DOCUMENT_REVISION_TABLE)
                    .where(EOS_EA_DOCUMENT_REVISION_TABLE.c.tenant_id == TENANT)
                )
                == 1
            )

        with pytest.raises(DBAPIError):
            with restarted_engine.begin() as connection:
                connection.execute(
                    update(EOS_EA_DOCUMENT_REVISION_TABLE)
                    .where(EOS_EA_DOCUMENT_REVISION_TABLE.c.tenant_id == TENANT)
                    .values(title="tampered")
                )
        _cleanup(restarted_factory)
        with restarted_factory() as session:
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(EOS_EA_DOCUMENT_TABLE)
                    .where(EOS_EA_DOCUMENT_TABLE.c.tenant_id == TENANT)
                )
                == 0
            )
        restarted_engine.dispose()
    finally:
        engine = create_engine(DATABASE_URL, pool_pre_ping=True)
        cleanup_factory = sessionmaker(
            bind=engine, autoflush=False, expire_on_commit=False
        )
        _cleanup(cleanup_factory)
        engine.dispose()
