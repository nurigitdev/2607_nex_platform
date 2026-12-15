#!/usr/bin/env python3
"""Build the immutable first canonical READ wave release and admission set."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import zipfile
from copy import deepcopy
from pathlib import Path

from nsl.adapters.ed25519 import Ed25519PackageSigner
from nsl.cli_config import load_tool_catalog_document
from nsl.compiler import NslCompiler
from nsl.nsp import NspBuilder

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

BASE_LOCK = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v5.json"
BASE_REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v6.json"
)
BASE_PACKAGE = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12-allocation-pnl.v5.nsp"
)
BASE_CATALOG = ROOT / "domains/mybee/skills/m1_checkpoint/tool_catalog.v3.json"

PACKAGE = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12-read-wave.v6.nsp"
)
PUBLIC_KEY = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v6.json"
)
TOOL_CATALOG = ROOT / "domains/mybee/skills/m1_checkpoint/tool_catalog.v4.json"
OPERATION_ADMISSION = ROOT / (
    "contracts/admissions/nex_eos/w80_ca00v_read_wave_operation_admission.v1.json"
)
REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v7.json"
)
LOCK = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v6.json"

RELEASE_ID = "nex-mybee-m1-d04-d12-read-wave-checkpoint-v6"
BUNDLE_REF = "deployment-lock://ae-mybee-m1-signed-skill-checkpoint.v6"
KEY_ID = "release:nex-mybee-w80-ca00v4-read-wave-2026-12-v6"
ADMISSION_ID = "w80-ca00v4-first-canonical-read-wave"
RELEASE_VERSION = 6
ADMITTED_AT = "2026-12-15T00:00:00Z"
STATUS_LABEL = "mybee_w80_ca00v4_read_release"

READ_SKILLS = (
    {
        "domain_code": "D04_ACCOUNTING",
        "skill_id": "MYBEE.D04.PROJECT_PNL_GET",
        "capability_id": "FINANCE.PROJECT_PNL.GET",
        "source": "domains/mybee/skills/d04_accounting/project_pnl_get.v1.ns",
        "oa_action": "project:pnl:read",
        "input_contract_ref": (
            "contracts/admissions/nex_eos/w70_tool_contract_admission.v1.json#"
            "/paths/~1internal~1v2~1finance~1projects~1{project_id}~1pnl"
            "~1{period_id}/get#parameters"
        ),
        "output_contract_ref": (
            "contracts/schemas/service/nex_eos/project_pnl_projection.v1.schema.json"
        ),
        "trust_policy_id": "policy://nex/ae/mybee/d04-project-pnl-get/w80/v1",
        "admission_index": 0,
        "inputs": (
            "tenant_id",
            "company_id",
            "requester_subject_id",
            "correlation_id",
            "project_id",
            "project_code",
            "period_id",
            "projection_version",
        ),
        "output_name": "ProjectPnlGetResult",
        "output_field": "project_pnl_result_json",
        "risk_level": "R2",
    },
    {
        "domain_code": "D12_PROJECT",
        "skill_id": "MYBEE.D12.PROJECT_BUSINESS_READINESS",
        "capability_id": "PROJECT.BUSINESS_READINESS.GET",
        "source": "domains/mybee/skills/d12_project/business_readiness.v1.ns",
        "oa_action": "project:work-code:read",
        "input_contract_ref": (
            "contracts/admissions/nex_eos/w70_tool_contract_admission.v1.json#"
            "/paths/~1internal~1v2~1projects~1{project_id}"
            "~1business-readiness/get#parameters"
        ),
        "output_contract_ref": (
            "contracts/openapi/nex-eos.openapi.yaml#/components/schemas/"
            "ProjectBusinessReadiness"
        ),
        "trust_policy_id": (
            "policy://nex/ae/mybee/d12-project-business-readiness/w80/v1"
        ),
        "admission_index": 1,
        "inputs": (
            "tenant_id",
            "requester_subject_id",
            "project_id",
            "effective_on",
        ),
        "output_name": "ProjectBusinessReadinessResult",
        "output_field": "business_readiness_result_json",
        "risk_level": "R1",
    },
    {
        "domain_code": "D12_PROJECT",
        "skill_id": "MYBEE.D12.PROJECT_WORK_ASSIGNMENT_LIST",
        "capability_id": "PROJECT.WORK_ASSIGNMENT.LIST",
        "source": "domains/mybee/skills/d12_project/work_assignment_list.v1.ns",
        "oa_action": "project:work-assignment:read",
        "input_contract_ref": (
            "contracts/admissions/nex_eos/w70_tool_contract_admission.v1.json#"
            "/paths/~1internal~1v2~1projects~1{project_id}"
            "~1work-assignments/get#parameters"
        ),
        "output_contract_ref": (
            "contracts/openapi/nex-eos.openapi.yaml#/components/schemas/"
            "ProjectWorkAssignmentCollection"
        ),
        "trust_policy_id": (
            "policy://nex/ae/mybee/d12-project-work-assignment-list/w80/v1"
        ),
        "admission_index": 2,
        "inputs": (
            "tenant_id",
            "requester_subject_id",
            "project_id",
            "effective_on",
            "work_code_id",
        ),
        "output_name": "ProjectWorkAssignmentListResult",
        "output_field": "work_assignment_result_json",
        "risk_level": "R2",
    },
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-key-file", required=True, type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    private_key = args.private_key_file.read_bytes()
    if len(private_key) != 32:
        raise SystemExit("private key file must contain exactly 32 raw bytes")

    catalog_document = _tool_catalog()
    catalog = load_tool_catalog_document(catalog_document)
    compiled = []
    for definition in READ_SKILLS:
        compilation = NslCompiler(catalog).compile(
            (ROOT / definition["source"]).read_text(encoding="utf-8")
        )
        if compilation.nso_bytes is None:
            raise SystemExit(f"{definition['skill_id']} did not compile")
        compiled.append((definition, compilation))

    signer = Ed25519PackageSigner(KEY_ID, private_key)
    package = NspBuilder().build(
        (*_existing_nso_bytes(), *(item.nso_bytes for _, item in compiled)),
        signer=signer,
    )
    key_document = {
        "schema_version": "nex.mybee.nsp-trust-key.v1",
        "algorithm": "Ed25519",
        "key_id": KEY_ID,
        "public_key_base64": base64.urlsafe_b64encode(signer.public_key_bytes)
        .decode("ascii")
        .rstrip("="),
        "usage": "VERIFY_ONLY",
        "private_key_persisted": False,
    }
    admission = _operation_admission()
    registry = _registry(compiled)
    lock = _lock(
        compiled,
        package_data=package.data,
        package_hash=package.package_hash,
        key_document=key_document,
        catalog_document=catalog_document,
        admission=admission,
        registry=registry,
    )
    artifacts = {
        PACKAGE: package.data,
        PUBLIC_KEY: _json_bytes(key_document),
        TOOL_CATALOG: _json_bytes(catalog_document),
        OPERATION_ADMISSION: _json_bytes(admission),
        REGISTRY: _json_bytes(registry),
        LOCK: _json_bytes(lock),
    }
    drift = []
    for path, payload in artifacts.items():
        if args.write:
            path.write_bytes(payload)
        elif not path.is_file() or path.read_bytes() != payload:
            drift.append(path.relative_to(ROOT).as_posix())
    if drift:
        print(STATUS_LABEL + "=drift files=" + ",".join(drift))
        return 1
    print(
        STATUS_LABEL + "=pass "
        f"mode={'write' if args.write else 'check'} "
        f"package_hash={package.package_hash} "
        f"release_hash={lock['content_hash']}"
    )
    return 0


def _tool_catalog() -> dict:
    catalog = deepcopy(_json(BASE_CATALOG))
    string = {"kind": "primitive", "name": "String"}
    for item in READ_SKILLS:
        contract = {
            "tool_id": item["capability_id"],
            "version": "1.0.0",
            "capability": item.get("tool_capability", "READ"),
            "inputs": [{"name": name, "type": string} for name in item["inputs"]],
            "output": {
                "kind": "record",
                "name": item["output_name"],
                "fields": [
                    {"name": item["output_field"], "type": string},
                    {"name": "result_hash", "type": string},
                ],
            },
            "required_scope": item["oa_action"],
            "risk_level": item["risk_level"],
            "output_classification": "CONFIDENTIAL",
        }
        if contract["capability"] == "WRITE":
            contract["operation_kind"] = item.get("operation_kind", "CREATE")
            contract["write_semantics"] = item.get(
                "write_semantics",
                {
                    "side_effect": True,
                    "atomicity": "ATOMIC",
                    "idempotency": {
                        "required": True,
                        "scope": "TOOL_AND_TENANT",
                        "retention": "PROVIDER_DEFINED",
                        "duplicate_behavior": "RETURN_ORIGINAL_RESULT",
                        "payload_conflict_behavior": "IDEMPOTENCY_CONFLICT",
                    },
                    "commit": {"confirmation": "EXPLICIT"},
                    "approval": {"required": True},
                    "preconditions": {"supported": True},
                },
            )
        for index, existing in enumerate(catalog["tools"]):
            if (
                existing.get("tool_id") == contract["tool_id"]
                and existing.get("version") == contract["version"]
            ):
                catalog["tools"][index] = contract
                break
        else:
            catalog["tools"].append(contract)
    catalog["tools"].sort(key=lambda item: item["tool_id"])
    return catalog


def _operation_admission() -> dict:
    contracts = _json(
        ROOT / "contracts/admissions/nex_eos/w70_tool_contract_admission.v1.json"
    )["contracts"]
    by_id = {
        item["canonical_operation_id"]: (index, item)
        for index, item in enumerate(contracts)
    }
    openapi = ROOT / "contracts/openapi/nex-eos.openapi.yaml"
    operations = []
    for definition in READ_SKILLS:
        source = ROOT / definition["source"]
        canonical = definition["capability_id"]
        candidate_index, candidate = by_id[canonical]
        operations.append(
            {
                "canonical_operation_id": canonical,
                "provider_operation_id": candidate["provider_operation_id"],
                "invocation_semantics": definition.get(
                    "invocation_semantics", "READ"
                ),
                "service_scope": "service:call",
                "oa_action": definition["oa_action"],
                "input_contract_ref": definition["input_contract_ref"],
                "output_contract_ref": definition["output_contract_ref"],
                "candidate_contract_ref": (
                    "contracts/admissions/nex_eos/"
                    f"w70_tool_contract_admission.v1.json#/contracts/{candidate_index}"
                ),
                "nsl_source": {
                    "path": definition["source"],
                    "sha256": _sha256(source),
                },
            }
        )
    result = {
        "schema_version": "nex.eos.operation-admission.v1",
        "admission_id": ADMISSION_ID,
        "admission_version": 1,
        "operations": operations,
        "openapi": {
            "path": openapi.relative_to(ROOT).as_posix(),
            "sha256": _sha256(openapi),
        },
        "status": "ADMITTED",
    }
    result["content_hash"] = semantic_sha256_hash_ref(result)
    return result


def _registry(compiled: list[tuple[dict, object]]) -> dict:
    previous = _json(BASE_REGISTRY)
    registrations = deepcopy(previous["registrations"])
    for item in registrations:
        artifact = item["skill_artifact"]
        artifact["bundle_manifest_ref"] = BUNDLE_REF
        artifact["bundle_id"] = RELEASE_ID
        item["registration_hash"] = semantic_sha256_hash_ref(
            {"capability": item["capability"], "skill_artifact": artifact}
        )
    for definition, compilation in compiled:
        capability = {
            "capability_id": definition["capability_id"],
            "capability_version": compilation.skill.skill_version,
            "status": "ACTIVE",
            "allowed_logical_step_types": ["LOCAL_CAPABILITY"],
            "executable_step_type": "LOCAL_SKILL",
            "executor_kind": "LOCAL_SKILL",
            "input_contract_ref": definition["input_contract_ref"],
            "output_contract_ref": definition["output_contract_ref"],
            "operation_semantics": definition.get(
                "operation_semantics", "READ"
            ),
            "local_skill_binding": {
                "skill_id": definition["skill_id"],
                "exact_skill_version": compilation.skill.skill_version,
                "skill_semantic_hash": compilation.semantic_hash,
                "runtime_contract_ref": definition.get(
                    "runtime_contract_ref", "contract://nex/nsl/read-runtime/v0.2"
                ),
                "trust_policy_id": definition["trust_policy_id"],
                "backend_profile": "NSL_V02_IN_PROCESS",
                "package_requirement": "SIGNED_TRUSTED_ACTIVE",
                "capability_id": definition["capability_id"],
            },
        }
        artifact = {
            "bundle_manifest_ref": BUNDLE_REF,
            "bundle_id": RELEASE_ID,
            "skill_id": definition["skill_id"],
            "exact_skill_version": compilation.skill.skill_version,
            "skill_semantic_hash": compilation.semantic_hash,
        }
        record = {"capability": capability, "skill_artifact": artifact}
        record["registration_hash"] = semantic_sha256_hash_ref(record)
        registrations.append(record)
    registrations.sort(key=lambda item: item["capability"]["capability_id"])
    result = {
        "schema_version": "ae.product_capability_registry.v1",
        "registry_id": previous["registry_id"],
        "registry_version": int(previous["registry_version"]) + 1,
        "registrations": registrations,
    }
    result["registry_hash"] = semantic_sha256_hash_ref(result)
    return result


def _lock(
    compiled: list[tuple[dict, object]],
    *,
    package_data: bytes,
    package_hash: str,
    key_document: dict,
    catalog_document: dict,
    admission: dict,
    registry: dict,
) -> dict:
    previous = _json(BASE_LOCK)
    skills = deepcopy(previous["skills"])
    for definition, compilation in compiled:
        skills.append(
            {
                "domain_code": definition["domain_code"],
                "skill_id": definition["skill_id"],
                "skill_version": compilation.skill.skill_version,
                "semantic_hash": compilation.semantic_hash,
                "artifact_hash": "sha256:"
                + hashlib.sha256(compilation.nso_bytes).hexdigest(),
                "source_ref": definition["source"],
                "source_sha256": _sha256(ROOT / definition["source"]),
                "capability_id": definition["capability_id"],
                "operation_semantics": definition.get(
                    "operation_semantics", "READ"
                ),
                "approval_requirement": definition.get(
                    "approval_requirement", "NONE"
                ),
                "oa_action": definition["oa_action"],
                "service_scope": "service:call",
                "input_contract_ref": definition["input_contract_ref"],
                "output_contract_ref": definition["output_contract_ref"],
                "contract_admission_ref": (
                    OPERATION_ADMISSION.relative_to(ROOT).as_posix()
                    + f"#/operations/{definition['admission_index']}"
                ),
                "contract_admission_hash": admission["content_hash"],
                "trust_policy_id": definition["trust_policy_id"],
            }
        )
    skills.sort(key=lambda item: item["capability_id"])
    result = deepcopy(previous)
    result.update(
        {
            "release_id": RELEASE_ID,
            "release_version": RELEASE_VERSION,
            "admitted_at": ADMITTED_AT,
            "package": {
                "path": PACKAGE.relative_to(ROOT).as_posix(),
                "file_sha256": "sha256:" + hashlib.sha256(package_data).hexdigest(),
                "package_hash": package_hash,
                "signature_algorithm": "Ed25519",
                "signing_key_id": KEY_ID,
                "public_key_ref": PUBLIC_KEY.relative_to(ROOT).as_posix(),
                "public_key_sha256": "sha256:"
                + hashlib.sha256(_json_bytes(key_document)).hexdigest(),
                "signature_status": "VERIFIED",
            },
            "tool_catalog": {
                "path": TOOL_CATALOG.relative_to(ROOT).as_posix(),
                "sha256": "sha256:"
                + hashlib.sha256(_json_bytes(catalog_document)).hexdigest(),
            },
            "skills": skills,
            "product_capability_registry": {
                "path": REGISTRY.relative_to(ROOT).as_posix(),
                "file_sha256": "sha256:"
                + hashlib.sha256(_json_bytes(registry)).hexdigest(),
                "registry_id": registry["registry_id"],
                "registry_version": registry["registry_version"],
                "registry_hash": registry["registry_hash"],
            },
        }
    )
    result["activation_boundary"]["remote_provider_required"] = False
    result.pop("content_hash", None)
    result["content_hash"] = semantic_sha256_hash_ref(result)
    return result


def _existing_nso_bytes() -> tuple[bytes, ...]:
    with zipfile.ZipFile(BASE_PACKAGE) as archive:
        names = sorted(
            name
            for name in archive.namelist()
            if name.startswith("skills/") and name.endswith(".nso")
        )
        return tuple(archive.read(name) for name in names)


def _sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"{path} must contain a JSON object")
    return value


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
