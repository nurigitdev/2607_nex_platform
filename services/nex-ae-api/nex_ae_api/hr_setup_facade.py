"""Public typed HR commands use the existing authenticated owner clients."""

from uuid import UUID

from fastapi import Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_USER_SCOPE,
    request_id_from_headers,
    trace_id_from_headers,
)
from nex_runtime.hr_effect_contracts import HR_EFFECT_HANDLER, HR_EFFECT_OPERATIONS
from nex_runtime.hr_leave_cancellation_entry_contracts import (
    HrCancellationCatalogDefinition,
)
from nex_runtime.hr_setup_contracts import (
    HR_CATALOG_SCOPE,
    HR_DAY_RECONCILE_SCOPE,
    HR_SETUP_ACTIONS,
    HR_SETUP_MODELS,
    HrCatalogDefinition,
    HrCatalogTransition,
    HrDayReconcile,
    HrDayReconciliationResult,
    HrSetupResult,
)
from nex_runtime.semantic_hashes import validate_hash_ref

from .attendance_facade import AttendanceFacadeError, _problem
from .electronic_approval_facade import (
    ElectronicApprovalFacadeError,
    build_default_eos_electronic_approval_client,
)
from .route_auth import authorize_ae_facade_route_request

SETUP_PATHS = {
    "HR.WORK_CALENDAR.RELEASE": "/work-calendars/releases",
    "HR.WORK_SCHEDULE.RELEASE": "/work-schedules/policies",
    "HR.WORK_SCHEDULE.ASSIGN": "/work-schedules/assignments",
    "HR.ATTENDANCE_SOURCE.REGISTER": "/attendance-sources",
    "HR.ATTENDANCE_SOURCE.MAP_IDENTITY": "/attendance-sources/identity-mappings",
    "HR.ATTENDANCE_EVENT.INGEST": "/attendance-events",
}


def register_hr_setup_facade(
    app, *, hr_client, oa_session_client=None, session_mode=None, eos_client=None
):
    eos = eos_client or build_default_eos_electronic_approval_client()

    def context(request, authorization, scope):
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
                    "ae.hr_browser_required",
                    "An authenticated browser user is required.",
                ),
            )
        if scope not in auth.browser_context.scopes:
            return _problem(
                request,
                AttendanceFacadeError(
                    403,
                    "ae.hr_action_denied",
                    "Explicit authority for this HR command is required.",
                ),
            )
        return auth.browser_context

    def setup_handler(operation):
        def invoke(
            payload, request: Request, authorization: str | None = Header(default=None)
        ):
            user = context(request, authorization, HR_SETUP_ACTIONS[operation])
            if isinstance(user, JSONResponse):
                return user
            try:
                result = HrSetupResult.model_validate(
                    hr_client.project(
                        "/internal/v1" + SETUP_PATHS[operation],
                        tenant_id=user.tenant_id,
                        subject_id=user.user_id,
                        request_id=request_id_from_headers(request),
                        payload=payload.model_dump(mode="json"),
                    )
                )
                if (
                    result.tenant_id != user.tenant_id
                    or result.actor_subject_id != user.user_id
                    or result.company_id != payload.company_id
                    or result.operation_id != payload.operation_id
                    or result.canonical_operation_id != operation
                ):
                    raise ValueError("HR setup response is not request-bound")
                return JSONResponse(
                    result.model_dump(mode="json"),
                    headers={"Cache-Control": "no-store"},
                )
            except AttendanceFacadeError as exc:
                return _problem(request, exc)
            except (ValueError, KeyError, TypeError):
                return _problem(
                    request,
                    AttendanceFacadeError(
                        502,
                        "ae.hr_setup_response_invalid",
                        "HR setup response is invalid.",
                    ),
                )

        invoke.__annotations__["payload"] = HR_SETUP_MODELS[operation]
        invoke.__name__ = "ae_" + operation.lower().replace(".", "_")
        return invoke

    for operation, suffix in SETUP_PATHS.items():
        app.add_api_route(
            "/api/v1/hr" + suffix,
            setup_handler(operation),
            methods=["POST"],
            response_model=HrSetupResult,
            operation_id="AE." + operation,
        )

    def send_eos(
        request, authorization, scope, payload, path, operation, identity=None
    ):
        user = context(request, authorization, scope)
        if isinstance(user, JSONResponse):
            return user
        try:
            body, status = eos.request(
                "POST",
                path,
                tenant_id=user.tenant_id,
                subject_id=user.user_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
                payload=payload.model_dump(mode="json"),
            )
            if (
                status != 200
                or body.get("tenant_id") != user.tenant_id
                or body.get("company_id") != str(payload.company_id)
                or body.get("actor_subject_id") != user.user_id
                or body.get("canonical_operation_id") != operation
            ):
                raise ValueError("EOS response is not actor/company-bound")
            if identity is not None and body.get("definition_id") != str(identity):
                raise ValueError("EOS definition identity differs")
            if identity is not None:
                validate_hash_ref(body["definition_digest"])
                validate_hash_ref(body["template_digest"])
                activation = body["activation"]
                cancellation = operation.startswith("HR.LEAVE_CANCELLATION_DEFINITION.")
                if (
                    body["document_type_code"] not in ({"HR.LEAVE.CANCEL"} if cancellation else HR_EFFECT_OPERATIONS)
                    or body["handler_key"] != ("nex_hr.leave_cancellation.v1" if cancellation else HR_EFFECT_HANDLER)
                    or type(activation["version"]) is not int
                    or activation["version"] < 1
                    or activation["state"]
                    not in {
                        "DESIGN_CANDIDATE",
                        "REVIEWED",
                        "ADMITTED_INACTIVE",
                        "ACTIVE",
                        "RETIRED",
                    }
                ):
                    raise ValueError("EOS catalog activation is not admitted")
                if (
                    operation in {"HR.DOCUMENT_DEFINITION.PUBLISH", "HR.LEAVE_CANCELLATION_DEFINITION.PUBLISH"}
                    and body["document_type_code"] != payload.document_type_code
                ):
                    raise ValueError("EOS document type differs")
                if (
                    operation in {"HR.DOCUMENT_DEFINITION.TRANSITION", "HR.LEAVE_CANCELLATION_DEFINITION.TRANSITION"}
                    and activation["state"] != payload.target_state
                ):
                    raise ValueError("EOS transition differs")
            if operation == "HR.ATTENDANCE_DAY.RECONCILE":
                value = HrDayReconciliationResult.model_validate(body)
                if (
                    value.operation_id != payload.operation_id
                    or value.employee_ref != payload.employee_ref
                    or value.business_date != payload.business_date
                ):
                    raise ValueError("EOS day selector differs")
                body = value.model_dump(mode="json")
            return JSONResponse(dict(body), headers={"Cache-Control": "no-store"})
        except ElectronicApprovalFacadeError as exc:
            return _problem(
                request,
                AttendanceFacadeError(
                    exc.status_code, exc.error_code, exc.detail, exc.retryable
                ),
            )
        except (ValueError, KeyError, TypeError):
            return _problem(
                request,
                AttendanceFacadeError(
                    502,
                    "ae.hr_product_response_invalid",
                    "EOS HR result is not request-bound.",
                ),
            )

    @app.post(
        "/api/v1/hr/document-definitions",
        response_model=None,
        operation_id="AE.HR.DOCUMENT_DEFINITION.PUBLISH",
    )
    def publish(
        payload: HrCatalogDefinition,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return send_eos(
            request,
            authorization,
            HR_CATALOG_SCOPE,
            payload,
            "/internal/v1/hr/document-definitions",
            "HR.DOCUMENT_DEFINITION.PUBLISH",
            payload.definition_id,
        )

    @app.post("/api/v1/hr/leave-cancellation-definitions", response_model=None, operation_id="AE.HR.LEAVE_CANCELLATION_DEFINITION.PUBLISH")
    def publish_cancellation(payload: HrCancellationCatalogDefinition, request: Request, authorization: str | None = Header(default=None)):
        return send_eos(request, authorization, HR_CATALOG_SCOPE, payload, "/internal/v1/hr/leave-cancellation-definitions", "HR.LEAVE_CANCELLATION_DEFINITION.PUBLISH", payload.definition_id)

    @app.post("/api/v1/hr/leave-cancellation-definitions/{definition_id}:transition", response_model=None, operation_id="AE.HR.LEAVE_CANCELLATION_DEFINITION.TRANSITION")
    def transition_cancellation(definition_id: UUID, payload: HrCatalogTransition, request: Request, authorization: str | None = Header(default=None)):
        return send_eos(request, authorization, HR_CATALOG_SCOPE, payload, f"/internal/v1/hr/leave-cancellation-definitions/{definition_id}:transition", "HR.LEAVE_CANCELLATION_DEFINITION.TRANSITION", definition_id)

    @app.post(
        "/api/v1/hr/document-definitions/{definition_id}:transition",
        response_model=None,
        operation_id="AE.HR.DOCUMENT_DEFINITION.TRANSITION",
    )
    def transition(
        definition_id: UUID,
        payload: HrCatalogTransition,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return send_eos(
            request,
            authorization,
            HR_CATALOG_SCOPE,
            payload,
            f"/internal/v1/hr/document-definitions/{definition_id}:transition",
            "HR.DOCUMENT_DEFINITION.TRANSITION",
            definition_id,
        )

    @app.post(
        "/api/v1/hr/attendance-days:reconcile",
        response_model=HrDayReconciliationResult,
        operation_id="AE.HR.ATTENDANCE_DAY.RECONCILE",
    )
    def reconcile(
        payload: HrDayReconcile,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return send_eos(
            request,
            authorization,
            HR_DAY_RECONCILE_SCOPE,
            payload,
            "/internal/v1/hr/attendance-days:reconcile",
            "HR.ATTENDANCE_DAY.RECONCILE",
        )
