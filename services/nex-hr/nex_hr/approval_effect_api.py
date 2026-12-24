from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_SERVICE_SCOPE, admit_service_token_from_request

from .approval_effects import (
    APPROVAL_EFFECT_WRITE_SCOPE,
    LEAVE_BALANCE_READ_SCOPE,
    ApprovalEffectError,
    ApprovalEffectService,
)

WRITE_CALLERS = frozenset({"nex-eos", "nex-wc"})
READ_CALLERS = frozenset({"nex-ae-api", "nex-eos"})


def register_approval_effect_routes(app: FastAPI) -> None:
    @app.post("/internal/v1/approval-effects", response_model=None)
    def apply_effect(payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None)):
        admitted = _admit(request, authorization, APPROVAL_EFFECT_WRITE_SCOPE, "WRITE")
        if isinstance(admitted, JSONResponse): return admitted
        if not getattr(request.app.state,"hr_component_compatibility_enabled",False):
            if admitted.service_id != "nex-eos": return _problem(ApprovalEffectError("APPROVAL_EFFECT_CALLER_FORBIDDEN","Only EOS may deliver terminal effects",403))
            service=getattr(request.app.state,"hr_verified_approval_effect_service",None)
            if service is None: return _problem(ApprovalEffectError("APPROVAL_EFFECT_UNAVAILABLE","Verified effect dependencies are unavailable",503))
            try: return service.apply(payload)
            except ApprovalEffectError as exc: return _problem(exc)
            except ValueError: return _problem(ApprovalEffectError("APPROVAL_EFFECT_INVALID","Effect command is invalid",422))
        if admitted.service_id not in WRITE_CALLERS: return _problem(ApprovalEffectError("APPROVAL_EFFECT_CALLER_FORBIDDEN", "caller may not materialize approval effects", 403))
        service = _service(request)
        if isinstance(service, JSONResponse): return service
        try: return service.apply(payload)
        except ApprovalEffectError as exc: return _problem(exc)

    @app.get("/internal/v1/leave-balances", response_model=None)
    def get_balance(request: Request, tenant_id: str = Query(), company_id: str = Query(), employee_ref: str = Query(), leave_class: str = Query(), authorization: str | None = Header(default=None)):
        admitted = _admit(request, authorization, LEAVE_BALANCE_READ_SCOPE, "READ")
        if isinstance(admitted, JSONResponse): return admitted
        if admitted.service_id not in READ_CALLERS: return _problem(ApprovalEffectError("LEAVE_BALANCE_CALLER_FORBIDDEN", "caller may not read leave balance", 403))
        service = _service(request) if getattr(request.app.state,"hr_component_compatibility_enabled",False) else getattr(request.app.state,"hr_leave_entitlement_service",None)
        if service is None: return _problem(ApprovalEffectError("HR_ENTITLEMENT_UNAVAILABLE","Verified leave balance dependencies are unavailable",503))
        if isinstance(service, JSONResponse): return service
        method = service.get_leave_balance if getattr(request.app.state,"hr_component_compatibility_enabled",False) else service.get_balance
        try: return method(tenant_id=tenant_id, company_id=company_id, employee_ref=employee_ref, leave_class=leave_class)
        except ApprovalEffectError as exc: return _problem(exc)


def _admit(request, authorization, scope, route_class):
    return admit_service_token_from_request(request, authorization, expected_audience="nex-hr", required_scopes=(DEFAULT_SERVICE_SCOPE, scope), route_class=route_class)


def _service(request: Request) -> ApprovalEffectService | JSONResponse:
    service = getattr(request.app.state, "hr_approval_effect_service", None)
    return service if service is not None else _problem(ApprovalEffectError("APPROVAL_EFFECT_UNAVAILABLE", "approval effect dependencies are unavailable", 503))


def _problem(error: ApprovalEffectError) -> JSONResponse:
    return JSONResponse({"type": f"urn:nex:hr:error:{error.code.lower()}", "title": error.code, "detail": error.detail, "status": error.status_code}, status_code=error.status_code)
