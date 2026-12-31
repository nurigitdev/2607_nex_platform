"""DB-free input/observer compatibility, never installed authority evidence."""

import copy
import json
import runpy
import subprocess
from datetime import date, timedelta
from uuid import uuid4

import pytest
import run_mybee_w80_ca00za9n_installed_manager_review as journey
from nex_runtime.organization_history_contracts import HISTORY_SOURCE_INPUT_ADAPTER


def inputs():
    config = journey.build_profile("unit-n-only")
    original = {
        "days": [],
        "closes": [{"close_state": "CLOSED", "revision": 1}],
        "capacities": [],
    }
    for subject in config["history_population_subject_ids"]:
        day = date.fromisoformat(config["period_start"])
        while str(day) <= config["period_end"]:
            original["days"].append(
                {
                    "day_revision_id": str(uuid4()),
                    "tenant_id": config["tenant_id"],
                    "company_id": config["company_id"],
                    "employee_ref": subject,
                    "business_date": str(day),
                    "revision": 1,
                    "review_state": "AUTOMATIC",
                    "unresolved_codes": [],
                }
            )
            day += timedelta(days=1)
        original["capacities"].append({"employee_ref": subject, "close_revision": 1})
    final = copy.deepcopy(original)
    final["closes"].append({"close_state": "REOPENED", "revision": 2})
    for subject in config["history_population_subject_ids"]:
        row = next(
            row
            for row in original["days"]
            if row["employee_ref"] == subject
            and row["business_date"] == config["review_date"]
        )
        final["days"].append(
            {
                **row,
                "day_revision_id": str(uuid4()),
                "revision": 2,
                "review_state": "UNRESOLVED",
                "unresolved_codes": ["AMBIGUOUS_ACCESS_SEQUENCE"],
            }
        )
    before = [
        {
            "assignment_history_id": str(uuid4()),
            "position_assignment_id": person["assignment_id"],
            "source_version": 1,
            "assignment_status": "ACTIVE",
        }
        for person in config["people"]
        if person.get("assignment_id")
    ]
    after = copy.deepcopy(before)
    for person in config["people"]:
        if person["alias"] in {"manager", "group"}:
            after.append(
                {
                    "assignment_history_id": str(uuid4()),
                    "position_assignment_id": person["assignment_id"],
                    "source_version": 2,
                    "assignment_status": "INACTIVE",
                }
            )
    after.append(
        {
            "assignment_history_id": str(uuid4()),
            "position_assignment_id": config["replacement_assignment_id"],
            "source_version": 1,
            "assignment_status": "ACTIVE",
        }
    )
    return config, original, final, before, after


def test_guard_never_contacts_owner_and_profile_only_contains_input(monkeypatch):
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
    config = journey.build_profile("unit-profile")
    assert not {"admission_hash", "authorization", "workforce_receipt"} & config.keys()
    assert config["expected_subjects"]["peer"] == [config["member_b_user"]]
    assert set(config["additional_input_digests"]) == set(
        config["history_population_subject_ids"]
    )
    assert len(set(config["additional_input_digests"].values())) == len(
        config["history_population_subject_ids"]
    )
    assert date.fromisoformat(config["review_date"]).weekday() < 5


def test_public_history_builder_accepts_hierarchy_inputs_not_authority_fields():
    config = journey.build_profile("unit-input")
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """
import assert from 'node:assert/strict';
import {historicalSource} from './apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9h4History.mjs';
const config=JSON.parse(process.argv[1]), before=JSON.stringify(config);
const source=historicalSource(config);assert.equal(JSON.stringify(config),before);
const corrected=historicalSource(config,{correction:true});assert.deepEqual(source.memberships,corrected.memberships);
assert.equal(corrected.supersedes_document_id,config.history_document_id);
const {history_source_facts,...legacy}=config;const old=historicalSource(legacy);
assert.equal(old.organizations.length,1);assert.ok(old.memberships.every(m=>m.org_unit_id===config.org_id));assert.equal(old.leadership,undefined);
for(const facts of [null,[],{}, {organizations:[],memberships:[]},{organizations:'bad',memberships:[{}]},
  {organizations:[{}],memberships:[{}],leadership:'bad'},{...history_source_facts,admission_hash:'forbidden'}]) {
 assert.throws(()=>historicalSource({...config,history_source_facts:facts}),/INPUT_FACTS_INVALID/);
}
console.log(JSON.stringify(source));
""",
            json.dumps(config),
        ],
        cwd=journey.ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    source = HISTORY_SOURCE_INPUT_ADAPTER.validate_json(result.stdout)
    assert len(source.organizations) == 4 and len(source.leadership) == 1
    assert set(source.population_subject_ids) == set(
        config["history_population_subject_ids"]
    )


def test_day_replay_validator_uses_the_actual_public_command_contract():
    from uuid import uuid4

    from nex_runtime.hr_setup_contracts import HrDayReconciliationResult

    config = journey.build_profile("unit-command")
    first = HrDayReconciliationResult(
        schema_version="eos.hr-day-command-result.v1",
        tenant_id=config["tenant_id"],
        company_id=config["company_id"],
        actor_subject_id=config["hr_user"],
        canonical_operation_id="HR.ATTENDANCE_DAY.RECONCILE",
        operation_id=uuid4(),
        employee_ref=config["manager_user"],
        business_date=config["review_date"],
        day_revision_id=uuid4(),
        revision=2,
        evidence_set_hash="sha256:" + "a" * 64,
        semantic_hash="sha256:" + "b" * 64,
        replayed=False,
    ).model_dump(mode="json")
    assert "review_state" not in first
    script = """
import assert from 'node:assert/strict';
import {requireDayReplay} from './apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9nManagerReview.mjs';
const {first,config}=JSON.parse(process.argv[1]), replay={...first,replayed:true};
assert.equal(requireDayReplay(first,replay,config,config.manager_user),first.day_revision_id);
for(const changes of [{schema_version:'other'},{canonical_operation_id:'OTHER'},{tenant_id:'other'},{company_id:'other'},
 {actor_subject_id:'other'},{employee_ref:'other'},{business_date:'2000-01-01'},{revision:1},{replayed:true}]) {
 assert.throws(()=>requireDayReplay({...first,...changes},replay,config,config.manager_user),/DAY_REPLAY_DIFFERS/);
}
for(const changes of [{replayed:false},{day_revision_id:'other'},{semantic_hash:'other'},{evidence_set_hash:'other'},{operation_id:'other'}]) {
 assert.throws(()=>requireDayReplay(first,{...replay,...changes},config,config.manager_user),/DAY_REPLAY_DIFFERS/);
}
console.log('public_command_unit=pass');
"""
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            script,
            json.dumps({"first": first, "config": config}),
        ],
        cwd=journey.ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "public_command_unit=pass"


def test_browser_projection_checks_are_generic_and_reject_cross_scope_fields(
    monkeypatch,
):
    monkeypatch.syspath_prepend(str(journey.ROOT / "services/nex-hr"))
    from nex_hr.attendance_projection import (
        AttendanceProjectionService,
        InMemoryAttendanceProjectionSource,
    )

    config = journey.build_profile("unit-projection")
    projections = []
    for subjects in ([], ["worker-x"], ["worker-x", "worker-y", "worker-z"]):
        roster = {
            "schema_version": "hr.attendance-employees.v1",
            "tenant_id": config["tenant_id"],
            "company_id": config["company_id"],
            "scope_kind": "TEAM",
            "items": [
                {
                    "employee_ref": subject,
                    "employee_id": subject,
                    "display_name": subject,
                }
                for subject in subjects
            ],
        }
        rows = [
            {
                "tenant_id": config["tenant_id"],
                "company_id": config["company_id"],
                "employee_ref": subject,
                "business_date": date.fromisoformat(config["review_date"]),
                "revision": 2,
                "presence_class": "INCOMPLETE_EVIDENCE",
                "schedule_class": "NOT_APPLICABLE",
                "review_state": "UNRESOLVED",
                "unresolved_codes": ["INCOMPLETE_EVIDENCE"],
                "semantic_hash": "sha256:" + "a" * 64,
            }
            for subject in subjects
        ]
        review = AttendanceProjectionService(
            InMemoryAttendanceProjectionSource(days=rows)
        ).review_queue(
            {
                key: config[key]
                for key in ("tenant_id", "company_id", "period_start", "period_end")
            }
        )
        review["scope_kind"] = "TEAM"
        for row in review["items"]:
            row.update(
                employee_id=row["employee_ref"], display_name=row["employee_ref"]
            )
        projections.append({"subjects": subjects, "value": roster, "review": review})
    script = """
import assert from 'node:assert/strict';
import {requireManagerProjection} from './apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9nManagerReview.mjs';
const {config,projections}=JSON.parse(process.argv[1]);
for(const {subjects,value,review} of projections) {
 requireManagerProjection(value,config,subjects);
 for(const changes of [{tenant_id:'other'},{company_id:'other'},{scope_kind:'COMPANY'},{schema_version:'other'},{items:[{raw_event:'forbidden'}]}]) assert.throws(()=>requireManagerProjection({...value,...changes},config,subjects),/SCOPE_DIFFERS/);
 assert.throws(()=>requireManagerProjection({...value,raw_owner_receipt:'forbidden'},config,subjects),/FIELDS_DIFFER/);
 requireManagerProjection(review,config,subjects,true);
 for(const changes of [{period_start:'2000-01-01'},{period_end:'2000-01-31'},{page:2},{page_size:100},{has_next:true},{total_count:99}]) assert.throws(()=>requireManagerProjection({...review,...changes},config,subjects,true),/DIFFERS/);
 if(subjects.length) {
  assert.throws(()=>requireManagerProjection({...value,items:value.items.map(v=>({...v,raw_event:'forbidden'}))},config,subjects),/FIELDS_DIFFER/);
  assert.throws(()=>requireManagerProjection({...review,items:review.items.map(v=>({...v,review_state:'AUTOMATIC'}))},config,subjects,true),/BINDING_DIFFERS/);
 }
}
console.log('projection_unit=pass');
"""
    value = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            script,
            json.dumps({"config": config, "projections": projections}, default=str),
        ],
        cwd=journey.ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert value.stdout.strip() == "projection_unit=pass"


@pytest.mark.parametrize(
    "mode",
    [
        "valid",
        "count",
        "old-day",
        "review-subject",
        "review-date",
        "review-revision",
        "review-status",
        "review-code",
        "tenant",
        "close",
        "capacity",
    ],
)
def test_read_only_observer_preserves_old_rows_and_new_unresolved_identity(mode):
    config, original, rows, _, _ = inputs()
    if mode == "count":
        rows["days"].pop()
    elif mode == "old-day":
        rows["days"][0]["revision"] = 99
    elif mode == "review-subject":
        rows["days"][-1]["employee_ref"] = "other"
    elif mode == "review-date":
        rows["days"][-1]["business_date"] = "2020-01-01"
    elif mode == "review-revision":
        rows["days"][-1]["revision"] = 3
    elif mode == "review-status":
        rows["days"][-1]["review_state"] = "AUTOMATIC"
    elif mode == "review-code":
        rows["days"][-1]["unresolved_codes"] = []
    elif mode == "tenant":
        rows["days"][-1]["tenant_id"] = "OTHER"
    elif mode == "close":
        rows["closes"][0]["revision"] = 99
    elif mode == "capacity":
        rows["capacities"][-1]["close_revision"] = 2
        original["capacities"][-1]["close_revision"] = 2
    if mode == "valid":
        assert journey.validate_observation(rows, config, original)[
            "review_day_count"
        ] == len(config["history_population_subject_ids"])
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_N_"):
            journey.validate_observation(rows, config, original)


@pytest.mark.parametrize(
    "mode", ["valid", "past-mutated", "missing", "extra", "version"]
)
def test_leadership_observer_checks_append_only_transitions(mode):
    config, _, _, before, after = inputs()
    if mode == "past-mutated":
        after[0]["assignment_status"] = "INACTIVE"
    elif mode == "missing":
        after.pop()
    elif mode == "extra":
        after.append({**after[-1], "assignment_history_id": str(uuid4())})
    elif mode == "version":
        after[-1]["source_version"] = 3
    if mode == "valid":
        assert journey.validate_leadership(before, after, config)["append_count"] == 3
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_N_"):
            journey.validate_leadership(before, after, config)


@pytest.mark.parametrize(
    "mode",
    ["pass", "read-drift", "restart-drift", "post-replay-drift", "leadership-drift"],
)
def test_existing_hooks_only_use_public_provisioning_and_read_only_observers(
    monkeypatch, tmp_path, mode
):
    config, original, final, before, after = inputs()
    phases, credentials, observations, leaders = [], [], [], []

    def browser(cfg, profile, environ, phase, password):
        phases.append(phase)
        if phase == "provision":
            assert not credentials
        return {"status": "UNIT_ONLY", "views": {"unit": True}, "screenshots": []}

    def observe(*args):
        observations.append(True)
        value = copy.deepcopy(original if len(observations) == 1 else final)
        if (mode, len(observations)) in {
            ("read-drift", 3),
            ("restart-drift", 4),
            ("post-replay-drift", 5),
        }:
            value["days"][0]["review_state"] = "CHANGED"
        return value

    def leader(*args):
        leaders.append(True)
        value = copy.deepcopy(before if len(leaders) == 1 else after)
        if mode == "leadership-drift" and len(leaders) == 2:
            value[0]["assignment_status"] = "INACTIVE"
        return value

    def execute(env, **kwargs):
        assert (
            kwargs["profile_builder"] is journey.build_profile
            and kwargs["image_report"] == tmp_path
        )
        args = {
            "values": {"urls": {"nex-oa": "unit-private"}},
            "config": config,
            "passwords": {"admin": "unit", "hr": "unit", "manager": "unit"},
            "profile": tmp_path,
            "environ": {},
        }
        assert kwargs["before_history_snapshot_hook"](**args)[
            "initial_credential_bootstrap_only"
        ]
        assert len(credentials) == len(config["people"])
        assert (
            kwargs["after_initial_close_hook"](**args)["sql_business_mutation"] is False
        )
        kwargs["after_setup_hook"](**args)
        assert kwargs["after_restart_hook"](**args)["restart_replay_no_duplicate"]
        return {"status": "UNIT_ONLY"}

    monkeypatch.setattr(journey, "browser_phase", browser)
    monkeypatch.setattr(journey, "observe_rows", observe)
    monkeypatch.setattr(journey, "leadership_rows", leader)
    monkeypatch.setattr(
        journey.history.administration,
        "_seed_existing_subject_credential",
        lambda *a, **k: credentials.append(k),
    )
    monkeypatch.setattr(journey.history, "run_acceptance", execute)
    if mode == "pass":
        assert (
            journey.run_acceptance(
                {journey.EXECUTION_ENV: "1"}, execute=True, image_report=tmp_path
            )["stage_b_entry"]
            == "BLOCK"
        )
        assert phases == ["provision", "prepare-review", "review", "restart-revoke"]
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_N_"):
            journey.run_acceptance(
                {journey.EXECUTION_ENV: "1"}, execute=True, image_report=tmp_path
            )


def test_observers_use_only_tenant_bound_select_and_private_phase_numbering(
    monkeypatch, tmp_path
):
    calls = []
    monkeypatch.setattr(journey, "read_rows", lambda *args: calls.append(args) or [])
    config = journey.build_profile("unit-select")
    values = {"urls": {"nex-hr": "unit-private", "nex-eos": "unit-private"}}
    journey.observe_rows(values, config)
    journey.leadership_rows(values, config)
    assert len(calls) == 4 and all(
        row[1].startswith("SELECT") and "tenant_id=%s" in row[1] for row in calls
    )
    monkeypatch.setattr(
        journey.history.entry,
        "browser_phase",
        lambda *a, **k: {"screenshots": ["unit"]},
    )
    journey.browser_phase(config, tmp_path, {}, "review", "unit")
    assert config["screen_sequence_start"] == 2


@pytest.mark.parametrize("status", ["PASS", "FAIL"])
def test_cli_preserves_reports_and_forwards_paths(monkeypatch, tmp_path, status):
    path = tmp_path / "receipt.json"
    loaded = []
    monkeypatch.setattr(
        "sys.argv",
        ["runner", "--report", str(path), "--env-file", str(tmp_path / "env")],
    )
    monkeypatch.setattr(journey, "load_env_file", loaded.append)
    monkeypatch.setattr(journey, "run_acceptance", lambda *a, **k: {"status": status})
    assert journey.main() == (status == "FAIL") and loaded == [tmp_path / "env"]
    with pytest.raises(ValueError, match="Preserve previous"):
        journey.main()


def test_entrypoint_source_guard(monkeypatch, tmp_path):
    monkeypatch.delenv(journey.EXECUTION_ENV, raising=False)
    monkeypatch.setattr(
        "sys.argv", ["runner", "--report", str(tmp_path / "guard.json")]
    )
    with pytest.raises(SystemExit) as result:
        runpy.run_path(journey.__file__, run_name="__main__")
    assert result.value.code == 0
