#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "services/_shared"))

from domains.mybee.mybee_ax.metadata import CANONICAL_PLATFORM_OWNERS
from nex_runtime.app import SERVICE_SPECS
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

SLICE_ID = "W80-CA00Z-A.1"
SCHEMA_VERSION = "mybee.w80.ca00za1.hr_owner_boundary_audit.v1"
INVENTORY_PATH = Path("deployment/audits/mybee-w80-ca00za1-hr-owner-entry.v1.json")
HISTORICAL_INVENTORY_PATH = Path(
    "deployment/audits/mybee-w80-ca00x1-operational-log-inventory.v1.json"
)
COMPOSE_PATH = Path("deployment/compose/canonical-platform.override.yaml")


def run_audit(root: Path = ROOT) -> dict[str, Any]:
    inventory = _read_json(root / INVENTORY_PATH)
    facts = collect_source_facts(root)
    issues = validate_inventory(inventory, facts)
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "slice": SLICE_ID,
        "status": "PASS" if not issues else "FAIL",
        "activation_state": facts["activation_state"],
        "checks": {
            "historical_eight_owner_baseline_preserved": not any(
                issue.startswith("historical_baseline:") for issue in issues
            ),
            "target_identity_is_complete": not any(
                issue.startswith("target_identity:") for issue in issues
            ),
            "activation_is_atomic": not any(
                issue.startswith("activation:") for issue in issues
            ),
            "ownership_is_disjoint": not any(
                issue.startswith("ownership:") for issue in issues
            ),
            "privacy_boundary_is_explicit": not any(
                issue.startswith("privacy:") for issue in issues
            ),
            "existing_approval_identities_are_preserved": not any(
                issue.startswith("approval_effects:") for issue in issues
            ),
            "deployment_contracts_are_enumerated": not any(
                issue.startswith("contract_reconciliation:") for issue in issues
            ),
        },
        "issues": issues,
        "current_owner_services": facts["runtime_service_ids"],
        "target_owner_service": inventory["target_owner_service"],
        "contract_reconciliation": inventory["contract_reconciliation"],
        "privacy": inventory["privacy"],
        "ownership": inventory["ownership"],
        "source_refs": {
            "inventory": str(INVENTORY_PATH),
            "historical_inventory": str(HISTORICAL_INVENTORY_PATH),
            "service_registry": "services/_shared/nex_runtime/app.py",
            "mybee_owner_metadata": "domains/mybee/mybee_ax/metadata.py",
            "canonical_compose": str(COMPOSE_PATH),
        },
    }
    payload["receipt_hash"] = semantic_sha256_hash_ref(payload)
    return payload


def collect_source_facts(root: Path = ROOT) -> dict[str, Any]:
    historical = _read_json(root / HISTORICAL_INVENTORY_PATH)
    compose = _read_yaml(root / COMPOSE_PATH)
    runtime_service_ids = list(SERVICE_SPECS)
    metadata_owner_ids = list(CANONICAL_PLATFORM_OWNERS)
    service_dir_exists = (root / "services/nex-hr").is_dir()
    compose_exists = "nex-hr" in compose.get("services", {})
    registry_exists = "nex-hr" in SERVICE_SPECS
    metadata_exists = "nex-hr" in CANONICAL_PLATFORM_OWNERS
    markers = {
        "service_registry": registry_exists,
        "owner_metadata": metadata_exists,
        "service_package": service_dir_exists,
        "canonical_compose": compose_exists,
    }
    active_markers = sum(markers.values())
    if active_markers == 0:
        activation_state = "PRE_BOOTSTRAP"
    elif active_markers == len(markers):
        activation_state = "ACTIVE"
    else:
        activation_state = "PARTIAL"
    return {
        "historical_owner_ids": [
            item["service_id"] for item in historical["owner_services"]
        ],
        "runtime_service_ids": runtime_service_ids,
        "metadata_owner_ids": metadata_owner_ids,
        "activation_markers": markers,
        "activation_state": activation_state,
        "service_spec": (
            _service_spec_payload(SERVICE_SPECS["nex-hr"])
            if registry_exists
            else None
        ),
    }


def validate_inventory(
    inventory: Mapping[str, Any], facts: Mapping[str, Any]
) -> list[str]:
    issues: list[str] = []
    historical = inventory["historical_baseline"]
    if historical["mutation_policy"] != "PRESERVE_IMMUTABLE":
        issues.append("historical_baseline:mutation_policy")
    if len(facts["historical_owner_ids"]) != historical["owner_service_count"]:
        issues.append("historical_baseline:owner_count")
    if "nex-hr" in facts["historical_owner_ids"]:
        issues.append("historical_baseline:contains_nex_hr")

    target = inventory["target_owner_service"]
    expected_target = {
        "service_id": "nex-hr",
        "package_name": "nex_hr",
        "display_name": "NeX Human Resources",
        "default_port": 8109,
        "database_env": "NEX_HR_DATABASE_URL",
    }
    for field_name, expected in expected_target.items():
        if target.get(field_name) != expected:
            issues.append(f"target_identity:{field_name}")
    if target["background_processes"]:
        issues.append("target_identity:unexpected_background_process")

    state = facts["activation_state"]
    if state == "PARTIAL":
        issues.append("activation:partial_owner_service_promotion")
    elif state == "PRE_BOOTSTRAP":
        expected_current = facts["historical_owner_ids"]
        if facts["runtime_service_ids"] != expected_current:
            issues.append("activation:pre_bootstrap_runtime_owner_drift")
        if set(facts["metadata_owner_ids"]) != set(expected_current):
            issues.append("activation:pre_bootstrap_metadata_owner_drift")
    elif state == "ACTIVE":
        if facts["service_spec"] != {
            key: target[key] for key in expected_target
        }:
            issues.append("activation:service_spec_mismatch")
        if len(facts["runtime_service_ids"]) != inventory["deployment"][
            "target_owner_service_count"
        ]:
            issues.append("activation:target_owner_count")
        if "nex-hr" not in facts["metadata_owner_ids"]:
            issues.append("activation:metadata_owner_missing")

    owned = inventory["ownership"]["owned"]
    forbidden = inventory["ownership"]["forbidden"]
    if len(owned) != len(set(owned)) or set(owned) & set(forbidden):
        issues.append("ownership:overlap_or_duplicate")
    required_references = {"nex-oa", "nex-eos", "nex-wc", "nex-ae-api", "nex-ag"}
    if set(inventory["ownership"]["referenced_authorities"]) != required_references:
        issues.append("ownership:referenced_authorities")

    privacy = inventory["privacy"]
    if not privacy["restricted"] or not privacy["stage_b_projection"]:
        issues.append("privacy:missing_classification")
    if set(privacy["restricted"]) & set(privacy["stage_b_projection"]):
        issues.append("privacy:restricted_stage_b_overlap")

    operation_ids = {
        item["operation_id"] for item in inventory["electronic_approval_effects"]
    }
    if operation_ids != {
        "HR.LEAVE.REQUEST",
        "HR.ATTENDANCE.ADJUST",
        "HR.DIRECT_ATTENDANCE.REQUEST",
        "HR.FLEXIBLE_SCHEDULE.REQUEST",
    }:
        issues.append("approval_effects:identity_drift")

    required_contracts = {
        "shared_service_registry",
        "python_package_and_test_ownership",
        "database_identity_migration_backup_restore",
        "signed_service_trust_and_endpoint_registry",
        "canonical_compose_traefik_oci_and_non_root_entrypoint",
        "ag_health_log_metric_and_incident_projection",
        "quality_coverage_and_full_gate_lanes",
        "electronic_approval_post_approval_effect_delivery",
    }
    if set(inventory["contract_reconciliation"]) != required_contracts:
        issues.append("contract_reconciliation:incomplete")
    return sorted(issues)


def _service_spec_payload(spec: Any) -> dict[str, Any]:
    return {
        "service_id": spec.service_id,
        "package_name": spec.package_name,
        "display_name": spec.display_name,
        "default_port": spec.default_port,
        "database_env": spec.database_env,
    }


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _read_yaml(path: Path) -> dict[str, Any]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected YAML object: {path}")
    return payload


def summary_line(result: Mapping[str, Any]) -> str:
    return (
        "mybee_w80_ca00za1_owner_boundary="
        f"{str(result['status']).lower()} state={result['activation_state']} "
        f"owners={len(result['current_owner_services'])} "
        f"issues={len(result['issues'])}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    result = run_audit()
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if args.summary:
        print(summary_line(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
