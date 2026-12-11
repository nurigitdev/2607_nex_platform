from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)

from .budget_commitments import (
    BUDGET_COMMITMENT_COMMIT_OPERATION,
    BUDGET_COMMITMENT_CONSUME_OPERATION,
    BUDGET_COMMITMENT_EXPIRE_OPERATION,
    BUDGET_COMMITMENT_GET_OPERATION,
    BUDGET_COMMITMENT_RELEASE_OPERATION,
    BUDGET_COMMITMENT_RESERVE_OPERATION,
    BudgetCommitmentReserveInput,
    BudgetCommitmentTransitionInput,
    EosBudgetCommitmentError,
    EosBudgetCommitmentService,
)


def register_budget_commitment_routes(app: FastAPI) -> None:
    @app.post(
        "/internal/v2/finance/budget-commitments/reserve",
        response_model=None,
        operation_id=BUDGET_COMMITMENT_RESERVE_OPERATION,
    )
    def reserve(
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
            result = service.reserve(
                BudgetCommitmentReserveInput(
                    tenant_id=tenant_id,
                    company_id=company_id,
                    commitment_id=payload["commitment_id"],
                    budget_book_id=payload["budget_book_id"],
                    expected_book_version=payload["expected_book_version"],
                    budget_id=payload["budget_id"],
                    expected_budget_version=payload["expected_budget_version"],
                    binding_id=payload["binding_id"],
                    expected_binding_version=payload["expected_binding_version"],
                    project_code=payload["project_code"],
                    account_code=payload["account_code"],
                    currency=payload["currency"],
                    amount=Decimal(str(payload["amount"])),
                    source_kind=payload["source_kind"],
                    source_ref=payload["source_ref"],
                    source_hash=payload["source_hash"],
                    requester_subject_id=payload["requester_subject_id"],
                    business_operation_id=payload["business_operation_id"],
                    idempotency_key=payload["idempotency_key"],
                    expires_at=_timestamp(payload.get("expires_at")),
                )
            )
        except (KeyError, TypeError, ValueError) as exc:
            return _problem(request, _invalid(str(exc)))
        except EosBudgetCommitmentError as exc:
            return _problem(request, exc)
        return JSONResponse(
            result,
            status_code=201 if result["idempotency_disposition"] == "CREATED" else 200,
        )

    for action, operation in (
        ("commit", BUDGET_COMMITMENT_COMMIT_OPERATION),
        ("release", BUDGET_COMMITMENT_RELEASE_OPERATION),
        ("expire", BUDGET_COMMITMENT_EXPIRE_OPERATION),
        ("consume", BUDGET_COMMITMENT_CONSUME_OPERATION),
    ):
        _register_transition(app, action=action, operation=operation)

    @app.get(
        "/internal/v2/finance/budget-commitments/{commitment_id}",
        response_model=None,
        operation_id=BUDGET_COMMITMENT_GET_OPERATION,
    )
    def get_commitment(
        commitment_id: str,
        request: Request,
        subject_id: str = Query(min_length=1, max_length=256),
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
            return service.get(
                tenant_id=tenant_id,
                commitment_id=commitment_id,
                subject_id=subject_id,
            )
        except EosBudgetCommitmentError as exc:
            return _problem(request, exc)


def _register_transition(app: FastAPI, *, action: str, operation: str) -> None:
    path = f"/internal/v2/finance/budget-commitments/{{commitment_id}}/{action}"

    def transition(
        commitment_id: str,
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
            value = BudgetCommitmentTransitionInput(
                tenant_id=tenant_id,
                commitment_id=commitment_id,
                expected_version=payload["expected_version"],
                actor_subject_id=payload["actor_subject_id"],
                business_operation_id=payload["business_operation_id"],
                idempotency_key=payload["idempotency_key"],
                amount=(
                    None
                    if payload.get("amount") is None
                    else Decimal(str(payload["amount"]))
                ),
            )
            result = getattr(service, action)(value)
        except (KeyError, TypeError, ValueError) as exc:
            return _problem(request, _invalid(str(exc)))
        except EosBudgetCommitmentError as exc:
            return _problem(request, exc)
        return result

    app.post(path, response_model=None, operation_id=operation)(transition)


def _timestamp(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError("expires_at must be an ISO timestamp")
    return datetime.fromisoformat(value)


def _admit(request: Request, authorization: str | None, *, write: bool = False):
    kwargs = {
        "expected_audience": "nex-eos",
        "required_scopes": (DEFAULT_SERVICE_SCOPE,),
    }
    if write:
        kwargs["route_class"] = "WRITE"
    return admit_service_token_from_request(request, authorization, **kwargs)


def _service(request: Request):
    service: EosBudgetCommitmentService | None = getattr(
        request.app.state, "eos_budget_commitment_service", None
    )
    if service is not None:
        return service
    return _problem(
        request,
        EosBudgetCommitmentError(
            "EOS_BUDGET_COMMITMENT_UNAVAILABLE",
            "Budget commitment dependencies are not configured",
            status_code=503,
            retryable=True,
        ),
    )


def _invalid(detail: str) -> EosBudgetCommitmentError:
    return EosBudgetCommitmentError(
        "EOS_BUDGET_COMMITMENT_INVALID",
        f"Budget commitment request is malformed: {detail}",
        status_code=422,
    )


def _problem(request: Request, exc: EosBudgetCommitmentError):
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="EOS Budget commitment operation failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri=(
            "https://nex-platform.local/problems/"
            "eos-budget-commitment-operation-failed"
        ),
    )


__all__ = ["register_budget_commitment_routes"]
