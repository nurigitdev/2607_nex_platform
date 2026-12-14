from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts/deployment/run_mybee_w80_ca00q4_three_stage_approval.py"


def _module():
    spec = importlib.util.spec_from_file_location("w80_ca00q4_runner", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ca00q4_source_admission_reuses_product_approval_contracts() -> None:
    result = _module().run_three_stage_approval({}, root=ROOT)

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["stateful_parent"] == "W80-CA00Q.3"
    assert result["profile_schema_version"] == "mybee_product_live_profile.v2"
    assert result["approval_stage_count"] == 3
    assert result["ordered_stage_activation_required"] is True
    assert result["negative_authority_matrix_required"] is True
    assert result["stale_authority_product_regression_required"] is True
    assert result["direct_business_database_writes_admissible"] is False
    assert result["remote_provider_required"] is False


def test_ca00q4_browser_contract_covers_order_and_negative_authority() -> None:
    source = (
        ROOT
        / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q4ThreeStageApproval.mjs"
    ).read_text(encoding="utf-8")

    assert 'const STAGES = ["TEAM_LEAD", "GROUP_LEAD", "CEO"]' in source
    assert "RequesterApprovalGateVisible" in source
    assert "NonNominatedApprovalGateVisible" in source
    assert "LaterApprovalStageActivatedEarly" in source
    assert "proposal_three_stage" in source
    assert "const precedingTier = value.scenarios.proposal_two_stage" in source
    assert "minimum_amount: exclusiveMoneyUpperBound(precedingTier.amount)" in source


def test_ca00q4_installed_composition_requires_v2_profile(monkeypatch) -> None:
    module = _module()
    captured = {}

    def execute(_env, **kwargs):
        captured.update(kwargs)
        return {"status": "PASS"}

    monkeypatch.setattr(module.q2, "_execute", execute)

    result = module.run_three_stage_approval(
        {module.EXECUTION_ENV: "1"}, execute=True, root=ROOT
    )

    assert result["status"] == "PASS"
    assert captured["profile_schema_path"] == (
        ROOT / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json"
    )
    assert captured["required_profile_schema_version"] == (
        "mybee_product_live_profile.v2"
    )
