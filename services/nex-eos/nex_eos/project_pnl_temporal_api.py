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

from .project_pnl_temporal import (
    EosTemporalProjectPnlError,
    EosTemporalProjectPnlService,
)
from .project_temporal_query import EosTemporalProjectQueryError

_NO_STORE = {"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"}


def register_project_pnl_temporal_routes(app: FastAPI) -> None:
    @app.post(
        "/internal/v2/finance/project-pnl:temporal-list",
        response_model=None,
        operation_id="FINANCE.PROJECT_PNL.LIST.TEMPORAL",
    )
    def list_temporal_project_pnl(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        company_id: str = Header(alias="X-NeX-Company-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization)
        if isinstance(admitted, JSONResponse):
            return admitted
        if set(payload) - {"selector", "limit", "cursor"}:
            return _invalid(request)
        selector = payload.get("selector")
        if selector is not None and not isinstance(selector, dict):
            return _invalid(request)
        return _invoke(
            request,
            lambda service: service.list_project_pnl(
                tenant_id=tenant_id,
                company_id=company_id,
                subject_id=subject_id,
                selector=selector,
                limit=payload.get("limit", 50),
                cursor=payload.get("cursor"),
                correlation_id=request_id_from_headers(request),
            ),
        )

    @app.post(
        "/internal/v2/finance/project-pnl:temporal-get",
        response_model=None,
        operation_id="FINANCE.PROJECT_PNL.GET.TEMPORAL",
    )
    def get_temporal_project_pnl(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        company_id: str = Header(alias="X-NeX-Company-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization)
        if isinstance(admitted, JSONResponse):
            return admitted
        if set(payload) - {"selector", "project_code", "projection_version"}:
            return _invalid(request)
        selector = payload.get("selector")
        if (
            selector is not None
            and not isinstance(selector, dict)
            or not isinstance(payload.get("project_code"), str)
        ):
            return _invalid(request)
        return _invoke(
            request,
            lambda service: service.get_project_pnl(
                tenant_id=tenant_id,
                company_id=company_id,
                subject_id=subject_id,
                project_code=payload["project_code"],
                selector=selector,
                projection_version=payload.get("projection_version"),
                correlation_id=request_id_from_headers(request),
            ),
        )


def _admit(request: Request, authorization: str | None):
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-eos",
        required_scopes=(DEFAULT_SERVICE_SCOPE,),
    )
    if isinstance(admitted, JSONResponse):
        admitted.headers.update(_NO_STORE)
    return admitted


def _invoke(request: Request, operation):
    service = getattr(request.app.state, "eos_project_pnl_temporal_service", None)
    if not isinstance(service, EosTemporalProjectPnlService):
        return _problem(
            request,
            EosTemporalProjectPnlError(
                "PROJECT_PNL_QUERY_UNAVAILABLE",
                "Temporal Project P&L dependencies are not configured",
                status_code=503,
                retryable=True,
            ),
        )
    try:
        result = operation(service)
    except (EosTemporalProjectPnlError, EosTemporalProjectQueryError) as exc:
        return _problem(request, exc)
    return JSONResponse(result, headers=_NO_STORE)


def _invalid(request: Request) -> JSONResponse:
    return _problem(
        request,
        EosTemporalProjectPnlError(
            "PROJECT_PNL_QUERY_INVALID_ARGUMENT",
            "Temporal Project P&L request shape is invalid",
            status_code=400,
        ),
    )


def _problem(request: Request, exc) -> JSONResponse:
    response = problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="EOS temporal Project P&L query failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri="https://nex-platform.local/problems/eos-temporal-project-pnl",
    )
    response.headers.update(_NO_STORE)
    return response


__all__ = ["register_project_pnl_temporal_routes"]
