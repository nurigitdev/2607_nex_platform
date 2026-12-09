from __future__ import annotations

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)

from .project_pnl_reconcile import (
    PROJECT_PNL_RECONCILE_OPERATION,
    EosProjectPnlReconcileError,
    EosProjectPnlReconcileService,
)

_NO_STORE_HEADERS = {
    "Cache-Control": "no-store, max-age=0",
    "Pragma": "no-cache",
}


def register_project_pnl_reconcile_routes(app: FastAPI) -> None:
    @app.post(
        "/internal/v2/finance/projects/by-code/{project_code}/pnl/"
        "{fiscal_year}/{period_no}:reconcile",
        response_model=None,
        operation_id=PROJECT_PNL_RECONCILE_OPERATION,
    )
    def reconcile_project_pnl(
        project_code: str,
        fiscal_year: int,
        period_no: int,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        requester_subject_id: str = Header(alias="X-NeX-Subject-Id"),
        correlation_id: str = Header(alias="X-NeX-Correlation-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = admit_service_token_from_request(
            request,
            authorization,
            expected_audience="nex-eos",
            required_scopes=(DEFAULT_SERVICE_SCOPE,),
            route_class="WRITE",
        )
        if isinstance(admitted, JSONResponse):
            admitted.headers.update(_NO_STORE_HEADERS)
            return admitted
        if request.query_params or _has_request_body(request):
            return _problem(
                request,
                EosProjectPnlReconcileError(
                    "PROJECT_PNL_RECONCILE_SHAPE_DENIED",
                    "Project P&L reconciliation accepts only canonical path and authority headers",
                    status_code=400,
                ),
            )
        service = _service(request)
        if isinstance(service, JSONResponse):
            return service
        try:
            result = service.reconcile(
                tenant_id=tenant_id,
                project_code=project_code,
                fiscal_year=fiscal_year,
                period_no=period_no,
                requester_subject_id=requester_subject_id,
                correlation_id=correlation_id,
            )
        except EosProjectPnlReconcileError as exc:
            return _problem(request, exc)
        return JSONResponse(
            result,
            status_code=201 if result["disposition"] == "CREATED" else 200,
            headers=_NO_STORE_HEADERS,
        )


def _has_request_body(request: Request) -> bool:
    if request.headers.get("transfer-encoding") is not None:
        return True
    content_length = request.headers.get("content-length")
    if content_length is None:
        return False
    try:
        return int(content_length) > 0
    except ValueError:
        return True


def _service(request: Request):
    service: EosProjectPnlReconcileService | None = getattr(
        request.app.state, "eos_project_pnl_reconcile_service", None
    )
    if service is not None:
        return service
    return _problem(
        request,
        EosProjectPnlReconcileError(
            "PROJECT_PNL_RECONCILE_UNAVAILABLE",
            "Project P&L reconciliation dependencies are not configured",
            status_code=503,
            retryable=True,
        ),
    )


def _problem(request: Request, exc: EosProjectPnlReconcileError) -> JSONResponse:
    response = problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="EOS Project P&L reconciliation failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri=(
            "https://nex-platform.local/problems/"
            "eos-project-pnl-reconciliation-failed"
        ),
    )
    response.headers.update(_NO_STORE_HEADERS)
    return response
