#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))
sys.path.insert(0, str(ROOT / "scripts/db"))

import psycopg
from check_coverage_thresholds import evaluate_thresholds, load_totals
from nex_runtime import psycopg_database_url
from nex_runtime.postgres_targets import resolve_postgres_test_targets
from psycopg import sql
from run_migrations import load_migrations

# This is an incomplete installed-acceptance boundary, not an installed PASS runner.
OPEN_PRODUCT_BOUNDARIES = (
    "EOS_WC_TERMINAL_APPROVAL_TO_HR_DURABLE_EFFECT_DELIVERY",
    "EOS_WORKFORCE_ROSTER_AND_FRESH_OA_AUTHORITY_COMPOSITION",
    "MANAGER_ROSTER_BOUND_REVIEW_AND_HR_CLOSE_REOPEN_COMMANDS",
    "LEASE_SAFE_CONCURRENT_EFFECT_AND_CAPACITY_CONSERVATION",
)
PENDING_INSTALLED_GATES = (
    "SIGNED_CANONICAL_COMPOSE_OCI_ACCEPTANCE",
    "PUBLIC_FACADE_ELECTRONIC_APPROVAL_TO_CLOSED_CAPACITY_E2E",
    "PLAYWRIGHT_NUMBERED_SCREEN_EVIDENCE",
    "OWNER_PROCESS_RESTART_AND_ACK_LOSS",
    "TENANT_AND_ORGANIZATION_AUTHORITY_ISOLATION",
    "REPOSITORY_FULL_GATE",
)


def collect_database_inventory(environ):
    target = resolve_postgres_test_targets(environ, service_ids=("nex-hr",))[0]
    expected = [item.version for item in load_migrations("nex-hr")]
    with psycopg.connect(psycopg_database_url(target.database_url)) as connection:
        identity = connection.execute(
            "SELECT current_database(),current_user,rolsuper,rolcreatedb,rolcreaterole "
            "FROM pg_roles WHERE rolname=current_user"
        ).fetchone()
        if identity[:2] != ("nex_hr_test", "nex_hr_user"):
            raise ValueError("HR_DATABASE_IDENTITY_MISMATCH")
        applied = [
            row[0]
            for row in connection.execute(
                "SELECT version FROM public.schema_migrations ORDER BY version"
            )
        ]
        indexes = [
            dict(zip(("table", "index", "definition"), row, strict=True))
            for row in connection.execute(
                "SELECT tablename,indexname,indexdef FROM pg_indexes "
                "WHERE schemaname='public' AND tablename LIKE 'hr_%' "
                "ORDER BY tablename,indexname"
            )
        ]
        triggers = [
            dict(zip(("table", "trigger", "enabled"), row, strict=True))
            for row in connection.execute(
                "SELECT c.relname,t.tgname,t.tgenabled FROM pg_trigger t "
                "JOIN pg_class c ON c.oid=t.tgrelid "
                "JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='public' AND NOT t.tgisinternal "
                "AND c.relname LIKE 'hr_%' ORDER BY c.relname,t.tgname"
            )
        ]
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='public' "
                "AND tablename LIKE 'hr_%' ORDER BY tablename"
            )
        ]
        counts = {
            table: connection.execute(
                sql.SQL("SELECT count(*) FROM public.{}").format(sql.Identifier(table))
            ).fetchone()[0]
            for table in tables
        }
        residual_schemas = [
            row[0]
            for row in connection.execute(
                "SELECT schema_name FROM information_schema.schemata "
                "WHERE schema_name LIKE 'w80_za9_%' ORDER BY schema_name"
            )
        ]
    return {
        "database": identity[0],
        "role": identity[1],
        "role_attributes": {
            "superuser": identity[2],
            "createdb": identity[3],
            "createrole": identity[4],
        },
        "minimum_privilege_admitted": not any(identity[2:]),
        "expected_migrations": expected,
        "applied_migrations": applied,
        "missing_migrations": sorted(set(expected) - set(applied)),
        "indexes": indexes,
        "triggers": triggers,
        "row_counts": counts,
        "temporary_schema_residue": residual_schemas,
    }


def component_evidence(junit_path):
    suites = ElementTree.parse(junit_path).getroot()
    cases = list(suites.iter("testcase"))
    failures = sum(
        case.find("failure") is not None or case.find("error") is not None
        for case in cases
    )
    skipped = sum(case.find("skipped") is not None for case in cases)
    return {
        "level": "POSTGRES_COMPONENT_NOT_INSTALLED_E2E",
        "tests": len(cases),
        "failures": failures,
        "skipped": skipped,
        "passed": len(cases) >= 6 and failures == 0 and skipped == 0,
    }


def build_report(database, component, coverage):
    issues = []
    if database["missing_migrations"]:
        issues.append("HR_MIGRATIONS_INCOMPLETE")
    if database["temporary_schema_residue"]:
        issues.append("TEMPORARY_SCHEMA_RESIDUE")
    if not component["passed"]:
        issues.append("POSTGRES_COMPONENT_EVIDENCE_INCOMPLETE")
    if not database["minimum_privilege_admitted"]:
        issues.append("RUNTIME_ROLE_IS_PRIVILEGED")
    if coverage["failures"]:
        issues.append("HR_OWNER_COVERAGE_BELOW_UNCHANGED_THRESHOLDS")
    return {
        "schema_version": "mybee.w80.ca00za9.preflight.v1",
        "slice_id": "W80-CA00Z-A.9",
        "recorded_at": datetime.now(UTC).isoformat(),
        "status": "FAIL"
        if any(issue != "RUNTIME_ROLE_IS_PRIVILEGED" for issue in issues)
        else "BLOCKED",
        "stage_b_entry": "BLOCK",
        "installed_acceptance_passed": False,
        "database": database,
        "component_evidence": component,
        "owner_coverage": coverage,
        "issues": issues,
        "open_product_boundaries": list(OPEN_PRODUCT_BOUNDARIES),
        "pending_installed_gates": list(PENDING_INSTALLED_GATES),
        "scope_note": "A component PASS cannot replace product authority, delivery, or installed E2E receipts.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Read-only NeX-HR A.9 preflight; does not authorize Stage B."
    )
    parser.add_argument("--junit", type=Path, required=True)
    parser.add_argument("--coverage", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    report = build_report(
        collect_database_inventory(os.environ),
        component_evidence(args.junit),
        evaluate_thresholds(load_totals(args.coverage), 95, 94),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(
        f"hr_a9_preflight={report['status'].lower()} stage_b=block "
        f"migrations={len(report['database']['applied_migrations'])} "
        f"component_tests={report['component_evidence']['tests']} "
        f"open_product_boundaries={len(OPEN_PRODUCT_BOUNDARIES)}"
    )
    return 1 if report["status"] == "FAIL" else 2


if __name__ == "__main__":
    raise SystemExit(main())
