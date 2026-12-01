from __future__ import annotations

import json
from pathlib import Path

import run_w80_ca00m9ba_qwen38_answer_support_shadow_canary as smoke


class _GenerationClient:
    def __init__(self) -> None:
        self.calls = 0

    def create_generation(self, payload, *, request_id, trace_id):
        del request_id, trace_id
        self.calls += 1
        request = json.loads(payload["messages"][1]["content"])
        return {
            "alias": "general-llm-default",
            "model_revision": "hf:fc694b54fb0174e0913e6adf86691ef85a4ead47",
            "deployment_id": "dgx-qwen3-8-flash-next-9111",
            "provider_type": "vllm",
            "output": {
                "type": "text",
                "text": json.dumps(
                    {
                        "items": [
                            {
                                "candidate_id": row["candidate_id"],
                                "classification": "SUPPORTING_EVIDENCE",
                                "answer_support_score": 0.9 - index * 0.1,
                                "contradiction_score": 0.05,
                            }
                            for index, row in enumerate(request["candidates"])
                        ]
                    }
                ),
            },
            "finish_reason": "STOP",
            "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
        }


def test_shadow_canary_is_disabled_by_default(tmp_path: Path) -> None:
    result = smoke.run_w80_ca00m9ba_qwen38_answer_support_shadow_canary(
        {}, receipt_path=tmp_path / "receipt.json"
    )

    assert result["status"] == "SKIPPED"


def test_shadow_canary_binds_admission_and_is_one_shot(tmp_path: Path) -> None:
    receipt = tmp_path / "receipt.json"
    client = _GenerationClient()
    result = smoke.run_w80_ca00m9ba_qwen38_answer_support_shadow_canary(
        {smoke.SMOKE_ENV: "1"},
        generation_client=client,
        receipt_path=receipt,
    )

    assert result["status"] == "PASS"
    assert result["provider_calls"] == 4
    assert result["threshold"] == 0.64046875
    assert result["holdout_reexecuted"] is False
    assert result["runtime_activation_permitted"] is False
    assert all(result["checks"].values())
    serialized = receipt.read_text(encoding="utf-8")
    assert "제한된 canary" not in serialized
    assert "API key" not in serialized

    replay = smoke.run_w80_ca00m9ba_qwen38_answer_support_shadow_canary(
        {smoke.SMOKE_ENV: "1"},
        generation_client=client,
        receipt_path=receipt,
    )

    assert replay["status"] == "FAIL"
    assert replay["failure_code"] == "shadow_canary_authorization_already_consumed"
    assert client.calls == 4


def test_shadow_canary_fails_closed_and_consumes_receipt(tmp_path: Path) -> None:
    class FailingClient:
        def create_generation(self, payload, *, request_id, trace_id):
            del payload, request_id, trace_id
            raise TimeoutError

    receipt = tmp_path / "receipt.json"
    result = smoke.run_w80_ca00m9ba_qwen38_answer_support_shadow_canary(
        {smoke.SMOKE_ENV: "1"},
        generation_client=FailingClient(),
        receipt_path=receipt,
    )

    assert result["status"] == "FAIL"
    assert result["checks"]["all_cases_observed"] is False
    assert result["provider_calls"] == 4
    terminal = json.loads(receipt.read_text(encoding="utf-8"))
    assert terminal["status"] == "FAIL"
    assert terminal["outcomes"][0]["error_code"] == (
        "cx.answer_support_shadow.provider_unavailable"
    )
