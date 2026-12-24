from __future__ import annotations

import os
import uuid
from pathlib import Path

import psycopg
import pytest
from nex_oa.auth_events import SqlAlchemyOaAuthEventRepository
from nex_oa.authorization_repository import SqlAlchemyOaAuthorizationRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.credentials import SqlAlchemyOaCredentialRegistry
from nex_oa.memberships import SqlAlchemyOaTenantMembershipRegistry
from nex_oa.sessions import SqlAlchemyOaSessionRegistry
from nex_oa.subjects import SqlAlchemyOaSubjectRegistry
from nex_oa.tenant_administration import OaTenantAdministrationService
from nex_oa.tenant_administration_repository import (
    SqlAlchemyOaTenantAdministrationRepository,
)
from nex_oa.tenant_user_administration import OaTenantUserAdministrationService
from nex_oa.tenant_user_administration_repository import (
    SqlAlchemyOaTenantUserAdministrationRepository,
)
from nex_oa.user_login import OaUserLoginError, OaUserLoginService
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

ENABLED = os.getenv("NEX_MYBEE_W80_CA00M9A_POSTGRES_SMOKE") == "1"


def _context(tenant_id: str, subject_id: str, suffix: str) -> dict[str, str]:
    return {
        "actor_service_id": "nex-ae-api",
        "actor_tenant_id": tenant_id,
        "actor_subject_id": subject_id,
        "request_id": f"w80-ca00m9a-{suffix}",
        "trace_id": f"w80ca00m9a{suffix:0<21}"[:32],
    }


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name},public"})
        .render_as_string(hide_password=False)
    )


@pytest.mark.skipif(
    not ENABLED or not os.getenv("NEX_OA_TEST_DATABASE_URL"),
    reason="Protected W80-CA00M.9A PostgreSQL acceptance is disabled",
)
def test_actual_postgres_admin_login_projection_revocation_and_zero_residue() -> None:
    database_url = os.environ["NEX_OA_TEST_DATABASE_URL"]
    target = make_url(database_url)
    assert (target.username, target.database) == ("nex_oa_user", "nex_oa_test")
    postgres_url = psycopg_database_url(database_url)
    schema_name = f"w80_ca00m9a_{uuid.uuid4().hex}"
    engine = None
    try:
        with psycopg.connect(postgres_url, autocommit=True) as connection:
            connection.execute(
                sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
            )
        scoped_url = _scoped_url(database_url, schema_name)
        migration = run_service_migrations(
            "nex-oa", database_url=scoped_url, profile="test"
        )
        assert "2560_oa_administrative_session_authority" in migration.applied
        assert (
            migration.applied[-1]
            == max(
                (
                    Path(__file__).resolve().parents[1] / "database/nex-oa/migrations"
                ).glob("*.sql")
            ).stem
        )
        engine = create_engine(scoped_url, poolclass=NullPool, pool_pre_ping=True)
        factory = sessionmaker(engine, expire_on_commit=False)
        subjects = SqlAlchemyOaSubjectRegistry(factory)
        memberships = SqlAlchemyOaTenantMembershipRegistry(
            factory, subject_registry=subjects
        )
        credentials = SqlAlchemyOaCredentialRegistry(factory, subject_registry=subjects)
        authorization = SqlAlchemyOaAuthorizationRepository(factory)
        tenant_repository = SqlAlchemyOaTenantAdministrationRepository(factory)
        resolver = OaEffectiveAuthorizationResolver(
            authorization, platform_grant_source=tenant_repository
        )
        sessions = SqlAlchemyOaSessionRegistry(
            factory,
            membership_registry=memberships,
            authorization_resolver=resolver,
        )
        login = OaUserLoginService(credentials, sessions)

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
        credentials.ensure_credential(
            {
                "tenant_id": "platform-home",
                "employee_id": "PLATFORM-ADMIN",
                "subject_id": "platform-admin",
                "password": "Platform-Private-1!",
            }
        )
        tenant_service = OaTenantAdministrationService(tenant_repository)
        tenant_service.bootstrap_platform_admin(
            {
                "command_id": "m9a-platform-bootstrap",
                "subject_tenant_id": "platform-home",
                "subject_id": "platform-admin",
            },
            context={
                **_context("platform-home", "platform-admin", "bootstrap"),
                "bootstrap_authorized": True,
            },
        )
        platform_login = login.login(
            {
                "tenant_id": "platform-home",
                "employee_id": "PLATFORM-ADMIN",
                "password": "Platform-Private-1!",
            }
        )["session"]
        assert "platform:tenant:admin" in platform_login["scopes"]
        assert "platform_admin" in platform_login["roles"]

        tenant_service.bootstrap_platform_admin(
            {
                "command_id": "m9a-platform-regrant",
                "subject_tenant_id": "platform-home",
                "subject_id": "platform-admin",
            },
            context=_context("platform-home", "platform-admin", "regrant"),
        )
        assert (
            sessions.get_session(platform_login["session_id"])["session"]["status"]
            == "REVOKED"
        )

        tenant_service.provision_tenant(
            {
                "command_id": "m9a-tenant-provision",
                "tenant_id": "V9A0",
                "display_name": "Administrative Session Acceptance",
                "first_admin_subject_id": "tenant-admin",
                "first_admin_display_name": "Tenant Admin",
                "credential_bootstrap_ref": "oa.invitation:m9a-admin",
                "metadata": {"acceptance": "W80-CA00M.9A"},
            },
            context=_context("platform-home", "platform-admin", "provision"),
        )
        credentials.ensure_credential(
            {
                "tenant_id": "V9A0",
                "employee_id": "TENANT-ADMIN",
                "subject_id": "tenant-admin",
                "password": "Tenant-Private-1!",
            }
        )
        tenant_login = login.login(
            {
                "tenant_id": "V9A0",
                "employee_id": "TENANT-ADMIN",
                "password": "Tenant-Private-1!",
            }
        )["session"]
        assert "workspace:use" in tenant_login["scopes"]
        assert "tenant:identity:admin" in tenant_login["scopes"]
        subset = login.login(
            {
                "tenant_id": "V9A0",
                "employee_id": "TENANT-ADMIN",
                "password": "Tenant-Private-1!",
                "requested_scopes": ["workspace:use"],
            }
        )["session"]
        assert subset["scopes"] == ["workspace:use"]
        with pytest.raises(OaUserLoginError, match="not granted"):
            login.login(
                {
                    "tenant_id": "V9A0",
                    "employee_id": "TENANT-ADMIN",
                    "password": "Tenant-Private-1!",
                    "requested_scopes": ["platform:tenant:admin"],
                }
            )

        auth_events = SqlAlchemyOaAuthEventRepository(factory)
        user_service = OaTenantUserAdministrationService(
            SqlAlchemyOaTenantUserAdministrationRepository(factory), auth_events
        )
        created = user_service.create_user(
            tenant_id="V9A0",
            payload={
                "command_id": "m9a-accounting-create",
                "subject_id": "accounting-approver",
                "display_name": "Accounting Approver",
                "credential_bootstrap_ref": "oa.invitation:m9a-accounting",
                "authority_profile": "ACCOUNTING_APPROVER",
                "metadata": {},
            },
            context=_context("V9A0", "tenant-admin", "accounting-create"),
        )
        credentials.ensure_credential(
            {
                "tenant_id": "V9A0",
                "employee_id": "ACCOUNTING-1",
                "subject_id": "accounting-approver",
                "password": "Accounting-Private-1!",
            }
        )
        accounting_login = login.login(
            {
                "tenant_id": "V9A0",
                "employee_id": "ACCOUNTING-1",
                "password": "Accounting-Private-1!",
            }
        )["session"]
        auth_events.record_event(
            {
                "event_type": "LOGIN_SUCCEEDED",
                "outcome": "SUCCEEDED",
                "tenant_id": "V9A0",
                "subject_id": "accounting-approver",
                "actor_ref": "nex.service:nex-oa",
                "request_id": "w80-ca00m9a-accounting-login",
                "trace_id": "w80ca00m9aaccountinglogin0000"[:32],
                "details": {"auth_method": "password"},
            }
        )
        assert "finance:journal:approve" in accounting_login["scopes"]
        assert "tenant:identity:admin" not in accounting_login["scopes"]

        suspended = user_service.transition_user(
            tenant_id="V9A0",
            subject_id="accounting-approver",
            payload={
                "command_id": "m9a-accounting-suspend",
                "target_state": "SUSPENDED",
                "expected_subject_revision": created["user"]["subject_revision"],
                "expected_membership_revision": created["user"]["membership_revision"],
                "reason_code": "AUTHORITY_REVOCATION_ACCEPTANCE",
            },
            context=_context("V9A0", "tenant-admin", "accounting-suspend"),
        )
        assert suspended["revoked_session_count"] == 1
        assert (
            sessions.get_session(accounting_login["session_id"])["session"]["status"]
            == "REVOKED"
        )
        access_events = user_service.list_access_events(
            tenant_id="V9A0",
            subject_id="accounting-approver",
            event_type="LOGIN_SUCCEEDED",
            limit=10,
            context=_context("V9A0", "tenant-admin", "access-events"),
        )
        assert access_events["count"] == 1
        assert access_events["events"][0]["subject_identity"] == {
            "account_id": "accounting-approver",
            "display_name": "Accounting Approver",
        }
        with pytest.raises(OaUserLoginError):
            login.login(
                {
                    "tenant_id": "V9A0",
                    "employee_id": "ACCOUNTING-1",
                    "password": "Accounting-Private-1!",
                }
            )
    finally:
        if engine is not None:
            engine.dispose()
        with psycopg.connect(postgres_url, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema_name)
                )
            )
