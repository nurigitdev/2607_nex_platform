import asyncio
from pathlib import Path
import os
from nex_ae_api.nsl_write_shadow import execute_write_shadow
from nex_nsl_write_observation import digest
from r14_write_shadow_support import fixture,primary,PrimaryPorts
ROOT=Path(__file__).resolve().parents[1]
BINARY=Path(os.getenv('NEX_R14_WRITE_HOST',str(ROOT/'native/nsl-write-shadow-host/target/debug'/('nex-nsl-write-shadow-host.exe' if os.name=='nt' else 'nex-nsl-write-shadow-host'))))

def test_actual_primary_models_are_compared_without_duplicate_write():
    case=fixture();ports=PrimaryPorts();capture={}
    async def run(recorder):return await primary(case,recorder,ports,capture=capture)
    outcome=asyncio.run(execute_write_shadow(primary_execute=run,**case,executable=BINARY,
        expected_binary_sha256=os.getenv('NEX_R14_WRITE_HOST_SHA256',digest(BINARY.read_bytes()))))
    assert outcome.comparison['status']=='PASS',outcome.comparison
    assert outcome.primary_value.outcome is ports.result
    from nex_nsl_write_shadow import input_frame
    from nex_nsl_read_transport import canonical
    from nex_ae_api.nsl_read_backends import build_v01_skill_execution_job
    frame=input_frame(capture['recorder'],build_v01_skill_execution_job(request=case['request'],context_projection=case['context_projection'],artifact=case['artifact']),
        **{k:case[k] for k in ['business_operation_id','artifact','package','catalog_document','verification_keys','trust_profile']})
    (ROOT/'reports/r14-s03/native-fixture.json').write_bytes(canonical(frame))
    assert ports.write_calls==1 and ports.reserve_calls==1 and len(ports.requested)==1

import pytest
from dataclasses import replace
from copy import deepcopy
from nsl.idempotency import IdempotencyDisposition
from nsl.validation import PolicyEffect
from nex_nsl_read_transport import canonical
from nex_nsl_write_observation import PrimaryWriteRecorder,wire,detached,WriteShadowError


def execute(case,ports,*,options=None,host=None,sink=None,after=None):
    saved={}
    async def run(recorder):
        try:return await primary(case,recorder,ports,capture=saved,**(options or {}))
        finally:
            if after:after(recorder)
    kwargs=dict(executable=BINARY,expected_binary_sha256=os.getenv('NEX_R14_WRITE_HOST_SHA256',digest(BINARY.read_bytes())))
    kwargs.update(host or {})
    return asyncio.run(execute_write_shadow(primary_execute=run,**case,**kwargs,comparison_sink=sink)),saved


@pytest.mark.parametrize('operation',['CREATE','CREATE_DRAFT','UPDATE'])
@pytest.mark.parametrize('outcome',['COMMITTED','NOT_COMMITTED','UNKNOWN'])
def test_operation_and_original_business_outcome_remain_primary(operation,outcome):
    ports=PrimaryPorts(outcome=outcome);result,saved=execute(fixture(operation=operation),ports)
    assert result.comparison['status']=='PASS',result.comparison
    assert result.primary_value.outcome is ports.result
    assert ports.write_calls==ports.reserve_calls==len(ports.requested)==1
    assert all(result.comparison[k]==0 for k in ['live_shadow_write_calls','shadow_reservations','shadow_claims','shadow_evidence_writes','automatic_write_retries'])


@pytest.mark.parametrize('options',[dict(approval_valid=False),dict(approval_expired=True),dict(proof_change={'tenant_id':'other'}),dict(proof_change={'payload_hash':'sha256:'+'0'*64})])
def test_actual_primary_approval_rejection_is_non_executable(options):
    ports=PrimaryPorts();outcome,_=execute(fixture(),ports,options=options)
    assert outcome.comparison['status']=='PASS',outcome.comparison
    assert outcome.comparison['phase']=='APPROVAL'
    assert not outcome.primary_value.approval_gate_passed
    assert ports.write_calls==ports.reserve_calls==len(ports.requested)==0


def test_required_check_failure_stops_at_original_eligibility_gate():
    from nsl.validation import WriteEligibilityError
    ports=PrimaryPorts();reports=[]
    with pytest.raises(WriteEligibilityError):execute(fixture(check_fail=True),ports,sink=reports.append)
    assert reports[0]['status']=='PASS',reports
    assert reports[0]['phase']=='GUARD' and ports.write_calls==0


def test_policy_denial_preserves_original_exception_and_no_provider_call():
    from nsl.validation import WriteEligibilityError
    reports=[];ports=PrimaryPorts(effect=PolicyEffect.DENY)
    with pytest.raises(WriteEligibilityError):execute(fixture(),ports,sink=reports.append)
    assert reports[0]['status']=='PASS',reports
    assert reports[0]['phase']=='GUARD' and reports[0]['primary_candidate_not_executable']
    assert ports.write_calls==0 and ports.reserve_calls==1


@pytest.mark.parametrize('existing',[False,True])
def test_reused_reservations_preserve_only_the_original_approved_difference(existing):
    ports=PrimaryPorts(disposition=IdempotencyDisposition.REUSED,outcome='REUSED' if existing else 'COMMITTED')
    result,_=execute(fixture(),ports)
    assert result.comparison['status']=='APPROVED_DIFFERENCE',result.comparison
    assert result.comparison['approved_difference']=='R8-S04-RESERVATION-DISPOSITION'
    assert result.comparison['phase']==('REUSED' if existing else 'PENDING')
    assert ports.reserve_calls==ports.write_calls==1 and len(ports.requested)==1
    assert result.comparison['live_shadow_write_calls']==0


def test_conflicting_payload_preserves_original_rejection_and_no_provider():
    ports=PrimaryPorts(disposition=IdempotencyDisposition.CONFLICT);reports=[]
    with pytest.raises(Exception):execute(fixture(),ports,sink=reports.append)
    assert ports.reserve_calls==1 and ports.write_calls==0 and not ports.requested
    assert reports[0]['status']=='PASS',reports
    assert reports[0]['phase']=='CONFLICT'


@pytest.mark.parametrize('host',[{'expected_binary_sha256':'sha256:'+'0'*64},{'executable':Path('missing-write-host')},{'timeout_seconds':0},{'timeout_seconds':True},{'timeout_seconds':float('nan')},{'timeout_seconds':31}])
def test_shadow_configuration_failure_never_changes_primary(host):
    ports=PrimaryPorts();result,_=execute(fixture(),ports,host=host)
    assert result.primary_value.outcome is ports.result
    assert result.comparison['status']=='ERROR' and ports.write_calls==ports.reserve_calls==1


def test_snapshot_failure_is_sticky_and_never_changes_primary():
    ports=PrimaryPorts()
    def fail(recorder):recorder.fail('$.first');recorder.fail('$.second')
    result,_=execute(fixture(),ports,after=fail)
    assert result.comparison['status']=='ERROR'
    assert result.primary_value.outcome is ports.result and ports.write_calls==1


def test_delivery_failure_does_not_resubmit_or_replace_primary():
    def sink(_):raise RuntimeError('private provider detail')
    ports=PrimaryPorts();result,_=execute(fixture(),ports,sink=sink)
    assert result.comparison['delivery_failed'] and ports.write_calls==1
    assert 'private provider' not in str(result.comparison)


@pytest.mark.parametrize('kind',['TIMED_OUT','CHILD_FAILED','OUTPUT_LIMIT','IO_ERROR'])
def test_transport_failures_do_not_infer_write_commit_or_retry(monkeypatch,kind):
    import nex_nsl_write_shadow as host
    from nex_nsl_read_transport import Observation
    async def failed(*_args,**_kwargs):return Observation(kind,None,True)
    monkeypatch.setattr(host.transport,'run_child',failed)
    ports=PrimaryPorts();result,_=execute(fixture(),ports)
    assert result.primary_value.outcome is ports.result and result.comparison['shadow_transport']==kind
    assert result.comparison['cleanup_failed'] and ports.write_calls==1
    assert result.comparison['automatic_write_retries']==0


@pytest.mark.parametrize('raw',[b'',b'{}',b'{"x":1,"x":2}',b'[]',b'NaN'])
def test_invalid_shadow_output_cannot_replace_primary(monkeypatch,raw):
    import nex_nsl_write_shadow as host
    from nex_nsl_read_transport import Observation
    async def failed(*_args,**_kwargs):return Observation('RECEIVED',raw)
    monkeypatch.setattr(host.transport,'run_child',failed)
    ports=PrimaryPorts();result,_=execute(fixture(),ports)
    assert result.comparison['status']=='ERROR' and ports.write_calls==1


def test_primary_exception_identity_and_user_cancellation_are_preserved():
    from nex_nsl_write_shadow import run_write_shadow
    for error in (RuntimeError('primary-private-error'),asyncio.CancelledError()):
        seen=[]
        async def primary_failure(_):raise error
        with pytest.raises(type(error)) as caught:
            asyncio.run(run_write_shadow(primary_execute=primary_failure,job_factory=lambda:{},business_operation_id='business',artifact={},package=b'',catalog_document={},verification_keys={},trust_profile={},executable=Path('absent'),expected_binary_sha256='',comparison_sink=seen.append))
        assert caught.value is error and len(seen)==1
        assert 'primary-private-error' not in str(seen)


def test_serializer_preserves_model_fields_but_refuses_floats_and_opaque_objects():
    from datetime import datetime
    from nsl.core import ValueEnvelope,INT,DataClassification
    value=ValueEnvelope.complete(1,INT,DataClassification.INTERNAL)
    assert wire(value)['value']==1 and detached({'roles':frozenset(['b','a'])})=={'roles':['a','b']}
    for value in [1.2,object(),datetime(2026,1,1)]:
        with pytest.raises(WriteShadowError):detached(value)


def test_sealed_recorder_and_unknown_stage_fail_closed_without_throwing():
    r=PrimaryWriteRecorder();r.on_stage('UNKNOWN',None);assert r.failure_path
    r=PrimaryWriteRecorder();r.sealed=True;r.observe(lambda:None);assert r.failure_path=='$.observation.sealed'


def test_existing_integration_ignores_observer_errors_before_provider():
    from nex_ae_api.nsl_controlled_write_integration import NslControlledWriteIntegration
    from r14_write_shadow_support import public_api
    ports=PrimaryPorts();integration=NslControlledWriteIntegration(public_api=public_api(),policy_port=ports,idempotency_port=ports,write_evidence_port=ports,write_port=ports,verification_port=ports,observation_sink=lambda *_:(_ for _ in ()).throw(asyncio.CancelledError()))
    integration._observe('test',None)

@pytest.mark.parametrize('mode',['shape','status','unsafe_path','known_path','bad_phase','bad_view','binding','credential'])
def test_child_protocol_shapes_paths_and_credentials_stay_observational(monkeypatch,mode):
    import nex_nsl_write_shadow as host
    from nex_nsl_read_transport import Observation,strict_json
    async def reply(argv,raw,**kw):
        frame=strict_json(raw)
        body=dict(format='NEX-NSL-WRITE-SHADOW-OBSERVATION',schema_version='1.0',input_hash=digest(raw),
            observation=dict(status='OBSERVED',path=None,view=dict(phase='REQUEST',decision={'eligibility':'ALLOWED','reason_code':None},expected_request=frame['observation']['write_request'])))
        o=body['observation']
        if mode=='shape':o['extra']=0
        elif mode=='status':o['status']='COMMITTED'
        elif mode=='unsafe_path':o.update(status='ERROR',view=None,path='$.customer.private_data')
        elif mode=='known_path':o.update(status='ERROR',view=None,path='$.intent.binding')
        elif mode=='bad_phase':o['view']['phase']='LIVE_WRITE'
        elif mode=='bad_view':o['view']=[]
        elif mode=='binding':body['input_hash']='sha256:'+'0'*64
        else:o['extra']='Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJjdXN0b21lciJ9.abcdefghijklmnopqrstuvwxyz012345'
        return Observation('RECEIVED',canonical(body))
    monkeypatch.setattr(host.transport,'run_child',reply)
    ports=PrimaryPorts();result,_=execute(fixture(),ports)
    assert result.comparison['status']=='ERROR' and ports.write_calls==1
    assert 'private_data' not in str(result.comparison) and 'eyJ' not in str(result.comparison)


def test_context_splicing_is_reported_after_original_primary_execution():
    case=fixture();ports=PrimaryPorts()
    def splice(_):case['request']['principal_context_ref']='OTHER:AUTH'
    result,_=execute(case,ports,after=splice)
    assert result.comparison['status']=='ERROR' and result.primary_value.outcome is ports.result
    assert ports.write_calls==1


def test_recorder_detaches_request_and_rejects_wrong_admitted_model_types():
    ports=PrimaryPorts();result,saved=execute(fixture(),ports);original=saved['request']
    for field in ['intent','context','execution_evidence','business_preconditions','contract_evidence','provider_idempotency_evidence']:
        recorder=PrimaryWriteRecorder();recorder.bind_request(replace(original,**{field:object()}));assert recorder.failure_path
    recorder=PrimaryWriteRecorder();recorder.bind_request(original);recorder.bind_request(original);assert recorder.failure_path
    recorder=PrimaryWriteRecorder();recorder.on_stage('POLICY',(object(),object()));assert recorder.failure_path
    recorder=PrimaryWriteRecorder();recorder.on_stage('RESERVATION',object());assert recorder.failure_path


def test_recording_budget_discards_only_failed_observation():
    from nex_nsl_read_transport import MAX_BYTES
    recorder=PrimaryWriteRecorder()
    recorder.observe(lambda:setattr(recorder,'controls','x'*(MAX_BYTES+1)))
    assert recorder.failure_path and recorder.controls is None


def test_approval_capture_checks_actual_model_and_single_issuer_observation():
    class Verifier:
        def verify(self,_):return True
    recorder=PrimaryWriteRecorder();wrapped=recorder.approval_verifier(Verifier());assert wrapped.verify(object()) is True
    assert recorder.failure_path and recorder.approval is None
    recorder=PrimaryWriteRecorder();result,saved=execute(fixture(),PrimaryPorts());proof=saved['request'].approval_evidence
    wrapped=recorder.approval_verifier(Verifier());assert wrapped.verify(proof) is True;assert wrapped.verify(proof) is True
    assert recorder.failure_path and recorder.approval is not None


def test_bad_read_response_is_not_retained_and_delegate_is_not_called_twice():
    from nsl.tools import MockToolExecutor,ToolCallRequest,ToolResultEnvelope
    from nsl.core import INT,DataClassification,ValueEnvelope
    from nsl.cli_config import load_tool_catalog_document
    from nsl.cli_config import load_principal_document
    case=fixture();catalog=load_tool_catalog_document(case['catalog_document']);principal=load_principal_document(case['context_projection']['verified_principal'])
    request=ToolCallRequest('exec','read-1','node','TEST.READ','1.0.0',catalog.resolve('TEST.READ','1.0.0').contract_hash,{'x':ValueEnvelope.complete(1,INT)},principal,'authorization')
    class Delegate:
        calls=0
        async def execute(self,r):
            self.calls+=1
            return ToolResultEnvelope('wrong','TEST.READ','1.0.0',7,INT,__import__('nsl.core',fromlist=['Presence']).Presence.PRESENT,__import__('nsl.core',fromlist=['Completeness']).Completeness.COMPLETE,DataClassification.INTERNAL,'sha256:'+'0'*64)
    delegate=Delegate();recorder=PrimaryWriteRecorder();asyncio.run(recorder.read_port(delegate,catalog).execute(request))
    assert recorder.failure_path and not recorder.reads and delegate.calls==1


def test_non_admitted_write_and_reservation_are_never_retained():
    class Port:
        async def execute(self,_):return 'unchanged'
        async def reserve(self,_):return 'unchanged'
    recorder=PrimaryWriteRecorder();assert asyncio.run(recorder.write_port(Port()).execute(object()))=='unchanged'
    assert recorder.failure_path and recorder.write_calls==1
    recorder=PrimaryWriteRecorder();assert asyncio.run(recorder.idempotency_port(Port()).reserve(object()))=='unchanged'
    assert recorder.failure_path and recorder.reservation is None


def test_duplicate_or_rebound_observations_do_not_change_delegate_results():
    _,saved=execute(fixture(),PrimaryPorts());source=saved['recorder'];r=PrimaryWriteRecorder()
    policy=source.policy;reservation=source.reservation
    # Actual admitted models are retained in the original request's result.
    request=saved['request'];ports=PrimaryPorts();decision=ports.authorize_write(__import__('nsl.validation',fromlist=['write_policy_request']).write_policy_request(request.intent,request.context,request.contract_evidence))
    q=__import__('nsl.validation',fromlist=['write_policy_request']).write_policy_request(request.intent,request.context,request.contract_evidence)
    r.on_stage('POLICY',(q,decision));r.on_stage('POLICY',(q,decision));assert r.failure_path
    from nsl.idempotency import IdempotencyEvidenceRecord,IdempotencyReservation
    from datetime import datetime
    e=dict(reservation['result']['evidence']);e['retained_until']=datetime.fromisoformat(e['retained_until'])
    model=IdempotencyReservation(IdempotencyDisposition.CREATED,IdempotencyEvidenceRecord(**e))
    r=PrimaryWriteRecorder();r.on_stage('RESERVATION',model);assert not r.failure_path
    r.reservation['result']={};r.on_stage('RESERVATION',model);assert r.failure_path
    class Idempotent:
        async def reserve(self,_):return model
    r=PrimaryWriteRecorder();port=r.idempotency_port(Idempotent());assert asyncio.run(port.reserve(model.evidence)) is model
    assert asyncio.run(port.reserve(model.evidence)) is model and r.failure_path


def test_duplicate_write_capture_never_retries_on_its_own():
    result,saved=execute(fixture(),PrimaryPorts());request=result.primary_value.write_request
    class Port:
        calls=0
        async def execute(self,_):self.calls+=1;return 'original'
    p=Port();r=PrimaryWriteRecorder();port=r.write_port(p)
    assert asyncio.run(port.execute(request))=='original'
    assert asyncio.run(port.execute(request))=='original'
    assert r.failure_path and p.calls==r.write_calls==2


def test_bad_or_duplicate_prefix_result_is_not_relabelled():
    from types import SimpleNamespace
    class FakeRuntime:
        async def execute_controlled_prefix(self,*_args,**_kw):return SimpleNamespace(result=object())
    r=PrimaryWriteRecorder();value=asyncio.run(r.runtime_engine(FakeRuntime()).execute_controlled_prefix())
    assert r.failure_path and value.result is not None


def test_foreign_dataclass_and_snapshot_package_limit_are_rejected():
    from dataclasses import dataclass
    @dataclass
    class Foreign: x:int=1
    with pytest.raises(WriteShadowError):detached(Foreign())
    result,saved=execute(fixture(),PrimaryPorts());case=fixture()
    from nex_nsl_write_shadow import input_frame
    from nex_ae_api.nsl_read_backends import build_v01_skill_execution_job
    job=build_v01_skill_execution_job(request=case['request'],context_projection=case['context_projection'],artifact=case['artifact'])
    with pytest.raises(WriteShadowError):input_frame(saved['recorder'],job,**{k:case[k] for k in ['business_operation_id','artifact','catalog_document','verification_keys','trust_profile']},package=b'x'*4_000_001)


def test_exact_oracle_source_archive_and_request_observations(tmp_path):
    import hashlib,json,subprocess
    rows=json.loads((ROOT/'tests/data/r14-s03-write-oracle.json').read_bytes())['cases']
    provenance=json.loads((ROOT/'tests/data/r14-s03-write-oracle-provenance.json').read_bytes())
    assert len(rows)==provenance['case_count']==24
    assert hashlib.sha256((ROOT/'tests/data/r14-s03-write-oracle.json').read_bytes()).hexdigest()==provenance['output_sha256']
    assert provenance['oracle_commit']=='28a949ec96581cbdc52c8133527b23bb5b72ee0a'
    for row in rows:
        raw=canonical(row['input']);profile=tmp_path/'profile.json';profile.write_bytes(canonical({'input_hash':digest(raw)}))
        observed=subprocess.run([str(BINARY),'--profile',str(profile)],input=raw,capture_output=True,check=True,timeout=10)
        result=json.loads(observed.stdout);native=result['observation']
        assert not observed.stderr and native['status']=='OBSERVED',(row['id'],native)
        view=native['view'];oracle=row['oracle']
        if row['approved_difference']:
            assert view['expected_request'] is None and view['oracle_candidate']==oracle['request']
            assert row['approved_difference']=='R8-S04-RESERVATION-DISPOSITION'
        elif oracle['decision'] is not None and oracle['decision']['eligibility']!='ALLOWED':
            assert view['expected_request'] is None and view['decision']==oracle['decision']
        else:assert view['expected_request']==oracle['request'],row['id']
        assert oracle['live_rust_write_calls']==0


@pytest.mark.parametrize('scope',['nsl:skill:execute','read'])
def test_read_or_skill_scope_denial_stops_before_primary_write(scope):
    from r14_read_shadow_support import rehash
    case=fixture();case['context_projection']['verified_principal']['scopes'].remove(scope)
    rehash(case['context_projection'],'projection_hash');case['request']['context_projection_hash']=case['context_projection']['projection_hash']
    ports=PrimaryPorts();outcome,_=execute(case,ports)
    assert ports.write_calls==ports.reserve_calls==0
    assert outcome.comparison['status']=='PASS',outcome.comparison


def test_recorded_read_error_replays_original_prefix_without_live_reads():
    from nsl.tools import ToolExecutionError
    calls=[]
    def failing(x):calls.append(x);raise ToolExecutionError('EXPECTED_READ_ERROR','Expected unavailable READ')
    ports=PrimaryPorts();outcome,_=execute(fixture(),ports,options={'read_handler':failing})
    assert outcome.comparison['status']=='PASS',outcome.comparison
    assert outcome.comparison['phase']=='PREFIX' and len(calls)==1
    assert ports.write_calls==ports.reserve_calls==0


def test_primary_mutation_does_not_change_the_shadow_read_snapshot():
    state={'value':7,'reads':0}
    def read(x):state['reads']+=1;return state['value']
    class Mutating(PrimaryPorts):
        async def execute(self,r):
            result=await super().execute(r);state['value']=999;return result
    ports=Mutating();outcome,_=execute(fixture(),ports,options={'read_handler':read})
    assert outcome.comparison['status']=='PASS' and state=={'value':999,'reads':1}
    assert outcome.primary_value.write_request.arguments['x'].value==7 and ports.write_calls==1


def test_actual_platform_evidence_tables_are_not_reserved_or_written_by_shadow():
    from sqlalchemy import create_engine,text
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from nex_ae_api.nsl_idempotency import SqlAlchemyNslIdempotencyEvidencePort
    from nex_ae_api.nsl_write_evidence import SqlAlchemyNslWriteEvidencePort
    from r14_write_shadow_support import public_api,NOW
    engine=create_engine('sqlite+pysqlite:///:memory:',connect_args={'check_same_thread':False},poolclass=StaticPool)
    with engine.begin() as connection:
        connection.execute(text('''CREATE TABLE ae_nsl_idem_evidence (
          tenant_id TEXT NOT NULL,business_operation_id TEXT NOT NULL,write_node_id TEXT NOT NULL,tool_id TEXT NOT NULL,contract_hash TEXT NOT NULL,
          idempotency_key TEXT NOT NULL,payload_hash TEXT NOT NULL,provider_guarantee_ref TEXT NOT NULL,retained_until TEXT NOT NULL,evidence_hash TEXT NOT NULL,created_at TEXT NOT NULL,
          PRIMARY KEY(tenant_id,idempotency_key),UNIQUE(tenant_id,business_operation_id,write_node_id))'''))
        connection.execute(text('''CREATE TABLE ae_nsl_write_evidence (
          tenant_id TEXT NOT NULL,nsl_execution_id TEXT NOT NULL,business_operation_id TEXT NOT NULL,invocation_id TEXT NOT NULL,write_node_id TEXT NOT NULL,tool_id TEXT NOT NULL,
          contract_hash TEXT NOT NULL,approval_request_id TEXT NOT NULL,idempotency_key TEXT NOT NULL,payload_hash TEXT NOT NULL,write_intent_hash TEXT NOT NULL,
          precondition_evidence_id TEXT NOT NULL,requested_at TEXT NOT NULL,record_hash TEXT NOT NULL,persisted_at TEXT NOT NULL,
          PRIMARY KEY(tenant_id,nsl_execution_id,invocation_id),UNIQUE(tenant_id,record_hash))'''))
    sessions=sessionmaker(bind=engine,expire_on_commit=False);api=public_api()
    idem=SqlAlchemyNslIdempotencyEvidencePort(sessions,public_api=api,clock=lambda:NOW)
    evidence=SqlAlchemyNslWriteEvidencePort(sessions,public_api=api,clock=lambda:NOW)
    class ActualPorts(PrimaryPorts):
        async def reserve(self,e):self.reserve_calls+=1;return await idem.reserve(e)
        async def record_requested(self,r):self.requested.append(r);return await evidence.record_requested(r)
    case=fixture();ports=ActualPorts();outcome,_=execute(case,ports)
    assert outcome.comparison['status']=='PASS',outcome.comparison
    assert ports.reserve_calls==ports.write_calls==len(ports.requested)==1
    with engine.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM ae_nsl_idem_evidence')).scalar_one()==1
        assert connection.execute(text('SELECT count(*) FROM ae_nsl_write_evidence')).scalar_one()==1
    engine.dispose()

@pytest.mark.parametrize('failed',[False,True])
def test_read_capture_limit_and_capability_validation_preserve_delegate(failed):
    from nsl.tools import ToolCallRequest,MockToolExecutor,ToolExecutionError
    from nsl.core import INT,ValueEnvelope
    from nsl.cli_config import load_tool_catalog_document,load_principal_document
    case=fixture();catalog=load_tool_catalog_document(case['catalog_document'])
    principal=load_principal_document(case['context_projection']['verified_principal'])
    def request(tool):return ToolCallRequest('exec','invocation','node',tool,'1.0.0',catalog.resolve(tool,'1.0.0').contract_hash,{'x':ValueEnvelope.complete(1,INT)},principal,'authorization')
    class Port:
        calls=0
        async def execute(self,r):
            self.calls+=1
            if failed:raise ToolExecutionError('EXPECTED','Expected failure')
            return await MockToolExecutor(catalog,{'TEST.READ':lambda x:7}).execute(request('TEST.READ'))
    for tool,over_limit in [('TEST.READ',True),('TEST.WRITE',False)]:
        recorder=PrimaryWriteRecorder();recorder.reads=[{}]*10_000 if over_limit else []
        delegate=Port();call=recorder.read_port(delegate,catalog).execute(request(tool))
        if failed:
            with pytest.raises(ToolExecutionError):asyncio.run(call)
        else:asyncio.run(call)
        assert recorder.failure_path and delegate.calls==1
        assert len(recorder.reads)==(10_000 if over_limit else 0)
    assert wire(INT)==INT.to_data()
