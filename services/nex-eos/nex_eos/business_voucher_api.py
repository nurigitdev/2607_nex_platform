from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
    request_id_from_headers,
)

from .business_voucher_drafts import (
    EosBusinessVoucherDraftError,
    EosBusinessVoucherDraftService,
)
from .organization_resource_cursor import EosOrganizationResourceCursorError
from .organization_scope import EosOrganizationScopeError
from .organization_voucher_owner import (
    EosOrganizationVoucherOwnerError,
    EosOrganizationVoucherOwnerService,
)
from .scoped_approvals import EosScopedApprovalError
from .voucher_commands import EosServiceCaller


def register_business_voucher_routes(app: FastAPI) -> None:
    @app.post(
        "/internal/v2/vouchers:temporal-list",
        response_model=None,
        operation_id="FINANCE.VOUCHER.LIST.TEMPORAL",
    )
    def list_temporal_vouchers(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        if set(payload) - {
            "resource_selector",
            "organization_scope",
            "limit",
            "cursor",
        }:
            return _invalid_temporal_request(request)
        if not isinstance(payload.get("resource_selector"), dict) or not isinstance(
            payload.get("organization_scope"), dict
        ):
            return _invalid_temporal_request(request)
        return _organization_call(
            request,
            authorization,
            lambda service: service.list_vouchers(
                tenant_id=tenant_id,
                subject_id=subject_id,
                resource_selector=payload["resource_selector"],
                organization_selector=payload["organization_scope"],
                limit=payload.get("limit", 50),
                cursor=payload.get("cursor"),
                correlation_id=request_id_from_headers(request),
            ),
        )

    @app.post(
        "/internal/v2/vouchers:temporal-get",
        response_model=None,
        operation_id="FINANCE.VOUCHER.GET.TEMPORAL",
    )
    def get_temporal_voucher(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        if set(payload) - {"resource_selector", "organization_scope", "voucher_no"}:
            return _invalid_temporal_request(request)
        if (
            not isinstance(payload.get("resource_selector"), dict)
            or not isinstance(payload.get("organization_scope"), dict)
            or not isinstance(payload.get("voucher_no"), str)
        ):
            return _invalid_temporal_request(request)
        return _organization_call(
            request,
            authorization,
            lambda service: service.get_voucher(
                tenant_id=tenant_id,
                subject_id=subject_id,
                resource_selector=payload["resource_selector"],
                organization_selector=payload["organization_scope"],
                voucher_no=payload["voucher_no"],
                correlation_id=request_id_from_headers(request),
            ),
        )

    @app.get(
        "/internal/v2/business-voucher-drafts",
        response_model=None,
        operation_id="FINANCE.VOUCHER_PRE_SUBMISSION.LIST",
    )
    def list_drafts(
        request: Request,
        states: Annotated[list[str] | None, Query()] = None,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service, _caller: service.list_owner(
                tenant_id=tenant_id,
                subject_id=subject_id,
                states=states or (),
            ),
        )

    @app.post(
        "/internal/v2/business-voucher-drafts",
        response_model=None,
        operation_id="FINANCE.VOUCHER_PRE_SUBMISSION.CREATE",
    )
    def create_draft(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service, caller: service.create(
                tenant_id=tenant_id,
                subject_id=subject_id,
                payload=payload,
                caller=caller,
            ),
            status_code=201,
            write=True,
        )

    @app.get(
        "/internal/v2/business-voucher-drafts/{candidate_id}",
        response_model=None,
        operation_id="FINANCE.VOUCHER_PRE_SUBMISSION.GET",
    )
    def get_draft(
        candidate_id: str,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service, _caller: service.get_owner(
                tenant_id=tenant_id,
                subject_id=subject_id,
                candidate_id=candidate_id,
            ),
        )

    @app.patch(
        "/internal/v2/business-voucher-drafts/{candidate_id}",
        response_model=None,
        operation_id="FINANCE.VOUCHER_PRE_SUBMISSION.REVISE",
    )
    def revise_draft(
        candidate_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service, _caller: service.revise(
                tenant_id=tenant_id,
                subject_id=subject_id,
                candidate_id=candidate_id,
                payload=payload,
            ),
            write=True,
        )

    @app.post(
        "/internal/v2/business-voucher-drafts/{candidate_id}:validate",
        response_model=None,
        operation_id="FINANCE.VOUCHER_PRE_SUBMISSION.VALIDATE",
    )
    def validate_draft(
        candidate_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service, _caller: service.validate(
                tenant_id=tenant_id,
                subject_id=subject_id,
                candidate_id=candidate_id,
                as_of=_optional_instant(payload.get("as_of")),
            ),
        )

    @app.post(
        "/internal/v2/business-voucher-drafts/{candidate_id}:submit-for-accounting",
        response_model=None,
        operation_id="FINANCE.VOUCHER_PRE_SUBMISSION.SUBMIT_FOR_ACCOUNTING",
    )
    def submit_draft(
        candidate_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service, caller: service.submit(
                tenant_id=tenant_id,
                subject_id=subject_id,
                candidate_id=candidate_id,
                payload=payload,
                caller=caller,
            ),
            write=True,
        )


def _call(
    request: Request,
    authorization: str | None,
    operation: Callable[[EosBusinessVoucherDraftService, EosServiceCaller], Any],
    *,
    status_code: int = 200,
    write: bool = False,
):
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-eos",
        required_scopes=(DEFAULT_SERVICE_SCOPE,),
        route_class="WRITE" if write else "READ",
    )
    if isinstance(admitted, JSONResponse):
        return admitted
    service = getattr(request.app.state, "eos_business_voucher_drafts", None)
    if service is None:
        return problem_response(
            request,
            status_code=503,
            error_code="EOS_BUSINESS_VOUCHER_DRAFT_UNAVAILABLE",
            title="EOS business voucher draft unavailable",
            detail="Business voucher draft dependencies are not configured.",
            retryable=True,
        )
    try:
        result = operation(
            service,
            EosServiceCaller(admitted.subject, admitted.audience, admitted.scopes),
        )
    except (EosBusinessVoucherDraftError, EosScopedApprovalError) as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="EOS business voucher draft request failed",
            detail=exc.detail,
            retryable=exc.retryable,
        )
    return JSONResponse(result, status_code=status_code)


def _organization_call(
    request: Request,
    authorization: str | None,
    operation: Callable[[EosOrganizationVoucherOwnerService], Any],
):
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-eos",
        required_scopes=(DEFAULT_SERVICE_SCOPE,),
        route_class="READ",
    )
    if isinstance(admitted, JSONResponse):
        return admitted
    service = getattr(request.app.state, "eos_organization_voucher_owner", None)
    if not isinstance(service, EosOrganizationVoucherOwnerService):
        return problem_response(
            request,
            status_code=503,
            error_code="EOS_ORGANIZATION_VOUCHER_UNAVAILABLE",
            title="EOS organization Voucher unavailable",
            detail="Organization-scoped Voucher dependencies are not configured.",
            retryable=True,
        )
    try:
        result = operation(service)
    except (
        EosOrganizationVoucherOwnerError,
        EosOrganizationResourceCursorError,
        EosOrganizationScopeError,
    ) as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="EOS organization Voucher request failed",
            detail=exc.detail,
            retryable=getattr(exc, "retryable", False),
        )
    return JSONResponse(
        result,
        status_code=200,
        headers={"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"},
    )


def _invalid_temporal_request(request: Request) -> JSONResponse:
    return problem_response(
        request,
        status_code=400,
        error_code="ORGANIZATION_VOUCHER_REQUEST_INVALID",
        title="Organization Voucher request invalid",
        detail="Organization Voucher request shape is invalid",
        retryable=False,
    )


def _optional_instant(value: object) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise EosBusinessVoucherDraftError(
            "EOS_BUSINESS_VOUCHER_DRAFT_INVALID",
            "as_of must be an ISO timestamp.",
            status_code=422,
        ) from exc
    if parsed.tzinfo is None:
        raise EosBusinessVoucherDraftError(
            "EOS_BUSINESS_VOUCHER_DRAFT_INVALID",
            "as_of must include a timezone.",
            status_code=422,
        )
    return parsed.astimezone(UTC)


__all__ = ["register_business_voucher_routes"]
