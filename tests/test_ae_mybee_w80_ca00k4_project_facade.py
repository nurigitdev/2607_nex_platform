from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api import project_facade
from nex_ae_api.project_facade import (
    HttpEosProjectClient,
    ProjectFacadeError,
    register_project_facade_routes,
)
from nex_runtime import issue_mock_user_token

PROJECT_ID = "d1d9c8c9-4d39-44f1-bfca-e6d8982b923c"


@dataclass
class FakeEos:
    body: dict[str, Any] = field(
        default_factory=lambda: {
            "items": [
                {
                    "tenant_id": "VO00",
                    "project_id": PROJECT_ID,
                    "project_code": "VO00D260001",
                    "project_request_code": "VO00R260001",
                    "name": "제품 개발",
                    "purpose_type": "D",
                    "status": "ACTIVE",
                    "start_date": "2026-11-01",
                    "end_date": None,
                    "currency": "KRW",
                    "membership_role": "MANAGER",
                    "approval_evidence_hash": "sha256:secret",
                    "authorization_sync_state": "IN_SYNC",
                }
            ]
        }
    )
    error: ProjectFacadeError | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def list_member_projects(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.body


def _headers() -> dict[str, str]:
    issued = issue_mock_user_token(tenant_id="VO00", user_id="employee-8101")
    return {"Authorization": f"Bearer {issued.access_token}"}


def _client(source: FakeEos | None = None):
    app = FastAPI()
    fake = source or FakeEos()
    register_project_facade_routes(app, eos_client=fake)
    return TestClient(app), fake


def test_owner_project_facade_uses_browser_scope_and_safe_projection() -> None:
    client, source = _client()
    response = client.get("/api/v1/projects?limit=25&offset=5", headers=_headers())

    assert response.status_code == 200
    assert source.calls == [
        {
            "tenant_id": "VO00",
            "subject_id": "employee-8101",
            "request_id": source.calls[0]["request_id"],
            "trace_id": source.calls[0]["trace_id"],
            "limit": 25,
            "offset": 5,
        }
    ]
    body = response.json()
    assert body["schema_version"] == "ae_owner_project_list.v1"
    assert body["limit"] == 25 and body["offset"] == 5
    assert body["items"] == [
        {
            "project_id": PROJECT_ID,
            "project_code": "VO00D260001",
            "name": "제품 개발",
            "purpose_type": "D",
            "status": "ACTIVE",
            "start_date": "2026-11-01",
            "end_date": None,
            "currency": "KRW",
            "membership_role": "MANAGER",
        }
    ]
    serialized = response.text
    assert "approval_evidence_hash" not in serialized
    assert "authorization_sync_state" not in serialized
    assert "project_request_code" not in serialized


def test_project_facade_requires_browser_identity_and_maps_failures() -> None:
    client, source = _client(
        FakeEos(error=ProjectFacadeError(503, "EOS_DOWN", "offline", True))
    )
    assert client.get("/api/v1/projects").status_code == 401
    failed = client.get("/api/v1/projects", headers=_headers())
    assert failed.status_code == 503
    assert failed.json()["error_code"] == "EOS_DOWN"
    assert len(source.calls) == 1


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"items": "invalid"},
        {"items": [{}]},
        {"items": [{"project_id": "not-a-uuid"}]},
        {
            "items": [
                {
                    "project_id": PROJECT_ID,
                    "project_code": "P-1",
                    "name": "Project",
                    "status": "DRAFT",
                    "currency": "KRW",
                    "membership_role": "MEMBER",
                }
            ]
        },
    ],
)
def test_project_facade_fails_closed_on_malformed_upstream(body) -> None:
    client, _ = _client(FakeEos(body=body))
    response = client.get("/api/v1/projects", headers=_headers())
    assert response.status_code == 502
    assert response.json()["error_code"] == "ae.project_response_invalid"


def test_http_project_client_uses_signed_trust_and_strict_membership_scope(
    monkeypatch,
) -> None:
    observed = {}
    monkeypatch.setattr(
        project_facade,
        "resolve_ae_outbound_service_token",
        lambda *_a, **_k: "service-token",
    )

    def get(url, **kwargs):
        observed.update({"url": url, **kwargs})
        return httpx.Response(200, json={"items": []})

    monkeypatch.setattr(project_facade.httpx, "get", get)
    client = HttpEosProjectClient(base_url="https://eos.example/")
    body = client.list_member_projects(
        tenant_id="VO00",
        subject_id="employee-8101",
        request_id="request-k4",
        trace_id="a" * 32,
        limit=50,
        offset=10,
    )
    assert body == {"items": []}
    assert observed["headers"]["Authorization"] == "Bearer service-token"
    assert observed["headers"]["X-NeX-Subject-Id"] == "employee-8101"
    assert observed["params"] == {
        "membership_scope": "MEMBER_OF",
        "limit": 50,
        "offset": 10,
    }

    monkeypatch.setattr(
        project_facade.httpx,
        "get",
        lambda *_a, **_k: httpx.Response(200, text="invalid"),
    )
    with pytest.raises(ProjectFacadeError) as invalid:
        client.list_member_projects(
            tenant_id="VO00",
            subject_id="employee-8101",
            request_id="request-k4",
            trace_id="a" * 32,
            limit=50,
            offset=0,
        )
    assert invalid.value.status_code == 502

    monkeypatch.setattr(
        project_facade.httpx,
        "get",
        lambda *_a, **_k: httpx.Response(
            403, json={"error_code": "DENIED", "detail": "denied"}
        ),
    )
    with pytest.raises(ProjectFacadeError) as denied:
        client.list_member_projects(
            tenant_id="VO00",
            subject_id="employee-8101",
            request_id="request-k4",
            trace_id="a" * 32,
            limit=50,
            offset=0,
        )
    assert denied.value.status_code == 403


def test_project_default_environment_and_non_browser_context_fail_closed(
    monkeypatch,
) -> None:
    monkeypatch.setenv("NEX_EOS_BASE_URL", "https://eos.internal")
    monkeypatch.setenv("NEX_AE_TO_EOS_SERVICE_TOKEN", "bounded-token")
    built = project_facade.build_default_eos_project_client()
    assert built.base_url == "https://eos.internal"
    assert built.service_token == "bounded-token"

    monkeypatch.setattr(
        project_facade,
        "authorize_ae_facade_route_request",
        lambda *_a, **_k: SimpleNamespace(browser_context=None),
    )
    client, source = _client()
    denied = client.get("/api/v1/projects", headers=_headers())
    assert denied.status_code == 403
    assert source.calls == []
