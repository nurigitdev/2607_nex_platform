"""Current product entry metadata and exact predecessor preservation."""

import hashlib
import json
import subprocess
from pathlib import Path

import yaml
from mybee_ax.compatibility import validate_platform_lock
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from test_platform_mybee_w80_ca00za9_compatibility_admission import _delta

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = (
    ROOT
    / "contracts/admissions/mybee/w80_hr_product_entry_platform_compatibility.v1.json"
)


def test_current_alias_and_reviewed_delta_are_content_bound_without_rewriting_history():
    receipt = json.loads(RECEIPT.read_text())
    assert receipt["content_hash"] == semantic_sha256_hash_ref(
        {k: v for k, v in receipt.items() if k != "content_hash"}
    )
    active = (ROOT / receipt["active_snapshot_ref"]).read_bytes()
    assert (
        active == (ROOT / "domains/mybee/compatibility/platform.lock.json").read_bytes()
    )
    assert (
        "sha256:" + hashlib.sha256(active).hexdigest()
        == receipt["active_snapshot_sha256"]
    )
    prior = (ROOT / receipt["predecessor_ref"]).read_bytes()
    assert prior == subprocess.check_output(
        [
            "git",
            "show",
            receipt["reviewed_source_revision"] + ":" + receipt["predecessor_ref"],
        ],
        cwd=ROOT,
    )
    assert (
        "sha256:" + hashlib.sha256(prior).hexdigest() == receipt["predecessor_sha256"]
    )
    before, after = json.loads(prior), json.loads(active)
    assert (
        before["platform"] == after["platform"]
        and before["nsl_runtime"] == after["nsl_runtime"]
    )
    changed = set()
    for row in receipt["semantic_deltas"]:
        path = after["openapi"][row["owner"]]["path"]
        old = subprocess.check_output(
            ["git", "show", receipt["predecessor_source_revision"] + ":" + path],
            cwd=ROOT,
        )
        new = (ROOT / path).read_bytes()
        assert "sha256:" + hashlib.sha256(old).hexdigest() == row["before_hash"]
        assert (
            "sha256:" + hashlib.sha256(new).hexdigest()
            == row["after_hash"]
            == after["openapi"][row["owner"]]["sha256"]
        )
        old_spec, new_spec = yaml.safe_load(old), yaml.safe_load(new)
        assert list(_delta(old_spec, new_spec)) == row["changes"]
        assert set(old_spec["paths"]) <= set(new_spec["paths"])
        if row["changes"]:
            changed.add(row["owner"])
    assert changed == {"nex-oa", "nex-ae-api", "nex-eos", "nex-hr"}
    assert (
        not receipt["runtime_activation"]
        and not receipt["installed_acceptance_passed"]
        and receipt["stage_b_entry"] == "BLOCK"
    )
    assert (
        validate_platform_lock(
            ROOT, ROOT / "domains/mybee/compatibility/platform.lock.json"
        ).openapi_count
        == 6
    )
