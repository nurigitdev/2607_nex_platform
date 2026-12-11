from copy import deepcopy
import json
from uuid import uuid4

import pytest

from r15_s02_read_support import case, admission, harness, ROOT
from nex_nsl_production.model import canonical, LimitedPrimaryError
from nex_nsl_production.read_admission import TARGET, admit, sha
from nex_nsl_production.read_primary import execute_read


@pytest.fixture
def prepared(tmp_path):
    admitted, entry = admission(tmp_path / "bundle")
    h = harness(tmp_path, admitted)
    c = case()
    calls = []
    def provider(arguments):
        calls.append(deepcopy(arguments))
        return dict(project_id=arguments["project_id"], revision=1, state="ACTIVE", work_set_hash="sha256:" + "b" * 64)
    kwargs = dict(ledger=h.ledger, admission=admitted, rollout_id=h.d["rollout_id"], business_operation_id=str(uuid4()), job_bytes=canonical(c["job"]), package=c["package"], catalog_document=c["catalog_document"], verification_keys=c["verification_keys"], context_projection_hash=c["context_projection_hash"], handlers={TARGET["tool_id"]:provider})
    yield h, c, calls, kwargs, entry
    h.engine.dispose()


def test_native_primary_signed_mixed_package_selects_only_read_and_delivers_once(prepared):
    h, c, calls, kwargs, _ = prepared
    result = execute_read(**kwargs)
    assert result["runtime_result"]["status"] == "COMPLETED"
    assert len(calls) == 1 and calls[0]["tenant_id"] == "test-tenant"
    assert h.count("ae_nsl_limited_read_result") == 1
    assert execute_read(**kwargs) == result
    assert len(calls) == 1


@pytest.mark.parametrize("change", ["skill", "version", "hash", "tenant-input", "subject-input", "scope", "package", "contract", "handler", "production"])
def test_denials_have_no_provider_call(prepared, change):
    h, c, calls, kwargs, _ = prepared
    job = c["job"]
    if change == "skill": job["skill_id"] = "MYBEE.D04.JOURNAL_POSTING"
    elif change == "version": job["skill_version"] = "2.0.0"
    elif change == "hash": job["expected_semantic_hash"] = "sha256:" + "0" * 64
    elif change == "tenant-input": job["inputs"]["tenant_id"] = "other-tenant"
    elif change == "subject-input": job["inputs"]["requester_subject_id"] = "other-subject"
    elif change == "scope": job["principal"]["scopes"].remove(TARGET["required_scope"])
    elif change == "package": kwargs["package"] = c["package"][:-1] + bytes([c["package"][-1] ^ 1])
    elif change == "contract":
        t = next(t for t in kwargs["catalog_document"]["tools"] if t["tool_id"] == TARGET["tool_id"])
        t["required_scope"] = "other:scope"
    elif change == "handler": kwargs["handlers"]["WRITE"] = lambda v: pytest.fail("WRITE must remain unavailable")
    elif change == "production": h.ledger.realm = "production"
    kwargs["job_bytes"] = canonical(job)
    try:
        result = execute_read(**kwargs)
    except LimitedPrimaryError:
        pass
    else:
        assert result["runtime_result"]["status"] != "COMPLETED"
    assert calls == []


def test_current_authority_is_checked_before_runtime_and_result_delivery(prepared):
    h, _, calls, kwargs, _ = prepared
    h.revoked = True
    with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
    assert not calls
    h.revoked = False
    execute_read(**kwargs)
    h.revoked = True
    with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
    assert len(calls) == 1


def test_rollback_preserves_stored_result_and_blocks_new_rust_work(prepared):
    h, _, calls, kwargs, _ = prepared
    result = execute_read(**kwargs)
    h.ledger.set_state(h.d["rollout_id"], expected_revision=2, active=False)
    assert execute_read(**kwargs) == result
    kwargs["business_operation_id"] = str(uuid4())
    job = json.loads(kwargs["job_bytes"]); job["execution_id"] = "new-after-rollback"
    kwargs["job_bytes"] = canonical(job)
    with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
    assert len(calls) == 1


def test_real_production_and_tampered_artifact_admissions_are_rejected(prepared):
    _, _, _, kwargs, raw = prepared
    a = kwargs["admission"]
    with pytest.raises(LimitedPrimaryError): admit(raw, sha(raw), a.bundle, a.target, realm="production")
    with pytest.raises(LimitedPrimaryError): admit(raw, "0" * 64, a.bundle, a.target)
    for field in ("selection", "bounds", "core_commit", "production_admission"):
        data = json.loads(raw)
        data[field] = True if field == "production_admission" else None
        changed = canonical(data)
        with pytest.raises(LimitedPrimaryError): admit(changed, sha(changed), a.bundle, a.target)


@pytest.mark.parametrize("missing", [None, "project:work-code:read", "nsl:skill:execute"])
def test_complete_native_result_bytes_match_fixed_oracle_with_recorded_read(prepared, missing):
    import os
    from pathlib import Path
    import subprocess
    import sys
    h, c, calls, kwargs, _ = prepared
    oracle = Path(os.environ.get("NEX_R15_S02_ORACLE_SOURCE", ROOT / "reports/r15-s02/read-oracle-blobs"))
    provenance = json.loads((oracle / "provenance.json").read_bytes())
    assert provenance["oracle_commit"] == "28a949ec96581cbdc52c8133527b23bb5b72ee0a"
    for path, expected in provenance["source_files_sha256"].items():
        assert sha((oracle / path).read_bytes()) == expected
    if missing:
        c["job"]["principal"]["scopes"].remove(missing)
        kwargs["job_bytes"] = canonical(c["job"])
    result = execute_read(**kwargs)
    payload = dict(job=c["job"], package_hex=c["package"].hex(), catalog=c["catalog_document"], keys={k:v.hex()for k,v in c["verification_keys"].items()}, recorded=dict(project_id="test-project",revision=1,state="ACTIVE",work_set_hash="sha256:"+"b"*64))
    script = '''import sys,json,asyncio
sys.path.insert(0,sys.argv[1])
from nsl.api import SkillExecutionJob,SkillExecutionWorker,VerifiedPackageSkillResolver
from nsl.nsp_verification import NspVerifier,NspVerificationPolicy
from nsl.adapters.ed25519 import Ed25519TrustStore
from nsl.security import RuntimeEnvironment
from nsl.cli_config import load_tool_catalog_document
from nsl.runtime import RuntimeEngine
from nsl.tools import MockToolExecutor
from nsl.audit import InMemoryAuditSink
v=json.load(sys.stdin);catalog=load_tool_catalog_document(v['catalog'])
package=NspVerifier(policy=NspVerificationPolicy(RuntimeEnvironment.PRODUCTION),signature_verifier=Ed25519TrustStore({k:bytes.fromhex(x)for k,x in v['keys'].items()})).verify(bytes.fromhex(v['package_hex']))
tools=MockToolExecutor(catalog,{'PROJECT.WORK_CODE_SET.GET':lambda args:v['recorded']})
worker=SkillExecutionWorker(runtime=RuntimeEngine(catalog),resolver=VerifiedPackageSkillResolver([package]),tools=tools,audit_sink=InMemoryAuditSink())
sys.stdout.buffer.write(asyncio.run(worker.execute(SkillExecutionJob.from_data(v['job']))).to_bytes())
'''
    observed = subprocess.run([sys.executable, "-I", "-c", script, str(oracle.resolve())], input=canonical(payload), capture_output=True, timeout=20)
    assert observed.returncode == 0, observed.stderr.decode(errors="replace")
    assert canonical(result) == observed.stdout
    assert len(calls) == (1 if missing is None else 0)


@pytest.mark.parametrize("key", ["format", "owner_hash", "job_hash", "admission_sha256"])
def test_native_rejects_wrong_owner_receipt_before_runtime(prepared, monkeypatch, key):
    from nex_nsl_production.read_primary import PrimaryBroker
    h, _, calls, kwargs, _ = prepared
    original = PrimaryBroker.invoke
    def changed(self, data, side, cancellation=None):
        result = original(self, data, side, cancellation)
        if data["format"] == "NEX-NSL-LIMITED-READ-START": result[key] = "mismatch"
        return result
    monkeypatch.setattr(PrimaryBroker, "invoke", changed)
    with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
    assert not calls and h.count("ae_nsl_limited_read_result") == 0


def test_storage_failure_after_read_does_not_reexecute_runtime(prepared, monkeypatch):
    h, _, calls, kwargs, _ = prepared
    original = h.ledger._event
    def broken(session, row, kind, data):
        if kind == "READ_RESULT": raise OSError("synthetic storage failure")
        return original(session, row, kind, data)
    monkeypatch.setattr(h.ledger, "_event", broken)
    with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
    assert len(calls) == 1 and h.count("ae_nsl_limited_read_result") == 0
    with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
    assert len(calls) == 1


def test_result_ack_loss_recovers_delivery_without_native_or_provider(prepared, monkeypatch):
    from nex_nsl_production.read_primary import ReadResults
    h, _, calls, kwargs, _ = prepared
    original = ReadResults.save
    def lost(self, value):
        original(self, value)
        raise OSError("synthetic ACK loss")
    monkeypatch.setattr(ReadResults, "save", lost)
    with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
    assert h.count("ae_nsl_limited_read_result") == 1
    monkeypatch.setattr(ReadResults, "save", original)
    assert execute_read(**kwargs)["runtime_result"]["status"] == "COMPLETED"
    assert len(calls) == 1


@pytest.mark.parametrize("kind", ["status", "write", "outputs", "fields", "type", "resources", "bytes"])
def test_malformed_result_and_tampered_storage_are_not_delivered(prepared, kind):
    from nex_nsl_production.read_primary import result_data
    from sqlalchemy import text as sql
    h, c, _, kwargs, _ = prepared
    result = execute_read(**kwargs)
    if kind == "bytes":
        with h.engine.begin() as connection: connection.execute(sql("UPDATE ae_nsl_limited_read_result SET body=:body"), dict(body=b"tampered"))
        with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
        return
    r = result["runtime_result"]
    if kind == "status": r["status"] = "WAITING_FOR_APPROVAL"
    elif kind == "write": r["write"] = {}
    elif kind == "outputs": r["outputs"] = []
    elif kind == "fields": r["outputs"][0]["fields"].pop()
    elif kind == "type": r["outputs"][0]["fields"][0]["classification"] = "PUBLIC"
    elif kind == "resources": r["resources"]["tool_calls"] = 2
    with pytest.raises(LimitedPrimaryError): result_data(canonical(result), c["job"])


@pytest.mark.parametrize("timeout", [0, -1, 30.01, True, float("inf"), float("nan")])
def test_timeout_budget_rejection_precedes_any_read(prepared, timeout):
    _, _, calls, kwargs, _ = prepared
    kwargs["timeout_seconds"] = timeout
    with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
    assert not calls


def test_original_admitted_bundle_executes_read(tmp_path):
    import os
    from pathlib import Path
    path = os.environ.get("NEX_R15_S02_ADMISSION_CONFIG")
    if not path: pytest.skip("original producer entry is verified by the separate admission consumer")
    config = json.loads(Path(path).read_bytes())
    a = admit(Path(config["entry"]).read_bytes(), config["pin"], config["bundle"], config["target"])
    h = harness(tmp_path, a); c = case(); calls = []
    def provider(arguments):
        calls.append(arguments)
        return dict(project_id=arguments["project_id"], revision=1, state="ACTIVE", work_set_hash="sha256:" + "b" * 64)
    kwargs = dict(ledger=h.ledger,admission=a,rollout_id=h.d["rollout_id"],business_operation_id=str(uuid4()),job_bytes=canonical(c["job"]),package=c["package"],catalog_document=c["catalog_document"],verification_keys=c["verification_keys"],context_projection_hash=c["context_projection_hash"],handlers={TARGET["tool_id"]:provider})
    first = execute_read(**kwargs)
    assert first["runtime_result"]["status"] == "COMPLETED" and execute_read(**kwargs) == first and len(calls) == 1
    h.engine.dispose()


@pytest.mark.parametrize("mutation", ["before-start", "nonce", "schema", "owner", "claimed"])
def test_broker_requires_one_valid_owner_start_before_any_read(prepared, mutation):
    from nex_nsl_production.read_primary import PrimaryBroker, request_for
    from nex_nsl_read_host import ReadShadowError
    from nsl.cli_config import load_tool_catalog_document
    h, c, calls, kwargs, _ = prepared
    request = dict(request_for(c["job"], TARGET["package_hash"]), business_operation_id=kwargs["business_operation_id"])
    owner = h.ledger.assign(h.d["rollout_id"], request)
    b = PrimaryBroker(c["job"],load_tool_catalog_document(c["catalog_document"]),kwargs["handlers"],context_projection_hash=c["context_projection_hash"],allowed_reads={},ledger=h.ledger,rollout=h.d["rollout_id"],request=request,owner=owner,admission=kwargs["admission"])
    data = dict(format="NEX-NSL-LIMITED-READ-START",schema_version="1.0",session_nonce=b.nonce,job_hash=b.job_hash,owner_hash=owner["owner_hash"],admission_sha256=b.admission.digest)
    if mutation == "before-start": data = dict(format="NEX-NSL-PLATFORM-READ-REQUEST")
    elif mutation == "nonce": data["session_nonce"] = "wrong"
    elif mutation == "schema": data["schema_version"] = "2.0"
    elif mutation == "owner": data["owner_hash"] = "sha256:" + "0" * 64
    elif mutation == "claimed": h.ledger.transition(h.d["rollout_id"],request,owner["owner_hash"],expected_version=1,state="RUNNING",evidence_ref="competing-native-start")
    with pytest.raises(ReadShadowError): b.invoke(data,"shadow")
    assert calls == []


def test_read_ir_guard_refuses_approval_and_write_nodes():
    from nex_nsl_production.read_primary import read_nodes
    for kind in ("write", "approval"):
        with pytest.raises(LimitedPrimaryError): read_nodes(dict(requires=[],body=[dict(kind=kind)]))


def test_missing_target_contract_and_result_metadata_tamper_fail_closed(prepared):
    from sqlalchemy import text as sql
    h, _, calls, kwargs, _ = prepared
    original = kwargs["catalog_document"]
    kwargs["catalog_document"] = dict(tools=[])
    with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
    assert not calls
    kwargs["catalog_document"] = original
    execute_read(**kwargs)
    with h.engine.begin() as connection: connection.execute(sql("UPDATE ae_nsl_limited_read_result SET job_hash='tampered'"))
    with pytest.raises(LimitedPrimaryError): execute_read(**kwargs)
    assert len(calls) == 1


def test_changed_job_policy_cannot_take_preassigned_owner(prepared):
    from nex_nsl_production.read_primary import request_for
    h, c, calls, kwargs, _ = prepared
    request = dict(request_for(c["job"], TARGET["package_hash"]), business_operation_id=kwargs["business_operation_id"])
    owner = h.ledger.assign(h.d["rollout_id"], request)
    changed = deepcopy(c["job"])
    changed["input_provenance"]["project_id"] = "CONTEXT"
    kwargs["job_bytes"] = canonical(changed)
    with pytest.raises(LimitedPrimaryError, match="assignment.conflict"): execute_read(**kwargs)
    assert not calls and h.ledger.assign(h.d["rollout_id"], request) == owner
