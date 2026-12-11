from copy import deepcopy
from pathlib import Path
import tarfile

import pytest

from r15_s02_read_support import ROOT
from limited_read_bundle import dependencies, transport, SOURCE_FILES, NATIVE
from admit_limited_read import verify_producer
from nex_nsl_production.read_admission import RUNTIME_FILES


def test_lock_origins_and_reproducible_transport_preserve_supply_chain(tmp_path):
    old = (ROOT / "native/nsl-read-shadow-host/Cargo.lock").read_bytes()
    new = (ROOT / NATIVE / "Cargo.lock").read_bytes()
    assert dependencies(new, old)["registry_packages"] == 55
    with pytest.raises(ValueError): dependencies(new.replace(b'checksum = "',b'checksum = "0',1),old)
    bundle = tmp_path / "bundle";bundle.mkdir()
    (bundle / "nex-nsl-limited-read-host").write_bytes(b"synthetic transport mode probe")
    (bundle / "limited-read-manifest.json").write_bytes(b"{}")
    first,second=tmp_path/"first.tar",tmp_path/"second.tar"
    assert transport(bundle,first,1)==transport(bundle,second,1)
    assert first.read_bytes()==second.read_bytes()
    with tarfile.open(first) as archive:
        member=archive.getmember("nex-nsl-limited-read-bundle/nex-nsl-limited-read-host")
        assert member.mode==0o755 and member.uid==member.gid==0
    with pytest.raises(ValueError): transport(bundle,first,1)
    assert set(RUNTIME_FILES.values()) <= set(SOURCE_FILES)
    assert "services/nsl-production/nex_nsl_production/read_primary.py" in SOURCE_FILES
    assert "native/nsl-limited-read-host/tests/d04.nso" in SOURCE_FILES


def producer():
    run=dict(head_sha="a"*40,conclusion="success",run_attempt=1,path=".github/workflows/nsl-limited-read-host.yml",repository=dict(full_name="nurigitdev/2607_nex_platform"))
    names=("historical-python","read-host (ubuntu-latest, 3.12.16, x86_64-unknown-linux-gnu)","read-host (windows-latest, 3.12.10, x86_64-pc-windows-msvc)")
    jobs=[dict(name=n,conclusion="success")for n in names]
    artifacts=[dict(name="limited-read-host-"+t,expired=False,digest="sha256:"+"1"*64)for t in ("x86_64-unknown-linux-gnu","x86_64-pc-windows-msvc")]
    return run,jobs,artifacts


def test_producer_requires_exact_source_jobs_and_original_artifacts():
    run,jobs,artifacts=producer();verify_producer(run,jobs,artifacts,"a"*40)
    for field,value in (("head_sha","b"*40),("conclusion","failure"),("run_attempt",2),("path","other.yml"),("repository",dict(full_name="other/repo"))):
        bad=deepcopy(run);bad[field]=value
        with pytest.raises(ValueError):verify_producer(bad,jobs,artifacts,"a"*40)
    with pytest.raises(ValueError):verify_producer(run,jobs[:-1],artifacts,"a"*40)
    bad=deepcopy(jobs);bad[0]["conclusion"]="failure"
    with pytest.raises(ValueError):verify_producer(run,bad,artifacts,"a"*40)
    for bad in (artifacts[:1],artifacts+artifacts, [dict(a,expired=True)for a in artifacts], [dict(a,digest="")for a in artifacts]):
        with pytest.raises(ValueError):verify_producer(run,jobs,bad,"a"*40)
