from __future__ import annotations

import io
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api import business_voucher_facade
from nex_ae_api.business_voucher_facade import (
    BusinessVoucherFacadeError,
    HttpEosBusinessVoucherClient,
    register_business_voucher_facade_routes,
)
from nex_ae_api.product_planning_runtime import ProductPlanningRuntimeError
from nex_runtime import issue_mock_user_token


@dataclass
class FakeEosClient:
    status_code: int = 200
    error: BusinessVoucherFacadeError | None = None
    body: dict[str, Any] | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def request(self, method, path, **kwargs):
        self.calls.append({"method": method, "path": path, **kwargs})
        if self.error is not None:
            raise self.error
        return self.body or {"schema_version": "test.v1", "items": []}, self.status_code


@dataclass
class FakeReviewAdmission:
    error: ProductPlanningRuntimeError | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def ingest(self, **values):
        self.calls.append(values)
        if self.error is not None:
            raise self.error
        return {"matched": True}


@dataclass
class FakeEvidenceGateway:
    calls: list[dict[str, str]] = field(default_factory=list)

    def open_for_authorized_review(self, *, tenant_id, object_ref):
        self.calls.append({"tenant_id": tenant_id, "object_ref": object_ref})
        return SimpleNamespace(
            source=io.BytesIO(b"tax-invoice"),
            display_name="tax-invoice.pdf",
            media_type="application/pdf",
            size_bytes=11,
        )


def _headers() -> dict[str, str]:
    token = issue_mock_user_token(tenant_id="VO00", user_id="employee-8101")
    return {"Authorization": f"Bearer {token.access_token}"}


def _client(
    source: FakeEosClient | None = None,
    *,
    review_admission: FakeReviewAdmission | None = None,
    attachment_gateway: FakeEvidenceGateway | None = None,
) -> tuple[TestClient, FakeEosClient]:
    app = FastAPI()
    client = source or FakeEosClient()
    register_business_voucher_facade_routes(
        app,
        eos_client=client,
        attachment_gateway=attachment_gateway,
    )
    if review_admission is not None:
        app.state.ae_product_review_events = review_admission
    return TestClient(app), client


def test_facade_derives_owner_scope_and_forwards_full_review_surface() -> None:
    client, source = _client(FakeEosClient(status_code=201))
    assert (
        client.post(
            "/api/v1/business-voucher-drafts",
            headers=_headers(),
            json={"client_command_id": "command-1"},
        ).status_code
        == 201
    )
    assert (
        client.get(
            "/api/v1/business-voucher-drafts?state=DRAFT",
            headers=_headers(),
        ).status_code
        == 201
    )
    assert (
        client.patch(
            "/api/v1/business-voucher-drafts/candidate-1",
            headers=_headers(),
            json={"expected_revision": 1},
        ).status_code
        == 201
    )
    for command in ("validate", "submit-for-accounting"):
        assert (
            client.post(
                f"/api/v1/business-voucher-drafts/candidate-1:{command}",
                headers=_headers(),
                json={"confirmed": True},
            ).status_code
            == 201
        )

    assert all(call["tenant_id"] == "VO00" for call in source.calls)
    assert all(call["subject_id"] == "employee-8101" for call in source.calls)
    assert source.calls[1]["params"] == [("states", "DRAFT")]
    assert source.calls[-1]["path"].endswith(":submit-for-accounting")


def test_facade_forwards_single_voucher_read() -> None:
    client, source = _client()

    response = client.get(
        "/api/v1/business-voucher-drafts/candidate-1", headers=_headers()
    )

    assert response.status_code == 200
    assert source.calls[-1]["method"] == "GET"
    assert source.calls[-1]["path"].endswith("/candidate-1")


def test_facade_projects_owner_scoped_evidence_and_streams_authorized_content() -> None:
    evidence_id = "81000000-0000-4000-8000-000000000051"
    source = FakeEosClient(
        body={
            "schema_version": "eos_business_voucher_draft.v1",
            "candidate_id": "candidate-1",
            "spend_execution": {
                "execution_id": "81000000-0000-4000-8000-000000000052",
                "evidence_set_hash": "sha256:" + "a" * 64,
                "evidence": [
                    {
                        "evidence_id": evidence_id,
                        "object_ref": "objref:ae:voucher:tax-invoice",
                        "display_name": "tax-invoice.pdf",
                        "media_type": "application/pdf",
                        "size_bytes": 11,
                        "content_sha256": "b" * 64,
                    }
                ],
            },
        }
    )
    gateway = FakeEvidenceGateway()
    client, _ = _client(source, attachment_gateway=gateway)

    projected = client.get(
        "/api/v1/business-voucher-drafts/candidate-1",
        headers=_headers(),
    )
    content = client.get(
        f"/api/v1/business-voucher-drafts/candidate-1/evidence/{evidence_id}/content",
        headers=_headers(),
    )

    assert projected.status_code == 200
    body = projected.json()
    assert body["evidence_attachments"]["items"][0]["display_name"] == (
        "tax-invoice.pdf"
    )
    assert "object_ref" not in projected.text
    assert body["spend_execution"].get("evidence") is None
    assert content.status_code == 200
    assert content.content == b"tax-invoice"
    assert content.headers["cache-control"] == "private, no-store"
    assert gateway.calls == [
        {
            "tenant_id": "VO00",
            "object_ref": "objref:ae:voucher:tax-invoice",
        }
    ]


def test_facade_rejects_unauthenticated_and_maps_eos_failure() -> None:
    client, source = _client(
        FakeEosClient(
            error=BusinessVoucherFacadeError(
                409,
                "EOS_BUSINESS_VOUCHER_DRAFT_CONFLICT",
                "stale draft",
            )
        )
    )
    assert client.get("/api/v1/business-voucher-drafts").status_code == 401
    failed = client.get("/api/v1/business-voucher-drafts", headers=_headers())
    assert failed.status_code == 409
    assert failed.json()["error_code"] == "EOS_BUSINESS_VOUCHER_DRAFT_CONFLICT"
    assert len(source.calls) == 1


def test_account_catalog_facade_projects_only_postable_currency_accounts() -> None:
    source = FakeEosClient(
        body={
            "company_id": "31000000-0000-4000-8000-000000000001",
            "effective_on": "2026-11-27",
            "accounts": [
                {
                    "account_code": "510100",
                    "name": "외주비",
                    "category": "EXPENSE",
                    "account_type": "EXPENSE",
                    "is_postable_leaf": True,
                    "allowed_currencies": ["KRW"],
                    "account_id": "internal-account-id",
                },
                {
                    "account_code": "500000",
                    "name": "비용",
                    "category": "EXPENSE",
                    "account_type": "EXPENSE",
                    "is_postable_leaf": False,
                    "allowed_currencies": ["KRW"],
                },
                {
                    "account_code": "510200",
                    "name": "해외용역비",
                    "category": "EXPENSE",
                    "account_type": "EXPENSE",
                    "is_postable_leaf": True,
                    "allowed_currencies": ["USD"],
                },
            ],
        }
    )
    client, source = _client(source)

    response = client.get(
        "/api/v1/business-account-catalog",
        headers=_headers(),
        params={
            "company_id": "31000000-0000-4000-8000-000000000001",
            "effective_on": "2026-11-27",
            "transaction_currency": "krw",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "schema_version": "ae_business_account_catalog.v1",
        "company_id": "31000000-0000-4000-8000-000000000001",
        "effective_on": "2026-11-27",
        "transaction_currency": "KRW",
        "accounts": [
            {
                "account_code": "510100",
                "account_name": "외주비",
                "category": "EXPENSE",
                "account_type": "EXPENSE",
            }
        ],
    }
    assert source.calls[-1]["path"] == "/internal/v2/finance/account-catalog"
    assert source.calls[-1]["params"] == [
        ("company_id", "31000000-0000-4000-8000-000000000001"),
        ("effective_on", "2026-11-27"),
    ]
    assert "internal-account-id" not in response.text


def test_account_catalog_facade_fails_closed_for_authority_drift() -> None:
    client, _source = _client(
        FakeEosClient(
            body={
                "company_id": "other-company",
                "effective_on": "2026-11-27",
                "accounts": [],
            }
        )
    )
    response = client.get(
        "/api/v1/business-account-catalog",
        headers=_headers(),
        params={
            "company_id": "31000000-0000-4000-8000-000000000001",
            "effective_on": "2026-11-27",
            "transaction_currency": "KRW",
        },
    )
    assert response.status_code == 502
    assert (
        response.json()["error_code"] == "ae.business_account_catalog_response_invalid"
    )


def test_accounting_submit_admits_owner_scoped_product_review_event() -> None:
    review = FakeReviewAdmission()
    client, _source = _client(review_admission=review)

    submitted = client.post(
        "/api/v1/business-voucher-drafts/candidate-1:submit-for-accounting",
        headers=_headers(),
        json={"confirmed": True},
    )

    assert submitted.status_code == 200
    assert review.calls == [
        {
            "tenant_id": "VO00",
            "requester_ref": "employee-8101",
            "authority_kind": "REQUESTER_VOUCHER_REVIEW",
            "authority_ref": "eos.voucher-candidate:candidate-1",
            "receipt": {"schema_version": "test.v1", "items": []},
        }
    ]

    denied = FakeReviewAdmission(
        error=ProductPlanningRuntimeError(
            "ae.product_planning_runtime_conflict",
            "requester differs",
        )
    )
    denied_client, _source = _client(review_admission=denied)
    failed = denied_client.post(
        "/api/v1/business-voucher-drafts/candidate-1:submit-for-accounting",
        headers=_headers(),
        json={"confirmed": True},
    )
    assert failed.status_code == 409
    assert failed.json()["error_code"] == "ae.product_planning_runtime_conflict"


def test_http_client_uses_service_trust_and_rejects_invalid_body(monkeypatch) -> None:
    observed: dict[str, Any] = {}

    def request(method, url, **kwargs):
        observed.update({"method": method, "url": url, **kwargs})
        return httpx.Response(200, json={"schema_version": "test.v1"})

    monkeypatch.setattr(
        business_voucher_facade,
        "resolve_ae_outbound_service_token",
        lambda *args, **kwargs: "service-token",
    )
    monkeypatch.setattr(business_voucher_facade.httpx, "request", request)
    client = HttpEosBusinessVoucherClient(base_url="https://eos.example/")
    body, status = client.request(
        "GET",
        "/internal/v2/business-voucher-drafts",
        tenant_id="VO00",
        subject_id="employee-8101",
        request_id="request-g5",
        trace_id="a" * 32,
    )
    assert status == 200
    assert body["schema_version"] == "test.v1"
    assert observed["headers"]["X-NeX-Subject-Id"] == "employee-8101"

    monkeypatch.setattr(
        business_voucher_facade.httpx,
        "request",
        lambda *args, **kwargs: httpx.Response(200, text="not-json"),
    )
    with pytest.raises(BusinessVoucherFacadeError) as invalid:
        client.request(
            "GET",
            "/internal/v2/business-voucher-drafts",
            tenant_id="VO00",
            subject_id="employee-8101",
            request_id="request-g5",
            trace_id="a" * 32,
        )
    assert invalid.value.status_code == 502


def test_http_client_maps_transport_http_and_non_object_responses(monkeypatch) -> None:
    client = HttpEosBusinessVoucherClient(
        base_url="https://eos.example", service_token="token"
    )
    kwargs = {
        "tenant_id": "VO00",
        "subject_id": "employee-8101",
        "request_id": "request-g5",
        "trace_id": "a" * 32,
    }
    assert str(BusinessVoucherFacadeError(409, "conflict", "detail")) == "detail"

    monkeypatch.setattr(
        business_voucher_facade.httpx,
        "request",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(httpx.ConnectError("offline")),
    )
    with pytest.raises(BusinessVoucherFacadeError) as unavailable:
        client.request("GET", "/internal/v2/business-voucher-drafts", **kwargs)
    assert unavailable.value.status_code == 503

    monkeypatch.setattr(
        business_voucher_facade.httpx,
        "request",
        lambda *_args, **_kwargs: httpx.Response(
            409, json={"error_code": "EOS_CONFLICT", "detail": "conflict"}
        ),
    )
    with pytest.raises(BusinessVoucherFacadeError) as conflict:
        client.request("GET", "/internal/v2/business-voucher-drafts", **kwargs)
    assert conflict.value.error_code == "EOS_CONFLICT"

    monkeypatch.setattr(
        business_voucher_facade.httpx,
        "request",
        lambda *_args, **_kwargs: httpx.Response(200, json=[]),
    )
    with pytest.raises(BusinessVoucherFacadeError) as invalid:
        client.request("GET", "/internal/v2/business-voucher-drafts", **kwargs)
    assert invalid.value.status_code == 502


@pytest.mark.parametrize(
    "body",
    (
        {
            "company_id": "31000000-0000-4000-8000-000000000001",
            "effective_on": "2026-11-27",
            "accounts": ["bad"],
        },
        {
            "company_id": "31000000-0000-4000-8000-000000000001",
            "effective_on": "2026-11-27",
            "accounts": [{"allowed_currencies": "KRW", "is_postable_leaf": True}],
        },
        {
            "company_id": "31000000-0000-4000-8000-000000000001",
            "effective_on": "2026-11-27",
            "accounts": [
                {
                    "allowed_currencies": ["KRW"],
                    "is_postable_leaf": True,
                    "account_code": "",
                    "name": "외주비",
                }
            ],
        },
    ),
)
def test_account_catalog_rejects_malformed_account_entries(body) -> None:
    client, _source = _client(FakeEosClient(body=body))

    response = client.get(
        "/api/v1/business-account-catalog",
        headers=_headers(),
        params={
            "company_id": "31000000-0000-4000-8000-000000000001",
            "effective_on": "2026-11-27",
            "transaction_currency": "KRW",
        },
    )

    assert response.status_code == 502
