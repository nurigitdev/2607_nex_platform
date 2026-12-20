from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "_shared"))

from nex_runtime import psycopg_database_url
from sqlalchemy import make_url

DEFAULT_REPORT = ROOT / "reports/quality/mybee-w80-ca00yb9-postgres-checkpoint.json"
DATABASES = {
    "nex-eos": ("NEX_EOS_TEST_DATABASE_URL", "nex_eos_user", "nex_eos_test"),
    "nex-oa": ("NEX_OA_TEST_DATABASE_URL", "nex_oa_user", "nex_oa_test"),
    "nex-ae-api": ("NEX_AE_TEST_DATABASE_URL", "nex_ae_user", "nex_ae_test"),
}
SELECTORS = (
    "tests/test_platform_mybee_w80_ca00yb9_postgres_checkpoint.py",
    "tests/test_nex_oa_eos_mybee_w80_ca00ya7_postgres.py",
    "tests/test_nex_oa_mybee_w80_ca00wb3_postgres.py",
    "tests/test_nex_eos_mybee_w80_ca00yb2_organization_scope.py",
    "tests/test_nex_eos_mybee_w80_ca00yb3_organization_project_owner.py",
    "tests/test_nex_eos_mybee_w80_ca00yb4_organization_proposal_owner.py",
    "tests/test_nex_eos_mybee_w80_ca00yb5_organization_voucher_owner.py",
    "tests/test_nex_eos_mybee_w80_ca00yb6_organization_project_pnl.py",
    "tests/test_ae_mybee_w80_ca00yb7_organization_read_activation.py",
    "tests/test_ae_mybee_w80_ca00yb8_organization_intent_facade_publication.py",
)
PROTECTED_FLAGS = {
    "NEX_MYBEE_W80_CA00YB9_POSTGRES_GATE": "1",
    "NEX_MYBEE_W80_CA00YA7_POSTGRES_GATE": "1",
    "NEX_MYBEE_W80_CA00WB3_POSTGRES_GATE": "1",
}


class W80Ca00yb9CheckpointError(RuntimeError):
    pass


def run_checkpoint(
    environ: Mapping[str, str] | None = None,
    *,
    report_path: Path = DEFAULT_REPORT,
    command_runner: Any = subprocess.run,
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    identities = _database_identities(env)
    command_env = {**env, **PROTECTED_FLAGS}
    started = time.monotonic()
    completed = command_runner(
        [sys.executable, "-m", "pytest", "-q", *SELECTORS],
        cwd=ROOT,
        env=command_env,
        capture_output=True,
        text=True,
        check=False,
    )
    duration = round(time.monotonic() - started, 3)
    if completed.returncode != 0:
        raise W80Ca00yb9CheckpointError(
            "W80-CA00Y-B.9 protected PostgreSQL matrix failed:\n"
            + (completed.stdout or "")[-4000:]
            + (completed.stderr or "")[-4000:]
        )
    summary = _pytest_summary(completed.stdout)
    result = {
        "schema_version": "mybee.w80.ca00yb9.postgres-checkpoint.v1",
        "slice": "W80-CA00Y-B.9",
        "status": "PASS",
        "actual_postgresql": True,
        "database_identities": identities,
        "protected_flags": sorted(PROTECTED_FLAGS),
        "selector_count": len(SELECTORS),
        "pytest_summary": summary,
        "duration_seconds": duration,
        "checks": {
            "current_and_historical_roster": "PASS",
            "current_authority_revocation": "PASS",
            "restart_and_replay": "PASS",
            "cursor_and_query_plan": "PASS",
            "installed_release_readiness": "PASS",
            "cross_tenant_and_privacy": "PASS",
            "zero_business_mutation": "PASS",
            "zero_residue_cleanup": "PASS",
        },
        "remote_provider_used": False,
        "database_url_included": False,
        "secret_included": False,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return result


def _database_identities(environ: Mapping[str, str]) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for service, (env_name, expected_user, expected_database) in DATABASES.items():
        database_url = str(environ.get(env_name) or "").strip()
        if not database_url:
            raise W80Ca00yb9CheckpointError(f"{env_name} is required")
        target = make_url(database_url)
        if (target.username, target.database) != (expected_user, expected_database):
            raise W80Ca00yb9CheckpointError(f"{env_name} identity is not admitted")
        with psycopg.connect(psycopg_database_url(database_url)) as connection:
            actual = connection.execute(
                "SELECT current_database(), current_user"
            ).fetchone()
        if actual != (expected_database, expected_user):
            raise W80Ca00yb9CheckpointError(f"{env_name} runtime identity drifted")
        result[service] = {"database": expected_database, "user": expected_user}
    return result


def _pytest_summary(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    for line in reversed(lines):
        if " passed" in line and " in " in line:
            return line
    raise W80Ca00yb9CheckpointError("pytest completion summary is missing")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        result = run_checkpoint(report_path=args.report)
    except W80Ca00yb9CheckpointError as exc:
        print(f"mybee_w80_ca00yb9_postgres_checkpoint=fail detail={exc}")
        return 1
    if args.summary:
        print(
            "mybee_w80_ca00yb9_postgres_checkpoint=pass "
            f"selectors={result['selector_count']} "
            f"duration_seconds={result['duration_seconds']}"
        )
    else:
        print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
