"""Exact additive HR read admission; old operation bodies remain byte-bound."""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest
import yaml
from mybee_ax.compatibility import validate_platform_lock
from nex_hr.app import create_hr_app
from nex_runtime.canonical_platform_trust import CANONICAL_PLATFORM_TRUST_GRANTS
from nex_runtime.hr_leave_basis_contracts import (
    LEAVE_BASIS_OPERATION,
    LEAVE_BASIS_PATH,
    LEAVE_BASIS_SCOPE,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from scripts.quality import build_mybee_w80_ca00za9i2a_compatibility as builder

ROOT = Path(__file__).resolve().parents[1]


def test_additive_openapi_and_exact_old_v2_contracts():
    raw = subprocess.check_output(
        [
            "git",
            "show",
            builder.SOURCE_REVISION + ":contracts/openapi/nex-hr.openapi.yaml",
        ],
        cwd=ROOT,
    )
    before, after = (
        yaml.safe_load(raw),
        yaml.safe_load(subprocess.check_output(
            ["git", "show", "d18853e7:contracts/openapi/nex-hr.openapi.yaml"], cwd=ROOT
        )),
    )
    assert set(after["paths"]) - set(before["paths"]) == {LEAVE_BASIS_PATH}
    for path, value in before["paths"].items():
        assert after["paths"][path] == value
    for name, value in before["components"]["schemas"].items():
        assert after["components"]["schemas"][name] == value
    runtime = create_hr_app(environ={}).openapi()
    for name in builder.ADDED_SCHEMAS:
        assert (
            after["components"]["schemas"][name]
            == runtime["components"]["schemas"][name]
        )
    operation = after["paths"][LEAVE_BASIS_PATH]["post"]
    assert operation["operationId"] == LEAVE_BASIS_OPERATION
    assert (
        operation["requestBody"]
        == runtime["paths"][LEAVE_BASIS_PATH]["post"]["requestBody"]
    )
    assert (
        operation["responses"]["200"]
        == runtime["paths"][LEAVE_BASIS_PATH]["post"]["responses"]["200"]
    )
    assert operation["x-nex-signed-only"] is True
    grant = next(
        item
        for item in CANONICAL_PLATFORM_TRUST_GRANTS
        if item.environment_name == "NEX_EOS_TO_HR_SERVICE_TOKEN"
    )
    assert (
        grant.owner == "nex-eos"
        and grant.audience == "nex-hr"
        and LEAVE_BASIS_SCOPE in grant.scopes
    )
    assert not any(
        LEAVE_BASIS_SCOPE in item.scopes
        for item in CANONICAL_PLATFORM_TRUST_GRANTS
        if item.owner != "nex-eos"
    )


def test_historical_snapshot_preserves_prior_bytes_and_active_lock_is_valid(copy_root):
    snapshot, receipt = builder.build()
    assert receipt["content_hash"] == semantic_sha256_hash_ref(
        {k: v for k, v in receipt.items() if k != "content_hash"}
    )
    previous = (ROOT / builder.PREVIOUS).read_bytes()
    assert previous == subprocess.check_output(
        ["git", "show", builder.SOURCE_REVISION + ":" + builder.PREVIOUS], cwd=ROOT
    )
    assert (
        receipt["predecessor_sha256"]
        == "sha256:" + hashlib.sha256(previous).hexdigest()
    )
    assert snapshot["platform"] == json.loads(previous)["platform"]
    assert snapshot["nsl_runtime"] == json.loads(previous)["nsl_runtime"]
    assert (ROOT / builder.SNAPSHOT).read_bytes() == (
        copy_root / "domains/mybee/compatibility/platform.lock.json"
    ).read_bytes()
    assert {row["owner"] for row in receipt["semantic_deltas"] if row["changes"]} == {
        "nex-hr"
    }
    assert (
        receipt["runtime_activation"] is False
        and receipt["read_is_cancellation_authority"] is False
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
    paths = {
        builder.PREVIOUS,
        builder.SNAPSHOT,
        builder.RECEIPT,
        "domains/mybee/compatibility/platform.lock.json",
    }
    snapshot = json.loads((ROOT / builder.SNAPSHOT).read_text())
    paths.update(item["path"] for item in snapshot["openapi"].values())
    for path in paths:
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / path).read_bytes())
    original_git = subprocess.check_output
    # I.2 adds an EOS source union later; reproduce I.2A with its exact predecessor bytes.
    eos = snapshot["openapi"]["nex-eos"]
    archived = original_git(
        ["git", "show", builder.SOURCE_REVISION + ":" + eos["path"]], cwd=ROOT
    )
    assert "sha256:" + hashlib.sha256(archived).hexdigest() == eos["sha256"]
    (tmp_path / eos["path"]).write_bytes(archived)
    for owner, row in snapshot["openapi"].items():
        if owner == "nex-eos":
            continue
        archived_owner = original_git(["git", "show", "d18853e7:" + row["path"]], cwd=ROOT)
        assert "sha256:" + hashlib.sha256(archived_owner).hexdigest() == row["sha256"]
        (tmp_path / row["path"]).write_bytes(archived_owner)
    (tmp_path / "domains/mybee/compatibility/platform.lock.json").write_bytes(
        (ROOT / builder.SNAPSHOT).read_bytes()
    )
    monkeypatch.setattr(
        builder.subprocess,
        "check_output",
        lambda args, **kw: original_git(args, **{**kw, "cwd": ROOT}),
    )
    monkeypatch.setattr(builder, "ROOT", tmp_path)
    return tmp_path


def test_write_once_and_alias_drift_are_not_bypassed(copy_root):
    builder.main(["--write"])
    alias = copy_root / "domains/mybee/compatibility/platform.lock.json"
    alias.write_text("drift")
    with pytest.raises(ValueError, match="alias drift"):
        builder.main([])
    builder.main(["--write"])
    frozen = copy_root / builder.SNAPSHOT
    frozen.write_text("drift")
    with pytest.raises(ValueError):
        builder.main(["--write"])
    assert frozen.read_text() == "drift"


@pytest.mark.parametrize(
    "case", ["unrelated-owner", "removed-v2", "unreviewed-route", "snapshot-drift"]
)
def test_contract_or_frozen_metadata_drift_fails_closed(copy_root, case):
    path = copy_root / (
        "contracts/openapi/nex-eos.openapi.yaml"
        if case == "unrelated-owner"
        else "contracts/openapi/nex-hr.openapi.yaml"
    )
    spec = yaml.safe_load(path.read_text())
    if case == "removed-v2":
        spec["paths"].pop("/health")
    elif case in {"unrelated-owner", "unreviewed-route"}:
        spec["paths"]["/unreviewed"] = {
            "get": {"responses": {"200": {"description": "unreviewed"}}}
        }
    else:
        (copy_root / builder.SNAPSHOT).write_text("drift")
    if case != "snapshot-drift":
        path.write_text(yaml.safe_dump(spec))
    with pytest.raises(ValueError):
        builder.main([])
