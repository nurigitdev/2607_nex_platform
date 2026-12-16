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
    "domains/mybee/config/project_history/w80_ca00wa_temporal_foundation.v1.json"
)
EOS_MIGRATIONS = Path("database/nex-eos/migrations")
OA_MIGRATIONS = Path("database/nex-oa/migrations")
EOS_MEMBER_MIGRATION = Path("database/nex-eos/migrations/2514_eos_project_member.sql")
OA_GRANT_MIGRATION = Path("database/nex-oa/migrations/2518_oa_project_grant.sql")
OA_INBOX_MIGRATION = Path(
    "database/nex-oa/migrations/2519_oa_project_entitlement_inbox.sql"
)
EOS_MEMBER_SOURCE = Path("services/nex-eos/nex_eos/project_memberships.py")
EOS_LIFECYCLE_SOURCE = Path("services/nex-eos/nex_eos/project_lifecycle_events.py")
EOS_ENTITLEMENT_SOURCE = Path("services/nex-eos/nex_eos/project_entitlement_events.py")
OA_ENTITLEMENT_SOURCE = Path("services/nex-oa/nex_oa/project_entitlement_sync.py")

SCHEMA_VERSION = "nex.mybee.w80.ca00wa1.temporal-contract-audit.v1"
SLICE_ID = "W80-CA00W-A.1"
_MIGRATION = re.compile(r"^(\d+_[a-z0-9_]+)\.sql$")
_FORBIDDEN_DELETE = re.compile(
    r"(?:delete\s+from|truncate\s+(?:table\s+)?)\s+"
    r"(?:oa_project_entitlement_inbox|eos_outbox)\b",
    re.IGNORECASE,
)


def run_audit(root: Path = ROOT) -> dict[str, Any]:
    contract = _json(root / CONTRACT_PATH)
    eos_head = _migration_head(root / EOS_MIGRATIONS)
    oa_head = _migration_head(root / OA_MIGRATIONS)
    member_migration = _text(root / EOS_MEMBER_MIGRATION)
    oa_grant_migration = _text(root / OA_GRANT_MIGRATION)
    oa_inbox_migration = _text(root / OA_INBOX_MIGRATION)
    member_source = _text(root / EOS_MEMBER_SOURCE)
    lifecycle_source = _text(root / EOS_LIFECYCLE_SOURCE)
    entitlement_source = _text(root / EOS_ENTITLEMENT_SOURCE)
    oa_source = _text(root / OA_ENTITLEMENT_SOURCE)
    deletion_hits = _retention_delete_hits(root)

    baseline = contract.get("source_baseline", {})
    temporal = contract.get("temporal_contract", {})
    event_contract = contract.get("membership_history_event_contract", {})
    request_contract = contract.get("historical_decision_request_contract", {})
    receipt_contract = contract.get("historical_decision_receipt_contract", {})
    decisions = contract.get("migration_decisions", {})

    checks = {
        "contract_schema_exact": contract.get("schema_version")
        == "nex.mybee.w80.ca00wa.temporal-foundation.v1",
        "contract_slice_exact": contract.get("slice") == SLICE_ID,
        "eos_migration_baseline_present_and_not_regressed": (
            baseline.get("eos_migration_head")
            == "2576_eos_direct_consent_authority_role"
            and (
                root / EOS_MIGRATIONS / "2576_eos_direct_consent_authority_role.sql"
            ).is_file()
            and _migration_number(eos_head) >= 2576
        ),
        "oa_migration_baseline_present_and_not_regressed": (
            baseline.get("oa_migration_head")
            == "2560_oa_administrative_session_authority"
            and (
                root / OA_MIGRATIONS / "2560_oa_administrative_session_authority.sql"
            ).is_file()
            and _migration_number(oa_head) >= 2560
        ),
        "current_membership_projection_has_temporal_fields": all(
            token in member_migration
            for token in (
                "valid_from TIMESTAMPTZ NOT NULL",
                "valid_to TIMESTAMPTZ NULL",
                "status IN ('ACTIVE', 'REMOVED')",
                "UNIQUE (tenant_id, project_id, subject_id)",
            )
        ),
        "reactivation_overwrites_current_interval": all(
            token in member_source
            for token in (
                '"status": "ACTIVE"',
                '"valid_from": record["valid_from"]',
                '"valid_to": None',
            )
        ),
        "oa_grant_is_current_projection": all(
            token in oa_grant_migration
            for token in (
                "PRIMARY KEY (tenant_id, project_code, subject_id)",
                "grant_status IN ('ACTIVE', 'REVOKED')",
                "source_version BIGINT NOT NULL",
            )
        ),
        "oa_inbox_is_versioned_immutable_snapshot_store": all(
            token in oa_inbox_migration
            for token in (
                "event_payload JSONB NOT NULL",
                "event_payload_hash TEXT NOT NULL",
                "UNIQUE (tenant_id, project_code, source_version)",
                "CHECK (inbox_state = 'APPLIED')",
            )
        ),
        "oa_snapshot_contains_complete_member_set": all(
            token in oa_source
            for token in (
                '"members"',
                '"project_status"',
                '"source_version"',
                "semantic_sha256_hash_ref(payload)",
            )
        ),
        "eos_entitlement_snapshot_is_hash_bound": all(
            token in entitlement_source
            for token in (
                '"schema_version": "eos.project_entitlement_snapshot.v1"',
                '"members": normalized_members',
                "payload_hash = semantic_sha256_hash_ref(payload)",
            )
        ),
        "project_lifecycle_event_is_hash_bound_and_versioned": all(
            token in lifecycle_source
            for token in (
                'PROJECT_LIFECYCLE_EVENT_TYPE = "PROJECT_LIFECYCLE_CHANGED"',
                '"project_version": version',
                "payload_hash = semantic_sha256_hash_ref(payload)",
            )
        ),
        "no_product_retention_delete_path": not deletion_hits,
        "half_open_interval_frozen": temporal.get("interval_semantics") == "HALF_OPEN",
        "history_is_append_only": event_contract.get("mutability")
        == "APPEND_ONLY_DB_PROTECTED",
        "authority_subject_is_server_bound": request_contract.get("server_bound_fields")
        == ["tenant_id", "subject_id"],
        "receipt_forbids_credentials_and_private_payload": {
            "access_token",
            "refresh_token",
            "session_secret",
            "password",
            "raw_prompt",
            "payroll_rows",
            "pnl_amounts",
        }
        == set(receipt_contract.get("forbidden_fields", [])),
        "eos_migration_expected_without_reserved_number": decisions.get(
            "eos_membership_history_migration_expected"
        )
        is True
        and decisions.get("migration_number_reserved") is False,
        "oa_migration_not_expected": decisions.get("oa_history_migration_expected")
        is False,
        "no_new_runtime_or_remote_provider": decisions.get("new_process_worker_queue")
        is False
        and decisions.get("remote_provider_required") is False,
        "next_slice_exact": contract.get("next_slice") == "W80-CA00W-A.2",
    }
    issues = sorted(name for name, passed in checks.items() if not passed)
    issues.extend(f"retention_delete:{value}" for value in deletion_hits)
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "slice": SLICE_ID,
        "status": "PASS" if not issues else "FAIL",
        "checks": checks,
        "issues": sorted(set(issues)),
        "migration_heads": {"nex-eos": eos_head, "nex-oa": oa_head},
        "source_refs": {
            "contract": str(CONTRACT_PATH),
            "eos_member_migration": str(EOS_MEMBER_MIGRATION),
            "oa_grant_migration": str(OA_GRANT_MIGRATION),
            "oa_inbox_migration": str(OA_INBOX_MIGRATION),
            "eos_membership": str(EOS_MEMBER_SOURCE),
            "eos_lifecycle": str(EOS_LIFECYCLE_SOURCE),
            "eos_entitlement": str(EOS_ENTITLEMENT_SOURCE),
            "oa_entitlement": str(OA_ENTITLEMENT_SOURCE),
        },
        "decisions": {
            "eos_membership_history": "ADDITIVE_MIGRATION_REQUIRED",
            "oa_history_store": "REUSE_ENTITLEMENT_INBOX",
            "project_lifecycle_history": "REUSE_DURABLE_OUTBOX_PAYLOAD",
            "historical_authorization": "FRESH_AUTHORITY_PLUS_HISTORY",
            "runtime_changed": False,
            "nsl_changed": False,
            "new_process_worker_or_queue": False,
            "next_slice": "W80-CA00W-A.2",
        },
    }
    return result


def _migration_head(path: Path) -> str:
    versions = []
    for item in path.glob("*.sql"):
        matched = _MIGRATION.fullmatch(item.name)
        if matched:
            versions.append(matched.group(1))
    if not versions:
        raise ValueError(f"migration inventory is empty: {path}")
    return max(versions, key=lambda value: (int(value.split("_", 1)[0]), value))


def _migration_number(version: str) -> int:
    return int(version.split("_", 1)[0])


def _retention_delete_hits(root: Path) -> list[str]:
    hits = []
    for relative in (Path("services"), Path("scripts"), Path("database")):
        base = root / relative
        for suffix in ("*.py", "*.sql", "*.sh"):
            for path in base.rglob(suffix):
                text = path.read_text(encoding="utf-8")
                if _FORBIDDEN_DELETE.search(text):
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
        "mybee_w80_ca00wa1_temporal_contract_audit="
        f"{str(result['status']).lower()} "
        f"eos_head={result['migration_heads']['nex-eos']} "
        f"oa_head={result['migration_heads']['nex-oa']} "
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
