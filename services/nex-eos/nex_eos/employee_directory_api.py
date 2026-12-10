from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import problem_response

from .employee_directory import (
    EmployeeProfileDisplayNameUpdate,
    EmployeeProfileInput,
    EosEmployeeDirectoryError,
    SqlAlchemyEosEmployeeDirectoryRepository,
    employee_projection,
)
from .organization_api import (
    EOS_TENANT_ORGANIZATION_ADMIN_SCOPE,
    EOS_TENANT_ORGANIZATION_READ_SCOPE,
    _admit_admin,
)

_FEDERATED_CONTEXT_HEADER = "X-NEX-Federated-Operator-Context"


def register_employee_directory_routes(app: FastAPI) -> None:
    @app.post(
        "/internal/v1/admin/tenants/{tenant_id}/employee-directory",
        response_model=None,
        status_code=201,
    )
    def create_employee_profile(
        tenant_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        denied = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=EOS_TENANT_ORGANIZATION_ADMIN_SCOPE,
        )
        if isinstance(denied, JSONResponse):
            return denied
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            result = repository.create_or_replay(
                EmployeeProfileInput(
                    tenant_id=tenant_id,
                    subject_id=_required(payload, "subject_id"),
                    employee_id=_required(payload, "employee_id"),
                    display_name=_required(payload, "display_name"),
                    org_unit_id=_required(payload, "org_unit_id"),
                    position_name=_required(payload, "position_name"),
                    work_responsibility=_optional(payload, "work_responsibility"),
                    email=_contact(payload, "email"),
                    phone=_contact(payload, "phone"),
                )
            )
            return {
                "response_schema_version": "eos_employee_directory.v1",
                "operation": "EMPLOYEE_PROFILE_CREATE",
                "result": employee_projection(result),
            }
        except EosEmployeeDirectoryError as exc:
            return _problem(request, exc)

    @app.get(
        "/internal/v1/admin/tenants/{tenant_id}/employee-directory",
        response_model=None,
    )
    def list_employee_profiles(
        tenant_id: str,
        request: Request,
        include_suspended: bool = Query(default=False),
        include_contact: bool = Query(default=False),
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        denied = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=EOS_TENANT_ORGANIZATION_READ_SCOPE,
        )
        if isinstance(denied, JSONResponse):
            return denied
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            profiles = repository.list_profiles(
                tenant_id=tenant_id, include_suspended=include_suspended
            )
            return {
                "response_schema_version": "eos_employee_directory.v1",
                "tenant_id": tenant_id,
                "items": [
                    employee_projection(value, include_contact=include_contact)
                    for value in profiles
                ],
                "contact_redacted": not include_contact,
            }
        except EosEmployeeDirectoryError as exc:
            return _problem(request, exc)

    @app.get(
        "/internal/v1/admin/tenants/{tenant_id}/employee-directory/{subject_id}",
        response_model=None,
    )
    def get_employee_profile(
        tenant_id: str,
        subject_id: str,
        request: Request,
        include_contact: bool = Query(default=False),
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        denied = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=EOS_TENANT_ORGANIZATION_READ_SCOPE,
        )
        if isinstance(denied, JSONResponse):
            return denied
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            profile = repository.get_profile(
                tenant_id=tenant_id, subject_id=subject_id
            )
            if profile is None:
                raise EosEmployeeDirectoryError(
                    "EOS_EMPLOYEE_PROFILE_NOT_FOUND",
                    "employee profile was not found",
                    status_code=404,
                )
            return {
                "response_schema_version": "eos_employee_directory.v1",
                "result": employee_projection(
                    profile, include_contact=include_contact
                ),
            }
        except EosEmployeeDirectoryError as exc:
            return _problem(request, exc)

    @app.patch(
        "/internal/v1/admin/tenants/{tenant_id}/employee-directory/{subject_id}",
        response_model=None,
    )
    def update_employee_profile(
        tenant_id: str,
        subject_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        denied = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=EOS_TENANT_ORGANIZATION_ADMIN_SCOPE,
        )
        if isinstance(denied, JSONResponse):
            return denied
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            if set(payload) != {"expected_version", "display_name"}:
                raise EosEmployeeDirectoryError(
                    "EOS_EMPLOYEE_PROFILE_INVALID",
                    "employee display-name update fields are invalid",
                    status_code=422,
                )
            result = repository.update_display_name(
                EmployeeProfileDisplayNameUpdate(
                    tenant_id=tenant_id,
                    subject_id=subject_id,
                    expected_version=payload["expected_version"],
                    display_name=_required(payload, "display_name"),
                )
            )
            return {
                "response_schema_version": "eos_employee_directory.v1",
                "operation": "EMPLOYEE_PROFILE_DISPLAY_NAME_UPDATE",
                "result": employee_projection(result),
            }
        except EosEmployeeDirectoryError as exc:
            return _problem(request, exc)


def _repository(
    request: Request,
) -> SqlAlchemyEosEmployeeDirectoryRepository | JSONResponse:
    value = getattr(request.app.state, "eos_employee_directory", None)
    if isinstance(value, SqlAlchemyEosEmployeeDirectoryRepository):
        return value
    return problem_response(
        request,
        status_code=503,
        error_code="EOS_EMPLOYEE_DIRECTORY_UNAVAILABLE",
        title="Employee directory unavailable",
        detail="EOS employee directory persistence is not configured.",
        retryable=True,
    )


def _contact(payload: dict[str, Any], field: str) -> str:
    contact = payload.get("contact")
    if not isinstance(contact, dict):
        raise EosEmployeeDirectoryError(
            "EOS_EMPLOYEE_PROFILE_INVALID",
            "contact is required",
            status_code=422,
        )
    return _required(contact, field)


def _required(payload: dict[str, Any], field: str) -> str:
    value = str(payload.get(field) or "").strip()
    if not value:
        raise EosEmployeeDirectoryError(
            "EOS_EMPLOYEE_PROFILE_INVALID",
            f"{field} is required",
            status_code=422,
        )
    return value


def _optional(payload: dict[str, Any], field: str) -> str | None:
    value = payload.get(field)
    if value is None:
        return None
    normalized = str(value).strip()
    return normalized or None


def _problem(request: Request, exc: EosEmployeeDirectoryError) -> JSONResponse:
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="Employee directory operation failed",
        detail=exc.detail,
        retryable=exc.status_code >= 500,
    )
