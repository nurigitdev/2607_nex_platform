"""Exact current release, historical rollback, immutable writes and drift denial."""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from mybee_ax.integrations import load_m1_signed_skill_release
from mybee_ax.integrations.nex_tool_bindings import (
    M1SkillAdmissionError,
    _verify_temporal_read_operation_admission,
)
from mybee_read_admission_history import (
    cancellation_entry_predecessor_repository,  # noqa: F401
)
from nex_ae_api.accounting_allocation_product_coordinator import (
    load_accounting_allocation_coordinator_activation,
)
from nex_ae_api.mybee_m1_skill_runtime import build_mybee_m1_runtime_admission
from nex_ae_api.product_capabilities import load_product_capability_registry
from nex_ae_api.product_coordinator_activation import (
    load_product_coordinator_activation,
)
from nex_runtime.deployment_oci import AE_PRODUCT_RUNTIME_CONTEXT_PATHS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.quality import build_mybee_w80_ca00za9cc_read_admission as previous
from scripts.quality import build_mybee_w80_ca00za9i4_read_admission as admission

LOCK = Path("deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v16.json")
REGISTRY = Path(
    "deployment/environments/ae-product-capability-registry.mybee-m1.v17.json"
)
RUNTIME = Path("deployment/locks/ae-mybee-m1-runtime-admission.v17.json")
ROLLBACK = Path("deployment/locks/ae-mybee-w80-ca00za9i4-read-rollback.v1.json")
BINDINGS = {
    "NEX_AE_M1_SIGNED_SKILL_LOCK": LOCK,
    "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": REGISTRY,
    "NEX_AE_PRODUCT_RUNTIME_ADMISSION_PATH": RUNTIME,
    "NEX_AE_PRODUCT_RUNTIME_ACTIVATION_PATH": Path(
        "deployment/locks/ae-mybee-m1-runtime-activation.v17.json"
    ),
    "NEX_AE_PRODUCT_COORDINATOR_ACTIVATION_PATH": Path(
        "deployment/locks/ae-mybee-m1-product-coordinator-activation.v17.json"
    ),
    "NEX_AE_PRODUCT_COORDINATOR_ROLLBACK_PATH": Path(
        "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v17.json"
    ),
    "NEX_AE_ACCOUNTING_ALLOCATION_COORDINATOR_ACTIVATION_PATH": Path(
        "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v11.json"
    ),
    "NEX_AE_ACCOUNTING_ALLOCATION_COORDINATOR_ROLLBACK_PATH": Path(
        "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v11.json"
    ),
}


def document(path, root=ROOT):
    return json.loads((root / path).read_text())


def environment(root=ROOT):
    return {key: str(root / path) for key, path in BINDINGS.items()} | {
        "NEX_AE_M1_REPOSITORY_ROOT": str(root),
    }


def test_exact_admission_preserves_operation_package_source_and_security():
    before, current = document(admission.PREVIOUS), document(admission.ADMISSION)
    assert current == admission.build_admission()
    assert current["artifact_set_version"] == 7
    assert current["runtime_selectable"] is False
    assert current["supersedes"] == {
        "path": admission.PREVIOUS.as_posix(),
        "content_hash": before["content_hash"],
    }
    for field in ("operations", "package", "tool_catalog", "nsl_runtime"):
        assert current[field] == before[field]
    assert len(current["operations"]) == 8
    assert all(
        not row["canonical_operation_id"].startswith("HR.")
        for row in current["operations"]
    )
    assert current["openapi"]["sha256"] != before["openapi"]["sha256"]
    assert current["openapi"]["sha256"] == previous._hash(
        (ROOT / current["openapi"]["path"]).read_bytes()
    )
    for relative, domain, _pack in admission.MANIFESTS:
        manifest = document(relative)
        assert manifest["runtime_selectable"] is False
        assert manifest["domain_code"] == domain
        assert manifest["pack_version"] == "3.0.6"


def test_same_signed_skills_registry_admission_and_coordinator_pair(
    request,
):
    historical_root = request.getfixturevalue("cancellation_entry_predecessor_repository")
    release = load_m1_signed_skill_release(ROOT / LOCK, repository_root=ROOT)
    old = load_m1_signed_skill_release(
        historical_root
        / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v15.json",
        repository_root=historical_root,
    )
    assert len(release.skills) == len(old.skills) == 18
    assert {
        (s.capability_id, s.skill_version, s.semantic_hash, s.artifact_hash)
        for s in release.skills
    } == {
        (s.capability_id, s.skill_version, s.semantic_hash, s.artifact_hash)
        for s in old.skills
    }
    assert (
        document(LOCK)["package"]
        == document("deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v15.json")[
            "package"
        ]
    )
    assert build_mybee_m1_runtime_admission(environment()) == document(RUNTIME)
    registry = load_product_capability_registry(environment())
    assert registry.registry_version == 19
    load_product_coordinator_activation(
        product_capabilities=registry, environ=environment()
    )
    load_accounting_allocation_coordinator_activation(
        product_capabilities=registry, environ=environment()
    )
    assert document(RUNTIME)["database_migration_required"] is False


def test_rollback_requires_the_original_contract_not_a_lock_only_swap(
    request,
):
    historical_root = request.getfixturevalue("cancellation_entry_predecessor_repository")
    rollback = document(ROLLBACK)
    old_runtime = document(rollback["target_runtime_admission_ref"])
    old_activation = document(rollback["target_runtime_activation_ref"])
    assert rollback["target_runtime_admission_hash"] == old_runtime["content_hash"]
    assert rollback["removed_capabilities"] == rollback["reverted_capabilities"] == []
    old_lock = ROOT / old_activation["signed_release_ref"]
    with pytest.raises(M1SkillAdmissionError, match="M1_ARTIFACT_HASH_MISMATCH"):
        load_m1_signed_skill_release(old_lock, repository_root=ROOT)
    old_environment = {
        "NEX_AE_M1_REPOSITORY_ROOT": str(historical_root),
        "NEX_AE_M1_SIGNED_SKILL_LOCK": str(
            historical_root / old_activation["signed_release_ref"]
        ),
        "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(
            historical_root / old_activation["product_registry_ref"]
        ),
    }
    assert build_mybee_m1_runtime_admission(old_environment) == old_runtime


def test_old_locked_artifacts_are_byte_identical_to_the_pinned_entry():
    paths = subprocess.check_output(
        [
            "git",
            "ls-tree",
            "-r",
            "--name-only",
            admission.SOURCE_REVISION,
            "deployment/locks",
            "deployment/environments",
            "contracts/admissions",
            "domains/mybee/skills",
        ],
        cwd=ROOT,
        text=True,
    ).splitlines()
    for relative in paths:
        original = subprocess.check_output(
            ["git", "show", f"{admission.SOURCE_REVISION}:{relative}"], cwd=ROOT
        )
        assert (ROOT / relative).read_bytes() == original, relative


def copy_inputs(destination):
    old = document(admission.PREVIOUS)
    paths = {admission.PREVIOUS, admission.BASELINE, Path(old["openapi"]["path"])}
    paths.update(
        Path(row[key]["path"])
        for row in old["operations"]
        for key in ("source", "request_schema", "response_schema")
    )
    for relative in paths:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)
    return destination / old["openapi"]["path"]


@pytest.mark.parametrize(
    "mutation",
    [
        "operation",
        "schema",
        "transitive_schema",
        "scope",
        "security",
        "external_ref",
        "source",
        "schema_bytes",
        "baseline_hash",
        "baseline_parent",
    ],
)
def test_new_admission_denies_semantic_security_source_or_provenance_drift(
    tmp_path, mutation
):
    path = copy_inputs(tmp_path)
    spec = yaml.safe_load(path.read_text())
    operation = spec["paths"]["/internal/v2/projects:temporal-list"]["post"]
    if mutation in {"source", "schema_bytes"}:
        field = "source" if mutation == "source" else "request_schema"
        artifact = (
            tmp_path / document(admission.PREVIOUS)["operations"][0][field]["path"]
        )
        artifact.write_bytes(artifact.read_bytes() + b"\n")
    elif mutation.startswith("baseline_"):
        target = tmp_path / admission.BASELINE
        baseline = json.loads(target.read_text())
        baseline["previous_admission_hash"] = "sha256:" + "0" * 64
        if mutation == "baseline_parent":
            baseline = previous._seal(baseline)
        target.write_text(json.dumps(baseline))
    else:
        if mutation == "operation":
            operation["operationId"] = "PROJECT.UNKNOWN.LIST"
        elif mutation == "scope":
            operation["x-nex-business-scope"] = "unadmitted:scope"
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
            operation["requestBody"] = {"type": "integer"}
        path.write_text(yaml.safe_dump(spec))
    with pytest.raises(ValueError):
        admission.build_admission(tmp_path)


@pytest.mark.parametrize(
    "field", ["openapi", "equivalence_baseline", "request_schema", "response_schema"]
)
def test_runtime_v3_remains_strict_for_all_file_hashes(tmp_path, field):
    current = document(admission.ADMISSION)
    record = next(
        row
        for row in document(LOCK)["skills"]
        if row["skill_id"] == "PROJECT.PROJECT.LIST"
    )
    operation = current["operations"][0]
    refs = {
        **{key: current[key] for key in ("openapi", "equivalence_baseline")},
        **{key: operation[key] for key in ("request_schema", "response_schema")},
    }
    for relative in [
        admission.ADMISSION,
        *(Path(ref["path"]) for ref in refs.values()),
    ]:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)
    _verify_temporal_read_operation_admission(record, tmp_path)
    target = tmp_path / refs[field]["path"]
    target.write_bytes(target.read_bytes() + b"\n")
    with pytest.raises(M1SkillAdmissionError, match="M1_ARTIFACT_HASH_MISMATCH"):
        _verify_temporal_read_operation_admission(record, tmp_path)


def test_unknown_admission_version_is_not_inferred_from_a_filename():
    record = next(
        row
        for row in document(LOCK)["skills"]
        if row["skill_id"] == "PROJECT.PROJECT.LIST"
    )
    record["contract_admission_ref"] = record["contract_admission_ref"].replace(
        "v7.json", "v9999.json"
    )
    with pytest.raises(
        M1SkillAdmissionError, match="M1_TEMPORAL_READ_ADMISSION_REF_INVALID"
    ):
        _verify_temporal_read_operation_admission(record, ROOT)


@pytest.mark.parametrize("builder", ["read_admission", "read_release"])
def test_new_builders_check_and_repeat_write_without_touching_history(builder):
    paths = [*BINDINGS.values(), admission.PREVIOUS, admission.ADMISSION, ROLLBACK]
    before = {
        path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in paths
    }
    command = [
        sys.executable,
        f"scripts/quality/build_mybee_w80_ca00za9i4_{builder}.py",
    ]
    for flags in ([], ["--write"]):
        result = subprocess.run(
            [*command, *flags], cwd=ROOT, capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "=pass" in result.stdout
    assert before == {
        path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in paths
    }


@pytest.mark.parametrize(
    "builder,expected_error",
    [
        ("read_admission", "Current READ admission/manifests drift"),
        ("read_release", "M1_ARTIFACT_HASH_MISMATCH: contracts/openapi/nex-eos.openapi.yaml"),
    ],
)
def test_old_builder_rejects_current_contract_without_rewriting(builder, expected_error):
    result = subprocess.run(
        [sys.executable, f"scripts/quality/build_mybee_w80_ca00za9g_{builder}.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert expected_error in result.stdout + result.stderr


def test_compose_container_and_both_contexts_bind_exact_current_release(tmp_path):
    from scripts.deployment import build_canonical_platform_ae_runtime_image as image

    compose = yaml.safe_load(
        (ROOT / "deployment/compose/canonical-platform.override.yaml").read_text()
    )
    container = (
        ROOT / "deployment/oci/canonical-platform-ae-runtime.Containerfile"
    ).read_text()
    for owner in ("nex-ae-api", "nex-ae-agent-runtime-worker"):
        for key, relative in BINDINGS.items():
            installed = "/app/deployment/product/repository/" + relative.as_posix()
            assert compose["services"][owner]["environment"][key] == installed
            assert f"{key}={installed}" in container
            assert relative.as_posix() in AE_PRODUCT_RUNTIME_CONTEXT_PATHS
    wheel = tmp_path / "input.whl"
    wheel.write_bytes(b"unit-only staging input, not wheel admission")
    context = tmp_path / "context"
    context.mkdir()
    image._stage_context(context, wheel_path=wheel, wheel_filename="input.whl")
    for relative in (
        *BINDINGS.values(),
        admission.ADMISSION,
        admission.BASELINE,
        ROLLBACK,
    ):
        assert (context / "repository" / relative).read_bytes() == (
            ROOT / relative
        ).read_bytes()
    assert build_mybee_m1_runtime_admission(
        environment(context / "repository")
    ) == document(RUNTIME)
