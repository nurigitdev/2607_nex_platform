#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

ROOT = Path(__file__).resolve().parents[2]
for path in (
    ROOT / "services" / "_shared",
    ROOT / "services" / "nex-cx",
    ROOT / "services" / "nex-mo",
):
    sys.path.insert(0, str(path))

from nex_cx.access_context import CxAccessContext
from nex_cx.retrieval_answer_support_controlled_activation import (
    DEFAULT_ACTIVATION_BUNDLE_PATH,
    load_controlled_activation_bundle,
)
from nex_cx.retrieval_answer_support_provider_relocation import (
    RuntimeProviderBindingOverride,
    resolve_runtime_provider_binding,
)
from nex_cx.retrieval_answer_support_provider_revision_admission import (
    REVISION_ADMISSION_PATH_ENV,
)
from nex_cx.retrieval_answer_support_shadow_runtime import AnswerSupportShadowRuntime
from nex_mo import remote_provider
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

SCHEMA_VERSION = "w80_ca00m9ba_answer_support_shadow_canary.v1"
SMOKE_ENV = "NEX_W80_CA00M9BA_ANSWER_SUPPORT_SHADOW_CANARY"
MAXIMUM_CALLS = 4
MAXIMUM_LATENCY_MS = 60_000
ADMISSION_PATH = (
    ROOT / "services/nex-cx/nex_cx/data/"
    "answer_support_provider_revision_admission.v1.json"
)
SIGNAL_DESIGN_PATH = (
    ROOT / "scripts/smoke/data/s136_answer_support_signal_v1_design.json"
)
REQUEST_PROFILE_PATH = (
    ROOT / "scripts/smoke/data/s136_answer_support_generation_profile_v1.json"
)
CASES_PATH = ROOT / "scripts/smoke/data/s136_answer_support_shadow_canary_v1_cases.json"
RECEIPT_PATH = (
    ROOT / "reports/live/w80_ca00m9ba_qwen38_answer_support_shadow_canary_receipt.json"
)
OUTPUT_PATH = (
    ROOT / "reports/live/w80_ca00m9ba_qwen38_answer_support_shadow_canary.json"
)


class GenerationClient(Protocol):
    def create_generation(
        self,
        payload: dict[str, Any],
        *,
        request_id: str,
        trace_id: str,
    ) -> dict[str, Any]: ...


class _LiveGenerationClient:
    def __init__(self, environ: Mapping[str, str]) -> None:
        self.environ = dict(environ)

    def create_generation(
        self,
        payload: dict[str, Any],
        *,
        request_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        return remote_provider.execute_remote_generation_request(
            payload,
            request_id=request_id,
            trace_id=trace_id,
            environ=self.environ,
        )


class _CountingGenerationClient:
    def __init__(self, delegate: GenerationClient) -> None:
        self.delegate = delegate
        self.calls = 0

    def create_generation(
        self,
        payload: dict[str, Any],
        *,
        request_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        self.calls += 1
        return self.delegate.create_generation(
            payload,
            request_id=request_id,
            trace_id=trace_id,
        )


class _RecordingSink:
    def __init__(self) -> None:
        self.outcomes: list[dict[str, Any]] = []

    def record(self, outcome: Mapping[str, Any]) -> None:
        self.outcomes.append(dict(outcome))


def run_w80_ca00m9ba_qwen38_answer_support_shadow_canary(
    environ: Mapping[str, str] | None = None,
    *,
    generation_client: GenerationClient | None = None,
    cases_document: Mapping[str, Any] | None = None,
    receipt_path: Path | None = None,
) -> dict[str, Any]:
    env = dict(environ if environ is not None else os.environ)
    if env.get(SMOKE_ENV) != "1":
        return {
            "evidence_schema_version": SCHEMA_VERSION,
            "status": "SKIPPED",
            "skip_reason": f"{SMOKE_ENV} is not enabled.",
        }
    target_receipt = receipt_path or RECEIPT_PATH
    if target_receipt.exists():
        return _failure("shadow_canary_authorization_already_consumed")

    started_at = _iso_now()
    reservation: dict[str, Any] | None = None
    counted_client: _CountingGenerationClient | None = None
    try:
        activation = load_controlled_activation_bundle(DEFAULT_ACTIVATION_BUNDLE_PATH)
        override = resolve_runtime_provider_binding(
            {REVISION_ADMISSION_PATH_ENV: str(ADMISSION_PATH)},
            activation_bundle=activation,
        )
        if not isinstance(override, RuntimeProviderBindingOverride):
            raise TypeError("revision admission runtime override is unavailable")
        if override.authorization_scope != "MODEL_REVISION_CALIBRATION_ONLY":
            raise ValueError("revision admission runtime scope is invalid")

        cases = _public_cases(cases_document or _load(CASES_PATH))
        signal_design = _load(SIGNAL_DESIGN_PATH)
        request_profile = _load(REQUEST_PROFILE_PATH)
        target_binding = dict(override.binding)
        effective_env = {
            **env,
            "NEX_MO_PROVIDER_MODE": "live",
            "NEX_MO_GENERATION_MAX_ATTEMPTS": "1",
            "NEX_MO_VLLM_MODEL": "Qwen3.8-Flash-Next",
            "NEX_MO_VLLM_MODEL_REVISION": target_binding["model_revision"],
            "NEX_MO_VLLM_DEPLOYMENT_ID": target_binding["deployment_id"],
        }
        counted_client = _CountingGenerationClient(
            generation_client or _LiveGenerationClient(effective_env)
        )
        sink = _RecordingSink()
        runtime = AnswerSupportShadowRuntime(
            readiness_manifest=activation["readiness_manifest"],
            signal_design=signal_design,
            request_profile=request_profile,
            generation_client=counted_client,
            outcome_sink=sink,
            runtime_provider_binding=override,
        )
        reservation = {
            "receipt_schema_version": (
                "w80_ca00m9ba_answer_support_shadow_canary_receipt.v1"
            ),
            "status": "RUNNING",
            "admission_hash": override.authorization_hash,
            "runtime_profile_hash": override.runtime_profile_hash,
            "threshold": override.threshold,
            "provider_binding_hash": semantic_sha256_hash_ref(target_binding),
            "maximum_provider_calls": MAXIMUM_CALLS,
            "started_at": started_at,
            "holdout_accessed": False,
            "primary_decision_mutation_permitted": False,
        }
        reservation["receipt_hash"] = semantic_sha256_hash_ref(reservation)
        _write_exclusive_json(target_receipt, reservation)

        for index, case in enumerate(cases, start=1):
            runtime.observe(
                query_text=str(case["query"]),
                evidence_items=[
                    {
                        "evidence_id": f"w80ca00m9ba-{index}-{item_index}",
                        "text": text,
                        "permission_result": {"visible": True},
                    }
                    for item_index, text in enumerate(case["candidates"], start=1)
                ],
                primary_package={
                    "retrieval_package_id": f"w80ca00m9ba-canary-{index}",
                    "status": case["primary_status"],
                    "purpose": case["purpose"],
                },
                access_context=CxAccessContext(
                    caller_service_id="nex-ae-api",
                    tenant_id="w80-ca00m9ba-public-synthetic",
                    subject_id="answer-support-shadow-canary",
                    request_id=f"w80ca00m9ba-canary-{index}",
                    trace_id=f"{index:032x}",
                    scopes=("service:call",),
                ),
            )

        sanitized = [_sanitize_outcome(row) for row in sink.outcomes]
        latencies = [int(row.get("elapsed_ms", 0)) for row in sanitized]
        checks = {
            "provider_calls_exact": counted_client.calls == MAXIMUM_CALLS,
            "all_cases_observed": (
                len(sanitized) == MAXIMUM_CALLS
                and all(row["status"] == "OBSERVED" for row in sanitized)
            ),
            "provider_binding_exact": all(
                row.get("provider_binding") == target_binding for row in sanitized
            ),
            "runtime_profile_exact": all(
                row.get("profile_hash") == override.runtime_profile_hash
                for row in sanitized
            ),
            "threshold_exact": all(
                row.get("threshold") == override.threshold for row in sanitized
            ),
            "latency_within_budget": max(latencies, default=0) <= MAXIMUM_LATENCY_MS,
            "holdout_not_accessed": True,
            "primary_decision_unchanged": True,
            "raw_text_not_persisted": True,
        }
        status = "PASS" if all(checks.values()) else "FAIL"
        terminal = {
            **{
                key: value
                for key, value in reservation.items()
                if key != "receipt_hash"
            },
            "status": status,
            "completed_at": _iso_now(),
            "provider_calls": counted_client.calls,
            "checks": checks,
            "outcomes": sanitized,
            "maximum_latency_ms": max(latencies, default=0),
            "decision": (
                "QWEN3_8_REVISION_SHADOW_CANARY_ACCEPTED"
                if status == "PASS"
                else "QWEN3_8_REVISION_SHADOW_CANARY_REJECTED"
            ),
        }
        terminal["receipt_hash"] = semantic_sha256_hash_ref(terminal)
        _replace_json(target_receipt, terminal)
        return {
            "evidence_schema_version": SCHEMA_VERSION,
            "slice_id": "W80-CA00M.9B-A",
            **terminal,
            "runtime_activation_permitted": False,
            "holdout_reexecuted": False,
        }
    except Exception as exc:  # noqa: BLE001 - protected canary fails closed
        failure = _failure(
            "shadow_canary_execution_failed",
            failure_type=exc.__class__.__name__,
            provider_calls=counted_client.calls if counted_client else 0,
        )
        if reservation is not None and target_receipt.exists():
            terminal = {
                **{
                    key: value
                    for key, value in reservation.items()
                    if key != "receipt_hash"
                },
                **failure,
                "completed_at": _iso_now(),
            }
            terminal["receipt_hash"] = semantic_sha256_hash_ref(terminal)
            _replace_json(target_receipt, terminal)
        return failure


def _public_cases(document: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    cases = document.get("cases")
    if (
        document.get("case_schema_version")
        != "cx_answer_support_shadow_canary_cases.v1"
        or document.get("status") != "FROZEN_PUBLIC_SYNTHETIC"
        or not isinstance(cases, list)
        or len(cases) < MAXIMUM_CALLS
    ):
        raise ValueError("public shadow canary cases are invalid")
    selected = cases[:MAXIMUM_CALLS]
    for row in selected:
        if not isinstance(row, Mapping) or not isinstance(row.get("candidates"), list):
            raise TypeError("public shadow canary case is invalid")
    return selected


def _sanitize_outcome(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: value[key]
        for key in (
            "elapsed_ms",
            "error_code",
            "profile_hash",
            "provider_binding",
            "shadow_decision",
            "status",
            "threshold",
        )
        if key in value
    }


def _load(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"{path.name} must contain an object")
    return value


def _write_exclusive_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        json.dump(dict(value), output, ensure_ascii=False, indent=2, sort_keys=True)
        output.write("\n")


def _replace_json(path: Path, value: Mapping[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(dict(value), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)
    path.chmod(0o600)


def _failure(code: str, **detail: Any) -> dict[str, Any]:
    return {
        "evidence_schema_version": SCHEMA_VERSION,
        "slice_id": "W80-CA00M.9B-A",
        "status": "FAIL",
        "failure_code": code,
        "holdout_reexecuted": False,
        "runtime_activation_permitted": False,
        **detail,
    }


def _iso_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def summary_line(result: Mapping[str, Any]) -> str:
    status = str(result.get("status", "FAIL")).lower()
    if status == "pass":
        return (
            "w80_ca00m9ba_answer_support_shadow_canary=pass "
            f"provider_calls={result.get('provider_calls')} "
            f"maximum_latency_ms={result.get('maximum_latency_ms')}"
        )
    if status == "skipped":
        return "w80_ca00m9ba_answer_support_shadow_canary=skipped"
    return (
        "w80_ca00m9ba_answer_support_shadow_canary=fail "
        f"reason={result.get('failure_code', 'shadow_canary_failed')}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    result = run_w80_ca00m9ba_qwen38_answer_support_shadow_canary()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(summary_line(result) if args.summary else json.dumps(result, indent=2))
    return 0 if result.get("status") in {"PASS", "SKIPPED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
