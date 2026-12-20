from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Protocol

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

from nex_oa.auth_events import OaAuthEventError, OaAuthEventRepository
from nex_oa.authorization_repository import InMemoryOaAuthorizationRepository
from nex_oa.authorization_resolver import canonical_human_scope
from nex_oa.credentials import (
    InMemoryOaCredentialRegistry,
    employee_id_original_from_payload,
)
from nex_oa.human_authority_profiles import (
    OA_AUTHORITY_PROFILE_TENANT_ADMIN,
    resolve_human_authority_profile,
)
from nex_oa.memberships import (
    InMemoryOaTenantMembershipRegistry,
)
from nex_oa.service_auth import (
    authenticated_oa_service_claims,
    authorize_oa_admin_service_request,
    authorize_oa_service_request,
)
from nex_oa.sessions import InMemoryOaSessionRegistry, build_revoked_session_record
from nex_oa.subjects import InMemoryOaSubjectRegistry, normalize_registry_id

OA_TENANT_USER_ADMIN_SCHEMA_VERSION = "oa_tenant_user_administration.v1"
OA_TENANT_IDENTITY_ADMIN_SCOPE = "tenant:identity:admin"
OA_TENANT_IDENTITY_ADMIN_SERVICE_SCOPE = "tenant.identity:admin"
OA_TENANT_AUDIT_READ_SCOPE = "tenant:audit:read"
OA_TENANT_AUDIT_READ_SERVICE_SCOPE = "tenant.audit:read"
OA_TENANT_ADMIN_GROUP_ID = "tenant-admins"
OA_PROJECT_APPLICATION_CREATE_SCOPE = "project:application:create"
OA_PROJECT_APPLICATION_DIRECTORY_SCHEMA_VERSION = "oa_project_application_directory.v1"
USER_LIFECYCLE_STATES = frozenset({"ACTIVE", "SUSPENDED"})


@dataclass
class OaTenantUserAdministrationError(Exception):
    status_code: int
    error_code: str
    detail: str
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


class OaTenantUserAdministrationRepository(Protocol):
    def actor_has_scope(
        self, *, tenant_id: str, subject_id: str, scope: str
    ) -> bool: ...

    def resolve_user_identities(
        self, *, tenant_id: str, subject_ids: Sequence[str]
    ) -> Mapping[str, Mapping[str, str]]: ...

    def list_active_user_identities(
        self, *, tenant_id: str, limit: int
    ) -> Sequence[Mapping[str, str]]: ...

    def get_user(self, *, tenant_id: str, subject_id: str) -> dict[str, Any] | None: ...

    def create_user(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]: ...

    def update_user(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]: ...

    def transition_user(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]: ...

    def activate_initial_credential(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]: ...


@dataclass
class InMemoryOaTenantUserAdministrationRepository:
    subject_registry: InMemoryOaSubjectRegistry
    membership_registry: InMemoryOaTenantMembershipRegistry
    credential_registry: InMemoryOaCredentialRegistry
    session_registry: InMemoryOaSessionRegistry
    authorization_repository: InMemoryOaAuthorizationRepository
    auth_event_repository: OaAuthEventRepository
    events_by_command: dict[str, dict[str, Any]] = field(default_factory=dict)

    def actor_has_scope(self, *, tenant_id: str, subject_id: str, scope: str) -> bool:
        snapshot = self.membership_registry.get_membership(
            tenant_id=tenant_id, subject_id=subject_id
        )
        if snapshot is None:
            return False
        membership = snapshot["membership"]
        granted = {canonical_human_scope(str(item)) for item in membership["scopes"]}
        return membership["status"] == "ACTIVE" and scope in granted

    def resolve_user_identities(
        self, *, tenant_id: str, subject_ids: Sequence[str]
    ) -> Mapping[str, Mapping[str, str]]:
        identities: dict[str, dict[str, str]] = {}
        for subject_id in dict.fromkeys(subject_ids):
            snapshot = self.subject_registry.get_subject(
                tenant_id=tenant_id, subject_id=subject_id
            )
            if snapshot is None:
                continue
            subject = snapshot["subject"]
            identities[subject_id] = {
                "account_id": subject_id,
                "display_name": str(subject["display_name"]),
            }
        return identities

    def list_active_user_identities(
        self, *, tenant_id: str, limit: int
    ) -> Sequence[Mapping[str, str]]:
        items: list[dict[str, str]] = []
        for (member_tenant, subject_id), membership in sorted(
            self.membership_registry.memberships.items()
        ):
            if member_tenant != tenant_id or membership.get("status") != "ACTIVE":
                continue
            snapshot = self.subject_registry.get_subject(
                tenant_id=tenant_id, subject_id=subject_id
            )
            if snapshot is None or snapshot["subject"].get("status") != "ACTIVE":
                continue
            subject = snapshot["subject"]
            items.append(
                {
                    "subject_id": subject_id,
                    "account_id": subject_id,
                    "display_name": str(subject["display_name"]),
                }
            )
            if len(items) == limit:
                break
        return items

    def list_user_identity_candidates(
        self, *, tenant_id: str, limit: int
    ) -> Sequence[Mapping[str, Any]]:
        items: list[dict[str, Any]] = []
        for (member_tenant, subject_id), membership in sorted(
            self.membership_registry.memberships.items()
        ):
            if member_tenant != tenant_id:
                continue
            snapshot = self.subject_registry.get_subject(
                tenant_id=tenant_id, subject_id=subject_id
            )
            if snapshot is None:
                continue
            subject = snapshot["subject"]
            items.append(
                {
                    "subject_id": subject_id,
                    "employee_id": subject_id,
                    "display_name": str(subject["display_name"]),
                    "subject_status": str(subject["status"]),
                    "membership_status": str(membership["status"]),
                    "subject_revision": int(subject["revision"]),
                    "membership_revision": int(membership["revision"]),
                }
            )
            if len(items) == limit:
                break
        return items

    def get_user(self, *, tenant_id: str, subject_id: str) -> dict[str, Any] | None:
        subject_snapshot = self.subject_registry.get_subject(
            tenant_id=tenant_id, subject_id=subject_id
        )
        membership_snapshot = self.membership_registry.get_membership(
            tenant_id=tenant_id, subject_id=subject_id
        )
        if subject_snapshot is None or membership_snapshot is None:
            return None
        return _user_projection(
            tenant_id=tenant_id,
            subject_id=subject_id,
            subject=subject_snapshot["subject"],
            membership=membership_snapshot["membership"],
        )

    def create_user(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        replay = self._replay(command)
        if replay is not None:
            return replay
        tenant_id = str(command["tenant_id"])
        subject_id = str(command["subject_id"])
        if self.subject_registry.get_tenant(tenant_id) is None:
            raise _not_found("Tenant")
        if (
            self.subject_registry.get_subject(
                tenant_id=tenant_id, subject_id=subject_id
            )
            is not None
        ):
            raise _conflict("Tenant user already exists")
        subject = self.subject_registry.ensure_subject(
            {
                "tenant_id": tenant_id,
                "tenant_display_name": tenant_id,
                "subject_id": subject_id,
                "display_name": command["display_name"],
                "metadata": command["metadata"],
            }
        )
        profile = resolve_human_authority_profile(command["authority_profile"])
        membership = self.membership_registry.ensure_membership(
            {
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "roles": list(profile.roles),
                "scopes": list(profile.scopes),
                "metadata": {
                    "credential_bootstrap_ref": command["credential_bootstrap_ref"]
                },
            }
        )
        if profile.code == OA_AUTHORITY_PROFILE_TENANT_ADMIN:
            self.authorization_repository.upsert_group_member(
                {
                    "tenant_id": tenant_id,
                    "group_id": OA_TENANT_ADMIN_GROUP_ID,
                    "subject_id": subject_id,
                    "status": "ACTIVE",
                    "metadata": {"authority_profile": profile.code},
                },
                context={
                    "command_id": f"{command['command_id']}:tenant-admin-group",
                    "actor_ref": str(context.get("actor_subject_id") or "system"),
                    "request_id": str(
                        context.get("request_id") or command["command_id"]
                    ),
                    "trace_id": str(context.get("trace_id") or command["command_id"]),
                },
            )
        result = _user_result(
            command,
            operation="USER_CREATE",
            subject=subject["subject"],
            membership=membership["membership"],
            revoked_session_count=0,
            disabled_group_count=0,
        )
        self._remember(command, result)
        return result

    def update_user(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        replay = self._replay(command)
        if replay is not None:
            return replay
        key = (str(command["tenant_id"]), str(command["subject_id"]))
        subject = self.subject_registry.subjects.get(key)
        membership = self.membership_registry.memberships.get(key)
        if subject is None or membership is None:
            raise _not_found("Tenant user")
        _require_revision(subject, int(command["expected_revision"]), "subject")
        if "display_name" in command:
            subject["display_name"] = command["display_name"]
        if "metadata" in command:
            subject["metadata"] = deepcopy(dict(command["metadata"]))
        subject["revision"] = int(subject.get("revision", 1)) + 1
        result = _user_result(
            command,
            operation="USER_UPDATE",
            subject=subject,
            membership=membership,
            revoked_session_count=0,
            disabled_group_count=0,
        )
        self._remember(command, result)
        return result

    def transition_user(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        replay = self._replay(command)
        if replay is not None:
            return replay
        tenant_id = str(command["tenant_id"])
        subject_id = str(command["subject_id"])
        key = (tenant_id, subject_id)
        subject = self.subject_registry.subjects.get(key)
        membership = self.membership_registry.memberships.get(key)
        if subject is None or membership is None:
            raise _not_found("Tenant user")
        _require_revision(subject, int(command["expected_subject_revision"]), "subject")
        _require_revision(
            membership, int(command["expected_membership_revision"]), "membership"
        )
        current = _user_state(subject, membership)
        target = str(command["target_state"])
        if current == target:
            raise _conflict("Tenant user lifecycle transition is already applied")
        if target == "SUSPENDED" and self._is_last_active_tenant_admin(
            tenant_id, subject_id
        ):
            raise _conflict("last active Tenant Admin cannot be suspended")
        target_status = "ACTIVE" if target == "ACTIVE" else "DISABLED"
        subject["status"] = target_status
        subject["revision"] = int(subject.get("revision", 1)) + 1
        membership["status"] = target_status
        membership["revision"] = int(membership.get("revision", 1)) + 1
        revoked = 0
        disabled_groups = 0
        if target == "SUSPENDED":
            for credential in self.credential_registry.credentials.values():
                subject_ref = credential.get("subject_ref") or {}
                if (
                    credential.get("tenant_ref", {}).get("id") == tenant_id
                    and subject_ref.get("id") == subject_id
                ):
                    credential["status"] = "DISABLED"
            for session_id, session in tuple(self.session_registry.sessions.items()):
                if (
                    _session_belongs_to(session, tenant_id, subject_id)
                    and session.get("status") == "ACTIVE"
                ):
                    updated, _, _ = build_revoked_session_record(session)
                    self.session_registry.sessions[session_id] = updated
                    revoked += 1
            for group_member in self.authorization_repository.group_members.values():
                if (
                    group_member.get("tenant_id") == tenant_id
                    and group_member.get("subject_id") == subject_id
                    and group_member.get("status") == "ACTIVE"
                ):
                    group_member["status"] = "DISABLED"
                    group_member["revision"] = int(group_member["revision"]) + 1
                    disabled_groups += 1
            self.auth_event_repository.record_event(
                _forced_revocation_event(
                    command, context=context, revoked_session_count=revoked
                )
            )
        else:
            for credential in self.credential_registry.credentials.values():
                subject_ref = credential.get("subject_ref") or {}
                if (
                    credential.get("tenant_ref", {}).get("id") == tenant_id
                    and subject_ref.get("id") == subject_id
                    and credential.get("status") == "DISABLED"
                ):
                    credential["status"] = "PASSWORD_RESET_REQUIRED"
        result = _user_result(
            command,
            operation="USER_TRANSITION",
            subject=subject,
            membership=membership,
            revoked_session_count=revoked,
            disabled_group_count=disabled_groups,
        )
        self._remember(command, result)
        return result

    def activate_initial_credential(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        replay = self._replay(command)
        if replay is not None:
            return replay
        tenant_id = str(command["tenant_id"])
        subject_id = str(command["subject_id"])
        membership_snapshot = self.membership_registry.get_membership(
            tenant_id=tenant_id, subject_id=subject_id
        )
        if membership_snapshot is None:
            raise _not_found("Tenant user membership")
        membership = membership_snapshot["membership"]
        if membership.get("status") != "ACTIVE":
            raise _conflict("initial credential requires an active Tenant membership")
        metadata = membership.get("metadata") or {}
        if (
            metadata.get("credential_bootstrap_ref")
            != command["credential_bootstrap_ref"]
        ):
            raise _conflict("credential bootstrap reference does not match membership")
        employee_id = str(command["employee_id"])
        existing = self.credential_registry.get_credential(
            tenant_id=tenant_id, employee_id=employee_id
        )
        if existing is None:
            for record in self.credential_registry.credentials.values():
                if (
                    record.get("tenant_ref", {}).get("id") == tenant_id
                    and record.get("subject_ref", {}).get("id") == subject_id
                ):
                    raise _conflict("Tenant user already has a local credential")
            existing = self.credential_registry.ensure_credential(
                {
                    "tenant_id": tenant_id,
                    "subject_id": subject_id,
                    "employee_id": employee_id,
                    "password": command["password"],
                    "credential_metadata": {
                        "credential_bootstrap_ref": command["credential_bootstrap_ref"],
                        "activation_source": "tenant_user_administration",
                    },
                }
            )
            credential_replay = False
        else:
            credential = existing["credential"]
            if credential.get("subject_ref", {}).get("id") != subject_id:
                raise _conflict("employee ID is already bound to another Tenant user")
            if (
                credential.get("metadata", {}).get("credential_bootstrap_ref")
                != command["credential_bootstrap_ref"]
            ):
                raise _conflict(
                    "local credential was activated by another bootstrap reference"
                )
            credential_replay = True
        result = _credential_activation_result(
            command,
            credential_id=str(existing["credential"]["credential_id"]),
            credential_status=str(existing["credential"]["status"]),
            replay=credential_replay,
        )
        self._remember(command, result)
        return result

    def _is_last_active_tenant_admin(self, tenant_id: str, subject_id: str) -> bool:
        target = self.authorization_repository.group_members.get(
            (tenant_id, OA_TENANT_ADMIN_GROUP_ID, subject_id)
        )
        if target is None or target.get("status") != "ACTIVE":
            return False
        active = sum(
            1
            for item in self.authorization_repository.group_members.values()
            if item.get("tenant_id") == tenant_id
            and item.get("group_id") == OA_TENANT_ADMIN_GROUP_ID
            and item.get("status") == "ACTIVE"
        )
        return active <= 1

    def _replay(self, command: Mapping[str, Any]) -> dict[str, Any] | None:
        event = self.events_by_command.get(str(command["command_id"]))
        if event is None:
            return None
        if event["payload_hash"] != command["payload_hash"]:
            raise _conflict("command identity was reused with different semantics")
        return deepcopy(event["result"])

    def _remember(self, command: Mapping[str, Any], result: Mapping[str, Any]) -> None:
        self.events_by_command[str(command["command_id"])] = {
            "payload_hash": command["payload_hash"],
            "result": deepcopy(dict(result)),
        }


@dataclass
class OaTenantUserAdministrationService:
    repository: OaTenantUserAdministrationRepository
    auth_event_repository: OaAuthEventRepository

    def create_user(
        self,
        *,
        tenant_id: str,
        payload: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_tenant_actor(tenant_id, context, OA_TENANT_IDENTITY_ADMIN_SCOPE)
        return self.repository.create_user(
            build_user_create_command(tenant_id, payload), context=context
        )

    def get_user(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_tenant_actor(tenant_id, context, OA_TENANT_IDENTITY_ADMIN_SCOPE)
        result = self.repository.get_user(
            tenant_id=tenant_id, subject_id=subject_id
        )
        if result is None:
            raise _not_found("Tenant user")
        return result

    def update_user(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        payload: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_tenant_actor(tenant_id, context, OA_TENANT_IDENTITY_ADMIN_SCOPE)
        return self.repository.update_user(
            build_user_update_command(tenant_id, subject_id, payload), context=context
        )

    def transition_user(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        payload: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_tenant_actor(tenant_id, context, OA_TENANT_IDENTITY_ADMIN_SCOPE)
        if subject_id == context.get("actor_subject_id"):
            raise _conflict("Tenant Admin cannot suspend or reactivate itself")
        return self.repository.transition_user(
            build_user_transition_command(tenant_id, subject_id, payload),
            context=context,
        )

    def activate_initial_credential(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        payload: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_tenant_actor(tenant_id, context, OA_TENANT_IDENTITY_ADMIN_SCOPE)
        return self.repository.activate_initial_credential(
            build_initial_credential_activation_command(tenant_id, subject_id, payload),
            context=context,
        )

    def list_access_events(
        self,
        *,
        tenant_id: str,
        subject_id: str | None,
        event_type: str | None,
        limit: int,
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_tenant_actor(tenant_id, context, OA_TENANT_AUDIT_READ_SCOPE)
        try:
            events = self.auth_event_repository.list_events(
                tenant_id=tenant_id,
                subject_id=subject_id,
                event_type=event_type,
                limit=limit,
            )
        except OaAuthEventError as exc:
            raise OaTenantUserAdministrationError(
                exc.status_code, exc.error_code, exc.detail, exc.retryable
            ) from exc
        subject_ids = tuple(
            dict.fromkeys(
                subject_id
                for event in events
                if (subject_id := _event_subject_id(event)) is not None
            )
        )
        identities = self.repository.resolve_user_identities(
            tenant_id=tenant_id, subject_ids=subject_ids
        )
        events = [
            _access_event_with_identity(event, identities=identities)
            for event in events
        ]
        return {
            "response_schema_version": OA_TENANT_USER_ADMIN_SCHEMA_VERSION,
            "operation": "ACCESS_EVENT_LIST",
            "tenant_id": tenant_id,
            "events": events,
            "count": len(events),
        }

    def list_project_application_directory(
        self,
        *,
        tenant_id: str,
        limit: int,
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        self._require_tenant_actor(
            tenant_id, context, OA_PROJECT_APPLICATION_CREATE_SCOPE
        )
        items = self.repository.list_active_user_identities(
            tenant_id=tenant_id, limit=limit
        )
        return {
            "schema_version": OA_PROJECT_APPLICATION_DIRECTORY_SCHEMA_VERSION,
            "tenant_id": tenant_id,
            "items": [dict(item) for item in items],
            "count": len(items),
        }

    def _require_tenant_actor(
        self, tenant_id: str, context: Mapping[str, Any], scope: str
    ) -> None:
        target_tenant = normalize_registry_id(tenant_id, field_name="tenant_id")
        actor_tenant = _text(context.get("actor_tenant_id"), "actor_tenant_id")
        actor_subject = _text(context.get("actor_subject_id"), "actor_subject_id")
        if target_tenant != actor_tenant:
            raise _forbidden("cross-Tenant administration is denied")
        if not self.repository.actor_has_scope(
            tenant_id=actor_tenant, subject_id=actor_subject, scope=scope
        ):
            raise _forbidden(f"active Tenant authority is required: {scope}")


def _event_subject_id(event: Mapping[str, Any]) -> str | None:
    subject_ref = event.get("subject_ref")
    if not isinstance(subject_ref, Mapping):
        return None
    subject_id = subject_ref.get("id")
    return subject_id if isinstance(subject_id, str) and subject_id else None


def _access_event_with_identity(
    event: Mapping[str, Any],
    *,
    identities: Mapping[str, Mapping[str, str]],
) -> dict[str, Any]:
    projected = dict(event)
    subject_id = _event_subject_id(event)
    if subject_id is None:
        return projected
    identity = identities.get(subject_id)
    projected["subject_identity"] = {
        "account_id": subject_id,
        "display_name": identity.get("display_name") if identity else None,
    }
    return projected


def build_user_create_command(
    tenant_id: str, payload: Mapping[str, Any]
) -> dict[str, Any]:
    allowed = {
        "command_id",
        "subject_id",
        "display_name",
        "credential_bootstrap_ref",
        "metadata",
        "authority_profile",
    }
    _fields(
        payload,
        allowed,
        required=allowed - {"metadata", "authority_profile"},
    )
    metadata = payload.get("metadata", {})
    if not isinstance(metadata, Mapping):
        raise _invalid("metadata must be an object")
    try:
        authority_profile = resolve_human_authority_profile(
            payload.get("authority_profile")
        ).code
    except ValueError as exc:
        raise _invalid(str(exc)) from exc
    return _hash(
        {
            "command_type": "USER_CREATE",
            "command_id": _text(payload["command_id"], "command_id"),
            "tenant_id": normalize_registry_id(tenant_id, field_name="tenant_id"),
            "subject_id": normalize_registry_id(
                payload["subject_id"], field_name="subject_id"
            ),
            "display_name": _text(payload["display_name"], "display_name", maximum=120),
            "credential_bootstrap_ref": _text(
                payload["credential_bootstrap_ref"], "credential_bootstrap_ref"
            ),
            "metadata": deepcopy(dict(metadata)),
            "authority_profile": authority_profile,
        }
    )


def build_user_update_command(
    tenant_id: str, subject_id: str, payload: Mapping[str, Any]
) -> dict[str, Any]:
    allowed = {"command_id", "expected_revision", "display_name", "metadata"}
    _fields(payload, allowed, required={"command_id", "expected_revision"})
    if not ({"display_name", "metadata"} & set(payload)):
        raise _invalid("at least one user profile field is required")
    revision = _positive_revision(payload["expected_revision"], "expected_revision")
    command: dict[str, Any] = {
        "command_type": "USER_UPDATE",
        "command_id": _text(payload["command_id"], "command_id"),
        "tenant_id": normalize_registry_id(tenant_id, field_name="tenant_id"),
        "subject_id": normalize_registry_id(subject_id, field_name="subject_id"),
        "expected_revision": revision,
    }
    if "display_name" in payload:
        command["display_name"] = _text(
            payload["display_name"], "display_name", maximum=120
        )
    if "metadata" in payload:
        if not isinstance(payload["metadata"], Mapping):
            raise _invalid("metadata must be an object")
        command["metadata"] = deepcopy(dict(payload["metadata"]))
    return _hash(command)


def build_user_transition_command(
    tenant_id: str, subject_id: str, payload: Mapping[str, Any]
) -> dict[str, Any]:
    allowed = {
        "command_id",
        "target_state",
        "expected_subject_revision",
        "expected_membership_revision",
        "reason_code",
    }
    _fields(payload, allowed)
    target = _text(payload["target_state"], "target_state").upper()
    if target not in USER_LIFECYCLE_STATES:
        raise _invalid("target_state must be ACTIVE or SUSPENDED")
    return _hash(
        {
            "command_type": "USER_TRANSITION",
            "command_id": _text(payload["command_id"], "command_id"),
            "tenant_id": normalize_registry_id(tenant_id, field_name="tenant_id"),
            "subject_id": normalize_registry_id(subject_id, field_name="subject_id"),
            "target_state": target,
            "expected_subject_revision": _positive_revision(
                payload["expected_subject_revision"], "expected_subject_revision"
            ),
            "expected_membership_revision": _positive_revision(
                payload["expected_membership_revision"],
                "expected_membership_revision",
            ),
            "reason_code": _text(payload["reason_code"], "reason_code"),
        }
    )


def build_initial_credential_activation_command(
    tenant_id: str, subject_id: str, payload: Mapping[str, Any]
) -> dict[str, Any]:
    allowed = {
        "command_id",
        "employee_id",
        "credential_bootstrap_ref",
        "initial_password",
    }
    _fields(payload, allowed)
    password = _text(payload["initial_password"], "initial_password", maximum=256)
    if len(password) < 8:
        raise _invalid("initial_password must contain at least 8 characters")
    command = _hash(
        {
            "command_type": "INITIAL_CREDENTIAL_ACTIVATE",
            "command_id": _text(payload["command_id"], "command_id"),
            "tenant_id": normalize_registry_id(tenant_id, field_name="tenant_id"),
            "subject_id": normalize_registry_id(subject_id, field_name="subject_id"),
            "employee_id": employee_id_original_from_payload(payload),
            "credential_bootstrap_ref": _text(
                payload["credential_bootstrap_ref"], "credential_bootstrap_ref"
            ),
        }
    )
    # The secret is intentionally attached after semantic hashing so it can
    # never enter command identity, audit details, or replay evidence.
    command["password"] = password
    return command


def register_tenant_user_administration_routes(
    app: FastAPI, *, service: OaTenantUserAdministrationService
) -> None:
    @app.get(
        "/internal/v1/tenants/{tenant_id}/project-application-directory",
        response_model=None,
    )
    def list_project_application_directory(
        tenant_id: str,
        request: Request,
        limit: int = Query(default=500, ge=1, le=500),
        authorization: str | None = Header(default=None),
        actor_tenant_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Tenant-Id"
        ),
        actor_subject_id: str | None = Header(
            default=None, alias="X-NeX-Actor-Subject-Id"
        ),
    ):
        auth = authorize_oa_service_request(
            request,
            authorization,
            required_scopes=(DEFAULT_SERVICE_SCOPE,),
            route_class="READ",
        )
        if auth is not None:
            return auth
        try:
            result = service.list_project_application_directory(
                tenant_id=tenant_id,
                limit=limit,
                context=_context(request, actor_tenant_id, actor_subject_id),
            )
        except OaTenantUserAdministrationError as exc:
            return problem_response(
                request,
                status_code=exc.status_code,
                error_code=exc.error_code,
                title="Project application directory request failed",
                detail=exc.detail,
                retryable=exc.retryable,
            )
        return {
            **result,
            "request_id": request_id_from_headers(request),
            "trace_id": trace_id_from_headers(request),
        }

    @app.post("/internal/v1/admin/tenants/{tenant_id}/users", response_model=None)
    def create_user(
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
        return _route(
            request,
            authorization,
            OA_TENANT_IDENTITY_ADMIN_SERVICE_SCOPE,
            lambda: service.create_user(
                tenant_id=tenant_id,
                payload=payload,
                context=_context(request, actor_tenant_id, actor_subject_id),
            ),
        )

    @app.get(
        "/internal/v1/admin/tenants/{tenant_id}/users/{subject_id}",
        response_model=None,
    )
    def get_user(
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
            OA_TENANT_IDENTITY_ADMIN_SERVICE_SCOPE,
            lambda: service.get_user(
                tenant_id=tenant_id,
                subject_id=subject_id,
                context=_context(request, actor_tenant_id, actor_subject_id),
            ),
        )

    @app.patch(
        "/internal/v1/admin/tenants/{tenant_id}/users/{subject_id}",
        response_model=None,
    )
    def update_user(
        tenant_id: str,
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
        return _route(
            request,
            authorization,
            OA_TENANT_IDENTITY_ADMIN_SERVICE_SCOPE,
            lambda: service.update_user(
                tenant_id=tenant_id,
                subject_id=subject_id,
                payload=payload,
                context=_context(request, actor_tenant_id, actor_subject_id),
            ),
        )

    @app.patch(
        "/internal/v1/admin/tenants/{tenant_id}/users/{subject_id}/lifecycle",
        response_model=None,
    )
    def transition_user(
        tenant_id: str,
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
        return _route(
            request,
            authorization,
            OA_TENANT_IDENTITY_ADMIN_SERVICE_SCOPE,
            lambda: service.transition_user(
                tenant_id=tenant_id,
                subject_id=subject_id,
                payload=payload,
                context=_context(request, actor_tenant_id, actor_subject_id),
            ),
        )

    @app.post(
        "/internal/v1/admin/tenants/{tenant_id}/users/{subject_id}/"
        "credential-bootstrap/activate",
        response_model=None,
    )
    def activate_initial_credential(
        tenant_id: str,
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
        return _route(
            request,
            authorization,
            OA_TENANT_IDENTITY_ADMIN_SERVICE_SCOPE,
            lambda: service.activate_initial_credential(
                tenant_id=tenant_id,
                subject_id=subject_id,
                payload=payload,
                context=_context(request, actor_tenant_id, actor_subject_id),
            ),
        )

    @app.get(
        "/internal/v1/admin/tenants/{tenant_id}/access-events", response_model=None
    )
    def list_access_events(
        tenant_id: str,
        request: Request,
        subject_id: str | None = None,
        event_type: str | None = None,
        limit: int = Query(default=100, ge=1, le=200),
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
            OA_TENANT_AUDIT_READ_SERVICE_SCOPE,
            lambda: service.list_access_events(
                tenant_id=tenant_id,
                subject_id=subject_id,
                event_type=event_type,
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
    auth = _authorize(request, authorization, required_scope)
    if auth is not None:
        return auth
    try:
        result = operation()
    except OaTenantUserAdministrationError as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="Tenant user administration request failed",
            detail=exc.detail,
            type_uri="https://nex-platform.local/problems/tenant-user-administration",
        )
    return {
        **result,
        "request_id": request_id_from_headers(request),
        "trace_id": trace_id_from_headers(request),
    }


def _authorize(
    request: Request, authorization: str | None, required_scope: str
) -> JSONResponse | None:
    required_scopes = (DEFAULT_SERVICE_SCOPE,)
    if getattr(request.app.state, "service_token_admission", None) is None:
        result = validate_authorization_header(
            authorization,
            expected_audience="nex-oa",
            required_scopes=required_scopes,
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
                detail=result.detail
                or "Tenant administration service claim is invalid",
                type_uri="https://nex-platform.local/problems/tenant-user-authorization",
            )
    canonical_scope = {
        OA_TENANT_IDENTITY_ADMIN_SERVICE_SCOPE: OA_TENANT_IDENTITY_ADMIN_SCOPE,
        OA_TENANT_AUDIT_READ_SERVICE_SCOPE: OA_TENANT_AUDIT_READ_SCOPE,
    }.get(required_scope, required_scope)
    return authorize_oa_admin_service_request(
        request,
        authorization,
        required_scope=canonical_scope,
        compatibility_scope=required_scope,
        route_class="ADMIN",
    )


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


def _user_result(
    command: Mapping[str, Any],
    *,
    operation: str,
    subject: Mapping[str, Any],
    membership: Mapping[str, Any],
    revoked_session_count: int,
    disabled_group_count: int,
) -> dict[str, Any]:
    return {
        "response_schema_version": OA_TENANT_USER_ADMIN_SCHEMA_VERSION,
        "operation": operation,
        "command_id": command["command_id"],
        "tenant_id": command["tenant_id"],
        "user": {
            "subject_id": command["subject_id"],
            "display_name": subject["display_name"],
            "lifecycle_state": _user_state(subject, membership),
            "subject_revision": int(
                subject.get("subject_revision", subject.get("revision", 1))
            ),
            "membership_revision": int(
                membership.get("membership_revision", membership.get("revision", 1))
            ),
        },
        "revoked_session_count": revoked_session_count,
        "disabled_group_count": disabled_group_count,
    }


def _user_projection(
    *,
    tenant_id: str,
    subject_id: str,
    subject: Mapping[str, Any],
    membership: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "response_schema_version": OA_TENANT_USER_ADMIN_SCHEMA_VERSION,
        "operation": "USER_GET",
        "tenant_id": tenant_id,
        "user": {
            "subject_id": subject_id,
            "display_name": str(subject["display_name"]),
            "lifecycle_state": _user_state(subject, membership),
            "subject_revision": int(
                subject.get("subject_revision", subject.get("revision", 1))
            ),
            "membership_revision": int(
                membership.get(
                    "membership_revision", membership.get("revision", 1)
                )
            ),
        },
    }


def _credential_activation_result(
    command: Mapping[str, Any],
    *,
    credential_id: str,
    credential_status: str,
    replay: bool,
) -> dict[str, Any]:
    return {
        "response_schema_version": OA_TENANT_USER_ADMIN_SCHEMA_VERSION,
        "operation": "INITIAL_CREDENTIAL_ACTIVATE",
        "command_id": command["command_id"],
        "tenant_id": command["tenant_id"],
        "subject_id": command["subject_id"],
        "employee_id": command["employee_id"],
        "credential_id": credential_id,
        "credential_status": credential_status,
        "bootstrap_ref_hash": semantic_sha256_hash_ref(
            {
                "domain": "OA-CREDENTIAL-BOOTSTRAP-REF-V1",
                "value": command["credential_bootstrap_ref"],
            }
        ),
        "replay": replay,
        "secret_included": False,
    }


def _user_state(subject: Mapping[str, Any], membership: Mapping[str, Any]) -> str:
    return (
        "ACTIVE"
        if subject.get("subject_status", subject.get("status")) == "ACTIVE"
        and membership.get("membership_status", membership.get("status")) == "ACTIVE"
        else "SUSPENDED"
    )


def _session_belongs_to(
    session: Mapping[str, Any], tenant_id: str, subject_id: str
) -> bool:
    return (
        session.get("tenant_ref", {}).get("id") == tenant_id
        and session.get("subject_ref", {}).get("id") == subject_id
    )


def _forced_revocation_event(
    command: Mapping[str, Any],
    *,
    context: Mapping[str, Any],
    revoked_session_count: int,
) -> dict[str, Any]:
    return {
        "event_type": "SESSION_REVOKED_ADMIN",
        "outcome": "SUCCEEDED",
        "tenant_id": command["tenant_id"],
        "subject_id": command["subject_id"],
        "actor_ref": (
            f"oa.user:{context['actor_tenant_id']}:{context['actor_subject_id']}"
        ),
        "request_id": context["request_id"],
        "trace_id": context["trace_id"],
        "details": {
            "revoked_session_count": revoked_session_count,
            "reason_code": command["reason_code"],
        },
    }


def _require_revision(record: Mapping[str, Any], expected: int, entity: str) -> None:
    if int(record.get("revision", 1)) != expected:
        raise _conflict(f"{entity} revision is stale")


def _fields(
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


def _positive_revision(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _invalid(f"{field_name} must be a positive integer")
    return value


def _text(value: object, field_name: str, *, maximum: int = 128) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise _invalid(
            f"{field_name} must be a non-empty string of at most {maximum} characters"
        )
    return value.strip()


def _hash(command: dict[str, Any]) -> dict[str, Any]:
    return {
        **command,
        "payload_hash": semantic_sha256_hash_ref(
            {key: value for key, value in command.items() if key != "command_id"}
        ),
    }


def _invalid(detail: str) -> OaTenantUserAdministrationError:
    return OaTenantUserAdministrationError(400, "oa.tenant_user_invalid", detail)


def _forbidden(detail: str) -> OaTenantUserAdministrationError:
    return OaTenantUserAdministrationError(403, "oa.tenant_user_forbidden", detail)


def _not_found(entity: str) -> OaTenantUserAdministrationError:
    return OaTenantUserAdministrationError(
        404, "oa.tenant_user_not_found", f"{entity} was not found"
    )


def _conflict(detail: str) -> OaTenantUserAdministrationError:
    return OaTenantUserAdministrationError(409, "oa.tenant_user_conflict", detail)
