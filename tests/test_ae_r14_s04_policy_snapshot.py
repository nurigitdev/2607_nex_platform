from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC,datetime,timedelta
import threading
import pytest
from nsl.core import RiskLevel
from nsl.validation import WritePolicyRequest,PolicyDecision,PolicyEffect
from nex_nsl_policy_snapshot import SingleUsePolicySnapshot
from nex_nsl_protected_write_host import ProtectedWriteHostError

NOW=datetime(2026,12,10,8,tzinfo=UTC)

def models():
    q=WritePolicyRequest(tenant_id='R000',subject_id='requester',action='WRITE',tool_id='TEST.WRITE',risk_level=RiskLevel.R3,business_operation_id='business',write_node_id='write',write_intent_hash='sha256:'+'a'*64)
    p=PolicyDecision(decision_id='decision',policy_id='policy',policy_version='1',effect=PolicyEffect.ALLOW,tenant_id=q.tenant_id,subject_id=q.subject_id,action=q.action,tool_id=q.tool_id,risk_level=q.risk_level,business_operation_id=q.business_operation_id,write_node_id=q.write_node_id,write_intent_hash=q.write_intent_hash,evidence_ref='oa:current-revision',evaluated_at=NOW,expires_at=NOW+timedelta(seconds=2))
    return q,p

def snapshot(q,p,**kw):return SingleUsePolicySnapshot(request=q,decision=p,revision='revision',contract_hash='sha256:'+'b'*64,now=NOW,**kw)

def consume(s,q,p,**kw):return s.consume(request=q,current_revision=kw.pop('revision','revision'),current_contract_hash=kw.pop('contract','sha256:'+'b'*64),authorize=kw.pop('authorize',lambda _:p),now=kw.pop('now',NOW),**kw)

def test_original_timestamps_are_preserved_after_actual_current_revalidation():
    q,p=models();s=snapshot(q,p);new=replace(p,evaluated_at=NOW+timedelta(microseconds=1),expires_at=NOW+timedelta(seconds=3))
    result=consume(s,q,new,now=NOW+timedelta(seconds=1))
    assert result['evaluated_at']==p.evaluated_at.isoformat()and result['expires_at']==p.expires_at.isoformat()
    assert s.authorized and s.used
    with pytest.raises(ProtectedWriteHostError):consume(s,q,p)
    with pytest.raises(TypeError):s.decision['effect']='DENY'
    with pytest.raises(TypeError):s.request['subject_id']='other'

@pytest.mark.parametrize('field',['subject_id','tool_id','business_operation_id','write_node_id','write_intent_hash'])
def test_every_request_binding_is_checked_before_authority_call(field):
    q,p=models();s=snapshot(q,p);changed=replace(q,**{field:('sha256:'+'c'*64)if field=='write_intent_hash'else'other'})
    def forbidden(_):raise AssertionError('Rebound request must not query authority')
    with pytest.raises(ProtectedWriteHostError,match='binding'):consume(s,changed,p,authorize=forbidden)
    assert s.used and not s.authorized

@pytest.mark.parametrize('change',[dict(revision='other'),dict(contract='sha256:'+'c'*64)])
def test_revision_and_contract_cannot_drift(change):
    q,p=models();s=snapshot(q,p)
    with pytest.raises(ProtectedWriteHostError,match='binding'):consume(s,q,p,**change)

@pytest.mark.parametrize('field,value',[('policy_version','2'),('effect',PolicyEffect.DENY),('evidence_ref','other'),('decision_id','other')])
def test_fresh_policy_fact_drift_cannot_reuse_original_allow(field,value):
    q,p=models();s=snapshot(q,p)
    with pytest.raises(ProtectedWriteHostError,match='changed'):consume(s,q,replace(p,**{field:value}))
    assert not s.authorized

@pytest.mark.parametrize('offset,allowed',[(0,True),(1,True),(1_999_999,True),(2_000_000,False),(2_000_001,False)])
def test_zero_skew_ttl_boundary(offset,allowed):
    q,p=models();s=snapshot(q,p);clock=NOW+timedelta(microseconds=offset)
    if allowed:assert consume(s,q,p,now=clock)
    else:
        with pytest.raises(ProtectedWriteHostError,match='expired'):consume(s,q,p,now=clock)

@pytest.mark.parametrize('clock',[NOW-timedelta(microseconds=1),NOW+timedelta(seconds=2)])
def test_invalid_guard_evaluation_time_is_rejected(clock):
    q,p=models()
    with pytest.raises(ProtectedWriteHostError,match='time'):SingleUsePolicySnapshot(request=q,decision=p,revision='revision',contract_hash='hash',now=clock)

def test_approval_and_business_expiry_are_checked_at_real_return_time():
    q,p=models();s=snapshot(q,p,additional_expiries=[(NOW+timedelta(seconds=1)).isoformat(),None])
    with pytest.raises(ProtectedWriteHostError,match='expired'):consume(s,q,p,now=NOW+timedelta(seconds=1))
    assert not s.authorized

def test_current_authority_error_consumes_snapshot_without_authorizing():
    q,p=models();s=snapshot(q,p)
    def failed(_):raise ConnectionError('injected authority failure')
    with pytest.raises(ConnectionError):consume(s,q,p,authorize=failed)
    assert s.used and not s.authorized

def test_exactly_one_thread_can_consume_snapshot():
    q,p=models();s=snapshot(q,p);start=threading.Barrier(2);calls=[]
    def worker():
        start.wait()
        try:consume(s,q,p,authorize=lambda _:calls.append(1)or p);return 'ALLOWED'
        except ProtectedWriteHostError:return 'CONSUMED'
    with ThreadPoolExecutor(max_workers=2)as pool:outcomes=list(pool.map(lambda _:worker(),range(2)))
    assert sorted(outcomes)==['ALLOWED','CONSUMED']and calls==[1]


def test_selected_outbox_subscription_rejects_unbounded_or_empty_inventory():
    from nex_eos.outbox_publication import SqlAlchemyEosOutboxPublisher,EosOutboxPublicationError
    def unavailable():raise AssertionError('Bad subscriptions must not open storage')
    pub=SqlAlchemyEosOutboxPublisher(unavailable)
    for inventory in [(),[],['PROJECT_ENTITLEMENT_SNAPSHOT'],('X',)*17,(1,),(' ',)]:
        with pytest.raises(EosOutboxPublicationError):pub.publish_next(type('Transport',(),{'publish':lambda *_:None})(),event_types=inventory)
