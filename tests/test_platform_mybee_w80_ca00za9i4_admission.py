"""Additive public entry admission, never a claim of installed activation."""

import json
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest
import yaml
from mybee_ax.compatibility import validate_platform_lock
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from scripts.quality import build_mybee_w80_ca00za9i4_compatibility as builder

ROOT = Path(__file__).resolve().parents[1]


def test_exact_old_operations_and_schemas_are_preserved():
    values = builder.build(historical=True)
    for path, value in values.items():
        assert (ROOT / path).read_bytes() == builder._bytes(value)
        if "content_hash" in value:
            assert value["content_hash"] == semantic_sha256_hash_ref(
                {k: v for k, v in value.items() if k != "content_hash"}
            )
    previous = json.loads((ROOT / builder.PREVIOUS).read_text())
    for owner, row in previous["openapi"].items():
        raw = subprocess.check_output(
            ["git", "show", builder.SOURCE_REVISION + ":" + row["path"]], cwd=ROOT
        )
        assert builder._hash(raw) == row["sha256"]
        historical = subprocess.check_output(["git", "show", "a3396cd8:" + row["path"]], cwd=ROOT)
        old, new = yaml.safe_load(raw), yaml.safe_load(historical)
        if owner == "nex-oa":
            expected = deepcopy(old)
            expected["components"]["schemas"]["TenantUserCreateRequest"]["properties"][
                "authority_profile"
            ]["enum"].extend(
                ["LEAVE_CANCELLATION_EMPLOYEE", "LEAVE_CANCELLATION_OPERATOR"]
            )
            assert expected == new
            continue
        assert all(new["paths"][p] == v for p, v in old["paths"].items())
        assert all(
            new["components"]["schemas"][p] == v
            for p, v in old["components"]["schemas"].items()
        )
        if owner not in builder.OWNERS:
            assert historical == raw
    receipt = values[builder.RECEIPT]
    assert receipt["existing_accounts_auto_granted"] is False
    assert receipt["nsl_activation"] is False
    assert receipt["new_table_queue_process_count"] == 0
    assert (
        not receipt["installed_acceptance_passed"]
        and receipt["stage_b_entry"] == "BLOCK"
    )
    assert set(receipt["explicit_profiles"]) == {
        "LEAVE_CANCELLATION_EMPLOYEE",
        "LEAVE_CANCELLATION_OPERATOR",
    }
    assert (
        "hr:leave-cancellation:retry"
        not in receipt["explicit_profiles"]["LEAVE_CANCELLATION_EMPLOYEE"]["scopes"]
    )
    assert (
        "hr:leave:cancel"
        not in receipt["explicit_profiles"]["LEAVE_CANCELLATION_OPERATOR"]["scopes"]
    )
    assert values[builder.ROLLBACK]["activation_sha256"] == builder._hash(
        builder._bytes(values[builder.ACTIVATION])
    )
    assert (
        validate_platform_lock(
            ROOT, ROOT / "domains/mybee/compatibility/platform.lock.json"
        ).openapi_count
        == 6
    )
    builder.main([])


@pytest.fixture
def copy_root(tmp_path, monkeypatch):
    snapshot = json.loads((ROOT / builder.SNAPSHOT).read_text())
    paths = {
        builder.PREVIOUS,
        builder.PRIOR_ENTRY,
        *builder.build(historical=True),
        "domains/mybee/compatibility/platform.lock.json",
    }
    from scripts.quality import build_mybee_w80_ca00za9i6a_compatibility as successor
    paths.update(successor.build())
    paths.update(v["path"] for v in snapshot["openapi"].values())
    for path in paths:
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / path).read_bytes())
    original = subprocess.check_output
    monkeypatch.setattr(
        builder.subprocess,
        "check_output",
        lambda args, **kw: original(args, **{**kw, "cwd": ROOT}),
    )
    monkeypatch.setattr(builder, "ROOT", tmp_path)
    return tmp_path


@pytest.mark.parametrize("case", ["contract", "frozen", "alias"])
def test_drift_is_never_overwritten(copy_root, case):
    path = (
        copy_root
        / {
            "contract": "contracts/openapi/nex-hr.openapi.yaml",
            "frozen": builder.RECEIPT,
            "alias": "domains/mybee/compatibility/platform.lock.json",
        }[case]
    )
    path.write_text("unreviewed")
    with pytest.raises((ValueError, TypeError)):
        builder.main(["--write"])
    assert path.read_text() == "unreviewed"


def test_existing_schema_change_and_unreviewed_path_are_rejected():
    before = "paths: {}\ncomponents:\n  schemas:\n    Old: {type: string}\n"
    with pytest.raises(ValueError, match="schema"):
        builder.render(
            before,
            {"paths": {}, "components": {"schemas": {"Old": {"type": "integer"}}}},
            "nex-hr",
        )
    with pytest.raises(ValueError, match="route"):
        builder.render(before, {"paths": {"/unreviewed": {}}}, "nex-hr")
