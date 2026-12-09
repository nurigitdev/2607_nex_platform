from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts/deployment/run_mybee_w80_ca00q2_project_reentry.py"


def _module():
    spec = importlib.util.spec_from_file_location("w80_ca00q2_runner", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ca00q2_source_admission_requires_productized_installed_boundaries() -> None:
    module = _module()

    result = module.run_project_reentry({}, root=ROOT)

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["slice"] == "W80-CA00Q.2"
    assert result["actual_test_postgres_required"] is True
    assert result["actual_playwright_required"] is True
    assert result["remote_provider_required"] is False
    assert result["direct_business_database_writes_admissible"] is False
    assert result["revision_scoped_approval_required"] is True
    assert result["project_business_readiness_required"] is True
    assert result["product_scenario_residue"] == []


def test_ca00q2_browser_receipt_admission_is_phase_scoped() -> None:
    module = _module()

    module._require_pass({"status": "PASS", "phase": "project"}, "project")
    with pytest.raises(module.ProjectReentryJourneyError):
        module._require_pass({"status": "PASS", "phase": "policy"}, "project")
    with pytest.raises(module.ProjectReentryJourneyError):
        module._require_pass({"status": "FAIL", "phase": "project"}, "project")


def test_ca00q2_runner_keeps_scenario_values_out_of_product_runtime() -> None:
    module = _module()

    assert module.q1._product_scenario_residue(ROOT) == []
    source = RUNNER.read_text(encoding="utf-8")
    assert "direct_business_database_writes_admissible" in source
    assert "approval_case_id" in source
    assert "application_revision" in source
    assert "eos_project_app_revision" in source
    assert "NEX_MYBEE_W80_CA00Q1_EFFECTIVE_DATE" in source
    assert "activate_project_business_readiness" in source
    assert "project_business_readiness_activated" in source
    browser_source = module.PLAYWRIGHT_RUNNER.read_text(encoding="utf-8")
    assert 'const roleId = "project-manager"' in browser_source
    assert 'const groupId = "project-managers"' in browser_source
    assert 'const scope = "project:work-code:approve"' in browser_source
    assert "ProjectManagerCapabilityIsolationFailed" in browser_source
    assert "project_manager_capability_hash" in source
