"""HR owner admission and immutable READ contract re-admission, without live I/O."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import mybee_ax
import pytest
import yaml
from mybee_ax.integrations import load_m1_signed_skill_release
from mybee_ax.integrations.nex_tool_bindings import (
    M1SkillAdmissionError,
    _verify_temporal_read_operation_admission,
)
from mybee_read_admission_history import historical_read_repository  # noqa: F401
from nex_ae_api.accounting_allocation_product_coordinator import (
    load_accounting_allocation_coordinator_activation,
)
from nex_ae_api.mybee_m1_skill_runtime import build_mybee_m1_runtime_admission
from nex_ae_api.mybee_product_admission import inspect_mybee_product_package
from nex_ae_api.product_capabilities import load_product_capability_registry
from nex_ae_api.product_coordinator_activation import (
    load_product_coordinator_activation,
)
from nex_oa.production_token_profiles import TOKEN_AUDIENCES
from nex_runtime.canonical_platform_trust import CANONICAL_PLATFORM_OWNERS
from nex_runtime.worker_heartbeats import build_worker_heartbeat
from run_ae_runtime_policy_contract_observability import _openapi_version_core

from scripts.quality import (
    build_mybee_w70_product_coordinator_activation as coordinator_writer,
)
from scripts.quality import build_mybee_w80_ca00za9cc_read_admission as admission

ROOT = Path(__file__).resolve().parents[1]
LOCK = Path("deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v11.json")
REGISTRY = Path(
    "deployment/environments/ae-product-capability-registry.mybee-m1.v12.json"
)


@pytest.fixture(autouse=True)
def admitted_input_repository(request, monkeypatch):
    historical_root = request.getfixturevalue("historical_read_repository")
    monkeypatch.setattr(sys.modules[__name__], "ROOT", historical_root)


def _json(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def _environment():
    return {
        "NEX_AE_M1_REPOSITORY_ROOT": str(ROOT),
        "NEX_AE_M1_SIGNED_SKILL_LOCK": str(ROOT / LOCK),
        "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(ROOT / REGISTRY),
        "NEX_AE_PRODUCT_COORDINATOR_ACTIVATION_PATH": str(
            ROOT
            / "deployment/locks/ae-mybee-m1-product-coordinator-activation.v12.json"
        ),
        "NEX_AE_PRODUCT_COORDINATOR_ROLLBACK_PATH": str(
            ROOT / "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v12.json"
        ),
        "NEX_AE_ACCOUNTING_ALLOCATION_COORDINATOR_ACTIVATION_PATH": str(
            ROOT
            / "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v6.json"
        ),
        "NEX_AE_ACCOUNTING_ALLOCATION_COORDINATOR_ROLLBACK_PATH": str(
            ROOT
            / "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v6.json"
        ),
    }


def test_product_owner_admission_uses_independent_canonical_policy():
    result = inspect_mybee_product_package()
    assert result["status"] == "PASS"
    assert set(result["platform_owners"]) == set(CANONICAL_PLATFORM_OWNERS)
    assert "nex-hr" in TOKEN_AUDIENCES
    assert "nex-hr-attendance-collector" not in TOKEN_AUDIENCES
    heartbeat = build_worker_heartbeat(
        service_id="nex-hr", worker_id="hr-component", worker_type="component"
    )
    assert heartbeat["service_id"] == "nex-hr"


@pytest.mark.parametrize("mutation", ["missing", "unknown", "duplicate", "wrong_type"])
def test_missing_unknown_or_duplicate_owner_is_still_denied(monkeypatch, mutation):
    owners = list(CANONICAL_PLATFORM_OWNERS)
    if mutation == "missing":
        owners.remove("nex-hr")
    elif mutation == "unknown":
        owners.append("nex-not-admitted")
    elif mutation == "duplicate":
        owners.append("nex-hr")
    else:
        owners = set(owners)
    monkeypatch.setattr(mybee_ax, "CANONICAL_PLATFORM_OWNERS", owners)
    result = inspect_mybee_product_package()
    assert result["status"] == "FAIL"
    assert "MYBEE_PLATFORM_OWNER_SET_MISMATCH" in result["issues"]


@pytest.mark.parametrize(
    "value,expected",
    [
        ("1.8.0-w80-ca00za8", (1, 8, 0)),
        ("1.7.0", (1, 7, 0)),
        ("1.8.0-rc.1+build.2", (1, 8, 0)),
        ("bad", None),
        ("1.8", None),
        ("01.8.0", None),
        ("1.8.0-", None),
        ("1.8.0-private value", None),
    ],
)
def test_observability_parses_admitted_version_suffix_without_accepting_malformed(
    value, expected
):
    assert _openapi_version_core(value) == expected


def test_new_admission_preserves_all_existing_skill_bytes_and_proofs():
    previous, current = _json(admission.PREVIOUS), _json(admission.ADMISSION)
    assert current == admission.build_admission(ROOT)
    assert current["supersedes"] == {
        "path": admission.PREVIOUS.as_posix(),
        "content_hash": previous["content_hash"],
    }
    for field in ("operations", "package", "tool_catalog", "nsl_runtime"):
        assert current[field] == previous[field]
    assert current["openapi"] != previous["openapi"]
    assert current["artifact_set_version"] == 2
    assert current["runtime_selectable"] is False
    assert all(
        not item["canonical_operation_id"].startswith("HR.")
        for item in current["operations"]
    )


def test_new_release_and_all_coordinators_use_exact_new_registry():
    environment = _environment()
    release = load_m1_signed_skill_release(ROOT / LOCK, repository_root=ROOT)
    previous = load_m1_signed_skill_release(
        ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v10.json",
        repository_root=ROOT,
    )
    assert len(release.skills) == len(previous.skills) == 18
    assert {
        (item.capability_id, item.semantic_hash, item.artifact_hash)
        for item in release.skills
    } == {
        (item.capability_id, item.semantic_hash, item.artifact_hash)
        for item in previous.skills
    }
    assert build_mybee_m1_runtime_admission(environment) == _json(
        "deployment/locks/ae-mybee-m1-runtime-admission.v12.json"
    )
    registry = load_product_capability_registry(environment)
    load_product_coordinator_activation(
        product_capabilities=registry, environ=environment
    )
    load_accounting_allocation_coordinator_activation(
        product_capabilities=registry, environ=environment
    )
    rollback = _json("deployment/locks/ae-mybee-w80-ca00za9cc-read-rollback.v1.json")
    assert rollback["target_runtime_admission_ref"].endswith(
        "runtime-admission.v11.json"
    )
    assert (
        rollback["removed_capabilities"] == []
        and rollback["reverted_capabilities"] == []
    )


def _copy_admission_inputs(destination):
    previous = _json(admission.PREVIOUS)
    paths = {admission.PREVIOUS, admission.BASELINE, Path(previous["openapi"]["path"])}
    paths.update(
        Path(item[field]["path"])
        for item in previous["operations"]
        for field in ("source", "request_schema", "response_schema")
    )
    for relative in paths:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)
    return destination / previous["openapi"]["path"]


@pytest.mark.parametrize(
    "mutation",
    [
        "operation",
        "schema",
        "transitive_schema",
        "scope",
        "security",
        "external_ref",
        "source_bytes",
        "baseline_hash",
        "baseline_parent",
    ],
)
def test_re_admission_rejects_operation_schema_security_or_provenance_drift(
    tmp_path, mutation
):
    path = _copy_admission_inputs(tmp_path)
    spec = yaml.safe_load(path.read_text())
    operation = spec["paths"]["/internal/v2/projects:temporal-list"]["post"]
    if mutation == "source_bytes":
        source = tmp_path / _json(admission.PREVIOUS)["operations"][0]["source"]["path"]
        source.write_text(source.read_text() + "\n")
    elif mutation.startswith("baseline_"):
        baseline_path = tmp_path / admission.BASELINE
        baseline = json.loads(baseline_path.read_text())
        baseline["previous_admission_hash"] = "sha256:" + "0" * 64
        if mutation == "baseline_parent":
            baseline = admission._seal(baseline)
        baseline_path.write_text(json.dumps(baseline))
    else:
        if mutation == "operation":
            operation["operationId"] = "PROJECT.NOT_ADMITTED.LIST"
        elif mutation == "scope":
            operation["x-nex-business-scope"] = "scope:not-admitted"
        elif mutation == "security":
            operation["security"] = []
        elif mutation == "transitive_schema":
            spec["components"]["schemas"]["TemporalProjectListRequest"][
                "additionalProperties"
            ] = True
        elif mutation == "external_ref":
            operation["responses"]["200"] = {
                "$ref": "https://untrusted.invalid/response"
            }
        else:
            spec["components"]["schemas"]["UnexpectedSchema"] = {"type": "integer"}
            operation["requestBody"] = {"$ref": "#/components/schemas/UnexpectedSchema"}
        path.write_text(yaml.safe_dump(spec))
    with pytest.raises(ValueError):
        admission.build_admission(tmp_path)


@pytest.mark.parametrize("mutation", ["openapi", "request_schema", "baseline"])
def test_runtime_read_admission_rejects_changed_immutable_file(tmp_path, mutation):
    current = _json(admission.ADMISSION)
    record = next(
        item
        for item in _json(LOCK)["skills"]
        if item["skill_id"] == "PROJECT.PROJECT.LIST"
    )
    operation = current["operations"][0]
    refs = [
        current["openapi"],
        current["equivalence_baseline"],
        operation["request_schema"],
        operation["response_schema"],
    ]
    paths = [admission.ADMISSION, *(Path(ref["path"]) for ref in refs)]
    for relative in paths:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)
    ref = {
        "openapi": current["openapi"],
        "request_schema": operation["request_schema"],
        "baseline": current["equivalence_baseline"],
    }[mutation]
    path = tmp_path / ref["path"]
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(M1SkillAdmissionError, match="M1_ARTIFACT_HASH_MISMATCH"):
        _verify_temporal_read_operation_admission(record, tmp_path)


def test_immutable_writer_refuses_reselection(tmp_path):
    path = tmp_path / "admission.json"
    admission._write_once(path, {"revision": 1})
    admission._write_once(path, {"revision": 1})
    with pytest.raises(ValueError, match="Refusing to rewrite"):
        admission._write_once(path, {"revision": 2})


def test_coordinator_writer_cannot_replace_existing_lock(tmp_path, monkeypatch):
    activation = tmp_path / "activation.json"
    rollback = tmp_path / "rollback.json"
    monkeypatch.setattr(
        coordinator_writer,
        "CURRENT_ACCOUNTING_ALLOCATION_ACTIVATION_PATH",
        tmp_path / "allocation.json",
    )
    monkeypatch.setattr(
        coordinator_writer,
        "CURRENT_ACCOUNTING_ALLOCATION_ROLLBACK_PATH",
        tmp_path / "allocation-rollback.json",
    )
    args = ["--activation-output", str(activation), "--rollback-output", str(rollback)]
    assert coordinator_writer.main(args) == 0
    before = activation.read_bytes()
    assert coordinator_writer.main(args) == 0
    assert activation.read_bytes() == before
    activation.write_text("{}")
    with pytest.raises(ValueError, match="Refusing to rewrite"):
        coordinator_writer.main(args)


@pytest.mark.parametrize("builder", ["read_admission", "read_release"])
def test_historical_builders_reproduce_original_inputs_without_rewriting(builder):
    paths = [
        admission.PREVIOUS,
        Path("deployment/locks/ae-mybee-m1-runtime-admission.v11.json"),
        Path("deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v10.json"),
    ]
    before = {path: (ROOT / path).read_bytes() for path in paths}
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / f"scripts/quality/build_mybee_w80_ca00za9cc_{builder}.py"),
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "=pass" in result.stdout
    assert before == {path: (ROOT / path).read_bytes() for path in paths}
