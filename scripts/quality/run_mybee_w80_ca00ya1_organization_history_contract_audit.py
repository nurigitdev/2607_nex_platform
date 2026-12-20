#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CONTRACT_PATH = Path(
    "domains/mybee/config/organization_history/"
    "w80_ca00ya_organization_history_foundation.v1.json"
)
EOS_MIGRATIONS = Path("database/nex-eos/migrations")
OA_MIGRATIONS = Path("database/nex-oa/migrations")
ORGANIZATION_SOURCE = Path("services/nex-eos/nex_eos/organization.py")
ORGANIZATION_API = Path("services/nex-eos/nex_eos/organization_api.py")
PROJECT_HISTORY_SOURCE = Path(
    "services/nex-eos/nex_eos/project_membership_history.py"
)
PROJECT_HISTORY_MIGRATION = Path(
    "database/nex-eos/migrations/2577_eos_project_membership_history.sql"
)

SCHEMA_VERSION = "nex.mybee.w80.ca00ya1.organization-history-contract-audit.v1"
SLICE_ID = "W80-CA00Y-A.1"
_MIGRATION = re.compile(r"^(\d+_[a-z0-9_]+)\.sql$")
_DIRECT_MUTATION = re.compile(
    r"EOS_(?:ORG_UNIT|ORG_MEMBERSHIP|POSITION_ASSIGNMENT)_TABLE\s*"
    r"\.(?:insert|update|delete)\s*\(",
)


def run_audit(root: Path = ROOT) -> dict[str, Any]:
    contract = _json(root / CONTRACT_PATH)
    organization = _text(root / ORGANIZATION_SOURCE)
    organization_api = _text(root / ORGANIZATION_API)
    project_history = _text(root / PROJECT_HISTORY_SOURCE)
    project_migration = _text(root / PROJECT_HISTORY_MIGRATION)
    eos_head = _migration_head(root / EOS_MIGRATIONS)
    oa_head = _migration_head(root / OA_MIGRATIONS)

    baseline = contract.get("source_baseline", {})
    writers = contract.get("writer_inventory", {})
    temporal = contract.get("temporal_contract", {})
    histories = contract.get("history_contracts", {})
    mechanics = contract.get("shared_history_mechanics", {})
    receipt = contract.get("observation_receipt_contract", {})
    decisions = contract.get("migration_decisions", {})
    product_mutations = _direct_product_mutation_hits(root)

    methods = set(writers.get("repository_methods", []))
    checks = {
        "contract_schema_exact": contract.get("schema_version")
        == "nex.mybee.w80.ca00ya.organization-history-foundation.v1",
        "contract_slice_exact": contract.get("slice") == SLICE_ID,
        "eos_migration_floor_present_and_not_regressed": _floor_is_admitted(
            root / EOS_MIGRATIONS,
            eos_head,
            baseline.get("eos_migration_floor"),
        ),
        "oa_migration_floor_present_and_not_regressed": _floor_is_admitted(
            root / OA_MIGRATIONS,
            oa_head,
            baseline.get("oa_migration_floor"),
        ),
        "current_projection_schema_present": all(
            token in organization
            for token in (
                '"eos_org_unit"',
                '"eos_org_membership"',
                '"eos_position"',
                '"eos_position_assignment"',
                'Column("effective_from", DateTime(timezone=True), nullable=False)',
                'Column("effective_until", DateTime(timezone=True), nullable=True)',
                'Column("version", Integer, nullable=False)',
            )
        ),
        "all_repository_writers_inventoried": methods
        == {
            "create_org_unit",
            "revise_org_unit",
            "create_position",
            "assign_membership",
            "transition_membership",
            "assign_position",
            "transition_position_assignment",
        }
        and all(f"def {name}(" in organization for name in methods),
        "organization_api_uses_repository_writers": all(
            f"repository.{name}(" in organization_api
            for name in methods
            if name != "create_position"
        )
        and "repository.create_position(" in organization_api,
        "mutable_current_paths_proven": all(
            token in organization
            for token in (
                "EOS_ORG_UNIT_TABLE.update()",
                "def _transition_record(",
                "table.update()",
                '"version": expected + 1',
                "EOS_ORG_UNIT_TABLE.c.version == expected",
                "table.c.version == expected",
            )
        ),
        "no_direct_product_table_mutation": not product_mutations,
        "three_typed_histories_frozen": set(histories)
        == {
            "organization_unit",
            "organization_membership",
            "leadership_assignment",
        }
        and {
            value.get("history_table") for value in histories.values()
        }
        == {
            "eos_org_unit_history",
            "eos_org_membership_history",
            "eos_position_assignment_history",
        },
        "dual_time_contract_frozen": temporal.get("interval_semantics")
        == "HALF_OPEN"
        and temporal.get("authorization_time") == "CURRENT_SERVER_TIME"
        and temporal.get("historical_authority_revival_allowed") is False,
        "project_history_reuse_mechanics_present": all(
            token in project_history
            for token in (
                "semantic_sha256_hash_ref",
                "history_origin",
                "history_completeness",
                "source_version",
                "replay semantics conflict",
            )
        )
        and all(
            token in project_migration
            for token in (
                "BEFORE UPDATE OR DELETE ON eos_project_membership_history",
                "PARTIAL_PRE_FOUNDATION",
                "ON CONFLICT (tenant_id, project_membership_id, source_version)",
            )
        ),
        "reuse_and_nonreuse_are_explicit": {
            "DETERMINISTIC_EVENT_ID",
            "SOURCE_VERSION_REPLAY_IDENTITY",
            "COMPLETENESS_CLASSIFICATION",
            "DB_UPDATE_DELETE_REJECTION",
        }.issubset(set(mechanics.get("reused", [])))
        and {
            "PROJECT_MEMBER_ROLE_TAXONOMY",
            "OA_PROJECT_ENTITLEMENT_INBOX_AS_ORG_HISTORY",
            "HISTORICAL_SELF_AS_ORG_SCOPE",
        }.issubset(set(mechanics.get("not_reused", []))),
        "receipt_separates_current_authority_and_observation": receipt.get(
            "authority_owner"
        )
        == "OA_CURRENT_AUTHORIZATION"
        and receipt.get("organization_owner") == "EOS_ORGANIZATION_HISTORY"
        and receipt.get("bearer_grant") is False
        and receipt.get("write_allowed") is False
        and receipt.get("browser_or_model_authority_fields") == [],
        "migration_expected_without_reserved_number": decisions.get(
            "eos_history_migration_expected"
        )
        is True
        and decisions.get("oa_history_migration_expected") is False
        and decisions.get("migration_number_reserved") is False,
        "no_new_runtime_or_remote_provider": decisions.get(
            "new_process_worker_queue"
        )
        is False
        and decisions.get("remote_provider_required") is False,
        "next_slice_exact": contract.get("next_slice") == "W80-CA00Y-A.2",
    }
    issues = sorted(name for name, passed in checks.items() if not passed)
    issues.extend(f"direct_product_mutation:{value}" for value in product_mutations)
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": SLICE_ID,
        "status": "PASS" if not issues else "FAIL",
        "checks": checks,
        "issues": sorted(set(issues)),
        "migration_heads": {"nex-eos": eos_head, "nex-oa": oa_head},
        "writer_inventory": sorted(methods),
        "source_refs": {
            "contract": str(CONTRACT_PATH),
            "organization": str(ORGANIZATION_SOURCE),
            "organization_api": str(ORGANIZATION_API),
            "project_history": str(PROJECT_HISTORY_SOURCE),
            "project_history_migration": str(PROJECT_HISTORY_MIGRATION),
        },
        "decisions": {
            "history_tables": [
                "eos_org_unit_history",
                "eos_org_membership_history",
                "eos_position_assignment_history",
            ],
            "current_projection_retained": True,
            "project_history_mechanics": "REUSE_SHARED_MECHANICS_ONLY",
            "authorization": "FRESH_CURRENT_AUTHORITY_PLUS_HISTORICAL_OBSERVATION",
            "pre_foundation": "PARTIAL_FAIL_CLOSED",
            "runtime_changed": False,
            "nsl_changed": False,
            "new_process_worker_or_queue": False,
            "next_slice": "W80-CA00Y-A.2",
        },
    }


def _migration_head(path: Path) -> str:
    versions = [
        matched.group(1)
        for item in path.glob("*.sql")
        if (matched := _MIGRATION.fullmatch(item.name))
    ]
    if not versions:
        raise ValueError(f"migration inventory is empty: {path}")
    return max(versions, key=lambda value: (int(value.split("_", 1)[0]), value))


def _floor_is_admitted(path: Path, head: str, floor: object) -> bool:
    if not isinstance(floor, str) or not (path / f"{floor}.sql").is_file():
        return False
    return int(head.split("_", 1)[0]) >= int(floor.split("_", 1)[0])


def _direct_product_mutation_hits(root: Path) -> list[str]:
    hits: list[str] = []
    audit_source = Path(__file__).resolve()
    for base in (root / "services", root / "scripts"):
        for path in base.rglob("*.py"):
            if path.resolve() in {
                (root / ORGANIZATION_SOURCE).resolve(),
                audit_source,
            }:
                continue
            if _DIRECT_MUTATION.search(path.read_text(encoding="utf-8")):
                hits.append(str(path.relative_to(root)))
    return sorted(hits)


def _json(path: Path) -> Mapping[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"JSON document must be an object: {path}")
    return value


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def summary_line(result: Mapping[str, Any]) -> str:
    return (
        "mybee_w80_ca00ya1_organization_history_contract_audit="
        f"{str(result['status']).lower()} "
        f"eos_head={result['migration_heads']['nex-eos']} "
        f"oa_head={result['migration_heads']['nex-oa']} "
        f"writers={len(result['writer_inventory'])} "
        f"issues={len(result['issues'])}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    result = run_audit()
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    if args.summary:
        print(summary_line(result))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
