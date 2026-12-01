from __future__ import annotations

import importlib.util
import inspect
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


def test_browser_acceptance_resolves_the_tls_hostname_without_host_mutation() -> None:
    source = inspect.getsource(acceptance._execute)
    playwright = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00M9InstalledAdministration.mjs"
    ).read_text(encoding="utf-8")

    assert '"NEX_MYBEE_W80_CA00M9_BROWSER_HOST_RESOLVER_RULES"' in source
    assert "MAP ae.nex-staging.test 127.0.0.1" in source
    assert "--host-resolver-rules=${resolverRules}" in playwright
    assert "getAllByLabelText" not in playwright
    assert "waitForLoginAudit(page, tenantId)" in playwright
    assert "LoginAuditUnavailable" in playwright


def test_live_hook_recreates_web_with_the_installed_runtime_environment() -> None:
    source = inspect.getsource(acceptance._execute)

    assert 'installed_runtime_env = values["runtime_env"]' in source
    assert 'installed_runtime_env["NEX_AE_WEB_TENANT_ID"] = tenant_id' in source
    assert "installed._compose(\n            installed_runtime_env," in source


def test_restart_acceptance_covers_current_domain_worker_bootstrap() -> None:
    source = inspect.getsource(acceptance._execute)

    assert "*installed.CURRENT_DOMAIN_PROCESSES" in source
    assert set(acceptance.installed.CURRENT_DOMAIN_PROCESSES) == {
        "nex-ae-agent-runtime-worker",
        "nex-wc-assignment-dispatch-worker",
        "nex-wc-event-delivery-worker",
        "nex-eos-outbox-publisher",
    }
