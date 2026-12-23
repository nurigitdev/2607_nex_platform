#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

INVENTORY_PATH = Path(
    "deployment/audits/mybee-w80-ca00za9a-authority-effect-contract.v1.json"
)
SCHEMA_VERSION = "mybee.w80.ca00za9a.contract-audit.v1"
OPERATIONS = frozenset(
    {
        "HR.LEAVE.REQUEST",
        "HR.ATTENDANCE.ADJUST",
        "HR.DIRECT_ATTENDANCE.REQUEST",
        "HR.FLEXIBLE_SCHEDULE.REQUEST",
    }
)
REQUIRED_BINDINGS = frozenset(
    {
        "oa_authority",
        "eos_oa_client",
        "eos_identity",
        "eos_org_history",
        "eos_org_scope",
        "eos_operator_context",
        "wc_delivery",
        "ae_relay",
        "eos_signoff",
        "eos_document",
        "eos_transaction",
        "eos_publication",
        "eos_routing",
        "eos_process",
        "hr_effect",
        "hr_workforce",
        "hr_monthly",
    }
)


def _symbols(body, prefix=""):
    found = {}
    for node in body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            name = prefix + node.name
            found[name] = node.lineno
            if isinstance(node, ast.ClassDef):
                found.update(_symbols(node.body, name + "."))
    return found


def _table_columns(tree):
    tables = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            continue
        if not isinstance(node.value.func, ast.Name) or node.value.func.id != "Table":
            continue
        columns = []
        for argument in node.value.args:
            if (
                isinstance(argument, ast.Call)
                and isinstance(argument.func, ast.Name)
                and argument.func.id == "Column"
                and argument.args
                and isinstance(argument.args[0], ast.Constant)
                and isinstance(argument.args[0].value, str)
            ):
                columns.append(argument.args[0].value)
        for target in node.targets:
            if isinstance(target, ast.Name):
                tables[target.id] = columns
    return tables


def collect_source_facts(inventory, root=ROOT):
    root = root.resolve()
    facts = {}
    for binding in inventory["source_bindings"]:
        relative = Path(binding["path"])
        path = (root / relative).resolve()
        if relative.is_absolute() or not path.is_relative_to(root):
            raise ValueError("source path must remain inside the repository")
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(relative))
        symbols = _symbols(tree.body)
        tables = _table_columns(tree)
        facts[binding["id"]] = {
            "path": relative.as_posix(),
            "source_hash": semantic_sha256_hash_ref(
                {"path": relative.as_posix(), "source": source}
            ),
            "symbol_lines": {
                symbol: symbols.get(symbol) for symbol in binding["symbols"]
            },
            "table_columns": {
                table: tables.get(table, []) for table in binding.get("tables", {})
            },
        }
    return facts


def validate_contract(inventory, facts):
    issues = []
    if (
        inventory.get("schema_version")
        != "mybee.w80.ca00za9a.authority-effect-contract.v1"
    ):
        issues.append("contract:schema")
    if (
        inventory.get("status") != "CONTRACT_RECONCILED_IMPLEMENTATION_REQUIRED"
        or inventory.get("runtime_activation") is not False
        or inventory.get("stage_b_entry") != "BLOCK"
    ):
        issues.append("admission:contract_is_not_runtime_activation")
    topology = inventory["topology"]
    if (
        topology["approval_chain"] != ["nex-wc", "nex-ae-api", "nex-eos"]
        or topology["effect_chain"] != ["nex-eos", "nex-hr"]
        or topology["effect_publisher"] != "nex-eos"
        or topology["effect_authority"] != "nex-eos"
        or topology["effect_consumer"] != "nex-hr"
    ):
        issues.append("ownership:authority_or_delivery_chain")
    if any(topology[key] for key in ("new_processes", "new_queues", "new_tables")):
        issues.append("topology:unexpected_new_runtime_primitive")
    identity = inventory["identity"]
    if (
        identity["employee_ref"] != "VERIFIED_OA_SUBJECT_ID"
        or identity["company_id"] != "EOS_LEGAL_ENTITY_ID"
        or identity["legacy_mapping"] != "EXPLICIT_AUTHORITY_MAPPING_ONLY"
        or identity["historical_authority_restores_current_access"] is not False
    ):
        issues.append("identity:unproven_mapping_or_historical_grant")
    authority = inventory["authority"]
    for key in (
        "hash_is_authentication",
        "browser_receipts_accepted",
        "operator_context_is_signed",
        "freshness_in_business_identity",
        "historical_approver_reauthorized_on_effect_retry",
        "team_scope_grants_company_access",
        "ordinary_leave_may_issue_credit",
    ):
        if authority.get(key) is not False:
            issues.append("authority:" + key)
    for key, expected in {
        "decision_source": "FRESH_OA_EFFECTIVE_AUTHORIZATION",
        "workforce_source": "AUTHENTICATED_EOS_API_RESPONSE",
        "effect_source": "AUTHENTICATED_EOS_TERMINAL_DOCUMENT_RESPONSE",
    }.items():
        if authority.get(key) != expected:
            issues.append("authority:" + key)
    delivery = inventory["delivery"]
    for key, expected in {
        "emission_point": "EosDocumentSignoffService._advance_case",
        "terminal_state": "APPROVED",
        "requires_all_blocking_lines": True,
        "reference_ack_blocks_effect": False,
        "operation_strategy": "DETERMINISTIC_CHILD_OPERATION_EXECUTE_IN_SESSION",
        "transaction": "DOCUMENT_FINALIZATION_AND_CHILD_OPERATION_OUTBOX_IN_ONE_EOS_TRANSACTION",
        "append_second_outbox_to_original_operation": False,
        "transport": "EXISTING_ROUTING_EOS_OUTBOX_TRANSPORT_WITH_EXPLICIT_HR_ROUTE",
        "ack": "AFTER_ATOMIC_HR_RECEIPT_AND_EFFECT_COMMIT",
        "committed_decision_replay": "CURRENT_SERVICE_TRUST_AND_PERSISTED_IDENTICAL_DECISION_NOT_NEW_HUMAN_AUTHORIZATION",
        "poison_event_handling": "OBSERVABLE_BLOCKED_NO_FALSE_PUBLISHED_NO_INFINITE_HOT_LOOP",
    }.items():
        if delivery.get(key) != expected:
            issues.append("delivery:" + key)
    if set(delivery["replay_identity_fields"]) != {
        "tenant_id",
        "document_id",
        "document_revision",
        "canonical_operation_id",
        "effect_index",
    }:
        issues.append("delivery:replay_identity")
    if set(delivery["receipt_binding_fields"]) != {
        "event_id",
        "event_payload_hash",
        "effect_id",
        "effect_semantic_hash",
        "effect_receipt_id",
    }:
        issues.append("delivery:receipt_binding")
    if set(inventory["operations"]) != OPERATIONS:
        issues.append("operations:existing_identities_changed")
    if {item["operation_id"] for item in inventory["planned_owner_apis"]} != {
        "ORGANIZATION.WORKFORCE.RESOLVE",
        "ORGANIZATION.ATTENDANCE_ROSTER.RESOLVE",
        "GENERAL.ELECTRONIC_APPROVAL_EFFECT.GET",
    } or len(inventory["planned_owner_apis"]) != 3:
        issues.append("operations:proposed_owner_inventory")
    for operation in inventory["planned_owner_apis"]:
        if (
            operation["owner"] != "nex-eos"
            or operation["status"] != "PROPOSED_NOT_OPENAPI_ADMITTED"
            or not re.fullmatch(
                r"[A-Z][A-Z0-9_]*\.[A-Z][A-Z0-9_]*\.[A-Z][A-Z0-9_]*",
                operation["operation_id"],
            )
        ):
            issues.append("operations:proposed_owner_api")
    bindings = inventory["source_bindings"]
    if (
        len({item["id"] for item in bindings}) != len(bindings)
        or set(facts) != REQUIRED_BINDINGS
    ):
        issues.append("source:required_binding_inventory")
    for binding in bindings:
        fact = facts.get(binding["id"], {})
        for symbol in binding["symbols"]:
            if fact.get("symbol_lines", {}).get(symbol) is None:
                issues.append(f"source:{binding['id']}:{symbol}")
        for table, columns in binding.get("tables", {}).items():
            if not set(columns) <= set(fact.get("table_columns", {}).get(table, [])):
                issues.append(f"storage:{binding['id']}:{table}")
    boundary = inventory["validation_boundaries"]
    for key, expected in {
        "this_slice": "SOURCE_AND_CONTRACT_ONLY",
        "remote_provider_required": False,
        "full_gate_lanes": 2,
        "threshold_reduction_allowed": False,
        "db_mutations_in_this_slice": False,
        "migrations_in_this_slice": False,
        "component_pass_is_installed_pass": False,
        "future_migration_policy": "ADDITIVE_EXISTING_OWNER_TABLES_ONLY_WITH_SOURCE_BACKED_STORAGE_FIT",
    }.items():
        if boundary.get(key) != expected:
            issues.append("validation:" + key)
    if [item["slice_id"] for item in inventory["implementation_sequence"]] != [
        "W80-CA00Z-A.9B",
        "W80-CA00Z-A.9C",
        "W80-CA00Z-A.9D",
        "W80-CA00Z-A.9E",
        "W80-CA00Z-A.9F",
        "W80-CA00Z-A.9",
    ]:
        issues.append("plan:resume_order")
    return sorted(set(issues))


def run_audit(root=ROOT):
    inventory = json.loads((root / INVENTORY_PATH).read_text(encoding="utf-8"))
    facts = collect_source_facts(inventory, root)
    issues = validate_contract(inventory, facts)
    result = {
        "schema_version": SCHEMA_VERSION,
        "slice_id": "W80-CA00Z-A.9A",
        "status": "FAIL" if issues else "PASS",
        "evidence_level": "SOURCE_CONTRACT_ONLY",
        "runtime_activation": False,
        "installed_acceptance_passed": False,
        "stage_b_entry": "BLOCK",
        "issues": issues,
        "source_bindings": facts,
        "contract_hash": semantic_sha256_hash_ref(inventory),
        "implementation_sequence": inventory["implementation_sequence"],
    }
    result["receipt_hash"] = semantic_sha256_hash_ref(result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Audit NeX-HR authority/effect reconciliation, not installed activation."
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    result = run_audit()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    if args.summary:
        print(
            f"hr_authority_effect_contract={result['status'].lower()} level=source_contract_only "
            f"bindings={len(result['source_bindings'])} issues={len(result['issues'])} stage_b=block"
        )
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
