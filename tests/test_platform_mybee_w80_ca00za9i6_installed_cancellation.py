"""DB-free runner contract tests, never installed authority or acceptance."""

import json
import runpy
import subprocess
from datetime import date, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
import run_mybee_w80_ca00za9i6_installed_cancellation as journey


def test_guard_profile_and_sequential_screen_input(monkeypatch):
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
        assert journey.run_acceptance(env, execute=execute)["executed"] is False
    config = journey.build_profile("unit-i6")
    assert config["screen_sequence_start"] == 1 and len(config["leave_classes"]) == 5
    assert config["leave_definition_id"] == config["definition_id"]
    assert date.fromisoformat(config["leave_end"]) - date.fromisoformat(
        config["leave_start"]
    ) == timedelta(days=1)
    assert (
        date.fromisoformat(config["entitlement_end"])
        - date.fromisoformat(config["entitlement_start"])
    ).days == 364
    for key in (
        "cancel_policy_id",
        "cancel_rules_id",
        "cancel_definition_id",
        "leave_definition_id",
    ):
        UUID(config[key])
    assert not any(
        key in config for key in ("authority_receipt", "approval_proof", "originals")
    )


def test_browser_reuses_entry_with_private_inputs_and_advances_only_recorded_screens(
    monkeypatch, tmp_path
):
    calls = []
    monkeypatch.setattr(
        journey.history.entry,
        "browser_phase",
        lambda *a, **k: (
            calls.append((a, k))
            or {"status": "UNIT_ONLY", "screenshots": ["one", "two"]}
        ),
    )
    config = {"screen_sequence_start": 10}
    assert (
        journey.browser_phase(config, tmp_path, {}, "provision", "unit-private")[
            "status"
        ]
        == "UNIT_ONLY"
    )
    assert (
        config["screen_sequence_start"] == 12
        and calls[0][1]["runner"] == journey.RUNNER
    )


def test_read_rows_is_bounded_read_only_and_parameterized(monkeypatch):
    queries = []

    class Connection:
        read_only = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, statement, params=None):
            assert self.read_only
            queries.append((statement, params))
            return [({"tenant_id": "CASE"},)]

    monkeypatch.setattr(journey, "psycopg_database_url", lambda value: value)
    monkeypatch.setattr(journey.psycopg, "connect", lambda value: Connection())
    assert journey.read_rows("unit", "SELECT input WHERE tenant_id=%s", ("CASE",)) == [
        {"tenant_id": "CASE"}
    ]
    assert queries[0] == ("SET LOCAL statement_timeout = '5s'", None)
    assert queries[1][1] == ("CASE",)


def test_original_snapshot_excludes_compensation_without_changing_originals(
    monkeypatch,
):
    calls = []
    monkeypatch.setattr(
        journey, "read_rows", lambda *a: calls.append(a) or [{"input": 1}]
    )
    result = journey.original_snapshot(
        {"urls": {"nex-eos": "eos", "nex-hr": "hr"}},
        {"tenant_id": "UPPER", "originals": [{"document_id": "id"}]},
    )
    assert result["documents"].startswith("sha256:")
    assert calls[0][2] == ("UPPER", ["id"])
    assert "'RESERVE','USE'" in calls[1][1] and "RELEASE" not in calls[1][1]


@pytest.mark.parametrize(
    "mode", ["valid", "pending", "missing", "hash", "attempts", "timeout"]
)
def test_actual_block_observer_refuses_missing_changed_or_unbounded_results(
    monkeypatch, mode
):
    row = {
        "event_id": "event",
        "event_payload_hash": "hash",
        "delivery_state": "BLOCKED",
        "attempt_count": 5,
        "last_error_code": "UNAVAILABLE",
    }
    expected = dict(row)
    if mode == "hash":
        row["event_payload_hash"] = "changed"
    if mode == "attempts":
        row["attempt_count"] = 4
    rows = (
        iter(([{**row, "delivery_state": "PENDING"}], [row]))
        if mode == "pending"
        else None
    )
    monkeypatch.setattr(
        journey,
        "read_rows",
        lambda *a: next(rows) if rows else ([] if mode == "missing" else [row]),
    )
    monkeypatch.setattr(journey.time, "sleep", lambda *a: None)
    if mode == "timeout":
        ticks = iter((0, 10))
        monkeypatch.setattr(journey.time, "monotonic", lambda: next(ticks))
    args = (
        {"urls": {"nex-eos": "unit"}},
        {"tenant_id": "tenant", "fault_cancellation": {"status": expected}},
    )
    if mode in {"valid", "pending"}:
        assert journey.blocked_event(*args)["attempt_count"] == 5
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_I6"):
            journey.blocked_event(*args, timeout_seconds=1)


@pytest.mark.parametrize(
    "mode", ["valid", "exchange", "token", "status", "basis", "balance", "reserved"]
)
def test_balance_observation_uses_signed_exchange_and_proven_owner_projection(
    monkeypatch, tmp_path, mode
):
    balance = {
        "basis": "PROVEN_ENTITLEMENT_ONLY",
        "available_minutes": 1440,
        "usable_minutes": 1440,
        "reserved_minutes": 0,
    }
    if mode == "basis":
        balance["basis"] = "UNPROVEN"
    if mode == "balance":
        balance["available_minutes"] = 1300
    if mode == "reserved":
        balance["reserved_minutes"] = 1
    replies = iter(
        (
            (
                403 if mode == "exchange" else 200,
                {} if mode == "token" else {"access_token": "UNIT_NOT_A_SIGNED_PROOF"},
            ),
            (503 if mode == "status" else 200, balance),
        )
    )
    calls = []
    monkeypatch.setattr(
        journey.history.installed,
        "_https_json",
        lambda *a, **k: calls.append((a, k)) or next(replies),
    )
    values = {
        "runtime_dir": tmp_path,
        "materials": {
            "nex-ae-api": SimpleNamespace(
                credential_id="unit", client_secret="private-unit"
            )
        },
    }
    config = {
        "tenant_id": "tenant",
        "company_id": "company",
        "hr_user": "employee",
        "leave_classes": ["ANNUAL_LEAVE"],
        "opening_minutes": 1440,
    }
    if mode == "valid":
        assert journey.signed_balances(values, config)["read_only_observation"] is True
        assert calls[0][1]["body"]["audience"] == "nex-hr"
        assert "employee_ref=employee" in calls[1][0][1]
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_I6"):
            journey.signed_balances(values, config)


@pytest.mark.parametrize(
    "mode",
    [
        "valid",
        "browser-fail",
        "restart-drift",
        "replay-drift",
        "original-drift",
        "no-image-arguments",
    ],
)
def test_hooks_preserve_composition_restore_owner_on_failure_and_refuse_drift(
    monkeypatch, tmp_path, mode
):
    phases, operations = [], []
    config = {"tenant_id": "tenant", "screen_sequence_start": 1}
    values = {"runtime_env": {}, "urls": {"nex-hr": "hr", "nex-eos": "eos"}}
    monkeypatch.setattr(
        journey.history.installed,
        "_compose",
        lambda *a, **k: operations.append(k["arguments"]),
    )

    def browser(cfg, profile, env, phase, password):
        phases.append(phase)
        if mode == "browser-fail" and phase == "fault":
            raise RuntimeError("HR_SETUP_UNIT_BROWSER_FAILURE")
        return {
            "status": "UNIT_ONLY",
            "originals": [{"document_id": "original"}],
            "cancellation": {"document_id": "cancel", "status": {"event_id": "event"}},
            "retry_command": {"request_id": "request"},
            "status_receipt": {"event_id": "event"},
        }

    monkeypatch.setattr(journey, "browser_phase", browser)
    monkeypatch.setattr(
        journey, "blocked_event", lambda *a, **k: {"delivery_state": "BLOCKED"}
    )
    monkeypatch.setattr(journey, "signed_balances", lambda *a: {"scope": "UNIT_ONLY"})
    original_calls = []

    def originals(*args):
        original_calls.append(True)
        return {
            "hash": "changed"
            if mode == "original-drift" and len(original_calls) > 1
            else "stable"
        }

    monkeypatch.setattr(journey, "original_snapshot", originals)
    snapshots = []

    def ledger(*args):
        snapshots.append(True)
        changed = (mode == "restart-drift" and len(snapshots) == 2) or (
            mode == "replay-drift" and len(snapshots) == 4
        )
        return {"digest": "changed" if changed else "stable"}

    monkeypatch.setattr(journey.history, "row_snapshot", ledger)

    def installed(env, **kwargs):
        assert env[journey.history.EXECUTION_ENV] == "1"
        assert kwargs["profile_builder"] == journey.build_profile
        assert kwargs.get("image_report") == (
            None if mode == "no-image-arguments" else "images"
        )
        args = {
            "values": values,
            "config": config,
            "profile": tmp_path,
            "passwords": {
                "admin": "private-admin",
                "hr": "private-hr",
                "reviewer": "private-reviewer",
            },
            "environ": {},
        }
        kwargs["after_setup_hook"](**args)
        kwargs["after_restart_hook"](**args)
        return {"status": "UNIT_ONLY", "actual_compose": False}

    monkeypatch.setattr(journey.history, "run_acceptance", installed)
    args = (
        {}
        if mode == "no-image-arguments"
        else {"image_report": "images", "ae_image_report": "ae"}
    )
    if mode in {"valid", "no-image-arguments"}:
        result = journey.run_acceptance(
            {journey.EXECUTION_ENV: "1"}, execute=True, **args
        )
        assert (
            result["status"] == "UNIT_ONLY"
            and result["parent_a9_installed_acceptance"] == "NOT_GRANTED"
        )
        assert phases == [
            "provision",
            "originals",
            "normal",
            "fault",
            "recover",
            "replay",
        ]
    else:
        with pytest.raises(RuntimeError, match="HR_(HISTORY|SETUP)"):
            journey.run_acceptance({journey.EXECUTION_ENV: "1"}, execute=True, **args)
    assert operations[-1] == (
        "up",
        "-d",
        "--wait",
        "--wait-timeout",
        "120",
        "nex-hr",
        "nex-eos-outbox-publisher",
    )
    assert ("stop", "nex-eos-outbox-publisher") in operations


def test_public_selector_helpers_never_invent_authority_or_reuse_fully_cancelled_days():
    script = """
import assert from 'node:assert/strict';
import {selectedApprovers,cancellationInput,requireLeaveDefinition} from './apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9i6Cancellation.mjs';
const definition={definition_id:'existing',document_type_code:'HR.LEAVE.REQUEST',template_definition:{fields:[{key:'leave_class',options:['ANNUAL_LEAVE']}]}};
assert.equal(requireLeaveDefinition({items:[definition]},{leave_definition_id:'existing',leave_classes:['ANNUAL_LEAVE']}),definition);
assert.throws(()=>requireLeaveDefinition({items:[]},{leave_definition_id:'existing',leave_classes:['ANNUAL_LEAVE']}));
assert.throws(()=>requireLeaveDefinition({items:[definition]},{leave_definition_id:'existing',leave_classes:['SUMMER_LEAVE']}));
const stage={stage_order:1,line_type:'APPROVAL',candidates:[{subject_id:'leader'}]};
assert.deepEqual(selectedApprovers({required_stages:[stage,{stage_order:2,line_type:'CONSENT',candidates:[]}]},'leader'),[{stage_order:1,subject_id:'leader'}]);
assert.throws(()=>selectedApprovers({required_stages:[]},'leader'));
assert.throws(()=>selectedApprovers({required_stages:[stage]},'other'));
const original={document_id:'o',document_revision:3,document_content_hash:'hash',days:[{effect_id:'x',application_state:'APPLIED',remaining_minutes:240},{effect_id:'y',application_state:'PENDING',remaining_minutes:480}]};
assert.deepEqual(cancellationInput(original).targets,[{original_effect_id:'x',quantity_minutes:240}]);
assert.equal(cancellationInput(original,{firstOnly:true,minutes:60}).targets[0].quantity_minutes,60);
for(const minutes of [0,-1,300,1.5]) assert.throws(()=>cancellationInput(original,{minutes}));
assert.throws(()=>cancellationInput({...original,days:[]}));
console.log('selectors_unit=pass');
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=journey.ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "selectors_unit=pass"
    source = journey.RUNNER.read_text()
    assert "page.route(" not in source and "route.fulfill(" not in source
    assert 'transaction_type: "DOCUMENT_SIGNOFF"' in source
    assert 'transaction_type: "HR.LEAVE.CANCEL"' not in source
    assert "CANCELLATION_SUBMIT_FAILED:${response.status()}" in source
    assert 'getByLabel(/^복구 사유/)' in source
    assert 'getByLabel("복구 사유", { exact: true })' not in source


def test_cli_non_execution_and_previous_receipt_protection(monkeypatch, tmp_path):
    path = tmp_path / "receipt.json"
    monkeypatch.setattr(
        journey.sys, "argv", ["unit", "--env-file", "unit.env", "--report", str(path)]
    )
    monkeypatch.setattr(journey, "load_env_file", lambda value: None)
    assert journey.main() == 0
    assert json.loads(path.read_text())["executed"] is False
    with pytest.raises(ValueError, match="Preserve"):
        journey.main()


def test_script_entry_without_opt_in_writes_only_source_admission(
    monkeypatch, tmp_path
):
    path = tmp_path / "script-receipt.json"
    monkeypatch.delenv(journey.EXECUTION_ENV, raising=False)
    monkeypatch.setattr(journey.sys, "argv", ["unit", "--report", str(path)])
    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(
            str(
                journey.ROOT
                / "scripts/deployment/run_mybee_w80_ca00za9i6_installed_cancellation.py"
            ),
            run_name="__main__",
        )
    assert stopped.value.code == 0
    assert json.loads(path.read_text())["executed"] is False
