from __future__ import annotations

import importlib.util
import inspect
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/deployment/run_mybee_w80_ca00x7_protected_closure.py"
SPEC = importlib.util.spec_from_file_location("w80_ca00x7_installed", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
acceptance = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(acceptance)


def test_source_admission_requires_all_owner_postgres_compose_and_playwright() -> None:
    result = acceptance.run_protected_closure({}, execute=False)

    assert result == {
        "schema_version": "mybee_w80_ca00x7_protected_closure.v1",
        "slice": "W80-CA00X.7",
        "source_admitted": True,
        "owner_service_count": 8,
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": False,
        "secret_included": False,
        "status": "SOURCE_ADMITTED",
        "executed": False,
    }


def test_installed_closure_reuses_canonical_processes_and_isolated_databases() -> None:
    source = inspect.getsource(acceptance._execute)

    assert "administration._prepare_test_database_isolation" in source
    assert "installed.execute_canonical_platform_acceptance" in source
    assert "*installed.CURRENT_DOMAIN_PROCESSES" in source
    assert 'arguments=("stop", "nex-mo")' in source
    assert "post_restart_hook=post_restart_hook" in source
    assert "_drop_isolated_schemas" in source


def test_summary_excludes_credentials_and_reports_protected_evidence() -> None:
    assert acceptance.summary_line(
        {
            "status": "PASS",
            "actual_test_postgres": True,
            "actual_compose": True,
            "actual_playwright": True,
            "screenshot_count": 8,
            "zero_residue": True,
        }
    ) == (
        "mybee_w80_ca00x7_protected_closure=pass postgres=true compose=true "
        "playwright=true screens=8 zero_residue=true"
    )


def test_playwright_evidence_uses_numbered_screens_and_same_origin_routes() -> None:
    playwright = acceptance.PLAYWRIGHT_RUNNER.read_text(encoding="utf-8")

    assert "padStart(3" in playwright
    assert '`${String(sequence).padStart(3, "0")}_${name}.png`' in playwright
    assert "/ae-api/api/v1/administration/tenants/" in playwright
    assert "private-provider.invalid" in playwright
    assert "Cross-service timeline" in playwright
    assert '`${required("NEX_MYBEE_W80_CA00X7_WEB_URL")}/platform-administration`' in playwright
    assert "Tenant 생성" in playwright


def test_pre_restart_gate_does_not_require_post_restart_projection() -> None:
    checks = {name: True for name in acceptance.PRE_RESTART_CHECKS}
    checks["restart_projection_restored"] = False

    assert all(
        checks.get(name) is True for name in acceptance.PRE_RESTART_CHECKS
    )
