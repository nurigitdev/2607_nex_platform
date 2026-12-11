"""Old admissions retain their original source context and immutable entries."""
import hashlib
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BASE = "7d78a7b6aa2ef041bf8337bfd6028d57c8a7ef18"


def blob(path):
    return subprocess.check_output(["git", "-C", str(ROOT), "show", BASE + ":" + path])


def test_original_native_admission_inventory_and_source_are_unchanged():
    sys.path.insert(0, str(ROOT / "scripts/deployment"))
    import nsl_native_primary_bundle as original
    assert len(original.SOURCE_FILES) == 660
    for path in original.SOURCE_FILES:
        assert (ROOT / path).read_bytes() == blob(path), path


def test_existing_lock_entries_and_production_contact_policy_are_unchanged():
    paths = subprocess.check_output(["git", "-C", str(ROOT), "ls-tree", "-r", "--name-only", BASE, "deployment/locks"]).decode().splitlines()
    assert len(paths) == 56
    for path in [*paths, "deployment/environments/production.yaml"]:
        assert (ROOT / path).read_bytes() == blob(path), path
    path = "deployment/locks/nsl-rust-native-primary-v1-8e4906e2b0e485a1ee90e65b42a4bcfd3ed6caab.json"
    assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == "7db6ffe8fdb833df5035c09d46bbf178d92dcdaad141407be6eb1f05b52c2896"
