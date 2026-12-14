#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

SCHEMA_VERSION = "mybee_w80_ca00u9_live_acceptance.v1"
DEFAULT_Q8_REPORT = ROOT / "reports/deployment/mybee-w80-ca00q8-operational-closure.json"
DEFAULT_OPERATIONAL_EVIDENCE = (
    ROOT / "reports/deployment/mybee-w80-ca00q8-operational-evidence.json"
)
DEFAULT_SCREEN_MANIFEST = (
    ROOT / "reports/deployment/mybee-w80-ca00q8-screen-manifest.json"
)
DEFAULT_SCREEN_DIRECTORY = ROOT / "reports/mybee/w80-ca00q7a-project-pnl"
DEFAULT_SOURCE_INVENTORY = ROOT / "reports/quality/w80-ca00u9-source-inventory.json"
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00u9-live-acceptance.json"
_SCREEN_NAME = re.compile(r"^(?P<sequence>[0-9]{3})_[A-Za-z0-9][A-Za-z0-9_.-]*\.png$")


def run_live_acceptance(
    *,
    q8_report_path: Path = DEFAULT_Q8_REPORT,
    operational_evidence_path: Path = DEFAULT_OPERATIONAL_EVIDENCE,
    screen_manifest_path: Path = DEFAULT_SCREEN_MANIFEST,
    screen_directory: Path = DEFAULT_SCREEN_DIRECTORY,
    source_inventory_path: Path = DEFAULT_SOURCE_INVENTORY,
    report_path: Path = DEFAULT_REPORT,
) -> dict[str, Any]:
    try:
        q8 = _load_object(q8_report_path)
        operational = _load_object(operational_evidence_path)
        screen_manifest = _load_object(screen_manifest_path)
        source_inventory = _load_object(source_inventory_path)
        screen_evidence = _validate_screen_inventory(
            screen_manifest,
            screen_directory=screen_directory,
        )
        stages = (q8.get("checkpoint_summary") or {}).get("stages") or {}
        class_a = [
            item
            for item in source_inventory.get("journey_inventory", ())
            if item.get("evidence_class") == "CLASS_A_INSTALLED"
        ]
        checks = {
            "q8_passed": q8.get("status") == "PASS",
            "actual_installed_dependencies": all(
                q8.get(name) is True
                for name in (
                    "actual_test_postgres",
                    "actual_compose",
                    "actual_playwright",
                    "actual_remote_generation",
                    "zero_residue",
                )
            ),
            "all_canonical_stages_passed": len(stages) == 8
            and set(stages.values()) == {"PASSED"},
            "operational_evidence_passed": operational.get("status") == "PASS"
            and bool(operational.get("checks"))
            and all(operational.get("checks", {}).values()),
            "source_inventory_passed": source_inventory.get("status") == "PASS"
            and not source_inventory.get("issues")
            and bool(source_inventory.get("checks"))
            and all(source_inventory.get("checks", {}).values()),
            "class_a_inventory_complete": len(class_a) >= 9,
            "class_a_mock_free": all(
                not item.get("route_interception_paths") for item in class_a
            ),
            "class_a_mutation_boundary_clean": all(
                not item.get("mutating_sql")
                and not item.get("direct_product_repository_imports")
                and not item.get("direct_state_mutation_helpers")
                for item in class_a
            ),
            "ordered_screen_inventory": screen_evidence["status"] == "PASS",
            "screen_count_bound": screen_evidence["capture_count"]
            == operational.get("screenshot_count"),
            "privacy_flags_clear": not _true_disclosure_paths(q8)
            and not _true_disclosure_paths(operational)
            and not _true_disclosure_paths(source_inventory),
        }
        issues = sorted(name for name, passed in checks.items() if not passed)
        payload = {
            "schema_version": SCHEMA_VERSION,
            "slice": "W80-CA00U.9",
            "status": "PASS" if not issues else "FAIL",
            "source_revision": q8.get("source_revision"),
            "journey_run_id": (q8.get("checkpoint") or {}).get("journey_run_id"),
            "class_a_journey_count": len(class_a),
            "screen_evidence": screen_evidence,
            "checks": checks,
            "issues": issues,
            "q8_evidence_hash": (q8.get("checkpoint") or {})
            .get("result_hashes", {})
            .get("operational_evidence"),
            "resilience_matrix_hash": q8.get("resilience_report_hash"),
            "screen_manifest_hash": screen_manifest.get("manifest_hash"),
            "source_inventory_hash": semantic_sha256_hash_ref(source_inventory),
            "secret_included": False,
            "contact_values_included": False,
            "raw_prompt_included": False,
        }
        result = {**payload, "acceptance_hash": semantic_sha256_hash_ref(payload)}
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        result = {
            "schema_version": SCHEMA_VERSION,
            "slice": "W80-CA00U.9",
            "status": "FAIL",
            "issues": [str(exc)],
            "secret_included": False,
            "contact_values_included": False,
            "raw_prompt_included": False,
        }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return result


def _validate_screen_inventory(
    manifest: Mapping[str, Any], *, screen_directory: Path
) -> dict[str, Any]:
    captures = manifest.get("captures")
    if not isinstance(captures, list) or not captures:
        raise ValueError("screen manifest requires a non-empty capture inventory")
    payload = dict(manifest)
    manifest_hash = payload.pop("manifest_hash", None)
    if manifest_hash != semantic_sha256_hash_ref(payload):
        raise ValueError("screen manifest hash drifted")
    expected = list(range(1, len(captures) + 1))
    observed: list[int] = []
    for item in captures:
        if not isinstance(item, Mapping):
            raise TypeError("screen capture record must be an object")
        name = str(item.get("file") or "")
        match = _SCREEN_NAME.fullmatch(name)
        if match is None:
            raise ValueError(f"screen capture name is not canonical: {name}")
        observed.append(int(match.group("sequence")))
        path = screen_directory / name
        content = path.read_bytes()
        digest = "sha256:" + hashlib.sha256(content).hexdigest()
        if not content or len(content) != item.get("size_bytes") or digest != item.get(
            "sha256"
        ):
            raise ValueError(f"screen capture evidence drifted: {name}")
    if observed != expected:
        raise ValueError("screen capture sequence is not contiguous from 001")
    return {
        "status": "PASS",
        "capture_count": len(captures),
        "first_capture": captures[0]["file"],
        "last_capture": captures[-1]["file"],
        "manifest_hash": manifest_hash,
    }


def _load_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"evidence must be a JSON object: {path}")
    return value


def _true_disclosure_paths(value: Any, path: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(value, Mapping):
        for key, item in value.items():
            child = f"{path}.{key}" if path else str(key)
            if key in {
                "contact_values_included",
                "raw_prompt_included",
                "secret_included",
                "token_value_included",
            } and item is True:
                found.append(child)
            found.extend(_true_disclosure_paths(item, child))
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for index, item in enumerate(value):
            found.extend(_true_disclosure_paths(item, f"{path}[{index}]"))
    return found


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00u9_live_acceptance=" + str(result["status"]).lower(),
            "class_a=" + str(result.get("class_a_journey_count", 0)),
            "screens="
            + str((result.get("screen_evidence") or {}).get("capture_count", 0)),
        )
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Admit W80-CA00U.9 installed mock-free Playwright evidence."
    )
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)
    result = run_live_acceptance(report_path=args.report)
    print(summary_line(result) if args.summary else json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
