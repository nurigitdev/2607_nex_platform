from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx
from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import problem_response, request_id_from_headers, trace_id_from_headers

from nex_ag.operational_authority import AG_TENANT_OBSERVE
from nex_ag.readiness import (
    HttpProviderTelemetryClient,
    ProviderTelemetryClient,
    normalize_provider_telemetry_projection,
)
from nex_ag.service_auth import (
    AgOutboundServiceTokenError,
    authorize_ag_operational_request,
    resolve_ag_outbound_service_token,
)
from nex_ag.service_log_aggregation import build_default_ag_service_log_api_aggregator
from nex_ag.tenant_safe_operations import (
    TENANT_SAFE_ALLOWED_WINDOW_HOURS,
    TENANT_SAFE_DEFAULT_PAGE_SIZE,
    TENANT_SAFE_ISSUE_SCHEMA_VERSION,
    AgTenantSafeIssueProjector,
    AgTenantSafeOperationsError,
)

AG_TENANT_OBSERVABILITY_PATH = "/admin/v1/observability/tenants/{tenant_id}"
CX_TENANT_OBSERVABILITY_PATH = "/internal/v1/tenant-observability/{tenant_id}"
AG_TENANT_OBSERVABILITY_REQUIRED_SCOPES = ("service:call", "operations:read")


@dataclass(frozen=True)
class AgTenantObservabilityError(Exception):
    error_code: str
    detail: str
    status_code: int = 503
    retryable: bool = True

    def __str__(self) -> str:
        return self.detail


class CxTenantObservabilityClient(Protocol):
    def fetch_tenant_observability(
        self,
        tenant_id: str,
        *,
        request_id: str,
        trace_id: str,
    ) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class HttpCxTenantObservabilityClient:
    base_url: str
    service_token: str | None = field(default=None, repr=False)
    timeout_seconds: float = 5.0
    requester: Callable[..., httpx.Response] = field(
        default=httpx.get,
        repr=False,
        compare=False,
    )

    def fetch_tenant_observability(
        self,
        tenant_id: str,
        *,
        request_id: str,
        trace_id: str,
    ) -> Mapping[str, Any]:
        try:
            token = resolve_ag_outbound_service_token(
                self.service_token,
                audience="nex-cx",
                required_scopes=AG_TENANT_OBSERVABILITY_REQUIRED_SCOPES,
            )
            response = self.requester(
                f"{self.base_url.rstrip('/')}{CX_TENANT_OBSERVABILITY_PATH.format(tenant_id=tenant_id)}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-Request-ID": request_id,
                    "traceparent": f"00-{trace_id}-00f067aa0ba902b7-01",
                    "X-Service-ID": "nex-ag",
                },
                timeout=self.timeout_seconds,
            )
        except AgOutboundServiceTokenError as exc:
            raise AgTenantObservabilityError(exc.error_code, exc.detail) from exc
        except httpx.HTTPError as exc:
            raise AgTenantObservabilityError(
                "ag.tenant_observability_cx_unavailable",
                "CX Tenant usage is temporarily unavailable.",
            ) from exc
        if response.status_code >= 400:
            raise AgTenantObservabilityError(
                "ag.tenant_observability_cx_rejected",
                "CX Tenant usage was not admitted.",
                status_code=response.status_code,
                retryable=response.status_code >= 500,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise AgTenantObservabilityError(
                "ag.tenant_observability_cx_contract_invalid",
                "CX Tenant usage contract is invalid.",
                status_code=502,
                retryable=False,
            ) from exc
        if not isinstance(payload, Mapping):
            raise AgTenantObservabilityError(
                "ag.tenant_observability_cx_contract_invalid",
                "CX Tenant usage contract is invalid.",
                status_code=502,
                retryable=False,
            )
        return payload


@dataclass(frozen=True)
class AgTenantObservabilityAggregator:
    cx_client: CxTenantObservabilityClient
    mo_client: ProviderTelemetryClient
    mo_base_url: str
    clock: Callable[[], datetime] = field(
        default=lambda: datetime.now(UTC),
        repr=False,
        compare=False,
    )
    issue_projector: AgTenantSafeIssueProjector | None = None

    def project(
        self,
        tenant_id: str,
        *,
        request_id: str,
        trace_id: str,
        window_hours: int = 24,
        cursor: str | None = None,
        limit: int = TENANT_SAFE_DEFAULT_PAGE_SIZE,
    ) -> dict[str, Any]:
        checked_at = self.clock()
        cx_projection = self.cx_client.fetch_tenant_observability(
            tenant_id,
            request_id=request_id,
            trace_id=trace_id,
        )
        mo_telemetry = self.mo_client.fetch_provider_telemetry(self.mo_base_url)
        projection = build_ag_tenant_observability_projection(
            tenant_id,
            cx_projection=cx_projection,
            mo_telemetry=mo_telemetry,
            checked_at=checked_at,
        )
        projection["operations"] = (
            self.issue_projector.project(
                tenant_id,
                window_hours=window_hours,
                cursor=cursor,
                limit=limit,
                request_id=request_id,
                trace_id=trace_id,
                checked_at=checked_at,
            )
            if self.issue_projector is not None
            else _empty_tenant_safe_operations(tenant_id, checked_at)
        )
        return projection


def build_ag_tenant_observability_projection(
    tenant_id: str,
    *,
    cx_projection: Mapping[str, Any],
    mo_telemetry: Mapping[str, Any],
    checked_at: datetime,
) -> dict[str, Any]:
    tenant_ref = cx_projection.get("tenant_ref")
    if (
        cx_projection.get("service_id") != "nex-cx"
        or not isinstance(tenant_ref, Mapping)
        or tenant_ref.get("type") != "oa.tenant"
        or tenant_ref.get("id") != tenant_id
        or cx_projection.get("source_attribution") != "TENANT"
    ):
        raise AgTenantObservabilityError(
            "ag.tenant_observability_attribution_invalid",
            "Tenant usage source attribution is invalid.",
            status_code=502,
            retryable=False,
        )
    if checked_at.tzinfo is None:
        raise AgTenantObservabilityError(
            "ag.tenant_observability_clock_invalid",
            "Tenant observability clock must be timezone-aware.",
            status_code=500,
            retryable=False,
        )
    normalized_mo = normalize_provider_telemetry_projection(
        mo_base_url="redacted",
        telemetry=dict(mo_telemetry),
    )
    capabilities = _coarse_capabilities(normalized_mo["providers"])
    return {
        "projection_schema_version": "ag_tenant_observability.v1",
        "tenant_ref": {"type": "oa.tenant", "id": tenant_id},
        "checked_at": _timestamp(checked_at),
        "services": {
            "nex-cx": {
                "availability": "AVAILABLE",
                "storage": dict(_mapping(cx_projection, "storage")),
                "index": dict(_mapping(cx_projection, "index")),
                "processing": dict(_mapping(cx_projection, "processing")),
            },
            "nex-mo": {
                "availability": _mo_availability(normalized_mo["observed_status"]),
                "capabilities": capabilities,
            },
        },
        "source_attribution": [
            {"service_id": "nex-cx", "attribution": "TENANT"},
            {"service_id": "nex-mo", "attribution": "PLATFORM_SHARED"},
        ],
        "privacy": {
            "private_payload_included": False,
            "infrastructure_detail_included": False,
            "cross_tenant_total_included": False,
            "provider_identity_included": False,
        },
    }


def build_default_ag_tenant_observability_aggregator() -> (
    AgTenantObservabilityAggregator
):
    env = os.environ
    return AgTenantObservabilityAggregator(
        cx_client=HttpCxTenantObservabilityClient(
            base_url=os.getenv("NEX_CX_BASE_URL", "http://127.0.0.1:8104"),
            service_token=os.getenv("NEX_AG_TO_CX_SERVICE_TOKEN") or None,
        ),
        mo_client=HttpProviderTelemetryClient(
            service_token=os.getenv("NEX_AG_TO_MO_SERVICE_TOKEN") or None,
        ),
        mo_base_url=os.getenv("NEX_MO_BASE_URL", "http://127.0.0.1:8105"),
        issue_projector=AgTenantSafeIssueProjector(
            build_default_ag_service_log_api_aggregator(environ=env)
        ),
    )


def register_ag_tenant_observability_routes(
    app: FastAPI,
    *,
    aggregator: AgTenantObservabilityAggregator | None = None,
) -> None:
    selected = aggregator or build_default_ag_tenant_observability_aggregator()

    @app.get(AG_TENANT_OBSERVABILITY_PATH, response_model=None)
    def get_ag_tenant_observability(
        tenant_id: str,
        request: Request,
        window_hours: int = Query(default=24),
        cursor: str | None = None,
        limit: int = Query(default=TENANT_SAFE_DEFAULT_PAGE_SIZE, ge=1, le=100),
        authorization: str | None = Header(default=None),
    ):
        denied = authorize_ag_operational_request(
            request,
            authorization,
            authority_class=AG_TENANT_OBSERVE,
            target_tenant_id=tenant_id,
            error_code="AG_TENANT_OBSERVATION_AUTHORITY_REQUIRED",
            error_detail="Tenant observation authority is missing or mismatched.",
        )
        if denied is not None:
            return denied
        try:
            if window_hours not in TENANT_SAFE_ALLOWED_WINDOW_HOURS:
                raise AgTenantSafeOperationsError(
                    "ag.tenant_safe_window_invalid",
                    "Tenant-safe observation window is not admitted.",
                )
            return selected.project(
                tenant_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
                window_hours=window_hours,
                cursor=cursor,
                limit=limit,
            )
        except (AgTenantObservabilityError, AgTenantSafeOperationsError, ValueError) as exc:
            error = (
                exc
                if isinstance(exc, (AgTenantObservabilityError, AgTenantSafeOperationsError))
                else AgTenantObservabilityError(
                    "ag.tenant_observability_projection_failed",
                    "Tenant observability is temporarily unavailable.",
                )
            )
            return _problem(request, error)


def _empty_tenant_safe_operations(
    tenant_id: str,
    checked_at: datetime,
) -> dict[str, Any]:
    return {
        "projection_schema_version": TENANT_SAFE_ISSUE_SCHEMA_VERSION,
        "projection_status": "NOT_CONFIGURED",
        "tenant_ref": {"type": "oa.tenant", "id": tenant_id},
        "query_window": {
            "window_hours": 24,
            "observed_from": _timestamp(checked_at - timedelta(hours=24)),
            "observed_to": _timestamp(checked_at),
        },
        "service_statuses": {},
        "issues": [],
        "public_incidents": [],
        "pagination": {
            "limit": TENANT_SAFE_DEFAULT_PAGE_SIZE,
            "returned": 0,
            "has_more": False,
            "next_cursor": None,
        },
        "privacy": {
            "raw_log_included": False,
            "infrastructure_detail_included": False,
            "diagnostic_evidence_included": False,
            "cross_tenant_total_included": False,
        },
    }


def _provider_availability(item: Mapping[str, Any]) -> str:
    if not item.get("configured"):
        return "NOT_OBSERVED"
    if item.get("failure_count") or item.get("degraded_count"):
        return "DEGRADED"
    return "AVAILABLE" if item.get("last_outcome") == "success" else "NOT_OBSERVED"


def _coarse_capabilities(providers: list[dict[str, Any]]) -> list[dict[str, str]]:
    states: dict[str, set[str]] = {}
    for provider in providers:
        capability = str(provider["capability"])
        states.setdefault(capability, set()).add(_provider_availability(provider))
    priority = ("DEGRADED", "AVAILABLE", "UNAVAILABLE", "NOT_OBSERVED")
    return [
        {
            "capability": capability,
            "availability": next(
                state for state in priority if state in states[capability]
            ),
        }
        for capability in sorted(states)
    ]


def _mo_availability(status: object) -> str:
    return {
        "READY": "AVAILABLE",
        "DEGRADED": "DEGRADED",
        "NOT_READY": "UNAVAILABLE",
    }.get(str(status), "NOT_OBSERVED")


def _mapping(value: Mapping[str, Any], field: str) -> Mapping[str, Any]:
    selected = value.get(field)
    if not isinstance(selected, Mapping):
        raise AgTenantObservabilityError(
            "ag.tenant_observability_cx_contract_invalid",
            "CX Tenant usage contract is invalid.",
            status_code=502,
            retryable=False,
        )
    return selected


def _timestamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _problem(request: Request, exc: AgTenantObservabilityError) -> JSONResponse:
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="Tenant observability unavailable",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri="https://nex-platform.local/problems/ag-tenant-observability",
    )
