from __future__ import annotations

import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from nex_eos import (
    NvtProjectInput,
    ProjectInput,
    ProjectMembershipInput,
    SqlAlchemyEosProjectMembershipHistoryRepository,
    SqlAlchemyEosProjectMembershipRepository,
    SqlAlchemyEosProjectRepository,
)
from nex_oa.authorization import OaAuthorizationError
from nex_oa.authorization_repository import SqlAlchemyOaAuthorizationRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.authorization_service import OaAuthorizationService
from nex_oa.identity_lifecycle_repository import (
    SqlAlchemyOaIdentityLifecycleRepository,
)
from nex_oa.identity_lifecycle_service import OaIdentityLifecycleService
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
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

ENABLED = os.getenv("NEX_MYBEE_W80_CA00WA5_POSTGRES_GATE") == "1"
TENANT_ID = "W5A0"
SUBJECT_ID = "employee-history"
OWNER_ID = "employee-owner"
PROJECT_CODE = "W5A0D260001"
NVT_ID = "a5000000-0000-4000-8000-000000000001"
PROJECT_ID = "a5000000-0000-4000-8000-000000000002"
OWNER_MEMBERSHIP_ID = "a5000000-0000-4000-8000-000000000003"
MEMBER_MEMBERSHIP_ID = "a5000000-0000-4000-8000-000000000004"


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
        remaining = conn.execute(
            "SELECT count(*) FROM pg_namespace WHERE nspname = %s", (schema_name,)
        ).fetchone()
        assert remaining == (0,)


def _database_identity(database_url: str) -> tuple[str, str]:
    with psycopg.connect(psycopg_database_url(database_url)) as conn:
        return conn.execute("SELECT current_database(), current_user").fetchone()  # type: ignore[return-value]


def _membership(
    membership_id: str, subject_id: str, role: str
) -> ProjectMembershipInput:
    return ProjectMembershipInput(
        tenant_id=TENANT_ID,
        project_membership_id=membership_id,
        project_id=PROJECT_ID,
        subject_id=subject_id,
        member_role=role,
        created_by_subject_id=OWNER_ID,
    )


def _envelope(
    *, version: int, occurred_at: datetime, members: list[dict[str, str]]
) -> dict[str, object]:
    payload = {
        "schema_version": "eos.project_entitlement_snapshot.v1",
        "tenant_id": TENANT_ID,
        "project_id": PROJECT_ID,
        "project_code": PROJECT_CODE,
        "project_status": "ACTIVE",
        "source_version": version,
        "members": members,
        "correlation_id": f"w80-ca00wa5-correlation-{version}",
        "causation_id": f"w80-ca00wa5-causation-{version}",
        "occurred_at": occurred_at.isoformat(timespec="microseconds"),
    }
    return {
        "event_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"wa5-event:{version}")),
        "tenant_id": TENANT_ID,
        "business_operation_id": str(
            uuid.uuid5(uuid.NAMESPACE_URL, f"wa5-operation:{version}")
        ),
        "event_type": "PROJECT_ENTITLEMENT_SNAPSHOT",
        "event_payload": payload,
        "event_payload_hash": semantic_sha256_hash_ref(payload),
    }


def _decision_request(
    *, as_of: datetime, evidence: dict[str, object], action: str
) -> dict[str, object]:
    return {
        "tenant_id": TENANT_ID,
        "subject_id": SUBJECT_ID,
        "project_code": PROJECT_CODE,
        "action": action,
        "temporal_mode": "HISTORICAL_SELF",
        "as_of": as_of,
        "membership_evidence_ref": evidence["evidence_ref"],
        "membership_evidence_hash": evidence["evidence_hash"],
        "membership_evidence": evidence,
        "minimum_source_version": 1,
        "correlation_id": "w80-ca00wa5-decision",
    }


@pytest.mark.skipif(
    not ENABLED
    or not os.getenv("NEX_EOS_TEST_DATABASE_URL")
    or not os.getenv("NEX_OA_TEST_DATABASE_URL"),
    reason="Protected W80-CA00W-A.5 PostgreSQL gate is disabled",
)
def test_actual_postgres_temporal_authority_gate_and_zero_residue() -> None:
    eos_url = os.environ["NEX_EOS_TEST_DATABASE_URL"]
    oa_url = os.environ["NEX_OA_TEST_DATABASE_URL"]
    assert _database_identity(eos_url) == ("nex_eos_test", "nex_eos_user")
    assert _database_identity(oa_url) == ("nex_oa_test", "nex_oa_user")
    suffix = uuid.uuid4().hex
    eos_schema = f"w80_ca00wa5_eos_{suffix}"
    oa_schema = f"w80_ca00wa5_oa_{suffix}"
    eos_engine = None
    oa_engine = None
    _create_schema(eos_url, eos_schema)
    _create_schema(oa_url, oa_schema)
    try:
        eos_migration = run_service_migrations(
            "nex-eos", database_url=_scoped_url(eos_url, eos_schema), profile="test"
        )
        oa_migration = run_service_migrations(
            "nex-oa", database_url=_scoped_url(oa_url, oa_schema), profile="test"
        )
        assert eos_migration.applied[-1] == load_migrations("nex-eos")[-1].version
        assert oa_migration.applied[-1] == load_migrations("nex-oa")[-1].version

        eos_engine = create_engine(
            _scoped_url(eos_url, eos_schema), poolclass=NullPool, pool_pre_ping=True
        )
        oa_engine = create_engine(
            _scoped_url(oa_url, oa_schema), poolclass=NullPool, pool_pre_ping=True
        )
        eos_factory = sessionmaker(eos_engine, expire_on_commit=False)
        oa_factory = sessionmaker(oa_engine, expire_on_commit=False)

        projects = SqlAlchemyEosProjectRepository(eos_factory)
        project_memberships = SqlAlchemyEosProjectMembershipRepository(eos_factory)
        eos_history = SqlAlchemyEosProjectMembershipHistoryRepository(eos_factory)
        projects.create_nvt_project(
            NvtProjectInput(TENANT_ID, NVT_ID, "NVT-WA5", "WA5 NVT")
        )
        projects.create_project(
            ProjectInput(
                TENANT_ID,
                PROJECT_ID,
                PROJECT_CODE,
                "Temporal Authority Project",
                nvt_project_id=NVT_ID,
            )
        )
        project_memberships.add_membership(
            _membership(OWNER_MEMBERSHIP_ID, OWNER_ID, "OWNER")
        )
        project_memberships.add_membership(
            _membership(MEMBER_MEMBERSHIP_ID, SUBJECT_ID, "MEMBER")
        )
        time.sleep(0.01)
        with eos_factory.begin() as session:
            project_memberships.change_membership_role_in_session(
                session,
                tenant_id=TENANT_ID,
                project_id=PROJECT_ID,
                subject_id=SUBJECT_ID,
                member_role="VIEWER",
                changed_by_subject_id=OWNER_ID,
            )
        time.sleep(0.01)
        project_memberships.remove_membership(
            tenant_id=TENANT_ID,
            project_id=PROJECT_ID,
            subject_id=SUBJECT_ID,
            removed_by_subject_id=OWNER_ID,
        )
        time.sleep(0.01)
        project_memberships.add_membership(
            _membership(MEMBER_MEMBERSHIP_ID, SUBJECT_ID, "VIEWER")
        )

        member_events = eos_history.list_history(
            tenant_id=TENANT_ID,
            project_id=PROJECT_ID,
            subject_id=SUBJECT_ID,
        )
        assert [item["event_kind"] for item in member_events] == [
            "ADDED",
            "ROLE_CHANGED",
            "REMOVED",
            "REACTIVATED",
        ]
        assert [item["source_version"] for item in member_events] == [1, 2, 3, 4]
        event_times = [
            item["effective_at"].replace(tzinfo=item["effective_at"].tzinfo or UTC)
            for item in member_events
        ]

        subjects = SqlAlchemyOaSubjectRegistry(oa_factory)
        memberships = SqlAlchemyOaTenantMembershipRegistry(
            oa_factory, subject_registry=subjects
        )
        subjects.ensure_subject(
            {
                "tenant_id": TENANT_ID,
                "tenant_display_name": "WA5 Tenant",
                "subject_id": SUBJECT_ID,
                "subject_display_name": "Historical Reader",
            }
        )
        current_membership = memberships.ensure_membership(
            {
                "tenant_id": TENANT_ID,
                "subject_id": SUBJECT_ID,
                "roles": ["employee"],
                "scopes": ["project:project:read", "project:pnl:read"],
            }
        )
        authorization_repository = SqlAlchemyOaAuthorizationRepository(oa_factory)
        authorization_source = OaAuthorizationService(
            authorization_repository,
            OaEffectiveAuthorizationResolver(authorization_repository),
            memberships,
        )
        oa_inbox = SqlAlchemyOaProjectEntitlementInbox(oa_factory)
        snapshots = (
            [
                {"subject_id": OWNER_ID, "project_role": "OWNER"},
                {"subject_id": SUBJECT_ID, "project_role": "MEMBER"},
            ],
            [
                {"subject_id": OWNER_ID, "project_role": "OWNER"},
                {"subject_id": SUBJECT_ID, "project_role": "VIEWER"},
            ],
            [{"subject_id": OWNER_ID, "project_role": "OWNER"}],
            [
                {"subject_id": OWNER_ID, "project_role": "OWNER"},
                {"subject_id": SUBJECT_ID, "project_role": "VIEWER"},
            ],
        )
        envelopes = [
            _envelope(
                version=index, occurred_at=event_times[index - 1], members=members
            )
            for index, members in enumerate(snapshots, start=1)
        ]
        for envelope in envelopes:
            assert oa_inbox.apply_event(envelope)["replayed"] is False

        with ThreadPoolExecutor(max_workers=2) as executor:
            replay_receipts = list(
                executor.map(
                    lambda _value: oa_inbox.apply_event(envelopes[-1]), range(2)
                )
            )
        assert all(item["replayed"] for item in replay_receipts)

        stale = _envelope(
            version=3,
            occurred_at=event_times[-1] + timedelta(seconds=1),
            members=snapshots[-1],
        )
        stale["event_id"] = str(uuid.uuid4())
        with pytest.raises(OaAuthorizationError, match="stale or conflicting"):
            oa_inbox.apply_event(stale)

        historical_service = OaHistoricalProjectAuthorizationDecisionService(
            authorization_source=authorization_source,
            entitlement_history=SqlAlchemyOaProjectEntitlementHistoryRepository(
                oa_factory
            ),
        )
        point_evidence = eos_history.resolve_point_evidence(
            tenant_id=TENANT_ID,
            project_id=PROJECT_ID,
            subject_id=SUBJECT_ID,
            as_of=event_times[1],
        )
        project_read = historical_service.decide(
            _decision_request(
                as_of=event_times[1],
                evidence=point_evidence,
                action="project:project:read",
            )
        )
        assert project_read["allowed"] is True
        assert project_read["historical_project_role"] == "VIEWER"
        pnl_read = historical_service.decide(
            _decision_request(
                as_of=event_times[1],
                evidence=point_evidence,
                action="project:pnl:read",
            )
        )
        assert pnl_read["privacy_policy_ref"] == "project-pnl-privacy.v1"

        outside_time = event_times[0] - timedelta(seconds=1)
        outside_evidence = eos_history.resolve_point_evidence(
            tenant_id=TENANT_ID,
            project_id=PROJECT_ID,
            subject_id=SUBJECT_ID,
            as_of=outside_time,
        )
        outside = historical_service.decide(
            _decision_request(
                as_of=outside_time,
                evidence=outside_evidence,
                action="project:project:read",
            )
        )
        assert outside["allowed"] is False

        denied_write = historical_service.decide(
            _decision_request(
                as_of=event_times[1],
                evidence=point_evidence,
                action="finance:journal:approve",
            )
        )
        assert denied_write["reason_code"] == "HISTORICAL_WRITE_DENIED"
        revoked = memberships.replace_authority(
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            payload={
                "expected_revision": current_membership["membership"]["revision"],
                "roles": ["employee"],
                "scopes": ["workspace:use"],
            },
        )
        denied_revoked = historical_service.decide(
            _decision_request(
                as_of=event_times[1],
                evidence=point_evidence,
                action="project:project:read",
            )
        )
        assert denied_revoked["reason_code"] == "CURRENT_READ_SCOPE_MISSING"
        restored = memberships.replace_authority(
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            payload={
                "expected_revision": revoked["membership"]["revision"],
                "roles": ["employee"],
                "scopes": ["project:project:read", "project:pnl:read"],
            },
        )
        lifecycle = OaIdentityLifecycleService(
            subject_registry=subjects,
            membership_registry=memberships,
            repository=SqlAlchemyOaIdentityLifecycleRepository(oa_factory),
        )
        lifecycle.transition_membership(
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            payload={
                "target_status": "DISABLED",
                "expected_revision": restored["membership"]["revision"],
                "reason_code": "wa5.suspend",
            },
            context={
                "actor_ref_type": "nex.service",
                "actor_ref_id": "nex-oa",
                "request_id": "wa5-suspend",
                "trace_id": "a" * 32,
            },
        )
        denied_inactive = historical_service.decide(
            _decision_request(
                as_of=event_times[1],
                evidence=point_evidence,
                action="project:project:read",
            )
        )
        assert denied_inactive["reason_code"] == "TENANT_MEMBERSHIP_INACTIVE"
        disabled_snapshot = memberships.get_membership(
            tenant_id=TENANT_ID, subject_id=SUBJECT_ID
        )
        assert disabled_snapshot is not None
        lifecycle.transition_membership(
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            payload={
                "target_status": "ACTIVE",
                "expected_revision": disabled_snapshot["membership"]["revision"],
                "reason_code": "wa5.reactivate",
            },
            context={
                "actor_ref_type": "nex.service",
                "actor_ref_id": "nex-oa",
                "request_id": "wa5-reactivate",
                "trace_id": "b" * 32,
            },
        )
        cross_tenant_request = _decision_request(
            as_of=event_times[1],
            evidence=point_evidence,
            action="project:project:read",
        )
        cross_tenant_request["tenant_id"] = "W5B0"
        cross_tenant = historical_service.decide(cross_tenant_request)
        assert cross_tenant["allowed"] is False
        assert cross_tenant["reason_code"] == "SUBJECT_INACTIVE"

        restarted = OaHistoricalProjectAuthorizationDecisionService(
            authorization_source=OaAuthorizationService(
                SqlAlchemyOaAuthorizationRepository(oa_factory),
                OaEffectiveAuthorizationResolver(
                    SqlAlchemyOaAuthorizationRepository(oa_factory)
                ),
                SqlAlchemyOaTenantMembershipRegistry(
                    oa_factory,
                    subject_registry=SqlAlchemyOaSubjectRegistry(oa_factory),
                ),
            ),
            entitlement_history=SqlAlchemyOaProjectEntitlementHistoryRepository(
                oa_factory
            ),
        )
        replayed = restarted.decide(
            _decision_request(
                as_of=event_times[1],
                evidence=point_evidence,
                action="project:project:read",
            )
        )
        assert replayed["allowed"] is True
        assert replayed["membership_evidence_hash"] == point_evidence["evidence_hash"]
        assert (
            replayed["current_authorization_revision"]
            != (project_read["current_authorization_revision"])
        )

        with eos_engine.begin() as connection, pytest.raises(DBAPIError):
            connection.execute(
                text(
                    "UPDATE eos_project_membership_history "
                    "SET member_role = 'MEMBER' WHERE tenant_id = :tenant_id"
                ),
                {"tenant_id": TENANT_ID},
            )
        assert (
            len(eos_history.list_history(tenant_id=TENANT_ID, subject_id=SUBJECT_ID))
            == 4
        )
        with oa_factory() as session:
            assert (
                session.execute(
                    text(
                        "SELECT count(*) FROM oa_project_entitlement_inbox "
                        "WHERE tenant_id = :tenant_id"
                    ),
                    {"tenant_id": TENANT_ID},
                ).scalar_one()
                == 4
            )
    finally:
        if eos_engine is not None:
            eos_engine.dispose()
        if oa_engine is not None:
            oa_engine.dispose()
        _drop_schema(eos_url, eos_schema)
        _drop_schema(oa_url, oa_schema)
