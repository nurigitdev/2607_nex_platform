#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "services/nex-eos", "scripts/db"):
    sys.path.insert(0, str(ROOT / relative))

import psycopg
from nex_eos.tenant_business_foundation import (
    EosTenantBusinessFoundationCoordinator,
)
from nex_eos.tenant_business_foundation_profile import (
    load_tenant_business_foundation_profile,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

SMOKE_ENV = "NEX_MYBEE_W80_CA00Q1B_FOUNDATION_SMOKE"
DATABASE_ENV = "NEX_EOS_TEST_DATABASE_URL"
TENANT_ID = "Q1B1"


def run_smoke(environ: dict[str, str] | None = None) -> dict[str, object]:
    env = dict(os.environ if environ is None else environ)
    if env.get(SMOKE_ENV) != "1":
        return {"status": "SKIPPED", "skip_reason": f"{SMOKE_ENV} is not enabled"}
    database_url = str(env.get(DATABASE_ENV) or "").strip()
    if not database_url:
        return {"status": "FAIL", "failure_code": "database_url_missing"}

    schema = f"mybee_w80_ca00q1b_{uuid.uuid4().hex}"
    _create_schema(database_url, schema)
    scoped_url = _scoped_url(database_url, schema)
    engine = None
    result: dict[str, object]
    try:
        migration = run_service_migrations(
            "nex-eos", database_url=scoped_url, profile="test"
        )
        engine = create_engine(scoped_url, pool_pre_ping=True)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        coordinator = EosTenantBusinessFoundationCoordinator(
            session_factory=factory,
            repository_root=ROOT,
            profile=load_tenant_business_foundation_profile(ROOT),
        )
        payload = _payload()
        created = coordinator.provision(
            tenant_id=TENANT_ID,
            requester_subject_id="tenant-admin-q1b1",
            payload=payload,
        )
        replay = coordinator.provision(
            tenant_id=TENANT_ID,
            requester_subject_id="tenant-admin-q1b1",
            payload=payload,
        )
        with engine.connect() as connection:
            identity = tuple(
                connection.execute(
                    text("SELECT current_database(), current_user")
                ).one()
            )
            counts = {
                table: int(
                    connection.scalar(
                        text(f"SELECT count(*) FROM {table}")
                    )
                    or 0
                )
                for table in (
                    "eos_tenant_business_foundation",
                    "eos_tenant_foundation_step",
                    "eos_legal_entity",
                    "eos_nvt_project",
                    "eos_accounting_period",
                    "eos_account",
                    "eos_company_account_policy",
                    "eos_fx_rate_policy",
                )
            }
        expected_migration_head = max(
            path.stem
            for path in (ROOT / "database/nex-eos/migrations").glob("*.sql")
        )
        checks = {
            "database_identity": identity == ("nex_eos_test", "nex_eos_user"),
            "migration_head": migration.applied[-1] == expected_migration_head,
            "foundation_migration_admitted": (
                "2562_eos_tenant_business_foundation" in migration.applied
            ),
            "foundation_ready": created["state"] == "FOUNDATION_READY",
            "exact_replay": replay["request_hash"] == created["request_hash"],
            "eight_step_receipts": counts["eos_tenant_foundation_step"] == 8,
            "single_legal_entity": counts["eos_legal_entity"] == 1,
            "single_default_nvt": counts["eos_nvt_project"] == 1,
            "single_open_period": counts["eos_accounting_period"] == 1,
            "approved_leaf_accounts": counts["eos_account"] == 88,
            "approved_account_policies": counts["eos_company_account_policy"] == 88,
            "approved_fx_policy": counts["eos_fx_rate_policy"] == 1,
        }
        result = {
            "schema_version": "mybee_w80_ca00q1b_tenant_foundation_postgres.v1",
            "status": "PASS" if all(checks.values()) else "FAIL",
            "checks": checks,
            "counts": counts,
            "profile_digest": created["profile_digest"],
            "secret_included": False,
            "zero_residue": True,
        }
    finally:
        if engine is not None:
            engine.dispose()
        _drop_schema(database_url, schema)
    return result


def _payload() -> dict[str, object]:
    profile = load_tenant_business_foundation_profile(ROOT)
    return {
        "foundation_id": _id("foundation"),
        "company_id": _id("company"),
        "company_code": "Q1B1-COMPANY",
        "company_name": "Synthetic Foundation Company",
        "functional_currency": "KRW",
        "presentation_currency": "KRW",
        "business_timezone": "Asia/Seoul",
        "tenant_code": TENANT_ID,
        "entity_code": "Q1B1",
        "effective_from": "2026-01-01",
        "initial_period": {
            "period_id": _id("period"),
            "fiscal_year": 2026,
            "period_no": 1,
            "start_date": "2026-01-01",
            "end_date": "2026-01-31",
        },
        "finance_authority_subject_id": "finance-authority-q1b1",
        "approval_proof_hash": semantic_sha256_hash_ref(
            {"tenant_id": TENANT_ID, "authority": "finance-authority-q1b1"}
        ),
        "profile_id": profile.profile_id,
        "profile_digest": profile.profile_digest,
    }


def _id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"test://w80-ca00q1b/{name}"))


def _create_schema(url: str, schema: str) -> None:
    with (
        psycopg.connect(_psycopg_url(url), autocommit=True) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute("SELECT current_database(), current_user")
        if cursor.fetchone() != ("nex_eos_test", "nex_eos_user"):
            raise RuntimeError("database identity mismatch for nex_eos_test")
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
    return make_url(url).set(drivername="postgresql").render_as_string(
        hide_password=False
    )


def main() -> int:
    result = run_smoke()
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
