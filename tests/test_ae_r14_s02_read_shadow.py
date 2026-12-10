"""Real Python Worker/native child and independent live Platform READ calls."""
from copy import deepcopy
from datetime import date
import json
import os
from pathlib import Path
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from nsl.tools import ToolExecutionError
from nex_ae_api.nsl_read_shadow import execute_read_shadow, digest, ReadShadowError
from r14_read_shadow_support import fixture, rehash

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("NEX_R14_READ_HOST", str(ROOT / "native/nsl-read-shadow-host/target/debug" / ("nex-nsl-read-shadow-host.exe" if os.name == "nt" else "nex-nsl-read-shadow-host"))))


def run(case, handler=lambda args:7, **kwargs):
    return execute_read_shadow(**case, handlers={case["catalog_document"]["tools"][0]["tool_id"]:handler},
        executable=BINARY, expected_binary_sha256=os.getenv("NEX_R14_READ_HOST_SHA256",digest(BINARY.read_bytes())), **kwargs)


@pytest.mark.parametrize("language", ["0.1", "0.2"])
@pytest.mark.parametrize("mode", ["success", "no-read-scope", "no-execute-scope", "tool-error", "check-fail"])
def test_actual_worker_child_status_diagnostics_and_authority_match(language, mode):
    case = fixture(language, missing_scope={"no-read-scope":"read", "no-execute-scope":"nsl:skill:execute"}.get(mode), check_fail=mode=="check-fail")
    inputs = deepcopy(case["request"]["compiled_inputs"])
    def provider(arguments):
        if mode == "tool-error": raise ToolExecutionError("PLATFORM_DENIED", "private provider information")
        arguments["x"] = 7
        return 7
    out = run(case, provider)
    assert out.comparison["status"] == "PASS"
    assert all(out.comparison["equality"].values())
    assert case["request"]["compiled_inputs"] == inputs
    assert out.comparison["primary_authoritative"] is True
    assert out.comparison["live_write_calls"] == 0
    count = 0 if mode.endswith("scope") else 1
    assert out.comparison["primary_read_calls"] == out.comparison["shadow_read_calls"] == count
    assert "private provider information" not in json.dumps(out.primary_result_envelope)
    status = out.primary_result_envelope["runtime_result"]["status"]
    assert status == ("FAILED" if mode.endswith("scope") else "TOOL_ERROR" if mode=="tool-error" else "COMPLETED")
    if mode=="check-fail": assert out.primary_result_envelope["runtime_result"]["checks"][0]["status"] == "FAIL"


def test_data_drift_is_reported_without_substituting_shadow_or_granting_authority():
    values = iter([7, 9])
    out = run(fixture(), lambda _: next(values))
    assert out.primary_result_envelope["runtime_result"]["outputs"][0]["fields"][0]["value"] == 7
    assert out.comparison["status"] == "MISMATCH"
    assert out.comparison["equality"] == dict(result=False, status=True, diagnostic=True, authority=True)


@pytest.mark.parametrize("error", [False, True])
def test_tool_cancellation_is_signalled_and_late_value_or_cleanup_error_is_preserved(error):
    class Provider:
        calls = 0
        cancelled = False
        def execute_read(self, arguments, cancellation):
            self.calls += 1
            if self.calls == 2:
                self.cancelled = cancellation.wait(3)
            if error: raise ToolExecutionError("CLEANUP_FAILED", "private cleanup detail")
            return 7
    provider = Provider()
    out = run(fixture(), provider)
    assert provider.calls == 2 and provider.cancelled
    assert out.comparison["status"] == "PASS"
    assert out.comparison["cleanup_failed"] is False
    assert out.primary_result_envelope["runtime_result"]["status"] == ("TOOL_ERROR" if error else "COMPLETED")


@pytest.mark.parametrize("value", [0, -1, True, float("nan"), float("inf"), 30.01])
def test_invalid_timeout_rejects_before_provider(value):
    called=[]
    with pytest.raises(ReadShadowError): run(fixture(), lambda args:called.append(args), timeout_seconds=value)
    assert called==[]


@pytest.mark.parametrize("field", ["principal_context_ref","data_policy_ref","explicit_resource_refs"])
def test_context_reference_splicing_rejects_before_provider(field):
    case=fixture()
    case["request"][field] = ["other:resource"] if field=="explicit_resource_refs" else "other:reference"
    called=[]
    with pytest.raises(ReadShadowError): run(case, lambda args:called.append(args))
    assert called==[]


@pytest.mark.parametrize("changed", ["binary", "package", "signer", "contract-write", "context-tenant"])
def test_untrusted_binding_is_rejected_before_both_provider_calls(changed):
    case = fixture()
    seen = []
    if changed == "package":
        case["artifact"]["package_hash"] = "sha256:" + "f"*64
        case["artifact"]["package_id"] = "nsp:" + "f"*64
        rehash(case["artifact"], "artifact_hash")
    elif changed == "signer":
        case["artifact"]["signing_key_id"] = "other"
        rehash(case["artifact"], "artifact_hash")
    elif changed == "contract-write": case["catalog_document"]["tools"][0]["capability"] = "WRITE"
    elif changed == "context-tenant":
        case["context_projection"]["verified_principal"]["tenant_id"] = "other-tenant"
        rehash(case["context_projection"], "projection_hash")
        case["request"]["context_projection_hash"] = case["context_projection"]["projection_hash"]
    with pytest.raises(Exception):
        execute_read_shadow(**case,handlers={"TEST.READ":lambda args:seen.append(args)},executable=BINARY,
            expected_binary_sha256="sha256:"+"0"*64 if changed=="binary" else digest(BINARY.read_bytes()))
    assert seen == []


@pytest.fixture
def eos_server():
    # Authoritative business fixtures are prepared before either runtime starts.
    # Every request below goes through the existing EOS HTTP authentication,
    # current authorization, business service and actual SQLite repository.
    from test_nex_eos_mybee_work_code_ready import _build_stack, _approval, AuthorizationSource
    from nex_eos import create_eos_app, EosProjectBusinessService, SqlAlchemyEosBusinessTransactionCoordinator, SqlAlchemyEosProjectWorkCodeRepository
    from nex_runtime import issue_mock_service_token
    engine, factory = _build_stack()
    repository = SqlAlchemyEosProjectWorkCodeRepository(factory)
    expected = repository.approve(_approval())
    authorization = AuthorizationSource()
    app = create_eos_app(environ=dict(NEX_EOS_SERVICE_ID="nex-eos",NEX_PROFILE="test",NEX_VERSION="r14-s02",NEX_BUILD_SHA="test",NEX_SERVICE_TOKEN_ROLLOUT_PROFILE="TEST_MOCK"))
    app.state.eos_project_business_service = EosProjectBusinessService(session_factory=factory,
        coordinator=SqlAlchemyEosBusinessTransactionCoordinator(factory),authorization_source=authorization)
    calls = []
    @app.middleware("http")
    async def observe(request, call_next):
        response = await call_next(request)
        calls.append(dict(method=request.method,path=request.url.path,tenant=request.headers.get("X-NeX-Tenant-Id"),subject=request.headers.get("X-NeX-Subject-Id"),status=response.status_code))
        return response
    listener = socket.socket()
    listener.bind(("127.0.0.1",0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app,log_level="critical",access_log=False, lifespan="off"))
    thread = threading.Thread(target=server.run, kwargs=dict(sockets=[listener]), daemon=True)
    thread.start()
    end = time.monotonic()+10
    while not server.started:
        assert time.monotonic()<end
        time.sleep(0.01)
    token = issue_mock_service_token(service_id="nex-ae-api",audience="nex-eos").access_token
    try:
        yield dict(base_url=f"http://127.0.0.1:{port}",service_token=token,authorization=authorization,calls=calls,repository=repository,expected=expected)
    finally:
        server.should_exit = True
        thread.join(10)
        listener.close()
        engine.dispose()
        assert not thread.is_alive()


@pytest.mark.parametrize("denied", [False, True])
def test_independent_real_platform_http_reads_and_current_authority(eos_server, denied):
    from r14_read_shadow_support import work_code_fixture
    from nex_ae_api.nsl_eos_project_work_code_read import HttpEosProjectWorkCodeReadAdapter
    from test_nex_eos_mybee_work_code_ready import TENANT_ID, PROJECT_ID, OWNER_ID
    case = work_code_fixture(TENANT_ID, OWNER_ID, PROJECT_ID)
    eos_server["authorization"].denied = denied
    provider = HttpEosProjectWorkCodeReadAdapter(base_url=eos_server["base_url"],service_token=eos_server["service_token"])
    out = run(case, provider)
    assert out.comparison["status"] == "PASS"
    assert out.comparison["primary_read_calls"] == out.comparison["shadow_read_calls"] == 1
    assert len(eos_server["calls"]) == 2
    assert eos_server["calls"][0] == eos_server["calls"][1]
    assert eos_server["calls"][0]["method"] == "GET"
    assert eos_server["calls"][0]["tenant"] == TENANT_ID
    assert eos_server["calls"][0]["subject"] == OWNER_ID
    assert eos_server["calls"][0]["status"] == (403 if denied else 200)
    assert out.primary_result_envelope["runtime_result"]["status"] == ("TOOL_ERROR" if denied else "COMPLETED")
    after = eos_server["repository"].evaluate_business_readiness(tenant_id=TENANT_ID,project_id=PROJECT_ID,effective_on=date(2026,1,1))
    assert after["work_set"]["work_set_hash"] == eos_server["expected"]["work_set_hash"]


def test_child_failure_and_broker_cleanup_are_observed_without_primary_replacement(monkeypatch):
    import nex_ae_api.nsl_read_shadow as m
    async def failed(*args,**kw):return m.transport.Observation('TIMED_OUT')
    monkeypatch.setattr(m.transport,'run_bridge',failed)
    out=run(fixture())
    assert out.comparison['status']=='MISMATCH'
    assert out.comparison['shadow_transport']=='TIMED_OUT'
    assert out.primary_result_envelope['runtime_result']['status']=='COMPLETED'
    assert out.comparison['primary_read_calls']==1 and out.comparison['shadow_read_calls']==0


@pytest.mark.parametrize('failing_side',['primary','shadow'])
def test_unsafe_provider_error_is_not_published_as_primary_or_shadow_result(monkeypatch,failing_side):
    import nex_nsl_read_host as host
    calls=[];events=[]
    original=host.ReadBroker.invoke
    def observe(self,*args,**kwargs):
        try:return original(self,*args,**kwargs)
        finally:events.append(deepcopy(self.events))
    monkeypatch.setattr(host.ReadBroker,'invoke',observe)
    def provider(_):
        calls.append('call')
        if len(calls)==(1 if failing_side=='primary' else 2):
            raise ToolExecutionError('eyJSYNTHETIC_ONLY.TEST_PAYLOAD.NOT_A_REAL_SIGNATURE','Synthetic')
        return 7
    with pytest.raises(ReadShadowError)as caught:run(fixture(),provider)
    assert caught.value.path=='$.broker.error.code'
    assert len(calls)==(1 if failing_side=='primary' else 2)
    assert all('eyJSYNTHETIC_ONLY'not in json.dumps(event)for event in events)
    assert events[-1][failing_side]==[]


@pytest.mark.parametrize('size',[0,134_217_729])
def test_binary_file_resource_guard_rejects_before_read_or_provider(tmp_path,size):
    binary=tmp_path/'binary'
    with binary.open('wb')as stream:stream.truncate(size)
    called=[]
    with pytest.raises(ReadShadowError,match=r'\$\.host.binary'):
        execute_read_shadow(**fixture(),handlers={'TEST.READ':lambda _:called.append(1)},executable=binary,expected_binary_sha256='sha256:'+'0'*64)
    assert not called


def test_ae_retains_its_existing_public_nsl_api_boundary():
    from run_p6_ca02_s8_runtime_profile_acceptance import _disallowed_nsl_imports
    assert _disallowed_nsl_imports(ROOT/'services/nex-ae-api/nex_ae_api')==[]


@pytest.mark.parametrize('row',[json.loads(line)for line in (ROOT/'tests/data/r14-s02-read-oracle.jsonl').read_text(encoding='utf-8').splitlines()],ids=lambda r:r['language'])
def test_full_result_bytes_and_hash_match_fixed_28a949e_signed_read_oracle(row):
    from nex_nsl_read_host import execute_host
    assets=row['assets_hex'];trust=json.loads(bytes.fromhex(assets['trust.json']))
    keys={k['key_id']:bytes.fromhex(k['public_key_hex'])for k in trust['verification_keys']}
    calls=[]
    def provider(arguments):
        calls.append(deepcopy(arguments));return 7
    result=execute_host(job_bytes=bytes.fromhex(row['job_hex']),context_projection_hash='sha256:'+'1'*64,
        artifact=dict(package_hash=row['package_hash'],signing_key_id=next(iter(keys))),package=bytes.fromhex(assets['skill.nsp']),
        catalog_document=json.loads(bytes.fromhex(assets['contracts.json'])),verification_keys=keys,handlers={'TEST.READ':provider},
        executable=BINARY,expected_binary_sha256=os.getenv('NEX_R14_READ_HOST_SHA256',digest(BINARY.read_bytes())))
    expected=bytes.fromhex(row['expected_result_hex'])
    from nex_nsl_read_transport import canonical
    assert canonical(result.primary_result_envelope)==expected
    expected_hash=digest(expected)
    assert expected_hash=='sha256:'+row['expected_result_sha256']
    assert result.comparison['primary_result_hash']==expected_hash
    assert result.comparison['shadow_result_hash']==expected_hash
    assert result.comparison['status']=='PASS' and calls==[{'x':1},{'x':1}]
