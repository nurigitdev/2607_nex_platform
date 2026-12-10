"""Cross-platform executable protocol units; no operational authority/provider."""
import asyncio,json,os
from copy import deepcopy
from pathlib import Path
from nex_nsl_protected_write_host import execute_protected_write,digest
from r14_protected_write_support import BINARY

def test_native_binary_replays_only_synthetic_rpc_units():
    cases=json.loads((Path(__file__).resolve().parents[1]/'native/nsl-protected-write-host/tests/fixture.json').read_bytes())['cases']
    binary=Path(os.environ.get('NEX_R14_PROTECTED_HOST',BINARY));expected=os.environ.get('NEX_R14_PROTECTED_HOST_SHA256',digest(binary.read_bytes()))
    for case in cases:
        rows=deepcopy(case['rpc']);calls=[]
        def dispatch(method,args,cancel):
            row=rows.pop(0);assert row['method']==method and row['arguments']==args
            calls.append(method);return row['result']
        result=asyncio.run(execute_protected_write(document=case['frame'],executable=binary,expected_binary_sha256=expected,dispatch=dispatch))
        assert result['transport']=='OK'and result['result']['status']=='OBSERVED'and not rows,result
        if case['frame']['action']=='RESUME':assert result['result']['view']['failure_path']is None
        assert result['automatic_write_retries']==0
