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
    "w80_ca00yb_organization_scoped_read_contract.v1.json"
)
STAGE_A_PATH = Path(
    "domains/mybee/config/organization_history/"
    "w80_ca00ya_organization_history_foundation.v1.json"
)
TEMPORAL_PROJECT_PATH = Path(
    "domains/mybee/config/project_history/w80_ca00wb_temporal_query_contract.v1.json"
)
ORGANIZATION_HISTORY_PATH = Path("services/nex-eos/nex_eos/organization_history.py")
ORGANIZATION_AUTH_PATH = Path(
    "services/nex-eos/nex_eos/organization_historical_authorization.py"
)
PROPOSAL_API_PATH = Path("services/nex-eos/nex_eos/business_proposal_api.py")
PROPOSAL_PATH = Path("services/nex-eos/nex_eos/business_proposals.py")
VOUCHER_API_PATH = Path("services/nex-eos/nex_eos/business_voucher_api.py")
VOUCHER_PATH = Path("services/nex-eos/nex_eos/business_voucher_drafts.py")
SCOPED_APPROVAL_PATH = Path("services/nex-eos/nex_eos/scoped_approvals.py")
OPERATION_NAMES_PATH = Path("services/_shared/nex_runtime/operation_names.py")
REGISTRY_PATH = Path(
    "deployment/environments/ae-product-capability-registry.mybee-m1.v10.json"
)
ACTIVATION_PATH = Path("deployment/locks/ae-mybee-m1-runtime-activation.v10.json")
EOS_MIGRATIONS = Path("database/nex-eos/migrations")
OA_MIGRATIONS = Path("database/nex-oa/migrations")

SCHEMA_VERSION = "nex.mybee.w80.ca00yb1.source-operation-audit.v1"
SLICE_ID = "W80-CA00Y-B.1"
_MIGRATION = re.compile(r"^(\d+_[a-z0-9_]+)\.sql$")


def run_audit(root: Path = ROOT) -> dict[str, Any]:
    contract = _json(root / CONTRACT_PATH)
    stage_a = _json(root / STAGE_A_PATH)
    temporal_project = _json(root / TEMPORAL_PROJECT_PATH)
    registry = _json(root / REGISTRY_PATH)
    activation = _json(root / ACTIVATION_PATH)
    organization_history = _text(root / ORGANIZATION_HISTORY_PATH)
    organization_auth = _text(root / ORGANIZATION_AUTH_PATH)
    proposal_api = _text(root / PROPOSAL_API_PATH)
    proposal = _text(root / PROPOSAL_PATH)
    voucher_api = _text(root / VOUCHER_API_PATH)
    voucher = _text(root / VOUCHER_PATH)
    scoped_approval = _text(root / SCOPED_APPROVAL_PATH)
    operation_names = _text(root / OPERATION_NAMES_PATH)

    operations = {
        item.get("operation_id"): item
        for item in contract.get("operation_family", [])
        if isinstance(item, Mapping)
    }
    expected_operations = {
        "PROJECT.PROJECT.LIST",
        "PROJECT.PROJECT.GET",
        "BUSINESS.PROPOSAL.LIST",
        "BUSINESS.PROPOSAL.GET",
        "FINANCE.VOUCHER.LIST",
        "FINANCE.VOUCHER.GET",
        "FINANCE.PROJECT_PNL.LIST",
        "FINANCE.PROJECT_PNL.GET",
    }
    registry_active = {
        item.get("capability", {}).get("capability_id")
        for item in registry.get("registrations", [])
        if item.get("capability", {}).get("status") == "ACTIVE"
    }
    activation_active = set(activation.get("runtime_selectable_capabilities", []))
    submission = contract.get("submission_time_authority", {})
    proposal_submission = submission.get("business_proposal", {})
    voucher_submission = submission.get("voucher", {})
    selector = contract.get("organization_selector_contract", {})
    authorization = contract.get("authorization_contract", {})
    query = contract.get("query_contract", {})
    migration = contract.get("migration_decision", {})
    decisions = contract.get("implementation_decisions", {})

    checks = {
        "contract_identity_exact": (
            contract.get("schema_version")
            == "nex.mybee.w80.ca00yb.organization-scoped-read-contract.v1"
            and contract.get("slice") == SLICE_ID
        ),
        "stage_a_is_admitted": (
            stage_a.get("schema_version")
            == "nex.mybee.w80.ca00ya.organization-history-foundation.v1"
            and (root / EOS_MIGRATIONS / "2579_eos_organization_history.sql").is_file()
            and (
                root
                / EOS_MIGRATIONS
                / "2580_eos_organization_history_writer_guard.sql"
            ).is_file()
        ),
        "temporal_project_contract_is_reused": (
            temporal_project.get("schema_version")
            == "nex.mybee.w80.ca00wb.temporal-query-contract.v1"
        ),
        "operation_family_exact": set(operations) == expected_operations,
        "project_and_pnl_self_runtime_active": {
            "PROJECT.PROJECT.LIST",
            "PROJECT.PROJECT.GET",
            "FINANCE.PROJECT_PNL.LIST",
            "FINANCE.PROJECT_PNL.GET",
        }
        <= registry_active
        and registry_active == activation_active,
        "proposal_owner_routes_exist": all(
            token in proposal_api
            for token in (
                'operation_id="BUSINESS.PROPOSAL.GET"',
                'operation_id="BUSINESS.PROPOSAL.LIST"',
                "repository.list_owner(",
            )
        ),
        "proposal_current_aggregate_is_not_history": all(
            token in proposal
            for token in (
                'Column("submitted_at", DateTime(timezone=True), nullable=True)',
                '"submitted_at": None',
                '"submitted_at": now',
            )
        ),
        "voucher_owner_routes_exist": all(
            token in voucher_api
            for token in (
                'operation_id="FINANCE.VOUCHER_PRE_SUBMISSION.LIST"',
                'operation_id="FINANCE.VOUCHER_PRE_SUBMISSION.GET"',
                'operation_id="FINANCE.VOUCHER_PRE_SUBMISSION.SUBMIT_FOR_ACCOUNTING"',
            )
        )
        and "def submit(" in voucher,
        "revision_scoped_submission_authority_exists": all(
            token in scoped_approval
            for token in (
                'Column("purpose", String(32), nullable=False)',
                'Column("subject_ref", String(256), nullable=False)',
                'Column("subject_revision", Integer, nullable=False)',
                'Column("requester_id", String(128), nullable=False)',
                'Column("created_at", DateTime(timezone=True), nullable=False)',
            )
        )
        and proposal_submission.get("purpose") == "DOCUMENT_SIGNOFF"
        and voucher_submission.get("purpose") == "ACCOUNTING_POSTING"
        and proposal_submission.get("submitted_at_field") == "created_at"
        and voucher_submission.get("submitted_at_field") == "created_at"
        and submission.get("updated_at_allowed") is False,
        "canonical_voucher_read_is_absent": (
            '"FINANCE.VOUCHER.LIST"' not in operation_names
            and '"FINANCE.VOUCHER.GET"' not in operation_names
        ),
        "stage_a_point_resolver_and_receipt_exist": all(
            token in organization_history
            for token in (
                "def resolve_observation(",
                '"next_roster_cursor"',
                '"evidence_hash"',
            )
        )
        and all(
            token in organization_auth
            for token in (
                "def authorize_and_resolve(",
                "def consume_receipt(",
                'ORGANIZATION_HISTORY_READ_SCOPE = "tenant:organization:read"',
            )
        ),
        "selector_is_server_bound_and_bounded": (
            selector.get("scope_modes") == ["SELF", "LED_ORGANIZATION"]
            and selector.get("roster_time_modes") == ["CURRENT", "AS_OF", "DURING"]
            and selector.get("maximum_roster_page_size") == 100
            and selector.get("maximum_result_page_size") == 100
            and selector.get("browser_or_model_trusted_fields") == []
            and "aggregate_roster_digest" in selector.get("server_bound_fields", [])
        ),
        "authorization_is_dual_time_and_fail_closed": (
            authorization.get("current_authority_revalidation_required") is True
            and authorization.get("current_leadership_revalidation_required") is True
            and authorization.get("historical_authority_revival_allowed") is False
            and authorization.get("derived_project_set_is_durable_grant") is False
            and authorization.get("wc_read_queue_allowed") is False
        ),
        "set_query_and_temporal_joins_are_frozen": (
            query.get("set_based_owner_query_required") is True
            and query.get("n_plus_one_self_queries_allowed") is False
            and query.get("proposal_submission_join")
            == "APPROVAL_CASE_CREATED_AT_WITHIN_ORG_MEMBERSHIP"
            and query.get("voucher_submission_join")
            == "APPROVAL_CASE_CREATED_AT_WITHIN_ORG_MEMBERSHIP"
        ),
        "focused_index_migration_is_justified": (
            migration.get("new_table_expected") is False
            and migration.get("new_submission_column_expected") is False
            and migration.get("focused_eos_index_migration_expected") is True
            and migration.get("index_columns")
            == ["tenant_id", "purpose", "requester_id", "created_at", "case_id"]
            and "requester_id" not in _scoped_approval_index_columns(scoped_approval)
        ),
        "runtime_topology_is_unchanged": (
            decisions.get("new_process_worker_queue_or_image") is False
            and decisions.get("nsl_compiler_or_runtime_change") is False
            and decisions.get("write_activation") is False
            and decisions.get("remote_provider_required") is False
        ),
        "next_slice_exact": decisions.get("next_slice") == "W80-CA00Y-B.2",
    }
    issues = sorted(name for name, passed in checks.items() if not passed)
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": SLICE_ID,
        "status": "PASS" if not issues else "FAIL",
        "checks": checks,
        "issues": issues,
        "migration_heads": {
            "nex-eos": _migration_head(root / EOS_MIGRATIONS),
            "nex-oa": _migration_head(root / OA_MIGRATIONS),
        },
        "operation_states": {
            operation_id: {
                "self": item.get("self_runtime_state"),
                "organization": item.get("organization_runtime_state"),
                "target_version": item.get("target_contract_version"),
                "oa_action": item.get("oa_action"),
            }
            for operation_id, item in sorted(operations.items())
        },
        "submission_authority": {
            "business_proposal": proposal_submission,
            "voucher": voucher_submission,
        },
        "decisions": {
            "new_tables": False,
            "new_submission_columns": False,
            "focused_index_migration": True,
            "new_process_worker_queue_or_image": False,
            "next_slice": "W80-CA00Y-B.2",
        },
    }


def _scoped_approval_index_columns(source: str) -> set[str]:
    match = re.search(
        r'Index\(\s*"ix_eos_scoped_approval_state"(?P<body>.*?)\n\)',
        source,
        re.DOTALL,
    )
    return set() if match is None else set(re.findall(r"\.c\.([a-z_]+)", match.group("body")))


def _migration_head(path: Path) -> str:
    versions = [
        match.group(1)
        for item in path.glob("*.sql")
        if (match := _MIGRATION.fullmatch(item.name))
    ]
    if not versions:
        raise ValueError(f"migration inventory is empty: {path}")
    return max(versions, key=lambda value: (int(value.split("_", 1)[0]), value))


def _json(path: Path) -> Mapping[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"JSON document must be an object: {path}")
    return value


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def summary_line(result: Mapping[str, Any]) -> str:
    return (
        "mybee_w80_ca00yb1_source_operation_reconciliation="
        f"{str(result['status']).lower()} "
        f"operations={len(result['operation_states'])} "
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
