#!/usr/bin/env python3
"""Build the immutable M1 v5 package with the Project P&L reconcile skill."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import zipfile
from pathlib import Path

from nsl.adapters.ed25519 import Ed25519PackageSigner
from nsl.compiler import NslCompiler
from nsl.nsp import NspBuilder
from nsl.tools import (
    DataClassification,
    RiskLevel,
    ToolContract,
    ToolContractCatalog,
    TypeRef,
)

ROOT = Path(__file__).resolve().parents[2]
BASE_PACKAGE = ROOT / (
    "domains/mybee/skills/m1_checkpoint/"
    "mybee-m1-d04-d12-allocation.v4.nsp"
)
SOURCE = ROOT / "domains/mybee/skills/d04_accounting/project_pnl_reconcile.v1.ns"
OUTPUT = ROOT / (
    "domains/mybee/skills/m1_checkpoint/"
    "mybee-m1-d04-d12-allocation-pnl.v5.nsp"
)
PUBLIC_KEY = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v5.json"
)
KEY_ID = "release:nex-mybee-m1-checkpoint-2026-12-v5"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-key-file", required=True, type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    private_key = args.private_key_file.read_bytes()
    if len(private_key) != 32:
        raise SystemExit("private key file must contain exactly 32 raw bytes")
    compilation = NslCompiler(_catalog()).compile(SOURCE.read_text(encoding="utf-8"))
    if compilation.nso_bytes is None:
        raise SystemExit("Project P&L NSL source did not compile")
    existing = _existing_nso_bytes()
    signer = Ed25519PackageSigner(KEY_ID, private_key)
    package = NspBuilder().build((*existing, compilation.nso_bytes), signer=signer)
    key_document = {
        "schema_version": "nex.mybee.nsp-trust-key.v1",
        "algorithm": "Ed25519",
        "key_id": KEY_ID,
        "public_key_base64": base64.urlsafe_b64encode(
            signer.public_key_bytes
        ).decode("ascii").rstrip("="),
        "usage": "VERIFY_ONLY",
        "private_key_persisted": False,
    }
    evidence = {
        "package_path": OUTPUT.relative_to(ROOT).as_posix(),
        "file_sha256": "sha256:" + hashlib.sha256(package.data).hexdigest(),
        "package_hash": package.package_hash,
        "signing_key_id": KEY_ID,
        "public_key_path": PUBLIC_KEY.relative_to(ROOT).as_posix(),
        "public_key_sha256": "sha256:"
        + hashlib.sha256(_json_bytes(key_document)).hexdigest(),
        "source_sha256": "sha256:" + hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "skill_id": compilation.skill.skill_id,
        "skill_version": compilation.skill.skill_version,
        "skill_semantic_hash": compilation.semantic_hash,
        "skill_artifact_hash": "sha256:"
        + hashlib.sha256(compilation.nso_bytes).hexdigest(),
    }
    if args.write:
        OUTPUT.write_bytes(package.data)
        PUBLIC_KEY.write_bytes(_json_bytes(key_document))
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    return 0


def _existing_nso_bytes() -> tuple[bytes, ...]:
    with zipfile.ZipFile(BASE_PACKAGE) as archive:
        names = sorted(
            name
            for name in archive.namelist()
            if name.startswith("skills/") and name.endswith(".nso")
        )
        return tuple(archive.read(name) for name in names)


def _catalog() -> ToolContractCatalog:
    string = TypeRef(kind="primitive", name="String")
    integer = TypeRef(kind="primitive", name="Int")
    output = TypeRef(
        kind="record",
        name="ProjectPnlReconcileResult",
        fields=(("project_pnl_result_json", string), ("result_hash", string)),
    )
    return ToolContractCatalog(
        (
            ToolContract(
                "FINANCE.PROJECT_PNL.RECONCILE",
                "1.0.0",
                "READ",
                (
                    ("tenant_id", string),
                    ("requester_subject_id", string),
                    ("project_code", string),
                    ("fiscal_year", integer),
                    ("period_no", integer),
                ),
                output,
                "finance:report:read",
                DataClassification.CONFIDENTIAL,
                risk_level=RiskLevel.R2,
            ),
        )
    )


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
