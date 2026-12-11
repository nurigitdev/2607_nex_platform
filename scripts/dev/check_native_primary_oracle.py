"""Exact frozen-Oracle compile/result/Audit/READ and WRITE Replay comparison.

Only synthetic recorded responses are available. No live business provider is
constructed, and the immutable Oracle checkout and corpus are never changed.
"""
from pathlib import Path
from types import SimpleNamespace
import asyncio,hashlib,json,subprocess,sys,tomllib
from dataclasses import replace
from collections.abc import Mapping

ROOT=Path(__file__).resolve().parents[2]
REVISION='28a949ec96581cbdc52c8133527b23bb5b72ee0a'

def main(oracle,repository,output):
    sources={}
    for path in sorted((oracle/'nsl').rglob('*.py')):
        name=path.relative_to(oracle).as_posix()
        raw=subprocess.check_output(['git','-C',str(repository),'show',REVISION+':'+name])
        assert path.read_bytes()==raw,name
        sources[name]=hashlib.sha256(raw).hexdigest()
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
    from nsl.replay import RecordedToolCall,ReplayToolExecutor
    from nsl.write_execution import WriteAttemptRecord
    from nex_nsl_primary_shadow import PythonReplayObserver,reference
    from nex_nsl_protected_write_ports import request,instant
    from nex_nsl_write_observation import wire
    from nex_nsl_read_transport import canonical
    def plain(v):
        if isinstance(v,Mapping):return {k:plain(x)for k,x in v.items()}
        if isinstance(v,(tuple,list)):return [plain(x)for x in v]
        return v
    async def check(path):
        row=json.loads(path.read_bytes());frame=row['frame'];execution=row['result']['execution']
        catalog=load_tool_catalog_document(row['catalog']);compiled=NslCompiler(catalog).compile(row['source'])
        assert compiled.nso_bytes.hex()==row['nso_hex']and compiled.semantic_hash==row['semantic_hash']
        job=SkillExecutionJob.from_data(frame['job']);p=frame['job']['principal']
        values={r['result']['snapshot_id']:dict(value=r['arguments']['value'])for r in row['rpc']if r['method']=='snapshot.put'}
        values.update({r['arguments']['reference']['snapshot_id']:r['result']for r in row['rpc']if r['method']=='snapshot.get'})
        class RecordedSnapshots:
            store=SimpleNamespace(binding=dict(tenant_id=p['tenant_id'],subject_id=p['subject_id'],skill_id=job.skill_id,skill_version=job.skill_version,semantic_hash=job.expected_semantic_hash))
            def current(self):return p
            def get(self,v):return values[v['reference']['snapshot_id']]
        observer=PythonReplayObserver(snapshots=RecordedSnapshots(),nso_bytes=compiled.nso_bytes,catalog_document=row['catalog'])
        comparison=await observer.compare(frame,execution)
        assert comparison['status']=='MATCH'and comparison['live_write_calls']==comparison['live_read_calls']==0
        intent_hash=None;requested_hash=None
        if frame['action']=='SUSPEND':
            calls=execution['evidence']['read_comparison']['calls']
            replay=ReplayToolExecutor(tuple(RecordedToolCall(tool_id=c['tool_id'],tool_version=c['tool_version'],argument_hash=c['argument_hash'],result_ref=reference(c['result_ref']))for c in calls),observer.storage)
            req=replace(job.to_runtime_request(),business_operation_id=frame['business_operation_id'])
            runtime=RuntimeEngine(catalog);prefix=await runtime.execute_controlled_prefix(compiled.skill,req,replay,InMemoryAuditSink())
            actual=next(r['arguments']for r in row['rpc']if r['method']=='prepare')
            assert prefix.result.to_data()==actual['prefix']
            context=CheckpointCoordinator().restore(prefix.checkpoint,compiled.skill,req)
            intent=await runtime.prepare_controlled_write_intent(context,replay)
            assert plain(wire(intent))==actual['intent'];replay.assert_consumed();intent_hash=intent.write_intent_hash
        if frame['action']=='RESUME':
            write=next(r['arguments']for r in row['rpc']if r['method']=='write.execute')
            assert canonical(plain(wire(request(write))))==canonical(write)
            attempted=dict(next(r['arguments']for r in row['rpc']if r['method']=='write.requested'))
            attempted['requested_at']=instant(attempted['requested_at']);attempt=WriteAttemptRecord(**attempted)
            receipt=next(r['result']for r in row['rpc']if r['method']=='write.requested')
            assert attempt.record_hash==receipt['record_hash'];requested_hash=attempt.record_hash
        return dict(case=path.name,phase=frame['action'],nso_bytes=len(compiled.nso_bytes),nso_sha256=hashlib.sha256(compiled.nso_bytes).hexdigest(),semantic_hash=compiled.semantic_hash,full_runtime_result_and_audit=True,full_write_intent_hash=intent_hash,requested_record_hash=requested_hash,replay=comparison,python_live_write_calls=0)
    paths=sorted((ROOT/'tests/data/r15-s01-primary').glob('*.json'));assert len(paths)==4
    rows=[asyncio.run(check(p))for p in paths]
    report=dict(status='PASS',slice='R15-S01',oracle_commit=REVISION,oracle_tree='2bec603fddd8eb27db437540ca70bbea1a922e06',source_files_sha256=sources,collector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),cases=rows,python_live_write_calls=0)
    output.parent.mkdir(parents=True,exist_ok=True);output.write_bytes(canonical(report)+b'\n')
    print(json.dumps(dict(status='PASS',cases=len(rows),python_live_write_calls=0)))

if __name__=='__main__':
    main(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),Path(sys.argv[3]if len(sys.argv)>3 else ROOT/'reports/r15-s01/oracle-comparison.json'))
