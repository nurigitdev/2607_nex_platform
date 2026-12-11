#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))

from nex_runtime import psycopg_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00S8_PROTECTED_CLOSURE"
SCHEMA_VERSION = "mybee_w80_ca00s8_protected_closure.v1"
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00s8-protected-closure.json"
SCREENSHOT_DIRECTORY = ROOT / "reports/mybee/w80-ca00s7-budget"

MIGRATION_HEAD_FLOORS = {
    "nex-ae-api": "2520_ae_spend_evidence_review_resume",
    "nex-eos": "2571_eos_budget_authority_immutability",
    "nex-wc": "1008_wc_accounting_approval_role_pool_claim",
    "nex-oa": "2560_oa_administrative_session_authority",
}


def expected_migration_heads(root: Path = ROOT) -> dict[str, str]:
    heads: dict[str, str] = {}
    for service in MIGRATION_HEAD_FLOORS:
        migrations = sorted((root / "database" / service / "migrations").glob("*.sql"))
        if not migrations:
            raise ProtectedClosureError(f"{service} migration inventory is empty")
        heads[service] = migrations[-1].stem
    return heads

OPERATION_SCOPES = {
    "FINANCE.BUDGET_BOOK.CREATE": "finance:budget:approve",
    "FINANCE.BUDGET_BOOK.REVISE": "finance:budget:approve",
    "FINANCE.BUDGET_BOOK.GET": "finance:budget:read",
    "FINANCE.BUDGET_REQUEST.CREATE": "finance:budget:request",
    "FINANCE.BUDGET_REQUEST.LIST": "finance:budget:read",
    "FINANCE.BUDGET_REQUEST.REVISE": "finance:budget:request",
    "FINANCE.BUDGET_REQUEST.SUBMIT": "finance:budget:submit",
    "FINANCE.BUDGET_REQUEST.APPROVAL.START": "finance:budget:submit",
    "FINANCE.BUDGET_REQUEST.ACTIVATE": "finance:budget:approve",
    "FINANCE.BUDGET.COMMIT": "finance:budget:approve",
    "FINANCE.BUDGET.GET": "finance:budget:read",
    "FINANCE.BUDGET_COMMITMENT.RESERVE": "finance:budget:control",
    "FINANCE.BUDGET_COMMITMENT.COMMIT": "finance:budget:control",
    "FINANCE.BUDGET_COMMITMENT.CONSUME": "finance:budget:control",
    "FINANCE.BUDGET_COMMITMENT.RELEASE": "finance:budget:control",
    "FINANCE.BUDGET_COMMITMENT.EXPIRE": "finance:budget:control",
    "FINANCE.BUDGET_COMMITMENT.GET": "finance:budget:read",
}

RELEASE_FILES = (
    "contracts/openapi/nex-eos.openapi.yaml",
    "database/nex-eos/migrations/2567_eos_annual_budget_book.sql",
    "database/nex-eos/migrations/2568_eos_budget_request_revision.sql",
    "database/nex-eos/migrations/2569_eos_budget_commitment.sql",
    "database/nex-eos/migrations/2570_eos_budget_execution_projection.sql",
    "database/nex-eos/migrations/2571_eos_budget_authority_immutability.sql",
    "services/nex-eos/nex_eos/budget_books.py",
    "services/nex-eos/nex_eos/budget_requests.py",
    "services/nex-eos/nex_eos/budget_request_approvals.py",
    "services/nex-eos/nex_eos/budget_commitments.py",
    "services/nex-eos/nex_eos/budget_execution.py",
    "services/nex-ae-api/nex_ae_api/project_budget_facade.py",
    "apps/nex-ae-web/src/features/projects/ProjectBudgetPage.tsx",
)

REGRESSION_MARKERS = {
    "tests/test_nex_eos_mybee_w80_ca00s2_budget_book.py": (
        "test_budget_book_create_replay_and_effective_policy_revision",
        "test_budget_book_denied_authority_and_operation_mismatch_have_zero_mutation",
    ),
    "tests/test_nex_eos_mybee_w80_ca00s3_budget_request.py": (
        "test_budget_request_create_revise_submit_replay_and_restart",
        "test_budget_request_owner_stale_and_authority_guards",
    ),
    "tests/test_nex_eos_mybee_w80_ca00s4_budget_approval.py": (
        "test_request_approval_binds_exact_revision_and_projects_wc",
        "test_finalizer_rejects_sod_stale_and_cross_tenant",
    ),
    "tests/test_nex_eos_mybee_w80_ca00s5_budget_commitment.py": (
        "test_reserve_commit_partial_and_full_consumption_with_replay",
        "test_capacity_identity_and_state_guards_fail_closed",
    ),
    "tests/test_nex_eos_mybee_w80_ca00s6_budget_execution.py": (
        "test_atomic_consumption_and_rebuild_are_deterministic",
        "test_posting_rejects_commitment_cas_loss_after_validation",
    ),
    "tests/test_ae_mybee_w80_ca00s7_project_budget_facade.py": (
        "test_create_derives_subject_book_and_identifiers_from_authority",
        "test_revise_and_submit_use_current_authoritative_revision",
    ),
}

FOCUSED_TESTS = (
    "tests/test_nex_eos_mybee_w80_ca00s1_contract.py",
    "tests/test_nex_eos_mybee_w80_ca00s2_budget_book.py",
    "tests/test_nex_eos_mybee_w80_ca00s3_budget_request.py",
    "tests/test_nex_eos_mybee_w80_ca00s4_budget_approval.py",
    "tests/test_nex_eos_mybee_w80_ca00s5_budget_commitment.py",
    "tests/test_nex_eos_mybee_w80_ca00s6_budget_execution.py",
    "tests/test_ae_mybee_w80_ca00s7_project_budget_facade.py",
)

POSTGRES_TESTS = (
    "tests/test_nex_eos_mybee_w80_ca00s4_budget_approval_pg.py",
    "tests/test_nex_eos_mybee_w80_ca00s5_budget_commitment_pg.py",
    "tests/test_nex_eos_mybee_w80_ca00s6_budget_execution_pg.py",
)

DATABASE_ENVS = {
    "nex-ae-api": "NEX_AE_TEST_DATABASE_URL",
    "nex-eos": "NEX_EOS_TEST_DATABASE_URL",
    "nex-wc": "NEX_WC_TEST_DATABASE_URL",
    "nex-oa": "NEX_OA_TEST_DATABASE_URL",
}


class ProtectedClosureError(RuntimeError):
    pass


def run_protected_closure(
    environ: Mapping[str, str] | None = None,
    *,
    execute: bool = False,
    root: Path = ROOT,
    command_runner: Callable[[Sequence[str], Mapping[str, str], Path], None] | None = None,
    residue_reader: Callable[[str], Sequence[str]] | None = None,
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    admitted = _source_admission(root)
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {**admitted, "status": "SOURCE_ADMITTED", "executed": False}

    missing_env = sorted(name for name in DATABASE_ENVS.values() if not env.get(name))
    if missing_env:
        raise ProtectedClosureError(
            "protected database configuration is missing: " + ",".join(missing_env)
        )

    run_command = command_runner or _run_command
    read_residue = residue_reader or _read_schema_residue
    protected_env = {
        **env,
        "NEX_EOS_W80_CA00S4_POSTGRES_SMOKE": "1",
        "NEX_EOS_W80_CA00S5_POSTGRES_SMOKE": "1",
        "NEX_EOS_W80_CA00S6_POSTGRES_SMOKE": "1",
    }
    commands = (
        (str(root / ".venv/bin/pytest"), "-q", *FOCUSED_TESTS),
        (str(root / ".venv/bin/pytest"), "-q", *POSTGRES_TESTS),
        ("npm", "run", "smoke:mybee-w80-ca00s7-budget-playwright"),
    )
    command_roots = (root, root, root / "apps/nex-ae-web")
    for command, cwd in zip(commands, command_roots, strict=True):
        run_command(command, protected_env, cwd)

    screen_manifest = _build_screen_manifest(SCREENSHOT_DIRECTORY)
    residue = {
        service: list(read_residue(env_name and env[env_name]))
        for service, env_name in DATABASE_ENVS.items()
    }
    residue_count = sum(len(values) for values in residue.values())
    if residue_count:
        raise ProtectedClosureError(
            "protected Budget schema residue remains: " + json.dumps(residue, sort_keys=True)
        )

    result = {
        **admitted,
        "status": "PASS",
        "executed": True,
        "actual_postgres": True,
        "actual_playwright": True,
        "restart_replay_matrix": True,
        "ack_loss_replay_matrix": True,
        "cross_tenant_denial_matrix": True,
        "concurrent_control_matrix": True,
        "projection_rebuild_matrix": True,
        "screen_manifest": screen_manifest,
        "database_residue": residue,
        "zero_residue": residue_count == 0,
        "remote_provider_used": False,
        "secret_included": False,
    }
    report = Path(env.get("NEX_MYBEE_W80_CA00S8_REPORT", DEFAULT_REPORT))
    report.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    report.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def _source_admission(root: Path) -> dict[str, Any]:
    missing = [path for path in RELEASE_FILES if not (root / path).is_file()]
    missing.extend(path for path in REGRESSION_MARKERS if not (root / path).is_file())
    if missing:
        raise ProtectedClosureError("Budget closure source is missing: " + ",".join(missing))

    migration_heads = expected_migration_heads(root)
    for service, required_floor in MIGRATION_HEAD_FLOORS.items():
        inventory = {
            path.stem
            for path in (root / "database" / service / "migrations").glob("*.sql")
        }
        if required_floor not in inventory:
            raise ProtectedClosureError(
                f"{service} required migration is missing: {required_floor}"
            )

    openapi = (root / "contracts/openapi/nex-eos.openapi.yaml").read_text(encoding="utf-8")
    for operation, scope in OPERATION_SCOPES.items():
        marker = f"operationId: {operation}"
        start = openapi.find(marker)
        if start < 0 or f"x-nex-business-scope: {scope}" not in openapi[start : start + 700]:
            raise ProtectedClosureError(
                f"Budget operation admission drifted: {operation} scope={scope}"
            )

    for relative, markers in REGRESSION_MARKERS.items():
        source = (root / relative).read_text(encoding="utf-8")
        absent = [marker for marker in markers if marker not in source]
        if absent:
            raise ProtectedClosureError(
                f"Budget regression ownership drifted: {relative}:{','.join(absent)}"
            )

    file_hashes = {
        path: "sha256:" + hashlib.sha256((root / path).read_bytes()).hexdigest()
        for path in RELEASE_FILES
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00S.8",
        "corrective_slice": "W80-CA00S.8A",
        "source_admitted": True,
        "migration_heads": migration_heads,
        "operations": dict(OPERATION_SCOPES),
        "capabilities": sorted(set(OPERATION_SCOPES.values())),
        "release_files": file_hashes,
        "release_set_digest": semantic_sha256_hash_ref(file_hashes),
        "canonical_full_gate_profile": "ca00i7",
        "repository_full_gate_required": True,
        "database_migration_added": True,
        "migration_additions": ["2571_eos_budget_authority_immutability"],
        "new_queue_or_table_added": False,
        "remote_provider_required": False,
    }


def _build_screen_manifest(directory: Path) -> dict[str, Any]:
    captures = []
    expected_prefix = 1
    for path in sorted(directory.glob("*.png")):
        expected = f"{expected_prefix:03d}-"
        if not path.name.startswith(expected):
            raise ProtectedClosureError(
                f"numbered screenshot sequence drifted: expected={expected} actual={path.name}"
            )
        content = path.read_bytes()
        if not content:
            raise ProtectedClosureError(f"empty screenshot evidence: {path.name}")
        captures.append(
            {
                "file": path.name,
                "size_bytes": len(content),
                "sha256": "sha256:" + hashlib.sha256(content).hexdigest(),
            }
        )
        expected_prefix += 1
    if len(captures) != 2:
        raise ProtectedClosureError(
            f"Budget screenshot inventory mismatch: expected=2 actual={len(captures)}"
        )
    payload = {
        "schema_version": "mybee_w80_ca00s8_screen_manifest.v1",
        "capture_count": len(captures),
        "captures": captures,
    }
    return {**payload, "manifest_digest": semantic_sha256_hash_ref(payload)}


def _run_command(command: Sequence[str], environ: Mapping[str, str], cwd: Path) -> None:
    completed = subprocess.run(command, cwd=cwd, env=dict(environ), check=False)
    if completed.returncode:
        raise ProtectedClosureError(
            f"protected command failed with exit {completed.returncode}: {Path(command[0]).name}"
        )


def _read_schema_residue(database_url: str) -> Sequence[str]:
    with psycopg.connect(psycopg_database_url(database_url)) as connection:
        rows = connection.execute(
            "SELECT nspname FROM pg_namespace WHERE nspname LIKE 'w80\\_ca00s%' ESCAPE '\\' ORDER BY nspname"
        ).fetchall()
    return tuple(str(row[0]) for row in rows)


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00s8=" + str(result.get("status", "UNKNOWN")).lower(),
            "operations=" + str(len(result.get("operations", {}))),
            "actual_postgres=" + str(bool(result.get("actual_postgres"))).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run W80-CA00S.8 protected closure.")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_protected_closure(execute=args.execute)
    print(summary_line(result) if args.summary else json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("status") in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
