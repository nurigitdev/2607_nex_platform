from __future__ import annotations

import base64
from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api import administration_facade
from nex_ae_api.administration_facade import (
    AE_PLATFORM_TENANT_ADMIN_SCOPE,
    AE_TENANT_AUDIT_READ_SCOPE,
    AE_TENANT_AUTHORIZATION_ADMIN_SCOPE,
    AE_TENANT_AUTHORIZATION_READ_SCOPE,
    AE_TENANT_IDENTITY_ADMIN_SCOPE,
    AE_TENANT_OPERATIONS_OBSERVE_SCOPE,
    AdministrationFacadeError,
    HttpAdministrationAuthorityClient,
    build_default_administration_authority_client,
    register_administration_facade_routes,
)
from nex_runtime import issue_mock_service_token, issue_mock_user_token

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class FakeAuthorityClient:
    error: AdministrationFacadeError | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def request(self, authority, method, path, **kwargs):
        self.calls.append(
            {"authority": authority, "method": method, "path": path, **kwargs}
        )
        if self.error is not None:
            raise self.error
        return {
            "projection_schema_version": "test.v1",
            "path": path,
            "items": [],
        }, 200


def _headers(tenant_id: str = "VO00", *scopes: str) -> dict[str, str]:
    token = issue_mock_user_token(
        tenant_id=tenant_id,
        user_id="employee-8101",
        audience="nex-ae-api",
        scopes=("workspace:use", *scopes),
        roles=("tenant_admin",),
    ).access_token
    return {"Authorization": f"Bearer {token}"}


def _app(source: FakeAuthorityClient | None = None) -> tuple[TestClient, FakeAuthorityClient]:
    app = FastAPI()
    selected = source or FakeAuthorityClient()
    register_administration_facade_routes(app, authority_client=selected)
    return TestClient(app), selected


def test_capabilities_are_server_issued_without_raw_scope_projection() -> None:
    client, _source = _app()
    response = client.get(
        "/api/v1/administration/capabilities",
        headers=_headers(
            "VO00",
            AE_TENANT_IDENTITY_ADMIN_SCOPE,
            AE_TENANT_OPERATIONS_OBSERVE_SCOPE,
        ),
    )

    assert response.status_code == 200
    assert response.json()["tenant_ref"]["id"] == "VO00"
    assert response.json()["capabilities"]["tenant_identity_admin"] is True
    assert response.json()["capabilities"]["tenant_authorization_admin"] is False
    assert "scopes" not in response.json()
    assert client.get("/api/v1/administration/capabilities").status_code == 401


def test_platform_and_tenant_commands_forward_actor_authority() -> None:
    client, source = _app()
    platform = client.post(
        "/api/v1/administration/platform/tenants",
        headers=_headers("PLAT", AE_PLATFORM_TENANT_ADMIN_SCOPE),
        json={"command_id": "tenant-create-1", "tenant_id": "VO00"},
    )
    user = client.post(
        "/api/v1/administration/tenants/VO00/users",
        headers=_headers("VO00", AE_TENANT_IDENTITY_ADMIN_SCOPE),
        json={"command_id": "user-create-1", "subject_id": "employee-2"},
    )
    tenant_transition = client.patch(
        "/api/v1/administration/platform/tenants/VO00/lifecycle",
        headers=_headers("PLAT", AE_PLATFORM_TENANT_ADMIN_SCOPE),
        json={"command_id": "tenant-transition-1", "target_state": "SUSPENDED"},
    )
    user_update = client.patch(
        "/api/v1/administration/tenants/VO00/users/employee-2",
        headers=_headers("VO00", AE_TENANT_IDENTITY_ADMIN_SCOPE),
        json={"command_id": "user-update-1", "display_name": "Employee 2"},
    )
    user_transition = client.patch(
        "/api/v1/administration/tenants/VO00/users/employee-2/lifecycle",
        headers=_headers("VO00", AE_TENANT_IDENTITY_ADMIN_SCOPE),
        json={"command_id": "user-transition-1", "target_state": "SUSPENDED"},
    )

    assert platform.status_code == 200
    assert user.status_code == 200
    assert tenant_transition.status_code == 200
    assert user_update.status_code == 200
    assert user_transition.status_code == 200
    assert source.calls[0]["path"] == "/internal/v1/admin/tenants"
    assert source.calls[0]["actor_tenant_id"] == "PLAT"
    assert source.calls[1]["path"] == "/internal/v1/admin/tenants/VO00/users"
    assert source.calls[1]["actor_subject_id"] == "employee-8101"
    assert source.calls[2]["path"] == "/internal/v1/admin/tenants/VO00/lifecycle"
    assert source.calls[3]["path"] == "/internal/v1/admin/tenants/VO00/users/employee-2"
    assert source.calls[4]["path"].endswith("/users/employee-2/lifecycle")


def test_access_event_filters_and_facade_error_string_contract() -> None:
    client, source = _app()
    response = client.get(
        "/api/v1/administration/tenants/VO00/access-events"
        "?subject_id=employee-2&event_type=LOGIN_SUCCEEDED&limit=17",
        headers=_headers("VO00", AE_TENANT_AUDIT_READ_SCOPE),
    )

    assert response.status_code == 200
    assert source.calls[0]["params"] == [
        ("limit", "17"),
        ("subject_id", "employee-2"),
        ("event_type", "LOGIN_SUCCEEDED"),
    ]
    assert str(AdministrationFacadeError(403, "denied", "safe detail")) == "safe detail"


def test_tenant_facade_denies_cross_tenant_and_missing_scope_before_forwarding() -> None:
    client, source = _app()
    cross = client.get(
        "/api/v1/administration/tenants/OTHER/access-events",
        headers=_headers("VO00", AE_TENANT_AUDIT_READ_SCOPE),
    )
    missing = client.get(
        "/api/v1/administration/tenants/VO00/access-events",
        headers=_headers("VO00"),
    )

    assert cross.status_code == 403
    assert cross.json()["error_code"] == "ae.administration_tenant_mismatch"
    assert missing.status_code == 401
    assert source.calls == []


def test_authorization_facade_covers_snapshot_mutations_preview_and_events() -> None:
    client, source = _app()
    read_headers = _headers("VO00", AE_TENANT_AUTHORIZATION_READ_SCOPE)
    admin_headers = _headers("VO00", AE_TENANT_AUTHORIZATION_ADMIN_SCOPE)

    assert client.get(
        "/api/v1/administration/tenants/VO00/authorization?limit=25",
        headers=read_headers,
    ).status_code == 200
    operations = (
        ("roles/finance-reviewer", {"display_name": "Finance Reviewer"}),
        ("groups/finance", {"display_name": "Finance"}),
        ("groups/finance/members/employee-2", {"status": "ACTIVE"}),
        ("groups/finance/roles/finance-reviewer", {"status": "ACTIVE"}),
    )
    for suffix, payload in operations:
        assert client.put(
            f"/api/v1/administration/tenants/VO00/authorization/{suffix}",
            headers=admin_headers,
            json={"command_id": f"command-{len(source.calls)}", **payload},
        ).status_code == 200
    assert client.get(
        "/api/v1/administration/tenants/VO00/authorization/subjects/employee-2/effective-authorization",
        headers=read_headers,
    ).status_code == 200
    assert client.get(
        "/api/v1/administration/tenants/VO00/authorization/events?limit=10",
        headers=read_headers,
    ).status_code == 200

    assert source.calls[0]["params"] == [("limit", "25")]
    assert [call["method"] for call in source.calls[1:5]] == ["PUT"] * 4
    assert source.calls[-1]["params"] == [("limit", "10")]


def test_tenant_observability_uses_ag_federated_context() -> None:
    client, source = _app()
    response = client.get(
        "/api/v1/administration/tenants/VO00/observability",
        headers=_headers("VO00", AE_TENANT_OPERATIONS_OBSERVE_SCOPE),
    )

    assert response.status_code == 200
    call = source.calls[0]
    assert call["authority"] == "ag"
    assert call["path"] == "/admin/v1/observability/tenants/VO00"
    assert call["actor_scopes"] == (
        "workspace:use",
        AE_TENANT_OPERATIONS_OBSERVE_SCOPE,
    )


def test_facade_requires_browser_and_redacts_authority_failure() -> None:
    client, source = _app(
        FakeAuthorityClient(
            error=AdministrationFacadeError(
                503,
                "ae.administration_authority_unavailable",
                "Administration authority is temporarily unavailable.",
                True,
            )
        )
    )
    service = issue_mock_service_token(
        service_id="nex-ag", audience="nex-ae-api"
    ).access_token
    denied = client.get(
        "/api/v1/administration/capabilities",
        headers={"Authorization": f"Bearer {service}"},
    )
    failed = client.get(
        "/api/v1/administration/tenants/VO00/observability",
        headers=_headers("VO00", AE_TENANT_OPERATIONS_OBSERVE_SCOPE),
    )

    assert denied.status_code == 403
    assert failed.status_code == 503
    assert failed.json()["error_code"] == "ae.administration_authority_unavailable"
    assert len(source.calls) == 1


def test_http_authority_client_preserves_actor_and_federated_context(monkeypatch) -> None:
    observed: list[dict[str, Any]] = []

    def request(method, url, **kwargs):
        observed.append({"method": method, "url": url, **kwargs})
        return httpx.Response(200, json={"status": "ok"})

    monkeypatch.setattr(administration_facade.httpx, "request", request)
    client = HttpAdministrationAuthorityClient(
        oa_base_url="https://oa.example/",
        ag_base_url="https://ag.example/",
        oa_service_token="oa-token",
        ag_service_token="ag-token",
    )
    common = {
        "actor_tenant_id": "VO00",
        "actor_subject_id": "employee-8101",
        "actor_roles": ("tenant_admin",),
        "actor_scopes": ("workspace:use", AE_TENANT_OPERATIONS_OBSERVE_SCOPE),
        "session_digest": "a" * 64,
        "request_id": "request-m7",
        "trace_id": "b" * 32,
    }
    client.request("oa", "GET", "/oa", **common)
    client.request("ag", "GET", "/ag", **common)

    assert observed[0]["headers"]["X-NeX-Actor-Tenant-Id"] == "VO00"
    encoded = observed[1]["headers"]["X-NEX-Federated-Operator-Context"]
    payload = json.loads(
        base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    )
    assert payload["tenant_id"] == "VO00"
    assert payload["session_id_digest"] == "a" * 64
    assert "service_token" not in str(payload)


def test_http_authority_client_maps_transport_contract_and_upstream_failures(
    monkeypatch,
) -> None:
    common = {
        "actor_tenant_id": "VO00",
        "actor_subject_id": "employee-8101",
        "actor_roles": (),
        "actor_scopes": (),
        "session_digest": "a" * 64,
        "request_id": "request-m7",
        "trace_id": "b" * 32,
    }
    client = HttpAdministrationAuthorityClient(oa_service_token="token")

    for response, expected in (
        (httpx.Response(403, json={"error_code": "OA_DENIED", "detail": "denied"}), "OA_DENIED"),
        (httpx.Response(200, json=[]), "ae.administration_response_invalid"),
        (httpx.Response(200, text="not-json"), "ae.administration_response_invalid"),
    ):
        monkeypatch.setattr(
            administration_facade.httpx,
            "request",
            lambda *args, response=response, **kwargs: response,
        )
        with pytest.raises(AdministrationFacadeError) as failure:
            client.request("oa", "GET", "/oa", **common)
        assert failure.value.error_code == expected

    def unavailable(*args, **kwargs):
        raise httpx.ConnectError("private endpoint")

    monkeypatch.setattr(administration_facade.httpx, "request", unavailable)
    with pytest.raises(AdministrationFacadeError) as transport:
        client.request("oa", "GET", "/oa", **common)
    assert transport.value.error_code == "ae.administration_authority_unavailable"
    assert "private endpoint" not in transport.value.detail

    with pytest.raises(AdministrationFacadeError) as invalid:
        client.request("unknown", "GET", "/bad", **common)
    assert invalid.value.error_code == "ae.administration_authority_invalid"


def test_default_client_and_openapi_contract(monkeypatch) -> None:
    monkeypatch.setenv("NEX_OA_BASE_URL", "https://oa.example")
    monkeypatch.setenv("NEX_AG_BASE_URL", "https://ag.example")
    monkeypatch.setenv("NEX_AE_TO_OA_SERVICE_TOKEN", "oa-token")
    monkeypatch.setenv("NEX_AE_TO_AG_SERVICE_TOKEN", "ag-token")
    client = build_default_administration_authority_client()
    assert client.oa_base_url == "https://oa.example"
    assert client.ag_base_url == "https://ag.example"

    contract = yaml.safe_load(
        (ROOT / "contracts/openapi/nex-ae-api.openapi.yaml").read_text(
            encoding="utf-8"
        )
    )
    assert contract["info"]["version"] == "1.8.0-w80-ca00za8"
    paths = contract["paths"]
    assert paths["/api/v1/administration/capabilities"]["get"][
        "operationId"
    ] == "getAeAdministrationCapabilities"
    assert paths["/api/v1/administration/tenants/{tenant_id}/observability"][
        "get"
    ]["x-nex-required-user-scopes"] == [
        "workspace:use",
        AE_TENANT_OPERATIONS_OBSERVE_SCOPE,
    ]
