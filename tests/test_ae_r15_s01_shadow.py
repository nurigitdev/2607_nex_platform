"""Observational replay failures cannot obtain a live business port."""
from copy import deepcopy
from types import SimpleNamespace
import asyncio
import pytest
from nex_nsl_primary_host import NativePrimaryError
from nex_nsl_primary_shadow import PythonReplayObserver,ReadOnlySnapshots,principal,reference,domain
from test_ae_r15_s01_validation import fixture,rehash

def observer(name):
    d,b=fixture(name);p=d['frame']['job']['principal']
    values={r['result']['snapshot_id']:dict(value=r['arguments']['value'])for r in d['rpc']if r['method']=='snapshot.put'}
    backend=SimpleNamespace(store=SimpleNamespace(binding=b),current=lambda:p,get=lambda v:values[v['reference']['snapshot_id']])
    return d,b,backend,PythonReplayObserver(snapshots=backend,nso_bytes=bytes.fromhex(d['nso_hex']),catalog_document=d['catalog'])

@pytest.mark.parametrize('name',['read-0.1','read-0.2','suspend-0.2','resume-0.2'])
def test_complete_recorded_primary_result_matches_python_without_live_ports(name):
    d,b,backend,o=observer(name)
    result=o(d['frame'],d['result']['execution'])
    assert result['status']=='MATCH'and result['live_read_calls']==result['live_write_calls']==0

def test_replay_storage_is_read_only_and_authority_is_explicit():
    d,b,backend,o=observer('read-0.1');store=o.storage;p=principal(backend.current());ref=reference(d['result']['execution']['evidence']['read_comparison']['calls'][0]['result_ref'])
    for name in ('put','delete','purge_expired'):
        with pytest.raises(NativePrimaryError):getattr(store,name)()
    from dataclasses import replace
    for changed in (dict(scopes=frozenset()),dict(tenant_id='other')):
        with pytest.raises(NativePrimaryError):store.get(ref,replace(p,**changed))
    with pytest.raises(NativePrimaryError):domain('OTHER',{})
    backend.get=lambda _:dict(value=dict(kind='ENCODED',value='public unit data'))
    assert store.get(ref,p)=='public unit data'

@pytest.mark.parametrize('fault',['skill','audit','read_result','write_outcome'])
def test_observational_semantic_mismatch_is_not_a_successful_comparison(fault):
    d,b,backend,o=observer('resume-0.2'if fault=='write_outcome'else'read-0.1');v=d['result']['execution']
    if fault=='skill':backend.store.binding=dict(b,skill_id='OTHER.SKILL')
    if fault=='audit':v['audit_events'][0]['event_hash']='sha256:'+'a'*64
    if fault=='read_result':v['evidence']['read_comparison']['runtime_result_hash']='sha256:'+'a'*64
    if fault=='write_outcome':v['evidence']['outcome']['business_reference']='other'
    with pytest.raises((NativePrimaryError,ValueError)):asyncio.run(o.compare(d['frame'],v))
