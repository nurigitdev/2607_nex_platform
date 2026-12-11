"""Real AES-GCM snapshot records, independent hashes and current authority."""
from copy import deepcopy
from datetime import UTC,datetime,timedelta
from hashlib import sha256
import pytest
from sqlalchemy import text
from nex_nsl_primary_host import NativePrimaryError
from nex_nsl_primary_snapshot_validation import validate_put,validate_record,authorize_read,snapshot_hash
from nex_ae_api.nsl_native_primary_snapshots import NativeReplaySnapshots
from test_ae_r15_s01_worker import setup


def fixture(**kw):
    _,factory,binding,store,*_=setup();principal=dict(tenant_id=binding['tenant_id'],subject_id=binding['subject_id'],actor_type='USER',roles=['employee'],scopes=['nsl:skill:execute','nsl:replay:read'],verification='VERIFIED',auth_context_ref='unit-current-authority',on_behalf_of=None)
    policy=dict(max_trace_classification='CONFIDENTIAL',snapshot_retention_days=30,audit_retention_days=90);stamp=[datetime(2026,12,11,tzinfo=UTC)]
    snapshots=NativeReplaySnapshots(store,data_policy=policy,current_principal=lambda:deepcopy(principal),validate_put=validate_put,validate_record=validate_record,authorize_read=authorize_read,clock=lambda:stamp[0],**kw)
    value=dict(kind='ENCODED',value=dict(value='private unit business data',count=1));material=dict(kind='ENCODED',value=dict(count=1));q=dict(tenant_id=binding['tenant_id'],classification='CONFIDENTIAL',retention_days=30,value=value,hash_material=material,value_hash=snapshot_hash(material),integrity_hash=snapshot_hash(value))
    return factory,store,principal,policy,stamp,snapshots,q


def test_roundtrip_seals_values_and_retains_independent_hashes():
    factory,store,p,policy,clock,snapshots,q=fixture();ref=snapshots.put(q);out=snapshots.get(dict(tenant_id=p['tenant_id'],reference=ref))
    assert out['value']==q['value']and out['hash_material']==q['hash_material']
    assert ref['value_hash']==q['value_hash']!=q['integrity_hash']
    with factory()as s:
        raw=s.execute(text('SELECT body FROM ae_native_primary_replay_snapshot')).scalar_one()
        assert b'private unit business data'not in raw
    changed=deepcopy(out['value']);changed['value']['count']=2
    assert snapshots.get(dict(tenant_id=p['tenant_id'],reference=ref))['value']==q['value']


@pytest.mark.parametrize('change',['scope','tenant','subject','verification','principal_missing','credential'])
def test_current_authority_is_checked_before_loading_any_value(change):
    _,store,p,_,_,snapshots,q=fixture();r=snapshots.put(q)
    if change=='scope':p['scopes'].remove('nsl:replay:read')
    elif change=='tenant':p['tenant_id']='other'
    elif change=='subject':p['subject_id']='other'
    elif change=='verification':p['verification']='UNVERIFIED'
    elif change=='principal_missing':del p['actor_type']
    else:p['auth_context_ref']='Bearer unit-private-value'
    # A bad reference cannot hide the authorization refusal.
    with pytest.raises(NativePrimaryError)as caught:snapshots.get(dict(tenant_id=store.binding['tenant_id'],reference=r|dict(snapshot_id='missing')))
    assert caught.value.path in ('$.snapshot.principal','$.wire')


@pytest.mark.parametrize('key,value',[('tenant_id','other'),('classification','SECRET'),('classification','unknown'),('retention_days',0),('retention_days',-1),('retention_days',31),('retention_days',True),('value_hash','sha256:'+'0'*64),('integrity_hash','sha256:'+'0'*64)])
def test_invalid_snapshot_rejects_before_allocation(key,value):
    factory,_,_,_,_,snapshots,q=fixture();q[key]=value
    with pytest.raises(NativePrimaryError):snapshots.put(q)
    with factory()as s:assert s.execute(text('SELECT count(*) FROM ae_native_primary_replay_snapshot')).scalar_one()==0


@pytest.mark.parametrize('days',[1,29,30])
def test_retention_boundaries(days):
    _,_,p,_,stamp,snapshots,q=fixture();q['retention_days']=days;r=snapshots.put(q);request=dict(tenant_id=p['tenant_id'],reference=r)
    stamp[0]+=timedelta(days=days,microseconds=-1);assert snapshots.get(request)
    stamp[0]+=timedelta(microseconds=1)
    with pytest.raises(NativePrimaryError)as e:snapshots.get(request)
    assert e.value.path=='$.snapshot.expired'


def test_count_limit_and_expiry_overflow_do_not_allocate():
    factory,_,p,_,stamp,snapshots,q=fixture(max_snapshots=1);snapshots.put(q)
    with pytest.raises(NativePrimaryError)as e:snapshots.put(q)
    assert e.value.path=='$.snapshot.count'
    stamp[0]=datetime.max.replace(tzinfo=UTC)
    with pytest.raises(NativePrimaryError)as e:snapshots.put(q)
    assert e.value.path=='$.snapshot.retention'
    with factory()as s:assert s.execute(text('SELECT count(*) FROM ae_native_primary_replay_snapshot')).scalar_one()==1


@pytest.mark.parametrize('change',['ciphertext','record_hash','metadata_expiry','plaintext_reference','plaintext_value'])
def test_persistent_tampering_is_not_disclosed(change):
    factory,store,p,_,_,snapshots,q=fixture();r=snapshots.put(q)
    with factory.begin()as s:
        row=s.execute(text('SELECT body FROM ae_native_primary_replay_snapshot')).scalar_one();params=store.params
        if change=='ciphertext':row=bytes(row[:-1])+bytes([row[-1]^1]);s.execute(text('UPDATE ae_native_primary_replay_snapshot SET body=:body'),dict(body=row))
        elif change=='record_hash':s.execute(text('UPDATE ae_native_primary_replay_snapshot SET record_hash=:h'),dict(h='0'*64))
        elif change=='metadata_expiry':s.execute(text('UPDATE ae_native_primary_replay_snapshot SET expires_at=:e'),dict(e='2027-01-01T00:00:00+00:00'))
        else:
            record=store._open(row,'replay-snapshot:'+r['snapshot_id'])
            if change=='plaintext_reference':record['reference']['value_hash']='sha256:'+'0'*64
            else:record['request']['value']['value']['count']=999
            s.execute(text('UPDATE ae_native_primary_replay_snapshot SET body=:b,record_hash=:h'),dict(b=store._seal(record,'replay-snapshot:'+r['snapshot_id']),h=sha256(__import__('nex_nsl_read_transport').canonical(record)).hexdigest()))
    with pytest.raises(NativePrimaryError):snapshots.get(dict(tenant_id=p['tenant_id'],reference=r))


@pytest.mark.parametrize('change',['unknown_field','missing_value','nsl_decimal','nsl_money','encoded_null'])
def test_snapshot_value_kinds_and_malformed_records(change):
    _,_,_,policy,_,snapshots,q=fixture()
    if change=='unknown_field':q['extra']=1
    elif change=='missing_value':del q['value']
    else:
        body={'nsl_decimal':dict(kind='NSL',value={'$type':'Decimal','value':'1.20'}),'nsl_money':dict(kind='NSL',value={'$type':'Money','amount':'2.50','currency':'USD'}),'encoded_null':dict(kind='ENCODED',value=None)}[change]
        q['value']=body;q['integrity_hash']=snapshot_hash(body)
        assert snapshots.put(q);return
    with pytest.raises(NativePrimaryError):snapshots.put(q)


@pytest.mark.parametrize('maximum',[0,-1,10001,True,'1'])
def test_snapshot_configuration_is_bounded(maximum):
    with pytest.raises(NativePrimaryError):fixture(max_snapshots=maximum)


@pytest.mark.parametrize('classification',['PUBLIC','INTERNAL','CONFIDENTIAL','RESTRICTED'])
def test_original_classification_is_preserved_in_encrypted_store(classification):
    _,_,p,_,_,snapshots,q=fixture();snapshots.policy['max_trace_classification']='INTERNAL';q['classification']=classification
    ref=snapshots.put(q);assert ref['classification']==classification
    assert snapshots.get(dict(tenant_id=p['tenant_id'],reference=ref))['reference']==ref


def test_snapshot_clock_and_missing_reference_are_rejected():
    _,_,p,_,stamp,snapshots,q=fixture()
    stamp[0]=stamp[0].replace(tzinfo=None)
    with pytest.raises(NativePrimaryError,match='clock'):snapshots.put(q)
    stamp[0]=stamp[0].replace(tzinfo=UTC)
    ref=snapshots.put(q)
    with pytest.raises(NativePrimaryError,match='not_found'):snapshots.get(dict(tenant_id=p['tenant_id'],reference=dict(ref,snapshot_id='missing')))
    with pytest.raises(NativePrimaryError,match='reference'):snapshots.get(dict(tenant_id=p['tenant_id'],reference=dict(ref,expires_at='2027-01-01T00:00:00+00:00')))
    from nex_nsl_primary_snapshot_validation import snapshot_hash,validate_record
    with pytest.raises(NativePrimaryError):snapshot_hash(dict(kind='OTHER',value=None))
    with pytest.raises(NativePrimaryError):validate_record(None,snapshots.store.binding,snapshots.policy)
    with pytest.raises(NativePrimaryError):snapshots.get(None)
    with pytest.raises(NativePrimaryError):snapshots.get(dict(tenant_id=p['tenant_id'],reference={}))
