#!/usr/bin/env python3
"""Freeze additive v2 compatibility without modifying an admitted predecessor."""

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
from scripts.quality.build_mybee_w80_ca00za9h3_read_admission import (
    ROOT,
    SOURCE_REVISION,
)

PREVIOUS = "domains/mybee/compatibility/platform.ca00za9h2.v1.lock.json"
SNAPSHOT = "domains/mybee/compatibility/platform.ca00za9h3.v1.lock.json"
RECEIPT = (
    "contracts/admissions/mybee/w80_historical_workforce_platform_compatibility.v1.json"
)


def semantic_delta(before, after, pointer=""):
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(set(before) | set(after)):
            path = pointer + "/" + key.replace("~", "~0").replace("/", "~1")
            if key not in before:
                yield {"kind": "ADDED", "pointer": path}
            elif key not in after:
                yield {"kind": "REMOVED", "pointer": path}
            else:
                yield from semantic_delta(before[key], after[key], path)
    elif before != after:
        yield {"kind": "CHANGED", "pointer": pointer, "before": before, "after": after}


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
        contract["sha256"] = _hash(new)
        deltas.append(
            {
                "owner": owner,
                "before_hash": _hash(old),
                "after_hash": _hash(new),
                "changes": list(
                    semantic_delta(yaml.safe_load(old), yaml.safe_load(new))
                ),
            }
        )
    snapshot["compatibility_snapshot"] = {
        "snapshot_id": "mybee-w80-ca00za9h3-reviewed-workforce.v1",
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
            "slice": "W80-CA00Z-A.9H.3",
            "decision": "ADMITTED_FOR_COMPATIBILITY_VALIDATION_ONLY",
            "reviewed_source_revision": SOURCE_REVISION,
            "predecessor_source_revision": SOURCE_REVISION,
            "predecessor_ref": PREVIOUS,
            "predecessor_sha256": _hash(previous),
            "active_snapshot_ref": SNAPSHOT,
            "active_snapshot_sha256": _hash(_bytes(snapshot)),
            "semantic_deltas": deltas,
            "v1_models_preserved": True,
            "runtime_activation": False,
            "installed_acceptance_passed": False,
            "stage_b_entry": "BLOCK",
        }
    )
    return snapshot, receipt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    snapshot, receipt = build()
    for path, value in ((SNAPSHOT, snapshot), (RECEIPT, receipt)):
        if args.write:
            _write_once(ROOT / path, value)
        elif (ROOT / path).read_bytes() != _bytes(value):
            raise ValueError("Historical workforce compatibility drift")
    alias = ROOT / "domains/mybee/compatibility/platform.lock.json"
    if args.write:
        alias.write_bytes(_bytes(snapshot))
    elif alias.read_bytes() != _bytes(snapshot):
        raise ValueError("Active compatibility alias drift")
    print("mybee_w80_ca00za9h3_compatibility=pass installed_acceptance=not_granted")


if __name__ == "__main__":
    main()
