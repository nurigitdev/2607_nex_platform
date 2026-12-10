"""Collect fresh synthetic observations from the unchanged 28a949e source.

No native execution, production provider or live evidence store is used here.
The output is test evidence, never an operational approval/trust receipt.
"""
from pathlib import Path
import asyncio,hashlib,json,sys,tomllib
root=Path(__file__).resolve().parents[2];oracle=Path(sys.argv[1]).resolve()
config=tomllib.loads((root/'pyproject.toml').read_text())['tool']['pytest']['ini_options']
sys.path[:0]=[str(oracle),*[str(root/p)for p in config['pythonpath']],str(root/'tests')]
import nsl
assert Path(nsl.__file__).resolve().is_relative_to(oracle)
from r14_write_shadow_support import fixture,primary,PrimaryPorts
from nsl.idempotency import IdempotencyDisposition
from nsl.validation import PolicyEffect
from nex_nsl_write_observation import PrimaryWriteRecorder,wire,digest
from nex_nsl_write_shadow import input_frame
from nex_ae_api.nsl_read_backends import build_v01_skill_execution_job
from nex_nsl_read_transport import canonical

async def collect(operation,kind):
 case=fixture(operation=operation,check_fail=kind=='check-fail');options={};ports=PrimaryPorts()
 if kind=='denied':ports.effect=PolicyEffect.DENY
 if kind in ('reused','pending'):
  ports.disposition=IdempotencyDisposition.REUSED
  ports.outcome='REUSED' if kind=='reused' else 'COMMITTED'
 if kind=='conflict':ports.disposition=IdempotencyDisposition.CONFLICT
 if kind=='expired':options['approval_expired']=True
 if kind=='invalid-proof':options['approval_valid']=False
 recorder=PrimaryWriteRecorder();error=None
 try:result=await primary(case,recorder,ports,**options)
 except Exception as e:error=type(e).__name__
 assert recorder.failure_path is None,recorder.failure_path
 job=build_v01_skill_execution_job(request=case['request'],context_projection=case['context_projection'],artifact=case['artifact'])
 frame=input_frame(recorder,job,**{k:case[k] for k in ['business_operation_id','artifact','package','catalog_document','verification_keys','trust_profile']})
 return dict(id=operation.lower()+'-'+kind,input=frame,oracle=dict(request=recorder.write_request,decision=recorder.decision,error_class=error,
  primary_write_calls=ports.write_calls,reservations=ports.reserve_calls,requested_records=len(ports.requested),live_rust_write_calls=0),
  approved_difference='R8-S04-RESERVATION-DISPOSITION' if kind in ('reused','pending') else None)
rows=[]
for op in ('CREATE','CREATE_DRAFT','UPDATE'):
 for kind in ('created','reused','pending','conflict','denied','check-fail','expired','invalid-proof'):
  rows.append(asyncio.run(collect(op,kind)))
raw=canonical(dict(format='NEX-NSL-WRITE-SHADOW-ORACLE',schema_version='1.0',cases=rows))+b'\n'
output=root/'tests/data/r14-s03-write-oracle.json';output.write_bytes(raw)
files={p.relative_to(oracle).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted((oracle/'nsl').rglob('*.py'))}
provenance=dict(oracle_commit='28a949ec96581cbdc52c8133527b23bb5b72ee0a',oracle_tree='2bec603fddd8eb27db437540ca70bbea1a922e06',source_files_sha256=files,
 output_sha256=hashlib.sha256(raw).hexdigest(),case_count=len(rows),python=sys.version,synthetic_only=True,live_provider_calls=0,
 collector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),collector_support_sha256=hashlib.sha256((root/'tests/r14_write_shadow_support.py').read_bytes()).hexdigest())
(root/'tests/data/r14-s03-write-oracle-provenance.json').write_bytes(canonical(provenance)+b'\n')
print(json.dumps(dict(status='PASS',cases=len(rows),oracle=provenance['oracle_commit'],output_sha256=provenance['output_sha256'])))
