#!/usr/bin/env python3
"""Freeze the reviewed additive HR owner read without rewriting prior locks."""

import argparse
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.quality.build_mybee_w80_ca00za9cc_read_admission import (
    _bytes,
    _hash,
    _seal,
    _write_once,
)
from scripts.quality.build_mybee_w80_ca00za9h3_compatibility import semantic_delta

ROOT = Path(__file__).resolve().parents[2]
SOURCE_REVISION = "78f7c0f7c8ef630c6bf96bac23ee2b6023f221e1"
PREVIOUS = "domains/mybee/compatibility/platform.ca00za9h3.v1.lock.json"
SNAPSHOT = "domains/mybee/compatibility/platform.ca00za9i2a.v1.lock.json"
RECEIPT = "contracts/admissions/mybee/w80_leave_cancellation_basis_platform_compatibility.v1.json"
ADDED_SCHEMAS = {
    "ApprovedHrDecision",
    "ExceptionEffect",
    "HrEffectAuthority",
    "LeaveEffect",
    "ScheduleEffect",
    "HrLeaveBasisEntitlement",
    "HrLeaveBasisEvent",
    "HrLeaveBasisMonth",
    "HrLeaveBasisQuery",
    "HrLeaveBasisResult",
    "HrLeaveBasisSelector",
    "HrLeaveBasisTarget",
}


def build():
    previous = (ROOT / PREVIOUS).read_bytes()
    assert previous == subprocess.check_output(
        ["git", "show", SOURCE_REVISION + ":" + PREVIOUS], cwd=ROOT
    )
    snapshot = deepcopy(json.loads(previous))
    deltas = []
    for owner, contract in snapshot["openapi"].items():
        old = subprocess.check_output(
            ["git", "show", SOURCE_REVISION + ":" + contract["path"]], cwd=ROOT
        )
        new = (ROOT / contract["path"]).read_bytes()
        changes = list(semantic_delta(yaml.safe_load(old), yaml.safe_load(new)))
        if owner != "nex-hr" and old != new:
            raise ValueError("Unrelated owner contract drift")
        if owner == "nex-hr":
            expected_version = "/info/version"
            added = {
                "/paths/~1internal~1v1~1leave-cancellation-basis:resolve",
                *("/components/schemas/" + name for name in ADDED_SCHEMAS),
            }
            if not changes or any(
                not (item["kind"] == "ADDED" and item["pointer"] in added)
                and not (
                    item["kind"] == "CHANGED"
                    and item["pointer"] == expected_version
                    and item["before"] == "2.1.0-w80-ca00za9cb"
                    and item["after"] == "2.1.0-w80-ca00za9i2a"
                )
                for item in changes
            ):
                raise ValueError("HR v2 or existing operation contract changed")
        contract["sha256"] = _hash(new)
        deltas.append(
            {
                "owner": owner,
                "before_hash": _hash(old),
                "after_hash": _hash(new),
                "changes": changes,
            }
        )
    snapshot["compatibility_snapshot"] = {
        "snapshot_id": "mybee-w80-ca00za9i2a-leave-basis.v1",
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
            "slice": "W80-CA00Z-A.9I.2A",
            "decision": "ADMITTED_FOR_COMPATIBILITY_VALIDATION_ONLY",
            "reviewed_source_revision": SOURCE_REVISION,
            "predecessor_source_revision": SOURCE_REVISION,
            "predecessor_ref": PREVIOUS,
            "predecessor_sha256": _hash(previous),
            "active_snapshot_ref": SNAPSHOT,
            "active_snapshot_sha256": _hash(_bytes(snapshot)),
            "semantic_deltas": deltas,
            "v2_models_preserved": True,
            "owner_read_operation": "HR.LEAVE_CANCELLATION_BASIS.RESOLVE",
            "owner_read_service": "nex-eos",
            "owner_read_scope": "hr:leave-cancellation-basis:read",
            "read_is_cancellation_authority": False,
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
    snapshot, receipt = build()
    for path, value in ((SNAPSHOT, snapshot), (RECEIPT, receipt)):
        if args.write:
            _write_once(ROOT / path, value)
        elif (ROOT / path).read_bytes() != _bytes(value):
            raise ValueError("Leave basis compatibility snapshot drift")
    alias = ROOT / "domains/mybee/compatibility/platform.lock.json"
    if args.write:
        alias.write_bytes(_bytes(snapshot))
    elif alias.read_bytes() != _bytes(snapshot):
        raise ValueError("Active compatibility alias drift")
    print("mybee_w80_ca00za9i2a_compatibility=pass cancellation_activation=not_granted")


if __name__ == "__main__":
    main()
