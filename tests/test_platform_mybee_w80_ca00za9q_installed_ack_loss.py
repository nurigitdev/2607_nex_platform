"""Local TLS forwarding/fault guards, not installed owner-commit evidence."""

import http.client
import json
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from uuid import uuid4

import pytest
import run_mybee_w80_ca00za9q_installed_ack_loss as journey
from installed_response_loss import ResponseLossGate
from nex_runtime.s143_staging import prepare_staging_runtime_directory
from test_nex_hr_mybee_w80_ca00za9i3_cancellation import source_for


@pytest.fixture
def tls(tmp_path):
    prepare_staging_runtime_directory(tmp_path / "runtime")
    directory = tmp_path / "runtime/tls"
    return {
        "certificate": directory / "openbao.crt",
        "private_key": directory / "openbao.key",
        "ca_file": directory / "openbao-ca.crt",
    }


@pytest.fixture
def owner(tls):
    received = []
    state = {"status": 200, "body": b'{"receipt":"local-owner-unit"}'}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            received.append(
                {
                    "body": json.loads(
                        self.rfile.read(int(self.headers["Content-Length"]))
                    ),
                    "token": self.headers["Authorization"],
                }
            )
            raw = state["body"]
            self.send_response(state["status"])
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(tls["certificate"]), str(tls["private_key"]))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield SimpleNamespace(port=server.server_port, received=received, state=state)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


def gate_for(tls, owner, **kwargs):
    def verify(body, status, ack):
        assert status == 200 and ack == {"receipt": "local-owner-unit"}
        assert body["event_id"] == "pinned"
        return {"select_only": True}

    return ResponseLossGate(
        **tls,
        bind_host="127.0.0.1",
        upstream_host="localhost",
        upstream_port=owner.port,
        path="/effect",
        identity={"event_id": "pinned"},
        verify_committed=kwargs.pop("verify_committed", verify),
        **kwargs,
    )


def post(gate, tls, *, body=None, path="/effect", headers=None):
    connection = http.client.HTTPSConnection(
        "127.0.0.1",
        gate.port,
        timeout=5,
        context=ssl.create_default_context(cafile=str(tls["ca_file"])),
    )
    try:
        connection.request(
            "POST",
            path,
            body=json.dumps(body if body is not None else {"event_id": "pinned"}),
            headers=headers
            if headers is not None
            else {"Authorization": "Bearer private-unit-only"},
        )
        reply = connection.getresponse()
        raw = reply.read()
        try:
            body = json.loads(raw)
        except ValueError:
            body = raw.decode()
        return reply.status, body
    finally:
        connection.close()


def test_real_tls_response_is_discarded_once_and_retry_forwards_same_response(
    tls, owner
):
    with gate_for(tls, owner) as gate:
        with pytest.raises(http.client.RemoteDisconnected):
            post(gate, tls)
        assert gate.dropped.wait(2)
        assert len(owner.received) == 1
        with ThreadPoolExecutor(max_workers=1) as pool:
            retry = pool.submit(post, gate, tls)
            time.sleep(0.1)
            assert not retry.done() and len(owner.received) == 1
            gate.allow_retry.set()
            assert retry.result(5) == (200, {"receipt": "local-owner-unit"})
        assert len(owner.received) == 2 and owner.received[0] == owner.received[1]
        assert [p["response_discarded"] for p in gate.proofs] == [True, False]
        assert gate.proofs[0]["response_hash"] == gate.proofs[1]["response_hash"]
        assert not gate.errors
        assert "private-unit-only" not in json.dumps(gate.proofs)
    assert not gate.thread.is_alive()


@pytest.mark.parametrize(
    "options",
    [
        {"path": "/other"},
        {"path": "/effect?extra=1"},
        {"body": {"event_id": "foreign"}},
        {"body": []},
        {"headers": {}},
        {"headers": {"Authorization": "Basic refused"}},
        {"headers": {"Authorization": "Bearer unit", "Transfer-Encoding": "chunked"}},
    ],
)
def test_wrong_path_identity_token_or_framing_never_reaches_owner(tls, owner, options):
    with gate_for(tls, owner) as gate:
        with pytest.raises((http.client.RemoteDisconnected, ConnectionError)):
            post(gate, tls, **options)
        assert not gate.dropped.is_set() and not gate.proofs
        assert not owner.received and gate.errors == ["ValueError"]


def test_no_positive_fault_proof_without_verified_commit(tls, owner):
    def reject(*args):
        raise RuntimeError("unit missing owner commit")

    with gate_for(tls, owner, verify_committed=reject) as gate:
        with pytest.raises(http.client.RemoteDisconnected):
            post(gate, tls)
        assert not gate.dropped.is_set() and not gate.proofs
        assert gate.errors == ["RuntimeError"]


def test_real_transient_error_is_forwarded_after_initial_verified_response(tls, owner):
    with gate_for(tls, owner) as gate:
        with pytest.raises(http.client.RemoteDisconnected):
            post(gate, tls)
        owner.state.update(status=503, body=b"actual local unit owner unavailable")
        gate.allow_retry.set()
        assert post(gate, tls) == (503, "actual local unit owner unavailable")
        assert not gate.errors and gate.proofs[-1]["committed"] is None
        assert gate.proofs[-1]["upstream_status"] == 503


def test_shutdown_releases_gated_attempt_without_forwarding_again(tls, owner):
    gate = gate_for(tls, owner)
    gate.__enter__()
    with pytest.raises(http.client.RemoteDisconnected):
        post(gate, tls)
    with ThreadPoolExecutor(max_workers=1) as pool:
        retry = pool.submit(post, gate, tls)
        time.sleep(0.1)
        gate.__exit__()
        with pytest.raises(http.client.RemoteDisconnected):
            retry.result(5)
    assert len(owner.received) == 1 and not gate.thread.is_alive()


def test_opt_in_and_bare_parent_pass_cannot_grant_installed_acceptance(monkeypatch):
    monkeypatch.setattr(
        journey.history, "run_acceptance", lambda *a, **k: {"status": "PASS"}
    )
    for execute, env in (
        (False, {}),
        (True, {}),
        (False, {journey.EXECUTION_ENV: "1"}),
    ):
        assert journey.run_acceptance(env, execute=execute)["executed"] is False
    result = journey.run_acceptance({journey.EXECUTION_ENV: "1"}, execute=True)
    assert (
        result["status"] == "FAIL"
        and result["ack_loss_installed_acceptance"] == "NOT_GRANTED"
    )
    assert result["parent_a9_installed_acceptance"] == "NOT_GRANTED"


def test_profile_override_is_private_and_adds_no_product_process(tmp_path):
    profile = journey.build_profile("unit-input")
    assert profile["leave_classes"] == ["ANNUAL_LEAVE"]
    assert profile["leave_start"] == profile["leave_end"]
    assert "authority" not in profile
    path = journey.publisher_override(
        {
            "runtime_dir": tmp_path,
            "runtime_env": {"NEX_HR_RUNTIME_IMAGE": "unit/hr@sha256:" + "a" * 64},
        },
        tmp_path / "control",
        "172.30.0.4",
    )
    spec = json.loads(path.read_text())
    assert set(spec["services"]) == {journey.PUBLISHER, "ack-response-loss"}
    assert spec["services"]["ack-response-loss"]["read_only"] is True
    assert "privileged" not in spec["services"]["ack-response-loss"]
    assert spec["services"]["ack-response-loss"]["networks"] == ["service"]
    assert set(spec["services"][journey.PUBLISHER]) == {"environment", "extra_hosts"}
    assert path.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize(
    "failure",
    [None, "status", "event", "hash", "effect", "semantic", "receipt", "missing"],
)
def test_commit_observation_binds_real_ack_to_unique_owner_receipt(
    monkeypatch, failure
):
    delivery = source_for().delivery
    body = delivery.model_dump(mode="json")
    receipt_id = str(uuid4())
    ack = {
        "schema_version": "hr.approval-effect-ack.v2",
        "event_id": str(delivery.event_id),
        "event_payload_hash": delivery.event_payload_hash,
        "effect_id": str(delivery.event_payload.effect_id),
        "effect_semantic_hash": delivery.event_payload.effect_semantic_hash,
        "effect_receipt_id": receipt_id,
    }
    row = {
        "event_id": ack["event_id"],
        "event_payload_hash": ack["event_payload_hash"],
        "effect_receipt_id": receipt_id,
    }
    if failure in {"event", "effect"}:
        ack[{"event": "event_id", "effect": "effect_id"}[failure]] = str(uuid4())
    if failure in {"hash", "semantic"}:
        ack[
            {"hash": "event_payload_hash", "semantic": "effect_semantic_hash"}[failure]
        ] = "sha256:" + "0" * 64
    if failure == "receipt":
        row["effect_receipt_id"] = str(uuid4())
    monkeypatch.setattr(
        journey.cancellation,
        "read_rows",
        lambda *a: [] if failure == "missing" else [row],
    )
    monkeypatch.setattr(journey.history, "row_snapshot", lambda *a: {"observed": True})
    config = {
        "tenant_id": delivery.tenant_id,
        "fault_cancellation": {
            "status": {
                "event_id": str(delivery.event_id),
                "event_payload_hash": delivery.event_payload_hash,
            }
        },
    }
    values = {"urls": {"nex-hr": "not-used"}}
    if failure is not None:
        with pytest.raises(RuntimeError):
            journey.observe_commit(
                values, config, body, 503 if failure == "status" else 200, ack
            )
    else:
        assert journey.observe_commit(values, config, body, 200, ack)["select_only"]
