#!/usr/bin/env python3
"""Admit the explicit EOS cancellation source without changing any v2 model."""

import argparse
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT),
    str(ROOT / "services/_shared"),
    *(str(p) for p in (ROOT / "services").iterdir() if p.is_dir()),
]

from fastapi import FastAPI
from nex_eos.hr_workforce_api import register_hr_workforce_routes

from scripts.quality.build_mybee_w80_ca00za9cc_read_admission import (
    _bytes,
    _hash,
    _seal,
    _write_once,
)
from scripts.quality.build_mybee_w80_ca00za9h3_compatibility import semantic_delta
from scripts.quality.build_mybee_w80_ca00za9h3_history_contracts import project_contract

SOURCE_REVISION = "78f7c0f7c8ef630c6bf96bac23ee2b6023f221e1"
PREVIOUS = "domains/mybee/compatibility/platform.ca00za9i2a.v1.lock.json"
PREVIOUS_ADMISSION = "contracts/admissions/mybee/w80_leave_cancellation_basis_platform_compatibility.v1.json"
SNAPSHOT = "domains/mybee/compatibility/platform.ca00za9i2.v1.lock.json"
RECEIPT = "contracts/admissions/mybee/w80_leave_cancellation_eos_source_platform_compatibility.v1.json"
CONTRACT = "contracts/openapi/nex-eos.openapi.yaml"
SOURCE_PATH = "/internal/v1/hr/approval-effects/{effect_id}"
ADDED_SCHEMAS = {
    "HrLeaveCancellationSource",
    "HrLeaveCancellationAuthority",
    "HrLeaveCancellationPolicy",
    "HrLeaveCancellationCompensation",
    "HrLeaveCancellationDecision",
}


def render():
    before = subprocess.check_output(
        ["git", "show", SOURCE_REVISION + ":" + CONTRACT], cwd=ROOT
    )
    app = FastAPI()
    register_hr_workforce_routes(app)
    after = project_contract(before.decode(), app.openapi())
    old, new = yaml.safe_load(before), yaml.safe_load(after)
    if (
        set(new["components"]["schemas"]) - set(old["components"]["schemas"])
        != ADDED_SCHEMAS
    ):
        raise ValueError("Unreviewed cancellation source schema set")
    restored = deepcopy(new)
    for name in ADDED_SCHEMAS:
        del restored["components"]["schemas"][name]
    restored["paths"][SOURCE_PATH]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"] = old["paths"][SOURCE_PATH]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    if restored != old:
        raise ValueError("Unreviewed old EOS contract or v2 model change")
    expected = json.loads((ROOT / PREVIOUS).read_text())["openapi"]["nex-eos"]["sha256"]
    if _hash(before) != expected:
        raise ValueError("Predecessor EOS contract identity differs")
    return before, after.encode()


def build():
    before, expected = render()
    if (ROOT / CONTRACT).read_bytes() != expected:
        raise ValueError("EOS cancellation source contract drift")
    previous = (ROOT / PREVIOUS).read_bytes()
    admission = json.loads((ROOT / PREVIOUS_ADMISSION).read_text())
    if (
        admission
        != _seal(
            {key: value for key, value in admission.items() if key != "content_hash"}
        )
        or _hash(previous) != admission["active_snapshot_sha256"]
    ):
        raise ValueError("Immutable predecessor source admission differs")
    snapshot = deepcopy(json.loads(previous))
    deltas = []
    for owner, contract in snapshot["openapi"].items():
        current = (ROOT / contract["path"]).read_bytes()
        if owner != "nex-eos" and _hash(current) != contract["sha256"]:
            raise ValueError("Unrelated owner contract drift")
        if owner == "nex-eos":
            deltas = list(
                semantic_delta(yaml.safe_load(before), yaml.safe_load(current))
            )
        contract["sha256"] = _hash(current)
    snapshot["compatibility_snapshot"] = {
        "snapshot_id": "mybee-w80-ca00za9i2-eos-cancellation-source.v1",
        "snapshot_ref": SNAPSHOT,
        "predecessor_ref": PREVIOUS,
        "admission_ref": RECEIPT,
        "runtime_activation": False,
        "installed_acceptance_passed": False,
        "stage_b_entry": "BLOCK",
    }
    receipt = _seal(
        {
            "schema_version": "nex.mybee.platform-compatibility-admission.v1",
            "reviewed_source_revision": SOURCE_REVISION,
            "source_is_clean": False,
            "predecessor_ref": PREVIOUS,
            "predecessor_sha256": _hash(previous),
            "active_snapshot_ref": SNAPSHOT,
            "active_snapshot_sha256": _hash(_bytes(snapshot)),
            "semantic_deltas": deltas,
            "v2_models_preserved": True,
            "source_operation": "GENERAL.ELECTRONIC_APPROVAL_EFFECT.GET",
            "source_reader": "nex-hr",
            "cancellation_source_signed_only": True,
            "runtime_activation": False,
            "installed_acceptance_passed": False,
            "stage_b_entry": "BLOCK",
        }
    )
    return snapshot, receipt


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    if args.write:
        before, expected = render()
        path = ROOT / CONTRACT
        if path.read_bytes() not in {before, expected}:
            raise ValueError("Unreviewed source contract drift cannot be overwritten")
        path.write_bytes(expected)
    snapshot, receipt = build()
    for path, value in ((SNAPSHOT, snapshot), (RECEIPT, receipt)):
        if args.write:
            _write_once(ROOT / path, value)
        elif (ROOT / path).read_bytes() != _bytes(value):
            raise ValueError("Immutable source admission drift")
    alias = ROOT / "domains/mybee/compatibility/platform.lock.json"
    if args.write:
        alias.write_bytes(_bytes(snapshot))
    elif alias.read_bytes() != _bytes(snapshot):
        raise ValueError("Active source compatibility alias drift")
    print("mybee_w80_ca00za9i2_compatibility=pass cancellation_activation=not_granted")


if __name__ == "__main__":
    main()
