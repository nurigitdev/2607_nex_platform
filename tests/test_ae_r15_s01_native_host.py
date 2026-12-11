"""Original R14 RPC inputs are unit evidence; native emits real Results here."""
import os,asyncio,json
from copy import deepcopy
from pathlib import Path
import pytest
from nex_nsl_primary_host import execute_primary,digest,NativePrimaryError
from nex_nsl_primary_validation import validate_execution,validate_progress,validate_snapshot

ROOT=Path(__file__).resolve().parents[1]
BINARY=Path(os.environ.get('NEX_R15_PRIMARY_HOST',ROOT/('native/nsl-dev-test-primary-host/target/debug/nex-nsl-dev-test-primary-host'+('.exe'if os.name=='nt'else''))))

@pytest.mark.parametrize('index',[0,1])
def test_actual_native_result_progress_and_audit_from_frozen_controlled_runtime(index):
    case=json.loads((ROOT/'native/nsl-protected-write-host/tests/fixture.json').read_bytes())['cases'][index]
    frame=deepcopy(case['frame']);frame['format']='NEX-NSL-DEV-TEST-PRIMARY-INPUT';job=frame['job']
    binding={k:job[k]for k in ('execution_id','skill_id','skill_version')};binding.update(semantic_hash=job['expected_semantic_hash'],tenant_id=job['principal']['tenant_id'])
    rows=deepcopy(case['rpc']);progress=[];stored=[];snapshots=[]
    def dispatch(method,args,cancel):
        if method=='progress':progress.append(validate_progress(args,binding));return None
        if method=='snapshot.job':snapshots.append(validate_snapshot(args,binding));return dict(value_hash=args['value_hash'],durable=True,durable_ref='unit-snapshot')
        if method=='result.store':stored.append(validate_execution(args,binding));return dict(result_hash=digest(json.dumps(args,sort_keys=True,separators=(',',':')).encode()),durable=True,durable_ref='unit-result')
        row=rows.pop(0);assert (row['method'],row['arguments'])==(method,args)
        return row['result']
    out=asyncio.run(execute_primary(environment='test',document=frame,executable=BINARY,expected_binary_sha256=digest(BINARY.read_bytes()),dispatch=dispatch))
    assert out['transport']=='OK'and out['result']['status']=='EXECUTED',out
    execution=out['result']['execution'];assert stored==[execution]and not rows
    runtime=execution['result_envelope']['runtime_result']
    assert runtime['execution_id']==job['execution_id']and runtime['semantic_hash']==job['expected_semantic_hash']
    assert runtime['status']==('WAITING_FOR_APPROVAL'if frame['action']=='SUSPEND'else'COMPLETED')
    assert [e['state']for e in progress]==(['STARTED','SKILL_RESOLVED','RUNNING']if frame['action']=='SUSPEND'else['COMPLETED'])
    assert len(snapshots)==int(frame['action']=='SUSPEND')and len(execution['audit_events'])==1

@pytest.mark.parametrize('environment',['production','staging_live','',None,True])
def test_non_dev_test_profile_rejects_before_host_or_ports(environment):
    with pytest.raises(NativePrimaryError):asyncio.run(execute_primary(environment=environment,document={},executable=Path('missing'),expected_binary_sha256='invalid',dispatch=lambda *_:pytest.fail('port called')))

def test_local_mock_cannot_acquire_live_write_mode():
    with pytest.raises(NativePrimaryError):asyncio.run(execute_primary(environment='local_mock',document={'action':'RESUME'},executable=Path('missing'),expected_binary_sha256='invalid',dispatch=lambda *_:pytest.fail('port called')))
