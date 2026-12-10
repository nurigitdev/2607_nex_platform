"""Offline fixed-Oracle comparison; never invokes a Python WRITE provider."""
from pathlib import Path
import asyncio,hashlib,json,subprocess,sys,tomllib
from dataclasses import replace
from collections.abc import Mapping

ROOT=Path(__file__).resolve().parents[2]
oracle=Path(sys.argv[1]).resolve();nsl_repo=Path(sys.argv[2]).resolve()
revision='28a949ec96581cbdc52c8133527b23bb5b72ee0a'
sources={}
for p in sorted((oracle/'nsl').rglob('*.py')):
    name=p.relative_to(oracle).as_posix();expected=subprocess.check_output(['git','-C',str(nsl_repo),'show',revision+':'+name]);assert p.read_bytes()==expected,name;sources[name]=hashlib.sha256(expected).hexdigest()
assert len(sources)==65
config=tomllib.loads((ROOT/'pyproject.toml').read_text())['tool']['pytest']['ini_options']
sys.path[:0]=[str(oracle),*[str(ROOT/p)for p in config['pythonpath']]]
import nsl
assert Path(nsl.__file__).resolve().is_relative_to(oracle)
from nsl.api import SkillExecutionJob
from nsl.audit import InMemoryAuditSink
from nsl.checkpoints import CheckpointCoordinator
from nsl.cli_config import load_tool_catalog_document
from nsl.compiler import NslCompiler
from nsl.runtime import RuntimeEngine
from nsl.tools import MockToolExecutor
from nsl.write_execution import WriteCallRequest,WriteAttemptRecord,WriteOutcomeRecord
from nex_nsl_write_observation import wire
from nex_nsl_protected_write_ports import request,instant
from nex_nsl_read_transport import canonical

def plain(value):
    if isinstance(value,Mapping):return {k:plain(v)for k,v in value.items()}
    if isinstance(value,(tuple,list)):return [plain(v)for v in value]
    return value

async def check(path):
    row=json.loads(path.read_bytes());catalog=load_tool_catalog_document(row['catalog']);compiled=NslCompiler(catalog).compile(row['source'])
    assert compiled.nso_bytes.hex()==row['nso_hex']and compiled.semantic_hash==row['semantic_hash']
    frame=row['frames'][0];job=SkillExecutionJob.from_data(frame['job']);req=replace(job.to_runtime_request(),business_operation_id=frame['business_operation_id'])
    tools=MockToolExecutor(catalog,{'PLATFORM.PREPARE_COMMAND':lambda _:row['payload']});runtime=RuntimeEngine(catalog)
    prefix=await runtime.execute_controlled_prefix(compiled.skill,req,tools,InMemoryAuditSink())
    actual=next(r['arguments']for r in row['transcript']if r['method']=='prepare')
    assert prefix.result.to_data()==actual['prefix'], 'prefix/status/check/resource mismatch'
    context=CheckpointCoordinator().restore(prefix.checkpoint,compiled.skill,req);intent=await runtime.prepare_controlled_write_intent(context,tools)
    assert plain(wire(intent))==actual['intent'],'full intent/envelope/hash mismatch'
    write=next(r['arguments']for r in row['transcript']if r['method']=='write.execute')
    typed=request(write);assert canonical(plain(wire(typed)))==canonical(write)
    attempted=next(r['arguments']for r in row['transcript']if r['method']=='write.requested');attempted=dict(attempted);attempted['requested_at']=instant(attempted['requested_at']);attempt=WriteAttemptRecord(**attempted)
    receipt=next(r['result']for r in row['transcript']if r['method']=='write.requested');assert attempt.record_hash==receipt['record_hash']
    return dict(case=path.name,nso_bytes=len(compiled.nso_bytes),nso_sha256=hashlib.sha256(compiled.nso_bytes).hexdigest(),semantic_hash=compiled.semantic_hash,payload_hash=intent.payload_hash,write_intent_hash=intent.write_intent_hash,full_prefix_and_intent=True,full_write_request=True,requested_record_hash=attempt.record_hash,python_live_write_calls=0)

paths=sorted((ROOT/'tests/data/r14-s04-protected-oracle-inputs').glob('*.json'))
assert len(paths)==9
if (ROOT/'reports/r14-s04/voucher-protocol.json').exists():paths += [ROOT/'reports/r14-s04/voucher-protocol.json',*sorted((ROOT/'reports/r14-s04/oracle-inputs').glob('*.json'))]
rows=[asyncio.run(check(p))for p in paths]
report=dict(status='PASS',oracle_commit=revision,oracle_tree='2bec603fddd8eb27db437540ca70bbea1a922e06',source_files_sha256=sources,collector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),cases=rows,python_live_write_calls=0)
(ROOT/'reports/r14-s04/oracle-comparison.json').write_bytes(canonical(report)+b'\n');print(json.dumps(dict(status='PASS',cases=len(rows),python_live_write_calls=0)))
