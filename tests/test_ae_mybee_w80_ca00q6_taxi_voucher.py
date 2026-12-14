from __future__ import annotations

import importlib.util
import json
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts/deployment/run_mybee_w80_ca00q6_taxi_voucher.py"
PROFILE = ROOT / "contracts/examples/common/mybee_product_live_profile.synthetic.json"


def _module():
    spec = importlib.util.spec_from_file_location("w80_ca00q6_runner", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _database_lineage(seed: str, amount: str) -> dict[str, object]:
    return {
        "lineage": {
            "spend_execution_id": f"spend-{seed}",
            "candidate_id": f"candidate-{seed}",
            "rejected_case_id": f"rejected-{seed}",
            "approved_case_id": f"approved-{seed}",
            "journal_id": f"journal-{seed}",
            "journal_no": f"journal-no-{seed}",
        },
        "spend_execution": {
            "replay_key": f"replay-{seed}",
            "semantic_hash": f"sha256:{seed * 64}"[:71],
            "executed_amount": Decimal(amount),
        },
        "spend_evidence": [
            {"evidence_hash": f"sha256:evidence-{seed}-initial"},
            {"evidence_hash": f"sha256:evidence-{seed}-corrected"},
        ],
    }


def test_ca00q6_source_admission_requires_two_independent_product_journeys() -> None:
    result = _module().run_taxi_voucher({}, root=ROOT)

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["stateful_parent"] == "W80-CA00Q.5"
    assert result["two_independent_product_journeys_required"] is True
    assert result["lineage_collision_admissible"] is False
    assert result["scenario_specific_runtime_branch_admissible"] is False
    assert result["direct_business_database_writes_admissible"] is False
    assert result["remote_provider_required"] is True


def test_ca00q6_live_execution_requires_generation_secret() -> None:
    module = _module()

    with pytest.raises(module.TaxiVoucherJourneyError, match="VLLM_API_KEY"):
        module.run_taxi_voucher(
            {module.EXECUTION_ENV: "1"},
            execute=True,
            root=ROOT,
        )


def test_ca00q6_builds_profile_driven_dinner_and_taxi_scenarios() -> None:
    module = _module()
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    dinner = module._scenario(
        expense=profile["scenarios"]["expenses"]["dinner"],
        scenario_id="dinner-expense",
        project_code="TST0D27000001",
        company_code="TEST",
    )
    taxi = module._scenario(
        expense=profile["scenarios"]["expenses"]["night_taxi"],
        scenario_id="night-taxi-expense",
        project_code="TST0D27000001",
        company_code="TEST",
    )

    assert dinner["prompt"] != taxi["prompt"]
    assert profile["scenarios"]["expenses"]["dinner"]["title"] in dinner["prompt"]
    assert profile["scenarios"]["expenses"]["night_taxi"]["title"] in taxi["prompt"]
    assert "TST0D27000001" in dinner["prompt"]
    assert "EMPLOYEE_MEAL" in dinner["prompt"]
    assert "CORPORATE_CARD" in dinner["prompt"]
    assert "CARD_RECEIPT" in dinner["prompt"]
    assert "TRANSPORTATION" in taxi["prompt"]
    assert "PERSONAL_REIMBURSEMENT" in taxi["prompt"]
    assert "RECEIPT" in taxi["prompt"]
    assert dinner["outcome"] == taxi["outcome"] == "ACCOUNTING_CORRECTION"


def test_ca00q6_profile_account_semantics_select_distinct_debit_accounts() -> None:
    module = _module()
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))

    dinner = module.q5.expected_account_selection(
        profile["scenarios"]["expenses"]["dinner"]
    )
    taxi = module.q5.expected_account_selection(
        profile["scenarios"]["expenses"]["night_taxi"]
    )

    assert dinner.debit_semantic_key == "MB-COA-SGA-EMPLOYEE-BENEFIT"
    assert taxi.debit_semantic_key == "MB-COA-SGA-TRAVEL"
    assert (
        dinner.credit_semantic_key
        == taxi.credit_semantic_key
        == "MB-COA-OTHER-PAYABLES"
    )


def test_ca00q6_generation_readiness_requires_live_canonical_route(
    tmp_path: Path,
    monkeypatch,
) -> None:
    module = _module()
    monkeypatch.setattr(module.q1, "_issue_service_token", lambda **_kwargs: "token")
    monkeypatch.setattr(
        module.installed,
        "_https_json",
        lambda *_args, **_kwargs: (
            200,
            {
                "provider_mode": "live",
                "readiness_status": "READY",
                "ok": True,
                "cache_status": "FRESH",
                "failure_code": None,
                "routes": [
                    {
                        "provider_capability": "generation",
                        "status": "READY",
                        "source": "active_preflight",
                        "degraded": False,
                        "failure_code": None,
                        "model_revision": (
                            module.CANONICAL_GENERATION_BINDING.model_revision
                        ),
                    }
                ],
            },
        ),
    )

    result = module._generation_provider_readiness(
        runtime_dir=tmp_path,
        materials={"nex-ae-api": object()},
    )

    assert all(result["checks"].values())
    assert result["secret_included"] is False
    assert result["endpoint_included"] is False


def test_ca00q6_generation_readiness_preserves_safe_failure_diagnostics(
    tmp_path: Path,
    monkeypatch,
) -> None:
    module = _module()
    monkeypatch.setattr(module.q1, "_issue_service_token", lambda **_kwargs: "token")
    monkeypatch.setattr(
        module.installed,
        "_https_json",
        lambda *_args, **_kwargs: (
            200,
            {
                "provider_mode": "live",
                "readiness_status": "NOT_READY",
                "ok": False,
                "cache_status": "FRESH",
                "failure_code": "provider_route_not_ready",
                "routes": [
                    {
                        "provider_capability": "generation",
                        "status": "DEGRADED",
                        "source": "active_preflight",
                        "degraded": True,
                        "failure_code": "ConnectTimeout",
                        "model_revision": (
                            module.CANONICAL_GENERATION_BINDING.model_revision
                        ),
                    }
                ],
            },
        ),
    )

    result = module._generation_provider_readiness(
        runtime_dir=tmp_path,
        materials={"nex-ae-api": object()},
    )

    assert result["checks"]["live_ready"] is False
    assert result["checks"]["active_preflight_ready"] is False
    assert result["route_failure_code"] == "ConnectTimeout"


def test_ca00q6_browser_contract_requires_independent_product_identities() -> None:
    script = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q6TaxiVoucher.mjs"
    item = {
        "outcome": "ACCOUNTING_CORRECTION",
        "correction_cycle": 1,
        "approved_envelope_present": True,
        "spend_evidence_ready": True,
        "voucher_created": True,
        "terminal_status": "SUCCEEDED",
        "decision_replay_statuses": [200, 200, 200, 200, 200],
        "screen_capture_count": 8,
        "accounting_documents": [
            {"approval_domain": "BUSINESS_FORMAL"},
            {"approval_domain": "NSL_WRITE"},
        ],
    }
    results = [
        {
            **item,
            "scenario_id": "dinner-expense",
            "proposal_id": "proposal-a",
            "approved_envelope_id": "envelope-a",
            "spend_execution_id": "spend-a",
            "candidate_id": "candidate-a",
            "interaction_id": "interaction-a",
        },
        {
            **item,
            "scenario_id": "night-taxi-expense",
            "proposal_id": "proposal-b",
            "approved_envelope_id": "envelope-b",
            "spend_execution_id": "spend-b",
            "candidate_id": "candidate-b",
            "interaction_id": "interaction-b",
        },
    ]
    command = f"""
import {{ q6PairChecks }} from {json.dumps(script.as_uri())};
console.log(JSON.stringify(q6PairChecks({json.dumps(results)})));
"""
    completed = subprocess.run(
        ("node", "--input-type=module", "--eval", command),
        cwd=ROOT / "apps/nex-ae-web",
        capture_output=True,
        text=True,
        check=True,
    )

    assert all(json.loads(completed.stdout).values())


def test_ca00q6_browser_contract_reports_each_product_boundary() -> None:
    script = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q6TaxiVoucher.mjs"
    command = f"""
import {{ q6Checks }} from {json.dumps(script.as_uri())};
console.log(JSON.stringify(q6Checks([{{
  outcome: "ACCOUNTING_CORRECTION", correction_cycle: 1,
  approved_envelope_present: true, spend_evidence_ready: true,
  voucher_created: true, terminal_status: "SUCCEEDED",
  decision_replay_statuses: [200], screen_capture_count: 1,
  accounting_documents: [
    {{approval_domain: "BUSINESS_FORMAL"}}, {{approval_domain: "NSL_WRITE"}}
  ],
  proposal_id: "proposal", approved_envelope_id: "envelope",
  spend_execution_id: "spend", candidate_id: "candidate",
  interaction_id: "interaction"
}}])));
"""
    completed = subprocess.run(
        ("node", "--input-type=module", "--eval", command),
        cwd=ROOT / "apps/nex-ae-web",
        capture_output=True,
        text=True,
        check=True,
    )
    checks = json.loads(completed.stdout)

    assert all(checks.values())
    assert checks["terminal_succeeded"] is True
    assert checks["accounting_domains_sequential"] is True


def test_ca00q6_browser_contract_rejects_candidate_collision() -> None:
    script = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q6TaxiVoucher.mjs"
    command = f"""
import {{ q6PairChecks }} from {json.dumps(script.as_uri())};
const base = {{
  outcome: "ACCOUNTING_CORRECTION", correction_cycle: 1,
  approved_envelope_present: true, spend_evidence_ready: true,
  voucher_created: true, terminal_status: "SUCCEEDED",
  decision_replay_statuses: [200], screen_capture_count: 1,
  accounting_documents: [
    {{approval_domain: "BUSINESS_FORMAL"}}, {{approval_domain: "NSL_WRITE"}}
  ],
  approved_envelope_id: "envelope", spend_execution_id: "spend",
  candidate_id: "same-candidate", interaction_id: "interaction"
}};
console.log(JSON.stringify(q6PairChecks([
  {{...base, scenario_id: "a", proposal_id: "proposal-a"}},
  {{...base, scenario_id: "b", proposal_id: "proposal-b"}}
])));
"""
    completed = subprocess.run(
        ("node", "--input-type=module", "--eval", command),
        cwd=ROOT / "apps/nex-ae-web",
        capture_output=True,
        text=True,
        check=True,
    )
    checks = json.loads(completed.stdout)

    assert checks["independent_voucher_candidates"] is False
    assert checks["independent_spend_executions"] is False


def test_ca00q6_database_independence_rejects_no_lineage_collisions() -> None:
    module = _module()
    database = {
        "TEST_MYBEE_005": _database_lineage("a", "120000"),
        "TEST_MYBEE_006": _database_lineage("b", "45000"),
    }
    browser = [
        {"interaction_id": "interaction-a"},
        {"interaction_id": "interaction-b"},
    ]

    checks = module._independence_checks(database, browser)

    assert all(checks.values())
    database["TEST_MYBEE_006"]["lineage"]["journal_id"] = "journal-a"
    assert (
        module._independence_checks(database, browser)["distinct_journal_id"] is False
    )


def test_ca00q6_reuses_generic_q5_browser_composition() -> None:
    q6_browser = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q6TaxiVoucher.mjs"
    ).read_text(encoding="utf-8")
    q5_browser = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q5DinnerVoucher.mjs"
    ).read_text(encoding="utf-8")
    shared = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00G7ProtectedMatrix.mjs"
    ).read_text(encoding="utf-8")

    assert "runExpenseVoucherJourneys" in q6_browser
    assert "expectedScenarioCount: 1" in q6_browser
    assert "export async function runExpenseVoucherJourneys" in q5_browser
    assert "spend_execution_id: spendExecutionId" in shared
    assert "candidate_id: candidateId" in shared
    assert "ProtectedMatrixAdmissionFailed-${admitted.status}-${errorCode}" in shared


def test_ca00q6_shared_browser_uses_current_three_line_preview_contract() -> None:
    shared = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00G7ProtectedMatrix.mjs"
    ).read_text(encoding="utf-8")

    assert 'name: "세 줄 미리보기", exact: true' in shared
    assert 'name: "결재선 미리보기", exact: true' not in shared
    assert 'section[aria-labelledby="approval-line-title"]' in shared
    assert 'approvalLine.getByRole("combobox", { name: /단계/ })' in shared
    assert 'role: "CONSENT_APPROVER"' in shared
    assert 'label: "business-consent"' in shared
    assert "consent_decisions: consentDecisions.map" in shared
    assert 'name: "담당하기", exact: true' in shared
    assert (
        "이 요청은 현재 계정에 배정되었습니다. "
        "승인 또는 반려를 결정해 주세요."
    ) in shared
    assert shared.index('name: "담당하기", exact: true') < shared.index(
        'name: "승인", exact: true'
    )


def test_ca00q6_runner_has_no_direct_business_mutation_or_fixed_identity() -> None:
    source = RUNNER.read_text(encoding="utf-8")
    q5_source = (
        ROOT / "scripts/deployment/run_mybee_w80_ca00q5_dinner_voucher.py"
    ).read_text(encoding="utf-8")
    lowered = source.lower()

    assert "insert into eos_" not in lowered
    assert "update eos_" not in lowered
    assert "delete from eos_" not in lowered
    assert "fixed_plan_id" not in lowered
    assert "default_ratio" not in lowered
    assert 'profile["scenarios"]["expenses"][expense_key]' in source
    assert "q5._database_evidence" in source
    assert "execution_date::text" in q5_source
    assert "executed_amount::text" in q5_source


def test_ca00q6_failure_diagnostic_includes_authority_services() -> None:
    source = RUNNER.read_text(encoding="utf-8")

    assert '"nex-ae-api"' in source
    assert '"nex-ae-agent-runtime-worker"' in source
    assert '"nex-mo"' in source
    assert '"nex-eos"' in source
    assert '"nex-wc"' in source
    assert '"secret_included": False' in source
