"""DB-free contracts and orchestration; never installed authority evidence."""

import copy
import json
import runpy
import subprocess
from datetime import date, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
import run_mybee_w80_ca00za9o_installed_platform_hr_isolation as journey
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.administration_facade import register_administration_facade_routes
from nex_ae_api.attendance_facade import register_attendance_facade_routes
from nex_ae_api.hr_setup_facade import register_hr_setup_facade
from nex_oa.human_authority_profiles import OA_HUMAN_AUTHORITY_PROFILES
from nex_oa.tenant_administration import OA_PLATFORM_SCOPES
from nex_runtime import issue_mock_user_token


def node(script, value):
    return subprocess.run(
        ["node", "--input-type=module", "-e", script, json.dumps(value)],
        cwd=journey.ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def config():
    return {**journey.build_profile("unit-o"), "expected_close_id": str(uuid4())}


def public_inputs():
    value = config()
    value["preview"] = {"preview_hash": "sha256:" + "a" * 64}
    return value


def test_opt_in_guard_preserves_parent_and_does_not_contact_owners(monkeypatch):
    monkeypatch.setattr(
        journey, "admit_image_reuse", lambda *a: pytest.fail("image contacted")
    )
    for execute, env in (
        (False, {}),
        (True, {}),
        (False, {journey.EXECUTION_ENV: "1"}),
    ):
        result = journey.run_acceptance(env, execute=execute)
        assert not result["executed"] and result["stage_b_entry"] == "BLOCK"
    value = config()
    assert (
        value["platform_tenant_id"] == "platform-home"
        and value["reconcile_non_workdays"]
    )


def test_platform_login_uses_real_public_contract_without_requested_privileges():
    from nex_ae_api.auth_sessions import normalize_credential_login_request

    value = config()
    result = node(
        """
import assert from 'node:assert/strict';
import {platformLoginInput} from './apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9oPlatformPrivacy.mjs';
const c=JSON.parse(process.argv[1]);
assert.throws(()=>platformLoginInput(c,{}),/PLATFORM_CREDENTIAL_MISSING/);
console.log(JSON.stringify(platformLoginInput(c,{NEX_HR_HISTORY_PLATFORM_PASSWORD:'unit-only-private'})));
""",
        value,
    )
    payload = json.loads(result)
    normalized = normalize_credential_login_request(payload)
    assert set(payload) == {"tenant_id", "employee_id", "password"}
    assert normalized["tenant_id"] == value["platform_tenant_id"]
    assert normalized["employee_id"] == value["platform_user"]
    assert not {"scopes", "requested_scopes", "roles"} & normalized.keys()
    assert (
        value["screen_sequence_start"] == 1
        and not {"authority", "admission_hash", "payroll_receipt"} & value.keys()
    )


@pytest.mark.parametrize("kind", ["PLATFORM", "TENANT"])
def test_actual_ae_handlers_reject_all_well_formed_administrative_probes(kind):
    class NoContact:
        def project(self, *a, **k):
            pytest.fail("HR owner contacted without HR scope")

        def request(self, *a, **k):
            pytest.fail("Authority contacted by a local capability/denial projection")

    app = FastAPI()
    register_administration_facade_routes(app, authority_client=NoContact())
    register_attendance_facade_routes(app, hr_client=NoContact())
    register_hr_setup_facade(app, hr_client=NoContact(), eos_client=NoContact())
    value = public_inputs()
    tenant = value["platform_tenant_id"] if kind == "PLATFORM" else value["tenant_id"]
    subject = value["platform_user"] if kind == "PLATFORM" else value["admin_user"]
    scopes = (
        ("workspace:use", *OA_PLATFORM_SCOPES)
        if kind == "PLATFORM"
        else OA_HUMAN_AUTHORITY_PROFILES["TENANT_ADMIN"].scopes
    )
    token = issue_mock_user_token(
        tenant_id=tenant,
        user_id=subject,
        audience="nex-ae-api",
        scopes=scopes,
        roles=("employee",),
    ).access_token
    headers = {"Authorization": "Bearer " + token}
    with TestClient(app) as api:
        caps = api.get("/api/v1/administration/capabilities", headers=headers)
        assert caps.status_code == 200
        snapshot = {
            "status": "ACTIVE",
            "tenant_ref": {"type": "oa.tenant", "id": tenant},
            "subject_ref": {"type": "oa.user", "id": subject},
            "scopes": list(scopes),
        }
        result = node(
            """
import assert from 'node:assert/strict';
import {requireAdministrativeSession,hrDenialCases} from './apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9oPlatformPrivacy.mjs';
const v=JSON.parse(process.argv[1]);
assert.equal(requireAdministrativeSession(v.session,v.caps,v.tenant,v.subject,v.kind).active,true);
for(const delta of [{status:'REVOKED'},{tenant_ref:{type:'oa.tenant',id:'other'}},{subject_ref:{type:'oa.user',id:'other'}},{scopes:[...v.session.scopes,'hr:attendance:review']}])
 assert.throws(()=>requireAdministrativeSession({...v.session,...delta},v.caps,v.tenant,v.subject,v.kind),/SESSION_AUTHORITY_DIFFERS/);
assert.throws(()=>requireAdministrativeSession(v.session,{...v.caps,subject_ref:{id:'other'}},v.tenant,v.subject,v.kind),/CAPABILITY_BINDING_DIFFERS/);
assert.throws(()=>requireAdministrativeSession(v.session,{...v.caps,privacy:{raw_scope_list_included:true}},v.tenant,v.subject,v.kind),/CAPABILITY_BINDING_DIFFERS/);
assert.throws(()=>requireAdministrativeSession(v.session,{...v.caps,capabilities:{}},v.tenant,v.subject,v.kind),/ADMIN_CAPABILITIES_DIFFER/);
assert.throws(()=>requireAdministrativeSession(v.session,v.caps,v.tenant,v.subject,'OTHER'),/ADMIN_KIND_INVALID/);
assert.throws(()=>hrDenialCases(v.config,{}),/CONFIRMED_PERIOD_INPUT_MISSING/);
console.log(JSON.stringify(hrDenialCases(v.config,v.config.preview)));
""",
            {
                "config": value,
                "session": snapshot,
                "caps": caps.json(),
                "tenant": tenant,
                "subject": subject,
                "kind": kind,
            },
        )
        cases = json.loads(result)
        assert len(cases) == 12 and sum(item["method"] == "POST" for item in cases) == 4
        for item in cases:
            path = item["path"].removeprefix("/ae-api")
            response = api.request(
                item["method"],
                path,
                headers=headers,
                **({"json": item["payload"]} if "payload" in item else {}),
            )
            assert response.status_code == 403, (path, response.text)
            assert response.json()["error_code"] == item["code"]
            assert (
                not {"items", "employee_snapshots", "leave_balances"}
                & response.json().keys()
            )
        forged = api.get(
            cases[3]["path"].removeprefix("/ae-api"),
            headers={
                **headers,
                "X-NeX-Tenant-Id": value["tenant_id"],
                "X-NeX-Subject-Id": value["hr_user"],
            },
        )
        assert (
            forged.status_code == 403
            and forged.json()["error_code"] == "ae.attendance_scope_denied"
        )


def observation():
    value = config()
    rows = {
        "days": [],
        "closes": [
            {
                "close_id": value["expected_close_id"],
                "close_state": "CLOSED",
                "revision": 1,
                "semantic_hash": "unit-close-hash",
            }
        ],
        "capacities": [
            {
                "close_id": value["expected_close_id"],
                "employee_ref": value["hr_user"],
                "close_revision": 1,
            }
        ],
    }
    day = date.fromisoformat(value["period_start"])
    while str(day) <= value["period_end"]:
        row = {key: 0 for key in journey.DAY_KEYS}
        row.update(
            business_date=str(day),
            revision=1,
            tenant_id=value["tenant_id"],
            company_id=value["company_id"],
            employee_ref=value["hr_user"],
        )
        rows["days"].append(row)
        day += timedelta(days=1)
    public = {
        "self": {
            "tenant_id": value["tenant_id"],
            "company_id": value["company_id"],
            "employee_ref": value["hr_user"],
            "items": [
                {key: row[key] for key in journey.DAY_KEYS}
                for row in reversed(rows["days"])
            ][:25],
            "total_count": len(rows["days"]),
            "page": 1,
            "page_size": 25,
        },
        "closes": {
            "tenant_id": value["tenant_id"],
            "company_id": value["company_id"],
            "total_count": 1,
            "items": [
                {
                    "close_id": value["expected_close_id"],
                    "semantic_hash": "unit-close-hash",
                }
            ],
        },
    }
    return value, rows, public


@pytest.mark.parametrize(
    "mode", ["pass", "counts", "scope", "capacity", "self", "close"]
)
def test_read_only_observer_rejects_wrong_rows_and_public_disclosure(mode):
    value, rows, public = observation()
    if mode == "counts":
        rows["days"].pop()
    if mode == "scope":
        rows["days"][0]["tenant_id"] = "other"
    if mode == "capacity":
        rows["capacities"][0]["close_id"] = "other"
    if mode == "self":
        public["self"]["items"][0]["raw_access"] = "forbidden"
    if mode == "close":
        public["closes"]["items"][0]["semantic_hash"] = "other"
    if mode == "pass":
        assert journey.validate_observation(rows, public, value)[
            "read_only_observation"
        ]
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_O_"):
            journey.validate_observation(rows, public, value)


@pytest.mark.parametrize(
    "mode",
    [
        "pass",
        "read-mutation",
        "restart-mutation",
        "authority-change",
        "repeat-mutation",
    ],
)
def test_hooks_reuse_public_history_restart_and_fail_closed(
    monkeypatch, tmp_path, mode
):
    value, rows, public = observation()
    proof = {
        "status": "UNIT_ONLY",
        "hr_reads": public,
        "authorities": {"scope": "UNIT_ONLY"},
    }
    calls = []
    observed = 0

    def observe(*args):
        nonlocal observed
        observed += 1
        result = copy.deepcopy(rows)
        if (
            (mode == "read-mutation" and observed == 2)
            or (mode == "restart-mutation" and observed == 3)
            or (mode == "repeat-mutation" and observed == 4)
        ):
            result["days"].pop()
        return result

    def browser(*args):
        calls.append(args[3])
        result = copy.deepcopy(proof)
        if mode == "authority-change" and args[3] == "restart":
            result["authorities"] = {}
        return result

    def execute(env, **kwargs):
        assert env[journey.history.EXECUTION_ENV] == "1" and kwargs["execute"]
        assert kwargs["profile_builder"] is journey.build_profile
        args = {
            "values": {},
            "config": value,
            "passwords": {"admin": "unit-private"},
            "profile": tmp_path,
            "environ": {},
        }
        assert kwargs["after_setup_hook"](**args)["status"] == "PASS"
        assert kwargs["after_restart_hook"](**args)["restart_replay_no_duplicate"]
        return {"status": "UNIT_ONLY"}

    monkeypatch.setattr(journey, "observe_rows", observe)
    monkeypatch.setattr(journey, "browser_phase", browser)
    monkeypatch.setattr(
        journey, "admit_image_reuse", lambda *a: {"status": "UNIT_ONLY"}
    )
    monkeypatch.setattr(journey.history, "run_acceptance", execute)
    if mode == "pass":
        result = journey.run_acceptance(
            {journey.EXECUTION_ENV: "1"},
            execute=True,
            image_report=tmp_path,
            ae_image_report=tmp_path,
        )
        assert result["payroll_acceptance"] == "OPEN" and calls == ["review", "restart"]
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_O_"):
            journey.run_acceptance({journey.EXECUTION_ENV: "1"}, execute=True)


@pytest.mark.parametrize("mode", ["pass", "identity", "status", "tracked", "untracked"])
def test_image_reuse_keeps_immutable_source_and_rejects_context_drift(
    monkeypatch, tmp_path, mode
):
    import build_canonical_platform_images as builder

    release, ae = tmp_path / "release.json", tmp_path / "ae.json"
    release.write_text(
        json.dumps(
            {
                "status": "FAIL" if mode == "status" else "PASS",
                "source_revision": "old-image",
            }
        )
    )
    ae.write_text(
        json.dumps(
            {
                "status": "PASS",
                "source_base": {
                    "source_revision": "other" if mode == "identity" else "old-image"
                },
            }
        )
    )
    monkeypatch.setattr(
        builder,
        "build_current_oci_definitions",
        lambda: [
            SimpleNamespace(
                containerfile="deployment/Dockerfile",
                context_paths=("services/nex-hr",),
            )
        ],
    )

    def output(args, **kwargs):
        if args[1] == "diff":
            return "services/nex-hr/changed.py\n" if mode == "tracked" else ""
        if args[1] == "ls-files":
            return (
                "services/nex-hr/new.py\n" if mode == "untracked" else "docs/input.md\n"
            )
        return "current-harness\n"

    monkeypatch.setattr(journey.subprocess, "check_output", output)
    if mode == "pass":
        result = journey.admit_image_reuse(release, ae)
        assert (
            result["image_source_revision"] == "old-image"
            and not result["new_image_build_claimed"]
        )
    else:
        with pytest.raises(RuntimeError, match="HR_HISTORY_O_IMAGE_"):
            journey.admit_image_reuse(release, ae)


def test_missing_images_are_not_admitted():
    with pytest.raises(RuntimeError, match="IMAGE_IDENTITY_REQUIRED"):
        journey.admit_image_reuse(None, None)


@pytest.mark.parametrize("status", ["PASS", "FAIL"])
def test_cli_preserves_reports_and_loads_private_env(monkeypatch, tmp_path, status):
    report = tmp_path / "report.json"
    loaded = []
    monkeypatch.setattr(
        "sys.argv",
        [
            "runner",
            "--report",
            str(report),
            "--env-file",
            str(tmp_path / "private.env"),
        ],
    )
    monkeypatch.setattr(journey, "load_env_file", loaded.append)
    monkeypatch.setattr(journey, "run_acceptance", lambda *a, **k: {"status": status})
    assert journey.main() == (status == "FAIL") and loaded == [tmp_path / "private.env"]
    with pytest.raises(ValueError, match="Preserve previous"):
        journey.main()


def test_phase_numbering_and_entrypoint_guard(monkeypatch, tmp_path):
    monkeypatch.setattr(
        journey.history.entry,
        "browser_phase",
        lambda *a, **k: {"screenshots": ["unit-screen"]},
    )
    value = config()
    journey.browser_phase(value, tmp_path, {}, "review", "unit")
    assert value["screen_sequence_start"] == 2
    monkeypatch.delenv(journey.EXECUTION_ENV, raising=False)
    monkeypatch.setattr(
        "sys.argv", ["runner", "--report", str(tmp_path / "guard.json")]
    )
    with pytest.raises(SystemExit) as result:
        runpy.run_path(journey.__file__, run_name="__main__")
    assert result.value.code == 0
