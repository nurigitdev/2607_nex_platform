from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_SERVICE_SCOPE, admit_service_token_from_request

from .monthly_attendance import (
    CAPACITY_READ_SCOPE,
    PERIOD_CLOSE_SCOPE,
    PERIOD_PREVIEW_SCOPE,
    PERIOD_REOPEN_SCOPE,
    MonthlyAttendanceError,
)

READ_CALLERS = frozenset({"nex-ae-api", "nex-eos"})
WRITE_CALLERS = frozenset({"nex-ae-api"})


def register_monthly_attendance_routes(app: FastAPI) -> None:
    @app.post("/internal/v1/attendance-periods:preview-close", response_model=None)
    def preview_close(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization, PERIOD_PREVIEW_SCOPE, "READ")
        if isinstance(admitted, JSONResponse):
            return admitted
        if admitted.service_id not in READ_CALLERS:
            return _problem(
                MonthlyAttendanceError(
                    "ATTENDANCE_PERIOD_CALLER_FORBIDDEN",
                    "caller may not preview attendance close",
                    403,
                )
            )
        return _invoke(request, "preview", payload)

    @app.post("/internal/v1/attendance-periods:close", response_model=None)
    def close_period(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization, PERIOD_CLOSE_SCOPE, "WRITE")
        if isinstance(admitted, JSONResponse):
            return admitted
        if admitted.service_id not in WRITE_CALLERS:
            return _problem(
                MonthlyAttendanceError(
                    "ATTENDANCE_PERIOD_CALLER_FORBIDDEN",
                    "caller may not close attendance period",
                    403,
                )
            )
        return _invoke(request, "close", payload)

    @app.post("/internal/v1/attendance-periods:reopen", response_model=None)
    def reopen_period(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization, PERIOD_REOPEN_SCOPE, "WRITE")
        if isinstance(admitted, JSONResponse):
            return admitted
        if admitted.service_id not in WRITE_CALLERS:
            return _problem(
                MonthlyAttendanceError(
                    "ATTENDANCE_PERIOD_CALLER_FORBIDDEN",
                    "caller may not reopen attendance period",
                    403,
                )
            )
        return _invoke(request, "reopen", payload)

    @app.post("/internal/v1/attendance-capacity:resolve", response_model=None)
    def resolve_capacity(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        admitted = _admit(request, authorization, CAPACITY_READ_SCOPE, "READ")
        if isinstance(admitted, JSONResponse):
            return admitted
        if admitted.service_id not in READ_CALLERS:
            return _problem(
                MonthlyAttendanceError(
                    "ATTENDANCE_CAPACITY_CALLER_FORBIDDEN",
                    "caller may not resolve attendance capacity",
                    403,
                )
            )
        return _invoke(request, "get_capacity", payload)


def _invoke(request: Request, method: str, payload: dict[str, Any]):
    commands = getattr(request.app.state, "hr_authenticated_attendance_commands", None)
    if commands is not None:
        try:
            result = commands.month(
                method, tenant_id=request.headers.get("X-NeX-Tenant-Id"),
                actor_subject_id=request.headers.get("X-NeX-Subject-Id"), payload=payload,
            )
            return JSONResponse(jsonable_encoder(result), headers={"Cache-Control": "no-store"})
        except MonthlyAttendanceError as exc:
            return _problem(exc)
    if not getattr(request.app.state, "hr_component_compatibility_enabled", False):
        return _problem(MonthlyAttendanceError("ATTENDANCE_PERIOD_UNAVAILABLE", "Authenticated owner dependencies are unavailable", 503))
    service = getattr(request.app.state, "hr_monthly_attendance_service", None)
    if service is None:
        return _problem(
            MonthlyAttendanceError(
                "ATTENDANCE_PERIOD_UNAVAILABLE",
                "monthly attendance dependencies are unavailable",
                503,
            )
        )
    try:
        return getattr(service, method)(payload)
    except MonthlyAttendanceError as exc:
        return _problem(exc)


def _admit(request, authorization, scope, route_class):
    return admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-hr",
        required_scopes=(DEFAULT_SERVICE_SCOPE, scope),
        route_class=route_class,
    )


def _problem(error: MonthlyAttendanceError) -> JSONResponse:
    return JSONResponse(
        {
            "type": f"urn:nex:hr:error:{error.code.lower()}",
            "title": error.code,
            "detail": error.detail,
            "status": error.status_code,
        },
        status_code=error.status_code,
    )
