"""Storage contract units; real PostgreSQL acceptance lives in protected_write."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC,datetime
import hashlib,json,sqlite3
import pytest
from sqlalchemy import create_engine,text
from sqlalchemy.orm import sessionmaker
from nex_ae_api.nsl_native_state import NativeControlledStateStore,NativeStateError,canonical

@pytest.fixture
def store(tmp_path):
    sqlite3.register_converter('timestamp',lambda raw:datetime.fromisoformat(raw.decode()))
    engine=create_engine('sqlite:///'+str(tmp_path/'state.sqlite'),connect_args={'detect_types':sqlite3.PARSE_DECLTYPES,'check_same_thread':False})
    with engine.begin()as c:
        c.execute(text('CREATE TABLE ae_native_nsl_checkpoint(tenant_id TEXT,execution_id TEXT,checkpoint_version INTEGER,business_operation_id TEXT,body BLOB,body_sha256 TEXT,claim_id TEXT,consumed BOOLEAN DEFAULT FALSE,PRIMARY KEY(tenant_id,execution_id,checkpoint_version))'))
        c.execute(text('CREATE TABLE ae_nsl_write_evidence(tenant_id TEXT,nsl_execution_id TEXT,invocation_id TEXT,business_operation_id TEXT,write_node_id TEXT,tool_id TEXT,idempotency_key TEXT,payload_hash TEXT,approval_request_id TEXT,write_intent_hash TEXT,record_hash TEXT)'))
        c.execute(text('CREATE TABLE ae_native_nsl_outcome(tenant_id TEXT,execution_id TEXT,invocation_id TEXT,requested_record_hash TEXT,record_hash TEXT,body BLOB,body_sha256 TEXT,persisted_at TIMESTAMP,PRIMARY KEY(tenant_id,execution_id,invocation_id))'))
    s=NativeControlledStateStore(sessionmaker(engine),tenant_id='tenant',execution_id='execution',business_operation_id='business',validate_checkpoint=lambda _:None,validate_outcome=lambda _:None,clock=lambda:datetime(2026,12,10,tzinfo=UTC))
    yield s,engine
    engine.dispose()

def checkpoint(**kw):return dict(execution_id='execution',business_operation_id='business',checkpoint_version=1,synthetic_unit_state='original')|kw

def test_checkpoint_conflict_claim_recovery_and_owner_contract(store):
    s,e=store;q=checkpoint();s.save_checkpoint(q);s.save_checkpoint(q)
    assert s.latest_checkpoint()==q and s.checkpoint(1,claim_id='first')==q
    with pytest.raises(NativeStateError,match='claim'):s.checkpoint(1,claim_id='second')
    with pytest.raises(NativeStateError,match='owner'):s.finish_claim(1,'second',consume=True)
    s.finish_claim(1,'first',consume=False);assert s.checkpoint(1,claim_id='second')==q
    s.finish_claim(1,'second',consume=True)
    with pytest.raises(NativeStateError):s.checkpoint(1,claim_id='third')
    with pytest.raises(NativeStateError,match='conflict'):s.save_checkpoint(checkpoint(synthetic_unit_state='changed'))
    with pytest.raises(NativeStateError,match='identity'):s.save_checkpoint(checkpoint(execution_id='other'))
    for version in (0,-1,2**63,True,'1'):
        for action in (lambda:s.save_checkpoint(checkpoint(checkpoint_version=version)),lambda:s.checkpoint(version),lambda:s.finish_claim(version,'x',consume=False)):
            with pytest.raises(NativeStateError):action()
    for claim in ('',3,'x'*257):
        with pytest.raises(NativeStateError):s.checkpoint(1,claim_id=claim)
    with pytest.raises(NativeStateError):s.finish_claim(1,'',consume=True)

def test_concurrent_claim_has_exactly_one_owner(store):
    s,_=store;s.save_checkpoint(checkpoint())
    def claim(owner):
        try:s.checkpoint(1,claim_id=owner);return 'CLAIMED'
        except NativeStateError:return 'REJECTED'
    with ThreadPoolExecutor(2)as pool:assert sorted(pool.map(claim,['a','b']))==['CLAIMED','REJECTED']

@pytest.mark.parametrize('tamper',['hash','business','decoded_execution','decoded_version'])
def test_storage_tampering_rolls_back_atomic_claim(store,tamper):
    s,e=store;s.save_checkpoint(checkpoint())
    with e.begin()as c:
        if tamper=='hash':c.execute(text("UPDATE ae_native_nsl_checkpoint SET body_sha256='bad'"))
        elif tamper=='business':c.execute(text("UPDATE ae_native_nsl_checkpoint SET business_operation_id='other'"))
        else:
            q=checkpoint(**({'execution_id':'other'}if tamper=='decoded_execution'else{'checkpoint_version':2}));raw=canonical(q)
            c.execute(text('UPDATE ae_native_nsl_checkpoint SET body=:raw,body_sha256=:digest'),dict(raw=raw,digest=hashlib.sha256(raw).hexdigest()))
    with pytest.raises(NativeStateError):s.checkpoint(1,claim_id='claim')
    with e.connect()as c:assert c.execute(text('SELECT claim_id FROM ae_native_nsl_checkpoint')).scalar_one()is None

def test_identity_limits_and_empty_store(store):
    s,e=store
    for value in ('','x'*129,None,True):
        with pytest.raises(NativeStateError):NativeControlledStateStore(s.sessions,tenant_id=value,execution_id='e',business_operation_id='b',validate_checkpoint=lambda _:None,validate_outcome=lambda _:None)
    with pytest.raises(NativeStateError,match='missing'):s.latest_checkpoint()
    with pytest.raises(NativeStateError):s.checkpoint(1)
    for value in (float('nan'),object(),{'x':'a'*8_388_608}):
        with pytest.raises(NativeStateError):canonical(value)
    cyclic=[];cyclic.append(cyclic)
    with pytest.raises(NativeStateError):canonical(cyclic)

def outcome():
    identity=dict(tenant_id='tenant',business_operation_id='business',invocation_id='call',node_id='node',tool_id='TEST.WRITE',idempotency_key='idempotency',payload_hash='sha256:'+'a'*64,approval_request_id='approval',write_intent_hash='sha256:'+'b'*64)
    return dict(identity=identity,requested_record_hash='sha256:'+'c'*64,commit_state='UNKNOWN_COMMIT_STATE',recorded_at='2026-12-10T00:00:00+00:00',reason_code='CONNECTION_LOST')

def record_hash(q):return 'sha256:'+hashlib.sha256(b'NSL-WRITE-OUTCOME-V1\0'+canonical({k:v for k,v in q.items()if k!='identity'}|q['identity'])).hexdigest()

def seed_requested(e,q):
    i=q['identity'];params=i|dict(nsl_execution_id='execution',write_node_id=i['node_id'],record_hash=q['requested_record_hash'])
    columns='tenant_id,nsl_execution_id,invocation_id,business_operation_id,write_node_id,tool_id,idempotency_key,payload_hash,approval_request_id,write_intent_hash,record_hash'
    with e.begin()as c:c.execute(text('INSERT INTO ae_nsl_write_evidence('+columns+')VALUES('+','.join(':'+x for x in columns.split(','))+')'),params)

def test_receipt_is_bound_to_exact_requested_record_and_is_immutable(store):
    s,e=store;q=outcome();h=record_hash(q)
    with pytest.raises(NativeStateError,match='requested_record'):s.record_outcome(q,h)
    seed_requested(e,q);receipt=s.record_outcome(q,h);assert s.record_outcome(q,h)==receipt and receipt['record_hash']==h
    changed=q|dict(reason_code='OTHER')
    with pytest.raises(NativeStateError,match='conflict'):s.record_outcome(changed,record_hash(changed))
    for field in ('tenant_id','business_operation_id','tool_id','node_id','idempotency_key','payload_hash','approval_request_id','write_intent_hash','invocation_id'):
        changed=q|dict(identity=q['identity']|{field:'other'})
        with pytest.raises(NativeStateError):s.record_outcome(changed,record_hash(changed))
    with pytest.raises(NativeStateError,match='record_hash'):s.record_outcome(q,'sha256:'+'d'*64)
    with e.begin()as c:c.execute(text("UPDATE ae_native_nsl_outcome SET body_sha256='changed'"))
    with pytest.raises(NativeStateError,match='conflict'):s.record_outcome(q,h)
