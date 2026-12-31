"""Browser review commands converge on HR's existing confirmed period engine."""

import re
from uuid import UUID

from fastapi import Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_USER_SCOPE, request_id_from_headers
from nex_runtime.hr_attendance_commands import (
    AttendanceCloseCommand,
    AttendancePeriodSelector,
    AttendanceReopenCommand,
)
from nex_runtime.hr_authority_contracts import HrAttendanceContextQuery

from .attendance_facade import AttendanceFacadeError, _problem
from .route_auth import authorize_ae_facade_route_request

PERIOD_ACTIONS = {
    "preview-close": "hr:attendance-period:preview",
    "close": "hr:attendance-period:close",
    "reopen": "hr:attendance-period:reopen",
}
TOTALS = (
    "scheduled_regular_minutes",
    "recognized_regular_work_minutes",
    "project_claimable_minutes",
    "paid_non_project_minutes",
    "paid_leave_minutes",
    "unpaid_absence_minutes",
    "approved_overtime_minutes",
    "unresolved_minutes",
)


def period_projection(body, operation):
    def count(value):
        if type(value) is not int or value < 0:
            raise ValueError("Invalid count")
        return value

    keys = (
        "tenant_id",
        "company_id",
        "period_start",
        "period_end",
        "employee_count",
        "unresolved_count",
    )
    count(body["employee_count"])
    count(body["unresolved_count"])
    if operation != "preview-close":
        UUID(body["close_id"])
        if (
            count(body["revision"]) < 1
            or body["close_state"] != ("CLOSED" if operation == "close" else "REOPENED")
            or type(body["replayed"]) is not bool
        ):
            raise ValueError("Invalid decision")
        return {
            key: body[key]
            for key in (
                *keys,
                "close_id",
                "revision",
                "close_state",
                "recorded_at",
                "replayed",
            )
        }
    if (
        not isinstance(body["preview_hash"], str)
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", body["preview_hash"])
        or type(body["ready_to_close"]) is not bool
    ):
        raise ValueError("Invalid preview")
    rows = body["employee_snapshots"]
    if (
        not isinstance(rows, list)
        or len(rows) != body["employee_count"]
        or not 0 < len(rows) <= 500
    ):
        raise ValueError("Invalid employee set")
    totals = {key: count(body["totals"][key]) for key in TOTALS}
    items = []
    for row in rows:
        if row["completeness_state"] not in {"COMPLETE", "UNRESOLVED"} or not all(
            isinstance(row[key], str) and row[key]
            for key in ("employee_ref", "employee_id", "display_name")
        ):
            raise ValueError("Invalid employee projection")
        items.append(
            {
                key: row[key]
                for key in (
                    "employee_ref",
                    "employee_id",
                    "display_name",
                    "completeness_state",
                )
            }
            | {key: count(row[key]) for key in TOTALS}
        )
    if (
        len({row["employee_ref"] for row in items}) != len(items)
        or body["unresolved_count"]
        != sum(row["completeness_state"] != "COMPLETE" for row in items)
        or body["ready_to_close"] != (body["unresolved_count"] == 0)
        or any(totals[key] != sum(row[key] for row in items) for key in TOTALS)
    ):
        raise ValueError("Inconsistent preview")
    return {key: body[key] for key in (*keys, "preview_hash", "ready_to_close")} | {
        "totals": totals,
        "employee_snapshots": items,
    }


def read_authority(context, scope_kind=None, *, history=False):
    if history:
        for action in ("hr:attendance:review", *PERIOD_ACTIONS.values()):
            if action in context.scopes:
                return "COMPANY", action
    else:
        scope = scope_kind or (
            "COMPANY" if "hr:attendance:review" in context.scopes else "TEAM"
        )
        action = {
            "TEAM": "hr:attendance:team:read",
            "COMPANY": "hr:attendance:review",
        }.get(scope)
        if action in context.scopes:
            return scope, action
    raise AttendanceFacadeError(
        403,
        "ae.attendance_scope_denied",
        "Current attendance scope does not permit this view.",
    )


def register_attendance_period_routes(app, *, client, oa_session_client, session_mode):
    def authorize(request, authorization):
        auth = authorize_ae_facade_route_request(
            request,
            authorization,
            required_user_scopes=(DEFAULT_USER_SCOPE,),
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        if auth.browser_context is None:
            return _problem(
                request,
                AttendanceFacadeError(
                    403,
                    "ae.attendance_browser_session_required",
                    "Authenticated browser session is required.",
                ),
            )
        return auth.browser_context

    def send(request, context, path, payload):
        return client.project(
            path,
            tenant_id=context.tenant_id,
            subject_id=context.user_id,
            request_id=request_id_from_headers(request),
            payload=payload,
        )

    @app.get("/api/v1/hr/attendance/context", response_model=None, operation_id="AE.ATTENDANCE_CONTEXT.GET")
    def attendance_context(
        request: Request,
        scope_kind: str = Query(default="SELF"),
        authorization: str | None = Header(default=None),
    ):
        context = authorize(request, authorization)
        if isinstance(context, JSONResponse):
            return context
        try:
            if scope_kind == "SELF":
                scope, action = "SELF", "hr:attendance:self:read"
                if action not in context.scopes:
                    raise AttendanceFacadeError(
                        403,
                        "ae.attendance_scope_denied",
                        "Self attendance authority is required.",
                    )
            elif scope_kind == "COMPANY" and "hr:payroll-attendance:read" in context.scopes:
                scope, action = "COMPANY", "hr:payroll-attendance:read"
            else:
                scope, action = read_authority(
                    context, scope_kind, history=scope_kind == "COMPANY"
                )
            body = send(
                request,
                context,
                "/internal/v1/attendance-projections/context",
                HrAttendanceContextQuery(scope_kind=scope, action=action).model_dump(
                    mode="json"
                ),
            )
            if body.get("tenant_id") != context.tenant_id:
                raise AttendanceFacadeError(
                    502,
                    "ae.attendance_response_invalid",
                    "Attendance context is not tenant-bound.",
                )
            return JSONResponse(body, headers={"Cache-Control": "no-store"})
        except AttendanceFacadeError as exc:
            return _problem(request, exc)

    for operation, model in (
        ("preview-close", AttendancePeriodSelector),
        ("close", AttendanceCloseCommand),
        ("reopen", AttendanceReopenCommand),
    ):

        def handler(operation, model):
            def invoke(
                payload,
                request: Request,
                authorization: str | None = Header(default=None),
            ):
                context = authorize(request, authorization)
                if isinstance(context, JSONResponse):
                    return context
                action = PERIOD_ACTIONS[operation]
                if action not in context.scopes:
                    return _problem(
                        request,
                        AttendanceFacadeError(
                            403,
                            "ae.attendance_period_authority_required",
                            "Explicit period action is required.",
                        ),
                    )
                try:
                    command = payload.model_dump(mode="json")
                    body = send(
                        request,
                        context,
                        "/internal/v1/attendance-periods:" + operation,
                        command,
                    )
                    if body.get("tenant_id") != context.tenant_id or any(
                        body.get(key) != command[key]
                        for key in ("company_id", "period_start", "period_end")
                    ):
                        raise AttendanceFacadeError(
                            502,
                            "ae.attendance_response_invalid",
                            "Attendance result is not request-bound.",
                        )
                    if operation != "preview-close" and (
                        body.get("operation_id") != command["operation_id"]
                        or body.get("decided_by") != context.user_id
                    ):
                        raise AttendanceFacadeError(
                            502,
                            "ae.attendance_response_invalid",
                            "Attendance decision is not actor-bound.",
                        )
                    return JSONResponse(
                        period_projection(body, operation),
                        headers={"Cache-Control": "no-store"},
                    )
                except AttendanceFacadeError as exc:
                    return _problem(request, exc)
                except (KeyError, TypeError, ValueError, AttributeError):
                    return _problem(
                        request,
                        AttendanceFacadeError(
                            502,
                            "ae.attendance_response_invalid",
                            "Attendance response is incomplete.",
                        ),
                    )

            invoke.__annotations__["payload"] = model
            invoke.__name__ = "attendance_period_" + operation.replace("-", "_")
            return invoke

        app.add_api_route(
            "/api/v1/hr/attendance/periods:" + operation,
            handler(operation, model),
            methods=["POST"],
            response_model=None,
            operation_id="AE.ATTENDANCE_PERIOD." + operation.upper().replace("-", "_"),
        )
