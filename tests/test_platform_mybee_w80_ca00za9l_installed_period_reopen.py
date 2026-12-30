"""DB-free observer inputs and orchestration; never installed authority proofs."""

import copy
import json
import runpy
import subprocess
from uuid import uuid4

import pytest
import run_mybee_w80_ca00za9l_installed_period_reopen as journey
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref as digest


def observer_inputs():
    config = journey.build_profile("unit-l-only")
    scope = {
        key: config[key]
        for key in ("tenant_id", "company_id", "period_start", "period_end")
    }
    closes, capacities, entries = [], [], []
    for index, state in enumerate(("CLOSED", "REOPENED", "CLOSED")):
        row = {
            **scope,
            "revision": index + 1,
            "supersedes_close_id": closes[-1]["close_id"] if closes else None,
            "close_state": state,
            "roster_hash": "sha256:" + "a" * 64,
            "daily_revision_set_hash": "sha256:" + "b" * 64,
            "policy_hash": "sha256:" + "c" * 64,
            "authority_hash": "sha256:" + "d" * 64,
            "employee_count": 1,
            "unresolved_count": 0,
            **dict.fromkeys(journey.TOTALS, 0),
            "decided_by": config["hr_user"],
            "decision_reason": "Unit declared input" if state == "REOPENED" else None,
        }
        row["semantic_hash"] = digest(
            {"domain": "nex.hr.attendance-period-close.v1", **row}
        )
        row.update(
            close_id=str(uuid4()),
            operation_id=str(uuid4()),
            recorded_at="2026-12-30T00:00:00+00:00",
        )
        closes.append(row)
        if state == "CLOSED":
            capacities.append(
                {
                    **scope,
                    "employee_ref": config["hr_user"],
                    "snapshot_id": str(uuid4()),
                    "close_id": row["close_id"],
                    "close_revision": index + 1,
                    **dict.fromkeys(journey.TOTALS, 0),
                    "completeness_state": "COMPLETE",
                    "day_revision_set_hash": "unit-day-set",
                    "semantic_hash": "unit-snapshot",
                }
            )
        if index:
            entries.append(
                {
                    "operation": "reopen" if index == 1 else "close",
                    "input": {"operation_id": row["operation_id"]},
                    "result": {
                        "close_id": row["close_id"],
                        "revision": row["revision"],
                    },
                }
            )
    config["period_commands"] = entries
    return (
        config,
        {"closes": closes[:1], "capacities": capacities[:1]},
        {"closes": closes, "capacities": capacities},
    )


def test_source_only_profile_and_no_owner_contact(monkeypatch):
    monkeypatch.setattr(
        journey.history,
        "run_acceptance",
        lambda *a, **k: pytest.fail("owner contacted"),
    )
    for execute, env in (
        (False, {}),
        (True, {}),
        (False, {journey.EXECUTION_ENV: "1"}),
    ):
        assert not journey.run_acceptance(env, execute=execute)["executed"]
    config = journey.build_profile("unit-l")
    assert (
        config["screen_sequence_start"] == 1
        and not {"authority_receipt", "period_commands"} & config.keys()
    )


def test_browser_reuses_private_profile_and_numbering(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        journey.history.entry,
        "browser_phase",
        lambda *a, **k: calls.append(k) or {"screenshots": ["one", "two"]},
    )
    config = {"screen_sequence_start": 12}
    journey.browser_phase(config, tmp_path, {}, "restart", "unit")
    assert (
        config["screen_sequence_start"] == 14 and calls[0]["runner"] == journey.RUNNER
    )


@pytest.mark.parametrize(
    "mode",
    [
        "valid",
        "sequence",
        "duplicate-id",
        "duplicate-operation",
        "tenant",
        "actor",
        "revision",
        "parent",
        "unresolved",
        "hash",
        "source",
        "count",
        "duplicate-employee",
        "capacity-tenant",
        "capacity-revision",
        "incomplete",
        "totals",
        "orphan",
        "duplicate-snapshot",
        "original",
        "command",
        "capacity-source",
    ],
)
def test_observer_rejects_drift_and_conflicting_history(mode):
    config, original, rows = observer_inputs()
    original = copy.deepcopy(original)
    if mode == "sequence":
        rows["closes"].pop()
    elif mode == "duplicate-id":
        rows["closes"][1]["close_id"] = rows["closes"][0]["close_id"]
    elif mode == "duplicate-operation":
        rows["closes"][1]["operation_id"] = rows["closes"][0]["operation_id"]
    elif mode == "tenant":
        rows["closes"][1]["tenant_id"] = "OTHER"
    elif mode == "actor":
        rows["closes"][1]["decided_by"] = "OTHER"
    elif mode == "revision":
        rows["closes"][1]["revision"] = 9
    elif mode == "parent":
        rows["closes"][1]["supersedes_close_id"] = None
    elif mode == "unresolved":
        rows["closes"][1]["unresolved_count"] = 1
    elif mode == "hash":
        rows["closes"][1]["semantic_hash"] = "changed"
    elif mode == "source":
        rows["closes"][1]["roster_hash"] = "changed"
        row = rows["closes"][1]
        row["semantic_hash"] = digest(
            {
                "domain": "nex.hr.attendance-period-close.v1",
                **{
                    k: v
                    for k, v in row.items()
                    if k
                    not in ("semantic_hash", "close_id", "operation_id", "recorded_at")
                },
            }
        )
    elif mode == "count":
        rows["capacities"].pop()
    elif mode == "duplicate-employee":
        rows["capacities"].append(copy.deepcopy(rows["capacities"][0]))
    elif mode == "capacity-tenant":
        rows["capacities"][1]["tenant_id"] = "OTHER"
    elif mode == "capacity-revision":
        rows["capacities"][1]["close_revision"] = 2
    elif mode == "incomplete":
        rows["capacities"][1]["completeness_state"] = "UNRESOLVED"
    elif mode == "totals":
        rows["capacities"][1][journey.TOTALS[0]] = 1
    elif mode == "orphan":
        rows["capacities"].append(
            {**rows["capacities"][0], "close_id": "orphan", "snapshot_id": "orphan"}
        )
    elif mode == "duplicate-snapshot":
        rows["capacities"][1]["snapshot_id"] = rows["capacities"][0]["snapshot_id"]
    elif mode == "original":
        original["closes"][0]["recorded_at"] = "changed"
    elif mode == "command":
        config["period_commands"][0]["result"]["close_id"] = "other"
    elif mode == "capacity-source":
        rows["capacities"][1]["day_revision_set_hash"] = "changed"
    if mode == "valid":
        assert journey.validate_rows(original, config)["status"] == "PASS"
        assert journey.validate_rows(rows, config, original=original)[
            "snapshot_hash"
        ] == digest(rows)
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_L_"):
            journey.validate_rows(rows, config, original=original)


@pytest.mark.parametrize(
    "mode", ["pass", "original-mutated", "restart-mutated", "replay-mutated"]
)
def test_hooks_preserve_original_before_freeze_and_all_history_after_restart(
    monkeypatch, tmp_path, mode
):
    config, original, final = observer_inputs()
    entries = config.pop("period_commands")
    phases, observations = [], []

    def observe(*args):
        observations.append(True)
        result = copy.deepcopy(original if len(observations) == 1 else final)
        if (
            mode == "original-mutated"
            and len(observations) == 2
            or mode == "restart-mutated"
            and len(observations) == 3
            or mode == "replay-mutated"
            and len(observations) == 4
        ):
            result["capacities"][-1]["semantic_hash"] = "changed"
            if mode == "original-mutated":
                result["closes"][0]["recorded_at"] = "changed"
        return result

    def browser(*args):
        phases.append(args[3])
        return {"entries": entries}

    def execute(env, **kwargs):
        assert (
            env[journey.history.EXECUTION_ENV] == "1"
            and kwargs["profile_builder"] is journey.build_profile
        )
        assert kwargs["image_report"] == tmp_path
        args = {
            "values": {},
            "config": config,
            "profile": tmp_path,
            "environ": {},
            "passwords": {"hr": "unit"},
        }
        assert kwargs["after_initial_close_hook"](**args)["original_immutable"]
        assert config["expected_close_id"] == final["closes"][-1]["close_id"]
        assert kwargs["after_restart_hook"](**args)["replay_no_duplicate"]
        return {"status": "UNIT_ONLY"}

    monkeypatch.setattr(journey, "period_rows", observe)
    monkeypatch.setattr(journey, "browser_phase", browser)
    monkeypatch.setattr(journey.history, "run_acceptance", execute)
    if mode == "pass":
        assert (
            journey.run_acceptance(
                {journey.EXECUTION_ENV: "1"}, execute=True, image_report=tmp_path
            )["stage_b_entry"]
            == "BLOCK"
        )
        assert phases == ["reopen-reclose", "restart"]
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_L_"):
            journey.run_acceptance(
                {journey.EXECUTION_ENV: "1"}, execute=True, image_report=tmp_path
            )


def test_read_only_observation_has_explicit_scope_and_order(monkeypatch):
    calls = []
    monkeypatch.setattr(journey, "read_rows", lambda *a: calls.append(a) or [])
    config = journey.build_profile("unit-l")
    assert journey.period_rows({"urls": {"nex-hr": "unit-private"}}, config) == {
        "closes": [],
        "capacities": [],
    }
    assert len(calls) == 2 and all(
        call[1].startswith("SELECT to_jsonb(c)")
        and "WHERE tenant_id=%s AND company_id=%s AND period_start=%s AND period_end=%s"
        in call[1]
        for call in calls
    )
    assert calls[0][2] == tuple(
        config[k] for k in ("tenant_id", "company_id", "period_start", "period_end")
    )


def test_browser_decision_binding_without_network():
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """
import assert from 'node:assert/strict';
import {requireDecision,requireHistory} from './apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9lPeriodReopen.mjs';
const config={tenant_id:'UNIT'},input={company_id:'company',period_start:'2026-11-01',period_end:'2026-11-30'};
const result={...input,tenant_id:'UNIT',close_id:'11111111-1111-4111-8111-111111111111',revision:2,close_state:'REOPENED',replayed:false};
requireDecision(result,input,config,'reopen');
requireDecision({...result,replayed:true},input,config,'reopen',result);
requireDecision({...result,close_state:'CLOSED'},input,config,'close');
for (const change of [{tenant_id:'other'},{company_id:'other'},{period_start:'other'},{period_end:'other'},{close_id:'bad'},{revision:0},{revision:1.5},{close_state:'CLOSED'},{replayed:true}]) assert.throws(()=>requireDecision({...result,...change},input,config,'reopen'),/BINDING_DIFFERS/);
assert.throws(()=>requireDecision({...result,replayed:true,revision:3},input,config,'reopen',result),/BINDING_DIFFERS/);
const history={schema_version:'hr.attendance-period-history.v1',tenant_id:'UNIT',company_id:'company',items:[{period_start:input.period_start,period_end:input.period_end,close_id:result.close_id}]};
assert.equal(requireHistory(history,input,'UNIT'),history.items);
for (const change of [{schema_version:'other'},{tenant_id:'other'},{company_id:'other'},{items:null},{items:[{period_start:'other',period_end:input.period_end}]},{items:[{period_start:input.period_start,period_end:'other'}]}]) assert.throws(()=>requireHistory({...history,...change},input,'UNIT'),/HISTORY_SCOPE_DIFFERS/);
console.log('period_decision_unit=pass');
""",
        ],
        cwd=journey.ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "period_decision_unit=pass"


def test_cli_source_only_and_refuses_receipt_overwrite(monkeypatch, tmp_path, capsys):
    path = tmp_path / "receipt.json"
    monkeypatch.setattr(
        "sys.argv",
        ["runner", "--report", str(path), "--env-file", str(tmp_path / "env")],
    )
    monkeypatch.setattr(journey, "load_env_file", lambda *a: None)
    monkeypatch.setattr(
        journey, "run_acceptance", lambda *a, **k: {"status": "SOURCE_ADMITTED"}
    )
    assert (
        journey.main() == 0
        and json.loads(path.read_text())["status"] == "SOURCE_ADMITTED"
    )
    assert "source_admitted" in capsys.readouterr().out
    with pytest.raises(ValueError, match="Preserve previous"):
        journey.main()


def test_script_entrypoint_source_only(monkeypatch, tmp_path):
    path = tmp_path / "receipt.json"
    monkeypatch.delenv(journey.EXECUTION_ENV, raising=False)
    monkeypatch.setattr("sys.argv", ["runner", "--report", str(path)])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(journey.Path(journey.__file__)), run_name="__main__")
    assert exit_info.value.code == 0 and not json.loads(path.read_text())["executed"]
