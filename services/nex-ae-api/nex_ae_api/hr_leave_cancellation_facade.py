"""Typed browser selectors converge on existing EOS electronic-document handlers."""

from collections.abc import Mapping
from typing import Annotated
from uuid import UUID

from fastapi import Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_USER_SCOPE,
    problem_response,
    request_id_from_headers,
    trace_id_from_headers,
)
from nex_runtime.hr_leave_cancellation_contracts import (
    CANCELLATION_RETRY_SCOPE,
    CANCELLATION_SCOPE,
    HrLeaveCancellationPreview,
)
from nex_runtime.hr_leave_cancellation_entry_contracts import (
    HrCancellationDraft,
    HrCancellationEffectStatus,
    HrCancellationOriginal,
    HrCancellationPreviewCommand,
    HrCancellationRetry,
    HrCancellationRetryResult,
    HrCancellationRevision,
    HrCancellationSubmit,
)

from .electronic_approval_facade import ElectronicApprovalFacadeError
from .route_auth import authorize_ae_facade_route_request


def register_hr_cancellation_facade(
    app, *, client, oa_session_client=None, session_mode=None
):
    def send(
        request,
        authorization,
        method,
        path,
        kind,
        *,
        identity=None,
        payload=None,
        params=None,
        operator=False,
    ):
        auth = authorize_ae_facade_route_request(
            request,
            authorization,
            required_user_scopes=(DEFAULT_USER_SCOPE,),
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            auth.headers["Cache-Control"] = "no-store"
            return auth
        user = auth.browser_context
        scope = CANCELLATION_RETRY_SCOPE if operator else CANCELLATION_SCOPE
        if user is None or scope not in user.scopes:
            return error(
                request,
                403,
                "ae.hr_cancellation_action_denied",
                "Explicit current cancellation authority is required.",
            )
        try:
            body, status = client.request(
                method,
                path,
                tenant_id=user.tenant_id,
                subject_id=user.user_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
                payload=None if payload is None else payload.model_dump(mode="json"),
                params=params,
            )
            if not 200 <= status < 300 or not isinstance(body, Mapping):
                raise ValueError("Invalid owner response")
            if kind == "preview":
                value = HrLeaveCancellationPreview.model_validate(body["preview"])
                if (value.tenant_id, value.actor_subject_id) != (
                    user.tenant_id,
                    user.user_id,
                ) or body["approval_preview"]["document_id"] != str(identity):
                    raise ValueError("Preview is not owner/document-bound")
            elif kind == "document":
                expected = (
                    str(payload.document_id)
                    if isinstance(payload, HrCancellationDraft)
                    else str(identity)
                )
                if (
                    body.get("tenant_id") != user.tenant_id
                    or body.get("owner_subject_id") != user.user_id
                    or body.get("document_id") != expected
                    or body.get("document_type_code") != "HR.LEAVE.CANCEL"
                ):
                    raise ValueError("Document is not owner-bound")
                UUID(body["company_id"])
                if body["state"] not in {
                    "DRAFT",
                    "SUBMITTED",
                    "APPROVED",
                    "REJECTED",
                    "CANCELLED",
                }:
                    raise ValueError("Invalid document state")
            elif kind == "originals":
                if (
                    body.get("tenant_id") != user.tenant_id
                    or body.get("actor_subject_id") != user.user_id
                    or not isinstance(body.get("items"), list)
                    or len(body["items"]) > 50
                ):
                    raise ValueError("Original list is not owner-bound")
                for item in body["items"]:
                    UUID(item["document_id"])
                    if not isinstance(item["title"], str):
                        raise TypeError("Invalid title")
                if body.get("next_cursor") is not None:
                    UUID(body["next_cursor"])
            else:
                model = {
                    "original": HrCancellationOriginal,
                    "status": HrCancellationEffectStatus,
                    "retry": HrCancellationRetryResult,
                }[kind]
                value = model.model_validate(body)
                if (
                    value.tenant_id,
                    value.actor_subject_id,
                    str(value.document_id),
                ) != (user.tenant_id, user.user_id, str(identity)):
                    raise ValueError("Owner result is not request-bound")
                if kind == "retry" and (
                    value.request_id,
                    value.event_id,
                    value.event_payload_hash,
                    value.attempt_count,
                ) != (
                    payload.request_id,
                    payload.event_id,
                    payload.event_payload_hash,
                    payload.expected_attempt_count,
                ):
                    raise ValueError("Retry receipt differs")
                body = value.model_dump(mode="json")
            return JSONResponse(
                dict(body), status_code=status, headers={"Cache-Control": "no-store"}
            )
        except ElectronicApprovalFacadeError as exc:
            return error(request, exc.status_code, exc.error_code, exc.detail)
        except (KeyError, TypeError, ValueError):
            return error(
                request,
                502,
                "ae.hr_cancellation_response_invalid",
                "Cancellation owner response is invalid.",
            )

    @app.get(
        "/api/v1/hr/leave-cancellations/originals",
        response_model=None,
        operation_id="AE.HR.LEAVE_CANCELLATION_ORIGINAL.LIST",
    )
    def originals(
        request: Request,
        cursor: Annotated[UUID | None, Query()] = None,
        authorization: str | None = Header(default=None),
    ):
        return send(
            request,
            authorization,
            "GET",
            "/internal/v1/hr/leave-cancellations/originals",
            "originals",
            params=[] if cursor is None else [("cursor", str(cursor))],
        )

    for suffix, endpoint, kind, operator in (
        ("originals/{document_id}", "originals/{document_id}", "original", False),
        ("{document_id}", "{document_id}", "status", False),
        ("{document_id}/effect-status", "{document_id}/effect-status", "status", True),
    ):

        def get_handler(endpoint, kind, operator):
            def invoke(
                document_id: UUID,
                request: Request,
                authorization: str | None = Header(default=None),
            ):
                return send(
                    request,
                    authorization,
                    "GET",
                    "/internal/v1/hr/leave-cancellations/"
                    + endpoint.format(document_id=document_id),
                    kind,
                    identity=document_id,
                    operator=operator,
                )

            return invoke

        handler = get_handler(endpoint, kind, operator)
        handler.__name__ = (
            "ae_leave_cancellation_" + ("operator_" if operator else "") + kind
        )
        app.add_api_route(
            "/api/v1/hr/leave-cancellations/" + suffix,
            handler,
            methods=["GET"],
            response_model=None,
            operation_id="AE.HR."
            + (
                "LEAVE_CANCELLATION_ORIGINAL.GET"
                if kind == "original"
                else "LEAVE_CANCELLATION_EFFECT.GET"
                if operator
                else "LEAVE_CANCELLATION.GET"
            ),
        )

    def command_handler(
        model, method, endpoint, kind, *, has_identity=True, operator=False
    ):
        def invoke(
            document_id: UUID,
            payload,
            request: Request,
            authorization: str | None = Header(default=None),
        ):
            return send(
                request,
                authorization,
                method,
                endpoint.format(document_id=document_id),
                kind,
                identity=document_id,
                payload=payload,
                operator=operator,
            )

        if not has_identity:

            def invoke(
                payload,
                request: Request,
                authorization: str | None = Header(default=None),
            ):
                return send(
                    request, authorization, method, endpoint, kind, payload=payload
                )

        invoke.__annotations__["payload"] = model
        return invoke

    for path, model, method, endpoint, kind, operator in (
        (
            "/api/v1/electronic-approval/leave-cancellations",
            HrCancellationDraft,
            "POST",
            "/internal/v1/electronic-approval/documents",
            "document",
            False,
        ),
        (
            "/api/v1/electronic-approval/leave-cancellations/{document_id}",
            HrCancellationRevision,
            "PATCH",
            "/internal/v1/electronic-approval/documents/{document_id}",
            "document",
            False,
        ),
        (
            "/api/v1/electronic-approval/leave-cancellations/{document_id}:submit",
            HrCancellationSubmit,
            "POST",
            "/internal/v1/electronic-approval/documents/{document_id}:submit",
            "document",
            False,
        ),
        (
            "/api/v1/electronic-approval/documents/{document_id}:preview-cancellation",
            HrCancellationPreviewCommand,
            "POST",
            "/internal/v1/electronic-approval/documents/{document_id}:preview-cancellation",
            "preview",
            False,
        ),
        (
            "/api/v1/hr/leave-cancellations/{document_id}:retry-effect",
            HrCancellationRetry,
            "POST",
            "/internal/v1/hr/leave-cancellations/{document_id}:retry-effect",
            "retry",
            True,
        ),
    ):
        handler = command_handler(
            model,
            method,
            endpoint,
            kind,
            has_identity="{document_id}" in path,
            operator=operator,
        )
        handler.__name__ = "ae_leave_cancellation_" + model.__name__
        operation = {
            HrCancellationDraft: "CREATE",
            HrCancellationRevision: "REVISE",
            HrCancellationSubmit: "SUBMIT",
            HrCancellationPreviewCommand: "PREVIEW",
            HrCancellationRetry: "RETRY_EFFECT",
        }[model]
        app.add_api_route(
            path,
            handler,
            methods=[method],
            response_model=None,
            status_code=201 if model is HrCancellationDraft else 200,
            operation_id="AE.HR.LEAVE_CANCELLATION." + operation,
        )


def error(request, status, code, detail):
    response = problem_response(
        request,
        status_code=status,
        error_code=code,
        title="Leave cancellation request failed",
        detail=detail,
        retryable=status >= 500,
    )
    response.headers["Cache-Control"] = "no-store"
    return response
