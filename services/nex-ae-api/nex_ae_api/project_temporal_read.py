from __future__ import annotations

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_USER_SCOPE, problem_response, request_id_from_headers
from nex_runtime.semantic_hashes import validate_hash_ref

from nex_ae_api.oa_session_client import OaUserSessionClient
from nex_ae_api.route_auth import authorize_ae_facade_route_request
from nex_ae_api.service_auth import (
    AeOutboundServiceTokenError,
    resolve_ae_outbound_service_token,
)

AE_TEMPORAL_PROJECT_LIST_SCHEMA = "ae.temporal-project-list.v1"
AE_TEMPORAL_PROJECT_GET_SCHEMA = "ae.temporal-project-get.v1"
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_STATUSES = frozenset({"ACTIVE", "INACTIVE", "CLOSING", "CLOSED"})
_ROLES = frozenset({"OWNER", "MANAGER", "MEMBER", "VIEWER"})


@dataclass(frozen=True)
class AeTemporalProjectReadError(RuntimeError):
    error_code: str
    detail: str
    status_code: int = 503
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class HttpEosTemporalProjectReadClient:
    base_url: str
    service_token: str | None = None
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
            raise ValueError("EOS temporal Project base URL is invalid")

    def list_projects(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        body = self._post(
            path="/internal/v2/projects:temporal-list",
            tenant_id=tenant_id,
            subject_id=subject_id,
            request_id=request_id,
            payload=payload,
        )
        return _project_list(body)

    def get_project(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        body = self._post(
            path="/internal/v2/projects:temporal-get",
            tenant_id=tenant_id,
            subject_id=subject_id,
            request_id=request_id,
            payload=payload,
        )
        return _project_get(body)

    def _post(
        self,
        *,
        path: str,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        payload: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        try:
            token = resolve_ae_outbound_service_token(
                self.service_token, audience="nex-eos"
            )
            with httpx.Client(
                transport=self.transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
            ) as client:
                response = client.post(
                    self.base_url.rstrip("/") + path,
                    json=dict(payload),
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                        "Cache-Control": "no-store, max-age=0",
                        "X-NeX-Tenant-Id": tenant_id,
                        "X-NeX-Subject-Id": subject_id,
                        "X-Request-ID": request_id,
                        "X-Service-ID": "nex-ae-api",
                    },
                )
        except (httpx.HTTPError, AeOutboundServiceTokenError) as exc:
            raise AeTemporalProjectReadError(
                "ae.temporal_project_service_unavailable",
                "Temporal Project service is unavailable.",
                retryable=True,
            ) from exc
        try:
            body = response.json()
        except ValueError as exc:
            raise _invalid_response() from exc
        if not isinstance(body, Mapping):
            raise _invalid_response()
        if response.status_code != 200:
            raise AeTemporalProjectReadError(
                str(body.get("error_code") or "ae.temporal_project_request_failed"),
                str(body.get("detail") or "Temporal Project request failed."),
                status_code=response.status_code,
                retryable=bool(body.get("retryable", response.status_code >= 500)),
            )
        return body


def register_project_temporal_read_routes(
    app: FastAPI,
    *,
    eos_client: HttpEosTemporalProjectReadClient,
    oa_session_client: OaUserSessionClient | None = None,
    session_mode: str | None = None,
) -> None:
    @app.post("/api/v2/projects:temporal-list", response_model=None)
    def list_projects(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _invoke(
            request,
            authorization,
            payload,
            operation=eos_client.list_projects,
            allowed_fields={"selector", "organization_scope", "limit", "cursor"},
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.post("/api/v2/projects:temporal-get", response_model=None)
    def get_project(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _invoke(
            request,
            authorization,
            payload,
            operation=eos_client.get_project,
            allowed_fields={
                "selector",
                "organization_scope",
                "project_code",
                "name_query",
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
        return problem_response(
            request,
            status_code=403,
            error_code="ae.temporal_project_browser_session_required",
            title="AE temporal Project session required",
            detail="Temporal Project read requires an authenticated user.",
            retryable=False,
        )
    if not isinstance(payload, Mapping) or set(payload) - allowed_fields:
        return problem_response(
            request,
            status_code=400,
            error_code="ae.temporal_project_request_invalid",
            title="AE temporal Project request invalid",
            detail="Temporal Project request shape is invalid.",
            retryable=False,
        )
    try:
        result = operation(
            tenant_id=auth.browser_context.tenant_id,
            subject_id=auth.browser_context.user_id,
            request_id=request_id_from_headers(request),
            payload=payload,
        )
    except AeTemporalProjectReadError as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="AE temporal Project request failed",
            detail=exc.detail,
            retryable=exc.retryable,
        )
    return JSONResponse(
        result,
        headers={"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"},
    )


def _project_list(value: Mapping[str, Any]) -> dict[str, Any]:
    if value.get("schema_version") == "eos.organization-project-list.v1":
        return _organization_project_result(value, collection=True)
    if value.get("schema_version") != "eos.temporal-project-list.v1":
        raise _invalid_response()
    items = value.get("items")
    reasons = value.get("omission_reason_codes")
    if (
        not isinstance(items, Sequence)
        or isinstance(items, (str, bytes))
        or not isinstance(reasons, Sequence)
        or isinstance(reasons, (str, bytes))
        or any(not isinstance(item, str) or not item for item in reasons)
    ):
        raise _invalid_response()
    result = {
        "schema_version": AE_TEMPORAL_PROJECT_LIST_SCHEMA,
        "operation_id": _operation(value, "PROJECT.PROJECT.LIST"),
        "selector": _selector(value.get("selector")),
        "items": [_item(item) for item in items],
        "next_cursor": _optional_text(value.get("next_cursor")),
        "omission_reason_codes": list(reasons),
        "freshness": _freshness(value.get("authority")),
        "query_hash": _hash(value.get("query_hash")),
        "result_hash": _hash(value.get("result_hash")),
    }
    _deny_uuid(result)
    return result


def _project_get(value: Mapping[str, Any]) -> dict[str, Any]:
    if value.get("schema_version") == "eos.organization-project-get.v1":
        return _organization_project_result(value, collection=False)
    if value.get("schema_version") != "eos.temporal-project-get.v1":
        raise _invalid_response()
    result = {
        "schema_version": AE_TEMPORAL_PROJECT_GET_SCHEMA,
        "operation_id": _operation(value, "PROJECT.PROJECT.GET"),
        "selector": _selector(value.get("selector")),
        "item": _item(value.get("item")),
        "freshness": _freshness(value.get("authority")),
        "query_hash": _hash(value.get("query_hash")),
        "result_hash": _hash(value.get("result_hash")),
    }
    _deny_uuid(result)
    return result


def _organization_project_result(
    value: Mapping[str, Any], *, collection: bool
) -> dict[str, Any]:
    operation_id = "PROJECT.PROJECT.LIST" if collection else "PROJECT.PROJECT.GET"
    raw_items = value.get("items") if collection else [value.get("item")]
    scope = value.get("organization_scope")
    authority = value.get("authority")
    if (
        value.get("operation_id") != operation_id
        or not isinstance(raw_items, Sequence)
        or isinstance(raw_items, (str, bytes))
        or not isinstance(scope, Mapping)
        or not isinstance(authority, Mapping)
        or authority.get("fresh") is not True
    ):
        raise _invalid_response()
    items = [_organization_item(item) for item in raw_items]
    result = {
        "schema_version": (
            "ae.organization-project-list.v1"
            if collection
            else "ae.organization-project-get.v1"
        ),
        "operation_id": operation_id,
        "selector": _selector(value.get("selector")),
        "organization_scope": _safe_scope(scope),
        "items": items,
        "fresh": True,
        "source_result_hash": _hash(
            value.get("projection_hash") or value.get("result_hash")
        ),
    }
    if collection:
        result["next_cursor"] = _optional_text(value.get("next_cursor"))
        reasons = value.get("omission_reason_codes")
        if not isinstance(reasons, Sequence) or isinstance(reasons, (str, bytes)):
            raise _invalid_response()
        result["omission_reason_codes"] = [_text(item) for item in reasons]
    _deny_uuid(result)
    return result


def _organization_item(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid_response()
    project_code = str(value.get("project_code") or "")
    status = value.get("status")
    count = value.get("matched_member_count")
    roles = value.get("matched_roles")
    if (
        _PROJECT_CODE.fullmatch(project_code) is None
        or status not in _STATUSES
        or isinstance(count, bool)
        or not isinstance(count, int)
        or count < 1
        or not isinstance(roles, Sequence)
        or isinstance(roles, (str, bytes))
        or any(role not in _ROLES for role in roles)
    ):
        raise _invalid_response()
    return {
        "project_code": project_code,
        "name": _text(value.get("name")),
        "status": status,
        "start_date": _optional_text(value.get("start_date")),
        "end_date": _optional_text(value.get("end_date")),
        "currency": _text(value.get("currency")),
        "matched_member_count": count,
        "matched_roles": list(roles),
        "authorized_as_of": _text(value.get("authorized_as_of")),
    }


def _safe_scope(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "root_org_unit_code": _text(value.get("root_org_unit_code")),
        "selector": value.get("selector"),
        "selected_member": value.get("selected_member"),
        "authorized_subject_count": value.get("authorized_subject_count"),
    }


def _item(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid_response()
    project_code = str(value.get("project_code") or "")
    status = value.get("status")
    role = value.get("membership_role")
    if (
        _PROJECT_CODE.fullmatch(project_code) is None
        or status not in _STATUSES
        or role not in _ROLES
    ):
        raise _invalid_response()
    return {
        "project_code": project_code,
        "name": _text(value.get("name")),
        "status": status,
        "start_date": _optional_text(value.get("start_date")),
        "end_date": _optional_text(value.get("end_date")),
        "currency": _text(value.get("currency")),
        "membership_role": role,
        "authorized_as_of": _text(value.get("authorized_as_of")),
    }


def _selector(value: Any) -> dict[str, Any]:
    if (
        not isinstance(value, Mapping)
        or value.get("schema_version") != "project-temporal-selector.v1"
    ):
        raise _invalid_response()
    return dict(value)


def _freshness(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping) or not isinstance(value.get("fresh"), bool):
        raise _invalid_response()
    if value["fresh"] is False:
        if value.get("decided_at") is not None:
            raise _invalid_response()
        return {"fresh": False, "decided_at": None}
    return {"fresh": True, "decided_at": _text(value.get("decided_at"))}


def _operation(value: Mapping[str, Any], expected: str) -> str:
    if value.get("operation_id") != expected:
        raise _invalid_response()
    return expected


def _hash(value: Any) -> str:
    try:
        return validate_hash_ref(value)
    except ValueError as exc:
        raise _invalid_response() from exc


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise _invalid_response()
    return value


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    return _text(value)


def _deny_uuid(value: Any) -> None:
    if isinstance(value, Mapping):
        for item in value.values():
            _deny_uuid(item)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for item in value:
            _deny_uuid(item)
    elif isinstance(value, str):
        try:
            uuid.UUID(value)
        except ValueError:
            return
        raise _invalid_response()


def _invalid_response() -> AeTemporalProjectReadError:
    return AeTemporalProjectReadError(
        "ae.temporal_project_response_invalid",
        "Temporal Project response is invalid.",
        retryable=True,
    )


__all__ = [
    "AE_TEMPORAL_PROJECT_GET_SCHEMA",
    "AE_TEMPORAL_PROJECT_LIST_SCHEMA",
    "AeTemporalProjectReadError",
    "HttpEosTemporalProjectReadClient",
    "register_project_temporal_read_routes",
]
