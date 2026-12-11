import asyncio,json,os,socket,struct,threading
from pathlib import Path
from types import SimpleNamespace
import pytest
import nex_nsl_primary_host as host
from nex_nsl_read_transport import canonical,strict_json,MAX_BYTES

HASH=host.digest(b'input')
def packet(address,**kw):return dict(method='policy',arguments={},input_hash=HASH,session_nonce=address['session_nonce'],sequence=0)|kw
def connect(address):return socket.create_connection(tuple([address['broker_address'].split(':')[0],int(address['broker_address'].split(':')[1])]),timeout=2)
def exchange(address,q,*,signal=None,header=None):
    raw=canonical(q)
    with connect(address)as s:
        s.sendall(struct.pack('!I',len(raw)if header is None else header)+raw)
        if signal is not None:s.sendall(signal)
        data=s.recv(4)
        if not data:return None
        size=struct.unpack('!I',data)[0];return strict_json(host.exact_read(s,size))

def test_rpc_binding_cancellation_and_response_hash():
    called=[]
    def dispatch(m,q,cancel):
        assert cancel.wait(1);called.append(m);return dict(ok=True)
    with host.broker(dispatch,input_hash=HASH)as address:
        q=packet(address);reply=exchange(address,q,signal=b'\1');assert reply==dict(request_hash=host.digest(canonical(q)),result=dict(ok=True),error=None)
        assert exchange(address,q)is None
    assert called==['policy']

@pytest.mark.parametrize('mutation',[dict(sequence=-1),dict(sequence=10000),dict(sequence=True),dict(session_nonce='bad'),dict(session_nonce=1),dict(input_hash='bad'),dict(method='arbitrary'),dict(extra=True)])
def test_invalid_frame_is_sticky_and_never_dispatches(mutation):
    calls=[]
    with host.broker(lambda *args:calls.append(args),input_hash=HASH)as address:
        assert exchange(address,packet(address,**mutation))is None
        assert exchange(address,packet(address,sequence=1))is None
    assert not calls

@pytest.mark.parametrize('size',[0,MAX_BYTES+1,2**32-1])
def test_frame_size_rejected_before_allocation(size):
    with host.broker(lambda *_:pytest.fail('must not dispatch'),input_hash=HASH)as address:
        assert exchange(address,{},header=size)is None

@pytest.mark.parametrize('kind,expected',[('cancelled','PROVIDER_CANCELLED'),('timeout','PROVIDER_TIMEOUT'),('connection_lost','PROVIDER_CONNECTION_LOST'),('exception','PROVIDER_EXCEPTION'),('other','DEPENDENCY'),('secret','DEPENDENCY'),('async',None),('oversize',None)])
def test_safe_dependency_responses_and_async_cleanup(kind,expected):
    async def completed():return 'completed'
    def dispatch(*_):
        if kind=='async':return completed()
        if kind=='secret':return {'access_token':'Bearer protected-test-credential'}
        if kind=='oversize':return 'x'*MAX_BYTES
        raise host.NativePrimaryError('$.provider.'+kind)
    with host.broker(dispatch,input_hash=HASH)as address:
        result=exchange(address,packet(address))
        if kind=='oversize':assert result is None
        else:assert result['error']==expected
    with pytest.raises(host.NativePrimaryError):
        with host.broker(lambda *_:None,input_hash=HASH):raise host.NativePrimaryError('$.frozen')

def test_short_read_and_cancel_on_disconnect():
    a,b=socket.socketpair();a.close()
    with b,pytest.raises(host.NativePrimaryError):host.exact_read(b,1)
    cleaned=threading.Event()
    def dispatch(_,__,cancel):assert cancel.wait(1);cleaned.set()
    with host.broker(dispatch,input_hash=HASH)as address:
        q=packet(address);raw=canonical(q)
        with connect(address)as s:s.sendall(struct.pack('!I',len(raw))+raw);s.shutdown(socket.SHUT_WR);assert cleaned.wait(1)
    assert cleaned.is_set()

@pytest.mark.parametrize('signal',[b'\2',b''])
def test_unexpected_or_empty_signal_cannot_trigger_another_dispatch(signal):
    def dispatch(_,__,cancel):assert cancel.wait(1)
    with host.broker(dispatch,input_hash=HASH)as address:
        if signal:assert exchange(address,packet(address),signal=signal)['error']is None
        else:
            with connect(address)as s:s.sendall(b'\0\0')

@pytest.mark.parametrize('kind',['RECEIVED','TIMED_OUT','INVALID','cleanup_failed','bad_result','bad_status','credential','exception'])
def test_child_deadline_result_validation_and_private_profile_cleanup(tmp_path,monkeypatch,kind):
    binary=tmp_path/'host';binary.write_bytes(b'unit executable');profiles=[]
    async def run(argv,raw,timeout):
        p=Path(argv[2]);profiles.append(p);data=strict_json(p.read_bytes())
        assert data['mode']=='DEV_TEST_RUST_PRIMARY'and data['input_hash']==host.digest(raw)
        assert timeout==.1
        if kind=='exception':raise host.NativePrimaryError('$.child')
        result=dict(status='EXECUTED',execution={},path=None)
        if kind=='bad_result':result['extra']=True
        if kind=='bad_status':result['status']='PASS'
        if kind=='credential':result['view']={'access_token':'Bearer protected-test-credential'}
        return SimpleNamespace(kind=kind if kind in ('TIMED_OUT','INVALID')else'RECEIVED',result=canonical(result),cleanup_failed=kind=='cleanup_failed')
    monkeypatch.setattr(host,'run_child',run)
    call=lambda:asyncio.run(host.execute_primary(environment="test",document={},executable=binary,expected_binary_sha256=host.digest(binary.read_bytes()),dispatch=lambda *_:None,timeout_seconds=.1))
    if kind in ('bad_result','bad_status','credential','exception'):
        with pytest.raises(Exception):call()
    else:
        r=call();assert r['automatic_write_retries']==0
        if kind in ('TIMED_OUT','INVALID'):assert r['result']is None and r['transport']==kind
        else:assert r['transport']=='OK'and r['cleanup_failed']==(kind=='cleanup_failed')
    assert profiles and all(not p.exists()for p in profiles)
    with pytest.raises(host.NativePrimaryError):asyncio.run(host.execute_primary(environment="test",document={},executable=binary,expected_binary_sha256=HASH,dispatch=lambda *_:None))
    with pytest.raises(host.NativePrimaryError):asyncio.run(host.execute_primary(environment="test",document={},executable=tmp_path,expected_binary_sha256=HASH,dispatch=lambda *_:None))

def test_binary_link_and_input_size_are_checked_before_start(tmp_path):
    executable=tmp_path/'host';executable.write_bytes(b'x')
    if os.name!='nt':
        link=tmp_path/'link';link.symlink_to(executable)
        with pytest.raises(host.NativePrimaryError):asyncio.run(host.execute_primary(environment="test",document={},executable=link,expected_binary_sha256=host.digest(b'x'),dispatch=lambda *_:None))
    with pytest.raises(host.NativePrimaryError):asyncio.run(host.execute_primary(environment="test",document={'x':'a'*MAX_BYTES},executable=executable,expected_binary_sha256=host.digest(b'x'),dispatch=lambda *_:None))
