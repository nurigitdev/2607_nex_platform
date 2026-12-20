from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/deployment"))

import mybee_m1_product_acceptance_support as support
import run_mybee_w80_ca00f5_split_live_journeys as acceptance


def test_source_admission_requires_both_independent_product_capabilities():
    result = acceptance.run_split_live_journeys({}, execute=False)
    assert result["status"] == "SOURCE_ADMITTED"
    assert result["active_capabilities"] == [
        "FINANCE.COST_ALLOCATION.RUN",
        "FINANCE.VOUCHER.APPROVE_AND_POST",
    ]
    assert result["journal_and_allocation_are_independent"] is True
    assert result["scenario_product_residue"] == []


def test_split_prompts_keep_journal_and_allocation_responsibilities_separate():
    baseline = support.load_acceptance_baseline()
    journal = support.build_journal_prompt(baseline, transaction_index=0)
    allocation = support.build_accounting_allocation_prompt(
        baseline,
        company_id=baseline["company"]["company_id"],
        journal_id="11111111-1111-4111-8111-111111111111",
        source_record_line_ref="expense-line-1",
    )
    assert "배부를 수행하지 마" in journal
    assert "전표" in journal
    assert "새 전표를 생성하지 말고" in allocation
    assert baseline["allocation"]["source_kind"] == "SERVICE"
    assert "source_kind는 SERVICE" in allocation
    assert "40.000000000000%" in allocation
    assert "60.000000000000%" in allocation
    assert "finance:allocation:execute" in support._OA_SCOPES["business_approver"]
    assert "finance:allocation:execute" not in support._OA_SCOPES["requester"]


def test_live_checks_require_one_journal_then_one_conserved_allocation():
    baseline = support.load_acceptance_baseline()
    database = {
        "execution_count": 2,
        "agent_result_count": 2,
        "acknowledged_delivery_count": 2,
        "approval_decision_count": 3,
        "voucher_candidate_count": 1,
        "journal_count": 1,
        "allocation_batch_count": 1,
        "allocation_line_count": 2,
        "pnl_projection_count": 2,
        "first_batch_allocated_total": "13502000.0000",
        "first_batch_unallocated_total": "0.0000",
        "first_batch_project_amounts": ["5400800.0000", "8101200.0000"],
    }
    checks = acceptance._live_checks(
        database=database,
        before_allocation={
            "journal_count": 1,
            "allocation_batch_count": 0,
            "pnl_projection_count": 0,
        },
        baseline=baseline,
    )
    assert all(checks.values())
    database["allocation_batch_count"] = 2
    assert not all(
        acceptance._live_checks(
            database=database,
            before_allocation={
                "journal_count": 1,
                "allocation_batch_count": 0,
                "pnl_projection_count": 0,
            },
            baseline=baseline,
        ).values()
    )


def test_browser_invocation_rejects_invalid_output(monkeypatch):
    monkeypatch.setattr(
        acceptance.subprocess,
        "run",
        lambda *args, **kwargs: type(
            "Completed", (), {"stdout": "not-json\n", "returncode": 1}
        )(),
    )
    with pytest.raises(acceptance.SplitLiveJourneyError):
        acceptance._invoke_playwright({}, [])


def test_public_browser_evidence_removes_runtime_payload():
    value = {
        "journal": {"status": "PASS", "runtime": {"secret": "raw"}},
        "allocation": {"status": "PASS", "checks": {"ok": True}},
    }
    assert acceptance._public_browser(value) == {
        "journal": {"status": "PASS"},
        "allocation": {"status": "PASS", "checks": {"ok": True}},
    }
    assert "raw" not in json.dumps(acceptance._public_browser(value))


def test_split_screen_evidence_admits_four_explicit_manifests(tmp_path):
    screen_root = tmp_path / "w80-split-screens"
    screen_root.mkdir(parents=True)
    contracts = {
        "w80-journal": [
            "SUBMITTER_WORKSPACE_READY",
            "REQUEST_ADMITTED",
            "APPROVAL_RECORDED",
            "APPROVAL_RECORDED",
            "APPROVAL_RECORDED",
            "RESULT_RENDERED",
        ],
        "w80-allocation": [
            "SUBMITTER_WORKSPACE_READY",
            "REQUEST_ADMITTED",
            "RESULT_RENDERED",
        ],
        "w80-journal-recovery": ["RESULT_RECOVERED"],
        "w80-allocation-recovery": ["RESULT_RECOVERED"],
    }
    for prefix, states in contracts.items():
        captures = []
        for index, state in enumerate(states, start=1):
            file_name = f"mybee-m1-{prefix}-{index:02d}.png"
            content = f"{prefix}:{state}".encode()
            (screen_root / file_name).write_bytes(content)
            captures.append(
                {
                    "stage": state.lower(),
                    "file": file_name,
                    "size_bytes": len(content),
                    "sha256": f"sha256:{hashlib.sha256(content).hexdigest()}",
                    "expected_state": state,
                    "assertion": "semantic-state-visible",
                }
            )
        (screen_root / f"mybee-m1-{prefix}-screen-manifest.json").write_text(
            json.dumps(
                {
                    "schema_version": acceptance.m1_acceptance.SCREEN_EVIDENCE_SCHEMA_VERSION,
                    "capture_count": len(captures),
                    "captures": captures,
                }
            ),
            encoding="utf-8",
        )

    session_root = tmp_path / "diagnostics/session"
    session_root.mkdir(parents=True)
    result = acceptance.m1_acceptance._collect_playwright_screen_evidence(
        root=tmp_path,
        session_root=session_root,
        source_root=screen_root,
        manifest_names=tuple(
            f"mybee-m1-{prefix}-screen-manifest.json" for prefix in contracts
        ),
        required_state_counts={
            "SUBMITTER_WORKSPACE_READY": 2,
            "REQUEST_ADMITTED": 2,
            "APPROVAL_RECORDED": 3,
            "RESULT_RENDERED": 2,
            "RESULT_RECOVERED": 2,
        },
    )

    assert result["status"] == "PASS"
    assert result["manifest_count"] == 4
    assert result["capture_count"] == 11
    assert result["state_counts"]["RESULT_RECOVERED"] == 2


def test_execute_composes_two_independent_product_journeys_and_restart(
    tmp_path, monkeypatch
):
    baseline = support.load_acceptance_baseline()
    expected = baseline["expected_first_result"]
    database = {
        "execution_count": 2,
        "agent_result_count": 2,
        "acknowledged_delivery_count": 2,
        "approval_decision_count": 3,
        "voucher_candidate_count": 1,
        "journal_count": 1,
        "allocation_batch_count": 1,
        "allocation_line_count": 2,
        "pnl_projection_count": 2,
        "first_batch_allocated_total": expected["allocated_amount"],
        "first_batch_unallocated_total": expected["unallocated_amount"],
        "first_batch_project_amounts": expected["project_amounts"],
    }
    isolation = {"handles": ("ae", "eos"), "evidence": {"isolated": True}}
    monkeypatch.setattr(acceptance, "load_acceptance_baseline", lambda: baseline)
    monkeypatch.setattr(
        acceptance.m1_acceptance,
        "_semantic_calibration_json",
        lambda **_kwargs: "[]",
    )
    monkeypatch.setattr(
        acceptance.m1_acceptance,
        "_prepare_isolated_database_environment",
        lambda env: (dict(env), isolation),
    )
    monkeypatch.setattr(
        acceptance, "seed_acceptance_authority", lambda *_args, **_kwargs: {"seed": True}
    )
    monkeypatch.setattr(
        acceptance,
        "wait_for_installed_authority",
        lambda *_args, **_kwargs: {"synchronized": True},
    )

    browser_calls = 0

    def browser(_env, *, mode, **_kwargs):
        nonlocal browser_calls
        browser_calls += 1
        if browser_calls == 1:
            return {"status": "FAIL", "failure_code": "journal-denied"}
        return {
            "status": "PASS",
            "runtime": {
                "interaction_id": f"interaction-{mode}",
                "result_projection": {
                    "result": {"result_hash": f"sha256:{'a' if mode == 'journal' else 'b'}" + "0" * 63}
                },
            },
        }

    monkeypatch.setattr(acceptance, "_run_browser", browser)
    monkeypatch.setattr(
        acceptance,
        "_wait_for_journal_identity",
        lambda *_args, **_kwargs: {
            "company_id": "company-1",
            "journal_id": "journal-1",
            "source_record_line_ref": "line-1",
        },
    )
    monkeypatch.setattr(
        acceptance,
        "_eos_counts",
        lambda *_args, **_kwargs: {
            "journal_count": 1,
            "allocation_batch_count": 0,
            "pnl_projection_count": 0,
        },
    )
    monkeypatch.setattr(
        acceptance.m1_acceptance,
        "_database_projection",
        lambda *_args, **_kwargs: dict(database),
    )

    def recovery(_env, *, mode, **_kwargs):
        return {
            "status": "PASS",
            "runtime": {
                "result_projection": {
                    "result": {"result_hash": f"sha256:{'a' if mode == 'journal' else 'b'}" + "0" * 63}
                }
            },
        }

    monkeypatch.setattr(acceptance, "_run_browser_recovery", recovery)
    monkeypatch.setattr(
        acceptance.m1_acceptance,
        "_collect_live_journey_diagnostics",
        lambda *_args, **kwargs: {
            "status": "PASS",
            "required_state_counts": kwargs["screen_required_state_counts"],
        },
    )
    monkeypatch.setattr(
        acceptance.m1_acceptance,
        "_drop_isolated_database_schemas",
        lambda handles: {"zero_residue": True, "handles": list(handles)},
    )
    monkeypatch.setattr(
        acceptance.installed, "_write_report", lambda *_args, **_kwargs: None
    )

    def installed_runtime(_env, *, live_hook, post_restart_hook, finalization_hook, **_kwargs):
        values = {
            "urls": {"nex-eos": "postgresql://eos"},
            "runtime_env": {},
            "root": tmp_path,
        }
        with pytest.raises(acceptance.SplitLiveJourneyError, match="Journal Playwright"):
            live_hook(**values)
        return {
            "status": "PASS",
            "live": live_hook(**values),
            "post_restart": post_restart_hook(**values),
            "finalization": finalization_hook(**values),
        }

    monkeypatch.setattr(
        acceptance.installed,
        "execute_canonical_platform_acceptance",
        installed_runtime,
    )
    result = acceptance._execute(
        {
            "NEX_MYBEE_W80_SPLIT_SCREENSHOT_DIR": str(tmp_path / "screens"),
            acceptance.PROGRESS_ACCEPTANCE_ENV: "1",
        },
        root=tmp_path,
    )

    assert result["status"] == "PASS"
    assert result["zero_residue"] is True
    assert result["live"]["checks"]["one_immutable_journal"] is True
    assert result["post_restart"]["checks"]["allocation_not_duplicated"] is True
    assert (
        result["finalization"]["required_state_counts"]["EXECUTION_PROGRESS_VISIBLE"]
        == 2
    )


def test_execute_failure_and_public_runner_receipt_are_bounded(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(acceptance, "_source_admission", lambda _root: {"source": True})
    monkeypatch.setattr(
        acceptance,
        "_execute",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("failed")),
    )
    result = acceptance.run_split_live_journeys(
        {acceptance.EXECUTION_ENV: "1"}, execute=True, root=tmp_path
    )
    assert result["status"] == "FAIL"
    assert result["issues"] == ["failed"]
    assert result["secret_included"] is False


def test_source_admission_fails_closed_for_runner_command_capability_and_residue(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        acceptance.installed,
        "_source_admission",
        lambda _root: {"source_admitted": True},
    )
    monkeypatch.setattr(acceptance, "PLAYWRIGHT_RUNNER", tmp_path / "missing.mjs")
    with pytest.raises(acceptance.SplitLiveJourneyError, match="runner is missing"):
        acceptance._source_admission(tmp_path)

    runner = tmp_path / "runner.mjs"
    runner.write_text("console.log('pass')\n")
    monkeypatch.setattr(acceptance, "PLAYWRIGHT_RUNNER", runner)
    package = tmp_path / "apps/nex-ae-web/package.json"
    package.parent.mkdir(parents=True)
    package.write_text(json.dumps({"scripts": {}}))
    with pytest.raises(acceptance.SplitLiveJourneyError, match="not registered"):
        acceptance._source_admission(tmp_path)

    package.write_text(
        json.dumps({"scripts": {"smoke:mybee-w80-ca00f5-split-journey": "node x"}})
    )
    monkeypatch.setattr(
        acceptance,
        "load_product_capability_registry",
        lambda _env: SimpleNamespace(registrations=()),
    )
    with pytest.raises(acceptance.SplitLiveJourneyError, match="not ACTIVE"):
        acceptance._source_admission(tmp_path)

    registrations = tuple(
        SimpleNamespace(capability_id=value, capability={"status": "ACTIVE"})
        for value in (
            "FINANCE.VOUCHER.APPROVE_AND_POST",
            "FINANCE.COST_ALLOCATION.RUN",
        )
    )
    monkeypatch.setattr(
        acceptance,
        "load_product_capability_registry",
        lambda _env: SimpleNamespace(registrations=registrations),
    )
    baseline = support.load_acceptance_baseline()
    monkeypatch.setattr(acceptance, "load_acceptance_baseline", lambda: baseline)
    product = tmp_path / "services/nex-ae-api/leaked.py"
    product.parent.mkdir(parents=True)
    product.write_text(str(baseline["tenant"]["tenant_id"]))
    (tmp_path / "domains/mybee").mkdir(parents=True)
    with pytest.raises(acceptance.SplitLiveJourneyError, match="leaked"):
        acceptance._source_admission(tmp_path)


def test_execute_preserves_zero_residue_status_when_runtime_fails(
    tmp_path, monkeypatch
):
    baseline = support.load_acceptance_baseline()
    monkeypatch.setattr(acceptance, "load_acceptance_baseline", lambda: baseline)
    monkeypatch.setattr(
        acceptance.m1_acceptance,
        "_semantic_calibration_json",
        lambda **_kwargs: "[]",
    )
    monkeypatch.setattr(
        acceptance.m1_acceptance,
        "_prepare_isolated_database_environment",
        lambda env: (dict(env), {"handles": (), "evidence": {}}),
    )
    monkeypatch.setattr(
        acceptance.installed,
        "execute_canonical_platform_acceptance",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("runtime failed")),
    )
    monkeypatch.setattr(
        acceptance.m1_acceptance,
        "_drop_isolated_database_schemas",
        lambda _handles: {"zero_residue": True},
    )
    with pytest.raises(acceptance.SplitLiveJourneyError, match="zero_residue=True"):
        acceptance._execute(
            {"NEX_MYBEE_W80_SPLIT_SCREENSHOT_DIR": str(tmp_path / "screens")},
            root=tmp_path,
        )


def test_execute_rejects_cleanup_residue_without_runtime_error(tmp_path, monkeypatch):
    baseline = support.load_acceptance_baseline()
    monkeypatch.setattr(acceptance, "load_acceptance_baseline", lambda: baseline)
    monkeypatch.setattr(
        acceptance.m1_acceptance,
        "_semantic_calibration_json",
        lambda **_kwargs: "[]",
    )
    monkeypatch.setattr(
        acceptance.m1_acceptance,
        "_prepare_isolated_database_environment",
        lambda env: (dict(env), {"handles": (), "evidence": {}}),
    )
    monkeypatch.setattr(
        acceptance.installed,
        "execute_canonical_platform_acceptance",
        lambda *_args, **_kwargs: {},
    )
    monkeypatch.setattr(
        acceptance.m1_acceptance,
        "_drop_isolated_database_schemas",
        lambda _handles: {"zero_residue": False},
    )
    with pytest.raises(acceptance.SplitLiveJourneyError, match="did not converge"):
        acceptance._execute(
            {"NEX_MYBEE_W80_SPLIT_SCREENSHOT_DIR": str(tmp_path / "screens")},
            root=tmp_path,
        )


def test_browser_helpers_bind_roles_prompt_and_recovery(monkeypatch):
    baseline = support.load_acceptance_baseline()
    passwords = {
        "requester": "requester-password",
        "business_approver": "business-password",
        "accounting_approver": "accounting-password",
    }
    calls = []
    monkeypatch.setattr(
        acceptance,
        "_invoke_playwright",
        lambda env, arguments: calls.append((dict(env), list(arguments))) or {"status": "PASS"},
    )
    assert acceptance._run_browser(
        {},
        mode="journal",
        prompt="journal prompt",
        baseline=baseline,
        submitter_role="requester",
        passwords=passwords,
    )["status"] == "PASS"
    assert acceptance._run_browser_recovery(
        {},
        mode="allocation",
        interaction_id="interaction-1",
        baseline=baseline,
        submitter_role="business_approver",
        passwords=passwords,
    )["status"] == "PASS"
    assert calls[0][0]["NEX_MYBEE_W80_SPLIT_PROMPT"] == "journal prompt"
    assert calls[1][0]["NEX_MYBEE_W80_SPLIT_RECOVERY_INTERACTION_ID"] == "interaction-1"
    assert calls[1][1] == ["--recovery"]


def test_playwright_success_and_inconsistent_status(monkeypatch):
    monkeypatch.setattr(
        acceptance.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            stdout=json.dumps({"status": "PASS"}), returncode=0
        ),
    )
    assert acceptance._invoke_playwright({}, ["--recovery"]) == {"status": "PASS"}
    monkeypatch.setattr(
        acceptance.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            stdout=json.dumps({"status": "PASS"}), returncode=1
        ),
    )
    with pytest.raises(acceptance.SplitLiveJourneyError, match="inconsistent"):
        acceptance._invoke_playwright({}, [])


def test_database_identity_and_counts_dispose_engines(monkeypatch):
    class Result:
        def __init__(self, row):
            self.row = row

        def one_or_none(self):
            return self.row

        def one(self):
            return self.row

    class Connection:
        def __init__(self, rows):
            self.rows = iter(rows)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def execute(self, *_args, **_kwargs):
            return Result(next(self.rows))

    class Engine:
        def __init__(self, rows):
            self.rows = rows
            self.disposed = False

        def connect(self):
            return Connection(self.rows)

        def dispose(self):
            self.disposed = True

    engines = iter((Engine([("company", "journal", "line")]), Engine([(1, 0, 0)])))
    monkeypatch.setattr(acceptance, "create_engine", lambda *_args, **_kwargs: next(engines))
    monkeypatch.setattr(acceptance, "sqlalchemy_database_url", lambda value: value)
    assert acceptance._wait_for_journal_identity("db", tenant_id="VO00") == {
        "company_id": "company",
        "journal_id": "journal",
        "source_record_line_ref": "line",
    }
    assert acceptance._eos_counts("db", tenant_id="VO00") == {
        "journal_count": 1,
        "allocation_batch_count": 0,
        "pnl_projection_count": 0,
    }


def test_missing_journal_identity_and_cli_result(monkeypatch, tmp_path, capsys):
    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def execute(self, *_args, **_kwargs):
            return SimpleNamespace(one_or_none=lambda: None)

    engine = SimpleNamespace(connect=lambda: Connection(), dispose=lambda: None)
    monkeypatch.setattr(acceptance, "create_engine", lambda *_args, **_kwargs: engine)
    monkeypatch.setattr(acceptance, "sqlalchemy_database_url", lambda value: value)
    with pytest.raises(acceptance.SplitLiveJourneyError, match="not materialized"):
        acceptance._wait_for_journal_identity("db", tenant_id="VO00")

    monkeypatch.setattr(
        acceptance,
        "run_split_live_journeys",
        lambda *_args, **_kwargs: {"status": "SOURCE_ADMITTED"},
    )
    monkeypatch.setattr(
        acceptance.installed, "_write_report", lambda *_args, **_kwargs: None
    )
    assert acceptance.main(("--summary", "--report", str(tmp_path / "report.json"))) == 0
    assert "source_admitted" in capsys.readouterr().out
