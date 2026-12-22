from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_SERVICE_SCOPE, admit_service_token_from_request

from .attendance_projection import (
    ATTENDANCE_PROJECTION_READ_SCOPE,
    AttendanceProjectionError,
)


def register_attendance_projection_routes(app: FastAPI) -> None:
    routes = (
        ("/internal/v1/attendance-projections/self", "self_overview"),
        ("/internal/v1/attendance-projections/review", "review_queue"),
        ("/internal/v1/attendance-projections/period-closes", "close_history"),
    )
    for path, method in routes:
        app.add_api_route(
            path,
            _handler(method),
            methods=["POST"],
            response_model=None,
            operation_id="HR." + method.upper(),
        )


def _handler(method: str):
    def invoke(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        admitted = admit_service_token_from_request(
            request,
            authorization,
            expected_audience="nex-hr",
            required_scopes=(DEFAULT_SERVICE_SCOPE, ATTENDANCE_PROJECTION_READ_SCOPE),
            route_class="READ",
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        if admitted.service_id != "nex-ae-api":
            return _problem(
                AttendanceProjectionError(
                    "ATTENDANCE_PROJECTION_CALLER_FORBIDDEN",
                    "only the AE facade may read browser attendance projections",
                    403,
                )
            )
        service = getattr(request.app.state, "hr_attendance_projection_service", None)
        if service is None:
            return _problem(
                AttendanceProjectionError(
                    "ATTENDANCE_PROJECTION_UNAVAILABLE",
                    "attendance projection dependencies are unavailable",
                    503,
                )
            )
        try:
            return getattr(service, method)(payload)
        except AttendanceProjectionError as exc:
            return _problem(exc)

    invoke.__name__ = "attendance_projection_" + method
    return invoke


def _problem(error: AttendanceProjectionError) -> JSONResponse:
    return JSONResponse(
        {
            "type": f"urn:nex:hr:error:{error.code.lower()}",
            "title": error.code,
            "detail": error.detail,
            "status": error.status_code,
        },
        status_code=error.status_code,
    )
