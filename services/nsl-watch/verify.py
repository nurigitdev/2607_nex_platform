"""Qualify archived synthetic Watch inputs using the original admitted host.

This is not a production invocation. The only execution ports are compiler
transport and read-only archived Snapshot lookups; no business delegate exists.
"""
if not __debug__:
    raise RuntimeError('Watch qualification requires enabled integrity assertions')

from copy import deepcopy
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'services/nsl-watch'), str(ROOT / 'services/_shared'), str(ROOT / 'scripts/deployment')]
from nex_nsl_watch import CompatibilityWatch, WatchLimits, CompileWatch, ReplayWatchObserver
from nex_nsl_watch.model import ORACLE, CORE, PARITY, PARENT, PRODUCER, WHEEL, canonical, digest
from nex_nsl_primary_admission import load_native_primary
from limited_read_bundle import SOURCE_FILES, blob, sha

LIMITS = WatchLimits(1024, 8_388_608, 128, 100_000)


def verify_reference(wheel):
    raw = wheel.read_bytes()
    assert len(raw) == 194319 and sha(raw) == WHEEL
    import nsl
    directory = Path(nsl.__file__).resolve().parent
    with zipfile.ZipFile(wheel) as archive:
        expected = {n:archive.read(n) for n in archive.namelist() if n.startswith('nsl/') and n.endswith('.py')}
    assert len(expected) == 65
    assert {p.relative_to(directory.parent).as_posix() for p in directory.rglob('*.py')} == set(expected)
    for name, content in expected.items():
        assert (directory.parent / name).read_bytes() == content
    for name, module in tuple(sys.modules.items()):
        if name == 'nsl' or name.startswith('nsl.'):
            assert Path(module.__file__).resolve().is_relative_to(directory)


def archive_backend(row):
    """Explicit synthetic archive adapter, using its original recorded clock.

    Live callers use NativeReplaySnapshots for current OA/TTL checks. This
    adapter only exposes values already in Git's synthetic protocol fixture.
    """
    frame, execution = row['frame'], row['result']['execution']
    job = frame['job']; p = job['principal']
    binding = {k:job[k] for k in ('execution_id', 'skill_id', 'skill_version')}
    binding.update(admission_sha256=PARENT, backend_profile='DEV_TEST_RUST_PRIMARY', semantic_hash=job['expected_semantic_hash'], tenant_id=p['tenant_id'], subject_id=p['subject_id'], business_operation_id=frame['business_operation_id'], input_hash=hashlib.sha256(canonical(job['inputs'], LIMITS)).hexdigest())
    values = {r['result']['snapshot_id']:dict(value=r['arguments']['value']) for r in row['rpc'] if r['method'] == 'snapshot.put'}
    values.update({r['arguments']['reference']['snapshot_id']:r['result'] for r in row['rpc'] if r['method'] == 'snapshot.get'})
    class Archive:
        store = SimpleNamespace(binding=binding, authorize=lambda:None, load=lambda phase:deepcopy(execution) if phase == execution['phase'] else None)
        def current(self):return deepcopy(p)
        def get(self, value):
            assert value['tenant_id'] == p['tenant_id'] and value['reference']['tenant_id'] == p['tenant_id']
            return deepcopy(values[value['reference']['snapshot_id']])
    return Archive()


def run(*, nsl_source, oracle, wheel, bundles, output):
    verify_reference(wheel)
    assert sha((nsl_source/'rust-transition/baseline/python-oracle-lock.json').read_bytes()) == '0fa65de90dd3fb1742e51754615cd14bfab371128e92338d985191648d1d37ce'
    assert sha((nsl_source/'rust-transition/baseline/rust-parity-lock.json').read_bytes()) == PARITY
    assert len(SOURCE_FILES) == 701
    assert all((ROOT/p).read_bytes() == blob('6a4001b41d02822afd643756a555babbde58fea2', p) for p in SOURCE_FILES)
    entry = ROOT/'deployment/locks'/('nsl-rust-native-primary-v1-'+PRODUCER+'.json')
    admission = load_native_primary(environment='test', entry=entry, expected_sha256=PARENT, bundles=bundles)
    metadata = json.loads((bundles['x86_64-unknown-linux-gnu']/'native-primary-host-manifest.json').read_bytes())
    # Original producer file hashes bind every synthetic archive to prior evidence.
    rows = {}
    for path in sorted((ROOT/'tests/data/r15-s01-primary').glob('*.json')):
        relative = path.relative_to(ROOT).as_posix()
        assert sha(path.read_bytes()) == metadata['source_files_sha256'][relative]
        rows[path.stem] = json.loads(path.read_bytes())
    assert len(rows) == 4
    expected = {name:('write_replay' if name.startswith('resume') else 'read_replay') for name in rows}
    expected.update({name+'-compile':'compile' for name in rows})
    expected.update({'compile-failure':'compile', 'oracle-offline':'offline'})
    watch = CompatibilityWatch(environment='test', expected_cases=expected, limits=LIMITS)
    compiler = CompileWatch(watch=watch, admission=admission)
    for name, row in rows.items():
        compiler.compare(name+'-compile', source_id='memory:root', logical_path='memory/root.ns', source=row['source'], catalog=row['catalog'])
        observer = ReplayWatchObserver(watch=watch, admission=admission, case_id=name, snapshots=archive_backend(row), nso_bytes=bytes.fromhex(row['nso_hex']), catalog_document=row['catalog'], job_sha256=digest(canonical(row['frame']['job'], LIMITS)))
        observer(row['frame'], row['result']['execution'])
    compiler.compare('compile-failure', source_id='memory:root', logical_path='memory/root.ns', source='language NSL "0.2"; skill', catalog=next(iter(rows.values()))['catalog'])
    output.mkdir(parents=True, exist_ok=False)
    for name in ('first', 'second'):
        subprocess.run([sys.executable, '-I', '-B', str(ROOT/'scripts/dev/check_native_primary_oracle.py'), str(oracle), str(nsl_source), str(output/(name+'.json'))], check=True, timeout=120)
    first = json.loads((output/'first.json').read_bytes()); second = json.loads((output/'second.json').read_bytes())
    assert first['status'] == 'PASS' and first['oracle_commit'] == ORACLE and len(first['source_files_sha256']) == 65 and len(first['cases']) == 4
    watch.compare('oracle-offline', first, second)
    raw = watch.to_bytes()
    assert watch.report()['status'] == 'ISOLATED_MATCH'
    (output/'watch.json').write_bytes(raw)
    proof = dict(status='PASS', scope='ARCHIVED_SYNTHETIC_DEV_TEST_ONLY', production_acceptance='DEFERRED', watch_sha256=sha(raw), original_admission_sha256=PARENT, original_producer=PRODUCER, frozen_core=CORE, oracle=ORACLE, reference_wheel_sha256=WHEEL, cases=len(expected), live_read_calls=0, live_write_calls=0, automatic_write_retries=0, oracle_repeat_identical=(output/'first.json').read_bytes()==(output/'second.json').read_bytes())
    assert proof['oracle_repeat_identical']
    (output/'proof.json').write_bytes(canonical(proof, LIMITS))
    print(json.dumps(proof))


if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('--nsl-source',type=Path,required=True);p.add_argument('--oracle',type=Path,required=True);p.add_argument('--wheel',type=Path,required=True);p.add_argument('--linux',type=Path,required=True);p.add_argument('--windows',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    run(nsl_source=a.nsl_source.resolve(),oracle=a.oracle.resolve(),wheel=a.wheel.resolve(),bundles={'x86_64-unknown-linux-gnu':a.linux.resolve(),'x86_64-pc-windows-msvc':a.windows.resolve()},output=a.output.resolve())
