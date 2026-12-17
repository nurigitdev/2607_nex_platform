from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from nex_eos import (
    NvtProjectInput,
    ProjectInput,
    ProjectMembershipInput,
    SqlAlchemyEosProjectMembershipRepository,
    SqlAlchemyEosProjectRepository,
    append_project_lifecycle_event,
)
from nex_eos.project_temporal_query import (
    EosTemporalProjectCursorCodec,
    EosTemporalProjectQueryError,
    EosTemporalProjectQueryService,
    SqlAlchemyEosTemporalProjectQueryRepository,
)
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

ENABLED = os.getenv("NEX_MYBEE_W80_CA00WB2_POSTGRES_GATE") == "1"
TENANT_ID = "WB20"
SUBJECT_ID = "employee-wb2"
AUTHORITY_REVISION = "sha256:" + "d" * 64
NVT_ID = "b2200000-0000-4000-8000-000000000001"


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name},public"})
        .render_as_string(hide_password=False)
    )


def _create_schema(database_url: str, schema_name: str) -> None:
    with psycopg.connect(psycopg_database_url(database_url), autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name)))


def _drop_schema(database_url: str, schema_name: str) -> None:
    with psycopg.connect(psycopg_database_url(database_url), autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                sql.Identifier(schema_name)
            )
        )
        assert conn.execute(
            "SELECT count(*) FROM pg_namespace WHERE nspname = %s", (schema_name,)
        ).fetchone() == (0,)


def _database_identity(database_url: str) -> tuple[str, str]:
    with psycopg.connect(psycopg_database_url(database_url)) as conn:
        return conn.execute("SELECT current_database(), current_user").fetchone()  # type: ignore[return-value]


def _seed_project(
    factory,
    *,
    number: int,
    lifecycle: bool,
) -> str:
    project_id = f"b2200000-0000-4000-8000-{number + 1:012d}"
    membership_id = f"b2210000-0000-4000-8000-{number + 1:012d}"
    project_code = f"WB20D26{number:04d}"
    projects = SqlAlchemyEosProjectRepository(factory)
    memberships = SqlAlchemyEosProjectMembershipRepository(factory)
    projects.create_project(
        ProjectInput(
            TENANT_ID,
            project_id,
            project_code,
            f"WB2 Project {number}",
            nvt_project_id=NVT_ID,
        )
    )
    memberships.add_membership(
        ProjectMembershipInput(
            tenant_id=TENANT_ID,
            project_membership_id=membership_id,
            project_id=project_id,
            subject_id=SUBJECT_ID,
            member_role="MEMBER",
            created_by_subject_id="owner-wb2",
        )
    )
    if lifecycle:
        with factory.begin() as session:
            append_project_lifecycle_event(
                session,
                tenant_id=TENANT_ID,
                project_id=project_id,
                project_code=project_code,
                previous_state="SUBMITTED",
                current_state="ACTIVE",
                project_version=1,
                profile_policy_ref="project-agent-policy:v1",
                correlation_id=f"wb2-pg-{number}",
                causation_id=f"wb2-pg-{number}",
                occurred_at=datetime.now(UTC),
            )
    return project_code


@pytest.mark.skipif(
    not ENABLED or not os.getenv("NEX_EOS_TEST_DATABASE_URL"),
    reason="Protected W80-CA00W-B.2 PostgreSQL gate is disabled",
)
def test_actual_postgres_temporal_candidate_query_and_zero_residue() -> None:
    database_url = os.environ["NEX_EOS_TEST_DATABASE_URL"]
    assert _database_identity(database_url) == ("nex_eos_test", "nex_eos_user")
    schema_name = f"w80_ca00wb2_{uuid.uuid4().hex}"
    engine = None
    _create_schema(database_url, schema_name)
    try:
        migration = run_service_migrations(
            "nex-eos",
            database_url=_scoped_url(database_url, schema_name),
            profile="test",
        )
        assert migration.applied[-1] == load_migrations("nex-eos")[-1].version
        engine = create_engine(
            _scoped_url(database_url, schema_name),
            poolclass=NullPool,
            pool_pre_ping=True,
        )
        factory = sessionmaker(engine, expire_on_commit=False)
        projects = SqlAlchemyEosProjectRepository(factory)
        projects.create_nvt_project(
            NvtProjectInput(TENANT_ID, NVT_ID, "NVT-WB2", "WB2 PostgreSQL NVT")
        )
        first_code = _seed_project(factory, number=1, lifecycle=True)
        second_code = _seed_project(factory, number=2, lifecycle=True)
        _seed_project(factory, number=3, lifecycle=False)

        service = EosTemporalProjectQueryService(
            repository=SqlAlchemyEosTemporalProjectQueryRepository(factory),
            cursor_codec=EosTemporalProjectCursorCodec(
                b"w80-ca00wb2-postgres-cursor-secret"
            ),
        )
        now = datetime.now(UTC) + timedelta(seconds=1)
        request = {
            "tenant_id": TENANT_ID,
            "subject_id": SUBJECT_ID,
            "selector_payload": {"mode": "AS_OF", "as_of": now.isoformat()},
            "business_timezone": "Asia/Seoul",
            "authority_revision": AUTHORITY_REVISION,
            "server_now": now,
            "limit": 1,
        }
        first = service.list_candidates(**request)
        second = service.list_candidates(**request, cursor=first["next_cursor"])

        assert first["items"][0]["project"]["project_code"] == first_code
        assert second["items"][0]["project"]["project_code"] == second_code
        assert first["items"][0]["membership_evidence"]["outcome"] == "FOUND"
        assert first["items"][0]["lifecycle_evidence"]["states"] == ["ACTIVE"]
        assert second["diagnostics"][0]["reason_code"] == (
            "INCOMPLETE_LIFECYCLE_EVIDENCE"
        )

        with pytest.raises(EosTemporalProjectQueryError) as drift:
            service.list_candidates(
                **{
                    **request,
                    "authority_revision": "sha256:" + "e" * 64,
                    "cursor": first["next_cursor"],
                }
            )
        assert drift.value.error_code == "TEMPORAL_PROJECT_CURSOR_BINDING_DRIFT"
    finally:
        if engine is not None:
            engine.dispose()
        _drop_schema(database_url, schema_name)
