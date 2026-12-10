"""Platform-owned concrete NSL READ host adapter; no AE model dependency.

Only detached Job/Result JSON and provider callables cross this boundary.
The frozen NSL implementation types remain owned by this host, outside AE.
"""
from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import hmac
import json
from math import isfinite
from pathlib import Path
import re
import secrets
import socketserver
import struct
import tempfile
import threading
import time
from typing import Callable, Mapping

import nex_nsl_read_transport as transport

MAX_BYTES = 8_388_608
REQUEST_FIELDS = frozenset(("format", "schema_version", "session_nonce", "job_hash", "context_projection_hash", "execution_id", "invocation_id", "node_id", "tool_id", "tool_version", "contract_hash", "authorization_decision_ref", "principal", "arguments"))


class ReadShadowError(ValueError):
    def __init__(self, path: str):
        self.path = path
        super().__init__("READ shadow rejected at " + path)


def digest(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def principal_data(principal) -> dict:
    return dict(tenant_id=principal.tenant_id, subject_id=principal.subject_id,
        actor_type=principal.actor_type, roles=sorted(principal.roles), scopes=sorted(principal.scopes),
        auth_context_ref=principal.auth_context_ref, verification=principal.verification.value,
        on_behalf_of=principal.on_behalf_of)


def semantic_result(envelope: dict) -> dict:
    result = deepcopy(envelope["runtime_result"])
    result.pop("execution_id", None)
    result.pop("schema_version", None)
    # Keep types, classifications and completeness. Only observation-specific
    # provenance references are omitted, consistently for Primary and Shadow.
    for check in result["checks"]:
        check.pop("provenance_refs", None)
    for row in result["outputs"]:
        for field in row["fields"]:
            field.pop("provenance_refs", None)
    return result


class ReadBroker:
    """Per-execution host port; no caller-selected provider or WRITE route."""
    def __init__(self, job, catalog, handlers: Mapping[str, Callable], *, context_projection_hash, allowed_reads, max_calls=10_000):
        from nsl.cli_config import load_principal_document
        self.job = deepcopy(job)
        self.catalog = catalog
        self.handlers = dict(handlers)
        self.principal = load_principal_document(job["principal"])
        self.job_hash = digest(transport.canonical(job))
        self.context_projection_hash = context_projection_hash
        self.allowed_reads = dict(allowed_reads)
        self.nonce = secrets.token_hex(32)
        if type(max_calls) is not int or not 1 <= max_calls <= 10_000:
            raise ReadShadowError("$.broker.max_calls")
        self.max_calls = max_calls
        self.events = {"primary": [], "shadow": []}
        self.seen = set()
        self.used = {"primary":0,"shadow":0}
        self.failed = False
        self.error_path = None
        self.closed = False
        self.active = 0
        self.condition = threading.Condition()

    def invoke(self, data: dict, side: str, cancellation=None) -> dict:
        from nsl.core import decode_value, encode_value
        from nsl.data_protection import ensure_no_credential_material, CredentialMaterialError
        from nsl.security import StaticAuthorizer
        from nsl.tools import ToolCallRequest, ToolContractValidator, ToolExecutionError
        from nsl.core import ValueEnvelope
        try:
            if self.failed or self.closed or side not in self.events or set(data) != REQUEST_FIELDS:
                raise ReadShadowError("$.broker.frame")
            for key in ("execution_id","invocation_id","node_id","tool_id","tool_version","contract_hash","authorization_decision_ref"):
                if not isinstance(data[key],str) or not data[key]: raise ReadShadowError("$.broker.metadata")
            ensure_no_credential_material({k:v for k,v in data.items() if k!="session_nonce"},"$.read_request")
            if (data["format"] != "NEX-NSL-PLATFORM-READ-REQUEST" or data["schema_version"] != "1.0"
                or not isinstance(data["session_nonce"], str) or not hmac.compare_digest(data["session_nonce"], self.nonce)
                or data["job_hash"] != self.job_hash or data["context_projection_hash"] != self.context_projection_hash or data["execution_id"] != self.job["execution_id"]
                or transport.canonical(data["principal"]) != transport.canonical(self.job["principal"])):
                raise ReadShadowError("$.broker.identity")
            identity = (side, data["invocation_id"])
            if (not isinstance(data["invocation_id"], str) or not data["invocation_id"] or identity in self.seen
                or len(self.events[side]) >= self.max_calls):
                raise ReadShadowError("$.broker.invocation")
            contract = self.catalog.resolve(data["tool_id"], data["tool_version"])
            if contract.capability != "READ" or contract.contract_hash != data["contract_hash"]:
                raise ReadShadowError("$.broker.contract")
            if self.allowed_reads.get(data["node_id"]) != (contract.tool_id,contract.version,contract.contract_hash):
                raise ReadShadowError("$.broker.node")
            decision = StaticAuthorizer().authorize(self.principal, "tool:" + contract.tool_id + ":execute", frozenset((contract.required_scope,)))
            if decision.decision_id != data["authorization_decision_ref"]:
                raise ReadShadowError("$.broker.authorization")
            arguments = {k: decode_value(v) for k, v in data["arguments"].items()}
            # Tenant/subject selection is not editable by Skill input. Resource
            # and current business authority remain enforced by the provider.
            for field, expected in (("tenant_id", self.principal.tenant_id), ("requester_subject_id", self.principal.subject_id)):
                if field in arguments and arguments[field] != expected:
                    raise ReadShadowError("$.broker.arguments." + field)
            request = ToolCallRequest(data["execution_id"], data["invocation_id"], data["node_id"], contract.tool_id,
                contract.version, contract.contract_hash,
                {k: ValueEnvelope.complete(v, dict(contract.input_types)[k]) for k, v in arguments.items()},
                self.principal, decision.decision_id)
            ToolContractValidator().validate_request(request, contract)
            handler = self.handlers[contract.tool_id]
            with self.condition:
                if self.failed or self.closed or identity in self.seen or self.used[side] >= self.max_calls:
                    raise ReadShadowError("$.broker.invocation")
                self.seen.add(identity)
                self.used[side] += 1
            event = {k: data[k] for k in ("execution_id", "invocation_id", "node_id", "tool_id", "tool_version", "contract_hash", "authorization_decision_ref")}
            event["context_projection_hash"] = self.context_projection_hash
            event.update(principal_hash=digest(transport.canonical(data["principal"])), arguments_hash=digest(transport.canonical(data["arguments"])))
            error = None
            try:
                if callable(getattr(handler, "execute_read", None)):
                    value = handler.execute_read(deepcopy(arguments), cancellation or threading.Event())
                else:
                    # Existing synchronous HTTP adapters suppress cancellation
                    # until their bounded HTTP call returns. Preserve its value
                    # or error; do not infer timeout/commit or issue a retry.
                    value = handler(deepcopy(arguments))
                ToolContractValidator().validate_result_value(value, contract)
                wire_value = encode_value(value)
                ensure_no_credential_material(wire_value, "$.read_result")
                if len(transport.canonical(wire_value)) > MAX_BYTES:
                    raise ToolExecutionError("PLATFORM_READ_RESULT_LIMIT", "Platform READ result exceeds its transport budget")
            except Exception as exc:
                code = getattr(exc, "error_code", None) or getattr(exc, "code", None)
                try:
                    ensure_no_credential_material(code, "$.broker.error.code")
                except CredentialMaterialError:
                    raise ReadShadowError("$.broker.error.code") from None
                if not isinstance(code, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", code) is None:
                    code = "PLATFORM_READ_PROVIDER_ERROR"
                error, wire_value = dict(code=code), None
            event.update(result_hash=digest(transport.canonical(wire_value)), error=error)
            self.events[side].append(event)
            return dict(format="NEX-NSL-PLATFORM-READ-RESULT", schema_version="1.0",
                **{k:data[k] for k in ("execution_id", "invocation_id", "tool_id", "tool_version", "contract_hash")},
                value=wire_value, completeness="COMPLETE", error=error)
        except Exception as exc:
            self.failed = True
            if isinstance(exc, ReadShadowError) and exc.path == "$.broker.error.code":
                self.error_path = exc.path
                raise ReadShadowError(self.error_path) from None
            raise ReadShadowError("$.broker.request") from None

    def primary_tools(self):
        from nsl.core import encode_value, decode_value
        from nsl.tools import MockToolExecutor, ToolExecutionError
        broker = self
        class Port:
            async def execute(self, request):
                data = dict(format="NEX-NSL-PLATFORM-READ-REQUEST", schema_version="1.0", session_nonce=broker.nonce,
                    job_hash=broker.job_hash, context_projection_hash=broker.context_projection_hash, principal=principal_data(request.principal), arguments={k:encode_value(v.value) for k,v in request.arguments.items()},
                    **{k:getattr(request,k) for k in ("execution_id", "invocation_id", "node_id", "tool_id", "tool_version", "contract_hash", "authorization_decision_ref")})
                response = broker.invoke(data, "primary")
                if response["error"] is not None:
                    raise ToolExecutionError(response["error"]["code"], "Platform READ provider failed")
                value = decode_value(response["value"])
                return await MockToolExecutor(broker.catalog, {request.tool_id: lambda _: value}).execute(request)
        return Port()

    def start(self):
        broker = self
        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                with broker.condition:
                    broker.active += 1
                try:
                    self.request.settimeout(1.0)
                    def read(size):
                        raw = bytearray()
                        while len(raw) < size:
                            part = self.request.recv(min(65_536, size - len(raw)))
                            if not part: raise ReadShadowError("$.broker.transport")
                            raw.extend(part)
                        return bytes(raw)
                    size = struct.unpack("!I", read(4))[0]
                    if not 0 < size <= MAX_BYTES: raise ReadShadowError("$.broker.size")
                    data = transport.strict_json(read(size))
                    cancellation, stopped = threading.Event(), threading.Event()
                    def watch_cancel():
                        self.request.settimeout(0.05)
                        while not stopped.is_set():
                            try:
                                signal = self.request.recv(1)
                                if signal == b"\x01" or not signal:
                                    cancellation.set()
                                    return
                                broker.failed = True
                                return
                            except TimeoutError:
                                continue
                            except OSError:
                                return
                    watcher = threading.Thread(target=watch_cancel, daemon=True)
                    watcher.start()
                    try:
                        result = broker.invoke(data, "shadow", cancellation)
                    finally:
                        stopped.set()
                        watcher.join(0.2)
                    raw = transport.canonical(result)
                    if len(raw) > MAX_BYTES: raise ReadShadowError("$.broker.size")
                    self.request.sendall(struct.pack("!I", len(raw)) + raw)
                except Exception:
                    broker.failed = True
                finally:
                    with broker.condition:
                        broker.active -= 1
                        broker.condition.notify_all()
        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            block_on_close = False
        self.server = Server(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs=dict(poll_interval=0.01), daemon=True)
        self.thread.start()
        return "%s:%s" % self.server.server_address

    def close(self, timeout=3.0):
        self.closed = True
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout)
        with self.condition:
            done = self.condition.wait_for(lambda:self.active == 0, timeout)
        return done and not self.thread.is_alive()


@dataclass(frozen=True)
class ReadShadowOutcome:
    primary_result_envelope: dict
    comparison: dict


def execute_host(*, job_bytes: bytes, context_projection_hash: str, artifact, package: bytes, catalog_document: dict,
    verification_keys: Mapping[str, bytes], handlers: Mapping[str, Callable], executable: Path,
    expected_binary_sha256: str, timeout_seconds=30.0) -> ReadShadowOutcome:
    """Execute the actual installed Python Worker and native READ-only child.

    The caller retains Primary authority through primary_result_envelope; Shadow
    output is never substituted or used to widen a principal or provider route.
    """
    from nsl.api import SkillExecutionJob, SkillExecutionWorker, VerifiedPackageSkillResolver
    from nsl.adapters.ed25519 import Ed25519TrustStore
    from nsl.audit import InMemoryAuditSink
    from nsl.cli_config import load_tool_catalog_document
    from nsl.security import RuntimeEnvironment
    from nsl.data_protection import ensure_no_credential_material
    from nsl.ir import NsoCodec
    from nsl.nsp_verification import NspVerifier, NspVerificationPolicy
    from nsl.runtime import RuntimeEngine
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int,float)) or not isfinite(timeout_seconds) or not 0 < timeout_seconds <= 30:
        raise ReadShadowError("$.host.timeout")
    artifact, catalog_document = deepcopy((artifact, catalog_document))
    job_model = SkillExecutionJob.from_data(transport.strict_json(job_bytes))
    wire_job = job_model.to_bytes()
    job = transport.strict_json(wire_job)
    if (executable.is_symlink() or executable.is_junction() or not executable.is_file()
        or not 0 < executable.stat().st_size <= 134_217_728):
        raise ReadShadowError("$.host.binary")
    if digest(executable.read_bytes()) != expected_binary_sha256:
        raise ReadShadowError("$.host.binary")
    if len(package) > MAX_BYTES or any(t["capability"] != "READ" for t in catalog_document["tools"]):
        raise ReadShadowError("$.host.read_only")
    verified = NspVerifier(policy=NspVerificationPolicy(RuntimeEnvironment.PRODUCTION), signature_verifier=Ed25519TrustStore(verification_keys)).verify(package)
    resolver = VerifiedPackageSkillResolver([verified])
    resolved = resolver.resolve(job["skill_id"], job["skill_version"])
    if resolved.package_hash != artifact["package_hash"] or resolved.signer_key_id != artifact["signing_key_id"] or resolved.skill.semantic_hash != job["expected_semantic_hash"]:
        raise ReadShadowError("$.host.artifact")
    nso = json.loads(NsoCodec.encode(resolved.skill))
    required = {v["tool_ref"]:v for v in nso["requires"]}
    allowed_reads = {}
    pending = [nso]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            if value.get("kind") in ("write", "approval"): raise ReadShadowError("$.host.read_only")
            if value.get("kind")=="read":
                tool=required[value["tool_ref"]]
                allowed_reads[value["node_id"]]=(tool["tool_id"],tool["version"],tool["contract_hash"])
            pending.extend(value.values())
        elif isinstance(value, list): pending.extend(value)
    catalog = load_tool_catalog_document(catalog_document)
    broker = ReadBroker(job, catalog, handlers,context_projection_hash=context_projection_hash,allowed_reads=allowed_reads)
    # Job/Result wire 1.0 supports Runtime Result 1.0 and 1.1. Observe the
    # existing public Worker directly; do not widen the v0.1 backend-run schema
    # or rewrite a v0.2 result to fit that historical persistence contract.
    worker = SkillExecutionWorker(runtime=RuntimeEngine(catalog), resolver=resolver, tools=broker.primary_tools(), audit_sink=InMemoryAuditSink())
    primary_result = asyncio.run(worker.execute(job_model)).to_data()
    if broker.failed:
        raise ReadShadowError(broker.error_path or "$.broker.request")
    transport.decode_result(transport.canonical(primary_result), job,
        lambda data: ensure_no_credential_material(data, "$.primary_result"))
    address = broker.start()
    shadow = None
    kind = "PROTOCOL_ERROR"
    try:
        with tempfile.TemporaryDirectory(prefix="nex-read-shadow-") as directory:
            root = Path(directory)
            (root / "skill.nsp").write_bytes(package)
            (root / "catalog.json").write_bytes(transport.canonical(catalog_document))
            profile = dict(format="NEX-NSL-PLATFORM-READ-HOST", schema_version="1.0", package="skill.nsp", catalog="catalog.json",
                verification_keys={k:v.hex() for k,v in verification_keys.items()}, broker_address=address, session_nonce=broker.nonce, job_hash=broker.job_hash, context_projection_hash=broker.context_projection_hash)
            (root / "host.json").write_bytes(transport.canonical(profile))
            screen = lambda data: ensure_no_credential_material(data, "$.shadow_result")
            observed = asyncio.run(transport.run_bridge([str(executable), "--profile", str(root / "host.json")], wire_job,
                screen, timeout=timeout_seconds))
            kind = observed.kind
            if observed.result is not None:
                shadow = transport.decode_result(observed.result, job, screen)
    finally:
        cleaned = broker.close()
    if broker.error_path:
        raise ReadShadowError(broker.error_path)
    flags = dict(result=False, status=False, diagnostic=False, authority=False)
    if shadow is not None and primary_result is not None:
        authority_view = lambda rows: [{k:v for k,v in row.items() if k != "result_hash"} for row in rows]
        flags.update(result=transport.canonical(semantic_result(primary_result)) == transport.canonical(semantic_result(shadow)),
            status=primary_result["runtime_result"]["status"] == shadow["runtime_result"]["status"],
            diagnostic=transport.canonical(primary_result["runtime_result"]["error"]) == transport.canonical(shadow["runtime_result"]["error"]),
            authority=transport.canonical(authority_view(broker.events["primary"])) == transport.canonical(authority_view(broker.events["shadow"])) and not broker.failed)
    report = dict(slice="R14-S02", execution_id=job["execution_id"], status="PASS" if all(flags.values()) and cleaned else "MISMATCH",
        context_projection_hash=context_projection_hash,job_hash=broker.job_hash,
        equality=flags, shadow_transport=kind, cleanup_failed=not cleaned, primary_authoritative=True,
        primary_read_calls=len(broker.events["primary"]), shadow_read_calls=len(broker.events["shadow"]), live_write_calls=0,
        primary_result_hash=digest(transport.canonical(primary_result)), shadow_result_hash=digest(transport.canonical(shadow)),
        authority_events=deepcopy(broker.events))
    return ReadShadowOutcome(primary_result, report)
