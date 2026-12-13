#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for source_root in (ROOT / "services/_shared", ROOT / "scripts/quality"):
    sys.path.insert(0, str(source_root))

from build_mybee_w70_golden_a_quarantine import (
    HISTORICAL_ASSETS,
    HISTORICAL_SOURCE_PATHS,
    active_ae_import_graph,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

SCHEMA_VERSION = "mybee.w80.ca00u1.source_inventory.v1"
SLICE_ID = "W80-CA00U.1"
MUTATING_SQL = re.compile(
    r"\b(?:INSERT|UPDATE|DELETE|TRUNCATE|ALTER|DROP|CREATE|MERGE|COPY)\b",
    re.IGNORECASE,
)
ROUTE_INTERCEPTION = re.compile(
    r"(?:page|context|browserContext)\s*\.\s*route\s*\(", re.IGNORECASE
)
DEMO_ENVIRONMENT = re.compile(r"NEX_(?:P8_DEMO|AE_DEMO)_[A-Z0-9_]+")
DIRECT_REPOSITORY_IMPORT = re.compile(
    r"(?:^|\.)(?:repositories?|repository_impl)(?:\.|$)", re.IGNORECASE
)
FORBIDDEN_DIRECT_MUTATION_HELPERS = frozenset(
    {
        "_seed_existing_subject_credential",
        "_seed_platform_administrator",
    }
)


@dataclass(frozen=True)
class JourneySource:
    journey_id: str
    evidence_class: str
    python_path: str
    browser_paths: tuple[str, ...] = ()
    mutation_boundary: str = "WEB_OR_PUBLIC_AE_FACADE"
    input_fixture_policy: str = "INPUT_ONLY"
    provider_requirement: str = "NONE"


JOURNEY_SOURCES = (
    JourneySource(
        "TEST_MYBEE_001",
        "CLASS_A_INSTALLED",
        "scripts/deployment/run_mybee_w80_ca00q1_product_provisioning.py",
        ("apps/nex-ae-web/scripts/runMyBeeW80Ca00Q1ProductProvisioning.mjs",),
    ),
    JourneySource(
        "TEST_MYBEE_002",
        "CLASS_A_INSTALLED",
        "scripts/deployment/run_mybee_w80_ca00q2_project_reentry.py",
        ("apps/nex-ae-web/scripts/runMyBeeW80Ca00Q2ProjectReentry.mjs",),
    ),
    JourneySource(
        "TEST_MYBEE_003",
        "CLASS_A_INSTALLED",
        "scripts/deployment/run_mybee_w80_ca00q3_proposal_reentry.py",
        ("apps/nex-ae-web/scripts/runMyBeeW80Ca00Q3ProposalReentry.mjs",),
    ),
    JourneySource(
        "TEST_MYBEE_004",
        "CLASS_A_INSTALLED",
        "scripts/deployment/run_mybee_w80_ca00q4_three_stage_approval.py",
        ("apps/nex-ae-web/scripts/runMyBeeW80Ca00Q4ThreeStageApproval.mjs",),
    ),
    JourneySource(
        "TEST_MYBEE_005",
        "CLASS_A_INSTALLED",
        "scripts/deployment/run_mybee_w80_ca00q5_dinner_voucher.py",
        ("apps/nex-ae-web/scripts/runMyBeeW80Ca00Q5DinnerVoucher.mjs",),
    ),
    JourneySource(
        "TEST_MYBEE_006",
        "CLASS_A_INSTALLED",
        "scripts/deployment/run_mybee_w80_ca00q6_taxi_voucher.py",
        ("apps/nex-ae-web/scripts/runMyBeeW80Ca00Q6TaxiVoucher.mjs",),
    ),
    JourneySource(
        "TEST_MYBEE_007",
        "CLASS_A_INSTALLED",
        "scripts/deployment/run_mybee_w80_ca00q7a_project_pnl.py",
        ("apps/nex-ae-web/scripts/runMyBeeW80Ca00Q7aProjectPnl.mjs",),
        provider_requirement="OPTIONAL_IA_GENERATION_ONLY",
    ),
    JourneySource(
        "TEST_MYBEE_008",
        "CLASS_A_INSTALLED",
        "scripts/deployment/run_mybee_w80_ca00q8_operational_closure.py",
    ),
    JourneySource(
        "W80-CA00S.8B.7",
        "CLASS_A_INSTALLED",
        "scripts/deployment/run_mybee_w80_ca00s8b7_installed_closure.py",
    ),
    JourneySource(
        "W80-CA00T.7",
        "CLASS_B_FOCUSED_UI",
        "scripts/deployment/run_mybee_w80_ca00t7_protected_acceptance.py",
        ("apps/nex-ae-web/scripts/runMyBeeW80Ca00T7ProtectedAcceptance.mjs",),
        mutation_boundary="MOCKED_BROWSER_PROJECTION",
    ),
)

CANONICAL_ENVIRONMENT_SOURCES = (
    "deployment/compose/canonical-platform.override.yaml",
    "deployment/oci/canonical-platform-ae-runtime.Containerfile",
)
AE_IMAGE_BUILDER = "scripts/deployment/build_canonical_platform_ae_runtime_image.py"
LEGACY_SYMBOL_ALIASES = (
    "P8DemoAeImageBuildError",
    "build_p8_demo_ae_runtime_image",
)


def run_inventory(root: Path = ROOT) -> dict[str, Any]:
    journey_inventory = [_inspect_journey(root, item) for item in JOURNEY_SOURCES]
    missing = sorted(
        path
        for item in journey_inventory
        for path in item["missing_paths"]
    )
    class_a = [
        item
        for item in journey_inventory
        if item["evidence_class"] == "CLASS_A_INSTALLED"
    ]
    class_b = [
        item
        for item in journey_inventory
        if item["evidence_class"] == "CLASS_B_FOCUSED_UI"
    ]
    canonical_environment_residue = _canonical_environment_residue(root)
    import_inventory = _historical_import_inventory(root)
    package_inventory = _package_inventory(root)
    checks = {
        "all_declared_sources_exist": not missing,
        "class_a_has_no_route_interception": all(
            not item["route_interception_paths"] for item in class_a
        ),
        "class_a_has_no_direct_sql_mutation": all(
            not item["mutating_sql"] for item in class_a
        ),
        "class_a_has_no_direct_product_repository_import": all(
            not item["direct_product_repository_imports"] for item in class_a
        ),
        "class_a_has_no_indirect_database_seed_helper": all(
            not item["direct_state_mutation_helpers"] for item in class_a
        ),
        "focused_ui_mock_is_explicitly_classified": (
            len(class_b) == 1
            and class_b[0]["journey_id"] == "W80-CA00T.7"
            and bool(class_b[0]["route_interception_paths"])
        ),
        "canonical_environment_has_no_demo_profile": not canonical_environment_residue,
        "active_ae_import_graph_excludes_historical_sources": not import_inventory[
            "active_conflicts"
        ],
        "historical_package_candidates_are_classified": all(
            item["classification"] == "HISTORICAL_COMPATIBILITY_CANDIDATE"
            for item in package_inventory["historical_candidates"]
        ),
    }
    issues = sorted(name for name, passed in checks.items() if not passed)
    deferred = [
        {
            "finding": "historical_compatibility_assets_in_ae_image_context",
            "count": len(package_inventory["historical_candidates"]),
            "required_slice": "W80-CA00U.10",
        }
    ] if package_inventory["historical_candidates"] else []
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "slice": SLICE_ID,
        "status": "PASS" if not issues else "FAIL",
        "checks": checks,
        "issues": issues,
        "journey_inventory": journey_inventory,
        "evidence_class_counts": {
            "CLASS_A_INSTALLED": len(class_a),
            "CLASS_B_FOCUSED_UI": len(class_b),
        },
        "canonical_environment_residue": canonical_environment_residue,
        "historical_import_inventory": import_inventory,
        "package_inventory": package_inventory,
        "deferred_findings": deferred,
        "decisions": {
            "direct_database_mutation_allowed": False,
            "read_only_database_evidence_allowed": True,
            "mocked_playwright_admitted_as_installed_evidence": False,
            "fixture_input_may_implement_product_behavior": False,
            "provider_required_before_ca00u9": False,
            "next_slice": "W80-CA00U.2",
        },
        "secret_included": False,
        "content_included": False,
    }
    payload["inventory_hash"] = semantic_sha256_hash_ref(payload)
    return payload


def _inspect_journey(root: Path, source: JourneySource) -> dict[str, Any]:
    paths = (source.python_path, *source.browser_paths)
    missing = [relative for relative in paths if not (root / relative).is_file()]
    route_paths = [
        relative
        for relative in source.browser_paths
        if (root / relative).is_file()
        and ROUTE_INTERCEPTION.search(_read_text(root / relative))
    ]
    sql_inventory = (
        _python_sql_inventory(root / source.python_path)
        if (root / source.python_path).is_file()
        else {"statement_kinds": [], "mutating_statements": []}
    )
    repository_imports = (
        _direct_repository_imports(root / source.python_path)
        if (root / source.python_path).is_file()
        else []
    )
    mutation_helpers = (
        _direct_state_mutation_helpers(root / source.python_path)
        if (root / source.python_path).is_file()
        else []
    )
    return {
        "journey_id": source.journey_id,
        "evidence_class": source.evidence_class,
        "python_path": source.python_path,
        "browser_paths": list(source.browser_paths),
        "missing_paths": missing,
        "mutation_boundary": source.mutation_boundary,
        "input_fixture_policy": source.input_fixture_policy,
        "provider_requirement": source.provider_requirement,
        "route_interception_paths": route_paths,
        "sql_statement_kinds": sql_inventory["statement_kinds"],
        "mutating_sql": sql_inventory["mutating_statements"],
        "direct_product_repository_imports": repository_imports,
        "direct_state_mutation_helpers": mutation_helpers,
    }


def _python_sql_inventory(path: Path) -> dict[str, list[str]]:
    tree = ast.parse(_read_text(path), filename=str(path))
    kinds: set[str] = set()
    mutations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not _is_execute_call(node.func):
            continue
        if not node.args:
            continue
        statement = _sql_argument_text(node.args[0])
        if not statement:
            continue
        normalized = " ".join(statement.split())
        leading = re.match(r"[A-Za-z]+", normalized)
        kinds.add(leading.group(0).upper() if leading else "UNKNOWN")
        if MUTATING_SQL.search(normalized):
            mutations.append(f"line:{node.lineno}:{normalized[:160]}")
    return {
        "statement_kinds": sorted(kinds),
        "mutating_statements": sorted(mutations),
    }


def _is_execute_call(function: ast.expr) -> bool:
    return isinstance(function, ast.Attribute) and function.attr in {
        "execute",
        "executemany",
        "exec_driver_sql",
    }


def _sql_argument_text(node: ast.expr) -> str | None:
    if isinstance(node, ast.Call) and _call_name(node.func) == "text" and node.args:
        return _static_text(node.args[0])
    return _static_text(node)


def _call_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _static_text(node: ast.expr) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            else:
                parts.append("{value}")
        return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _static_text(node.left)
        right = _static_text(node.right)
        return None if left is None or right is None else left + right
    return None


def _direct_repository_imports(path: Path) -> list[str]:
    tree = ast.parse(_read_text(path), filename=str(path))
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        imports.update(name for name in names if DIRECT_REPOSITORY_IMPORT.search(name))
    return sorted(imports)


def _direct_state_mutation_helpers(path: Path) -> list[str]:
    tree = ast.parse(_read_text(path), filename=str(path))
    helpers = {
        f"line:{node.lineno}:{name}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (name := _call_name(node.func)) in FORBIDDEN_DIRECT_MUTATION_HELPERS
    }
    return sorted(helpers)


def _canonical_environment_residue(root: Path) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    for relative in CANONICAL_ENVIRONMENT_SOURCES:
        path = root / relative
        if not path.is_file():
            findings.append({"path": relative, "environment": "SOURCE_MISSING"})
            continue
        for environment in sorted(set(DEMO_ENVIRONMENT.findall(_read_text(path)))):
            findings.append({"path": relative, "environment": environment})
    return findings


def _historical_import_inventory(root: Path) -> dict[str, Any]:
    graph = active_ae_import_graph(root)
    historical = {path.as_posix() for path in HISTORICAL_SOURCE_PATHS}
    return {
        "active_import_module_count": len(graph),
        "historical_source_count": len(historical),
        "active_conflicts": sorted(graph & historical),
        "policy": "HISTORICAL_REPLAY_ONLY",
    }


def _package_inventory(root: Path) -> dict[str, Any]:
    builder = root / AE_IMAGE_BUILDER
    source = _read_text(builder)
    constants = _string_constants(source, builder)
    historical = {
        item.as_posix() if isinstance(item, Path) else str(item)
        for item in HISTORICAL_ASSETS
    }
    candidates = sorted(constants & historical)
    aliases = sorted(alias for alias in LEGACY_SYMBOL_ALIASES if alias in source)
    return {
        "builder_path": AE_IMAGE_BUILDER,
        "historical_candidates": [
            {
                "path": path,
                "classification": "HISTORICAL_COMPATIBILITY_CANDIDATE",
                "active_selection": False,
                "closure_required_by": "W80-CA00U.10",
            }
            for path in candidates
        ],
        "legacy_symbol_aliases": aliases,
        "fixture_path_candidates": sorted(
            value
            for value in constants
            if "fixture" in value.lower() or "p8_demo" in value.lower()
        ),
    }


def _string_constants(source: str, path: Path) -> set[str]:
    tree = ast.parse(source, filename=str(path))
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def summary_line(result: Mapping[str, Any]) -> str:
    counts = result.get("evidence_class_counts") or {}
    package = result.get("package_inventory") or {}
    return " ".join(
        (
            "mybee_w80_ca00u1_source_inventory="
            + str(result.get("status", "FAIL")).lower(),
            f"class_a={counts.get('CLASS_A_INSTALLED', 0)}",
            f"class_b={counts.get('CLASS_B_FOCUSED_UI', 0)}",
            "package_candidates="
            + str(len(package.get("historical_candidates") or ())),
            f"issues={len(result.get('issues') or ())}",
        )
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit W80-CA00U.1 product live-journey source boundaries."
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    result = run_inventory()
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    print(summary_line(result) if args.summary else json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
