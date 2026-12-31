"""No compatibility path may return an unsigned payroll summary."""

from fastapi import Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_SERVICE_SCOPE, admit_service_token_from_request
from nex_runtime.hr_authority_contracts import HR_PAYROLL_ATTENDANCE_SCOPE
from nex_runtime.hr_payroll_attendance_contracts import HrPayrollAttendanceQuery
from nex_runtime.hr_payroll_attestation import (
    PAYROLL_NONCE_HEADER,
    PAYROLL_OWNER_PATH,
    HrPayrollAttendanceDelivery,
)

from .payroll_attendance import PayrollAttendanceError


def register_payroll_attendance_routes(app):
    app.state.nex_diagnostic_metadata_only_paths = (
        *getattr(app.state, "nex_diagnostic_metadata_only_paths", ()),
        PAYROLL_OWNER_PATH,
    )

    @app.post(
        PAYROLL_OWNER_PATH,
        response_model=HrPayrollAttendanceDelivery,
        operation_id="HR.PAYROLL_ATTENDANCE.GET",
    )
    def resolve(
        payload: HrPayrollAttendanceQuery,
        request: Request,
        authorization: str | None = Header(default=None),
        nonce: str = Header(alias=PAYROLL_NONCE_HEADER),
    ):
        admitted = admit_service_token_from_request(
            request,
            authorization,
            expected_audience="nex-hr",
            required_scopes=(DEFAULT_SERVICE_SCOPE, HR_PAYROLL_ATTENDANCE_SCOPE),
            route_class="READ",
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        try:
            if admitted.service_id != "nex-ae-api":
                raise PayrollAttendanceError(
                    "HR_PAYROLL_CALLER_FORBIDDEN", "Caller is not admitted", 403
                )
            service = getattr(request.app.state, "hr_signed_payroll_service", None)
            if service is None:
                raise PayrollAttendanceError(
                    "HR_PAYROLL_SIGNING_UNAVAILABLE",
                    "Signed payroll dependencies are unavailable",
                    503,
                )
            result = service.resolve(
                tenant_id=request.headers.get("X-NeX-Tenant-Id"),
                actor_subject_id=request.headers.get("X-NeX-Subject-Id"),
                payload=payload.model_dump(mode="json"),
                nonce=nonce,
            )
            return JSONResponse(
                result.model_dump(mode="json"), headers={"Cache-Control": "no-store"}
            )
        except PayrollAttendanceError as exc:
            return JSONResponse(
                {
                    "type": "urn:nex:hr:error:" + exc.code.lower(),
                    "title": exc.code,
                    "detail": exc.detail,
                    "status": exc.status_code,
                },
                status_code=exc.status_code,
                headers={"Cache-Control": "no-store"},
            )
