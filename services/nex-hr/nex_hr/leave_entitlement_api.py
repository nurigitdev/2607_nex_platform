from __future__ import annotations

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_SERVICE_SCOPE, admit_service_token_from_request
from nex_runtime.hr_entitlement_contracts import (
    ENTITLEMENT_ACTIONS,
    HrEntitlementCommand,
    HrEntitlementResult,
)

from .approval_effect_api import _problem
from .approval_effects import ApprovalEffectError


def register_leave_entitlement_routes(app: FastAPI):
    for operation in ENTITLEMENT_ACTIONS:
        app.add_api_route(
            "/internal/v1/leave-entitlements:" + operation.lower(),
            _handler(operation),
            methods=["POST"],
            response_model=HrEntitlementResult,
            operation_id="HR.LEAVE_ENTITLEMENT." + operation,
        )


def _handler(operation):
    def invoke(
        payload: HrEntitlementCommand,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id", min_length=1, max_length=128),
        actor_subject_id: str = Header(
            alias="X-NeX-Subject-Id", min_length=1, max_length=128
        ),
        authorization: str | None = Header(default=None),
    ):
        admitted = admit_service_token_from_request(
            request,
            authorization,
            expected_audience="nex-hr",
            required_scopes=(DEFAULT_SERVICE_SCOPE, ENTITLEMENT_ACTIONS[operation]),
            route_class="WRITE",
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        if admitted.service_id != "nex-ae-api":
            return _problem(
                ApprovalEffectError(
                    "HR_ENTITLEMENT_CALLER_DENIED",
                    "Only the AE session facade may issue HR commands",
                    403,
                )
            )
        service = getattr(request.app.state, "hr_leave_entitlement_service", None)
        if service is None:
            return _problem(
                ApprovalEffectError(
                    "HR_ENTITLEMENT_UNAVAILABLE",
                    "Entitlement dependencies are unavailable",
                    503,
                )
            )
        try:
            result = service.execute(
                operation,
                tenant_id=tenant_id,
                actor_subject_id=actor_subject_id,
                payload=payload.model_dump(mode="json"),
            )
        except ApprovalEffectError as exc:
            return _problem(exc)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    invoke.__name__ = "hr_entitlement_" + operation.lower()
    return invoke
