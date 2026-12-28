from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import build_canonical_platform_ae_runtime_image as build
import yaml
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

ROOT = Path(__file__).resolve().parents[1]


def test_demo_ae_runtime_containerfile_admits_every_embedded_asset_path() -> None:
    source = (
        ROOT / "deployment/oci/canonical-platform-ae-runtime.Containerfile"
    ).read_text(encoding="utf-8")

    assert "NEX_AE_PRODUCT_RUNTIME_PROFILE=VERIFIED_PRODUCT_RELEASE" in source
    assert (
        "NEX_AE_NSL_PLATFORM_LOCK=/app/deployment/product/repository/"
        "deployment/locks/python-production.lock"
    ) in source
    activation = json.loads(build.M1_ACTIVATION_LOCK.read_text())
    admission = json.loads(build.M1_ADMISSION_LOCK.read_text())
    environment = yaml.safe_load(
        (ROOT / "deployment/compose/canonical-platform.override.yaml").read_text()
    )["services"]["nex-ae-agent-runtime-worker"]["environment"]
    repository = "/app/deployment/product/repository/"
    assert environment["NEX_AE_PRODUCT_RUNTIME_ACTIVATION_PATH"] == (
        repository + build.M1_ACTIVATION_LOCK.relative_to(ROOT).as_posix()
    )
    assert (ROOT / admission["package_ref"]).is_file()
    assert (
        f"NEX_AE_M1_SIGNED_PACKAGE_PATH={repository}{admission['package_ref']}"
    ) in source
    locks = {}
    for name in (
        "NEX_AE_PRODUCT_RUNTIME_ACTIVATION_PATH",
        "NEX_AE_PRODUCT_COORDINATOR_ACTIVATION_PATH",
        "NEX_AE_ACCOUNTING_ALLOCATION_COORDINATOR_ACTIVATION_PATH",
    ):
        value = environment[name]
        assert value.startswith(repository)
        path = ROOT / Path(value).relative_to(repository)
        assert path.is_file()
        assert f"{name}={value}" in source
        lock = json.loads(path.read_text())
        assert lock["content_hash"] == semantic_sha256_hash_ref(
            {key: item for key, item in lock.items() if key != "content_hash"}
        )
        locks[name] = lock
    assert (
        locks["NEX_AE_PRODUCT_COORDINATOR_ACTIVATION_PATH"][
            "product_capability_registry"
        ]["registry_hash"]
        == activation["product_registry_hash"]
    )
    assert (
        locks["NEX_AE_ACCOUNTING_ALLOCATION_COORDINATOR_ACTIVATION_PATH"][
            "product_capability_registry_hash"
        ]
        == activation["product_registry_hash"]
    )
    assert (
        "install -d -o 65532 -g 65532 -m 0700 /var/lib/nex-platform/ae-runtime/nsl"
    ) in source
    assert source.index("install -d -o 65532") < source.index("USER 65532:65532")
    assert "COPY --chown=65532:65532 config /app/deployment/product/config" in source
    assert (
        "NEX_AE_PROJECT_AGENT_PROFILE_POLICY_PATH=/app/deployment/product/"
        "config/project-agent-profile-policy.v1.json"
    ) in source
    assert (
        "COPY --chown=65532:65532 repository/domains/mybee/config "
        "/app/domains/mybee/config"
    ) in source
    assert "NEX_AE_FINANCE_GOLDEN_A_AUTHORITY_PROFILE_PATH=" not in source
    assert "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH=" in source
    assert "NEX_AE_PRODUCT_CAPABILITY_RETIREMENT_PATH=" not in source
    assert "NEX_AE_NSL_BUNDLE_MANIFEST=" not in source
    assert "NEX_AE_NSL_SKILL_ROOT=" not in source
    assert "assert all(Path(os.environ[name]).exists() for name in names)" in source
    assert "nex_ae_api.agent_runtime_process" in source
    assert "nex_ae_api.demo_runtime" not in source
    assert "NEX_AE_DEMO_" not in source
    assert "COPY --chown=65532:65532 fixtures" not in source


def test_demo_ae_runtime_image_dry_run_requires_locked_bundle() -> None:
    result = build.build_canonical_platform_ae_runtime_image(
        base_image="nex-platform-demo/nex-ae-runtime:prior",
        output_image="nex-platform-demo/nex-ae-runtime:p8-demo-s10b",
        execute=False,
    )

    assert result["status"] == "READY"
    assert result["bundle"]["status"] == "PASS"
    assert result["bundle_role"] == "GENERALIZED_M1_RELEASE"
    assert result["active_runtime_profile"] == "VERIFIED_PRODUCT_RELEASE"
    admission = json.loads(build.M1_ADMISSION_LOCK.read_text(encoding="utf-8"))
    activation = json.loads(build.M1_ACTIVATION_LOCK.read_text(encoding="utf-8"))
    verified = result["verified_product_release"]
    assert verified["activation_state"] == "ACTIVE_GENERALIZED"
    assert verified["activation_hash"] == activation["content_hash"]
    assert verified["admission_hash"] == admission["content_hash"]
    assert verified["release_id"] == admission["release_id"]
    assert verified["release_hash"] == admission["release_hash"]
    assert verified["package_hash"] == admission["package_hash"]
    assert verified["skill_catalog_hash"] == admission["skill_catalog_hash"]
    assert (
        verified["runtime_selectable_capabilities"]
        == admission["runtime_selectable_capabilities"]
    )
    assert verified["rollback_target"] == activation["rollback_target"]
    assert result["source_base"] is None
    assert result["image"] is None
    assert result["secret_included"] is False


def test_current_ae_source_base_uses_standard_owner_scoped_context(
    monkeypatch, tmp_path: Path
) -> None:
    definition = SimpleNamespace(
        artifact_id="nex-ae-runtime",
        target="ae-runtime",
    )
    commands: list[list[str]] = []

    monkeypatch.setattr(build, "build_default_deployment_artifact_catalog", object)
    monkeypatch.setattr(
        build,
        "build_default_oci_definitions",
        lambda _catalog: (definition,),
    )

    def materialize(root, context, observed):
        assert root == build.ROOT
        assert observed is definition
        context.mkdir(parents=True)
        (context / "Containerfile").write_text("FROM scratch\n", encoding="utf-8")
        return "context-manifest"

    monkeypatch.setattr(build, "materialize_oci_build_context", materialize)
    monkeypatch.setattr(
        build, "oci_build_context_digest", lambda value: "sha256:source-context"
    )
    monkeypatch.setattr(
        build, "build_deployment_build_inputs", lambda *_args, **_kwargs: "locks"
    )
    monkeypatch.setattr(
        build, "deployment_build_inputs_digest", lambda value: "sha256:locks"
    )
    monkeypatch.setattr(build, "_text_command", lambda _command: "a" * 40 + "\n")
    monkeypatch.setattr(
        build.subprocess,
        "run",
        lambda command, **_kwargs: commands.append(list(command)),
    )
    monkeypatch.setattr(
        build,
        "_single_image_inspection",
        lambda _image: {"Id": "sha256:source-image"},
    )

    image, evidence = build._build_current_ae_base(
        tmp_path / "context",
        output_image="nex-platform-demo/nex-ae-runtime:p8-demo-s10b",
    )

    assert image == "nex-platform-demo/nex-ae-runtime:p8-demo-s10b-source"
    assert evidence == {
        "image": image,
        "image_id": "sha256:source-image",
        "source_revision": "a" * 40,
        "source_context_digest": "sha256:source-context",
        "build_inputs_digest": "sha256:locks",
        "artifact_id": "nex-ae-runtime",
        "target": "ae-runtime",
    }
    assert commands[0][commands[0].index("--target") + 1] == "ae-runtime"
    assert commands[0][-1] == str(tmp_path / "context")
