from __future__ import annotations

import os
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_USER_SCOPE,
    SERVICE_SPECS,
    problem_response,
    request_id_from_headers,
    trace_id_from_headers,
)

from nex_ae_api.oa_session_client import OaUserSessionClient
from nex_ae_api.route_auth import authorize_ae_facade_route_request
from nex_ae_api.service_auth import (
    AeOutboundServiceTokenError,
    resolve_ae_outbound_service_token,
)

DEFAULT_EOS_PROJECT_BASE_URL = (
    f"http://127.0.0.1:{SERVICE_SPECS['nex-eos'].default_port}"
)
PROJECT_LIST_SCHEMA_VERSION = "ae_owner_project_list.v1"
_PROJECT_STATUSES = frozenset({"ACTIVE", "INACTIVE", "CLOSING", "CLOSED"})
_MEMBERSHIP_ROLES = frozenset({"OWNER", "MANAGER", "MEMBER", "VIEWER"})
_PURPOSE_TYPES = frozenset({"D", "M", "S", "O", "I", "G"})


class EosProjectClient(Protocol):
    def list_member_projects(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
        limit: int,
        offset: int,
    ) -> Mapping[str, Any]: ...

    def get_expense_lineage(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        project_code: str,
        request_id: str,
        trace_id: str,
        fiscal_year: int | None,
        period_no: int | None,
        business_number: str | None,
    ) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class ProjectFacadeError(Exception):
    status_code: int
    error_code: str
    detail: str
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class HttpEosProjectClient:
    base_url: str = DEFAULT_EOS_PROJECT_BASE_URL
    service_token: str | None = None
    timeout_seconds: float = 20.0

    def list_member_projects(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
        limit: int,
        offset: int,
    ) -> Mapping[str, Any]:
        try:
            token = resolve_ae_outbound_service_token(
                self.service_token, audience="nex-eos"
            )
            response = httpx.get(
                f"{self.base_url.rstrip('/')}/internal/v1/projects",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "X-NeX-Tenant-Id": tenant_id,
                    "X-NeX-Subject-Id": subject_id,
                    "X-Request-ID": request_id,
                    "traceparent": f"00-{trace_id}-00f067aa0ba902b7-01",
                    "X-Service-ID": "nex-ae-api",
                },
                params={
                    "membership_scope": "MEMBER_OF",
                    "limit": limit,
                    "offset": offset,
                },
                timeout=self.timeout_seconds,
            )
        except (httpx.HTTPError, AeOutboundServiceTokenError) as exc:
            raise ProjectFacadeError(
                503,
                "ae.project_service_unavailable",
                "Project service is unavailable.",
                True,
            ) from exc
        body = _response_body(response)
        if response.status_code >= 400:
            raise ProjectFacadeError(
                response.status_code,
                str(body.get("error_code") or "ae.project_request_failed"),
                str(body.get("detail") or "Project request failed."),
                bool(body.get("retryable", response.status_code >= 500)),
            )
        return body

    def get_expense_lineage(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        project_code: str,
        request_id: str,
        trace_id: str,
        fiscal_year: int | None,
        period_no: int | None,
        business_number: str | None,
    ) -> Mapping[str, Any]:
        params = {
            key: value
            for key, value in {
                "fiscal_year": fiscal_year,
                "period_no": period_no,
                "business_number": business_number,
            }.items()
            if value is not None
        }
        try:
            token = resolve_ae_outbound_service_token(
                self.service_token, audience="nex-eos"
            )
            response = httpx.get(
                f"{self.base_url.rstrip('/')}/internal/v2/finance/projects/"
                f"by-code/{project_code}/expense-lineage",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "X-NeX-Tenant-Id": tenant_id,
                    "X-NeX-Subject-Id": subject_id,
                    "X-NeX-Correlation-Id": request_id,
                    "X-Request-ID": request_id,
                    "traceparent": f"00-{trace_id}-00f067aa0ba902b7-01",
                    "X-Service-ID": "nex-ae-api",
                },
                params=params,
                timeout=self.timeout_seconds,
            )
        except (httpx.HTTPError, AeOutboundServiceTokenError) as exc:
            raise ProjectFacadeError(
                503,
                "ae.project_expense_service_unavailable",
                "Project expense service is unavailable.",
                True,
            ) from exc
        body = _response_body(response)
        if response.status_code >= 400:
            raise ProjectFacadeError(
                response.status_code,
                str(body.get("error_code") or "ae.project_expense_request_failed"),
                str(body.get("detail") or "Project expense request failed."),
                bool(body.get("retryable", response.status_code >= 500)),
            )
        return body


def build_default_eos_project_client(
    environ: Mapping[str, str] | None = None,
) -> HttpEosProjectClient:
    env = os.environ if environ is None else environ
    return HttpEosProjectClient(
        base_url=env.get("NEX_EOS_BASE_URL", DEFAULT_EOS_PROJECT_BASE_URL),
        service_token=env.get("NEX_AE_TO_EOS_SERVICE_TOKEN"),
    )


def register_project_facade_routes(
    app: FastAPI,
    *,
    eos_client: EosProjectClient | None = None,
    oa_session_client: OaUserSessionClient | None = None,
    session_mode: str | None = None,
) -> None:
    client = eos_client or build_default_eos_project_client()

    @app.get("/api/v1/projects", response_model=None)
    def list_projects(
        request: Request,
        limit: int = Query(default=100, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        authorization: str | None = Header(default=None),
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
            return problem_response(
                request,
                status_code=403,
                error_code="ae.project_browser_session_required",
                title="AE project browser session required",
                detail="Project interaction requires an authenticated user.",
                retryable=False,
            )
        try:
            body = client.list_member_projects(
                tenant_id=auth.browser_context.tenant_id,
                subject_id=auth.browser_context.user_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
                limit=limit,
                offset=offset,
            )
            projected = _project_member_projects(body, limit=limit, offset=offset)
        except ProjectFacadeError as exc:
            return problem_response(
                request,
                status_code=exc.status_code,
                error_code=exc.error_code,
                title="AE project request failed",
                detail=exc.detail,
                retryable=exc.retryable,
            )
        return JSONResponse(projected)

    @app.get("/api/v1/projects/{project_code}/expense-lineage", response_model=None)
    def get_project_expense_lineage(
        project_code: str,
        request: Request,
        fiscal_year: int | None = Query(default=None, ge=1900, le=9999),
        period_no: int | None = Query(default=None, ge=1, le=99),
        business_number: str | None = Query(default=None, max_length=24),
        authorization: str | None = Header(default=None),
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
            return problem_response(
                request,
                status_code=403,
                error_code="ae.project_browser_session_required",
                title="AE project browser session required",
                detail="Project interaction requires an authenticated user.",
                retryable=False,
            )
        try:
            body = client.get_expense_lineage(
                tenant_id=auth.browser_context.tenant_id,
                subject_id=auth.browser_context.user_id,
                project_code=project_code,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
                fiscal_year=fiscal_year,
                period_no=period_no,
                business_number=business_number,
            )
            projected = _project_expense_lineage(body)
        except ProjectFacadeError as exc:
            return problem_response(
                request,
                status_code=exc.status_code,
                error_code=exc.error_code,
                title="AE project expense request failed",
                detail=exc.detail,
                retryable=exc.retryable,
            )
        return JSONResponse(projected, headers={"Cache-Control": "no-store"})


def _project_member_projects(
    body: Mapping[str, Any], *, limit: int, offset: int
) -> dict[str, Any]:
    items = body.get("items")
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
        raise _invalid_response()
    return {
        "schema_version": PROJECT_LIST_SCHEMA_VERSION,
        "items": [_project_item(item) for item in items],
        "limit": limit,
        "offset": offset,
    }


def _project_item(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid_response()
    project_id = _required_text(value, "project_id")
    try:
        uuid.UUID(project_id)
    except ValueError as exc:
        raise _invalid_response() from exc
    status = _enum(value, "status", _PROJECT_STATUSES)
    role = _enum(value, "membership_role", _MEMBERSHIP_ROLES)
    purpose_type = _optional_enum(value, "purpose_type", _PURPOSE_TYPES)
    return {
        "project_id": project_id,
        "project_code": _required_text(value, "project_code"),
        "name": _required_text(value, "name"),
        "purpose_type": purpose_type,
        "status": status,
        "start_date": _optional_text(value, "start_date"),
        "end_date": _optional_text(value, "end_date"),
        "currency": _required_text(value, "currency"),
        "membership_role": role,
    }


def _project_expense_lineage(body: Mapping[str, Any]) -> dict[str, Any]:
    if body.get("schema_version") != "eos_project_expense_query.v1":
        raise _invalid_response()
    project_code = _required_text(body, "project_code")
    if not re.fullmatch(r"[A-Z0-9]{4}[DMSOIG][0-9]{6}", project_code):
        raise _invalid_response()
    operational = body.get("operational_amounts")
    lineage = body.get("lineage")
    if (
        not isinstance(operational, Sequence)
        or isinstance(operational, (str, bytes))
        or not isinstance(lineage, Sequence)
        or isinstance(lineage, (str, bytes))
    ):
        raise _invalid_response()
    projected = {
        "schema_version": "ae_project_expense_query.v1",
        "project_code": project_code,
        "project_name": _required_text(body, "project_name"),
        "period": _safe_mapping_or_none(body.get("period")),
        "operational_amounts": [_safe_mapping(item) for item in operational],
        "accounting_actuals": _safe_mapping_or_none(body.get("accounting_actuals")),
        "lineage": [_safe_mapping(item) for item in lineage],
        "search": _safe_mapping(body.get("search")),
    }
    if _contains_uuid(projected):
        raise _invalid_response()
    return projected


def _safe_mapping(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid_response()
    return dict(value)


def _safe_mapping_or_none(value: Any) -> dict[str, Any] | None:
    return None if value is None else _safe_mapping(value)


def _contains_uuid(value: Any) -> bool:
    if isinstance(value, Mapping):
        return any(_contains_uuid(item) for item in value.values())
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return any(_contains_uuid(item) for item in value)
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


def _response_body(response: httpx.Response) -> Mapping[str, Any]:
    try:
        body = response.json()
    except ValueError as exc:
        raise _invalid_response() from exc
    if not isinstance(body, Mapping):
        raise _invalid_response()
    return body


def _required_text(value: Mapping[str, Any], key: str) -> str:
    raw = value.get(key)
    if not isinstance(raw, str) or not raw.strip():
        raise _invalid_response()
    return raw.strip()


def _optional_text(value: Mapping[str, Any], key: str) -> str | None:
    raw = value.get(key)
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip():
        raise _invalid_response()
    return raw.strip()


def _enum(value: Mapping[str, Any], key: str, allowed: frozenset[str]) -> str:
    raw = _required_text(value, key)
    if raw not in allowed:
        raise _invalid_response()
    return raw


def _optional_enum(
    value: Mapping[str, Any], key: str, allowed: frozenset[str]
) -> str | None:
    raw = _optional_text(value, key)
    if raw is not None and raw not in allowed:
        raise _invalid_response()
    return raw


def _invalid_response() -> ProjectFacadeError:
    return ProjectFacadeError(
        502,
        "ae.project_response_invalid",
        "Project service response is invalid.",
        True,
    )


__all__ = [
    "HttpEosProjectClient",
    "ProjectFacadeError",
    "register_project_facade_routes",
]
