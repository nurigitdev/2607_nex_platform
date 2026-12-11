"""Public binding corruption boundaries, independent of live business ports."""
import asyncio,json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import pytest
from nsl.audit import AuditEvent,value_hash
from nsl.core import DataClassification
from nex_nsl_read_transport import canonical
from nex_nsl_primary_host import NativePrimaryError
from nex_nsl_primary_validation import validate_execution,validate_snapshot,validate_progress,worker_state,delivery_evidence,bounded

ROOT=Path(__file__).resolve().parents[1]
def fixture(name='resume-0.2'):
    d=json.loads((ROOT/f'tests/data/r15-s01-primary/{name}.json').read_bytes());j=d['frame']['job']
    b={k:j[k]for k in ('execution_id','skill_id','skill_version')}
    b.update(semantic_hash=j['expected_semantic_hash'],tenant_id=j['principal']['tenant_id'],subject_id=j['principal']['subject_id'],business_operation_id=d['frame']['business_operation_id'])
    return d,b
def edit(v,path,value):
    for k in path[:-1]:v=v[k]
    v[path[-1]]=deepcopy(value)
def audit(v):
    from hashlib import sha256
    event=v['audit_events'][0]
    event['payload']=dict(phase=v['phase'],runtime_status=v['result_envelope']['runtime_result']['status'],result_hash='sha256:'+sha256(canonical(v['result_envelope'])).hexdigest())
    rehash(event)
def rehash(event):
    data={k:v for k,v in event.items()if k not in ('schema_version','event_hash')}
    data['classification']=DataClassification(data['classification'])
    event.update(AuditEvent.create(**data).to_data())

@pytest.mark.parametrize('path,value',[
    (('extra',),True),(('phase',),'WRITE'),(('result_envelope','format'),'BAD'),(('result_envelope','schema_version'),'2.0'),
    (('result_envelope','runtime_result','schema_version'),'9.0'),(('result_envelope','runtime_result','execution_id'),'other'),
    (('result_envelope','runtime_result','status'),'BAD'),(('result_envelope','runtime_result','completeness'),'BAD'),
    (('result_envelope','runtime_result','resources'),{}),(('result_envelope','runtime_result','resources','tool_calls'),True),
    (('result_envelope','runtime_result','checks'),{}),(('result_envelope','runtime_result','outputs'),{}),
    (('audit_events',),[]),
])
def test_result_structure_and_identity_reject_before_return(path,value):
    d,b=fixture();v=d['result']['execution'];edit(v,path,value)
    with pytest.raises(NativePrimaryError,match='result.binding'):validate_execution(v,b)

@pytest.mark.parametrize('field,value',[
    ('execution_id','other'),('tenant_id','other'),('subject_id','other'),('sequence',2),
    ('previous_event_hash','sha256:'+'a'*64),('event_type','OTHER'),('runtime_version','0.1.0'),('payload',{}),
])
def test_self_consistent_audit_hash_does_not_authorize_changed_identity(field,value):
    d,b=fixture();v=d['result']['execution'];v['audit_events'][0][field]=value;rehash(v['audit_events'][0])
    with pytest.raises(NativePrimaryError):validate_execution(v,b)

@pytest.mark.parametrize('path,value',[(('value_hash',),'bad'),(('value','execution_id'),'other'),(('value','expected_semantic_hash'),'sha256:'+'a'*64),(('value','principal','subject_id'),'other')])
def test_job_snapshot_binding_even_with_recomputed_hash(path,value):
    d,b=fixture('read-0.1');v=next(r['arguments']for r in d['rpc']if r['method']=='snapshot.job');edit(v,path,value)
    if path!=('value_hash',):v['value_hash']=value_hash(v['value'])
    with pytest.raises(NativePrimaryError):validate_snapshot(v,b)

def test_progress_identity_and_result_status_are_fail_closed():
    d,b=fixture('read-0.1');p=next(r['arguments']for r in d['rpc']if r['method']=='progress');p['skill_id']='OTHER.SKILL'
    with pytest.raises(NativePrimaryError):validate_progress(p,b)
    with pytest.raises(NativePrimaryError):worker_state(dict(result_envelope=dict(runtime_result=dict(status='CREATED'))))
    with pytest.raises(NativePrimaryError):bounded(dict(x=float('nan')))
    with pytest.raises(NativePrimaryError):bounded(dict(x='a'*8_388_608))

@pytest.mark.parametrize('path,value',[
    (('evidence','outcome','identity','tenant_id'),'other'),(('evidence','outcome','identity','tool_id'),'OTHER.TOOL'),
    (('evidence','outcome','commit_state'),'UNKNOWN_COMMIT_STATE'),(('evidence','outcome','business_reference'),'other'),
    (('evidence','verification','identity','tenant_id'),'other'),(('evidence','verification','business_reference'),'other'),
    (('evidence','verification'),None),
])
def test_delivery_rejects_self_consistent_result_with_invalid_write_receipt_binding(path,value):
    d,b=fixture();v=d['result']['execution'];edit(v,path,value)
    with pytest.raises(NativePrimaryError):delivery_evidence(v,b)

def test_delivery_requires_outcome_for_write_summary():
    d,b=fixture();v=d['result']['execution'];v['evidence']['outcome']=None
    with pytest.raises(NativePrimaryError,match='outcome_missing'):delivery_evidence(v,b)

@pytest.mark.parametrize('kind',['transport','shape','unexpected_port'])
def test_compiler_transport_and_shape_cannot_fake_compilation(monkeypatch,kind):
    import nex_nsl_primary_compile as module
    async def run(**kw):
        if kind=='unexpected_port':kw['dispatch']('read',{},None)
        return dict(transport='INVALID'if kind=='transport'else'OK',cleanup_failed=False,result=dict(status='EXECUTED',execution=dict(compiled='yes')))
    monkeypatch.setattr(module,'execute_primary',run)
    with pytest.raises(NativePrimaryError):asyncio.run(module.compile_native(environment='test',source_id='x',logical_path='x.ns',source='',includes=[],catalog={},limits={},executable='none',expected_binary_sha256='bad'))

def test_compiler_returns_actual_bounded_native_result(monkeypatch):
    import nex_nsl_primary_compile as module
    async def run(**kw):return dict(transport='OK',cleanup_failed=False,result=dict(status='EXECUTED',execution=dict(compiled=True,nso_hex='unit')))
    monkeypatch.setattr(module,'execute_primary',run)
    assert asyncio.run(module.compile_native(environment='test',source_id='x',logical_path='x.ns',source='',includes=[],catalog={},limits={},executable='none',expected_binary_sha256='bad'))==dict(compiled=True,nso_hex='unit')
