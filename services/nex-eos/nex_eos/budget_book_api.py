from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)

from .budget_books import (
    BUDGET_BOOK_CREATE_OPERATION,
    BUDGET_BOOK_REVISE_OPERATION,
    EosBudgetBookError,
    EosBudgetBookService,
)


def register_budget_book_routes(app: FastAPI) -> None:
    @app.post(
        "/internal/v2/finance/budget-books",
        response_model=None,
        operation_id=BUDGET_BOOK_CREATE_OPERATION,
    )
    def create_budget_book(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        company_id: str = Header(alias="X-NeX-Company-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization, write=True)
        if isinstance(admitted, JSONResponse):
            return admitted
        return _commit(
            request,
            tenant_id=tenant_id,
            company_id=company_id,
            payload=payload,
            operation=BUDGET_BOOK_CREATE_OPERATION,
        )

    @app.post(
        "/internal/v2/finance/budget-books/{budget_book_id}/revisions",
        response_model=None,
        operation_id=BUDGET_BOOK_REVISE_OPERATION,
    )
    def revise_budget_book(
        budget_book_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        company_id: str = Header(alias="X-NeX-Company-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization, write=True)
        if isinstance(admitted, JSONResponse):
            return admitted
        book = payload.get("budget_book")
        if not isinstance(book, dict) or book.get("budget_book_id") != budget_book_id:
            return _problem(
                request,
                EosBudgetBookError(
                    "EOS_BUDGET_BOOK_INVALID",
                    "Path and payload Budget Book identities differ",
                    status_code=422,
                ),
            )
        return _commit(
            request,
            tenant_id=tenant_id,
            company_id=company_id,
            payload=payload,
            operation=BUDGET_BOOK_REVISE_OPERATION,
        )

    @app.get(
        "/internal/v2/finance/budget-books/current",
        response_model=None,
        operation_id="FINANCE.BUDGET_BOOK.GET",
    )
    def get_current_budget_book(
        request: Request,
        fiscal_year: int = Query(ge=2000, le=9999),
        as_of: date | None = None,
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
            return service.get_current(
                tenant_id=tenant_id,
                company_id=company_id,
                fiscal_year=fiscal_year,
                as_of=as_of,
            )
        except EosBudgetBookError as exc:
            return _problem(request, exc)


def _commit(
    request: Request,
    *,
    tenant_id: str,
    company_id: str,
    payload: dict[str, Any],
    operation: str,
):
    service = _service(request)
    if isinstance(service, JSONResponse):
        return service
    try:
        result = service.commit(
            tenant_id=tenant_id,
            company_id=company_id,
            payload=payload,
            required_operation=operation,
        )
    except EosBudgetBookError as exc:
        return _problem(request, exc)
    return JSONResponse(
        result,
        status_code=201 if result["idempotency_disposition"] == "CREATED" else 200,
    )


def _admit(request: Request, authorization: str | None, *, write: bool = False):
    kwargs = {
        "expected_audience": "nex-eos",
        "required_scopes": (DEFAULT_SERVICE_SCOPE,),
    }
    if write:
        kwargs["route_class"] = "WRITE"
    return admit_service_token_from_request(request, authorization, **kwargs)


def _service(request: Request):
    service: EosBudgetBookService | None = getattr(
        request.app.state, "eos_budget_book_service", None
    )
    if service is not None:
        return service
    return _problem(
        request,
        EosBudgetBookError(
            "EOS_BUDGET_BOOK_UNAVAILABLE",
            "Budget Book dependencies are not configured",
            status_code=503,
            retryable=True,
        ),
    )


def _problem(request: Request, exc: EosBudgetBookError):
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="EOS Budget Book operation failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri="https://nex-platform.local/problems/eos-budget-book-operation-failed",
    )


__all__ = ["register_budget_book_routes"]
