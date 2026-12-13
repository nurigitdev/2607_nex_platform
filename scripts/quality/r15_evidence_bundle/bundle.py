"""Collect four fixed-digest offline evidence records into a deterministic ZIP.

No discovery, reference resolution, network, runtime execution or operating
acceptance. Output is restricted to reports/r15-evidence-bundle/*.zip.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tempfile
import zipfile

ORACLE = "28a949ec96581cbdc52c8133527b23bb5b72ee0a"
CORE = "8352c9eefd89d28ca242198fc2d14316a342b5fd"
ORACLE_LOCK = "0fa65de90dd3fb1742e51754615cd14bfab371128e92338d985191648d1d37ce"
PARITY_LOCK = "0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074"
OPERATING = {
    "r15_s02": "INCOMPLETE",
    "r15_s03": "OPERATING_ACCEPTANCE_DEFERRED",
    "r15_s04": "NOT_READY",
}
MAX_FILE_BYTES = 524_288
MAX_TOTAL_BYTES = 2_097_152
MAX_ARCHIVE_BYTES = 3_145_728
# Independently pinned qualified bytes. Records cannot authorise their own
# replacement or add files through their internal paths, URLs or digests.
SOURCES = {
    "reports/local-evidence-review.json": (
        "reports/r15-local-evidence/review.json",
        frozenset((
            "f7648d653f249c9e09079bb99c2a34f7eeb4602ed094cb8f8f1b6930ce64a443",
            "fac0ec13d60c511b4318e355b9861e481b3a2692c0116c278086dfe3d28af189",
        )),
        "QUALIFIED_OFFLINE_INVENTORY",
    ),
    "reports/synthetic-input-form-review.json": (
        "reports/r15-input-form/first.json",
        frozenset(("1070ab2ecb5a44f202a0296088d38a633d4ae892f2c7f74e4da82bf9a83cd38b",)),
        "QUALIFIED_SYNTHETIC_FORM_ONLY",
    ),
    "validation/local-evidence-review.json": (
        "docs/slices/r15_local_evidence_review_validation.json",
        frozenset(("43078d3a72d4727a06e5f8db785ed512765757f614ea58b077da40027aa1e3d5",)),
        "PINNED_HISTORICAL_VALIDATION",
    ),
    "validation/input-form-review.json": (
        "docs/slices/r15_offline_operating_input_form_validation.json",
        frozenset(("ecdc3f6877b46c61b29e79ab67fe099283b1eef955228e474d32a2b3c53f4002",)),
        "PINNED_HISTORICAL_VALIDATION",
    ),
}
BASELINES = {
    "rust-transition/baseline/python-oracle-lock.json": ORACLE_LOCK,
    "rust-transition/baseline/rust-parity-lock.json": PARITY_LOCK,
}


class BundleError(Exception):
    """Fixed error code only; never echo supplied paths or file contents."""

    def __init__(self, code):
        self.code = code


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"


def relative(name):
    if type(name) is not str or not 0 < len(name) <= 256 or "\\" in name or ":" in name:
        raise BundleError("UNSAFE_PATH")
    if any(ord(c) < 32 for c in name) or PurePosixPath(name).is_absolute():
        raise BundleError("UNSAFE_PATH")
    if any(part in ("", ".", "..") for part in name.split("/")):
        raise BundleError("UNSAFE_PATH")
    return name.split("/")


def output_name(name):
    if type(name) is not str or re.fullmatch(
        r"reports/r15-evidence-bundle/[A-Za-z0-9][A-Za-z0-9._-]{0,79}\.zip", name
    ) is None:
        raise BundleError("OUTPUT_LOCATION_REJECTED")
    stem = name.rsplit("/", 1)[-1].split(".", 1)[0].upper()
    if stem in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                *(f"LPT{i}" for i in range(1, 10))}:
        raise BundleError("OUTPUT_LOCATION_REJECTED")
    return name


def no_link(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or path.is_junction():
        raise BundleError("LOCAL_LINK_FORBIDDEN")
    return info


class LocalDirectory:
    """Explicit local workspace only; inspect link-free regular files."""

    def __init__(self, supplied):
        supplied = os.fspath(supplied)
        if supplied.startswith(("//", "\\\\")) or "://" in supplied:
            raise BundleError("LOCAL_ROOT_REQUIRED")
        path = Path(supplied)
        if not path.is_absolute() or ".." in path.parts:
            raise BundleError("LOCAL_ROOT_REQUIRED")
        try:
            cursor = Path(path.anchor)
            for part in path.parts[1:]:
                cursor /= part
                if not stat.S_ISDIR(no_link(cursor).st_mode):
                    raise BundleError("LOCAL_ROOT_UNAVAILABLE")
        except OSError:
            raise BundleError("LOCAL_ROOT_UNAVAILABLE") from None
        self.root = path
        self.remaining = MAX_TOTAL_BYTES

    def path(self, name, *, create_parents=False):
        parts = relative(name)
        cursor = self.root
        try:
            for part in parts[:-1]:
                cursor /= part
                try:
                    info = no_link(cursor)
                except FileNotFoundError:
                    if not create_parents:
                        raise
                    cursor.mkdir()
                    info = no_link(cursor)
                if not stat.S_ISDIR(info.st_mode):
                    raise BundleError("NOT_DIRECTORY")
            return cursor / parts[-1]
        except OSError:
            raise BundleError("LOCAL_PATH_UNAVAILABLE") from None

    def read(self, name):
        path = self.path(name)
        try:
            before = no_link(path)
            if not stat.S_ISREG(before.st_mode):
                raise BundleError("NOT_REGULAR_FILE")
            if not 0 < before.st_size <= MAX_FILE_BYTES:
                raise BundleError("FILE_BYTES_LIMIT")
            if before.st_size > self.remaining:
                raise BundleError("TOTAL_BYTES_LIMIT")
            flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(path, flags)
            with os.fdopen(fd, "rb") as stream:
                opened = os.fstat(stream.fileno())
                if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                    raise BundleError("FILE_CHANGED_DURING_READ")
                raw = stream.read(MAX_FILE_BYTES + 1)
                after = os.fstat(stream.fileno())
            self.remaining -= len(raw)
            if len(raw) > MAX_FILE_BYTES:
                raise BundleError("FILE_BYTES_LIMIT")
            if self.remaining < 0:
                raise BundleError("TOTAL_BYTES_LIMIT")
            if len(raw) != before.st_size or (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
                raise BundleError("FILE_CHANGED_DURING_READ")
            return raw
        except BundleError:
            raise
        except OSError:
            raise BundleError("LOCAL_READ_ERROR") from None


def decode(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_FILE_BYTES:
        raise BundleError("INVALID_JSON")
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise BundleError("INVALID_JSON")
            result[key] = value
        return result
    def reject(_):
        raise BundleError("INVALID_JSON")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=reject)
        pending = [(value, 1)]
        nodes = 0
        while pending:
            item, depth = pending.pop()
            nodes += 1
            if depth > 64 or nodes > 30_000:
                raise BundleError("JSON_STRUCTURE_LIMIT")
            if type(item) is float and not math.isfinite(item):
                raise BundleError("INVALID_JSON")
            children = item.values() if type(item) is dict else item if type(item) is list else ()
            if nodes + len(pending) + len(children) > 30_000:
                raise BundleError("JSON_STRUCTURE_LIMIT")
            pending.extend((child, depth + 1) for child in children)
        if type(value) is not dict:
            raise BundleError("INVALID_JSON")
        return value
    except BundleError:
        raise
    except (ValueError, UnicodeError, RecursionError):
        raise BundleError("INVALID_JSON") from None


def require(record, key, expected):
    actual = record.get(key)
    if type(actual) is not type(expected) or actual != expected:
        raise BundleError("EVIDENCE_SCOPE_MISMATCH")


def scope(member, record):
    require(record, "operating_status", OPERATING)
    require(record, "production_authorization", False)
    if member.startswith("validation/") or member == "reports/local-evidence-review.json":
        require(record, "oracle_commit", ORACLE)
        require(record, "core_commit", CORE)
        require(record, "parity_lock_sha256", PARITY_LOCK)
    if member.startswith("validation/"):
        require(record, "production_contact", False)
        require(record, "slice_completion_claimed", False)
        require(record, "oracle_lock_sha256", ORACLE_LOCK)
        expected = "R15-INPUT-FORM-01" if member.endswith("input-form-review.json") else "R15-LOCAL-EVIDENCE-01"
        require(record, "verification_id", expected)
    elif member == "reports/local-evidence-review.json":
        require(record, "local_evidence_status", "CONSISTENT")
        require(record, "findings", [])
        require(record, "operating_references_resolved", False)
        require(record, "network_verification_performed", False)
        require(record, "runtime_or_provider_executed", False)
    else:
        require(record, "format", "NEX-R15-OPERATING-INPUT-FORM-REVIEW")
        require(record, "form_status", "FORMAT_VALID")
        require(record, "input_values_returned", False)
        require(record, "configuration_changed", False)
        require(record, "operating_references_resolved", False)


def build(platform, nsl):
    for path, expected in sorted(BASELINES.items()):
        if sha(nsl.read(path)) != expected:
            raise BundleError("FROZEN_BASELINE_MISMATCH")
    payload = {}
    entries = []
    for member, (source, accepted, evidence_scope) in sorted(SOURCES.items()):
        raw = platform.read(source)
        digest = sha(raw)
        if digest not in accepted:
            raise BundleError("UNQUALIFIED_EVIDENCE_BYTES")
        scope(member, decode(raw))
        payload[member] = raw
        entries.append({"path": member, "sha256": digest, "size_bytes": len(raw),
                        "evidence_scope": evidence_scope})
    manifest = {
        "format": "NEX-R15-OFFLINE-EVIDENCE-BUNDLE", "schema_version": "1.0",
        "operating_status": dict(OPERATING), "production_authorization": False,
        "acceptance_status_changed": False, "operating_references_resolved": False,
        "configuration_changed": False, "network_verification_performed": False,
        "runtime_or_provider_executed": False,
        "oracle_commit": ORACLE, "core_commit": CORE,
        "oracle_lock_sha256": ORACLE_LOCK, "parity_lock_sha256": PARITY_LOCK,
        "members": entries,
        "manifest_self_hash_included": False,
        "scope": "QUALIFIED_OFFLINE_REPORTS_AND_HISTORICAL_VALIDATION_ONLY",
        "limitations": [
            "Not operating acceptance, current authority or current remote CI verification.",
            "No input forms, logs, configuration, binaries or referenced attachments included.",
            "Inventory binary-cache variants are separately pinned; their bytes remain distinct.",
            "Hashes provide integrity against a trusted digest; no signature or production admission.",
        ],
    }
    manifest_raw = canonical(manifest)
    payload["MANIFEST.json"] = manifest_raw
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED, allowZip64=False) as archive:
        for name, raw in sorted(payload.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            info.compress_type = zipfile.ZIP_STORED
            archive.writestr(info, raw)
    raw = stream.getvalue()
    if len(raw) > MAX_ARCHIVE_BYTES:
        raise BundleError("ARCHIVE_BYTES_LIMIT")
    receipt = {
        "bundle_status": "CREATED", "sha256": sha(raw), "size_bytes": len(raw),
        "manifest_sha256": sha(manifest_raw), "payload_members": len(entries),
        "archive_members": len(payload), "operating_status": dict(OPERATING),
        "production_authorization": False, "acceptance_status_changed": False,
        "operating_references_resolved": False, "configuration_changed": False,
        "network_verification_performed": False, "runtime_or_provider_executed": False,
    }
    return raw, receipt


def publish(platform, name, raw):
    output_name(name)
    path = platform.path(name, create_parents=True)
    temporary = None
    try:
        try:
            info = no_link(path)
        except FileNotFoundError:
            info = None
        if info is not None:
            if not stat.S_ISREG(info.st_mode):
                raise BundleError("OUTPUT_LOCATION_REJECTED")
        fd, temporary = tempfile.mkstemp(prefix=".bundle-", dir=path.parent)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
        os.replace(temporary, path)
    except BundleError:
        raise
    except OSError:
        raise BundleError("ARCHIVE_WRITE_ERROR") from None
    finally:
        try:
            if temporary is not None and Path(temporary).exists():
                Path(temporary).unlink()
        except OSError:
            raise BundleError("ARCHIVE_CLEANUP_ERROR") from None


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise BundleError("CLI_USAGE_ERROR")


def main(argv=None, *, destination=None):
    destination = sys.stdout.buffer if destination is None else destination
    parser = Parser(prog="r15-evidence-bundle", description=__doc__)
    parser.add_argument("--platform-root", default=str(Path(__file__).absolute().parents[3]))
    parser.add_argument("--nsl-root", required=True)
    parser.add_argument("--output", required=True)
    try:
        args = parser.parse_args(argv)
        output_name(args.output)
        platform, nsl = LocalDirectory(args.platform_root), LocalDirectory(args.nsl_root)
        raw, receipt = build(platform, nsl)
        publish(platform, args.output, raw)
        result, code = receipt, 0
    except BundleError as error:
        result = {"bundle_status": "ERROR", "code": error.code,
                  "operating_status": dict(OPERATING), "production_authorization": False}
        code = 1
    try:
        destination.write(canonical(result))
    except OSError:
        return 2
    return code


if __name__ == "__main__":
    raise SystemExit(main())
