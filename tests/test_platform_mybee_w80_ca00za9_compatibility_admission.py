"""Reviewed compatibility metadata only; never an installed HR activation grant."""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest
import yaml
from mybee_ax.compatibility import CompatibilityError, validate_platform_lock
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

ROOT = Path(__file__).resolve().parents[1]
ACTIVE = ROOT / "domains/mybee/compatibility/platform.lock.json"
RECEIPT = (
    ROOT / "contracts/admissions/mybee/w80_attendance_platform_compatibility.v1.json"
)
SNAPSHOT_REVISION = "2e81d0815a6165a41f7d14ec51b71e809dc23776"


def _hash(value):
    return "sha256:" + hashlib.sha256(value).hexdigest()


def _delta(before, after, pointer=""):
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(set(before) | set(after)):
            path = pointer + "/" + key.replace("~", "~0").replace("/", "~1")
            if key not in before:
                yield {"kind": "ADDED", "pointer": path}
            elif key not in after:
                yield {"kind": "REMOVED", "pointer": path}
            else:
                yield from _delta(before[key], after[key], path)
    elif before != after:
        yield {"kind": "CHANGED", "pointer": pointer, "before": before, "after": after}


def test_historical_reviewed_snapshot_preserves_its_original_bytes():
    receipt = json.loads(RECEIPT.read_text())
    payload = {key: value for key, value in receipt.items() if key != "content_hash"}
    assert receipt["content_hash"] == semantic_sha256_hash_ref(payload)
    snapshot = (ROOT / receipt["active_snapshot_ref"]).read_bytes()
    predecessor = (ROOT / receipt["predecessor_ref"]).read_bytes()
    assert snapshot == subprocess.check_output(
        ["git", "show", SNAPSHOT_REVISION + ":" + receipt["active_snapshot_ref"]], cwd=ROOT,
    )
    assert _hash(snapshot) == receipt["active_snapshot_sha256"]
    assert _hash(predecessor) == receipt["predecessor_sha256"]
    baseline = subprocess.check_output(
        [
            "git",
            "show",
            receipt["reviewed_source_revision"]
            + ":domains/mybee/compatibility/platform.lock.json",
        ],
        cwd=ROOT,
    )
    assert predecessor == baseline
    assert json.loads(snapshot)["nsl_runtime"] == json.loads(predecessor)["nsl_runtime"]
    assert json.loads(snapshot)["platform"] == json.loads(predecessor)["platform"]
    assert receipt["decision"] == "ADMITTED_FOR_COMPATIBILITY_VALIDATION_ONLY"
    assert receipt["runtime_activation"] is False
    assert receipt["installed_acceptance_passed"] is False
    assert receipt["stage_b_entry"] == "BLOCK"


def test_semantic_delta_is_exact_and_no_existing_endpoint_was_removed():
    receipt = json.loads(RECEIPT.read_text())
    active = json.loads((ROOT / receipt["active_snapshot_ref"]).read_text())
    changed = []
    for row in receipt["semantic_deltas"]:
        before = subprocess.check_output(
            [
                "git",
                "show",
                receipt["predecessor_source_revision"]
                + ":"
                + active["openapi"][row["owner"]]["path"],
            ],
            cwd=ROOT,
        )
        after = subprocess.check_output(
            ["git", "show", SNAPSHOT_REVISION + ":" + active["openapi"][row["owner"]]["path"]], cwd=ROOT,
        )
        assert _hash(before) == row["before_hash"]
        assert (
            _hash(after)
            == row["after_hash"]
            == active["openapi"][row["owner"]]["sha256"]
        )
        old_spec, new_spec = yaml.safe_load(before), yaml.safe_load(after)
        assert list(_delta(old_spec, new_spec)) == row["changes"]
        assert set(old_spec["paths"]) <= set(new_spec["paths"])
        assert all(delta["kind"] != "REMOVED" for delta in row["changes"])
        if row["changes"]:
            changed.append(row["owner"])
    assert set(changed) == {"nex-oa", "nex-ae-api", "nex-eos", "nex-hr"}
    assert set(active["openapi"]) == {
        row["owner"] for row in receipt["semantic_deltas"]
    }


def test_existing_strict_validator_accepts_new_snapshot_and_rejects_hash_drift(
    tmp_path,
):
    assert validate_platform_lock(ROOT, ACTIVE).openapi_count == 6
    lock = json.loads(ACTIVE.read_text())
    lock["openapi"]["nex-oa"]["sha256"] = "sha256:" + "0" * 64
    path = tmp_path / "changed.lock.json"
    path.write_text(json.dumps(lock))
    with pytest.raises(CompatibilityError, match="HASH_MISMATCH"):
        validate_platform_lock(ROOT, path)
