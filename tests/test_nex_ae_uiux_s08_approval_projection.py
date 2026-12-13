from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from nex_ae_api.approval_facade import (
    ApprovalFacadeError,
    register_approval_facade_routes,
)
from nex_ae_api.approval_projection import (
    ApprovalProjectionError,
    build_user_approval_projection,
)
from nex_runtime import issue_mock_user_token

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = (
    ROOT
    / "contracts/schemas/service/nex_ae_api/user_approval_projection.v1.schema.json"
)
GATE_ID = "82000000-0000-4000-8000-000000000008"


def _gate(*, formal: bool = False, summary: str = "전표 등록 요청을 검토합니다."):
    gate: dict[str, Any] = {
        "schema_version": "human_gate_view.p8.v1",
        "gate_id": GATE_ID,
        "approval_domain": "BUSINESS_FORMAL" if formal else "NSL_WRITE",
        "state": "PENDING",
        "title": "승인 요청",
        "summary": summary,
        "action_ref": f"/api/v1/approval-gates/{GATE_ID}",
        "approval_provider_type": "EOS" if formal else "NSL",
        "approval_target_ref": "eos-stage-s08" if formal else "nsl-request-s08",
        "business_operation_id": "operation-s08" if formal else None,
        "expires_at": "2026-11-09T09:00:00Z",
    }
    if formal:
        gate["formal_approval"] = {
            "schema_version": "business_formal_gate_view.p8.v1",
            "current_stage": 1,
            "stage_count": 2,
            "requested_role": "TEAM_LEAD",
            "eos_target_ref": "eos-stage-s08",
            "org_unit_id": "org-finance",
            "project_id": "project-nvt",
            "terminal_state": None,
        }
    return gate


def _detail(*, formal: bool = False, summary: str = "전표 등록 요청을 검토합니다."):
    return {
        "schema_version": "wc_approval_gate_detail.v1",
        "gate": _gate(formal=formal, summary=summary),
        "created_at": "2026-11-08T08:00:00Z",
        "version": 1,
        "decision_options": ["APPROVE", "REJECT"],
    }


class FakeWcApprovalClient:
    def __init__(
        self,
        detail: dict[str, Any] | None = None,
        error: ApprovalFacadeError | None = None,
    ):
        self.detail = detail or _detail(formal=True)
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def get_gate(self, approval_work_item_id: str, **kwargs):
        self.calls.append({"approval_work_item_id": approval_work_item_id, **kwargs})
        if self.error is not None:
            raise self.error
        return self.detail

    def list_gates(self, **kwargs):  # pragma: no cover - route protocol only
        raise AssertionError("not used")

    def decide_gate(self, *args, **kwargs):  # pragma: no cover - route protocol only
        raise AssertionError("not used")


def _headers(*, tenant_id: str = "tenant-s08") -> dict[str, str]:
    token = issue_mock_user_token(tenant_id=tenant_id, user_id="approver-s08")
    return {"Authorization": f"Bearer {token.access_token}"}


def _client(source: FakeWcApprovalClient) -> TestClient:
    app = FastAPI()
    register_approval_facade_routes(app, wc_client=source)
    return TestClient(app)


def _validate_schema(value: dict[str, Any]) -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(value)


def test_projection_is_schema_valid_and_keeps_absent_authority_open() -> None:
    detail = _detail()
    detail["gate"] = {**detail["gate"], "expires_at": None}
    projection = build_user_approval_projection(
        tenant_id="tenant-s08",
        detail=detail,
    )

    _validate_schema(projection)
    assert projection["requested_at"] == {
        "status": "AVAILABLE",
        "value": "2026-11-08T08:00:00Z",
    }
    assert projection["requester"] == {"status": "OPEN", "display_name": None}
    assert projection["project"]["id_status"] == "OPEN"
    assert projection["amount"] == {
        "status": "OPEN",
        "value": None,
        "currency": None,
    }
    assert projection["accounts"] == {"status": "OPEN", "items": []}
    assert projection["expires_at"] is None
    assert projection["metadata"]["browser_join_required"] is False


def test_projection_admits_only_the_existing_formal_project_identity() -> None:
    projection = build_user_approval_projection(
        tenant_id="tenant-s08",
        detail=_detail(formal=True),
    )

    _validate_schema(projection)
    assert projection["project"] == {
        "id_status": "AVAILABLE",
        "project_id": "project-nvt",
        "display_status": "OPEN",
        "display_name": None,
    }
    assert projection["amount"]["status"] == "OPEN"
    assert projection["risk"]["status"] == "OPEN"
    assert projection["line_items"]["items"] == []


def test_projection_admits_schema_valid_project_application_review() -> None:
    summary = json.dumps(
        {
            "purpose": "PROJECT_APPLICATION",
            "project_request_code": "VO00R260001",
            "name": "신규 연구 Project",
            "requester_subject_id": "employee-s08",
        },
        separators=(",", ":"),
    )
    projection = build_user_approval_projection(
        tenant_id="tenant-s08",
        detail=_detail(formal=True, summary=summary),
        project_application_display={
            "schema_version": "eos_project_application_review_display.v1",
            "tenant_id": "tenant-s08",
            "project_request_code": "VO00R260001",
            "application_revision": 2,
            "application_state": "SUBMITTED",
            "approval_state": "PENDING",
            "name": "신규 연구 Project",
            "overview": "연구 범위와 기대 성과",
            "purpose_type": "D",
            "requester_subject_id": "employee-s08",
            "project_owner_subject_id": "employee-s08",
            "project_manager_subject_id": "manager-s08",
            "company_id": "82000000-0000-4000-8000-000000000081",
            "nvt_project_id": "82000000-0000-4000-8000-000000000082",
            "start_date": "2026-12-01",
            "end_date": "2027-11-30",
            "currency": "KRW",
            "initial_members": [
                {"subject_id": "employee-s08", "member_role": "OWNER"},
                {"subject_id": "manager-s08", "member_role": "MANAGER"},
            ],
            "reference_subject_ids": ["reference-s08"],
            "attachments": [{"attachment_id": "evidence-s08"}],
        },
    )

    _validate_schema(projection)
    assert projection["project_application"]["overview"] == "연구 범위와 기대 성과"
    assert projection["project_application"]["attachment_count"] == 1
    assert projection["project_application"]["reference_subject_ids"] == [
        "reference-s08"
    ]


def test_projection_admits_v2_project_budget_for_human_committee_review() -> None:
    projection = build_user_approval_projection(
        tenant_id="tenant-s08",
        detail=_detail(formal=True),
        project_application_display={
            "schema_version": "eos_project_application_review_display.v2",
            "tenant_id": "tenant-s08",
            "project_request_code": "VO00R260001",
            "application_revision": 3,
            "application_state": "SUBMITTED",
            "approval_state": "PENDING",
            "name": "연간 공통비용 Project",
            "overview": "연간 운영 비용",
            "purpose_type": "O",
            "requester_subject_id": "employee-s08",
            "project_owner_subject_id": "employee-s08",
            "project_manager_subject_id": "manager-s08",
            "company_id": "82000000-0000-4000-8000-000000000081",
            "nvt_project_id": None,
            "start_date": "2027-01-01",
            "end_date": "2027-12-31",
            "currency": "KRW",
            "initial_members": [
                {"subject_id": "employee-s08", "member_role": "OWNER"},
                {"subject_id": "manager-s08", "member_role": "MANAGER"},
            ],
            "reference_subject_ids": [],
            "attachments": [],
            "budget_intent": {
                "schema_version": "eos_project_budget_intent.v1",
                "mode": "ACCOUNT_DETAILED",
                "context_kind": "ANNUAL_MOTHER",
                "requested_posting_policy": "CHILD_ONLY",
                "fiscal_year": 2027,
                "effective_from": "2027-01-01",
                "effective_until": "2027-12-31",
                "rationale": "연간 예산 심의",
                "rough": None,
                "account_lines": [
                    {
                        "line_no": 1,
                        "account_code": "8110",
                        "currency": "KRW",
                        "amount": "1000000.0000",
                        "effective_from": "2027-01-01",
                        "effective_until": "2027-12-31",
                        "rationale": "외부 인건비",
                        "partition_intent": "UNALLOCATED_POOL",
                    }
                ],
                "intent_hash": f"sha256:{'a' * 64}",
            },
        },
    )

    _validate_schema(projection)
    budget = projection["project_application"]["budget_intent"]
    assert budget["mode"] == "ACCOUNT_DETAILED"
    assert budget["account_lines"][0]["amount"] == "1000000.0000"
    assert "intent_hash" not in budget


def test_projection_admits_display_safe_business_authority_fields() -> None:
    summary = json.dumps(
        {
            "purpose": "DOCUMENT_SIGNOFF",
            "requester_subject_id": "employee-s08",
            "document_signoff": {
                "approved_amount": "15000000.0000",
                "approved_currency": "KRW",
                "valid_from": "2026-11-18T00:00:00Z",
                "allowed_project_codes": ["T001D260001"],
            },
        },
        separators=(",", ":"),
    )
    projection = build_user_approval_projection(
        tenant_id="tenant-s08",
        detail=_detail(formal=True, summary=summary),
    )

    _validate_schema(projection)
    assert projection["title"] == "품의서 결재"
    assert projection["requester"] == {
        "status": "AVAILABLE",
        "display_name": "employee-s08",
    }
    assert projection["project"]["display_name"] == "T001D260001"
    assert projection["amount"] == {
        "status": "AVAILABLE",
        "value": "15000000.0000",
        "currency": "KRW",
    }
    assert projection["business_date"] == {
        "status": "AVAILABLE",
        "value": "2026-11-18",
    }
    assert projection["summary"] == "품의 내용을 검토해 주세요."


def _accounting_document() -> dict[str, Any]:
    return {
        "schema_version": "eos_accounting_document_projection.v1",
        "project_code": "VO00D260001",
        "company_id": "company-s08",
        "approved_document_ref": "proposal-s08",
        "recognition_date": "2026-11-08",
        "currency": "KRW",
        "requester_subject_id": "employee-s08",
        "lines": [
            {
                "line_no": 1,
                "account_code": "510100",
                "account_name": "외주비",
                "description": None,
                "debit": "125000.00",
                "credit": "0.00",
                "currency": "KRW",
            },
            {
                "line_no": 2,
                "account_code": "210100",
                "account_name": "미지급금",
                "description": "거래처 지급",
                "debit": "0.00",
                "credit": "125000.00",
                "currency": "KRW",
            },
        ],
        "totals": {
            "debit": "125000.00",
            "credit": "125000.00",
            "difference": "0.00",
            "balanced": True,
        },
        "candidate_id": "82000000-0000-4000-8000-000000000009",
        "candidate_revision": 1,
        "candidate_hash": "sha256:" + "a" * 64,
        "approval_case_id": None,
    }


def test_projection_admits_canonical_accounting_document_and_structured_summary() -> None:
    projection = build_user_approval_projection(
        tenant_id="tenant-s08",
        detail=_detail(summary='{"kind":"accounting"}'),
        accounting_document=_accounting_document(),
    )

    assert projection["summary"] == "전표의 계정과목과 차대변 금액을 검토해 주세요."
    assert projection["accounting_document"]["status"] == "AVAILABLE"
    assert projection["accounting_document"]["totals"]["balanced"] is True
    assert projection["title"] == "전표 회계 승인"
    assert projection["requester"]["display_name"] == "employee-s08"
    assert projection["project"]["display_name"] == "VO00D260001"
    assert projection["amount"]["value"] == "125000.00"
    assert projection["business_date"]["value"] == "2026-11-08"
    assert [item["code"] for item in projection["accounts"]["items"]] == [
        "510100",
        "210100",
    ]
    assert projection["line_items"]["status"] == "AVAILABLE"
    assert [item["amount"] for item in projection["line_items"]["items"]] == [
        "125000.00",
        "125000.00",
    ]

    generic = build_user_approval_projection(
        tenant_id="tenant-s08",
        detail=_detail(summary='{"kind":"generic"}'),
    )
    assert generic["title"] == "보호된 업무 실행 승인"
    assert generic["summary"] == "보호된 업무 실행 요청입니다."

    unavailable = build_user_approval_projection(
        tenant_id="tenant-s08",
        detail=_detail(),
        accounting_diagnostic_code="ACCOUNTING_DOCUMENT_UNAVAILABLE",
    )
    assert unavailable["accounting_document"]["status"] == "UNAVAILABLE"


def test_document_signoff_summary_is_not_reclassified_by_accounting_projection() -> None:
    summary = json.dumps(
        {
            "purpose": "DOCUMENT_SIGNOFF",
            "requester_subject_id": "employee-s08",
            "document_signoff": {
                "approved_amount": "15000000.0000",
                "approved_currency": "KRW",
                "valid_from": "2026-11-18T00:00:00Z",
                "allowed_project_codes": ["T001D260001"],
            },
        },
        separators=(",", ":"),
    )

    projection = build_user_approval_projection(
        tenant_id="tenant-s08",
        detail=_detail(formal=True, summary=summary),
        accounting_document=_accounting_document(),
    )

    assert projection["title"] == "품의서 결재"
    assert projection["summary"] == "품의 내용을 검토해 주세요."


@pytest.mark.parametrize(
    "mutator",
    (
        lambda value: value.__setitem__("schema_version", "old"),
        lambda value: value.__setitem__("lines", []),
        lambda value: value.__setitem__("lines", ["bad"]),
        lambda value: value["lines"][0].__setitem__("line_no", 0),
        lambda value: value["lines"][0].__setitem__("account_name", "service_token"),
        lambda value: value["totals"].__setitem__("balanced", "yes"),
        lambda value: value.__setitem__("candidate_revision", 0),
    ),
)
def test_projection_rejects_malformed_or_unsafe_accounting_document(mutator) -> None:
    document = _accounting_document()
    mutator(document)

    with pytest.raises(ApprovalProjectionError):
        build_user_approval_projection(
            tenant_id="tenant-s08",
            detail=_detail(),
            accounting_document=document,
        )


def test_projection_rejects_control_characters_in_plain_summary() -> None:
    with pytest.raises(ApprovalProjectionError):
        build_user_approval_projection(
            tenant_id="tenant-s08",
            detail=_detail(summary="승인 요청\u0001"),
        )


def test_schema_admits_only_explicit_authoritative_business_values() -> None:
    projection = build_user_approval_projection(
        tenant_id="tenant-s08",
        detail=_detail(formal=True),
    )
    projection.update(
        requester={"status": "AVAILABLE", "display_name": "김승인"},
        project={
            **projection["project"],
            "display_status": "AVAILABLE",
            "display_name": "NVT 프로젝트",
        },
        amount={"status": "AVAILABLE", "value": "125000.00", "currency": "KRW"},
        business_date={"status": "AVAILABLE", "value": "2026-11-08"},
        accounts={
            "status": "AVAILABLE",
            "items": [{"code": "8110", "display_name": "여비교통비"}],
        },
        risk={
            "status": "AVAILABLE",
            "level": "LOW",
            "explanation": "예산 범위 내",
        },
        line_items={
            "status": "AVAILABLE",
            "items": [
                {
                    "line_no": 1,
                    "description": "출장 교통비",
                    "account_code": "8110",
                    "amount": "125000.00",
                    "currency": "KRW",
                }
            ],
        },
    )

    _validate_schema(projection)
    projection["amount"] = {
        "status": "OPEN",
        "value": "125000.00",
        "currency": "KRW",
    }
    with pytest.raises(ValidationError):
        _validate_schema(projection)


@pytest.mark.parametrize(
    "detail",
    (
        {**_detail(), "schema_version": "old"},
        {**_detail(), "gate": None},
        {**_detail(), "created_at": None},
        {**_detail(), "created_at": "2026-11-08T08:00:00"},
        {**_detail(), "created_at": "not-a-date"},
        _detail(summary='{"service_token":"private"}'),
        {**_detail(), "gate": {**_gate(), "approval_domain": "UNKNOWN"}},
        {**_detail(), "gate": {**_gate(), "state": "UNKNOWN"}},
        {**_detail(), "gate": {**_gate(), "gate_id": "not-a-uuid"}},
        {**_detail(), "gate": {**_gate(), "gate_id": "{" + GATE_ID + "}"}},
        {**_detail(), "gate": {**_gate(), "expires_at": "not-a-date"}},
        {
            **_detail(formal=True),
            "gate": {
                key: value
                for key, value in _gate(formal=True).items()
                if key != "formal_approval"
            },
        },
    ),
)
def test_projection_fails_closed_on_invalid_or_protected_source(detail) -> None:
    with pytest.raises(ApprovalProjectionError):
        build_user_approval_projection(tenant_id="tenant-s08", detail=detail)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("tenant_id", "other-tenant"),
        ("application_revision", True),
        ("overview", "unsafe\u0001overview"),
        ("initial_members", []),
        ("attachments", "invalid"),
        ("currency", "INVALID"),
    ),
)
def test_project_application_projection_rejects_malformed_display(
    field: str, value: object
) -> None:
    display = {
        "schema_version": "eos_project_application_review_display.v1",
        "tenant_id": "tenant-s08",
        "project_request_code": "VO00R260001",
        "application_revision": 1,
        "application_state": "SUBMITTED",
        "approval_state": "PENDING",
        "name": "Project",
        "overview": "overview",
        "purpose_type": "D",
        "requester_subject_id": "employee-s08",
        "project_owner_subject_id": "employee-s08",
        "project_manager_subject_id": "manager-s08",
        "company_id": "82000000-0000-4000-8000-000000000081",
        "nvt_project_id": "82000000-0000-4000-8000-000000000082",
        "start_date": None,
        "end_date": None,
        "currency": "KRW",
        "initial_members": [
            {"subject_id": "employee-s08", "member_role": "OWNER"}
        ],
        "reference_subject_ids": [],
        "attachments": [],
    }
    display[field] = value

    with pytest.raises(ApprovalProjectionError):
        build_user_approval_projection(
            tenant_id="tenant-s08",
            detail=_detail(
                formal=True,
                summary=(
                    '{"purpose":"PROJECT_APPLICATION",'
                    '"project_request_code":"VO00R260001","name":"Project"}'
                ),
            ),
            project_application_display=display,
        )


def test_projection_route_preserves_browser_tenant_and_wc_authorization() -> None:
    source = FakeWcApprovalClient()
    response = _client(source).get(
        f"/api/v1/approval-gates/{GATE_ID}/user-projection",
        headers=_headers(tenant_id="tenant-owner-s08"),
    )

    assert response.status_code == 200
    assert response.json()["tenant_id"] == "tenant-owner-s08"
    assert response.json()["requester"]["status"] == "OPEN"
    assert source.calls[0]["tenant_id"] == "tenant-owner-s08"
    assert source.calls[0]["subject_id"] == "approver-s08"


def test_projection_route_requires_session_and_maps_unsafe_source() -> None:
    source = FakeWcApprovalClient(_detail(summary='{"password":"private"}'))
    client = _client(source)

    missing = client.get(f"/api/v1/approval-gates/{GATE_ID}/user-projection")
    unsafe = client.get(
        f"/api/v1/approval-gates/{GATE_ID}/user-projection",
        headers=_headers(),
    )

    assert missing.status_code == 401
    assert unsafe.status_code == 502
    assert unsafe.json()["error_code"] == "ae.approval_projection_invalid"
    assert "private" not in unsafe.text


def test_projection_route_preserves_wc_authorization_failure() -> None:
    source = FakeWcApprovalClient(
        error=ApprovalFacadeError(
            403,
            "wc.approval_authorization_denied",
            "Current approval read authority was denied.",
        )
    )

    response = _client(source).get(
        f"/api/v1/approval-gates/{GATE_ID}/user-projection",
        headers=_headers(),
    )

    assert response.status_code == 403
    assert response.json()["error_code"] == "wc.approval_authorization_denied"
