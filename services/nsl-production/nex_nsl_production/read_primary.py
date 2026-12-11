"""One admitted native READ attempt; durable Result delivery has no Runtime port."""
import asyncio
from copy import deepcopy
import hmac
import json
from pathlib import Path
import tempfile

from sqlalchemy import text as sql
from nex_nsl_read_host import ReadBroker, ReadShadowError, digest as wire_digest
from nex_nsl_read_transport import strict_json, run_bridge, decode_result

from .ledger import StorageBoundary, checked
from .model import canonical, digest, exact, fail, hash_ref, LimitedPrimaryError
from .read_admission import TARGET, BINARIES


def request_for(job, package_hash):
    return dict(tenant_id=job["principal"]["tenant_id"], subject_id=job["principal"]["subject_id"], execution_id=job["execution_id"], skill_id=job["skill_id"], skill_version=job["skill_version"], semantic_hash=job["expected_semantic_hash"], package_hash=package_hash, contracts={TARGET["tool_id"]: TARGET["contract_hash"]}, operation="READ", input_hash=digest(job))


def result_data(raw, job):
    from nsl.core import TypeRef, decode_value, ValueEnvelope
    result = decode_result(raw, job, canonical)
    r = result["runtime_result"]
    if r["status"] not in ("COMPLETED", "FAILED", "TOOL_ERROR", "VALIDATION_ERROR", "LIMIT_EXCEEDED", "CANCELLED") or any(r.get(k) is not None for k in ("write", "approval", "verification", "suspension")):
        fail("$.read.result.status")
    expected = {"project_id": "String", "revision": "Int", "state": "String", "work_set_hash": "String"}
    resources = exact(r["resources"], ("tool_calls", "loop_iterations", "emitted_rows", "max_collection_size_seen"), "$.read.result.resources")
    for key, maximum in (("tool_calls", 1), ("loop_iterations", 1), ("emitted_rows", 1), ("max_collection_size_seen", 100)):
        if type(resources[key]) is not int or not 0 <= resources[key] <= maximum:
            fail("$.read.result.resources")
    if len(r["outputs"]) > 1 or r["status"] == "COMPLETED" and len(r["outputs"]) != 1:
        fail("$.read.result.outputs")
    for row in r["outputs"]:
        exact(row, ("fields",), "$.read.result.row")
        if not isinstance(row["fields"], list) or len(row["fields"]) != 4 or {v.get("name") for v in row["fields"] if isinstance(v, dict)} != set(expected):
            fail("$.read.result.fields")
        for field in row["fields"]:
            exact(field, ("name", "type", "value", "presence", "completeness", "classification", "provenance_refs"), "$.read.result.field")
            value = decode_value(field["value"])
            typ = TypeRef.from_data(field["type"])
            if typ.to_data() != dict(kind="primitive", name=expected[field["name"]]) or type(value) is not (int if expected[field["name"]] == "Int" else str) or field["presence"] != ValueEnvelope.complete(value, typ).presence.value or field["completeness"] != "COMPLETE" or field["classification"] != "INTERNAL":
                fail("$.read.result.type")
    return result


class ReadResults:
    def __init__(self, ledger, rollout, request, owner, job):
        self.ledger, self.rollout, self.request, self.owner, self.job = ledger, rollout, request, owner, job
        self.params = dict(realm=ledger.realm, tenant=request["tenant_id"], business=request["business_operation_id"])
        self.job_hash = digest(job)

    def load(self):
        ledger = self.ledger
        ledger.authorize_native(self.rollout, self.request, self.owner["owner_hash"], delivery=True)
        with StorageBoundary(), ledger.sessions() as session, session.begin():
            ledger._rollout(session, self.rollout)
            row, _ = ledger._owner(session, self.request)
            saved = session.execute(sql("SELECT * FROM ae_nsl_limited_read_result WHERE realm=:realm AND tenant_id=:tenant AND business_operation_id=:business"), self.params).mappings().one_or_none()
            if saved is None:
                return None
            value = ledger._open(saved["body"], "read-result:" + self.owner["owner_hash"])
            if saved["owner_hash"] != self.owner["owner_hash"] or saved["job_hash"] != self.job_hash or saved["result_hash"] != digest(value) or row["state"] not in ("COMPLETED", "FAILED"):
                fail("$.read.result.integrity")
            return result_data(canonical(value), self.job)

    def save(self, value):
        value = result_data(canonical(value), self.job)
        ledger = self.ledger
        ledger.authorize_native(self.rollout, self.request, self.owner["owner_hash"])
        state = "COMPLETED" if value["runtime_result"]["status"] == "COMPLETED" else "FAILED"
        with StorageBoundary(), ledger.sessions() as session, session.begin():
            rollout, _ = ledger._rollout(session, self.rollout)
            row, _ = ledger._owner(session, self.request)
            if row is None or row["owner_hash"] != self.owner["owner_hash"] or row["state"] != "RUNNING":
                fail("$.read.result.lifecycle")
            session.execute(sql("INSERT INTO ae_nsl_limited_read_result(realm,tenant_id,business_operation_id,owner_hash,job_hash,result_hash,body)VALUES(:realm,:tenant,:business,:owner,:job,:hash,:body)"), dict(self.params, owner=self.owner["owner_hash"], job=self.job_hash, hash=digest(value), body=ledger._seal(value, "read-result:" + self.owner["owner_hash"])))
            version = row["version"] + 1
            changed = session.execute(sql("UPDATE ae_nsl_limited_owner SET state=:state,version=:version,state_body=:body WHERE realm=:realm AND tenant_id=:tenant AND business_operation_id=:business AND version=:expected"), dict(self.params, state=state, version=version, expected=row["version"], body=ledger._seal(dict(owner_hash=row["owner_hash"], state=state, version=version), "state:" + row["owner_hash"])))
            if changed.rowcount != 1:
                fail("$.read.result.version")
            ledger._event(session, rollout, "READ_RESULT", dict(owner_hash=row["owner_hash"], state=state, version=version, result_hash=digest(value), job_hash=self.job_hash))
        return deepcopy(value)


class PrimaryBroker(ReadBroker):
    def __init__(self, *args, ledger, rollout, request, owner, admission, **kwargs):
        super().__init__(*args, **kwargs)
        self.ledger, self.rollout, self.request, self.owner, self.admission = ledger, rollout, request, owner, admission
        self.started = False

    def invoke(self, data, side, cancellation=None):
        try:
            with StorageBoundary():
                if data.get("format") == "NEX-NSL-LIMITED-READ-START":
                    exact(data, ("format", "schema_version", "session_nonce", "job_hash", "owner_hash", "admission_sha256"), "$.read.start.fields")
                    if side != "shadow" or self.failed or self.closed or self.started or data["schema_version"] != "1.0" or not isinstance(data["session_nonce"], str) or not hmac.compare_digest(data["session_nonce"], self.nonce) or data["job_hash"] != self.job_hash or data["owner_hash"] != self.owner["owner_hash"] or data["admission_sha256"] != self.admission.digest:
                        fail("$.read.start.identity")
                    current = self.ledger.authorize_native(self.rollout, self.request, self.owner["owner_hash"])
                    if current["state"] != "ASSIGNED":
                        fail("$.read.attempt")
                    self.ledger.transition(self.rollout, self.request, self.owner["owner_hash"], expected_version=current["version"], state="RUNNING", evidence_ref="read-start:" + self.job_hash)
                    self.started = True
                    return dict(format="NEX-NSL-LIMITED-READ-STARTED", owner_hash=self.owner["owner_hash"], job_hash=self.job_hash, admission_sha256=self.admission.digest)
                if not self.started or side != "shadow":
                    fail("$.read.start.required")
                self.ledger.authorize_native(self.rollout, self.request, self.owner["owner_hash"])
                return super().invoke(data, side, cancellation)
        except Exception:
            self.failed = True
            self.error_path = "$.read.broker"
            raise ReadShadowError(self.error_path) from None


def execute_read(*, ledger, admission, rollout_id, business_operation_id, job_bytes, package, catalog_document, verification_keys, handlers, context_projection_hash, timeout_seconds=30.0):
    """Return the Rust Result; exact stored delivery never calls the child again."""
    with StorageBoundary():
        return _execute_read(ledger=ledger, admission=admission, rollout_id=rollout_id, business_operation_id=business_operation_id, job_bytes=job_bytes, package=package, catalog_document=catalog_document, verification_keys=verification_keys, handlers=handlers, context_projection_hash=context_projection_hash, timeout_seconds=timeout_seconds)


def _execute_read(*, ledger, admission, rollout_id, business_operation_id, job_bytes, package, catalog_document, verification_keys, handlers, context_projection_hash, timeout_seconds):
    from nsl.api import SkillExecutionJob, VerifiedPackageSkillResolver
    from nsl.adapters.ed25519 import Ed25519TrustStore
    from nsl.cli_config import load_tool_catalog_document
    from nsl.ir import NsoCodec
    from nsl.nsp_verification import NspVerifier, NspVerificationPolicy
    from nsl.security import RuntimeEnvironment
    if ledger.realm != "rehearsal":
        fail("$.admission.production_inputs")
    if type(timeout_seconds) not in (float, int) or not 0 < timeout_seconds <= 30:
        fail("$.read.timeout")
    hash_ref(context_projection_hash, "$.read.context")
    model = SkillExecutionJob.from_data(strict_json(job_bytes))
    job_bytes = model.to_bytes()
    job = strict_json(job_bytes)
    if any(job[k] != TARGET[t] for k, t in (("skill_id", "skill_id"), ("skill_version", "skill_version"), ("expected_semantic_hash", "semantic_hash"))):
        fail("$.read.selection")
    if wire_digest(package) != "sha256:599b18f6f458cbf42e9d5ed973877b60dd6e8b8f966b53a34f47715c2d3a5b70":
        fail("$.read.package")
    verified = NspVerifier(policy=NspVerificationPolicy(RuntimeEnvironment.PRODUCTION), signature_verifier=Ed25519TrustStore(verification_keys)).verify(package)
    resolved = VerifiedPackageSkillResolver([verified]).resolve(job["skill_id"], job["skill_version"])
    if resolved.package_hash != TARGET["package_hash"] or resolved.skill.semantic_hash != TARGET["semantic_hash"]:
        fail("$.read.package")
    selected = [t for t in catalog_document["tools"] if t["tool_id"] == TARGET["tool_id"]]
    if len(selected) != 1:
        fail("$.read.catalog")
    read_catalog = dict(tools=selected)
    catalog = load_tool_catalog_document(read_catalog)
    contract = catalog.resolve(TARGET["tool_id"], TARGET["tool_version"])
    if contract.capability != "READ" or contract.contract_hash != TARGET["contract_hash"] or set(handlers) != {TARGET["tool_id"]}:
        fail("$.read.contract")
    with ledger.sessions() as session, session.begin():
        _, descriptor = ledger._rollout(session, rollout_id)
        admission.verify_descriptor(descriptor.to_data())
    request = dict(request_for(job, resolved.package_hash), business_operation_id=business_operation_id)
    owner = ledger.assign(rollout_id, request)
    if owner["backend"] != "RUST" or owner["admission_sha256"] != admission.digest or owner["producer_commit"] != admission.source:
        fail("$.read.owner")
    results = ReadResults(ledger, rollout_id, request, owner, job)
    stored = results.load()
    if stored is not None:
        return stored
    if owner["state"] != "ASSIGNED":
        fail("$.read.attempt")
    ir = json.loads(NsoCodec.encode(resolved.skill))
    reads = read_nodes(ir)
    broker = PrimaryBroker(job, catalog, handlers, context_projection_hash=context_projection_hash, allowed_reads=reads, max_calls=1, ledger=ledger, rollout=rollout_id, request=request, owner=owner, admission=admission)
    address = broker.start()
    try:
        with tempfile.TemporaryDirectory(prefix="limited-read-") as directory:
            root = Path(directory)
            binary = root / BINARIES[admission.target]
            binary.write_bytes(admission.binary()); binary.chmod(0o500)
            (root / "skill.nsp").write_bytes(package)
            (root / "catalog.json").write_bytes(canonical(read_catalog))
            profile = dict(format="NEX-NSL-LIMITED-READ-HOST", schema_version="1.0", realm="REHEARSAL", package="skill.nsp", catalog="catalog.json", verification_keys={k:v.hex() for k,v in verification_keys.items()}, broker_address=address, session_nonce=broker.nonce, job_hash=broker.job_hash, context_projection_hash=context_projection_hash, owner_hash=owner["owner_hash"], tenant_id=request["tenant_id"], subject_id=request["subject_id"], admission_sha256=admission.digest)
            path = root / "host.json"; path.write_bytes(canonical(profile)); path.chmod(0o600)
            observed = asyncio.run(run_bridge([str(binary), "--profile", str(path)], job_bytes, canonical, timeout=timeout_seconds))
    finally:
        cleaned = broker.close()
    if broker.failed or not cleaned or observed.result is None:
        if broker.started:
            current = ledger.authorize_native(rollout_id, request, owner["owner_hash"])
            ledger.transition(rollout_id, request, owner["owner_hash"], expected_version=current["version"], state="FAILED", evidence_ref="read-transport:" + observed.kind)
        fail("$.read.cleanup" if not cleaned else "$.read.transport")
    return results.save(result_data(observed.result, job))


def read_nodes(ir):
    reads = {}
    pending = [ir]
    refs = {r["tool_ref"]: r for r in ir["requires"]}
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            if node.get("kind") in ("write", "approval"):
                fail("$.read.selection")
            if node.get("kind") == "read":
                r = refs[node["tool_ref"]]
                reads[node["node_id"]] = (r["tool_id"], r["version"], r["contract_hash"])
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)
    return reads
