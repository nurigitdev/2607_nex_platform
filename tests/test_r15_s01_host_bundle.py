import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tarfile
from copy import deepcopy

import pytest
import nsl_native_primary_bundle as b


def example(root):
    target="x86_64-unknown-linux-gnu";root.mkdir()
    binary=b'fixture-binary'
    parity=(b.ROOT/b.PARENT).read_bytes()
    data=dict(format="NEX-NSL-PLATFORM-NATIVE-PRIMARY-BUNDLE",schema_version="1.0",host_version="0.1.0",parent_protected_write_admission_sha256=b.PARENT_ADMISSION,runtime_version="0.2.1",language_versions=["0.1","0.2"],ir_versions=["1.0","1.1"],semantics_profiles=["NSL-0.1-STRICT","NSL-0.2-STRICT"],compatibility_corpus_sha256="b81e93a5987554185d70f1d1b85081b53c83b395adaade8d7400a20fa6f77385",mode="DEV_TEST_RUST_PRIMARY",primary="RUST_DEV_TEST_PRIMARY",ordinary_primary="PYTHON",test_environment_required=True,live_write_provider=True,production_primary=False,
        source=dict(repository="nurigitdev/2607_nex_platform",commit="a"*40,tree="b"*40),
        core=dict(repository="nurigitdev/2608_nsl",commit=b.CORE,tree=b.CORE_TREE,parity_lock_sha256=b.PARITY),rust_toolchain="1.99.1",target=target,
        dependency_review=dict(registry_packages=55,changed_external_packages=[],core_revision=b.CORE),
        binary=dict(filename=b.TARGETS[target],sha256=b.sha(binary),size_bytes=len(binary)))
    raw=b.canonical(data);digest=b.sha(raw)
    (root/b.TARGETS[target]).write_bytes(binary)
    (root/'native-primary-host-manifest.json').write_bytes(raw)
    (root/'native-primary-host-manifest.sha256').write_bytes((digest+'  native-primary-host-manifest.json\n').encode())
    (root/'rust-parity-lock.json').write_bytes(parity)
    return data,digest


def test_original_parity_reference_and_exact_transport_reproduction(tmp_path):
    root=tmp_path/'bundle';data,digest=example(root)
    assert b.inspect(root,digest)==data
    first,second=(tmp_path/n for n in ('first.tar','second.tar'))
    assert b.transport(root,first,123)==b.transport(root,second,123)
    assert first.read_bytes()==second.read_bytes()
    with pytest.raises(b.HostBundleError):b.transport(root,first,123)
    with tarfile.open(first)as archive:
        assert len(archive.getmembers())==5
        assert all(member.mtime==123 for member in archive.getmembers())


@pytest.mark.parametrize('name',['native-primary-host-manifest.json','native-primary-host-manifest.sha256','rust-parity-lock.json','nex-nsl-dev-test-primary-host'])
def test_member_tampering_is_rejected(tmp_path,name):
    root=tmp_path/'bundle';_,digest=example(root)
    p=root/name;p.write_bytes(p.read_bytes()+b'x')
    with pytest.raises(b.HostBundleError):b.inspect(root,digest)


@pytest.mark.parametrize('field,value',[('format','other'),('schema_version','2'),('rust_toolchain','other'),('ordinary_primary','RUST'),('test_environment_required',False),('mode','WRITE'),('primary','RUST'),('live_write_provider',0),('production_primary',0),('target','unsupported')])
def test_self_consistent_new_manifest_cannot_widen_frozen_scope(tmp_path,field,value):
    root=tmp_path/'bundle';data,_=example(root);data[field]=value;raw=b.canonical(data);digest=b.sha(raw)
    (root/'native-primary-host-manifest.json').write_bytes(raw)
    (root/'native-primary-host-manifest.sha256').write_bytes((digest+'  native-primary-host-manifest.json\n').encode())
    with pytest.raises(b.HostBundleError):b.inspect(root,digest)


@pytest.mark.parametrize('digest',['','0'*63,'g'*64,'0'*65])
def test_trusted_manifest_digest_is_required(tmp_path,digest):
    root=tmp_path/'bundle';example(root)
    with pytest.raises(b.HostBundleError):b.inspect(root,digest)


def test_extra_empty_and_missing_members_reject(tmp_path):
    root=tmp_path/'bundle';_,digest=example(root)
    (root/'extra').write_bytes(b'x')
    with pytest.raises(b.HostBundleError):b.inspect(root,digest)
    (root/'extra').unlink()
    (root/'nex-nsl-dev-test-primary-host').write_bytes(b'')
    with pytest.raises(b.HostBundleError):b.inspect(root,digest)
    (root/'nex-nsl-dev-test-primary-host').unlink()
    with pytest.raises(b.HostBundleError):b.inspect(root,digest)


def test_registry_origin_is_unchanged_and_git_revision_cannot_float():
    # The original 55 records are reproduced from this lock's reviewed registry
    # entries; changing any version/checksum or Git origin fails closed.
    import tomllib
    raw=(b.ROOT/b.NATIVE/'Cargo.lock').read_bytes()
    assert b.dependencies(raw,raw)['registry_packages']==55
    with pytest.raises(b.HostBundleError):b.dependencies(raw.replace(b'rev=8352c9e',b'rev=0000000'),raw)
    with pytest.raises(b.HostBundleError):b.dependencies(raw.replace(b'version = "1.54.1"',b'version = "1.54.2"'),raw)


def admission_fixture(root):
    dirs={}
    pins={}
    source=dict(repository='nurigitdev/2607_nex_platform',commit='a'*40,tree='b'*40)
    for target,name in b.TARGETS.items():
        directory=root/target;data,_=example(directory)
        (directory/b.TARGETS[data['target']]).rename(directory/name)
        data.update(source=source,target=target,source_files_sha256={p:b.sha((b.ROOT/p).read_bytes()) for p in b.SOURCE_FILES})
        data['binary']['filename']=name
        raw=b.canonical(data);digest=b.sha(raw)
        (directory/'native-primary-host-manifest.json').write_bytes(raw)
        (directory/'native-primary-host-manifest.sha256').write_bytes((digest+'  native-primary-host-manifest.json\n').encode())
        dirs[target]=directory;pins[target]=dict(manifest_sha256=digest,binary_sha256=data['binary']['sha256'])
    entry=dict(format='NEX-NSL-PLATFORM-NATIVE-PRIMARY-ADMISSION',schema_version='1.0',mode='DEV_TEST_RUST_PRIMARY',primary='RUST_DEV_TEST_PRIMARY',ordinary_primary='PYTHON',test_environment_required=True,production_primary=False,live_write_provider=True,
        parent_admission_sha256=b.PARENT_ADMISSION,python_shadow_wheel_sha256=b.PRIMARY_WHEEL,parity_lock_sha256=b.PARITY,source=source,targets=pins)
    p=root/'entry.json';p.write_bytes(b.canonical(entry))
    return p,dirs,entry


def test_admission_requires_external_digest_and_exact_code_binary_parent_bindings(tmp_path):
    p,dirs,entry=admission_fixture(tmp_path)
    assert b.admit(p,b.sha(p.read_bytes()),dirs)['status']=='PASS'
    with pytest.raises(b.HostBundleError):b.admit(p,'0'*64,dirs)
    entry['source']['commit']='f'*40;p.write_bytes(b.canonical(entry))
    with pytest.raises(b.HostBundleError):b.admit(p,b.sha(p.read_bytes()),dirs)


@pytest.mark.parametrize('field,value',[('ordinary_primary','RUST'),('test_environment_required',False),('mode','WRITE'),('primary','RUST'),('live_write_provider',False),('production_primary',True),('parity_lock_sha256','bad'),('parent_admission_sha256','bad'),('python_shadow_wheel_sha256','bad'),('format','other'),('schema_version','2')])
def test_admission_cannot_grant_a_larger_runtime_scope(tmp_path,field,value):
    p,dirs,entry=admission_fixture(tmp_path);entry[field]=value;p.write_bytes(b.canonical(entry))
    with pytest.raises(b.HostBundleError):b.admit(p,b.sha(p.read_bytes()),dirs)


def test_coverage_guard_fails_for_missing_scope_or_below_threshold(tmp_path):
    from check_native_primary_coverage import check
    def write(rows):
        p=tmp_path/'coverage.json';p.write_text(json.dumps(dict(files=rows)));return p
    with pytest.raises(ValueError):check(write({}))
    summary=dict(covered_lines=95,num_statements=100,covered_branches=94,num_branches=100)
    names=('nsl_native_primary_composition.py','nex_nsl_primary_admission.py','nsl_native_primary_schema.py','nsl_native_primary_store.py','nsl_native_primary_worker.py','nsl_native_primary_delivery.py','nsl_native_primary_snapshots.py','nsl_native_primary_planning.py','nex_nsl_primary_host.py','nex_nsl_primary_compile.py','nex_nsl_primary_validation.py','nex_nsl_primary_shadow.py','nex_nsl_primary_snapshot_validation.py')
    rows={f'a/{name}':dict(summary=deepcopy(summary)) for name in names}
    assert check(write(rows))=='PASS'
    rows['a/nsl_native_primary_store.py']['summary']['covered_branches']=93
    with pytest.raises(ValueError):check(write(rows))



def test_producer_metadata_requires_exact_successful_run_and_each_original_artifact(tmp_path):
    import admit_native_primary as a
    p,dirs,entry=admission_fixture(tmp_path)
    entry['producer']=dict(run_id=123,run_attempt=1)
    rows=[]
    for i,target in enumerate(b.TARGETS):
        pin=dict(id=10+i,digest='sha256:'+'f'*64,size_in_bytes=100)
        entry['targets'][target]['artifact']=pin
        rows.append(dict(**pin,name='native-primary-host-'+target,expired=False))
    run=dict(id=123,run_attempt=1,head_sha=entry['source']['commit'],status='completed',conclusion='success',repository=dict(full_name=a.REPOSITORY),path='.github/workflows/nsl-native-primary.yml')
    assert a.verify_producer(entry,run,rows)=='PASS'
    for key,value in [('id',456),('run_attempt',2),('head_sha','other'),('status','in_progress'),('conclusion','failure'),('repository',dict(full_name='other/repo')),('path','other.yml')]:
        bad=deepcopy(run);bad[key]=value
        with pytest.raises(b.HostBundleError):a.verify_producer(entry,bad,rows)
    for field,value in [('id',999),('name','other'),('expired',True),('digest','bad'),('size_in_bytes',101)]:
        bad=deepcopy(rows);bad[0][field]=value
        with pytest.raises(b.HostBundleError):a.verify_producer(entry,run,bad)
    with pytest.raises(b.HostBundleError):a.verify_producer(entry,run,[])
    p.write_bytes(b.canonical(entry))
    assert a.read_entry(p,b.sha(p.read_bytes()))==entry
    with pytest.raises(b.HostBundleError):a.read_entry(p,'0'*64)
    with pytest.raises(b.HostBundleError):a.read_entry(tmp_path,'0'*64)
