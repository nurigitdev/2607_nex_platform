#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

SCHEMA_VERSION = "mybee.w80.ca00v1.operation_inventory.v1"
SLICE_ID = "W80-CA00V.1"
SURFACE_PATH = Path("domains/mybee/skills/agent_erp_operation_surface.v1.json")
W70_INVENTORY_PATH = Path("domains/mybee/skills/tool_inventory.v1.json")
OPENAPI_PATH = Path("contracts/openapi/nex-eos.openapi.yaml")
REGISTRY_PATH = Path(
    "deployment/environments/ae-product-capability-registry.mybee-m1.v9.json"
)
ADMISSION_PATH = Path("deployment/locks/ae-mybee-m1-runtime-admission.v9.json")
ACTIVATION_PATH = Path("deployment/locks/ae-mybee-m1-runtime-activation.v9.json")
SIGNED_RELEASE_PATH = Path(
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v8.json"
)
TOOL_CATALOG_PATH = Path("domains/mybee/skills/m1_checkpoint/tool_catalog.v6.json")
ROUTER_PATH = Path("apps/nex-ae-web/src/app/router/AppRouter.tsx")
EXPECTED_W80_EXTENSIONS = {
    "FINANCE.PROJECT_PNL.RECONCILE": {
        "admission_ref": (
            "contracts/admissions/nex_eos/w80_project_pnl_operation_admission.v1.json"
        ),
        "reason": "ADMITTED_AFTER_FROZEN_W70_TOOL_INVENTORY",
    }
}
EXECUTION_CLASSES = frozenset(
    {"API_ONLY", "NSL_READ", "NSL_GOVERNED_WRITE", "WC_COORDINATION_ONLY"}
)
HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete"})
NSL_TOOL = re.compile(r"\btool\s+([A-Z][A-Z0-9_.]+)\s+version\s+\"")
ROUTE = re.compile(r'<Route\s+path="(/[^"*]+)"')


def run_inventory(root: Path = ROOT) -> dict[str, Any]:
    surface = _json(root / SURFACE_PATH)
    w70 = _json(root / W70_INVENTORY_PATH)
    registry = _json(root / REGISTRY_PATH)
    admission = _json(root / ADMISSION_PATH)
    activation = _json(root / ACTIVATION_PATH)
    signed_release = _json(root / SIGNED_RELEASE_PATH)
    tool_catalog = _json(root / TOOL_CATALOG_PATH)
    openapi = _yaml(root / OPENAPI_PATH)

    openapi_operations = _openapi_operations(openapi)
    w70_tools = {item["canonical_operation_id"]: item for item in w70.get("tools", [])}
    provider_to_canonical = {
        item["provider_operation_id"]: item["canonical_operation_id"]
        for item in w70_tools.values()
    }
    registry_active = {
        item["capability"]["capability_id"]
        for item in registry.get("registrations", [])
        if item.get("capability", {}).get("status") == "ACTIVE"
    }
    active_sets = {
        "registry": registry_active,
        "admission": set(admission.get("runtime_selectable_capabilities", [])),
        "activation": set(activation.get("runtime_selectable_capabilities", [])),
        "signed_release": {
            item["capability_id"] for item in signed_release.get("skills", [])
        },
    }
    active = set.intersection(*active_sets.values()) if active_sets else set()
    active_union = set.union(*active_sets.values()) if active_sets else set()
    active_without_w70 = active_union - set(w70_tools)
    expected_extensions = set(EXPECTED_W80_EXTENSIONS)
    nsl_sources = _nsl_sources(root)
    signed_by_capability = {
        item["capability_id"]: item for item in signed_release.get("skills", [])
    }
    catalog_by_tool = {item["tool_id"]: item for item in tool_catalog.get("tools", [])}

    current_canonical = set(w70_tools) | expected_extensions
    canonical_matrix = [
        _canonical_row(
            operation_id,
            w70_tools=w70_tools,
            active=active,
            openapi_operations=openapi_operations,
            nsl_sources=nsl_sources,
            signed_by_capability=signed_by_capability,
            catalog_by_tool=catalog_by_tool,
        )
        for operation_id in sorted(current_canonical)
    ]
    owner_matrix = [
        _owner_operation_row(
            operation_id,
            method=entry["method"],
            path=entry["path"],
            operation=entry["operation"],
            canonical_id=provider_to_canonical.get(operation_id, operation_id),
            w70_tools=w70_tools,
            active=active,
        )
        for operation_id, entry in sorted(openapi_operations.items())
    ]
    feature_inventory, feature_issues = _feature_inventory(
        root, surface, openapi_operations, active
    )

    active_source_issues = []
    for operation_id in sorted(active_union):
        signed = signed_by_capability.get(operation_id)
        source_ref = signed.get("source_ref") if signed else None
        if not source_ref or not (root / source_ref).is_file():
            active_source_issues.append(f"{operation_id}:signed_source_missing")
        elif (
            operation_id not in nsl_sources
            or source_ref not in nsl_sources[operation_id]
        ):
            active_source_issues.append(f"{operation_id}:nsl_tool_binding_missing")
        if operation_id not in openapi_operations:
            active_source_issues.append(f"{operation_id}:openapi_operation_missing")

    checks = {
        "feature_surface_schema_valid": not feature_issues,
        "all_protected_routes_are_inventoried": not any(
            item.startswith("route_") for item in feature_issues
        ),
        "all_feature_sources_exist": not any(
            item.startswith("source_") for item in feature_issues
        ),
        "all_feature_operations_exist": not any(
            item.startswith("operation_") for item in feature_issues
        ),
        "activation_authorities_are_identical": len(
            {tuple(sorted(values)) for values in active_sets.values()}
        )
        == 1,
        "active_capabilities_have_exact_sources": not active_source_issues,
        "w80_extensions_are_explicit": active_without_w70 == expected_extensions,
        "w70_inventory_is_unchanged": len(w70_tools) == 18,
        "current_canonical_inventory_is_complete": len(canonical_matrix) == 19,
        "active_capability_count_is_exact": active
        == {
            "FINANCE.COST_ALLOCATION.RUN",
            "FINANCE.COST_ALLOCATION.VERIFY",
            "FINANCE.FX_RATE.HISTORY",
            "FINANCE.FX_RATE.RESOLVE",
            "FINANCE.PROJECT_PNL.GET",
            "FINANCE.PROJECT_PNL.RECONCILE",
            "FINANCE.VOUCHER.APPROVE_AND_POST",
            "FINANCE.VOUCHER_CANDIDATE.CREATE_V2",
            "PROJECT.BUSINESS_READINESS.GET",
            "PROJECT.WORK_ASSIGNMENT.LIST",
            "PROJECT.WORK_CODE_SET.GET",
        },
    }
    issues = [*feature_issues, *active_source_issues]
    issues.extend(name for name, passed in checks.items() if not passed)
    issues = sorted(set(issues))
    class_counts = Counter(item["execution_class"] for item in feature_inventory)
    operation_class_counts = Counter(item["execution_class"] for item in owner_matrix)

    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "slice": SLICE_ID,
        "status": "PASS" if not issues else "FAIL",
        "checks": checks,
        "issues": issues,
        "source_refs": {
            "feature_surface": str(SURFACE_PATH),
            "w70_inventory": str(W70_INVENTORY_PATH),
            "openapi": str(OPENAPI_PATH),
            "registry": str(REGISTRY_PATH),
            "admission": str(ADMISSION_PATH),
            "activation": str(ACTIVATION_PATH),
            "signed_release": str(SIGNED_RELEASE_PATH),
            "tool_catalog": str(TOOL_CATALOG_PATH),
        },
        "counts": {
            "protected_web_routes": len(_protected_routes(root)),
            "feature_families": len(feature_inventory),
            "owner_service_openapi_operations": len(owner_matrix),
            "finance_project_openapi_operations": sum(
                item["provider_operation_id"].startswith(("FINANCE.", "PROJECT."))
                for item in owner_matrix
            ),
            "frozen_w70_tools": len(w70_tools),
            "current_canonical_tools": len(canonical_matrix),
            "active_capabilities": len(active),
        },
        "feature_class_counts": dict(sorted(class_counts.items())),
        "operation_class_counts": dict(sorted(operation_class_counts.items())),
        "active_sets": {name: sorted(values) for name, values in active_sets.items()},
        "active_without_w70_inventory": [
            {
                "canonical_operation_id": operation_id,
                **EXPECTED_W80_EXTENSIONS[operation_id],
            }
            for operation_id in sorted(active_without_w70 & expected_extensions)
        ],
        "feature_inventory": feature_inventory,
        "canonical_tool_matrix": canonical_matrix,
        "owner_service_operation_matrix": owner_matrix,
        "decisions": {
            "frozen_w70_inventory_modified": False,
            "runtime_changed": False,
            "database_migration_required": False,
            "new_process_worker_or_queue": False,
            "next_slice": "W80-CA00V.2",
        },
    }
    payload["inventory_hash"] = semantic_sha256_hash_ref(payload)
    return payload


def _feature_inventory(
    root: Path,
    surface: Mapping[str, Any],
    openapi_operations: Mapping[str, Any],
    active: set[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    issues: list[str] = []
    expected_fields = {
        "feature_id",
        "web_routes",
        "source_refs",
        "execution_class",
        "owner_service",
        "wc_purpose",
        "canonical_operation_ids",
        "runtime_state",
    }
    if surface.get("schema_version") != "nex.mybee.agent-erp-operation-surface.v1":
        issues.append("surface_schema_invalid")
    items = surface.get("feature_families")
    if not isinstance(items, list):
        return [], [*issues, "surface_feature_families_invalid"]
    feature_ids: set[str] = set()
    represented_routes: set[str] = set()
    result: list[dict[str, Any]] = []
    for index, raw in enumerate(items):
        if not isinstance(raw, dict) or set(raw) != expected_fields:
            issues.append(f"surface_feature_fields_invalid:{index}")
            continue
        feature_id = raw["feature_id"]
        if feature_id in feature_ids:
            issues.append(f"surface_feature_duplicate:{feature_id}")
        feature_ids.add(feature_id)
        execution_class = raw["execution_class"]
        if execution_class not in EXECUTION_CLASSES:
            issues.append(f"surface_execution_class_invalid:{feature_id}")
        for route in raw["web_routes"]:
            represented_routes.add(route)
        missing_sources = [
            ref for ref in raw["source_refs"] if not (root / ref).is_file()
        ]
        for ref in missing_sources:
            issues.append(f"source_missing:{feature_id}:{ref}")
        feature_operations = openapi_operations
        if raw["canonical_operation_ids"] and raw["owner_service"] != "nex-eos":
            owner_path = root / "contracts/openapi" / (raw["owner_service"] + ".openapi.yaml")
            feature_operations = _openapi_operations(_yaml(owner_path)) if owner_path.is_file() else {}
        missing_operations = sorted(
            set(raw["canonical_operation_ids"]) - set(feature_operations)
        )
        for operation_id in missing_operations:
            issues.append(f"operation_missing:{feature_id}:{operation_id}")
        if raw["runtime_state"] == "NSL_ACTIVE":
            inactive = sorted(set(raw["canonical_operation_ids"]) - active)
            for operation_id in inactive:
                issues.append(f"operation_not_active:{feature_id}:{operation_id}")
        result.append(
            {
                **raw,
                "source_refs_exist": not missing_sources,
                "operations_exist": not missing_operations,
            }
        )
    protected_routes = _protected_routes(root)
    for route in sorted(protected_routes - represented_routes):
        issues.append(f"route_missing:{route}")
    for route in sorted(represented_routes - protected_routes):
        issues.append(f"route_not_installed:{route}")
    return sorted(result, key=lambda item: item["feature_id"]), issues


def _canonical_row(
    operation_id: str,
    *,
    w70_tools: Mapping[str, Mapping[str, Any]],
    active: set[str],
    openapi_operations: Mapping[str, Mapping[str, Any]],
    nsl_sources: Mapping[str, list[str]],
    signed_by_capability: Mapping[str, Mapping[str, Any]],
    catalog_by_tool: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    descriptor = w70_tools.get(operation_id)
    extension = EXPECTED_W80_EXTENSIONS.get(operation_id)
    provider_id = descriptor["provider_operation_id"] if descriptor else operation_id
    openapi_entry = openapi_operations.get(provider_id, {})
    operation = openapi_entry.get("operation", {})
    semantics = (
        descriptor["invocation_semantics"]
        if descriptor
        else "READ"
        if operation.get("x-nex-side-effect-free") is True
        else "GOVERNED_WRITE"
    )
    catalog = catalog_by_tool.get(operation_id, {})
    write_semantics = catalog.get("write_semantics") or {}
    idempotency = write_semantics.get("idempotency")
    verification = write_semantics.get("verification")
    signed = signed_by_capability.get(operation_id)
    return {
        "canonical_operation_id": operation_id,
        "provider_operation_id": provider_id,
        "inventory_origin": "W70_FROZEN" if descriptor else "W80_EXTENSION",
        "descriptor_state": (
            descriptor["activation_state"] if descriptor else "POST_W70_ADMITTED"
        ),
        "runtime_state": "ACTIVE" if operation_id in active else "INACTIVE",
        "execution_class": (
            "NSL_READ" if semantics == "READ" else "NSL_GOVERNED_WRITE"
        ),
        "invocation_semantics": semantics,
        "oa_action": operation.get("x-nex-business-scope", "NONE_SERVICE_TRUST_ONLY"),
        "service_scopes": operation.get("x-nex-required-scopes", []),
        "method": openapi_entry.get("method"),
        "path": openapi_entry.get("path"),
        "openapi_present": bool(openapi_entry),
        "nsl_sources": nsl_sources.get(operation_id, []),
        "signed_source_ref": signed.get("source_ref") if signed else None,
        "idempotency_contract": (
            idempotency
            if idempotency
            else "SIDE_EFFECT_FREE"
            if semantics == "READ"
            else "NOT_ACTIVE_OR_UNASSESSED"
        ),
        "verification_contract": (
            verification
            if verification
            else "QUERY_RESULT_HASH_REQUIRED"
            if semantics == "READ"
            else "NOT_ACTIVE_OR_UNASSESSED"
        ),
        "replay_contract": (
            "RETURN_ORIGINAL_RESULT"
            if idempotency
            else "DETERMINISTIC_READ"
            if semantics == "READ"
            else "NOT_ACTIVE_OR_UNASSESSED"
        ),
        "extension_admission_ref": extension["admission_ref"] if extension else None,
    }


def _owner_operation_row(
    operation_id: str,
    *,
    method: str,
    path: str,
    operation: Mapping[str, Any],
    canonical_id: str,
    w70_tools: Mapping[str, Mapping[str, Any]],
    active: set[str],
) -> dict[str, Any]:
    descriptor = w70_tools.get(canonical_id)
    side_effect_free = operation.get("x-nex-side-effect-free") is True
    if canonical_id in active:
        execution_class = "NSL_READ" if side_effect_free else "NSL_GOVERNED_WRITE"
        nsl_state = "ACTIVE"
    elif descriptor:
        execution_class = (
            "NSL_READ"
            if descriptor["invocation_semantics"] == "READ"
            else "NSL_GOVERNED_WRITE"
        )
        nsl_state = descriptor["activation_state"]
    else:
        execution_class = "API_ONLY"
        nsl_state = "NOT_IN_TOOL_INVENTORY"
    return {
        "provider_operation_id": operation_id,
        "canonical_operation_id": canonical_id,
        "method": method.upper(),
        "path": path,
        "execution_class": execution_class,
        "nsl_state": nsl_state,
        "oa_action": operation.get("x-nex-business-scope", "NONE_SERVICE_TRUST_ONLY"),
        "service_scopes": operation.get("x-nex-required-scopes", []),
        "side_effect_free": side_effect_free,
    }


def _openapi_operations(document: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    operations: dict[str, dict[str, Any]] = {}
    for path, methods in document.get("paths", {}).items():
        for method, operation in methods.items():
            if method not in HTTP_METHODS or not isinstance(operation, dict):
                continue
            operation_id = operation.get("operationId")
            if not operation_id:
                continue
            if operation_id in operations:
                raise ValueError(f"duplicate OpenAPI operationId: {operation_id}")
            operations[operation_id] = {
                "method": method,
                "path": path,
                "operation": operation,
            }
    return operations


def _nsl_sources(root: Path) -> dict[str, list[str]]:
    result: defaultdict[str, list[str]] = defaultdict(list)
    skill_root = root / "domains/mybee/skills"
    for path in sorted(skill_root.rglob("*.ns")):
        relative = str(path.relative_to(root))
        for operation_id in NSL_TOOL.findall(path.read_text(encoding="utf-8")):
            result[operation_id].append(relative)
    return dict(result)


def _protected_routes(root: Path) -> set[str]:
    source = (root / ROUTER_PATH).read_text(encoding="utf-8")
    return {route for route in ROUTE.findall(source) if route != "/login"}


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _yaml(path: Path) -> dict[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"YAML object required: {path}")
    return value


def summary_line(payload: Mapping[str, Any]) -> str:
    counts = payload.get("counts", {})
    return (
        f"mybee_w80_ca00v1_operation_inventory={str(payload.get('status')).lower()} "
        f"features={counts.get('feature_families', 0)} "
        f"owner_ops={counts.get('owner_service_openapi_operations', 0)} "
        f"canonical_tools={counts.get('current_canonical_tools', 0)} "
        f"active={counts.get('active_capabilities', 0)} "
        f"issues={len(payload.get('issues', []))}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    payload = run_inventory()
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
