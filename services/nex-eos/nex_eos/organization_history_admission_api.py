"""Signed AE entry; human scopes and company authority are checked by EOS."""

from uuid import UUID

from fastapi import Header, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)
from nex_runtime.organization_history_contracts import (
    HistoryDefinitionCommand,
    HistoryDefinitionTransition,
    HistoryDraftCommand,
    HistoryRevisionCommand,
)
from sqlalchemy.exc import SQLAlchemyError

from .approval_policies import EosApprovalPolicyError
from .electronic_approval_catalog import EosElectronicApprovalCatalogError
from .electronic_approval_documents import EosElectronicApprovalDocumentError
from .electronic_approval_workflow import ElectronicApprovalWorkflowError
from .organization import EosOrganizationError
from .organization_history import EosOrganizationHistoryError
from .organization_history_admission import HistoryAdmissionError

PREFIX = "/internal/v1/organization/history-admissions"


def register_organization_history_admission_routes(app):
    def call(
        request, authorization, tenant, actor, method, command=None, identity=None
    ):
        admitted = admit_service_token_from_request(
            request,
            authorization,
            expected_audience="nex-eos",
            required_scopes=(DEFAULT_SERVICE_SCOPE,),
            route_class="READ" if method == "get" else "WRITE",
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        try:
            if admitted.service_id != "nex-ae-api":
                raise HistoryAdmissionError(
                    "EOS_HISTORY_CALLER_DENIED",
                    "Only authenticated AE may use this public composition",
                    403,
                )
            service = getattr(app.state, "eos_organization_history_admissions", None)
            if service is None:
                raise HistoryAdmissionError(
                    "EOS_HISTORY_UNAVAILABLE",
                    "History review dependencies unavailable",
                    503,
                )
            kwargs = {"tenant_id": tenant, "actor_subject_id": actor}
            if command is not None:
                kwargs["command"] = command
            if (
                method == "draft"
                and identity is not None
                and str(command.document_id) != str(identity)
            ):
                raise HistoryAdmissionError(
                    "EOS_HISTORY_REVISION_INVALID",
                    "Path and document identities differ",
                    422,
                )
            args = (identity,) if method in {"get", "transition"} else ()
            result = getattr(service, method)(*args, **kwargs)
        except (
            HistoryAdmissionError,
            EosElectronicApprovalCatalogError,
            EosElectronicApprovalDocumentError,
            EosApprovalPolicyError,
            ElectronicApprovalWorkflowError,
            EosOrganizationError,
            EosOrganizationHistoryError,
        ) as exc:
            return _problem(request, exc.error_code, exc.detail, exc.status_code)
        except SQLAlchemyError:
            return _problem(
                request,
                "EOS_HISTORY_UNAVAILABLE",
                "History persistence unavailable",
                503,
            )
        except (ValueError, KeyError, TypeError):
            return _problem(
                request,
                "EOS_HISTORY_INPUT_INVALID",
                "Typed historical review input is invalid",
                422,
            )
        return JSONResponse(
            jsonable_encoder(result), headers={"Cache-Control": "no-store"}
        )

    @app.post(
        PREFIX + "/definitions",
        operation_id="ORGANIZATION.HISTORY_ADMISSION.PUBLISH_DEFINITION",
        response_model=None,
    )
    def publish(
        payload: HistoryDefinitionCommand,
        request: Request,
        tenant: str = Header(alias="X-NeX-Tenant-Id"),
        actor: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return call(request, authorization, tenant, actor, "publish", payload)

    @app.post(
        PREFIX + "/definitions/{definition_id}:transition",
        operation_id="ORGANIZATION.HISTORY_ADMISSION.TRANSITION_DEFINITION",
        response_model=None,
    )
    def transition(
        definition_id: UUID,
        payload: HistoryDefinitionTransition,
        request: Request,
        tenant: str = Header(alias="X-NeX-Tenant-Id"),
        actor: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return call(
            request, authorization, tenant, actor, "transition", payload, definition_id
        )

    @app.post(
        PREFIX,
        operation_id="ORGANIZATION.HISTORY_ADMISSION.PROPOSE",
        response_model=None,
    )
    def draft(
        payload: HistoryDraftCommand,
        request: Request,
        tenant: str = Header(alias="X-NeX-Tenant-Id"),
        actor: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return call(request, authorization, tenant, actor, "draft", payload)

    @app.patch(
        PREFIX + "/{document_id}",
        operation_id="ORGANIZATION.HISTORY_ADMISSION.REVISE",
        response_model=None,
    )
    def revise(
        document_id: UUID,
        payload: HistoryRevisionCommand,
        request: Request,
        tenant: str = Header(alias="X-NeX-Tenant-Id"),
        actor: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return call(
            request, authorization, tenant, actor, "draft", payload, document_id
        )

    @app.get(
        PREFIX + "/{document_id}",
        operation_id="ORGANIZATION.HISTORY_ADMISSION.GET",
        response_model=None,
    )
    def get(
        document_id: UUID,
        request: Request,
        tenant: str = Header(alias="X-NeX-Tenant-Id"),
        actor: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return call(request, authorization, tenant, actor, "get", identity=document_id)


def _problem(request, code, detail, status):
    return problem_response(
        request,
        status_code=status,
        error_code=code,
        title="Organization history review failed",
        detail=detail,
        retryable=status == 503,
    )
