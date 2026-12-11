"""Fast durable-row corruption matrix; actual OA/PG/WRITE is tested separately."""
from copy import deepcopy
from datetime import UTC,datetime,timedelta
import json
from types import SimpleNamespace
import pytest
from sqlalchemy import text
from nex_nsl_primary_host import NativePrimaryError
from nex_nsl_primary_validation import delivery_progress
from nex_ae_api.nsl_native_primary_delivery import NativeResultDelivery,instant
from test_ae_r15_s01_store import seed,claim,sql

def ready(*,expired_source=False,waiting=False):
    a=seed('suspend-0.2'if waiting else'read-0.1');phase='SUSPEND'if waiting else'READ';stamp=datetime.now(UTC);c=claim(a);a.store.start(c,phase,stamp.isoformat());a.store.result(a.record)
    a.original=c
    with a.sessions.begin()as session:
        for table,columns in {'ae_executable_plan':{'plan_json':'TEXT','plan_hash':'TEXT','executable_plan_version':'INTEGER DEFAULT 1'},'ae_agent_execution':{'principal_id':'TEXT'}}.items():
            present={r[1]for r in session.execute(text('PRAGMA table_info('+table+')'))}
            for name,kind in columns.items():
                if name not in present:session.execute(text('ALTER TABLE '+table+' ADD COLUMN '+name+' '+kind))
    a.jobs.fail(tenant_id=a.b['tenant_id'],runtime_job_id=c.job['runtime_job_id'],worker_id=c.attempt['worker_id'],lease_token=c.attempt['lease_token'],error_ref='unit.ack_lost',retry_disposition_ref='DO_NOT_RETRY',now=stamp.isoformat())
    binding=dict(backend_profile=a.b['backend_profile'],skill_id=a.b['skill_id'],exact_skill_version=a.b['skill_version'],skill_semantic_hash=a.b['semantic_hash'],package_hash=a.b['package_hash'],host_admission_sha256=a.b['admission_sha256'])
    plan=dict(executable_plan_hash='sha256:'+'a'*64,execution_id=a.b['agent_execution_id'],steps=[dict(executable_step_id=a.b['executable_step_id'],skill_binding=binding,step_contract_hash=a.b['step_contract_hash'])])
    sql(a,"UPDATE ae_executable_plan SET plan_json=:v,plan_hash=:h",v=json.dumps(plan),h=plan['executable_plan_hash'])
    sql(a,"UPDATE ae_executable_step SET state='BLOCKED',skill_binding_json=:v",v=json.dumps(binding))
    sql(a,"UPDATE ae_agent_execution SET principal_id=:v,state='BLOCKED'",v=a.b['subject_id'])
    # The fast fixture predates time-bearing native snapshot DDL. Keep its
    # explicit creation time in the same UTC domain used by production PG.
    sql(a,"UPDATE ae_native_primary_snapshot SET created_at=:v",v=stamp.isoformat())
    a.delivery=NativeResultDelivery(environment='test',store=a.store,admission_sha256=a.b['admission_sha256'],current_principal=lambda:{},authorize_read=lambda *_:None,validate_plan=lambda v:v,terminal_progress=delivery_progress,clock=lambda:datetime.now(UTC))
    a.delivery.enqueue(a.jobs,phase=phase)
    a.c=a.jobs.claim(tenant_id=a.b['tenant_id'],worker_id='unit-delivery',now=datetime.now(UTC).isoformat(),lease_seconds=60)
    if expired_source:
        sql(a,"UPDATE ae_runtime_job SET state='RUNNING',lease_until=:v WHERE runtime_job_id=:id",v=(stamp-timedelta(seconds=1)).isoformat(),id=c.job['runtime_job_id'])
        sql(a,"UPDATE ae_runtime_job_attempt SET outcome='RUNNING' WHERE runtime_job_id=:id",id=c.job['runtime_job_id'])
    return a

def test_delivery_unit_positive_and_expired_original_lease():
    for expired in (False,True):
        a=ready(expired_source=expired);r=a.delivery.recover(a.c)
        assert r['disposition']=='SUCCEEDED'and r['provider_calls']==0

@pytest.mark.parametrize('mutation,path',[
    ("UPDATE ae_runtime_job_attempt SET outcome='FAILED' WHERE worker_id='unit-delivery'",'attempt'),
    ("DELETE FROM ae_native_primary_run",'result_missing'),
    ("UPDATE ae_native_primary_run SET worker_state='FAILED'",'result_hash'),
    ("DELETE FROM ae_native_primary_attempt",'original_attempt'),
    ("DELETE FROM ae_native_primary_snapshot",'job_snapshot'),
    ("UPDATE ae_native_primary_snapshot SET value_hash='bad'",'job_hash'),
    ("UPDATE ae_native_primary_snapshot SET created_at='2000-01-01T00:00:00+00:00'",'expired'),
    ("DELETE FROM ae_executable_plan",'plan'),
    ("UPDATE ae_executable_plan SET plan_hash='bad'",'plan'),
    ("UPDATE ae_executable_step SET step_contract_hash='bad'",'step_binding'),
    ("UPDATE ae_executable_step SET state='READY'",'step_state'),
    ("UPDATE ae_executable_step SET output_contract_ref='other'",'step_contract'),
    ("UPDATE ae_agent_execution SET principal_id='other'",'agent'),
    ("DELETE FROM ae_native_primary_progress WHERE sequence=2",'progress'),
    ("UPDATE ae_native_primary_progress SET event_hash='bad' WHERE sequence=2",'progress_integrity'),
])
def test_corrupted_persistent_rows_are_rejected_before_delivery(mutation,path):
    a=ready();sql(a,mutation)
    with pytest.raises(NativePrimaryError,match='delivery.'+path):a.delivery.recover(a.c)
    with a.sessions()as s:assert s.execute(text('SELECT count(*) FROM ae_native_primary_delivery')).scalar_one()==0

@pytest.mark.parametrize('part,field,value',[
    ('job','payload',{}),('job','tenant_id','other'),('attempt','lease_token','other'),('attempt','attempt_no',2),
])
def test_claim_identity_and_payload_cannot_select_a_different_result(part,field,value):
    a=ready();j=dict(a.c.job);t=dict(a.c.attempt);(j if part=='job'else t)[field]=value
    with pytest.raises(NativePrimaryError):a.delivery.recover(SimpleNamespace(job=j,attempt=t))

@pytest.mark.parametrize('value',[None,'bad','2026-01-01T00:00:00',True])
def test_invalid_recovery_clock_is_safe(value):
    with pytest.raises(NativePrimaryError):instant(value)

def test_recovery_configuration_and_request_boundaries():
    a=ready();d=a.delivery
    kw=dict(environment='test',store=a.store,admission_sha256=a.b['admission_sha256'],current_principal=lambda:{},authorize_read=lambda *_:None,validate_plan=lambda v:v,terminal_progress=delivery_progress)
    for changed in (dict(environment='production'),dict(clock=None)):
        with pytest.raises(NativePrimaryError):NativeResultDelivery(**(kw|changed))
    with pytest.raises(NativePrimaryError):d.enqueue(a.jobs,phase='WRITE')
    with pytest.raises(NativePrimaryError):d.enqueue(a.jobs,phase='RESUME')
    a.store.binding['admission_sha256']='bad'
    with pytest.raises(NativePrimaryError):d.enqueue(a.jobs,phase='READ')


def test_missing_original_job_and_compiled_step_are_not_reconstructed():
    a=ready();sql(a,'DELETE FROM ae_runtime_job WHERE runtime_job_id=:id',id=a.original.job['runtime_job_id'])
    with pytest.raises(NativePrimaryError,match='original_job'):a.delivery.recover(a.c)
    a=ready();a.delivery.check_plan=lambda v:dict(v,steps=[])
    with pytest.raises(NativePrimaryError,match='delivery.step'):a.delivery.recover(a.c)

def test_retention_overflow_refuses_instead_of_extending_delivery_lifetime():
    from nsl.audit import value_hash
    a=ready();v=deepcopy(a.snapshot);v['value']['data_policy']['snapshot_retention_days']=10**30;v['value_hash']=value_hash(v['value'])
    sql(a,'UPDATE ae_native_primary_snapshot SET body=:v,value_hash=:h',v=a.store._seal(v,'snapshot'),h=v['value_hash'])
    with pytest.raises(NativePrimaryError,match='retention'):a.delivery.recover(a.c)

@pytest.mark.parametrize('changed',[False,True])
def test_existing_terminal_progress_is_reused_or_refused(changed):
    a=ready();p=deepcopy(a.events[3]);a.store.progress(p)
    if changed:
        a.delivery.progress=lambda *_:dict(p,runtime_status='FAILED',state='FAILED')
        with pytest.raises(NativePrimaryError,match='terminal_progress'):a.delivery.recover(a.c)
    else:assert a.delivery.recover(a.c)['disposition']=='SUCCEEDED'

@pytest.mark.parametrize('changed',[False,True])
def test_existing_step_result_must_match_the_original_result(changed):
    import nex_ae_api.nsl_native_primary_delivery as module
    from hashlib import sha256
    a=ready();h=sha256(__import__('nex_nsl_read_transport',fromlist=['canonical']).canonical(a.record)).hexdigest()
    existing=dict(status='FAILED'if changed else'SUCCEEDED',step_result_id='unit-result',completed_at=datetime.now(UTC).isoformat(),result_payload=dict(native_result_ref='AE:NATIVE_RESULT:'+a.b['execution_id']+':READ',result_hash='sha256:'+h,backend_profile=a.b['backend_profile'],runtime_status='COMPLETED'))
    original=module.load_step_result_by_step
    try:
        module.load_step_result_by_step=lambda *_:existing
        if changed:
            with pytest.raises(NativePrimaryError,match='step_result'):a.delivery.recover(a.c)
        else:assert a.delivery.recover(a.c)['step_result_ref']=='AE:STEP_RESULT:unit-result'
    finally:module.load_step_result_by_step=original

@pytest.mark.parametrize('target,path',[
    ('UPDATE ae_executable_step','delivery.conflict'),
    ('UPDATE ae_agent_execution','delivery.agent_conflict'),
    ('UPDATE ae_runtime_job SET','delivery.queue_conflict'),
])
def test_lost_compare_and_swap_rolls_back_all_delivery(target,path):
    a=ready();original=a.store.sessions
    class Session:
        def __init__(self):self.inner=original()
        def __enter__(self):self.inner.__enter__();return self
        def __exit__(self,*v):return self.inner.__exit__(*v)
        def begin(self):return self.inner.begin()
        def execute(self,q,*args,**kw):
            if str(q).startswith(target):return SimpleNamespace(rowcount=0)
            return self.inner.execute(q,*args,**kw)
        def __getattr__(self,n):return getattr(self.inner,n)
    a.store.sessions=Session
    with pytest.raises(NativePrimaryError,match=path):a.delivery.recover(a.c)
    with original()as s:assert s.execute(text('SELECT count(*) FROM ae_native_primary_progress WHERE sequence=4')).scalar_one()==0

def test_waiting_delivery_never_adds_a_terminal_event():
    a=ready(waiting=True);r=a.delivery.recover(a.c)
    assert r['disposition']=='WAITING'and r['native_wait_ref'].startswith('AE:NATIVE_WAIT:')
    a=ready(waiting=True);p=dict(a.events[-1],sequence=4,state='FAILED',runtime_status='FAILED')
    from nex_nsl_read_transport import canonical
    from hashlib import sha256
    sql(a,'INSERT INTO ae_native_primary_progress(tenant_id,execution_id,sequence,state,event_hash,body)VALUES(:t,:e,4,:s,:h,:b)',t=a.b['tenant_id'],e=a.b['execution_id'],s=p['state'],h=sha256(canonical(p)).hexdigest(),b=a.store._seal(p,'progress:4'))
    with pytest.raises(NativePrimaryError,match='wait_progress'):a.delivery.recover(a.c)

def test_active_original_and_corrupted_fault_link_refuse_recovery():
    a=ready();sql(a,"UPDATE ae_runtime_job SET state='RUNNING',lease_until=:v WHERE runtime_job_id=:id",v=(datetime.now(UTC)+timedelta(minutes=1)).isoformat(),id=a.original.job['runtime_job_id'])
    with pytest.raises(NativePrimaryError,match='source_active'):a.delivery.recover(a.c)
    a=ready();a.store.delivery_fault('READ','$.unit.delivery')
    sql(a,'UPDATE ae_native_primary_delivery_fault SET result_hash=:v',v='a'*64)
    with pytest.raises(NativePrimaryError,match='fault_binding'):a.delivery.recover(a.c)

def test_persistent_delivery_fence_is_independent_of_queue_memory():
    a=ready()
    sql(a,"INSERT INTO ae_native_primary_delivery(tenant_id,execution_id,phase,result_hash,body)VALUES(:t,:e,'READ',:h,:b)",t=a.b['tenant_id'],e=a.b['execution_id'],h='a'*64,b=a.store._seal({},'delivery:READ'))
    with pytest.raises(NativePrimaryError,match='already_delivered'):a.delivery.recover(a.c)

@pytest.mark.parametrize('fault',['valid','missing','hash','identity'])
def test_typed_receipt_storage_seam_enforces_request_hash_and_all_identity_columns(monkeypatch,fault):
    # This isolates the declared typed receipt -> durable-row contract. The
    # real Result -> typed receipt validator is covered without mocking in
    # validation.py and by Linux's actual committed WRITE recovery E2E.
    import nex_ae_api.nsl_native_primary_delivery as module
    from nex_nsl_primary_validation import delivery_evidence
    from nex_nsl_primary_shadow import domain
    from test_ae_r15_s01_validation import fixture
    from nex_nsl_read_transport import canonical
    from hashlib import sha256
    a=ready();d,b=fixture();e=delivery_evidence(d['result']['execution'],b)
    e['identity']['tenant_id']=a.b['tenant_id'];e['identity']['business_operation_id']=a.b['business_operation_id']
    e['record_hash']=domain('COMMIT_OUTCOME',e['body']).record_hash
    fields={'tenant_id':'tenant_id','business_operation_id':'business_operation_id','invocation_id':'invocation_id','node_id':'write_node_id','tool_id':'tool_id','idempotency_key':'idempotency_key','payload_hash':'payload_hash','approval_request_id':'approval_request_id','write_intent_hash':'write_intent_hash'}
    sql(a,'CREATE TABLE ae_native_nsl_outcome(tenant_id TEXT,execution_id TEXT,invocation_id TEXT,record_hash TEXT,requested_record_hash TEXT,body_sha256 TEXT,body BLOB)')
    sql(a,'CREATE TABLE ae_nsl_write_evidence('+','.join(name+' TEXT'for name in fields.values())+',nsl_execution_id TEXT,record_hash TEXT)')
    raw=canonical(e['body']);identity=e['identity']
    if fault!='missing':
        sql(a,'INSERT INTO ae_native_nsl_outcome VALUES(:t,:x,:i,:h,:r,:s,:b)',t=a.b['tenant_id'],x=a.b['execution_id'],i=identity['invocation_id'],h=e['record_hash'],r=e['requested_record_hash'],s=sha256(raw).hexdigest(),b=raw)
    row={column:identity[key]for key,column in fields.items()}|dict(nsl_execution_id=a.b['execution_id'],record_hash=e['requested_record_hash'])
    if fault=='identity':row['tool_id']='OTHER.TOOL'
    if fault=='hash':row['record_hash']='bad'
    sql(a,'INSERT INTO ae_nsl_write_evidence('+','.join(row)+')VALUES('+','.join(':'+k for k in row)+')',**row)
    monkeypatch.setattr(module,'delivery_evidence',lambda *_:e)
    if fault=='valid':assert a.delivery.recover(a.c)['provider_calls']==0
    else:
        with pytest.raises(NativePrimaryError):a.delivery.recover(a.c)
