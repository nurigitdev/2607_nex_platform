from __future__ import annotations

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)

from .project_expense_query import (
    EosProjectExpenseQueryError,
    EosProjectExpenseQueryService,
)

_NO_STORE_HEADERS = {"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"}


def register_project_expense_routes(app: FastAPI) -> None:
    @app.get(
        "/internal/v2/finance/projects/by-code/{project_code}/expense-lineage",
        response_model=None,
        operation_id="FINANCE.PROJECT_EXPENSE_LINEAGE.GET",
    )
    def get_project_expense_lineage(
        project_code: str,
        request: Request,
        fiscal_year: int | None = Query(default=None, ge=1900, le=9999),
        period_no: int | None = Query(default=None, ge=1, le=99),
        business_number: str | None = Query(default=None, max_length=24),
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
        )
        if isinstance(admitted, JSONResponse):
            admitted.headers.update(_NO_STORE_HEADERS)
            return admitted
        service: EosProjectExpenseQueryService | None = getattr(
            request.app.state, "eos_project_expense_query_service", None
        )
        if service is None:
            return _problem(
                request,
                EosProjectExpenseQueryError(
                    "PROJECT_EXPENSE_QUERY_UNAVAILABLE",
                    "Project expense query dependencies are not configured",
                    status_code=503,
                    retryable=True,
                ),
            )
        try:
            value = service.get(
                tenant_id=tenant_id,
                project_code=project_code,
                requester_subject_id=requester_subject_id,
                correlation_id=correlation_id,
                fiscal_year=fiscal_year,
                period_no=period_no,
                business_number=business_number,
            )
        except EosProjectExpenseQueryError as exc:
            return _problem(request, exc)
        return JSONResponse(value, headers=_NO_STORE_HEADERS)


def _problem(request: Request, exc: EosProjectExpenseQueryError) -> JSONResponse:
    response = problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="EOS Project expense query failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri="https://nex-platform.local/problems/eos-project-expense-query-failed",
    )
    response.headers.update(_NO_STORE_HEADERS)
    return response


__all__ = ("register_project_expense_routes",)
