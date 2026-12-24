#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "services/_shared"),
    str(ROOT / "services/nex-oa"),
    str(ROOT / "scripts/db"),
    str(ROOT / "scripts/deployment"),
]

import run_canonical_platform_installed_acceptance as installed
from nex_oa.credentials import SqlAlchemyOaCredentialRegistry
from nex_oa.memberships import SqlAlchemyOaTenantMembershipRegistry
from nex_oa.subjects import SqlAlchemyOaSubjectRegistry
from nex_oa.tenant_administration import OaTenantAdministrationService
from nex_oa.tenant_administration_repository import (
    SqlAlchemyOaTenantAdministrationRepository,
)
from nex_runtime import psycopg_database_url
from nex_runtime.demo_database import DemoDatabaseTarget, ResolvedDemoDatabaseTarget
from run_migrations import run_service_migrations

EXECUTION_ENV = "NEX_MYBEE_W80_CA00M9_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00m9_installed_administration.v1"
DEFAULT_REPORT = (
    ROOT / "reports/deployment/mybee-w80-ca00m9-installed-administration.json"
)
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00m9-installed-administration"
PLAYWRIGHT_RUNNER = (
    ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00M9InstalledAdministration.mjs"
)
TEST_DATABASES = (
    (
        "nex-oa",
        "NEX_OA_DATABASE_URL",
        "NEX_OA_TEST_DATABASE_URL",
        "nex_oa_test",
        "nex_oa_user",
    ),
    (
        "nex-ag",
        "NEX_AG_DATABASE_URL",
        "NEX_AG_TEST_DATABASE_URL",
        "nex_ag_test",
        "nex_ag_user",
    ),
    (
        "nex-ae-api",
        "NEX_AE_DATABASE_URL",
        "NEX_AE_TEST_DATABASE_URL",
        "nex_ae_test",
        "nex_ae_user",
    ),
    (
        "nex-cx",
        "NEX_CX_DATABASE_URL",
        "NEX_CX_TEST_DATABASE_URL",
        "nex_cx_test",
        "nex_cx_user",
    ),
    (
        "nex-mo",
        "NEX_MO_DATABASE_URL",
        "NEX_MO_TEST_DATABASE_URL",
        "nex_mo_test",
        "nex_mo_user",
    ),
    (
        "nex-wc",
        "NEX_WC_DATABASE_URL",
        "NEX_WC_TEST_DATABASE_URL",
        "nex_wc_test",
        "nex_wc_user",
    ),
    (
        "nex-eos",
        "NEX_EOS_DATABASE_URL",
        "NEX_EOS_TEST_DATABASE_URL",
        "nex_eos_test",
        "nex_eos_user",
    ),
    (
        "nex-wa",
        "NEX_WA_DATABASE_URL",
        "NEX_WA_TEST_DATABASE_URL",
        "nex_wa_test",
        "nex_wa_user",
    ),
)


class InstalledAdministrationJourneyError(RuntimeError):
    pass


def run_installed_administration_journey(
    environ: Mapping[str, str] | None = None,
    *,
    execute: bool = False,
    root: Path = ROOT,
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    source = _source_admission(root)
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {**source, "status": "SOURCE_ADMITTED", "executed": False}
    try:
        return {**source, **_execute(env, root=root), "executed": True}
    except Exception as exc:  # noqa: BLE001 - protected evidence records failure
        return {
            **source,
            "status": "FAIL",
            "executed": True,
            "issues": [str(exc)],
            "secret_included": False,
        }


def _source_admission(root: Path) -> dict[str, Any]:
    if not PLAYWRIGHT_RUNNER.is_file():
        raise InstalledAdministrationJourneyError(
            "installed administration Playwright runner is missing"
        )
    package = json.loads(
        (root / "apps/nex-ae-web/package.json").read_text(encoding="utf-8")
    )
    if "smoke:mybee-w80-ca00m9-installed-administration" not in package.get(
        "scripts", {}
    ):
        raise InstalledAdministrationJourneyError(
            "installed administration Playwright command is not registered"
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00M.9",
        "source_admitted": True,
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": False,
        "secret_included": False,
    }


def _execute(env: Mapping[str, str], *, root: Path) -> dict[str, Any]:
    tenant_id = f"M9{secrets.token_hex(3).upper()}"
    platform_tenant_id = "platform-home"
    platform_employee_id = "W80-M9-PLATFORM"
    tenant_admin_employee_id = "W80-M9-TENANT-ADMIN"
    user_employee_id = "W80-M9-ACCOUNTING"
    platform_password = secrets.token_urlsafe(28)
    tenant_admin_password = secrets.token_urlsafe(28)
    user_password = secrets.token_urlsafe(28)
    screenshot_dir = Path(
        env.get("NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR") or SCREENSHOT_DIR
    )
    screenshot_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    for existing in screenshot_dir.glob("*.png"):
        existing.unlink()
    runtime_env, isolation = _prepare_test_database_isolation(env)
    runtime_env.update(
        {
            "NEX_AE_WEB_TENANT_ID": platform_tenant_id,
            "NEX_CANONICAL_PLATFORM_SEMANTIC_CALIBRATION_POLICIES_JSON": "[]",
            "NEX_DIAGNOSTIC_EVIDENCE_MODE": "LIVE_JOURNEY",
            "NEX_DIAGNOSTIC_EVIDENCE_SESSION_ID": (
                "mybee-w80-ca00m9-"
                + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                + "-"
                + secrets.token_hex(4)
            ),
            "NEX_DIAGNOSTIC_EVIDENCE_INCLUDE_RAW": "true",
            "NEX_DIAGNOSTIC_EVIDENCE_RETENTION_DAYS": "7",
        }
    )
    browser_env = {
        **runtime_env,
        "NEX_MYBEE_W80_CA00M9_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00M9_BROWSER_HOST_RESOLVER_RULES": env.get(
            "NEX_MYBEE_W80_CA00M9_BROWSER_HOST_RESOLVER_RULES",
            "MAP ae.nex-staging.test 127.0.0.1",
        ),
        "NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR": str(screenshot_dir),
        "NEX_MYBEE_W80_CA00M9_TENANT_ID": tenant_id,
        "NEX_MYBEE_W80_CA00M9_PLATFORM_EMPLOYEE_ID": platform_employee_id,
        "NEX_MYBEE_W80_CA00M9_PLATFORM_PASSWORD": platform_password,
        "NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_EMPLOYEE_ID": tenant_admin_employee_id,
        "NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_PASSWORD": tenant_admin_password,
        "NEX_MYBEE_W80_CA00M9_USER_EMPLOYEE_ID": user_employee_id,
        "NEX_MYBEE_W80_CA00M9_USER_PASSWORD": user_password,
        "NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE": env.get(
            "NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE", "/usr/bin/google-chrome"
        ),
    }
    state: dict[str, Any] = {}

    def live_hook(**values: Any) -> Mapping[str, Any]:
        installed_runtime_env = values["runtime_env"]
        urls = dict(values["urls"])
        _seed_platform_administrator(
            urls["nex-oa"],
            tenant_id=platform_tenant_id,
            subject_id=platform_employee_id,
            employee_id=platform_employee_id,
            password=platform_password,
        )
        platform = _run_playwright(browser_env, phase="platform")
        _require_browser_pass(platform, "platform")
        if not all(
            (
                platform["result"].get("creation_status") in (200, 201),
                platform["result"].get("replay_status") in (200, 201),
                platform["result"].get("replay_same_tenant") is True,
                platform["result"].get("platform_control_visible") is True,
            )
        ):
            raise InstalledAdministrationJourneyError(
                "Platform administration browser invariants failed"
            )
        _seed_existing_subject_credential(
            urls["nex-oa"],
            tenant_id=tenant_id,
            subject_id=tenant_admin_employee_id,
            employee_id=tenant_admin_employee_id,
            password=tenant_admin_password,
            display_name="Installed Tenant Administrator",
        )

        installed_runtime_env["NEX_AE_WEB_TENANT_ID"] = tenant_id
        browser_env["NEX_AE_WEB_TENANT_ID"] = tenant_id
        installed._compose(
            installed_runtime_env,
            root=root,
            arguments=(
                "up",
                "-d",
                "--force-recreate",
                "--wait",
                "--wait-timeout",
                "120",
                "nex-ae-web",
            ),
        )
        tenant = _run_playwright(browser_env, phase="tenant")
        _require_browser_pass(tenant, "tenant")
        if not all(
            (
                tenant["result"].get("user_creation_status") in (200, 201),
                tenant["result"].get("group_member_status") in (200, 201),
                tenant["result"].get("group_role_status") in (200, 201),
                tenant["result"].get("platform_menu_hidden") is True,
                tenant["result"].get("platform_direct_route_denied") is True,
                tenant["result"].get("cross_tenant_status") == 403,
                tenant["result"].get("private_provider_detail_hidden") is True,
            )
        ):
            raise InstalledAdministrationJourneyError(
                "Tenant administration browser invariants failed"
            )
        _seed_existing_subject_credential(
            urls["nex-oa"],
            tenant_id=tenant_id,
            subject_id=user_employee_id,
            employee_id=user_employee_id,
            password=user_password,
            display_name="Installed Accounting Approver",
        )
        ordinary = _run_playwright(browser_env, phase="ordinary")
        _require_browser_pass(ordinary, "ordinary")
        suspend = _run_playwright(browser_env, phase="suspend")
        _require_browser_pass(suspend, "suspend")
        denied = _run_playwright(browser_env, phase="denied")
        _require_browser_pass(denied, "denied")
        database = _database_evidence(
            urls["nex-oa"], tenant_id=tenant_id, user_id=user_employee_id
        )
        if not all(database["checks"].values()):
            raise InstalledAdministrationJourneyError(
                "installed administration database invariants failed"
            )
        state.update(tenant_id=tenant_id, database=database)
        return {
            "status": "PASS",
            "actual_test_postgres": True,
            "actual_playwright": True,
            "platform": platform,
            "tenant": tenant,
            "ordinary": ordinary,
            "suspension": suspend,
            "denied": denied,
            "database": database,
            "provider_contacted": False,
            "secret_included": False,
        }

    def post_restart_hook(**values: Any) -> Mapping[str, Any]:
        urls = dict(values["urls"])
        recovered = _run_playwright(browser_env, phase="post-restart")
        _require_browser_pass(recovered, "post-restart")
        database = _database_evidence(
            urls["nex-oa"], tenant_id=tenant_id, user_id=user_employee_id
        )
        checks = {
            "tenant_persisted": database["checks"]["tenant_active"],
            "authority_persisted": database["checks"][
                "profile_and_group_authority_present"
            ],
            "suspension_persisted": database["checks"]["user_suspended"],
            "audit_persisted": database["checks"]["auth_audit_present"],
            "browser_authority_restored": recovered["result"].get("authority_restored")
            is True,
            "browser_audit_restored": recovered["result"].get("audit_restored") is True,
        }
        if not all(checks.values()):
            raise InstalledAdministrationJourneyError(
                "post-restart administration invariants failed"
            )
        return {
            "status": "PASS",
            "actual_playwright": True,
            "checks": checks,
            "browser": recovered,
            "database": database,
            "secret_included": False,
        }

    execution_error: Exception | None = None
    result: dict[str, Any] | None = None
    try:
        result = dict(
            installed.execute_canonical_platform_acceptance(
                runtime_env,
                root=root,
                image_report_path=installed.DEFAULT_IMAGE_REPORT,
                ae_image_report_path=installed.DEFAULT_AE_IMAGE_REPORT,
                additional_services=("nex-ag", "nex-cx", "nex-mo", "nex-ae-web"),
                live_hook=live_hook,
                restart_services=(
                    "nex-oa",
                    "nex-ae-api",
                    "nex-ag",
                    "nex-ae-web",
                    *installed.CURRENT_DOMAIN_PROCESSES,
                ),
                post_restart_hook=post_restart_hook,
                database_targets=isolation["targets"],
                database_profile="test",
            )
        )
    except Exception as exc:  # noqa: BLE001 - cleanup must run
        execution_error = exc
    finally:
        cleanup = _drop_isolated_schemas(isolation["handles"])
    if execution_error is not None:
        raise InstalledAdministrationJourneyError(
            f"{execution_error}; zero_residue={cleanup['zero_residue']}"
        ) from execution_error
    if result is None or not cleanup["zero_residue"]:
        raise InstalledAdministrationJourneyError(
            "installed administration cleanup failed"
        )
    result.update(
        actual_test_postgres=True,
        actual_playwright=True,
        database_isolation={**isolation["evidence"], "cleanup": cleanup},
        zero_residue=True,
        screenshot_directory=str(screenshot_dir.relative_to(root)),
        screenshot_count=len(tuple(screenshot_dir.glob("*.png"))),
        provider_contacted=False,
        secret_included=False,
    )
    installed._assert_redacted(
        result, {platform_password, tenant_admin_password, user_password}
    )
    return result


def _prepare_test_database_isolation(
    env: Mapping[str, str],
    *,
    schema_prefix: str = "w80_ca00m9",
    evidence_schema_version: str = "mybee_w80_ca00m9_test_database_set.v1",
    test_databases: Sequence[tuple[str, str, str, str, str]] = TEST_DATABASES,
) -> tuple[dict[str, str], dict[str, Any]]:
    if not schema_prefix.replace("_", "").isalnum():
        raise InstalledAdministrationJourneyError(
            "test database schema prefix is invalid"
        )
    runtime_env = dict(env)
    suffix = secrets.token_hex(6)
    handles: list[dict[str, str]] = []
    targets: list[ResolvedDemoDatabaseTarget] = []
    migrations: list[dict[str, Any]] = []
    try:
        for (
            service_id,
            runtime_name,
            test_name,
            expected_database,
            expected_user,
        ) in test_databases:
            database_url = str(env.get(test_name) or "").strip()
            if not database_url:
                raise InstalledAdministrationJourneyError(f"missing {test_name}")
            parsed = make_url(database_url)
            if parsed.database != expected_database or parsed.username != expected_user:
                raise InstalledAdministrationJourneyError(
                    f"{service_id} test database identity configuration drifted"
                )
            schema_name = (
                f"{schema_prefix}_{service_id.replace('-', '_')}_{suffix}"
            )
            with psycopg.connect(
                psycopg_database_url(database_url), autocommit=True
            ) as connection:
                if connection.execute(
                    "SELECT current_database(), current_user"
                ).fetchone() != (expected_database, expected_user):
                    raise InstalledAdministrationJourneyError(
                        f"{service_id} test database identity drifted"
                    )
                connection.execute(
                    sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
                )
                handles.append({"database_url": database_url, "schema_name": schema_name})
                connection.execute(
                    sql.SQL(
                        "CREATE TABLE {}.schema_migrations (version TEXT PRIMARY KEY, description TEXT NOT NULL, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
                    ).format(sql.Identifier(schema_name))
                )
            scoped_url = (
                make_url(database_url)
                .update_query_dict({"options": f"-csearch_path={schema_name},public"})
                .render_as_string(hide_password=False)
            )
            migration = run_service_migrations(
                service_id, database_url=scoped_url, profile="test"
            )
            if migration.skipped or migration.applied != migration.planned:
                raise InstalledAdministrationJourneyError(
                    f"{service_id} isolated migration inventory was not fresh"
                )
            runtime_env[runtime_name] = scoped_url
            target = DemoDatabaseTarget(
                service_id, runtime_name, expected_database, expected_user
            )
            targets.append(
                ResolvedDemoDatabaseTarget(
                    target=target,
                    database_url=scoped_url,
                    drivername=parsed.drivername,
                    host=str(parsed.host),
                    port=parsed.port or 5432,
                )
            )
            migrations.append(
                {"service_id": service_id, "migration_count": len(migration.applied)}
            )
    except Exception:
        _drop_isolated_schemas(handles)
        raise
    return runtime_env, {
        "targets": tuple(targets),
        "handles": tuple(handles),
        "evidence": {
            "schema_version": evidence_schema_version,
            "profile": "test",
            "database_count": len(targets),
            "migration_count": sum(item["migration_count"] for item in migrations),
            "migrations": migrations,
        },
    }


def _drop_isolated_schemas(handles: Sequence[Mapping[str, str]]) -> dict[str, Any]:
    residue: list[str] = []
    for handle in reversed(tuple(handles)):
        with psycopg.connect(
            psycopg_database_url(handle["database_url"]), autocommit=True
        ) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(handle["schema_name"])
                )
            )
            if (
                connection.execute(
                    "SELECT to_regnamespace(%s)", (handle["schema_name"],)
                ).fetchone()[0]
                is not None
            ):
                residue.append(handle["schema_name"])
    return {"zero_residue": not residue, "residue_count": len(residue)}


def _seed_platform_administrator(
    database_url: str,
    *,
    tenant_id: str,
    subject_id: str,
    employee_id: str,
    password: str,
) -> None:
    engine = create_engine(database_url, poolclass=NullPool)
    try:
        factory = sessionmaker(engine, expire_on_commit=False)
        subjects = SqlAlchemyOaSubjectRegistry(factory)
        memberships = SqlAlchemyOaTenantMembershipRegistry(
            factory, subject_registry=subjects
        )
        credentials = SqlAlchemyOaCredentialRegistry(factory, subject_registry=subjects)
        credentials.ensure_credential(
            {
                "tenant_id": tenant_id,
                "tenant_display_name": "Platform Administration Home",
                "employee_id": employee_id,
                "subject_id": subject_id,
                "subject_display_name": "Installed Platform Administrator",
                "password": password,
                "credential_metadata": {"source": "w80-ca00m9-installed-acceptance"},
            }
        )
        memberships.ensure_membership(
            {
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "roles": ["employee"],
                "scopes": ["workspace:use"],
                "membership_metadata": {"source": "w80-ca00m9-installed-acceptance"},
            }
        )
        service = OaTenantAdministrationService(
            SqlAlchemyOaTenantAdministrationRepository(factory)
        )
        service.bootstrap_platform_admin(
            {
                "command_id": "w80-ca00m9-platform-bootstrap",
                "subject_tenant_id": tenant_id,
                "subject_id": subject_id,
            },
            context={
                "actor_service_id": "nex-platform-installer",
                "actor_tenant_id": tenant_id,
                "actor_subject_id": subject_id,
                "request_id": "w80-ca00m9-platform-bootstrap",
                "trace_id": "9a" * 16,
                "bootstrap_authorized": True,
            },
        )
    finally:
        engine.dispose()


def _seed_existing_subject_credential(
    database_url: str,
    *,
    tenant_id: str,
    subject_id: str,
    employee_id: str,
    password: str,
    display_name: str,
) -> None:
    engine = create_engine(database_url, poolclass=NullPool)
    try:
        factory = sessionmaker(engine, expire_on_commit=False)
        subjects = SqlAlchemyOaSubjectRegistry(factory)
        SqlAlchemyOaCredentialRegistry(
            factory, subject_registry=subjects
        ).ensure_credential(
            {
                "tenant_id": tenant_id,
                "employee_id": employee_id,
                "subject_id": subject_id,
                "subject_display_name": display_name,
                "password": password,
                "credential_metadata": {"source": "w80-ca00m9-invitation-activation"},
            }
        )
    finally:
        engine.dispose()


def _run_playwright(env: Mapping[str, str], *, phase: str) -> dict[str, Any]:
    completed = subprocess.run(
        ("node", str(PLAYWRIGHT_RUNNER)),
        cwd=ROOT / "apps/nex-ae-web",
        env={**env, "NEX_MYBEE_W80_CA00M9_PHASE": phase},
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise InstalledAdministrationJourneyError(
            f"{phase} Playwright output is invalid"
        ) from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        raise InstalledAdministrationJourneyError(
            f"{phase} Playwright failed: {result.get('failure_code', 'unknown')}"
        )
    return result


def _require_browser_pass(result: Mapping[str, Any], phase: str) -> None:
    if result.get("status") != "PASS" or result.get("phase") != phase:
        raise InstalledAdministrationJourneyError(f"{phase} browser receipt is invalid")


def _database_evidence(
    database_url: str, *, tenant_id: str, user_id: str
) -> dict[str, Any]:
    engine = create_engine(database_url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            values = {
                "tenant_active": connection.execute(
                    text(
                        "SELECT count(*) FROM oa_tenants WHERE tenant_id=:tenant AND lifecycle_state='ACTIVE'"
                    ),
                    {"tenant": tenant_id},
                ).scalar_one()
                == 1,
                "user_suspended": connection.execute(
                    text(
                        "SELECT count(*) FROM oa_subjects WHERE tenant_id=:tenant AND subject_id=:subject AND status='DISABLED'"
                    ),
                    {"tenant": tenant_id, "subject": user_id},
                ).scalar_one()
                == 1,
                "sessions_revoked": connection.execute(
                    text(
                        "SELECT count(*) FROM oa_user_sessions WHERE tenant_id=:tenant AND subject_id=:subject AND status='ACTIVE'"
                    ),
                    {"tenant": tenant_id, "subject": user_id},
                ).scalar_one()
                == 0,
                "profile_and_group_authority_present": connection.execute(
                    text(
                        "SELECT (SELECT count(*) FROM oa_tenant_memberships WHERE tenant_id=:tenant AND subject_id=:subject AND scopes::text LIKE '%finance:journal:approve%') + "
                        "(SELECT count(*) FROM oa_group_members WHERE tenant_id=:tenant AND subject_id=:subject AND status='ACTIVE') + "
                        "(SELECT count(*) FROM oa_group_roles WHERE tenant_id=:tenant AND status='ACTIVE')"
                    ),
                    {"tenant": tenant_id, "subject": user_id},
                ).scalar_one()
                >= 3,
                "auth_audit_present": connection.execute(
                    text("SELECT count(*) FROM oa_auth_events WHERE tenant_id=:tenant"),
                    {"tenant": tenant_id},
                ).scalar_one()
                >= 4,
                "authorization_audit_present": connection.execute(
                    text(
                        "SELECT count(*) FROM oa_authz_events WHERE tenant_id=:tenant"
                    ),
                    {"tenant": tenant_id},
                ).scalar_one()
                >= 4,
            }
        return {
            "schema_version": "mybee_w80_ca00m9_database_evidence.v1",
            "checks": values,
        }
    finally:
        engine.dispose()


def _write_report(path: Path, result: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(dict(result), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def summary_line(result: Mapping[str, Any]) -> str:
    return (
        "mybee_w80_ca00m9_installed_administration="
        f"{str(result.get('status', 'FAIL')).lower()} "
        f"postgres={str(bool(result.get('actual_test_postgres'))).lower()} "
        f"playwright={str(bool(result.get('actual_playwright'))).lower()} "
        f"screens={result.get('screenshot_count', 0)} "
        f"zero_residue={str(bool(result.get('zero_residue'))).lower()}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    result = run_installed_administration_journey(execute=args.execute)
    _write_report(args.report, result)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True)
    )
    return 0 if result.get("status") in {"PASS", "SOURCE_ADMITTED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
