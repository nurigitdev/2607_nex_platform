#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "services/nex-oa", "scripts/db"):
    sys.path.insert(0, str(ROOT / relative))

import psycopg
from nex_oa.auth_events import SqlAlchemyOaAuthEventRepository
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
from nex_oa.user_login import OaUserLoginService
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

SMOKE_ENV = "NEX_MYBEE_W80_CA00Q1C_CREDENTIAL_SMOKE"
DATABASE_ENV = "NEX_OA_TEST_DATABASE_URL"
TENANT_ID = "Q1C1"
INITIAL_PASSWORD = "Synthetic-Q1C1-Password!"


def run_smoke(environ: dict[str, str] | None = None) -> dict[str, object]:
    env = dict(os.environ if environ is None else environ)
    if env.get(SMOKE_ENV) != "1":
        return {"status": "SKIPPED", "skip_reason": f"{SMOKE_ENV} is not enabled"}
    database_url = str(env.get(DATABASE_ENV) or "").strip()
    if not database_url:
        return {"status": "FAIL", "failure_code": "database_url_missing"}

    schema = f"mybee_w80_ca00q1c_{uuid.uuid4().hex}"
    _create_schema(database_url, schema)
    scoped_url = _scoped_url(database_url, schema)
    engine = None
    try:
        migration = run_service_migrations(
            "nex-oa", database_url=scoped_url, profile="test"
        )
        engine = create_engine(scoped_url, pool_pre_ping=True)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        subjects = SqlAlchemyOaSubjectRegistry(factory)
        memberships = SqlAlchemyOaTenantMembershipRegistry(
            factory, subject_registry=subjects
        )
        credentials = SqlAlchemyOaCredentialRegistry(factory, subject_registry=subjects)
        tenant_service = OaTenantAdministrationService(
            SqlAlchemyOaTenantAdministrationRepository(factory)
        )
        user_service = OaTenantUserAdministrationService(
            SqlAlchemyOaTenantUserAdministrationRepository(factory),
            SqlAlchemyOaAuthEventRepository(factory),
        )
        sessions = SqlAlchemyOaSessionRegistry(factory, membership_registry=memberships)
        login = OaUserLoginService(
            credential_registry=credentials, session_registry=sessions
        )

        platform_context = _context("platform-home", "platform-admin", "platform")
        subjects.ensure_subject(
            {
                "tenant_id": "platform-home",
                "tenant_display_name": "Platform Home",
                "subject_id": "platform-admin",
                "subject_display_name": "Platform Administrator",
            }
        )
        memberships.ensure_membership(
            {
                "tenant_id": "platform-home",
                "subject_id": "platform-admin",
                "roles": ["platform_admin"],
                "scopes": ["workspace:use"],
            }
        )
        tenant_service.bootstrap_platform_admin(
            {
                "command_id": "q1c-platform-bootstrap",
                "subject_tenant_id": "platform-home",
                "subject_id": "platform-admin",
            },
            context={**platform_context, "bootstrap_authorized": True},
        )
        tenant_service.provision_tenant(
            {
                "command_id": "q1c-tenant-provision",
                "tenant_id": TENANT_ID,
                "display_name": "Synthetic Credential Tenant",
                "first_admin_subject_id": "tenant-admin",
                "first_admin_display_name": "Tenant Administrator",
                "credential_bootstrap_ref": "oa.invitation:q1c:tenant-admin",
                "metadata": {"profile_ref": "synthetic.q1c.v1"},
            },
            context=platform_context,
        )
        admin_context = _context(TENANT_ID, "tenant-admin", "tenant-admin")
        admin_activation = user_service.activate_initial_credential(
            tenant_id=TENANT_ID,
            subject_id="tenant-admin",
            payload={
                "command_id": "q1c-admin-credential",
                "employee_id": "Q1C-ADMIN",
                "credential_bootstrap_ref": "oa.invitation:q1c:tenant-admin",
                "initial_password": INITIAL_PASSWORD,
            },
            context=admin_context,
        )
        user_service.create_user(
            tenant_id=TENANT_ID,
            payload={
                "command_id": "q1c-user-create",
                "subject_id": "ordinary-user",
                "display_name": "Ordinary User",
                "credential_bootstrap_ref": "oa.invitation:q1c:ordinary-user",
                "authority_profile": "ORDINARY_USER",
                "metadata": {},
            },
            context=admin_context,
        )
        user_payload = {
            "command_id": "q1c-user-credential",
            "employee_id": "Q1C-USER",
            "credential_bootstrap_ref": "oa.invitation:q1c:ordinary-user",
            "initial_password": INITIAL_PASSWORD,
        }
        user_activation = user_service.activate_initial_credential(
            tenant_id=TENANT_ID,
            subject_id="ordinary-user",
            payload=user_payload,
            context=admin_context,
        )
        exact_replay = user_service.activate_initial_credential(
            tenant_id=TENANT_ID,
            subject_id="ordinary-user",
            payload=user_payload,
            context=admin_context,
        )
        semantic_replay = user_service.activate_initial_credential(
            tenant_id=TENANT_ID,
            subject_id="ordinary-user",
            payload={
                **user_payload,
                "command_id": "q1c-user-credential-retry",
                "initial_password": "Ignored-Retry-Password!",
            },
            context=admin_context,
        )
        logged_in = login.login(
            {
                "tenant_id": TENANT_ID,
                "employee_id": "Q1C-USER",
                "password": INITIAL_PASSWORD,
                "requested_scopes": ["workspace:use"],
            }
        )
        with engine.connect() as connection:
            identity = tuple(
                connection.execute(
                    text("SELECT current_database(), current_user")
                ).one()
            )
            counts = {
                "subjects": int(
                    connection.scalar(
                        text(
                            "SELECT count(*) FROM oa_subjects WHERE tenant_id=:tenant"
                        ),
                        {"tenant": TENANT_ID},
                    )
                    or 0
                ),
                "memberships": int(
                    connection.scalar(
                        text(
                            "SELECT count(*) FROM oa_tenant_memberships "
                            "WHERE tenant_id=:tenant"
                        ),
                        {"tenant": TENANT_ID},
                    )
                    or 0
                ),
                "credentials": int(
                    connection.scalar(
                        text(
                            "SELECT count(*) FROM oa_local_credentials "
                            "WHERE tenant_id=:tenant"
                        ),
                        {"tenant": TENANT_ID},
                    )
                    or 0
                ),
            }
            raw_secret_count = int(
                connection.scalar(
                    text(
                        "SELECT count(*) FROM oa_local_credentials "
                        "WHERE tenant_id=:tenant AND password_hash=:password"
                    ),
                    {"tenant": TENANT_ID, "password": INITIAL_PASSWORD},
                )
                or 0
            )
            audit_text = " ".join(
                str(value)
                for value in connection.execute(
                    text(
                        "SELECT payload_hash, details FROM oa_admin_event "
                        "WHERE target_tenant_id=:tenant"
                    ),
                    {"tenant": TENANT_ID},
                ).all()
            )
        checks = {
            "database_identity": identity == ("nex_oa_test", "nex_oa_user"),
            "migration_inventory_nonempty": bool(migration.applied),
            "admin_credential_active": admin_activation["credential_status"]
            == "ACTIVE",
            "user_credential_active": user_activation["credential_status"] == "ACTIVE",
            "exact_command_replay": exact_replay == user_activation,
            "bootstrap_semantic_replay": semantic_replay["replay"] is True,
            "login_subject_matches": logged_in["subject_ref"]["id"] == "ordinary-user",
            "workspace_scope_issued": logged_in["session"]["scopes"]
            == ["workspace:use"],
            "tenant_subject_count": counts["subjects"] == 2,
            "tenant_membership_count": counts["memberships"] == 2,
            "tenant_credential_count": counts["credentials"] == 2,
            "raw_password_not_stored": raw_secret_count == 0,
            "secret_absent_from_admin_evidence": INITIAL_PASSWORD not in audit_text,
            "retry_secret_absent_from_admin_evidence": (
                "Ignored-Retry-Password!" not in audit_text
            ),
        }
        return {
            "schema_version": "mybee_w80_ca00q1c_initial_credential_postgres.v1",
            "status": "PASS" if all(checks.values()) else "FAIL",
            "checks": checks,
            "counts": counts,
            "secret_included": False,
            "zero_residue": True,
        }
    finally:
        if engine is not None:
            engine.dispose()
        _drop_schema(database_url, schema)


def _context(tenant_id: str, subject_id: str, suffix: str) -> dict[str, object]:
    return {
        "actor_tenant_id": tenant_id,
        "actor_subject_id": subject_id,
        "actor_service_id": "nex-ae-api",
        "request_id": f"q1c-{suffix}-request",
        "trace_id": f"q1c-{suffix}-trace",
    }


def _create_schema(url: str, schema: str) -> None:
    with (
        psycopg.connect(_psycopg_url(url), autocommit=True) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute("SELECT current_database(), current_user")
        if cursor.fetchone() != ("nex_oa_test", "nex_oa_user"):
            raise RuntimeError("database identity mismatch for nex_oa_test")
        cursor.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))


def _drop_schema(url: str, schema: str) -> None:
    with (
        psycopg.connect(_psycopg_url(url), autocommit=True) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
        )
        cursor.execute("SELECT to_regnamespace(%s)", (schema,))
        if cursor.fetchone() != (None,):
            raise RuntimeError(f"schema residue remains: {schema}")


def _scoped_url(url: str, schema: str) -> str:
    return (
        make_url(url)
        .update_query_dict({"options": f"-csearch_path={schema},public"})
        .render_as_string(hide_password=False)
    )


def _psycopg_url(url: str) -> str:
    return (
        make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
    )


def main() -> int:
    result = run_smoke()
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
