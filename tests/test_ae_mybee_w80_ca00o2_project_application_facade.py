from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api import project_application_facade
from nex_ae_api.project_application_facade import (
    HttpEosProjectApplicationClient,
    ProjectApplicationFacadeError,
    build_default_eos_project_application_client,
    register_project_application_facade_routes,
)
from nex_runtime import issue_mock_user_token

REQUEST_CODE = "VO00R260001"
PROJECT_CODE = "VO00D260001"
NVT_ID = "47e623c0-2bb4-4c63-ac4f-2026eef209da"
COMPANY_ID = "3c746864-fc1a-4df1-adab-eb7f9087b725"
POLICY_ID = "71f0f978-11b0-4134-9a95-76b41a30ed5c"
APPROVAL_CASE_ID = "73d19ba6-17c0-4f44-a0de-8d22e3547dc2"


def _approval_receipt() -> dict[str, Any]:
    return {
        "schema_version": "eos_project_application_approval_receipt.v1",
        "created": True,
        "approval_domain": "BUSINESS_FORMAL",
        "approval_case_id": APPROVAL_CASE_ID,
        "project_request_code": REQUEST_CODE,
        "application_revision": 1,
        "application_state": "SUBMITTED",
        "approval_state": "PENDING",
        "active_stage_order": 1,
        "stage_count": 2,
        "approved_project_code": None,
        "wc_outbox_id": None,
        "wc_event_id": None,
        "wc_publication": {"internal": "not exposed"},
        "approval_line_revision": {
            "schema_version": "eos_approval_line_revision.v1",
            "line_revision_id": "d0e1d8d6-83b8-4c5c-81ca-f723a90594bf",
            "counts": {"approval": 1, "consent": 1, "reference": 1},
            "entries": [
                {
                    "line_type": "APPROVAL",
                    "principal_ref": "employee-8102",
                },
                {
                    "line_type": "CONSENT",
                    "principal_ref": "employee-8103",
                },
                {
                    "line_type": "REFERENCE",
                    "principal_ref": "employee-8104",
                }
            ],
            "semantic_hash": f"sha256:{'b' * 64}",
        },
        "reference_publication": {
            "references": [
                {
                    "created": True,
                    "work_item": {
                        "routing_mode": "REFERENCE",
                        "target_approver_ref": "employee-8104",
                    },
                }
            ]
        },
    }


def _application() -> dict[str, Any]:
    return {
        "tenant_id": "VO00",
        "application_id": "73d19ba6-17c0-4f44-a0de-8d22e3547dc2",
        "tenant_code": "VO00",
        "code_year": 26,
        "project_request_code": REQUEST_CODE,
        "purpose_type": "D",
        "state": "DRAFT",
        "applicant_subject_id": "employee-8101",
        "project_owner_subject_id": "employee-8102",
        "project_manager_subject_id": "employee-8103",
        "current_revision": 1,
        "approved_project_id": None,
        "approved_project_code": None,
        "handoff_readiness": None,
        "version": 1,
        "created_at": "2026-12-04T01:00:00+00:00",
        "updated_at": "2026-12-04T01:00:00+00:00",
        "submitted_at": None,
        "decided_at": None,
        "request_hash": f"sha256:{'a' * 64}",
        "payload": {
            "schema_version": "eos_project_application_draft.v2",
            "tenant_id": "VO00",
            "tenant_code": "VO00",
            "application_id": "73d19ba6-17c0-4f44-a0de-8d22e3547dc2",
            "purpose_type": "D",
            "applicant_subject_id": "employee-8101",
            "project_owner_subject_id": "employee-8102",
            "project_manager_subject_id": "employee-8103",
            "initial_members": [
                {"subject_id": "employee-8102", "member_role": "OWNER"},
                {"subject_id": "employee-8103", "member_role": "MANAGER"},
                {"subject_id": "employee-8104", "member_role": "MEMBER"},
            ],
            "name": "Project Application",
            "parent_project_id": None,
            "nvt_project_id": NVT_ID,
            "company_id": COMPANY_ID,
            "start_date": "2027-01-01",
            "end_date": "2027-12-31",
            "currency": "KRW",
        },
    }


@dataclass
class FakeEos:
    error: ProjectApplicationFacadeError | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def request(self, method, path, **kwargs):
        self.calls.append({"method": method, "path": path, **kwargs})
        if self.error is not None:
            raise self.error
        item = _application()
        if method == "GET" and path == "/internal/v2/project-applications":
            return {
                "schema_version": "eos_project_application_list.v1",
                "items": [item],
                "next_cursor": None,
            }, 200
        if method == "GET" and path == (
            "/internal/v2/project-application-references/legal-entities"
        ):
            return {
                "schema_version": (
                    "eos_project_application_company_reference_list.v1"
                ),
                "items": [
                    {
                        "company_id": COMPANY_ID,
                        "company_code": "VO00",
                        "name": "VO00 Company",
                        "functional_currency": "KRW",
                    }
                ],
            }, 200
        if method == "POST" and path == "/internal/v2/project-applications":
            return item, 201
        if method == "POST" and path.endswith(":admit-budget-detail"):
            return {
                "schema_version": "eos_project_initial_budget_detail_admission.v1",
                "project_request_code": REQUEST_CODE,
                "project_code": PROJECT_CODE,
                "budget_readiness": "BUDGET_APPROVED",
                "spending_authority": "AVAILABLE",
                "detail_admission_hash": f"sha256:{'d' * 64}",
                "budget_request_id": "73d19ba6-17c0-4f44-a0de-8d22e3547dc3",
            }, 200
        if method == "POST" and path.endswith(":request-approval"):
            return _approval_receipt(), 200
        return item, 200


class RejectedEos(FakeEos):
    def request(self, method, path, **kwargs):
        self.calls.append({"method": method, "path": path, **kwargs})
        rejected = {
            **_application(),
            "state": "REJECTED",
            "decided_at": "2026-12-05T03:04:05Z",
        }
        if method == "GET" and path == "/internal/v2/project-applications":
            return {
                "schema_version": "eos_project_application_list.v1",
                "items": [rejected],
                "next_cursor": None,
            }, 200
        if method == "POST" and path == (
            "/internal/v2/project-application-rejection-receipts:resolve"
        ):
            assert kwargs["payload"] == {"project_request_codes": [REQUEST_CODE]}
            return {
                "schema_version": (
                    "eos_project_application_rejection_receipt_list.v1"
                ),
                "items": [
                    {
                        "project_request_code": REQUEST_CODE,
                        "rejected_at": "2026-12-05T03:04:05Z",
                        "rejection_reason": "사업 범위를 보완해 주세요.",
                        "stage_order": 2,
                    }
                ],
            }, 200
        return rejected, 200


def _headers() -> dict[str, str]:
    token = issue_mock_user_token(tenant_id="VO00", user_id="employee-8101")
    return {"Authorization": f"Bearer {token.access_token}"}


def _client(source: FakeEos | None = None):
    app = FastAPI()
    fake = source or FakeEos()
    register_project_application_facade_routes(app, eos_client=fake)
    return TestClient(app), fake


def _draft_payload() -> dict[str, Any]:
    return {
        "purpose_type": "D",
        "name": "Project Application",
        "project_manager_subject_id": "employee-8103",
        "initial_members": [{"subject_id": "employee-8104", "member_role": "MEMBER"}],
        "start_date": "2027-01-01",
        "end_date": "2027-12-31",
        "currency": "KRW",
    }


def test_facade_lists_and_projects_applicant_owned_items() -> None:
    client, source = _client()
    response = client.get(
        "/api/v1/project-applications",
        params={"state": "DRAFT", "limit": 25},
        headers=_headers(),
    )
    assert response.status_code == 200
    assert source.calls[0]["tenant_id"] == "VO00"
    assert source.calls[0]["subject_id"] == "employee-8101"
    assert source.calls[0]["params"] == {"state": "DRAFT", "limit": 25}
    body = response.json()
    assert body["schema_version"] == "ae_project_application_list.v1"
    assert body["items"][0]["project_request_code"] == REQUEST_CODE
    assert body["items"][0]["initial_members"][2]["member_role"] == "MEMBER"
    assert "application_id" not in response.text
    assert "request_hash" not in response.text
    assert "tenant_id" not in response.text


def test_facade_forwards_finance_budget_detail_review_view() -> None:
    client, source = _client()
    response = client.get(
        "/api/v1/project-applications",
        params={"view": "BUDGET_DETAIL_REVIEW", "limit": 25},
        headers=_headers(),
    )
    assert response.status_code == 200
    assert source.calls[0]["params"] == {
        "view": "BUDGET_DETAIL_REVIEW",
        "limit": 25,
    }


def test_facade_projects_requester_rejection_receipt_from_authority() -> None:
    client, source = _client(RejectedEos())
    response = client.get("/api/v1/project-applications", headers=_headers())
    assert response.status_code == 200
    receipt = response.json()["items"][0]["rejection_receipt"]
    assert receipt == {
        "project_request_code": REQUEST_CODE,
        "rejected_at": "2026-12-05T03:04:05Z",
        "rejection_reason": "사업 범위를 보완해 주세요.",
        "stage_order": 2,
    }
    assert source.calls[-1]["subject_id"] == "employee-8101"


def test_facade_accepts_equivalent_rejection_timestamp_offsets() -> None:
    source = RejectedEos()
    original = source.request

    def offset_decision(method, path, **kwargs):
        body, status = original(method, path, **kwargs)
        if method == "GET" and path == "/internal/v2/project-applications":
            body["items"][0]["decided_at"] = "2026-12-05T12:04:05+09:00"
        return body, status

    source.request = offset_decision  # type: ignore[method-assign]
    client, _ = _client(source)
    response = client.get("/api/v1/project-applications", headers=_headers())

    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["decided_at"] == "2026-12-05T03:04:05Z"
    assert item["decided_at"] == item["rejection_receipt"]["rejected_at"]


def test_facade_rejects_incomplete_rejection_receipt_projection() -> None:
    source = RejectedEos()
    original = source.request

    def malformed(method, path, **kwargs):
        body, status = original(method, path, **kwargs)
        if path.endswith("rejection-receipts:resolve"):
            body = {**body, "items": []}
        return body, status

    source.request = malformed  # type: ignore[method-assign]
    client, _ = _client(source)
    response = client.get("/api/v1/project-applications", headers=_headers())
    assert response.status_code == 502


def test_facade_projects_single_requester_rejection_receipt() -> None:
    client, source = _client(RejectedEos())
    response = client.get(
        f"/api/v1/project-applications/{REQUEST_CODE}", headers=_headers()
    )
    assert response.status_code == 200
    assert response.json()["rejection_receipt"]["stage_order"] == 2
    assert source.calls[-1]["path"].endswith("rejection-receipts:resolve")


def test_rejection_receipt_attachment_returns_unchanged_non_rejected_body() -> None:
    source = FakeEos()
    body = _application()
    projected = project_application_facade._attach_requester_rejection_receipts(
        body,
        client=source,
        tenant_id="VO00",
        subject_id="employee-8101",
        request_id="request-1",
        trace_id="trace-1",
        list_response=False,
    )
    assert projected is body
    assert source.calls == []


@pytest.mark.parametrize(
    "mode",
    (
        "list_shape",
        "application_shape",
        "request_code",
        "receipt_schema",
        "receipt_list_shape",
        "receipt_shape",
        "receipt_duplicate",
        "receipt_code_set",
    ),
)
def test_rejection_receipt_attachment_rejects_malformed_authority_data(
    mode: str,
) -> None:
    source = RejectedEos()
    body: dict[str, Any] = {
        "schema_version": "eos_project_application_list.v1",
        "items": [
            {
                **_application(),
                "state": "REJECTED",
                "decided_at": "2026-12-05T03:04:05Z",
            }
        ],
    }
    if mode == "list_shape":
        body["items"] = "invalid"
    elif mode == "application_shape":
        body["items"] = [None]
    elif mode == "request_code":
        body["items"][0]["project_request_code"] = "invalid"
    else:
        original = source.request

        def malformed(method, path, **kwargs):
            response, status = original(method, path, **kwargs)
            if path.endswith("rejection-receipts:resolve"):
                if mode == "receipt_schema":
                    response = {**response, "schema_version": "unknown.v1"}
                elif mode == "receipt_list_shape":
                    response = {**response, "items": "invalid"}
                elif mode == "receipt_shape":
                    response = {**response, "items": [None]}
                elif mode == "receipt_duplicate":
                    response = {**response, "items": response["items"] * 2}
                elif mode == "receipt_code_set":
                    response = {
                        **response,
                        "items": [
                            {
                                **response["items"][0],
                                "project_request_code": "VO00R269999",
                            }
                        ],
                    }
            return response, status

        source.request = malformed  # type: ignore[method-assign]
    with pytest.raises(ProjectApplicationFacadeError):
        project_application_facade._attach_requester_rejection_receipts(
            body,
            client=source,
            tenant_id="VO00",
            subject_id="employee-8101",
            request_id="request-1",
            trace_id="trace-1",
            list_response=True,
        )


@pytest.mark.parametrize(
    ("state", "receipt", "decided_at"),
    (
        ("DRAFT", {"unexpected": True}, None),
        ("REJECTED", None, "2026-12-05T03:04:05Z"),
        (
            "REJECTED",
            {
                "project_request_code": "VO00R269999",
                "rejected_at": "2026-12-05T03:04:05Z",
                "rejection_reason": "reason",
                "stage_order": 1,
            },
            "2026-12-05T03:04:05Z",
        ),
        (
            "REJECTED",
            {
                "project_request_code": REQUEST_CODE,
                "rejected_at": "2026-12-05T03:04:05Z",
                "rejection_reason": "reason",
                "stage_order": 1,
            },
            None,
        ),
        (
            "REJECTED",
            {
                "project_request_code": REQUEST_CODE,
                "rejected_at": "2026-12-05T03:04:06Z",
                "rejection_reason": "reason",
                "stage_order": 1,
            },
            "2026-12-05T03:04:05Z",
        ),
        (
            "REJECTED",
            {
                "project_request_code": REQUEST_CODE,
                "rejected_at": "not-a-timestamp",
                "rejection_reason": "reason",
                "stage_order": 1,
            },
            "2026-12-05T03:04:05Z",
        ),
        (
            "REJECTED",
            {
                "project_request_code": REQUEST_CODE,
                "rejected_at": "2026-12-05T03:04:05",
                "rejection_reason": "reason",
                "stage_order": 1,
            },
            "2026-12-05T03:04:05Z",
        ),
    ),
)
def test_rejection_receipt_projection_fails_closed(
    state: str, receipt: Any, decided_at: str | None
) -> None:
    with pytest.raises(ProjectApplicationFacadeError):
        project_application_facade._project_application_rejection_receipt(
            receipt,
            project_request_code=REQUEST_CODE,
            state=state,
            decided_at=decided_at,
        )


def test_project_application_list_rejects_non_sequence_items() -> None:
    with pytest.raises(ProjectApplicationFacadeError):
        project_application_facade._project_application_list(
            {
                "schema_version": "eos_project_application_list.v1",
                "items": "invalid",
                "next_cursor": None,
            }
        )


def test_project_attachment_projection_rejects_malformed_manifest() -> None:
    with pytest.raises(ProjectApplicationFacadeError):
        project_application_facade._project_attachment_manifest_projection(
            {"schema_version": "unknown.v1"}
        )


def test_facade_lists_active_company_references_without_internal_ids() -> None:
    client, source = _client()
    response = client.get(
        "/api/v1/project-application-references/legal-entities",
        headers=_headers(),
    )
    assert response.status_code == 200
    assert source.calls[0]["path"] == (
        "/internal/v2/project-application-references/legal-entities"
    )
    assert response.json() == {
        "schema_version": "ae_project_application_company_reference_list.v1",
        "items": [
            {
                "company_id": COMPANY_ID,
                "company_code": "VO00",
                "name": "VO00 Company",
                "functional_currency": "KRW",
            }
        ],
    }


def test_facade_projects_only_consistent_active_handoff_readiness() -> None:
    source = FakeEos()

    def approved_request(method, path, **kwargs):
        source.calls.append({"method": method, "path": path, **kwargs})
        item = {
            **_application(),
            "state": "APPROVED",
            "approved_project_id": "4a233fa6-4134-44da-a6c8-108b9b49f1d2",
            "approved_project_code": PROJECT_CODE,
            "handoff_readiness": {
                "schema_version": "eos_project_handoff_readiness.v1",
                "project_code": PROJECT_CODE,
                "project_status": "ACTIVE",
                "project_version": 1,
                "authorization_sync_state": "IN_SYNC",
                "agent_sync_state": "IN_SYNC",
                "downstream_ready": True,
            },
        }
        return {
            "schema_version": "eos_project_application_list.v1",
            "items": [item],
            "next_cursor": None,
        }, 200

    source.request = approved_request
    client, _ = _client(source)
    response = client.get("/api/v1/project-applications", headers=_headers())
    assert response.status_code == 200
    assert response.json()["items"][0]["handoff_readiness"] == {
        "schema_version": "ae_project_handoff_readiness.v1",
        "project_code": PROJECT_CODE,
        "project_status": "ACTIVE",
        "project_version": 1,
        "authorization_sync_state": "IN_SYNC",
        "agent_sync_state": "IN_SYNC",
        "budget_readiness": "LEGACY_NOT_DECLARED",
        "budget_block_reason": None,
        "spending_authority": "BLOCKED",
        "downstream_ready": True,
    }

    def inconsistent_request(method, path, **kwargs):
        body, status = approved_request(method, path, **kwargs)
        body["items"][0]["handoff_readiness"]["agent_sync_state"] = "PENDING"
        return body, status

    source.request = inconsistent_request
    rejected = client.get("/api/v1/project-applications", headers=_headers())
    assert rejected.status_code == 502
    assert rejected.json()["error_code"] == "ae.project_application_response_invalid"


def test_facade_create_generates_identity_and_ignores_no_authority_fields() -> None:
    client, source = _client()
    response = client.post(
        "/api/v1/project-applications", json=_draft_payload(), headers=_headers()
    )
    assert response.status_code == 201
    payload = source.calls[0]["payload"]
    assert payload["application_id"]
    assert "project_owner_subject_id" not in payload
    assert "company_id" not in payload and "nvt_project_id" not in payload
    assert "tenant_id" not in payload and "applicant_subject_id" not in payload

    denied = client.post(
        "/api/v1/project-applications",
        json={**_draft_payload(), "tenant_id": "EVIL"},
        headers=_headers(),
    )
    assert denied.status_code == 422
    assert len(source.calls) == 1

    authority_denied = client.post(
        "/api/v1/project-applications",
        json={**_draft_payload(), "company_id": COMPANY_ID},
        headers=_headers(),
    )
    assert authority_denied.status_code == 422
    assert len(source.calls) == 1


def test_facade_projects_budget_intent_and_forwards_detail_without_authority_fields() -> None:
    source = FakeEos()
    original = source.request
    rough = {
        "schema_version": "eos_project_budget_intent.v1",
        "mode": "ROUGH",
        "context_kind": "ANNUAL_MOTHER",
        "requested_posting_policy": "CHILD_ONLY",
        "fiscal_year": 2027,
        "effective_from": "2027-01-01",
        "effective_until": "2027-12-31",
        "rationale": "Annual ceiling",
        "rough": {"currency": "KRW", "total_amount": "1000000.0000"},
        "account_lines": [],
        "intent_hash": f"sha256:{'b' * 64}",
    }

    def with_budget(method, path, **kwargs):
        body, status = original(method, path, **kwargs)
        if method == "GET" and path == "/internal/v2/project-applications":
            body["items"][0]["payload"] = {
                **body["items"][0]["payload"],
                "schema_version": "eos_project_application_draft.v3",
                "budget_intent": rough,
            }
        return body, status

    source.request = with_budget  # type: ignore[method-assign]
    client, _ = _client(source)
    listed = client.get("/api/v1/project-applications", headers=_headers())
    assert listed.status_code == 200
    assert listed.json()["items"][0]["budget_intent"]["rough"] == {
        "currency": "KRW",
        "total_amount": "1000000.0000",
    }
    business_detail = {
        "schema_version": "eos_project_budget_intent.v1",
        "mode": "ACCOUNT_DETAILED",
        "requested_posting_policy": "CHILD_ONLY",
        "fiscal_year": 2027,
        "effective_from": "2027-01-01",
        "effective_until": "2027-12-31",
        "rationale": "Reviewed detail",
        "rough": None,
        "account_lines": [{
            "line_no": 1,
            "account_code": "8110",
            "currency": "KRW",
            "amount": "1000000.0000",
            "partition_intent": "UNALLOCATED_POOL",
            "effective_from": "2027-01-01",
            "effective_until": "2027-12-31",
            "rationale": "External labor",
        }],
    }
    admitted = client.post(
        f"/api/v1/project-applications/{REQUEST_CODE}:admit-budget-detail",
        headers=_headers(),
        json={"budget_intent": business_detail},
    )
    assert admitted.status_code == 200
    assert admitted.json() == {
        "schema_version": "ae_project_initial_budget_detail_admission.v1",
        "project_request_code": REQUEST_CODE,
        "project_code": PROJECT_CODE,
        "budget_readiness": "BUDGET_APPROVED",
        "spending_authority": "AVAILABLE",
        "detail_admission_hash": f"sha256:{'d' * 64}",
    }
    assert source.calls[-1]["payload"] == {"budget_intent": business_detail}
    denied = client.post(
        f"/api/v1/project-applications/{REQUEST_CODE}:admit-budget-detail",
        headers=_headers(),
        json={"budget_intent": business_detail, "tenant_id": "EVIL"},
    )
    assert denied.status_code == 422

    valid_source_request = source.request

    def with_invalid_budget_readiness(method, path, **kwargs):
        body, status = valid_source_request(method, path, **kwargs)
        if method == "POST" and path.endswith(":admit-budget-detail"):
            body["budget_readiness"] = "BUDGET_DETAIL_REQUIRED"
        return body, status

    source.request = with_invalid_budget_readiness  # type: ignore[method-assign]
    invalid_receipt = client.post(
        f"/api/v1/project-applications/{REQUEST_CODE}:admit-budget-detail",
        headers=_headers(),
        json={"budget_intent": business_detail},
    )
    assert invalid_receipt.status_code == 502
    assert invalid_receipt.json()["error_code"] == "ae.project_application_response_invalid"

def test_facade_get_revise_submit_and_request_approval() -> None:
    client, source = _client()
    assert (
        client.get(
            f"/api/v1/project-applications/{REQUEST_CODE}", headers=_headers()
        ).status_code
        == 200
    )
    revised = client.patch(
        f"/api/v1/project-applications/{REQUEST_CODE}",
        json={**_draft_payload(), "expected_version": 1},
        headers=_headers(),
    )
    assert revised.status_code == 200
    assert source.calls[-1]["payload"]["expected_version"] == 1
    submitted = client.post(
        f"/api/v1/project-applications/{REQUEST_CODE}:submit",
        json={"expected_version": 1},
        headers=_headers(),
    )
    assert submitted.status_code == 200
    requested = client.post(
        f"/api/v1/project-applications/{REQUEST_CODE}:request-approval",
        json={"expected_version": 2, "approval_policy_id": POLICY_ID},
        headers=_headers(),
    )
    assert requested.status_code == 200
    assert requested.json() == {
        "schema_version": "eos_project_application_approval_receipt.v1",
        "created": True,
        "approval_domain": "BUSINESS_FORMAL",
        "approval_case_id": APPROVAL_CASE_ID,
        "project_request_code": REQUEST_CODE,
        "application_revision": 1,
        "application_state": "SUBMITTED",
        "approval_state": "PENDING",
        "active_stage_order": 1,
        "stage_count": 2,
        "approved_project_code": None,
        "approval_line_summary": {
            "schema_version": "ae_project_application_approval_line_summary.v1",
            "line_revision_id": "d0e1d8d6-83b8-4c5c-81ca-f723a90594bf",
            "semantic_hash": f"sha256:{'b' * 64}",
            "counts": {"approval": 1, "consent": 1, "reference": 1},
            "reference_subject_ids": ["employee-8104"],
            "reference_delivery_count": 1,
        },
    }
    assert "wc_publication" not in requested.text
    assert "authority_hash" not in requested.text
    assert source.calls[-1]["payload"] == {
        "expected_version": 2,
        "approval_policy_id": POLICY_ID,
    }
    assert source.calls[-1]["path"].endswith(":request-approval")

    resolved = client.post(
        f"/api/v1/project-applications/{REQUEST_CODE}:request-approval",
        json={"expected_version": 2},
        headers=_headers(),
    )
    assert resolved.status_code == 200
    assert source.calls[-1]["payload"] == {"expected_version": 2}


@pytest.mark.parametrize(
    "changes",
    [
        {"schema_version": "unknown"},
        {"project_request_code": "INVALID"},
        {"created": "true"},
        {"approval_domain": "NSL_WRITE"},
        {"active_stage_order": True},
        {"active_stage_order": 0},
        {"active_stage_order": "1"},
        {"active_stage_order": 3},
        {"approved_project_code": "INVALID"},
        {"application_state": "DRAFT"},
        {"active_stage_order": None},
        {"approval_state": "APPROVED", "active_stage_order": None},
        {
            "application_state": "APPROVED",
            "approval_state": "APPROVED",
            "active_stage_order": None,
        },
        {
            "application_state": "APPROVED",
            "approval_state": "APPROVED",
            "active_stage_order": 1,
            "approved_project_code": PROJECT_CODE,
        },
        {
            "approval_state": "REJECTED",
            "active_stage_order": None,
        },
    ],
)
def test_facade_rejects_malformed_project_approval_receipts(changes) -> None:
    source = FakeEos()

    def malformed_request(method, path, **kwargs):
        source.calls.append({"method": method, "path": path, **kwargs})
        return {**_approval_receipt(), **changes}, 200

    source.request = malformed_request
    client, _ = _client(source)
    response = client.post(
        f"/api/v1/project-applications/{REQUEST_CODE}:request-approval",
        json={"expected_version": 2},
        headers=_headers(),
    )
    assert response.status_code == 502
    assert response.json()["error_code"] == "ae.project_application_response_invalid"


def test_approval_line_summary_rejects_malformed_authority_receipts() -> None:
    valid = _approval_receipt()
    assert project_application_facade._project_application_approval_line_summary(
        {**valid, "approval_line_revision": None}, stage_count=2
    ) is None

    invalid_receipts: list[tuple[dict[str, Any], int]] = []

    def append(changes: dict[str, Any], *, stage_count: int = 2) -> None:
        receipt = deepcopy(valid)
        receipt.update(changes)
        invalid_receipts.append((receipt, stage_count))

    append({"approval_line_revision": "not-an-object"})

    for key, value in (
        ("counts", "not-an-object"),
        ("entries", "not-a-list"),
    ):
        line = deepcopy(valid["approval_line_revision"])
        line[key] = value
        append({"approval_line_revision": line})

    for key, value in (
        ("approval", True),
        ("approval", "1"),
        ("approval", -1),
        ("approval", 5),
        ("consent", 6),
        ("reference", 6),
    ):
        line = deepcopy(valid["approval_line_revision"])
        line["counts"][key] = value
        append({"approval_line_revision": line})

    append({}, stage_count=3)

    line = deepcopy(valid["approval_line_revision"])
    line["entries"].append("not-an-object")
    append({"approval_line_revision": line})

    line = deepcopy(valid["approval_line_revision"])
    line["entries"][-1]["principal_ref"] = " "
    append({"approval_line_revision": line})

    line = deepcopy(valid["approval_line_revision"])
    line["counts"]["reference"] = 2
    line["entries"].append(deepcopy(line["entries"][-1]))
    append({"approval_line_revision": line})

    append({"reference_publication": "not-an-object"})
    append({"reference_publication": {"references": "not-a-list"}})
    append({"reference_publication": {"references": ["not-an-object"]}})

    for changes in (
        {"created": "true"},
        {"work_item": "not-an-object"},
        {"work_item": {"routing_mode": "APPROVAL"}},
        {"work_item": {"routing_mode": "REFERENCE"}},
        {
            "work_item": {
                "routing_mode": "REFERENCE",
                "target_approver_ref": "employee-9999",
            }
        },
    ):
        publication = deepcopy(valid["reference_publication"])
        publication["references"][0].update(changes)
        append({"reference_publication": publication})

    for receipt, stage_count in invalid_receipts:
        with pytest.raises(ProjectApplicationFacadeError) as error:
            project_application_facade._project_application_approval_line_summary(
                receipt, stage_count=stage_count
            )
        assert error.value.error_code == "ae.project_application_response_invalid"


@pytest.mark.parametrize(
    ("approval_state", "application_state", "approved_project_code"),
    [
        ("APPROVED", "APPROVED", PROJECT_CODE),
        ("REJECTED", "REJECTED", None),
    ],
)
def test_facade_projects_terminal_project_approval_receipts(
    approval_state, application_state, approved_project_code
) -> None:
    source = FakeEos()

    def terminal_request(method, path, **kwargs):
        source.calls.append({"method": method, "path": path, **kwargs})
        return {
            **_approval_receipt(),
            "application_state": application_state,
            "approval_state": approval_state,
            "active_stage_order": None,
            "approved_project_code": approved_project_code,
        }, 200

    source.request = terminal_request
    client, _ = _client(source)
    response = client.post(
        f"/api/v1/project-applications/{REQUEST_CODE}:request-approval",
        json={"expected_version": 2},
        headers=_headers(),
    )
    assert response.status_code == 200
    assert response.json()["approval_state"] == approval_state


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        (f"/api/v1/project-applications/{REQUEST_CODE}", {"expected_version": 0}),
        (
            f"/api/v1/project-applications/{REQUEST_CODE}:request-approval",
            {"expected_version": 1, "approval_policy_id": "invalid"},
        ),
    ],
)
def test_facade_rejects_invalid_local_commands(path, payload) -> None:
    client, source = _client()
    method = client.patch if ":request-approval" not in path else client.post
    response = method(path, json=payload, headers=_headers())
    assert response.status_code == 422
    assert source.calls == []


def test_facade_requires_browser_and_maps_upstream_errors() -> None:
    client, source = _client(
        FakeEos(
            error=ProjectApplicationFacadeError(
                409, "EOS_PROJECT_APPLICATION_VERSION_CONFLICT", "stale"
            )
        )
    )
    assert client.get("/api/v1/project-applications").status_code == 401
    failed = client.get("/api/v1/project-applications", headers=_headers())
    assert failed.status_code == 409
    assert failed.json()["error_code"] == "EOS_PROJECT_APPLICATION_VERSION_CONFLICT"
    assert len(source.calls) == 1

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(
            project_application_facade,
            "authorize_ae_facade_route_request",
            lambda *_a, **_k: SimpleNamespace(browser_context=None),
        )
        denied = client.get("/api/v1/project-applications", headers=_headers())
        assert denied.status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"schema_version": "bad", "items": [], "next_cursor": None},
        {
            "schema_version": "eos_project_application_list.v1",
            "items": "bad",
            "next_cursor": None,
        },
        {
            "schema_version": "eos_project_application_list.v1",
            "items": [],
            "next_cursor": "bad",
        },
        {
            "schema_version": "eos_project_application_list.v1",
            "items": [{}],
            "next_cursor": None,
        },
    ],
)
def test_facade_fails_closed_on_malformed_upstream(body) -> None:
    class Malformed(FakeEos):
        def request(self, *_args, **_kwargs):
            return body, 200

    client, _source = _client(Malformed())
    response = client.get("/api/v1/project-applications", headers=_headers())
    assert response.status_code == 502


def test_http_client_signed_forwarding_and_failure_mapping(monkeypatch) -> None:
    monkeypatch.setenv("NEX_EOS_BASE_URL", "http://eos.test")
    monkeypatch.setenv("NEX_AE_TO_EOS_SERVICE_TOKEN", "service-token")
    built = build_default_eos_project_application_client()
    assert built.base_url == "http://eos.test"
    assert built.service_token == "service-token"

    captured: dict[str, Any] = {}

    def request(method, url, **kwargs):
        captured.update({"method": method, "url": url, **kwargs})
        return httpx.Response(200, json=_application())

    monkeypatch.setattr(
        project_application_facade,
        "resolve_ae_outbound_service_token",
        lambda *_a, **_k: "resolved-token",
    )
    monkeypatch.setattr(project_application_facade.httpx, "request", request)
    client = HttpEosProjectApplicationClient(base_url="http://eos.test")
    body, status = client.request(
        "GET",
        f"/internal/v2/project-applications/{REQUEST_CODE}",
        tenant_id="VO00",
        subject_id="employee-8101",
        request_id="req-1",
        trace_id="a" * 32,
    )
    assert status == 200 and body["project_request_code"] == REQUEST_CODE
    assert captured["headers"]["Authorization"] == "Bearer resolved-token"
    assert captured["headers"]["X-NeX-Subject-Id"] == "employee-8101"

    monkeypatch.setattr(
        project_application_facade.httpx,
        "request",
        lambda *_a, **_k: httpx.Response(
            403, json={"error_code": "DENIED", "detail": "denied"}
        ),
    )
    with pytest.raises(ProjectApplicationFacadeError) as denied:
        client.request(
            "GET",
            "/internal/v2/project-applications",
            tenant_id="VO00",
            subject_id="employee-8101",
            request_id="req-2",
            trace_id="b" * 32,
        )
    assert denied.value.status_code == 403

    monkeypatch.setattr(
        project_application_facade.httpx,
        "request",
        lambda *_a, **_k: (_ for _ in ()).throw(httpx.ConnectError("offline")),
    )
    with pytest.raises(ProjectApplicationFacadeError) as unavailable:
        client.request(
            "GET",
            "/internal/v2/project-applications",
            tenant_id="VO00",
            subject_id="employee-8101",
            request_id="req-3",
            trace_id="c" * 32,
        )
    assert unavailable.value.status_code == 503


def test_facade_forwards_cursor_and_rejects_invalid_request_code() -> None:
    client, source = _client()
    listed = client.get(
        "/api/v1/project-applications",
        params={"cursor": "cursor-2"},
        headers=_headers(),
    )
    assert listed.status_code == 200
    assert source.calls[0]["params"] == {"limit": 50, "cursor": "cursor-2"}

    rejected = client.get(
        "/api/v1/project-applications/not-a-request-code",
        headers=_headers(),
    )
    assert rejected.status_code == 422
    assert rejected.json()["error_code"] == (
        "ae.project_application_request_code_invalid"
    )
    assert len(source.calls) == 1


def test_project_application_facade_error_uses_safe_detail() -> None:
    error = ProjectApplicationFacadeError(502, "safe.code", "safe detail", True)
    assert str(error) == "safe detail"


def test_reference_projections_fail_closed_on_malformed_values() -> None:
    invalid_calls = [
        lambda: project_application_facade._project_nvt_reference_list(
            {"items": "not-a-list"}
        ),
        lambda: project_application_facade._project_nvt_reference_list(
            {"items": ["not-an-object"]}
        ),
        lambda: project_application_facade._project_nvt_reference_list(
            {
                "items": [
                    {
                        "status": "INACTIVE",
                        "nvt_project_id": NVT_ID,
                        "nvt_project_code": "NVT-1",
                        "name": "NVT Project",
                    }
                ]
            }
        ),
        lambda: project_application_facade._project_company_reference_list(
            {"schema_version": "unknown", "items": []}
        ),
        lambda: project_application_facade._project_company_reference_list(
            {
                "schema_version": (
                    "eos_project_application_company_reference_list.v1"
                ),
                "items": "not-a-list",
            }
        ),
        lambda: project_application_facade._project_company_reference_list(
            {
                "schema_version": (
                    "eos_project_application_company_reference_list.v1"
                ),
                "items": ["not-an-object"],
            }
        ),
    ]

    for call in invalid_calls:
        with pytest.raises(ProjectApplicationFacadeError) as error:
            call()
        assert error.value.error_code == "ae.project_application_response_invalid"


def test_application_projection_helpers_reject_malformed_values() -> None:
    def changed_item(**changes: Any) -> dict[str, Any]:
        item = _application()
        item.update(changes)
        return item

    invalid_items: list[Any] = [
        "not-an-object",
        changed_item(project_request_code="INVALID"),
        changed_item(approved_project_code="INVALID"),
        changed_item(payload={**_application()["payload"], "initial_members": "bad"}),
        changed_item(applicant_subject_id=" "),
        changed_item(created_at=42),
        changed_item(current_revision=True),
        changed_item(state="UNKNOWN"),
        changed_item(
            payload={**_application()["payload"], "parent_project_id": "bad-uuid"}
        ),
        changed_item(payload={**_application()["payload"], "company_id": "bad-uuid"}),
        changed_item(
            payload={**_application()["payload"], "initial_members": ["bad-member"]}
        ),
    ]

    for value in invalid_items:
        with pytest.raises(ProjectApplicationFacadeError) as error:
            project_application_facade._project_application_item(value)
        assert error.value.status_code == 502


def test_handoff_projection_rejects_inconsistent_authority_states() -> None:
    ready = {
        "schema_version": "eos_project_handoff_readiness.v1",
        "project_code": PROJECT_CODE,
        "project_status": "ACTIVE",
        "project_version": 1,
        "authorization_sync_state": "IN_SYNC",
        "agent_sync_state": "IN_SYNC",
        "downstream_ready": True,
    }
    invalid_calls = [
        lambda: project_application_facade._project_handoff_readiness(
            ready,
            application_state="DRAFT",
            approved_project_code=None,
        ),
        lambda: project_application_facade._project_handoff_readiness(
            None,
            application_state="APPROVED",
            approved_project_code=PROJECT_CODE,
        ),
        lambda: project_application_facade._project_handoff_readiness(
            {**ready, "schema_version": "unknown"},
            application_state="APPROVED",
            approved_project_code=PROJECT_CODE,
        ),
        lambda: project_application_facade._project_handoff_readiness(
            {**ready, "project_code": "VO00D260002"},
            application_state="APPROVED",
            approved_project_code=PROJECT_CODE,
        ),
        lambda: project_application_facade._project_handoff_readiness(
            {**ready, "downstream_ready": "true"},
            application_state="APPROVED",
            approved_project_code=PROJECT_CODE,
        ),
    ]

    for call in invalid_calls:
        with pytest.raises(ProjectApplicationFacadeError) as error:
            call()
        assert error.value.retryable is True


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"{"),
        httpx.Response(200, json=["not-an-object"]),
    ],
)
def test_http_response_projection_rejects_malformed_bodies(response) -> None:
    with pytest.raises(ProjectApplicationFacadeError) as error:
        project_application_facade._response_body(response)
    assert error.value.error_code == "ae.project_application_response_invalid"
