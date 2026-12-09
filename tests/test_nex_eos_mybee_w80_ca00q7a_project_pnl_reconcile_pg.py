from __future__ import annotations

import os
import uuid
from datetime import date
from types import SimpleNamespace

import psycopg
import pytest
import test_nex_eos_mybee_voucher_candidate as posting_fixture
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos import (
    EOS_COST_SOURCE_POOL_TABLE,
    EOS_PROJECT_COMPANY_BINDING_TABLE,
    EOS_PROJECT_PNL_PROJECTION_TABLE,
    EosCostSourcePoolService,
    EosProjectPnlPrivacyGuard,
    InMemoryPnlPrivacyRepository,
    SqlAlchemyEosCostSourceFactsSource,
    SqlAlchemyEosCostSourcePoolRepository,
    SqlAlchemyEosProjectPnlReconcileSource,
    SqlAlchemyEosProjectPnlRepository,
    build_eos_project_pnl_projector,
)
from nex_eos.project_pnl_reconcile import EosProjectPnlReconcileService
from nex_eos.project_pnl_reconcile_api import register_project_pnl_reconcile_routes
from nex_runtime import issue_mock_service_token, psycopg_database_url
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine, func, make_url, select
from sqlalchemy.orm import sessionmaker

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
POSTGRES_SMOKE = os.getenv("NEX_EOS_MYBEE_W80_CA00Q7A_POSTGRES_SMOKE") == "1"


class _Authorizer:
    def __init__(self) -> None:
        self.calls = []

    def authorize(self, **values):
        self.calls.append(values)
        return SimpleNamespace(
            decision_ref="oa:project-decision:w80-ca00q7a",
            project_code=posting_fixture.PROJECT_CODE,
            project_role="MEMBER",
            project_status="ACTIVE",
            source_version=1,
            projection_event_hash="sha256:" + "1" * 64,
            authorization_revision_hash="sha256:" + "2" * 64,
            decided_at="2026-12-09T00:00:00Z",
        )


def _service(sessions):
    repository = SqlAlchemyEosProjectPnlRepository(sessions)
    authorizer = _Authorizer()
    service = EosProjectPnlReconcileService(
        source=SqlAlchemyEosProjectPnlReconcileSource(sessions),
        source_pool_service=EosCostSourcePoolService(
            source=SqlAlchemyEosCostSourceFactsSource(sessions),
            repository=SqlAlchemyEosCostSourcePoolRepository(sessions),
            clock=lambda: posting_fixture.NOW,
        ),
        projector=build_eos_project_pnl_projector(sessions, repository),
        repository=repository,
        project_authorizer=authorizer,
        privacy_guard=EosProjectPnlPrivacyGuard(InMemoryPnlPrivacyRepository()),
    )
    return service, authorizer


def _post(client: TestClient, token: str, *, tenant_id: str, project_code: str):
    return client.post(
        "/internal/v2/finance/projects/by-code/"
        f"{project_code}/pnl/2026/11:reconcile",
        headers={
            "Authorization": f"Bearer {token}",
            "X-NeX-Tenant-Id": tenant_id,
            "X-NeX-Subject-Id": "employee-pnl-reader",
            "X-NeX-Correlation-Id": f"w80-ca00q7a:{tenant_id}",
        },
    )


def _counts(sessions) -> tuple[int, int]:
    with sessions() as session:
        return (
            int(
                session.scalar(
                    select(func.count()).select_from(EOS_COST_SOURCE_POOL_TABLE)
                )
                or 0
            ),
            int(
                session.scalar(
                    select(func.count()).select_from(EOS_PROJECT_PNL_PROJECTION_TABLE)
                )
                or 0
            ),
        )


@pytest.mark.skipif(
    not DATABASE_URL or not POSTGRES_SMOKE,
    reason="Protected W80 CA00Q.7A EOS PostgreSQL smoke is disabled",
)
def test_actual_postgres_protected_direct_journal_reconcile_replay_and_isolation():
    target = make_url(DATABASE_URL)
    assert (target.username, target.database) == ("nex_eos_user", "nex_eos_test")
    schema_name = f"mybee_w80_ca00q7a_{uuid.uuid4().hex}"
    postgres_url = psycopg_database_url(DATABASE_URL)
    with psycopg.connect(postgres_url, autocommit=True) as connection:
        assert connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone() == ("nex_eos_test", "nex_eos_user")
        connection.execute(
            sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
        )
    scoped_url = (
        target.update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )
    engine = None
    client = None
    try:
        migration = run_service_migrations(
            "nex-eos", database_url=scoped_url, profile="test"
        )
        assert migration.applied[-1] == load_migrations("nex-eos")[-1].version
        engine = create_engine(scoped_url, pool_pre_ping=True)
        _engine, sessions, candidates, command, _authorization = (
            posting_fixture._runtime(engine=engine)
        )
        with sessions.begin() as session:
            session.execute(
                EOS_PROJECT_COMPANY_BINDING_TABLE.insert().values(
                    tenant_id=posting_fixture.TENANT,
                    binding_id=str(uuid.uuid4()),
                    project_id=posting_fixture.PROJECT_ID,
                    company_id=posting_fixture.COMPANY_ID,
                    valid_from=date(2026, 1, 1),
                    valid_until=None,
                    approved_proof_hash=posting_fixture.PROOF_HASH,
                    state="APPROVED",
                    version=1,
                    created_at=posting_fixture.NOW,
                    updated_at=posting_fixture.NOW,
                )
            )
        command.execute(posting_fixture._payload(), caller=posting_fixture.CALLER)
        posting, payload = posting_fixture._prepare_atomic_posting(
            sessions, candidates
        )
        committed = posting.execute(posting_fixture.CANDIDATE_ID, payload)

        service, authorizer = _service(sessions)
        app = FastAPI()
        app.state.eos_project_pnl_reconcile_service = service
        register_project_pnl_reconcile_routes(app)
        token = issue_mock_service_token(
            service_id="nex-ae-api", audience="nex-eos"
        ).access_token
        client = TestClient(app)

        created = _post(
            client,
            token,
            tenant_id=posting_fixture.TENANT,
            project_code=posting_fixture.PROJECT_CODE,
        )
        replayed = _post(
            client,
            token,
            tenant_id=posting_fixture.TENANT,
            project_code=posting_fixture.PROJECT_CODE,
        )
        before_cross_tenant = _counts(sessions)
        denied = _post(
            client,
            token,
            tenant_id="X999",
            project_code="X999D260001",
        )

        assert created.status_code == 201, created.text
        assert replayed.status_code == 200, replayed.text
        assert denied.status_code == 404, denied.text
        assert created.json()["disposition"] == "CREATED"
        assert replayed.json()["disposition"] == "EXACT_REPLAY"
        assert created.json()["projection"]["posted_direct_cost"] == "10000.0000"
        assert created.json()["projection"]["posted_operating_result"] == "-10000.0000"
        assert created.json()["direct_source_pools"][0]["journal_id"] == (
            committed["result"]["journal_id"]
        )
        assert _counts(sessions) == before_cross_tenant == (1, 1)
        assert authorizer.calls[0]["action"] == "finance:report:read"
        assert authorizer.calls[0]["subject_id"] == "employee-pnl-reader"
    finally:
        if client is not None:
            client.close()
        if engine is not None:
            engine.dispose()
        with psycopg.connect(postgres_url, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema_name)
                )
            )
            assert connection.execute(
                "SELECT to_regnamespace(%s)", (schema_name,)
            ).fetchone() == (None,)
