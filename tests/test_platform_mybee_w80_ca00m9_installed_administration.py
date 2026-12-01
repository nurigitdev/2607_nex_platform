from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/deployment/run_mybee_w80_ca00m9_installed_administration.py"
SPEC = importlib.util.spec_from_file_location("w80_ca00m9_installed", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
acceptance = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(acceptance)


def test_source_admission_requires_actual_test_postgres_and_playwright() -> None:
    result = acceptance.run_installed_administration_journey({}, execute=False)

    assert result == {
        "schema_version": "mybee_w80_ca00m9_installed_administration.v1",
        "slice": "W80-CA00M.9",
        "source_admitted": True,
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": False,
        "secret_included": False,
        "status": "SOURCE_ADMITTED",
        "executed": False,
    }


def test_summary_does_not_expose_acceptance_credentials() -> None:
    summary = acceptance.summary_line(
        {
            "status": "PASS",
            "actual_test_postgres": True,
            "actual_playwright": True,
            "screenshot_count": 8,
            "zero_residue": True,
        }
    )

    assert summary == (
        "mybee_w80_ca00m9_installed_administration=pass "
        "postgres=true playwright=true screens=8 zero_residue=true"
    )
