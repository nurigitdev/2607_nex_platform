"""Harness-only tests; doubles never constitute installed authority."""

import copy
import json
import runpy
import subprocess
from datetime import date
from uuid import UUID

import pytest
import run_mybee_w80_ca00za9j_installed_exceptions as journey
from nex_eos.hr_approval_effects import EosHrEffectSource
from test_nex_eos_mybee_document_signoff_finalization import COMPANY_ID, TENANT
from test_nex_eos_mybee_w80_ca00za9c_terminal_effect import (
    approve,
    effect_rows,
    setup_product,
    submit_document,
)


def test_opt_in_and_inputs_do_not_claim_authority(monkeypatch):
    monkeypatch.setattr(
        journey.history,
        "run_acceptance",
        lambda *a, **k: pytest.fail("contacted owner"),
    )
    for execute, env in (
        (False, {}),
        (True, {}),
        (False, {journey.EXECUTION_ENV: "1"}),
    ):
        assert not journey.run_acceptance(env, execute=execute)["executed"]
    config = journey.build_profile("unit-j")
    assert config["screen_sequence_start"] == 1
    inputs = config["exception_inputs"]
    assert len(inputs) == 8 and sum(row["reject"] for row in inputs) == 1
    assert {row["kind"] for row in inputs} == {
        kind for kinds in journey.EXCEPTIONS.values() for kind in kinds
    }
    for row in inputs:
        UUID(row["document_id"])
        UUID(row["revision_id"])
        date.fromisoformat(row["day"])
    assert (
        not {"authority_receipt", "approval_proof", "exception_documents"}
        & config.keys()
    )


def test_browser_uses_existing_entry_and_numbering(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        journey.history.entry,
        "browser_phase",
        lambda *a, **k: calls.append((a, k)) or {"screenshots": ["one"]},
    )
    config = {"screen_sequence_start": 4}
    journey.browser_phase(config, tmp_path, {}, "exceptions", "unit-only")
    assert (
        config["screen_sequence_start"] == 5 and calls[0][1]["runner"] == journey.RUNNER
    )


def test_browser_inputs_are_typed_and_never_contain_authority():
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """
import assert from 'node:assert/strict';
import {EXCEPTION_OPERATIONS, exceptionDefinition, exceptionInput, requireLockedSubmitReplay} from './apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9jExceptions.mjs';
const config={company_id:'company',company_code:'code',approval_policy_id:'policy',exception_definition_ids:{'HR.DIRECT_ATTENDANCE.REQUEST':'direct','HR.ATTENDANCE.ADJUST':'adjust'}};
for (const [operation,kinds] of Object.entries(EXCEPTION_OPERATIONS)) {
  const definition=exceptionDefinition(config,operation);
  assert.deepEqual(definition.template_definition.fields[0].options,kinds);
  for (const kind of kinds) {
    const value=exceptionInput(config,{operation,kind,day:'2027-01-04',document_id:'input',revision_id:'revision'});
    assert.equal(value.payload.exception_kind,kind);
    assert.equal(value.project_code,null);
    assert.equal(value.payload.effective_from,'2027-01-04T09:00:00+09:00');
    assert.equal(value.payload.employee_ref,undefined);
    assert.equal(value.payload.approval_receipt,undefined);
  }
}
assert.throws(()=>exceptionDefinition(config,'UNKNOWN'),/UNKNOWN_OPERATION/);
assert.throws(()=>exceptionInput(config,{operation:'HR.ATTENDANCE.ADJUST',kind:'REMOTE_WORK'}),/MISMATCH/);
const submitted={state:'SUBMITTED',approval_case_id:'actual-case',version:2,current_revision_no:1,current_revision:{content_hash:'bound'}};
const denial={error_code:'EOS_EA_WORKFLOW_CONFLICT'};
requireLockedSubmitReplay(submitted,{...submitted},denial);
for (const change of [{state:'DRAFT'},{approval_case_id:'changed'},{version:3},{current_revision_no:2},{current_revision:{content_hash:'changed'}}]) {
  assert.throws(()=>requireLockedSubmitReplay(submitted,{...submitted,...change},denial),/LOCKED_SUBMIT_CHANGED/);
}
assert.throws(()=>requireLockedSubmitReplay(submitted,submitted,{error_code:'unrelated'}),/LOCKED_SUBMIT_CHANGED/);
console.log('exception_input_unit=pass');
""",
        ],
        cwd=journey.ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "exception_input_unit=pass"


@pytest.fixture(scope="module")
def component_rows():
    runtime = setup_product()
    document = submit_document(
        runtime,
        "HR.ATTENDANCE.ADJUST",
        {
            "exception_kind": "MISSING_IN",
            "effective_from": "2026-11-12T09:00:00+09:00",
            "effective_until": "2026-11-12T18:00:00+09:00",
            "recognized_minutes": "480",
        },
    )
    approve(runtime, document)
    event = dict(effect_rows(runtime)[0])
    source = (
        EosHrEffectSource(runtime.sessions)
        .get(tenant_id=TENANT, effect_id=event["business_operation_id"])
        .model_dump(mode="json")
    )
    authority = source["authority"]
    receipt = {
        "effect_id": authority["effect_id"],
        "effect_receipt_id": "component-only",
        "authority_receipt_json": authority,
        "source_schema_version": authority["schema_version"],
        "effect_semantic_hash": authority["effect_semantic_hash"],
        "event_id": str(event["event_id"]),
        "event_payload_hash": event["event_payload_hash"],
        "tenant_id": TENANT,
        "company_id": COMPANY_ID,
        "employee_ref": "employee-1004",
    }
    exception = {
        **{
            key: receipt[key]
            for key in ("effect_receipt_id", "tenant_id", "company_id", "employee_ref")
        },
        **{
            key: authority["effect"][key]
            for key in (
                "exception_kind",
                "recognized_minutes",
                "effective_from",
                "effective_until",
            )
        },
        "approval_proof_ref": authority["case_id"],
    }
    config = {
        "tenant_id": TENANT,
        "company_id": COMPANY_ID,
        "hr_user": "employee-1004",
        "exception_documents": [
            {
                "document_id": authority["document_id"],
                "reject": False,
                "operation": "HR.ATTENDANCE.ADJUST",
                "content_hash": authority["document_content_hash"],
                "kind": "MISSING_IN",
                "day": "2026-11-12",
            }
        ],
    }
    return {
        "sources": [
            {
                "operation": {
                    "commit_state": "COMMITTED",
                    "result_json": {"hr_effect_authority": authority},
                },
                "outbox": {**source["delivery"], "delivery_state": "PUBLISHED"},
            }
        ],
        "receipts": [receipt],
        "exceptions": [exception],
    }, config


@pytest.mark.parametrize(
    "mode",
    [
        "valid",
        "missing",
        "pending",
        "no-event",
        "duplicate-source",
        "rejected",
        "duplicate-materialization",
        "identity",
        "source",
        "receipt",
        "exception",
        "hash",
    ],
)
def test_effect_observer_is_fail_closed_and_type_bound(component_rows, mode):
    rows, config = copy.deepcopy(component_rows)
    if mode == "missing":
        rows["receipts"] = []
    elif mode == "pending":
        rows["sources"][0]["outbox"]["delivery_state"] = "PENDING"
    elif mode == "no-event":
        rows["sources"][0]["outbox"] = None
    elif mode == "duplicate-source":
        rows["sources"] *= 2
    elif mode == "rejected":
        config["exception_documents"][0]["reject"] = True
    elif mode == "duplicate-materialization":
        rows["exceptions"] *= 2
    elif mode == "identity":
        config["exception_documents"] *= 2
        config["exception_documents"][1] = {
            **config["exception_documents"][0],
            "document_id": "other",
        }
        rows["receipts"] *= 2
        rows["exceptions"] *= 2
        rows["sources"].append(copy.deepcopy(rows["sources"][0]))
        # Duplicate source is rejected before it can hide a missing receipt.
    elif mode == "source":
        config["hr_user"] = "different"
    elif mode == "receipt":
        rows["receipts"][0]["event_id"] = "changed"
    elif mode == "exception":
        rows["exceptions"][0]["exception_kind"] = "MISSING_OUT"
    elif mode == "hash":
        rows["sources"][0]["outbox"]["event_payload_hash"] = "sha256:" + "0" * 64
    if mode in {"valid", "missing", "pending", "no-event"}:
        assert journey.validate_effect_rows(rows, config) is (mode == "valid")
    else:
        with pytest.raises((RuntimeError, ValueError)):
            journey.validate_effect_rows(rows, config)


def test_sql_is_parameterized_select_only_and_scoped(monkeypatch):
    calls = []
    monkeypatch.setattr(journey, "read_rows", lambda *a: calls.append(a) or [])
    assert journey.effect_rows(
        {"urls": {"nex-eos": "eos", "nex-hr": "hr"}},
        {
            "tenant_id": "case",
            "exception_documents": [{"document_id": "input"}],
        },
    ) == {"sources": [], "receipts": [], "exceptions": []}
    assert len(calls) == 3
    assert all(
        statement.startswith("SELECT ") and parameters == ("case", ["input"])
        for _, statement, parameters in calls
    )


@pytest.mark.parametrize("mode", ["pass", "pending", "timeout"])
def test_observation_has_bounded_poll_and_snapshot_hash(
    monkeypatch, component_rows, mode
):
    rows, config = component_rows
    monkeypatch.setattr(journey, "effect_rows", lambda *a: rows)
    monkeypatch.setattr(journey.time, "sleep", lambda *a: None)
    if mode == "pending":
        states = iter((False, True))
        monkeypatch.setattr(journey, "validate_effect_rows", lambda *a: next(states))
    if mode == "timeout":
        ticks = iter((0, 2))
        monkeypatch.setattr(journey.time, "monotonic", lambda: next(ticks))
        with pytest.raises(RuntimeError, match="BOUNDED"):
            journey.observe_effects({}, config, timeout_seconds=1)
    else:
        assert journey.observe_effects({}, config)["snapshot_hash"].startswith(
            "sha256:"
        )


@pytest.mark.parametrize("mode", ["pass", "restart-drift", "replay-drift"])
def test_hook_composition_keeps_parent_blocked(monkeypatch, tmp_path, mode):
    phases = []
    config = {"screen_sequence_start": 1}
    monkeypatch.setattr(
        journey,
        "browser_phase",
        lambda *a: phases.append(a[3]) or {"documents": [{"unit": True}]},
    )
    observations = iter(
        (
            {"hash": 1},
            {"hash": 2 if mode == "restart-drift" else 1},
            {"hash": 2 if mode == "replay-drift" else 1},
        )
    )
    monkeypatch.setattr(journey, "observe_effects", lambda *a: next(observations))

    def run(env, **kwargs):
        assert env[journey.history.EXECUTION_ENV] == "1"
        assert kwargs["profile_builder"] is journey.build_profile
        assert kwargs["image_report"] == tmp_path / "images.json"
        values = {
            "values": {},
            "config": config,
            "passwords": {"admin": "unit", "hr": "unit"},
            "profile": tmp_path,
            "environ": {},
        }
        assert kwargs["after_setup_hook"](**values)["sql_business_mutation"] is False
        assert kwargs["after_restart_hook"](**values)["effects_immutable"]
        return {"status": "UNIT_ONLY"}

    monkeypatch.setattr(journey.history, "run_acceptance", run)
    if mode == "pass":
        result = journey.run_acceptance(
            {journey.EXECUTION_ENV: "1"},
            execute=True,
            image_report=tmp_path / "images.json",
        )
        assert phases == ["provision", "exceptions", "restart"]
        assert result["stage_b_entry"] == "BLOCK" and not result["provider_contacted"]
    else:
        with pytest.raises(RuntimeError, match="HR_J_"):
            journey.run_acceptance(
                {journey.EXECUTION_ENV: "1"},
                execute=True,
                image_report=tmp_path / "images.json",
            )


def test_cli_preserves_receipts_and_source_only_guard(monkeypatch, tmp_path):
    report = tmp_path / "source.json"
    monkeypatch.setattr("sys.argv", [str(journey.__file__), "--report", str(report)])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(journey.__file__, run_name="__main__")
    assert exit_info.value.code == 0
    assert json.loads(report.read_text())["status"] == "SOURCE_ADMITTED"
    with pytest.raises(ValueError, match="Preserve previous"):
        journey.main()
    loaded = []
    monkeypatch.setattr(journey, "load_env_file", loaded.append)
    env_file = tmp_path / "private.env"
    monkeypatch.setattr(
        "sys.argv",
        [
            str(journey.__file__),
            "--env-file",
            str(env_file),
            "--report",
            str(tmp_path / "env.json"),
        ],
    )
    assert journey.main() == 0 and loaded == [env_file]
