from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_USER_SCOPE, problem_response, request_id_from_headers
from nex_runtime.hr_entitlement_contracts import (
    ENTITLEMENT_ACTIONS,
    HrEntitlementCommand,
    HrEntitlementResult,
)
from pydantic import ValidationError

from nex_ae_api.oa_session_client import OaUserSessionClient
from nex_ae_api.route_auth import authorize_ae_facade_route_request
from nex_ae_api.service_auth import (
    AeOutboundServiceTokenError,
    resolve_ae_outbound_service_token,
)

DEFAULT_HR_BASE_URL = "http://127.0.0.1:8109"
HR_OPERATOR_SCOPES = frozenset(
    {
        "hr:attendance:review",
        "hr:attendance:team:read",
        "hr:attendance-period:close",
        "hr:attendance-period:preview",
        "hr:attendance-period:reopen",
    }
)


@dataclass(frozen=True)
class AttendanceFacadeError(RuntimeError):
    status_code: int
    error_code: str
    detail: str
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class HttpHrAttendanceClient:
    base_url: str = DEFAULT_HR_BASE_URL
    service_token: str | None = field(default=None, repr=False)
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(default=None, repr=False, compare=False)

    def project(
        self,
        path: str,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        payload: Mapping[str, Any],
        payroll_nonce: str | None = None,
    ) -> dict[str, Any]:
        try:
            token = resolve_ae_outbound_service_token(
                self.service_token, audience="nex-hr"
            )
            with httpx.Client(
                transport=self.transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
            ) as client:
                response = client.post(
                    self.base_url.rstrip("/") + path,
                    json=dict(payload),
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                        "Cache-Control": "no-store, max-age=0",
                        "X-NeX-Tenant-Id": tenant_id,
                        "X-NeX-Subject-Id": subject_id,
                        "X-Request-ID": request_id,
                        "X-Service-ID": "nex-ae-api",
                        **({"X-NeX-Payroll-Nonce": payroll_nonce} if payroll_nonce is not None else {}),
                    },
                )
        except (httpx.HTTPError, AeOutboundServiceTokenError) as exc:
            raise AttendanceFacadeError(
                503,
                "ae.attendance_unavailable",
                "Attendance service is unavailable.",
                True,
            ) from exc
        try:
            body = response.json()
        except ValueError as exc:
            raise AttendanceFacadeError(
                502,
                "ae.attendance_response_invalid",
                "Attendance service returned malformed JSON.",
            ) from exc
        if not isinstance(body, Mapping):
            raise AttendanceFacadeError(
                502,
                "ae.attendance_response_invalid",
                "Attendance service returned an invalid projection.",
            )
        if response.status_code != 200:
            raise AttendanceFacadeError(
                response.status_code,
                str(body.get("title") or "ae.attendance_request_failed"),
                str(body.get("detail") or "Attendance request failed."),
                response.status_code >= 500,
            )
        return dict(body)


def build_default_hr_attendance_client(
    environ: Mapping[str, str] | None = None,
) -> HttpHrAttendanceClient:
    env = os.environ if environ is None else environ
    return HttpHrAttendanceClient(
        base_url=env.get("NEX_HR_BASE_URL", DEFAULT_HR_BASE_URL),
        service_token=env.get("NEX_AE_TO_HR_SERVICE_TOKEN"),
    )


def register_attendance_facade_routes(
    app: FastAPI,
    *,
    hr_client: HttpHrAttendanceClient | None = None,
    oa_session_client: OaUserSessionClient | None = None,
    session_mode: str | None = None,
) -> None:
    client = hr_client or build_default_hr_attendance_client()
    from .hr_payroll_facade import register_hr_payroll_facade
    register_hr_payroll_facade(app, hr_client=client, oa_session_client=oa_session_client, session_mode=session_mode)
    from .attendance_period_facade import register_attendance_period_routes
    register_attendance_period_routes(app, client=client, oa_session_client=oa_session_client, session_mode=session_mode)
    from .hr_setup_facade import register_hr_setup_facade
    register_hr_setup_facade(app, hr_client=client, oa_session_client=oa_session_client, session_mode=session_mode)

    def entitlement_handler(operation):
        def invoke(
            payload: HrEntitlementCommand, request: Request,
            authorization: str | None = Header(default=None),
        ):
            auth = authorize_ae_facade_route_request(
                request, authorization,
                required_user_scopes=(DEFAULT_USER_SCOPE,),
                oa_session_client=oa_session_client, session_mode=session_mode,
            )
            if isinstance(auth, JSONResponse):
                return auth
            context = auth.browser_context
            if context is None:
                return _problem(request, AttendanceFacadeError(
                    403, "ae.entitlement_browser_session_required",
                    "Entitlement commands require an authenticated HR user.",
                ))
            if ENTITLEMENT_ACTIONS[operation] not in context.scopes:
                return _problem(request, AttendanceFacadeError(
                    403, "ae.entitlement_authority_required",
                    "Explicit HR entitlement authority is required.",
                ))
            try:
                result = HrEntitlementResult.model_validate(client.project(
                    "/internal/v1/leave-entitlements:" + operation.lower(),
                    tenant_id=context.tenant_id, subject_id=context.user_id,
                    request_id=request_id_from_headers(request),
                    payload=payload.model_dump(mode="json"),
                ))
                if (
                    result.tenant_id != context.tenant_id
                    or result.command_id != payload.command_id
                    or result.company_id != payload.company_id
                    or result.employee_ref != payload.employee_ref
                    or result.canonical_operation_id != "HR.LEAVE_ENTITLEMENT." + operation
                ):
                    raise ValueError("HR result binding differs")
            except AttendanceFacadeError as exc:
                return _problem(request, exc)
            except (ValueError, ValidationError):
                return _problem(request, AttendanceFacadeError(
                    502, "ae.entitlement_response_invalid",
                    "HR entitlement result was not request-bound.",
                ))
            return JSONResponse(result.model_dump(mode="json"), headers={"Cache-Control": "no-store"})

        invoke.__name__ = "ae_hr_entitlement_" + operation.lower()
        return invoke

    for operation in ENTITLEMENT_ACTIONS:
        app.add_api_route(
            "/api/v1/hr/leave-entitlements:" + operation.lower(),
            entitlement_handler(operation), methods=["POST"],
            operation_id="AE.HR_LEAVE_ENTITLEMENT." + operation, response_model=HrEntitlementResult,
        )

    @app.get("/api/v1/hr/attendance/self", response_model=None)
    def self_overview(
        request: Request,
        company_id: str = Query(),
        period_start: str = Query(),
        period_end: str = Query(),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=25),
        authorization: str | None = Header(default=None),
    ):
        return _with_browser(
            request,
            authorization,
            oa_session_client,
            session_mode,
            client,
            "/internal/v1/attendance-projections/self",
            company_id,
            period_start,
            period_end,
            page,
            page_size,
            owner_only=True,
        )

    @app.get("/api/v1/hr/attendance/review", response_model=None)
    def review_queue(
        request: Request,
        company_id: str = Query(),
        period_start: str = Query(),
        period_end: str = Query(),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=25),
        scope_kind: str | None = Query(default=None),
        employee_ref: str | None = Query(default=None),
        authorization: str | None = Header(default=None),
    ):
        return _with_browser(
            request,
            authorization,
            oa_session_client,
            session_mode,
            client,
            "/internal/v1/attendance-projections/review",
            company_id,
            period_start,
            period_end,
            page,
            page_size,
            operator_only=True,
            scope_kind=scope_kind,
            employee_ref=employee_ref,
        )

    @app.get("/api/v1/hr/attendance/period-closes", response_model=None)
    def close_history(
        request: Request,
        company_id: str = Query(),
        period_start: str = Query(),
        period_end: str = Query(),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=25),
        authorization: str | None = Header(default=None),
    ):
        return _with_browser(
            request,
            authorization,
            oa_session_client,
            session_mode,
            client,
            "/internal/v1/attendance-projections/period-closes",
            company_id,
            period_start,
            period_end,
            page,
            page_size,
            operator_only=True,
        )

    @app.get("/api/v1/hr/attendance/employees", response_model=None, operation_id="AE.ATTENDANCE_EMPLOYEE.LIST")
    def employees(request: Request, company_id: str = Query(), period_start: str = Query(), period_end: str = Query(), scope_kind: str | None = Query(default=None), authorization: str | None = Header(default=None)):
        return _with_browser(request, authorization, oa_session_client, session_mode, client,
            "/internal/v1/attendance-projections/employees", company_id, period_start, period_end, 1, 100,
            operator_only=True, scope_kind=scope_kind)


def _with_browser(
    request,
    authorization,
    oa_session_client,
    session_mode,
    client,
    path,
    company_id,
    period_start,
    period_end,
    page,
    page_size,
    *,
    owner_only=False,
    operator_only=False,
    scope_kind=None,
    employee_ref=None,
):
    auth = authorize_ae_facade_route_request(
        request,
        authorization,
        required_user_scopes=(DEFAULT_USER_SCOPE,),
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )
    if isinstance(auth, JSONResponse):
        return auth
    context = auth.browser_context
    if context is None:
        return _problem(
            request,
            AttendanceFacadeError(
                403,
                "ae.attendance_browser_session_required",
                "Attendance interaction requires an authenticated user.",
            ),
        )
    if operator_only and not HR_OPERATOR_SCOPES.intersection(context.scopes):
        return _problem(
            request,
            AttendanceFacadeError(
                403,
                "ae.attendance_operator_authority_required",
                "Current HR attendance authority is required.",
            ),
        )
    payload: dict[str, Any] = {
        "tenant_id": context.tenant_id,
        "company_id": company_id,
        "page": page,
        "page_size": page_size,
    }
    if period_start is not None:
        payload["period_start"] = period_start
    if period_end is not None:
        payload["period_end"] = period_end
    if owner_only:
        payload["employee_ref"] = context.user_id
    try:
        from .attendance_period_facade import read_authority
        if owner_only:
            if "hr:attendance:self:read" not in context.scopes:
                raise AttendanceFacadeError(403, "ae.attendance_scope_denied", "Self attendance authority is required.")
            payload.update(scope_kind="SELF", action="hr:attendance:self:read")
        else:
            scope, action = read_authority(context, scope_kind, history=path.endswith("period-closes"))
            payload.update(scope_kind=scope, action=action)
            if employee_ref is not None:
                payload["employee_ref"] = employee_ref
        body = client.project(
            path,
            tenant_id=context.tenant_id,
            subject_id=context.user_id,
            request_id=request_id_from_headers(request),
            payload=payload,
        )
    except AttendanceFacadeError as exc:
        return _problem(request, exc)
    return JSONResponse(
        body,
        headers={"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"},
    )


def _problem(request: Request, exc: AttendanceFacadeError) -> JSONResponse:
    response = problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="AE attendance facade failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri="https://nex-platform.local/problems/ae-attendance-facade",
    )
    response.headers.update({"Cache-Control": "no-store", "Pragma": "no-cache"})
    return response


__all__ = (
    "AttendanceFacadeError",
    "HttpHrAttendanceClient",
    "register_attendance_facade_routes",
)
