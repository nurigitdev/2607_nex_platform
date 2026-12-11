"""R15-S02 immutable READ-only rehearsal bundle, preserving all older admissions."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'services/nsl-production'),str(ROOT/'services/_shared'),str(ROOT/'scripts/deployment')]
from nex_nsl_production.read_admission import TARGET,BOUNDS,BINARIES,PARENT,RUNTIME_FILES,sha,admit
from nex_nsl_production.model import CORE,ORACLE,PARITY,PYTHON_WHEEL,canonical
from nsl_read_host_bundle import dependencies, HostBundleError
import nsl_native_primary_bundle as old_primary
NATIVE='native/nsl-limited-read-host'
PARENT_PARITY=f'deployment/locks/rust/{CORE}/rust-parity-lock.json'
ASSETS=('domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12.v3.nsp','domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v3.json','domains/mybee/skills/m1_checkpoint/tool_catalog.v1.json','deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v3.json')
SOURCE_FILES=tuple(sorted(set(old_primary.SOURCE_FILES)|set(ASSETS)|set(RUNTIME_FILES.values())|{p.relative_to(ROOT).as_posix()for p in (ROOT/NATIVE).rglob('*')if p.is_file()and'target'not in p.relative_to(ROOT).parts and'__pycache__'not in p.parts}|{p.relative_to(ROOT).as_posix()for p in (ROOT/'services/nsl-production').rglob('*.py')}|{p.relative_to(ROOT).as_posix()for p in (ROOT/'database/nex-ae-api/limited-primary-migrations').glob('*.sql')}|{p.relative_to(ROOT).as_posix()for pat in ('*r15_s02*.py',)for p in (ROOT/'tests').glob(pat)}|{'.gitattributes','scripts/deployment/limited_read_bundle.py','scripts/deployment/admit_limited_read.py','.github/workflows/nsl-limited-read-host.yml','.github/workflows/nsl-limited-primary-preparation.yml','docs/slices/r15_s02_operating_input_discovery.json'}))
def git(*args):return subprocess.check_output(['git','-C',str(ROOT),*args])
def blob(commit,path):return git('show',commit+':'+path)

def transport(directory,destination,epoch):
    if destination.exists(): raise HostBundleError("immutable transport exists")
    with tarfile.open(destination,"w",format=tarfile.USTAR_FORMAT)as archive:
        root=tarfile.TarInfo("nex-nsl-limited-read-bundle");root.type=tarfile.DIRTYPE;root.mode=0o755;root.mtime=epoch;archive.addfile(root)
        for p in sorted(directory.iterdir()):
            raw=p.read_bytes();member=tarfile.TarInfo("nex-nsl-limited-read-bundle/"+p.name);member.size=len(raw);member.mode=0o755 if p.name.startswith("nex-nsl-limited-read-host")else 0o644;member.mtime=epoch
            archive.addfile(member,io.BytesIO(raw))
    return sha(destination.read_bytes())



def linux_compile(abi,environment,source,build,cargo_home,sysroot,epoch):
    build.mkdir()
    private=build.parent/"private-cargo";private.mkdir()
    for name in ("registry","git"): shutil.copytree(cargo_home/name,private/name)
    args=abi.container(environment["build_image"]["reference"],((source,"/platform-source",False),(sysroot,"/nsl-rust",False),(build,"/nsl-build",True),(private,"/nsl-cargo",True)))
    image=args.pop()
    values=dict(PATH="/nsl-rust/bin:/usr/bin:/bin",RUSTC="/nsl-rust/bin/rustc",CARGO_HOME="/nsl-cargo",CARGO_TARGET_DIR="/nsl-build",CARGO_INCREMENTAL="0",SOURCE_DATE_EPOCH=str(epoch),
        CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER="/usr/bin/gcc",CARGO_ENCODED_RUSTFLAGS="--remap-path-prefix=/platform-source=/platform-source\x1f--remap-path-prefix=/nsl-cargo=/nsl-cargo")
    for k,v in values.items():args += ["--env",k+"="+v]
    args += ["--workdir","/platform-source",image,"/nsl-rust/bin/cargo","build","--locked","--offline","--release","--target","x86_64-unknown-linux-gnu","--manifest-path","/platform-source/"+NATIVE+"/Cargo.toml"]
    subprocess.run(args,check=True,timeout=900)


def build(commit,target,output,nsl_source):
    assert target in BINARIES
    files={p:sha(blob(commit,p))for p in SOURCE_FILES}
    parity=blob(commit,PARENT_PARITY);assert sha(parity)==PARITY
    review=dependencies(blob(commit,NATIVE+'/Cargo.lock'),subprocess.check_output(['git','-C',str(nsl_source),'show',CORE+':rust/Cargo.lock']))
    assert subprocess.check_output(['rustc','+1.99.1','--version']).decode().split()[1]=='1.99.1'
    epoch=int(git('show','-s','--format=%ct',commit))
    with tempfile.TemporaryDirectory(prefix='limited-read-build-')as temporary:
        root=Path(temporary);snapshot=root/'source';snapshot.mkdir()
        archive=git('archive','--format=tar',commit,'--',NATIVE)
        with tarfile.open(fileobj=io.BytesIO(archive))as tar:tar.extractall(snapshot,filter='data')
        cargo_home=Path(os.environ.get('CARGO_HOME',Path.home()/'.cargo')).resolve()
        subprocess.run(['cargo','+1.99.1','fetch','--locked','--manifest-path',str(snapshot/NATIVE/'Cargo.toml')],check=True,timeout=300)
        build_dir=root/'build';environment=None;abi_data=None
        if target=='x86_64-unknown-linux-gnu':
            distribution=nsl_source/'rust/distribution'
            for p in distribution.rglob('*'):
                if p.is_file()and'__pycache__'not in p.parts and p.suffix in ('.py','.json','.tsv','.oci'):
                    assert p.read_bytes()==subprocess.check_output(['git','-C',str(nsl_source),'show',CORE+':'+p.relative_to(nsl_source).as_posix()])
            sys.path.insert(0,str(distribution));import linux_abi
            environment=linux_abi.prepare()
            sysroot=Path(subprocess.check_output(['rustc','+1.99.1','--print','sysroot']).decode().strip())
            linux_compile(linux_abi,environment,snapshot,build_dir,cargo_home,sysroot,epoch)
            binary_path=build_dir/target/'release'/BINARIES[target]
            abi_data=linux_abi.analyze(environment,binary_path)
            args=linux_abi.container(environment['smoke_image']['reference'],((binary_path,'/limited-read-host',False),),interactive=True)
            smoke=subprocess.run(args+['/limited-read-host'],input=b'',capture_output=True,timeout=30)
            assert smoke.returncode==1 and not smoke.stdout and b'Usage'in smoke.stderr
            environment['runtime_smoke']=dict(status='PASS',scope='Ubuntu 20.04 loader and bounded CLI refusal; functional READ tested separately',exit_code=1)
        else:
            env=os.environ|dict(CARGO_TARGET_DIR=str(build_dir),CARGO_INCREMENTAL='0',SOURCE_DATE_EPOCH=str(epoch),CARGO_ENCODED_RUSTFLAGS=f'--remap-path-prefix={snapshot}=/platform-source\x1f--remap-path-prefix={cargo_home}=/nsl-cargo')
            subprocess.run(['cargo','+1.99.1','build','--locked','--offline','--release','--target',target,'--manifest-path',str(snapshot/NATIVE/'Cargo.toml')],check=True,env=env,timeout=900)
            binary_path=build_dir/target/'release'/BINARIES[target]
        binary=binary_path.read_bytes()
        manifest=dict(format='NEX-NSL-LIMITED-READ-BUNDLE',schema_version='1.0',profile='LIMITED_READ_PRIMARY',realm='rehearsal',production_admission=False,source_commit=commit,source_files_sha256=files,core_commit=CORE,oracle_commit=ORACLE,parity_lock_sha256=PARITY,python_wheel_sha256=PYTHON_WHEEL,target=target,rust_toolchain='1.99.1',dependency_review=review,selection=TARGET,bounds=BOUNDS,binary=dict(filename=BINARIES[target],sha256=sha(binary),size_bytes=len(binary)),platform_abi=abi_data,build_environment=environment)
        output.mkdir(parents=True,exist_ok=False)
        raw=canonical(manifest);pin=sha(raw)
        (output/'limited-read-manifest.json').write_bytes(raw)
        (output/'limited-read-manifest.sha256').write_bytes((pin+'  limited-read-manifest.json\n').encode())
        (output/'rust-parity-lock.json').write_bytes(parity)
        path=output/BINARIES[target];path.write_bytes(binary);path.chmod(0o755)
        first=output.parent/'limited-read-bundle.tar';second=output.parent/'limited-read-repack.tar'
        one=transport(output,first,epoch);assert transport(output,second,epoch)==one
        return dict(status='PASS',realm='rehearsal',production_admission=False,source_commit=commit,target=target,manifest_sha256=pin,binary_sha256=sha(binary),binary_size_bytes=len(binary),bundle_tar_sha256=one,repack_identical=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--commit',required=True);p.add_argument('--target',choices=BINARIES,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--nsl-source',type=Path,required=True);a=p.parse_args()
    r=build(a.commit,a.target,a.output.resolve(),a.nsl_source.resolve());(a.output.parent/'bundle-report.json').write_bytes(canonical(r));print(json.dumps(r))
