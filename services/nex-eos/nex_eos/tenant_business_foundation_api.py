from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import problem_response

from .organization_api import _admit_admin
from .tenant_business_foundation import (
    TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE,
    TENANT_BUSINESS_FOUNDATION_READ_SCOPE,
    EosTenantBusinessFoundationCoordinator,
    TenantBusinessFoundationError,
)

_FEDERATED_CONTEXT_HEADER = "X-NEX-Federated-Operator-Context"


def register_tenant_business_foundation_routes(app: FastAPI) -> None:
    @app.post(
        "/internal/v1/admin/tenants/{tenant_id}/business-foundations",
        response_model=None,
        operation_id="TENANT.BUSINESS_FOUNDATION.PROVISION",
    )
    def provision_tenant_business_foundation(
        tenant_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        admitted = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE,
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        coordinator = _coordinator(request)
        if isinstance(coordinator, JSONResponse):
            return coordinator
        try:
            result = coordinator.provision(
                tenant_id=tenant_id,
                requester_subject_id=str(admitted["subject_id"]),
                payload=payload,
            )
        except TenantBusinessFoundationError as exc:
            return _problem(request, exc)
        return JSONResponse(result, 200)

    @app.get(
        "/internal/v1/admin/tenants/{tenant_id}/business-foundations/{foundation_id}",
        response_model=None,
        operation_id="TENANT.BUSINESS_FOUNDATION.GET",
    )
    def get_tenant_business_foundation(
        tenant_id: str,
        foundation_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        admitted = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=TENANT_BUSINESS_FOUNDATION_READ_SCOPE,
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        coordinator = _coordinator(request)
        if isinstance(coordinator, JSONResponse):
            return coordinator
        try:
            return coordinator.get(
                tenant_id=tenant_id, foundation_id=foundation_id
            )
        except TenantBusinessFoundationError as exc:
            return _problem(request, exc)


def _coordinator(
    request: Request,
) -> EosTenantBusinessFoundationCoordinator | JSONResponse:
    value = getattr(request.app.state, "eos_tenant_business_foundation", None)
    if isinstance(value, EosTenantBusinessFoundationCoordinator):
        return value
    return problem_response(
        request,
        status_code=503,
        error_code="EOS_FOUNDATION_UNAVAILABLE",
        title="Tenant business foundation unavailable",
        detail="EOS product foundation profile or persistence is not configured.",
        retryable=True,
    )


def _problem(request: Request, exc: TenantBusinessFoundationError) -> JSONResponse:
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="Tenant business foundation operation failed",
        detail=exc.detail,
        retryable=exc.retryable,
    )


__all__ = ["register_tenant_business_foundation_routes"]
