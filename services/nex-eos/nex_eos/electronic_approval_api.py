from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)

from .electronic_approval_catalog import EosElectronicApprovalCatalogError
from .electronic_approval_documents import (
    ElectronicApprovalDocumentRevisionInput,
    EosElectronicApprovalDocumentError,
)
from .electronic_approval_workflow import ElectronicApprovalWorkflowError


def register_electronic_approval_routes(app: FastAPI) -> None:
    @app.get(
        "/internal/v1/electronic-approval/catalog",
        response_model=None,
        operation_id="GENERAL.ELECTRONIC_APPROVAL_CATALOG.LIST",
    )
    def list_catalog(
        request: Request,
        renderer_version: int = Query(default=1, ge=1),
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            "eos_electronic_approval_catalog",
            lambda repository: {
                "schema_version": "eos_ea_document_catalog_list.v1",
                "items": repository.list_active(
                    tenant_id=tenant_id,
                    renderer_compatibility_version=renderer_version,
                ),
            },
        )

    @app.get(
        "/internal/v1/electronic-approval/catalog/{definition_id}",
        response_model=None,
        operation_id="GENERAL.ELECTRONIC_APPROVAL_CATALOG.GET",
    )
    def get_catalog_definition(
        definition_id: str,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        authorization: str | None = Header(default=None),
    ):
        def operation(repository):
            value = repository.get_definition(
                tenant_id=tenant_id, definition_id=definition_id
            )
            if value is None:
                raise _not_found("Catalog definition was not found")
            return value

        return _call(
            request,
            authorization,
            "eos_electronic_approval_catalog",
            operation,
        )

    @app.post(
        "/internal/v1/electronic-approval/documents",
        response_model=None,
        operation_id="GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.CREATE",
    )
    def create_document(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        def operation(repository):
            handled, result = _cancellation_command(request, authorization, tenant_id, subject_id, "create", payload)
            if handled:
                return result
            return repository.create_draft(_revision_input(tenant_id, subject_id, payload, company_id=_company_id(request, tenant_id, payload)))
        return _call(
            request,
            authorization,
            "eos_electronic_approval_documents",
            operation,
            status_code=201,
        )

    @app.get(
        "/internal/v1/electronic-approval/documents",
        response_model=None,
        operation_id="GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.LIST",
    )
    def list_documents(
        request: Request,
        states: Annotated[list[str] | None, Query()] = None,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        def operation(repository):
            items = repository.list_owner(tenant_id=tenant_id, owner_subject_id=subject_id, states=states)
            if any(item["document_type_code"] == "HR.LEAVE.CANCEL" for item in items):
                response = _cancellation_read(request, authorization, tenant_id, subject_id)
                if isinstance(response, JSONResponse):
                    return response
                if not response:
                    items = [item for item in items if item["document_type_code"] != "HR.LEAVE.CANCEL"]
                else:
                    items = [item for item in items if item["document_type_code"] != "HR.LEAVE.CANCEL" or item["company_id"] == response]
            return {"schema_version": "eos_ea_document_list.v1", "items": items}
        return _call(
            request,
            authorization,
            "eos_electronic_approval_documents",
            operation,
        )

    @app.get(
        "/internal/v1/electronic-approval/documents/{document_id}",
        response_model=None,
        operation_id="GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.GET",
    )
    def get_document(
        document_id: str,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        def operation(repository):
            value = repository.get_owner(
                tenant_id=tenant_id,
                document_id=document_id,
                owner_subject_id=subject_id,
            )
            if value is None:
                raise _not_found("Electronic approval document was not found")
            if value["document_type_code"] == "HR.LEAVE.CANCEL":
                response = _cancellation_read(request, authorization, tenant_id, subject_id)
                if isinstance(response, JSONResponse):
                    return response
                if not response or value["company_id"] != response:
                    raise ElectronicApprovalApiError("Current cancellation read authority denied", status_code=403)
            return value

        return _call(
            request,
            authorization,
            "eos_electronic_approval_documents",
            operation,
        )

    @app.patch(
        "/internal/v1/electronic-approval/documents/{document_id}",
        response_model=None,
        operation_id="GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.REVISE",
    )
    def revise_document(
        document_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        def operation(repository):
            handled, result = _cancellation_command(request, authorization, tenant_id, subject_id, "revise", payload, document_id)
            if handled:
                return result
            return repository.revise_draft(_revision_input(tenant_id, subject_id, {**payload, "document_id": document_id}, company_id=_company_id(request, tenant_id, payload)),
                expected_version=_positive_int("expected_version", payload.get("expected_version")), expected_revision=_positive_int("expected_revision", payload.get("expected_revision")), actor_subject_id=subject_id)
        return _call(
            request,
            authorization,
            "eos_electronic_approval_documents",
            operation,
        )

    @app.post(
        "/internal/v1/electronic-approval/documents/{document_id}:preview-approval",
        response_model=None,
        operation_id="GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.PREVIEW_APPROVAL",
    )
    def preview_approval(
        document_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        def operation(service):
            handled, result = _cancellation_command(request, authorization, tenant_id, subject_id, "approval_preview", payload, document_id)
            if handled:
                return result
            return service.preview(tenant_id=tenant_id, document_id=document_id, owner_subject_id=subject_id, effective_at=_instant(payload.get("effective_at")))
        return _call(
            request,
            authorization,
            "eos_electronic_approval_workflow",
            operation,
        )

    @app.post(
        "/internal/v1/electronic-approval/documents/{document_id}:select-approval-line",
        response_model=None,
        operation_id="GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.SELECT_APPROVAL_LINE",
    )
    def select_approval_line(
        document_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        def operation(service):
            documents = getattr(request.app.state, "eos_electronic_approval_documents", None)
            doc = None if documents is None else documents.get_owner(tenant_id=tenant_id, document_id=document_id, owner_subject_id=subject_id)
            if doc is not None and doc["document_type_code"] == "HR.LEAVE.CANCEL":
                raise ElectronicApprovalApiError("Use typed cancellation preview", status_code=409)
            preview = service.preview(
                tenant_id=tenant_id,
                document_id=document_id,
                owner_subject_id=subject_id,
                effective_at=_instant(payload.get("effective_at")),
            )
            return service.select_line(
                preview=preview,
                preview_hash=str(payload.get("preview_hash", "")),
                revision_no=_positive_int(
                    "revision_no", payload.get("revision_no")
                ),
                selected_approvers=_object_list(
                    "selected_approvers", payload.get("selected_approvers")
                ),
            )

        return _call(
            request,
            authorization,
            "eos_electronic_approval_workflow",
            operation,
        )

    @app.post(
        "/internal/v1/electronic-approval/documents/{document_id}:submit",
        response_model=None,
        operation_id="GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.SUBMIT",
    )
    def submit_document(
        document_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        def operation(service):
            handled, result = _cancellation_command(request, authorization, tenant_id, subject_id, "submit", payload, document_id)
            if handled:
                return result
            return service.submit(tenant_id=tenant_id, document_id=document_id, owner_subject_id=subject_id,
                expected_version=_positive_int("expected_version", payload.get("expected_version")), expected_revision=_positive_int("expected_revision", payload.get("expected_revision")),
                content_hash=str(payload.get("content_hash", "")), effective_at=_instant(payload.get("effective_at")), preview_hash=str(payload.get("preview_hash", "")),
                selected_approvers=_object_list("selected_approvers", payload.get("selected_approvers")))
        return _call(
            request,
            authorization,
            "eos_electronic_approval_workflow",
            operation,
        )

    @app.post(
        "/internal/v1/electronic-approval/documents/{document_id}:cancel",
        response_model=None,
        operation_id="GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.CANCEL",
    )
    def cancel_document(
        document_id: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        def operation(repository):
            handled, result = _cancellation_command(request, authorization, tenant_id, subject_id, "cancel", payload, document_id)
            if handled:
                return result
            return repository.cancel_draft(tenant_id=tenant_id, document_id=document_id, owner_subject_id=subject_id, expected_version=_positive_int("expected_version", payload.get("expected_version")))
        return _call(
            request,
            authorization,
            "eos_electronic_approval_documents",
            operation,
        )


class ElectronicApprovalApiError(ValueError):
    def __init__(self, detail: str, *, status_code: int = 422) -> None:
        self.error_code = "EOS_EA_API_INVALID"
        self.detail = detail
        self.status_code = status_code
        self.retryable = False
        super().__init__(detail)


def _call(
    request: Request,
    authorization: str | None,
    state_name: str,
    operation: Callable[[Any], Any],
    *,
    status_code: int = 200,
):
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-eos",
        required_scopes=(DEFAULT_SERVICE_SCOPE,),
        route_class="WRITE" if request.method != "GET" else "READ",
    )
    if isinstance(admitted, JSONResponse):
        return admitted
    target = getattr(request.app.state, state_name, None)
    if target is None:
        return problem_response(
            request,
            status_code=503,
            error_code="EOS_EA_SERVICE_UNAVAILABLE",
            title="EOS electronic approval service unavailable",
            detail="Electronic approval persistence or authority is unavailable.",
            retryable=True,
        )
    from .hr_leave_cancellation_basis import EosHrLeaveBasisError
    try:
        result = operation(target)
    except (
        ElectronicApprovalApiError,
        EosElectronicApprovalCatalogError,
        EosElectronicApprovalDocumentError,
        ElectronicApprovalWorkflowError,
        EosHrLeaveBasisError,
    ) as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="EOS electronic approval request failed",
            detail=exc.detail,
            retryable=exc.retryable,
        )
    except (ValueError, KeyError, TypeError):
        return problem_response(request, status_code=422, error_code="EOS_EA_COMMAND_INVALID", title="Invalid electronic document command", detail="Typed document input is invalid", retryable=False)
    if isinstance(result, JSONResponse):
        return result
    return JSONResponse(jsonable_encoder(result), status_code=status_code, headers={"Cache-Control": "no-store"})


def _cancellation_command(request, authorization, tenant, actor, method, payload, document_id=None):
    from nex_runtime.hr_leave_cancellation_contracts import (
        CANCELLATION_OPERATION,
        CANCELLATION_SCOPE,
    )
    if document_id is None:
        catalog = getattr(request.app.state, "eos_electronic_approval_catalog", None)
        value = None if catalog is None else catalog.get_definition(tenant_id=tenant, definition_id=str(payload.get("definition_id", "")))
    else:
        documents = getattr(request.app.state, "eos_electronic_approval_documents", None)
        value = None if documents is None else documents.get_owner(tenant_id=tenant, document_id=document_id, owner_subject_id=actor)
    if value is None or value["document_type_code"] != CANCELLATION_OPERATION:
        return False, None
    from .hr_leave_cancellation_api import admit_cancellation_caller
    admitted = admit_cancellation_caller(request, authorization, CANCELLATION_SCOPE)
    if isinstance(admitted, JSONResponse):
        return True, admitted
    entry = getattr(request.app.state, "eos_hr_cancellation_entry", None)
    if entry is None:
        raise ElectronicApprovalApiError("Cancellation owner dependencies unavailable", status_code=503)
    args = {"tenant_id": tenant, "actor_subject_id": actor, "payload": payload}
    if document_id is not None:
        args["document_id"] = document_id
    return True, getattr(entry, method)(**args)


def _cancellation_read(request, authorization, tenant, actor):
    from nex_runtime.hr_leave_cancellation_contracts import CANCELLATION_SCOPE

    from .hr_leave_cancellation_api import admit_cancellation_caller
    from .hr_leave_cancellation_basis import EosHrLeaveBasisError
    admitted = admit_cancellation_caller(request, authorization, CANCELLATION_SCOPE)
    if isinstance(admitted, JSONResponse):
        return admitted
    entry = getattr(request.app.state, "eos_hr_cancellation_entry", None)
    if entry is None:
        raise ElectronicApprovalApiError("Cancellation owner unavailable", status_code=503)
    try:
        company, _ = entry.current(tenant, actor, CANCELLATION_SCOPE)
    except EosHrLeaveBasisError as exc:
        if exc.status_code == 403:
            return False
        raise
    return company


def _revision_input(
    tenant_id: str,
    subject_id: str,
    payload: dict[str, Any],
    *,
    company_id: str,
) -> ElectronicApprovalDocumentRevisionInput:
    return ElectronicApprovalDocumentRevisionInput(
        tenant_id=tenant_id,
        document_id=str(payload.get("document_id", "")),
        revision_id=str(payload.get("revision_id", "")),
        definition_id=str(payload.get("definition_id", "")),
        company_id=company_id,
        owner_subject_id=subject_id,
        title=str(payload.get("title", "")),
        payload=_mapping("payload", payload.get("payload")),
        project_code=_optional_text(payload.get("project_code")),
        attachment_manifest=_object_list(
            "attachment_manifest", payload.get("attachment_manifest", [])
        ),
    )


def _company_id(request: Request, tenant_id: str, payload: dict[str, Any]) -> str:
    company_id = payload.get("company_id")
    if isinstance(company_id, str) and company_id.strip():
        return company_id.strip()
    company_code = payload.get("company_code")
    if not isinstance(company_code, str) or not company_code.strip():
        raise _invalid("company_code is required")
    repository = getattr(request.app.state, "eos_legal_entities", None)
    if repository is None:
        raise ElectronicApprovalApiError(
            "LegalEntity resolver is unavailable", status_code=503
        )
    company = repository.resolve_active_legal_entity(
        tenant_id=tenant_id,
        selector_kind="CODE",
        selector_value=company_code.strip(),
        effective_on=datetime.now().date(),
    )
    if company is None:
        raise _invalid("company_code does not resolve to an active LegalEntity")
    return str(company["company_id"])


def _instant(value: object) -> datetime:
    if not isinstance(value, str):
        raise _invalid("effective_at must be an ISO timestamp")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise _invalid("effective_at must be an ISO timestamp") from exc
    if result.tzinfo is None:
        raise _invalid("effective_at must include timezone")
    return result


def _positive_int(field: str, value: object) -> int:
    if isinstance(value, bool):
        raise _invalid(f"{field} must be a positive integer")
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(f"{field} must be a positive integer") from exc
    if result <= 0:
        raise _invalid(f"{field} must be a positive integer")
    return result


def _mapping(field: str, value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _invalid(f"{field} must be an object")
    return value


def _object_list(field: str, value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise _invalid(f"{field} must be an array of objects")
    return value


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise _invalid("project_code must be a non-empty string")
    return value.strip()


def _invalid(detail: str) -> ElectronicApprovalApiError:
    return ElectronicApprovalApiError(detail)


def _not_found(detail: str) -> ElectronicApprovalApiError:
    return ElectronicApprovalApiError(detail, status_code=404)


__all__ = ["register_electronic_approval_routes"]
