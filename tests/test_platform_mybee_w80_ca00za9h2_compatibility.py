"""Additive contract metadata does not certify historical workforce or activation."""

import hashlib
import json
import subprocess
from pathlib import Path

import yaml
from mybee_ax.compatibility import validate_platform_lock
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from test_platform_mybee_w80_ca00za9_compatibility_admission import _delta

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_REVISION = "ae1da63af0cc46cc9a35f413860ab0264f223b9f"


def test_history_admission_snapshot_preserves_predecessor_and_exact_contract_delta():
    receipt = json.loads(
        (
            ROOT
            / "contracts/admissions/mybee/w80_organization_history_platform_compatibility.v1.json"
        ).read_text()
    )
    assert receipt["content_hash"] == semantic_sha256_hash_ref(
        {key: value for key, value in receipt.items() if key != "content_hash"}
    )
    previous = (ROOT / receipt["predecessor_ref"]).read_bytes()
    assert previous == subprocess.check_output(
        [
            "git",
            "show",
            receipt["reviewed_source_revision"] + ":" + receipt["predecessor_ref"],
        ],
        cwd=ROOT,
    )
    assert (
        "sha256:" + hashlib.sha256(previous).hexdigest()
        == receipt["predecessor_sha256"]
    )
    current = (ROOT / receipt["active_snapshot_ref"]).read_bytes()
    assert (
        current
        == subprocess.check_output(
            ["git", "show", SNAPSHOT_REVISION + ":" + receipt["active_snapshot_ref"]], cwd=ROOT
        )
    )
    assert (
        "sha256:" + hashlib.sha256(current).hexdigest()
        == receipt["active_snapshot_sha256"]
    )
    before, after = json.loads(previous), json.loads(current)
    assert before["platform"] == after["platform"]
    assert before["nsl_runtime"] == after["nsl_runtime"]
    changed = set()
    for row in receipt["semantic_deltas"]:
        path = after["openapi"][row["owner"]]["path"]
        old = subprocess.check_output(
            ["git", "show", receipt["predecessor_source_revision"] + ":" + path],
            cwd=ROOT,
        )
        new = subprocess.check_output(["git", "show", SNAPSHOT_REVISION + ":" + path], cwd=ROOT)
        assert "sha256:" + hashlib.sha256(old).hexdigest() == row["before_hash"]
        assert (
            "sha256:" + hashlib.sha256(new).hexdigest()
            == row["after_hash"]
            == after["openapi"][row["owner"]]["sha256"]
        )
        old_spec, new_spec = yaml.safe_load(old), yaml.safe_load(new)
        assert list(_delta(old_spec, new_spec)) == row["changes"]
        assert all(delta["kind"] != "REMOVED" for delta in row["changes"])
        assert set(old_spec["paths"]) <= set(new_spec["paths"])
        if row["changes"]:
            changed.add(row["owner"])
    assert changed == {"nex-oa", "nex-ae-api", "nex-eos"}
    assert receipt["runtime_activation"] is False
    assert receipt["installed_acceptance_passed"] is False
    assert receipt["stage_b_entry"] == "BLOCK"
    assert (
        validate_platform_lock(
            ROOT, ROOT / "domains/mybee/compatibility/platform.lock.json"
        ).openapi_count
        == 6
    )
