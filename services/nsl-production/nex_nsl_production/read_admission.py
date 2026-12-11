"""Externally pinned READ-only rehearsal admission; never a production grant."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sys

from .model import CORE, ORACLE, PARITY, PYTHON_WHEEL, canonical, exact, fail, instant, LimitedPrimaryError

PROFILE = "LIMITED_READ_PRIMARY"
TARGET = dict(skill_id="MYBEE.D12.PROJECT_WORK_CODE_CONTEXT", skill_version="1.0.0", semantic_hash="sha256:a3f4e3d97e646f5e7c8f7957cb1981fbabdc019b379c565c9d7759bfcd8fd13e", package_hash="sha256:a2397cc11559d882e11bfaaa4ecf742ab965158b1cbcebb8dc32bf0eaf477b9c", contract_hash="sha256:50990f91b45cecaca6897f57aa2b936e62519dfb19a8c4de8b164420d0c93cb5", tool_id="PROJECT.WORK_CODE_SET.GET", tool_version="1.0.0", required_scope="project:work-code:read")
BOUNDS = dict(operations=["READ"], window_seconds=1800, max_new_jobs=10, max_inflight=1)
BINARIES = {"x86_64-unknown-linux-gnu": "nex-nsl-limited-read-host", "x86_64-pc-windows-msvc": "nex-nsl-limited-read-host.exe"}
PARENT = "7db6ffe8fdb833df5035c09d46bbf178d92dcdaad141407be6eb1f05b52c2896"
ROOT = Path(__file__).resolve().parents[3]
RUNTIME_FILES = {
    "nex_nsl_production": "services/nsl-production/nex_nsl_production/__init__.py",
    **{"nex_nsl_production." + name: "services/nsl-production/nex_nsl_production/" + name + ".py" for name in ("model", "ledger", "read_admission", "read_primary")},
    "nex_nsl_read_host": "services/_shared/nex_nsl_read_host.py",
    "nex_nsl_read_transport": "services/_shared/nex_nsl_read_transport.py",
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def file_bytes(path, maximum):
    path = Path(path)
    if path.is_symlink() or path.is_junction() or not path.is_file() or not 0 < path.stat().st_size <= maximum:
        fail("$.admission.file")
    try:
        with path.open("rb") as stream:
            raw = stream.read(maximum + 1)
    except OSError:
        fail("$.admission.file")
    if not 0 < len(raw) <= maximum:
        fail("$.admission.bytes")
    return raw


def document(raw):
    from nex_nsl_read_transport import strict_json
    try:
        value = strict_json(raw)
        canonical(value)
        return value
    except (ValueError, TypeError, RecursionError):
        fail("$.admission.document")


@dataclass(frozen=True)
class ReadAdmission:
    _entry: bytes
    _manifest: bytes
    bundle: Path
    target: str

    @property
    def digest(self):
        return sha(self._entry)

    @property
    def source(self):
        return json.loads(self._entry)["source_commit"]

    def binary(self):
        expected = json.loads(self._manifest)["binary"]
        raw = file_bytes(self.bundle / BINARIES[self.target], 134_217_728)
        if len(raw) != expected["size_bytes"] or sha(raw) != expected["sha256"]:
            fail("$.admission.binary")
        return raw

    def runtime_context(self):
        declared = json.loads(self._manifest)["source_files_sha256"]
        for module_name, name in RUNTIME_FILES.items():
            path = ROOT / name
            if declared.get(name) != sha(file_bytes(path, 8_388_608)):
                fail("$.admission.source_context")
            module = sys.modules.get(module_name)
            if module is not None and Path(getattr(module, "__file__", "")).resolve() != path.resolve():
                fail("$.admission.module_origin")

    def verify_descriptor(self, value):
        if any(value[k] != TARGET[k] for k in ("skill_id", "skill_version", "semantic_hash", "package_hash")) or value["contracts"] != {TARGET["tool_id"]: TARGET["contract_hash"]}:
            fail("$.admission.selection")
        if value["operations"] != BOUNDS["operations"] or value["max_new_jobs"] != 10 or value["max_inflight"] != 1 or (instant(value["expires_at"]) - instant(value["activated_from"])).total_seconds() != 1800:
            fail("$.admission.bounds")
        if value["admission_sha256"] != self.digest or value["producer_commit"] != self.source:
            fail("$.admission.producer")
        self.runtime_context()
        self.binary()
        return dict(admission_sha256=self.digest, producer_commit=self.source, core_commit=CORE, parity_lock_sha256=PARITY, python_wheel_sha256=PYTHON_WHEEL)


def admit(raw, trusted_sha256, bundle, target, *, realm="rehearsal"):
    try:
        return _admit(raw, trusted_sha256, bundle, target, realm=realm)
    except LimitedPrimaryError:
        raise
    except Exception:
        raise LimitedPrimaryError("$.admission.input") from None


def _admit(raw, trusted_sha256, bundle, target, *, realm="rehearsal"):
    if realm != "rehearsal":
        fail("$.admission.production_inputs")
    if type(raw) is not bytes or sha(raw) != trusted_sha256 or target not in BINARIES:
        fail("$.admission.pin")
    entry = exact(document(raw), ("format", "schema_version", "realm", "production_admission", "source_commit", "core_commit", "oracle_commit", "parity_lock_sha256", "python_wheel_sha256", "parent_admission_sha256", "selection", "bounds", "producer_run_id", "targets"), "$.admission.fields")
    if (entry["format"] != "NEX-NSL-LIMITED-READ-ADMISSION" or entry["schema_version"] != "1.0" or entry["realm"] != "rehearsal" or entry["production_admission"] is not False or entry["core_commit"] != CORE or entry["oracle_commit"] != ORACLE or entry["parity_lock_sha256"] != PARITY or entry["python_wheel_sha256"] != PYTHON_WHEEL or entry["parent_admission_sha256"] != PARENT or canonical(entry["selection"]) != canonical(TARGET) or canonical(entry["bounds"]) != canonical(BOUNDS)):
        fail("$.admission.identity")
    if not isinstance(entry["source_commit"], str) or len(entry["source_commit"]) != 40 or any(c not in "0123456789abcdef" for c in entry["source_commit"]) or type(entry["producer_run_id"]) is not int or entry["producer_run_id"] < 1 or set(entry["targets"]) != set(BINARIES):
        fail("$.admission.producer")
    bundle = Path(bundle)
    if bundle.is_symlink() or bundle.is_junction() or not bundle.is_dir() or {p.name for p in bundle.iterdir()} != {BINARIES[target], "limited-read-manifest.json", "limited-read-manifest.sha256", "rust-parity-lock.json"}:
        fail("$.admission.inventory")
    manifest_raw = file_bytes(bundle / "limited-read-manifest.json", 2_097_152)
    pin = exact(entry["targets"][target], ("manifest_sha256", "binary_sha256", "binary_size_bytes", "bundle_tar_sha256"), "$.admission.target")
    if sha(manifest_raw) != pin["manifest_sha256"] or file_bytes(bundle / "limited-read-manifest.sha256", 256) != (pin["manifest_sha256"] + "  limited-read-manifest.json\n").encode() or sha(file_bytes(bundle / "rust-parity-lock.json", 8_388_608)) != PARITY:
        fail("$.admission.manifest")
    m = exact(document(manifest_raw), ("format", "schema_version", "profile", "realm", "production_admission", "source_commit", "source_files_sha256", "core_commit", "oracle_commit", "parity_lock_sha256", "python_wheel_sha256", "target", "rust_toolchain", "dependency_review", "selection", "bounds", "binary", "platform_abi", "build_environment"), "$.admission.manifest_fields")
    if any(canonical(m[k]) != canonical(entry[k]) for k in ("realm", "production_admission", "source_commit", "core_commit", "oracle_commit", "parity_lock_sha256", "python_wheel_sha256", "selection", "bounds")) or m["format"] != "NEX-NSL-LIMITED-READ-BUNDLE" or m["schema_version"] != "1.0" or m["profile"] != PROFILE or m["target"] != target or m["rust_toolchain"] != "1.99.1" or m["dependency_review"] != dict(registry_packages=55, changed_external_packages=[], core_revision=CORE):
        fail("$.admission.manifest_identity")
    if m["binary"] != dict(filename=BINARIES[target], sha256=pin["binary_sha256"], size_bytes=pin["binary_size_bytes"]) or not m["source_files_sha256"]:
        fail("$.admission.binary")
    result = ReadAdmission(raw, manifest_raw, bundle.resolve(), target)
    result.runtime_context()
    result.binary()
    return result
