"""Host binding units; these synthetic dependencies are not live acceptance."""
from copy import deepcopy
from datetime import UTC,datetime,timedelta
import json,threading
from pathlib import Path
from types import SimpleNamespace
import pytest
import nex_nsl_protected_write_ports as bridge
from nex_nsl_protected_write_host import ProtectedWriteHostError
from nsl.cli_config import load_tool_catalog_document

ROOT=Path(__file__).resolve().parents[1]
def fixture():return json.loads((ROOT/'native/nsl-protected-write-host/tests/fixture.json').read_bytes())['cases']
def rpc(method):return next(row for case in fixture()for row in case['rpc']if row['method']==method)
def ports():
    f=fixture()[0]['frame'];p=f['job']['principal'];auth=p|dict(active=True,revision_hash=p['auth_context_ref'].removeprefix('oa-revision:'))
    protected=rpc('approval.publish')['arguments'];cp=rpc('checkpoint.save')['arguments'];item=dict(state='APPROVED',business_operation_id=f['business_operation_id'],nsl_execution_id=f['job']['execution_id'],approval_work_item_id='unit-work')
    decision=dict(decided_by='unit-approver',decided_at=datetime.now(UTC).isoformat())
    calls=[]
    store=SimpleNamespace(checkpoint=lambda *_:cp,save_checkpoint=lambda _:None,finish_claim=lambda *a,**kw:calls.append(('claim',kw)))
    requests=SimpleNamespace(load_request=lambda **_:deepcopy(protected),persist=lambda _:dict(protected_request_ref='unit:protected-request'))
    repository=SimpleNamespace(get_by_source=lambda **_:item,get_decision=lambda **_:decision)
    result=bridge.NativeProtectedPorts(state=store,protected_requests=requests,wc_repository=repository,wc_service=SimpleNamespace(create_or_get=lambda _:None),policy=None,idempotency=None,requested=None,provider=None,verification=lambda v:v,current_authorization=SimpleNamespace(effective_authorization=lambda **kw:(auth|dict(subject_id='unit-approver')if kw['subject_id']=='unit-approver'else auth)),assert_environment=lambda:None,control_source=None,artifact_bindings=rpc('artifact.admit')['arguments'],tenant_id=p['tenant_id'],execution_id=f['job']['execution_id'],business_operation_id=f['business_operation_id'],subject_id=p['subject_id'],approver_id=decision['decided_by'],skill=None,catalog=load_tool_catalog_document(f['catalog']))
    result.approval_request_id=protected['approval_request_id'];result.version=1
    return result,auth,protected,item,decision

@pytest.mark.parametrize('method',['read','unknown'])
def test_unregistered_methods_are_rejected(method):
    p,*_=ports()
    with pytest.raises(ProtectedWriteHostError):p.dispatch(method,{},threading.Event())

def test_identity_principal_artifact_and_request_age_are_checked():
    p,auth,*_=ports();q=rpc('admit')['arguments'];q['request_timestamp']=datetime.now(UTC).isoformat()
    assert p.dispatch('admit',q,threading.Event())is None
    for key in ('tenant_id','execution_id','business_operation_id'):
        with pytest.raises(ProtectedWriteHostError):p._bound({key:'other'})
    for key,value in [('active',False),('tenant_id','other'),('subject_id','other')]:
        old=auth[key];auth[key]=value
        with pytest.raises(ProtectedWriteHostError):p._authority()
        auth[key]=old
    for mutation in [dict(extra=True),dict(principal=q['principal']|dict(scopes=[])),dict(principal=q['principal']|dict(roles=[])),dict(request_timestamp=(datetime.now(UTC)+timedelta(days=1)).isoformat()),dict(request_timestamp=(datetime.now(UTC)-timedelta(seconds=31)).isoformat())]:
        with pytest.raises(ProtectedWriteHostError):p.dispatch('admit',q|mutation,threading.Event())
    with pytest.raises(ProtectedWriteHostError):p.dispatch('artifact.admit',{},threading.Event())
    p.dispatch('checkpoint.release',dict(version=1,claim_id='unit'),threading.Event())
    with pytest.raises(TypeError):p.artifact_bindings['package_hash']='other'

def test_approval_lineage_proof_and_issuer_are_checked_before_mutation(monkeypatch):
    p,auth,protected,item,decision=ports();cp=rpc('checkpoint.save')['arguments'];p.state.checkpoint=lambda *_:cp|dict(execution_id='other')
    with pytest.raises(ProtectedWriteHostError):p._publish(protected)
    p.state.checkpoint=lambda *_:cp
    proof=p._proof();assert not p.dispatch('approval.verify',proof|dict(extra=True),threading.Event())
    # Both lexical UTC timestamp forms denote the same exact instant.
    proof['decided_at']=proof['decided_at'].replace('+00:00','Z');assert p.dispatch('approval.verify',proof,threading.Event())
    p._proof=lambda:proof|dict(expires_at=None);proof=dict(proof,expires_at=None)
    assert p.dispatch('approval.verify',proof,threading.Event())
    auth['scopes']=[];assert not p.dispatch('approval.verify',proof,threading.Event())
    p,*rest=ports();item=rest[2];decision=rest[3]
    for key,value in [('state','PENDING'),('business_operation_id','other'),('nsl_execution_id','other')]:
        old=item[key];item[key]=value
        with pytest.raises(ProtectedWriteHostError):p._proof()
        item[key]=old
    p.wc_repository.get_by_source=lambda **_:None
    with pytest.raises(ProtectedWriteHostError):p._proof()
    p.wc_repository.get_by_source=lambda **_:item;p.wc_repository.get_decision=lambda **_:None
    with pytest.raises(ProtectedWriteHostError):p._proof()
    decision['decided_by']='foreign';p.wc_repository.get_decision=lambda **_:decision
    with pytest.raises(ProtectedWriteHostError):p._proof()
    p.version=None;p.state.latest_checkpoint=lambda:{}
    monkeypatch.setattr(bridge,'ExecutionCheckpoint',SimpleNamespace(from_bytes=lambda _:SimpleNamespace(state_payload=b'{"checkpoint":{"approval_request_ids_by_write_node":{}}}')))
    with pytest.raises(ProtectedWriteHostError,match='approval_request_ids'):p._resume()

def test_contract_payload_approval_binding_and_dispatch_once():
    p,auth,protected,*_=ports();v=rpc('write.execute')['arguments'];cancel=threading.Event()
    for key in ('execution_id','business_operation_id','tool_id','write_node_id','approval_id','payload_hash','write_intent_hash'):
        old=protected[key];protected[key]='other'
        with pytest.raises(ProtectedWriteHostError):p.dispatch('write.execute',v,cancel)
        protected[key]=old
    for scopes in [[],[x for x in auth['scopes']if x!='nsl:skill:execute']]:
        original=auth['scopes'];auth['scopes']=scopes
        with pytest.raises(ProtectedWriteHostError,match='contract'):p.dispatch('write.execute',v,cancel)
        auth['scopes']=original
    changed=deepcopy(v);changed['arguments']['currency']['value']='USD'
    from nsl.write_execution import WriteExecutionError
    with pytest.raises(WriteExecutionError):p.dispatch('write.execute',changed,cancel)
    original=protected['skill_semantic_hash'];protected['skill_semantic_hash']='sha256:'+'f'*64
    with pytest.raises(ProtectedWriteHostError,match='payload'):p.dispatch('write.execute',v,cancel)
    protected['skill_semantic_hash']=original
    p.dispatched=True;p.policy_snapshot=SimpleNamespace(require_current=lambda:None,authorized=True)
    with pytest.raises(ProtectedWriteHostError,match='consumed'):p.dispatch('write.execute',v,cancel)
    p.dispatched=False;p.policy_snapshot.authorized=False
    with pytest.raises(ProtectedWriteHostError,match='consumed'):p.dispatch('write.execute',v,cancel)

def test_current_scope_is_required_before_approval_prepare_and_verification_read():
    p,auth,*_=ports();prepare=rpc('prepare')['arguments'];verify=rpc('verify')['arguments'];auth['scopes']=[]
    for method,q in [('prepare',prepare),('verify',verify)]:
        with pytest.raises(ProtectedWriteHostError,match='scope'):p.dispatch(method,q,threading.Event())
    p,auth,*_=ports();verify['verification_tool_id']='FINANCE.CREATE_VOUCHER_DRAFT'
    with pytest.raises(ProtectedWriteHostError,match='scope'):p.dispatch('verify',verify,threading.Event())


def test_complete_scripted_port_units_do_not_claim_live_authority(monkeypatch):
    """Portable adapter units; real OA/WC/EOS/PostgreSQL are tested separately."""
    import nex_nsl_policy_snapshot as snapshots
    from nsl.core import RiskLevel
    from nsl.validation import PolicyDecision,PolicyEffect
    from nsl.idempotency import IdempotencyDisposition,IdempotencyReservation,IdempotencyEvidenceRecord
    from nsl.write_execution import WriteCommitted,WriteResultEnvelope,WriteOutcomeIdentity,WriteRequestedReceipt
    p,auth,protected,item,unit_decision=ports();cancel=threading.Event()
    policy=rpc('policy')['result'];clock=bridge.instant(policy['evaluated_at'])+timedelta(microseconds=1)
    unit_decision['decided_at']=(clock-timedelta(microseconds=1)).isoformat()
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):return clock
    monkeypatch.setattr(bridge,'datetime',Clock);monkeypatch.setattr(snapshots,'datetime',Clock)
    decision=dict(policy);decision['effect']=PolicyEffect(decision['effect']);decision['risk_level']=RiskLevel(decision['risk_level'])
    for k in ('evaluated_at','expires_at'):decision[k]=bridge.instant(decision[k])
    p.policy=SimpleNamespace(authorize_write=lambda _:PolicyDecision(**decision))
    p.protected_requests.persist=lambda q:dict(protected_request_ref='unit:protected-request',approval_request_hash=bridge.digest(bridge.canonical(bridge.wire(q))))
    p.control_source=lambda **_:deepcopy(rpc('resume')['result']['controls'])
    cp=rpc('checkpoint.save')['arguments'];p.state.checkpoint=lambda *_,**kw:cp;p.state.latest_checkpoint=lambda:cp
    p.state.record_outcome=lambda *_:rpc('write.outcome')['result']
    q=rpc('admit')['arguments'];q['request_timestamp']=clock.isoformat();assert p.dispatch('admit',q,cancel)is None
    for method in ('artifact.admit','prepare','checkpoint.save','approval.publish'):
        p.dispatch(method,deepcopy(rpc(method)['arguments']),cancel)
    p.version=None;p.approval_request_id='discard-transient-unit-id'
    resumed=p.dispatch('resume',None,cancel);assert resumed['checkpoint_version']==cp['checkpoint_version']
    proof=p._proof();assert p.dispatch('approval.verify',proof,cancel)
    p.dispatch('checkpoint.claim',dict(version=cp['checkpoint_version'],claim_id='unit'),cancel)
    p.dispatch('checkpoint.consume',dict(version=cp['checkpoint_version'],claim_id='unit'),cancel)
    assert p.dispatch('policy',rpc('policy')['arguments'],cancel)==policy
    async def reserve(q):
        assert isinstance(q,IdempotencyEvidenceRecord)
        return IdempotencyReservation(IdempotencyDisposition.CREATED,q)
    async def requested(q):
        return WriteRequestedReceipt(q.record_hash,'unit:requested',q.requested_at,True)
    async def execute(q):
        result=rpc('write.execute')['result']
        return WriteCommitted(WriteResultEnvelope(WriteOutcomeIdentity.from_request(q),bridge.envelope(result['value']),result['business_reference'],result['provider_transaction_id'],bridge.instant(result['committed_at']),tuple(result['evidence_refs'])))
    p.idempotency=SimpleNamespace(reserve=reserve);p.requested=SimpleNamespace(record_requested=requested);p.provider=SimpleNamespace(execute=execute)
    for method in ('idempotency.reserve','write.requested','write.execute','write.outcome','verify'):
        value=deepcopy(rpc(method)['arguments']);assert p.dispatch(method,value,cancel)is not None
    bridge.validate_checkpoint(cp);bridge.validate_outcome(rpc('write.outcome')['arguments']['record'])
