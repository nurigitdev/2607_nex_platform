"""BVA, deterministic denominators, tamper refusal and unchanged Primary."""
from copy import deepcopy
from dataclasses import replace
from decimal import getcontext, Inexact
import json

import pytest
from r15_s03_support import watch, LIMITS, admission, replay, ROOT
from nex_nsl_watch import CompatibilityWatch, WatchLimits, WatchError, CompileWatch, ReplayWatchObserver
from nex_nsl_watch.model import canonical, digest


@pytest.mark.parametrize('field,maximum', [('max_records',1024),('max_bytes',8_388_608),('max_depth',128),('max_nodes',100_000)])
@pytest.mark.parametrize('boundary', [0,1,-1,'max-1','max','max+1',True,None])
def test_limits_are_explicit_exact_integers(field, maximum, boundary):
    n = {'max-1':maximum-1,'max':maximum,'max+1':maximum+1}.get(boundary,boundary) if type(boundary)is str else boundary
    data=dict(max_records=1024,max_bytes=8_388_608,max_depth=128,max_nodes=100_000);data[field]=n
    if type(n)is int and 1<=n<=maximum:assert WatchLimits(**data)
    else:
        with pytest.raises(WatchError):WatchLimits(**data)


@pytest.mark.parametrize('cases', [{}, {'x':'write'}, {'bad name':'compile'}, {'x':[]}, {1:'compile'}])
def test_expected_cases_are_bounded_and_unambiguous(cases):
    with pytest.raises(WatchError):CompatibilityWatch(environment='test',expected_cases=cases,limits=LIMITS)


@pytest.mark.parametrize('environment',['production','rehearsal','staging',True,None])
def test_no_operating_environment_is_implicitly_admitted(environment):
    with pytest.raises(WatchError):CompatibilityWatch(environment=environment,expected_cases={'x':'offline'},limits=LIMITS)


def test_empty_missing_duplicate_and_conflict_cannot_claim_acceptance():
    w=watch({'a':'compile','b':'offline'})
    assert w.report()['status']=='INCOMPLETE'and w.report()['externally_relevant_mismatch']['percent']is None
    assert w.compare('b',{'v':1},{'v':1})is True
    assert w.compare('b',{'v':1},{'v':1})is False
    assert w.report()['missing_cases']==['a']and w.report()['counts']['MATCH']==1
    with pytest.raises(WatchError,match='conflict'):w.compare('b',{'v':2},{'v':2})
    assert w.report()['status']=='ERROR'and w.report()['counts']['MATCH']==1
    with pytest.raises(WatchError):w.compare('a',{}, {})


def test_order_inputs_are_copied_and_metrics_ignore_decimal_global_context():
    rows={'a':'offline','b':'compile','c':'offline'};a=watch(rows);b=watch(dict(reversed(list(rows.items()))))
    for w,names in ((a,list(rows)),(b,list(reversed(rows)))):
        for name in names:w.compare(name,{'value':1},{'value':2 if name=='c'else 1})
    before=a.to_bytes();assert before==b.to_bytes()
    prior=getcontext().prec; trap=getcontext().traps[Inexact]
    try:
        getcontext().traps[Inexact]=True
        getcontext().prec=2
        assert a.to_bytes()==before
    finally:
        getcontext().prec=prior;getcontext().traps[Inexact]=trap
    r=a.report();r['records'].clear();assert len(a.report()['records'])==3
    assert a.report()['externally_relevant_mismatch']==dict(numerator=1,denominator=3,percent='33.33')
    assert a.report()['status']=='MISMATCH'and a.report()['production_acceptance']=='DEFERRED'


@pytest.mark.parametrize('value',[float('nan'),float('inf'),1.2,{1:'value'},('tuple',),{'token':'Bearer live-secret-material'}])
def test_bad_values_and_credentials_fail_before_evidence_retention(value):
    w=watch()
    with pytest.raises(WatchError):w.compare('case',value,value)
    assert w.report()['records']==[]and w.report()['status']=='ERROR'
    assert 'live-secret'not in w.to_bytes().decode()


def test_cycles_depth_nodes_bytes_and_count_boundaries():
    cyclic=[];cyclic.append(cyclic)
    with pytest.raises(WatchError):canonical(cyclic,WatchLimits(1,100,10,100))
    for limit in (1,2):
        l=WatchLimits(1,10,limit,10)
        if limit==1:
            with pytest.raises(WatchError):canonical([1],l)
        else:assert canonical([1],l)==b'[1]'
    for n in (2,3):
        l=WatchLimits(1,10,10,n)
        if n==2:
            with pytest.raises(WatchError):canonical([1,2],l)
        else:assert canonical([1,2],l)==b'[1,2]'
    assert canonical('a',WatchLimits(1,3,1,1))==b'"a"'
    with pytest.raises(WatchError):canonical('a',WatchLimits(1,2,1,1))
    with pytest.raises(WatchError):CompatibilityWatch(environment='test',expected_cases={'a':'offline','b':'offline'},limits=WatchLimits(1,1000,10,100))
    w=CompatibilityWatch(environment='test',expected_cases={'a':'offline'},limits=WatchLimits(1,100,10,100))
    with pytest.raises(WatchError):w.compare('a',1,1)


@pytest.mark.parametrize('kw', [dict(status='PASS'),dict(primary_hash='bad'),dict(reference_hash='bad'),dict(reference_hash=None),dict(path='$.unknown')])
def test_record_wire_does_not_accept_invalid_trusted_fields(kw):
    w=watch();data=dict(status='MATCH',primary_hash='sha256:'+'a'*64,reference_hash='sha256:'+'a'*64,path=None);data.update(kw)
    with pytest.raises(WatchError):w.record('case',**data)


@pytest.mark.parametrize('name',['read-0.1','read-0.2','suspend-0.2','resume-0.2'])
def test_real_python_replay_of_recorded_native_evidence_calls_no_live_port(name):
    d,b,s=replay(name);kind='write_replay'if name.startswith('resume')else'read_replay';w=watch({'case':kind})
    original=deepcopy(d['result']['execution'])
    o=ReplayWatchObserver(watch=w,admission=admission(),case_id='case',snapshots=s,nso_bytes=bytes.fromhex(d['nso_hex']),catalog_document=d['catalog'],job_sha256=digest(canonical(d['frame']['job'],LIMITS)))
    result=o(d['frame'],d['result']['execution'])
    assert result['status']=='MATCH'and result['live_read_calls']==result['live_write_calls']==0
    assert w.report()['status']=='ISOLATED_MATCH'and d['result']['execution']==original
    assert o(d['frame'],d['result']['execution'])==result and w.report()['counts']['MATCH']==1


@pytest.mark.parametrize('fault',['scope','tenant','binding','job','input','phase','missing','result','changed-after','authority-after','read-mismatch','write-mismatch','unexpected-error'])
def test_replay_refusal_is_safe_and_preserves_primary(fault):
    d,b,s=replay('resume-0.2'if fault=='write-mismatch'else'read-0.1');kind='write_replay'if fault=='write-mismatch'else'read_replay';w=watch({'case':kind})
    o=ReplayWatchObserver(watch=w,admission=admission(),case_id='case',snapshots=s,nso_bytes=bytes.fromhex(d['nso_hex']),catalog_document=d['catalog'],job_sha256=digest(canonical(d['frame']['job'],LIMITS)))
    frame=deepcopy(d['frame']);execution=deepcopy(d['result']['execution'])
    if fault in ('scope','tenant'):
        p=deepcopy(s.current());p['scopes']=[] if fault=='scope'else p['scopes'];p['tenant_id']='other'if fault=='tenant'else p['tenant_id'];s.current=lambda:p
    elif fault=='binding':b['skill_id']='OTHER.SKILL'
    elif fault=='job':frame['job']['data_policy']['audit_retention_days']+=1
    elif fault=='input':b['input_hash']='f'*64;o.binding_hash=digest(canonical(b,LIMITS))
    elif fault=='phase':frame['action']='RESUME'
    elif fault=='missing':s.store.load=lambda _:None
    elif fault=='result':s.store.load=lambda _:dict(execution,phase='SUSPEND')
    elif fault=='changed-after':
        calls=[]
        def load(_):
            calls.append(1);return execution if len(calls)==1 else None
        s.store.load=load
    elif fault=='authority-after':
        original=s.current;calls=[]
        def current():
            calls.append(1);p=deepcopy(original())
            if len(calls)>2:p['scopes']=[]
            return p
        s.current=current
    elif fault=='read-mismatch':execution['evidence']['read_comparison']['runtime_result_hash']='sha256:'+'f'*64;d['result']['execution']=execution
    elif fault=='write-mismatch':execution['evidence']['outcome']['business_reference']='different';d['result']['execution']=execution
    else:
        def broken(*_):raise RuntimeError('Bearer do-not-disclose')
        o.observer=broken
    before=deepcopy(execution)
    with pytest.raises(WatchError)as error:o(frame,execution)
    assert error.value.diagnostic_code is None and 'do-not-disclose'not in str(error.value)
    assert execution==before
    r=w.report();assert r['status']==('MISMATCH'if fault in ('read-mismatch','write-mismatch')else'ERROR')
    assert r['live_write_calls']==r['automatic_write_retries']==0


@pytest.mark.parametrize('source',['valid','invalid'])
def test_original_admitted_native_compiler_is_compared_without_provider(source):
    d,_,_=replay();w=watch({'compile':'compile'})
    value=CompileWatch(watch=w,admission=admission()).compare('compile',source_id='memory:root',logical_path='memory/root.ns',source=d['source']if source=='valid'else'language NSL "0.2"; skill',catalog=d['catalog'])
    assert value['compiled']==(source=='valid')and w.report()['status']=='ISOLATED_MATCH'


def test_probe_configuration_and_compile_transport_errors(monkeypatch):
    d,_,s=replay();w=watch({'case':'offline'})
    with pytest.raises(WatchError):CompileWatch(watch=w,admission=replace(admission(),environment='production'))
    with pytest.raises(WatchError):ReplayWatchObserver(watch=w,admission=admission(),case_id='case',snapshots=s,nso_bytes=b'',catalog_document={},job_sha256='bad')
    c=CompileWatch(watch=w,admission=admission())
    with pytest.raises(WatchError):c.compare('case',source_id='memory:root',logical_path='memory/root.ns',source='',catalog={})
    import nex_nsl_watch.probes as module
    async def broken(**_):raise RuntimeError('Bearer never-log-this')
    monkeypatch.setattr(module,'compile_native',broken)
    w=watch({'case':'compile'});c=CompileWatch(watch=w,admission=admission())
    with pytest.raises(WatchError):c.compare('case',source_id='memory:root',logical_path='memory/root.ns',source=d['source'],catalog=d['catalog'])
    assert w.report()['status']=='ERROR'
