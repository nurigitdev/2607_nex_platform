"""DB-free orchestration only, never a signed/installed acceptance receipt."""

import json
import subprocess
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
import run_mybee_w80_ca00za9h4_installed_history as history


def test_opt_in_guard_does_not_touch_an_owner(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Non-executing admission contacted an owner")

    monkeypatch.setattr(history, "public_inventory", forbidden)
    for execute, env in (
        (False, {}),
        (True, {}),
        (False, {history.EXECUTION_ENV: "1"}),
    ):
        receipt = history.run_acceptance(env, execute=execute)
        assert receipt["status"] == "SOURCE_ADMITTED" and not receipt["executed"]


def test_profile_is_input_only_and_preserves_g_contract():
    config = history.build_profile("unit-history")
    assert len(config["tenant_id"]) == 4
    assert config["custodian_user"] != config["reviewer_user"] != config["hr_user"]
    for key, value in config.items():
        if key.endswith("_id") and key not in {
            "tenant_id",
            "other_tenant_id",
            "foundation_profile_id",
        }:
            UUID(value)
    assert "admission_hash" not in config and "authority_receipt" not in config
    assert list(config["screenshot_names"].values()) == [
        "008_attendance-product-review.png",
        "009_attendance-month-closed.png",
        "010_attendance-after-restart.png",
    ]


def test_browser_gate_selection_uses_case_identity_not_generic_or_duplicate_titles():
    result = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """
import assert from 'node:assert/strict';
import {selectDocumentApprovalGate as select} from './apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9h4History.mjs';
const document={approval_case_id:'case-A'};
const gate={gate_id:'gate-A',title:'generic list title',approval_target_ref:'eos.scoped-approval-case:case-A',approval_domain:'BUSINESS_FORMAL',approval_provider_type:'EOS',state:'PENDING',participation_type:'DECISION'};
assert.equal(select([{...gate,approval_target_ref:'eos.scoped-approval-case:case-B'},gate],document).index,1);
assert.equal(select([{...gate,participation_type:'REFERENCE'}],document),null);
assert.equal(select([{...gate,state:'APPROVED'}],document),null);
assert.throws(()=>select([gate,gate],document),/AMBIGUOUS/);
assert.throws(()=>select([],{}),/INVALID/);
console.log('case_selector_unit=pass');
""",
        ],
        cwd=history.ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "case_selector_unit=pass"


@pytest.mark.parametrize(
    "mode",
    [
        "pass",
        "extended",
        "browser-fail",
        "native-drift",
        "closed-drift",
        "schema-residue",
        "docker-residue",
        "public-drift",
        "diagnostics-fail",
    ],
)
def test_orchestration_uses_real_entry_boundaries_and_always_cleans_up(
    monkeypatch, tmp_path, mode
):
    phases, credentials, snapshots, inventory_calls = [], [], {}, []

    def inventory(env):
        inventory_calls.append(True)
        return {
            "unit": "changed"
            if mode == "public-drift" and len(inventory_calls) > 1
            else "original"
        }

    monkeypatch.setattr(history, "public_inventory", inventory)
    monkeypatch.setattr(
        history.administration,
        "_prepare_test_database_isolation",
        lambda env, **k: (
            dict(env),
            {"targets": (), "handles": (), "evidence": {"scope": "UNIT_ONLY"}},
        ),
    )
    monkeypatch.setattr(
        history.administration,
        "_drop_isolated_schemas",
        lambda *a: {"zero_residue": mode != "schema-residue"},
    )
    monkeypatch.setattr(
        history.trust,
        "docker_residue",
        lambda *a: {"zero_residue": mode != "docker-residue"},
    )
    monkeypatch.setattr(
        history.trust, "verify_installed_owners", lambda *a: {"status": "UNIT_ONLY"}
    )
    monkeypatch.setattr(
        history.administration,
        "_seed_platform_administrator",
        lambda *a, **k: credentials.append("root-credential-bootstrap"),
    )
    monkeypatch.setattr(
        history.administration,
        "_seed_existing_subject_credential",
        lambda *a, **k: credentials.append(k["subject_id"]),
    )
    monkeypatch.setattr(history.installed, "_compose", lambda *a, **k: None)

    def browser(env, config, profile, phase, password, **kwargs):
        phases.append(phase)
        assert password and len(config["tenant_id"]) == 4
        if phase.startswith("history") or phase == "provision-history":
            assert kwargs["runner"] == history.RUNNER
        if mode == "browser-fail":
            raise RuntimeError("HR_SETUP_UNIT_ONLY_FAILURE")
        return {
            "status": "UNIT_ONLY",
            "close_id": "unit-close",
            "admission_hash": "unit-admission",
            "definition_version": 4,
            **({"attendance_source_id": "unit-public-source"} if mode == "extended" and phase == "setup" else {}),
        }

    monkeypatch.setattr(history.entry, "browser_phase", browser)

    def snapshot(kind):
        snapshots[kind] = snapshots.get(kind, 0) + 1
        return {
            kind: "changed"
            if mode == kind + "-drift" and snapshots[kind] > 1
            else "original"
        }

    monkeypatch.setattr(history, "native_snapshot", lambda *a: snapshot("native"))
    monkeypatch.setattr(history, "close_snapshot", lambda *a: snapshot("closed"))
    monkeypatch.setattr(
        history, "signed_workforce", lambda *a: {"source_hash": "UNIT_NOT_SIGNED"}
    )
    monkeypatch.setattr(
        history, "signed_workforce_denial", lambda *a: {"scope": "UNIT_ONLY"}
    )

    def diagnostics(*args):
        if mode == "diagnostics-fail":
            raise RuntimeError("private-unit-failure")
        return {"scope": "UNIT_ONLY"}

    monkeypatch.setattr(history, "collect_diagnostics", diagnostics)

    def installed(env, **kwargs):
        assert kwargs["additional_services"] == ("nex-hr", "nex-ae-web")
        assert env["NEX_DIAGNOSTIC_EVIDENCE_MODE"] == "LIVE_JOURNEY"
        values = {
            "runtime_env": {},
            "urls": {"nex-oa": "oa", "nex-eos": "eos", "nex-hr": "hr"},
        }
        try:
            kwargs["live_hook"](**values)
            kwargs["post_restart_hook"](**values)
            return {"status": "UNIT_ONLY", "actual_compose": False}
        finally:
            kwargs["finalization_hook"](**values)

    monkeypatch.setattr(
        history.installed, "execute_canonical_platform_acceptance", installed
    )
    if mode in {"schema-residue", "docker-residue", "public-drift"}:
        with pytest.raises(RuntimeError, match="HR_HISTORY_TEST_RESIDUE"):
            history.run_acceptance({history.EXECUTION_ENV: "1"}, execute=True)
    else:
        extensions = {}
        if mode == "extended":
            def after_initial_close(**kwargs):
                assert kwargs["config"]["attendance_source_id"] == "unit-public-source"
                phases.append("after-initial-close")
                return {"scope": "UNIT_ONLY"}

            extensions = {
                "profile_builder": lambda project: {**history.build_profile(project), "screen_sequence_start": 1},
                "before_history_snapshot_hook": lambda **kwargs: phases.append("before-history-snapshot") or {"scope": "UNIT_ONLY"},
                "after_initial_close_hook": after_initial_close,
                "after_setup_hook": lambda **kwargs: phases.append("after-setup") or {"scope": "UNIT_ONLY"},
                "after_restart_hook": lambda **kwargs: phases.append("after-restart") or {"scope": "UNIT_ONLY"},
                "after_history_hook": lambda **kwargs: phases.append("after-history") or {"scope": "UNIT_ONLY"},
            }
        receipt = history.run_acceptance({history.EXECUTION_ENV: "1"}, execute=True, **extensions)
        assert receipt["cleanup"]["zero_residue"]
        assert receipt["parent_a9_installed_acceptance"] == "NOT_GRANTED"
        assert receipt["status"] == ("UNIT_ONLY" if mode in {"pass", "extended"} else "FAIL")
        assert "private-unit-failure" not in json.dumps(receipt)
    assert len(inventory_calls) == 2
    if mode in {"pass", "extended"}:
        expected = [
            "platform",
            "provision",
            "provision-history",
            "history-approve",
            "setup",
            "restart",
            "history-restart-rollback",
        ]
        if mode == "extended":
            expected.insert(expected.index("history-approve"), "before-history-snapshot")
            expected.insert(expected.index("restart"), "after-initial-close")
            expected.insert(expected.index("restart"), "after-setup")
            expected.insert(expected.index("history-restart-rollback"), "after-restart")
            expected.append("after-history")
        assert phases == expected
        assert len(credentials) == 5


@pytest.mark.parametrize("tables", [[], ["schema_migrations"]])
def test_public_inventory_is_read_only_and_allows_an_empty_public_schema(
    monkeypatch, tables
):
    queries = []

    class Reply:
        def __init__(self, rows):
            self.rows = rows

        def __iter__(self):
            return iter(self.rows)

        def fetchone(self):
            return self.rows[0]

    class Connection:
        read_only = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, query, params=None):
            assert self.read_only
            queries.append((query, params))
            if "FROM pg_tables" in str(query):
                return Reply([(table,) for table in tables])
            if not isinstance(query, str):
                return Reply([(0,)])
            return Reply([])

    monkeypatch.setattr(
        history.trust,
        "current_test_databases",
        lambda: (("nex-hr", "runtime", "test", "db", "role"),),
    )
    monkeypatch.setattr(history, "psycopg_database_url", lambda value: value)
    monkeypatch.setattr(history.psycopg, "connect", lambda *a, **k: Connection())
    assert history.public_inventory({"test": "private-unit-url"})["nex-hr"].startswith(
        "sha256:"
    )
    assert all(
        not any(
            word in str(query).upper()
            for word in ("INSERT", "UPDATE", "DELETE", "CREATE")
        )
        for query, _ in queries
    )


def test_row_snapshot_is_tenant_parameterized_and_read_only(monkeypatch):
    seen = []

    class Connection:
        read_only = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, query, params):
            assert self.read_only
            seen.append(params)
            return [({"tenant_id": params[0]},)]

    monkeypatch.setattr(history, "psycopg_database_url", lambda value: value)
    monkeypatch.setattr(history.psycopg, "connect", lambda *a: Connection())
    assert len(history.native_snapshot("unit", "tenant-A")) == 2
    assert len(history.close_snapshot("unit", "tenant-B")) == 2
    assert seen == [("tenant-A",), ("tenant-A",), ("tenant-B",), ("tenant-B",)]


@pytest.mark.parametrize("status", [403, 503])
def test_signed_owner_resolution_denies_failed_exchange(monkeypatch, tmp_path, status):
    monkeypatch.setattr(history.installed, "_https_json", lambda *a, **k: (status, {}))
    values = {
        "runtime_dir": tmp_path,
        "materials": {
            "nex-hr": SimpleNamespace(
                credential_id="unit", client_secret="private-unit"
            )
        },
    }
    with pytest.raises(RuntimeError, match="HR_HISTORY_SIGNED_EXCHANGE_FAILED"):
        history.signed_workforce(values, {})


@pytest.mark.parametrize(
    "actual_status,actual_code,valid",
    [
        (404, "HISTORICAL_ORGANIZATION_NOT_EFFECTIVE", True),
        (409, "HISTORICAL_ORGANIZATION_NOT_EFFECTIVE", False),
        (404, "HR_OWNER_REQUEST_DENIED", False),
        (200, None, False),
    ],
)
def test_signed_denial_checks_owner_reason_not_just_public_status(
    monkeypatch, actual_status, actual_code, valid
):
    monkeypatch.setattr(
        history,
        "signed_workforce_response",
        lambda *a: (actual_status, {"error_code": actual_code}),
    )
    if valid:
        assert (
            history.signed_workforce_denial(
                {}, {}, 404, "HISTORICAL_ORGANIZATION_NOT_EFFECTIVE"
            )["error_code"]
            == actual_code
        )
    else:
        with pytest.raises(RuntimeError, match="SIGNED_OWNER_DENIAL_DIFFERED"):
            history.signed_workforce_denial(
                {}, {}, 404, "HISTORICAL_ORGANIZATION_NOT_EFFECTIVE"
            )


@pytest.mark.parametrize(
    "mode", ["valid", "owner-denied", "identity", "roster", "proof", "expired"]
)
def test_owner_decoder_uses_actual_component_admission_not_canned_authority(
    monkeypatch, tmp_path, mode
):
    from test_nex_eos_mybee_w80_ca00za9h3_history_resolution import (
        approve_source,
        historical_input,
        history_runtime,
        resolve,
    )

    runtime = history_runtime()
    try:
        source, query = historical_input(runtime, population=("custodian",))
        approve_source(runtime, source)
        payload = resolve(runtime, query)
        config = {
            "tenant_id": runtime.tenant,
            "company_id": runtime.company,
            "hr_user": "custodian",
            "period_start": str(query.period_start),
            "period_end": str(query.period_end),
            "expected_admission_hash": payload["source_admissions"][0][
                "admission_hash"
            ],
        }
        if mode == "identity":
            config["tenant_id"] = "OTHER"
        if mode == "roster":
            payload["items"][0]["employee_ref"] = "OTHER"
        if mode == "proof":
            config["expected_admission_hash"] = "sha256:" + "0" * 64
        if mode == "expired":
            payload["authorization"]["checked_at"] = (
                datetime.now(UTC) - timedelta(minutes=2)
            ).isoformat()
            payload["authorization"]["expires_at"] = (
                datetime.now(UTC) - timedelta(minutes=1)
            ).isoformat()
        responses = iter(
            (
                (200, {"access_token": "UNIT_TRANSPORT_NOT_SIGNED"}),
                (403 if mode == "owner-denied" else 200, payload),
            )
        )
        monkeypatch.setattr(
            history.installed, "_https_json", lambda *a, **k: next(responses)
        )
        values = {
            "runtime_dir": tmp_path,
            "materials": {
                "nex-hr": SimpleNamespace(
                    credential_id="unit", client_secret="private-unit"
                )
            },
        }
        if mode == "valid":
            decoded = history.signed_workforce(values, config)
            assert (
                decoded["employee_count"] == 1
                and decoded["source_hash"] == payload["source_hash"]
            )
        else:
            with pytest.raises(RuntimeError, match="HR_HISTORY_"):
                history.signed_workforce(values, config)
    finally:
        runtime.engine.dispose()


def test_diagnostics_redacts_logs_and_never_invents_agent_evidence(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(history, "ROOT", tmp_path)
    monkeypatch.setattr(history.installed, "CANONICAL_PLATFORM_OWNERS", ("nex-hr",))
    monkeypatch.setattr(history.installed, "CURRENT_DOMAIN_PROCESSES", ())

    def compose(*args, **kwargs):
        return SimpleNamespace(
            returncode=0,
            stdout="a" * 64
            if kwargs["arguments"][0] == "ps"
            else "private-unit-password Bearer unit-token postgres://user:private@host/db",
        )

    monkeypatch.setattr(history.installed, "_compose", compose)
    monkeypatch.setattr(
        history.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0)
    )
    receipt = history.collect_diagnostics(
        {"runtime_env": {}}, "unit-history", {"private-unit-password"}
    )
    assert receipt["agent_pipeline_exercised"] is False
    path = tmp_path / receipt["relative_path"] / "nex-hr.log"
    text = path.read_text()
    assert (
        "private-unit-password" not in text
        and "unit-token" not in text
        and "user:private" not in text
    )
    assert path.stat().st_mode & 0o777 == 0o600


def test_cli_non_execution_keeps_parent_ungranted(monkeypatch, tmp_path):
    path = tmp_path / "receipt.json"
    monkeypatch.setattr(history.sys, "argv", ["unit", "--report", str(path)])
    assert history.main() == 0
    assert (
        json.loads(path.read_text())["parent_a9_installed_acceptance"] == "NOT_GRANTED"
    )
