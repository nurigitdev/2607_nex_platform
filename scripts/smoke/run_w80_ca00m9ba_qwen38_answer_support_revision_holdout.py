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

from nex_cx.retrieval_answer_support_canonical_profile import (
    canonical_answer_support_scoring_profile,
)
from nex_cx.retrieval_answer_support_controlled_activation import (
    DEFAULT_ACTIVATION_BUNDLE_PATH,
    load_controlled_activation_bundle,
)
from nex_cx.retrieval_answer_support_holdout_execution import (
    build_holdout_receipt_reservation,
    collect_answer_support_holdout,
    complete_holdout_receipt,
    evaluate_answer_support_holdout,
)
from nex_cx.retrieval_answer_support_provider_revision_admission import (
    build_provider_revision_admission,
    build_provider_revision_holdout,
    validate_provider_revision_evaluation,
)
from nex_cx.retrieval_answer_support_revision_holdout_dataset import (
    EXPECTED_PACKAGE_COUNT,
    load_revision_holdout_dataset,
)
from nex_mo import remote_provider
from nex_runtime.canonical_generation_binding import (
    CANONICAL_GENERATION_BINDING,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref
from run_gb2_s20qpq_one_shot_holdout import (
    _budgeted_requester,
    _replace_json,
    _write_exclusive_json,
)
from run_protected_dgx_live_profile import (
    protected_dgx_vllm_profile_defaults,
)

SCHEMA_VERSION = "w80_ca00m9ba_answer_support_revision_holdout.v1"
SLICE_ID = "W80-CA00M.9B-A"
SMOKE_ENV = "NEX_W80_CA00M9BA_ANSWER_SUPPORT_REVISION_HOLDOUT"
DECIDED_AT_ENV = "NEX_W80_CA00M9B_DECIDED_AT"
THRESHOLD_REPORT_PATH = (
    ROOT / "reports/live/w80_ca00m9b_qwen38_answer_support_revision_admission.json"
)
THRESHOLD_FREEZE_PATH = (
    ROOT / "reports/live/w80_ca00m9b_qwen38_answer_support_threshold_freeze.v1.json"
)
SIGNAL_DESIGN_PATH = (
    ROOT / "scripts/smoke/data/s136_answer_support_signal_v1_design.json"
)
REQUEST_PROFILE_PATH = (
    ROOT / "scripts/smoke/data/s136_answer_support_generation_profile_v1.json"
)
HOLDOUT_DESIGN_PATH = (
    ROOT / "scripts/smoke/data/s136_answer_support_holdout_one_shot_v1_design.json"
)
RECEIPT_PATH = (
    ROOT
    / "reports/live/w80_ca00m9ba_qwen38_answer_support_supplement_v2_holdout_receipt.json"
)
PRIOR_INCONCLUSIVE_RECEIPT_PATH = (
    ROOT
    / "reports/live/w80_ca00m9ba_qwen38_answer_support_supplement_holdout_receipt.json"
)
COLLECTION_PATH = (
    ROOT
    / "reports/live/w80_ca00m9ba_qwen38_answer_support_supplement_v2_collection.json"
)
DEFAULT_REPORT_PATH = (
    ROOT
    / "reports/live/w80_ca00m9ba_qwen38_answer_support_revision_supplement_v2_holdout.json"
)
DEFAULT_ADMISSION_PATH = (
    ROOT / "reports/live/w80_ca00m9b_answer_support_provider_revision_admission.v1.json"
)
MAXIMUM_CONCURRENCY = 1


def run_w80_ca00m9ba_qwen38_answer_support_revision_holdout(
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
    if RECEIPT_PATH.exists():
        return _failure("one_shot_authorization_already_consumed")
    effective_env = {
        **protected_dgx_vllm_profile_defaults(),
        **env,
        "NEX_MO_PROVIDER_MODE": "live",
        "NEX_MO_GENERATION_MAX_ATTEMPTS": "1",
    }
    issues = _configuration_issues(effective_env)
    if issues:
        return _failure("configuration_invalid", detail=issues)

    stage = "load_freeze"
    reservation: Mapping[str, Any] | None = None
    receipt_terminalized = False
    request_counts = {"total": 0, "generation": 0}
    evaluation_count = 0
    collection: Mapping[str, Any] | None = None
    try:
        activation = load_controlled_activation_bundle(DEFAULT_ACTIVATION_BUNDLE_PATH)
        threshold_report = _load(THRESHOLD_REPORT_PATH)
        calibration = validate_provider_revision_evaluation(
            _mapping(threshold_report.get("evaluation"), "calibration evaluation"),
            activation_bundle=activation,
        )
        threshold_freeze = _load(THRESHOLD_FREEZE_PATH)
        _validate_threshold_freeze(threshold_freeze, calibration)
        supplement = load_revision_holdout_dataset()
        prior_receipt = _load(PRIOR_INCONCLUSIVE_RECEIPT_PATH)
        prior_receipt_hash = _validate_prior_inconclusive_receipt(prior_receipt)
        holdout_cases = list(supplement["cases"])
        if len(holdout_cases) != EXPECTED_PACKAGE_COUNT:
            raise ValueError("HOLDOUT package scope drifted")
        canonical_profile = canonical_answer_support_scoring_profile()
        admission_constraints = _mapping(
            _load(HOLDOUT_DESIGN_PATH).get("admission"), "holdout admission"
        )
        freeze = _receipt_freeze(
            threshold_freeze,
            supplement,
            prior_receipt_hash=prior_receipt_hash,
        )
        reservation = build_holdout_receipt_reservation(
            freeze,
            started_at=_utc_now(),
        )
        _write_exclusive_json(RECEIPT_PATH, reservation)

        stage = "provider_holdout"
        request_lock = Lock()
        guarded = _budgeted_requester(
            None,
            environ=effective_env,
            counts=request_counts,
            maximum_requests=EXPECTED_PACKAGE_COUNT,
        )

        def evaluate_provider(payload, request_id, trace_id):
            nonlocal evaluation_count
            with request_lock:
                if evaluation_count >= EXPECTED_PACKAGE_COUNT:
                    raise ValueError("HOLDOUT provider evaluation budget exceeded")
                evaluation_count += 1
            return remote_provider.execute_remote_generation_request(
                dict(payload),
                request_id=request_id,
                trace_id=trace_id,
                environ=effective_env,
                requester=guarded,
            )

        collection = collect_answer_support_holdout(
            holdout_cases,
            dataset_id=str(supplement["dataset_id"]),
            dataset_sha256=str(supplement["dataset_semantic_sha256"]),
            design=_load(SIGNAL_DESIGN_PATH),
            profile=_load(REQUEST_PROFILE_PATH),
            artifact_revision=CANONICAL_GENERATION_BINDING.model_revision,
            artifact_evidence_hash=semantic_sha256_hash_ref(
                asdict(CANONICAL_GENERATION_BINDING)
            ),
            evaluator=evaluate_provider,
            maximum_concurrency=MAXIMUM_CONCURRENCY,
            request_namespace="w80ca00m9ba",
        )
        _replace_json(COLLECTION_PATH, collection)
        stage = "holdout_evaluation"
        evaluation = evaluate_answer_support_holdout(
            collection,
            holdout_cases,
            canonical_profile=canonical_profile,
            frozen_candidate={
                "profile_id": calibration["profile_id"],
                "profile_hash": calibration["profile_hash"],
                "threshold": calibration["threshold"],
            },
            admission=admission_constraints,
        )
        terminal = complete_holdout_receipt(
            reservation,
            terminal_status=str(evaluation["terminal_status"]),
            completed_at=_utc_now(),
            provider_evaluation_count=evaluation_count,
            provider_http_request_count=request_counts["generation"],
            evaluation_hash=str(evaluation["evaluation_hash"]),
        )
        _replace_json(RECEIPT_PATH, terminal)
        receipt_terminalized = True
        if evaluation["status"] != "HOLDOUT_ADMITTED":
            return {
                **_failure("revision_holdout_rejected"),
                "provider_evaluation_count": evaluation_count,
                "provider_http_request_counts": request_counts,
                "collection": collection,
                "evaluation": evaluation,
                "receipt": terminal,
                "runtime_activation_performed": False,
                "database_calls": 0,
            }
        holdout = build_provider_revision_holdout(
            evaluation,
            terminal,
            activation_bundle=activation,
            calibration_evaluation=calibration,
        )
        stage = "revision_admission"
        revision_admission = build_provider_revision_admission(
            calibration,
            holdout,
            activation_bundle=activation,
            decided_at=env.get(DECIDED_AT_ENV)
            or datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        )
    except Exception as exc:  # noqa: BLE001 - reservation must become terminal
        if (
            reservation is not None
            and RECEIPT_PATH.exists()
            and not receipt_terminalized
        ):
            terminal = complete_holdout_receipt(
                reservation,
                terminal_status="INCONCLUSIVE",
                completed_at=_utc_now(),
                provider_evaluation_count=evaluation_count,
                provider_http_request_count=request_counts["generation"],
                terminal_reason=exc.__class__.__name__,
            )
            _replace_json(RECEIPT_PATH, terminal)
        detail: dict[str, Any] = {
            "exception": exc.__class__.__name__,
            "stage": stage,
        }
        if collection is not None:
            detail["persisted_collection_hash"] = collection.get("collection_hash")
            detail["persisted_collection_path"] = str(COLLECTION_PATH.relative_to(ROOT))
        return _failure("revision_holdout_failed", detail=detail)

    return {
        "evidence_schema_version": SCHEMA_VERSION,
        "slice_id": SLICE_ID,
        "status": "PASS",
        "decision": "QWEN3_8_ANSWER_SUPPORT_REVISION_ADMITTED",
        "provider_evaluation_count": evaluation_count,
        "provider_http_request_counts": request_counts,
        "collection": collection,
        "evaluation": evaluation,
        "receipt": terminal,
        "holdout_evidence": holdout,
        "admission": revision_admission,
        "prior_inconclusive_receipt_hash": prior_receipt_hash,
        "runtime_activation_performed": False,
        "database_calls": 0,
        "secret_included": False,
    }


def _receipt_freeze(
    threshold_freeze: Mapping[str, Any],
    dataset_manifest: Mapping[str, Any],
    *,
    prior_receipt_hash: str,
) -> dict[str, Any]:
    authorization = {
        "threshold_freeze_hash": threshold_freeze["freeze_hash"],
        "dataset": {
            "dataset_id": dataset_manifest["dataset_id"],
            "dataset_file_sha256": dataset_manifest["dataset_file_sha256"],
            "dataset_semantic_sha256": dataset_manifest["dataset_semantic_sha256"],
        },
        "candidate": {
            "profile_id": threshold_freeze["profile_id"],
            "profile_hash": threshold_freeze["profile_hash"],
            "threshold": threshold_freeze["threshold"],
        },
        "provider_binding": threshold_freeze["provider_binding"],
        "prior_inconclusive_receipt_hash": prior_receipt_hash,
        "protocol": threshold_freeze["holdout_protocol"],
    }
    authorization_hash = semantic_sha256_hash_ref(authorization)
    execution_id = f"s20qpq-{authorization_hash.removeprefix('sha256:')[:24]}"
    freeze: dict[str, Any] = {
        "status": "HOLDOUT_ONE_SHOT_EXECUTION_ARMED",
        "execution_id": execution_id,
        "authorization_hash": authorization_hash,
        "authorization": authorization,
        "new_provider_calls": 0,
        "runtime_activation_permitted": False,
    }
    freeze["freeze_hash"] = semantic_sha256_hash_ref(freeze)
    return freeze


def _validate_prior_inconclusive_receipt(receipt: Mapping[str, Any]) -> str:
    unsigned = dict(receipt)
    supplied_hash = validate_hash_ref(unsigned.pop("receipt_hash", None))
    if (
        semantic_sha256_hash_ref(unsigned) != supplied_hash
        or receipt.get("status") != "INCONCLUSIVE"
        or receipt.get("attempt_number") != 1
        or receipt.get("provider_evaluation_count") != EXPECTED_PACKAGE_COUNT
        or receipt.get("provider_http_request_count") != EXPECTED_PACKAGE_COUNT
        or receipt.get("evaluation_hash") is not None
    ):
        raise ValueError("prior revision HOLDOUT receipt is invalid")
    return supplied_hash


def _validate_threshold_freeze(
    freeze: Mapping[str, Any], calibration: Mapping[str, Any]
) -> None:
    unsigned = dict(freeze)
    supplied_hash = validate_hash_ref(unsigned.pop("freeze_hash", None))
    if (
        semantic_sha256_hash_ref(unsigned) != supplied_hash
        or freeze.get("status") != "FROZEN_PRE_HOLDOUT"
        or freeze.get("calibration_evaluation_hash")
        != calibration.get("evaluation_hash")
        or freeze.get("target_collection_hash")
        != calibration.get("target_collection_hash")
        or freeze.get("profile_id") != calibration.get("profile_id")
        or freeze.get("profile_hash") != calibration.get("profile_hash")
        or freeze.get("threshold") != calibration.get("threshold")
    ):
        raise ValueError("threshold freeze binding is invalid")


def _configuration_issues(environ: Mapping[str, str]) -> list[str]:
    issues = []
    if not (
        environ.get("NEX_MO_VLLM_CHAT_COMPLETIONS_URL")
        or environ.get("NEX_MO_VLLM_BASE_URL")
    ):
        issues.append("generation_endpoint")
    for key in ("NEX_MO_VLLM_API_KEY", "NEX_MO_VLLM_MODEL"):
        if not environ.get(key):
            issues.append(key)
    return issues


def _load(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"{path} is invalid")
    return value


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


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def summary_line(result: Mapping[str, Any]) -> str:
    if result.get("status") == "PASS":
        evaluation = _mapping(result.get("evaluation"), "evaluation")
        metrics = _mapping(evaluation.get("metrics"), "metrics")
        return (
            "w80_ca00m9ba_answer_support_revision_holdout=pass "
            f"false_ready={metrics.get('false_ready_rate')} "
            f"recall={metrics.get('ready_recall')} "
            f"auc={evaluation.get('package_auc')} "
            f"provider_calls={result.get('provider_evaluation_count')}"
        )
    if result.get("status") == "SKIPPED":
        return "w80_ca00m9ba_answer_support_revision_holdout=skipped"
    return (
        "w80_ca00m9ba_answer_support_revision_holdout=fail "
        f"reason={result.get('failure_code', 'unknown')}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--admission-output", type=Path, default=DEFAULT_ADMISSION_PATH)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    result = run_w80_ca00m9ba_qwen38_answer_support_revision_holdout()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        f"{json.dumps(result, indent=2, sort_keys=True)}\n", encoding="utf-8"
    )
    admission = result.get("admission")
    if result.get("status") == "PASS" and isinstance(admission, Mapping):
        args.admission_output.parent.mkdir(parents=True, exist_ok=True)
        args.admission_output.write_text(
            f"{json.dumps(dict(admission), indent=2, sort_keys=True)}\n",
            encoding="utf-8",
        )
    print(summary_line(result) if args.summary else json.dumps(result, indent=2))
    return 0 if result.get("status") in {"PASS", "SKIPPED"} else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
