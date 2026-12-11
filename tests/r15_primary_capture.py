"""Explicit synthetic fixture capture; no profile nonce, keys or DB URL retained."""
import json,os
from pathlib import Path
from copy import deepcopy
from nsl.data_protection import ensure_no_credential_material
from nex_nsl_read_transport import canonical


def capture(module,assembly,monkeypatch):
    original=module.execute_primary
    async def record(**kw):
        rows=[];delegate=kw['dispatch']
        def dispatch(method,args,cancel):
            result=delegate(method,args,cancel)
            # These selected synthetic success ports are synchronous.
            row=dict(method=method,arguments=deepcopy(args),result=deepcopy(result));rows.append(row)
            return result
        out=await original(**(kw|dict(dispatch=dispatch)))
        if os.environ.get('NEX_R15_CAPTURE_FIXTURES')=='1':
            value=dict(format='NEX-R15-S01-SYNTHETIC-PROTOCOL',schema_version='1.0',source=assembly.case['source'],catalog=assembly.case['frame']['catalog'],nso_hex=assembly.case['compiled'].nso_bytes.hex(),semantic_hash=assembly.case['compiled'].semantic_hash,frame=kw['document'],rpc=rows,result=out['result'])
            ensure_no_credential_material(value,'synthetic_protocol')
            path=Path(__file__).parent/'data/r15-s01-primary';path.mkdir(parents=True,exist_ok=True)
            name=kw['document']['action'].lower()+'-'+assembly.case.get('language','0.2')+'.json'
            (path/name).write_bytes(canonical(value)+b'\n')
        return out
    monkeypatch.setattr(module,'execute_primary',record)
