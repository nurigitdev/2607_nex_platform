#!/usr/bin/env python3
"""Re-admit unchanged signed READ artifacts against the HR-extended owner API."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import yaml
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "services/_shared")]
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

PREVIOUS = Path(
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v1.json"
)
ADMISSION = Path(
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v2.json"
)
BASELINE = Path(
    "contracts/admissions/nex_eos/w80_hr_owner_read_equivalence_baseline.v1.json"
)
SOURCE_REVISION = "52b253c5130dde663caad3367e295d8d5f7d6dcd"
DECIDED_AT = "2026-12-24T00:00:00Z"
METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _hash(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _seal(value):
    result = {key: item for key, item in value.items() if key != "content_hash"}
    return {**result, "content_hash": semantic_sha256_hash_ref(result)}


def operation_projection(spec, reference):
    resolver = Registry().resolver_with_root(
        Resource.from_contents(spec, default_specification=DRAFT202012)
    )
    operation = resolver.lookup(reference).contents
    path_item = resolver.lookup(reference.rsplit("/", 1)[0]).contents
    references = {}

    def visit(value):
        if isinstance(value, dict):
            ref = value.get("$ref")
            if ref is not None:
                if not isinstance(ref, str) or not ref.startswith("#/"):
                    raise ValueError(
                        "READ equivalence requires local OpenAPI references"
                    )
                if ref not in references:
                    resolved = resolver.lookup(ref).contents
                    references[ref] = deepcopy(resolved)
                    visit(resolved)
            for item in value.values():
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    security = operation.get("security", spec.get("security", []))
    schemes = {
        name: spec["components"]["securitySchemes"][name]
        for item in security
        for name in item
    }
    context = {key: value for key, value in path_item.items() if key not in METHODS}
    visit(
        {"operation": operation, "path_context": context, "security_schemes": schemes}
    )
    return {
        "operation": operation,
        "path_context": context,
        "security": security,
        "security_schemes": schemes,
        "servers": operation.get(
            "servers", path_item.get("servers", spec.get("servers", []))
        ),
        "references": dict(sorted(references.items())),
    }


def freeze_baseline(
    root=ROOT,
    *,
    previous_path=PREVIOUS,
    baseline_path=BASELINE,
    source_revision=SOURCE_REVISION,
):
    previous = _json(root / previous_path)
    raw = subprocess.check_output(
        ["git", "show", f"{source_revision}:{previous['openapi']['path']}"], cwd=root
    )
    if _hash(raw) != previous["openapi"]["sha256"]:
        raise ValueError("Historical source does not match the immutable admission")
    spec = yaml.safe_load(raw)
    value = _seal(
        {
            "schema_version": "nex.mybee.read-operation-equivalence-baseline.v1",
            "source_revision": source_revision,
            "openapi": previous["openapi"],
            "previous_admission_hash": previous["content_hash"],
            "operations": [
                {
                    "canonical_operation_id": item["canonical_operation_id"],
                    "openapi_operation_ref": item["openapi_operation_ref"],
                    "contract": operation_projection(
                        spec, item["openapi_operation_ref"]
                    ),
                }
                for item in previous["operations"]
            ],
        }
    )
    _write_once(root / baseline_path, value)


def build_admission(
    root=ROOT,
    *,
    previous_path=PREVIOUS,
    baseline_path=BASELINE,
    artifact_set_id="nex-mybee-w80-ca00za9cc-organization-read-artifacts-v2",
    artifact_set_version=2,
    decided_at=DECIDED_AT,
    activation_owner="W80-CA00Z-A.9C-C",
):
    previous = _json(root / previous_path)
    baseline = _json(root / baseline_path)
    if _seal(previous) != previous or _seal(baseline) != baseline:
        raise ValueError("Immutable admission or equivalence baseline hash differs")
    if (
        baseline["openapi"] != previous["openapi"]
        or baseline["previous_admission_hash"] != previous["content_hash"]
    ):
        raise ValueError("Historical baseline is not bound to the previous admission")
    spec_path = root / previous["openapi"]["path"]
    current = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    expected = [
        {
            "canonical_operation_id": item["canonical_operation_id"],
            "openapi_operation_ref": item["openapi_operation_ref"],
            "contract": operation_projection(current, item["openapi_operation_ref"]),
        }
        for item in previous["operations"]
    ]
    if expected != baseline["operations"]:
        raise ValueError(
            "READ operation, transitive schema or security contract changed"
        )
    for item in previous["operations"]:
        for field in ("source", "request_schema", "response_schema"):
            ref = item[field]
            if _hash((root / ref["path"]).read_bytes()) != ref["sha256"]:
                raise ValueError("Admitted source/schema bytes changed")
    value = deepcopy(previous)
    value.update(
        {
            "artifact_set_id": artifact_set_id,
            "artifact_set_version": artifact_set_version,
            "admitted_at": decided_at,
            "openapi": {
                "path": previous["openapi"]["path"],
                "sha256": _hash(spec_path.read_bytes()),
            },
            "supersedes": {
                "path": previous_path.as_posix(),
                "content_hash": previous["content_hash"],
            },
            "equivalence_baseline": {
                "path": baseline_path.as_posix(),
                "sha256": _hash((root / baseline_path).read_bytes()),
                "content_hash": baseline["content_hash"],
            },
            "activation_boundary": {
                "owner": activation_owner,
                "registry_changed": False,
                "activation_lock_changed": False,
                "compose_changed": False,
            },
        }
    )
    return _seal(value)


def _write_once(path, value):
    data = _bytes(value)
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Refusing to rewrite immutable artifact: {path.name}")
    else:
        path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze-baseline", action="store_true")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.freeze_baseline:
        freeze_baseline()
    value = build_admission()
    from scripts.quality import (
        build_mybee_w80_ca00yb7_organization_read_artifacts as previous_builder,
    )

    base = previous_builder.base
    base.ADMISSION = ROOT / ADMISSION
    base.D04_MANIFEST = (
        ROOT / "domains/mybee/skills/d04_accounting/organization_read_manifest.v4.json"
    )
    base.D12_MANIFEST = (
        ROOT / "domains/mybee/skills/d12_project/organization_read_manifest.v4.json"
    )
    base.PACK_VERSION = "3.0.1"
    base.ACTIVATION_OWNER = "W80-CA00Z-A.9C-C"
    if not base.OPENAPI_HASH_STRICT:
        raise ValueError("Strict OpenAPI admission is required")
    documents = {base.ADMISSION: value}
    for path, domain, pack in (
        (base.D04_MANIFEST, "D04_ACCOUNTING", "MYBEE.D04.ACCOUNTING"),
        (base.D12_MANIFEST, "D12_PROJECT", "MYBEE.D12.PROJECT"),
    ):
        documents[path] = base._pack_manifest(value, domain_code=domain, pack_id=pack)
    if args.write:
        for path, document in documents.items():
            _write_once(path, document)
    if any(
        not path.is_file() or path.read_bytes() != _bytes(document)
        for path, document in documents.items()
    ):
        raise ValueError("Current READ admission/manifests drift")
    catalog = base._tool_catalog()
    errors = base._verify(catalog, base._compile(catalog))
    if errors:
        raise ValueError("READ artifact admission failed: " + ",".join(errors))
    print(
        "mybee_w80_ca00za9cc_read_admission=pass unchanged_operations=8 immutable_package=true"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
