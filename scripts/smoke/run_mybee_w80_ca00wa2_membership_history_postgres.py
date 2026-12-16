#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))
sys.path.insert(0, str(ROOT / "services/nex-eos"))

from nex_eos import (
    NvtProjectInput,
    ProjectInput,
    ProjectMembershipInput,
    SqlAlchemyEosProjectMembershipRepository,
    SqlAlchemyEosProjectRepository,
)
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

SCHEMA_VERSION = "nex.mybee.w80.ca00wa2.membership-history-postgres.v1"
MIGRATION = "2577_eos_project_membership_history"


def run_smoke(database_url: str) -> dict[str, Any]:
    dsn = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    with (
        psycopg.connect(dsn, autocommit=True) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "SELECT EXISTS (SELECT 1 FROM schema_migrations WHERE version = %s)",
            (MIGRATION,),
        )
        migration_applied = bool(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM eos_project_member")
        membership_count = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM eos_project_membership_history")
        history_count = int(cursor.fetchone()[0])
        cursor.execute(
            """
                SELECT count(*)
                FROM eos_project_member AS member
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM eos_project_membership_history AS history
                    WHERE history.tenant_id = member.tenant_id
                      AND history.project_membership_id = member.project_membership_id
                )
                """
        )
        missing_baseline_count = int(cursor.fetchone()[0])
        cursor.execute(
            """
                SELECT count(*)
                FROM eos_project_membership_history
                WHERE source_event_hash !~ '^sha256:[0-9a-f]{64}$'
                   OR history_origin NOT IN ('LIVE', 'BACKFILL')
                """
        )
        invalid_history_count = int(cursor.fetchone()[0])
        cursor.execute(
            """
                SELECT EXISTS (
                    SELECT 1
                    FROM pg_trigger
                    WHERE tgname = 'trg_eos_project_membership_history_immutable'
                      AND NOT tgisinternal
                )
                """
        )
        immutable_trigger_installed = bool(cursor.fetchone()[0])

    immutable_probe = False
    zero_residue = False
    engine = create_engine(database_url)
    connection = engine.connect()
    transaction = connection.begin()
    try:
        sessions = sessionmaker(
            bind=connection, autoflush=False, expire_on_commit=False
        )
        projects = SqlAlchemyEosProjectRepository(sessions)
        memberships = SqlAlchemyEosProjectMembershipRepository(sessions)
        projects.create_nvt_project(
            NvtProjectInput(
                "w80-ca00wa2-smoke",
                "ca00a200-0000-4000-8000-000000000001",
                "NVT-WA2-SMOKE",
                "W80 CA00WA2 smoke",
            )
        )
        projects.create_project(
            ProjectInput(
                "w80-ca00wa2-smoke",
                "ca00a200-0000-4000-8000-000000000002",
                "WA2TD260001",
                "W80 CA00WA2 history smoke",
                nvt_project_id="ca00a200-0000-4000-8000-000000000001",
            )
        )
        memberships.add_membership(
            ProjectMembershipInput(
                "w80-ca00wa2-smoke",
                "ca00a200-0000-4000-8000-000000000003",
                "ca00a200-0000-4000-8000-000000000002",
                "history-owner",
                "OWNER",
                "history-owner",
            )
        )
        try:
            connection.execute(
                text(
                    """
                    UPDATE eos_project_membership_history
                    SET recorded_at = recorded_at
                    WHERE tenant_id = 'w80-ca00wa2-smoke'
                    """
                )
            )
        except DBAPIError as exc:
            immutable_probe = getattr(exc.orig, "sqlstate", None) == "55000"
    finally:
        transaction.rollback()
        connection.close()
        engine.dispose()

    with (
        psycopg.connect(dsn, autocommit=True) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute(
            """
                SELECT
                    (SELECT count(*) FROM eos_project
                     WHERE tenant_id = 'w80-ca00wa2-smoke')
                  + (SELECT count(*) FROM eos_project_member
                     WHERE tenant_id = 'w80-ca00wa2-smoke')
                  + (SELECT count(*) FROM eos_project_membership_history
                     WHERE tenant_id = 'w80-ca00wa2-smoke')
                """
        )
        zero_residue = int(cursor.fetchone()[0]) == 0

    checks = {
        "migration_applied": migration_applied,
        "all_current_memberships_have_history": missing_baseline_count == 0,
        "history_contract_valid": invalid_history_count == 0,
        "immutable_trigger_installed": immutable_trigger_installed,
        "immutable_update_rejected": immutable_probe,
        "runtime_probe_zero_residue": zero_residue,
    }
    issues = sorted(name for name, passed in checks.items() if not passed)
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00W-A.2",
        "status": "PASS" if not issues else "FAIL",
        "checks": checks,
        "issues": issues,
        "counts": {
            "current_memberships": membership_count,
            "history_events": history_count,
            "missing_baselines": missing_baseline_count,
            "invalid_history": invalid_history_count,
        },
        "migration": MIGRATION,
    }


def summary_line(result: Mapping[str, Any]) -> str:
    return (
        "mybee_w80_ca00wa2_membership_history_postgres="
        f"{str(result['status']).lower()} "
        f"memberships={result['counts']['current_memberships']} "
        f"history={result['counts']['history_events']} "
        f"missing={result['counts']['missing_baselines']} "
        f"issues={len(result['issues'])}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--database-url",
        default=os.environ.get("NEX_EOS_TEST_DATABASE_URL", ""),
    )
    parser.add_argument("--output")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    if not args.database_url:
        parser.error("--database-url or NEX_EOS_TEST_DATABASE_URL is required")
    result = run_smoke(args.database_url)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2, sort_keys=True)
            handle.write("\n")
    if args.summary:
        print(summary_line(result))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
