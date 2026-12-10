"""R14-S01: exact, additive Rust candidate admission; does not enable execution."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
SOURCE = "8352c9eefd89d28ca242198fc2d14316a342b5fd"
TREE = "dd7653766cf3f7ade750cc3369aa8d91ca55e679"
ORACLE = "28a949ec96581cbdc52c8133527b23bb5b72ee0a"
PARITY_COMMIT = "3100ccf58ff70658e3bc08f4670af2f9895ad8ae"
PARITY_SHA256 = "0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074"
REFERENCES = ROOT / "deployment/locks/rust" / SOURCE
LOCK = ROOT / "deployment/locks" / f"nsl-rust-v0.2.1-{SOURCE}.json"
TARGETS = {"x86_64-unknown-linux-gnu": "nsl-rs-runner", "x86_64-pc-windows-msvc": "nsl-rs-runner.exe"}
MAX_JSON = 2 * 1024 * 1024
MAX_JSON_DEPTH = 64
MAX_BINARY = 128 * 1024 * 1024
# Exact historical Git blob bytes; these admissions are not the Oracle wheel.
HISTORICAL_WHEELS = {
    "nsl-v0.1-wheel.json": "316ae0d3bd426ebe9d50ae5313ac641439b62f0f02549c6feffc4bab8e85ed14",
    "nsl-v0.2-wheel.json": "1bf3bee5cf0f921d1d125fe9cd61f61e9405453d61bd448fb8e5655b830f9a66",
    "nsl-v0.2.1-wheel.json": "7efa6376602f1c89951657ba170a51ae7157189a0f46e607cebbb9ef949964ea"
}


class RustAdmissionError(ValueError):
    pass


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(value: object) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError, UnicodeError) as exc:
        raise RustAdmissionError("admission: invalid JSON value") from exc


def parse(raw: bytes) -> dict:
    if not 0 < len(raw) <= MAX_JSON:
        raise RustAdmissionError("json: size outside limit")
    depth = 0
    quoted = escaped = False
    for byte in raw:
        if quoted:
            if escaped:
                escaped = False
            elif byte == 92:
                escaped = True
            elif byte == 34:
                quoted = False
        elif byte == 34:
            quoted = True
        elif byte in (91, 123):
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise RustAdmissionError("json: nesting outside limit")
        elif byte in (93, 125):
            depth -= 1
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise RustAdmissionError("json: duplicate field")
            result[key] = value
        return result
    def constant(_):
        raise RustAdmissionError("json: nonfinite value")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant)
    except (ValueError, RecursionError, UnicodeError) as exc:
        raise RustAdmissionError("json: invalid document") from exc
    if not isinstance(value, dict):
        raise RustAdmissionError("json: object required")
    return value


def read_regular(path: Path, maximum: int) -> bytes:
    try:
        if path.is_symlink() or path.is_junction() or not path.is_file() or path.stat().st_size > maximum:
            raise RustAdmissionError("file: bounded regular file required")
        with path.open("rb") as stream:
            raw = stream.read(maximum + 1)
    except OSError as exc:
        raise RustAdmissionError("file: unavailable") from exc
    if not 0 < len(raw) <= maximum:
        raise RustAdmissionError("file: size outside limit")
    return raw


def reference_inputs() -> tuple[dict, dict, list]:
    raw = read_regular(REFERENCES / "rust-parity-lock.json", MAX_JSON)
    if sha(raw) != PARITY_SHA256:
        raise RustAdmissionError("parity_lock: digest mismatch")
    parity = parse(raw)
    if (parity["status"] != "FROZEN" or parity["rust"]["commit"] != SOURCE or parity["rust"]["tree"] != TREE
            or parity["python_oracle"]["commit"] != ORACLE or parity["production_primary"] is not False):
        raise RustAdmissionError("parity_lock: candidate identity mismatch")
    manifests = {}
    for target in TARGETS:
        data = parity["bundles"][target]
        raw = read_regular(REFERENCES / target / "runtime-manifest.json", MAX_JSON)
        if sha(raw) != data["manifest_sha256"]:
            raise RustAdmissionError("manifest: digest mismatch")
        manifests[target] = raw
    corpus = read_regular(REFERENCES / "compatibility-manifest.json", MAX_JSON)
    if sha(corpus) != parity["corpus"]["sha256"]:
        raise RustAdmissionError("corpus: digest mismatch")
    historical = []
    for name, digest in sorted(HISTORICAL_WHEELS.items()):
        raw = read_regular(ROOT / "deployment/locks" / name, MAX_JSON)
        if sha(raw) != digest:
            raise RustAdmissionError("historical_python_wheel: changed")
        wheel = parse(raw)
        historical.append(dict(path="deployment/locks/" + name, lock_sha256=digest,
            package_version=wheel["package_version"], source_revision=wheel["source_revision"], wheel_sha256=wheel["wheel_sha256"]))
    return parity, manifests, historical


def expected_admission() -> dict:
    parity, manifests, historical = reference_inputs()
    targets = {}
    for target, raw in manifests.items():
        manifest = parse(raw)
        data = parity["bundles"][target]
        targets[target] = dict(target_triple=target, binary=manifest["binary"],
            runtime_manifest_sha256=sha(raw), bundle_tar_sha256=data["bundle_tar_sha256"],
            artifact_zip_sha256=data["artifact_zip_sha256"], artifact_id=data["artifact_id"],
            platform_abi=manifest["platform_abi"], build_environment=manifest["build_environment"],
            runtime_manifest_path=f"deployment/locks/rust/{SOURCE}/{target}/runtime-manifest.json")
    return dict(schema_version="nsl_rust_runtime_admission.v1", slice="R14-S01", status="ADMITTED_CANDIDATE",
        repository=parity["repository"], source_commit=SOURCE, source_tree=TREE,
        rust_toolchain=parity["rust"]["toolchain"], cargo_lock_sha256=parity["rust"]["cargo_lock_sha256"],
        parity_lock=dict(repository=parity["repository"], commit=PARITY_COMMIT,
            path="rust-transition/baseline/rust-parity-lock.json", sha256=PARITY_SHA256),
        python_oracle=parity["python_oracle"], historical_python_wheels=historical,
        runtime=parity["versions"], compatibility_corpus=parity["corpus"], targets=targets,
        execution_enabled=False, production_primary=False, python_retirement=False)


def inspect_bundle(directory: Path, trusted_manifest: bytes, corpus_sha256: str) -> None:
    if directory.is_symlink() or directory.is_junction() or not directory.is_dir():
        raise RustAdmissionError("bundle: directory required")
    manifest = parse(trusted_manifest)
    filename = manifest["binary"]["filename"]
    if manifest["target_triple"] not in TARGETS or filename != TARGETS[manifest["target_triple"]]:
        raise RustAdmissionError("bundle.target: unsupported target or filename")
    names = {filename, "runtime-manifest.json", "runtime-manifest.sha256", "compatibility-manifest.json"}
    if {p.name for p in directory.iterdir()} != names:
        raise RustAdmissionError("bundle.members: missing or extra member")
    if read_regular(directory / "runtime-manifest.json", MAX_JSON) != trusted_manifest:
        raise RustAdmissionError("bundle.manifest: exact bytes mismatch")
    checksum = (sha(trusted_manifest) + "  runtime-manifest.json\n").encode("ascii")
    if read_regular(directory / "runtime-manifest.sha256", 256) != checksum:
        raise RustAdmissionError("bundle.manifest_checksum: mismatch")
    binary = read_regular(directory / filename, MAX_BINARY)
    if manifest["binary"] != dict(filename=filename, sha256=sha(binary), size_bytes=len(binary)):
        raise RustAdmissionError("bundle.binary: digest or size mismatch")
    if sha(read_regular(directory / "compatibility-manifest.json", MAX_JSON)) != corpus_sha256:
        raise RustAdmissionError("bundle.corpus: digest mismatch")


def admit_bundles(bundles: dict[str, Path]) -> dict:
    if set(bundles) != set(TARGETS):
        raise RustAdmissionError("bundle.targets: exactly both admitted targets required")
    parity, manifests, _ = reference_inputs()
    for target, directory in bundles.items():
        inspect_bundle(directory, manifests[target], parity["corpus"]["sha256"])
    return expected_admission()


def verify_record(record: dict) -> None:
    if canonical(record) != canonical(expected_admission()):
        raise RustAdmissionError("admission: exact frozen identity mismatch")


def publish(record: dict, destination: Path) -> None:
    verify_record(record)
    raw = json.dumps(record, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n"
    # Exclusive creation preserves every existing admission, even identical ones.
    with destination.open("xb") as stream:
        stream.write(raw)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", type=Path, help="root with both target/bundle directories")
    parser.add_argument("--write-lock", action="store_true", help="create the new immutable candidate entry")
    args = parser.parse_args(argv)
    try:
        if args.write_lock and args.bundle_root is None:
            raise RustAdmissionError("admission: bundle verification required before publication")
        if args.bundle_root is None:
            verify_record(parse(read_regular(LOCK, MAX_JSON)))
        else:
            record = admit_bundles({target: args.bundle_root / target for target in TARGETS})
            if args.write_lock:
                publish(record, LOCK)
        print(json.dumps(dict(slice="R14-S01", status="PASS", source_commit=SOURCE, oracle_commit=ORACLE,
            parity_lock_sha256=PARITY_SHA256, execution_enabled=False, production_primary=False), sort_keys=True))
        return 0
    except (RustAdmissionError, OSError, KeyError, TypeError) as exc:
        print("R14-S01 admission rejected: " + type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
