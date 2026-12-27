from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_SERVICE_SCOPE, admit_service_token_from_request

from .attendance_events import (
    ATTENDANCE_EVENT_INGEST_SCOPE,
    ATTENDANCE_EVENT_READ_SCOPE,
    ATTENDANCE_SOURCE_WRITE_SCOPE,
    AttendanceEventError,
    AttendanceEventService,
)
from .setup_authority import HrSetupError

AUTHORITY_CALLERS = frozenset({"nex-ae-api", "nex-eos"})
READ_CALLERS = frozenset({"nex-ae-api"})


def register_attendance_event_routes(app: FastAPI) -> None:
    @app.post("/internal/v1/attendance-sources", response_model=None)
    def register_source(payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None)):
        return _authority_call(request, authorization, lambda service: service.register_source(payload), "HR.ATTENDANCE_SOURCE.REGISTER", payload)

    @app.post("/internal/v1/attendance-sources/identity-mappings", response_model=None)
    def map_identity(payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None)):
        return _authority_call(request, authorization, lambda service: service.map_identity(payload), "HR.ATTENDANCE_SOURCE.MAP_IDENTITY", payload)

    @app.post("/internal/v1/attendance-events", response_model=None)
    def ingest_event(payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None)):
        admitted = _admit(request, authorization, ATTENDANCE_EVENT_INGEST_SCOPE, "WRITE")
        if isinstance(admitted, JSONResponse):
            return admitted
        service = _service(request)
        if isinstance(service, JSONResponse):
            return service
        try:
            commands = getattr(request.app.state, "hr_authenticated_setup_commands", None)
            if commands is not None and admitted.service_id == "nex-ae-api":
                return JSONResponse(commands.execute(
                    "HR.ATTENDANCE_EVENT.INGEST", tenant_id=request.headers.get("X-NeX-Tenant-Id"),
                    actor_subject_id=request.headers.get("X-NeX-Subject-Id"), payload=payload,
                ), headers={"Cache-Control": "no-store"})
            if admitted.service_id == "nex-ae-api" and not getattr(request.app.state, "hr_component_compatibility_enabled", False):
                return _problem(HrSetupError("HR_SETUP_UNAVAILABLE", "Authenticated setup dependencies are unavailable", 503))
            result = service.ingest(payload, caller_service_id=admitted.service_id)
            return JSONResponse(_jsonable(result), status_code=202 if result["admission_state"] == "QUARANTINED" else 200)
        except (AttendanceEventError, HrSetupError) as exc:
            return _problem(exc)

    @app.get("/internal/v1/attendance-events", response_model=None)
    def list_events(request: Request, tenant_id: str = Query(), employee_ref: str = Query(), start_at: str = Query(), end_at: str = Query(), authorization: str | None = Header(default=None)):
        admitted = _admit(request, authorization, ATTENDANCE_EVENT_READ_SCOPE, "READ")
        if isinstance(admitted, JSONResponse):
            return admitted
        if admitted.service_id not in READ_CALLERS:
            return _problem(AttendanceEventError("ATTENDANCE_CALLER_FORBIDDEN", "caller may not read employee events", 403))
        service = _service(request)
        if isinstance(service, JSONResponse):
            return service
        try:
            return {"items": service.list_employee_events(tenant_id=tenant_id, employee_ref=employee_ref, start_at=start_at, end_at=end_at), "raw_source_identity_included": False}
        except AttendanceEventError as exc:
            return _problem(exc)


def _authority_call(request: Request, authorization: str | None, operation: Callable[[AttendanceEventService], dict[str, Any]], operation_id, payload):
    admitted = _admit(request, authorization, ATTENDANCE_SOURCE_WRITE_SCOPE, "WRITE")
    if isinstance(admitted, JSONResponse):
        return admitted
    if admitted.service_id not in AUTHORITY_CALLERS:
        return _problem(AttendanceEventError("ATTENDANCE_CALLER_FORBIDDEN", "caller may not manage attendance sources", 403))
    service = _service(request)
    if isinstance(service, JSONResponse):
        return service
    try:
        commands = getattr(request.app.state, "hr_authenticated_setup_commands", None)
        if commands is not None:
            return JSONResponse(commands.execute(
                operation_id, tenant_id=request.headers.get("X-NeX-Tenant-Id"),
                actor_subject_id=request.headers.get("X-NeX-Subject-Id"), payload=payload,
            ), headers={"Cache-Control": "no-store"})
        if not getattr(request.app.state, "hr_component_compatibility_enabled", False):
            return _problem(HrSetupError("HR_SETUP_UNAVAILABLE", "Authenticated setup dependencies are unavailable", 503))
        return operation(service)
    except (AttendanceEventError, HrSetupError) as exc:
        return _problem(exc)


def _admit(request: Request, authorization: str | None, scope: str, route_class: str):
    return admit_service_token_from_request(request, authorization, expected_audience="nex-hr", required_scopes=(DEFAULT_SERVICE_SCOPE, scope), route_class=route_class)


def _service(request: Request) -> AttendanceEventService | JSONResponse:
    service = getattr(request.app.state, "hr_attendance_event_service", None)
    if service is None:
        return _problem(AttendanceEventError("ATTENDANCE_EVENT_UNAVAILABLE", "attendance event dependencies are unavailable", 503))
    return service


def _problem(error: AttendanceEventError) -> JSONResponse:
    return JSONResponse({"type": f"urn:nex:hr:error:{error.code.lower()}", "title": error.code, "detail": error.detail, "status": error.status_code}, status_code=error.status_code)


def _jsonable(value: Any) -> Any:
    if hasattr(value, "isoformat"): return value.isoformat()
    if isinstance(value, dict): return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, list): return [_jsonable(item) for item in value]
    return value
