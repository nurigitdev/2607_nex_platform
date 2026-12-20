from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_USER_SCOPE, problem_response, request_id_from_headers
from nex_runtime.semantic_hashes import validate_hash_ref

from nex_ae_api.business_result_summary import (
    BusinessResultSummaryError,
    build_temporal_read_summary,
)
from nex_ae_api.oa_session_client import OaUserSessionClient
from nex_ae_api.route_auth import authorize_ae_facade_route_request
from nex_ae_api.service_auth import (
    AeOutboundServiceTokenError,
    resolve_ae_outbound_service_token,
)

_LIST_OPERATION = "FINANCE.PROJECT_PNL.LIST"
_GET_OPERATION = "FINANCE.PROJECT_PNL.GET"
_NO_STORE = {"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"}


@dataclass(frozen=True)
class AeTemporalProjectPnlReadError(RuntimeError):
    error_code: str
    detail: str
    status_code: int = 503
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class HttpEosTemporalProjectPnlReadClient:
    base_url: str
    service_token: str | None = field(default=None, repr=False)
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        url = httpx.URL(self.base_url)
        if (
            url.scheme not in {"http", "https"}
            or not url.host
            or bool(url.username)
            or bool(url.password)
            or url.query
            or url.fragment
        ):
            raise ValueError("EOS temporal Project P&L base URL is invalid")

    def list_project_pnl(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        company_id = self._company_id(
            tenant_id=tenant_id, subject_id=subject_id, request_id=request_id
        )
        body = self._request(
            "POST",
            "/internal/v2/finance/project-pnl:temporal-list",
            tenant_id=tenant_id,
            subject_id=subject_id,
            company_id=company_id,
            request_id=request_id,
            payload=payload,
        )
        return _owner_result(body, operation_id=_LIST_OPERATION)

    def get_project_pnl(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        company_id = self._company_id(
            tenant_id=tenant_id, subject_id=subject_id, request_id=request_id
        )
        body = self._request(
            "POST",
            "/internal/v2/finance/project-pnl:temporal-get",
            tenant_id=tenant_id,
            subject_id=subject_id,
            company_id=company_id,
            request_id=request_id,
            payload=payload,
        )
        return _owner_result(body, operation_id=_GET_OPERATION)

    def _company_id(self, *, tenant_id: str, subject_id: str, request_id: str) -> str:
        body = self._request(
            "GET",
            "/internal/v1/organization/subject-company-context",
            tenant_id=tenant_id,
            subject_id=subject_id,
            company_id=None,
            request_id=request_id,
            payload=None,
        )
        context = body.get("context")
        if (
            body.get("response_schema_version") != "eos.subject-company-context.v1"
            or not isinstance(context, Mapping)
            or context.get("schema_version") != "eos.subject-company-authority.v1"
            or context.get("tenant_id") != tenant_id
            or context.get("subject_id") != subject_id
        ):
            raise _invalid_response()
        try:
            company_id = str(uuid.UUID(str(context["company_id"])))
            validate_hash_ref(context["authority_hash"])
        except (KeyError, TypeError, ValueError) as exc:
            raise _invalid_response() from exc
        return company_id

    def _request(
        self,
        method: str,
        path: str,
        *,
        tenant_id: str,
        subject_id: str,
        company_id: str | None,
        request_id: str,
        payload: Mapping[str, Any] | None,
    ) -> Mapping[str, Any]:
        try:
            token = resolve_ae_outbound_service_token(
                self.service_token, audience="nex-eos"
            )
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Cache-Control": "no-store, max-age=0",
                "X-NeX-Tenant-Id": tenant_id,
                "X-NeX-Subject-Id": subject_id,
                "X-Request-ID": request_id,
                "X-Service-ID": "nex-ae-api",
            }
            if company_id is not None:
                headers["X-NeX-Company-Id"] = company_id
            with httpx.Client(
                transport=self.transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
            ) as client:
                response = client.request(
                    method,
                    self.base_url.rstrip("/") + path,
                    json=None if payload is None else dict(payload),
                    headers=headers,
                )
        except (httpx.HTTPError, AeOutboundServiceTokenError) as exc:
            raise AeTemporalProjectPnlReadError(
                "ae.temporal_project_pnl_service_unavailable",
                "Temporal Project P&L service is unavailable.",
                retryable=True,
            ) from exc
        try:
            body = response.json()
        except ValueError as exc:
            raise _invalid_response() from exc
        if not isinstance(body, Mapping):
            raise _invalid_response()
        if response.status_code != 200:
            raise AeTemporalProjectPnlReadError(
                str(body.get("error_code") or "ae.temporal_project_pnl_request_failed"),
                str(body.get("detail") or "Temporal Project P&L request failed."),
                status_code=response.status_code,
                retryable=bool(body.get("retryable", response.status_code >= 500)),
            )
        return body


def register_project_pnl_temporal_read_routes(
    app: FastAPI,
    *,
    eos_client: HttpEosTemporalProjectPnlReadClient,
    oa_session_client: OaUserSessionClient | None = None,
    session_mode: str | None = None,
) -> None:
    @app.post("/api/v2/finance/project-pnl:temporal-list", response_model=None)
    def list_project_pnl(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _invoke(
            request,
            authorization,
            payload,
            operation=eos_client.list_project_pnl,
            allowed_fields={"selector", "organization_scope", "limit", "cursor"},
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.post("/api/v2/finance/project-pnl:temporal-get", response_model=None)
    def get_project_pnl(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _invoke(
            request,
            authorization,
            payload,
            operation=eos_client.get_project_pnl,
            allowed_fields={
                "selector",
                "organization_scope",
                "project_code",
                "projection_version",
            },
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )


def _invoke(
    request: Request,
    authorization: str | None,
    payload: Mapping[str, Any],
    *,
    operation,
    allowed_fields: set[str],
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
):
    auth = authorize_ae_facade_route_request(
        request,
        authorization,
        required_user_scopes=(DEFAULT_USER_SCOPE,),
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )
    if isinstance(auth, JSONResponse):
        return auth
    if auth.browser_context is None:
        return _problem(
            request,
            AeTemporalProjectPnlReadError(
                "ae.temporal_project_pnl_browser_session_required",
                "Temporal Project P&L read requires an authenticated user.",
                status_code=403,
            ),
        )
    if not isinstance(payload, Mapping) or set(payload) - allowed_fields:
        return _problem(
            request,
            AeTemporalProjectPnlReadError(
                "ae.temporal_project_pnl_request_invalid",
                "Temporal Project P&L request shape is invalid.",
                status_code=400,
            ),
        )
    try:
        result = operation(
            tenant_id=auth.browser_context.tenant_id,
            subject_id=auth.browser_context.user_id,
            request_id=request_id_from_headers(request),
            payload=payload,
        )
    except AeTemporalProjectPnlReadError as exc:
        return _problem(request, exc)
    return JSONResponse(result, headers=_NO_STORE)


def _owner_result(value: Mapping[str, Any], *, operation_id: str) -> dict[str, Any]:
    organization_schema = (
        "eos.organization-project-pnl-list.v1"
        if operation_id == _LIST_OPERATION
        else "eos.organization-project-pnl-get.v1"
    )
    if value.get("schema_version") == organization_schema:
        return _organization_result(value, operation_id=operation_id)
    expected = (
        {
            "schema_version",
            "operation_id",
            "applied_selector",
            "items",
            "next_cursor",
            "authority",
            "query_hash",
            "result_hash",
        }
        if operation_id == _LIST_OPERATION
        else {
            "schema_version",
            "operation_id",
            "applied_selector",
            "item",
            "authority",
            "query_hash",
            "result_hash",
        }
    )
    if set(value) != expected or value.get("operation_id") != operation_id:
        raise _invalid_response()
    try:
        validate_hash_ref(value["query_hash"])
        validate_hash_ref(value["result_hash"])
        build_temporal_read_summary(operation_id=operation_id, owner_result=value)
    except (KeyError, TypeError, ValueError, BusinessResultSummaryError) as exc:
        raise _invalid_response() from exc
    return dict(value)


def _organization_result(
    value: Mapping[str, Any], *, operation_id: str
) -> dict[str, Any]:
    collection = operation_id == _LIST_OPERATION
    expected = {
        "schema_version",
        "operation_id",
        "scope_mode",
        "applied_selector",
        "organization_scope",
        "items" if collection else "item",
        "authority",
        "query_hash",
        "result_hash",
    }
    if collection:
        expected.add("next_cursor")
    allowed = expected | {"projection_hash"}
    scope = value.get("organization_scope")
    authority = value.get("authority")
    raw_items = value.get("items") if collection else [value.get("item")]
    if (
        not expected <= set(value)
        or not set(value) <= allowed
        or value.get("operation_id") != operation_id
        or value.get("scope_mode") != "LED_ORGANIZATION"
        or not isinstance(scope, Mapping)
        or not isinstance(authority, Mapping)
        or authority.get("fresh") is not True
        or not isinstance(raw_items, list)
    ):
        raise _invalid_response()
    try:
        validate_hash_ref(value["query_hash"])
        result_hash = validate_hash_ref(value["result_hash"])
        projection_hash = validate_hash_ref(
            value.get("projection_hash") or result_hash
        )
        owner_result = {
            "operation_id": operation_id,
            "applied_selector": value["applied_selector"],
            "next_cursor": value.get("next_cursor"),
            "authority": {"fresh": True, "decided_at": None},
            "result_hash": result_hash,
            "projection_hash": projection_hash,
        }
        if collection:
            owner_result["items"] = raw_items
        else:
            owner_result["item"] = raw_items[0]
        summary = build_temporal_read_summary(
            operation_id=operation_id, owner_result=owner_result
        )
    except (KeyError, TypeError, ValueError, BusinessResultSummaryError) as exc:
        raise _invalid_response() from exc
    return {
        "schema_version": (
            "ae.organization-project-pnl-list.v1"
            if collection
            else "ae.organization-project-pnl-get.v1"
        ),
        "operation_id": operation_id,
        "applied_selector": dict(value["applied_selector"]),
        "organization_scope": {
            "root_org_unit_code": scope.get("root_org_unit_code"),
            "selector": scope.get("selector"),
            "selected_member": scope.get("selected_member"),
            "authorized_subject_count": scope.get("authorized_subject_count"),
        },
        "items": raw_items,
        "next_cursor": value.get("next_cursor"),
        "fresh": True,
        "source_result_hash": projection_hash,
        "workspace_summary": summary,
    }


def _problem(request: Request, exc: AeTemporalProjectPnlReadError) -> JSONResponse:
    response = problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="AE temporal Project P&L request failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri="https://nex-platform.local/problems/ae-temporal-project-pnl",
    )
    response.headers.update(_NO_STORE)
    return response


def _invalid_response() -> AeTemporalProjectPnlReadError:
    return AeTemporalProjectPnlReadError(
        "ae.temporal_project_pnl_response_invalid",
        "Temporal Project P&L service returned an invalid response.",
    )


__all__ = [
    "AeTemporalProjectPnlReadError",
    "HttpEosTemporalProjectPnlReadClient",
    "register_project_pnl_temporal_read_routes",
]
