from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
    request_id_from_headers,
)

from .organization_project_owner import EosOrganizationProjectOwnerError
from .organization_scope import EosOrganizationScopeError
from .project_temporal_owner import (
    EosTemporalProjectOwnerError,
    EosTemporalProjectOwnerService,
)
from .project_temporal_query import EosTemporalProjectQueryError


def register_project_temporal_routes(app: FastAPI) -> None:
    @app.post(
        "/internal/v2/projects:temporal-list",
        response_model=None,
        operation_id="PROJECT.PROJECT.LIST.TEMPORAL",
    )
    def list_temporal_projects(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization)
        if isinstance(admitted, JSONResponse):
            return admitted
        if set(payload) - {"selector", "organization_scope", "limit", "cursor"}:
            return _invalid_payload(request)
        selector = payload.get("selector")
        if selector is not None and not isinstance(selector, dict):
            return _invalid_payload(request)
        organization_scope = payload.get("organization_scope")
        if organization_scope is not None and not isinstance(
            organization_scope, dict
        ):
            return _invalid_payload(request)
        return _invoke(
            request,
            lambda service: service.list_projects(
                tenant_id=tenant_id,
                subject_id=subject_id,
                selector=selector,
                limit=payload.get("limit", 50),
                cursor=payload.get("cursor"),
                correlation_id=request_id_from_headers(request),
                organization_scope=organization_scope,
            ),
        )

    @app.post(
        "/internal/v2/projects:temporal-get",
        response_model=None,
        operation_id="PROJECT.PROJECT.GET.TEMPORAL",
    )
    def get_temporal_project(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization)
        if isinstance(admitted, JSONResponse):
            return admitted
        if set(payload) - {
            "selector",
            "organization_scope",
            "project_code",
            "name_query",
        }:
            return _invalid_payload(request)
        selector = payload.get("selector")
        if selector is not None and not isinstance(selector, dict):
            return _invalid_payload(request)
        organization_scope = payload.get("organization_scope")
        if organization_scope is not None and not isinstance(
            organization_scope, dict
        ):
            return _invalid_payload(request)
        return _invoke(
            request,
            lambda service: service.get_project(
                tenant_id=tenant_id,
                subject_id=subject_id,
                selector=selector,
                project_code=payload.get("project_code"),
                name_query=payload.get("name_query"),
                correlation_id=request_id_from_headers(request),
                organization_scope=organization_scope,
            ),
        )


def _admit(request: Request, authorization: str | None):
    return admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-eos",
        required_scopes=(DEFAULT_SERVICE_SCOPE,),
    )


def _invoke(request: Request, operation):
    service = getattr(request.app.state, "eos_project_temporal_owner", None)
    if not isinstance(service, EosTemporalProjectOwnerService):
        return problem_response(
            request,
            status_code=503,
            error_code="EOS_TEMPORAL_PROJECT_UNAVAILABLE",
            title="EOS temporal Project query unavailable",
            detail="Temporal Project query dependencies are not configured",
            retryable=True,
            type_uri=(
                "https://nex-platform.local/problems/"
                "eos-temporal-project-unavailable"
            ),
        )
    try:
        result = operation(service)
    except (
        EosOrganizationProjectOwnerError,
        EosOrganizationScopeError,
        EosTemporalProjectOwnerError,
        EosTemporalProjectQueryError,
    ) as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="EOS temporal Project query failed",
            detail=exc.detail,
            retryable=getattr(exc, "retryable", False),
            type_uri=(
                "https://nex-platform.local/problems/eos-temporal-project-query"
            ),
        )
    return JSONResponse(
        result,
        headers={"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"},
    )


def _invalid_payload(request: Request) -> JSONResponse:
    return problem_response(
        request,
        status_code=400,
        error_code="TEMPORAL_PROJECT_REQUEST_INVALID",
        title="Temporal Project request invalid",
        detail="Temporal Project request shape is invalid",
        retryable=False,
        type_uri=(
            "https://nex-platform.local/problems/temporal-project-request-invalid"
        ),
    )


__all__ = ["register_project_temporal_routes"]
