#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "services" / "_shared",
    ROOT / "services" / "nex-cx",
    ROOT / "services" / "nex-mo",
    ROOT / "scripts" / "quality",
    ROOT / "scripts" / "smoke",
):
    sys.path.insert(0, str(path))

from check_retrieval_calibration_v4_dataset import (
    DEFAULT_DATASET_PATH,
    check_retrieval_calibration_v4_dataset,
)
from nex_cx.retrieval_answer_support_collection import (
    collect_answer_support_calibration,
    validate_answer_support_calibration_collection,
)
from nex_cx.retrieval_answer_support_controlled_activation import (
    DEFAULT_ACTIVATION_BUNDLE_PATH,
    load_controlled_activation_bundle,
)
from nex_cx.retrieval_answer_support_provider_revision_admission import (
    build_provider_revision_evaluation,
    validate_provider_revision_evaluation,
)
from nex_mo import remote_provider
from nex_runtime.canonical_generation_binding import (
    CANONICAL_GENERATION_BINDING,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from run_gb2_s20qpi_answer_support_calibration_collection import (
    DEFAULT_SOURCE,
    DESIGN_PATH,
    EXPECTED_CANDIDATES,
    EXPECTED_PACKAGES,
    MAXIMUM_PROVIDER_CONCURRENCY,
    REQUEST_PROFILE_PATH,
    _calibration_cases,
    _holdout_guarded_requester,
    _source_alignment,
)
from run_protected_dgx_live_profile import (
    protected_dgx_vllm_profile_defaults,
)

SCHEMA_VERSION = "w80_ca00m9b_answer_support_revision_admission.v1"
SLICE_ID = "W80-CA00M.9B"
SMOKE_ENV = "NEX_W80_CA00M9B_ANSWER_SUPPORT_REVISION_ADMISSION"
DECIDED_AT_ENV = "NEX_W80_CA00M9B_DECIDED_AT"
REUSE_COLLECTION_ENV = "NEX_W80_CA00M9B_REUSE_COLLECTION"
SOURCE_COLLECTION_PATH = (
    ROOT / "reports/live/gb2_ca00_s20qpi_answer_support_calibration_collection.json"
)
DEFAULT_REPORT_PATH = (
    ROOT / "reports/live/w80_ca00m9b_qwen38_answer_support_revision_admission.json"
)
DEFAULT_THRESHOLD_FREEZE_PATH = (
    ROOT / "reports/live/w80_ca00m9b_qwen38_answer_support_threshold_freeze.v1.json"
)
TARGET_COLLECTION_PATH = (
    ROOT / "reports/live/w80_ca00m9b_qwen38_answer_support_calibration_collection.json"
)


def run_w80_ca00m9b_qwen38_answer_support_revision_admission(
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    env = dict(environ if environ is not None else os.environ)
    if env.get(SMOKE_ENV) != "1":
        return {
            "evidence_schema_version": SCHEMA_VERSION,
            "slice_id": SLICE_ID,
            "status": "SKIPPED",
            "skip_reason": f"{SMOKE_ENV} is not enabled.",
        }
    effective_env = {
        **protected_dgx_vllm_profile_defaults(),
        **env,
        "NEX_MO_PROVIDER_MODE": "live",
    }
    issues = _configuration_issues(effective_env)
    if issues:
        return _failure(
            "configuration_invalid",
            detail=issues,
        )
    failure_stage = "load_activation"
    evaluation: Mapping[str, Any] | None = None
    try:
        activation = load_controlled_activation_bundle(
            DEFAULT_ACTIVATION_BUNDLE_PATH
        )
        failure_stage = "load_dataset_and_source"
        dataset = _load_json(DEFAULT_DATASET_PATH)
        source_collection_report = _load_json(SOURCE_COLLECTION_PATH)
        source_collection = _mapping(
            source_collection_report.get("collection"), "source collection"
        )
        retrieval_source = _load_json(DEFAULT_SOURCE)
        failure_stage = "dataset_admission"
        dataset_admission = check_retrieval_calibration_v4_dataset()
        calibration, holdout_values = _calibration_cases(dataset)
        failure_stage = "source_alignment"
        source_alignment = _source_alignment(
            retrieval_source,
            calibration,
            dataset_admission,
        )
        reuse_collection = env.get(REUSE_COLLECTION_ENV) == "1"
        if reuse_collection:
            failure_stage = "load_reusable_collection"
            target_collection = validate_answer_support_calibration_collection(
                _load_json(TARGET_COLLECTION_PATH)
            )
            evaluation_count = 0
            request_counts = {"total": 0, "generation": 0, "holdout_blocked": 0}
        else:
            guarded_requester, request_counts = _holdout_guarded_requester(
                None,
                holdout_values=holdout_values,
                environ=effective_env,
            )
            evaluation_count = 0
            evaluation_count_lock = Lock()

            def evaluate(payload, request_id, trace_id):
                nonlocal evaluation_count
                with evaluation_count_lock:
                    evaluation_count += 1
                return remote_provider.execute_remote_generation_request(
                    dict(payload),
                    request_id=request_id,
                    trace_id=trace_id,
                    environ=effective_env,
                    requester=guarded_requester,
                )

            failure_stage = "live_collection"
            target_collection = validate_answer_support_calibration_collection(
                collect_answer_support_calibration(
                    calibration,
                    dataset_id=str(dataset_admission["dataset_id"]),
                    dataset_sha256=str(dataset_admission["dataset_sha256"]),
                    design=_load_json(DESIGN_PATH),
                    profile=_load_json(REQUEST_PROFILE_PATH),
                    artifact_revision=CANONICAL_GENERATION_BINDING.model_revision,
                    artifact_evidence_hash=semantic_sha256_hash_ref(
                        asdict(CANONICAL_GENERATION_BINDING)
                    ),
                    source_retrieval_evidence_hash=semantic_sha256_hash_ref(
                        retrieval_source
                    ),
                    evaluator=evaluate,
                    maximum_concurrency=MAXIMUM_PROVIDER_CONCURRENCY,
                )
            )
            if (
                evaluation_count != EXPECTED_PACKAGES
                or target_collection["dataset"]["candidate_count"]
                != EXPECTED_CANDIDATES
                or request_counts["holdout_blocked"] != 0
            ):
                raise ValueError("live collection accounting is incomplete")
            TARGET_COLLECTION_PATH.parent.mkdir(parents=True, exist_ok=True)
            TARGET_COLLECTION_PATH.write_text(
                f"{json.dumps(target_collection, indent=2, sort_keys=True)}\n",
                encoding="utf-8",
            )
        failure_stage = "fixed_threshold_evaluation"
        evaluation = build_provider_revision_evaluation(
            target_collection,
            _cases(dataset),
            activation_bundle=activation,
            source_collection_hash=str(source_collection.get("collection_hash", "")),
        )
        failure_stage = "threshold_freeze"
        evaluation = validate_provider_revision_evaluation(
            evaluation,
            activation_bundle=activation,
        )
        threshold_freeze = _threshold_freeze(
            evaluation,
            activation_bundle=activation,
            decided_at=env.get(DECIDED_AT_ENV)
            or datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        )
    except (KeyError, OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        detail: dict[str, Any] = {
            "exception": exc.__class__.__name__,
            "stage": failure_stage,
        }
        if evaluation is not None:
            detail["evaluation_status"] = evaluation.get("status")
            detail["checks"] = evaluation.get("checks")
            detail["metrics"] = evaluation.get("metrics")
        return _failure(
            "revision_admission_failed",
            detail=detail,
        )
    return {
        "evidence_schema_version": SCHEMA_VERSION,
        "slice_id": SLICE_ID,
        "status": "PASS",
        "decision": "QWEN3_8_ANSWER_SUPPORT_THRESHOLD_FROZEN_HOLDOUT_REQUIRED",
        "provider_http_request_counts": request_counts,
        "provider_evaluation_count": evaluation_count,
        "live_collection_reused": reuse_collection,
        "collection_hash": target_collection.get("collection_hash"),
        "source_alignment": source_alignment,
        "evaluation": evaluation,
        "threshold_freeze": threshold_freeze,
        "holdout_reexecuted": False,
        "database_calls": 0,
        "runtime_activation_performed": False,
        "secret_included": False,
    }


def _threshold_freeze(
    evaluation: Mapping[str, Any],
    *,
    activation_bundle: Mapping[str, Any],
    decided_at: str,
) -> dict[str, Any]:
    candidate = activation_bundle["readiness_manifest"]["candidate_profile"]
    source = candidate["provider_binding"]
    value: dict[str, Any] = {
        "freeze_schema_version": "cx_answer_support_revision_threshold_freeze.v1",
        "status": "FROZEN_PRE_HOLDOUT",
        "decided_at": decided_at,
        "source_activation_bundle_hash": activation_bundle["bundle_hash"],
        "calibration_evaluation_hash": evaluation["evaluation_hash"],
        "target_collection_hash": evaluation["target_collection_hash"],
        "profile_id": evaluation["profile_id"],
        "profile_hash": evaluation["profile_hash"],
        "threshold": evaluation["threshold"],
        "provider_binding": {
            "deployment_id": CANONICAL_GENERATION_BINDING.deployment_id,
            "model_revision": CANONICAL_GENERATION_BINDING.model_revision,
            "provider_alias": CANONICAL_GENERATION_BINDING.alias,
            "provider_type": source["provider_type"],
            "request_profile_id": source["request_profile_id"],
            "score_semantics_id": source["score_semantics_id"],
        },
        "holdout_protocol": {
            "execution_mode": "REVISION_SPECIFIC_ONE_SHOT_HOLDOUT",
            "expected_provider_evaluations": 40,
            "maximum_concurrency": 4,
            "maximum_execution_attempts": 1,
            "provider_request_retry_permitted": False,
            "profile_change_permitted": False,
            "threshold_reselection_permitted": False,
            "runtime_activation_permitted": False,
        },
    }
    value["freeze_hash"] = semantic_sha256_hash_ref(value)
    return value


def _configuration_issues(environ: Mapping[str, str]) -> list[str]:
    issues = []
    if not (
        environ.get("NEX_MO_VLLM_CHAT_COMPLETIONS_URL")
        or environ.get("NEX_MO_VLLM_BASE_URL")
    ):
        issues.append("generation_endpoint")
    for key in (
        "NEX_MO_VLLM_API_KEY",
        "NEX_MO_VLLM_MODEL",
        "NEX_MO_VLLM_MODEL_REVISION",
        "NEX_MO_VLLM_DEPLOYMENT_ID",
    ):
        if not environ.get(key):
            issues.append(key)
    expected = {
        "NEX_MO_VLLM_MODEL": CANONICAL_GENERATION_BINDING.model_name,
        "NEX_MO_VLLM_MODEL_REVISION": CANONICAL_GENERATION_BINDING.model_revision,
        "NEX_MO_VLLM_DEPLOYMENT_ID": CANONICAL_GENERATION_BINDING.deployment_id,
    }
    for key, value in expected.items():
        if environ.get(key) != value:
            issues.append(f"{key}_canonical_mismatch")
    return sorted(set(issues))


def _cases(dataset: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    cases = dataset.get("cases")
    if not isinstance(cases, list) or not all(
        isinstance(case, Mapping) for case in cases
    ):
        raise TypeError("Dataset v4 cases are invalid")
    return cases


def _load_json(path: Path) -> Mapping[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    return _mapping(value, str(path))


def _mapping(value: object, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError(f"{label} is invalid")
    return value


def _failure(code: str, *, detail: object | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "evidence_schema_version": SCHEMA_VERSION,
        "slice_id": SLICE_ID,
        "status": "FAIL",
        "failure_code": code,
        "secret_included": False,
    }
    if detail is not None:
        result["failure_detail"] = detail
    return result


def summary_line(result: Mapping[str, Any]) -> str:
    status = str(result.get("status", "FAIL")).lower()
    if status == "pass":
        metrics = _mapping(
            _mapping(result.get("evaluation"), "evaluation").get("metrics"),
            "metrics",
        )
        return (
            "w80_ca00m9b_answer_support_revision_admission=pass "
            f"provider_calls={result.get('provider_evaluation_count')} "
            f"balanced_accuracy={metrics.get('balanced_accuracy')} "
            f"ready_recall={metrics.get('ready_recall')} "
            f"false_ready_rate={metrics.get('false_ready_rate')} "
            "holdout=sealed"
        )
    if status == "skipped":
        return "w80_ca00m9b_answer_support_revision_admission=skipped"
    return (
        "w80_ca00m9b_answer_support_revision_admission=fail "
        f"reason={result.get('failure_code', 'unknown')}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument(
        "--threshold-output", type=Path, default=DEFAULT_THRESHOLD_FREEZE_PATH
    )
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    result = run_w80_ca00m9b_qwen38_answer_support_revision_admission()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        f"{json.dumps(result, indent=2, sort_keys=True)}\n", encoding="utf-8"
    )
    threshold_freeze = result.get("threshold_freeze")
    if result.get("status") == "PASS" and isinstance(threshold_freeze, Mapping):
        args.threshold_output.parent.mkdir(parents=True, exist_ok=True)
        args.threshold_output.write_text(
            f"{json.dumps(dict(threshold_freeze), indent=2, sort_keys=True)}\n",
            encoding="utf-8",
        )
    print(summary_line(result) if args.summary else json.dumps(result, indent=2))
    return 0 if result.get("status") in {"PASS", "SKIPPED"} else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
