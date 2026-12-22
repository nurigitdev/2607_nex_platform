#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from nex_runtime.service_logs import SERVICE_IDS

SCHEMA_VERSION = "mybee.w80.ca00x1.operational_log_inventory.v1"
SLICE_ID = "W80-CA00X.1"
INVENTORY_PATH = Path(
    "deployment/audits/mybee-w80-ca00x1-operational-log-inventory.v1.json"
)
CONTRACT_SCHEMA_PATH = Path("contracts/schemas/common/service_log_entry.v1.schema.json")
BASE_COMPOSE_PATH = Path("deployment/compose/s143-staging.compose.yaml")
CANONICAL_COMPOSE_PATH = Path("deployment/compose/canonical-platform.override.yaml")


def run_inventory(root: Path = ROOT) -> dict[str, Any]:
    expected = _read_json(root / INVENTORY_PATH)
    actual = collect_source_facts(root)
    issues = validate_inventory(expected, actual)
    owners = expected["owner_services"]
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "slice": SLICE_ID,
        "status": "PASS" if not issues else "FAIL",
        "checks": {
            "owner_service_contract_exact": not any(
                issue.startswith("owner_services:") for issue in issues
            ),
            "public_schema_matches_runtime": not any(
                issue.startswith("public_schema_service_ids:") for issue in issues
            ),
            "installed_process_inventory_exact": not any(
                issue.startswith("installed_owner_processes:") for issue in issues
            ),
            "canonical_api_mode_selected": not any(
                issue.startswith("canonical_source_mode:") for issue in issues
            ),
            "api_mode_gap_is_explicit": not any(
                issue.startswith("api_mode_registry_state:") for issue in issues
            ),
            "docker_logging_is_bounded": not any(
                issue.startswith("docker_logging:") for issue in issues
            ),
            "record_classification_is_disjoint": len(set(expected["record_classes"]))
            == len(expected["record_classes"]),
            "diagnostic_payloads_are_explicitly_forbidden": bool(
                expected["envelope"]["forbidden_normal_log_payloads"]
            ),
            "known_gaps_are_frozen": set(_known_gaps(owners, actual)).issubset(
                expected["known_gaps"]
            ),
        },
        "issues": issues,
        "source_refs": {
            "inventory": str(INVENTORY_PATH),
            "contract_schema": str(CONTRACT_SCHEMA_PATH),
            "shared_runtime": "services/_shared/nex_runtime/service_logs.py",
            "base_compose": str(BASE_COMPOSE_PATH),
            "canonical_compose": str(CANONICAL_COMPOSE_PATH),
        },
        "counts": {
            "owner_services": len(owners),
            "owner_stores_active": sum(
                item["persistence_state"] == "ACTIVE" for item in owners
            ),
            "retention_routes_active": sum(
                item["retention_route_state"] == "ACTIVE" for item in owners
            ),
            "owner_query_routes_active": sum(
                item["owner_query_route_state"] == "ACTIVE" for item in owners
            ),
            "emitter_source_files": sum(
                len(item["emitter_sources"]) for item in owners
            ),
            "installed_owner_processes": len(expected["installed_owner_processes"]),
            "record_classes": len(expected["record_classes"]),
            "known_gaps": len(expected["known_gaps"]),
        },
        "owner_services": copy.deepcopy(owners),
        "installed_owner_processes": copy.deepcopy(
            expected["installed_owner_processes"]
        ),
        "infrastructure_components": copy.deepcopy(
            expected["infrastructure_components"]
        ),
        "record_classes": copy.deepcopy(expected["record_classes"]),
        "envelope": copy.deepcopy(expected["envelope"]),
        "known_gaps": copy.deepcopy(expected["known_gaps"]),
        "decisions": copy.deepcopy(expected["decisions"]),
    }
    failed_checks = [name for name, passed in payload["checks"].items() if not passed]
    payload["issues"] = sorted(set([*payload["issues"], *failed_checks]))
    payload["status"] = "PASS" if not payload["issues"] else "FAIL"
    payload["inventory_hash"] = semantic_sha256_hash_ref(payload)
    return payload


def collect_source_facts(root: Path = ROOT) -> dict[str, Any]:
    contract_schema = _read_json(root / CONTRACT_SCHEMA_PATH)
    public_service_ids = contract_schema["properties"]["service_id"]["enum"]
    historical_service_ids = tuple(
        item["service_id"]
        for item in _read_json(root / INVENTORY_PATH)["owner_services"]
    )
    owners = []
    for service_id in historical_service_ids:
        service_dir = root / "services" / service_id
        migration_ref = _service_log_migration_ref(root, service_id)
        source_files = sorted(service_dir.rglob("*.py"))
        source_text = "\n".join(
            path.read_text(encoding="utf-8") for path in source_files
        )
        owners.append(
            {
                "service_id": service_id,
                "migration_ref": migration_ref,
                "persistence_state": "ACTIVE" if migration_ref else "MISSING",
                "retention_route_state": (
                    "ACTIVE"
                    if "register_service_log_retention_routes(" in source_text
                    else "MISSING"
                ),
                "owner_query_route_state": (
                    "ACTIVE"
                    if '"/internal/v1/operations/logs"' in source_text
                    or "'/internal/v1/operations/logs'" in source_text
                    else "MISSING"
                ),
                "emitter_sources": [
                    str(path.relative_to(root))
                    for path in source_files
                    if "ServiceLogEmitter" in path.read_text(encoding="utf-8")
                ],
            }
        )

    base_compose = _read_yaml(root / BASE_COMPOSE_PATH)
    canonical_compose = _read_yaml(root / CANONICAL_COMPOSE_PATH)
    environment = base_compose.get("x-platform-environment", {})
    source_mode = environment.get("NEX_AG_OPERATIONS_SOURCE_MODE")
    logging_config = canonical_compose.get("x-canonical-platform-logging", {})
    installed_services = set(canonical_compose.get("services", {}))
    operations_source = (root / "services/nex-ag/nex_ag/operations.py").read_text(
        encoding="utf-8"
    )
    api_registry_state = (
        "MISSING"
        if 'if resolved_mode in ("memory", "api"):' in operations_source
        and "registry=None" in operations_source
        else "ACTIVE_OR_DRIFTED"
    )
    return {
        "owner_services": owners,
        "public_schema_service_ids": public_service_ids,
        "runtime_service_ids": list(SERVICE_IDS),
        "installed_services": sorted(installed_services),
        "canonical_source_mode": source_mode,
        "api_mode_registry_state": api_registry_state,
        "docker_logging": logging_config,
    }


def validate_inventory(
    expected: Mapping[str, Any], actual: Mapping[str, Any]
) -> list[str]:
    issues: list[str] = []
    issues.extend(
        _validate_owner_service_advancement(
            expected["owner_services"], actual["owner_services"]
        )
    )
    _compare(
        issues,
        "public_schema_service_ids",
        list(SERVICE_IDS),
        actual["public_schema_service_ids"],
    )
    _compare(
        issues,
        "runtime_service_ids",
        list(SERVICE_IDS),
        actual["runtime_service_ids"],
    )
    missing_processes = sorted(
        set(expected["installed_owner_processes"]) - set(actual["installed_services"])
    )
    if missing_processes:
        issues.append(
            f"installed_owner_processes:missing:{','.join(missing_processes)}"
        )
    if actual["canonical_source_mode"] != "api":
        issues.append(
            "canonical_source_mode:expected=api:actual="
            f"{actual['canonical_source_mode']}"
        )
    if actual["api_mode_registry_state"] != "MISSING":
        issues.append(
            "api_mode_registry_state:expected=MISSING:actual="
            f"{actual['api_mode_registry_state']}"
        )
    logging_config = actual["docker_logging"]
    expected_logging = {
        "driver": "local",
        "options": {
            "max-size": "${NEX_CANONICAL_LOG_MAX_SIZE:-20m}",
            "max-file": "${NEX_CANONICAL_LOG_MAX_FILES:-10}",
            "compress": "true",
        },
    }
    _compare(issues, "docker_logging", expected_logging, logging_config)
    expected_gaps = set(expected["known_gaps"])
    actual_gaps = set(_known_gaps(expected["owner_services"], actual))
    unexpected_gaps = sorted(actual_gaps - expected_gaps)
    if unexpected_gaps:
        issues.append(f"known_gaps:unexpected:{','.join(unexpected_gaps)}")
    return sorted(issues)


def _validate_owner_service_advancement(
    expected_owners: Sequence[Mapping[str, Any]],
    actual_owners: Sequence[Mapping[str, Any]],
) -> list[str]:
    issues: list[str] = []
    expected_by_id = {item["service_id"]: item for item in expected_owners}
    actual_by_id = {item["service_id"]: item for item in actual_owners}
    if set(expected_by_id) != set(actual_by_id):
        return [
            "owner_services:service_ids:expected="
            f"{_stable_json(sorted(expected_by_id))}:actual="
            f"{_stable_json(sorted(actual_by_id))}"
        ]
    for service_id, expected in expected_by_id.items():
        actual = actual_by_id[service_id]
        for field_name in ("persistence_state", "retention_route_state"):
            if expected[field_name] == "ACTIVE" and actual[field_name] != "ACTIVE":
                issues.append(f"owner_services:{service_id}:{field_name}:regressed")
        expected_migration = expected["migration_ref"]
        if (
            expected_migration is not None
            and actual["migration_ref"] != expected_migration
        ):
            issues.append(f"owner_services:{service_id}:migration_ref:regressed")
        missing_emitters = sorted(
            set(expected["emitter_sources"]) - set(actual["emitter_sources"])
        )
        if missing_emitters:
            issues.append(
                f"owner_services:{service_id}:emitter_sources:missing:"
                f"{','.join(missing_emitters)}"
            )
    return issues


def _known_gaps(
    expected_owners: Sequence[Mapping[str, Any]], actual: Mapping[str, Any]
) -> list[str]:
    owners = actual["owner_services"]
    gaps: list[str] = []
    if all(item["owner_query_route_state"] == "MISSING" for item in owners):
        gaps.append("OWNER_QUERY_ROUTE_MISSING_ALL_OWNERS")
    eos = _owner(owners, "nex-eos")
    wa = _owner(owners, "nex-wa")
    if eos["persistence_state"] == "MISSING":
        gaps.append("EOS_SERVICE_LOG_STORE_MISSING")
    if eos["retention_route_state"] == "MISSING":
        gaps.append("EOS_RETENTION_ROUTE_MISSING")
    if wa["retention_route_state"] == "MISSING":
        gaps.append("WA_RETENTION_ROUTE_MISSING")
    if actual["api_mode_registry_state"] == "MISSING":
        gaps.append("INSTALLED_API_MODE_CROSS_SERVICE_REGISTRY_MISSING")
    if any(not item["emitter_sources"] for item in owners) or len(
        [source for item in owners for source in item["emitter_sources"]]
    ) < len(expected_owners):
        gaps.append("INSTALLED_PROCESS_INSTRUMENTATION_INCOMPLETE")
    gaps.append("TENANT_AND_OPERATION_FIELDS_NOT_FIRST_CLASS")
    return gaps


def _owner(owners: Sequence[Mapping[str, Any]], service_id: str) -> Mapping[str, Any]:
    return next(item for item in owners if item["service_id"] == service_id)


def _service_log_migration_ref(root: Path, service_id: str) -> str | None:
    migration_dir = root / "database" / service_id / "migrations"
    if not migration_dir.is_dir():
        return None
    matches = [
        path
        for path in sorted(migration_dir.glob("*.sql"))
        if "CREATE TABLE IF NOT EXISTS service_log_entries"
        in path.read_text(encoding="utf-8")
    ]
    if len(matches) > 1:
        raise ValueError(f"multiple service log migrations found for {service_id}")
    return str(matches[0].relative_to(root)) if matches else None


def _compare(issues: list[str], name: str, expected: Any, actual: Any) -> None:
    if expected != actual:
        issues.append(
            f"{name}:expected={_stable_json(expected)}:actual={_stable_json(actual)}"
        )


def _stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected object in {path}")
    return value


def _read_yaml(path: Path) -> dict[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected object in {path}")
    return value


def summary_line(result: Mapping[str, Any]) -> str:
    counts = result["counts"]
    return (
        "mybee_w80_ca00x1_operational_log_inventory="
        f"{str(result['status']).lower()} owners={counts['owner_services']} "
        f"stores={counts['owner_stores_active']} "
        f"retention={counts['retention_routes_active']} "
        f"emitters={counts['emitter_source_files']} gaps={counts['known_gaps']} "
        f"issues={len(result['issues'])}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    result = run_inventory()
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if args.summary or args.output is None:
        print(summary_line(result))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
