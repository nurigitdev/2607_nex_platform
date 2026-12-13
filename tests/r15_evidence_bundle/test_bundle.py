"""Exact allowlist, bounded reads, deterministic metadata and safe publication."""
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest

from r15_evidence_bundle import bundle as m

ROOT = Path(__file__).resolve().parents[2]
NSL = Path(os.environ.get("NEX_LOCAL_EVIDENCE_NSL_ROOT", "/ddrive/2608_nsl"))
SCRIPT = ROOT / "scripts/quality/r15_evidence_bundle/bundle.py"
OUTPUT = "reports/r15-evidence-bundle/result.zip"


class Memory:
    def __init__(self, files):
        self.files = dict(files)
        self.reads = []

    def read(self, path):
        self.reads.append(path)
        value = self.files[path]
        if isinstance(value, Exception):
            raise value
        return value


@pytest.fixture(scope="module")
def snapshot():
    platform = {source: (ROOT / source).read_bytes() for source, _, _ in m.SOURCES.values()}
    nsl = {path: (NSL / path).read_bytes() for path in m.BASELINES}
    m.build(Memory(platform), Memory(nsl))
    return platform, nsl


@pytest.fixture
def roots(tmp_path, snapshot):
    result = []
    for name, files in zip(("platform", "nsl"), snapshot):
        root = tmp_path / name
        root.mkdir()
        for path, raw in files.items():
            target = root / path;target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        result.append(root)
    return result


def held(record):
    assert record["operating_status"] == m.OPERATING
    assert record["production_authorization"] is False
    if record.get("bundle_status") != "ERROR":
        for key in ("acceptance_status_changed", "configuration_changed",
                    "operating_references_resolved", "network_verification_performed",
                    "runtime_or_provider_executed"):
            assert record[key] is False


def test_exact_members_raw_bytes_hashes_and_fixed_zip_metadata(snapshot):
    platform, nsl = Memory(snapshot[0]), Memory(snapshot[1])
    raw, receipt = m.build(platform, nsl)
    held(receipt);assert receipt["payload_members"] == 4 and receipt["archive_members"] == 5
    assert receipt["sha256"] == m.sha(raw) and receipt["size_bytes"] == len(raw)
    assert set(platform.reads) == {row[0] for row in m.SOURCES.values()}
    assert set(nsl.reads) == set(m.BASELINES)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert archive.namelist() == sorted(["MANIFEST.json", *m.SOURCES])
        manifest_raw = archive.read("MANIFEST.json");manifest = json.loads(manifest_raw);held(manifest)
        assert receipt["manifest_sha256"] == m.sha(manifest_raw)
        assert manifest["manifest_self_hash_included"] is False
        assert len(manifest["members"]) == 4
        for row in manifest["members"]:
            source = m.SOURCES[row["path"]][0]
            content = archive.read(row["path"])
            assert content == snapshot[0][source]
            assert row["sha256"] == m.sha(content) and row["size_bytes"] == len(content)
        for info in archive.infolist():
            assert info.date_time == (1980, 1, 1, 0, 0, 0)
            assert info.create_system == 3 and info.compress_type == zipfile.ZIP_STORED
            assert info.external_attr >> 16 == stat.S_IFREG | 0o644
            assert info.extra == info.comment == b""
    assert m.build(Memory(snapshot[0]), Memory(snapshot[1])) == (raw, receipt)


def test_local_and_empty_cache_variants_remain_separate_and_qualified(snapshot):
    source = m.SOURCES["reports/local-evidence-review.json"][0]
    record = json.loads(snapshot[0][source])
    rows = [row for path, row in record["checks"].items() if path.startswith("platform:reports/")]
    assert len(rows) == 4
    outputs = []
    for available in (False, True):
        for row in rows:
            row["status"] = "MATCH" if available else "NOT_AVAILABLE"
            if available:row["observed_sha256"] = row["expected_sha256"]
            else:row.pop("observed_sha256", None)
        record["original_binary_cache_missing"] = 0 if available else 4
        files = dict(snapshot[0]);files[source] = m.canonical(record)
        assert m.sha(files[source]) in m.SOURCES["reports/local-evidence-review.json"][1]
        outputs.append(m.build(Memory(files), Memory(snapshot[1]))[0])
    assert outputs[0] != outputs[1]


def test_extra_files_and_internal_references_are_never_collected(snapshot):
    files = dict(snapshot[0]);files.update({
        ".env": b"DO-NOT-EXPORT", "handoff.yaml": b"DO-NOT-EXPORT",
        "reports/r15-input-form/checkpoint.log": b"DO-NOT-EXPORT",
        "deployment/security/protected.yaml": b"DO-NOT-EXPORT",
    })
    platform = Memory(files);raw, _ = m.build(platform, Memory(snapshot[1]))
    assert b"DO-NOT-EXPORT" not in raw
    assert not any(name in platform.reads for name in (".env", "handoff.yaml"))


@pytest.mark.parametrize("member", list(m.SOURCES))
def test_unqualified_or_missing_evidence_fails_before_any_archive(snapshot, member, monkeypatch):
    files = dict(snapshot[0]);source = m.SOURCES[member][0]
    files[source] = b'{"production_authorization":true,"secret":"DO-NOT-DISCLOSE"}'
    original = m.decode
    def forbidden(raw):
        if raw == files[source]:
            pytest.fail("unqualified bytes reached JSON parser")
        return original(raw)
    monkeypatch.setattr(m, "decode", forbidden)
    with pytest.raises(m.BundleError, match="UNQUALIFIED_EVIDENCE_BYTES"):
        m.build(Memory(files), Memory(snapshot[1]))
    files[source] = m.BundleError("LOCAL_READ_ERROR")
    with pytest.raises(m.BundleError):m.build(Memory(files), Memory(snapshot[1]))


@pytest.mark.parametrize("path", list(m.BASELINES))
def test_frozen_baseline_mismatch_stops_before_report_read(snapshot, path):
    files = dict(snapshot[1]);files[path] += b" "
    platform = Memory(snapshot[0])
    with pytest.raises(m.BundleError, match="FROZEN_BASELINE_MISMATCH"):
        m.build(platform, Memory(files))
    assert platform.reads == []


@pytest.mark.parametrize("member", list(m.SOURCES))
def test_forged_operating_status_and_wrong_exact_types_are_refused(snapshot, member):
    record = json.loads(snapshot[0][m.SOURCES[member][0]])
    for key, value in (("production_authorization", True), ("production_authorization", 0),
                       ("operating_status", {**m.OPERATING, "r15_s04": "READY"})):
        bad = deepcopy(record);bad[key] = value
        with pytest.raises(m.BundleError, match="EVIDENCE_SCOPE_MISMATCH"):m.scope(member, bad)


@pytest.mark.parametrize("name", ["", "../x", "/x", "a/../b", "a//b", "a/./b",
                                    r"C:\x", "https://x/a", "a\0b", "a"*257])
def test_relative_names_reject_escape_and_ambiguous_paths(name):
    with pytest.raises(m.BundleError):m.relative(name)


@pytest.mark.parametrize("name", ["", "config.zip", "../report.zip",
    "reports/r15-evidence-bundle/../other.zip", "reports/r15-evidence-bundle/.zip",
    "reports/r15-evidence-bundle/x.json", "reports/r15-evidence-bundle/sub/x.zip",
    "reports/r15-evidence-bundle/CON.zip", "reports/r15-evidence-bundle/lpt9.x.zip",
    "reports/r15-evidence-bundle/secret:token.zip"])
def test_output_is_one_portable_zip_basename_in_fixed_report_directory(name):
    with pytest.raises(m.BundleError):m.output_name(name)


@pytest.mark.parametrize("length", [0, 1, 79, 80, 81])
def test_output_basename_boundaries(length):
    name = "reports/r15-evidence-bundle/" + "a"*length + ".zip"
    if 1 <= length <= 80:assert m.output_name(name) == name
    else:
        with pytest.raises(m.BundleError):m.output_name(name)


@pytest.mark.parametrize("root", ["https://DO-NOT-CONTACT/root", "//DO-NOT-CONTACT/root",
                                    r"\\DO-NOT-CONTACT\root", "relative/root", "/a/../b"])
def test_nonlocal_or_ambiguous_roots_fail_before_filesystem_access(root, monkeypatch):
    def forbidden(*args, **kwargs):pytest.fail("nonlocal root reached filesystem")
    monkeypatch.setattr(Path, "lstat", forbidden)
    with pytest.raises(m.BundleError):m.LocalDirectory(root)


def test_missing_or_file_roots_and_missing_or_file_parents_fail(tmp_path):
    with pytest.raises(m.BundleError):m.LocalDirectory(tmp_path/"absent")
    file = tmp_path/"file";file.write_bytes(b"x")
    with pytest.raises(m.BundleError):m.LocalDirectory(file)
    directory = m.LocalDirectory(tmp_path)
    for name in ("absent/file", "file/child"):
        with pytest.raises(m.BundleError):directory.read(name)
    with pytest.raises(m.BundleError):directory.read("absent")
    with pytest.raises(m.BundleError):directory.read(".")
    (tmp_path/"dir").mkdir()
    with pytest.raises(m.BundleError, match="NOT_REGULAR_FILE"):directory.read("dir")


def test_source_parent_root_and_output_links_do_not_follow_targets(tmp_path):
    outside = tmp_path/"outside";outside.mkdir();(outside/"file").write_bytes(b"protected")
    root = tmp_path/"root";root.mkdir();directory = m.LocalDirectory(root)
    (root/"linked").symlink_to(outside, target_is_directory=True)
    with pytest.raises(m.BundleError):m.LocalDirectory(root/"linked")
    with pytest.raises(m.BundleError):directory.read("linked/file")
    (root/"file").symlink_to(outside/"file")
    with pytest.raises(m.BundleError):directory.read("file")
    (root/"reports").symlink_to(outside, target_is_directory=True)
    with pytest.raises(m.BundleError):m.publish(directory, OUTPUT, b"bundle")
    assert (outside/"file").read_bytes() == b"protected"
    assert sorted(p.name for p in outside.iterdir()) == ["file"]


def test_junction_predicate_and_existing_output_directory_are_refused(tmp_path, monkeypatch):
    root = tmp_path/"root";root.mkdir();(root/"junction").mkdir()
    directory = m.LocalDirectory(root)
    original = Path.is_junction
    monkeypatch.setattr(Path, "is_junction", lambda path: path.name == "junction" or original(path))
    with pytest.raises(m.BundleError):directory.read("junction/file")
    path = directory.path(OUTPUT, create_parents=True);path.mkdir()
    with pytest.raises(m.BundleError):m.publish(directory, OUTPUT, b"bundle")


@pytest.mark.parametrize("size", [0, 1, 2, 3, 4])
def test_regular_file_size_boundaries(tmp_path, monkeypatch, size):
    monkeypatch.setattr(m, "MAX_FILE_BYTES", 3)
    (tmp_path/"x").write_bytes(b"x"*size);directory = m.LocalDirectory(tmp_path)
    if 1 <= size <= 3:assert directory.read("x") == b"x"*size
    else:
        with pytest.raises(m.BundleError, match="FILE_BYTES_LIMIT"):directory.read("x")


def test_total_read_budget_and_changing_file_identity_are_checked(tmp_path, monkeypatch):
    (tmp_path/"x").write_bytes(b"xx");directory = m.LocalDirectory(tmp_path)
    directory.remaining = 2;assert directory.read("x") == b"xx"
    with pytest.raises(m.BundleError, match="TOTAL_BYTES_LIMIT"):directory.read("x")
    original = os.fstat
    def wrong(fd):
        info = original(fd)
        return SimpleNamespace(st_dev=info.st_dev+1, st_ino=info.st_ino)
    monkeypatch.setattr(os, "fstat", wrong)
    with pytest.raises(m.BundleError, match="FILE_CHANGED_DURING_READ"):
        m.LocalDirectory(tmp_path).read("x")


@pytest.mark.parametrize("mode", ["file_limit", "budget", "size"])
def test_file_growth_and_short_read_are_not_accepted(tmp_path, monkeypatch, mode):
    (tmp_path/"x").write_bytes(b"xx");directory = m.LocalDirectory(tmp_path)
    monkeypatch.setattr(m, "MAX_FILE_BYTES", 3)
    if mode == "budget":directory.remaining = 2
    original = os.fdopen
    class Changed:
        def __init__(self, fd, mode):self.stream = original(fd, mode)
        def __enter__(self):return self
        def __exit__(self, *args):self.stream.close()
        def fileno(self):return self.stream.fileno()
        def read(self, count):return b"xxxx" if mode == "file_limit" else b"xxx" if mode == "budget" else b"x"
    monkeypatch.setattr(os, "fdopen", Changed)
    with pytest.raises(m.BundleError):directory.read("x")


@pytest.mark.parametrize("raw", [b"", b"[]", b"\xff", b"{", b'{"x":1,"x":2}',
    b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e9999}',
    b'{"x":'+b"1"*4301+b"}", b"["*100+b"0"+b"]"*100])
def test_json_boundaries_and_ambiguous_metadata_are_controlled(raw):
    with pytest.raises(m.BundleError):m.decode(raw)


def test_json_node_and_byte_limits_are_inclusive(monkeypatch):
    raw = b'{"ok":true}'
    monkeypatch.setattr(m, "MAX_FILE_BYTES", len(raw));assert m.decode(raw) == {"ok": True}
    with pytest.raises(m.BundleError):m.decode(raw+b" ")
    monkeypatch.setattr(m, "MAX_FILE_BYTES", 524288)
    with pytest.raises(m.BundleError):m.decode(json.dumps({"x":[0]*30_000}).encode())
    with pytest.raises(m.BundleError):m.decode("not bytes")


def test_archive_limit_rejects_complete_bytes_before_publication(snapshot, monkeypatch):
    monkeypatch.setattr(m, "MAX_ARCHIVE_BYTES", 1)
    with pytest.raises(m.BundleError, match="ARCHIVE_BYTES_LIMIT"):
        m.build(Memory(snapshot[0]), Memory(snapshot[1]))


def test_atomic_publication_preserves_old_bytes_on_failure_and_has_no_sidecar(tmp_path, monkeypatch):
    directory = m.LocalDirectory(tmp_path)
    m.publish(directory, OUTPUT, b"old")
    path = tmp_path/OUTPUT;assert path.read_bytes() == b"old"
    def broken(*args):raise OSError("DO-NOT-DISCLOSE")
    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(m.BundleError, match="ARCHIVE_WRITE_ERROR"):
        m.publish(directory, OUTPUT, b"new")
    assert path.read_bytes() == b"old"
    assert sorted(p.name for p in path.parent.iterdir()) == ["result.zip"]
    with pytest.raises(m.BundleError):m.publish(directory, "configuration.json", b"new")


def test_cleanup_failure_is_controlled_and_preserves_previous_bundle(tmp_path, monkeypatch):
    directory = m.LocalDirectory(tmp_path);m.publish(directory, OUTPUT, b"old")
    path = tmp_path/OUTPUT
    def broken(*args):raise OSError("DO-NOT-DISCLOSE")
    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", broken)
        patch.setattr(Path, "unlink", broken)
        with pytest.raises(m.BundleError, match="ARCHIVE_CLEANUP_ERROR"):
            m.publish(directory, OUTPUT, b"new")
    assert path.read_bytes() == b"old"
    temporary = list(path.parent.glob(".bundle-*"));assert len(temporary) == 1
    temporary[0].unlink()


def test_help_is_fixed_and_never_reads_a_root(capsys):
    with pytest.raises(SystemExit) as error:m.main(["--help"])
    assert error.value.code == 0
    assert "r15-evidence-bundle" in capsys.readouterr().out


def test_cli_creates_two_equal_archives_and_safe_receipts(roots):
    platform, nsl = roots;results = []
    for name in ("one", "two"):
        output = f"reports/r15-evidence-bundle/{name}.zip"
        call = subprocess.run([sys.executable, "-I", "-B", str(SCRIPT),
            "--platform-root", str(platform), "--nsl-root", str(nsl), "--output", output],
            capture_output=True)
        assert call.returncode == 0 and call.stderr == b""
        receipt = json.loads(call.stdout);held(receipt)
        assert b"\r" not in call.stdout and call.stdout.endswith(b"\n")
        results.append(((platform/output).read_bytes(), call.stdout))
    assert results[0] == results[1]


def test_failed_collection_does_not_create_output_or_replace_old_bundle(roots):
    platform, nsl = roots
    old = platform/OUTPUT;old.parent.mkdir(parents=True);old.write_bytes(b"old")
    source = next(iter(m.SOURCES.values()))[0];(platform/source).write_bytes(b"DO-NOT-DISCLOSE")
    out = io.BytesIO()
    assert m.main(["--platform-root", str(platform), "--nsl-root", str(nsl),
                   "--output", OUTPUT], destination=out) == 1
    assert old.read_bytes() == b"old" and b"DO-NOT-DISCLOSE" not in out.getvalue()
    held(json.loads(out.getvalue()))


def test_invalid_cli_and_output_failures_never_echo_arguments(roots):
    out = io.BytesIO()
    assert m.main(["--DO-NOT-DISCLOSE"], destination=out) == 1
    assert b"DO-NOT-DISCLOSE" not in out.getvalue()
    platform, nsl = roots
    class Broken:
        def write(self, raw):raise OSError("DO-NOT-DISCLOSE")
    assert m.main(["--platform-root", str(platform), "--nsl-root", str(nsl),
                   "--output", OUTPUT], destination=Broken()) == 2


def test_network_and_process_ports_are_not_used_during_collection(snapshot, monkeypatch):
    def forbidden(*args, **kwargs):pytest.fail("unexpected external port")
    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    raw, receipt = m.build(Memory(snapshot[0]), Memory(snapshot[1]));held(receipt)
    assert raw.startswith(b"PK")
