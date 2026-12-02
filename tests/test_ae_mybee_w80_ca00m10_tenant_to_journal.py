from __future__ import annotations

import importlib.util
import inspect
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/deployment/run_mybee_w80_ca00m10_tenant_to_journal.py"
SPEC = importlib.util.spec_from_file_location("w80_ca00m10_tenant_to_journal", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
acceptance = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(acceptance)


def test_source_admission_requires_installed_live_dependencies() -> None:
    result = acceptance.run_tenant_to_journal_journey({}, execute=False)

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["slice"] == "W80-CA00M.10"
    assert result["journey_count"] == 1
    assert result["actual_test_postgres_required"] is True
    assert result["actual_remote_generation_required"] is True
    assert result["actual_playwright_required"] is True
    assert result["restart_replay_required"] is True
    assert result["cross_tenant_denial_required"] is True
    assert result["zero_residue_required"] is True
    assert result["scenario_product_residue"] == []


def test_dynamic_baseline_has_distinct_principals_and_canonical_project_codes() -> None:
    baseline, second_business = acceptance._dynamic_baseline("T901")
    principals = {
        value["subject_id"] for value in baseline["principals"].values()
    } | {second_business["subject_id"]}

    assert len(principals) == 4
    assert all(len(project["project_code"]) == 11 for project in baseline["projects"])
    assert all(
        project["project_code"].startswith("T901D26")
        for project in baseline["projects"]
    )
    assert baseline["transactions"][0]["amount"] == "15000000.00"


def test_journal_scenario_requires_two_stages_and_excludes_allocation() -> None:
    baseline, _ = acceptance._dynamic_baseline("T902")
    scenario = acceptance._journal_scenario(baseline)

    assert scenario["expected_business_stages"] == 2
    assert scenario["outcome"] == "JOURNAL_SUCCESS"
    assert baseline["projects"][0]["project_code"] in scenario["prompt"]
    assert "원가 배부는 수행하지 마" in scenario["prompt"]


def test_runtime_composition_uses_public_journey_and_no_transition_injection() -> None:
    execute_source = inspect.getsource(acceptance._execute)
    playwright_source = acceptance.PLAYWRIGHT_RUNNER.read_text(encoding="utf-8")

    assert "execute_canonical_platform_acceptance" in execute_source
    assert 'phase="journal"' in execute_source
    assert "expectedScenarioCount: 1" in playwright_source
    assert "NEX_MYBEE_W80_CA00G7_BUSINESS_APPROVERS_JSON" in playwright_source
    assert "READY_FOR_D04" not in execute_source
    assert "UPDATE ae_runtime_job" not in execute_source
    assert "UPDATE ae_agent_execution" not in execute_source
    assert "append_authoritative_project_entitlement_snapshot" in inspect.getsource(
        acceptance._extend_project_and_approval_authority
    )


def test_summary_reports_protected_facts_without_credentials() -> None:
    summary = acceptance.summary_line(
        {
            "status": "PASS",
            "actual_test_postgres": True,
            "provider_contacted": True,
            "actual_playwright": True,
            "screenshot_count": 11,
            "zero_residue": True,
        }
    )

    assert summary == (
        "mybee_w80_ca00m10_tenant_to_journal=pass "
        "postgres=true provider=true playwright=true screens=11 zero_residue=true"
    )


def test_failed_execution_receipt_preserves_cleanup_fact(monkeypatch) -> None:
    monkeypatch.setattr(
        acceptance,
        "_execute",
        lambda _env, *, root: (_ for _ in ()).throw(
            acceptance.TenantToJournalJourneyError(
                "phase failed; zero_residue=True"
            )
        ),
    )

    result = acceptance.run_tenant_to_journal_journey(
        {acceptance.EXECUTION_ENV: "1"},
        execute=True,
    )

    assert result["status"] == "FAIL"
    assert result["zero_residue"] is True
