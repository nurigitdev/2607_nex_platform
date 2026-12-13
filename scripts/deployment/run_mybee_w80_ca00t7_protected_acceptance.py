#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import psycopg

ROOT = Path(__file__).resolve().parents[2]
EXECUTION_ENV = "NEX_MYBEE_W80_CA00T7_PROTECTED_ACCEPTANCE"
SCHEMA_VERSION = "mybee_w80_ca00t7_protected_acceptance.v1"
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00t7-protected-acceptance.json"
SCREENSHOT_DIRECTORY = ROOT / "reports/mybee/w80-ca00t7-approval-lines"
EXPECTED_SCREENSHOTS = (
    "001-three-line-editor.png",
    "002-approval-inbox.png",
    "003-role-pool-claimed.png",
    "004-direct-decision.png",
    "005-reference-only.png",
    "006-rejected-result.png",
    "007-correction-revision.png",
    "008-resubmitted-revision.png",
)
DATABASES = {
    "nex-eos": ("NEX_EOS_TEST_DATABASE_URL", "nex_eos_test", "nex_eos_user"),
    "nex-wc": ("NEX_WC_TEST_DATABASE_URL", "nex_wc_test", "nex_wc_user"),
    "nex-oa": ("NEX_OA_TEST_DATABASE_URL", "nex_oa_test", "nex_oa_user"),
}
FOCUSED_TESTS = (
    "tests/test_nex_eos_mybee_w80_ca00t1_line_contract.py",
    "tests/test_nex_eos_mybee_w80_ca00t2_line_revision.py",
    "tests/test_nex_eos_mybee_w80_ca00t3_authority_resolution.py",
    "tests/test_nex_eos_mybee_w80_ca00t4_wc_routing.py",
    "tests/test_nex_wc_mybee_w80_ca00t4_reference_routing.py",
    "tests/test_ae_mybee_w80_ca00t5_three_line_api.py",
    "tests/test_nex_eos_mybee_w80_ca00g2_approval_line_selection.py",
    "tests/test_nex_eos_mybee_w80_ca00j4_electronic_approval_workflow.py",
    "tests/test_nex_eos_mybee_w80_ca00s8b3_composite_approval.py",
    "tests/test_nex_eos_mybee_document_signoff_finalization.py",
)
POSTGRES_TEST = "tests/test_platform_mybee_w80_ca00t4_postgres.py"
PLAYWRIGHT_SCRIPT = (
    ROOT
    / "apps/nex-ae-web/scripts/runMyBeeW80Ca00T7ProtectedAcceptance.mjs"
)


class ProtectedAcceptanceError(RuntimeError):
    pass


def run_protected_acceptance(
    environ: Mapping[str, str] | None = None,
    *,
    execute: bool = False,
    root: Path = ROOT,
    command_runner: Callable[[Sequence[str], Mapping[str, str], Path], None]
    | None = None,
    database_reader: Callable[[str], Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    admitted = source_admission(root)
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {**admitted, "status": "SOURCE_ADMITTED", "executed": False}

    missing = sorted(name for name, *_rest in DATABASES.values() if not env.get(name))
    if missing:
        raise ProtectedAcceptanceError(
            "protected database configuration is missing: " + ",".join(missing)
        )
    run_command = command_runner or _run_command
    read_database = database_reader or _read_database
    protected_env = {
        **env,
        "NEX_MYBEE_W80_CA00T4_POSTGRES_SMOKE": "1",
    }
    commands = (
        (str(root / ".venv/bin/pytest"), "-q", *FOCUSED_TESTS),
        (str(root / ".venv/bin/pytest"), "-q", POSTGRES_TEST),
        ("npm", "run", "smoke:mybee-w80-ca00t7-protected-acceptance"),
    )
    for command, cwd in zip(
        commands,
        (root, root, root / "apps/nex-ae-web"),
        strict=True,
    ):
        run_command(command, protected_env, cwd)

    databases: dict[str, Mapping[str, Any]] = {}
    for service, (env_name, expected_database, expected_user) in DATABASES.items():
        evidence = read_database(env[env_name])
        if (
            evidence.get("database") != expected_database
            or evidence.get("user") != expected_user
            or evidence.get("residue")
        ):
            raise ProtectedAcceptanceError(
                f"{service} protected database admission failed"
            )
        databases[service] = evidence

    screens = build_screen_manifest(root / "reports/mybee/w80-ca00t7-approval-lines")
    result = {
        **admitted,
        "status": "PASS",
        "executed": True,
        "actual_postgres": True,
        "actual_playwright": True,
        "authenticated_browser": True,
        "direct_and_role_pool_consent": True,
        "rejection_resubmission": True,
        "revocation_cross_tenant_restart_replay": True,
        "database_evidence": databases,
        "screen_manifest": screens,
        "zero_residue": True,
        "remote_provider_used": False,
        "secret_included": False,
    }
    report = Path(env.get("NEX_MYBEE_W80_CA00T7_REPORT", DEFAULT_REPORT))
    report.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    report.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def source_admission(root: Path = ROOT) -> dict[str, Any]:
    required = (
        *FOCUSED_TESTS,
        POSTGRES_TEST,
        str(PLAYWRIGHT_SCRIPT.relative_to(ROOT)),
        "apps/nex-ae-web/package.json",
    )
    missing = [item for item in required if not (root / item).is_file()]
    if missing:
        raise ProtectedAcceptanceError(
            "CA00T7 protected source is missing: " + ",".join(missing)
        )
    package = json.loads(
        (root / "apps/nex-ae-web/package.json").read_text(encoding="utf-8")
    )
    command = package.get("scripts", {}).get(
        "smoke:mybee-w80-ca00t7-protected-acceptance"
    )
    if command != "node scripts/runMyBeeW80Ca00T7ProtectedAcceptance.mjs --summary":
        raise ProtectedAcceptanceError("CA00T7 Playwright command is not canonical")
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00T.7",
        "source_admitted": True,
        "focused_test_count": len(FOCUSED_TESTS),
        "postgres_test": POSTGRES_TEST,
        "playwright_command": command,
        "expected_screenshot_count": len(EXPECTED_SCREENSHOTS),
        "new_table_or_queue": False,
        "remote_provider_required": False,
    }


def build_screen_manifest(directory: Path) -> dict[str, Any]:
    paths = sorted(directory.glob("*.png"))
    names = tuple(path.name for path in paths)
    if names != EXPECTED_SCREENSHOTS:
        raise ProtectedAcceptanceError(
            "CA00T7 screenshot inventory drifted: " + ",".join(names)
        )
    captures = []
    for path in paths:
        content = path.read_bytes()
        if not content:
            raise ProtectedAcceptanceError(f"empty screenshot evidence: {path.name}")
        captures.append(
            {
                "file": path.name,
                "size_bytes": len(content),
                "sha256": "sha256:" + hashlib.sha256(content).hexdigest(),
            }
        )
    payload = {
        "schema_version": "mybee_w80_ca00t7_screen_manifest.v1",
        "capture_count": len(captures),
        "captures": captures,
    }
    payload["manifest_digest"] = "sha256:" + hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return payload


def _read_database(database_url: str) -> Mapping[str, Any]:
    psycopg_url = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(psycopg_url) as connection:
        database, user = connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone()
        head = connection.execute(
            "SELECT max(version) FROM schema_migrations"
        ).fetchone()[0]
        residue = [
            row[0]
            for row in connection.execute(
                "SELECT nspname FROM pg_namespace "
                "WHERE nspname LIKE 'w80\\_ca00t%' ESCAPE '\\' ORDER BY nspname"
            ).fetchall()
        ]
    return {"database": database, "user": user, "migration_head": head, "residue": residue}


def _run_command(command: Sequence[str], environ: Mapping[str, str], cwd: Path) -> None:
    completed = subprocess.run(command, cwd=cwd, env=dict(environ), check=False)
    if completed.returncode:
        raise ProtectedAcceptanceError(
            f"protected command failed with exit {completed.returncode}: {command[0]}"
        )


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00t7=" + str(result.get("status", "UNKNOWN")).lower(),
            "actual_postgres=" + str(bool(result.get("actual_postgres"))).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "screens=" + str(result.get("screen_manifest", {}).get("capture_count", 0)),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run W80-CA00T.7 protected acceptance.")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_protected_acceptance(execute=args.execute)
    print(summary_line(result) if args.summary else json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("status") in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
