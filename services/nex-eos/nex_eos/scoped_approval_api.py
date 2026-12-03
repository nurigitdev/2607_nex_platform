from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)

from .document_signoff import (
    EosDocumentSignoffError,
    SqlAlchemyDocumentSignoffContextRepository,
)
from .scoped_approvals import EosScopedApprovalError, EosScopedApprovalService
from .voucher_commands import EosServiceCaller


def register_scoped_approval_routes(app: FastAPI) -> None:
    @app.get(
        "/internal/v2/finance/document-signoff-cases/{case_id}/review-display",
        response_model=None,
        operation_id="FINANCE.DOCUMENT_SIGNOFF.REVIEW_DISPLAY",
    )
    def get_document_signoff_review_display(
        case_id: str,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = admit_service_token_from_request(
            request,
            authorization,
            expected_audience="nex-eos",
            required_scopes=(DEFAULT_SERVICE_SCOPE,),
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        repository: SqlAlchemyDocumentSignoffContextRepository | None = getattr(
            request.app.state, "eos_document_signoff_contexts", None
        )
        if repository is None:
            return problem_response(
                request,
                status_code=503,
                error_code="EOS_DOCUMENT_SIGNOFF_DISPLAY_UNAVAILABLE",
                title="EOS document signoff display unavailable",
                detail="Document signoff display persistence is not configured.",
                retryable=True,
            )
        try:
            return repository.get_review_display(
                tenant_id=tenant_id,
                case_id=case_id,
            )
        except EosDocumentSignoffError as exc:
            return problem_response(
                request,
                status_code=exc.status_code,
                error_code=exc.error_code,
                title="EOS document signoff display request failed",
                detail=exc.detail,
                retryable=exc.retryable,
            )

    @app.post(
        "/internal/v2/finance/accounting-approval-cases",
        response_model=None,
        operation_id="FINANCE.ACCOUNTING_APPROVAL.REQUEST",
    )
    def request_accounting_approval(
        payload: dict[str, Any],
        request: Request,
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
            return admitted
        service: EosScopedApprovalService | None = getattr(
            request.app.state, "eos_scoped_approval_service", None
        )
        if service is None:
            return problem_response(
                request,
                status_code=503,
                error_code="EOS_SCOPED_APPROVAL_SERVICE_UNAVAILABLE",
                title="EOS scoped approval service unavailable",
                detail=(
                    "Scoped approval persistence, OA authorization, or WC "
                    "publication is not configured."
                ),
                retryable=True,
                type_uri=(
                    "https://nex-platform.local/problems/"
                    "eos-scoped-approval-service-unavailable"
                ),
            )
        try:
            result = service.request_case(
                payload,
                caller=EosServiceCaller(
                    admitted.subject, admitted.audience, admitted.scopes
                ),
            )
        except EosScopedApprovalError as exc:
            return problem_response(
                request,
                status_code=exc.status_code,
                error_code=exc.error_code,
                title="EOS scoped approval request failed",
                detail=exc.detail,
                retryable=exc.retryable,
                type_uri=(
                    "https://nex-platform.local/problems/"
                    "eos-scoped-approval-request-failed"
                ),
            )
        return JSONResponse(result, status_code=201 if result["created"] else 200)
