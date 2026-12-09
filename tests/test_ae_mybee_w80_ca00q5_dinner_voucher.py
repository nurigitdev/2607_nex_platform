from __future__ import annotations

import importlib.util
import inspect
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts/deployment/run_mybee_w80_ca00q5_dinner_voucher.py"
PROFILE = ROOT / "contracts/examples/common/mybee_product_live_profile.synthetic.json"


def _module():
    spec = importlib.util.spec_from_file_location("w80_ca00q5_runner", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ca00q5_source_admission_requires_product_correction_and_posting() -> None:
    result = _module().run_dinner_voucher({}, root=ROOT)

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["stateful_parent"] == "W80-CA00Q.4"
    assert result["accounting_rejection_required"] is True
    assert result["revision_scoped_evidence_required"] is True
    assert result["immutable_posting_required"] is True
    assert result["remote_provider_required"] is True
    assert result["direct_business_database_writes_admissible"] is False
    source = RUNNER.read_text(encoding="utf-8")
    assert '"ia_result_published": result_count == 1' in source
    assert "r.status='SUCCEEDED'" in source


def test_ca00q4_exposes_bounded_extension_composition_without_product_branch() -> None:
    q4 = _module().q4
    parameters = inspect.signature(q4.run_three_stage_approval).parameters

    assert "extension_live_hook" in parameters
    assert "extension_post_restart_hook" in parameters
    assert "schema_prefix" in parameters
    assert "screenshot_dir" in parameters
    assert parameters["additional_services"].default == ("nex-ae-web",)


def test_ca00q5_installed_composition_activates_mo_without_scenario_branch() -> None:
    source = RUNNER.read_text(encoding="utf-8")

    assert 'additional_services=("nex-ae-web", "nex-mo")' in source
    assert '"nex-mo"' not in source.split("def _database_evidence", 1)[1]
    assert 'profile["tenant"]["legal_entity"]["company_code"]' in source
    assert "원가 배부는 수행하지 마" in source


def test_ca00q5_resolves_requester_ancestry_approvers_and_accounting_authority() -> None:
    module = _module()
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    requester = module._actor(profile, "requester")
    approvers = module._business_approvers(profile, requester, count=2)
    accounting = module._authority_actor(profile, "ACCOUNTING_APPROVER")

    assert [item["position_type"] for item in approvers] == [
        "TEAM_LEAD",
        "GROUP_LEAD",
    ]
    assert accounting["alias"] == "accounting_team_lead"


def test_ca00q5_browser_acceptance_requires_correction_and_terminal_posting() -> None:
    script = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q5DinnerVoucher.mjs"
    command = f"""
import {{ q5Checks }} from {json.dumps(script.as_uri())};
const checks = q5Checks([{{
  outcome: "ACCOUNTING_CORRECTION",
  correction_cycle: 1,
  approved_envelope_present: true,
  spend_evidence_ready: true,
  voucher_created: true,
  terminal_status: "SUCCEEDED",
  decision_replay_statuses: [200, 200, 200, 200, 200],
  screen_capture_count: 8,
  accounting_documents: [
    {{ approval_domain: "BUSINESS_FORMAL" }},
    {{ approval_domain: "NSL_WRITE" }}
  ]
}}]);
console.log(JSON.stringify(checks));
"""
    completed = subprocess.run(
        ("node", "--input-type=module", "--eval", command),
        cwd=ROOT / "apps/nex-ae-web",
        capture_output=True,
        text=True,
        check=True,
    )

    assert all(json.loads(completed.stdout).values())


def test_ca00q5_provisions_generic_accounting_policy_before_live_prompt() -> None:
    runner = RUNNER.read_text(encoding="utf-8")
    browser = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q5DinnerVoucher.mjs"
    ).read_text(encoding="utf-8")
    shared = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00G7ProtectedMatrix.mjs"
    ).read_text(encoding="utf-8")

    assert 'beforeScenarios: registerAccountingApprovalPolicy' in browser
    assert 'transaction_type: "ACCOUNTING_POSTING"' in browser
    assert 'policy_key: "finance.accounting-posting.default"' in browser
    assert 'position_type: positionType' in browser
    assert 'separation_policy: "REQUESTER_EXCLUDED"' in browser
    assert 'routing_mode: "AUTHORITY_ROLE"' in browser
    assert 'authority_role: "finance_approver"' in browser
    assert 'typeof created.body?.replay !== "boolean"' in browser
    assert "replay.body?.replay !== true" in browser
    assert "created.body.policy_hash !== replay.body?.policy_hash" in browser
    assert "project_id" not in browser
    assert "minimum_amount" not in browser
    assert "maximum_amount" not in browser
    assert "beforeScenarios = null" in shared
    assert 'stage = "preparation"' in shared
    assert 'accounting["position_type"]' in runner


def test_ca00q5_parent_amount_tiers_are_non_overlapping() -> None:
    q4_browser = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q4ThreeStageApproval.mjs"
    ).read_text(encoding="utf-8")

    assert "const precedingTier = value.scenarios.proposal_two_stage" in q4_browser
    assert (
        "minimum_amount: exclusiveMoneyUpperBound(precedingTier.amount)"
        in q4_browser
    )
    assert "maximum_amount: exclusiveMoneyUpperBound(scenario.amount)" in q4_browser


def test_shared_browser_runner_uploads_distinct_correction_evidence() -> None:
    source = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00G7ProtectedMatrix.mjs"
    ).read_text(encoding="utf-8")

    assert "protectedCorrectionEvidenceFile" in source
    assert 'getByLabel("보완 증빙 파일"' in source
    assert "corrected-receipt-${scenarioId}.pdf" in source
    assert "VOUCHER_CORRECTION_SUBMITTED" in source
    assert 'locator("strong").allInnerTexts()' in source
    assert "protected_evidence_verified: true" in source
    assert "evidenceNames.length === 0" in source
