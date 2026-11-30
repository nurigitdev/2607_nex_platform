from __future__ import annotations

from collections.abc import Callable, Mapping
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

from .spend_executions import (
    EosSpendExecutionError,
    SpendAllocationInput,
    SpendEvidenceInput,
    SpendExecutionDraftInput,
)


def register_spend_execution_routes(app: FastAPI) -> None:
    @app.post(
        "/internal/v2/spend-executions",
        response_model=None,
        operation_id="FINANCE.SPEND_EXECUTION.CREATE",
    )
    def create_spend_execution(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _service_call(
            request,
            authorization,
            lambda service: service.create_draft(
                SpendExecutionDraftInput(
                    tenant_id=tenant_id,
                    execution_id=str(payload.get("execution_id", "")),
                    company_id=str(payload.get("company_id", "")),
                    envelope_id=str(payload.get("envelope_id", "")),
                    recorder_subject_id=subject_id,
                    execution_date=_date(payload.get("execution_date")),
                    original_currency=str(payload.get("original_currency", "")),
                    executed_amount=Decimal(str(payload.get("executed_amount", ""))),
                    allocations=_allocations(payload.get("allocations")),
                    replay_key=str(payload.get("replay_key", "")),
                    approved_document_hash=str(
                        payload.get("approved_document_hash", "")
                    ),
                    source_type=str(payload.get("source_type", "OTHER")),
                    source_ref=_optional_text(payload.get("source_ref")),
                )
            ),
            status_code=201,
        )

    @app.get(
        "/internal/v2/spend-executions/{execution_id}",
        response_model=None,
        operation_id="FINANCE.SPEND_EXECUTION.GET",
    )
    def get_spend_execution(
        execution_id: str,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        def operation(service):
            found = service.get(
                tenant_id=tenant_id,
                execution_id=execution_id,
                actor_subject_id=subject_id,
            )
            if found is None:
                raise EosSpendExecutionError(
                    "EOS_SPEND_EXECUTION_NOT_FOUND",
                    "Spend execution was not found in owner scope",
                    status_code=404,
                )
            return found

        return _service_call(request, authorization, operation)

    @app.post(
        "/internal/v2/spend-executions/{execution_id}:record",
        response_model=None,
        operation_id="FINANCE.SPEND_EXECUTION.RECORD",
    )
    def record_spend_execution(
        execution_id: str,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _service_call(
            request,
            authorization,
            lambda service: service.record(
                tenant_id=tenant_id,
                execution_id=execution_id,
                actor_subject_id=subject_id,
                correlation_id=f"spend-execution:{execution_id}",
            ),
        )

    @app.post(
        "/internal/v2/spend-executions/{execution_id}:evidence",
        response_model=None,
        operation_id="FINANCE.SPEND_EXECUTION.ATTACH_EVIDENCE",
    )
    def attach_spend_evidence(
        execution_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _service_call(
            request,
            authorization,
            lambda service: service.attach_evidence(
                tenant_id=tenant_id,
                execution_id=execution_id,
                actor_subject_id=subject_id,
                value=SpendEvidenceInput(
                    evidence_id=str(payload.get("evidence_id", "")),
                    evidence_type=str(payload.get("evidence_type", "")),
                    object_ref=str(payload.get("object_ref", "")),
                    display_name=str(payload.get("display_name", "")),
                    media_type=str(payload.get("media_type", "")),
                    size_bytes=_int(payload.get("size_bytes")),
                    content_sha256=str(payload.get("content_sha256", "")),
                    source_identity=_optional_text(payload.get("source_identity")),
                    external_document_no=_optional_text(
                        payload.get("external_document_no")
                    ),
                    issue_date=_optional_date(payload.get("issue_date")),
                    evidence_amount=(
                        Decimal(str(payload["evidence_amount"]))
                        if payload.get("evidence_amount") is not None
                        else None
                    ),
                    evidence_currency=_optional_text(
                        payload.get("evidence_currency")
                    ),
                ),
            ),
        )

    @app.post(
        "/internal/v2/spend-executions/{execution_id}:cancel",
        response_model=None,
        operation_id="FINANCE.SPEND_EXECUTION.CANCEL",
    )
    def cancel_spend_execution(
        execution_id: str,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _service_call(
            request,
            authorization,
            lambda service: service.cancel(
                tenant_id=tenant_id,
                execution_id=execution_id,
                actor_subject_id=subject_id,
            ),
        )


def _service_call(
    request: Request,
    authorization: str | None,
    operation: Callable[[Any], Any],
    *,
    status_code: int = 200,
):
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-eos",
        required_scopes=(DEFAULT_SERVICE_SCOPE,),
    )
    if isinstance(admitted, JSONResponse):
        return admitted
    service = getattr(request.app.state, "eos_spend_execution_service", None)
    if service is None:
        return problem_response(
            request,
            status_code=503,
            error_code="EOS_SPEND_EXECUTION_UNAVAILABLE",
            title="EOS spend execution unavailable",
            detail="Spend execution dependencies are not configured",
            retryable=True,
        )
    try:
        result = operation(service)
    except (EosSpendExecutionError, InvalidOperation, TypeError, ValueError) as exc:
        error = (
            exc
            if isinstance(exc, EosSpendExecutionError)
            else EosSpendExecutionError(
                "EOS_SPEND_EXECUTION_INVALID",
                "Spend execution request payload is invalid",
                status_code=422,
            )
        )
        return problem_response(
            request,
            status_code=error.status_code,
            error_code=error.error_code,
            title="EOS spend execution request failed",
            detail=error.detail,
            retryable=error.retryable,
        )
    return JSONResponse(result, status_code=status_code)


def _allocations(value: object) -> tuple[SpendAllocationInput, ...]:
    if not isinstance(value, list) or not all(isinstance(item, Mapping) for item in value):
        raise ValueError("allocations must be an object list")
    return tuple(
        SpendAllocationInput(
            project_id=str(item.get("project_id", "")),
            project_code=str(item.get("project_code", "")),
            allocated_amount=Decimal(str(item.get("allocated_amount", ""))),
        )
        for item in value
    )


def _date(value: object) -> date:
    if not isinstance(value, str):
        raise TypeError("date is required")
    return date.fromisoformat(value)


def _optional_date(value: object) -> date | None:
    return None if value is None else _date(value)


def _optional_text(value: object) -> str | None:
    return None if value is None else str(value)


def _int(value: object) -> int:
    if isinstance(value, bool):
        raise TypeError("integer is invalid")
    return int(value)


__all__ = ("register_spend_execution_routes",)
