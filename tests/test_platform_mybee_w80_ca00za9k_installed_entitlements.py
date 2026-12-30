"""DB-free harness checks; synthetic observer rows never grant installed authority."""

import copy
import json
import runpy
import subprocess
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
import run_mybee_w80_ca00za9k_installed_entitlements as journey
from nex_runtime.hr_entitlement_contracts import ENTITLEMENT_SCHEMA
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref as digest


def observer_inputs(*, decrease=-60, unknown_prior=False):
    config = journey.build_profile("unit-k-only")
    config["entitlements"] = config["entitlements"][:1]
    item = config["entitlements"][0]
    config["entitlement_commands"] = []
    now = datetime(2026, 12, 30, 0, tzinfo=UTC)
    rows = {"receipts": [], "events": []}
    prior = None
    for index, quantity in enumerate((item["opening_minutes"], 120, decrease)):
        operation = "ADJUST" if index else "ISSUE"
        actor = config["hr_user"]
        command = {
            "command_id": str(uuid4()),
            "company_id": config["company_id"],
            "employee_ref": config["hr_user"],
            "leave_class": item["leave_class"],
            "period_start": config["entitlement_start"],
            "period_end": config["entitlement_end"],
            "effective_date": config["entitlement_start"],
            "quantity_minutes": quantity,
            "source_kind": "CORRECTION" if index else "OPENING_BALANCE",
            "prior_event_id": str(uuid4()) if unknown_prior and index else prior,
            "source_reference": f"unit-input:{index}",
            "source_revision": 1,
            "source_hash": "sha256:" + "a" * 64,
            "policy_reference": "unit-input-only",
            "policy_version": 1,
            "policy_hash": "sha256:" + "b" * 64,
            "reason": "Unit observer input",
        }
        semantics = {
            "domain": "nex.hr.entitlement-command.v1",
            "tenant_id": config["tenant_id"],
            "actor_subject_id": actor,
            "operation": operation,
            "command": command,
        }
        auth = {
            "checked_at": now.isoformat(),
            "expires_at": (now + timedelta(seconds=60)).isoformat(),
            "revision_hash": "sha256:" + "c" * 64,
        }
        workforce = {
            "tenant_id": config["tenant_id"],
            "company_id": config["company_id"],
            "actor_subject_id": actor,
            "action": journey.ENTITLEMENT_ACTIONS[operation],
            "authorization": auth,
        }
        authority = {
            "schema_version": ENTITLEMENT_SCHEMA,
            "issuer_service": "nex-hr",
            "decision_kind": "MANUAL_HR_OWNER_DECISION",
            **semantics,
            "command_semantic_hash": digest(semantics),
            "decided_at": now.isoformat(),
            "workforce_authority": {
                **workforce,
                "current_context_authority": copy.deepcopy(workforce),
            },
        }
        result = {
            "schema_version": "hr.leave-entitlement-result.v1",
            "tenant_id": config["tenant_id"],
            "company_id": config["company_id"],
            "employee_ref": config["hr_user"],
            "command_id": command["command_id"],
            "canonical_operation_id": "HR.LEAVE_ENTITLEMENT." + operation,
            "effect_receipt_id": str(uuid4()),
            "leave_event_id": str(uuid4()),
            "effect_semantic_hash": digest(semantics),
            "replayed": False,
        }
        receipt = {
            "effect_receipt_id": result["effect_receipt_id"],
            "source_schema_version": ENTITLEMENT_SCHEMA,
            "canonical_operation_id": result["canonical_operation_id"],
            "authority_receipt_json": authority,
            "authority_hash": digest(authority),
            "effect_semantic_hash": result["effect_semantic_hash"],
            "approver_ref": actor,
        }
        fields = {
            "tenant_id": config["tenant_id"],
            "company_id": config["company_id"],
            "employee_ref": config["hr_user"],
            "leave_class": item["leave_class"],
            "event_kind": "ADJUST" if index else "CREDIT",
            "quantity_minutes": quantity,
            "effective_date": config["entitlement_start"],
            "prior_event_ref": command["prior_event_id"],
        }
        event = {
            **fields,
            "effect_receipt_id": result["effect_receipt_id"],
            "leave_event_id": result["leave_event_id"],
            "semantic_hash": digest(
                {"domain": "nex.hr.leave-balance-event.v1", **fields}
            ),
        }
        rows["receipts"].append(receipt)
        rows["events"].append(event)
        config["entitlement_commands"].append(
            {"operation": operation, "actor": actor, "input": command, "result": result}
        )
        prior = result["leave_event_id"]
    return config, rows


def test_source_only_guard_and_profile_input(monkeypatch):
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
    config = journey.build_profile("unit-k")
    assert len(config["entitlements"]) == 5 and config["screen_sequence_start"] == 1
    assert len({item["opening_minutes"] for item in config["entitlements"]}) == 5
    assert (
        date.fromisoformat(config["entitlement_end"])
        - date.fromisoformat(config["entitlement_start"])
    ).days == 364
    assert not {"authority_receipt", "entitlement_commands"} & config.keys()


def test_entry_reuses_browser_private_profile_and_sequential_numbering(
    monkeypatch, tmp_path
):
    calls = []
    monkeypatch.setattr(
        journey.history.entry,
        "browser_phase",
        lambda *a, **k: calls.append((a, k)) or {"screenshots": ["one", "two"]},
    )
    config = {"screen_sequence_start": 3}
    journey.browser_phase(config, tmp_path, {}, "adjustments", "unit-only")
    assert (
        config["screen_sequence_start"] == 5 and calls[0][1]["runner"] == journey.RUNNER
    )


def test_browser_command_builder_and_result_binding_without_network():
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """
import assert from 'node:assert/strict';
import {entitlementInput, requireResult} from './apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9kEntitlements.mjs';
const config={tenant_id:'UNIT',company_id:'company',hr_user:'employee',entitlement_start:'2026-12-30',entitlement_end:'2027-12-29'};
const item={leave_class:'HOURLY_LEAVE',opening_minutes:900};
const input=entitlementInput(config,item);
assert.equal(input.source_kind,'OPENING_BALANCE'); assert.equal(input.prior_event_id,null);
assert.equal(input.authority_receipt,undefined); assert.equal(input.tenant_id,undefined);
assert.equal(entitlementInput(config,item,{prior:'owner-returned',quantity:-60}).source_kind,'CORRECTION');
const first={schema_version:'hr.leave-entitlement-result.v1',tenant_id:'UNIT',company_id:'company',employee_ref:'employee',command_id:input.command_id,
  canonical_operation_id:'HR.LEAVE_ENTITLEMENT.ISSUE',effect_receipt_id:'11111111-1111-4111-8111-111111111111',leave_event_id:'22222222-2222-4222-8222-222222222222',effect_semantic_hash:'sha256:'+'a'.repeat(64),replayed:false};
requireResult(first,input,config,'ISSUE'); requireResult({...first,replayed:true},input,config,'ISSUE',first);
for (const change of [{tenant_id:'other'},{company_id:'other'},{employee_ref:'other'},{command_id:'other'},{canonical_operation_id:'wrong'},{effect_receipt_id:'bad'},{leave_event_id:'bad'},{effect_semantic_hash:'bad'},{replayed:true}]) {
  assert.throws(()=>requireResult({...first,...change},input,config,'ISSUE'),/BINDING_DIFFERS/);
}
assert.throws(()=>requireResult({...first,replayed:true,effect_semantic_hash:'sha256:'+'b'.repeat(64)},input,config,'ISSUE',first),/BINDING_DIFFERS/);
console.log('entitlement_input_unit=pass');
""",
        ],
        cwd=journey.ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "entitlement_input_unit=pass"


@pytest.mark.parametrize(
    "mode",
    [
        "valid",
        "missing",
        "duplicate-row",
        "duplicate-command",
        "actor",
        "result",
        "authority",
        "stale",
        "workforce",
        "ledger",
        "negative",
        "prior",
    ],
)
def test_observer_rejects_malformed_conflicting_or_unproven_state(mode):
    config, rows = observer_inputs(
        decrease=-9999 if mode == "negative" else -60, unknown_prior=mode == "prior"
    )
    if mode == "missing":
        rows["events"].pop()
    elif mode == "duplicate-row":
        rows["receipts"][1] = rows["receipts"][0]
    elif mode == "duplicate-command":
        config["entitlement_commands"][1]["input"]["command_id"] = config[
            "entitlement_commands"
        ][0]["input"]["command_id"]
    elif mode == "actor":
        config["entitlement_commands"][1]["actor"] = "other"
    elif mode == "result":
        config["entitlement_commands"][1]["result"]["tenant_id"] = "other"
    elif mode == "authority":
        rows["receipts"][0]["authority_hash"] = "changed"
    elif mode in {"stale", "workforce"}:
        authority = rows["receipts"][0]["authority_receipt_json"]
        if mode == "stale":
            authority["decided_at"] = authority["workforce_authority"]["authorization"][
                "expires_at"
            ]
        else:
            authority["workforce_authority"]["current_context_authority"][
                "actor_subject_id"
            ] = "other"
        rows["receipts"][0]["authority_hash"] = digest(authority)
    elif mode == "ledger":
        rows["events"][0]["quantity_minutes"] = 1
    if mode == "valid":
        proof = journey.validate_rows(rows, config)
        assert (
            proof["balances"] == {"ANNUAL_LEAVE": 780}
            and proof["accepted_commands"] == 3
        )
        assert len(journey.opening_rows(rows)["events"]) == 1
    else:
        with pytest.raises((RuntimeError, ValueError), match="HR_HISTORY_K_"):
            journey.validate_rows(rows, config)


def test_read_observer_uses_only_existing_bounded_parameterized_select(monkeypatch):
    calls = []
    monkeypatch.setattr(journey, "read_rows", lambda *a: calls.append(a) or [])
    config = {"tenant_id": "UNIT", "company_id": "company", "hr_user": "employee"}
    assert journey.entitlement_rows({"urls": {"nex-hr": "unit-private"}}, config) == {
        "receipts": [],
        "events": [],
    }
    assert all(
        query.startswith("SELECT ") and parameters == ("UNIT", "company", "employee")
        for _, query, parameters in calls
    )


@pytest.mark.parametrize(
    "mode",
    [
        "pass",
        "opening-count",
        "adjust-count",
        "opening-drift",
        "balance-drift",
        "restart-drift",
        "replay-drift",
        "credential-recovery",
        "suspension-drift",
    ],
)
def test_installed_composition_reuses_existing_restart_and_keeps_parent_blocked(
    monkeypatch, tmp_path, mode
):
    phases, observations = [], []
    config, rows = observer_inputs()
    config["screen_sequence_start"] = 1
    entries = config["entitlement_commands"]
    opening = {"entries": entries[:1]}
    final = {"entries": entries[1:], "expected_balances": {"ANNUAL_LEAVE": 780}}
    if mode == "opening-count":
        opening["entries"] = []
    if mode == "adjust-count":
        final["entries"] = []

    def browser(config, profile, environ, phase, password):
        phases.append(phase)
        return {"openings": opening, "adjustments": final}.get(
            phase, {"status": "UNIT_ONLY"}
        )

    def read(*args):
        observations.append(True)
        current = copy.deepcopy(rows)
        if len(observations) == 1:
            current = journey.opening_rows(current)
        if mode == "opening-drift" and len(observations) == 2:
            current["events"][0]["recorded_at"] = "changed"
        if (
            mode == "restart-drift"
            and len(observations) == 3
            or mode == "replay-drift"
            and len(observations) == 4
            or mode == "suspension-drift"
            and len(observations) == 5
        ):
            current["events"][-1]["recorded_at"] = "changed"
        return current

    monkeypatch.setattr(journey, "browser_phase", browser)
    monkeypatch.setattr(journey, "entitlement_rows", read)
    monkeypatch.setattr(
        journey,
        "read_rows",
        lambda *a: [
            {
                "status": "ACTIVE"
                if mode == "credential-recovery"
                else "PASSWORD_RESET_REQUIRED"
            }
        ],
    )
    if mode == "balance-drift":
        final["expected_balances"] = {"ANNUAL_LEAVE": 1}

    def run(env, **kwargs):
        assert (
            env[journey.history.EXECUTION_ENV] == "1"
            and kwargs["profile_builder"] is journey.build_profile
        )
        assert kwargs["ae_image_report"] == tmp_path
        arguments = {
            "values": {"urls": {"nex-oa": "unit-private"}},
            "config": config,
            "profile": tmp_path,
            "environ": {},
            "passwords": {"admin": "unit", "hr": "unit", "custodian": "unit"},
        }
        before = kwargs["after_setup_hook"](**arguments)
        assert len(before["openings"]["entries"]) == 1
        assert kwargs["after_restart_hook"](**arguments)["openings_immutable"]
        assert kwargs["after_history_hook"](**arguments)["ledger_unchanged"]
        return {"status": "UNIT_ONLY"}

    monkeypatch.setattr(journey.history, "run_acceptance", run)
    if mode == "pass":
        result = journey.run_acceptance(
            {journey.EXECUTION_ENV: "1"}, execute=True, ae_image_report=tmp_path
        )
        assert result["stage_b_entry"] == "BLOCK" and phases == [
            "provision",
            "openings",
            "adjustments",
            "restart",
            "suspend",
        ]
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_K_"):
            journey.run_acceptance(
                {journey.EXECUTION_ENV: "1"}, execute=True, ae_image_report=tmp_path
            )


def test_cli_guard_env_and_preserve_previous_receipts(monkeypatch, tmp_path):
    report = tmp_path / "unit-source-only.json"
    monkeypatch.setattr("sys.argv", [journey.__file__, "--report", str(report)])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(journey.__file__, run_name="__main__")
    assert (
        exit_info.value.code == 0
        and json.loads(report.read_text())["status"] == "SOURCE_ADMITTED"
    )
    with pytest.raises(ValueError, match="Preserve previous"):
        journey.main()
    loaded = []
    monkeypatch.setattr(journey, "load_env_file", loaded.append)
    monkeypatch.setattr(
        "sys.argv",
        [
            journey.__file__,
            "--env-file",
            str(tmp_path),
            "--report",
            str(tmp_path / "other.json"),
        ],
    )
    assert journey.main() == 0 and loaded == [tmp_path]
