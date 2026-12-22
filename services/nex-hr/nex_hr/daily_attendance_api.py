from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_SERVICE_SCOPE, admit_service_token_from_request

from .daily_attendance import (
    DAY_READ_SCOPE,
    DAY_RECONCILE_SCOPE,
    DailyAttendanceError,
    DailyAttendanceService,
)


def register_daily_attendance_routes(app: FastAPI) -> None:
    @app.post("/internal/v1/attendance-days:reconcile", response_model=None)
    def reconcile(payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None)):
        admitted = _admit(request, authorization, DAY_RECONCILE_SCOPE, "WRITE")
        if isinstance(admitted, JSONResponse): return admitted
        if admitted.service_id != "nex-eos": return _problem(DailyAttendanceError("ATTENDANCE_RECONCILE_CALLER_FORBIDDEN", "only EOS may submit workforce-bound reconciliation", 403))
        service = _service(request)
        if isinstance(service, JSONResponse): return service
        try: return service.reconcile(payload)
        except DailyAttendanceError as exc: return _problem(exc)

    @app.get("/internal/v1/attendance-days/current", response_model=None)
    def current(request: Request, tenant_id: str = Query(), company_id: str = Query(), employee_ref: str = Query(), business_date: str = Query(), authorization: str | None = Header(default=None)):
        admitted = _admit(request, authorization, DAY_READ_SCOPE, "READ")
        if isinstance(admitted, JSONResponse): return admitted
        if admitted.service_id not in {"nex-ae-api", "nex-eos"}: return _problem(DailyAttendanceError("ATTENDANCE_DAY_CALLER_FORBIDDEN", "caller may not read attendance day", 403))
        service = _service(request)
        if isinstance(service, JSONResponse): return service
        try: return service.get_current(tenant_id=tenant_id, company_id=company_id, employee_ref=employee_ref, business_date=business_date)
        except DailyAttendanceError as exc: return _problem(exc)


def _admit(request, authorization, scope, route_class):
    return admit_service_token_from_request(request, authorization, expected_audience="nex-hr", required_scopes=(DEFAULT_SERVICE_SCOPE, scope), route_class=route_class)
def _service(request: Request) -> DailyAttendanceService | JSONResponse:
    value = getattr(request.app.state, "hr_daily_attendance_service", None)
    return value if value is not None else _problem(DailyAttendanceError("ATTENDANCE_DAY_UNAVAILABLE", "daily attendance dependencies are unavailable", 503))
def _problem(error: DailyAttendanceError) -> JSONResponse:
    return JSONResponse({"type": f"urn:nex:hr:error:{error.code.lower()}", "title": error.code, "detail": error.detail, "status": error.status_code}, status_code=error.status_code)
