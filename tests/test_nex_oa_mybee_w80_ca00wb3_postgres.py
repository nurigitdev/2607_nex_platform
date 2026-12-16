from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from nex_oa.authorization_repository import SqlAlchemyOaAuthorizationRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.authorization_service import OaAuthorizationService
from nex_oa.memberships import SqlAlchemyOaTenantMembershipRegistry
from nex_oa.project_entitlement_history import (
    SqlAlchemyOaProjectEntitlementHistoryRepository,
)
from nex_oa.project_entitlement_sync import SqlAlchemyOaProjectEntitlementInbox
from nex_oa.project_historical_authorization import (
    OaHistoricalProjectAuthorizationDecisionService,
)
from nex_oa.subjects import SqlAlchemyOaSubjectRegistry
from nex_runtime import psycopg_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

ENABLED = os.getenv("NEX_MYBEE_W80_CA00WB3_POSTGRES_GATE") == "1"
TENANT_ID = "WB30"
SUBJECT_ID = "employee-wb3"
AS_OF = datetime(2026, 6, 1, tzinfo=UTC)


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


def _snapshot(project_number: int) -> dict[str, object]:
    project_code = f"WB30D26{project_number:04d}"
    project_id = f"b3000000-0000-4000-8000-{project_number:012d}"
    payload = {
        "schema_version": "eos.project_entitlement_snapshot.v1",
        "tenant_id": TENANT_ID,
        "project_id": project_id,
        "project_code": project_code,
        "project_status": "ACTIVE",
        "source_version": 1,
        "members": [
            {"subject_id": "owner-wb3", "project_role": "OWNER"},
            {"subject_id": SUBJECT_ID, "project_role": "MEMBER"},
        ],
        "correlation_id": f"wb3-snapshot-{project_number}",
        "causation_id": f"wb3-snapshot-{project_number}",
        "occurred_at": (AS_OF - timedelta(days=1)).isoformat(),
    }
    return {
        "event_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"wb3-event:{project_number}")),
        "tenant_id": TENANT_ID,
        "business_operation_id": str(
            uuid.uuid5(uuid.NAMESPACE_URL, f"wb3-operation:{project_number}")
        ),
        "event_type": "PROJECT_ENTITLEMENT_SNAPSHOT",
        "event_payload": payload,
        "event_payload_hash": semantic_sha256_hash_ref(payload),
    }


def _eos_evidence(project_number: int) -> dict[str, object]:
    project_id = f"b3000000-0000-4000-8000-{project_number:012d}"
    interval = {
        "valid_from": (AS_OF - timedelta(days=30)).isoformat(),
        "valid_to": None,
        "project_role": "MEMBER",
        "source_version": 1,
        "history_completeness": "COMPLETE",
        "source_event_id": f"wb3-membership-{project_number}",
        "source_event_hash": "sha256:" + "c" * 64,
    }
    semantics = {
        "tenant_id": TENANT_ID,
        "project_id": project_id,
        "subject_id": SUBJECT_ID,
        "range_start": AS_OF.isoformat(timespec="microseconds"),
        "range_end": AS_OF.isoformat(timespec="microseconds"),
        "point_query": True,
        "outcome": "FOUND",
        "intervals": [interval],
        "maximum_source_version": 1,
    }
    return {
        "schema_version": "eos.project_membership_point_evidence.v1",
        **semantics,
        "as_of": AS_OF.isoformat(timespec="microseconds"),
        "evidence_ref": (
            f"eos.project-membership-history:{TENANT_ID}:{project_id}:{SUBJECT_ID}:v1"
        ),
        "evidence_hash": semantic_sha256_hash_ref(semantics),
    }


def _batch_request(*, minimum_source_version: int = 1) -> dict[str, object]:
    items = []
    for project_number in (1, 2):
        evidence = _eos_evidence(project_number)
        items.append(
            {
                "project_code": f"WB30D26{project_number:04d}",
                "as_of": AS_OF,
                "membership_evidence_ref": evidence["evidence_ref"],
                "membership_evidence_hash": evidence["evidence_hash"],
                "membership_evidence": evidence,
            }
        )
    return {
        "tenant_id": TENANT_ID,
        "subject_id": SUBJECT_ID,
        "action": "project:project:read",
        "temporal_mode": "HISTORICAL_SELF",
        "minimum_source_version": minimum_source_version,
        "correlation_id": "w80-ca00wb3-postgres",
        "items": items,
    }


def _service(factory) -> OaHistoricalProjectAuthorizationDecisionService:
    authorization_repository = SqlAlchemyOaAuthorizationRepository(factory)
    return OaHistoricalProjectAuthorizationDecisionService(
        authorization_source=OaAuthorizationService(
            authorization_repository,
            OaEffectiveAuthorizationResolver(authorization_repository),
            SqlAlchemyOaTenantMembershipRegistry(
                factory,
                subject_registry=SqlAlchemyOaSubjectRegistry(factory),
            ),
        ),
        entitlement_history=SqlAlchemyOaProjectEntitlementHistoryRepository(factory),
        clock=lambda: datetime(2026, 12, 16, tzinfo=UTC),
    )


@pytest.mark.skipif(
    not ENABLED or not os.getenv("NEX_OA_TEST_DATABASE_URL"),
    reason="Protected W80-CA00W-B.3 PostgreSQL gate is disabled",
)
def test_actual_postgres_batch_revocation_restart_and_zero_residue() -> None:
    database_url = os.environ["NEX_OA_TEST_DATABASE_URL"]
    assert _database_identity(database_url) == ("nex_oa_test", "nex_oa_user")
    schema_name = f"w80_ca00wb3_{uuid.uuid4().hex}"
    engine = None
    _create_schema(database_url, schema_name)
    try:
        migration = run_service_migrations(
            "nex-oa",
            database_url=_scoped_url(database_url, schema_name),
            profile="test",
        )
        assert migration.applied[-1] == "2560_oa_administrative_session_authority"
        engine = create_engine(
            _scoped_url(database_url, schema_name),
            poolclass=NullPool,
            pool_pre_ping=True,
        )
        factory = sessionmaker(engine, expire_on_commit=False)
        subjects = SqlAlchemyOaSubjectRegistry(factory)
        memberships = SqlAlchemyOaTenantMembershipRegistry(
            factory, subject_registry=subjects
        )
        subjects.ensure_subject(
            {
                "tenant_id": TENANT_ID,
                "tenant_display_name": "WB3 Tenant",
                "subject_id": SUBJECT_ID,
                "subject_display_name": "WB3 Reader",
            }
        )
        current = memberships.ensure_membership(
            {
                "tenant_id": TENANT_ID,
                "subject_id": SUBJECT_ID,
                "roles": ["employee"],
                "scopes": ["project:project:read", "project:pnl:read"],
            }
        )
        inbox = SqlAlchemyOaProjectEntitlementInbox(factory)
        for project_number in (1, 2):
            assert inbox.apply_event(_snapshot(project_number))["replayed"] is False

        service = _service(factory)
        allowed = service.decide_batch(_batch_request())
        assert [item["allowed"] for item in allowed["decisions"]] == [True, True]
        assert allowed["current_authorization_revision"] is not None

        stale = service.decide_batch(_batch_request(minimum_source_version=2))
        assert {item["reason_code"] for item in stale["decisions"]} == {
            "PENDING_ENTITLEMENT_SYNC"
        }

        revoked = memberships.replace_authority(
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            payload={
                "expected_revision": current["membership"]["revision"],
                "roles": ["employee"],
                "scopes": ["workspace:use"],
            },
        )
        denied = service.decide_batch(_batch_request())
        assert {item["reason_code"] for item in denied["decisions"]} == {
            "CURRENT_READ_SCOPE_MISSING"
        }
        restored = memberships.replace_authority(
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            payload={
                "expected_revision": revoked["membership"]["revision"],
                "roles": ["employee"],
                "scopes": ["project:project:read", "project:pnl:read"],
            },
        )
        restarted = _service(factory).decide_batch(_batch_request())
        assert [item["allowed"] for item in restarted["decisions"]] == [True, True]
        assert (
            restarted["current_authorization_revision"]
            != (allowed["current_authorization_revision"])
        )
        assert restored["membership"]["revision"] > current["membership"]["revision"]
    finally:
        if engine is not None:
            engine.dispose()
        _drop_schema(database_url, schema_name)
