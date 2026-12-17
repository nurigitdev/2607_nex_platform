from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
INVENTORY_PATH = Path(
    "deployment/audits/mybee-w80-ca00x3-installed-process-instrumentation.v1.json"
)
BASELINE_PATH = Path(
    "deployment/audits/mybee-w80-ca00x1-operational-log-inventory.v1.json"
)
INSTRUMENTATION_SOURCE = Path(
    "services/_shared/nex_runtime/service_log_instrumentation.py"
)
SCHEMA_VERSION = "mybee.w80.ca00x3.instrumentation_audit.v1"
SLICE_ID = "W80-CA00X.3"


def run_audit(root: Path = ROOT) -> dict[str, Any]:
    inventory = _read_json(root / INVENTORY_PATH)
    baseline = _read_json(root / BASELINE_PATH)
    issues: list[str] = []
    processes = inventory["installed_processes"]
    expected_ids = baseline["installed_owner_processes"]
    actual_ids = [item["process_id"] for item in processes]
    if actual_ids != expected_ids:
        issues.append("installed_process_inventory_drift")
    for item in processes:
        source = root / item["source_ref"]
        if not source.is_file():
            issues.append(f"source_missing:{item['process_id']}")
            continue
        if item["source_marker"] not in source.read_text(encoding="utf-8"):
            issues.append(f"instrumentation_missing:{item['process_id']}")

    instrumentation_text = (root / INSTRUMENTATION_SOURCE).read_text(
        encoding="utf-8"
    )
    for forbidden in inventory["forbidden_normal_log_payloads"]:
        if f'"{forbidden}"' not in instrumentation_text:
            issues.append(f"forbidden_payload_guard_missing:{forbidden}")
    required_markers = (
        "bind_authoritative_log_tenant",
        "http_route_template",
        "tenant_attribution",
        "_reject_forbidden_payload_keys",
    )
    for marker in required_markers:
        if marker not in instrumentation_text:
            issues.append(f"shared_instrumentation_marker_missing:{marker}")

    product_sources = {
        str(INSTRUMENTATION_SOURCE),
        "services/nex-ae-api/nex_ae_api/agent_runtime_process.py",
        "services/nex-eos/nex_eos/outbox_publisher_process.py",
    }
    forbidden_residue = ("golden_a", "p8_demo", "test_mybee_", "fixture")
    for source_ref in sorted(product_sources):
        normalized = (root / source_ref).read_text(encoding="utf-8").lower()
        for marker in forbidden_residue:
            if marker in normalized:
                issues.append(f"scenario_residue:{source_ref}:{marker}")

    checks = {
        "installed_inventory_exact": actual_ids == expected_ids,
        "all_installed_processes_instrumented": not any(
            issue.startswith(("source_missing:", "instrumentation_missing:"))
            for issue in issues
        ),
        "normal_log_payload_guard_complete": not any(
            issue.startswith("forbidden_payload_guard_missing:") for issue in issues
        ),
        "authoritative_tenant_and_correlation_contract_present": not any(
            issue.startswith("shared_instrumentation_marker_missing:")
            for issue in issues
        ),
        "scenario_residue_absent": not any(
            issue.startswith("scenario_residue:") for issue in issues
        ),
        "owner_store_isolation_preserved": (
            inventory["decisions"]["owner_service_store_isolation"] is True
            and inventory["decisions"]["single_platform_log_store"] is False
        ),
        "new_process_or_queue_absent": (
            inventory["decisions"]["new_process_worker_or_queue"] is False
        ),
    }
    failed_checks = [name for name, passed in checks.items() if not passed]
    all_issues = sorted({*issues, *failed_checks})
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": SLICE_ID,
        "status": "PASS" if not all_issues else "FAIL",
        "checks": checks,
        "issues": all_issues,
        "counts": {
            "installed_processes": len(processes),
            "api_processes": sum(item["process_kind"] == "API" for item in processes),
            "worker_processes": sum(
                item["process_kind"] == "WORKER" for item in processes
            ),
            "owner_services": len({item["service_id"] for item in processes}),
            "forbidden_payload_keys": len(
                inventory["forbidden_normal_log_payloads"]
            ),
        },
        "instrumentation": processes,
        "normal_log_policy": inventory["normal_log_policy"],
        "decisions": inventory["decisions"],
    }


def summary_line(result: Mapping[str, Any]) -> str:
    counts = result["counts"]
    return (
        "mybee_w80_ca00x3_instrumentation_audit="
        f"{str(result['status']).lower()} processes={counts['installed_processes']} "
        f"apis={counts['api_processes']} workers={counts['worker_processes']} "
        f"owners={counts['owner_services']} issues={len(result['issues'])}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    result = run_audit()
    rendered = summary_line(result) if args.summary else json.dumps(
        result, ensure_ascii=False, indent=2, sort_keys=True
    )
    print(rendered)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    return 0 if result["status"] == "PASS" else 1


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"expected object: {path}")
    return value


if __name__ == "__main__":
    raise SystemExit(main())
