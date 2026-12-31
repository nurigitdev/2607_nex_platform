"""Strict signed payroll owner consumer; browser selectors are not authority."""

import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_USER_SCOPE, request_id_from_headers
from nex_runtime.hr_authority_contracts import HR_PAYROLL_ATTENDANCE_SCOPE
from nex_runtime.hr_payroll_attendance_contracts import HrPayrollAttendanceQuery
from nex_runtime.hr_payroll_attestation import (
    PAYROLL_OWNER_PATH,
    PAYROLL_PUBLIC_PATH,
    HrPayrollAttendanceDelivery,
    PayrollAttestationError,
    load_payroll_key_admission,
    verify_payroll_delivery,
)

from .attendance_facade import AttendanceFacadeError, HttpHrAttendanceClient, _problem
from .route_auth import authorize_ae_facade_route_request


@dataclass
class HttpHrPayrollAttendanceClient:
    client: HttpHrAttendanceClient
    admission: object
    clock: object = lambda: datetime.now(UTC)

    def resolve(self, *, tenant_id, subject_id, request_id, query):
        nonce = secrets.token_urlsafe(24)
        if self.admission is None:
            raise AttendanceFacadeError(
                503,
                "ae.payroll_trust_unavailable",
                "HR-purpose verification trust is unavailable.",
            )
        try:
            value = self.client.project(
                PAYROLL_OWNER_PATH,
                tenant_id=tenant_id,
                subject_id=subject_id,
                request_id=request_id,
                payload=query.model_dump(mode="json"),
                payroll_nonce=nonce,
            )
            return verify_payroll_delivery(
                value,
                self.admission,
                tenant_id=tenant_id,
                actor_subject_id=subject_id,
                query=query,
                nonce=nonce,
                now=self.clock(),
            )
        except PayrollAttestationError as exc:
            raise AttendanceFacadeError(
                503,
                "ae.payroll_delivery_invalid",
                "Signed payroll delivery is invalid or unavailable.",
            ) from exc


def register_hr_payroll_facade(
    app, *, hr_client, oa_session_client=None, session_mode=None, payroll_client=None
):
    app.state.nex_diagnostic_metadata_only_paths = (
        *getattr(app.state, "nex_diagnostic_metadata_only_paths", ()),
        PAYROLL_PUBLIC_PATH,
    )
    client = payroll_client or HttpHrPayrollAttendanceClient(
        hr_client,
        load_payroll_key_admission(
            os.environ, prefix="NEX_AE_HR_PAYROLL_KEY_ADMISSION"
        ),
    )

    @app.get(
        PAYROLL_PUBLIC_PATH,
        response_model=HrPayrollAttendanceDelivery,
        operation_id="AE.HR.PAYROLL_ATTENDANCE.GET",
    )
    def resolve(
        request: Request,
        query: Annotated[HrPayrollAttendanceQuery, Query()],
        authorization: str | None = Header(default=None),
    ):
        auth = authorize_ae_facade_route_request(
            request,
            authorization,
            required_user_scopes=(DEFAULT_USER_SCOPE,),
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        user = auth.browser_context
        try:
            if user is None or HR_PAYROLL_ATTENDANCE_SCOPE not in user.scopes:
                raise AttendanceFacadeError(
                    403,
                    "ae.payroll_authority_denied",
                    "Explicit payroll attendance authority is required.",
                )
            if any(
                len(request.query_params.getlist(k)) != 1 for k in request.query_params
            ):
                raise AttendanceFacadeError(
                    422,
                    "ae.payroll_selector_invalid",
                    "Duplicate selectors are not admitted.",
                )
            result = client.resolve(
                tenant_id=user.tenant_id,
                subject_id=user.user_id,
                request_id=request_id_from_headers(request),
                query=query,
            )
            return JSONResponse(
                result.model_dump(mode="json"), headers={"Cache-Control": "no-store"}
            )
        except AttendanceFacadeError as exc:
            return _problem(request, exc)
