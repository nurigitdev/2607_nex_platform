#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REPORT = ROOT / "reports/quality/gb2-ca00-s17a-product-runtime.json"

ACTIVE_DEPLOYMENT_PATHS = (
    "deployment/compose/canonical-platform.override.yaml",
    "deployment/oci/canonical-platform-ae-runtime.Containerfile",
    "scripts/deployment/build_canonical_platform_ae_runtime_image.py",
)
CANONICAL_DEPLOYMENT_ENTRYPOINTS = (
    "scripts/deployment/build_canonical_platform_images.py",
    "scripts/deployment/build_canonical_platform_ae_runtime_image.py",
    "scripts/deployment/check_canonical_platform_compose.py",
    "scripts/deployment/run_canonical_platform_database_guardrails.py",
    "scripts/deployment/run_canonical_platform_external_dependencies.py",
    "scripts/deployment/run_canonical_platform_migrations.py",
    "scripts/deployment/run_canonical_platform_trust_admission.py",
    "scripts/deployment/run_canonical_platform_installed_acceptance.py",
    "scripts/deployment/run_canonical_platform_golden_journey.py",
)
LEGACY_DEPLOYMENT_WRAPPERS = {
    "scripts/deployment/build_p8_demo_images.py": "build_canonical_platform_images",
    "scripts/deployment/build_p8_demo_ae_runtime_image.py": (
        "build_canonical_platform_ae_runtime_image"
    ),
    "scripts/deployment/check_p8_demo_compose.py": ("check_canonical_platform_compose"),
    "scripts/deployment/run_p8_demo_external_dependencies.py": (
        "run_canonical_platform_external_dependencies"
    ),
    "scripts/deployment/run_p8_demo_migrations.py": (
        "run_canonical_platform_migrations"
    ),
    "scripts/deployment/run_p8_demo_trust_admission.py": (
        "run_canonical_platform_trust_admission"
    ),
    "scripts/deployment/run_p8_demo_s10_installed_domain_acceptance.py": (
        "run_canonical_platform_installed_acceptance"
    ),
    "scripts/deployment/run_p8_demo_s11_chairman_golden_journey.py": (
        "run_canonical_platform_golden_journey"
    ),
}
PRODUCT_RUNTIME_PATHS = (
    "services/nex-ae-api/nex_ae_api/agent_runtime_process.py",
    "services/nex-ae-api/nex_ae_api/product_runtime_profile.py",
)


def audit_product_runtime_deployment(root: Path = ROOT) -> dict[str, Any]:
    issues: list[str] = []
    sources = {
        relative: (root / relative).read_text(encoding="utf-8")
        for relative in (
            *ACTIVE_DEPLOYMENT_PATHS,
            *CANONICAL_DEPLOYMENT_ENTRYPOINTS,
            *LEGACY_DEPLOYMENT_WRAPPERS,
            *PRODUCT_RUNTIME_PATHS,
        )
    }
    for relative in ACTIVE_DEPLOYMENT_PATHS:
        source = sources[relative]
        if "nex_ae_api.demo_runtime" in source:
            issues.append(f"active deployment uses Demo runtime: {relative}")
        if "NEX_AE_DEMO_" in source:
            issues.append(f"active deployment uses Demo AE environment: {relative}")
    for relative in PRODUCT_RUNTIME_PATHS:
        source = sources[relative]
        if "nex_ae_api.demo_runtime" in source or "NEX_AE_DEMO_" in source:
            issues.append(f"product runtime depends on Demo boundary: {relative}")
    for relative in CANONICAL_DEPLOYMENT_ENTRYPOINTS:
        if not sources[relative].strip():
            issues.append(f"canonical deployment entrypoint is empty: {relative}")
    for relative, target in LEGACY_DEPLOYMENT_WRAPPERS.items():
        source = sources[relative]
        if f'_TARGET = "{target}"' not in source:
            issues.append(f"legacy deployment wrapper target drift: {relative}")
        if "sys.modules[__name__] = importlib.import_module(_TARGET)" not in source:
            issues.append(f"legacy deployment wrapper is not transparent: {relative}")
    fixture_runtime_tokens = (
        "protected_input",
        "finance_golden_a_activation",
        "authority_profile_path",
        "NEX_AE_FINANCE_GOLDEN_A_AUTHORITY_PROFILE_PATH",
    )
    fixture_runtime_use = any(
        token in sources[relative]
        for relative in PRODUCT_RUNTIME_PATHS
        for token in fixture_runtime_tokens
    )
    if fixture_runtime_use:
        issues.append("product runtime reads protected fixture-like business input")

    compose = yaml.safe_load(
        sources["deployment/compose/canonical-platform.override.yaml"]
    )
    worker = compose["services"]["nex-ae-agent-runtime-worker"]
    expected_command = [
        "python",
        "-m",
        "nex_ae_api.agent_runtime_process",
        "--profile",
        "staging_live",
    ]
    if worker.get("command") != expected_command:
        issues.append("AE worker does not use the canonical product entrypoint")
    worker_environment = worker.get("environment")
    if not isinstance(worker_environment, Mapping):
        issues.append("AE worker environment is unavailable")
    else:
        if str(
            worker_environment.get("NEX_AE_AGENT_WORKER_EXECUTOR_KINDS") or ""
        ).split(",") != [
            "DETERMINISTIC_AGGREGATE",
            "DETERMINISTIC_REPORT",
            "LOCAL_SKILL",
            "P4_CHAT_RAG_COMPATIBILITY",
            "WC_DELEGATE_WORK",
        ]:
            issues.append("AE worker product executor profile is incomplete")
        if (
            str(worker_environment.get("NEX_AE_AGENT_WORKER_LEASE_SECONDS") or "")
            != "600"
        ):
            issues.append("AE worker product lease policy has drifted")

    container = sources["deployment/oci/canonical-platform-ae-runtime.Containerfile"]
    if "COPY --chown=65532:65532 fixtures" in container:
        issues.append("business fixtures are packaged into the product runtime image")
    if "ae-mybee-m1-runtime-admission.v11.json" not in container:
        issues.append("generalized product runtime admission is not packaged")
    if "NEX_AE_NSL_BUNDLE_MANIFEST" in container or "golden-a" in container:
        issues.append("historical Golden A bundle remains in active image")

    registry = json.loads(
        (
            root
            / "deployment/environments/ae-product-capability-registry.mybee-m1.v11.json"
        ).read_text(encoding="utf-8")
    )
    capability_ids = [
        item["capability"]["capability_id"] for item in registry["registrations"]
    ]
    if capability_ids != [
        "BUSINESS.PROPOSAL.GET",
        "BUSINESS.PROPOSAL.LIST",
        "FINANCE.COST_ALLOCATION.RUN",
        "FINANCE.COST_ALLOCATION.VERIFY",
        "FINANCE.FX_RATE.HISTORY",
        "FINANCE.FX_RATE.RESOLVE",
        "FINANCE.PROJECT_PNL.GET",
        "FINANCE.PROJECT_PNL.LIST",
        "FINANCE.PROJECT_PNL.RECONCILE",
        "FINANCE.VOUCHER.APPROVE_AND_POST",
        "FINANCE.VOUCHER.GET",
        "FINANCE.VOUCHER.LIST",
        "FINANCE.VOUCHER_CANDIDATE.CREATE_V2",
        "PROJECT.BUSINESS_READINESS.GET",
        "PROJECT.PROJECT.GET",
        "PROJECT.PROJECT.LIST",
        "PROJECT.WORK_ASSIGNMENT.LIST",
        "PROJECT.WORK_CODE_SET.GET",
    ]:
        issues.append("generalized Product Capability Registry has drifted")

    return {
        "schema_version": "gb2_product_runtime_deployment_audit.v1",
        "slice": "GB2-CA00-S17A",
        "status": "PASS" if not issues else "FAIL",
        "issues": issues,
        "entrypoint": "nex_ae_api.agent_runtime_process",
        "executor_profile": "PRODUCT_LOCAL_SKILL_CONTROLLED_WRITE",
        "business_fixture_runtime_use": fixture_runtime_use,
        "business_fixture_allowed_use": "PRE_REQUEST_DATABASE_SEED_ONLY",
        "authoritative_sources": [
            "PRODUCT_CAPABILITY_REGISTRY",
            "AE_POSTGRESQL",
            "OA",
            "WC",
            "EOS",
        ],
        "active_deployment_paths": list(ACTIVE_DEPLOYMENT_PATHS),
        "canonical_deployment_entrypoints": list(CANONICAL_DEPLOYMENT_ENTRYPOINTS),
        "legacy_deployment_wrappers": dict(LEGACY_DEPLOYMENT_WRAPPERS),
        "recorded_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "secret_included": False,
    }


def _write_report(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_text(
        json.dumps(dict(value), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        result = audit_product_runtime_deployment()
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
        result = {
            "schema_version": "gb2_product_runtime_deployment_audit.v1",
            "slice": "GB2-CA00-S17A",
            "status": "FAIL",
            "issues": [str(exc)],
            "secret_included": False,
        }
    _write_report(args.report, result)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
