from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "services/nex-ae-api"),
    str(ROOT / "services/_shared"),
    str(ROOT / "domains/mybee"),
]

from nex_ae_api.nsl_eos_read_wave import (
    EosCanonicalReadError,
    HttpEosProjectBusinessReadinessAdapter,
    HttpEosProjectPnlGetAdapter,
    HttpEosProjectWorkAssignmentListAdapter,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TENANT_ID = "VO00"
COMPANY_ID = "eb321dc3-008a-4723-b6d0-b6c06ad1c433"
SUBJECT_ID = "employee-1"
PROJECT_ID = "9eae0612-b57c-4ebf-85c2-dca78e9b28b2"
PROJECT_CODE = "VO00D260001"
PERIOD_ID = "ac1aae94-5053-4f50-b90d-b83c15d1c9ec"


def _transport(payload: dict) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-NeX-Tenant-Id"] == TENANT_ID
        assert request.headers["X-NeX-Subject-Id"] == SUBJECT_ID
        return httpx.Response(200, json=payload)

    return httpx.MockTransport(handler)


def test_business_readiness_adapter_binds_authoritative_lineage() -> None:
    payload = {
        "tenant_id": TENANT_ID,
        "project_id": PROJECT_ID,
        "business_ready": True,
        "source_hash": "sha256:" + "a" * 64,
        "state": "BUSINESS_READY",
    }
    adapter = HttpEosProjectBusinessReadinessAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=_transport(payload),
    )

    result = adapter(
        {
            "tenant_id": TENANT_ID,
            "requester_subject_id": SUBJECT_ID,
            "project_id": PROJECT_ID,
            "effective_on": "2026-12-15",
        }
    )

    assert json.loads(result["business_readiness_result_json"]) == payload
    assert result["result_hash"] == semantic_sha256_hash_ref(payload)


def test_work_assignment_adapter_excludes_private_payroll() -> None:
    payload = {
        "tenant_id": TENANT_ID,
        "project_id": PROJECT_ID,
        "items": [{"assignment_id": "assignment-1"}],
        "count": 1,
        "private_payroll_excluded": True,
    }
    adapter = HttpEosProjectWorkAssignmentListAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=_transport(payload),
    )

    result = adapter(
        {
            "tenant_id": TENANT_ID,
            "requester_subject_id": SUBJECT_ID,
            "project_id": PROJECT_ID,
            "effective_on": "",
            "work_code_id": "FL0012005",
        }
    )

    assert json.loads(result["work_assignment_result_json"]) == payload
    assert result["result_hash"] == semantic_sha256_hash_ref(payload)


def test_project_pnl_adapter_reuses_strict_product_consumer() -> None:
    payload = _project_pnl_projection()

    class Transport:
        def send(self, request):
            assert request.operation_id == "FINANCE.PROJECT_PNL.GET"
            return payload

    adapter = HttpEosProjectPnlGetAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=Transport(),
    )
    result = adapter(
        {
            "tenant_id": TENANT_ID,
            "company_id": COMPANY_ID,
            "requester_subject_id": SUBJECT_ID,
            "correlation_id": "correlation-1",
            "project_id": PROJECT_ID,
            "project_code": PROJECT_CODE,
            "period_id": PERIOD_ID,
            "projection_version": "",
        }
    )

    assert json.loads(result["project_pnl_result_json"])["project_code"] == PROJECT_CODE
    assert result["result_hash"] == semantic_sha256_hash_ref(payload)


@pytest.mark.parametrize(
    "adapter,arguments",
    (
        (
            HttpEosProjectBusinessReadinessAdapter(
                base_url="https://eos.test",
                service_token="token",
                transport=_transport({"tenant_id": "OTHER"}),
            ),
            {
                "tenant_id": TENANT_ID,
                "requester_subject_id": SUBJECT_ID,
                "project_id": PROJECT_ID,
                "effective_on": "",
            },
        ),
        (
            HttpEosProjectWorkAssignmentListAdapter(
                base_url="https://eos.test",
                service_token="token",
                transport=_transport(
                    {
                        "tenant_id": TENANT_ID,
                        "project_id": PROJECT_ID,
                        "items": [],
                        "count": 0,
                        "private_payroll_excluded": False,
                    }
                ),
            ),
            {
                "tenant_id": TENANT_ID,
                "requester_subject_id": SUBJECT_ID,
                "project_id": PROJECT_ID,
                "effective_on": "",
                "work_code_id": "",
            },
        ),
    ),
)
def test_cross_scope_or_private_response_fails_closed(adapter, arguments) -> None:
    with pytest.raises(EosCanonicalReadError) as caught:
        adapter(arguments)
    assert caught.value.error_code == "ae.nsl_eos_read.response_invalid"


def test_rejection_and_malformed_arguments_are_typed() -> None:
    adapter = HttpEosProjectBusinessReadinessAdapter(
        base_url="https://eos.test",
        service_token="token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(403, json={"error_code": "DENIED"})
        ),
    )
    arguments = {
        "tenant_id": TENANT_ID,
        "requester_subject_id": SUBJECT_ID,
        "project_id": PROJECT_ID,
        "effective_on": "",
    }
    with pytest.raises(EosCanonicalReadError) as denied:
        adapter(arguments)
    assert denied.value.error_code == "ae.nsl_eos_read.rejected"
    assert denied.value.status_code == 403

    with pytest.raises(EosCanonicalReadError) as malformed:
        adapter({**arguments, "project_id": "not-a-uuid"})
    assert malformed.value.error_code == "ae.nsl_eos_read.arguments_invalid"


def _project_pnl_projection() -> dict:
    payload = {
        "schema_version": "eos_project_pnl_projection.v1",
        "tenant_id": TENANT_ID,
        "company_id": COMPANY_ID,
        "projection_id": "4cf0a31a-497e-47e5-a875-85384df6a348",
        "project_id": PROJECT_ID,
        "project_code": PROJECT_CODE,
        "period_id": PERIOD_ID,
        "projection_version": 1,
        "functional_currency": "KRW",
        "as_of": "2026-12-15T00:00:00Z",
        "posting_watermark": "eos.journal:watermark:1",
        "posting_watermark_at": "2026-12-15T00:00:00Z",
        "allocation_watermark": "eos.allocation:watermark:0",
        "allocation_watermark_at": "2026-12-15T00:00:00Z",
        "budget_watermark": None,
        "budget_watermark_at": None,
        "payroll_evidence_watermark": None,
        "payroll_evidence_watermark_at": None,
        "labor_effort_watermark": None,
        "labor_effort_watermark_at": None,
        "material_commitment_watermark": None,
        "material_commitment_watermark_at": None,
        "reconciliation_status": "VERIFIED",
        "freshness_status": "CURRENT",
        "staleness_seconds": 0,
        "posted_revenue": "0.0000",
        "posted_direct_cost": "0.0000",
        "posted_allocated_cost": "0.0000",
        "posted_operating_result": "0.0000",
        "operating_unallocated_cost": "0.0000",
        "planned_budget": "0.0000",
        "budget_actual": "0.0000",
        "budget_variance": "0.0000",
        "approved_not_posted": "0.0000",
        "forecast": "0.0000",
        "data_classification": "INTERNAL_FINANCIAL",
        "components": [],
    }
    payload["projection_hash"] = semantic_sha256_hash_ref(payload)
    return payload
