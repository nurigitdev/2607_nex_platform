from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import NAMESPACE_URL, uuid5

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    problem_response,
    request_id_from_headers,
    trace_id_from_headers,
    validate_authorization_header,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from nex_oa.administrative_authority_contract import ADMINISTRATIVE_SCOPES
from nex_oa.authorization_repository import InMemoryOaAuthorizationRepository
from nex_oa.authorization_resolver import canonical_human_scope
from nex_oa.human_authority_profiles import (
    OA_AUTHORITY_PROFILE_TENANT_ADMIN,
    resolve_human_authority_profile,
)
from nex_oa.memberships import InMemoryOaTenantMembershipRegistry
from nex_oa.service_auth import (
    authenticated_oa_service_claims,
    authorize_oa_admin_service_request,
)
from nex_oa.sessions import InMemoryOaSessionRegistry, build_revoked_session_record
from nex_oa.subjects import InMemoryOaSubjectRegistry, normalize_registry_id

OA_TENANT_ADMINISTRATION_SCHEMA_VERSION = "oa_tenant_administration.v1"
OA_TENANT_LIFECYCLE_STATES = frozenset(
    {"PROVISIONING", "ACTIVE", "SUSPENDED", "RETIRED"}
)
OA_PLATFORM_TENANT_ADMIN_SCOPE = "platform:tenant:admin"
OA_PLATFORM_TENANT_ADMIN_SERVICE_SCOPE = "platform.tenant:admin"
OA_PLATFORM_BOOTSTRAP_SCOPE = "identity:bootstrap:write"
OA_TENANT_ADMIN_ROLE_ID = "tenant-admin"
OA_TENANT_ADMIN_GROUP_ID = "tenant-admins"
OA_TENANT_ADMIN_ROLE = "tenant_admin"
_TENANT_ADMIN_PROFILE = resolve_human_authority_profile(
    OA_AUTHORITY_PROFILE_TENANT_ADMIN
)
OA_TENANT_ADMIN_ROLES = _TENANT_ADMIN_PROFILE.roles
OA_PLATFORM_SCOPES = tuple(
    item.scope for item in ADMINISTRATIVE_SCOPES if item.domain == "PLATFORM"
)
OA_TENANT_ADMIN_SCOPES = _TENANT_ADMIN_PROFILE.scopes
_TENANT_TRANSITIONS = {
    "ACTIVE": frozenset({"SUSPENDED", "RETIRED"}),
    "SUSPENDED": frozenset({"ACTIVE", "RETIRED"}),
    "RETIRED": frozenset(),
}


@dataclass
class OaTenantAdministrationError(Exception):
    status_code: int
    error_code: str
    detail: str
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


class OaTenantAdministrationRepository(Protocol):
    def count_active_platform_admins(self) -> int: ...

    def has_active_platform_scope(
        self, *, subject_tenant_id: str, subject_id: str, scope: str
    ) -> bool: ...

    def list_active_platform_grants(
        self, *, subject_tenant_id: str, subject_id: str
    ) -> tuple[dict[str, Any], ...]: ...

    def grant_platform_admin(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]: ...

    def provision_tenant(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]: ...

    def transition_tenant(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]: ...

    def get_tenant(self, tenant_id: str) -> dict[str, Any] | None: ...


@dataclass
class InMemoryOaTenantAdministrationRepository:
    subject_registry: InMemoryOaSubjectRegistry
    membership_registry: InMemoryOaTenantMembershipRegistry
    authorization_repository: InMemoryOaAuthorizationRepository
    platform_grants: dict[tuple[str, str, str], dict[str, Any]] = field(
        default_factory=dict
    )
    events_by_command: dict[str, dict[str, Any]] = field(default_factory=dict)
    session_registry: InMemoryOaSessionRegistry | None = None

    def count_active_platform_admins(self) -> int:
        return len(
            {
                (item["subject_tenant_id"], item["subject_id"])
                for item in self.platform_grants.values()
                if item["scope"] == OA_PLATFORM_TENANT_ADMIN_SCOPE
                and item["status"] == "ACTIVE"
            }
        )

    def has_active_platform_scope(
        self, *, subject_tenant_id: str, subject_id: str, scope: str
    ) -> bool:
        record = self.platform_grants.get(
            (subject_tenant_id, subject_id, canonical_human_scope(scope))
        )
        return record is not None and record["status"] == "ACTIVE"

    def list_active_platform_grants(
        self, *, subject_tenant_id: str, subject_id: str
    ) -> tuple[dict[str, Any], ...]:
        return tuple(
            deepcopy(item)
            for item in self.platform_grants.values()
            if item["subject_tenant_id"] == subject_tenant_id
            and item["subject_id"] == subject_id
            and item["status"] == "ACTIVE"
        )

    def grant_platform_admin(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        replay = self._replay(command)
        if replay is not None:
            return replay
        tenant_id = str(command["subject_tenant_id"])
        subject_id = str(command["subject_id"])
        subject = self.subject_registry.get_subject(
            tenant_id=tenant_id, subject_id=subject_id
        )
        membership = self.membership_registry.get_membership(
            tenant_id=tenant_id, subject_id=subject_id
        )
        if (
            subject is None
            or subject["subject"]["status"] != "ACTIVE"
            or membership is None
            or membership["membership"]["status"] != "ACTIVE"
        ):
            raise _not_found("active Platform Admin subject and membership")
        now = _utc_now()
        grants = []
        for scope in OA_PLATFORM_SCOPES:
            key = (tenant_id, subject_id, scope)
            record = self.platform_grants.get(key)
            if record is None:
                record = {
                    "grant_id": _stable_id("platform-grant", *key),
                    "subject_tenant_id": tenant_id,
                    "subject_id": subject_id,
                    "scope": scope,
                    "status": "ACTIVE",
                    "revision": 1,
                    "granted_by_actor_ref": _actor_ref(context),
                    "created_at": now,
                    "updated_at": now,
                }
                self.platform_grants[key] = deepcopy(record)
            grants.append(deepcopy(record))
        revoked_session_count = self._revoke_subject_sessions(tenant_id, subject_id)
        result = _platform_grant_result(command, grants)
        result["revoked_session_count"] = revoked_session_count
        self._record_event(
            command,
            context=context,
            event_type="PLATFORM_ADMIN_GRANTED",
            target_tenant_id=tenant_id,
            target_subject_id=subject_id,
            previous_revision=0,
            next_revision=1,
            result=result,
        )
        return result

    def _revoke_subject_sessions(self, tenant_id: str, subject_id: str) -> int:
        if self.session_registry is None:
            return 0
        revoked = 0
        for session_id, record in tuple(self.session_registry.sessions.items()):
            tenant_ref = record.get("tenant_ref") or {}
            subject_ref = record.get("subject_ref") or {}
            if (
                record.get("status") == "ACTIVE"
                and tenant_ref.get("id") == tenant_id
                and subject_ref.get("id") == subject_id
            ):
                updated, _, _ = build_revoked_session_record(record)
                self.session_registry.sessions[session_id] = deepcopy(updated)
                revoked += 1
        return revoked

    def provision_tenant(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        replay = self._replay(command)
        if replay is not None:
            return replay
        tenant_id = str(command["tenant_id"])
        if self.subject_registry.get_tenant(tenant_id) is not None:
            raise _conflict("Tenant already exists under a different command")
        subject_payload = {
            "tenant_id": tenant_id,
            "tenant_display_name": command["display_name"],
            "tenant_status": "ACTIVE",
            "tenant_metadata": command["metadata"],
            "subject_id": command["first_admin_subject_id"],
            "subject_display_name": command["first_admin_display_name"],
            "subject_status": "ACTIVE",
        }
        snapshot = self.subject_registry.ensure_subject(subject_payload)
        membership = self.membership_registry.ensure_membership(
            {
                **subject_payload,
                "roles": list(OA_TENANT_ADMIN_ROLES),
                "scopes": list(OA_TENANT_ADMIN_SCOPES),
                "membership_status": "ACTIVE",
            }
        )
        auth_context = {
            "actor_ref": _actor_ref(context),
            "request_id": _context_text(context, "request_id"),
            "trace_id": _context_text(context, "trace_id"),
        }
        self.authorization_repository.upsert_role(
            {
                "tenant_id": tenant_id,
                "role_id": OA_TENANT_ADMIN_ROLE_ID,
                "display_name": "Tenant Administrator",
                "description": "Tenant-bound identity and authorization administration",
                "status": "ACTIVE",
                "scopes": list(OA_TENANT_ADMIN_SCOPES),
                "metadata": {"reserved": True},
            },
            context=auth_context,
        )
        self.authorization_repository.upsert_group(
            {
                "tenant_id": tenant_id,
                "group_id": OA_TENANT_ADMIN_GROUP_ID,
                "display_name": "Tenant Administrators",
                "description": "Active Tenant administrators",
                "status": "ACTIVE",
                "metadata": {"reserved": True},
            },
            context=auth_context,
        )
        self.authorization_repository.upsert_group_member(
            {
                "tenant_id": tenant_id,
                "group_id": OA_TENANT_ADMIN_GROUP_ID,
                "subject_id": command["first_admin_subject_id"],
                "status": "ACTIVE",
            },
            context=auth_context,
        )
        self.authorization_repository.upsert_group_role(
            {
                "tenant_id": tenant_id,
                "group_id": OA_TENANT_ADMIN_GROUP_ID,
                "role_id": OA_TENANT_ADMIN_ROLE_ID,
                "status": "ACTIVE",
            },
            context=auth_context,
        )
        tenant = self.subject_registry.tenants[tenant_id]
        tenant.update(
            lifecycle_state="ACTIVE",
            lifecycle_revision=1,
            activated_at=tenant["created_at"],
            suspended_at=None,
            retired_at=None,
        )
        result = _tenant_provision_result(
            command,
            tenant=tenant,
            subject=snapshot["subject"],
            membership=membership["membership"],
        )
        self._record_event(
            command,
            context=context,
            event_type="TENANT_ACTIVATED",
            target_tenant_id=tenant_id,
            target_subject_id=str(command["first_admin_subject_id"]),
            previous_revision=0,
            next_revision=1,
            result=result,
        )
        return result

    def transition_tenant(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        replay = self._replay(command)
        if replay is not None:
            return replay
        tenant_id = str(command["tenant_id"])
        record = self.subject_registry.tenants.get(tenant_id)
        if record is None:
            raise _not_found("Tenant")
        current = str(record.get("lifecycle_state", _legacy_lifecycle(record)))
        revision = int(record.get("lifecycle_revision", 1))
        _require_transition(
            current=current,
            target=str(command["target_state"]),
            revision=revision,
            expected_revision=int(command["expected_revision"]),
        )
        if command["target_state"] == "ACTIVE" and not self._has_tenant_admin(
            tenant_id
        ):
            raise _conflict("Tenant activation requires one active Tenant Admin")
        now = _utc_now()
        target = str(command["target_state"])
        record["lifecycle_state"] = target
        record["lifecycle_revision"] = revision + 1
        record["status"] = "ACTIVE" if target == "ACTIVE" else "DISABLED"
        record["updated_at"] = now
        if target == "ACTIVE":
            record["activated_at"] = now
        elif target == "SUSPENDED":
            record["suspended_at"] = now
        else:
            record["retired_at"] = now
        result = _tenant_transition_result(command, tenant=record)
        self._record_event(
            command,
            context=context,
            event_type=f"TENANT_{target}",
            target_tenant_id=tenant_id,
            target_subject_id=None,
            previous_revision=revision,
            next_revision=revision + 1,
            result=result,
        )
        return result

    def get_tenant(self, tenant_id: str) -> dict[str, Any] | None:
        tenant = self.subject_registry.get_tenant(tenant_id)
        if tenant is None:
            return None
        stored = self.subject_registry.tenants[tenant_id]
        return {**tenant, **_lifecycle_projection(stored)}

    def _has_tenant_admin(self, tenant_id: str) -> bool:
        return bool(
            self.membership_registry.list_active_by_role(
                tenant_id=tenant_id, role=OA_TENANT_ADMIN_ROLE, limit=1
            )
        )

    def _replay(self, command: Mapping[str, Any]) -> dict[str, Any] | None:
        event = self.events_by_command.get(str(command["command_id"]))
        if event is None:
            return None
        if event["payload_hash"] != command["payload_hash"]:
            raise _idempotency_conflict()
        return deepcopy(event["details"]["result"])

    def _record_event(
        self,
        command: Mapping[str, Any],
        *,
        context: Mapping[str, Any],
        event_type: str,
        target_tenant_id: str | None,
        target_subject_id: str | None,
        previous_revision: int,
        next_revision: int,
        result: Mapping[str, Any],
    ) -> None:
        self.events_by_command[str(command["command_id"])] = {
            "event_id": _stable_id("admin-event", str(command["command_id"])),
            "command_id": str(command["command_id"]),
            "event_type": event_type,
            "target_tenant_id": target_tenant_id,
            "target_subject_id": target_subject_id,
            "previous_revision": previous_revision,
            "next_revision": next_revision,
            "actor_ref": _actor_ref(context),
            "request_id": _context_text(context, "request_id"),
            "trace_id": _context_text(context, "trace_id"),
            "payload_hash": str(command["payload_hash"]),
            "details": {"result": deepcopy(dict(result))},
            "occurred_at": _utc_now(),
        }


@dataclass
class OaTenantAdministrationService:
    repository: OaTenantAdministrationRepository

    def bootstrap_platform_admin(
        self, payload: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        command = build_platform_admin_command(payload)
        if self.repository.count_active_platform_admins() == 0:
            if context.get("bootstrap_authorized") is not True:
                raise _forbidden("installation bootstrap authority is required")
        elif not self._is_bounded_bootstrap_retry(command, context=context):
            self._require_platform_actor(context)
        return self.repository.grant_platform_admin(command, context=context)

    def _is_bounded_bootstrap_retry(
        self,
        command: Mapping[str, Any],
        *,
        context: Mapping[str, Any],
    ) -> bool:
        if context.get("bootstrap_authorized") is not True:
            return False
        return self.repository.has_active_platform_scope(
            subject_tenant_id=str(command["subject_tenant_id"]),
            subject_id=str(command["subject_id"]),
            scope=OA_PLATFORM_TENANT_ADMIN_SCOPE,
        )

    def provision_tenant(
        self, payload: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        self._require_platform_actor(context)
        command = build_tenant_provision_command(payload)
        return self.repository.provision_tenant(command, context=context)

    def transition_tenant(
        self,
        *,
        tenant_id: str,
        payload: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_platform_actor(context)
        command = build_tenant_transition_command(tenant_id, payload)
        return self.repository.transition_tenant(command, context=context)

    def get_tenant(
        self, *, tenant_id: str, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        self._require_platform_actor(context)
        record = self.repository.get_tenant(tenant_id)
        if record is None:
            raise _not_found("Tenant")
        return {
            "response_schema_version": OA_TENANT_ADMINISTRATION_SCHEMA_VERSION,
            "tenant": record,
        }

    def _require_platform_actor(self, context: Mapping[str, Any]) -> None:
        tenant_id = _context_text(context, "actor_tenant_id")
        subject_id = _context_text(context, "actor_subject_id")
        if not self.repository.has_active_platform_scope(
            subject_tenant_id=tenant_id,
            subject_id=subject_id,
            scope=OA_PLATFORM_TENANT_ADMIN_SCOPE,
        ):
            raise _forbidden(
                "active Platform Tenant administration authority is required"
            )


def build_platform_admin_command(payload: Mapping[str, Any]) -> dict[str, Any]:
    _require_fields(payload, {"command_id", "subject_tenant_id", "subject_id"})
    command = {
        "command_type": "PLATFORM_ADMIN_GRANT",
        "command_id": _bounded_text(payload["command_id"], "command_id"),
        "subject_tenant_id": normalize_registry_id(
            payload["subject_tenant_id"], field_name="subject_tenant_id"
        ),
        "subject_id": normalize_registry_id(
            payload["subject_id"], field_name="subject_id"
        ),
        "scopes": OA_PLATFORM_SCOPES,
    }
    return _hash_command(command)


def build_tenant_provision_command(payload: Mapping[str, Any]) -> dict[str, Any]:
    allowed = {
        "command_id",
        "tenant_id",
        "display_name",
        "first_admin_subject_id",
        "first_admin_display_name",
        "credential_bootstrap_ref",
        "metadata",
    }
    _require_fields(
        payload,
        allowed,
        required=allowed - {"metadata"},
    )
    metadata = payload.get("metadata", {})
    if not isinstance(metadata, Mapping):
        raise _invalid("metadata must be an object")
    command = {
        "command_type": "TENANT_PROVISION",
        "command_id": _bounded_text(payload["command_id"], "command_id"),
        "tenant_id": normalize_registry_id(
            payload["tenant_id"], field_name="tenant_id"
        ),
        "display_name": _bounded_text(
            payload["display_name"], "display_name", maximum=120
        ),
        "first_admin_subject_id": normalize_registry_id(
            payload["first_admin_subject_id"], field_name="first_admin_subject_id"
        ),
        "first_admin_display_name": _bounded_text(
            payload["first_admin_display_name"],
            "first_admin_display_name",
            maximum=120,
        ),
        "credential_bootstrap_ref": _bounded_text(
            payload["credential_bootstrap_ref"],
            "credential_bootstrap_ref",
        ),
        "metadata": deepcopy(dict(metadata)),
    }
    return _hash_command(command)


def build_tenant_transition_command(
    tenant_id: str, payload: Mapping[str, Any]
) -> dict[str, Any]:
    allowed = {"command_id", "target_state", "expected_revision", "reason_code"}
    _require_fields(payload, allowed)
    target = _bounded_text(payload["target_state"], "target_state").upper()
    if target not in OA_TENANT_LIFECYCLE_STATES - {"PROVISIONING"}:
        raise _invalid("target_state is invalid")
    revision = payload["expected_revision"]
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise _invalid("expected_revision must be a positive integer")
    command = {
        "command_type": "TENANT_TRANSITION",
        "command_id": _bounded_text(payload["command_id"], "command_id"),
        "tenant_id": normalize_registry_id(tenant_id, field_name="tenant_id"),
        "target_state": target,
        "expected_revision": revision,
        "reason_code": _bounded_text(payload["reason_code"], "reason_code"),
    }
    return _hash_command(command)


def register_tenant_administration_routes(
    app: FastAPI, *, service: OaTenantAdministrationService
) -> None:
    @app.post("/internal/v1/admin/platform-grants/bootstrap", response_model=None)
    def bootstrap_platform_admin(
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
        auth = _authorize_admin_route(
            request, authorization, required_scope=OA_PLATFORM_BOOTSTRAP_SCOPE
        )
        if auth is not None:
            return auth
        context = _route_context(
            request,
            actor_tenant_id=actor_tenant_id,
            actor_subject_id=actor_subject_id,
            bootstrap_authorized=True,
        )
        return _invoke(
            request, lambda: service.bootstrap_platform_admin(payload, context=context)
        )

    @app.post("/internal/v1/admin/tenants", response_model=None)
    def provision_tenant(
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
        auth = _authorize_admin_route(
            request,
            authorization,
            required_scope=OA_PLATFORM_TENANT_ADMIN_SERVICE_SCOPE,
        )
        if auth is not None:
            return auth
        return _invoke(
            request,
            lambda: service.provision_tenant(
                payload,
                context=_route_context(
                    request,
                    actor_tenant_id=actor_tenant_id,
                    actor_subject_id=actor_subject_id,
                ),
            ),
        )

    @app.patch("/internal/v1/admin/tenants/{tenant_id}/lifecycle", response_model=None)
    def transition_tenant(
        tenant_id: str,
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
        auth = _authorize_admin_route(
            request,
            authorization,
            required_scope=OA_PLATFORM_TENANT_ADMIN_SERVICE_SCOPE,
        )
        if auth is not None:
            return auth
        return _invoke(
            request,
            lambda: service.transition_tenant(
                tenant_id=tenant_id,
                payload=payload,
                context=_route_context(
                    request,
                    actor_tenant_id=actor_tenant_id,
                    actor_subject_id=actor_subject_id,
                ),
            ),
        )


def _authorize_admin_route(
    request: Request, authorization: str | None, *, required_scope: str
) -> JSONResponse | None:
    required_scopes = (DEFAULT_SERVICE_SCOPE,)
    if getattr(request.app.state, "service_token_admission", None) is None:
        result = validate_authorization_header(
            authorization,
            expected_audience="nex-oa",
            required_scopes=required_scopes,
        )
        if not result.ok:
            status_code = 403 if result.error_code == "TOKEN_SCOPE_MISSING" else 401
            return problem_response(
                request,
                status_code=status_code,
                error_code=result.error_code or "SERVICE_CLAIM_INVALID",
                title=(
                    "Authorization failed"
                    if status_code == 403
                    else "Authentication failed"
                ),
                detail=result.detail
                or "OA administration requires a valid service claim",
                type_uri="https://nex-platform.local/problems/tenant-administration-authorization",
            )
    compatibility_scope = (
        OA_PLATFORM_TENANT_ADMIN_SERVICE_SCOPE
        if required_scope == OA_PLATFORM_TENANT_ADMIN_SERVICE_SCOPE
        else None
    )
    canonical_scope = (
        OA_PLATFORM_TENANT_ADMIN_SCOPE
        if required_scope == OA_PLATFORM_TENANT_ADMIN_SERVICE_SCOPE
        else required_scope
    )
    return authorize_oa_admin_service_request(
        request,
        authorization,
        required_scope=canonical_scope,
        compatibility_scope=compatibility_scope,
        route_class="ADMIN",
    )


def _route_context(
    request: Request,
    *,
    actor_tenant_id: str | None,
    actor_subject_id: str | None,
    bootstrap_authorized: bool = False,
) -> dict[str, Any]:
    claims = authenticated_oa_service_claims(request)
    context: dict[str, Any] = {
        "actor_tenant_id": actor_tenant_id,
        "actor_subject_id": actor_subject_id,
        "actor_service_id": claims.service_id,
        "request_id": request_id_from_headers(request),
        "trace_id": trace_id_from_headers(request),
        "bootstrap_authorized": bootstrap_authorized,
    }
    return context


def _invoke(request: Request, operation: Any) -> dict[str, Any] | JSONResponse:
    try:
        result = operation()
    except OaTenantAdministrationError as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="Tenant administration request failed",
            detail=exc.detail,
            type_uri="https://nex-platform.local/problems/tenant-administration-failed",
        )
    return {
        **result,
        "request_id": request_id_from_headers(request),
        "trace_id": trace_id_from_headers(request),
    }


def _platform_grant_result(
    command: Mapping[str, Any], grants: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "response_schema_version": OA_TENANT_ADMINISTRATION_SCHEMA_VERSION,
        "operation": "PLATFORM_ADMIN_GRANT",
        "command_id": command["command_id"],
        "subject_tenant_id": command["subject_tenant_id"],
        "subject_id": command["subject_id"],
        "grants": grants,
    }


def _tenant_provision_result(
    command: Mapping[str, Any],
    *,
    tenant: Mapping[str, Any],
    subject: Mapping[str, Any],
    membership: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "response_schema_version": OA_TENANT_ADMINISTRATION_SCHEMA_VERSION,
        "operation": "TENANT_PROVISION",
        "command_id": command["command_id"],
        "tenant": {**deepcopy(dict(tenant)), **_lifecycle_projection(tenant)},
        "first_admin": {
            "subject_id": subject["subject_id"],
            "subject_status": subject["status"],
            "membership_status": membership["status"],
            "role": OA_TENANT_ADMIN_ROLE,
            "scopes": list(OA_TENANT_ADMIN_SCOPES),
        },
        "credential_bootstrap_ref": command["credential_bootstrap_ref"],
    }


def _tenant_transition_result(
    command: Mapping[str, Any], *, tenant: Mapping[str, Any]
) -> dict[str, Any]:
    return {
        "response_schema_version": OA_TENANT_ADMINISTRATION_SCHEMA_VERSION,
        "operation": "TENANT_TRANSITION",
        "command_id": command["command_id"],
        "tenant": {**deepcopy(dict(tenant)), **_lifecycle_projection(tenant)},
        "reason_code": command["reason_code"],
    }


def _require_transition(
    *, current: str, target: str, revision: int, expected_revision: int
) -> None:
    if revision != expected_revision:
        raise _conflict("Tenant lifecycle revision is stale")
    if current == target:
        raise _conflict("Tenant lifecycle transition is already applied")
    if target not in _TENANT_TRANSITIONS.get(current, frozenset()):
        raise _conflict(
            f"Tenant lifecycle transition is not allowed: {current} -> {target}"
        )


def _require_fields(
    payload: Mapping[str, Any],
    allowed: set[str],
    *,
    required: set[str] | None = None,
) -> None:
    unexpected = sorted(set(payload) - allowed)
    if unexpected:
        raise _invalid(f"unsupported field: {unexpected[0]}")
    missing = sorted((required or allowed) - set(payload))
    if missing:
        raise _invalid(f"required field is missing: {missing[0]}")


def _hash_command(command: dict[str, Any]) -> dict[str, Any]:
    return {
        **command,
        "payload_hash": semantic_sha256_hash_ref(
            {key: value for key, value in command.items() if key != "command_id"}
        ),
    }


def _bounded_text(value: object, field_name: str, *, maximum: int = 128) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise _invalid(
            f"{field_name} must be a non-empty string of at most {maximum} characters"
        )
    return value.strip()


def _context_text(context: Mapping[str, Any], field_name: str) -> str:
    return _bounded_text(context.get(field_name), field_name)


def _actor_ref(context: Mapping[str, Any]) -> str:
    actor_tenant = context.get("actor_tenant_id")
    actor_subject = context.get("actor_subject_id")
    if actor_tenant and actor_subject:
        return f"oa.user:{actor_tenant}:{actor_subject}"
    return f"nex.service:{_context_text(context, 'actor_service_id')}"


def _lifecycle_projection(record: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "lifecycle_state": str(
            record.get("lifecycle_state", _legacy_lifecycle(record))
        ),
        "lifecycle_revision": int(record.get("lifecycle_revision", 1)),
        "activated_at": record.get("activated_at"),
        "suspended_at": record.get("suspended_at"),
        "retired_at": record.get("retired_at"),
    }


def _legacy_lifecycle(record: Mapping[str, Any]) -> str:
    return {
        "ACTIVE": "ACTIVE",
        "DISABLED": "SUSPENDED",
        "DELETED": "RETIRED",
    }.get(str(record.get("status")), "SUSPENDED")


def _stable_id(kind: str, *parts: str) -> str:
    return str(uuid5(NAMESPACE_URL, ":".join((kind, *parts))))


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _invalid(detail: str) -> OaTenantAdministrationError:
    return OaTenantAdministrationError(400, "oa.admin_payload_invalid", detail)


def _forbidden(detail: str) -> OaTenantAdministrationError:
    return OaTenantAdministrationError(403, "oa.admin_authority_forbidden", detail)


def _not_found(target: str) -> OaTenantAdministrationError:
    return OaTenantAdministrationError(
        404, "oa.admin_target_not_found", f"{target} was not found"
    )


def _conflict(detail: str) -> OaTenantAdministrationError:
    return OaTenantAdministrationError(409, "oa.admin_state_conflict", detail)


def _idempotency_conflict() -> OaTenantAdministrationError:
    return OaTenantAdministrationError(
        409,
        "oa.admin_idempotency_conflict",
        "command_id was already used with different semantics",
    )
