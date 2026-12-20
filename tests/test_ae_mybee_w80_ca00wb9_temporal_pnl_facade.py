from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.project_pnl_temporal_read import (
    AeTemporalProjectPnlReadError,
    HttpEosTemporalProjectPnlReadClient,
    _owner_result,
    register_project_pnl_temporal_read_routes,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TENANT = "VO00"
SUBJECT = "41063541"
COMPANY = "73000000-0000-4000-8000-000000000001"
PROJECT = "VO00D260001"
HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64


def _selector() -> dict[str, object]:
    return {
        "schema_version": "project-temporal-selector.v1",
        "mode": "FISCAL_MONTH",
        "range_start": "2026-11-01T00:00:00.000000+09:00",
        "range_end": "2026-12-01T00:00:00.000000+09:00",
        "point_query": False,
        "business_timezone": "Asia/Seoul",
        "status_filter": ["ACTIVE"],
    }


def _item() -> dict[str, object]:
    return {
        "project_code": PROJECT,
        "project_name": "Temporal Project",
        "fiscal_year": 2026,
        "period_no": 11,
        "period_start": "2026-11-01",
        "period_end": "2026-11-30",
        "currency": "KRW",
        "posted_revenue": "0.0000",
        "posted_direct_cost": "165000.0000",
        "posted_allocated_cost": "0.0000",
        "posted_operating_result": "-165000.0000",
        "freshness": "CURRENT",
        "reconciliation_status": "VERIFIED",
        "projection_version": 1,
        "projection_watermark": HASH_A,
    }


def _owner(operation: str) -> dict[str, object]:
    body: dict[str, object] = {
        "schema_version": (
            "eos.temporal-project-pnl-list.v1"
            if operation.endswith(".LIST")
            else "eos.temporal-project-pnl-get.v2"
        ),
        "operation_id": operation,
        "applied_selector": _selector(),
        "authority": {
            "fresh": True,
            "decided_at": "2026-12-17T01:00:00.000000+00:00",
        },
        "query_hash": HASH_A,
        "result_hash": HASH_B,
    }
    if operation.endswith(".LIST"):
        body.update(items=[_item()], next_cursor=None)
    else:
        body["item"] = _item()
    return body


def _company() -> dict[str, object]:
    context = {
        "schema_version": "eos.subject-company-authority.v1",
        "tenant_id": TENANT,
        "subject_id": SUBJECT,
        "company_id": COMPANY,
        "company_code": "NURI",
        "company_version": 1,
        "membership_id": "73000000-0000-4000-8000-000000000002",
        "membership_version": 1,
        "organization_lineage": [],
        "effective_at": "2026-12-17T01:00:00.000000+00:00",
    }
    return {
        "response_schema_version": "eos.subject-company-context.v1",
        "context": {**context, "authority_hash": semantic_sha256_hash_ref(context)},
    }


def test_client_derives_company_server_side_and_calls_existing_owner_handlers(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        "nex_ae_api.project_pnl_temporal_read.resolve_ae_outbound_service_token",
        lambda _token, *, audience: f"token-for-{audience}",
    )
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        assert request.headers["x-nex-tenant-id"] == TENANT
        assert request.headers["x-nex-subject-id"] == SUBJECT
        if request.url.path.endswith("subject-company-context"):
            assert "x-nex-company-id" not in request.headers
            return httpx.Response(200, json=_company())
        assert request.headers["x-nex-company-id"] == COMPANY
        if request.url.path.endswith("temporal-list"):
            return httpx.Response(200, json=_owner("FINANCE.PROJECT_PNL.LIST"))
        return httpx.Response(200, json=_owner("FINANCE.PROJECT_PNL.GET"))

    client = HttpEosTemporalProjectPnlReadClient(
        base_url="https://eos.internal",
        service_token="service-token",
        transport=httpx.MockTransport(handler),
    )
    listed = client.list_project_pnl(
        tenant_id=TENANT,
        subject_id=SUBJECT,
        request_id="wb9-list",
        payload={
            "selector": {
                "mode": "FISCAL_MONTH",
                "fiscal_year": 2026,
                "fiscal_month": 11,
            }
        },
    )
    fetched = client.get_project_pnl(
        tenant_id=TENANT,
        subject_id=SUBJECT,
        request_id="wb9-get",
        payload={
            "project_code": PROJECT,
            "selector": {
                "mode": "FISCAL_MONTH",
                "fiscal_year": 2026,
                "fiscal_month": 11,
            },
        },
    )

    assert listed["items"][0]["project_code"] == PROJECT
    assert fetched["item"]["project_code"] == PROJECT
    assert calls == [
        "/internal/v1/organization/subject-company-context",
        "/internal/v2/finance/project-pnl:temporal-list",
        "/internal/v1/organization/subject-company-context",
        "/internal/v2/finance/project-pnl:temporal-get",
    ]


@pytest.mark.parametrize(
    "body",
    (
        {"response_schema_version": "wrong", "context": {}},
        {
            **_company(),
            "context": {**_company()["context"], "subject_id": "other"},
        },
        {
            **_company(),
            "context": {**_company()["context"], "authority_hash": "invalid"},
        },
    ),
)
def test_client_fails_closed_on_company_authority_drift(monkeypatch, body) -> None:
    monkeypatch.setattr(
        "nex_ae_api.project_pnl_temporal_read.resolve_ae_outbound_service_token",
        lambda _token, *, audience: f"token-for-{audience}",
    )
    client = HttpEosTemporalProjectPnlReadClient(
        base_url="https://eos.internal",
        service_token="service-token",
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=body)),
    )
    with pytest.raises(AeTemporalProjectPnlReadError) as raised:
        client.list_project_pnl(
            tenant_id=TENANT,
            subject_id=SUBJECT,
            request_id="wb9-invalid",
            payload={},
        )
    assert raised.value.error_code == "ae.temporal_project_pnl_response_invalid"


def test_owner_projection_is_exact_and_rejects_internal_identity() -> None:
    assert (
        _owner_result(
            _owner("FINANCE.PROJECT_PNL.LIST"),
            operation_id="FINANCE.PROJECT_PNL.LIST",
        )["result_hash"]
        == HASH_B
    )
    with pytest.raises(AeTemporalProjectPnlReadError):
        _owner_result(
            {
                **_owner("FINANCE.PROJECT_PNL.GET"),
                "project_id": "73000000-0000-4000-8000-000000000099",
            },
            operation_id="FINANCE.PROJECT_PNL.GET",
        )


@pytest.mark.parametrize(
    "operation",
    ("FINANCE.PROJECT_PNL.LIST", "FINANCE.PROJECT_PNL.GET"),
)
def test_organization_projection_is_privacy_safe_and_hash_bound(operation) -> None:
    collection = operation.endswith(".LIST")
    value: dict[str, object] = {
        "schema_version": (
            "eos.organization-project-pnl-list.v1"
            if collection
            else "eos.organization-project-pnl-get.v1"
        ),
        "operation_id": operation,
        "scope_mode": "LED_ORGANIZATION",
        "applied_selector": _selector(),
        "organization_scope": {
            "root_org_unit_code": "RND",
            "selector": {"roster_time_mode": "CURRENT"},
            "selected_member": None,
            "authorized_subject_count": 2,
            "internal_subject_ids": ["must-not-project"],
        },
        "authority": {"fresh": True},
        "query_hash": HASH_A,
        "result_hash": HASH_B,
        "projection_hash": HASH_A,
    }
    if collection:
        value.update(items=[_item()], next_cursor=None)
    else:
        value["item"] = _item()

    result = _owner_result(value, operation_id=operation)

    assert result["schema_version"].startswith("ae.organization-project-pnl-")
    assert result["source_result_hash"] == HASH_A
    assert result["organization_scope"] == {
        "root_org_unit_code": "RND",
        "selector": {"roster_time_mode": "CURRENT"},
        "selected_member": None,
        "authorized_subject_count": 2,
    }
    assert "internal_subject_ids" not in result["organization_scope"]
    assert result["workspace_summary"]["result_type"] == "MYBEE.TEMPORAL_READ"
    assert (
        result["workspace_summary"]["summary_schema_version"]
        == "ae_business_result_summary.v1"
    )


def test_organization_projection_rejects_stale_or_malformed_owner_result() -> None:
    value = {
        "schema_version": "eos.organization-project-pnl-list.v1",
        "operation_id": "FINANCE.PROJECT_PNL.LIST",
        "scope_mode": "LED_ORGANIZATION",
        "applied_selector": _selector(),
        "organization_scope": {},
        "items": [_item()],
        "next_cursor": None,
        "authority": {"fresh": False},
        "query_hash": HASH_A,
        "result_hash": HASH_B,
    }
    with pytest.raises(AeTemporalProjectPnlReadError):
        _owner_result(value, operation_id="FINANCE.PROJECT_PNL.LIST")


def test_browser_routes_use_session_subject_and_reject_authority_fields(
    monkeypatch,
) -> None:
    captured: list[tuple[str, str, dict[str, object]]] = []

    class Client:
        def list_project_pnl(self, *, tenant_id, subject_id, request_id, payload):
            captured.append((tenant_id, subject_id, dict(payload)))
            return _owner("FINANCE.PROJECT_PNL.LIST")

        def get_project_pnl(self, *, tenant_id, subject_id, request_id, payload):
            captured.append((tenant_id, subject_id, dict(payload)))
            return _owner("FINANCE.PROJECT_PNL.GET")

    monkeypatch.setattr(
        "nex_ae_api.project_pnl_temporal_read.authorize_ae_facade_route_request",
        lambda *_args, **_kwargs: SimpleNamespace(
            browser_context=SimpleNamespace(tenant_id=TENANT, user_id=SUBJECT)
        ),
    )
    app = FastAPI()
    register_project_pnl_temporal_read_routes(app, eos_client=Client())
    browser = TestClient(app)

    listed = browser.post(
        "/api/v2/finance/project-pnl:temporal-list",
        json={"selector": {"mode": "FISCAL_YEAR", "fiscal_year": 2026}},
    )
    denied = browser.post(
        "/api/v2/finance/project-pnl:temporal-get",
        json={"project_code": PROJECT, "company_id": COMPANY},
    )

    assert listed.status_code == 200
    assert captured == [
        (
            TENANT,
            SUBJECT,
            {"selector": {"mode": "FISCAL_YEAR", "fiscal_year": 2026}},
        )
    ]
    assert denied.status_code == 400
    assert denied.json()["error_code"] == "ae.temporal_project_pnl_request_invalid"
