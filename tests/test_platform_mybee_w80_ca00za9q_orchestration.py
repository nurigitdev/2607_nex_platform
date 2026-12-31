"""DB-free negative/assembly guards, never installed authority evidence."""

import json
from concurrent.futures import ThreadPoolExecutor
from http.client import RemoteDisconnected
from threading import Thread
from types import SimpleNamespace

import pytest
import run_mybee_w80_ca00za9q_installed_ack_loss as journey
from installed_response_loss import serve_control, write_control
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from test_platform_mybee_w80_ca00za9q_installed_ack_loss import owner as _owner
from test_platform_mybee_w80_ca00za9q_installed_ack_loss import post
from test_platform_mybee_w80_ca00za9q_installed_ack_loss import tls as _tls

owner = _owner
tls = _tls


@pytest.mark.parametrize("changed", [False, True])
def test_private_control_requires_host_commit_hash_before_real_response_loss(
    tmp_path, tls, owner, changed
):
    control = tmp_path / "control"
    control.mkdir(mode=0o700)
    write_control(
        control / "config.json",
        {
            **{k: str(v) for k, v in tls.items()},
            "upstream_host": "localhost",
            "upstream_port": owner.port,
            "path": "/effect",
            "identity": {"event_id": "pinned"},
            "bind_host": "127.0.0.1",
        },
    )
    thread = Thread(target=serve_control, args=(control,), daemon=True)
    thread.start()
    try:
        gate = SimpleNamespace(
            port=journey.read_control(control / "ready.json", timeout=5)["port"]
        )
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(post, gate, tls)
            observed = journey.read_control(control / "awaiting-commit.json", timeout=5)
            assert not first.done() and observed["status"] == 200
            write_control(
                control / "approved.json",
                {
                    "request_hash": "changed"
                    if changed
                    else semantic_sha256_hash_ref(observed["body"]),
                    "response_hash": semantic_sha256_hash_ref(observed["ack"]),
                    "committed": {"select_only": True},
                },
            )
            with pytest.raises(RemoteDisconnected):
                first.result(5)
        if changed:
            with pytest.raises(RuntimeError, match="FORWARDER_REJECTED"):
                journey.read_control(
                    control / "state.json",
                    timeout=5,
                    predicate=lambda value: value["dropped"],
                )
        else:
            assert journey.read_control(
                control / "state.json",
                timeout=5,
                predicate=lambda value: value["dropped"],
            )["proofs"][0]["committed"]["select_only"]
            (control / "allow-retry").touch(mode=0o600)
            assert post(gate, tls) == (200, {"receipt": "local-owner-unit"})
            assert (
                len(
                    journey.read_control(
                        control / "state.json",
                        timeout=5,
                        predicate=lambda value: len(value["proofs"]) == 2,
                    )["proofs"]
                )
                == 2
            )
        assert "private-unit-only" not in "".join(
            path.read_text() for path in control.glob("*.json")
        )
    finally:
        (control / "stop").touch(mode=0o600)
        thread.join(timeout=5)
    assert not thread.is_alive()


@pytest.mark.parametrize("rows", [[], [{"event_payload_hash": "foreign"}], [{}, {}]])
def test_outbox_requires_one_exact_event(monkeypatch, rows):
    monkeypatch.setattr(journey.cancellation, "read_rows", lambda *a: rows)
    with pytest.raises(RuntimeError, match="EVENT_IDENTITY_CHANGED"):
        journey.outbox(
            {"urls": {"nex-eos": "unused"}},
            {
                "tenant_id": "unit",
                "fault_cancellation": {
                    "status": {"event_id": "unit", "event_payload_hash": "expected"}
                },
            },
        )


def test_wait_outbox_observes_committed_attempt_and_times_out_closed(monkeypatch):
    row = {
        "delivery_state": "PUBLISHED",
        "attempt_count": 2,
        "event_id": "unit",
        "event_payload_hash": "expected",
        "last_error_code": None,
        "published_at": "observed",
        "recovery_history": [],
    }
    monkeypatch.setattr(journey, "outbox", lambda *a: row)
    assert journey.wait_outbox({}, {}, "PUBLISHED")["attempt_count"] == 2
    with pytest.raises(RuntimeError, match="STATE_NOT_OBSERVED"):
        journey.wait_outbox({}, {}, "PENDING", timeout=0)


def test_control_atomicity_error_and_deadline(tmp_path):
    path = tmp_path / "control.json"
    write_control(path, {"stage": 1})
    assert journey.read_control(path)["stage"] == 1
    assert path.stat().st_mode & 0o077 == 0
    write_control(path, {"errors": ["ValueError"]})
    with pytest.raises(RuntimeError, match="FORWARDER_REJECTED"):
        journey.read_control(path)
    with pytest.raises(RuntimeError, match="CONTROL_DEADLINE"):
        journey.read_control(tmp_path / "absent", timeout=0)
    assert not list(tmp_path.glob("*.tmp"))


def test_child_failure_code_is_preserved(monkeypatch):
    monkeypatch.setattr(
        journey.history,
        "run_acceptance",
        lambda *a, **k: {"status": "FAIL", "failure_code": "ORIGINAL_TYPED_REFUSAL"},
    )
    result = journey.run_acceptance({journey.EXECUTION_ENV: "1"}, execute=True)
    assert result["failure_code"] == "ORIGINAL_TYPED_REFUSAL"
    assert result["ack_loss_installed_acceptance"] == "NOT_GRANTED"


@pytest.mark.parametrize(
    "missing",
    [
        "actual_openbao",
        "actual_compose",
        "actual_postgres",
        "cleanup",
        "setup",
        "restart",
    ],
)
def test_required_installation_proofs_cannot_be_waived(missing):
    result = {
        "status": "PASS",
        "actual_openbao": True,
        "actual_compose": True,
        "actual_postgres": True,
        "cleanup": {"zero_residue": True},
    }
    state = {"proof": {"status": "PASS"}, "restarted": {"status": "PASS"}}
    if missing in {"setup", "restart"}:
        state.pop("proof" if missing == "setup" else "restarted")
    else:
        result.pop(missing)
    with pytest.raises(RuntimeError, match="REQUIRED_INSTALLED_PROOF"):
        journey.require_installed_proof(result, state)


def test_forwarder_address_comes_from_current_private_network(monkeypatch, tmp_path):
    monkeypatch.setattr(
        journey.subprocess,
        "check_output",
        lambda *a, **k: json.dumps({"unit_service": {"IPAddress": "172.29.0.7"}}),
    )
    values = {"runtime_env": {"NEX_CANONICAL_PLATFORM_COMPOSE_PROJECT": "unit"}}
    assert (
        journey.forwarder_address(
            values, lambda *a: SimpleNamespace(stdout="id"), tmp_path / "override"
        )
        == "172.29.0.7"
    )
    with pytest.raises(RuntimeError, match="FORWARDER_NOT_CREATED"):
        journey.forwarder_address(
            values, lambda *a: SimpleNamespace(stdout=""), tmp_path / "override"
        )


@pytest.mark.parametrize("failure", [None, "ledger", "ack", "retry"])
def test_full_callback_assembly_preserves_pending_restart_and_cleanup_guards(
    monkeypatch, tmp_path, failure
):
    tenant, event, event_hash = "unit", "unit-event", "unit-hash"
    target = {"event_id": event, "event_payload_hash": event_hash}
    initial = {
        table: {"count": 2, "digest": "unit-original"} for table in journey.TABLES
    }
    committed = {
        journey.TABLES[0]: {"count": 3, "digest": "unit-committed"},
        journey.TABLES[1]: {"count": 4, "digest": "unit-compensated"},
    }
    counts = iter([initial, committed, committed if failure != "ledger" else initial])
    monkeypatch.setattr(journey.history, "row_snapshot", lambda *a: next(counts))
    monkeypatch.setattr(
        journey.cancellation, "original_snapshot", lambda *a: {"immutable": True}
    )
    monkeypatch.setattr(
        journey.cancellation, "signed_balances", lambda *a: {"signed": True}
    )
    commands = []
    monkeypatch.setattr(
        journey.history.installed,
        "_compose",
        lambda *a, **k: commands.append(k["arguments"]) or SimpleNamespace(stdout="id"),
    )
    monkeypatch.setattr(journey, "forwarder_address", lambda *a: "172.29.0.7")
    monkeypatch.setattr(journey, "observe_commit", lambda *a: {"select_only": True})

    def browse(config, profile, env, phase, password):
        return {
            "status": "PASS",
            "screenshots": [],
            "originals": [{"document_id": "unit"}],
            "cancellation": {"document_id": "unit-cancel", "status": target},
        }

    monkeypatch.setattr(journey, "browser", browse)

    def pending(*args, **kwargs):
        if args[2] == "PENDING":
            return {
                "published_at": None,
                "last_error_code": "EOS_HR_EFFECT_DELIVERY_UNCONFIRMED"
                if failure != "retry"
                else "wrong",
            }
        return {
            "published_at": "real-owner-unit-time",
            "attempt_count": 2,
            "recovery_history": [],
        }

    monkeypatch.setattr(journey, "wait_outbox", pending)
    seen = 0

    def control(path, **kwargs):
        nonlocal seen
        if path.name == "awaiting-commit.json":
            return {"body": {}, "status": 200, "ack": {}}
        if path.name == "ready.json":
            return {"port": 9443}
        seen += 1
        proof = {
            "upstream_status": 200,
            "request_hash": semantic_sha256_hash_ref({}),
            "response_hash": "same-ack",
        }
        proofs = (
            [proof]
            if seen == 1
            else [
                proof,
                {
                    **proof,
                    "response_hash": "changed" if failure == "ack" else "same-ack",
                },
            ]
        )
        return {"dropped": True, "errors": [], "proofs": proofs}

    monkeypatch.setattr(journey, "read_control", control)

    def parent(env, **arguments):
        assert arguments["image_report"] == "source-bound-image"
        config = {"tenant_id": tenant, "screen_sequence_start": 1}
        values = {
            "runtime_dir": tmp_path,
            "runtime_env": {"NEX_HR_RUNTIME_IMAGE": "unit-image"},
            "urls": {"nex-hr": "unused"},
        }
        inputs = {
            "values": values,
            "config": config,
            "passwords": {"admin": "unit", "hr": "unit"},
            "profile": tmp_path / "profile",
            "environ": {},
        }
        try:
            assert arguments["after_setup_hook"](**inputs)["status"] == "PASS"
            assert arguments["after_restart_hook"](**inputs)["status"] == "PASS"
        except RuntimeError as error:
            return {"status": "FAIL", "failure_code": str(error)}
        return {
            "status": "PASS",
            "actual_openbao": True,
            "actual_compose": True,
            "actual_postgres": True,
            "cleanup": {"zero_residue": True},
        }

    monkeypatch.setattr(journey.history, "run_acceptance", parent)
    result = journey.run_acceptance(
        {journey.EXECUTION_ENV: "1"},
        execute=True,
        image_report="source-bound-image",
        ae_image_report="source-bound-ae",
    )
    assert result["status"] == ("FAIL" if failure else "PASS")
    assert result["ack_loss_installed_acceptance"] == (
        "NOT_GRANTED" if failure else "GRANTED"
    )
    if not failure:
        publisher_recreates = [
            command
            for command in commands
            if command[-1] == journey.PUBLISHER and "--force-recreate" in command
        ]
        assert len(publisher_recreates) == 1
        assert not (tmp_path / "ack-loss/stop").exists()
        assert (
            result["ack_loss_restart_observation"]["temporary_gate_cleanup"]
            == "CANONICAL_COMPOSE_FINALIZER"
        )
    assert result["parent_a9_installed_acceptance"] == "NOT_GRANTED"
