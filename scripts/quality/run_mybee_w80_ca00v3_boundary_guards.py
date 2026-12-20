#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

SCHEMA_VERSION = "mybee.w80.ca00v3.boundary_guards.v1"
SLICE_ID = "W80-CA00V.3"
SURFACE_PATH = Path("domains/mybee/skills/agent_erp_operation_surface.v1.json")
W70_INVENTORY_PATH = Path("domains/mybee/skills/tool_inventory.v1.json")
W80_EXTENSION_PATH = Path(
    "contracts/admissions/nex_eos/w80_project_pnl_operation_admission.v1.json"
)
TEMPORAL_ARTIFACT_ADMISSION_PATHS = (
    Path(
        "deployment/locks/"
        "ae-mybee-w80-ca00wb-temporal-read-artifact-admission.v1.json"
    ),
    Path(
        "deployment/locks/"
        "ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v1.json"
    ),
)
SIGNED_RELEASE_PATH = Path(
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v10.json"
)
COMPOSE_PATH = Path("deployment/compose/canonical-platform.override.yaml")
WEB_ROOTS = (
    Path("apps/nex-ae-web/src"),
    Path("apps/nex-ae-web/scripts"),
)
WEB_SUFFIXES = frozenset({".js", ".jsx", ".ts", ".tsx"})
FORBIDDEN_BROWSER_TOKENS = (
    "/internal/v2",
    "NEX_EOS_",
    "http://nex-eos",
    "https://nex-eos",
    ":8107",
)
NSL_TOOL = re.compile(r'\btool\s+([A-Z][A-Z0-9_.]+)\s+version\s+"')
REQUIRED_PROCESSES = {
    "nex-ae-api": None,
    "nex-ae-agent-runtime-worker": "nex_ae_api.agent_runtime_process",
    "nex-wc": None,
    "nex-wc-assignment-dispatch-worker": "nex_wc.assignment_dispatch_process",
    "nex-wc-event-delivery-worker": "nex_wc.event_delivery_process",
    "nex-eos": None,
    "nex-eos-outbox-publisher": "nex_eos.outbox_publisher_process",
}
FORBIDDEN_TOPOLOGY_NAME_TOKENS = (
    "ca00v",
    "canonical-operation",
    "product-operation",
)
FORBIDDEN_RUNTIME_FILENAMES = frozenset(
    {
        "canonical_operation_process.py",
        "canonical_operation_worker.py",
        "product_operation_process.py",
        "product_operation_worker.py",
    }
)


def run_audit(root: Path = ROOT) -> dict[str, Any]:
    surface = _json(root / SURFACE_PATH)
    w70 = _json(root / W70_INVENTORY_PATH)
    extension = _json(root / W80_EXTENSION_PATH)
    temporal_artifact_admissions = [
        _json(root / path)
        for path in TEMPORAL_ARTIFACT_ADMISSION_PATHS
        if (root / path).is_file()
    ]
    signed_release = _json(root / SIGNED_RELEASE_PATH)
    compose = _yaml(root / COMPOSE_PATH)

    w70_operations = {item["canonical_operation_id"] for item in w70.get("tools", [])}
    extension_operation = extension.get("operation", {}).get("canonical_operation_id")
    allowed_nsl_operations = set(w70_operations)
    if extension_operation:
        allowed_nsl_operations.add(str(extension_operation))
    admitted_sources: dict[str, str] = {}
    for admission in temporal_artifact_admissions:
        admitted_sources.update(_inactive_admitted_sources(admission))
    allowed_nsl_operations.update(admitted_sources.values())
    signed_sources = {
        str(item["source_ref"]): str(item["capability_id"])
        for item in signed_release.get("skills", [])
    }

    browser_issues, browser_files = _audit_browser_boundary(root)
    nsl_issues, nsl_sources = _audit_nsl_sources(
        root,
        allowed_operations=allowed_nsl_operations,
        signed_sources=signed_sources,
        admitted_sources=admitted_sources,
    )
    wc_issues, wc_rows = _audit_wc_boundary(surface)
    topology_issues, topology = _audit_process_topology(root, compose)

    issues = sorted(set(browser_issues + nsl_issues + wc_issues + topology_issues))
    checks = {
        "browser_uses_ae_facade_only": not browser_issues,
        "nsl_sources_use_declared_canonical_inventory_only": not nsl_issues,
        "wc_coordination_has_no_erp_operation_identity": not wc_issues,
        "existing_process_topology_is_reused": not topology_issues,
    }
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "slice": SLICE_ID,
        "status": "PASS" if not issues else "FAIL",
        "checks": checks,
        "issues": issues,
        "browser_boundary": {
            "scanned_files": browser_files,
            "forbidden_tokens": list(FORBIDDEN_BROWSER_TOKENS),
            "direct_owner_service_coupling": [],
        },
        "nsl_boundary": {
            "allowed_operation_count": len(allowed_nsl_operations),
            "allowed_operations": sorted(allowed_nsl_operations),
            "source_count": len(nsl_sources),
            "sources": nsl_sources,
        },
        "wc_boundary": {
            "coordination_feature_count": len(wc_rows),
            "features": wc_rows,
        },
        "process_topology": topology,
        "decisions": {
            "browser_to_internal_owner_api": "PROHIBITED",
            "ui_crud_to_nsl_implicit_promotion": "PROHIBITED",
            "wc_as_erp_operation_handler": "PROHIBITED",
            "new_process_worker_or_queue": False,
            "runtime_changed": False,
            "database_migration_required": False,
            "next_slice": "W80-CA00V.4",
        },
    }
    payload["audit_hash"] = semantic_sha256_hash_ref(payload)
    return payload


def _audit_browser_boundary(root: Path) -> tuple[list[str], int]:
    issues: list[str] = []
    scanned = 0
    for relative_root in WEB_ROOTS:
        source_root = root / relative_root
        if not source_root.is_dir():
            issues.append(f"browser_source_root_missing:{relative_root}")
            continue
        for path in sorted(source_root.rglob("*")):
            if not path.is_file() or path.suffix not in WEB_SUFFIXES:
                continue
            scanned += 1
            text = path.read_text(encoding="utf-8")
            relative = path.relative_to(root).as_posix()
            for token in FORBIDDEN_BROWSER_TOKENS:
                if token in text:
                    issues.append(f"browser_owner_service_coupling:{relative}:{token}")
    return issues, scanned


def _audit_nsl_sources(
    root: Path,
    *,
    allowed_operations: set[str],
    signed_sources: Mapping[str, str],
    admitted_sources: Mapping[str, str] | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    issues: list[str] = []
    skill_root = root / "domains/mybee/skills"
    if not skill_root.is_dir():
        return ["nsl_source_root_missing"], []
    rows: list[dict[str, Any]] = []
    discovered: set[str] = set()
    for path in sorted(skill_root.rglob("*.ns")):
        relative = path.relative_to(root).as_posix()
        operations = sorted(set(NSL_TOOL.findall(path.read_text(encoding="utf-8"))))
        if len(operations) != 1:
            issues.append(
                f"nsl_tool_binding_count_invalid:{relative}:{len(operations)}"
            )
        for operation_id in operations:
            if operation_id not in allowed_operations:
                issues.append(f"nsl_undeclared_operation:{relative}:{operation_id}")
        discovered.add(relative)
        admitted_sources = admitted_sources or {}
        state = (
            "RUNTIME_ACTIVE"
            if signed_sources.get(relative) in operations
            else (
                "SIGNED_ARTIFACT_ADMITTED_NOT_ACTIVE"
                if admitted_sources.get(relative) in operations
                else (
                    "COMPILE_ONLY_FOUNDATION"
                    if "/foundation_gate/" in f"/{relative}"
                    else "HISTORICAL_NOT_RUNTIME_ACTIVE"
                )
            )
        )
        rows.append(
            {
                "source_ref": relative,
                "operation_ids": operations,
                "source_state": state,
            }
        )
    for source_ref, operation_id in sorted(signed_sources.items()):
        if source_ref not in discovered:
            issues.append(f"signed_nsl_source_missing:{source_ref}:{operation_id}")
            continue
        row = next(item for item in rows if item["source_ref"] == source_ref)
        if row["operation_ids"] != [operation_id]:
            issues.append(f"signed_nsl_operation_mismatch:{source_ref}:{operation_id}")
    return issues, rows


def _inactive_admitted_sources(admission: Mapping[str, Any]) -> dict[str, str]:
    if not admission:
        return {}
    if (
        admission.get("state") != "SIGNED_ARTIFACT_ADMITTED_NOT_ACTIVE"
        or admission.get("runtime_selectable") is not False
    ):
        return {}
    result: dict[str, str] = {}
    for item in admission.get("operations", []):
        if not isinstance(item, Mapping):
            continue
        source = item.get("source")
        source_ref = source.get("path") if isinstance(source, Mapping) else None
        operation_id = item.get("canonical_operation_id")
        if isinstance(source_ref, str) and isinstance(operation_id, str):
            result[source_ref] = operation_id
    return result


def _audit_wc_boundary(
    surface: Mapping[str, Any],
) -> tuple[list[str], list[dict[str, Any]]]:
    issues: list[str] = []
    rows = [
        item
        for item in surface.get("feature_families", [])
        if isinstance(item, dict)
        and item.get("execution_class") == "WC_COORDINATION_ONLY"
    ]
    if not rows:
        issues.append("wc_coordination_feature_missing")
    for row in rows:
        feature_id = str(row.get("feature_id", "UNKNOWN"))
        if row.get("owner_service") != "nex-wc":
            issues.append(f"wc_coordination_owner_invalid:{feature_id}")
        if row.get("canonical_operation_ids"):
            issues.append(f"wc_coordination_has_erp_operation:{feature_id}")
        if str(row.get("wc_purpose", "NONE")) == "NONE":
            issues.append(f"wc_coordination_purpose_missing:{feature_id}")
    return issues, rows


def _audit_process_topology(
    root: Path, compose: Mapping[str, Any]
) -> tuple[list[str], dict[str, Any]]:
    issues: list[str] = []
    services = compose.get("services", {}) if isinstance(compose, Mapping) else {}
    if not isinstance(services, Mapping):
        services = {}
        issues.append("compose_services_invalid")
    for service, module in REQUIRED_PROCESSES.items():
        definition = services.get(service)
        if not isinstance(definition, Mapping):
            issues.append(f"required_process_missing:{service}")
            continue
        if module and module not in _command_text(definition.get("command")):
            issues.append(f"required_process_command_invalid:{service}:{module}")
    for service in services:
        lowered = str(service).lower()
        if any(token in lowered for token in FORBIDDEN_TOPOLOGY_NAME_TOKENS):
            issues.append(f"forbidden_ca00v_process:{service}")
    forbidden_runtime_sources: list[str] = []
    for owner_root in (
        root / "services/nex-ae-api",
        root / "services/nex-wc",
        root / "services/nex-eos",
    ):
        if not owner_root.is_dir():
            continue
        forbidden_runtime_sources.extend(
            path.relative_to(root).as_posix()
            for path in owner_root.rglob("*.py")
            if path.name in FORBIDDEN_RUNTIME_FILENAMES
        )
    for source in sorted(forbidden_runtime_sources):
        issues.append(f"forbidden_ca00v_runtime_source:{source}")
    return (
        issues,
        {
            "compose_service_count": len(services),
            "required_existing_processes": sorted(REQUIRED_PROCESSES),
            "forbidden_runtime_sources": sorted(forbidden_runtime_sources),
            "new_process_worker_or_queue": False,
        },
    )


def _command_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return " ".join(str(item) for item in value)
    return ""


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def summary_line(payload: Mapping[str, Any]) -> str:
    return (
        f"mybee_w80_ca00v3_boundary_guards={str(payload.get('status')).lower()} "
        f"browser_files={payload.get('browser_boundary', {}).get('scanned_files', 0)} "
        f"nsl_sources={payload.get('nsl_boundary', {}).get('source_count', 0)} "
        f"processes={len(payload.get('process_topology', {}).get('required_existing_processes', []))} "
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
