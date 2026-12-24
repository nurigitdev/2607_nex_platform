from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.encoders import jsonable_encoder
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
    def reconcile(payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None), tenant_id: str | None = Header(default=None, alias="X-NeX-Tenant-Id"), actor_subject_id: str | None = Header(default=None, alias="X-NeX-Subject-Id")):
        admitted = _admit(request, authorization, DAY_RECONCILE_SCOPE, "WRITE")
        if isinstance(admitted, JSONResponse): return admitted
        if admitted.service_id != "nex-eos": return _problem(DailyAttendanceError("ATTENDANCE_RECONCILE_CALLER_FORBIDDEN", "only EOS may submit workforce-bound reconciliation", 403))
        try: return _invoke(request, "reconcile", payload, tenant_id, actor_subject_id)
        except DailyAttendanceError as exc: return _problem(exc)

    @app.get("/internal/v1/attendance-days/current", response_model=None)
    def current(request: Request, tenant_id: str = Query(), company_id: str = Query(), employee_ref: str = Query(), business_date: str = Query(), authorization: str | None = Header(default=None), context_tenant: str | None = Header(default=None, alias="X-NeX-Tenant-Id"), actor_subject_id: str | None = Header(default=None, alias="X-NeX-Subject-Id"), scope_kind: str = Query(default="SELF")):
        admitted = _admit(request, authorization, DAY_READ_SCOPE, "READ")
        if isinstance(admitted, JSONResponse): return admitted
        if admitted.service_id not in {"nex-ae-api", "nex-eos"}: return _problem(DailyAttendanceError("ATTENDANCE_DAY_CALLER_FORBIDDEN", "caller may not read attendance day", 403))
        try: return _invoke(request, "get_current", dict(tenant_id=tenant_id, company_id=company_id, employee_ref=employee_ref, business_date=business_date, scope_kind=scope_kind), context_tenant, actor_subject_id)
        except DailyAttendanceError as exc: return _problem(exc)


def _admit(request, authorization, scope, route_class):
    return admit_service_token_from_request(request, authorization, expected_audience="nex-hr", required_scopes=(DEFAULT_SERVICE_SCOPE, scope), route_class=route_class)
def _invoke(request, method, payload, tenant, actor):
    commands = getattr(request.app.state, "hr_authenticated_attendance_commands", None)
    if commands is not None:
        result = commands.day(method, tenant_id=tenant, actor_subject_id=actor, payload=payload)
        return JSONResponse(jsonable_encoder(result), headers={"Cache-Control": "no-store"})
    if not getattr(request.app.state, "hr_component_compatibility_enabled", False):
        return _problem(DailyAttendanceError("ATTENDANCE_DAY_UNAVAILABLE", "Authenticated owner dependencies are unavailable", 503))
    service = _service(request)
    if isinstance(service, JSONResponse): return service
    if method == "reconcile": return service.reconcile(payload)
    return service.get_current(**{k: v for k, v in payload.items() if k != "scope_kind"})
def _service(request: Request) -> DailyAttendanceService | JSONResponse:
    value = getattr(request.app.state, "hr_daily_attendance_service", None)
    return value if value is not None else _problem(DailyAttendanceError("ATTENDANCE_DAY_UNAVAILABLE", "daily attendance dependencies are unavailable", 503))
def _problem(error: DailyAttendanceError) -> JSONResponse:
    return JSONResponse({"type": f"urn:nex:hr:error:{error.code.lower()}", "title": error.code, "detail": error.detail, "status": error.status_code}, status_code=error.status_code)
