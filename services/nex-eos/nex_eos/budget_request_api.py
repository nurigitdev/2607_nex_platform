from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)

from .budget_request_approvals import (
    BUDGET_REQUEST_ACTIVATE_OPERATION,
    BUDGET_REQUEST_APPROVAL_START_OPERATION,
    EosBudgetRequestApprovalError,
    EosBudgetRequestApprovalService,
)
from .budget_requests import (
    BUDGET_REQUEST_CREATE_OPERATION,
    BUDGET_REQUEST_GET_OPERATION,
    BUDGET_REQUEST_LIST_OPERATION,
    BUDGET_REQUEST_REVISE_OPERATION,
    BUDGET_REQUEST_SUBMIT_OPERATION,
    BudgetRequestLineInput,
    BudgetRequestRevisionInput,
    EosBudgetRequestError,
    EosBudgetRequestService,
)


def register_budget_request_routes(app: FastAPI) -> None:
    @app.post(
        "/internal/v2/finance/budget-requests/{request_id}/approval",
        response_model=None,
        operation_id=BUDGET_REQUEST_APPROVAL_START_OPERATION,
    )
    def request_budget_approval(
        request_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization, write=True)
        if isinstance(admitted, JSONResponse):
            return admitted
        service = _approval_service(request)
        if isinstance(service, JSONResponse):
            return service
        try:
            return service.request_approval(
                tenant_id=tenant_id,
                request_id=request_id,
                approval_policy_id=_approval_text(
                    "approval_policy_id", payload.get("approval_policy_id")
                ),
                org_unit_id=_approval_text(
                    "org_unit_id", payload.get("org_unit_id")
                ),
                requester_subject_id=_approval_text(
                    "requester_subject_id", payload.get("requester_subject_id")
                ),
            )
        except EosBudgetRequestApprovalError as exc:
            return _approval_problem(request, exc)

    @app.post(
        "/internal/v2/finance/budget-requests/{request_id}/activate",
        response_model=None,
        operation_id=BUDGET_REQUEST_ACTIVATE_OPERATION,
    )
    def activate_budget_request(
        request_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization, write=True)
        if isinstance(admitted, JSONResponse):
            return admitted
        service = _approval_service(request)
        if isinstance(service, JSONResponse):
            return service
        try:
            return service.finalize(
                tenant_id=tenant_id,
                request_id=request_id,
                revision_no=_approval_positive_int(
                    "revision_no", payload.get("revision_no")
                ),
                approval_proof_id=_approval_text(
                    "approval_proof_id", payload.get("approval_proof_id")
                ),
            )
        except EosBudgetRequestApprovalError as exc:
            return _approval_problem(request, exc)

    @app.post(
        "/internal/v2/finance/budget-requests",
        response_model=None,
        operation_id=BUDGET_REQUEST_CREATE_OPERATION,
    )
    def create_budget_request(
        payload: dict[str, Any],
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
            result = service.create_draft(
                _revision_input(
                    payload, tenant_id=tenant_id, company_id=company_id
                )
            )
        except EosBudgetRequestError as exc:
            return _problem(request, exc)
        return JSONResponse(result, status_code=201)

    @app.post(
        "/internal/v2/finance/budget-requests/{request_id}/revisions",
        response_model=None,
        operation_id=BUDGET_REQUEST_REVISE_OPERATION,
    )
    def revise_budget_request(
        request_id: str,
        payload: dict[str, Any],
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
        if payload.get("request_id") != request_id:
            return _problem(
                request,
                EosBudgetRequestError(
                    "EOS_BUDGET_REQUEST_INVALID",
                    "Path and payload request identities differ",
                    status_code=422,
                ),
            )
        try:
            result = service.revise_draft(
                _revision_input(
                    payload, tenant_id=tenant_id, company_id=company_id
                ),
                expected_version=_positive_int(
                    "expected_version", payload.get("expected_version")
                ),
                expected_revision=_positive_int(
                    "expected_revision", payload.get("expected_revision")
                ),
                actor_subject_id=_text(
                    "actor_subject_id", payload.get("actor_subject_id")
                ),
            )
        except EosBudgetRequestError as exc:
            return _problem(request, exc)
        return result

    @app.post(
        "/internal/v2/finance/budget-requests/{request_id}/submit",
        response_model=None,
        operation_id=BUDGET_REQUEST_SUBMIT_OPERATION,
    )
    def submit_budget_request(
        request_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization, write=True)
        if isinstance(admitted, JSONResponse):
            return admitted
        service = _service(request)
        if isinstance(service, JSONResponse):
            return service
        try:
            return service.submit(
                tenant_id=tenant_id,
                request_id=request_id,
                requester_subject_id=_text(
                    "requester_subject_id", payload.get("requester_subject_id")
                ),
                expected_version=_positive_int(
                    "expected_version", payload.get("expected_version")
                ),
                expected_revision=_positive_int(
                    "expected_revision", payload.get("expected_revision")
                ),
                revision_hash=_text("revision_hash", payload.get("revision_hash")),
            )
        except EosBudgetRequestError as exc:
            return _problem(request, exc)

    @app.get(
        "/internal/v2/finance/budget-requests/{request_id}",
        response_model=None,
        operation_id=BUDGET_REQUEST_GET_OPERATION,
    )
    def get_budget_request(
        request_id: str,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization)
        if isinstance(admitted, JSONResponse):
            return admitted
        service = _service(request)
        if isinstance(service, JSONResponse):
            return service
        try:
            return service.get(tenant_id=tenant_id, request_id=request_id)
        except EosBudgetRequestError as exc:
            return _problem(request, exc)

    @app.get(
        "/internal/v2/finance/budget-requests",
        response_model=None,
        operation_id=BUDGET_REQUEST_LIST_OPERATION,
    )
    def list_budget_requests(
        request: Request,
        requester_subject_id: str,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization)
        if isinstance(admitted, JSONResponse):
            return admitted
        service = _service(request)
        if isinstance(service, JSONResponse):
            return service
        try:
            return {
                "items": service.list_for_owner(
                    tenant_id=tenant_id,
                    requester_subject_id=requester_subject_id,
                )
            }
        except EosBudgetRequestError as exc:
            return _problem(request, exc)


def _revision_input(
    payload: dict[str, Any], *, tenant_id: str, company_id: str
) -> BudgetRequestRevisionInput:
    try:
        effective_date = date.fromisoformat(str(payload.get("effective_date")))
        lines = [
            BudgetRequestLineInput(
                allocation_target=str(line.get("allocation_target", "")),
                change_direction=str(line.get("change_direction", "")),
                project_code=str(line.get("project_code", "")),
                account_code=str(line.get("account_code", "")),
                currency=str(line.get("currency", "")),
                amount=Decimal(str(line.get("amount"))),
                current_budget_id=line.get("current_budget_id"),
                expected_budget_version=line.get("expected_budget_version"),
                current_binding_id=line.get("current_binding_id"),
                expected_binding_version=line.get("expected_binding_version"),
            )
            for line in payload.get("lines", [])
        ]
    except (AttributeError, InvalidOperation, TypeError, ValueError) as exc:
        raise EosBudgetRequestError(
            "EOS_BUDGET_REQUEST_INVALID",
            "Budget request date, line, or amount is malformed",
            status_code=422,
        ) from exc
    return BudgetRequestRevisionInput(
        tenant_id=tenant_id,
        request_id=str(payload.get("request_id", "")),
        revision_id=str(payload.get("revision_id", "")),
        company_id=company_id,
        budget_book_id=str(payload.get("budget_book_id", "")),
        amendment_kind=str(payload.get("amendment_kind", "")),
        requester_subject_id=str(payload.get("requester_subject_id", "")),
        expected_book_version=payload.get("expected_book_version"),
        requested_posting_policy=payload.get("requested_posting_policy"),
        effective_date=effective_date,
        rationale=str(payload.get("rationale", "")),
        lines=lines,
        attachment_manifest=payload.get("attachment_manifest", []),
    )


def _positive_int(field: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise EosBudgetRequestError(
            "EOS_BUDGET_REQUEST_INVALID",
            f"{field} must be a positive integer",
            status_code=422,
        )
    return value


def _text(field: str, value: object) -> str:
    if not isinstance(value, str) or not value:
        raise EosBudgetRequestError(
            "EOS_BUDGET_REQUEST_INVALID",
            f"{field} is required",
            status_code=422,
        )
    return value


def _approval_text(field: str, value: object) -> str:
    if not isinstance(value, str) or not value:
        raise EosBudgetRequestApprovalError(
            "EOS_BUDGET_REQUEST_APPROVAL_INVALID",
            f"{field} is required",
            status_code=422,
        )
    return value


def _approval_positive_int(field: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise EosBudgetRequestApprovalError(
            "EOS_BUDGET_REQUEST_APPROVAL_INVALID",
            f"{field} must be a positive integer",
            status_code=422,
        )
    return value


def _admit(request: Request, authorization: str | None, *, write: bool = False):
    options = {
        "expected_audience": "nex-eos",
        "required_scopes": (DEFAULT_SERVICE_SCOPE,),
    }
    if write:
        options["route_class"] = "WRITE"
    return admit_service_token_from_request(request, authorization, **options)


def _service(request: Request):
    service: EosBudgetRequestService | None = getattr(
        request.app.state, "eos_budget_request_service", None
    )
    if service is not None:
        return service
    return _problem(
        request,
        EosBudgetRequestError(
            "EOS_BUDGET_REQUEST_UNAVAILABLE",
            "Budget request dependencies are not configured",
            status_code=503,
            retryable=True,
        ),
    )


def _approval_service(request: Request):
    service: EosBudgetRequestApprovalService | None = getattr(
        request.app.state, "eos_budget_request_approval_service", None
    )
    if service is not None:
        return service
    return _approval_problem(
        request,
        EosBudgetRequestApprovalError(
            "EOS_BUDGET_REQUEST_APPROVAL_UNAVAILABLE",
            "Budget approval dependencies are not configured",
            status_code=503,
            retryable=True,
        ),
    )


def _problem(request: Request, exc: EosBudgetRequestError):
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="EOS Budget request operation failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri="https://nex-platform.local/problems/eos-budget-request-operation-failed",
    )


def _approval_problem(request: Request, exc: EosBudgetRequestApprovalError):
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="EOS Budget request approval failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri=(
            "https://nex-platform.local/problems/"
            "eos-budget-request-approval-failed"
        ),
    )


__all__ = ["register_budget_request_routes"]
