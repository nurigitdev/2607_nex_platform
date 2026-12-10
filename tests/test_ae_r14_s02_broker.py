from copy import deepcopy
import socket
import struct
import threading
import time

import pytest
from nsl.cli_config import load_tool_catalog_document
from nsl.security import StaticAuthorizer
from nex_ae_api.nsl_read_backends import build_v01_skill_execution_job
from nex_nsl_read_host import ReadBroker, ReadShadowError
import nex_nsl_read_transport as t
from r14_read_shadow_support import fixture


def setup(handler=lambda args:7, **kwargs):
    case=fixture()
    job=build_v01_skill_execution_job(**{k:case[k]for k in ('request','context_projection','artifact')})
    catalog=load_tool_catalog_document(case['catalog_document']);contract=catalog.get('TEST.READ','1.0.0')
    broker=ReadBroker(job,catalog,{'TEST.READ':handler},context_projection_hash=case['context_projection']['projection_hash'],
        allowed_reads={'read0001':('TEST.READ','1.0.0',contract.contract_hash)},**kwargs)
    decision=StaticAuthorizer().authorize(broker.principal,'tool:TEST.READ:execute',frozenset(['read']))
    data=dict(format='NEX-NSL-PLATFORM-READ-REQUEST',schema_version='1.0',session_nonce=broker.nonce,job_hash=broker.job_hash,
        context_projection_hash=broker.context_projection_hash,execution_id=job['execution_id'],invocation_id='inv0001',node_id='read0001',
        tool_id='TEST.READ',tool_version='1.0.0',contract_hash=contract.contract_hash,authorization_decision_ref=decision.decision_id,
        principal=job['principal'],arguments=dict(x=1))
    return broker,data


@pytest.mark.parametrize('field,value',[
 ('format','bad'),('schema_version','2.0'),('session_nonce','bad'),('session_nonce',None),('job_hash','other'),
 ('context_projection_hash','other'),('execution_id','other'),('invocation_id',''),('invocation_id',1),
 ('node_id','other'),('node_id',{}),('tool_id','WRITE.TOOL'),('tool_version','9.9.9'),('contract_hash','other'),
 ('authorization_decision_ref','other'),('arguments',{'x':True}),('arguments',{}),('arguments',{'x':1,'extra':2}),
 ('principal',dict(tenant_id='other')),('extra','unknown')])
def test_bad_frames_are_sticky_and_never_invoke_or_publish(field,value):
    called=[];broker,data=setup(lambda args:called.append(args));original=deepcopy(data);data[field]=value
    with pytest.raises(ReadShadowError,match=r'\$\.broker.request'):broker.invoke(data,'shadow')
    with pytest.raises(ReadShadowError):broker.invoke(original,'shadow')
    assert broker.failed and not called and not broker.events['shadow']


def test_duplicate_and_per_side_call_caps_are_not_retries():
    broker,data=setup(max_calls=2)
    assert broker.invoke(data,'primary')['value']==7
    data['invocation_id']='inv0002';assert broker.invoke(data,'primary')['value']==7
    data['invocation_id']='inv0003'
    with pytest.raises(ReadShadowError):broker.invoke(data,'primary')
    assert len(broker.events['primary'])==2
    broker,data=setup();broker.invoke(data,'shadow')
    with pytest.raises(ReadShadowError):broker.invoke(data,'shadow')
    assert len(broker.events['shadow'])==1


@pytest.mark.parametrize('limit',[0,-1,True,10_001])
def test_invalid_call_cap_rejects(limit):
    with pytest.raises(ReadShadowError):setup(max_calls=limit)


@pytest.mark.parametrize('limit',[1,9_999,10_000])
def test_valid_call_cap_boundaries(limit):
    broker,data=setup(max_calls=limit);assert broker.invoke(data,'primary')['value']==7


def test_invalid_provider_values_and_private_exception_messages_are_not_recorded():
    broker,data=setup(lambda _:False)
    result=broker.invoke(data,'primary')
    assert result['error']==dict(code='OUTPUT_CONTRACT_VIOLATION')
    assert result['value'] is None and not broker.failed
    def provider(_):raise RuntimeError('Bearer SYNTHETIC_PRIVATE_INFORMATION')
    broker,data=setup(provider);response=broker.invoke(data,'shadow')
    assert response['error']==dict(code='PLATFORM_READ_PROVIDER_ERROR')
    assert 'SYNTHETIC_PRIVATE_INFORMATION'not in str(broker.events)


@pytest.mark.parametrize('raw',[b'',b'{}',b'{}\n',b'\xff',b'1.5'])
def test_socket_rejects_incomplete_or_invalid_frames_without_a_provider_call(raw):
    called=[];broker,_=setup(lambda args:called.append(args));address=broker.start();host,port=address.split(':')
    try:
        with socket.create_connection((host,int(port)),timeout=2)as connection:
            connection.sendall(struct.pack('!I',len(raw))+raw);connection.shutdown(socket.SHUT_WR)
            assert connection.recv(1)==b''
    finally:assert broker.close()
    assert broker.failed and not called


def test_socket_size_above_budget_and_close_block_new_execution():
    broker,data=setup();host,port=broker.start().split(':')
    with socket.create_connection((host,int(port)),timeout=2)as connection:
        connection.sendall(struct.pack('!I',t.MAX_BYTES+1));assert connection.recv(1)==b''
    assert broker.close()
    with pytest.raises(ReadShadowError):broker.invoke(data,'primary')


def test_socket_metadata_validation_is_not_an_authority_source():
    called=[];broker,data=setup(lambda args:called.append(args));data['principal']['scopes'].append('write:all')
    host,port=broker.start().split(':')
    try:
        raw=t.canonical(data)
        with socket.create_connection((host,int(port)),timeout=2)as connection:
            connection.sendall(struct.pack('!I',len(raw))+raw);assert connection.recv(1)==b''
    finally:assert broker.close()
    assert not called


def test_cleanup_failure_is_preserved_when_an_incomplete_peer_does_not_finish():
    broker,_=setup();host,port=broker.start().split(':')
    connection=socket.create_connection((host,int(port)),timeout=2)
    end=time.monotonic()+2
    while broker.active==0:
        assert time.monotonic()<end;time.sleep(0.001)
    assert not broker.close(timeout=0.001)
    connection.close()
    end=time.monotonic()+2
    while broker.active:
        assert time.monotonic()<end;time.sleep(0.001)
    assert broker.close()


def test_authorization_denied_before_provider_even_if_caller_supplies_decision(monkeypatch):
    from nsl.security import StaticAuthorizer
    from dataclasses import replace
    broker,data=setup()
    # A catalog contract with a changed capability/hash must be rejected, even
    # if a compromised resolver returns it for the same tool/version.
    original=broker.catalog.resolve
    contract=original(data['tool_id'],data['tool_version'])
    class Wrong:
        capability='WRITE';contract_hash=contract.contract_hash
    monkeypatch.setattr(type(broker.catalog),'resolve',lambda *args:Wrong())
    with pytest.raises(ReadShadowError):broker.invoke(data,'shadow')


def test_inflight_admission_race_is_rechecked_under_lock():
    broker,data=setup()
    class ClosingCondition:
        def __enter__(self):broker.closed=True
        def __exit__(self,*args):pass
    broker.condition=ClosingCondition()
    with pytest.raises(ReadShadowError):broker.invoke(data,'shadow')
    assert not broker.events['shadow']


def test_result_byte_budget_is_enforced_before_publication(monkeypatch):
    broker,data=setup()
    # Contract validation still runs; reduce only the transport budget to expose
    # the exact inclusive 1-byte / over-budget 2-byte boundary.
    import nex_nsl_read_host as m
    monkeypatch.setattr(m,'MAX_BYTES',1)
    assert broker.invoke(data,'primary')['error'] is None
    broker,data=setup(lambda _:77)
    assert broker.invoke(data,'primary')['error']==dict(code='PLATFORM_READ_RESULT_LIMIT')


@pytest.mark.parametrize('side',['primary','shadow'])
def test_credential_bearing_provider_error_code_is_rejected_before_event_storage(side):
    from nsl.tools import ToolExecutionError
    from nsl.data_protection import ensure_no_credential_material,CredentialMaterialError
    code='eyJSYNTHETIC_ONLY.TEST_PAYLOAD.NOT_A_REAL_SIGNATURE'
    with pytest.raises(CredentialMaterialError):ensure_no_credential_material(code,'test')
    def provider(_):raise ToolExecutionError(code,'Synthetic detail')
    broker,data=setup(provider)
    with pytest.raises(ReadShadowError)as caught:broker.invoke(data,side)
    assert caught.value.path=='$.broker.error.code'
    assert not hasattr(caught.value,'diagnostic_code')
    assert code not in str(caught.value)
    assert broker.failed and broker.error_path=='$.broker.error.code'
    assert not broker.events[side]
    assert broker.used[side]==1
    with pytest.raises(ReadShadowError):broker.invoke(data,side)
    assert broker.used[side]==1
