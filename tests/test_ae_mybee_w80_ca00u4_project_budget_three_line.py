from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = (
    ROOT
    / "scripts/deployment/run_mybee_w80_ca00u4_project_budget_three_line.py"
)
SPEC = importlib.util.spec_from_file_location("w80_ca00u4", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def test_source_admission_freezes_v2_three_line_project_closure() -> None:
    result = module.run_ca00u4_closure({})

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["slice"] == "W80-CA00U.4"
    assert result["profile_schema_version"] == "mybee_product_live_profile.v2"
    assert result["actual_postgres_required"] is True
    assert result["actual_compose_required"] is True
    assert result["actual_playwright_required"] is True
    assert result["remote_provider_required"] is False
    assert result["new_database_migration"] is False
    assert result["new_queue_or_table"] is False


def test_execute_requires_v2_profile_and_closes_budget_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observed: dict[str, object] = {}
    profile = {
        "schema_version": "mybee_product_live_profile.v2",
        "tenant": {"tenant_id": "VO00"},
        "scenarios": {
            "project": {"budget_intent": {"mode": "ACCOUNT_DETAILED"}}
        },
    }
    admitted = SimpleNamespace(profile=profile)
    project = {
        "project_request_code": "VO00R260001",
        "approved_project_code": "VO00D260001",
        "spending_authority": "AVAILABLE",
    }
    budget = {
        "binding_required": True,
        "checks": {"budget": True},
        "initial_requests": [{"request_id": "initial"}],
        "budgets": [{"budget_id": "budget"}],
        "bindings": [{"binding_id": "binding"}],
    }

    def fake_budget(*_args, **_kwargs):
        return budget

    def fake_execute(env, **kwargs):
        observed.update(kwargs)
        state = {
            "project": project,
            "database": {
                "checks": {
                    "approval_line_revision_per_case": True,
                    "approval_line_revisions_match_cases": True,
                    "reference_line_bound_to_each_revision": True,
                    "reference_delivery_non_blocking": True,
                }
            },
        }
        shared = {
            "urls": {"nex-eos": "postgresql://example"},
            "admitted": admitted,
            "state": state,
            "screenshot_dir": tmp_path / "screens",
            "browser_env": {},
            "runtime_env": {},
            "runtime_dir": tmp_path,
            "materials": {},
            "store": object(),
        }
        live = kwargs["extension_live_hook"](**shared)
        restart = kwargs["extension_post_restart_hook"](**shared)
        assert live["status"] == "PASS"
        assert restart["status"] == "PASS"
        return {
            "status": "PASS",
            "actual_test_postgres": True,
            "actual_playwright": True,
            "zero_residue": True,
        }

    monkeypatch.setattr(module.budget_closure, "_budget_database_evidence", fake_budget)
    monkeypatch.setattr(module.q2, "_execute", fake_execute)
    monkeypatch.setattr(module, "DEFAULT_REPORT", tmp_path / "report.json")
    monkeypatch.setattr(module, "DEFAULT_BROWSER_REPORT", tmp_path / "browser.json")
    monkeypatch.setattr(module, "SCREENSHOT_DIR", tmp_path / "screens")

    result = module.run_ca00u4_closure(
        {module.EXECUTION_ENV: "1"}, execute=True
    )

    assert result["status"] == "PASS"
    assert result["three_line_revision"] is True
    assert result["reference_delivery_non_blocking"] is True
    assert result["initial_budget_atomic_activation"] is True
    assert observed["profile_schema_path"] == module.V2_SCHEMA
    assert observed["required_profile_schema_version"] == (
        "mybee_product_live_profile.v2"
    )


def test_browser_uses_profile_budget_and_reference_contract() -> None:
    source = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q2ProjectReentry.mjs"
    ).read_text(encoding="utf-8")

    assert "project.budget_intent?.mode" in source
    assert "project.budget_intent?.account_lines" in source
    assert "projectReferenceActors" in source
    assert 'getByRole("button", { name: "참조자 추가"' in source
    assert 'getByLabel(new RegExp(`^참조자 ${index + 1}`))' in source
    assert r'getByLabel(new RegExp(`^금액 \\(${project.currency}\\)`)).nth(index)' in source
    assert "getByLabel(/^라인 근거/).nth(index)" in source
    assert "requireProjectApprovalLine" in source
    assert "ProjectReferencePublicationMismatch" in source
