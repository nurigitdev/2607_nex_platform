"""Acceptance-only TLS forwarder that discards one verified real response."""

import http.client
import json
import socket
import ssl
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock, Thread

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref


class ResponseLossGate:
    def __init__(
        self,
        *,
        certificate,
        private_key,
        ca_file,
        upstream_host,
        upstream_port,
        path,
        identity,
        verify_committed,
        bind_host="0.0.0.0",
        bind_port=0,
        connect_host="127.0.0.1",
    ):
        if not path.startswith("/") or "?" in path or not identity:
            raise ValueError("An exact path and pinned event identity are required")
        self.path, self.identity = path, dict(identity)
        self.verify_committed = verify_committed
        self.upstream_host, self.upstream_port = upstream_host, upstream_port
        self.connect_host = connect_host
        self.client_context = ssl.create_default_context(cafile=str(ca_file))
        self.dropped, self.allow_retry, self.closed = Event(), Event(), Event()
        self.lock, self.proofs, self.errors = Lock(), [], []
        self.requests = 0
        gate = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.close_connection = True
                try:
                    self.connection.settimeout(15)
                    if self.path != gate.path or self.headers.get("Transfer-Encoding"):
                        raise ValueError("Request framing/path refused")
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 1024 * 1024:
                        raise ValueError("Bounded JSON request required")
                    raw = self.rfile.read(length)
                    body = json.loads(raw)
                    if not isinstance(body, dict) or any(
                        body.get(k) != v for k, v in gate.identity.items()
                    ):
                        raise ValueError("Pinned event differs")
                    if not self.headers.get("Authorization", "").startswith("Bearer "):
                        raise ValueError("Original signed service token required")
                    with gate.lock:
                        gate.requests += 1
                        first = gate.requests == 1
                    if not first:
                        while not gate.allow_retry.wait(0.1):
                            if gate.closed.is_set():
                                return
                        if gate.closed.is_set():
                            return
                    status, response, headers = gate.forward(raw, self.headers)
                    ack = json.loads(response) if first or status == 200 else None
                    proof = (
                        gate.verify_committed(body, status, ack)
                        if first or status == 200
                        else None
                    )
                    with gate.lock:
                        gate.proofs.append(
                            {
                                "request_hash": semantic_sha256_hash_ref(body),
                                "response_hash": semantic_sha256_hash_ref(
                                    ack
                                    if ack is not None
                                    else {"raw_response_hex": response.hex()}
                                ),
                                "upstream_status": status,
                                "response_discarded": first,
                                "committed": proof,
                            }
                        )
                    if first:
                        self.connection.shutdown(socket.SHUT_RDWR)
                        self.connection.close()
                        gate.dropped.set()
                        return
                    self.send_response(status)
                    self.send_header(
                        "Content-Type", headers.get("Content-Type", "application/json")
                    )
                    self.send_header("Content-Length", str(len(response)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(response)
                except (
                    OSError,
                    ValueError,
                    http.client.HTTPException,
                    RuntimeError,
                ) as exc:
                    with gate.lock:
                        gate.errors.append(type(exc).__name__)

            def do_GET(self):
                self.close_connection = True

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(certificate), str(private_key))

        class Server(ThreadingHTTPServer):
            daemon_threads = False

            def get_request(self):
                connection, address = super().get_request()
                connection.settimeout(15)
                try:
                    return context.wrap_socket(connection, server_side=True), address
                except OSError:
                    connection.close()
                    raise

            def handle_error(self, *args):
                with gate.lock:
                    gate.errors.append("HandlerError")

        self.server = Server((bind_host, bind_port), Handler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    @property
    def port(self):
        return self.server.server_address[1]

    def forward(self, raw, headers):
        # Connect locally but validate the actual canonical upstream TLS identity.
        connection = http.client.HTTPSConnection(
            self.upstream_host, self.upstream_port, timeout=15
        )
        connection.sock = self.client_context.wrap_socket(
            socket.create_connection(
                (self.connect_host, self.upstream_port), timeout=15
            ),
            server_hostname=self.upstream_host,
        )
        try:
            connection.request(
                "POST",
                self.path,
                body=raw,
                headers={
                    "Authorization": headers["Authorization"],
                    "Content-Type": "application/json",
                    "Cache-Control": "no-store",
                },
            )
            reply = connection.getresponse()
            data = reply.read(1024 * 1024 + 1)
            if len(data) > 1024 * 1024:
                raise ValueError("Bounded response required")
            return reply.status, data, dict(reply.headers)
        finally:
            connection.close()

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.closed.set()
        self.allow_retry.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        if self.thread.is_alive():
            raise RuntimeError("Response-loss gate failed to stop")


def write_control(path, payload):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload))
    temporary.chmod(0o600)
    temporary.replace(path)


def serve_control(directory):
    """Private file handshake lets the host verify a real owner commit by SELECT."""
    config = json.loads((directory / "config.json").read_text())
    original = {}

    def verified(body, status, ack):
        request_hash = semantic_sha256_hash_ref(body)
        response_hash = semantic_sha256_hash_ref(ack)
        if original:
            if (
                request_hash != original["request_hash"]
                or response_hash != original["response_hash"]
            ):
                raise ValueError("Replay differs from actual verified owner ACK")
            return original["committed"]
        write_control(
            directory / "awaiting-commit.json",
            {"body": body, "status": status, "ack": ack},
        )
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            approved = directory / "approved.json"
            if approved.exists():
                proof = json.loads(approved.read_text())
                if (
                    proof["request_hash"] != request_hash
                    or proof["response_hash"] != response_hash
                ):
                    raise ValueError("Host commit observation differs")
                original.update(proof)
                return proof["committed"]
            time.sleep(0.1)
        raise RuntimeError("Host commit observation was not approved")

    with ResponseLossGate(**config, verify_committed=verified) as gate:
        write_control(directory / "ready.json", {"port": gate.port})
        while not (directory / "stop").exists():
            if (directory / "allow-retry").exists():
                gate.allow_retry.set()
            with gate.lock:
                write_control(
                    directory / "state.json",
                    {
                        "dropped": gate.dropped.is_set(),
                        "proofs": gate.proofs,
                        "errors": gate.errors,
                    },
                )
            time.sleep(0.1)


if __name__ == "__main__":
    import sys

    serve_control(Path(sys.argv[1]))
