from copy import deepcopy
import io
import json
from pathlib import Path

import pytest

from r15_s02_read_support import admission, harness
from nex_nsl_production.model import canonical, LimitedPrimaryError
from nex_nsl_production.read_admission import admit, sha, file_bytes, document


@pytest.fixture
def entry(tmp_path):
    a, raw = admission(tmp_path / "bundle")
    return a, json.loads(raw)


@pytest.mark.parametrize("field,value", [("format", "bad"), ("schema_version", "2.0"), ("realm", "production"), ("production_admission", True), ("source_commit", "x" * 40), ("source_commit", 1), ("producer_run_id", True), ("producer_run_id", 0), ("core_commit", "0" * 40), ("oracle_commit", "0" * 40), ("parity_lock_sha256", "0" * 64), ("python_wheel_sha256", "0" * 64), ("parent_admission_sha256", "0" * 64), ("selection", {}), ("bounds", {}), ("targets", {}), ("targets", None)])
def test_entry_identity_producer_and_full_target_set_are_mandatory(entry, field, value):
    a, data = entry
    data[field] = value
    raw = canonical(data)
    with pytest.raises(LimitedPrimaryError): admit(raw, sha(raw), a.bundle, a.target)


@pytest.mark.parametrize("name", ["sidecar", "parity", "manifest", "extra", "binary", "missing"])
def test_original_bundle_members_are_exact_and_hash_bound(entry, name):
    a, data = entry
    files = dict(sidecar="limited-read-manifest.sha256", parity="rust-parity-lock.json", manifest="limited-read-manifest.json", extra="unexpected", binary="nex-nsl-limited-read-host.exe" if a.target.endswith("msvc") else "nex-nsl-limited-read-host")
    if name == "missing": (a.bundle / "limited-read-manifest.json").unlink()
    else: (a.bundle / files[name]).write_bytes(b"changed")
    raw = canonical(data)
    with pytest.raises(LimitedPrimaryError): admit(raw, sha(raw), a.bundle, a.target)


@pytest.mark.parametrize("field,value", [("profile", "DEV_TEST_RUST_PRIMARY"), ("realm", "production"), ("rust_toolchain", "stable"), ("source_commit", "0" * 40), ("target", "other"), ("dependency_review", {}), ("source_files_sha256", {}), ("binary", {}), ("format", "other"), ("schema_version", "2.0")])
def test_even_rehashed_manifest_must_match_its_admission(entry, field, value):
    a, data = entry
    p = a.bundle / "limited-read-manifest.json"
    m = json.loads(p.read_bytes()); m[field] = value
    raw = canonical(m); p.write_bytes(raw)
    pin = sha(raw)
    (a.bundle / "limited-read-manifest.sha256").write_bytes((pin + "  limited-read-manifest.json\n").encode())
    data["targets"][a.target]["manifest_sha256"] = pin
    raw = canonical(data)
    with pytest.raises(LimitedPrimaryError): admit(raw, sha(raw), a.bundle, a.target)


@pytest.mark.parametrize("field,value", [("skill_id", "MYBEE.D04.JOURNAL_POSTING"), ("contracts", {}), ("operations", ["UPDATE"]), ("max_new_jobs", 9), ("max_new_jobs", 11), ("max_inflight", 2), ("expires_at", "2026-12-11T01:29:59+00:00"), ("admission_sha256", "0" * 64), ("producer_commit", "0" * 40)])
def test_published_descriptor_must_keep_approved_selection_and_limits(entry, tmp_path, field, value):
    a, _ = entry
    h = harness(tmp_path, a)
    d = deepcopy(h.d); d[field] = value
    with pytest.raises(LimitedPrimaryError): a.verify_descriptor(d)
    h.engine.dispose()


def test_file_bounds_links_growth_and_io_failures(tmp_path, monkeypatch):
    p = tmp_path / "member"
    for n in (0, 1, 7, 8, 9):
        p.write_bytes(b"x" * n)
        if 0 < n <= 8: assert file_bytes(p, 8) == b"x" * n
        else:
            with pytest.raises(LimitedPrimaryError): file_bytes(p, 8)
    with pytest.raises(LimitedPrimaryError): file_bytes(tmp_path, 8)
    p.write_bytes(b"12345678")
    monkeypatch.setattr(Path, "open", lambda *args, **kw: io.BytesIO(b"123456789"))
    with pytest.raises(LimitedPrimaryError): file_bytes(p, 8)
    def broken(*args, **kw): raise OSError("private path detail")
    monkeypatch.setattr(Path, "open", broken)
    with pytest.raises(LimitedPrimaryError): file_bytes(p, 8)


@pytest.mark.parametrize("raw", [b"", b"{", b'{"x":1,"x":2}', b'{"password":"synthetic-hidden"}', b'{"x":NaN}', b'{"x":1.0}'])
def test_admission_documents_are_bounded_canonical_and_credential_free(raw):
    with pytest.raises(LimitedPrimaryError): document(raw)


def test_boolean_values_cannot_impersonate_integer_limits_or_boolean_flags(entry):
    a, data = entry
    data["bounds"]["max_inflight"] = True
    raw = canonical(data)
    with pytest.raises(LimitedPrimaryError): admit(raw, sha(raw), a.bundle, a.target)

    data["bounds"]["max_inflight"] = 1
    path = a.bundle / "limited-read-manifest.json"
    m = json.loads(path.read_bytes()); m["production_admission"] = 0
    manifest = canonical(m); path.write_bytes(manifest)
    pin = sha(manifest)
    (a.bundle / "limited-read-manifest.sha256").write_bytes((pin + "  limited-read-manifest.json\n").encode())
    data["targets"][a.target]["manifest_sha256"] = pin
    raw = canonical(data)
    with pytest.raises(LimitedPrimaryError): admit(raw, sha(raw), a.bundle, a.target)


def test_runtime_source_and_loaded_module_origin_are_bound_to_manifest(entry, monkeypatch):
    import nex_nsl_read_transport
    a, data = entry
    p = a.bundle / "limited-read-manifest.json"
    m = json.loads(p.read_bytes())
    name = "services/nsl-production/nex_nsl_production/read_primary.py"
    m["source_files_sha256"][name] = "0" * 64
    manifest=canonical(m);p.write_bytes(manifest);pin=sha(manifest)
    (a.bundle/"limited-read-manifest.sha256").write_bytes((pin+"  limited-read-manifest.json\n").encode())
    data["targets"][a.target]["manifest_sha256"]=pin;raw=canonical(data)
    with pytest.raises(LimitedPrimaryError,match="source_context"):admit(raw,sha(raw),a.bundle,a.target)
    monkeypatch.setattr(nex_nsl_read_transport,"__file__","unadmitted-copy.py")
    with pytest.raises(LimitedPrimaryError,match="module_origin"):a.runtime_context()
