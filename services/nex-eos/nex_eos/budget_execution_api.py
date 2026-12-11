from __future__ import annotations

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)

from .budget_execution import EosBudgetExecutionError, EosBudgetExecutionService


def register_budget_execution_routes(app: FastAPI) -> None:
    @app.get(
        "/internal/v2/finance/budget-execution",
        response_model=None,
        operation_id="FINANCE.BUDGET_EXECUTION.GET",
    )
    def get_budget_execution(
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        company_id: str = Header(alias="X-NeX-Company-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization)
        if isinstance(admitted, JSONResponse):
            return admitted
        service = _service(request)
        if isinstance(service, JSONResponse):
            return service
        try:
            return service.get(tenant_id=tenant_id, company_id=company_id)
        except EosBudgetExecutionError as exc:
            return _problem(request, exc)

    @app.post(
        "/internal/v2/finance/budget-execution/rebuild",
        response_model=None,
        operation_id="FINANCE.BUDGET_EXECUTION.REBUILD",
    )
    def rebuild_budget_execution(
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        company_id: str = Header(alias="X-NeX-Company-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization, write=True)
        if isinstance(admitted, JSONResponse):
            return admitted
        service = _service(request)
        if isinstance(service, JSONResponse):
            return service
        try:
            return service.rebuild(tenant_id=tenant_id, company_id=company_id)
        except EosBudgetExecutionError as exc:
            return _problem(request, exc)


def _admit(request: Request, authorization: str | None, *, write: bool = False):
    kwargs = {
        "expected_audience": "nex-eos",
        "required_scopes": (DEFAULT_SERVICE_SCOPE,),
    }
    if write:
        kwargs["route_class"] = "WRITE"
    return admit_service_token_from_request(request, authorization, **kwargs)


def _service(request: Request):
    service: EosBudgetExecutionService | None = getattr(
        request.app.state, "eos_budget_execution_service", None
    )
    if service is not None:
        return service
    return _problem(
        request,
        EosBudgetExecutionError(
            "EOS_BUDGET_EXECUTION_UNAVAILABLE",
            "Budget execution dependencies are not configured",
            status_code=503,
        ),
    )


def _problem(request: Request, exc: EosBudgetExecutionError):
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="EOS Budget execution operation failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri="https://nex-platform.local/problems/eos-budget-execution-operation-failed",
    )


__all__ = ["register_budget_execution_routes"]
