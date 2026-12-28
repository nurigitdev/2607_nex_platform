"""Owner-bound public review commands; the browser cannot provide authority."""

from uuid import UUID

from fastapi import Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_USER_SCOPE,
    problem_response,
    request_id_from_headers,
    trace_id_from_headers,
)
from nex_runtime.organization_history_contracts import (
    HISTORY_MANAGE_SCOPE,
    HISTORY_READ_SCOPE,
    HISTORY_SUBMIT_SCOPE,
    HistoryDefinitionCommand,
    HistoryDefinitionTransition,
    HistoryDraftCommand,
    HistoryRevisionCommand,
)

from .electronic_approval_facade import (
    ElectronicApprovalFacadeError,
    build_default_eos_electronic_approval_client,
)
from .route_auth import authorize_ae_facade_route_request

PREFIX = "/api/v1/organization/history-admissions"
OWNER_PREFIX = "/internal/v1/organization/history-admissions"


def register_organization_history_admission_facade(
    app, *, eos_client=None, oa_session_client=None, session_mode=None
):
    client = eos_client or build_default_eos_electronic_approval_client()

    def forward(
        request,
        authorization,
        scope,
        method,
        suffix,
        action,
        payload=None,
        identity=None,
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
        if auth.browser_context is None:
            return problem_response(
                request,
                status_code=403,
                error_code="ae.history_browser_required",
                title="Browser session required",
                detail="Authenticated user required",
            )
        user = auth.browser_context
        if scope not in user.scopes:
            return problem_response(
                request,
                status_code=403,
                error_code="ae.history_action_denied",
                title="History action denied",
                detail="Explicit current history scope is required",
            )
        try:
            body, status = client.request(
                method,
                OWNER_PREFIX + suffix,
                tenant_id=user.tenant_id,
                subject_id=user.user_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
                payload=payload.model_dump(mode="json") if payload else None,
            )
            if (
                status != 200
                or body.get("tenant_id") != user.tenant_id
                or body.get("actor_subject_id") != user.user_id
                or body.get("canonical_operation_id")
                != "ORGANIZATION.HISTORY_ADMISSION." + action
            ):
                raise ValueError("History response is not actor/operation bound")
            if payload is not None and body.get("company_id") != str(
                payload.company_id
            ):
                raise ValueError("History response company differs")
            key = (
                "definition_id"
                if action in {"PUBLISH_DEFINITION", "TRANSITION_DEFINITION"}
                else "document_id"
            )
            expected = identity or (
                getattr(payload, key, None) if payload is not None else None
            )
            if expected is not None and body.get(key) != str(expected):
                raise ValueError("History response identity differs")
        except ElectronicApprovalFacadeError as exc:
            return problem_response(
                request,
                status_code=exc.status_code,
                error_code=exc.error_code,
                title="History service request failed",
                detail=exc.detail,
                retryable=exc.retryable,
            )
        except (ValueError, KeyError, TypeError):
            return problem_response(
                request,
                status_code=502,
                error_code="ae.history_response_invalid",
                title="History response invalid",
                detail="Owner response binding is invalid",
            )
        return JSONResponse(dict(body), headers={"Cache-Control": "no-store"})

    @app.post(
        PREFIX + "/definitions",
        operation_id="AE.ORGANIZATION.HISTORY_ADMISSION.PUBLISH_DEFINITION",
        response_model=None,
    )
    def publish(
        payload: HistoryDefinitionCommand,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return forward(
            request,
            authorization,
            HISTORY_MANAGE_SCOPE,
            "POST",
            "/definitions",
            "PUBLISH_DEFINITION",
            payload,
        )

    @app.post(
        PREFIX + "/definitions/{definition_id}:transition",
        operation_id="AE.ORGANIZATION.HISTORY_ADMISSION.TRANSITION_DEFINITION",
        response_model=None,
    )
    def transition(
        definition_id: UUID,
        payload: HistoryDefinitionTransition,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return forward(
            request,
            authorization,
            HISTORY_MANAGE_SCOPE,
            "POST",
            f"/definitions/{definition_id}:transition",
            "TRANSITION_DEFINITION",
            payload,
            definition_id,
        )

    @app.post(
        PREFIX,
        operation_id="AE.ORGANIZATION.HISTORY_ADMISSION.PROPOSE",
        response_model=None,
    )
    def draft(
        payload: HistoryDraftCommand,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return forward(
            request, authorization, HISTORY_SUBMIT_SCOPE, "POST", "", "PROPOSE", payload
        )

    @app.patch(
        PREFIX + "/{document_id}",
        operation_id="AE.ORGANIZATION.HISTORY_ADMISSION.REVISE",
        response_model=None,
    )
    def revise(
        document_id: UUID,
        payload: HistoryRevisionCommand,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return forward(
            request,
            authorization,
            HISTORY_SUBMIT_SCOPE,
            "PATCH",
            f"/{document_id}",
            "REVISE",
            payload,
            document_id,
        )

    @app.get(
        PREFIX + "/{document_id}",
        operation_id="AE.ORGANIZATION.HISTORY_ADMISSION.GET",
        response_model=None,
    )
    def get(
        document_id: UUID,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return forward(
            request,
            authorization,
            HISTORY_READ_SCOPE,
            "GET",
            f"/{document_id}",
            "GET",
            identity=document_id,
        )
