from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api import electronic_approval_facade
from nex_ae_api.electronic_approval_facade import (
    ElectronicApprovalFacadeError,
    HttpEosElectronicApprovalClient,
    register_electronic_approval_facade_routes,
)
from nex_runtime import issue_mock_user_token


@dataclass
class FakeEos:
    status: int = 200
    error: ElectronicApprovalFacadeError | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def request(self, method, path, **kwargs):
        self.calls.append({"method": method, "path": path, **kwargs})
        if self.error:
            raise self.error
        return {"schema_version": "test.v1", "items": []}, self.status


def _headers():
    issued = issue_mock_user_token(tenant_id="VO00", user_id="employee-8101")
    return {"Authorization": f"Bearer {issued.access_token}"}


def _client(source=None):
    app = FastAPI()
    fake = source or FakeEos()
    register_electronic_approval_facade_routes(app, eos_client=fake)
    return TestClient(app), fake


def test_facade_forwards_catalog_owner_and_all_document_commands() -> None:
    client, source = _client(FakeEos(status=201))
    assert client.get(
        "/api/v1/electronic-approval/catalog?renderer_version=1", headers=_headers()
    ).status_code == 201
    assert client.get(
        "/api/v1/electronic-approval/catalog/definition-1", headers=_headers()
    ).status_code == 201
    assert client.get(
        "/api/v1/electronic-approval/documents?state=DRAFT&state=REJECTED", headers=_headers()
    ).status_code == 201
    assert client.get(
        "/api/v1/electronic-approval/documents/doc-1", headers=_headers()
    ).status_code == 201
    assert client.post(
        "/api/v1/electronic-approval/documents", headers=_headers(), json={"document_id": "doc-1"}
    ).status_code == 201
    assert client.patch(
        "/api/v1/electronic-approval/documents/doc-1", headers=_headers(), json={"title": "draft"}
    ).status_code == 201
    for suffix in ("preview-approval", "select-approval-line", "submit", "cancel"):
        assert client.post(
            f"/api/v1/electronic-approval/documents/doc-1:{suffix}", headers=_headers(), json={}
        ).status_code == 201
    assert source.calls[0]["tenant_id"] == "VO00"
    assert source.calls[0]["subject_id"] == "employee-8101"
    assert source.calls[2]["params"] == [("states", "DRAFT"), ("states", "REJECTED")]
    assert all(call["path"].startswith("/internal/v1/electronic-approval/") for call in source.calls)


def test_facade_requires_browser_identity_and_maps_eos_failure() -> None:
    client, source = _client(FakeEos(error=ElectronicApprovalFacadeError(409, "STALE", "stale")))
    assert client.get("/api/v1/electronic-approval/catalog").status_code == 401
    failed = client.get("/api/v1/electronic-approval/catalog", headers=_headers())
    assert failed.status_code == 409
    assert failed.json()["error_code"] == "STALE"
    assert len(source.calls) == 1


def test_http_client_uses_service_trust_and_fails_closed_on_invalid_body(monkeypatch) -> None:
    observed = {}
    monkeypatch.setattr(electronic_approval_facade, "resolve_ae_outbound_service_token", lambda *_a, **_k: "service-token")

    def request(method, url, **kwargs):
        observed.update({"method": method, "url": url, **kwargs})
        return httpx.Response(200, json={"schema_version": "test.v1"})

    monkeypatch.setattr(electronic_approval_facade.httpx, "request", request)
    client = HttpEosElectronicApprovalClient(base_url="https://eos.example/")
    body, status = client.request(
        "GET", "/internal/v1/electronic-approval/catalog", tenant_id="VO00",
        subject_id="employee-8101", request_id="request-j4", trace_id="a" * 32,
    )
    assert status == 200 and body["schema_version"] == "test.v1"
    assert observed["headers"]["Authorization"] == "Bearer service-token"
    assert observed["headers"]["X-NeX-Subject-Id"] == "employee-8101"

    monkeypatch.setattr(electronic_approval_facade.httpx, "request", lambda *_a, **_k: httpx.Response(200, text="invalid"))
    with pytest.raises(ElectronicApprovalFacadeError) as error:
        client.request(
            "GET", "/internal/v1/electronic-approval/catalog", tenant_id="VO00",
            subject_id="employee-8101", request_id="request-j4", trace_id="a" * 32,
        )
    assert error.value.status_code == 502

    monkeypatch.setattr(
        electronic_approval_facade.httpx,
        "request",
        lambda *_a, **_k: httpx.Response(
            503, json={"error_code": "EOS_DOWN", "detail": "offline", "retryable": True}
        ),
    )
    with pytest.raises(ElectronicApprovalFacadeError) as upstream:
        client.request(
            "GET", "/internal/v1/electronic-approval/catalog", tenant_id="VO00",
            subject_id="employee-8101", request_id="request-j4", trace_id="a" * 32,
        )
    assert str(upstream.value) == "offline"

    monkeypatch.setattr(
        electronic_approval_facade.httpx,
        "request",
        lambda *_a, **_k: (_ for _ in ()).throw(httpx.ConnectError("offline")),
    )
    with pytest.raises(ElectronicApprovalFacadeError) as transport:
        client.request(
            "GET", "/internal/v1/electronic-approval/catalog", tenant_id="VO00",
            subject_id="employee-8101", request_id="request-j4", trace_id="a" * 32,
        )
    assert transport.value.status_code == 503

    with pytest.raises(ElectronicApprovalFacadeError):
        electronic_approval_facade._response_body(httpx.Response(200, json=[]))


def test_default_client_environment_and_non_browser_context_fail_closed(
    monkeypatch,
) -> None:
    monkeypatch.setenv("NEX_EOS_BASE_URL", "https://eos.internal")
    monkeypatch.setenv("NEX_AE_TO_EOS_SERVICE_TOKEN", "bounded-token")
    built = electronic_approval_facade.build_default_eos_electronic_approval_client()
    assert built.base_url == "https://eos.internal"
    assert built.service_token == "bounded-token"

    monkeypatch.setattr(
        electronic_approval_facade,
        "authorize_ae_facade_route_request",
        lambda *_a, **_k: SimpleNamespace(browser_context=None),
    )
    client, source = _client()
    denied = client.get("/api/v1/electronic-approval/catalog", headers=_headers())
    assert denied.status_code == 403
    assert source.calls == []
