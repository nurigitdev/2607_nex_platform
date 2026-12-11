from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api import project_budget_facade
from nex_ae_api.project_budget_facade import (
    HttpEosProjectBudgetClient,
    ProjectBudgetFacadeError,
    build_default_eos_project_budget_client,
    register_project_budget_facade_routes,
)
from nex_runtime import issue_mock_user_token

COMPANY_ID = "3c746864-fc1a-4df1-adab-eb7f9087b725"
OTHER_COMPANY_ID = "4c746864-fc1a-4df1-adab-eb7f9087b725"
BOOK_ID = "71f0f978-11b0-4134-9a95-76b41a30ed5c"
REQUEST_ID = "73d19ba6-17c0-4f44-a0de-8d22e3547dc2"
REVISION_ID = "83d19ba6-17c0-4f44-a0de-8d22e3547dc2"


def _headers() -> dict[str, str]:
    token = issue_mock_user_token(tenant_id="VO00", user_id="employee-8101")
    return {"Authorization": f"Bearer {token.access_token}"}


def _company(company_id: str = COMPANY_ID) -> dict[str, Any]:
    return {"company_id": company_id, "company_code": "VO00", "name": "누리보이스", "functional_currency": "KRW"}


def _book() -> dict[str, Any]:
    return {"tenant_id": "VO00", "company_id": COMPANY_ID, "budget_book_id": BOOK_ID, "book_version": 2, "fiscal_year": 2026, "mother_project_id": "93d19ba6-17c0-4f44-a0de-8d22e3547dc2", "mother_project_code": "VO00G260001", "posting_policy": "MOTHER_AND_CHILD", "state": "ACTIVE"}


def _request(state: str = "DRAFT") -> dict[str, Any]:
    return {"tenant_id": "VO00", "request_id": REQUEST_ID, "company_id": COMPANY_ID, "budget_book_id": BOOK_ID, "amendment_kind": "INCREASE", "requester_subject_id": "employee-8101", "state": state, "current_revision_no": 1, "version": 3, "approval_case_id": None, "current_revision": {"revision_id": REVISION_ID, "revision_no": 1, "expected_book_version": 2, "requested_posting_policy": None, "effective_date": "2026-12-11", "rationale": "예산 증액", "attachment_manifest": [], "attachment_manifest_hash": f"sha256:{'a' * 64}", "revision_hash": f"sha256:{'b' * 64}", "lines": []}}


@dataclass
class FakeEos:
    companies: list[dict[str, Any]] = field(default_factory=lambda: [_company()])
    calls: list[dict[str, Any]] = field(default_factory=list)
    malformed_execution: bool = False
    book_missing: bool = False

    def request(self, method, path, **kwargs):
        self.calls.append({"method": method, "path": path, **kwargs})
        if path.endswith("legal-entities"):
            return {"items": self.companies}, 200
        if path.endswith("budget-books/current"):
            if self.book_missing:
                raise ProjectBudgetFacadeError(404, "NOT_FOUND", "No book")
            return _book(), 200
        if path == "/internal/v2/finance/budget-execution":
            if self.malformed_execution:
                return {"lines": "bad", "views": {}}, 200
            return {"lines": [{"project_code": "VO00D260001", "account_code": "8110", "currency": "KRW", "partition_kind": "CHILD_PROJECT", "approved_amount": "1000.0000", "reserved_amount": "0.0000", "committed_amount": "100.0000", "posted_amount": "50.0000", "available_amount": "850.0000"}], "views": {"DIRECT": {"available": "0.0000"}, "CHILDREN": {"available": "850.0000"}, "CONSOLIDATED": {"available": "850.0000"}}}, 200
        if method == "GET" and path == "/internal/v2/finance/budget-requests":
            return {"items": [_request()]}, 200
        if method == "GET" and path.endswith(REQUEST_ID):
            return _request(), 200
        if path.endswith("/submit"):
            return _request("SUBMITTED"), 200
        if path.endswith("/approval"):
            return {"schema_version": "eos_budget_request_approval.v1", "request_id": REQUEST_ID}, 200
        if method == "POST":
            payload = kwargs["payload"]
            result = _request()
            result["request_id"] = payload["request_id"]
            result["current_revision"]["revision_id"] = payload["revision_id"]
            return result, 201
        raise AssertionError((method, path))


def _client(source: FakeEos | None = None):
    app = FastAPI()
    fake = source or FakeEos()
    register_project_budget_facade_routes(app, eos_client=fake)
    return TestClient(app), fake


def test_overview_projects_book_execution_and_owner_requests() -> None:
    client, source = _client()
    response = client.get("/api/v1/project-budgets/overview", params={"fiscal_year": 2026}, headers=_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["schema_version"] == "ae_project_budget_overview.v1"
    assert body["selected_company"]["company_code"] == "VO00"
    assert body["budget_book"]["posting_policy"] == "MOTHER_AND_CHILD"
    assert body["execution"]["lines"][0]["project_code"] == "VO00D260001"
    assert source.calls[1]["company_id"] == COMPANY_ID
    assert source.calls[-1]["params"] == {"requester_subject_id": "employee-8101"}


def test_overview_requires_explicit_authorized_company_when_multiple_exist() -> None:
    source = FakeEos(companies=[_company(), {**_company(OTHER_COMPANY_ID), "company_code": "VO01"}])
    client, _ = _client(source)
    assert client.get("/api/v1/project-budgets/overview?fiscal_year=2026", headers=_headers()).status_code == 422
    denied = client.get(f"/api/v1/project-budgets/overview?fiscal_year=2026&company_id={uuid(9)}", headers=_headers())
    assert denied.status_code == 403
    selected = client.get(f"/api/v1/project-budgets/overview?fiscal_year=2026&company_id={OTHER_COMPANY_ID}", headers=_headers())
    assert selected.status_code == 200


def test_overview_allows_missing_book_but_fails_closed_on_malformed_projection() -> None:
    source = FakeEos(book_missing=True)
    client, _ = _client(source)
    response = client.get("/api/v1/project-budgets/overview?fiscal_year=2026", headers=_headers())
    assert response.status_code == 200
    assert response.json()["budget_book"] is None
    source.malformed_execution = True
    assert client.get("/api/v1/project-budgets/overview?fiscal_year=2026", headers=_headers()).status_code == 502


def test_create_derives_subject_book_and_identifiers_from_authority() -> None:
    client, source = _client()
    response = client.post("/api/v1/project-budgets/requests", headers=_headers(), json={
        "company_id": COMPANY_ID, "amendment_kind": "INCREASE", "effective_date": "2026-12-11", "rationale": "추가 개발비", "lines": [],
        "requester_subject_id": "attacker", "budget_book_id": uuid(8), "request_id": uuid(7),
    })
    assert response.status_code == 201
    payload = source.calls[-1]["payload"]
    assert payload["requester_subject_id"] == "employee-8101"
    assert payload["budget_book_id"] == BOOK_ID
    assert payload["request_id"] not in {uuid(7), REQUEST_ID}
    assert payload["revision_id"] != REVISION_ID


def test_create_policy_change_and_invalid_contract_branches() -> None:
    client, source = _client()
    response = client.post("/api/v1/project-budgets/requests", headers=_headers(), json={"company_id": COMPANY_ID, "amendment_kind": "POLICY_CHANGE", "requested_posting_policy": "CHILD_ONLY", "effective_date": "2026-12-11", "rationale": "정책 변경", "lines": []})
    assert response.status_code == 201
    assert source.calls[-1]["payload"]["requested_posting_policy"] == "CHILD_ONLY"
    cases = [
        {"company_id": COMPANY_ID, "amendment_kind": "BOGUS", "effective_date": "2026-12-11", "rationale": "x", "lines": []},
        {"company_id": COMPANY_ID, "amendment_kind": "INCREASE", "requested_posting_policy": "CHILD_ONLY", "effective_date": "2026-12-11", "rationale": "x", "lines": []},
        {"company_id": COMPANY_ID, "amendment_kind": "INCREASE", "effective_date": "11/12/2026", "rationale": "x", "lines": []},
        {"company_id": COMPANY_ID, "amendment_kind": "INCREASE", "effective_date": "2026-12-11", "rationale": "x", "lines": "bad"},
    ]
    for payload in cases:
        assert client.post("/api/v1/project-budgets/requests", headers=_headers(), json=payload).status_code == 422


def test_revise_and_submit_use_current_authoritative_revision() -> None:
    client, source = _client()
    revised = client.post(f"/api/v1/project-budgets/requests/{REQUEST_ID}/revisions", headers=_headers(), json={"amendment_kind": "INCREASE", "effective_date": "2026-12-11", "rationale": "보완", "lines": [], "expected_version": 3, "expected_revision": 1})
    assert revised.status_code == 201
    payload = source.calls[-1]["payload"]
    assert payload["actor_subject_id"] == "employee-8101"
    assert payload["request_id"] == REQUEST_ID
    submitted = client.post(f"/api/v1/project-budgets/requests/{REQUEST_ID}:submit", headers=_headers(), json={"expected_version": 3, "revision_hash": f"sha256:{'c' * 64}"})
    assert submitted.status_code == 200
    payload = source.calls[-1]["payload"]
    assert payload["revision_hash"] == f"sha256:{'b' * 64}"
    assert payload["expected_revision"] == 1
    assert client.post(f"/api/v1/project-budgets/requests/{REQUEST_ID}:submit", headers=_headers(), json={"expected_version": 2}).status_code == 409


def test_approval_derives_requester_but_requires_policy_and_org() -> None:
    client, source = _client()
    response = client.post(f"/api/v1/project-budgets/requests/{REQUEST_ID}:request-approval", headers=_headers(), json={"approval_policy_id": uuid(3), "org_unit_id": "finance", "requester_subject_id": "attacker"})
    assert response.status_code == 200
    assert source.calls[-1]["payload"]["requester_subject_id"] == "employee-8101"
    assert client.post(f"/api/v1/project-budgets/requests/{REQUEST_ID}:request-approval", headers=_headers(), json={}).status_code == 422


def test_browser_session_is_required_and_invalid_company_projection_fails_closed() -> None:
    client, _ = _client()
    assert client.get("/api/v1/project-budgets/overview?fiscal_year=2026").status_code == 401
    malformed = FakeEos(companies=[{"company_id": "bad"}])
    other, _ = _client(malformed)
    assert other.get("/api/v1/project-budgets/overview?fiscal_year=2026", headers=_headers()).status_code == 422


def test_default_builder_and_http_client_transport(monkeypatch) -> None:
    built = build_default_eos_project_budget_client({"NEX_EOS_BASE_URL": "http://eos", "NEX_AE_TO_EOS_SERVICE_TOKEN": "token"})
    assert built.base_url == "http://eos"
    seen = {}
    def request(method, url, **kwargs):
        seen.update({"method": method, "url": url, **kwargs})
        return httpx.Response(200, json={"ok": True})
    monkeypatch.setattr(project_budget_facade.httpx, "request", request)
    body, status = built.request("GET", "/path", tenant_id="VO00", subject_id="user", request_id="req", trace_id="a" * 32, company_id=COMPANY_ID)
    assert (body, status) == ({"ok": True}, 200)
    assert seen["headers"]["X-NeX-Company-Id"] == COMPANY_ID


def test_http_client_maps_remote_and_transport_failures(monkeypatch) -> None:
    client = HttpEosProjectBudgetClient(service_token="token")
    monkeypatch.setattr(project_budget_facade.httpx, "request", lambda *a, **k: httpx.Response(409, json={"error_code": "CONFLICT", "detail": "conflict"}))
    with pytest.raises(ProjectBudgetFacadeError, match="conflict") as remote:
        client.request("GET", "/path", tenant_id="VO00", subject_id="u", request_id="r", trace_id="a" * 32)
    assert remote.value.status_code == 409
    monkeypatch.setattr(project_budget_facade.httpx, "request", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("down")))
    with pytest.raises(ProjectBudgetFacadeError) as unavailable:
        client.request("GET", "/path", tenant_id="VO00", subject_id="u", request_id="r", trace_id="a" * 32)
    assert unavailable.value.retryable


def uuid(number: int) -> str:
    return f"00000000-0000-4000-8000-{number:012d}"
