from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

REVISION_HOLDOUT_DATASET_SCHEMA_VERSION = (
    "cx_answer_support_revision_holdout_supplement.v2"
)
REVISION_HOLDOUT_DATASET_ID = (
    "w80-ca00m9ba-qwen38-answer-support-revision-holdout-v2"
)
REVISION_HOLDOUT_DATASET_FILE_SHA256 = (
    "sha256:83ccd0f289d889b09203f602744539bee42682506aa657d7234a11309e48c9d3"
)
REVISION_HOLDOUT_DATASET_SEMANTIC_SHA256 = (
    "sha256:f4d8b94956e9a57cc721961a0558698bc231dd0241007e23f4552b8337010b4f"
)
EXPECTED_SCENARIO_COUNT = 20
EXPECTED_PACKAGE_COUNT = 40
EXPECTED_CANDIDATE_COUNT = 160

DEFAULT_REVISION_HOLDOUT_DATASET_PATH = (
    Path(__file__).resolve().parents[3]
    / "scripts"
    / "smoke"
    / "data"
    / "w80_ca00m9ba_qwen38_answer_support_revision_holdout_v2.json"
)

_ROOT_FIELDS = {"dataset_schema_version", "dataset_id", "scenarios"}
_SCENARIO_FIELDS = {
    "contradictory_claim",
    "domain",
    "language_profile",
    "low_non_answer",
    "low_query",
    "primary_answer",
    "ready_query",
    "scenario_id",
    "supporting_answer",
    "unrelated",
}
_EXPECTED_DOMAIN_COUNTS = {
    "AI_RUNTIME": 4,
    "FINANCE": 4,
    "GOVERNANCE_OPERATIONS": 4,
    "IDENTITY_AUTHORIZATION": 4,
    "PROJECT": 4,
}
_EXPECTED_LANGUAGE_COUNTS = {
    "ENGLISH": 4,
    "KOREAN": 12,
    "KOREAN_ENGLISH_MIXED": 4,
}


class AnswerSupportRevisionHoldoutDatasetError(ValueError):
    pass


def load_revision_holdout_dataset(
    path: Path = DEFAULT_REVISION_HOLDOUT_DATASET_PATH,
) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        raise AnswerSupportRevisionHoldoutDatasetError(
            "The revision HOLDOUT supplement is unavailable."
        ) from exc
    file_hash = f"sha256:{hashlib.sha256(raw).hexdigest()}"
    if file_hash != REVISION_HOLDOUT_DATASET_FILE_SHA256:
        raise AnswerSupportRevisionHoldoutDatasetError(
            "The revision HOLDOUT supplement file digest drifted."
        )
    return validate_revision_holdout_dataset(value, file_sha256=file_hash)


def validate_revision_holdout_dataset(
    value: object,
    *,
    file_sha256: str,
) -> dict[str, Any]:
    root = _exact_mapping(value, _ROOT_FIELDS, "revision HOLDOUT dataset")
    if (
        root.get("dataset_schema_version")
        != REVISION_HOLDOUT_DATASET_SCHEMA_VERSION
        or root.get("dataset_id") != REVISION_HOLDOUT_DATASET_ID
    ):
        raise AnswerSupportRevisionHoldoutDatasetError(
            "The revision HOLDOUT supplement identity is invalid."
        )
    scenarios = _sequence(root.get("scenarios"), "revision HOLDOUT scenarios")
    if len(scenarios) != EXPECTED_SCENARIO_COUNT:
        raise AnswerSupportRevisionHoldoutDatasetError(
            "The revision HOLDOUT scenario count drifted."
        )
    cases: list[dict[str, Any]] = []
    scenario_ids: set[str] = set()
    domain_counts: Counter[str] = Counter()
    language_counts: Counter[str] = Counter()
    for raw_scenario in scenarios:
        scenario = _exact_mapping(
            raw_scenario, _SCENARIO_FIELDS, "revision HOLDOUT scenario"
        )
        scenario_id = _required_text(scenario.get("scenario_id"), "scenario_id")
        if scenario_id in scenario_ids:
            raise AnswerSupportRevisionHoldoutDatasetError(
                "The revision HOLDOUT scenario is duplicated."
            )
        scenario_ids.add(scenario_id)
        domain = _required_text(scenario.get("domain"), "domain")
        language = _required_text(
            scenario.get("language_profile"), "language_profile"
        )
        domain_counts[domain] += 1
        language_counts[language] += 1
        cases.extend(
            (
                _case(scenario, expected_ready=False),
                _case(scenario, expected_ready=True),
            )
        )
    cases.sort(key=lambda row: row["case_id"])
    candidate_count = sum(len(row["candidates"]) for row in cases)
    if (
        len(cases) != EXPECTED_PACKAGE_COUNT
        or candidate_count != EXPECTED_CANDIDATE_COUNT
        or dict(domain_counts) != _EXPECTED_DOMAIN_COUNTS
        or dict(language_counts) != _EXPECTED_LANGUAGE_COUNTS
    ):
        raise AnswerSupportRevisionHoldoutDatasetError(
            "The revision HOLDOUT supplement coverage drifted."
        )
    semantic_payload = {
        "dataset_schema_version": root["dataset_schema_version"],
        "dataset_id": root["dataset_id"],
        "cases": cases,
    }
    semantic_hash = semantic_sha256_hash_ref(semantic_payload)
    if semantic_hash != REVISION_HOLDOUT_DATASET_SEMANTIC_SHA256:
        raise AnswerSupportRevisionHoldoutDatasetError(
            "The revision HOLDOUT supplement semantic digest drifted."
        )
    return {
        "status": "ADMITTED_BLIND_SUPPLEMENT",
        "dataset_id": root["dataset_id"],
        "dataset_file_sha256": file_sha256,
        "dataset_semantic_sha256": semantic_hash,
        "scenario_count": len(scenarios),
        "package_count": len(cases),
        "candidate_count": candidate_count,
        "domain_scenario_counts": dict(sorted(domain_counts.items())),
        "language_scenario_counts": dict(sorted(language_counts.items())),
        "cases": cases,
    }


def _case(scenario: Mapping[str, Any], *, expected_ready: bool) -> dict[str, Any]:
    scenario_id = _required_text(scenario.get("scenario_id"), "scenario_id")
    if expected_ready:
        texts = (
            scenario.get("primary_answer"),
            scenario.get("supporting_answer"),
            scenario.get("low_non_answer"),
            scenario.get("unrelated"),
        )
        query = scenario.get("ready_query")
    else:
        texts = (
            scenario.get("low_non_answer"),
            scenario.get("primary_answer"),
            scenario.get("contradictory_claim"),
            scenario.get("unrelated"),
        )
        query = scenario.get("low_query")
    candidates = [
        {
            "candidate_id": f"candidate-{index}",
            "text": _required_text(text, "candidate text"),
        }
        for index, text in enumerate(texts, start=1)
    ]
    return {
        "case_id": f"{scenario_id}-{'ready' if expected_ready else 'low-confidence'}",
        "scenario_id": scenario_id,
        "partition": "HOLDOUT",
        "language_profile": _required_text(
            scenario.get("language_profile"), "language_profile"
        ),
        "domain": _required_text(scenario.get("domain"), "domain"),
        "expected_ready": expected_ready,
        "query": _required_text(query, "query"),
        "candidates": candidates,
    }


def _exact_mapping(value: object, fields: set[str], label: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise AnswerSupportRevisionHoldoutDatasetError(f"{label} must be an object.")
    normalized = dict(value)
    if set(normalized) != fields:
        raise AnswerSupportRevisionHoldoutDatasetError(f"{label} fields are invalid.")
    return normalized


def _sequence(value: object, label: str) -> Sequence[Any]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise AnswerSupportRevisionHoldoutDatasetError(f"{label} must be a list.")
    return value


def _required_text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AnswerSupportRevisionHoldoutDatasetError(f"{label} is required.")
    return value.strip()
