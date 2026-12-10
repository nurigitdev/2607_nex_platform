"""Subscription isolation and existing acknowledgment failure boundaries."""
from types import SimpleNamespace
import pytest
from nex_eos import EosOutboxPublicationError
from nex_eos.outbox_publication import (
    EosOutboxEvent,_record_attempt,_record_project_agent_sync,
    _record_project_authorization_sync,_record_project_authorization_failure,
    _project_entitlement_identity,_project_version,_project_state,
    PROJECT_LIFECYCLE_EVENT_TYPE,PROJECT_ENTITLEMENT_EVENT_TYPE,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from test_nex_eos_p8_s80_outbox_publication import _stack,_seed,_outbox,_IdempotentSink,NOW,OUTBOX_ID,EVENT_ID,OPERATION_ID

@pytest.mark.parametrize('count',[1,15,16])
def test_selected_subscription_keeps_other_events_pending_and_publishes_once(count):
    engine,sessions,coordinator,publisher=_stack();assert _seed(coordinator)==1
    try:
        assert publisher.publish_next(_IdempotentSink(),event_types=tuple('UNRELATED_'+str(i)for i in range(count)))is None
        assert _outbox(sessions)['attempt_count']==0
        inventory=('VOUCHER_DRAFT_CREATED',)+tuple('UNRELATED_'+str(i)for i in range(count-1))
        sink=_IdempotentSink();result=publisher.publish_next(sink,event_types=inventory)
        assert result.delivery_state=='PUBLISHED'and sink.attempts==1
        assert publisher.publish_next(sink,event_types=inventory)is None
    finally:engine.dispose()

@pytest.mark.parametrize('retryable',[False,True])
def test_typed_transport_failure_records_one_pending_attempt(retryable):
    engine,sessions,coordinator,publisher=_stack();_seed(coordinator)
    class Sink:
        def publish(self,event):raise EosOutboxPublicationError('UNIT_DEPENDENCY','Unit dependency failure',retryable=retryable)
    try:
        result=publisher.publish_next(Sink(),event_types=('VOUCHER_DRAFT_CREATED',))
        assert result.delivery_state=='PENDING'and result.retry_required is retryable and result.error_code=='UNIT_DEPENDENCY'
        assert _outbox(sessions)['attempt_count']==1 and _outbox(sessions)['published_at']is None
    finally:engine.dispose()

class Session:
    def __init__(self,count=1):self.count=count;self.parameters=[]
    def execute(self,statement):
        self.parameters.append(statement.compile().params);return SimpleNamespace(rowcount=self.count)

def event(kind,**payload):
    return EosOutboxEvent(OUTBOX_ID,'tenant-s80',EVENT_ID,OPERATION_ID,kind,payload,semantic_sha256_hash_ref(payload))

def test_existing_claim_and_lifecycle_acknowledgments_require_exact_version():
    item=event(PROJECT_LIFECYCLE_EVENT_TYPE,project_id=OPERATION_ID,project_version=1,current_state='ACTIVE')
    session=Session();_record_project_agent_sync(session,item)
    values=list(session.parameters[0].values())
    assert all(value in values for value in ('tenant-s80',OPERATION_ID,1,'ACTIVE','PENDING','IN_SYNC'))
    with pytest.raises(EosOutboxPublicationError,match='state changed'):_record_project_agent_sync(Session(0),item)
    with pytest.raises(EosOutboxPublicationError,match='claim changed'):_record_attempt(Session(0),item,attempt_count=1,attempted_at=NOW,published_at=None)
    for payload in ({},dict(project_id=OPERATION_ID),dict(project_id='bad'),dict(project_id=OPERATION_ID,project_version=0),dict(project_id=OPERATION_ID,project_version=1,current_state='bad')):
        with pytest.raises(EosOutboxPublicationError):_record_project_agent_sync(Session(),event(PROJECT_LIFECYCLE_EVENT_TYPE,**payload))

def test_entitlement_conflict_failure_and_malformed_payloads():
    item=event(PROJECT_ENTITLEMENT_EVENT_TYPE,project_id=OPERATION_ID,source_version=1)
    session=Session();_record_project_authorization_sync(session,item);_record_project_authorization_failure(session,item)
    assert session.parameters and all('tenant-s80'in p.values()and OPERATION_ID in p.values()for p in session.parameters)
    with pytest.raises(EosOutboxPublicationError,match='state changed'):_record_project_authorization_sync(Session(0),item)
    for payload in ({},dict(project_id='bad'),dict(project_id=OPERATION_ID,source_version=True)):
        with pytest.raises(EosOutboxPublicationError):_project_entitlement_identity(event(PROJECT_ENTITLEMENT_EVENT_TYPE,**payload))
    for value in (0,-1,True,'1'):
        with pytest.raises(EosOutboxPublicationError):_project_version(value)
    assert _project_version(1)==1
    for value in ('ACTIVE','INACTIVE','CLOSING','CLOSED'):assert _project_state(value)==value
    with pytest.raises(EosOutboxPublicationError):_project_state('UNKNOWN')
