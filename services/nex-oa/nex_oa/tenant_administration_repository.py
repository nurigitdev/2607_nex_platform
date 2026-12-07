from __future__ import annotations

import json
from collections.abc import Mapping
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from nex_runtime import PERSISTENCE_MODE_POSTGRES, ServicePersistenceRuntime
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from nex_oa.authorization_repository import InMemoryOaAuthorizationRepository
from nex_oa.authorization_resolver import canonical_human_scope
from nex_oa.memberships import InMemoryOaTenantMembershipRegistry
from nex_oa.sessions import InMemoryOaSessionRegistry
from nex_oa.subjects import InMemoryOaSubjectRegistry, normalize_registry_id
from nex_oa.tenant_administration import (
    OA_PLATFORM_SCOPES,
    OA_PLATFORM_TENANT_ADMIN_SCOPE,
    OA_TENANT_ADMIN_GROUP_ID,
    OA_TENANT_ADMIN_ROLE,
    OA_TENANT_ADMIN_ROLE_ID,
    OA_TENANT_ADMIN_ROLES,
    OA_TENANT_ADMIN_SCOPES,
    InMemoryOaTenantAdministrationRepository,
    OaTenantAdministrationError,
    OaTenantAdministrationRepository,
    _actor_ref,
    _conflict,
    _context_text,
    _idempotency_conflict,
    _legacy_lifecycle,
    _not_found,
    _platform_grant_result,
    _require_transition,
    _stable_id,
    _tenant_provision_result,
    _tenant_transition_result,
    _utc_now,
)


class SqlAlchemyOaTenantAdministrationRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def count_active_platform_admins(self) -> int:
        try:
            with self._session_factory() as session:
                value = session.execute(
                    text("""
                        SELECT COUNT(DISTINCT subject_tenant_id || ':' || subject_id)
                        FROM oa_platform_grant
                        WHERE scope = :scope AND status = 'ACTIVE'
                        """),
                    {"scope": OA_PLATFORM_TENANT_ADMIN_SCOPE},
                ).scalar_one()
                return int(value)
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def has_active_platform_scope(
        self, *, subject_tenant_id: str, subject_id: str, scope: str
    ) -> bool:
        tenant = normalize_registry_id(
            subject_tenant_id, field_name="subject_tenant_id"
        )
        subject = normalize_registry_id(subject_id, field_name="subject_id")
        try:
            with self._session_factory() as session:
                return (
                    session.execute(
                        text("""
                            SELECT 1
                            FROM oa_platform_grant
                            WHERE subject_tenant_id = :tenant_id
                              AND subject_id = :subject_id
                              AND scope = :scope
                              AND status = 'ACTIVE'
                            """),
                        {
                            "tenant_id": tenant,
                            "subject_id": subject,
                            "scope": canonical_human_scope(scope),
                        },
                    ).first()
                    is not None
                )
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def list_active_platform_grants(
        self, *, subject_tenant_id: str, subject_id: str
    ) -> tuple[dict[str, Any], ...]:
        tenant = normalize_registry_id(
            subject_tenant_id, field_name="subject_tenant_id"
        )
        subject = normalize_registry_id(subject_id, field_name="subject_id")
        try:
            with self._session_factory() as session:
                rows = session.execute(
                    text("""
                        SELECT grant_id, subject_tenant_id, subject_id, scope,
                               status, revision, granted_by_actor_ref,
                               created_at, updated_at
                        FROM oa_platform_grant
                        WHERE subject_tenant_id = :tenant_id
                          AND subject_id = :subject_id
                          AND status = 'ACTIVE'
                        ORDER BY scope
                        """),
                    {"tenant_id": tenant, "subject_id": subject},
                ).mappings()
                return tuple(_grant_from_row(row) for row in rows)
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def grant_platform_admin(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        return self._transaction(
            lambda session: self._grant_platform_admin(
                session, command=command, context=context
            )
        )

    def provision_tenant(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        return self._transaction(
            lambda session: self._provision_tenant(
                session, command=command, context=context
            )
        )

    def transition_tenant(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        return self._transaction(
            lambda session: self._transition_tenant(
                session, command=command, context=context
            )
        )

    def get_tenant(self, tenant_id: str) -> dict[str, Any] | None:
        tenant = normalize_registry_id(tenant_id, field_name="tenant_id")
        try:
            with self._session_factory() as session:
                row = self._select_tenant(session, tenant)
                return _tenant_from_row(row) if row is not None else None
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def _transaction(self, operation: Any) -> dict[str, Any]:
        session = self._session_factory()
        try:
            try:
                result = operation(session)
                session.commit()
                return result
            except Exception:
                session.rollback()
                raise
        except OaTenantAdministrationError:
            raise
        except IntegrityError as exc:
            raise _conflict("Tenant administration persistence conflict") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        finally:
            session.close()

    def _grant_platform_admin(
        self,
        session: Session,
        *,
        command: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        replay = self._replay(session, command)
        if replay is not None:
            return replay
        tenant_id = str(command["subject_tenant_id"])
        subject_id = str(command["subject_id"])
        active = session.execute(
            text("""
                SELECT 1
                FROM oa_subjects s
                JOIN oa_tenant_memberships m
                  ON m.tenant_id = s.tenant_id
                 AND m.subject_ref_type = s.subject_ref_type
                 AND m.subject_id = s.subject_id
                WHERE s.tenant_id = :tenant_id
                  AND s.subject_id = :subject_id
                  AND s.subject_ref_type = 'oa.user'
                  AND s.status = 'ACTIVE'
                  AND m.status = 'ACTIVE'
                """),
            {"tenant_id": tenant_id, "subject_id": subject_id},
        ).first()
        if active is None:
            raise _not_found("active Platform Admin subject and membership")
        now = _utc_now()
        grants: list[dict[str, Any]] = []
        for scope in OA_PLATFORM_SCOPES:
            grant_id = _stable_id("platform-grant", tenant_id, subject_id, scope)
            existing = (
                session.execute(
                    text("""
                    SELECT grant_id, subject_tenant_id, subject_id, scope,
                           status, revision, granted_by_actor_ref,
                           created_at, updated_at
                    FROM oa_platform_grant
                    WHERE subject_tenant_id = :tenant_id
                      AND subject_id = :subject_id
                      AND scope = :scope
                    """),
                    {"tenant_id": tenant_id, "subject_id": subject_id, "scope": scope},
                )
                .mappings()
                .first()
            )
            if existing is None:
                session.execute(
                    text("""
                        INSERT INTO oa_platform_grant (
                            grant_id, subject_tenant_id, subject_id, scope,
                            status, revision, granted_by_actor_ref,
                            created_at, updated_at
                        ) VALUES (
                            :grant_id, :tenant_id, :subject_id, :scope,
                            'ACTIVE', 1, :actor_ref, :created_at, :updated_at
                        )
                        """),
                    {
                        "grant_id": grant_id,
                        "tenant_id": tenant_id,
                        "subject_id": subject_id,
                        "scope": scope,
                        "actor_ref": _actor_ref(context),
                        "created_at": now,
                        "updated_at": now,
                    },
                )
                record = {
                    "grant_id": grant_id,
                    "subject_tenant_id": tenant_id,
                    "subject_id": subject_id,
                    "scope": scope,
                    "status": "ACTIVE",
                    "revision": 1,
                    "granted_by_actor_ref": _actor_ref(context),
                    "created_at": now,
                    "updated_at": now,
                }
            else:
                record = _grant_from_row(existing)
            grants.append(record)
        revoked_session_count = _revoke_subject_sessions(
            session, tenant_id=tenant_id, subject_id=subject_id
        )
        result = _platform_grant_result(command, grants)
        result["revoked_session_count"] = revoked_session_count
        self._insert_event(
            session,
            command=command,
            context=context,
            event_type="PLATFORM_ADMIN_GRANTED",
            target_tenant_id=tenant_id,
            target_subject_id=subject_id,
            previous_revision=0,
            next_revision=1,
            result=result,
        )
        return result

    def _provision_tenant(
        self,
        session: Session,
        *,
        command: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        replay = self._replay(session, command)
        if replay is not None:
            return replay
        tenant_id = str(command["tenant_id"])
        if self._select_tenant(session, tenant_id) is not None:
            raise _conflict("Tenant already exists under a different command")
        now = _utc_now()
        metadata = _json_value(session, "metadata")
        roles = _json_value(session, "roles")
        scopes = _json_value(session, "scopes")
        session.execute(
            text(f"""
                INSERT INTO oa_tenants (
                    tenant_id, tenant_ref_type, display_name, status, metadata,
                    lifecycle_state, lifecycle_revision, activated_at,
                    created_at, updated_at
                ) VALUES (
                    :tenant_id, 'oa.tenant', :display_name, 'ACTIVE', {metadata},
                    'ACTIVE', 1, :now, :now, :now
                )
                """),
            {
                "tenant_id": tenant_id,
                "display_name": command["display_name"],
                "metadata": _json_dumps(command["metadata"]),
                "now": now,
            },
        )
        session.execute(
            text("""
                INSERT INTO oa_subjects (
                    tenant_id, subject_id, subject_ref_type, display_name,
                    status, revision, metadata, created_at, updated_at
                ) VALUES (
                    :tenant_id, :subject_id, 'oa.user', :display_name,
                    'ACTIVE', 1, '{}', :now, :now
                )
                """),
            {
                "tenant_id": tenant_id,
                "subject_id": command["first_admin_subject_id"],
                "display_name": command["first_admin_display_name"],
                "now": now,
            },
        )
        session.execute(
            text(f"""
                INSERT INTO oa_tenant_memberships (
                    tenant_id, subject_ref_type, subject_id, status,
                    roles, scopes, metadata, created_at, updated_at
                ) VALUES (
                    :tenant_id, 'oa.user', :subject_id, 'ACTIVE',
                    {roles}, {scopes}, {metadata}, :now, :now
                )
                """),
            {
                "tenant_id": tenant_id,
                "subject_id": command["first_admin_subject_id"],
                "roles": _json_dumps(OA_TENANT_ADMIN_ROLES),
                "scopes": _json_dumps(OA_TENANT_ADMIN_SCOPES),
                "metadata": _json_dumps(
                    {"credential_bootstrap_ref": command["credential_bootstrap_ref"]}
                ),
                "now": now,
            },
        )
        self._insert_tenant_admin_baseline(
            session,
            tenant_id=tenant_id,
            subject_id=str(command["first_admin_subject_id"]),
            now=now,
            context=context,
        )
        tenant = _tenant_from_row(self._select_tenant(session, tenant_id))
        subject = {
            "subject_id": command["first_admin_subject_id"],
            "status": "ACTIVE",
        }
        membership = {"status": "ACTIVE"}
        result = _tenant_provision_result(
            command, tenant=tenant, subject=subject, membership=membership
        )
        self._insert_event(
            session,
            command=command,
            context=context,
            event_type="TENANT_ACTIVATED",
            target_tenant_id=tenant_id,
            target_subject_id=str(command["first_admin_subject_id"]),
            previous_revision=0,
            next_revision=1,
            result=result,
        )
        return result

    def _insert_tenant_admin_baseline(
        self,
        session: Session,
        *,
        tenant_id: str,
        subject_id: str,
        now: str,
        context: Mapping[str, Any],
    ) -> None:
        scopes = _json_value(session, "scopes")
        metadata = _json_value(session, "metadata")
        session.execute(
            text(f"""
                INSERT INTO oa_roles (
                    tenant_id, role_id, display_name, description, status,
                    revision, scopes, metadata, created_at, updated_at
                ) VALUES (
                    :tenant_id, :role_id, 'Tenant Administrator',
                    'Tenant-bound identity and authorization administration',
                    'ACTIVE', 1, {scopes}, {metadata}, :now, :now
                )
                """),
            {
                "tenant_id": tenant_id,
                "role_id": OA_TENANT_ADMIN_ROLE_ID,
                "scopes": _json_dumps(OA_TENANT_ADMIN_SCOPES),
                "metadata": _json_dumps({"reserved": True}),
                "now": now,
            },
        )
        session.execute(
            text(f"""
                INSERT INTO oa_groups (
                    tenant_id, group_id, display_name, description, status,
                    revision, metadata, created_at, updated_at
                ) VALUES (
                    :tenant_id, :group_id, 'Tenant Administrators',
                    'Active Tenant administrators', 'ACTIVE', 1,
                    {metadata}, :now, :now
                )
                """),
            {
                "tenant_id": tenant_id,
                "group_id": OA_TENANT_ADMIN_GROUP_ID,
                "metadata": _json_dumps({"reserved": True}),
                "now": now,
            },
        )
        session.execute(
            text("""
                INSERT INTO oa_group_members (
                    tenant_id, group_id, subject_ref_type, subject_id,
                    status, revision, created_at, updated_at
                ) VALUES (
                    :tenant_id, :group_id, 'oa.user', :subject_id,
                    'ACTIVE', 1, :now, :now
                )
                """),
            {
                "tenant_id": tenant_id,
                "group_id": OA_TENANT_ADMIN_GROUP_ID,
                "subject_id": subject_id,
                "now": now,
            },
        )
        session.execute(
            text("""
                INSERT INTO oa_group_roles (
                    tenant_id, group_id, role_id, status, revision,
                    created_at, updated_at
                ) VALUES (
                    :tenant_id, :group_id, :role_id, 'ACTIVE', 1, :now, :now
                )
                """),
            {
                "tenant_id": tenant_id,
                "group_id": OA_TENANT_ADMIN_GROUP_ID,
                "role_id": OA_TENANT_ADMIN_ROLE_ID,
                "now": now,
            },
        )

    def _transition_tenant(
        self,
        session: Session,
        *,
        command: Mapping[str, Any],
        context: Mapping[str, Any],
    ) -> dict[str, Any]:
        replay = self._replay(session, command)
        if replay is not None:
            return replay
        tenant_id = str(command["tenant_id"])
        row = self._select_tenant(session, tenant_id, for_update=True)
        if row is None:
            raise _not_found("Tenant")
        current = str(row.get("lifecycle_state") or _legacy_lifecycle(row))
        revision = int(row.get("lifecycle_revision") or 1)
        target = str(command["target_state"])
        _require_transition(
            current=current,
            target=target,
            revision=revision,
            expected_revision=int(command["expected_revision"]),
        )
        if target == "ACTIVE" and not self._has_active_tenant_admin(session, tenant_id):
            raise _conflict("Tenant activation requires one active Tenant Admin")
        now = _utc_now()
        session.execute(
            text("""
                UPDATE oa_tenants
                SET lifecycle_state = :target_state,
                    lifecycle_revision = :next_revision,
                    status = :compatibility_status,
                    activated_at = CASE WHEN :target_state = 'ACTIVE' THEN :now ELSE activated_at END,
                    suspended_at = CASE WHEN :target_state = 'SUSPENDED' THEN :now ELSE suspended_at END,
                    retired_at = CASE WHEN :target_state = 'RETIRED' THEN :now ELSE retired_at END,
                    updated_at = :now
                WHERE tenant_id = :tenant_id
                  AND lifecycle_revision = :expected_revision
                """),
            {
                "tenant_id": tenant_id,
                "target_state": target,
                "next_revision": revision + 1,
                "compatibility_status": "ACTIVE" if target == "ACTIVE" else "DISABLED",
                "expected_revision": revision,
                "now": now,
            },
        )
        tenant = _tenant_from_row(self._select_tenant(session, tenant_id))
        result = _tenant_transition_result(command, tenant=tenant)
        self._insert_event(
            session,
            command=command,
            context=context,
            event_type=f"TENANT_{target}",
            target_tenant_id=tenant_id,
            target_subject_id=None,
            previous_revision=revision,
            next_revision=revision + 1,
            result=result,
        )
        return result

    def _has_active_tenant_admin(self, session: Session, tenant_id: str) -> bool:
        rows = session.execute(
            text("""
                SELECT roles
                FROM oa_tenant_memberships
                WHERE tenant_id = :tenant_id AND status = 'ACTIVE'
                """),
            {"tenant_id": tenant_id},
        ).mappings()
        return any(OA_TENANT_ADMIN_ROLE in _json_load(row["roles"], []) for row in rows)

    def _select_tenant(
        self, session: Session, tenant_id: str, *, for_update: bool = False
    ) -> Mapping[str, Any] | None:
        lock = (
            " FOR UPDATE"
            if for_update and _dialect_name(session) == "postgresql"
            else ""
        )
        return (
            session.execute(
                text("""
                SELECT tenant_id, tenant_ref_type, display_name, status, metadata,
                       lifecycle_state, lifecycle_revision, activated_at,
                       suspended_at, retired_at, created_at, updated_at
                FROM oa_tenants
                WHERE tenant_id = :tenant_id
                """ + lock),
                {"tenant_id": tenant_id},
            )
            .mappings()
            .first()
        )

    def _replay(
        self, session: Session, command: Mapping[str, Any]
    ) -> dict[str, Any] | None:
        row = (
            session.execute(
                text("""
                SELECT payload_hash, details
                FROM oa_admin_event
                WHERE command_id = :command_id
                """),
                {"command_id": command["command_id"]},
            )
            .mappings()
            .first()
        )
        if row is None:
            return None
        if str(row["payload_hash"]) != str(command["payload_hash"]):
            raise _idempotency_conflict()
        details = _json_load(row["details"], {})
        result = details.get("result")
        if not isinstance(result, Mapping):
            raise _unavailable()
        return deepcopy(dict(result))

    def _insert_event(
        self,
        session: Session,
        *,
        command: Mapping[str, Any],
        context: Mapping[str, Any],
        event_type: str,
        target_tenant_id: str | None,
        target_subject_id: str | None,
        previous_revision: int,
        next_revision: int,
        result: Mapping[str, Any],
    ) -> None:
        details = _json_value(session, "details")
        session.execute(
            text(f"""
                INSERT INTO oa_admin_event (
                    event_id, command_id, event_type, target_tenant_id,
                    target_subject_id, previous_revision, next_revision,
                    actor_ref, request_id, trace_id, payload_hash,
                    details, occurred_at
                ) VALUES (
                    :event_id, :command_id, :event_type, :target_tenant_id,
                    :target_subject_id, :previous_revision, :next_revision,
                    :actor_ref, :request_id, :trace_id, :payload_hash,
                    {details}, :occurred_at
                )
                """),
            {
                "event_id": _stable_id("admin-event", str(command["command_id"])),
                "command_id": command["command_id"],
                "event_type": event_type,
                "target_tenant_id": target_tenant_id,
                "target_subject_id": target_subject_id,
                "previous_revision": previous_revision,
                "next_revision": next_revision,
                "actor_ref": _actor_ref(context),
                "request_id": _context_text(context, "request_id"),
                "trace_id": _context_text(context, "trace_id"),
                "payload_hash": command["payload_hash"],
                "details": _json_dumps({"result": dict(result)}),
                "occurred_at": _utc_now(),
            },
        )


def build_tenant_administration_repository_for_runtime(
    runtime: ServicePersistenceRuntime,
    *,
    subject_registry: Any,
    membership_registry: Any,
    authorization_repository: Any,
) -> OaTenantAdministrationRepository:
    if (
        runtime.mode == PERSISTENCE_MODE_POSTGRES
        and runtime.api_session_factory is not None
    ):
        return SqlAlchemyOaTenantAdministrationRepository(runtime.api_session_factory)
    if not isinstance(subject_registry, InMemoryOaSubjectRegistry):
        raise TypeError("in-memory Tenant administration requires in-memory subjects")
    if not isinstance(membership_registry, InMemoryOaTenantMembershipRegistry):
        raise TypeError(
            "in-memory Tenant administration requires in-memory memberships"
        )
    if not isinstance(authorization_repository, InMemoryOaAuthorizationRepository):
        raise TypeError(
            "in-memory Tenant administration requires in-memory authorization"
        )
    return InMemoryOaTenantAdministrationRepository(
        subject_registry=subject_registry,
        membership_registry=membership_registry,
        authorization_repository=authorization_repository,
    )


def bind_tenant_administration_session_registry(
    repository: object, session_registry: object
) -> None:
    if isinstance(repository, InMemoryOaTenantAdministrationRepository):
        if not isinstance(session_registry, InMemoryOaSessionRegistry):
            raise TypeError("in-memory Tenant administration requires session registry")
        repository.session_registry = session_registry


def _tenant_from_row(row: Mapping[str, Any] | None) -> dict[str, Any]:
    if row is None:
        raise _not_found("Tenant")
    return {
        "tenant_id": str(row["tenant_id"]),
        "tenant_ref": {
            "type": str(row["tenant_ref_type"]),
            "id": str(row["tenant_id"]),
        },
        "display_name": str(row["display_name"]),
        "status": str(row["status"]),
        "metadata": _json_load(row["metadata"], {}),
        "lifecycle_state": str(row["lifecycle_state"]),
        "lifecycle_revision": int(row["lifecycle_revision"]),
        "activated_at": _timestamp(row.get("activated_at")),
        "suspended_at": _timestamp(row.get("suspended_at")),
        "retired_at": _timestamp(row.get("retired_at")),
        "created_at": _timestamp(row["created_at"]),
        "updated_at": _timestamp(row["updated_at"]),
    }


def _grant_from_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "grant_id": str(row["grant_id"]),
        "subject_tenant_id": str(row["subject_tenant_id"]),
        "subject_id": str(row["subject_id"]),
        "scope": str(row["scope"]),
        "status": str(row["status"]),
        "revision": int(row["revision"]),
        "granted_by_actor_ref": str(row["granted_by_actor_ref"]),
        "created_at": _timestamp(row["created_at"]),
        "updated_at": _timestamp(row["updated_at"]),
    }


def _json_value(session: Session, name: str) -> str:
    return (
        f"CAST(:{name} AS JSONB)"
        if _dialect_name(session) == "postgresql"
        else f":{name}"
    )


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _json_load(value: Any, default: Any) -> Any:
    if value is None:
        return deepcopy(default)
    if isinstance(value, (dict, list)):
        return deepcopy(value)
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    return json.loads(value) if isinstance(value, str) else deepcopy(default)


def _timestamp(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        observed = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return observed.astimezone(UTC).isoformat().replace("+00:00", "Z")
    return str(value)


def _dialect_name(session: Session) -> str:
    return session.get_bind().dialect.name


def _revoke_subject_sessions(
    session: Session, *, tenant_id: str, subject_id: str
) -> int:
    if not inspect(session.get_bind()).has_table("oa_user_sessions"):
        return 0
    now = _utc_now()
    result = session.execute(
        text(
            "UPDATE oa_user_sessions SET status = 'REVOKED', "
            "revoked_at = :now, updated_at = :now "
            "WHERE tenant_id = :tenant_id AND subject_id = :subject_id "
            "AND status = 'ACTIVE'"
        ),
        {"tenant_id": tenant_id, "subject_id": subject_id, "now": now},
    )
    return int(result.rowcount or 0)


def _unavailable() -> OaTenantAdministrationError:
    return OaTenantAdministrationError(
        503,
        "oa.admin_repository_unavailable",
        "Tenant administration repository is unavailable",
        True,
    )
