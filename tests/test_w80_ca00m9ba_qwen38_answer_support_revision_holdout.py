from __future__ import annotations

import json
from pathlib import Path

import run_w80_ca00m9ba_qwen38_answer_support_revision_holdout as smoke


def test_runner_persists_pass_receipt_and_builds_revision_admission(
    tmp_path: Path, monkeypatch
) -> None:
    receipt = tmp_path / "receipt.json"
    _patch_execution(monkeypatch, receipt, terminal_status="PASS")

    result = smoke.run_w80_ca00m9ba_qwen38_answer_support_revision_holdout(
        _environment()
    )

    assert result["status"] == "PASS", result
    assert result["decision"] == "QWEN3_8_ANSWER_SUPPORT_REVISION_ADMITTED"
    assert result["runtime_activation_performed"] is False
    assert json.loads(receipt.read_text(encoding="utf-8"))["status"] == "PASS"


def test_runner_preserves_rejected_terminal_receipt(
    tmp_path: Path, monkeypatch
) -> None:
    receipt = tmp_path / "receipt.json"
    _patch_execution(monkeypatch, receipt, terminal_status="FAIL")

    result = smoke.run_w80_ca00m9ba_qwen38_answer_support_revision_holdout(
        _environment()
    )

    assert result["status"] == "FAIL"
    assert result["failure_code"] == "revision_holdout_rejected"
    assert json.loads(receipt.read_text(encoding="utf-8"))["status"] == "FAIL"
    replay = smoke.run_w80_ca00m9ba_qwen38_answer_support_revision_holdout(
        _environment()
    )
    assert replay["failure_code"] == "one_shot_authorization_already_consumed"


def test_runner_terminalizes_post_reservation_failure(
    tmp_path: Path, monkeypatch
) -> None:
    receipt = tmp_path / "receipt.json"
    _patch_execution(monkeypatch, receipt, terminal_status="PASS")
    monkeypatch.setattr(
        smoke,
        "collect_answer_support_holdout",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("invalid")),
    )

    result = smoke.run_w80_ca00m9ba_qwen38_answer_support_revision_holdout(
        _environment()
    )

    assert result["status"] == "FAIL"
    persisted = json.loads(receipt.read_text(encoding="utf-8"))
    assert persisted["status"] == "INCONCLUSIVE"
    assert persisted["terminal_reason"] == "ValueError"


def _patch_execution(monkeypatch, receipt: Path, *, terminal_status: str) -> None:
    calibration = {
        "dataset_id": "dataset",
        "dataset_sha256": "sha256:" + "1" * 64,
        "evaluation_hash": "sha256:" + "2" * 64,
        "profile_id": "profile",
        "profile_hash": "sha256:" + "3" * 64,
        "target_collection_hash": "sha256:" + "4" * 64,
        "threshold": 0.64,
    }
    threshold_freeze = {
        "freeze_hash": "sha256:" + "5" * 64,
        "holdout_protocol": {"maximum_execution_attempts": 1},
        "profile_hash": calibration["profile_hash"],
        "profile_id": calibration["profile_id"],
        "provider_binding": {"model_revision": "revision"},
        "threshold": calibration["threshold"],
    }
    supplement = {
        "dataset_id": "dataset",
        "dataset_file_sha256": "sha256:" + "6" * 64,
        "dataset_semantic_sha256": "sha256:" + "1" * 64,
        "cases": [
            {
                "case_id": f"case-{index}",
                "partition": "HOLDOUT",
                "candidates": [{"candidate_id": f"candidate-{index}"}],
            }
            for index in range(40)
        ]
    }
    monkeypatch.setattr(smoke, "RECEIPT_PATH", receipt)
    monkeypatch.setattr(smoke, "COLLECTION_PATH", receipt.with_name("collection.json"))
    monkeypatch.setattr(smoke, "load_controlled_activation_bundle", lambda _path: {})
    monkeypatch.setattr(smoke, "validate_provider_revision_evaluation", lambda *_args, **_kwargs: calibration)
    monkeypatch.setattr(smoke, "load_revision_holdout_dataset", lambda: supplement)
    monkeypatch.setattr(smoke, "_validate_threshold_freeze", lambda *_args: None)
    monkeypatch.setattr(
        smoke,
        "_validate_prior_inconclusive_receipt",
        lambda _receipt: "sha256:" + "9" * 64,
    )

    def load(path):
        if path == smoke.THRESHOLD_REPORT_PATH:
            return {"evaluation": calibration}
        if path == smoke.THRESHOLD_FREEZE_PATH:
            return threshold_freeze
        if path == smoke.PRIOR_INCONCLUSIVE_RECEIPT_PATH:
            return {"status": "INCONCLUSIVE"}
        if path == smoke.HOLDOUT_DESIGN_PATH:
            return {"admission": {}}
        return {}

    monkeypatch.setattr(smoke, "_load", load)
    monkeypatch.setattr(
        smoke,
        "collect_answer_support_holdout",
        lambda *_args, **_kwargs: {"collection_hash": "sha256:" + "7" * 64},
    )
    evaluation = {
        "evaluation_hash": "sha256:" + "8" * 64,
        "metrics": {"false_ready_rate": 0.0, "ready_recall": 1.0},
        "package_auc": 1.0,
        "status": (
            "HOLDOUT_ADMITTED" if terminal_status == "PASS" else "HOLDOUT_REJECTED"
        ),
        "terminal_status": terminal_status,
    }
    monkeypatch.setattr(
        smoke,
        "evaluate_answer_support_holdout",
        lambda *_args, **_kwargs: evaluation,
    )
    monkeypatch.setattr(
        smoke,
        "build_provider_revision_holdout",
        lambda *_args, **_kwargs: {"status": "HOLDOUT_ADMITTED"},
    )
    monkeypatch.setattr(
        smoke,
        "build_provider_revision_admission",
        lambda *_args, **_kwargs: {"status": "APPROVED"},
    )


def _environment() -> dict[str, str]:
    return {
        smoke.SMOKE_ENV: "1",
        "NEX_MO_VLLM_BASE_URL": "http://provider.test:9111",
        "NEX_MO_VLLM_API_KEY": "test-key",
        "NEX_MO_VLLM_MODEL": "Qwen3.8-Flash-Next",
        "NEX_MO_VLLM_MODEL_REVISION": "hf:" + "a" * 40,
        "NEX_MO_VLLM_DEPLOYMENT_ID": "deployment",
    }
