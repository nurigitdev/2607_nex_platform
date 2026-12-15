#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

SCHEMA_VERSION = "mybee.w80.ca00v2.handler_convergence.v1"
SLICE_ID = "W80-CA00V.2"
BINDING_PATH = Path(
    "contracts/admissions/nex_eos/w80_ca00v_owner_handler_bindings.v1.json"
)
ACTIVATION_PATH = Path("deployment/locks/ae-mybee-m1-runtime-activation.v6.json")
OPENAPI_PATH = Path("contracts/openapi/nex-eos.openapi.yaml")
EXPECTED_FIELDS = {
    "canonical_operation_id",
    "http_method",
    "route_path",
    "ae_entry_sources",
    "owner_api_source",
    "owner_route_function",
    "owner_state_attribute",
    "owner_handler_source",
    "owner_handler_class",
    "owner_handler_method",
    "app_wiring_source",
    "menu_facade_state",
    "new_process_worker_or_queue",
}


def run_audit(root: Path = ROOT) -> dict[str, Any]:
    contract = _json(root / BINDING_PATH)
    activation = _json(root / ACTIVATION_PATH)
    openapi = _openapi(root / OPENAPI_PATH)
    active = set(activation.get("runtime_selectable_capabilities", []))
    bindings = contract.get("bindings")
    issues: list[str] = []
    if contract.get("schema_version") != "nex.eos.owner-handler-bindings.v1":
        issues.append("binding_schema_invalid")
    if not isinstance(bindings, list):
        bindings = []
        issues.append("bindings_invalid")
    rows: list[dict[str, Any]] = []
    operation_ids: set[str] = set()
    handler_identities: set[tuple[str, str, str]] = set()
    for index, binding in enumerate(bindings):
        if not isinstance(binding, dict) or set(binding) != EXPECTED_FIELDS:
            issues.append(f"binding_fields_invalid:{index}")
            continue
        operation_id = str(binding["canonical_operation_id"])
        if operation_id in operation_ids:
            issues.append(f"binding_operation_duplicate:{operation_id}")
        operation_ids.add(operation_id)
        row, row_issues = _audit_binding(root, binding, openapi)
        rows.append(row)
        issues.extend(row_issues)
        handler_identity = (
            str(binding["owner_handler_source"]),
            str(binding["owner_handler_class"]),
            str(binding["owner_handler_method"]),
        )
        if handler_identity in handler_identities:
            issues.append(f"owner_handler_reused_across_operations:{operation_id}")
        handler_identities.add(handler_identity)
    if operation_ids != active:
        issues.append("binding_active_set_mismatch")
    checks = {
        "binding_schema_valid": not any(
            item.startswith(("binding_schema", "bindings_", "binding_fields"))
            for item in issues
        ),
        "exact_active_set_bound": operation_ids == active,
        "all_ae_entries_use_owner_api": not any(
            item.startswith("ae_") for item in issues
        ),
        "all_owner_routes_resolve_one_handler": not any(
            item.startswith(("owner_", "openapi_", "app_wiring_"))
            for item in issues
        ),
        "no_new_process_worker_or_queue": all(
            binding.get("new_process_worker_or_queue") is False
            for binding in bindings
            if isinstance(binding, dict)
        ),
        "handler_identity_is_one_per_operation": len(handler_identities)
        == len(operation_ids),
    }
    issues.extend(name for name, passed in checks.items() if not passed)
    issues = sorted(set(issues))
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "slice": SLICE_ID,
        "status": "PASS" if not issues else "FAIL",
        "checks": checks,
        "issues": issues,
        "active_capabilities": sorted(active),
        "binding_count": len(rows),
        "bindings": sorted(rows, key=lambda item: item["canonical_operation_id"]),
        "decisions": {
            "canonical_handler_owner": "nex-eos",
            "ae_business_rule_ownership": "PROHIBITED",
            "owner_api_bypass": "PROHIBITED",
            "new_process_worker_or_queue": False,
            "runtime_changed": False,
            "database_migration_required": False,
            "next_slice": "W80-CA00V.3",
        },
    }
    payload["audit_hash"] = semantic_sha256_hash_ref(payload)
    return payload


def _audit_binding(
    root: Path,
    binding: Mapping[str, Any],
    openapi: Mapping[str, Mapping[str, str]],
) -> tuple[dict[str, Any], list[str]]:
    operation_id = str(binding["canonical_operation_id"])
    issues: list[str] = []
    entry = openapi.get(operation_id)
    if entry is None:
        issues.append(f"openapi_operation_missing:{operation_id}")
    elif (
        entry["method"] != str(binding["http_method"]).lower()
        or entry["path"] != binding["route_path"]
    ):
        issues.append(f"openapi_route_mismatch:{operation_id}")

    ae_sources = [str(item) for item in binding["ae_entry_sources"]]
    ae_text = ""
    for source_ref in ae_sources:
        path = root / source_ref
        if not path.is_file():
            issues.append(f"ae_source_missing:{operation_id}:{source_ref}")
            continue
        ae_text += path.read_text(encoding="utf-8") + "\n"
    if operation_id not in ae_text:
        issues.append(f"ae_operation_identity_missing:{operation_id}")
    route_tokens = _route_tokens(str(binding["route_path"]))
    if not all(token in ae_text for token in route_tokens):
        issues.append(f"ae_owner_route_missing:{operation_id}")

    api_path = root / str(binding["owner_api_source"])
    handler_path = root / str(binding["owner_handler_source"])
    wiring_path = root / str(binding["app_wiring_source"])
    if not api_path.is_file():
        issues.append(f"owner_api_source_missing:{operation_id}")
    elif not _defines_function(api_path, str(binding["owner_route_function"])):
        issues.append(f"owner_route_function_missing:{operation_id}")
    else:
        api_text = api_path.read_text(encoding="utf-8")
        if str(binding["owner_state_attribute"]) not in api_text:
            issues.append(f"owner_state_binding_missing:{operation_id}")
        if f".{binding['owner_handler_method']}(" not in api_text:
            issues.append(f"owner_handler_dispatch_missing:{operation_id}")
    if not handler_path.is_file():
        issues.append(f"owner_handler_source_missing:{operation_id}")
    elif not _defines_class_method(
        handler_path,
        str(binding["owner_handler_class"]),
        str(binding["owner_handler_method"]),
    ):
        issues.append(f"owner_handler_symbol_missing:{operation_id}")
    if not wiring_path.is_file() or str(binding["owner_state_attribute"]) not in (
        wiring_path.read_text(encoding="utf-8") if wiring_path.is_file() else ""
    ):
        issues.append(f"app_wiring_missing:{operation_id}")
    return (
        {
            **binding,
            "openapi_match": not any(
                item.startswith("openapi_") for item in issues
            ),
            "ae_owner_api_match": not any(item.startswith("ae_") for item in issues),
            "owner_handler_match": not any(
                item.startswith(("owner_", "app_wiring_")) for item in issues
            ),
        },
        issues,
    )


def _route_tokens(path: str) -> tuple[str, ...]:
    return tuple(part for part in path.split("/") if part and not part.startswith("{"))


def _defines_function(path: Path, function_name: str) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == function_name
        for node in ast.walk(tree)
    )


def _defines_class_method(path: Path, class_name: str, method_name: str) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return any(
                isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                and item.name == method_name
                for item in node.body
            )
    return False


def _openapi(path: Path) -> dict[str, dict[str, str]]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    result: dict[str, dict[str, str]] = {}
    for route_path, methods in document["paths"].items():
        for method, operation in methods.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            operation_id = operation.get("operationId")
            if operation_id:
                result[operation_id] = {"method": method, "path": route_path}
    return result


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def summary_line(payload: Mapping[str, Any]) -> str:
    return (
        f"mybee_w80_ca00v2_handler_convergence={str(payload.get('status')).lower()} "
        f"active={len(payload.get('active_capabilities', []))} "
        f"bindings={payload.get('binding_count', 0)} "
        f"issues={len(payload.get('issues', []))}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    payload = run_audit()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    print(summary_line(payload) if args.summary else json.dumps(payload, indent=2))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
