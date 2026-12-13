from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)

from .project_application_approvals import EosProjectApplicationApprovalError
from .project_applications import (
    EosProjectApplicationError,
    ProjectApplicationDraft,
    ProjectApplicationMember,
)
from .project_initial_budget_detail_admission import (
    EosProjectInitialBudgetDetailAdmissionError,
)


def register_project_application_routes(app: FastAPI) -> None:
    @app.get(
        "/internal/v2/project-applications",
        response_model=None,
        operation_id="PROJECT.APPLICATION.LIST",
    )
    def list_project_applications(
        request: Request,
        state: str | None = None,
        view: str | None = None,
        cursor: str | None = None,
        limit: int = 50,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        requester_subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        if view == "BUDGET_DETAIL_REVIEW":
            return _call(
                request,
                authorization,
                lambda service: service.list_budget_detail_reviews(
                    tenant_id=tenant_id,
                    requester_subject_id=requester_subject_id,
                    cursor=cursor,
                    limit=limit,
                ),
            )
        if view is not None:
            return problem_response(
                request,
                status_code=422,
                error_code="EOS_PROJECT_APPLICATION_VIEW_INVALID",
                title="EOS Project application list failed",
                detail="Unsupported Project application list view",
                retryable=False,
            )
        return _call(
            request,
            authorization,
            lambda service: service.list_applications(
                tenant_id=tenant_id,
                requester_subject_id=requester_subject_id,
                state=state,
                cursor=cursor,
                limit=limit,
            ),
        )

    @app.get(
        "/internal/v2/project-application-references/legal-entities",
        response_model=None,
        operation_id="PROJECT.COMPANY_REFERENCE.LIST",
    )
    def list_project_application_company_references(
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        requester_subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service: service.list_company_references(
                tenant_id=tenant_id,
                requester_subject_id=requester_subject_id,
            ),
        )

    @app.get(
        "/internal/v2/project-application-references/directory-contexts",
        response_model=None,
        operation_id="PROJECT.DIRECTORY_CONTEXT.LIST",
    )
    def list_project_application_directory_contexts(
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        requester_subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service: service.list_directory_contexts(
                tenant_id=tenant_id,
                requester_subject_id=requester_subject_id,
            ),
        )

    @app.post(
        "/internal/v2/project-applications",
        response_model=None,
        operation_id="PROJECT.APPLICATION.CREATE",
    )
    def create_project_application(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        requester_subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service: service.create_draft(
                _draft(tenant_id, requester_subject_id, payload),
                requester_subject_id=requester_subject_id,
            ),
            created_status=201,
        )

    @app.patch(
        "/internal/v2/project-applications/{project_request_code}",
        response_model=None,
        operation_id="PROJECT.APPLICATION.REVISE",
    )
    def revise_project_application(
        project_request_code: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        requester_subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service: _revise(
                service,
                tenant_id=tenant_id,
                requester_subject_id=requester_subject_id,
                project_request_code=project_request_code,
                payload=payload,
            ),
        )

    @app.post(
        "/internal/v2/project-applications/{project_request_code}:submit",
        response_model=None,
        operation_id="PROJECT.APPLICATION.SUBMIT",
    )
    def submit_project_application(
        project_request_code: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        requester_subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service: service.submit(
                tenant_id=tenant_id,
                project_request_code=project_request_code,
                expected_version=_positive_int(
                    "expected_version", payload.get("expected_version")
                ),
                requester_subject_id=requester_subject_id,
            ),
        )

    @app.post(
        "/internal/v2/project-applications/{project_request_code}:request-approval",
        response_model=None,
        operation_id="PROJECT.APPLICATION.REQUEST_APPROVAL",
    )
    def request_project_application_approval(
        project_request_code: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        requester_subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _approval_call(
            request,
            authorization,
            lambda service: service.request_approval(
                tenant_id=tenant_id,
                project_request_code=project_request_code,
                approval_policy_id=(
                    str(payload["approval_policy_id"])
                    if payload.get("approval_policy_id") is not None
                    else None
                ),
                expected_version=payload.get("expected_version"),
                requester_subject_id=requester_subject_id,
                expert_advisory_evidence=payload.get("expert_advisory_evidence"),
            ),
        )

    @app.get(
        "/internal/v2/project-applications/{project_request_code}/approval-review-display",
        response_model=None,
        operation_id="PROJECT.APPLICATION.APPROVAL_REVIEW_DISPLAY",
    )
    def get_project_application_approval_review_display(
        project_request_code: str,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _approval_call(
            request,
            authorization,
            lambda service: service.get_review_display(
                tenant_id=tenant_id,
                project_request_code=project_request_code,
            ),
        )

    @app.post(
        "/internal/v2/project-applications/{project_request_code}:admit-budget-detail",
        response_model=None,
        operation_id="FINANCE.PROJECT_INITIAL_BUDGET.DETAIL_ADMIT",
    )
    def admit_project_initial_budget_detail(
        project_request_code: str,
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        requester_subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        budget_intent = payload.get("budget_intent")
        if not isinstance(budget_intent, dict) or set(payload) != {"budget_intent"}:
            return problem_response(
                request,
                status_code=422,
                error_code="EOS_PROJECT_INITIAL_BUDGET_DETAIL_INVALID",
                title="EOS initial Budget detail admission failed",
                detail="budget_intent is the only admitted command field",
                retryable=False,
            )
        return _detail_admission_call(
            request,
            authorization,
            lambda service: service.admit(
                tenant_id=tenant_id,
                project_request_code=project_request_code,
                detailed_budget_intent=budget_intent,
                admitted_by=requester_subject_id,
            ),
        )

    @app.post(
        "/internal/v2/project-application-rejection-receipts:resolve",
        response_model=None,
        operation_id="PROJECT.APPLICATION.REJECTION_RECEIPT.RESOLVE",
    )
    def resolve_project_application_rejection_receipts(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        requester_subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        codes = payload.get("project_request_codes")
        if not isinstance(codes, list) or not all(
            isinstance(value, str) for value in codes
        ):
            return problem_response(
                request,
                status_code=422,
                error_code="EOS_PROJECT_APPLICATION_APPROVAL_INVALID",
                title="EOS Project application approval failed",
                detail="project_request_codes must be a list of strings",
            )
        return _approval_call(
            request,
            authorization,
            lambda service: service.resolve_requester_rejection_receipts(
                tenant_id=tenant_id,
                requester_subject_id=requester_subject_id,
                project_request_codes=codes,
            ),
        )

    @app.get(
        "/internal/v2/project-applications/{project_request_code}",
        response_model=None,
        operation_id="PROJECT.APPLICATION.GET",
    )
    def get_project_application(
        project_request_code: str,
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        requester_subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service: service.get_application(
                tenant_id=tenant_id,
                project_request_code=project_request_code,
                requester_subject_id=requester_subject_id,
            ),
        )

    @app.get(
        "/internal/v2/projects:resolve",
        response_model=None,
        operation_id="PROJECT.PROJECT.RESOLVE",
    )
    def resolve_project_code(
        project_code: str,
        request: Request,
        active_only: bool = False,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        requester_subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        return _call(
            request,
            authorization,
            lambda service: service.resolve_project(
                tenant_id=tenant_id,
                project_code=project_code,
                requester_subject_id=requester_subject_id,
                active_only=active_only,
            ),
        )


def _revise(
    service,
    *,
    tenant_id: str,
    requester_subject_id: str,
    project_request_code: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    current = service.get_application(
        tenant_id=tenant_id,
        project_request_code=project_request_code,
        requester_subject_id=requester_subject_id,
    )
    application_id = current["application_id"]
    return service.revise_draft(
        _draft(
            tenant_id,
            requester_subject_id,
            {**current["payload"], **payload, "application_id": application_id},
        ),
        expected_version=_positive_int(
            "expected_version", payload.get("expected_version")
        ),
        requester_subject_id=requester_subject_id,
    )


def _draft(
    tenant_id: str, requester_subject_id: str, payload: dict[str, Any]
) -> ProjectApplicationDraft:
    return ProjectApplicationDraft(
        tenant_id=tenant_id,
        application_id=str(payload.get("application_id", "")),
        purpose_type=str(payload.get("purpose_type", "")),
        applicant_subject_id=requester_subject_id,
        name=str(payload.get("name", "")),
        project_owner_subject_id=requester_subject_id,
        project_manager_subject_id=str(payload.get("project_manager_subject_id", "")),
        initial_members=_initial_members(payload.get("initial_members", [])),
        reference_subject_ids=_reference_subject_ids(
            payload.get("reference_subject_ids", [])
        ),
        parent_project_id=None,
        nvt_project_id=None,
        company_id=None,
        start_date=_optional_date("start_date", payload.get("start_date")),
        end_date=_optional_date("end_date", payload.get("end_date")),
        currency=str(payload.get("currency", "KRW")),
        overview=str(payload.get("overview", "")),
        attachment_manifest=payload.get("attachment_manifest"),
        budget_intent=payload.get("budget_intent"),
    )


def _initial_members(value: object) -> tuple[ProjectApplicationMember, ...]:
    if not isinstance(value, list):
        raise EosProjectApplicationError(
            "EOS_PROJECT_APPLICATION_INVALID",
            "initial_members must be an array",
            status_code=422,
        )
    result: list[ProjectApplicationMember] = []
    for item in value:
        if not isinstance(item, dict):
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_INVALID",
                "initial_members entries must be objects",
                status_code=422,
            )
        result.append(
            ProjectApplicationMember(
                subject_id=str(item.get("subject_id", "")),
                member_role=str(item.get("member_role", "MEMBER")),
            )
        )
    return tuple(result)


def _reference_subject_ids(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise EosProjectApplicationError(
            "EOS_PROJECT_APPLICATION_INVALID",
            "reference_subject_ids must be an array of strings",
            status_code=422,
        )
    return tuple(value)


def _call(
    request: Request,
    authorization: str | None,
    operation: Callable,
    *,
    created_status: int | None = None,
):
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-eos",
        required_scopes=(DEFAULT_SERVICE_SCOPE,),
    )
    if isinstance(admitted, JSONResponse):
        return admitted
    service = getattr(request.app.state, "eos_project_application_service", None)
    if service is None:
        return problem_response(
            request,
            status_code=503,
            error_code="EOS_PROJECT_APPLICATION_UNAVAILABLE",
            title="EOS Project application unavailable",
            detail="Project application dependencies are not configured",
            retryable=True,
            type_uri=(
                "https://nex-platform.local/problems/"
                "eos-project-application-unavailable"
            ),
        )
    try:
        result = operation(service)
    except EosProjectApplicationError as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="EOS Project application failed",
            detail=exc.detail,
            retryable=exc.retryable,
            type_uri=(
                "https://nex-platform.local/problems/eos-project-application-failed"
            ),
        )
    status = created_status if created_status is not None else 200
    return JSONResponse(result, status_code=status)


def _approval_call(
    request: Request,
    authorization: str | None,
    operation: Callable,
):
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-eos",
        required_scopes=(DEFAULT_SERVICE_SCOPE,),
    )
    if isinstance(admitted, JSONResponse):
        return admitted
    service = getattr(
        request.app.state, "eos_project_application_approval_service", None
    )
    if service is None:
        return problem_response(
            request,
            status_code=503,
            error_code="EOS_PROJECT_APPLICATION_APPROVAL_UNAVAILABLE",
            title="EOS Project application approval unavailable",
            detail="Project application committee dependencies are not configured",
            retryable=True,
        )
    try:
        result = operation(service)
    except EosProjectApplicationApprovalError as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="EOS Project application approval failed",
            detail=exc.detail,
            retryable=exc.retryable,
        )
    return JSONResponse(result, status_code=200)


def _detail_admission_call(
    request: Request,
    authorization: str | None,
    operation: Callable,
):
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-eos",
        required_scopes=(DEFAULT_SERVICE_SCOPE,),
    )
    if isinstance(admitted, JSONResponse):
        return admitted
    service = getattr(
        request.app.state,
        "eos_project_initial_budget_detail_admission_service",
        None,
    )
    if service is None:
        return problem_response(
            request,
            status_code=503,
            error_code="EOS_PROJECT_INITIAL_BUDGET_DETAIL_UNAVAILABLE",
            title="EOS initial Budget detail admission unavailable",
            detail="Initial Budget detail dependencies are not configured",
            retryable=True,
        )
    try:
        return JSONResponse(operation(service), status_code=200)
    except EosProjectInitialBudgetDetailAdmissionError as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="EOS initial Budget detail admission failed",
            detail=exc.detail,
            retryable=exc.retryable,
        )


def _optional_string(value: object) -> str | None:
    return None if value is None else str(value)


def _optional_date(field_name: str, value: object) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise EosProjectApplicationError(
            "EOS_PROJECT_APPLICATION_INVALID",
            f"{field_name} must be an ISO date",
            status_code=422,
        )
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise EosProjectApplicationError(
            "EOS_PROJECT_APPLICATION_INVALID",
            f"{field_name} must be an ISO date",
            status_code=422,
        ) from exc


def _positive_int(field_name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise EosProjectApplicationError(
            "EOS_PROJECT_APPLICATION_INVALID",
            f"{field_name} must be a positive integer",
            status_code=422,
        )
    return value
