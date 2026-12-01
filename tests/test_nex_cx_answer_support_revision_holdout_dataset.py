from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
from nex_cx.retrieval_answer_support_canonical_profile import (
    canonical_answer_support_scoring_profile,
)
from nex_cx.retrieval_answer_support_controlled_activation import (
    DEFAULT_ACTIVATION_BUNDLE_PATH,
    load_controlled_activation_bundle,
)
from nex_cx.retrieval_answer_support_holdout_execution import (
    collect_answer_support_holdout,
    evaluate_answer_support_holdout,
)
from nex_cx.retrieval_answer_support_revision_holdout_dataset import (
    DEFAULT_REVISION_HOLDOUT_DATASET_PATH,
    REVISION_HOLDOUT_DATASET_FILE_SHA256,
    AnswerSupportRevisionHoldoutDatasetError,
    load_revision_holdout_dataset,
    validate_revision_holdout_dataset,
)
from nex_runtime.canonical_generation_binding import CANONICAL_GENERATION_BINDING
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "scripts" / "smoke" / "data"


def test_revision_holdout_supplement_is_immutable_balanced_and_text_complete() -> None:
    admitted = load_revision_holdout_dataset()

    assert admitted["status"] == "ADMITTED_BLIND_SUPPLEMENT"
    assert admitted["scenario_count"] == 20
    assert admitted["package_count"] == 40
    assert admitted["candidate_count"] == 160
    assert admitted["domain_scenario_counts"] == {
        "AI_RUNTIME": 4,
        "FINANCE": 4,
        "GOVERNANCE_OPERATIONS": 4,
        "IDENTITY_AUTHORIZATION": 4,
        "PROJECT": 4,
    }
    assert admitted["language_scenario_counts"] == {
        "ENGLISH": 4,
        "KOREAN": 12,
        "KOREAN_ENGLISH_MIXED": 4,
    }
    assert sum(case["expected_ready"] for case in admitted["cases"]) == 20
    assert all(len(case["candidates"]) == 4 for case in admitted["cases"])


def test_revision_holdout_supplement_rejects_semantic_and_file_drift(
    tmp_path: Path,
) -> None:
    value = json.loads(DEFAULT_REVISION_HOLDOUT_DATASET_PATH.read_text())
    changed = deepcopy(value)
    changed["scenarios"][0]["ready_query"] = "changed"

    with pytest.raises(AnswerSupportRevisionHoldoutDatasetError, match="semantic"):
        validate_revision_holdout_dataset(
            changed,
            file_sha256=REVISION_HOLDOUT_DATASET_FILE_SHA256,
        )

    path = tmp_path / "dataset.json"
    path.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
    with pytest.raises(AnswerSupportRevisionHoldoutDatasetError, match="file digest"):
        load_revision_holdout_dataset(path)


@pytest.mark.parametrize(
    "mutation",
    (
        lambda value: value["scenarios"].pop(),
        lambda value: value["scenarios"][1].update(
            scenario_id=value["scenarios"][0]["scenario_id"]
        ),
        lambda value: value["scenarios"][0].update(supporting_answer=""),
        lambda value: value.update(extra=True),
    ),
)
def test_revision_holdout_supplement_rejects_contract_drift(mutation) -> None:
    value = json.loads(DEFAULT_REVISION_HOLDOUT_DATASET_PATH.read_text())
    mutation(value)

    with pytest.raises(AnswerSupportRevisionHoldoutDatasetError):
        validate_revision_holdout_dataset(
            value,
            file_sha256=REVISION_HOLDOUT_DATASET_FILE_SHA256,
        )


def test_revision_holdout_supplement_runs_through_frozen_profile_evaluator() -> None:
    supplement = load_revision_holdout_dataset()
    load_controlled_activation_bundle(DEFAULT_ACTIVATION_BUNDLE_PATH)
    ready_by_id = {
        case["case_id"]: case["expected_ready"] for case in supplement["cases"]
    }

    def evaluator(payload, request_id, trace_id):
        del trace_id
        ready = ready_by_id[request_id.removeprefix("diagnostic-")]
        request = json.loads(payload["messages"][1]["content"])
        return {
            "alias": CANONICAL_GENERATION_BINDING.alias,
            "model_revision": CANONICAL_GENERATION_BINDING.model_revision,
            "deployment_id": CANONICAL_GENERATION_BINDING.deployment_id,
            "provider_type": "vllm",
            "output": {
                "type": "text",
                "text": json.dumps(
                    {
                        "items": [
                            {
                                "candidate_id": row["candidate_id"],
                                "classification": (
                                    "DIRECT_ANSWER"
                                    if ready and index < 2
                                    else "TOPICAL_NON_ANSWER"
                                ),
                                "answer_support_score": (
                                    0.95 if ready and index < 2 else 0.05
                                ),
                                "contradiction_score": 0.0 if ready else 0.95,
                            }
                            for index, row in enumerate(request["candidates"])
                        ]
                    }
                ),
            },
            "finish_reason": "STOP",
        }

    collection = collect_answer_support_holdout(
        supplement["cases"],
        dataset_id=supplement["dataset_id"],
        dataset_sha256=supplement["dataset_semantic_sha256"],
        design=_load("s136_answer_support_signal_v1_design.json"),
        profile=_load("s136_answer_support_generation_profile_v1.json"),
        artifact_revision=CANONICAL_GENERATION_BINDING.model_revision,
        artifact_evidence_hash=semantic_sha256_hash_ref(
            {
                "model_revision": CANONICAL_GENERATION_BINDING.model_revision,
                "deployment_id": CANONICAL_GENERATION_BINDING.deployment_id,
            }
        ),
        evaluator=evaluator,
        maximum_concurrency=1,
        request_namespace="diagnostic",
    )
    canonical_profile = canonical_answer_support_scoring_profile()
    evaluation = evaluate_answer_support_holdout(
        collection,
        supplement["cases"],
        canonical_profile=canonical_profile,
        frozen_candidate={
            "profile_id": canonical_profile["profile_id"],
            "profile_hash": canonical_profile["profile_hash"],
            "threshold": 0.64046875,
        },
        admission=_load("s136_answer_support_holdout_one_shot_v1_design.json")[
            "admission"
        ],
    )
    assert evaluation["status"] == "HOLDOUT_ADMITTED"


def _load(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))
