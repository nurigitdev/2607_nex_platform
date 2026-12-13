from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from fastapi import FastAPI, Header, Request, Response
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    admit_service_token_from_request,
    problem_response,
    request_id_from_headers,
    trace_id_from_headers,
    validate_authorization_header,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from nex_oa.authorization import OaAuthorizationError
from nex_oa.authorization_repository import OaAuthorizationRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.memberships import OaMembershipError, OaTenantMembershipRegistry
from nex_oa.project_entitlements import OaProjectGrantRepository

OA_AUTHORIZATION_ADMIN_SCOPE = "authorization:admin"
OA_AUTHORIZATION_READ_SCOPE = "authorization:read"
OA_AUTHORIZATION_MUTATION_RESPONSE_SCHEMA_VERSION = "oa_authz_mutation_response.v1"
OA_AUTHORIZATION_READ_RESPONSE_SCHEMA_VERSION = "oa_authz_read_response.v1"
OA_AUTHORIZATION_EVENT_LIST_SCHEMA_VERSION = "oa_authz_event_list.v1"

_ROLE_FIELDS = frozenset(
    {"display_name", "description", "status", "scopes", "metadata", "expected_revision"}
)
_GROUP_FIELDS = frozenset(
    {"display_name", "description", "status", "metadata", "expected_revision"}
)
_ASSIGNMENT_FIELDS = frozenset({"status", "expected_revision"})


@dataclass
class OaAuthorizationService:
    repository: OaAuthorizationRepository
    resolver: OaEffectiveAuthorizationResolver
    membership_registry: OaTenantMembershipRegistry
    project_grant_repository: OaProjectGrantRepository | None = None

    def upsert_role(
        self,
        *,
        tenant_id: str,
        role_id: str,
        payload: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        request = _bound_payload(
            payload,
            allowed_fields=_ROLE_FIELDS,
            tenant_id=tenant_id,
            role_id=role_id,
        )
        return _mutation_response(self.repository.upsert_role(request, context=context))

    def upsert_group(
        self,
        *,
        tenant_id: str,
        group_id: str,
        payload: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        request = _bound_payload(
            payload,
            allowed_fields=_GROUP_FIELDS,
            tenant_id=tenant_id,
            group_id=group_id,
        )
        return _mutation_response(
            self.repository.upsert_group(request, context=context)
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
        request = _bound_payload(
            payload,
            allowed_fields=_ASSIGNMENT_FIELDS,
            tenant_id=tenant_id,
            group_id=group_id,
            subject_id=subject_id,
        )
        return _mutation_response(
            self.repository.upsert_group_member(request, context=context)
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
        request = _bound_payload(
            payload,
            allowed_fields=_ASSIGNMENT_FIELDS,
            tenant_id=tenant_id,
            group_id=group_id,
            role_id=role_id,
        )
        return _mutation_response(
            self.repository.upsert_group_role(request, context=context)
        )

    def effective_authorization(
        self, *, tenant_id: str, subject_id: str
    ) -> dict[str, Any]:
        try:
            membership = self.membership_registry.get_membership(
                tenant_id=tenant_id,
                subject_id=subject_id,
            )
        except OaMembershipError as exc:
            raise OaAuthorizationError(
                status_code=exc.status_code,
                error_code=exc.error_code,
                detail=exc.detail,
            ) from exc
        if membership is None:
            raise OaAuthorizationError(
                status_code=404,
                error_code="oa.authorization_membership_not_found",
                detail="authorization membership was not found.",
            )
        resolved = dict(self.resolver.resolve(membership))
        grants = (
            self.project_grant_repository.list_subject_grants(
                tenant_id=tenant_id,
                subject_id=subject_id,
            )
            if self.project_grant_repository is not None
            else []
        )
        project_scope_refs = tuple(
            sorted(
                {
                    str(grant["project_code"])
                    for grant in grants
                    if grant.get("grant_status") == "ACTIVE"
                    and grant.get("project_status") in {"ACTIVE", "CLOSING"}
                }
            )
        )
        resolved["project_scope_refs"] = project_scope_refs
        resolved["revision_hash"] = _project_bound_revision_hash(
            str(resolved["revision_hash"]),
            grants,
        )
        source_counts = dict(resolved["source_counts"])
        source_counts["project_scope_count"] = len(project_scope_refs)
        resolved["source_counts"] = source_counts
        return {
            "response_schema_version": OA_AUTHORIZATION_READ_RESPONSE_SCHEMA_VERSION,
            "service_id": "nex-oa",
            "authorization": resolved,
        }

    def list_effective_role_candidates(
        self,
        *,
        tenant_id: str,
        role: str,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        normalized_role = str(role or "").strip()
        if (
            not normalized_role
            or len(normalized_role) > 64
            or any(character.isspace() for character in normalized_role)
        ):
            raise OaAuthorizationError(
                status_code=422,
                error_code="oa.authorization_role_invalid",
                detail="effective authorization role is invalid.",
            )
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 100
        ):
            raise OaAuthorizationError(
                status_code=422,
                error_code="oa.authorization_candidate_limit_invalid",
                detail="effective authorization candidate limit is invalid.",
            )
        selected: list[dict[str, Any]] = []
        for subject_id in self.membership_registry.list_active_subject_ids(
            tenant_id=tenant_id,
            limit=100,
        ):
            response = self.effective_authorization(
                tenant_id=tenant_id,
                subject_id=subject_id,
            )
            authorization = response["authorization"]
            if normalized_role not in authorization.get(
                "roles", ()
            ) or "approval:decide" not in authorization.get("scopes", ()):
                continue
            membership = self.membership_registry.get_membership(
                tenant_id=tenant_id,
                subject_id=subject_id,
            )
            subject_snapshot = (
                membership.get("subject_registry_snapshot")
                if isinstance(membership, Mapping)
                else None
            )
            subject = (
                subject_snapshot.get("subject")
                if isinstance(subject_snapshot, Mapping)
                else None
            )
            if not isinstance(subject, Mapping) or subject.get("status") != "ACTIVE":
                continue
            evidence = {
                "schema_version": "oa_effective_role_candidate.v1",
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "authority_role": normalized_role,
                "authorization_revision_hash": authorization["revision_hash"],
            }
            selected.append(
                {
                    "subject_id": subject_id,
                    "display_name": str(subject["display_name"]),
                    "position_type": normalized_role,
                    "authority_role": normalized_role,
                    "active": True,
                    "authority_hash": semantic_sha256_hash_ref(evidence),
                }
            )
            if len(selected) >= limit:
                break
        return selected

    def list_events(self, *, tenant_id: str, limit: object = 100) -> dict[str, Any]:
        events = self.repository.list_events(tenant_id=tenant_id, limit=limit)
        return {
            "event_list_schema_version": OA_AUTHORIZATION_EVENT_LIST_SCHEMA_VERSION,
            "service_id": "nex-oa",
            "tenant_id": tenant_id,
            "events": events,
            "count": len(events),
        }


def register_authorization_routes(
    app: FastAPI, *, service: OaAuthorizationService
) -> None:
    @app.put(
        "/internal/v1/auth/tenants/{tenant_id}/roles/{role_id}",
        response_model=None,
    )
    def upsert_role(
        tenant_id: str,
        role_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _mutation_route(
            request,
            authorization,
            lambda context: service.upsert_role(
                tenant_id=tenant_id,
                role_id=role_id,
                payload=payload,
                context=context,
            ),
        )

    @app.put(
        "/internal/v1/auth/tenants/{tenant_id}/groups/{group_id}",
        response_model=None,
    )
    def upsert_group(
        tenant_id: str,
        group_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _mutation_route(
            request,
            authorization,
            lambda context: service.upsert_group(
                tenant_id=tenant_id,
                group_id=group_id,
                payload=payload,
                context=context,
            ),
        )

    @app.put(
        "/internal/v1/auth/tenants/{tenant_id}/groups/{group_id}/members/{subject_id}",
        response_model=None,
    )
    def upsert_group_member(
        tenant_id: str,
        group_id: str,
        subject_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _mutation_route(
            request,
            authorization,
            lambda context: service.upsert_group_member(
                tenant_id=tenant_id,
                group_id=group_id,
                subject_id=subject_id,
                payload=payload,
                context=context,
            ),
        )

    @app.put(
        "/internal/v1/auth/tenants/{tenant_id}/groups/{group_id}/roles/{role_id}",
        response_model=None,
    )
    def upsert_group_role(
        tenant_id: str,
        group_id: str,
        role_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _mutation_route(
            request,
            authorization,
            lambda context: service.upsert_group_role(
                tenant_id=tenant_id,
                group_id=group_id,
                role_id=role_id,
                payload=payload,
                context=context,
            ),
        )

    @app.get(
        "/internal/v1/auth/tenants/{tenant_id}/subjects/{subject_id}/authorization",
        response_model=None,
    )
    def get_effective_authorization(
        tenant_id: str,
        subject_id: str,
        request: Request,
        response: Response,
        authorization: str | None = Header(default=None),
    ):
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        return _read_route(
            request,
            authorization,
            lambda: service.effective_authorization(
                tenant_id=tenant_id,
                subject_id=subject_id,
            ),
        )

    @app.get(
        "/internal/v1/auth/tenants/{tenant_id}/authorization-events",
        response_model=None,
    )
    def list_authorization_events(
        tenant_id: str,
        request: Request,
        limit: str = "100",
        authorization: str | None = Header(default=None),
    ):
        return _read_route(
            request,
            authorization,
            lambda: service.list_events(tenant_id=tenant_id, limit=limit),
        )


def _project_bound_revision_hash(
    base_revision_hash: str,
    grants: list[dict[str, Any]],
) -> str:
    snapshot = {
        "base_revision_hash": base_revision_hash,
        "project_grants": sorted(
            (
                str(grant["project_code"]),
                str(grant["grant_status"]),
                str(grant["project_status"]),
                int(grant["source_version"]),
                str(grant["source_event_hash"]),
            )
            for grant in grants
        ),
    }
    return sha256(
        json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _mutation_route(
    request: Request,
    authorization: str | None,
    operation: Any,
) -> dict[str, Any] | JSONResponse:
    claims, auth_problem = _authorize(
        request,
        authorization,
        required_scope=OA_AUTHORIZATION_ADMIN_SCOPE,
    )
    if auth_problem is not None:
        return auth_problem
    assert claims is not None
    context = {
        "actor_ref": f"nex.service:{claims.service_id}",
        "request_id": request_id_from_headers(request),
        "trace_id": trace_id_from_headers(request),
    }
    try:
        response = operation(context)
    except OaAuthorizationError as exc:
        return _problem(request, exc)
    return {
        **response,
        "request_id": context["request_id"],
        "trace_id": context["trace_id"],
    }


def _read_route(
    request: Request,
    authorization: str | None,
    operation: Any,
) -> dict[str, Any] | JSONResponse:
    _, auth_problem = _authorize(
        request,
        authorization,
        required_scope=OA_AUTHORIZATION_READ_SCOPE,
    )
    if auth_problem is not None:
        return auth_problem
    try:
        response = operation()
    except OaAuthorizationError as exc:
        return _problem(request, exc)
    return {
        **response,
        "request_id": request_id_from_headers(request),
        "trace_id": trace_id_from_headers(request),
    }


def _authorize(
    request: Request,
    authorization: str | None,
    *,
    required_scope: str,
) -> tuple[Any | None, JSONResponse | None]:
    if getattr(request.app.state, "service_token_admission", None) is None:
        result = validate_authorization_header(
            authorization,
            expected_audience="nex-oa",
            required_scopes=(DEFAULT_SERVICE_SCOPE, required_scope),
        )
        if result.ok:
            return result.claims, None
        status_code = 403 if result.error_code == "TOKEN_SCOPE_MISSING" else 401
        return None, problem_response(
            request,
            status_code=status_code,
            error_code=result.error_code or "SERVICE_CLAIM_INVALID",
            title=(
                "Authorization failed"
                if status_code == 403
                else "Authentication failed"
            ),
            detail=result.detail
            or "OA authorization administration requires a valid service claim.",
            type_uri=("https://nex-platform.local/problems/authorization-admin-access"),
        )
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-oa",
        required_scopes=(DEFAULT_SERVICE_SCOPE, required_scope),
        route_class=(
            "ADMIN" if required_scope == OA_AUTHORIZATION_ADMIN_SCOPE else "READ"
        ),
    )
    return (None, admitted) if isinstance(admitted, JSONResponse) else (admitted, None)


def _bound_payload(
    payload: Mapping[str, Any],
    *,
    allowed_fields: frozenset[str],
    **identity: str,
) -> dict[str, Any]:
    unexpected = sorted(set(payload) - allowed_fields)
    if unexpected:
        raise OaAuthorizationError(
            status_code=400,
            error_code="oa.authorization_payload_invalid",
            detail=f"unsupported authorization field: {unexpected[0]}",
        )
    return {**dict(payload), **identity}


def _mutation_response(result: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "response_schema_version": OA_AUTHORIZATION_MUTATION_RESPONSE_SCHEMA_VERSION,
        "service_id": "nex-oa",
        **dict(result),
    }


def _problem(request: Request, exc: OaAuthorizationError) -> JSONResponse:
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="Authorization administration request failed",
        detail=exc.detail,
        type_uri="https://nex-platform.local/problems/authorization-administration",
    )
