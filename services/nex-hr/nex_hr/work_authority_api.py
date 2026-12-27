from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_SERVICE_SCOPE, admit_service_token_from_request
from .setup_authority import HrSetupError

from .work_authority import (
    CALENDAR_READ_SCOPE,
    CALENDAR_WRITE_SCOPE,
    SCHEDULE_READ_SCOPE,
    SCHEDULE_WRITE_SCOPE,
    HrWorkAuthorityError,
    WorkAuthorityService,
)

WRITE_CALLERS = frozenset({"nex-ae-api", "nex-eos"})
READ_CALLERS = frozenset({"nex-ae-api", "nex-eos", "nex-wc"})


def register_work_authority_routes(app: FastAPI) -> None:
    @app.post("/internal/v1/work-calendars/releases", response_model=None)
    def release_calendar(payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None)):
        return _call(request, authorization, CALENDAR_WRITE_SCOPE, "WRITE", WRITE_CALLERS, lambda service: service.release_calendar(payload), operation_id="HR.WORK_CALENDAR.RELEASE", payload=payload)

    @app.get("/internal/v1/work-calendars/effective", response_model=None)
    def get_calendar(request: Request, tenant_id: str = Query(), company_id: str = Query(), on_date: str = Query(), authorization: str | None = Header(default=None)):
        return _call(request, authorization, CALENDAR_READ_SCOPE, "READ", READ_CALLERS, lambda service: service.get_calendar(tenant_id=tenant_id, company_id=company_id, on_date=on_date))

    @app.post("/internal/v1/work-schedules/policies", response_model=None)
    def release_policy(payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None)):
        return _call(request, authorization, SCHEDULE_WRITE_SCOPE, "WRITE", WRITE_CALLERS, lambda service: service.release_policy(payload), operation_id="HR.WORK_SCHEDULE.RELEASE", payload=payload)

    @app.post("/internal/v1/work-schedules/assignments", response_model=None)
    def assign_schedule(payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None)):
        return _call(request, authorization, SCHEDULE_WRITE_SCOPE, "WRITE", WRITE_CALLERS, lambda service: service.assign_schedule(payload), operation_id="HR.WORK_SCHEDULE.ASSIGN", payload=payload)

    @app.get("/internal/v1/work-schedules/effective", response_model=None)
    def get_schedule(request: Request, tenant_id: str = Query(), company_id: str = Query(), employee_ref: str = Query(), on_date: str = Query(), authorization: str | None = Header(default=None)):
        return _call(request, authorization, SCHEDULE_READ_SCOPE, "READ", READ_CALLERS, lambda service: service.get_schedule(tenant_id=tenant_id, company_id=company_id, employee_ref=employee_ref, on_date=on_date))


def _call(
    request: Request,
    authorization: str | None,
    scope: str,
    route_class: str,
    callers: frozenset[str],
    operation: Callable[[WorkAuthorityService], dict[str, Any]],
    *, operation_id=None, payload=None,
):
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-hr",
        required_scopes=(DEFAULT_SERVICE_SCOPE, scope),
        route_class=route_class,
    )
    if isinstance(admitted, JSONResponse):
        return admitted
    if admitted.service_id not in callers:
        return _problem("HR_CALLER_FORBIDDEN", "caller is outside the admitted HR boundary", 403)
    service: WorkAuthorityService | None = getattr(request.app.state, "hr_work_authority_service", None)
    if service is None:
        return _problem("HR_WORK_AUTHORITY_UNAVAILABLE", "work authority dependencies are unavailable", 503)
    try:
        if route_class == "WRITE":
            commands = getattr(request.app.state, "hr_authenticated_setup_commands", None)
            if commands is not None:
                return JSONResponse(commands.execute(
                    operation_id, tenant_id=request.headers.get("X-NeX-Tenant-Id"),
                    actor_subject_id=request.headers.get("X-NeX-Subject-Id"), payload=payload,
                ), headers={"Cache-Control": "no-store"})
            if not getattr(request.app.state, "hr_component_compatibility_enabled", False):
                return _problem("HR_SETUP_UNAVAILABLE", "Authenticated setup dependencies are unavailable", 503)
        return operation(service)
    except (HrWorkAuthorityError, HrSetupError) as exc:
        return _problem(exc.code, exc.detail, exc.status_code)


def _problem(code: str, detail: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        {"type": f"urn:nex:hr:error:{code.lower()}", "title": code, "detail": detail, "status": status_code},
        status_code=status_code,
    )
