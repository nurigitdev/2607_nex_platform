from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = (
    ROOT
    / "scripts/deployment/run_mybee_w80_ca00s8b7_installed_closure.py"
)
SPEC = importlib.util.spec_from_file_location("w80_ca00s8b7_installed", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
PROJECT_BROWSER_PATH = (
    ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q2ProjectReentry.mjs"
)


def test_source_admission_freezes_installed_budget_closure() -> None:
    result = module.run_installed_budget_closure({})

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["slice"] == "W80-CA00S.8B.7"
    assert result["detailed_journey_required"] is True
    assert result["rough_detail_journey_required"] is True
    assert result["later_amendment_required"] is True
    assert result["canonical_full_gate_profile"] == "ca00i7"
    assert result["new_database_migration"] is False


def test_execute_requires_protected_profile_and_password(tmp_path: Path) -> None:
    with pytest.raises(
        module.InstalledBudgetClosureError,
        match="profile and initial password",
    ):
        module.run_installed_budget_closure(
            {module.EXECUTION_ENV: "1"},
            execute=True,
        )


def test_detailed_project_readiness_uses_semantic_table_columns() -> None:
    source = PROJECT_BROWSER_PATH.read_text(encoding="utf-8")

    assert 'row.locator("td").nth(4).getByText("승인"' in source
    assert 'row.locator("td").nth(8).getByText("승인"' in source
    assert 'approved.handoff_readiness?.spending_authority' in source
    assert 'row.locator("td").nth(9).getByText(' in source
    assert 'spendingAuthority === "AVAILABLE" ? "가능" : "차단"' in source


def test_budget_amendment_uses_authoritative_project_intent_semantics() -> None:
    source = PROJECT_BROWSER_PATH.read_text(encoding="utf-8")

    assert 'approved.budget_intent?.account_lines?.[0]' in source
    assert 'approved.budget_intent?.context_kind === "ANNUAL_MOTHER"' in source
    assert 'initialLine.partition_intent ?? "UNALLOCATED_POOL"' in source
    assert 'page.getByLabel("배정 대상").selectOption(allocationTarget)' in source
    assert 'filter({ hasText: approved.approved_project_code })' not in source


def test_rough_detail_uses_finance_review_then_owner_completion_projection() -> None:
    source = PROJECT_BROWSER_PATH.read_text(encoding="utf-8")
    budget_detail_source = source.split("async function budgetDetailPhase", 1)[1].split(
        "async function budgetAmendmentPhase", 1
    )[0]

    assert (
        '"/ae-api/api/v1/project-applications?view=BUDGET_DETAIL_REVIEW&limit=100"'
        in budget_detail_source
    )
    assert (
        '"/ae-api/api/v1/project-applications?state=APPROVED&limit=100"'
        in budget_detail_source
    )
    assert 'item.handoff_readiness?.budget_readiness === "BUDGET_DETAIL_REQUIRED"' in source
    assert 'const requester = actorByAlias(value, "requester")' in budget_detail_source
    assert 'item.handoff_readiness?.budget_readiness === "BUDGET_APPROVED"' in budget_detail_source
    assert 'throw new Error("BudgetDetailOwnerProjectionTimeout")' in budget_detail_source
    assert 'throw new Error("BudgetDetailReadinessTimeout")' in source
    assert 'getByRole("button", { name: "새로고침", exact: true }).click()' in source


def test_two_modes_use_distinct_runs_and_require_zero_residue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = tmp_path / "profile.json"
    password = tmp_path / "password"
    profile.write_text("{}\n", encoding="utf-8")
    password.write_text("protected-value\n", encoding="utf-8")
    observed: list[dict[str, object]] = []
    monkeypatch.chdir(tmp_path)

    def fake_run(env, **kwargs):
        observed.append({"env": dict(env), **kwargs})
        return {
            "status": "PASS",
            "zero_residue": True,
            "screenshot_count": 3,
        }

    monkeypatch.setattr(module, "SCREENSHOT_ROOT", tmp_path / "screens")
    monkeypatch.setattr(module, "DEFAULT_REPORT", tmp_path / "report.json")
    result = module.run_installed_budget_closure(
        {
            module.EXECUTION_ENV: "1",
            "NEX_MYBEE_LIVE_PROFILE_FILE": profile.name,
            "NEX_MYBEE_LIVE_INITIAL_PASSWORD_FILE": password.name,
            "NEX_MYBEE_LIVE_CHECKPOINT_ROOT": str(tmp_path / "checkpoints"),
            "NEX_MYBEE_LIVE_RUN_ID": "acceptance-run",
        },
        execute=True,
        journey_runner=fake_run,
    )

    assert result["status"] == "PASS"
    assert result["screenshot_count"] == 6
    assert result["zero_residue"] is True
    assert [item["env"]["NEX_MYBEE_W80_CA00Q2_BUDGET_MODE"] for item in observed] == [
        "ACCOUNT_DETAILED",
        "ROUGH",
    ]
    assert [item["env"]["NEX_MYBEE_LIVE_RUN_ID"] for item in observed] == [
        "acceptance-run-detailed",
        "acceptance-run-rough",
    ]
    assert all(
        item["env"]["NEX_MYBEE_LIVE_PROFILE_FILE"] == str(profile)
        and item["env"]["NEX_MYBEE_LIVE_INITIAL_PASSWORD_FILE"] == str(password)
        for item in observed
    )


def test_budget_database_evidence_distinguishes_initial_and_amendment_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Rows:
        def __init__(self, values):
            self.values = values

        def mappings(self):
            return iter(self.values)

    class Connection:
        def __init__(self):
            self.index = 0

        def execute(self, *_args, **_kwargs):
            values = (
                [{
                    "request_id": "initial",
                    "state": "APPROVED",
                    "amendment_kind": "INITIAL",
                    "source_kind": "PROJECT_APPLICATION_BUDGET_INTENT",
                    "source_project_request_code": "VO00R260001",
                    "source_application_revision": 2,
                    "source_budget_intent_hash": "sha256:" + "1" * 64,
                    "authority_kind": "PROJECT_COMMITTEE_INITIAL",
                }],
                [{
                    "budget_id": "budget",
                    "budget_version": 1,
                    "state": "APPROVED",
                    "approved_proof": "approval-case",
                    "source_ref": "eos.budget-request:initial:revision:1",
                    "source_hash": "sha256:" + "2" * 64,
                }],
                [{
                    "binding_id": "binding",
                    "binding_version": 1,
                    "project_code": "VO00D260001",
                    "budget_id": "budget",
                    "budget_version": 1,
                    "allocation_limit_amount": "1000000.0000",
                    "authority_basis_kind": "PROJECT_COMMITTEE_INITIAL",
                    "authority_basis_ref": "project-approval:case",
                    "state": "ACTIVE",
                }],
                [{
                    "request_id": "amendment",
                    "state": "SUBMITTED",
                    "amendment_kind": "INCREASE",
                    "rationale": "추가 예산",
                    "project_code": "VO00D260001",
                    "account_code": "8110",
                    "amount": "100000.0000",
                    "change_direction": "INCREASE",
                }],
            )[self.index]
            self.index += 1
            return Rows(values)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class Engine:
        def connect(self):
            return Connection()

        def dispose(self):
            return None

    monkeypatch.setattr(module, "create_engine", lambda *_args, **_kwargs: Engine())
    result = module._budget_database_evidence(
        "postgresql://example",
        tenant_id="VO00",
        project_request_code="VO00R260001",
        project_code="VO00D260001",
        expected_mode="ACCOUNT_DETAILED",
        amendment_required=True,
        binding_required=True,
    )

    assert all(result["checks"].values())
    assert result["amendment_requests"][0]["state"] == "SUBMITTED"
    assert result["evidence_hash"].startswith("sha256:")


def test_unallocated_pool_requires_budget_without_project_binding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Rows:
        def __init__(self, values):
            self.values = values

        def mappings(self):
            return iter(self.values)

    class Connection:
        def __init__(self):
            self.index = 0

        def execute(self, *_args, **_kwargs):
            values = (
                [{
                    "request_id": "initial",
                    "state": "APPROVED",
                    "amendment_kind": "INITIAL",
                    "source_kind": "PROJECT_APPLICATION_BUDGET_INTENT",
                    "source_project_request_code": "VO00R260001",
                    "source_application_revision": 2,
                    "source_budget_intent_hash": "sha256:" + "1" * 64,
                    "authority_kind": "PROJECT_COMMITTEE_INITIAL",
                }],
                [{
                    "budget_id": "budget",
                    "budget_version": 1,
                    "state": "APPROVED",
                    "approved_proof": "approval-case",
                    "source_ref": "eos.budget-request:initial:revision:1",
                    "source_hash": "sha256:" + "2" * 64,
                }],
                [],
                [{
                    "request_id": "amendment",
                    "state": "SUBMITTED",
                    "amendment_kind": "INCREASE",
                    "rationale": "Pool increase",
                    "project_code": "VO00D260001",
                    "account_code": "8110",
                    "amount": "100000.0000",
                    "change_direction": "INCREASE",
                }],
            )[self.index]
            self.index += 1
            return Rows(values)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class Engine:
        def connect(self):
            return Connection()

        def dispose(self):
            return None

    monkeypatch.setattr(module, "create_engine", lambda *_args, **_kwargs: Engine())
    result = module._budget_database_evidence(
        "postgresql://example",
        tenant_id="VO00",
        project_request_code="VO00R260001",
        project_code="VO00D260001",
        expected_mode="ACCOUNT_DETAILED",
        amendment_required=True,
        binding_required=False,
    )

    assert all(result["checks"].values())
    assert result["bindings"] == []
    assert result["budgets"][0]["state"] == "APPROVED"
