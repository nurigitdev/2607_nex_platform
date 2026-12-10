"""Separate Platform host coverage; reuse frozen R13 qualified LLVM aggregation.

The immutable NSL Core report/denominators are not combined with this new scope.
All host src Rust files are included, with no exclusions or threshold waiver.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from collections import defaultdict

root=Path(__file__).resolve().parents[2]
nsl=Path(sys.argv[1]).resolve()
helper=nsl/'rust/qualification/collect_coverage.py'
expected=subprocess.check_output(['git','-C',str(nsl),'show','8352c9eefd89d28ca242198fc2d14316a342b5fd:rust/qualification/collect_coverage.py'])
assert helper.read_bytes()==expected
spec=importlib.util.spec_from_file_location('qualified',helper);q=importlib.util.module_from_spec(spec);spec.loader.exec_module(q)
out=root/(sys.argv[2] if len(sys.argv)>2 else 'reports/protected-write-native-coverage');out.mkdir(parents=True,exist_ok=False)
target=root/'native/nsl-protected-write-host/target/coverage'
llvm,version=q.tools();manifest=root/'native/nsl-protected-write-host/Cargo.toml'
env=os.environ|dict(RUSTFLAGS='-C instrument-coverage -Z coverage-options=branch',CARGO_TARGET_DIR=str(target),LLVM_PROFILE_FILE=str(out/'build/%m-%p.profraw'))
def command(args,**kw):return q.command(args,cwd=root,env=env,timeout=600,**kw)
scope={str(p.resolve()):q.sha(p.read_bytes()) for p in (manifest.parent/'src').glob('*.rs')}
inputs={str(p.resolve()):q.sha(p.read_bytes()) for p in [manifest,manifest.parent/'Cargo.lock',Path(__file__),*(manifest.parent/'tests').glob('*'),*(root/'tests').glob('test_ae_r14_s04_*.py'),root/'tests/r14_protected_write_support.py',root/'tests/r14_protected_environment.py',root/'tests/r14_project_provider.py',*(root/'services/_shared').glob('nex_nsl_protected_write_*.py'),root/'services/_shared/nex_nsl_policy_snapshot.py',root/'services/nex-ae-api/nex_ae_api/nsl_native_state.py',root/'services/nex-ae-api/nex_ae_api/nsl_native_test_schema.py',root/'database/nex-ae-api/protected-nsl-test-migrations/0001_native_controlled_state.sql'] if p.is_file()}
r=command(['cargo','+'+q.NIGHTLY,'test','--locked','--offline','--no-run','--message-format=json','--manifest-path',manifest])
artifacts=[json.loads(line) for line in r.stdout.splitlines()]
paths=[(Path(v['executable']),True) for v in artifacts if v.get('executable') and v.get('reason')=='compiler-artifact']
command(['cargo','+'+q.NIGHTLY,'build','--locked','--offline','--manifest-path',manifest])
binary=target/'debug/nex-nsl-protected-write-host';paths.append((binary,False))
known={q.binary_id(p,llvm):(p,test) for p,test in paths};profiles=defaultdict(list);test_counts={}
assert len(known)==len(paths), 'duplicate executable build identity'
for i,(bid,(path,test)) in enumerate(known.items()):
    directory=out/f'raw/{i}';directory.mkdir(parents=True)
    marker=directory/'.start';marker.write_text(bid)
    local=env|dict(LLVM_PROFILE_FILE=str(directory/'%m-%p.profraw'))
    if test:
        listing=q.command([path,'--list','--format=terse'],cwd=root,env=local).stdout.decode().splitlines()
        assert all(line.endswith(': test')for line in listing)
        r=q.command([path,'--test-threads=1','--color=never'],cwd=root,env=local,timeout=600);test_counts[bid]=q.test_completion(r.stdout,[line[:-6]for line in listing])
    else:
        for argv in ([],['--wrong','profile'],['--profile','missing-profile']):
            bad=subprocess.run([str(path),*argv],env=local,capture_output=True)
            assert bad.returncode==1 and not bad.stdout
        local['NEX_R14_PROTECTED_HOST']=str(path);local['NEX_R14_S04_PROTECTED']='1'
        local.pop('NEX_R14_PROTECTED_HOST_SHA256',None)
        r=q.command([sys.executable,'-m','pytest','-q','tests/test_ae_r14_s04_protected_write.py'],cwd=root,env=local,timeout=180)
    (out/f'{i}.log').write_bytes(r.stdout+r.stderr)
    for raw in directory.glob('*.profraw'):
        assert q.owned_profile(raw,directory,marker.stat().st_mtime_ns,known,llvm)==bid
        profiles[bid].append(raw)
    assert profiles[bid]
assert all(q.sha(Path(p).read_bytes())==h for p,h in inputs.items()), 'test input changed during collection'
all_groups={};objects={}
for i,(bid,(path,test)) in enumerate(known.items()):
    profile=out/f'{i}.profdata';q.llvm_command([llvm['llvm-profdata'],'merge',*profiles[bid],'-o',profile])
    groups,export_sha,summary_sha=q.export_one(path,profile,llvm,scope,allow_empty=test_counts.get(bid)==0)
    for key,value in groups.items():all_groups[key]=q.max_summary(all_groups.get(key,[0]*4),value)
    objects[bid]=dict(binary_sha256=q.sha(path.read_bytes()),profile_sha256=q.sha(profile.read_bytes()),export_sha256=export_sha,native_summary_sha256=summary_sha)
(out/'missing-groups.json').write_text(json.dumps([dict(file=p,line=line,column=col,counts=v)for(p,line,col),v in sorted(all_groups.items())if v[0]<v[1]or v[2]<v[3]],indent=2)+'\n')
files=q.totals(all_groups)
assert set(files)==set(scope)
assert all(q.sha(Path(p).read_bytes())==h for p,h in scope.items())
counts=[sum(v[i] for v in files.values()) for i in range(4)]
report=dict(slice='R14-S04',scope='Platform protected WRITE test host only; frozen Core reported separately',toolchain=q.NIGHTLY,llvm_warnings=0,source_sha256=scope,test_input_sha256=inputs,objects=objects,files=files,counts=counts,
    thresholds=dict(statement=95,branch=94),policy='Frozen R13 definition-location max-then-sum per executable build ID; no exclusions',statement_percent=round(100*counts[0]/counts[1],2),branch_percent=round(100*counts[2]/counts[3],2))
report['status']='PASS' if counts[0]*100>=counts[1]*95 and counts[2]*100>=counts[3]*94 else 'FAIL'
(out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:report[k] for k in ('counts','statement_percent','branch_percent')}))

if report['status']!='PASS':raise SystemExit('Platform host coverage requires 95% statement / 94% branch')
