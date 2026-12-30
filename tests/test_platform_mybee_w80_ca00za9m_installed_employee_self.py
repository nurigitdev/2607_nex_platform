"""DB-free input/observer tests; never public provisioning or owner authority."""

import copy
import json
import runpy
import subprocess
from datetime import date, timedelta
from uuid import uuid4

import pytest
import run_mybee_w80_ca00za9m_installed_employee_self as journey
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref as digest
from test_platform_mybee_w80_ca00za9k_installed_entitlements import observer_inputs


def inputs():
    base, base_rows = observer_inputs()
    config = journey.build_profile("unit-m-only")
    for key in (
        "tenant_id",
        "company_id",
        "hr_user",
        "entitlement_start",
        "entitlement_end",
    ):
        config[key] = base[key]
    config["history_population_subject_ids"] = [
        config["hr_user"],
        config["employee_user"],
    ]
    config["entitlement_commands"], config["self_reads"] = [], {}
    rows = {"days": [], "receipts": [], "events": []}
    for subject in sorted(config["history_population_subject_ids"]):
        entry = copy.deepcopy(base["entitlement_commands"][0])
        command, result = entry["input"], entry["result"]
        quantity = (
            config["operator_opening_minutes"]
            if subject == config["hr_user"]
            else config["employee_opening_minutes"]
        )
        command.update(
            command_id=str(uuid4()), employee_ref=subject, quantity_minutes=quantity
        )
        semantics = {
            "domain": "nex.hr.entitlement-command.v1",
            "tenant_id": config["tenant_id"],
            "actor_subject_id": config["hr_user"],
            "operation": "ISSUE",
            "command": command,
        }
        result.update(
            command_id=command["command_id"],
            employee_ref=subject,
            effect_receipt_id=str(uuid4()),
            leave_event_id=str(uuid4()),
            effect_semantic_hash=digest(semantics),
        )
        receipt = copy.deepcopy(base_rows["receipts"][0])
        authority = receipt["authority_receipt_json"]
        authority.update(**semantics, command_semantic_hash=digest(semantics))
        receipt.update(
            employee_ref=subject,
            effect_receipt_id=result["effect_receipt_id"],
            authority_hash=digest(authority),
            effect_semantic_hash=digest(semantics),
        )
        event = copy.deepcopy(base_rows["events"][0])
        event.update(
            employee_ref=subject,
            quantity_minutes=quantity,
            effect_receipt_id=result["effect_receipt_id"],
            leave_event_id=result["leave_event_id"],
        )
        fields = {
            k: v
            for k, v in event.items()
            if k not in ("effect_receipt_id", "leave_event_id", "semantic_hash")
        }
        event["semantic_hash"] = digest(
            {"domain": "nex.hr.leave-balance-event.v1", **fields}
        )
        rows["receipts"].append(receipt)
        rows["events"].append(event)
        config["entitlement_commands"].append(entry)
        days = []
        day = date.fromisoformat(config["period_end"])
        while day >= date.fromisoformat(config["period_start"]):
            data = {key: 0 for key in journey.DAY_KEYS}
            data.update(
                business_date=str(day),
                revision=1,
                presence_class="ONSITE",
                schedule_class="ON_TIME",
                pay_class="PAID_WORK",
                capacity_class="REGULAR",
                review_state="AUTOMATIC",
                unresolved_codes=[],
                semantic_hash=digest({"employee": subject, "date": str(day)}),
            )
            days.append(data)
            rows["days"].append(
                {
                    **data,
                    "tenant_id": config["tenant_id"],
                    "company_id": config["company_id"],
                    "employee_ref": subject,
                }
            )
            day -= timedelta(days=1)
        config["self_reads"][subject] = {
            "employee_ref": subject,
            "items": days,
            "leave_balances": [
                {
                    "leave_class": "ANNUAL_LEAVE",
                    "basis": "PROVEN_ENTITLEMENT_ONLY",
                    "available_minutes": quantity,
                    "usable_minutes": quantity,
                    "reserved_minutes": 0,
                }
            ],
        }
    return config, rows


def test_guard_and_input_profile_do_not_contact_owners(monkeypatch):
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
    config = journey.build_profile("unit-m")
    assert config["history_population_subject_ids"] == [
        config["hr_user"],
        config["employee_user"],
    ]
    assert config["reconcile_non_workdays"] and config["screen_sequence_start"] == 1
    assert config["operator_opening_minutes"] != config["employee_opening_minutes"]
    assert (
        not {"authority_receipt", "admission_hash", "entitlement_commands"}
        & config.keys()
    )


def test_multi_population_and_canonical_history_input_keep_legacy_default():
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """
import assert from 'node:assert/strict';
import {historicalPopulation,attendanceInputDays} from './apps/nex-ae-web/scripts/hrInstalledRosterInputs.mjs';
import {historicalSource} from './apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9h4History.mjs';
const config={hr_user:'operator',org_id:'11111111-1111-4111-8111-111111111111',period_start:'2026-11-01',period_end:'2026-11-30',source_ref:'input:unit',history_document_id:'22222222-2222-4222-8222-222222222222'};
const old=historicalSource(config); assert.deepEqual(old.population_subject_ids,['operator']);assert.equal(old.memberships[0].source_record_ref,'reviewed-primary-window');
const revised=historicalSource({...config,history_population_subject_ids:['operator','ordinary']},{correction:true});
assert.deepEqual(revised.memberships.map(x=>x.subject_id),['operator','ordinary']);assert.equal(revised.supersedes_document_id,config.history_document_id);
assert.deepEqual(historicalPopulation(config),['operator']);
for(const list of [null,[],['operator','operator'],['other'],['operator','bad value'],['operator',null],['operator',...Array(100).fill('x')]]) {
  assert.throws(()=>historicalPopulation({...config,history_population_subject_ids:list}),/POPULATION_INVALID/);
}
const days=[{day_kind:'WORKDAY'},{day_kind:'COMPANY_HOLIDAY'}];assert.equal(attendanceInputDays(config,days).length,1);assert.equal(attendanceInputDays({...config,reconcile_non_workdays:true},days).length,2);
assert.throws(()=>attendanceInputDays({reconcile_non_workdays:'yes'},days),/DAY_MODE_INVALID/);
console.log(JSON.stringify(revised));
""",
        ],
        cwd=journey.ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    from nex_runtime.organization_history_contracts import HISTORY_SOURCE_INPUT_ADAPTER

    value = HISTORY_SOURCE_INPUT_ADAPTER.validate_json(result.stdout)
    assert value.population_subject_ids == ["operator", "ordinary"]


def test_public_projection_binding_and_field_whitelist_without_network():
    config, _ = inputs()
    own = config["self_reads"][config["employee_user"]]
    count = len(own["items"])
    view = {
        **own,
        "schema_version": "hr.attendance-self-projection.v1",
        "tenant_id": config["tenant_id"],
        "company_id": config["company_id"],
        "period_start": config["period_start"],
        "period_end": config["period_end"],
        "items": own["items"][:25],
        "page": 1,
        "page_size": 25,
        "total_count": count,
        "has_previous": False,
        "has_next": True,
    }
    script = """
import assert from 'node:assert/strict';
import {requireSelfPage} from './apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9mEmployeeSelf.mjs';
const {config,view}=JSON.parse(process.argv[1]); const subject=config.employee_user;
requireSelfPage(view,config,subject,1);
for (const change of [{schema_version:'other'},{tenant_id:'other'},{company_id:'other'},{employee_ref:'other'},{period_start:'other'},{period_end:'other'},{page:2},{page_size:50},{total_count:99},{has_previous:true},{has_next:false},{items:[]},{items:[{raw_event:{secret:'never'}}]},{raw_events:[]},{leave_balances:null}]) assert.throws(()=>requireSelfPage({...view,...change},config,subject,1),/FIELDS_DIFFER/);
console.log('self_projection_unit=pass');
"""
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            script,
            json.dumps({"config": config, "view": view}),
        ],
        cwd=journey.ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "self_projection_unit=pass"


@pytest.mark.parametrize(
    "mode",
    [
        "valid",
        "day-count",
        "population",
        "company",
        "self-identity",
        "self-days",
        "receipts",
        "owner-missing",
        "actor",
        "balance-count",
        "balance-class",
        "balance-basis",
        "balance-value",
        "reserved",
        "read-population",
    ],
)
def test_observer_rejects_authority_or_self_disclosure_drift(mode):
    config, rows = inputs()
    subject = config["employee_user"]
    if mode == "day-count":
        rows["days"].pop()
    elif mode == "population":
        rows["days"][0]["employee_ref"] = "other"
    elif mode == "company":
        rows["days"][0]["company_id"] = "other"
    elif mode == "self-identity":
        config["self_reads"][subject]["employee_ref"] = config["hr_user"]
    elif mode == "self-days":
        config["self_reads"][subject]["items"] = config["self_reads"][
            config["hr_user"]
        ]["items"]
    elif mode == "receipts":
        rows["receipts"].pop()
    elif mode == "owner-missing":
        rows["receipts"][0]["employee_ref"] = "other"
    elif mode == "actor":
        config["entitlement_commands"][0]["actor"] = "other"
    elif mode == "balance-count":
        config["self_reads"][subject]["leave_balances"] = []
    elif mode == "balance-class":
        config["self_reads"][subject]["leave_balances"][0]["leave_class"] = "OTHER"
    elif mode == "balance-basis":
        config["self_reads"][subject]["leave_balances"][0]["basis"] = "legacy"
    elif mode == "balance-value":
        config["self_reads"][subject]["leave_balances"][0]["available_minutes"] = 999
    elif mode == "reserved":
        config["self_reads"][subject]["leave_balances"][0]["reserved_minutes"] = 1
    elif mode == "read-population":
        config["self_reads"].pop(subject)
    if mode == "valid":
        assert journey.validate_observation(rows, config)["employee_count"] == 2
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_[MK]_"):
            journey.validate_observation(rows, config)


def test_browser_private_profile_and_numbering(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        journey.history.entry,
        "browser_phase",
        lambda *a, **k: calls.append(k) or {"screenshots": ["one", "two"]},
    )
    config = {"screen_sequence_start": 3}
    journey.browser_phase(config, tmp_path, {}, "self", "unit")
    assert config["screen_sequence_start"] == 5 and calls[0]["runner"] == journey.RUNNER


def test_denied_view_keeps_route_and_matches_the_workspace_heading():
    script = journey.RUNNER.read_text()
    denied_view = script.split("async function deniedViews(", 1)[1].split(
        'if (phase === "provision")', 1
    )[0]
    assert 'toHaveURL(origin + "/workspace")' in denied_view
    assert 'getByRole("heading", { name: "작업 공간", exact: true })' in denied_view
    assert 'getByRole("heading", { name: "워크스페이스"' not in denied_view
    assert "if (selfDenied)" in denied_view
    assert 'a[href="/attendance"]' in denied_view
    assert '"ungranted-employee-no-operations", true)' in script
    assert (
        'getByRole("heading", { name: "근태 운영", exact: true })).toHaveCount(0)'
        in denied_view
    )


def test_administration_denial_is_typed_without_invalidating_self_authority():
    script = journey.RUNNER.read_text()
    assert (
        'await denied(employee, "GET", `${adminPath}/organization`, null, '
        '"TOKEN_SCOPE_MISSING", [401]);' in script
    )
    assert '"ADMIN_DENIAL_CHANGED_SELF_SESSION"' in script
    assert (
        "JSON.stringify(await readSelf(employee, config.employee_user)) "
        "=== JSON.stringify(own)" in script
    )


@pytest.mark.parametrize(
    "mode", ["pass", "restart-drift", "read-drift", "after-replay-drift"]
)
def test_public_provisioning_precedes_native_freeze_and_owner_observation_survives_restart(
    monkeypatch, tmp_path, mode
):
    config, rows = inputs()
    entries, reads = config.pop("entitlement_commands"), config.pop("self_reads")
    calls, phases, credentials = [], [], []

    def browser(cfg, profile, environ, phase, password):
        phases.append(phase)
        if phase == "provision":
            assert not credentials
        returned = copy.deepcopy(reads)
        if mode == "read-drift" and phase == "restart-revoke":
            returned[config["employee_user"]]["items"].pop()
        return {"entries": entries, "self_reads": returned, "group_revision": 1}

    def observe(*args):
        calls.append(True)
        result = copy.deepcopy(rows)
        if (
            mode == "restart-drift"
            and len(calls) == 2
            or mode == "after-replay-drift"
            and len(calls) == 3
        ):
            result["days"][0]["semantic_hash"] = "changed"
        return result

    def execute(env, **kwargs):
        assert (
            env[journey.history.EXECUTION_ENV] == "1"
            and kwargs["profile_builder"] is journey.build_profile
        )
        assert kwargs["ae_image_report"] == tmp_path
        arguments = {
            "values": {"urls": {"nex-oa": "unit-private"}},
            "config": config,
            "passwords": {"admin": "unit", "hr": "unit"},
            "profile": tmp_path,
            "environ": {},
        }
        assert kwargs["before_history_snapshot_hook"](**arguments)[
            "initial_credential_bootstrap_only"
        ]
        assert (
            arguments["environ"]["NEX_HR_HISTORY_EMPLOYEE_PASSWORD"]
            == arguments["passwords"]["employee"]
        )
        assert (
            kwargs["after_setup_hook"](**arguments)["owner_observation"][
                "employee_count"
            ]
            == 2
        )
        assert kwargs["after_restart_hook"](**arguments)["replay_no_duplicate"]
        return {"status": "UNIT_ONLY"}

    monkeypatch.setattr(journey, "browser_phase", browser)
    monkeypatch.setattr(journey, "observe_rows", observe)
    monkeypatch.setattr(
        journey.history.administration,
        "_seed_existing_subject_credential",
        lambda *a, **k: credentials.append(k),
    )
    monkeypatch.setattr(journey.history, "run_acceptance", execute)
    if mode == "pass":
        assert (
            journey.run_acceptance(
                {journey.EXECUTION_ENV: "1"}, execute=True, ae_image_report=tmp_path
            )["stage_b_entry"]
            == "BLOCK"
        )
        assert (
            phases == ["provision", "self", "restart-revoke"] and len(credentials) == 1
        )
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_M_"):
            journey.run_acceptance(
                {journey.EXECUTION_ENV: "1"}, execute=True, ae_image_report=tmp_path
            )


def test_observer_queries_are_read_only_and_bound(monkeypatch):
    calls = []
    monkeypatch.setattr(journey, "read_rows", lambda *a: calls.append(a) or [])
    config = journey.build_profile("unit-m")
    assert set(journey.observe_rows({"urls": {"nex-hr": "unit-private"}}, config)) == {
        "days",
        "receipts",
        "events",
    }
    assert len(calls) == 3 and all(
        call[1].startswith("SELECT") and "tenant_id=%s AND company_id=%s" in call[1]
        for call in calls
    )
    assert calls[0][2][-2:] == (config["period_start"], config["period_end"])


def test_cli_preserves_old_receipt_and_env_file(monkeypatch, tmp_path):
    path = tmp_path / "receipt.json"
    loaded = []
    monkeypatch.setattr(
        "sys.argv",
        ["runner", "--report", str(path), "--env-file", str(tmp_path / "env")],
    )
    monkeypatch.setattr(journey, "load_env_file", loaded.append)
    monkeypatch.setattr(
        journey, "run_acceptance", lambda *a, **k: {"status": "SOURCE_ADMITTED"}
    )
    assert journey.main() == 0 and loaded == [tmp_path / "env"]
    with pytest.raises(ValueError, match="Preserve previous"):
        journey.main()


def test_entrypoint_source_only(monkeypatch, tmp_path):
    path = tmp_path / "receipt.json"
    monkeypatch.delenv(journey.EXECUTION_ENV, raising=False)
    monkeypatch.setattr("sys.argv", ["runner", "--report", str(path)])
    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(journey.__file__), run_name="__main__")
    assert result.value.code == 0 and not json.loads(path.read_text())["executed"]
