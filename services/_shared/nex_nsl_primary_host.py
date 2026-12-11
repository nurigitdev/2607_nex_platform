"""Explicit development/test Primary transport. No fallback or duplicate WRITE."""
from __future__ import annotations
import asyncio
from dataclasses import dataclass
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import socket
import socketserver
import struct
import tempfile
import threading
from nex_nsl_read_transport import canonical, strict_json, run_child, MAX_BYTES
from nsl.data_protection import ensure_no_credential_material as _screen

def ensure_no_credential_material(value):
    _screen(value, 'protected_write')

@dataclass(frozen=True)
class NativePrimaryError(Exception):
    path: str

    def __str__(self):
        return f'{self.path}: native Primary host rejected'

def digest(raw):
    return 'sha256:' + hashlib.sha256(raw).hexdigest()
METHODS = frozenset(('admit', 'artifact.admit', 'prepare', 'resume', 'checkpoint.save', 'checkpoint.claim', 'checkpoint.release', 'checkpoint.consume', 'approval.publish', 'approval.verify', 'policy', 'idempotency.reserve', 'write.requested', 'write.execute', 'write.outcome', 'verify', 'read', 'progress', 'snapshot.job', 'result.store', 'snapshot.put', 'snapshot.get'))

def exact_read(stream, n):
    out = bytearray()
    while len(out) < n:
        chunk = stream.recv(n - len(out))
        if not chunk:
            raise NativePrimaryError('$.broker.frame')
        out.extend(chunk)
    return bytes(out)

def _open_broker(dispatch, *, input_hash):
    nonce = secrets.token_hex(32)
    lock = threading.Lock()
    seen = set()
    failed = False

    class Handler(socketserver.BaseRequestHandler):

        def handle(self):
            nonlocal failed
            self.request.settimeout(35)
            try:
                size = struct.unpack('!I', exact_read(self.request, 4))[0]
                if not 0 < size <= MAX_BYTES:
                    raise NativePrimaryError('$.broker.bytes')
                raw = exact_read(self.request, size)
                request = strict_json(raw)
                if set(request) != {'method', 'arguments', 'input_hash', 'session_nonce', 'sequence'}:
                    raise NativePrimaryError('$.broker.fields')
                method = request['method']
                sequence = request['sequence']
                with lock:
                    if failed or method not in METHODS or request['input_hash'] != input_hash or (not isinstance(request['session_nonce'], str)) or (not hmac.compare_digest(request['session_nonce'], nonce)) or (type(sequence) is not int) or (sequence < 0) or (sequence >= 10000) or (sequence in seen):
                        raise NativePrimaryError('$.broker.binding')
                    seen.add(sequence)
                ensure_no_credential_material(request['arguments'])
                cancel = threading.Event()
                finished = threading.Event()

                def monitor():
                    nonlocal failed
                    while not finished.is_set():
                        try:
                            value = self.request.recv(1)
                            if value == b'\x01':
                                cancel.set()
                                return
                            if not value:
                                cancel.set()
                                return
                            with lock:
                                failed = True
                            cancel.set()
                            return
                        except socket.timeout:
                            continue
                        except OSError:
                            return
                self.request.settimeout(0.1)
                watch = threading.Thread(target=monitor, daemon=True)
                watch.start()
                try:
                    try:
                        result = dispatch(method, request['arguments'], cancel)
                        if hasattr(result, '__await__'):
                            result = asyncio.run(result)
                        ensure_no_credential_material(result)
                        data = canonical(dict(request_hash=digest(raw), result=result, error=None))
                    except Exception as exc:
                        provider_paths = {'$.provider.cancelled': 'PROVIDER_CANCELLED', '$.provider.timeout': 'PROVIDER_TIMEOUT', '$.provider.connection_lost': 'PROVIDER_CONNECTION_LOST', '$.provider.exception': 'PROVIDER_EXCEPTION'}
                        code = provider_paths.get(exc.path, 'DEPENDENCY') if isinstance(exc, NativePrimaryError) else 'DEPENDENCY'
                        data = canonical(dict(request_hash=digest(raw), result=None, error=code))
                    if len(data) > MAX_BYTES:
                        raise NativePrimaryError('$.broker.bytes')
                    self.request.sendall(struct.pack('!I', len(data)) + data)
                finally:
                    finished.set()
            except (Exception,):
                with lock:
                    failed = True

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = False
        daemon_threads = False
    server = Server(('127.0.0.1', 0), Handler)
    worker = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
    worker.start()
    return (dict(broker_address=f'127.0.0.1:{server.server_address[1]}', session_nonce=nonce), server, worker)

class broker:
    """Class scope preserves frozen errors while always awaiting handler cleanup."""

    def __init__(self, dispatch, *, input_hash):
        self.dispatch = dispatch
        self.input_hash = input_hash

    def __enter__(self):
        address, self.server, self.worker = _open_broker(self.dispatch, input_hash=self.input_hash)
        return address

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join()

async def execute_primary(*, environment, document, executable, expected_binary_sha256, dispatch, timeout_seconds=30):
    if environment not in ("local_mock", "test"):
        raise NativePrimaryError("$.environment")
    if environment != "test" and document.get("action") in ("SUSPEND", "RESUME"):
        raise NativePrimaryError("$.environment.write")
    path = Path(executable)
    if path.is_symlink() or path.is_junction() or (not path.is_file()) or (digest(path.read_bytes()) != expected_binary_sha256):
        raise NativePrimaryError('$.binary')
    if document.get("format") == "NEX-NSL-DEV-TEST-COMPILE":
        # Logical compiler sources are never logged or persisted by transport.
        # Public Job/Result and all non-source compile metadata remain screened.
        ensure_no_credential_material({k:v for k,v in document.items() if k not in ("source","includes")})
    else:
        ensure_no_credential_material(document)
    raw = canonical(document)
    if not 0 < len(raw) <= MAX_BYTES:
        raise NativePrimaryError('$.input.bytes')
    with broker(dispatch, input_hash=digest(raw)) as address, tempfile.TemporaryDirectory(prefix='nex-native-primary-') as directory:
        profile = Path(directory) / 'profile.json'
        profile.write_bytes(canonical(address | dict(mode='DEV_TEST_RUST_PRIMARY', input_hash=digest(raw))))
        profile.chmod(384)
        observed = await run_child([str(path), '--profile', str(profile)], raw, timeout_seconds)
    if observed.kind != 'RECEIVED' or observed.result is None:
        return dict(transport=observed.kind, cleanup_failed=observed.cleanup_failed, result=None, automatic_write_retries=0)
    result = strict_json(observed.result)
    ensure_no_credential_material(result)
    if set(result) != {'status', 'execution', 'path'} or result['status'] not in ('ERROR', 'EXECUTED'):
        raise NativePrimaryError('$.result')
    return dict(transport='OK', cleanup_failed=observed.cleanup_failed, result=result, automatic_write_retries=0)
