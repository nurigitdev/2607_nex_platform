"""Persistent ordering, integrity and lease fences; SQLite is a unit seam only."""
from copy import deepcopy
from datetime import UTC,datetime,timedelta
from types import SimpleNamespace
from uuid import uuid4
from hashlib import sha256
import pytest
from sqlalchemy import text
from nex_nsl_primary_host import NativePrimaryError
from nex_nsl_read_transport import canonical
from nsl.audit import value_hash
from test_ae_r15_s01_worker import setup
from test_ae_r15_s01_validation import fixture,audit

def seed(name='read-0.1',progress=True):
    cases,sessions,b,store,jobs,engine=setup();d,_=fixture(name)
    record=d['result']['execution'];runtime=record['result_envelope']['runtime_result']
    for k in ('execution_id','skill_id','skill_version','semantic_hash'):runtime[k]=b[k]
    for e in record['audit_events']:
        for k in ('execution_id','skill_id','skill_version','semantic_hash','tenant_id','subject_id'):e[k]=b[k]
    audit(record)
    snapshot=dict(value=cases[0]['frame']['job'],value_hash=value_hash(cases[0]['frame']['job']))
    events=[deepcopy(r['arguments'])for r in d['rpc']if r['method']=='progress']
    for e in events:
        for k in ('execution_id','skill_id','skill_version'):e[k]=b[k]
    if progress:
        store.snapshot(snapshot)
        for e in events[:3]:store.progress(e)
    return SimpleNamespace(store=store,sessions=sessions,b=b,jobs=jobs,engine=engine,record=record,snapshot=snapshot,events=events)

def sql(a,query,**params):
    with a.sessions.begin()as s:return s.execute(text(query),params)
def claim(a,phase='READ'):
    stamp=datetime.now(UTC).isoformat();id=str(uuid4())
    a.jobs.enqueue_unique(tenant_id=a.b['tenant_id'],runtime_job_id=id,job_type='CONTINUE_EXECUTION',execution_id=a.b['agent_execution_id'],executable_step_id=a.b['executable_step_id'],wait_id=a.store.wait_ref()if phase=='RESUME'else None,dedup_key=id,run_after=stamp,payload={},correlation_id="unit-native",now=stamp)
    return a.jobs.claim(tenant_id=a.b['tenant_id'],worker_id='unit-native',now=stamp,lease_seconds=60)

@pytest.mark.parametrize('kind',['identity','key','fields','profile'])
def test_binding_configuration_cannot_mutate_identity(kind):
    from nex_ae_api.nsl_native_primary_store import NativePrimaryStore
    a=seed();kw=dict(binding=a.b,key=b'k'*32,authorize=lambda:None,validate_progress=None,validate_execution=None,validate_snapshot=None,worker_state=None)
    if kind=='key':kw['key']=b'k'
    else:
        kw['binding']=dict(a.b)
        kw['binding']['agent_execution_id'if kind=='identity'else'backend_profile'if kind=='profile'else'extra']='bad'
    with pytest.raises(NativePrimaryError):NativePrimaryStore(a.sessions,**kw)

@pytest.mark.parametrize('fault',['binding_hash','binding_body','step','oversize','ciphertext'])
def test_binding_and_sealed_storage_reject_tampering(fault):
    a=seed()
    if fault=='oversize':
        with pytest.raises(NativePrimaryError):a.store._seal('x'*8_388_608,'unit')
        return
    if fault=='ciphertext':
        with pytest.raises(NativePrimaryError):a.store._open(b'bad','unit')
        return
    if fault=='step':sql(a,"UPDATE ae_executable_step SET step_contract_hash='other'")
    elif fault=='binding_hash':sql(a,"UPDATE ae_native_primary_binding SET binding_hash=:v",v='f'*64)
    else:sql(a,"UPDATE ae_native_primary_binding SET body=:v",v=b'bad')
    with pytest.raises(NativePrimaryError):a.store.bind()

def test_snapshot_is_idempotent_but_changed_job_is_refused():
    a=seed();assert a.store.snapshot(a.snapshot)['durable']
    v=deepcopy(a.snapshot);v['value']['data_policy']['audit_retention_days']+=1;v['value_hash']=value_hash(v['value'])
    with pytest.raises(NativePrimaryError):a.store.snapshot(v)

@pytest.mark.parametrize('fault',['order','sequence','snapshot','terminal','terminal_status','terminal_hash'])
def test_progress_cannot_skip_or_finish_without_exact_result(fault):
    a=seed(progress=False);p=deepcopy(a.events[0])
    if fault=='order':p['sequence']=2
    elif fault=='sequence':p['sequence']=2;p['state']='SKILL_RESOLVED'
    elif fault=='snapshot':pass
    else:
        a.store.snapshot(a.snapshot)
        for e in a.events[:3]:a.store.progress(e)
        p=a.events[3]
        if fault!='terminal':a.store.result(a.record)
        if fault=='terminal_status':p['runtime_status']='FAILED';p['state']='FAILED'
        if fault=='terminal_hash':sql(a,"UPDATE ae_native_primary_run SET result_hash=:v",v='f'*64)
    with pytest.raises(NativePrimaryError):a.store.progress(p)

@pytest.mark.parametrize('fault',['progress','duplicate','resume'])
def test_result_requires_progress_and_single_valid_phase(fault):
    a=seed(progress=fault!='progress')
    if fault=='duplicate':a.store.result(a.record)
    if fault=='resume':a.record['phase']='RESUME';audit(a.record)
    with pytest.raises(NativePrimaryError):a.store.result(a.record)

@pytest.mark.parametrize('fault',['phase','hash','status','state'])
def test_loading_never_discloses_tampered_result(fault):
    a=seed();a.store.result(a.record)
    if fault=='phase':
        with pytest.raises(NativePrimaryError):a.store.load('WRITE')
    else:
        col={'hash':'result_hash','status':'runtime_status','state':'worker_state'}[fault]
        sql(a,'UPDATE ae_native_primary_run SET '+col+'=:v',v='f'*64 if fault=='hash'else'FAILED')
        with pytest.raises(NativePrimaryError):a.store.load('READ')

@pytest.mark.parametrize('fault',['phase','identity','wait','lease','step','duplicate','resume'])
def test_execution_attempt_fences_cannot_reenter_runtime(fault):
    a=seed();c=claim(a);stamp=datetime.now(UTC).isoformat();phase='READ'
    if fault=='phase':phase='WRITE'
    elif fault=='identity':c=SimpleNamespace(job=dict(c.job,tenant_id='other'),attempt=c.attempt)
    elif fault=='wait':phase='RESUME'
    elif fault=='lease':sql(a,"UPDATE ae_runtime_job SET lease_token='other'")
    elif fault=='step':sql(a,"UPDATE ae_executable_step SET state='SUCCEEDED'")
    elif fault=='duplicate':
        a.store.start(c,phase,stamp);sql(a,"UPDATE ae_executable_step SET state='READY'")
    else:
        phase='RESUME';a.store.wait_ref=lambda:'unit-wait';c=SimpleNamespace(job=dict(c.job,wait_id='unit-wait'),attempt=c.attempt);sql(a,"UPDATE ae_executable_step SET state='WAITING'")
    with pytest.raises(NativePrimaryError):a.store.start(c,phase,stamp)

def test_wait_and_handoff_require_durable_result_and_running_step():
    a=seed('suspend-0.2')
    with pytest.raises(NativePrimaryError):a.store.wait_ref()
    with pytest.raises(NativePrimaryError):a.store.handoff('SUSPEND',datetime.now(UTC).isoformat())
    a.store.result(a.record)
    assert a.store.wait_ref().startswith('AE:NATIVE_WAIT:')
    with pytest.raises(NativePrimaryError):a.store.handoff('SUSPEND',datetime.now(UTC).isoformat())

@pytest.mark.parametrize('fault',['result','state','lease','step'])
def test_terminal_step_result_requires_current_lease_and_step(fault):
    a=seed();c=claim(a);stamp=datetime.now(UTC).isoformat()
    if fault!='result':a.store.start(c,'READ',stamp);a.store.result(a.record)
    if fault=='state':a.store.worker_state=lambda _:'WAITING'
    if fault=='lease':sql(a,"UPDATE ae_runtime_job SET lease_token='other'")
    if fault=='step':sql(a,"UPDATE ae_executable_step SET state='SUCCEEDED'")
    with pytest.raises(NativePrimaryError):a.store.terminal(c,'READ',stamp,stamp)

def test_comparison_reports_are_separate_immutable_records():
    a=seed();r=dict(status='MATCH',phase='READ')
    with pytest.raises(NativePrimaryError):a.store.observation('WRITE',r)
    with pytest.raises(NativePrimaryError):a.store.observation('READ',r)
    a.store.result(a.record);ref=a.store.observation('READ',r)
    assert a.store.observation('READ',r)==ref
    with pytest.raises(NativePrimaryError):a.store.observation('READ',dict(r,status='ERROR'))

def test_known_delivery_fault_preserves_result_and_sanitizes_path():
    a=seed();assert a.store.delivery_fault('READ','unsafe path')is None
    a.store.result(a.record);assert a.store.delivery_fault('READ','unsafe path')=='BLOCKED'
    sql(a,"UPDATE ae_native_primary_delivery_fault SET result_hash=:v",v='a'*64)
    with pytest.raises(NativePrimaryError):a.store.delivery_fault('READ','$.safe')

def test_terminal_agent_phase_conflict_rolls_back_step_result():
    a=seed();c=claim(a);stamp=datetime.now(UTC).isoformat();a.store.start(c,'READ',stamp);a.store.result(a.record)
    sql(a,"UPDATE ae_agent_execution SET phase='PLAN_COMPILE'")
    with pytest.raises(NativePrimaryError,match='terminal.execution'):a.store.terminal(c,'READ',stamp,stamp)
    with a.sessions()as s:
        assert s.execute(text('SELECT count(*) FROM ae_step_result')).scalar_one()==0
        assert s.execute(text('SELECT state FROM ae_executable_step')).scalar_one()=='RUNNING'
