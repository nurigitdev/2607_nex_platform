from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime

import psycopg
import pytest
from nex_eos import (
    EOS_LEGAL_ENTITY_TABLE,
    BusinessNumberProfileInput,
    EosBusinessNumberService,
)
from nex_runtime import psycopg_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_EOS_W80_CA00L2_POSTGRES_SMOKE") == "1"
NOW = datetime(2026, 11, 30, 1, 2, 3, tzinfo=UTC)

pytestmark = pytest.mark.skipif(
    not DATABASE_URL or not SMOKE_ENABLED,
    reason="Protected W80-CA00L.2 EOS PostgreSQL smoke is disabled",
)


def _schema_database_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )


def test_actual_postgres_concurrent_number_issue_replay_and_immutability() -> None:
    schema_name = f"w80_ca00l2_{uuid.uuid4().hex}"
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
        assert "2555_eos_business_number_foundation" in migration.applied

        engine = create_engine(scoped_url, pool_pre_ping=True, pool_size=16)
        sessions = sessionmaker(bind=engine, expire_on_commit=False)
        tenant_id = f"w80-ca00l2-{uuid.uuid4().hex}"
        company_id = str(uuid.uuid4())
        with sessions.begin() as session:
            session.execute(
                EOS_LEGAL_ENTITY_TABLE.insert().values(
                    tenant_id=tenant_id,
                    company_id=company_id,
                    company_code="L2PG",
                    name="W80 CA00L2 PostgreSQL Company",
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
        service = EosBusinessNumberService(sessions, clock=lambda: NOW)
        service.register_profile(
            BusinessNumberProfileInput(
                tenant_id=tenant_id,
                company_id=company_id,
                tenant_code="L2PG",
                entity_code="NVT0",
                business_timezone="Asia/Seoul",
            ),
            created_at=NOW,
        )

        def issue(index: int):
            return service.issue(
                tenant_id=tenant_id,
                company_id=company_id,
                number_kind="VOUCHER_CANDIDATE",
                issuance_key=f"voucher:{index}",
                semantic_hash=semantic_sha256_hash_ref({"index": index}),
                issued_at=NOW,
            )

        with ThreadPoolExecutor(max_workers=12) as executor:
            issued = tuple(executor.map(issue, range(12)))

        assert sorted(item["serial"] for item in issued) == list(range(1, 13))
        assert len({item["business_number"] for item in issued}) == 12
        assert issue(0) == issued[0]

        with engine.connect() as connection:
            counts = connection.execute(
                text(
                    "SELECT "
                    "(SELECT count(*) FROM eos_number_counter), "
                    "(SELECT count(*) FROM eos_number_issue)"
                )
            ).one()
            assert counts == (1, 12)

        with pytest.raises(DBAPIError, match="immutable"):
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE eos_number_issue SET semantic_hash = :hash "
                        "WHERE issuance_key = 'voucher:0'"
                    ),
                    {"hash": "sha256:" + "f" * 64},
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
