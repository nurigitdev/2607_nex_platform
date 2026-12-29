"""EOS-only owner read; it never accepts a browser or issues a cancellation."""

from fastapi import Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_SERVICE_SCOPE, admit_service_token_from_request
from nex_runtime.hr_leave_basis_contracts import (
    LEAVE_BASIS_OPERATION,
    LEAVE_BASIS_PATH,
    LEAVE_BASIS_SCOPE,
    HrLeaveBasisQuery,
    HrLeaveBasisResult,
)

from .approval_effect_api import _problem as _effect_problem
from .approval_effects import ApprovalEffectError


def register_leave_cancellation_basis_routes(app):
    @app.post(
        LEAVE_BASIS_PATH,
        operation_id=LEAVE_BASIS_OPERATION,
        response_model=HrLeaveBasisResult,
    )
    def resolve_basis(
        payload: HrLeaveBasisQuery,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        admitted = admit_service_token_from_request(
            request,
            authorization,
            expected_audience="nex-hr",
            required_scopes=(DEFAULT_SERVICE_SCOPE, LEAVE_BASIS_SCOPE),
            route_class="READ",
        )
        if isinstance(admitted, JSONResponse):
            admitted.headers["Cache-Control"] = "no-store"
            return admitted
        if admitted.service_id != "nex-eos" or admitted.token_kind != "SIGNED":
            return _problem(
                ApprovalEffectError(
                    "HR_LEAVE_BASIS_CALLER_DENIED",
                    "Only EOS may resolve original leave facts",
                    403,
                )
            )
        source = getattr(app.state, "hr_leave_cancellation_basis_source", None)
        if source is None:
            return _problem(
                ApprovalEffectError(
                    "HR_LEAVE_BASIS_UNAVAILABLE",
                    "Original leave source is unavailable",
                    503,
                )
            )
        try:
            result = source.resolve(payload)
        except ApprovalEffectError as exc:
            return _problem(exc)
        return JSONResponse(
            result.model_dump(mode="json"), headers={"Cache-Control": "no-store"}
        )


def register_leave_cancellation_inspection_routes(app):
    from nex_runtime.hr_effect_contracts import HrEffectDelivery
    from nex_runtime.hr_leave_cancellation_entry_contracts import (
        HR_CANCELLATION_INSPECT_PATH,
        HR_CANCELLATION_INSPECT_SCOPE,
        HrCancellationEffectInspection,
    )

    from .owner_authority_client import HrOwnerAuthorityError

    @app.post(HR_CANCELLATION_INSPECT_PATH, operation_id="HR.LEAVE_CANCELLATION_EFFECT.INSPECT", response_model=HrCancellationEffectInspection)
    def inspect_effect(payload: HrEffectDelivery, request: Request, authorization: str | None = Header(default=None)):
        admitted = admit_service_token_from_request(request, authorization, expected_audience="nex-hr",
            required_scopes=(DEFAULT_SERVICE_SCOPE, HR_CANCELLATION_INSPECT_SCOPE), route_class="READ")
        if isinstance(admitted, JSONResponse):
            admitted.headers["Cache-Control"] = "no-store"
            return admitted
        if admitted.service_id != "nex-eos" or admitted.token_kind != "SIGNED":
            return _problem(ApprovalEffectError("HR_CANCELLATION_INSPECTION_CALLER_DENIED", "Only signed EOS owner reads are admitted", 403))
        source = getattr(app.state, "hr_leave_cancellation_inspection_source", None)
        if source is None:
            return _problem(ApprovalEffectError("HR_CANCELLATION_INSPECTION_UNAVAILABLE", "HR inspection is unavailable", 503))
        try:
            result = source.inspect(payload)
        except ApprovalEffectError as exc:
            return _problem(exc)
        except HrOwnerAuthorityError as exc:
            return _problem(ApprovalEffectError(exc.code, "EOS source denied or unavailable", exc.status_code))
        except (ValueError, TypeError, KeyError):
            return _problem(ApprovalEffectError("HR_CANCELLATION_INSPECTION_INVALID", "Invalid cancellation source", 409))
        return JSONResponse(result.model_dump(mode="json"), headers={"Cache-Control": "no-store"})


def _problem(error):
    response = _effect_problem(error)
    response.headers["Cache-Control"] = "no-store"
    return response
