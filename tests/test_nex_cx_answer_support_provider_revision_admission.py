from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import nex_cx.retrieval_answer_support_revision_holdout_dataset as holdout_dataset
import pytest
from nex_cx.retrieval_answer_support_collection import (
    collect_answer_support_calibration,
)
from nex_cx.retrieval_answer_support_controlled_activation import (
    load_controlled_activation_bundle,
)
from nex_cx.retrieval_answer_support_provider_relocation import (
    RELOCATION_PATH_ENV,
    RuntimeProviderBindingOverride,
    resolve_runtime_provider_binding,
)
from nex_cx.retrieval_answer_support_provider_revision_admission import (
    REVISION_ADMISSION_PATH_ENV,
    REVISION_HOLDOUT_SCHEMA_VERSION,
    AnswerSupportProviderRevisionAdmissionError,
    build_provider_revision_admission,
    build_provider_revision_evaluation,
    build_provider_revision_holdout,
    load_provider_revision_admission,
    validate_provider_revision_admission,
)
from nex_cx.retrieval_answer_support_revision_holdout_dataset import (
    REVISION_HOLDOUT_DATASET_ID,
    REVISION_HOLDOUT_DATASET_SEMANTIC_SHA256,
    load_revision_holdout_dataset,
)
from nex_cx.retrieval_answer_support_shadow_runtime import (
    _runtime_provider_binding,
)
from nex_runtime.canonical_generation_binding import CANONICAL_GENERATION_BINDING
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "scripts/smoke/data"
ACTIVATION_PATH = (
    ROOT / "services/nex-cx/nex_cx/data/answer_support_controlled_activation.v1.json"
)
RELOCATION_PATH = (
    ROOT / "services/nex-cx/nex_cx/data/answer_support_provider_relocation.v1.json"
)


def test_revision_admission_binds_flash_next_to_fixed_profile_and_threshold(
    tmp_path: Path,
) -> None:
    activation, cases, collection = _fixture()
    source_collection_hash = "sha256:" + "d" * 64
    evaluation = build_provider_revision_evaluation(
        collection,
        cases,
        activation_bundle=activation,
        source_collection_hash=source_collection_hash,
    )
    admission = _admission(evaluation, activation)
    path = tmp_path / "admission.json"
    path.write_text(json.dumps(admission), encoding="utf-8")

    loaded = load_provider_revision_admission(
        path,
        activation_bundle=activation,
    )

    assert loaded["target_provider_binding"]["model_revision"] == (
        CANONICAL_GENERATION_BINDING.model_revision
    )
    assert loaded["calibration_evaluation"]["metrics"] == {
        "balanced_accuracy": 1.0,
        "false_ready_rate": 0.0,
        "ready_f1": 1.0,
        "ready_recall": 1.0,
    }
    assert loaded["calibration_evaluation"]["source_collection_hash"] == (
        source_collection_hash
    )
    assert loaded["holdout_accessed"] is True
    assert loaded["threshold_reuse_authorized"] is False
    assert loaded["holdout_evaluation"]["status"] == "HOLDOUT_ADMITTED"


def test_runtime_prefers_revision_admission_and_allows_only_admitted_model_change(
    tmp_path: Path,
) -> None:
    activation, cases, collection = _fixture()
    admission = _admission(
        build_provider_revision_evaluation(
            collection,
            cases,
            activation_bundle=activation,
            source_collection_hash="sha256:" + "d" * 64,
        ),
        activation,
    )
    path = tmp_path / "admission.json"
    path.write_text(json.dumps(admission), encoding="utf-8")
    override = resolve_runtime_provider_binding(
        {
            REVISION_ADMISSION_PATH_ENV: str(path),
            RELOCATION_PATH_ENV: str(RELOCATION_PATH),
        },
        activation_bundle=activation,
    )
    calibrated = activation["readiness_manifest"]["candidate_profile"][
        "provider_binding"
    ]

    assert override is not None
    assert override.authorization_scope == "MODEL_REVISION_CALIBRATION_ONLY"
    assert (
        _runtime_provider_binding(calibrated, override)
        == admission["target_provider_binding"]
    )

    invalid = RuntimeProviderBindingOverride(
        binding={
            **admission["target_provider_binding"],
            "request_profile_id": "changed",
        },
        authorization_scope="MODEL_REVISION_CALIBRATION_ONLY",
        authorization_hash=admission["admission_hash"],
    )
    with pytest.raises(ValueError, match="calibrated semantics"):
        _runtime_provider_binding(calibrated, invalid)


def test_runtime_admission_does_not_reload_raw_holdout_dataset(monkeypatch) -> None:
    activation, cases, collection = _fixture()
    admission = _admission(
        build_provider_revision_evaluation(
            collection,
            cases,
            activation_bundle=activation,
            source_collection_hash="sha256:" + "d" * 64,
        ),
        activation,
    )

    def fail_if_loaded(*args, **kwargs):
        del args, kwargs
        raise AssertionError("runtime must not load raw HOLDOUT data")

    monkeypatch.setattr(
        holdout_dataset,
        "load_revision_holdout_dataset",
        fail_if_loaded,
    )

    validated = validate_provider_revision_admission(
        admission,
        activation_bundle=activation,
    )

    assert validated["holdout_evaluation"]["dataset_id"] == (
        holdout_dataset.REVISION_HOLDOUT_DATASET_ID
    )


@pytest.mark.parametrize(
    ("mutation", "message"),
    (
        (lambda value: value.update(status="PENDING"), "not approved"),
        (
            lambda value: value["target_provider_binding"].update(
                request_profile_id="changed"
            ),
            "request semantics",
        ),
        (
            lambda value: value["calibration_evaluation"]["metrics"].update(
                ready_recall=0.1
            ),
            "evaluation hash",
        ),
    ),
)
def test_revision_admission_rejects_tamper_and_semantic_drift(
    mutation,
    message: str,
) -> None:
    activation, cases, collection = _fixture()
    admission = _admission(
        build_provider_revision_evaluation(
            collection,
            cases,
            activation_bundle=activation,
            source_collection_hash="sha256:" + "d" * 64,
        ),
        activation,
    )
    mutated = deepcopy(admission)
    mutation(mutated)
    _rehash(mutated)

    with pytest.raises(AnswerSupportProviderRevisionAdmissionError, match=message):
        validate_provider_revision_admission(
            mutated,
            activation_bundle=activation,
        )


def test_revision_admission_rejects_noncanonical_target_and_bad_file(
    tmp_path: Path,
) -> None:
    activation, cases, collection = _fixture()
    admission = _admission(
        build_provider_revision_evaluation(
            collection,
            cases,
            activation_bundle=activation,
            source_collection_hash="sha256:" + "d" * 64,
        ),
        activation,
    )
    admission["target_provider_binding"]["deployment_id"] = "other"
    _rehash(admission)
    with pytest.raises(AnswerSupportProviderRevisionAdmissionError, match="canonical"):
        validate_provider_revision_admission(
            admission,
            activation_bundle=activation,
        )

    missing = tmp_path / "missing.json"
    with pytest.raises(
        AnswerSupportProviderRevisionAdmissionError, match="unavailable"
    ):
        load_provider_revision_admission(
            missing,
            activation_bundle=activation,
        )


def test_revision_holdout_requires_matching_supplement_and_terminal_receipt() -> None:
    activation, cases, collection = _fixture()
    calibration = build_provider_revision_evaluation(
        collection,
        cases,
        activation_bundle=activation,
        source_collection_hash="sha256:" + "d" * 64,
    )
    supplement = load_revision_holdout_dataset()
    provider_binding = {
        **activation["readiness_manifest"]["candidate_profile"]["provider_binding"],
        "deployment_id": CANONICAL_GENERATION_BINDING.deployment_id,
        "model_revision": CANONICAL_GENERATION_BINDING.model_revision,
        "provider_alias": CANONICAL_GENERATION_BINDING.alias,
    }
    evaluation = {
        "candidate": {
            "profile_id": calibration["profile_id"],
            "profile_hash": calibration["profile_hash"],
            "threshold": calibration["threshold"],
        },
        "checks": {
            "false_ready_rate_within_limit": True,
            "fixed_threshold_evaluated": True,
            "package_auc_within_limit": True,
            "profile_selection_not_performed": True,
            "ready_recall_within_limit": True,
            "runtime_activation_prohibited": True,
            "threshold_selection_not_performed": True,
        },
        "collection_hash": "sha256:" + "e" * 64,
        "dataset": {
            "candidate_count": supplement["candidate_count"],
            "dataset_id": supplement["dataset_id"],
            "dataset_sha256": supplement["dataset_semantic_sha256"],
            "package_count": supplement["package_count"],
            "partition": "HOLDOUT",
        },
        "evaluation_hash": "sha256:" + "8" * 64,
        "metrics": {
            "balanced_accuracy": 1.0,
            "false_ready_rate": 0.0,
            "ready_f1": 1.0,
            "ready_recall": 1.0,
        },
        "package_auc": 1.0,
        "provider_binding": provider_binding,
        "status": "HOLDOUT_ADMITTED",
    }
    receipt = {
        "attempt_number": 1,
        "dataset_file_sha256": supplement["dataset_file_sha256"],
        "dataset_semantic_sha256": supplement["dataset_semantic_sha256"],
        "evaluation_hash": evaluation["evaluation_hash"],
        "provider_evaluation_count": supplement["package_count"],
        "provider_http_request_count": supplement["package_count"],
        "status": "PASS",
    }
    receipt["receipt_hash"] = semantic_sha256_hash_ref(receipt)

    holdout = build_provider_revision_holdout(
        evaluation,
        receipt,
        activation_bundle=activation,
        calibration_evaluation=calibration,
    )
    assert holdout["dataset_id"] == REVISION_HOLDOUT_DATASET_ID

    invalid = deepcopy(receipt)
    invalid["dataset_semantic_sha256"] = "sha256:" + "0" * 64
    invalid["receipt_hash"] = semantic_sha256_hash_ref(
        {key: value for key, value in invalid.items() if key != "receipt_hash"}
    )
    with pytest.raises(
        AnswerSupportProviderRevisionAdmissionError,
        match="receipt is not admissible",
    ):
        build_provider_revision_holdout(
            evaluation,
            invalid,
            activation_bundle=activation,
            calibration_evaluation=calibration,
        )


def _fixture() -> tuple[dict, list[dict], dict]:
    activation = load_controlled_activation_bundle(ACTIVATION_PATH)
    candidate = activation["readiness_manifest"]["candidate_profile"]
    cases = [
        _case(scenario, ready=ready)
        for scenario in range(80)
        for ready in (False, True)
    ]
    ready_by_id = {case["case_id"]: case["expected_ready"] for case in cases}

    def evaluator(payload, request_id, trace_id):
        del trace_id
        ready = ready_by_id[request_id.removeprefix("s20qpi-")]
        request = json.loads(payload["messages"][1]["content"])
        items = []
        for index, item in enumerate(request["candidates"]):
            support = 0.95 if ready and index < 2 else 0.05
            items.append(
                {
                    "candidate_id": item["candidate_id"],
                    "classification": (
                        "DIRECT_ANSWER" if support > 0.5 else "TOPICAL_NON_ANSWER"
                    ),
                    "answer_support_score": support,
                    "contradiction_score": 0.0 if ready else 0.95,
                }
            )
        return {
            "alias": CANONICAL_GENERATION_BINDING.alias,
            "model_revision": CANONICAL_GENERATION_BINDING.model_revision,
            "deployment_id": CANONICAL_GENERATION_BINDING.deployment_id,
            "provider_type": "vllm",
            "output": {
                "type": "text",
                "text": json.dumps({"items": items}),
            },
            "finish_reason": "STOP",
        }

    collection = collect_answer_support_calibration(
        cases,
        dataset_id=candidate["dataset"]["dataset_id"],
        dataset_sha256=candidate["dataset"]["dataset_semantic_sha256"].removeprefix(
            "sha256:"
        ),
        design=_load("s136_answer_support_signal_v1_design.json"),
        profile=_load("s136_answer_support_generation_profile_v1.json"),
        artifact_revision=CANONICAL_GENERATION_BINDING.model_revision,
        artifact_evidence_hash="sha256:" + "a" * 64,
        source_retrieval_evidence_hash="sha256:" + "b" * 64,
        evaluator=evaluator,
        maximum_concurrency=4,
    )
    return activation, cases, collection


def _case(scenario: int, *, ready: bool) -> dict:
    case_id = f"scenario-{scenario}-{'ready' if ready else 'low'}"
    return {
        "case_id": case_id,
        "scenario_id": f"scenario-{scenario}",
        "partition": "CALIBRATION",
        "language_profile": "KOREAN",
        "domain": "PROJECT",
        "expected_ready": ready,
        "query": f"query-{case_id}",
        "candidates": [
            {"candidate_id": f"candidate-{index}", "text": f"text-{case_id}-{index}"}
            for index in range(4)
        ],
    }


def _load(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def _admission(evaluation: dict, activation: dict) -> dict:
    candidate = activation["readiness_manifest"]["candidate_profile"]
    source_binding = candidate["provider_binding"]
    holdout = {
        "candidate_count": 160,
        "checks": {
            "false_ready_rate_within_limit": True,
            "fixed_threshold_evaluated": True,
            "package_auc_within_limit": True,
            "profile_selection_not_performed": True,
            "ready_recall_within_limit": True,
            "runtime_activation_prohibited": True,
            "threshold_selection_not_performed": True,
        },
        "collection_hash": "sha256:" + "e" * 64,
        "dataset_id": REVISION_HOLDOUT_DATASET_ID,
        "dataset_sha256": REVISION_HOLDOUT_DATASET_SEMANTIC_SHA256,
        "holdout_schema_version": REVISION_HOLDOUT_SCHEMA_VERSION,
        "metrics": {
            "balanced_accuracy": 1.0,
            "false_ready_rate": 0.0,
            "ready_f1": 1.0,
            "ready_recall": 1.0,
        },
        "package_auc": 1.0,
        "package_count": 40,
        "partition": "HOLDOUT",
        "profile_hash": evaluation["profile_hash"],
        "profile_id": evaluation["profile_id"],
        "provider_binding": {
            **source_binding,
            "deployment_id": CANONICAL_GENERATION_BINDING.deployment_id,
            "model_revision": CANONICAL_GENERATION_BINDING.model_revision,
            "provider_alias": CANONICAL_GENERATION_BINDING.alias,
        },
        "receipt_hash": "sha256:" + "f" * 64,
        "source_calibration_evaluation_hash": evaluation["evaluation_hash"],
        "status": "HOLDOUT_ADMITTED",
        "threshold": evaluation["threshold"],
    }
    holdout["evaluation_hash"] = semantic_sha256_hash_ref(holdout)
    return build_provider_revision_admission(
        evaluation,
        holdout,
        activation_bundle=activation,
        decided_at="2026-12-01T00:00:00Z",
    )


def _rehash(admission: dict) -> None:
    admission.pop("admission_hash", None)
    admission["admission_hash"] = semantic_sha256_hash_ref(admission)
