"""Signed AE public composition; no caller may supply ledger authority."""

from typing import Annotated
from uuid import UUID

from fastapi import Header, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)
from nex_runtime.hr_leave_cancellation_contracts import (
    CANCELLATION_RETRY_SCOPE,
    CANCELLATION_SCOPE,
)
from nex_runtime.hr_leave_cancellation_entry_contracts import (
    HrCancellationEffectStatus,
    HrCancellationOriginal,
    HrCancellationPreviewCommand,
    HrCancellationRetry,
    HrCancellationRetryResult,
)
from sqlalchemy.exc import SQLAlchemyError

from .hr_leave_cancellation_basis import EosHrLeaveBasisError


def admit_cancellation_caller(request, authorization, scope):
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-eos",
        required_scopes=(DEFAULT_SERVICE_SCOPE, scope),
        route_class="READ"
        if request.method == "GET" or request.url.path.endswith(":preview-cancellation")
        else "WRITE",
    )
    if isinstance(admitted, JSONResponse):
        admitted.headers["Cache-Control"] = "no-store"
        return admitted
    if admitted.service_id != "nex-ae-api" or admitted.token_kind != "SIGNED":
        return _problem(
            request,
            EosHrLeaveBasisError(
                "HR_CANCELLATION_CALLER_DENIED",
                "Only signed AE user composition is admitted",
                403,
            ),
        )
    return admitted


def _problem(request, exc):
    response = problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="Leave cancellation request failed",
        detail=exc.detail,
        retryable=exc.retryable,
    )
    response.headers["Cache-Control"] = "no-store"
    return response


def register_hr_cancellation_routes(app):
    def call(
        request, authorization, tenant, actor, method, *, operator=False, **kwargs
    ):
        admitted = admit_cancellation_caller(
            request,
            authorization,
            CANCELLATION_RETRY_SCOPE if operator else CANCELLATION_SCOPE,
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        entry = getattr(app.state, "eos_hr_cancellation_entry", None)
        if entry is None:
            return _problem(
                request,
                EosHrLeaveBasisError(
                    "HR_CANCELLATION_UNAVAILABLE",
                    "Cancellation owner dependencies unavailable",
                    503,
                ),
            )
        try:
            if method == "status":
                kwargs["operator"] = operator
            result = getattr(entry, method)(
                tenant_id=tenant, actor_subject_id=actor, **kwargs
            )
        except EosHrLeaveBasisError as exc:
            return _problem(request, exc)
        except SQLAlchemyError:
            return _problem(
                request,
                EosHrLeaveBasisError(
                    "HR_CANCELLATION_UNAVAILABLE",
                    "Cancellation persistence unavailable",
                    503,
                ),
            )
        except (ValueError, TypeError, KeyError):
            return _problem(
                request,
                EosHrLeaveBasisError(
                    "HR_CANCELLATION_INVALID",
                    "Invalid typed cancellation command or owner response",
                    422,
                ),
            )
        return JSONResponse(
            jsonable_encoder(result), headers={"Cache-Control": "no-store"}
        )

    @app.get(
        "/internal/v1/hr/leave-cancellations/originals",
        operation_id="HR.LEAVE_CANCELLATION_ORIGINAL.LIST",
        response_model=None,
    )
    def originals(
        request: Request,
        cursor: Annotated[UUID | None, Query()] = None,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return call(
            request,
            authorization,
            tenant_id,
            subject_id,
            "list_originals",
            cursor=cursor,
        )

    @app.get(
        "/internal/v1/hr/leave-cancellations/originals/{document_id}",
        operation_id="HR.LEAVE_CANCELLATION_ORIGINAL.GET",
        response_model=HrCancellationOriginal,
    )
    def original(
        document_id: UUID,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return call(
            request,
            authorization,
            tenant_id,
            subject_id,
            "original",
            document_id=str(document_id),
        )

    @app.post(
        "/internal/v1/electronic-approval/documents/{document_id}:preview-cancellation",
        operation_id="HR.LEAVE_CANCELLATION.PREVIEW",
        response_model=None,
    )
    def preview(
        document_id: UUID,
        payload: HrCancellationPreviewCommand,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return call(
            request,
            authorization,
            tenant_id,
            subject_id,
            "preview",
            document_id=str(document_id),
            payload=payload,
        )

    @app.get(
        "/internal/v1/hr/leave-cancellations/{document_id}",
        operation_id="HR.LEAVE_CANCELLATION.GET",
        response_model=HrCancellationEffectStatus,
    )
    def status(
        document_id: UUID,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return call(
            request,
            authorization,
            tenant_id,
            subject_id,
            "status",
            document_id=str(document_id),
        )

    @app.get(
        "/internal/v1/hr/leave-cancellations/{document_id}/effect-status",
        operation_id="HR.LEAVE_CANCELLATION_EFFECT.GET",
        response_model=HrCancellationEffectStatus,
    )
    def operator_status(
        document_id: UUID,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return call(
            request,
            authorization,
            tenant_id,
            subject_id,
            "status",
            document_id=str(document_id),
            operator=True,
        )

    @app.post(
        "/internal/v1/hr/leave-cancellations/{document_id}:retry-effect",
        operation_id="HR.LEAVE_CANCELLATION.RETRY_EFFECT",
        response_model=HrCancellationRetryResult,
    )
    def retry(
        document_id: UUID,
        payload: HrCancellationRetry,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return call(
            request,
            authorization,
            tenant_id,
            subject_id,
            "retry",
            document_id=str(document_id),
            payload=payload,
            operator=True,
        )
