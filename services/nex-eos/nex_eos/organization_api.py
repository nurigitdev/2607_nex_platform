from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
)

from .approver_resolution import (
    EosApproverResolutionError,
    EosApproverResolutionService,
)
from .organization import (
    EosOrganizationError,
    OrganizationMembershipInput,
    OrgUnitInput,
    PositionAssignmentInput,
    PositionInput,
    SqlAlchemyEosOrganizationRepository,
)

EOS_TENANT_ORGANIZATION_READ_SCOPE = "tenant:organization:read"
EOS_TENANT_ORGANIZATION_ADMIN_SCOPE = "tenant:organization:admin"
_FEDERATED_CONTEXT_HEADER = "X-NEX-Federated-Operator-Context"


def register_organization_routes(app: FastAPI) -> None:
    @app.get(
        "/internal/v1/organization/subject-company-context",
        response_model=None,
    )
    def resolve_subject_company_context(
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        subject_id: str = Header(alias="X-NeX-Subject-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = admit_service_token_from_request(
            request,
            authorization,
            expected_audience="nex-eos",
            required_scopes=(DEFAULT_SERVICE_SCOPE,),
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            context = repository.resolve_subject_company_context(
                tenant_id=tenant_id,
                subject_id=subject_id,
                effective_at=datetime.now(UTC),
            )
            return {
                "response_schema_version": "eos.subject-company-context.v1",
                "context": context,
            }
        except EosOrganizationError as exc:
            return _organization_problem(request, exc)

    @app.post(
        "/internal/v1/organization/approver-resolutions",
        response_model=None,
    )
    def resolve_approver(
        payload: dict[str, Any],
        request: Request,
        tenant_id: str = Header(alias="X-NeX-Tenant-Id"),
        authorization: str | None = Header(default=None),
    ):
        admitted = admit_service_token_from_request(
            request,
            authorization,
            expected_audience="nex-eos",
            required_scopes=(DEFAULT_SERVICE_SCOPE,),
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        service: EosApproverResolutionService | None = getattr(
            request.app.state, "eos_approver_resolution_service", None
        )
        if service is None:
            return problem_response(
                request,
                status_code=503,
                error_code="EOS_APPROVER_RESOLUTION_UNAVAILABLE",
                title="EOS approver resolution unavailable",
                detail="EOS Organization dependencies are not configured.",
                retryable=True,
                type_uri=(
                    "https://nex-platform.local/problems/"
                    "eos-approver-resolution-unavailable"
                ),
            )
        try:
            return service.resolve(payload, tenant_id=tenant_id)
        except EosApproverResolutionError as exc:
            return problem_response(
                request,
                status_code=exc.status_code,
                error_code=exc.error_code,
                title="EOS approver resolution failed",
                detail=exc.detail,
                retryable=exc.retryable,
                type_uri=(
                    "https://nex-platform.local/problems/"
                    "eos-approver-resolution-failed"
                ),
            )

    @app.get(
        "/internal/v1/admin/tenants/{tenant_id}/organization",
        response_model=None,
    )
    def organization_snapshot(
        tenant_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        admitted = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=EOS_TENANT_ORGANIZATION_READ_SCOPE,
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            return {
                "response_schema_version": "eos_organization_administration.v1",
                **repository.organization_snapshot(tenant_id=tenant_id),
            }
        except EosOrganizationError as exc:
            return _organization_problem(request, exc)

    @app.post(
        "/internal/v1/admin/tenants/{tenant_id}/organization/units",
        response_model=None,
        status_code=201,
    )
    def create_org_unit(
        tenant_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        admitted = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=EOS_TENANT_ORGANIZATION_ADMIN_SCOPE,
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            result = repository.create_org_unit(
                OrgUnitInput(
                    tenant_id=tenant_id,
                    org_unit_id=_required(payload, "org_unit_id"),
                    org_unit_code=_required(payload, "org_unit_code"),
                    name=_required(payload, "name"),
                    org_unit_type=_required(payload, "org_unit_type"),
                    parent_org_unit_id=_optional(payload, "parent_org_unit_id"),
                    effective_from=_timestamp(payload.get("effective_from")),
                ),
                actor_subject_id=admitted["subject_id"],
                **_request_lineage(request),
            )
            return _created("ORG_UNIT_CREATE", result)
        except EosOrganizationError as exc:
            return _organization_problem(request, exc)

    @app.patch(
        "/internal/v1/admin/tenants/{tenant_id}/organization/units/{org_unit_id}",
        response_model=None,
    )
    def revise_org_unit(
        tenant_id: str,
        org_unit_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        admitted = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=EOS_TENANT_ORGANIZATION_ADMIN_SCOPE,
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            result = repository.revise_org_unit(
                tenant_id=tenant_id,
                org_unit_id=org_unit_id,
                expected_version=_positive_int(payload.get("expected_version")),
                name=_optional(payload, "name"),
                parent_org_unit_id=_optional(payload, "parent_org_unit_id"),
                status=_optional(payload, "status"),
                actor_subject_id=admitted["subject_id"],
                **_request_lineage(request),
            )
            return _created("ORG_UNIT_REVISE", result)
        except EosOrganizationError as exc:
            return _organization_problem(request, exc)

    @app.post(
        "/internal/v1/admin/tenants/{tenant_id}/organization/positions",
        response_model=None,
        status_code=201,
    )
    def create_position(
        tenant_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        admitted = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=EOS_TENANT_ORGANIZATION_ADMIN_SCOPE,
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            result = repository.create_position(
                PositionInput(
                    tenant_id=tenant_id,
                    position_id=_required(payload, "position_id"),
                    position_type=_required(payload, "position_type"),
                    org_unit_id=_required(payload, "org_unit_id"),
                )
            )
            return _created("POSITION_CREATE", result)
        except EosOrganizationError as exc:
            return _organization_problem(request, exc)

    @app.post(
        "/internal/v1/admin/tenants/{tenant_id}/organization/memberships",
        response_model=None,
        status_code=201,
    )
    def assign_membership(
        tenant_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        admitted = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=EOS_TENANT_ORGANIZATION_ADMIN_SCOPE,
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            result = repository.assign_membership(
                OrganizationMembershipInput(
                    tenant_id=tenant_id,
                    org_membership_id=_required(payload, "org_membership_id"),
                    org_unit_id=_required(payload, "org_unit_id"),
                    principal_ref=_principal_ref(payload.get("principal_ref")),
                    membership_kind=str(
                        payload.get("membership_kind") or "PRIMARY"
                    ),
                    effective_from=_timestamp(payload.get("effective_from")),
                ),
                actor_subject_id=admitted["subject_id"],
                **_request_lineage(request),
            )
            return _created("ORG_MEMBERSHIP_ASSIGN", result)
        except EosOrganizationError as exc:
            return _organization_problem(request, exc)

    @app.patch(
        "/internal/v1/admin/tenants/{tenant_id}/organization/memberships/"
        "{org_membership_id}/lifecycle",
        response_model=None,
    )
    def transition_membership(
        tenant_id: str,
        org_membership_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        admitted = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=EOS_TENANT_ORGANIZATION_ADMIN_SCOPE,
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            result = repository.transition_membership(
                tenant_id=tenant_id,
                org_membership_id=org_membership_id,
                expected_version=_positive_int(payload.get("expected_version")),
                status=_required(payload, "status"),
                actor_subject_id=admitted["subject_id"],
                **_request_lineage(request),
            )
            return _created("ORG_MEMBERSHIP_TRANSITION", result)
        except EosOrganizationError as exc:
            return _organization_problem(request, exc)

    @app.post(
        "/internal/v1/admin/tenants/{tenant_id}/organization/position-assignments",
        response_model=None,
        status_code=201,
    )
    def assign_position(
        tenant_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        admitted = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=EOS_TENANT_ORGANIZATION_ADMIN_SCOPE,
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            result = repository.assign_position(
                PositionAssignmentInput(
                    tenant_id=tenant_id,
                    position_assignment_id=_required(
                        payload, "position_assignment_id"
                    ),
                    position_id=_required(payload, "position_id"),
                    principal_ref=_principal_ref(payload.get("principal_ref")),
                    effective_from=_timestamp(payload.get("effective_from")),
                ),
                actor_subject_id=admitted["subject_id"],
                **_request_lineage(request),
            )
            return _created("POSITION_ASSIGN", result)
        except EosOrganizationError as exc:
            return _organization_problem(request, exc)

    @app.patch(
        "/internal/v1/admin/tenants/{tenant_id}/organization/"
        "position-assignments/{position_assignment_id}/lifecycle",
        response_model=None,
    )
    def transition_position_assignment(
        tenant_id: str,
        position_assignment_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        admitted = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=EOS_TENANT_ORGANIZATION_ADMIN_SCOPE,
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            result = repository.transition_position_assignment(
                tenant_id=tenant_id,
                position_assignment_id=position_assignment_id,
                expected_version=_positive_int(payload.get("expected_version")),
                status=_required(payload, "status"),
                actor_subject_id=admitted["subject_id"],
                **_request_lineage(request),
            )
            return _created("POSITION_ASSIGNMENT_TRANSITION", result)
        except EosOrganizationError as exc:
            return _organization_problem(request, exc)


def _admit_admin(
    request: Request,
    authorization: str | None,
    encoded_context: str | None,
    *,
    tenant_id: str,
    required_scope: str,
) -> dict[str, Any] | JSONResponse:
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-eos",
        required_scopes=(DEFAULT_SERVICE_SCOPE,),
    )
    if isinstance(admitted, JSONResponse):
        return admitted
    if admitted.service_id != "nex-ae-api":
        return problem_response(
            request,
            status_code=403,
            error_code="EOS_ORGANIZATION_CALLER_DENIED",
            title="Organization administration denied",
            detail="Only the AE administration facade may manage organization data.",
            retryable=False,
        )
    try:
        context = _decode_context(encoded_context)
    except ValueError as exc:
        return problem_response(
            request,
            status_code=403,
            error_code="EOS_ORGANIZATION_CONTEXT_INVALID",
            title="Organization administration denied",
            detail=str(exc),
            retryable=False,
        )
    if context["tenant_id"] != tenant_id or required_scope not in context["scopes"]:
        return problem_response(
            request,
            status_code=403,
            error_code="EOS_ORGANIZATION_AUTHORITY_DENIED",
            title="Organization administration denied",
            detail="Tenant-bound organization authority is missing or mismatched.",
            retryable=False,
        )
    return context


def _decode_context(value: str | None) -> dict[str, Any]:
    if not value:
        raise ValueError("Federated operator context is required.")
    try:
        padded = value + "=" * (-len(value) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Federated operator context is invalid.") from exc
    if not isinstance(payload, dict):
        raise ValueError("Federated operator context is invalid.")
    tenant_id = str(payload.get("tenant_id") or "").strip()
    subject_id = str(payload.get("subject_id") or "").strip()
    scopes = payload.get("scopes")
    if not tenant_id or not subject_id or not isinstance(scopes, list):
        raise ValueError("Federated operator context is incomplete.")
    return {
        "tenant_id": tenant_id,
        "subject_id": subject_id,
        "scopes": frozenset(str(item) for item in scopes),
    }


def _request_lineage(request: Request) -> dict[str, str | None]:
    correlation_id = (
        request.headers.get("X-NeX-Correlation-Id")
        or request.headers.get("X-Request-ID")
    )
    return {
        "correlation_id": correlation_id,
        "causation_id": request.headers.get("X-NeX-Causation-Id")
        or correlation_id,
    }


def _repository(
    request: Request,
) -> SqlAlchemyEosOrganizationRepository | JSONResponse:
    repository = getattr(request.app.state, "eos_organization", None)
    if isinstance(repository, SqlAlchemyEosOrganizationRepository):
        return repository
    return problem_response(
        request,
        status_code=503,
        error_code="EOS_ORGANIZATION_UNAVAILABLE",
        title="Organization administration unavailable",
        detail="EOS organization persistence is not configured.",
        retryable=True,
    )


def _organization_problem(request: Request, exc: EosOrganizationError):
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="Organization administration failed",
        detail=exc.detail,
        retryable=exc.status_code >= 500,
    )


def _created(operation: str, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "response_schema_version": "eos_organization_administration.v1",
        "operation": operation,
        "result": result,
    }


def _required(payload: dict[str, Any], field: str) -> str:
    value = str(payload.get(field) or "").strip()
    if not value:
        raise EosOrganizationError(
            "EOS_ORGANIZATION_INVALID", f"{field} is required", status_code=422
        )
    return value


def _optional(payload: dict[str, Any], field: str) -> str | None:
    value = payload.get(field)
    if value is None:
        return None
    normalized = str(value).strip()
    return normalized or None


def _positive_int(value: object) -> int:
    if isinstance(value, bool):
        raise EosOrganizationError(
            "EOS_ORGANIZATION_INVALID",
            "expected_version must be a positive integer",
            status_code=422,
        )
    try:
        normalized = int(value)
    except (TypeError, ValueError) as exc:
        raise EosOrganizationError(
            "EOS_ORGANIZATION_INVALID",
            "expected_version must be a positive integer",
            status_code=422,
        ) from exc
    if normalized < 1:
        raise EosOrganizationError(
            "EOS_ORGANIZATION_INVALID",
            "expected_version must be a positive integer",
            status_code=422,
        )
    return normalized


def _timestamp(value: object) -> datetime:
    if value is None:
        return datetime.now(UTC)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise EosOrganizationError(
            "EOS_ORGANIZATION_INVALID",
            "effective_from must be an ISO-8601 timestamp",
            status_code=422,
        ) from exc
    if parsed.tzinfo is None:
        raise EosOrganizationError(
            "EOS_ORGANIZATION_INVALID",
            "effective_from must include a timezone",
            status_code=422,
        )
    return parsed


def _principal_ref(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        raise EosOrganizationError(
            "EOS_ORGANIZATION_INVALID",
            "principal_ref must be an object",
            status_code=422,
        )
    return {"type": str(value.get("type") or ""), "id": str(value.get("id") or "")}
