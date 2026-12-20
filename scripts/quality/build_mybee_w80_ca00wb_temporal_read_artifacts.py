#!/usr/bin/env python3
"""Build or verify the W80-CA00W-B temporal READ signed artifact set."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
import zipfile
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

from nsl.adapters.ed25519 import Ed25519PackageSigner, Ed25519TrustStore
from nsl.cli_config import load_tool_catalog_document
from nsl.compiler import NslCompiler
from nsl.nsp import NspBuilder
from nsl.nsp_verification import NspVerificationPolicy, NspVerifier
from nsl.security import RuntimeEnvironment

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/_shared"))

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

BASE_PACKAGE = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12-governed-write.v8.nsp"
)
BASE_CATALOG = ROOT / "domains/mybee/skills/m1_checkpoint/tool_catalog.v6.json"
PACKAGE = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-w80-ca00wb-temporal-reads.v9.nsp"
)
PUBLIC_KEY = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v9.json"
)
TOOL_CATALOG = ROOT / "domains/mybee/skills/m1_checkpoint/tool_catalog.v7.json"
ADMISSION = ROOT / (
    "deployment/locks/ae-mybee-w80-ca00wb-temporal-read-artifact-admission.v1.json"
)
D04_MANIFEST = ROOT / (
    "domains/mybee/skills/d04_accounting/temporal_read_manifest.v2.json"
)
D12_MANIFEST = ROOT / (
    "domains/mybee/skills/d12_project/temporal_read_manifest.v2.json"
)
WHEEL_LOCK = ROOT / "deployment/locks/nsl-v0.2.1-wheel.json"
OPENAPI = ROOT / "contracts/openapi/nex-eos.openapi.yaml"

KEY_ID = "release:nex-mybee-w80-ca00wb-temporal-reads-2026-12-v9"
ARTIFACT_SET_ID = "nex-mybee-w80-ca00wb-temporal-read-artifacts-v1"
ARTIFACT_SCHEMA = "nex.mybee.temporal-read-artifact-admission.v1"
ARTIFACT_SET_VERSION = 1
ADMITTED_AT = "2026-12-16T00:00:00Z"
ACTIVATION_OWNER = "W80-CA00W-B.7"
PACK_MANIFEST_SCHEMA = "nex.mybee.temporal-read-pack-manifest.v1"
PACK_VERSION = "2.0.0"
PACK_RELEASE_STATE = "SIGNED_ARTIFACT_ADMITTED_NOT_ACTIVE"
PACK_RUNTIME_SELECTABLE = False
STATUS_LABEL = "mybee_w80_ca00wb_temporal_read_artifacts"
OPENAPI_HASH_STRICT = False

DEFINITIONS = (
    {
        "domain_code": "D12_PROJECT",
        "skill_id": "PROJECT.PROJECT.LIST",
        "skill_version": "2.0.0",
        "capability_id": "PROJECT.PROJECT.LIST",
        "tool_version": "2.0.0",
        "provider_operation_id": "PROJECT.PROJECT.LIST.TEMPORAL",
        "source": "domains/mybee/skills/d12_project/project_project_list.v2.ns",
        "oa_action": "project:project:read",
        "inputs": (
            ("tenant_id", "String"),
            ("requester_subject_id", "String"),
            ("temporal_selector_json", "String"),
            ("limit", "Int"),
            ("cursor", "String"),
        ),
        "output_name": "TemporalProjectListResult",
        "output_field": "project_list_result_json",
        "request_schema": (
            "contracts/schemas/service/nex_eos/"
            "project_temporal_list_request.v2.schema.json"
        ),
        "response_schema": (
            "contracts/schemas/service/nex_eos/project_temporal_response.v2.schema.json"
        ),
        "openapi_ref": "#/paths/~1internal~1v2~1projects:temporal-list/post",
        "provenance": {
            "repository": "nurigitdev/2608_nsl",
            "revision": "f5d899bb611ee2cd65ce9f6544ed6e51b450b7d4",
            "path": "examples/project_operations/project_project_list.ns",
            "source_sha256": (
                "sha256:49b1318f3bdc83d0ff632858dcc529ba891654159e2954795801c61ef2908121"
            ),
        },
    },
    {
        "domain_code": "D12_PROJECT",
        "skill_id": "PROJECT.PROJECT.GET",
        "skill_version": "2.0.0",
        "capability_id": "PROJECT.PROJECT.GET",
        "tool_version": "2.0.0",
        "provider_operation_id": "PROJECT.PROJECT.GET.TEMPORAL",
        "source": "domains/mybee/skills/d12_project/project_project_get.v2.ns",
        "oa_action": "project:project:read",
        "inputs": (
            ("tenant_id", "String"),
            ("requester_subject_id", "String"),
            ("project_code", "ProjectCode"),
            ("temporal_selector_json", "String"),
        ),
        "output_name": "TemporalProjectGetResult",
        "output_field": "project_get_result_json",
        "request_schema": (
            "contracts/schemas/service/nex_eos/"
            "project_temporal_get_request.v2.schema.json"
        ),
        "response_schema": (
            "contracts/schemas/service/nex_eos/project_temporal_response.v2.schema.json"
        ),
        "openapi_ref": "#/paths/~1internal~1v2~1projects:temporal-get/post",
        "provenance": {
            "repository": "nurigitdev/2608_nsl",
            "revision": "f5d899bb611ee2cd65ce9f6544ed6e51b450b7d4",
            "path": "examples/project_operations/project_project_get.ns",
            "source_sha256": (
                "sha256:698d67806bfc275f5090bb124c26a687f0f5748e700e15673c135fb981c16ba4"
            ),
        },
    },
    {
        "domain_code": "D04_ACCOUNTING",
        "skill_id": "FINANCE.PROJECT_PNL.LIST",
        "skill_version": "1.0.0",
        "capability_id": "FINANCE.PROJECT_PNL.LIST",
        "tool_version": "1.0.0",
        "provider_operation_id": "FINANCE.PROJECT_PNL.LIST.TEMPORAL",
        "source": "domains/mybee/skills/d04_accounting/project_pnl_list.v1.ns",
        "oa_action": "project:pnl:read",
        "inputs": (
            ("tenant_id", "String"),
            ("company_id", "String"),
            ("requester_subject_id", "String"),
            ("temporal_selector_json", "String"),
            ("limit", "Int"),
            ("cursor", "String"),
        ),
        "output_name": "TemporalProjectPnlListResult",
        "output_field": "project_pnl_list_result_json",
        "request_schema": (
            "contracts/schemas/service/nex_eos/"
            "project_pnl_temporal_list_request.v1.schema.json"
        ),
        "response_schema": (
            "contracts/schemas/service/nex_eos/"
            "project_pnl_temporal_response.v1.schema.json"
        ),
        "openapi_ref": (
            "#/paths/~1internal~1v2~1finance~1project-pnl:temporal-list/post"
        ),
        "provenance": None,
    },
    {
        "domain_code": "D04_ACCOUNTING",
        "skill_id": "FINANCE.PROJECT_PNL.GET",
        "skill_version": "2.0.0",
        "capability_id": "FINANCE.PROJECT_PNL.GET",
        "tool_version": "2.0.0",
        "provider_operation_id": "FINANCE.PROJECT_PNL.GET.TEMPORAL",
        "source": "domains/mybee/skills/d04_accounting/project_pnl_get.v2.ns",
        "oa_action": "project:pnl:read",
        "inputs": (
            ("tenant_id", "String"),
            ("company_id", "String"),
            ("requester_subject_id", "String"),
            ("project_code", "ProjectCode"),
            ("temporal_selector_json", "String"),
            ("projection_version", "String"),
        ),
        "output_name": "TemporalProjectPnlGetResult",
        "output_field": "project_pnl_get_result_json",
        "request_schema": (
            "contracts/schemas/service/nex_eos/"
            "project_pnl_temporal_get_request.v2.schema.json"
        ),
        "response_schema": (
            "contracts/schemas/service/nex_eos/"
            "project_pnl_temporal_response.v1.schema.json"
        ),
        "openapi_ref": (
            "#/paths/~1internal~1v2~1finance~1project-pnl:temporal-get/post"
        ),
        "provenance": {
            "repository": "nurigitdev/2607_nex_platform",
            "revision": "5b37a087",
            "path": "domains/mybee/skills/d04_accounting/project_pnl_get.v1.ns",
            "source_sha256": None,
        },
    },
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    _require_admission_not_in_future(ADMITTED_AT)

    catalog_document = _tool_catalog()
    compiled = _compile(catalog_document)
    if args.write:
        _write_artifacts(catalog_document, compiled)
    errors = _verify(catalog_document, compiled)
    if errors:
        print(STATUS_LABEL + "=drift " + ",".join(errors))
        return 1
    admission = _json(ADMISSION)
    print(
        STATUS_LABEL + "=pass "
        f"mode={'write' if args.write else 'check'} "
        f"skills={len(compiled)} package_hash={admission['package']['package_hash']} "
        f"content_hash={admission['content_hash']}"
    )
    return 0


def _require_admission_not_in_future(value: str) -> None:
    admitted_at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if admitted_at > datetime.now(UTC):
        raise ValueError("Artifact admission timestamp must not be in the future.")


def _tool_catalog() -> dict:
    catalog = deepcopy(_json(BASE_CATALOG))
    primitive = {
        "String": {"kind": "primitive", "name": "String"},
        "Int": {"kind": "primitive", "name": "Int"},
        "ProjectCode": {"kind": "domain", "name": "ProjectCode"},
    }
    for definition in DEFINITIONS:
        contract = {
            "tool_id": definition["capability_id"],
            "version": definition["tool_version"],
            "capability": "READ",
            "inputs": [
                {"name": name, "type": primitive[type_name]}
                for name, type_name in definition["inputs"]
            ],
            "output": {
                "kind": "record",
                "name": definition["output_name"],
                "fields": [
                    {
                        "name": definition["output_field"],
                        "type": primitive["String"],
                    },
                    {"name": "result_hash", "type": primitive["String"]},
                ],
            },
            "required_scope": definition["oa_action"],
            "risk_level": "R2",
            "output_classification": "CONFIDENTIAL",
        }
        catalog["tools"] = [
            item
            for item in catalog["tools"]
            if not (
                item.get("tool_id") == contract["tool_id"]
                and item.get("version") == contract["version"]
            )
        ]
        catalog["tools"].append(contract)
    catalog["tools"].sort(key=lambda item: (item["tool_id"], item["version"]))
    return catalog


def _compile(catalog_document: dict) -> list[tuple[dict, object]]:
    catalog = load_tool_catalog_document(catalog_document)
    result = []
    for definition in DEFINITIONS:
        source = (ROOT / definition["source"]).read_text(encoding="utf-8")
        compilation = NslCompiler(catalog).compile(source)
        if compilation.nso_bytes is None:
            raise SystemExit(f"{definition['skill_id']} did not compile")
        if (
            compilation.skill.skill_id != definition["skill_id"]
            or compilation.skill.skill_version != definition["skill_version"]
        ):
            raise SystemExit(f"{definition['skill_id']} compiled identity drifted")
        result.append((definition, compilation))
    return result


def _write_artifacts(
    catalog_document: dict, compiled: list[tuple[dict, object]]
) -> None:
    signer = Ed25519PackageSigner(KEY_ID, os.urandom(32))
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
    PACKAGE.write_bytes(package.data)
    PUBLIC_KEY.write_bytes(_json_bytes(key_document))
    TOOL_CATALOG.write_bytes(_json_bytes(catalog_document))
    admission = _admission(
        compiled,
        package_data=package.data,
        package_hash=package.package_hash,
        key_document=key_document,
        catalog_document=catalog_document,
    )
    ADMISSION.write_bytes(_json_bytes(admission))
    for path, domain_code, pack_id in (
        (D04_MANIFEST, "D04_ACCOUNTING", "MYBEE.D04.ACCOUNTING"),
        (D12_MANIFEST, "D12_PROJECT", "MYBEE.D12.PROJECT"),
    ):
        path.write_bytes(
            _json_bytes(
                _pack_manifest(
                    admission,
                    domain_code=domain_code,
                    pack_id=pack_id,
                )
            )
        )


def _admission(
    compiled: list[tuple[dict, object]],
    *,
    package_data: bytes,
    package_hash: str,
    key_document: dict,
    catalog_document: dict,
) -> dict:
    operations = []
    for definition, compilation in compiled:
        source = ROOT / definition["source"]
        provenance = deepcopy(definition["provenance"])
        if provenance and provenance["source_sha256"] is None:
            provenance["source_sha256"] = _sha256(ROOT / provenance["path"])
        operations.append(
            {
                "domain_code": definition["domain_code"],
                "canonical_operation_id": definition["capability_id"],
                "provider_operation_id": definition["provider_operation_id"],
                "skill_id": definition["skill_id"],
                "skill_version": definition["skill_version"],
                "tool_version": definition["tool_version"],
                "semantic_hash": compilation.semantic_hash,
                "artifact_hash": "sha256:"
                + hashlib.sha256(compilation.nso_bytes).hexdigest(),
                "source": {
                    "path": definition["source"],
                    "sha256": _sha256(source),
                    "derived_from": provenance,
                },
                "oa_action": definition["oa_action"],
                "openapi_operation_ref": definition["openapi_ref"],
                "request_schema": _file_ref(definition["request_schema"]),
                "response_schema": _file_ref(definition["response_schema"]),
                "operation_semantics": "READ",
                "side_effect_free": True,
            }
        )
    result = {
        "schema_version": ARTIFACT_SCHEMA,
        "artifact_set_id": ARTIFACT_SET_ID,
        "artifact_set_version": ARTIFACT_SET_VERSION,
        "state": "SIGNED_ARTIFACT_ADMITTED_NOT_ACTIVE",
        "runtime_selectable": False,
        "admitted_at": ADMITTED_AT,
        "nsl_runtime": {
            "package_version": "0.2.1",
            "wheel_lock_ref": WHEEL_LOCK.relative_to(ROOT).as_posix(),
            "wheel_lock_sha256": _sha256(WHEEL_LOCK),
        },
        "openapi": _file_ref(OPENAPI.relative_to(ROOT).as_posix()),
        "tool_catalog": {
            "path": TOOL_CATALOG.relative_to(ROOT).as_posix(),
            "sha256": "sha256:"
            + hashlib.sha256(_json_bytes(catalog_document)).hexdigest(),
        },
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
        "operations": operations,
        "activation_boundary": {
            "owner": ACTIVATION_OWNER,
            "registry_changed": False,
            "activation_lock_changed": False,
            "compose_changed": False,
        },
    }
    result["content_hash"] = semantic_sha256_hash_ref(result)
    return result


def _pack_manifest(admission: dict, *, domain_code: str, pack_id: str) -> dict:
    result = {
        "schema_version": PACK_MANIFEST_SCHEMA,
        "pack_id": pack_id,
        "pack_version": PACK_VERSION,
        "domain_code": domain_code,
        "release_state": PACK_RELEASE_STATE,
        "runtime_selectable": PACK_RUNTIME_SELECTABLE,
        "artifact_admission": {
            "path": ADMISSION.relative_to(ROOT).as_posix(),
            "content_hash": admission["content_hash"],
        },
        "package": {
            "path": admission["package"]["path"],
            "file_sha256": admission["package"]["file_sha256"],
            "package_hash": admission["package"]["package_hash"],
            "signature_status": admission["package"]["signature_status"],
        },
        "operations": [
            {
                "canonical_operation_id": item["canonical_operation_id"],
                "skill_id": item["skill_id"],
                "skill_version": item["skill_version"],
                "semantic_hash": item["semantic_hash"],
                "artifact_hash": item["artifact_hash"],
                "source_sha256": item["source"]["sha256"],
            }
            for item in admission["operations"]
            if item["domain_code"] == domain_code
        ],
        "activation_owner": ACTIVATION_OWNER,
    }
    result["content_hash"] = semantic_sha256_hash_ref(result)
    return result


def _verify(catalog_document: dict, compiled: list[tuple[dict, object]]) -> list[str]:
    errors = []
    if not TOOL_CATALOG.is_file() or TOOL_CATALOG.read_bytes() != _json_bytes(
        catalog_document
    ):
        errors.append("tool_catalog")
    for path in (PACKAGE, PUBLIC_KEY, ADMISSION, D04_MANIFEST, D12_MANIFEST):
        if not path.is_file():
            errors.append(path.name)
    if errors:
        return errors
    admission = _json(ADMISSION)
    supplied_hash = admission.get("content_hash")
    unsigned = {k: v for k, v in admission.items() if k != "content_hash"}
    if supplied_hash != semantic_sha256_hash_ref(unsigned):
        errors.append("admission_content_hash")
    if admission.get("runtime_selectable") is not False:
        errors.append("runtime_selectable")
    if OPENAPI_HASH_STRICT and admission.get("openapi") != _file_ref(
        OPENAPI.relative_to(ROOT).as_posix()
    ):
        errors.append("openapi")
    by_identity = {
        (item["skill_id"], item["skill_version"]): item
        for item in admission.get("operations", ())
    }
    for definition, compilation in compiled:
        admitted = by_identity.get(
            (definition["skill_id"], definition["skill_version"])
        )
        if not admitted:
            errors.append("missing:" + definition["skill_id"])
            continue
        expected = {
            "semantic_hash": compilation.semantic_hash,
            "artifact_hash": "sha256:"
            + hashlib.sha256(compilation.nso_bytes).hexdigest(),
        }
        for field, value in expected.items():
            if admitted.get(field) != value:
                errors.append(f"{definition['skill_id']}:{field}")
        if admitted.get("source", {}).get("sha256") != _sha256(
            ROOT / definition["source"]
        ):
            errors.append(f"{definition['skill_id']}:source")
        for field in ("request_schema", "response_schema"):
            if admitted.get(field) != _file_ref(definition[field]):
                errors.append(f"{definition['skill_id']}:{field}")
    for path, domain_code, pack_id in (
        (D04_MANIFEST, "D04_ACCOUNTING", "MYBEE.D04.ACCOUNTING"),
        (D12_MANIFEST, "D12_PROJECT", "MYBEE.D12.PROJECT"),
    ):
        if path.read_bytes() != _json_bytes(
            _pack_manifest(admission, domain_code=domain_code, pack_id=pack_id)
        ):
            errors.append(path.name)
    errors.extend(_verify_package(admission, compiled))
    return sorted(set(errors))


def _verify_package(admission: dict, compiled: list[tuple[dict, object]]) -> list[str]:
    package = admission["package"]
    key = _json(ROOT / package["public_key_ref"])
    public_key = base64.urlsafe_b64decode(
        key["public_key_base64"] + "=" * (-len(key["public_key_base64"]) % 4)
    )
    try:
        verified = NspVerifier(
            policy=NspVerificationPolicy(RuntimeEnvironment.PRODUCTION),
            signature_verifier=Ed25519TrustStore({key["key_id"]: public_key}),
        ).verify(PACKAGE.read_bytes())
    except (OSError, ValueError):
        return ["package_signature"]
    errors = []
    if _sha256(PACKAGE) != package.get("file_sha256"):
        errors.append("package_file_sha256")
    if verified.package_hash != package.get("package_hash"):
        errors.append("package_hash")
    verified_skills = {
        (item.skill.skill_id, item.skill.skill_version): item
        for item in verified.skills
    }
    for definition, compilation in compiled:
        item = verified_skills.get(
            (definition["skill_id"], definition["skill_version"])
        )
        if item is None or item.skill.semantic_hash != compilation.semantic_hash:
            errors.append("package_skill:" + definition["skill_id"])
    return errors


def _existing_nso_bytes() -> tuple[bytes, ...]:
    with zipfile.ZipFile(BASE_PACKAGE) as archive:
        names = sorted(
            name
            for name in archive.namelist()
            if name.startswith("skills/") and name.endswith(".nso")
        )
        return tuple(archive.read(name) for name in names)


def _file_ref(value: str) -> dict:
    path = ROOT / value
    return {"path": value, "sha256": _sha256(path)}


def _sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"{path} must contain an object")
    return value


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
