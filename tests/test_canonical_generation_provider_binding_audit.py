from __future__ import annotations

import json
import shutil
from pathlib import Path

import run_canonical_generation_provider_binding_audit as audit


def test_repository_canonical_generation_binding_audit_passes() -> None:
    result = audit.audit_canonical_generation_provider_binding()

    assert result["status"] == "PASS"
    assert all(result["checks"].values())
    assert result["canonical_binding"]["model_name"] == "Qwen3.8-Flash-Next"
    assert result["canonical_binding"]["provider_port"] == 9111
    assert result["compatibility_policy"] == {
        "qwen3_8_flash_next": "CANONICAL_GENERAL_GENERATION",
        "qwen3_5_9b": "EXPLICIT_ROLLBACK_AND_HISTORICAL_CALIBRATION",
        "qwen3_5_4b": "LEGACY_ONLY",
        "answer_support_new_revision": "REVISION_SPECIFIC_HOLDOUT_ADMITTED",
    }
    assert audit.summary_line(result) == (
        "canonical_generation_provider_binding=pass checks=14/14 "
        "model=Qwen3.8-Flash-Next port=9111"
    )


def test_audit_rejects_environment_default_regression(tmp_path: Path) -> None:
    root = _copy_audit_inputs(tmp_path)
    env_path = root / ".env.example"
    env_path.write_text(
        env_path.read_text(encoding="utf-8").replace(
            "NEX_MO_GENERATION_PROFILE=qwen3_8_flash_next_fp4",
            "NEX_MO_GENERATION_PROFILE=qwen3_5_4b_bf16",
        ),
        encoding="utf-8",
    )

    result = audit.audit_canonical_generation_provider_binding(root)

    assert result["status"] == "FAIL"
    assert result["checks"]["environment_defaults_exact"] is False
    assert result["checks"]["legacy_models_are_not_environment_default"] is False


def test_audit_rejects_compose_or_answer_support_drift(tmp_path: Path) -> None:
    root = _copy_audit_inputs(tmp_path)
    compose_path = root / "deployment/compose/canonical-platform.override.yaml"
    compose_path.write_text(
        compose_path.read_text(encoding="utf-8").replace(
            "${NEX_MO_VLLM_MODEL:-Qwen3.8-Flash-Next}",
            "${NEX_MO_VLLM_MODEL:-Qwen3.5-4B}",
        ),
        encoding="utf-8",
    )
    relocation_path = (
        root / "services/nex-cx/nex_cx/data/answer_support_provider_relocation.v1.json"
    )
    relocation = json.loads(relocation_path.read_text(encoding="utf-8"))
    relocation["target_provider_binding"]["deployment_id"] = "drift"
    relocation_path.write_text(json.dumps(relocation), encoding="utf-8")

    result = audit.audit_canonical_generation_provider_binding(root)

    assert result["status"] == "FAIL"
    assert result["checks"]["compose_generation_defaults_exact"] is False
    assert result["checks"]["answer_support_calibration_remains_historical"] is False
    assert (
        "check_failed:answer_support_calibration_remains_historical" in result["issues"]
    )

    admission_path = (
        root / "services/nex-cx/nex_cx/data/"
        "answer_support_provider_revision_admission.v1.json"
    )
    admission = json.loads(admission_path.read_text(encoding="utf-8"))
    admission["target_provider_binding"]["deployment_id"] = "drift"
    admission_path.write_text(json.dumps(admission), encoding="utf-8")

    result = audit.audit_canonical_generation_provider_binding(root)

    assert result["status"] == "FAIL"
    assert result["checks"]["answer_support_revision_admitted"] is False
    assert "check_failed:answer_support_revision_admitted" in result["issues"]


def test_audit_rejects_canonical_generation_timeout_budget_drift(
    tmp_path: Path,
) -> None:
    root = _copy_audit_inputs(tmp_path)
    env_path = root / ".env.example"
    env_path.write_text(
        env_path.read_text(encoding="utf-8")
        .replace(
            "NEX_MO_VLLM_TIMEOUT_SECONDS=125",
            "NEX_MO_VLLM_TIMEOUT_SECONDS=60",
        )
        .replace(
            "NEX_CX_MO_GENERATION_TIMEOUT_SECONDS=260",
            "NEX_CX_MO_GENERATION_TIMEOUT_SECONDS=130",
        ),
        encoding="utf-8",
    )
    compose_path = root / "deployment/compose/canonical-platform.override.yaml"
    compose_path.write_text(
        compose_path.read_text(encoding="utf-8")
        .replace(
            "${NEX_MO_VLLM_TIMEOUT_SECONDS:-125}",
            "${NEX_MO_VLLM_TIMEOUT_SECONDS:-60}",
        )
        .replace(
            "${NEX_CX_MO_GENERATION_TIMEOUT_SECONDS:-260}",
            "${NEX_CX_MO_GENERATION_TIMEOUT_SECONDS:-130}",
        ),
        encoding="utf-8",
    )

    result = audit.audit_canonical_generation_provider_binding(root)

    assert result["status"] == "FAIL"
    assert result["checks"]["environment_defaults_exact"] is False
    assert result["checks"]["compose_generation_defaults_exact"] is False
    assert result["checks"]["compose_generation_client_budgets_exact"] is False


def test_main_writes_report_and_returns_failure(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    report = tmp_path / "binding.json"
    monkeypatch.setattr(
        audit,
        "audit_canonical_generation_provider_binding",
        lambda: {
            "schema_version": audit.SCHEMA_VERSION,
            "slice": audit.SLICE,
            "status": "FAIL",
            "checks": {"example": False},
            "issues": ["check_failed:example"],
            "secret_included": False,
        },
    )

    assert audit.main(["--report", str(report), "--summary"]) == 1
    assert "canonical_generation_provider_binding=fail checks=0/1" in (
        capsys.readouterr().out
    )
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "FAIL"


def test_audit_io_helpers_fail_closed(tmp_path: Path) -> None:
    issues: list[str] = []
    assert audit._read_env(tmp_path / "missing.env", issues) == {}
    assert issues == ["environment_defaults_unavailable:FileNotFoundError"]

    issues = []
    assert audit._read_compose(tmp_path / "missing.yaml", issues) == {}
    assert issues == ["compose_unavailable:FileNotFoundError"]
    not_mapping = tmp_path / "not-mapping.yaml"
    not_mapping.write_text("- value\n", encoding="utf-8")
    assert audit._read_compose(not_mapping, []) == {}

    assert audit._service_environment({}, "nex-mo") == {}
    assert audit._service_environment({"services": []}, "nex-mo") == {}
    assert audit._service_environment({"services": {"nex-mo": []}}, "nex-mo") == {}
    assert (
        audit._service_environment(
            {"services": {"nex-mo": {"environment": []}}}, "nex-mo"
        )
        == {}
    )
    assert audit.summary_line({"status": "FAIL", "checks": []}).endswith(
        "checks=0/0 model=Qwen3.8-Flash-Next port=9111"
    )


def test_main_handles_unexpected_audit_failure(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    report = tmp_path / "failure.json"

    def fail() -> dict:
        raise ValueError("unsafe detail")

    monkeypatch.setattr(audit, "audit_canonical_generation_provider_binding", fail)

    assert audit.main(["--report", str(report)]) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["issues"] == ["audit_failed:ValueError"]
    assert "unsafe detail" not in report.read_text(encoding="utf-8")


def _copy_audit_inputs(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    relative_paths = (
        ".env.example",
        "deployment/compose/canonical-platform.override.yaml",
        "services/nex-cx/nex_cx/data/answer_support_provider_relocation.v1.json",
        "services/nex-cx/nex_cx/data/answer_support_provider_revision_admission.v1.json",
    )
    for relative in relative_paths:
        source = audit.ROOT / relative
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return root
