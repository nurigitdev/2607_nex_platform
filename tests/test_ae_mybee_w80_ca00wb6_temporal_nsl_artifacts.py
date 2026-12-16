from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from nsl.adapters.ed25519 import Ed25519TrustStore
from nsl.nsp_verification import NspVerificationPolicy, NspVerifier
from nsl.security import RuntimeEnvironment

ROOT = Path(__file__).resolve().parents[1]
ADMISSION = ROOT / (
    "deployment/locks/"
    "ae-mybee-w80-ca00wb-temporal-read-artifact-admission.v1.json"
)
BUILDER = ROOT / "scripts/quality/build_mybee_w80_ca00wb_temporal_read_artifacts.py"
FROZEN = ROOT / (
    "domains/mybee/config/project_history/"
    "w80_ca00wb_temporal_query_contract.v1.json"
)

EXPECTED = {
    "PROJECT.PROJECT.LIST": ("2.0.0", "D12_PROJECT"),
    "PROJECT.PROJECT.GET": ("2.0.0", "D12_PROJECT"),
    "FINANCE.PROJECT_PNL.LIST": ("1.0.0", "D04_ACCOUNTING"),
    "FINANCE.PROJECT_PNL.GET": ("2.0.0", "D04_ACCOUNTING"),
}


def _json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def _sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def test_temporal_read_artifact_admission_is_signed_but_not_active() -> None:
    admission = _json(ADMISSION)
    assert admission["state"] == "SIGNED_ARTIFACT_ADMITTED_NOT_ACTIVE"
    assert admission["runtime_selectable"] is False
    assert admission["activation_boundary"] == {
        "owner": "W80-CA00W-B.7",
        "registry_changed": False,
        "activation_lock_changed": False,
        "compose_changed": False,
    }
    unsigned = {key: value for key, value in admission.items() if key != "content_hash"}
    assert admission["content_hash"] == semantic_sha256_hash_ref(unsigned)

    operations = {
        item["canonical_operation_id"]: item for item in admission["operations"]
    }
    assert set(operations) == set(EXPECTED)
    for operation_id, (version, domain) in EXPECTED.items():
        item = operations[operation_id]
        assert item["skill_version"] == version
        assert item["domain_code"] == domain
        assert item["operation_semantics"] == "READ"
        assert item["side_effect_free"] is True
        assert item["semantic_hash"].startswith("sha256:")
        assert item["artifact_hash"].startswith("sha256:")
        assert _sha256(ROOT / item["source"]["path"]) == item["source"]["sha256"]
        for contract in ("request_schema", "response_schema"):
            assert _sha256(ROOT / item[contract]["path"]) == item[contract]["sha256"]


def test_d04_and_d12_manifests_partition_the_signed_operation_set() -> None:
    admission = _json(ADMISSION)
    expected = {
        "domains/mybee/skills/d04_accounting/temporal_read_manifest.v2.json": {
            "FINANCE.PROJECT_PNL.LIST",
            "FINANCE.PROJECT_PNL.GET",
        },
        "domains/mybee/skills/d12_project/temporal_read_manifest.v2.json": {
            "PROJECT.PROJECT.LIST",
            "PROJECT.PROJECT.GET",
        },
    }
    for relative, operation_ids in expected.items():
        manifest = _json(ROOT / relative)
        supplied = manifest["content_hash"]
        unsigned = {
            key: value for key, value in manifest.items() if key != "content_hash"
        }
        assert supplied == semantic_sha256_hash_ref(unsigned)
        assert manifest["artifact_admission"]["content_hash"] == admission[
            "content_hash"
        ]
        assert manifest["package"]["package_hash"] == admission["package"][
            "package_hash"
        ]
        assert {
            item["canonical_operation_id"] for item in manifest["operations"]
        } == operation_ids
        assert manifest["runtime_selectable"] is False


def test_project_sources_preserve_authoritative_v1_provenance() -> None:
    admission = _json(ADMISSION)
    frozen = _json(FROZEN)
    frozen_by_id = {
        item["operation_id"]: item
        for item in frozen["project_read_source_provenance"]["skills"]
    }
    for operation in admission["operations"][:2]:
        provenance = operation["source"]["derived_from"]
        expected = frozen_by_id[operation["canonical_operation_id"]]
        assert provenance["repository"] == "nurigitdev/2608_nsl"
        assert provenance["path"] == expected["source_path"]
        assert provenance["source_sha256"] == expected["source_sha256"]


def test_signed_package_verifies_and_contains_all_temporal_skills() -> None:
    admission = _json(ADMISSION)
    package = admission["package"]
    key = _json(ROOT / package["public_key_ref"])
    public_key = base64.urlsafe_b64decode(
        key["public_key_base64"] + "=" * (-len(key["public_key_base64"]) % 4)
    )
    verified = NspVerifier(
        policy=NspVerificationPolicy(RuntimeEnvironment.PRODUCTION),
        signature_verifier=Ed25519TrustStore({key["key_id"]: public_key}),
    ).verify((ROOT / package["path"]).read_bytes())
    assert verified.package_hash == package["package_hash"]
    identities = {
        (item.skill.skill_id, item.skill.skill_version, item.skill.semantic_hash)
        for item in verified.skills
    }
    for operation in admission["operations"]:
        assert (
            operation["skill_id"],
            operation["skill_version"],
            operation["semantic_hash"],
        ) in identities


def test_signed_package_tamper_is_rejected() -> None:
    admission = _json(ADMISSION)
    package = admission["package"]
    key = _json(ROOT / package["public_key_ref"])
    public_key = base64.urlsafe_b64decode(
        key["public_key_base64"] + "=" * (-len(key["public_key_base64"]) % 4)
    )
    verifier = NspVerifier(
        policy=NspVerificationPolicy(RuntimeEnvironment.PRODUCTION),
        signature_verifier=Ed25519TrustStore({key["key_id"]: public_key}),
    )
    tampered = bytearray((ROOT / package["path"]).read_bytes())
    tampered[len(tampered) // 2] ^= 1
    with pytest.raises((ValueError, OSError)):
        verifier.verify(bytes(tampered))


def test_project_and_pnl_temporal_openapi_contracts_are_canonical() -> None:
    spec = yaml.safe_load((ROOT / "contracts/openapi/nex-eos.openapi.yaml").read_text())
    expected_paths = {
        "/internal/v2/projects:temporal-list": "PROJECT.PROJECT.LIST.TEMPORAL",
        "/internal/v2/projects:temporal-get": "PROJECT.PROJECT.GET.TEMPORAL",
        "/internal/v2/finance/project-pnl:temporal-list": (
            "FINANCE.PROJECT_PNL.LIST.TEMPORAL"
        ),
        "/internal/v2/finance/project-pnl:temporal-get": (
            "FINANCE.PROJECT_PNL.GET.TEMPORAL"
        ),
    }
    for path, operation_id in expected_paths.items():
        operation = spec["paths"][path]["post"]
        assert operation["operationId"] == operation_id
        assert operation["x-nex-side-effect-free"] is True


def test_artifact_builder_reproduces_source_and_package_admission() -> None:
    result = subprocess.run(
        [sys.executable, str(BUILDER)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "mybee_w80_ca00wb_temporal_read_artifacts=pass" in result.stdout


def test_existing_project_pnl_get_v1_remains_immutable() -> None:
    source = ROOT / "domains/mybee/skills/d04_accounting/project_pnl_get.v1.ns"
    active_lock = _json(
        ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v8.json"
    )
    existing = next(
        item
        for item in active_lock["skills"]
        if item["capability_id"] == "FINANCE.PROJECT_PNL.GET"
    )
    assert existing["skill_version"] == "1.0.0"
    assert existing["source_sha256"] == _sha256(source)
    assert _json(ADMISSION)["runtime_selectable"] is False
