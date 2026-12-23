from __future__ import annotations

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)
from nex_runtime.hr_authority_contracts import (
    HR_WORKFORCE_SERVICE_SCOPE,
    HrRosterAuthority,
    HrRosterQuery,
    HrWorkforceQuery,
)

from .hr_workforce_authority import HrWorkforceAuthorityError


def register_hr_workforce_routes(app: FastAPI) -> None:
    for path, model, method, operation in (
        (
            "/internal/v1/hr/workforce:resolve",
            HrWorkforceQuery,
            "resolve_workforce",
            "ORGANIZATION.WORKFORCE.RESOLVE",
        ),
        (
            "/internal/v1/hr/attendance-roster:resolve",
            HrRosterQuery,
            "resolve_roster",
            "ORGANIZATION.ATTENDANCE_ROSTER.RESOLVE",
        ),
    ):
        handler = _handler(method)
        handler.__annotations__["payload"] = model
        app.add_api_route(
            path,
            handler,
            methods=["POST"],
            response_model=HrRosterAuthority,
            operation_id=operation,
        )


def _handler(method):
    def invoke(
        payload,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id", min_length=1, max_length=128),
        subject_id: str = Header(
            alias="X-NeX-Subject-Id", min_length=1, max_length=128
        ),
        authorization: str | None = Header(default=None),
    ):
        admitted = admit_service_token_from_request(
            request,
            authorization,
            expected_audience="nex-eos",
            required_scopes=(DEFAULT_SERVICE_SCOPE, HR_WORKFORCE_SERVICE_SCOPE),
            route_class="READ",
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        if admitted.service_id != "nex-hr":
            return _problem(
                request,
                HrWorkforceAuthorityError(
                    "HR_WORKFORCE_CALLER_DENIED",
                    "Only NeX-HR may resolve workforce authority",
                    403,
                ),
            )
        service = getattr(request.app.state, "eos_hr_workforce_authority", None)
        if service is None:
            return _problem(
                request,
                HrWorkforceAuthorityError(
                    "HR_WORKFORCE_UNAVAILABLE",
                    "Workforce authority dependencies are unavailable",
                    503,
                ),
            )
        try:
            result = getattr(service, method)(
                tenant_id=tenant_id, actor_subject_id=subject_id, query=payload
            )
        except HrWorkforceAuthorityError as exc:
            return _problem(request, exc)
        return JSONResponse(
            result,
            headers={"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"},
        )

    invoke.__name__ = "hr_" + method
    return invoke


def _problem(request, error):
    response = problem_response(
        request,
        status_code=error.status_code,
        error_code=error.code,
        title="HR workforce authority failed",
        detail=error.detail,
        retryable=error.status_code >= 500,
        type_uri="urn:nex:eos:hr-workforce-authority",
    )
    response.headers["Cache-Control"] = "no-store"
    return response
