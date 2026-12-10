"""R14-S04 immutable Platform host bundle; frozen NSL artifacts are untouched."""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[2]
NATIVE = "native/nsl-protected-write-host"
CORE = "8352c9eefd89d28ca242198fc2d14316a342b5fd"
CORE_TREE = "dd7653766cf3f7ade750cc3369aa8d91ca55e679"
PARITY = "0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074"
PARENT = f"deployment/locks/rust/{CORE}/rust-parity-lock.json"
TARGETS = {"x86_64-unknown-linux-gnu":"nex-nsl-protected-write-host", "x86_64-pc-windows-msvc":"nex-nsl-protected-write-host.exe"}
BROKER_FILES = ('services/nex-ae-api/nex_ae_api/nsl_native_state.py', 'services/nex-ae-api/nex_ae_api/nsl_native_test_schema.py', 'services/nex-ae-api/nex_ae_api/nsl_runtime_policy.py', 'services/nex-ae-api/nex_ae_api/nsl_idempotency.py', 'services/nex-ae-api/nex_ae_api/nsl_write_evidence.py', 'services/nex-ae-api/nex_ae_api/nsl_approval_requests.py', 'services/nex-ae-api/nex_ae_api/nsl_eos_write_execution.py', 'services/nex-ae-api/nex_ae_api/nsl_read_backends.py', 'services/_shared/nex_nsl_protected_write_host.py', 'services/_shared/nex_nsl_protected_write_ports.py', 'services/_shared/nex_nsl_policy_snapshot.py', 'services/_shared/nex_nsl_read_transport.py', 'services/_shared/nex_nsl_write_observation.py')
SOURCE_FILES = tuple(sorted(set([f"{NATIVE}/{p}" for p in ("Cargo.toml","Cargo.lock","rust-toolchain.toml","src/lib.rs","src/main.rs","src/data.rs","src/controls.rs","src/ports.rs","src/broker.rs","tests/unit.rs","tests/broker.rs","tests/fixture.json","measure.py","ci-requirements.txt")] + list(BROKER_FILES) + ['scripts/dev/check_protected_write_oracle.py', 'scripts/dev/materialize_nsl_oracle.py', 'tests/test_r14_s04_oracle_source.py', 'scripts/dev/provision_protected_write_postgres.py', '.github/workflows/nsl-protected-write.yml', 'scripts/deployment/nsl_protected_write_bundle.py', 'scripts/deployment/admit_protected_write.py', 'scripts/deployment/check_protected_write_coverage.py', 'tests/test_r14_s04_host_bundle.py', 'tests/r14_protected_write_support.py', 'tests/r14_protected_environment.py', 'tests/r14_project_provider.py', 'database/nex-ae-api/protected-nsl-test-migrations/0001_native_controlled_state.sql'] + [p.relative_to(ROOT).as_posix()for p in (ROOT/"tests/data/r14-s04-protected-oracle-inputs").glob("*.json")] + [p.relative_to(ROOT).as_posix()for p in (ROOT/"tests").glob("test_ae_r14_s04_*.py")] + [p.relative_to(ROOT).as_posix() for service in ("nex-eos/nex_eos","nex-oa/nex_oa","nex-wc/nex_wc")for p in (ROOT/"services"/service).rglob("*.py") ])))



class HostBundleError(ValueError): pass


def sha(raw): return hashlib.sha256(raw).hexdigest()
def canonical(value): return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()+b"\n"
def git(*args): return subprocess.check_output(["git","-C",str(ROOT),*args])
def blob(commit,path): return git("show",commit+":"+path)


def dependencies(lock, original):
    def packages(raw): return tomllib.loads(raw.decode())["package"]
    old = {(p["name"],p["version"]):(p["source"],p["checksum"]) for p in packages(original) if p.get("source","").startswith("registry+")}
    new = {(p["name"],p["version"]):(p["source"],p["checksum"]) for p in packages(lock) if p.get("source","").startswith("registry+")}
    refs = {p["source"] for p in packages(lock) if p.get("source","").startswith("git+")}
    if new != old or len(new)!=55 or refs != {f"git+https://github.com/nurigitdev/2608_nsl.git?rev={CORE}#{CORE}"}:
        raise HostBundleError("dependency origin changed")
    return dict(registry_packages=55,changed_external_packages=[],core_revision=CORE)


def inspect(directory, expected_manifest_sha256):
    if len(expected_manifest_sha256)!=64 or any(c not in "0123456789abcdef" for c in expected_manifest_sha256): raise HostBundleError("trusted manifest digest required")
    if directory.is_symlink() or directory.is_junction(): raise HostBundleError("bundle directory is a link")
    manifest = directory/"protected-write-host-manifest.json"
    if manifest.is_symlink() or manifest.is_junction() or not manifest.is_file() or manifest.stat().st_size>2_097_152: raise HostBundleError("manifest input invalid")
    raw=manifest.read_bytes()
    if sha(raw)!=expected_manifest_sha256: raise HostBundleError("manifest digest changed")
    data=json.loads(raw)
    if (data["format"]!="NEX-NSL-PLATFORM-PROTECTED-WRITE-BUNDLE" or data["schema_version"]!="1.0"
        or data["core"]!=dict(repository="nurigitdev/2608_nsl",commit=CORE,tree=CORE_TREE,parity_lock_sha256=PARITY)
        or data["rust_toolchain"]!="1.99.1" or data["mode"]!="PROTECTED_WRITE_TEST_ONLY"
        or data["runtime_version"]!="0.2.1" or data["language_versions"]!=["0.2"] or data["ir_versions"]!=["1.1"]
        or data["semantics_profiles"]!=["NSL-0.2-STRICT"] or data["compatibility_corpus_sha256"]!="b81e93a5987554185d70f1d1b85081b53c83b395adaade8d7400a20fa6f77385"
        or data["parent_write_shadow_admission_sha256"]!=PARENT_ADMISSION
        or data["ordinary_primary"]!="PYTHON" or data["test_environment_required"] is not True or data["primary"]!="RUST_PROTECTED_TEST_ONLY" or data["live_write_provider"] is not True or data["production_primary"] is not False): raise HostBundleError("host identity changed")
    target=data["target"]
    if target not in TARGETS or data["binary"]["filename"]!=TARGETS[target]: raise HostBundleError("target changed")
    expected={TARGETS[target],"protected-write-host-manifest.json","protected-write-host-manifest.sha256","rust-parity-lock.json"}
    if {p.name for p in directory.iterdir()}!=expected: raise HostBundleError("bundle inventory changed")
    for p in directory.iterdir():
        if p.is_symlink() or p.is_junction() or not p.is_file() or not 0<p.stat().st_size<=134_217_728: raise HostBundleError("member input invalid")
    binary=(directory/TARGETS[target]).read_bytes()
    if data["binary"]!=dict(filename=TARGETS[target],sha256=sha(binary),size_bytes=len(binary)): raise HostBundleError("binary digest changed")
    if (directory/"protected-write-host-manifest.sha256").read_bytes()!=(expected_manifest_sha256+"  protected-write-host-manifest.json\n").encode(): raise HostBundleError("manifest sidecar changed")
    if sha((directory/"rust-parity-lock.json").read_bytes())!=PARITY: raise HostBundleError("parity reference changed")
    if data["dependency_review"]!=dict(registry_packages=55,changed_external_packages=[],core_revision=CORE): raise HostBundleError("dependency review changed")
    return data


def transport(directory,destination,epoch):
    if destination.exists(): raise HostBundleError("immutable transport exists")
    with tarfile.open(destination,"w",format=tarfile.USTAR_FORMAT)as archive:
        root=tarfile.TarInfo("nex-nsl-protected-write-bundle");root.type=tarfile.DIRTYPE;root.mode=0o755;root.mtime=epoch;archive.addfile(root)
        for p in sorted(directory.iterdir()):
            raw=p.read_bytes();member=tarfile.TarInfo("nex-nsl-protected-write-bundle/"+p.name);member.size=len(raw);member.mode=0o755 if p.name.startswith("nex-nsl-protected-write-host")else 0o644;member.mtime=epoch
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


def linux_smoke(abi,environment,binary,snapshot,nsl_source,root):
    raw=b'{}'
    assets=root/"abi-smoke";assets.mkdir()
    (assets/"profile.json").write_bytes(canonical(dict(mode="PROTECTED_WRITE_TEST",input_hash="sha256:"+sha(raw),broker_address="127.0.0.1:1",session_nonce="a"*64)))
    args=abi.container(environment["smoke_image"]["reference"],((binary,"/write-host",False),(assets,"/write-assets",False)),interactive=True)
    actual=subprocess.run(args+["/write-host","--profile","/write-assets/profile.json"],input=raw,capture_output=True,check=True,timeout=60)
    result=json.loads(actual.stdout)
    if actual.stderr or result!=dict(status="ERROR",view=None,path="$.observation"):
        raise HostBundleError("glibc 2.31 startup/rejection smoke mismatch")
    return dict(status="PASS",glibc="2.31",scope="startup and invalid-frame rejection; real PostgreSQL flows qualified separately",network="none",provider_calls=0)


def build(commit,target,output,nsl_source):
    if target not in TARGETS: raise HostBundleError("unsupported target")
    tree=git("rev-parse",commit+"^{tree}").decode().strip()
    epoch=int(git("show","-s","--format=%ct",commit).decode())
    files={p:sha(blob(commit,p)) for p in SOURCE_FILES}
    parity=blob(commit,PARENT)
    if sha(parity)!=PARITY:raise HostBundleError("frozen parity changed")
    original=subprocess.check_output(["git","-C",str(nsl_source),"show",CORE+":rust/Cargo.lock"])
    review=dependencies(blob(commit,NATIVE+"/Cargo.lock"),original)
    if subprocess.check_output(["rustc","+1.99.1","--version"]).decode().split()[1]!="1.99.1":raise HostBundleError("wrong compiler")
    compiler_verbose=subprocess.check_output(["rustc","+1.99.1","-vV"]).decode()
    source=git("archive","--format=tar",commit,"--",NATIVE)
    cargo_home=Path(os.environ["CARGO_HOME"]).resolve()
    with tempfile.TemporaryDirectory(prefix="nex-read-build-")as temporary:
        root=Path(temporary);snapshot=root/"source";snapshot.mkdir();build_dir=root/"build"
        with tarfile.open(fileobj=io.BytesIO(source))as archive:archive.extractall(snapshot,filter="data")
        environment=dict(kind="native",os="Windows",platform=platform.platform(),
            runner_image_os=os.environ.get("ImageOS"),runner_image_version=os.environ.get("ImageVersion"))
        if target=="x86_64-pc-windows-msvc" and not all((environment["runner_image_os"],environment["runner_image_version"])):
            raise HostBundleError("Windows build image identity required")
        abi_data=dict(os="windows",environment="msvc")
        if target=="x86_64-unknown-linux-gnu":
            # Verify reviewed build helpers before importing any executable code.
            distribution=nsl_source/"rust/distribution"
            for p in distribution.rglob("*"):
                if p.is_file() and "__pycache__"not in p.parts and p.suffix in (".py",".json",".tsv",".oci"):
                    name=p.relative_to(nsl_source).as_posix()
                    if p.read_bytes()!=subprocess.check_output(["git","-C",str(nsl_source),"show",CORE+":"+name]):raise HostBundleError("frozen ABI helper changed")
            sys.path.insert(0,str(distribution));import linux_abi
            environment=linux_abi.prepare()
            sysroot=Path(subprocess.check_output(["rustc","+1.99.1","--print","sysroot"]).decode().strip())
            linux_compile(linux_abi,environment,snapshot,build_dir,cargo_home,sysroot,epoch)
            abi_data=linux_abi.analyze(environment,build_dir/target/"release"/TARGETS[target])
            environment["runtime_smoke"]=linux_smoke(linux_abi,environment,build_dir/target/"release"/TARGETS[target],snapshot,nsl_source,root)
        else:
            env=os.environ.copy();env.update(CARGO_TARGET_DIR=str(build_dir),CARGO_INCREMENTAL="0",SOURCE_DATE_EPOCH=str(epoch),CARGO_ENCODED_RUSTFLAGS=f"--remap-path-prefix={snapshot}=/platform-source\x1f--remap-path-prefix={cargo_home}=/nsl-cargo")
            subprocess.run(["cargo","+1.99.1","build","--locked","--offline","--release","--target",target,"--manifest-path",str(snapshot/NATIVE/"Cargo.toml")],check=True,env=env,timeout=900)
        binary=(build_dir/target/"release"/TARGETS[target]).read_bytes()
        manifest=dict(format="NEX-NSL-PLATFORM-PROTECTED-WRITE-BUNDLE",schema_version="1.0",host_version="0.1.0",parent_write_shadow_admission_sha256=PARENT_ADMISSION,runtime_version="0.2.1",language_versions=["0.2"],ir_versions=["1.1"],semantics_profiles=["NSL-0.2-STRICT"],compatibility_corpus_sha256="b81e93a5987554185d70f1d1b85081b53c83b395adaade8d7400a20fa6f77385",mode="PROTECTED_WRITE_TEST_ONLY",primary="RUST_PROTECTED_TEST_ONLY",ordinary_primary="PYTHON",test_environment_required=True,live_write_provider=True,production_primary=False,
            source=dict(repository="nurigitdev/2607_nex_platform",commit=commit,tree=tree),source_files_sha256=files,
            core=dict(repository="nurigitdev/2608_nsl",commit=CORE,tree=CORE_TREE,parity_lock_sha256=PARITY),
            rust_toolchain="1.99.1",rustc_verbose=compiler_verbose,target=target,cargo_lock_sha256=files[NATIVE+"/Cargo.lock"],dependency_review=review,
            protocol=dict(job="1.0",protected_write="1.0",broker="1.0"),platform_abi=abi_data,build_environment=environment,
            binary=dict(filename=TARGETS[target],sha256=sha(binary),size_bytes=len(binary)))
        output.mkdir(parents=True,exist_ok=False)
        raw=canonical(manifest);(output/"protected-write-host-manifest.json").write_bytes(raw)
        (output/"protected-write-host-manifest.sha256").write_bytes((sha(raw)+"  protected-write-host-manifest.json\n").encode())
        (output/"rust-parity-lock.json").write_bytes(parity)
        path=output/TARGETS[target];path.write_bytes(binary);path.chmod(0o755)
        inspect(output,sha(raw))
        first=output.parent/"protected-write-host-bundle.tar";second=output.parent/"protected-write-host-repack.tar"
        tar_sha=transport(output,first,epoch)
        if transport(output,second,epoch)!=tar_sha:raise HostBundleError("transport reproduction failed")
        return dict(status="PASS",source=manifest["source"],target=target,manifest_sha256=sha(raw),binary_sha256=sha(binary),bundle_tar_sha256=tar_sha,transport_repack_identical=True)


PARENT_ADMISSION = "868180f94a3df20385c7205115b6af5f80cfd383d16d7e43a0902e11d744e81f"
PRIMARY_WHEEL = "a89ce5fde1a32749565ba0906a2f1faf1d440ff6db2dfc07c0b2a581378507cb"


def admit(entry_path, trusted_entry_sha256, bundles):
    """Return verified executable pins for explicit opt-in WRITE observational composition.

    The caller supplies an external admission digest. Metadata-only follow-up
    commits may retain the original producer only when all owned code matches.
    """
    if entry_path.is_symlink() or entry_path.is_junction() or not entry_path.is_file() or entry_path.stat().st_size>2_097_152:
        raise HostBundleError("admission input invalid")
    raw=entry_path.read_bytes()
    if len(trusted_entry_sha256)!=64 or sha(raw)!=trusted_entry_sha256:
        raise HostBundleError("trusted admission digest changed")
    entry=json.loads(raw)
    if (entry["format"]!="NEX-NSL-PLATFORM-PROTECTED-WRITE-ADMISSION" or entry["schema_version"]!="1.0"
        or entry["ordinary_primary"]!="PYTHON" or entry["test_environment_required"] is not True or entry["mode"]!="PROTECTED_WRITE_TEST_ONLY" or entry["primary"]!="RUST_PROTECTED_TEST_ONLY" or entry["production_primary"] is not False
        or entry["live_write_provider"] is not True or entry["parent_admission_sha256"]!=PARENT_ADMISSION
        or entry["python_primary_wheel_sha256"]!=PRIMARY_WHEEL or entry["parity_lock_sha256"]!=PARITY
        or set(entry["targets"])!=set(TARGETS) or set(bundles)!=set(TARGETS)):
        raise HostBundleError("admission scope changed")
    result={}
    owned={p:sha((ROOT/p).read_bytes()) for p in SOURCE_FILES}
    for target,directory in bundles.items():
        pin=entry["targets"][target]
        manifest=inspect(directory,pin["manifest_sha256"])
        if (manifest["target"]!=target or manifest["source"]!=entry["source"]
            or manifest["source_files_sha256"]!=owned or manifest["binary"]["sha256"]!=pin["binary_sha256"]):
            raise HostBundleError("admission source/binary binding changed")
        result[target]=dict(executable=str(directory/TARGETS[target]),expected_binary_sha256="sha256:"+pin["binary_sha256"])
    return dict(status="PASS",mode="PROTECTED_WRITE_TEST_ONLY",primary="RUST_PROTECTED_TEST_ONLY",ordinary_primary="PYTHON",test_environment_required=True,live_write_provider=True,executables=result)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--commit",required=True);p.add_argument("--target",choices=TARGETS,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--nsl-source",type=Path,required=True)
    a=p.parse_args()
    try:
        report=build(a.commit,a.target,a.output.resolve(),a.nsl_source.resolve())
        (a.output.parent/"bundle-report.json").write_bytes(canonical(report));print(json.dumps(report,sort_keys=True))
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError,tarfile.TarError):
        print("R14-S04 host bundle rejected",file=sys.stderr);raise SystemExit(1)
