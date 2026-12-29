"""Restricted AE session composition; HR remains the day/setup SoR."""

from uuid import UUID

from fastapi import Header, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_SERVICE_SCOPE, admit_service_token_from_request
from nex_runtime.hr_leave_cancellation_entry_contracts import (
    HrCancellationCatalogDefinition,
)
from nex_runtime.hr_setup_contracts import (
    HR_CATALOG_SCOPE,
    HR_DAY_RECONCILE_SCOPE,
    HrCatalogDefinition,
    HrCatalogTransition,
    HrDayReconcile,
)
from sqlalchemy.exc import SQLAlchemyError

from .approval_policies import EosApprovalPolicyError
from .electronic_approval_catalog import EosElectronicApprovalCatalogError
from .hr_leave_cancellation_basis import EosHrLeaveBasisError
from .hr_product_commands import HrProductCommandError
from .hr_workforce_api import _problem
from .hr_workforce_authority import HrWorkforceAuthorityError


def register_hr_product_routes(app):
    for path, model, method, scope, operation in (
        (
            "/internal/v1/hr/leave-cancellation-definitions",
            HrCancellationCatalogDefinition, "publish_cancellation", HR_CATALOG_SCOPE,
            "HR.LEAVE_CANCELLATION_DEFINITION.PUBLISH",
        ),
        (
            "/internal/v1/hr/leave-cancellation-definitions/{definition_id}:transition",
            HrCatalogTransition, "transition_cancellation", HR_CATALOG_SCOPE,
            "HR.LEAVE_CANCELLATION_DEFINITION.TRANSITION",
        ),
        (
            "/internal/v1/hr/document-definitions",
            HrCatalogDefinition,
            "publish",
            HR_CATALOG_SCOPE,
            "HR.DOCUMENT_DEFINITION.PUBLISH",
        ),
        (
            "/internal/v1/hr/document-definitions/{definition_id}:transition",
            HrCatalogTransition,
            "transition",
            HR_CATALOG_SCOPE,
            "HR.DOCUMENT_DEFINITION.TRANSITION",
        ),
        (
            "/internal/v1/hr/attendance-days:reconcile",
            HrDayReconcile,
            "reconcile",
            HR_DAY_RECONCILE_SCOPE,
            "HR.ATTENDANCE_DAY.RECONCILE",
        ),
    ):
        handler = _handler(method, scope)
        handler.__annotations__["payload"] = model
        app.add_api_route(
            path, handler, methods=["POST"], response_model=None, operation_id=operation
        )


def _handler(method, scope):
    def call(
        payload, request, tenant_id, subject_id, authorization, definition_id=None
    ):
        admitted = admit_service_token_from_request(
            request,
            authorization,
            expected_audience="nex-eos",
            required_scopes=(DEFAULT_SERVICE_SCOPE, scope),
            route_class="WRITE",
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        if admitted.service_id != "nex-ae-api" or (method in {"publish_cancellation", "transition_cancellation"} and admitted.token_kind != "SIGNED"):
            return _problem(
                request,
                HrWorkforceAuthorityError(
                    "HR_PRODUCT_CALLER_DENIED",
                    "Only the authenticated AE facade may call this operation",
                    403,
                ),
            )
        service = getattr(request.app.state, "eos_hr_product_commands", None)
        if service is None:
            return _problem(
                request,
                HrWorkforceAuthorityError(
                    "HR_PRODUCT_UNAVAILABLE",
                    "HR product dependencies are unavailable",
                    503,
                ),
            )
        try:
            args = (definition_id,) if method in {"transition", "transition_cancellation"} else ()
            result = getattr(service, method)(
                *args,
                tenant_id=tenant_id,
                actor_subject_id=subject_id,
                payload=payload.model_dump(mode="json"),
            )
        except (HrProductCommandError, HrWorkforceAuthorityError, EosHrLeaveBasisError) as exc:
            return _problem(request, exc)
        except (EosElectronicApprovalCatalogError, EosApprovalPolicyError) as exc:
            return _problem(
                request,
                HrWorkforceAuthorityError(exc.error_code, exc.detail, exc.status_code),
            )
        except SQLAlchemyError:
            return _problem(
                request,
                HrWorkforceAuthorityError(
                    "HR_PRODUCT_UNAVAILABLE", "Persistence is unavailable", 503
                ),
            )
        except (ValueError, KeyError, TypeError):
            return _problem(
                request,
                HrWorkforceAuthorityError(
                    "HR_PRODUCT_COMMAND_INVALID",
                    "Typed HR command or owner response is invalid",
                    422,
                ),
            )
        return JSONResponse(
            jsonable_encoder(result), headers={"Cache-Control": "no-store"}
        )

    def invoke(
        payload,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id", min_length=1, max_length=128),
        subject_id: str = Header(
            alias="X-NeX-Subject-Id", min_length=1, max_length=128
        ),
        authorization: str | None = Header(default=None),
    ):
        return call(payload, request, tenant_id, subject_id, authorization)

    if method in {"transition", "transition_cancellation"}:

        def invoke(
            payload,
            definition_id: UUID,
            request: Request,
            tenant_id: str = Header(
                alias="X-NeX-Tenant-Id", min_length=1, max_length=128
            ),
            subject_id: str = Header(
                alias="X-NeX-Subject-Id", min_length=1, max_length=128
            ),
            authorization: str | None = Header(default=None),
        ):
            return call(
                payload, request, tenant_id, subject_id, authorization, definition_id
            )

    invoke.__name__ = "hr_product_" + method
    return invoke
