from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from math import isfinite
from pathlib import Path
from typing import Any

from nex_runtime.canonical_generation_binding import CANONICAL_GENERATION_BINDING
from nex_runtime.model_calibration import (
    BinaryCalibrationConstraints,
    evaluate_binary_score_calibration,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref

from nex_cx.retrieval_answer_support_canonical_profile import (
    FEATURE_FIELDS,
    FEATURE_WEIGHTS,
    canonical_answer_support_scoring_profile,
)
from nex_cx.retrieval_answer_support_collection import (
    validate_answer_support_calibration_collection,
)
from nex_cx.retrieval_answer_support_nested_selection import (
    build_answer_support_nested_samples,
)
from nex_cx.retrieval_answer_support_revision_holdout_dataset import (
    load_revision_holdout_dataset,
)

REVISION_ADMISSION_SCHEMA_VERSION = (
    "cx_answer_support_provider_revision_admission.v1"
)
REVISION_EVALUATION_SCHEMA_VERSION = (
    "cx_answer_support_provider_revision_evaluation.v1"
)
REVISION_HOLDOUT_SCHEMA_VERSION = (
    "cx_answer_support_provider_revision_holdout.v1"
)
REVISION_ADMISSION_PATH_ENV = "NEX_CX_ANSWER_SUPPORT_PROVIDER_REVISION_ADMISSION_PATH"

_EXPECTED_PACKAGE_COUNT = 160
_EXPECTED_CANDIDATE_COUNT = 640
_MINIMUM_BALANCED_ACCURACY = 0.8
_MINIMUM_READY_F1 = 0.8
_CONSTRAINTS = BinaryCalibrationConstraints(
    maximum_false_ready_rate=0.1,
    minimum_ready_recall=0.8,
)
_BINDING_FIELDS = {
    "deployment_id",
    "model_revision",
    "provider_alias",
    "provider_type",
    "request_profile_id",
    "score_semantics_id",
}
_ADMISSION_FIELDS = {
    "admission_hash",
    "admission_schema_version",
    "calibration_evaluation",
    "decided_at",
    "holdout_accessed",
    "holdout_evaluation",
    "model_artifact_changed",
    "operator_decision",
    "request_profile_changed",
    "scope",
    "score_semantics_changed",
    "source_activation_bundle_hash",
    "source_provider_binding",
    "status",
    "target_provider_binding",
    "threshold_reuse_authorized",
    "runtime_profile_hash",
}
_EVALUATION_FIELDS = {
    "candidate_count",
    "checks",
    "dataset_id",
    "dataset_sha256",
    "evaluation_hash",
    "evaluation_schema_version",
    "metrics",
    "package_count",
    "partition",
    "profile_hash",
    "profile_id",
    "source_collection_hash",
    "status",
    "target_collection_hash",
    "threshold",
}
_METRIC_FIELDS = {
    "balanced_accuracy",
    "false_ready_rate",
    "ready_f1",
    "ready_recall",
}
_CHECK_FIELDS = {
    "balanced_accuracy_within_limit",
    "candidate_count_complete",
    "fixed_profile_preserved",
    "holdout_remained_sealed",
    "package_count_complete",
    "ready_f1_within_limit",
    "threshold_selected_from_calibration",
    "threshold_constraints_satisfied",
}
_HOLDOUT_FIELDS = {
    "candidate_count",
    "checks",
    "collection_hash",
    "dataset_id",
    "dataset_sha256",
    "evaluation_hash",
    "holdout_schema_version",
    "metrics",
    "package_auc",
    "package_count",
    "partition",
    "profile_hash",
    "profile_id",
    "provider_binding",
    "receipt_hash",
    "source_calibration_evaluation_hash",
    "status",
    "threshold",
}
_HOLDOUT_CHECK_FIELDS = {
    "false_ready_rate_within_limit",
    "fixed_threshold_evaluated",
    "package_auc_within_limit",
    "profile_selection_not_performed",
    "ready_recall_within_limit",
    "runtime_activation_prohibited",
    "threshold_selection_not_performed",
}


class AnswerSupportProviderRevisionAdmissionError(ValueError):
    pass


def build_provider_revision_evaluation(
    collection: Mapping[str, Any],
    dataset_cases: Sequence[Mapping[str, Any]],
    *,
    activation_bundle: Mapping[str, Any],
    source_collection_hash: str,
) -> dict[str, Any]:
    """Evaluate the frozen profile and threshold on a new provider revision."""
    normalized = validate_answer_support_calibration_collection(collection)
    candidate_profile = _candidate_profile(activation_bundle)
    scoring_profile = canonical_answer_support_scoring_profile()
    target_binding = _binding(normalized.get("provider_binding"), "target binding")
    _require_canonical_target(target_binding)
    _require_stable_request_semantics(
        _binding(candidate_profile.get("provider_binding"), "source binding"),
        target_binding,
    )

    samples = build_answer_support_nested_samples(normalized, dataset_cases)
    scores = [
        {
            "sample_id": sample["sample_id"],
            "expected_ready": sample["expected_ready"],
            "score": _score_features(sample["features"]),
        }
        for sample in samples
    ]
    threshold_evaluation = evaluate_binary_score_calibration(
        scores,
        dataset_id=(
            f"{candidate_profile['dataset']['dataset_id']}:"
            "qwen3-8-answer-support-revision-admission"
        ),
        constraints=_CONSTRAINTS,
    )
    threshold = _bounded(
        threshold_evaluation.get("selected_threshold"), "selected_threshold"
    )
    raw_metrics = _mapping(
        threshold_evaluation.get("selected_metrics"), "metrics"
    )
    ready_recall = _bounded(raw_metrics.get("ready_recall"), "ready_recall")
    ready_precision = _bounded(
        raw_metrics.get("ready_precision"), "ready_precision"
    )
    metrics = {
        "balanced_accuracy": _bounded(
            raw_metrics.get("balanced_accuracy"), "balanced_accuracy"
        ),
        "false_ready_rate": _bounded(
            raw_metrics.get("false_ready_rate"), "false_ready_rate"
        ),
        "ready_f1": _f1(ready_precision, ready_recall),
        "ready_recall": ready_recall,
    }
    dataset = _mapping(normalized.get("dataset"), "dataset")
    checks = {
        "balanced_accuracy_within_limit": (
            metrics["balanced_accuracy"] >= _MINIMUM_BALANCED_ACCURACY
        ),
        "candidate_count_complete": (
            dataset.get("candidate_count") == _EXPECTED_CANDIDATE_COUNT
        ),
        "fixed_profile_preserved": (
            scoring_profile.get("profile_id")
            == "answer-support-contradiction-aware-v2"
        ),
        "holdout_remained_sealed": (
            dataset.get("partition") == "CALIBRATION"
            and dataset.get("holdout_status") == "SEALED_NOT_ACCESSED"
        ),
        "package_count_complete": (
            dataset.get("package_count") == _EXPECTED_PACKAGE_COUNT
        ),
        "ready_f1_within_limit": metrics["ready_f1"] >= _MINIMUM_READY_F1,
        "threshold_selected_from_calibration": (
            threshold_evaluation.get("selected_threshold") == threshold
        ),
        "threshold_constraints_satisfied": (
            threshold_evaluation.get("status") == "PASSED"
        ),
    }
    evaluation: dict[str, Any] = {
        "candidate_count": int(dataset.get("candidate_count", 0)),
        "checks": checks,
        "dataset_id": str(dataset.get("dataset_id", "")),
        "dataset_sha256": _hash_ref(
            _as_hash_ref(dataset.get("dataset_sha256")), "dataset_sha256"
        ),
        "evaluation_schema_version": REVISION_EVALUATION_SCHEMA_VERSION,
        "metrics": metrics,
        "package_count": int(dataset.get("package_count", 0)),
        "partition": str(dataset.get("partition", "")),
        "profile_hash": _hash_ref(scoring_profile.get("profile_hash"), "profile_hash"),
        "profile_id": str(scoring_profile.get("profile_id", "")),
        "source_collection_hash": _hash_ref(
            source_collection_hash, "source_collection_hash"
        ),
        "status": "PASS" if all(checks.values()) else "FAIL",
        "target_collection_hash": _hash_ref(
            normalized.get("collection_hash"), "target_collection_hash"
        ),
        "threshold": threshold,
    }
    evaluation["evaluation_hash"] = semantic_sha256_hash_ref(evaluation)
    return evaluation


def build_provider_revision_admission(
    evaluation: Mapping[str, Any],
    holdout_evaluation: Mapping[str, Any],
    *,
    activation_bundle: Mapping[str, Any],
    decided_at: str,
) -> dict[str, Any]:
    normalized_evaluation = validate_provider_revision_evaluation(
        evaluation,
        activation_bundle=activation_bundle,
    )
    if normalized_evaluation["status"] != "PASS":
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision calibration did not pass admission."
        )
    normalized_holdout = validate_provider_revision_holdout(
        holdout_evaluation,
        activation_bundle=activation_bundle,
        calibration_evaluation=normalized_evaluation,
    )
    source = _binding(
        _candidate_profile(activation_bundle).get("provider_binding"),
        "source binding",
    )
    target = {
        "deployment_id": CANONICAL_GENERATION_BINDING.deployment_id,
        "model_revision": CANONICAL_GENERATION_BINDING.model_revision,
        "provider_alias": CANONICAL_GENERATION_BINDING.alias,
        "provider_type": source["provider_type"],
        "request_profile_id": source["request_profile_id"],
        "score_semantics_id": source["score_semantics_id"],
    }
    admission: dict[str, Any] = {
        "admission_schema_version": REVISION_ADMISSION_SCHEMA_VERSION,
        "calibration_evaluation": normalized_evaluation,
        "decided_at": _required_text(decided_at, "decided_at"),
        "holdout_accessed": True,
        "holdout_evaluation": normalized_holdout,
        "model_artifact_changed": True,
        "operator_decision": (
            "QWEN3_8_ANSWER_SUPPORT_REVISION_ADMISSION_APPROVED"
        ),
        "request_profile_changed": False,
        "scope": "MODEL_REVISION_CALIBRATION_ONLY",
        "score_semantics_changed": False,
        "source_activation_bundle_hash": _hash_ref(
            activation_bundle.get("bundle_hash"), "source_activation_bundle_hash"
        ),
        "source_provider_binding": source,
        "status": "APPROVED",
        "target_provider_binding": target,
        "threshold_reuse_authorized": False,
    }
    admission["runtime_profile_hash"] = _runtime_profile_hash(
        normalized_evaluation,
        normalized_holdout,
        target,
    )
    admission["admission_hash"] = semantic_sha256_hash_ref(admission)
    return admission


def build_provider_revision_holdout(
    evaluation: Mapping[str, Any],
    receipt: Mapping[str, Any],
    *,
    activation_bundle: Mapping[str, Any],
    calibration_evaluation: Mapping[str, Any],
) -> dict[str, Any]:
    calibration = validate_provider_revision_evaluation(
        calibration_evaluation,
        activation_bundle=activation_bundle,
    )
    candidate = _mapping(evaluation.get("candidate"), "holdout candidate")
    holdout_dataset = _mapping(evaluation.get("dataset"), "holdout dataset")
    provider = _binding(evaluation.get("provider_binding"), "holdout provider")
    _require_canonical_target(provider)
    metrics_raw = _mapping(evaluation.get("metrics"), "holdout metrics")
    metrics = {
        field: _bounded(metrics_raw.get(field), field)
        for field in sorted(_METRIC_FIELDS)
    }
    checks = _exact_mapping(
        evaluation.get("checks"), _HOLDOUT_CHECK_FIELDS, "holdout checks"
    )
    terminal_receipt = dict(_mapping(receipt, "holdout receipt"))
    receipt_hash = _hash_ref(terminal_receipt.pop("receipt_hash", None), "receipt_hash")
    if semantic_sha256_hash_ref(terminal_receipt) != receipt_hash:
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision holdout receipt hash is invalid."
        )
    supplement = load_revision_holdout_dataset()
    if (
        terminal_receipt.get("status") != "PASS"
        or terminal_receipt.get("attempt_number") != 1
        or terminal_receipt.get("provider_evaluation_count")
        != supplement["package_count"]
        or terminal_receipt.get("provider_http_request_count")
        != supplement["package_count"]
        or terminal_receipt.get("dataset_file_sha256")
        != supplement["dataset_file_sha256"]
        or terminal_receipt.get("dataset_semantic_sha256")
        != supplement["dataset_semantic_sha256"]
        or terminal_receipt.get("evaluation_hash")
        != evaluation.get("evaluation_hash")
    ):
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision holdout receipt is not admissible."
        )
    holdout: dict[str, Any] = {
        "candidate_count": int(holdout_dataset.get("candidate_count", 0)),
        "checks": checks,
        "collection_hash": _hash_ref(
            evaluation.get("collection_hash"), "collection_hash"
        ),
        "dataset_id": str(holdout_dataset.get("dataset_id", "")),
        "dataset_sha256": _hash_ref(
            holdout_dataset.get("dataset_sha256"), "dataset_sha256"
        ),
        "holdout_schema_version": REVISION_HOLDOUT_SCHEMA_VERSION,
        "metrics": metrics,
        "package_auc": _bounded(evaluation.get("package_auc"), "package_auc"),
        "package_count": int(holdout_dataset.get("package_count", 0)),
        "partition": str(holdout_dataset.get("partition", "")),
        "profile_hash": _hash_ref(candidate.get("profile_hash"), "profile_hash"),
        "profile_id": str(candidate.get("profile_id", "")),
        "provider_binding": provider,
        "receipt_hash": receipt_hash,
        "source_calibration_evaluation_hash": calibration["evaluation_hash"],
        "status": str(evaluation.get("status", "")),
        "threshold": _bounded(candidate.get("threshold"), "threshold"),
    }
    holdout["evaluation_hash"] = semantic_sha256_hash_ref(holdout)
    return validate_provider_revision_holdout(
        holdout,
        activation_bundle=activation_bundle,
        calibration_evaluation=calibration,
    )


def load_provider_revision_admission(
    path: Path,
    *,
    activation_bundle: Mapping[str, Any],
) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AnswerSupportProviderRevisionAdmissionError(
            "The answer-support provider revision admission is unavailable."
        ) from exc
    return validate_provider_revision_admission(
        value,
        activation_bundle=activation_bundle,
    )


def validate_provider_revision_admission(
    value: object,
    *,
    activation_bundle: Mapping[str, Any],
) -> dict[str, Any]:
    admission = _exact_mapping(value, _ADMISSION_FIELDS, "revision admission")
    supplied_hash = _hash_ref(admission.pop("admission_hash"), "admission_hash")
    if semantic_sha256_hash_ref(admission) != supplied_hash:
        raise AnswerSupportProviderRevisionAdmissionError(
            "The answer-support provider revision admission hash is invalid."
        )
    if (
        admission.get("admission_schema_version")
        != REVISION_ADMISSION_SCHEMA_VERSION
        or admission.get("status") != "APPROVED"
        or admission.get("scope") != "MODEL_REVISION_CALIBRATION_ONLY"
        or admission.get("operator_decision")
        != "QWEN3_8_ANSWER_SUPPORT_REVISION_ADMISSION_APPROVED"
        or admission.get("model_artifact_changed") is not True
        or admission.get("request_profile_changed") is not False
        or admission.get("score_semantics_changed") is not False
        or admission.get("holdout_accessed") is not True
        or admission.get("threshold_reuse_authorized") is not False
    ):
        raise AnswerSupportProviderRevisionAdmissionError(
            "The answer-support provider revision admission is not approved."
        )
    bundle_hash = _hash_ref(
        admission.get("source_activation_bundle_hash"),
        "source_activation_bundle_hash",
    )
    if bundle_hash != activation_bundle.get("bundle_hash"):
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision admission does not bind the active bundle."
        )
    source = _binding(admission.get("source_provider_binding"), "source binding")
    target = _binding(admission.get("target_provider_binding"), "target binding")
    calibrated = _binding(
        _candidate_profile(activation_bundle).get("provider_binding"),
        "calibrated binding",
    )
    if source != calibrated:
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision source does not match the calibrated binding."
        )
    _require_stable_request_semantics(source, target)
    if source["model_revision"] == target["model_revision"]:
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision admission must change the model revision."
        )
    _require_canonical_target(target)
    evaluation = validate_provider_revision_evaluation(
        admission.get("calibration_evaluation"),
        activation_bundle=activation_bundle,
    )
    if evaluation["status"] != "PASS":
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision calibration is not admitted."
        )
    holdout = validate_provider_revision_holdout(
        admission.get("holdout_evaluation"),
        activation_bundle=activation_bundle,
        calibration_evaluation=evaluation,
    )
    runtime_profile_hash = _hash_ref(
        admission.get("runtime_profile_hash"), "runtime_profile_hash"
    )
    if runtime_profile_hash != _runtime_profile_hash(evaluation, holdout, target):
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision runtime profile hash is invalid."
        )
    admission.update(
        {
            "admission_hash": supplied_hash,
            "calibration_evaluation": evaluation,
            "holdout_evaluation": holdout,
            "runtime_profile_hash": runtime_profile_hash,
            "source_activation_bundle_hash": bundle_hash,
            "source_provider_binding": source,
            "target_provider_binding": target,
        }
    )
    return admission


def validate_provider_revision_evaluation(
    value: object,
    *,
    activation_bundle: Mapping[str, Any],
) -> dict[str, Any]:
    evaluation = _exact_mapping(value, _EVALUATION_FIELDS, "revision evaluation")
    supplied_hash = _hash_ref(
        evaluation.pop("evaluation_hash"), "evaluation_hash"
    )
    if semantic_sha256_hash_ref(evaluation) != supplied_hash:
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision evaluation hash is invalid."
        )
    candidate_profile = _candidate_profile(activation_bundle)
    dataset = _mapping(candidate_profile.get("dataset"), "candidate dataset")
    scoring_profile = canonical_answer_support_scoring_profile()
    checks = _exact_mapping(evaluation.get("checks"), _CHECK_FIELDS, "checks")
    metrics_raw = _exact_mapping(
        evaluation.get("metrics"), _METRIC_FIELDS, "metrics"
    )
    metrics = {
        field: _bounded(metrics_raw.get(field), field)
        for field in sorted(_METRIC_FIELDS)
    }
    if (
        evaluation.get("evaluation_schema_version")
        != REVISION_EVALUATION_SCHEMA_VERSION
        or evaluation.get("status") != "PASS"
        or evaluation.get("partition") != "CALIBRATION"
        or evaluation.get("package_count") != _EXPECTED_PACKAGE_COUNT
        or evaluation.get("candidate_count") != _EXPECTED_CANDIDATE_COUNT
        or evaluation.get("dataset_id") != dataset.get("dataset_id")
        or _hash_ref(evaluation.get("dataset_sha256"), "dataset_sha256")
        != _hash_ref(dataset.get("dataset_semantic_sha256"), "dataset_semantic_sha256")
        or evaluation.get("profile_id") != scoring_profile.get("profile_id")
        or _hash_ref(evaluation.get("profile_hash"), "profile_hash")
        != _hash_ref(scoring_profile.get("profile_hash"), "profile_hash")
        or set(checks.values()) != {True}
        or metrics["false_ready_rate"] > _CONSTRAINTS.maximum_false_ready_rate
        or metrics["ready_recall"] < _CONSTRAINTS.minimum_ready_recall
        or metrics["balanced_accuracy"] < _MINIMUM_BALANCED_ACCURACY
        or metrics["ready_f1"] < _MINIMUM_READY_F1
    ):
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision evaluation is not admissible."
        )
    evaluation["source_collection_hash"] = _hash_ref(
        evaluation.get("source_collection_hash"), "source_collection_hash"
    )
    evaluation["target_collection_hash"] = _hash_ref(
        evaluation.get("target_collection_hash"), "target_collection_hash"
    )
    evaluation["dataset_sha256"] = _hash_ref(
        evaluation.get("dataset_sha256"), "dataset_sha256"
    )
    evaluation["profile_hash"] = _hash_ref(
        evaluation.get("profile_hash"), "profile_hash"
    )
    evaluation["metrics"] = metrics
    evaluation["checks"] = checks
    evaluation["evaluation_hash"] = supplied_hash
    return evaluation


def validate_provider_revision_holdout(
    value: object,
    *,
    activation_bundle: Mapping[str, Any],
    calibration_evaluation: Mapping[str, Any],
) -> dict[str, Any]:
    holdout = _exact_mapping(value, _HOLDOUT_FIELDS, "revision holdout")
    supplied_hash = _hash_ref(holdout.pop("evaluation_hash"), "evaluation_hash")
    if semantic_sha256_hash_ref(holdout) != supplied_hash:
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision holdout hash is invalid."
        )
    calibration = validate_provider_revision_evaluation(
        calibration_evaluation,
        activation_bundle=activation_bundle,
    )
    supplement = load_revision_holdout_dataset()
    checks = _exact_mapping(
        holdout.get("checks"), _HOLDOUT_CHECK_FIELDS, "holdout checks"
    )
    metrics_raw = _exact_mapping(
        holdout.get("metrics"), _METRIC_FIELDS, "holdout metrics"
    )
    metrics = {
        field: _bounded(metrics_raw.get(field), field)
        for field in sorted(_METRIC_FIELDS)
    }
    provider = _binding(holdout.get("provider_binding"), "holdout provider")
    _require_canonical_target(provider)
    if (
        holdout.get("holdout_schema_version") != REVISION_HOLDOUT_SCHEMA_VERSION
        or holdout.get("status") != "HOLDOUT_ADMITTED"
        or holdout.get("partition") != "HOLDOUT"
        or holdout.get("package_count") != supplement["package_count"]
        or holdout.get("candidate_count") != supplement["candidate_count"]
        or holdout.get("dataset_id") != supplement["dataset_id"]
        or _hash_ref(holdout.get("dataset_sha256"), "dataset_sha256")
        != supplement["dataset_semantic_sha256"]
        or holdout.get("profile_id") != calibration.get("profile_id")
        or _hash_ref(holdout.get("profile_hash"), "profile_hash")
        != calibration.get("profile_hash")
        or _bounded(holdout.get("threshold"), "threshold")
        != calibration.get("threshold")
        or _hash_ref(
            holdout.get("source_calibration_evaluation_hash"),
            "source_calibration_evaluation_hash",
        )
        != calibration.get("evaluation_hash")
        or set(checks.values()) != {True}
        or metrics["false_ready_rate"] > _CONSTRAINTS.maximum_false_ready_rate
        or metrics["ready_recall"] < _CONSTRAINTS.minimum_ready_recall
        or _bounded(holdout.get("package_auc"), "package_auc") < 0.8
    ):
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision holdout is not admissible."
        )
    holdout["collection_hash"] = _hash_ref(
        holdout.get("collection_hash"), "collection_hash"
    )
    holdout["dataset_sha256"] = _hash_ref(
        holdout.get("dataset_sha256"), "dataset_sha256"
    )
    holdout["profile_hash"] = _hash_ref(
        holdout.get("profile_hash"), "profile_hash"
    )
    holdout["receipt_hash"] = _hash_ref(
        holdout.get("receipt_hash"), "receipt_hash"
    )
    holdout["source_calibration_evaluation_hash"] = _hash_ref(
        holdout.get("source_calibration_evaluation_hash"),
        "source_calibration_evaluation_hash",
    )
    holdout["provider_binding"] = provider
    holdout["metrics"] = metrics
    holdout["checks"] = checks
    holdout["evaluation_hash"] = supplied_hash
    return holdout


def _runtime_profile_hash(
    calibration: Mapping[str, Any],
    holdout: Mapping[str, Any],
    target: Mapping[str, Any],
) -> str:
    return semantic_sha256_hash_ref(
        {
            "lineage_profile_hash": calibration["profile_hash"],
            "profile_id": calibration["profile_id"],
            "provider_binding": dict(target),
            "threshold": calibration["threshold"],
            "calibration_evaluation_hash": calibration["evaluation_hash"],
            "holdout_evaluation_hash": holdout["evaluation_hash"],
        }
    )


def _score_features(features: Mapping[str, Any]) -> float:
    values = _mapping(features, "features")
    normalized = {
        field: _bounded(values.get(field), field) for field in FEATURE_FIELDS
    }
    return round(
        sum(normalized[field] * FEATURE_WEIGHTS[field] for field in FEATURE_FIELDS),
        12,
    )


def _candidate_profile(activation_bundle: Mapping[str, Any]) -> Mapping[str, Any]:
    return _mapping(
        _mapping(
            activation_bundle.get("readiness_manifest"), "readiness manifest"
        ).get("candidate_profile"),
        "candidate profile",
    )


def _require_stable_request_semantics(
    source: Mapping[str, str], target: Mapping[str, str]
) -> None:
    for field in (
        "provider_alias",
        "provider_type",
        "request_profile_id",
        "score_semantics_id",
    ):
        if source[field] != target[field]:
            raise AnswerSupportProviderRevisionAdmissionError(
                "Provider revision changed admitted request semantics."
            )


def _require_canonical_target(target: Mapping[str, str]) -> None:
    if (
        target["model_revision"] != CANONICAL_GENERATION_BINDING.model_revision
        or target["deployment_id"] != CANONICAL_GENERATION_BINDING.deployment_id
        or target["provider_alias"] != CANONICAL_GENERATION_BINDING.alias
    ):
        raise AnswerSupportProviderRevisionAdmissionError(
            "The provider revision target is not the canonical generation binding."
        )


def _binding(value: object, label: str) -> dict[str, str]:
    binding = _exact_mapping(value, _BINDING_FIELDS, label)
    normalized = {}
    for field in sorted(_BINDING_FIELDS):
        normalized[field] = _required_text(binding.get(field), f"{label} {field}")
    return normalized


def _mapping(value: object, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise AnswerSupportProviderRevisionAdmissionError(
            f"{label} must be an object."
        )
    return value


def _exact_mapping(value: object, fields: set[str], label: str) -> dict[str, Any]:
    normalized = dict(_mapping(value, label))
    if set(normalized) != fields:
        raise AnswerSupportProviderRevisionAdmissionError(
            f"{label} fields are invalid."
        )
    return normalized


def _hash_ref(value: object, label: str) -> str:
    try:
        return validate_hash_ref(str(value))
    except (TypeError, ValueError) as exc:
        raise AnswerSupportProviderRevisionAdmissionError(
            f"{label} is invalid."
        ) from exc


def _as_hash_ref(value: object) -> str:
    text = str(value).strip()
    return text if text.startswith("sha256:") else f"sha256:{text}"


def _required_text(value: object, label: str) -> str:
    text = str(value).strip()
    if not text:
        raise AnswerSupportProviderRevisionAdmissionError(f"{label} is required.")
    return text


def _bounded(value: object, label: str) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise AnswerSupportProviderRevisionAdmissionError(
            f"{label} is invalid."
        ) from exc
    if not isfinite(numeric) or not 0.0 <= numeric <= 1.0:
        raise AnswerSupportProviderRevisionAdmissionError(
            f"{label} is out of range."
        )
    return numeric


def _f1(precision: float, recall: float) -> float:
    denominator = precision + recall
    if denominator == 0.0:
        return 0.0
    return round(2.0 * precision * recall / denominator, 8)
