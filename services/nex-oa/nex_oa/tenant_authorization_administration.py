from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    problem_response,
    request_id_from_headers,
    trace_id_from_headers,
    validate_authorization_header,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from nex_oa.authorization import OaAuthorizationError
from nex_oa.authorization_repository import OaAuthorizationRepository
from nex_oa.authorization_service import OaAuthorizationService
from nex_oa.human_authority_profiles import OA_HR_PRODUCT_DELEGABLE_SCOPES
from nex_oa.memberships import (
    DEFAULT_MEMBERSHIP_SCOPES,
    OaMembershipError,
    OaTenantMembershipRegistry,
)
from nex_oa.service_auth import (
    authenticated_oa_service_claims,
    authorize_oa_admin_service_request,
)
from nex_oa.subjects import normalize_registry_id

OA_TENANT_AUTHORIZATION_ADMIN_SCOPE = "tenant:authorization:admin"
OA_TENANT_AUTHORIZATION_READ_SCOPE = "tenant:authorization:read"
OA_TENANT_AUTHORIZATION_ADMIN_SCHEMA_VERSION = (
    "oa_tenant_authorization_administration.v1"
)
OA_RESERVED_ROLE_IDS = frozenset({"tenant-admin"})
OA_RESERVED_GROUP_IDS = frozenset({"tenant-admins"})
OA_TENANT_DELEGABLE_READ_SCOPES = frozenset(
    {
        "tenant:identity:read",
        OA_TENANT_AUTHORIZATION_READ_SCOPE,
        "tenant:audit:read",
        "tenant:operations:observe",
    }
)
OA_PROJECT_DELEGABLE_SCOPES = frozenset(
    {
        "project:membership:manage",
        "project:project:admin",
        "project:work-assignment:manage",
        "project:work-code:approve",
    }
)
OA_PRODUCT_DELEGABLE_SCOPES = frozenset(DEFAULT_MEMBERSHIP_SCOPES) | (
    OA_PROJECT_DELEGABLE_SCOPES | OA_HR_PRODUCT_DELEGABLE_SCOPES
)


@dataclass
class OaTenantAuthorizationAdministrationError(Exception):
    status_code: int
    error_code: str
    detail: str

    def __str__(self) -> str:
        return self.detail


@dataclass
class OaTenantAuthorizationAdministrationService:
    authorization_service: OaAuthorizationService
    authorization_repository: OaAuthorizationRepository
    membership_registry: OaTenantMembershipRegistry

    def snapshot(
        self,
        *,
        tenant_id: str,
        limit: int,
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_actor(tenant_id, context, OA_TENANT_AUTHORIZATION_READ_SCOPE)
        snapshot = self.authorization_repository.administration_snapshot(
            tenant_id=tenant_id, limit=limit
        )
        return {
            "response_schema_version": OA_TENANT_AUTHORIZATION_ADMIN_SCHEMA_VERSION,
            "tenant_id": tenant_id,
            **snapshot,
            "counts": {name: len(items) for name, items in snapshot.items()},
        }

    def upsert_role(
        self,
        *,
        tenant_id: str,
        role_id: str,
        payload: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        actor = self._require_actor(
            tenant_id, context, OA_TENANT_AUTHORIZATION_ADMIN_SCOPE
        )
        normalized_role = _mutable_role_id(role_id)
        command_id, command_payload = _command_payload(payload)
        scopes = _scope_list(command_payload.get("scopes"))
        if scopes is not None:
            self._require_delegable_scopes(
                tenant_id=tenant_id,
                role_id=normalized_role,
                requested_scopes=scopes,
                actor=actor,
            )
        return self.authorization_service.upsert_role(
            tenant_id=tenant_id,
            role_id=normalized_role,
            payload=command_payload,
            context=_mutation_context(
                context,
                command_id=command_id,
                operation="ROLE_UPSERT",
                tenant_id=tenant_id,
                identity={"role_id": normalized_role},
                payload=command_payload,
            ),
        )

    def upsert_group(
        self,
        *,
        tenant_id: str,
        group_id: str,
        payload: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_actor(tenant_id, context, OA_TENANT_AUTHORIZATION_ADMIN_SCOPE)
        normalized_group = _mutable_group_id(group_id)
        command_id, command_payload = _command_payload(payload)
        return self.authorization_service.upsert_group(
            tenant_id=tenant_id,
            group_id=normalized_group,
            payload=command_payload,
            context=_mutation_context(
                context,
                command_id=command_id,
                operation="GROUP_UPSERT",
                tenant_id=tenant_id,
                identity={"group_id": normalized_group},
                payload=command_payload,
            ),
        )

    def upsert_group_member(
        self,
        *,
        tenant_id: str,
        group_id: str,
        subject_id: str,
        payload: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_actor(tenant_id, context, OA_TENANT_AUTHORIZATION_ADMIN_SCOPE)
        normalized_group = _mutable_group_id(group_id)
        normalized_subject = normalize_registry_id(subject_id, field_name="subject_id")
        membership = self._membership(tenant_id, normalized_subject)
        if membership["status"] != "ACTIVE":
            raise _conflict("group members must have an active Tenant membership")
        command_id, command_payload = _command_payload(payload)
        return self.authorization_service.upsert_group_member(
            tenant_id=tenant_id,
            group_id=normalized_group,
            subject_id=normalized_subject,
            payload=command_payload,
            context=_mutation_context(
                context,
                command_id=command_id,
                operation="GROUP_MEMBER_UPSERT",
                tenant_id=tenant_id,
                identity={
                    "group_id": normalized_group,
                    "subject_id": normalized_subject,
                },
                payload=command_payload,
            ),
        )

    def upsert_group_role(
        self,
        *,
        tenant_id: str,
        group_id: str,
        role_id: str,
        payload: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_actor(tenant_id, context, OA_TENANT_AUTHORIZATION_ADMIN_SCOPE)
        normalized_group = _mutable_group_id(group_id)
        normalized_role = _mutable_role_id(role_id)
        command_id, command_payload = _command_payload(payload)
        return self.authorization_service.upsert_group_role(
            tenant_id=tenant_id,
            group_id=normalized_group,
            role_id=normalized_role,
            payload=command_payload,
            context=_mutation_context(
                context,
                command_id=command_id,
                operation="GROUP_ROLE_UPSERT",
                tenant_id=tenant_id,
                identity={
                    "group_id": normalized_group,
                    "role_id": normalized_role,
                },
                payload=command_payload,
            ),
        )

    def effective_authorization(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_actor(tenant_id, context, OA_TENANT_AUTHORIZATION_READ_SCOPE)
        self._membership(tenant_id, subject_id)
        return self.authorization_service.effective_authorization(
            tenant_id=tenant_id, subject_id=subject_id
        )

    def events(
        self,
        *,
        tenant_id: str,
        limit: int,
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_actor(tenant_id, context, OA_TENANT_AUTHORIZATION_READ_SCOPE)
        return self.authorization_service.list_events(tenant_id=tenant_id, limit=limit)

    def _require_actor(
        self, tenant_id: str, context: Mapping[str, Any], scope: str
    ) -> dict[str, Any]:
        actor_tenant = str(context.get("actor_tenant_id") or "")
        actor_subject = str(context.get("actor_subject_id") or "")
        if actor_tenant != tenant_id:
            raise _forbidden("cross-Tenant authorization administration is forbidden")
        membership = self._membership(tenant_id, actor_subject)
        if membership["status"] != "ACTIVE" or scope not in membership["scopes"]:
            raise _forbidden(f"active Tenant authority is required: {scope}")
        return membership

    def _membership(self, tenant_id: str, subject_id: str) -> dict[str, Any]:
        try:
            snapshot = self.membership_registry.get_membership(
                tenant_id=tenant_id, subject_id=subject_id
            )
        except OaMembershipError as exc:
            raise OaTenantAuthorizationAdministrationError(
                exc.status_code, exc.error_code, exc.detail
            ) from exc
        if snapshot is None:
            raise _not_found("Tenant membership")
        return deepcopy(dict(snapshot["membership"]))

    def _require_delegable_scopes(
        self,
        *,
        tenant_id: str,
        role_id: str,
        requested_scopes: tuple[str, ...],
        actor: Mapping[str, Any],
    ) -> None:
        snapshot = self.authorization_repository.administration_snapshot(
            tenant_id=tenant_id, limit=500
        )
        existing = next(
            (item for item in snapshot["roles"] if item["role_id"] == role_id), None
        )
        existing_scopes = set(existing.get("scopes", ())) if existing else set()
        actor_scopes = {
            str(scope)
            for scope in actor.get("scopes", ())
            if str(scope) in OA_TENANT_DELEGABLE_READ_SCOPES
        }
        allowed = OA_PRODUCT_DELEGABLE_SCOPES | OA_TENANT_DELEGABLE_READ_SCOPES
        allowed = allowed | existing_scopes | actor_scopes
        if any(
            _reserved_scope(scope) and scope not in OA_PRODUCT_DELEGABLE_SCOPES
            for scope in requested_scopes
        ):
            raise _forbidden(
                "Platform, service, and administrative scopes are reserved"
            )
        denied = sorted(set(requested_scopes) - allowed)
        if denied:
            raise _forbidden(f"scope is not delegable by Tenant Admin: {denied[0]}")


def register_tenant_authorization_administration_routes(
    app: FastAPI, *, service: OaTenantAuthorizationAdministrationService
) -> None:
    @app.get(
        "/internal/v1/admin/tenants/{tenant_id}/authorization",
        response_model=None,
    )
    def snapshot(
        tenant_id: str,
        request: Request,
        limit: int = Query(default=200, ge=1, le=500),
        authorization: str | None = Header(default=None),
        actor_tenant_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Tenant-Id"
        ),
        actor_subject_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Subject-Id"
        ),
    ):
        return _route(
            request,
            authorization,
            OA_TENANT_AUTHORIZATION_READ_SCOPE,
            lambda: service.snapshot(
                tenant_id=tenant_id,
                limit=limit,
                context=_context(request, actor_tenant_id, actor_subject_id),
            ),
        )

    def mutation(
        request: Request,
        authorization: str | None,
        operation: Any,
    ) -> dict[str, Any] | JSONResponse:
        return _route(
            request, authorization, OA_TENANT_AUTHORIZATION_ADMIN_SCOPE, operation
        )

    @app.put(
        "/internal/v1/admin/tenants/{tenant_id}/authorization/roles/{role_id}",
        response_model=None,
    )
    def upsert_role(
        tenant_id: str,
        role_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        actor_tenant_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Tenant-Id"
        ),
        actor_subject_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Subject-Id"
        ),
    ):
        return mutation(
            request,
            authorization,
            lambda: service.upsert_role(
                tenant_id=tenant_id,
                role_id=role_id,
                payload=payload,
                context=_context(request, actor_tenant_id, actor_subject_id),
            ),
        )

    @app.put(
        "/internal/v1/admin/tenants/{tenant_id}/authorization/groups/{group_id}",
        response_model=None,
    )
    def upsert_group(
        tenant_id: str,
        group_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        actor_tenant_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Tenant-Id"
        ),
        actor_subject_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Subject-Id"
        ),
    ):
        return mutation(
            request,
            authorization,
            lambda: service.upsert_group(
                tenant_id=tenant_id,
                group_id=group_id,
                payload=payload,
                context=_context(request, actor_tenant_id, actor_subject_id),
            ),
        )

    @app.put(
        "/internal/v1/admin/tenants/{tenant_id}/authorization/groups/{group_id}"
        "/members/{subject_id}",
        response_model=None,
    )
    def upsert_group_member(
        tenant_id: str,
        group_id: str,
        subject_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        actor_tenant_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Tenant-Id"
        ),
        actor_subject_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Subject-Id"
        ),
    ):
        return mutation(
            request,
            authorization,
            lambda: service.upsert_group_member(
                tenant_id=tenant_id,
                group_id=group_id,
                subject_id=subject_id,
                payload=payload,
                context=_context(request, actor_tenant_id, actor_subject_id),
            ),
        )

    @app.put(
        "/internal/v1/admin/tenants/{tenant_id}/authorization/groups/{group_id}"
        "/roles/{role_id}",
        response_model=None,
    )
    def upsert_group_role(
        tenant_id: str,
        group_id: str,
        role_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        actor_tenant_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Tenant-Id"
        ),
        actor_subject_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Subject-Id"
        ),
    ):
        return mutation(
            request,
            authorization,
            lambda: service.upsert_group_role(
                tenant_id=tenant_id,
                group_id=group_id,
                role_id=role_id,
                payload=payload,
                context=_context(request, actor_tenant_id, actor_subject_id),
            ),
        )

    @app.get(
        "/internal/v1/admin/tenants/{tenant_id}/authorization/subjects/{subject_id}"
        "/effective-authorization",
        response_model=None,
    )
    def effective_authorization(
        tenant_id: str,
        subject_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
        actor_tenant_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Tenant-Id"
        ),
        actor_subject_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Subject-Id"
        ),
    ):
        return _route(
            request,
            authorization,
            OA_TENANT_AUTHORIZATION_READ_SCOPE,
            lambda: service.effective_authorization(
                tenant_id=tenant_id,
                subject_id=subject_id,
                context=_context(request, actor_tenant_id, actor_subject_id),
            ),
        )

    @app.get(
        "/internal/v1/admin/tenants/{tenant_id}/authorization/events",
        response_model=None,
    )
    def events(
        tenant_id: str,
        request: Request,
        limit: int = Query(default=100, ge=1, le=500),
        authorization: str | None = Header(default=None),
        actor_tenant_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Tenant-Id"
        ),
        actor_subject_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Subject-Id"
        ),
    ):
        return _route(
            request,
            authorization,
            OA_TENANT_AUTHORIZATION_READ_SCOPE,
            lambda: service.events(
                tenant_id=tenant_id,
                limit=limit,
                context=_context(request, actor_tenant_id, actor_subject_id),
            ),
        )


def _route(
    request: Request,
    authorization: str | None,
    required_scope: str,
    operation: Any,
) -> dict[str, Any] | JSONResponse:
    problem = _authorize(request, authorization, required_scope)
    if problem is not None:
        return problem
    try:
        result = operation()
    except (OaTenantAuthorizationAdministrationError, OaAuthorizationError) as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="Tenant authorization administration request failed",
            detail=exc.detail,
            type_uri="https://nex-platform.local/problems/tenant-authorization-administration",
        )
    return {
        **result,
        "request_id": request_id_from_headers(request),
        "trace_id": trace_id_from_headers(request),
    }


def _authorize(
    request: Request, authorization: str | None, required_scope: str
) -> JSONResponse | None:
    scopes = (DEFAULT_SERVICE_SCOPE,)
    if getattr(request.app.state, "service_token_admission", None) is None:
        result = validate_authorization_header(
            authorization, expected_audience="nex-oa", required_scopes=scopes
        )
        if not result.ok:
            status = 403 if result.error_code == "TOKEN_SCOPE_MISSING" else 401
            return problem_response(
                request,
                status_code=status,
                error_code=result.error_code or "SERVICE_CLAIM_INVALID",
                title=(
                    "Authorization failed" if status == 403 else "Authentication failed"
                ),
                detail=result.detail or "Tenant authorization service claim is invalid",
                type_uri=(
                    "https://nex-platform.local/problems/tenant-authorization-access"
                ),
            )
    admitted = authorize_oa_admin_service_request(
        request,
        authorization,
        required_scope=required_scope,
        compatibility_scope=_service_transport_scope(required_scope),
        route_class="ADMIN" if required_scope.endswith(":admin") else "READ",
    )
    return admitted if isinstance(admitted, JSONResponse) else None


def _context(
    request: Request, actor_tenant_id: str | None, actor_subject_id: str | None
) -> dict[str, Any]:
    claims = authenticated_oa_service_claims(request)
    return {
        "actor_tenant_id": actor_tenant_id,
        "actor_subject_id": actor_subject_id,
        "actor_service_id": claims.service_id,
        "request_id": request_id_from_headers(request),
        "trace_id": trace_id_from_headers(request),
    }


def _command_payload(payload: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    command_id = payload.get("command_id")
    if not isinstance(command_id, str) or not command_id.strip():
        raise _invalid("command_id is required")
    command_payload = {
        key: deepcopy(value) for key, value in payload.items() if key != "command_id"
    }
    return command_id.strip(), command_payload


def _mutation_context(
    context: Mapping[str, Any],
    *,
    command_id: str,
    operation: str,
    tenant_id: str,
    identity: Mapping[str, str],
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        **dict(context),
        "actor_ref": (
            f"oa.user:{context['actor_tenant_id']}:{context['actor_subject_id']}"
        ),
        "command_id": command_id,
        "payload_hash": semantic_sha256_hash_ref(
            {
                "operation": operation,
                "tenant_id": tenant_id,
                "identity": dict(identity),
                "payload": dict(payload),
            }
        ),
    }


def _scope_list(value: object) -> tuple[str, ...] | None:
    if value is None:
        return None
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise _invalid("scopes must be an array of strings")
    return tuple(sorted(set(value)))


def _reserved_scope(scope: str) -> bool:
    return (
        scope.startswith(("platform.", "platform:", "service:"))
        or scope.endswith(":admin")
        or scope in {"identity:lifecycle:write", "identity:bootstrap:write"}
    )


def _service_transport_scope(scope: str) -> str:
    domain, separator, remainder = scope.partition(":")
    if separator and ":" in remainder:
        resource, action = remainder.rsplit(":", 1)
        return f"{domain}.{resource}:{action}"
    return scope


def _mutable_role_id(value: str) -> str:
    normalized = value.strip().lower()
    if normalized in OA_RESERVED_ROLE_IDS:
        raise _forbidden("reserved Tenant Administrator role cannot be modified")
    return normalized


def _mutable_group_id(value: str) -> str:
    normalized = value.strip().lower()
    if normalized in OA_RESERVED_GROUP_IDS:
        raise _forbidden("reserved Tenant Administrator group cannot be modified")
    return normalized


def _invalid(detail: str) -> OaTenantAuthorizationAdministrationError:
    return OaTenantAuthorizationAdministrationError(
        400, "oa.tenant_authorization_invalid", detail
    )


def _forbidden(detail: str) -> OaTenantAuthorizationAdministrationError:
    return OaTenantAuthorizationAdministrationError(
        403, "oa.tenant_authorization_forbidden", detail
    )


def _not_found(entity: str) -> OaTenantAuthorizationAdministrationError:
    return OaTenantAuthorizationAdministrationError(
        404, "oa.tenant_authorization_not_found", f"{entity} was not found"
    )


def _conflict(detail: str) -> OaTenantAuthorizationAdministrationError:
    return OaTenantAuthorizationAdministrationError(
        409, "oa.tenant_authorization_conflict", detail
    )
