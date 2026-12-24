from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ag.federated_operator_context import (
    AG_FEDERATED_OPERATOR_CONTEXT_HEADER,
    encode_ag_federated_operator_context_header,
)
from nex_ag.operational_authority import AG_TENANT_OPERATIONS_OBSERVE_SCOPE
from nex_ag.tenant_observability import (
    AgTenantObservabilityError,
    AgTenantObservabilityAggregator,
    HttpCxTenantObservabilityClient,
    build_default_ag_tenant_observability_aggregator,
    build_ag_tenant_observability_projection,
    register_ag_tenant_observability_routes,
)
from nex_runtime import issue_mock_service_token, issue_mock_user_token

NOW = datetime(2026, 12, 1, 2, 0, tzinfo=UTC)


class FakeCxClient:
    def fetch_tenant_observability(
        self,
        tenant_id: str,
        *,
        request_id: str,
        trace_id: str,
    ):
        return {
            "projection_schema_version": "cx_tenant_observability.v1",
            "service_id": "nex-cx",
            "tenant_ref": {"type": "oa.tenant", "id": tenant_id},
            "source_attribution": "TENANT",
            "storage": {
                "active_document_count": 2,
                "active_storage_bytes": 4096,
                "quota_status": "NOT_CONFIGURED",
                "quota_bytes": None,
            },
            "index": {
                "status": "READY",
                "indexed_document_count": 2,
                "chunk_count": 6,
                "last_observed_at": "2026-12-01T02:00:00Z",
            },
            "processing": {"failed_job_count": 0, "last_observed_at": None},
        }


class FakeMoClient:
    def fetch_provider_telemetry(self, mo_base_url: str):
        return {
            "data": [
                {
                    "capability": "generation",
                    "configured": True,
                    "model_name": "must-not-leak",
                    "model_revision": "secret-revision",
                    "deployment_id": "private-deployment",
                    "request_count": 2,
                    "success_count": 2,
                    "failure_count": 0,
                    "retryable_failure_count": 0,
                    "degraded_count": 0,
                    "last_outcome": "success",
                },
                {
                    "capability": "generation",
                    "configured": True,
                    "request_count": 1,
                    "success_count": 0,
                    "failure_count": 1,
                    "retryable_failure_count": 1,
                    "degraded_count": 1,
                    "last_outcome": "failure",
                },
            ],
            "meta": {"provider_mode": "live"},
        }


def _headers(tenant_id: str, *scopes: str) -> dict[str, str]:
    token = issue_mock_user_token(
        tenant_id=tenant_id,
        user_id="operator-1",
        audience="nex-ag",
        scopes=("workspace:use", *scopes),
    ).access_token
    return {"Authorization": f"Bearer {token}"}


def _app() -> FastAPI:
    app = FastAPI()
    register_ag_tenant_observability_routes(
        app,
        aggregator=AgTenantObservabilityAggregator(
            cx_client=FakeCxClient(),
            mo_client=FakeMoClient(),
            mo_base_url="http://private-mo:8105",
            clock=lambda: NOW,
        ),
    )
    return app


def test_projection_coarsens_shared_provider_details() -> None:
    projection = build_ag_tenant_observability_projection(
        "VO00",
        cx_projection=FakeCxClient().fetch_tenant_observability(
            "VO00", request_id="request", trace_id="a" * 32
        ),
        mo_telemetry=FakeMoClient().fetch_provider_telemetry("private"),
        checked_at=NOW,
    )

    assert projection["services"]["nex-mo"] == {
        "availability": "DEGRADED",
        "capabilities": [{"capability": "generation", "availability": "DEGRADED"}],
    }
    serialized = str(projection)
    assert "must-not-leak" not in serialized
    assert "secret-revision" not in serialized
    assert "private-deployment" not in serialized
    assert "private-mo" not in serialized


def test_projection_rejects_unattributed_malformed_and_naive_inputs() -> None:
    cx = FakeCxClient().fetch_tenant_observability(
        "VO00", request_id="request", trace_id="a" * 32
    )
    with pytest.raises(
        AgTenantObservabilityError,
        match="source attribution",
    ) as attribution:
        build_ag_tenant_observability_projection(
            "OTHER",
            cx_projection=cx,
            mo_telemetry=FakeMoClient().fetch_provider_telemetry("private"),
            checked_at=NOW,
        )
    assert attribution.value.status_code == 502
    assert str(attribution.value) == attribution.value.detail

    with pytest.raises(AgTenantObservabilityError, match="timezone-aware"):
        build_ag_tenant_observability_projection(
            "VO00",
            cx_projection=cx,
            mo_telemetry=FakeMoClient().fetch_provider_telemetry("private"),
            checked_at=datetime(2026, 12, 1, 2, 0),
        )

    malformed = dict(cx)
    malformed.pop("storage")
    with pytest.raises(AgTenantObservabilityError, match="contract is invalid"):
        build_ag_tenant_observability_projection(
            "VO00",
            cx_projection=malformed,
            mo_telemetry=FakeMoClient().fetch_provider_telemetry("private"),
            checked_at=NOW,
        )


def test_projection_coarsens_unconfigured_and_unobserved_provider_states() -> None:
    telemetry = {
        "data": [
            {"capability": "embedding", "configured": False},
            {"capability": "generation", "configured": True},
            {
                "capability": "reranking",
                "configured": True,
                "last_outcome": "success",
            },
        ],
        "meta": {"provider_mode": "live"},
    }
    projection = build_ag_tenant_observability_projection(
        "VO00",
        cx_projection=FakeCxClient().fetch_tenant_observability(
            "VO00", request_id="request", trace_id="a" * 32
        ),
        mo_telemetry=telemetry,
        checked_at=NOW,
    )

    assert projection["services"]["nex-mo"] == {
        "availability": "UNAVAILABLE",
        "capabilities": [
            {"capability": "embedding", "availability": "NOT_OBSERVED"},
            {"capability": "generation", "availability": "NOT_OBSERVED"},
            {"capability": "reranking", "availability": "AVAILABLE"},
        ],
    }


def test_http_cx_client_maps_success_and_failure_boundaries() -> None:
    observed: dict[str, object] = {}

    def requester(url: str, **kwargs) -> httpx.Response:
        observed.update(url=url, **kwargs)
        return httpx.Response(
            200,
            json={"service_id": "nex-cx"},
            request=httpx.Request("GET", url),
        )

    client = HttpCxTenantObservabilityClient(
        base_url="http://cx/",
        service_token="bounded-token",
        requester=requester,
    )
    assert client.fetch_tenant_observability(
        "VO00", request_id="request-1", trace_id="a" * 32
    ) == {"service_id": "nex-cx"}
    assert observed["url"] == "http://cx/internal/v1/tenant-observability/VO00"
    assert observed["headers"]["Authorization"] == "Bearer bounded-token"

    invalid_token = HttpCxTenantObservabilityClient(
        base_url="http://cx",
        service_token=" bad ",
    )
    with pytest.raises(AgTenantObservabilityError) as token_error:
        invalid_token.fetch_tenant_observability(
            "VO00", request_id="request", trace_id="a" * 32
        )
    assert token_error.value.error_code == "ag.outbound_service_token_invalid"

    def unavailable(url: str, **kwargs) -> httpx.Response:
        raise httpx.ConnectError("private detail", request=httpx.Request("GET", url))

    with pytest.raises(AgTenantObservabilityError) as transport_error:
        HttpCxTenantObservabilityClient(
            base_url="http://cx",
            service_token="token",
            requester=unavailable,
        ).fetch_tenant_observability(
            "VO00", request_id="request", trace_id="a" * 32
        )
    assert transport_error.value.error_code == "ag.tenant_observability_cx_unavailable"
    assert "private detail" not in transport_error.value.detail

    for response, expected_code in (
        (httpx.Response(503, request=httpx.Request("GET", "http://cx")),
         "ag.tenant_observability_cx_rejected"),
        (httpx.Response(200, json=[], request=httpx.Request("GET", "http://cx")),
         "ag.tenant_observability_cx_contract_invalid"),
        (httpx.Response(200, text="not-json", request=httpx.Request("GET", "http://cx")),
         "ag.tenant_observability_cx_contract_invalid"),
    ):
        with pytest.raises(AgTenantObservabilityError) as failure:
            HttpCxTenantObservabilityClient(
                base_url="http://cx",
                service_token="token",
                requester=lambda *args, response=response, **kwargs: response,
            ).fetch_tenant_observability(
                "VO00", request_id="request", trace_id="a" * 32
            )
        assert failure.value.error_code == expected_code


def test_default_aggregator_uses_canonical_environment(monkeypatch) -> None:
    monkeypatch.setenv("NEX_CX_BASE_URL", "http://cx:8104")
    monkeypatch.setenv("NEX_MO_BASE_URL", "http://mo:8105")
    monkeypatch.setenv("NEX_AG_TO_CX_SERVICE_TOKEN", "cx-token")
    monkeypatch.setenv("NEX_AG_TO_MO_SERVICE_TOKEN", "mo-token")

    aggregator = build_default_ag_tenant_observability_aggregator()

    assert aggregator.cx_client.base_url == "http://cx:8104"
    assert aggregator.cx_client.service_token == "cx-token"
    assert aggregator.mo_client.service_token == "mo-token"
    assert aggregator.mo_base_url == "http://mo:8105"
    assert aggregator.issue_projector is not None
    assert set(aggregator.issue_projector.log_aggregator.clients) == {
        "nex-oa",
        "nex-ag",
        "nex-ae-api",
        "nex-cx",
        "nex-mo",
        "nex-wc",
        "nex-eos",
        "nex-wa",
        "nex-hr",
    }


def test_route_is_tenant_bound_and_scope_bound() -> None:
    client = TestClient(_app())

    accepted = client.get(
        "/admin/v1/observability/tenants/VO00",
        headers=_headers("VO00", AG_TENANT_OPERATIONS_OBSERVE_SCOPE),
    )
    cross_tenant = client.get(
        "/admin/v1/observability/tenants/OTHER",
        headers=_headers("VO00", AG_TENANT_OPERATIONS_OBSERVE_SCOPE),
    )
    wrong_scope = client.get(
        "/admin/v1/observability/tenants/VO00",
        headers=_headers("VO00", "platform.operations:observe"),
    )
    invalid_window = client.get(
        "/admin/v1/observability/tenants/VO00",
        params={"window_hours": 1},
        headers=_headers("VO00", AG_TENANT_OPERATIONS_OBSERVE_SCOPE),
    )

    assert accepted.status_code == 200
    assert accepted.json()["tenant_ref"]["id"] == "VO00"
    assert accepted.json()["operations"]["projection_status"] == "NOT_CONFIGURED"
    assert accepted.json()["operations"]["privacy"]["raw_log_included"] is False
    assert cross_tenant.status_code == 403
    assert wrong_scope.status_code == 403
    assert invalid_window.status_code == 400


def test_federated_route_is_bound_to_adopted_tenant() -> None:
    service = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-ag",
    ).access_token
    context = encode_ag_federated_operator_context_header(
        {
            "tenant_id": "VO00",
            "subject_id": "operator-1",
            "roles": [],
            "scopes": ["workspace:use", AG_TENANT_OPERATIONS_OBSERVE_SCOPE],
            "auth_method": "federated_oidc",
            "session_id_digest": "a" * 64,
        }
    )
    headers = {
        "Authorization": f"Bearer {service}",
        AG_FEDERATED_OPERATOR_CONTEXT_HEADER: context,
    }
    client = TestClient(_app())

    assert client.get(
        "/admin/v1/observability/tenants/VO00", headers=headers
    ).status_code == 200
    denied = client.get(
        "/admin/v1/observability/tenants/OTHER", headers=headers
    )
    assert denied.status_code == 403
    assert denied.json()["error_code"] == "AG_TENANT_OBSERVATION_AUTHORITY_REQUIRED"


@pytest.mark.parametrize(
    ("failure", "status_code", "error_code"),
    [
        (ValueError("private"), 503, "ag.tenant_observability_projection_failed"),
        (
            AgTenantObservabilityError(
                "ag.tenant_observability_test_failure",
                "Safe diagnostic detail.",
                status_code=502,
                retryable=False,
            ),
            502,
            "ag.tenant_observability_test_failure",
        ),
    ],
)
def test_route_maps_projection_failures_to_redacted_problem(
    failure: Exception,
    status_code: int,
    error_code: str,
) -> None:
    class FailingAggregator:
        def project(self, *args, **kwargs):
            raise failure

    app = FastAPI()
    register_ag_tenant_observability_routes(app, aggregator=FailingAggregator())
    response = TestClient(app).get(
        "/admin/v1/observability/tenants/VO00",
        headers=_headers("VO00", AG_TENANT_OPERATIONS_OBSERVE_SCOPE),
    )

    assert response.status_code == status_code
    assert response.json()["error_code"] == error_code
    assert "private" not in response.text


def test_openapi_declares_tenant_binding_and_safe_scope() -> None:
    contract = yaml.safe_load(
        Path("contracts/openapi/nex-ag.openapi.yaml").read_text(encoding="utf-8")
    )
    operation = contract["paths"]["/admin/v1/observability/tenants/{tenant_id}"]["get"]

    assert contract["info"]["version"] == "0.0.0-w80-ca00m6"
    assert operation["x-nex-authority-class"] == "TENANT_OPERATIONS_OBSERVE"
    assert operation["x-nex-human-required-scopes"] == [
        AG_TENANT_OPERATIONS_OBSERVE_SCOPE
    ]
    assert operation["x-nex-tenant-binding-required"] is True
