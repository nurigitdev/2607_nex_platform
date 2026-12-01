from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import psycopg
import pytest
from nex_ag.tenant_observability import build_ag_tenant_observability_projection
from nex_cx.tenant_observability import (
    SqlAlchemyCxTenantObservabilitySource,
    build_cx_tenant_observability_projection,
)
from nex_oa.auth_events import SqlAlchemyOaAuthEventRepository
from nex_oa.authorization_repository import SqlAlchemyOaAuthorizationRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.authorization_service import OaAuthorizationService
from nex_oa.memberships import SqlAlchemyOaTenantMembershipRegistry
from nex_oa.subjects import SqlAlchemyOaSubjectRegistry
from nex_oa.tenant_administration import (
    OaTenantAdministrationService,
)
from nex_oa.tenant_administration_repository import (
    SqlAlchemyOaTenantAdministrationRepository,
)
from nex_oa.tenant_authorization_administration import (
    OaTenantAuthorizationAdministrationError,
    OaTenantAuthorizationAdministrationService,
)
from nex_oa.tenant_user_administration import OaTenantUserAdministrationService
from nex_oa.tenant_user_administration_repository import (
    SqlAlchemyOaTenantUserAdministrationRepository,
)
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool


DATABASES = {
    "nex-oa": ("NEX_OA_TEST_DATABASE_URL", "nex_oa_user", "nex_oa_test"),
    "nex-ag": ("NEX_AG_TEST_DATABASE_URL", "nex_ag_user", "nex_ag_test"),
    "nex-ae-api": ("NEX_AE_TEST_DATABASE_URL", "nex_ae_user", "nex_ae_test"),
    "nex-cx": ("NEX_CX_TEST_DATABASE_URL", "nex_cx_user", "nex_cx_test"),
    "nex-mo": ("NEX_MO_TEST_DATABASE_URL", "nex_mo_user", "nex_mo_test"),
}
ENABLED = os.getenv("NEX_MYBEE_W80_CA00M8_POSTGRES_SMOKE") == "1"
NOW = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)


def _context(tenant_id: str, subject_id: str, suffix: str) -> dict[str, str]:
    return {
        "actor_service_id": "nex-ae-api",
        "actor_tenant_id": tenant_id,
        "actor_subject_id": subject_id,
        "request_id": f"w80-ca00m8-{suffix}",
        "trace_id": f"w80ca00m8{suffix:0<22}"[:32],
    }


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name},public"})
        .render_as_string(hide_password=False)
    )


@pytest.mark.skipif(
    not ENABLED or any(not os.getenv(env_name) for env_name, _, _ in DATABASES.values()),
    reason="Protected W80-CA00M.8 PostgreSQL acceptance is disabled",
)
def test_actual_five_database_administration_and_observability_zero_residue() -> None:
    schemas: dict[str, tuple[str, str]] = {}
    engines = []
    try:
        for service_id, (env_name, expected_user, expected_database) in DATABASES.items():
            database_url = os.environ[env_name]
            target = make_url(database_url)
            assert (target.username, target.database) == (expected_user, expected_database)
            schema_name = f"w80_ca00m8_{service_id.replace('-', '_')}_{uuid.uuid4().hex}"
            postgres_url = psycopg_database_url(database_url)
            with psycopg.connect(postgres_url, autocommit=True) as connection:
                assert connection.execute(
                    "SELECT current_database(), current_user"
                ).fetchone() == (expected_database, expected_user)
                connection.execute(
                    sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
                )
            scoped_url = _scoped_url(database_url, schema_name)
            migration = run_service_migrations(
                service_id, database_url=scoped_url, profile="test"
            )
            assert migration.applied[-1] == load_migrations(service_id)[-1].version
            schemas[service_id] = (postgres_url, schema_name)

        oa_engine = create_engine(
            _scoped_url(os.environ["NEX_OA_TEST_DATABASE_URL"], schemas["nex-oa"][1]),
            poolclass=NullPool,
            pool_pre_ping=True,
        )
        engines.append(oa_engine)
        oa_sessions = sessionmaker(oa_engine, expire_on_commit=False)
        subjects = SqlAlchemyOaSubjectRegistry(oa_sessions)
        memberships = SqlAlchemyOaTenantMembershipRegistry(
            oa_sessions, subject_registry=subjects
        )
        subjects.ensure_subject(
            {
                "tenant_id": "platform-home",
                "tenant_display_name": "Platform Home",
                "subject_id": "platform-admin",
                "subject_display_name": "Platform Admin",
            }
        )
        memberships.ensure_membership(
            {"tenant_id": "platform-home", "subject_id": "platform-admin"}
        )
        tenant_repository = SqlAlchemyOaTenantAdministrationRepository(oa_sessions)
        tenant_service = OaTenantAdministrationService(tenant_repository)
        bootstrap = tenant_service.bootstrap_platform_admin(
            {
                "command_id": "m8-platform-bootstrap",
                "subject_tenant_id": "platform-home",
                "subject_id": "platform-admin",
            },
            context={
                **_context("platform-home", "platform-admin", "bootstrap"),
                "bootstrap_authorized": True,
            },
        )
        provision_payload = {
            "command_id": "m8-tenant-provision",
            "tenant_id": "VO8M",
            "display_name": "W80 CA00M Protected Tenant",
            "first_admin_subject_id": "tenant-admin",
            "first_admin_display_name": "Tenant Administrator",
            "credential_bootstrap_ref": "oa.invitation:w80-ca00m8-admin",
            "metadata": {"acceptance": "W80-CA00M.8"},
        }
        platform_context = _context("platform-home", "platform-admin", "platform")
        provisioned = tenant_service.provision_tenant(
            provision_payload, context=platform_context
        )
        assert tenant_service.provision_tenant(
            provision_payload, context=platform_context
        ) == provisioned
        assert len(bootstrap["grants"]) > 0
        assert provisioned["tenant"]["lifecycle_state"] == "ACTIVE"
        assert provisioned["first_admin"]["membership_status"] == "ACTIVE"

        auth_events = SqlAlchemyOaAuthEventRepository(oa_sessions)
        user_service = OaTenantUserAdministrationService(
            SqlAlchemyOaTenantUserAdministrationRepository(oa_sessions), auth_events
        )
        tenant_context = _context("VO8M", "tenant-admin", "tenant")
        created = user_service.create_user(
            tenant_id="VO8M",
            payload={
                "command_id": "m8-user-create",
                "subject_id": "employee-1",
                "display_name": "Protected Employee",
                "credential_bootstrap_ref": "oa.invitation:w80-ca00m8-user",
                "metadata": {"department": "finance"},
            },
            context=tenant_context,
        )
        suspended = user_service.transition_user(
            tenant_id="VO8M",
            subject_id="employee-1",
            payload={
                "command_id": "m8-user-suspend",
                "target_state": "SUSPENDED",
                "expected_subject_revision": created["user"]["subject_revision"],
                "expected_membership_revision": created["user"]["membership_revision"],
                "reason_code": "PROTECTED_ACCEPTANCE",
            },
            context=tenant_context,
        )
        assert suspended["user"]["lifecycle_state"] == "SUSPENDED"
        assert user_service.transition_user(
            tenant_id="VO8M",
            subject_id="employee-1",
            payload={
                "command_id": "m8-user-suspend",
                "target_state": "SUSPENDED",
                "expected_subject_revision": created["user"]["subject_revision"],
                "expected_membership_revision": created["user"]["membership_revision"],
                "reason_code": "PROTECTED_ACCEPTANCE",
            },
            context=tenant_context,
        ) == suspended

        authorization_repository = SqlAlchemyOaAuthorizationRepository(oa_sessions)
        authorization_service = OaTenantAuthorizationAdministrationService(
            authorization_service=OaAuthorizationService(
                authorization_repository,
                OaEffectiveAuthorizationResolver(authorization_repository),
                memberships,
            ),
            authorization_repository=authorization_repository,
            membership_registry=memberships,
        )
        with pytest.raises(
            OaTenantAuthorizationAdministrationError,
            match="cross-Tenant",
        ):
            authorization_service.snapshot(
                tenant_id="VO8M",
                limit=20,
                context=_context("OTHER", "tenant-admin", "cross-tenant"),
            )
        with pytest.raises(
            OaTenantAuthorizationAdministrationError,
            match="reserved",
        ):
            authorization_service.upsert_role(
                tenant_id="VO8M",
                role_id="illegal-platform-role",
                payload={
                    "command_id": "m8-illegal-role",
                    "display_name": "Illegal Platform Role",
                    "scopes": ["platform:tenant:admin"],
                    "expected_revision": 0,
                },
                context=tenant_context,
            )
        with oa_sessions() as session:
            assert session.execute(
                text(
                    "SELECT status FROM oa_subjects "
                    "WHERE tenant_id='VO8M' AND subject_id='employee-1'"
                )
            ).scalar_one() == "DISABLED"
            assert session.execute(
                text(
                    "SELECT count(*) FROM oa_subjects "
                    "WHERE tenant_id='VO8M' AND subject_id='employee-1'"
                )
            ).scalar_one() == 1
            assert session.execute(
                text("SELECT count(*) FROM oa_admin_event WHERE target_tenant_id='VO8M'")
            ).scalar_one() >= 3
            assert session.execute(
                text("SELECT count(*) FROM oa_auth_events WHERE tenant_id='VO8M'")
            ).scalar_one() >= 1

        cx_engine = create_engine(
            _scoped_url(os.environ["NEX_CX_TEST_DATABASE_URL"], schemas["nex-cx"][1]),
            poolclass=NullPool,
            pool_pre_ping=True,
        )
        engines.append(cx_engine)
        cx_source = SqlAlchemyCxTenantObservabilitySource(
            sessionmaker(cx_engine, expire_on_commit=False)
        )
        cx_projection = build_cx_tenant_observability_projection(
            "VO8M", cx_source.get_tenant_usage("VO8M"), checked_at=NOW
        )
        ag_projection = build_ag_tenant_observability_projection(
            "VO8M",
            cx_projection=cx_projection,
            mo_telemetry={
                "data": [
                    {
                        "capability": "generation",
                        "configured": True,
                        "model_name": "must-not-leak",
                        "model_revision": "must-not-leak",
                        "request_count": 0,
                        "success_count": 0,
                        "failure_count": 0,
                        "retryable_failure_count": 0,
                        "degraded_count": 0,
                        "last_outcome": None,
                    }
                ],
                "meta": {"provider_mode": "protected-mock"},
            },
            checked_at=NOW,
        )
        assert cx_projection["tenant_ref"]["id"] == "VO8M"
        assert cx_projection["privacy"] == {
            "private_payload_included": False,
            "object_reference_included": False,
            "owner_identity_included": False,
            "cross_tenant_total_included": False,
        }
        assert all(ag_projection["privacy"].values()) is False
        serialized = str(ag_projection)
        assert "must-not-leak" not in serialized
        assert "provider_mode" not in serialized
    finally:
        for engine in engines:
            engine.dispose()
        for postgres_url, schema_name in schemas.values():
            with psycopg.connect(postgres_url, autocommit=True) as connection:
                connection.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                        sql.Identifier(schema_name)
                    )
                )
                assert connection.execute(
                    "SELECT to_regnamespace(%s)", (schema_name,)
                ).fetchone() == (None,)
