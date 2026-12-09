#!/usr/bin/env python3
"""Build or verify the immutable MyBee Project P&L Skill release set."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

BASE_LOCK = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v4.json"
BASE_REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v5.json"
)
PACKAGE = ROOT / (
    "domains/mybee/skills/m1_checkpoint/"
    "mybee-m1-d04-d12-allocation-pnl.v5.nsp"
)
PUBLIC_KEY = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v5.json"
)
TOOL_CATALOG = ROOT / "domains/mybee/skills/m1_checkpoint/tool_catalog.v3.json"
SOURCE = ROOT / "domains/mybee/skills/d04_accounting/project_pnl_reconcile.v1.ns"
OPENAPI = ROOT / "contracts/openapi/nex-eos.openapi.yaml"
RESPONSE_SCHEMA = ROOT / (
    "contracts/schemas/service/nex_eos/project_pnl_reconcile.v1.schema.json"
)
OPERATION_ADMISSION_OUTPUT = ROOT / (
    "contracts/admissions/nex_eos/"
    "w80_project_pnl_operation_admission.v1.json"
)
REGISTRY_OUTPUT = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v6.json"
)
LOCK_OUTPUT = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v5.json"

RELEASE_ID = "nex-mybee-m1-d04-d12-allocation-pnl-checkpoint-v5"
BUNDLE_REF = "deployment-lock://ae-mybee-m1-signed-skill-checkpoint.v5"
SKILL_ID = "MYBEE.D04.PROJECT_PNL_RECONCILE"
SEMANTIC_HASH = "sha256:2e7089e9d78a74a8e7fae5be5937064d100c050640c1c3f81d86d78b297a3f9d"
ARTIFACT_HASH = "sha256:8845bfb767fa1106c5890aa45455b04cbd5eceae07fafd084b679610e247f622"
PACKAGE_HASH = "sha256:0cd1720882021fe782350dea2ec5b59c7a9a73234691c5fb8629ee51555ce2e8"
KEY_ID = "release:nex-mybee-m1-checkpoint-2026-12-v5"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    operation_admission = _operation_admission()
    registry = _registry()
    lock = _lock(registry, operation_admission)
    artifacts = {
        OPERATION_ADMISSION_OUTPUT: operation_admission,
        REGISTRY_OUTPUT: registry,
        LOCK_OUTPUT: lock,
    }
    drift: list[str] = []
    for path, value in artifacts.items():
        expected = _json_bytes(value)
        if args.write:
            path.write_bytes(expected)
        elif not path.is_file() or path.read_bytes() != expected:
            drift.append(path.relative_to(ROOT).as_posix())
    if drift:
        print("mybee_project_pnl_release=drift files=" + ",".join(drift))
        return 1
    print(
        "mybee_project_pnl_release=pass "
        f"mode={'write' if args.write else 'check'} "
        f"operation_admission_hash={operation_admission['content_hash']} "
        f"registry_hash={registry['registry_hash']} "
        f"release_hash={lock['content_hash']}"
    )
    return 0


def _registry() -> dict:
    registry = _json(BASE_REGISTRY)
    registrations = deepcopy(registry["registrations"])
    for item in registrations:
        artifact = item["skill_artifact"]
        artifact["bundle_manifest_ref"] = BUNDLE_REF
        artifact["bundle_id"] = RELEASE_ID
        item["registration_hash"] = semantic_sha256_hash_ref(
            {"capability": item["capability"], "skill_artifact": artifact}
        )
    pnl = {
        "capability": {
            "capability_id": "FINANCE.PROJECT_PNL.RECONCILE",
            "capability_version": "1.0.0",
            "status": "ACTIVE",
            "allowed_logical_step_types": ["LOCAL_CAPABILITY"],
            "executable_step_type": "LOCAL_SKILL",
            "executor_kind": "LOCAL_SKILL",
            "input_contract_ref": (
                "contract://nex/eos/project-pnl-reconcile/request/v1"
            ),
            "output_contract_ref": (
                "contracts/schemas/service/nex_eos/"
                "project_pnl_reconcile.v1.schema.json"
            ),
            "operation_semantics": "READ",
            "local_skill_binding": {
                "skill_id": SKILL_ID,
                "exact_skill_version": "1.0.0",
                "skill_semantic_hash": SEMANTIC_HASH,
                "runtime_contract_ref": "contract://nex/nsl/read-runtime/v0.2",
                "trust_policy_id": (
                    "policy://nex/ae/mybee/d04-project-pnl-reconcile/w80/v1"
                ),
                "backend_profile": "NSL_V02_IN_PROCESS",
                "package_requirement": "SIGNED_TRUSTED_ACTIVE",
                "capability_id": "FINANCE.PROJECT_PNL.RECONCILE",
            },
        },
        "skill_artifact": {
            "bundle_manifest_ref": BUNDLE_REF,
            "bundle_id": RELEASE_ID,
            "skill_id": SKILL_ID,
            "exact_skill_version": "1.0.0",
            "skill_semantic_hash": SEMANTIC_HASH,
        },
    }
    pnl["registration_hash"] = semantic_sha256_hash_ref(pnl)
    registrations.append(pnl)
    registrations.sort(key=lambda item: item["capability"]["capability_id"])
    result = {
        "schema_version": "ae.product_capability_registry.v1",
        "registry_id": "ae-product-capabilities-mybee-m1",
        "registry_version": 8,
        "registrations": registrations,
    }
    result["registry_hash"] = semantic_sha256_hash_ref(result)
    return result


def _operation_admission() -> dict:
    result = {
        "schema_version": "nex.eos.operation-admission.v1",
        "admission_id": "w80-ca00q7a-project-pnl-reconcile",
        "admission_version": 1,
        "operation": {
            "canonical_operation_id": "FINANCE.PROJECT_PNL.RECONCILE",
            "provider_operation_id": "FINANCE.PROJECT_PNL.RECONCILE",
            "invocation_semantics": "READ",
            "service_scope": "service:call",
            "oa_action": "finance:report:read",
            "method": "POST",
            "path": (
                "/internal/v2/finance/projects/by-code/{project_code}/"
                "pnl/{fiscal_year}/{period_no}:reconcile"
            ),
            "openapi_operation_ref": (
                "#/paths/~1internal~1v2~1finance~1projects~1by-code"
                "~1{project_code}~1pnl~1{fiscal_year}~1{period_no}"
                ":reconcile/post"
            ),
            "required_parameters": [
                "header:X-NeX-Correlation-Id",
                "header:X-NeX-Subject-Id",
                "header:X-NeX-Tenant-Id",
                "path:fiscal_year",
                "path:period_no",
                "path:project_code",
            ],
            "success_statuses": ["200", "201"],
            "response_schema_ref": RESPONSE_SCHEMA.relative_to(ROOT).as_posix(),
        },
        "sources": {
            "openapi": {
                "path": OPENAPI.relative_to(ROOT).as_posix(),
                "sha256": _sha256(OPENAPI),
            },
            "response_schema": {
                "path": RESPONSE_SCHEMA.relative_to(ROOT).as_posix(),
                "sha256": _sha256(RESPONSE_SCHEMA),
            },
            "nsl_source": {
                "path": SOURCE.relative_to(ROOT).as_posix(),
                "sha256": _sha256(SOURCE),
            },
        },
        "status": "ADMITTED",
    }
    result["content_hash"] = semantic_sha256_hash_ref(result)
    return result


def _lock(registry: dict, operation_admission: dict) -> dict:
    previous = _json(BASE_LOCK)
    skills = deepcopy(previous["skills"])
    skills.append(
        {
            "domain_code": "D04_ACCOUNTING",
            "skill_id": SKILL_ID,
            "skill_version": "1.0.0",
            "semantic_hash": SEMANTIC_HASH,
            "artifact_hash": ARTIFACT_HASH,
            "source_ref": SOURCE.relative_to(ROOT).as_posix(),
            "source_sha256": _sha256(SOURCE),
            "capability_id": "FINANCE.PROJECT_PNL.RECONCILE",
            "operation_semantics": "READ",
            "approval_requirement": "NONE",
            "oa_action": "finance:report:read",
            "service_scope": "service:call",
            "input_contract_ref": (
                "contracts/admissions/nex_eos/"
                "w80_project_pnl_operation_admission.v1.json#/operation/"
                "required_parameters"
            ),
            "output_contract_ref": (
                "contracts/schemas/service/nex_eos/"
                "project_pnl_reconcile.v1.schema.json"
            ),
            "contract_admission_ref": (
                "contracts/admissions/nex_eos/"
                "w80_project_pnl_operation_admission.v1.json#/operation"
            ),
            "contract_admission_hash": operation_admission["content_hash"],
            "trust_policy_id": (
                "policy://nex/ae/mybee/d04-project-pnl-reconcile/w80/v1"
            ),
        }
    )
    skills.sort(key=lambda item: item["capability_id"])
    result = deepcopy(previous)
    result.update(
        {
            "release_id": RELEASE_ID,
            "release_version": 5,
            "admitted_at": "2026-12-09T00:00:00Z",
            "package": {
                "path": PACKAGE.relative_to(ROOT).as_posix(),
                "file_sha256": _sha256(PACKAGE),
                "package_hash": PACKAGE_HASH,
                "signature_algorithm": "Ed25519",
                "signing_key_id": KEY_ID,
                "public_key_ref": PUBLIC_KEY.relative_to(ROOT).as_posix(),
                "public_key_sha256": _sha256(PUBLIC_KEY),
                "signature_status": "VERIFIED",
            },
            "tool_catalog": {
                "path": TOOL_CATALOG.relative_to(ROOT).as_posix(),
                "sha256": _sha256(TOOL_CATALOG),
            },
            "skills": skills,
            "product_capability_registry": {
                "path": REGISTRY_OUTPUT.relative_to(ROOT).as_posix(),
                "file_sha256": "sha256:"
                + hashlib.sha256(_json_bytes(registry)).hexdigest(),
                "registry_id": registry["registry_id"],
                "registry_version": registry["registry_version"],
                "registry_hash": registry["registry_hash"],
            },
        }
    )
    result.pop("content_hash", None)
    result["content_hash"] = semantic_sha256_hash_ref(result)
    return result


def _sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
