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
SNAPSHOT_REVISION = "78f7c0f7c8ef630c6bf96bac23ee2b6023f221e1"


def test_historical_workforce_snapshot_preserves_predecessor_and_exact_contract_delta():
    receipt = json.loads(
        (
            ROOT
            / "contracts/admissions/mybee/w80_historical_workforce_platform_compatibility.v1.json"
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
    assert current == subprocess.check_output(
        ["git", "show", SNAPSHOT_REVISION + ":" + receipt["active_snapshot_ref"]],
        cwd=ROOT,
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
        new = subprocess.check_output(
            ["git", "show", SNAPSHOT_REVISION + ":" + path], cwd=ROOT
        )
        assert "sha256:" + hashlib.sha256(old).hexdigest() == row["before_hash"]
        assert (
            "sha256:" + hashlib.sha256(new).hexdigest()
            == row["after_hash"]
            == after["openapi"][row["owner"]]["sha256"]
        )
        old_spec, new_spec = yaml.safe_load(old), yaml.safe_load(new)
        assert list(_delta(old_spec, new_spec)) == row["changes"]
        removed = [d["pointer"] for d in row["changes"] if d["kind"] == "REMOVED"]
        assert all(
            p.endswith("/$ref")
            and p.startswith(
                ("/components/schemas/History", "/paths/~1internal~1v1~1hr~1")
            )
            for p in removed
        )
        assert set(old_spec["paths"]) <= set(new_spec["paths"])
        if row["changes"]:
            changed.add(row["owner"])
    assert changed == {"nex-ae-api", "nex-eos"}
    assert receipt["runtime_activation"] is False
    assert receipt["installed_acceptance_passed"] is False
    assert receipt["stage_b_entry"] == "BLOCK"
    assert (
        validate_platform_lock(
            ROOT, ROOT / "domains/mybee/compatibility/platform.lock.json"
        ).openapi_count
        == 6
    )


def test_v1_schema_is_byte_preserved_and_v2_matches_runtime_models():
    from nex_runtime.hr_historical_authority_contracts import (
        HrHistoricalRosterAuthority,
    )
    from nex_runtime.organization_history_contracts import OrganizationHistoryInputV2

    old = "contracts/schemas/service/nex_eos/organization_history_input.v1.schema.json"
    revision = "ae1da63af0cc46cc9a35f413860ab0264f223b9f"
    assert (ROOT / old).read_bytes() == subprocess.check_output(
        ["git", "show", revision + ":" + old], cwd=ROOT
    )
    for name, model in (
        ("organization_history_input.v2", OrganizationHistoryInputV2),
        ("hr_historical_roster_authority.v2", HrHistoricalRosterAuthority),
    ):
        schema = json.loads(
            (ROOT / f"contracts/schemas/service/nex_eos/{name}.schema.json").read_text()
        )
        assert {
            k: v for k, v in schema.items() if k not in {"$id", "$schema"}
        } == model.model_json_schema()


def test_contract_and_compatibility_builders_check_and_refuse_drift(
    monkeypatch, tmp_path
):
    import pytest

    from scripts.quality import build_mybee_w80_ca00za9h3_compatibility as compatibility
    from scripts.quality import build_mybee_w80_ca00za9h3_history_contracts as contracts

    monkeypatch.setattr(contracts.sys, "argv", ["unit"])
    contracts.main()
    # Historical --write must never restore an old alias in the active worktree.
    active_before = (
        ROOT / "domains/mybee/compatibility/platform.lock.json"
    ).read_bytes()
    historical = tmp_path / "historical"
    snapshot = json.loads((ROOT / compatibility.SNAPSHOT).read_text())
    paths = {
        compatibility.PREVIOUS,
        compatibility.SNAPSHOT,
        compatibility.RECEIPT,
        "domains/mybee/compatibility/platform.lock.json",
        *(item["path"] for item in snapshot["openapi"].values()),
    }
    for path in paths:
        target = historical / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(
            subprocess.check_output(
                ["git", "show", SNAPSHOT_REVISION + ":" + path], cwd=ROOT
            )
        )
    native_git = subprocess.check_output
    monkeypatch.setattr(compatibility, "ROOT", historical)
    monkeypatch.setattr(
        compatibility.subprocess,
        "check_output",
        lambda args, **kwargs: native_git(args, **{**kwargs, "cwd": ROOT}),
    )
    compatibility.main()
    output = tmp_path / "unit-schema.json"
    monkeypatch.setattr(contracts, "ROOT", tmp_path)
    monkeypatch.setattr(contracts, "contracts", lambda: {output: "{}\n"})
    with pytest.raises(ValueError, match="drift"):
        contracts.main()
    monkeypatch.setattr(contracts.sys, "argv", ["unit", "--write"])
    contracts.main()
    assert output.read_text() == "{}\n"
    monkeypatch.setattr(contracts.sys, "argv", ["unit"])
    contracts.main()
    compatibility.main()
    monkeypatch.setattr(compatibility.sys, "argv", ["unit", "--write"])
    compatibility.main()
    assert (
        ROOT / "domains/mybee/compatibility/platform.lock.json"
    ).read_bytes() == active_before


def test_contract_projection_rejects_unrelated_route_and_inline_response():
    import pytest

    from scripts.quality.build_mybee_w80_ca00za9h3_history_contracts import (
        project_contract,
    )

    live = {"components": {"schemas": {}}, "paths": {"/other": {"get": {}}}}
    with pytest.raises(ValueError, match="unrelated"):
        project_contract("components:\n  schemas: {}\npaths: {}\n", live)
    current = {
        "components": {"schemas": {}},
        "paths": {
            "/unit": {
                "get": {
                    "responses": {
                        "200": {
                            "content": {
                                "application/json": {"schema": {"type": "string"}}
                            }
                        }
                    }
                }
            }
        },
    }
    inline = yaml.safe_dump(current, default_flow_style=True)
    current["paths"]["/unit"]["get"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ] = {"type": "integer"}
    with pytest.raises(ValueError, match="block response"):
        project_contract(inline, current)
