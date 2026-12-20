from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from nex_runtime import PERSISTENCE_MODE_POSTGRES, ServicePersistenceRuntime
from sqlalchemy import bindparam, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from nex_oa.auth_events import OaAuthEventRepository
from nex_oa.authorization_repository import InMemoryOaAuthorizationRepository
from nex_oa.authorization_resolver import canonical_human_scope
from nex_oa.credentials import (
    OA_LOCAL_CREDENTIAL_SCHEMA_VERSION,
    InMemoryOaCredentialRegistry,
    hash_password,
    normalize_employee_id,
    password_hash_algorithm,
    stable_credential_id,
)
from nex_oa.human_authority_profiles import (
    OA_AUTHORITY_PROFILE_TENANT_ADMIN,
    resolve_human_authority_profile,
)
from nex_oa.memberships import InMemoryOaTenantMembershipRegistry
from nex_oa.sessions import InMemoryOaSessionRegistry
from nex_oa.subjects import InMemoryOaSubjectRegistry, normalize_registry_id
from nex_oa.tenant_user_administration import (
    OA_TENANT_ADMIN_GROUP_ID,
    InMemoryOaTenantUserAdministrationRepository,
    OaTenantUserAdministrationError,
    OaTenantUserAdministrationRepository,
    _conflict,
    _credential_activation_result,
    _forced_revocation_event,
    _not_found,
    _user_result,
)


class SqlAlchemyOaTenantUserAdministrationRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def actor_has_scope(self, *, tenant_id: str, subject_id: str, scope: str) -> bool:
        tenant = normalize_registry_id(tenant_id, field_name="tenant_id")
        subject = normalize_registry_id(subject_id, field_name="subject_id")
        try:
            with self._session_factory() as session:
                row = (
                    session.execute(
                        text("""
                            SELECT status, scopes
                            FROM oa_tenant_memberships
                            WHERE tenant_id = :tenant_id
                              AND subject_ref_type = 'oa.user'
                              AND subject_id = :subject_id
                            """),
                        {"tenant_id": tenant, "subject_id": subject},
                    )
                    .mappings()
                    .first()
                )
                return bool(
                    row is not None
                    and row["status"] == "ACTIVE"
                    and scope
                    in {
                        canonical_human_scope(str(item))
                        for item in _json_value(row["scopes"], [])
                    }
                )
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def resolve_user_identities(
        self, *, tenant_id: str, subject_ids: Sequence[str]
    ) -> Mapping[str, Mapping[str, str]]:
        tenant = normalize_registry_id(tenant_id, field_name="tenant_id")
        subjects = tuple(
            dict.fromkeys(
                normalize_registry_id(subject_id, field_name="subject_id")
                for subject_id in subject_ids
            )
        )
        if not subjects:
            return {}
        statement = text("""
            SELECT subject_id, display_name
            FROM oa_subjects
            WHERE tenant_id = :tenant_id
              AND subject_ref_type = 'oa.user'
              AND subject_id IN :subject_ids
            """).bindparams(bindparam("subject_ids", expanding=True))
        try:
            with self._session_factory() as session:
                rows = session.execute(
                    statement,
                    {"tenant_id": tenant, "subject_ids": subjects},
                ).mappings()
                return {
                    str(row["subject_id"]): {
                        "account_id": str(row["subject_id"]),
                        "display_name": str(row["display_name"]),
                    }
                    for row in rows
                }
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def list_active_user_identities(
        self, *, tenant_id: str, limit: int
    ) -> Sequence[Mapping[str, str]]:
        tenant = normalize_registry_id(tenant_id, field_name="tenant_id")
        try:
            with self._session_factory() as session:
                rows = (
                    session.execute(
                        text("""
                        SELECT s.subject_id,
                               COALESCE(MAX(c.employee_id), s.subject_id) AS account_id,
                               s.display_name
                        FROM oa_subjects s
                        JOIN oa_tenant_memberships m
                          ON m.tenant_id = s.tenant_id
                         AND m.subject_ref_type = s.subject_ref_type
                         AND m.subject_id = s.subject_id
                        LEFT JOIN oa_local_credentials c
                          ON c.tenant_id = s.tenant_id
                         AND c.subject_ref_type = s.subject_ref_type
                         AND c.subject_id = s.subject_id
                         AND c.status = 'ACTIVE'
                        WHERE s.tenant_id = :tenant_id
                          AND s.subject_ref_type = 'oa.user'
                          AND s.status = 'ACTIVE'
                          AND m.status = 'ACTIVE'
                        GROUP BY s.subject_id, s.display_name
                        ORDER BY account_id, s.subject_id
                        LIMIT :limit
                        """),
                        {"tenant_id": tenant, "limit": limit},
                    )
                    .mappings()
                    .all()
                )
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        return [
            {
                "subject_id": str(row["subject_id"]),
                "account_id": str(row["account_id"]),
                "display_name": str(row["display_name"]),
            }
            for row in rows
        ]

    def list_user_identity_candidates(
        self, *, tenant_id: str, limit: int
    ) -> Sequence[Mapping[str, Any]]:
        """Return trusted identity candidates, including historical users."""
        tenant = normalize_registry_id(tenant_id, field_name="tenant_id")
        try:
            with self._session_factory() as session:
                rows = (
                    session.execute(
                        text("""
                        SELECT s.subject_id,
                               COALESCE(MAX(c.employee_id), s.subject_id) AS employee_id,
                               s.display_name,
                               s.status AS subject_status,
                               s.revision AS subject_revision,
                               m.status AS membership_status,
                               m.revision AS membership_revision
                        FROM oa_subjects s
                        JOIN oa_tenant_memberships m
                          ON m.tenant_id = s.tenant_id
                         AND m.subject_ref_type = s.subject_ref_type
                         AND m.subject_id = s.subject_id
                        LEFT JOIN oa_local_credentials c
                          ON c.tenant_id = s.tenant_id
                         AND c.subject_ref_type = s.subject_ref_type
                         AND c.subject_id = s.subject_id
                        WHERE s.tenant_id = :tenant_id
                          AND s.subject_ref_type = 'oa.user'
                        GROUP BY s.subject_id, s.display_name, s.status, s.revision,
                                 m.status, m.revision
                        ORDER BY employee_id, s.subject_id
                        LIMIT :limit
                        """),
                        {"tenant_id": tenant, "limit": limit},
                    )
                    .mappings()
                    .all()
                )
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        return [
            {
                "subject_id": str(row["subject_id"]),
                "employee_id": str(row["employee_id"]),
                "display_name": str(row["display_name"]),
                "subject_status": str(row["subject_status"]),
                "membership_status": str(row["membership_status"]),
                "subject_revision": int(row["subject_revision"]),
                "membership_revision": int(row["membership_revision"]),
            }
            for row in rows
        ]

    def get_user(self, *, tenant_id: str, subject_id: str) -> dict[str, Any] | None:
        tenant = normalize_registry_id(tenant_id, field_name="tenant_id")
        subject = normalize_registry_id(subject_id, field_name="subject_id")
        try:
            with self._session_factory() as session:
                current = self._select_user(session, tenant, subject)
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        if current is None:
            return None
        lifecycle_state = (
            "ACTIVE"
            if current["subject_status"] == current["membership_status"] == "ACTIVE"
            else "SUSPENDED"
        )
        return {
            "response_schema_version": "oa_tenant_user_administration.v1",
            "operation": "USER_GET",
            "tenant_id": tenant,
            "user": {
                "subject_id": subject,
                "display_name": str(current["display_name"]),
                "lifecycle_state": lifecycle_state,
                "subject_revision": int(current["subject_revision"]),
                "membership_revision": int(current["membership_revision"]),
            },
        }

    def create_user(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        return self._transaction(
            lambda session: self._create_user(session, command=command, context=context)
        )

    def update_user(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        return self._transaction(
            lambda session: self._update_user(session, command=command, context=context)
        )

    def transition_user(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        return self._transaction(
            lambda session: self._transition_user(
                session, command=command, context=context
            )
        )

    def activate_initial_credential(
        self, command: Mapping[str, Any], *, context: Mapping[str, Any]
    ) -> dict[str, Any]:
        return self._transaction(
            lambda session: self._activate_initial_credential(
                session, command=command, context=context
            )
        )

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
        except OaTenantUserAdministrationError:
            raise
        except IntegrityError as exc:
            raise _conflict("Tenant user persistence conflict") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        finally:
            session.close()

    def _create_user(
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
        subject_id = str(command["subject_id"])
        tenant = session.execute(
            text("""
                    SELECT tenant_id
                    FROM oa_tenants
                    WHERE tenant_id = :tenant_id
                      AND COALESCE(lifecycle_state, status) = 'ACTIVE'
                    """),
            {"tenant_id": tenant_id},
        ).first()
        if tenant is None:
            raise _not_found("active Tenant")
        if self._select_user(session, tenant_id, subject_id) is not None:
            raise _conflict("Tenant user already exists")
        now = _utc_now()
        metadata = _json_param(session, command["metadata"])
        profile = resolve_human_authority_profile(command["authority_profile"])
        session.execute(
            text("""
                INSERT INTO oa_subjects (
                    tenant_id, subject_ref_type, subject_id, display_name,
                    status, revision, metadata, created_at, updated_at
                ) VALUES (
                    :tenant_id, 'oa.user', :subject_id, :display_name,
                    'ACTIVE', 1, :metadata, :now, :now
                )
                """),
            {
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "display_name": command["display_name"],
                "metadata": metadata,
                "now": now,
            },
        )
        session.execute(
            text("""
                INSERT INTO oa_tenant_memberships (
                    tenant_id, subject_ref_type, subject_id, status, revision,
                    roles, scopes, metadata, created_at, updated_at
                ) VALUES (
                    :tenant_id, 'oa.user', :subject_id, 'ACTIVE', 1,
                    :roles, :scopes, :metadata, :now, :now
                )
                """),
            {
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "roles": _json_param(session, list(profile.roles)),
                "scopes": _json_param(session, list(profile.scopes)),
                "metadata": _json_param(
                    session,
                    {"credential_bootstrap_ref": command["credential_bootstrap_ref"]},
                ),
                "now": now,
            },
        )
        if profile.code == OA_AUTHORITY_PROFILE_TENANT_ADMIN:
            session.execute(
                text("""
                    INSERT INTO oa_group_members (
                        tenant_id, group_id, subject_ref_type, subject_id,
                        status, revision, created_at, updated_at
                    ) VALUES (
                        :tenant_id, :group_id, 'oa.user', :subject_id,
                        'ACTIVE', 1, :now, :now
                    )
                    ON CONFLICT (tenant_id, group_id, subject_id) DO UPDATE
                    SET status = 'ACTIVE',
                        revision = oa_group_members.revision + 1,
                        updated_at = EXCLUDED.updated_at
                    """),
                {
                    "tenant_id": tenant_id,
                    "group_id": OA_TENANT_ADMIN_GROUP_ID,
                    "subject_id": subject_id,
                    "now": now,
                },
            )
        user = self._select_user(session, tenant_id, subject_id)
        assert user is not None
        result = _user_result(
            command,
            operation="USER_CREATE",
            subject=user,
            membership=user,
            revoked_session_count=0,
            disabled_group_count=0,
        )
        self._insert_admin_event(
            session,
            command=command,
            context=context,
            event_type="TENANT_USER_CREATED",
            previous_revision=0,
            next_revision=1,
            result=result,
        )
        return result

    def _update_user(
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
        subject_id = str(command["subject_id"])
        current = self._select_user(session, tenant_id, subject_id)
        if current is None:
            raise _not_found("Tenant user")
        expected = int(command["expected_revision"])
        if int(current["subject_revision"]) != expected:
            raise _conflict("subject revision is stale")
        values = {
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "display_name": command.get("display_name", current["display_name"]),
            "metadata": _json_param(
                session,
                command.get("metadata", _json_value(current["subject_metadata"], {})),
            ),
            "expected_revision": expected,
            "next_revision": expected + 1,
            "now": _utc_now(),
        }
        updated = session.execute(
            text("""
                UPDATE oa_subjects
                SET display_name = :display_name,
                    metadata = :metadata,
                    revision = :next_revision,
                    updated_at = :now
                WHERE tenant_id = :tenant_id
                  AND subject_ref_type = 'oa.user'
                  AND subject_id = :subject_id
                  AND revision = :expected_revision
                """),
            values,
        )
        if updated.rowcount != 1:
            raise _conflict("subject revision is stale")
        user = self._select_user(session, tenant_id, subject_id)
        assert user is not None
        result = _user_result(
            command,
            operation="USER_UPDATE",
            subject=user,
            membership=user,
            revoked_session_count=0,
            disabled_group_count=0,
        )
        self._insert_admin_event(
            session,
            command=command,
            context=context,
            event_type="TENANT_USER_UPDATED",
            previous_revision=expected,
            next_revision=expected + 1,
            result=result,
        )
        return result

    def _transition_user(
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
        subject_id = str(command["subject_id"])
        current = self._select_user(session, tenant_id, subject_id)
        if current is None:
            raise _not_found("Tenant user")
        subject_revision = int(command["expected_subject_revision"])
        membership_revision = int(command["expected_membership_revision"])
        if int(current["subject_revision"]) != subject_revision:
            raise _conflict("subject revision is stale")
        if int(current["membership_revision"]) != membership_revision:
            raise _conflict("membership revision is stale")
        target = str(command["target_state"])
        current_state = (
            "ACTIVE"
            if current["subject_status"] == current["membership_status"] == "ACTIVE"
            else "SUSPENDED"
        )
        if target == current_state:
            raise _conflict("Tenant user lifecycle transition is already applied")
        if target == "SUSPENDED" and self._is_last_admin(
            session, tenant_id, subject_id
        ):
            raise _conflict("last active Tenant Admin cannot be suspended")
        status = "ACTIVE" if target == "ACTIVE" else "DISABLED"
        now = _utc_now()
        subject_update = session.execute(
            text("""
                UPDATE oa_subjects
                SET status = :status, revision = :next_revision, updated_at = :now
                WHERE tenant_id = :tenant_id AND subject_ref_type = 'oa.user'
                  AND subject_id = :subject_id AND revision = :expected_revision
                """),
            {
                "status": status,
                "next_revision": subject_revision + 1,
                "now": now,
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "expected_revision": subject_revision,
            },
        )
        membership_update = session.execute(
            text("""
                UPDATE oa_tenant_memberships
                SET status = :status, revision = :next_revision, updated_at = :now
                WHERE tenant_id = :tenant_id AND subject_ref_type = 'oa.user'
                  AND subject_id = :subject_id AND revision = :expected_revision
                """),
            {
                "status": status,
                "next_revision": membership_revision + 1,
                "now": now,
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "expected_revision": membership_revision,
            },
        )
        if subject_update.rowcount != 1 or membership_update.rowcount != 1:
            raise _conflict("Tenant user lifecycle revision is stale")
        revoked = 0
        disabled_groups = 0
        if target == "SUSPENDED":
            session.execute(
                text("""
                    UPDATE oa_local_credentials
                    SET status = 'DISABLED', updated_at = :now
                    WHERE tenant_id = :tenant_id AND subject_ref_type = 'oa.user'
                      AND subject_id = :subject_id AND status <> 'DISABLED'
                    """),
                {"tenant_id": tenant_id, "subject_id": subject_id, "now": now},
            )
            revoked_result = session.execute(
                text("""
                    UPDATE oa_user_sessions
                    SET status = 'REVOKED', revoked_at = :now, updated_at = :now
                    WHERE tenant_id = :tenant_id AND subject_ref_type = 'oa.user'
                      AND subject_id = :subject_id AND status = 'ACTIVE'
                    """),
                {"tenant_id": tenant_id, "subject_id": subject_id, "now": now},
            )
            revoked = int(revoked_result.rowcount or 0)
            group_result = session.execute(
                text("""
                    UPDATE oa_group_members
                    SET status = 'DISABLED', revision = revision + 1, updated_at = :now
                    WHERE tenant_id = :tenant_id AND subject_ref_type = 'oa.user'
                      AND subject_id = :subject_id AND status = 'ACTIVE'
                    """),
                {"tenant_id": tenant_id, "subject_id": subject_id, "now": now},
            )
            disabled_groups = int(group_result.rowcount or 0)
            self._insert_auth_event(
                session,
                _forced_revocation_event(
                    command, context=context, revoked_session_count=revoked
                ),
            )
        else:
            session.execute(
                text("""
                    UPDATE oa_local_credentials
                    SET status = 'PASSWORD_RESET_REQUIRED', updated_at = :now
                    WHERE tenant_id = :tenant_id AND subject_ref_type = 'oa.user'
                      AND subject_id = :subject_id AND status = 'DISABLED'
                    """),
                {"tenant_id": tenant_id, "subject_id": subject_id, "now": now},
            )
        user = self._select_user(session, tenant_id, subject_id)
        assert user is not None
        result = _user_result(
            command,
            operation="USER_TRANSITION",
            subject=user,
            membership=user,
            revoked_session_count=revoked,
            disabled_group_count=disabled_groups,
        )
        self._insert_admin_event(
            session,
            command=command,
            context=context,
            event_type=f"TENANT_USER_{target}",
            previous_revision=max(subject_revision, membership_revision),
            next_revision=max(subject_revision, membership_revision) + 1,
            result=result,
        )
        return result

    def _activate_initial_credential(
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
        subject_id = str(command["subject_id"])
        current = self._select_user(session, tenant_id, subject_id)
        if current is None:
            raise _not_found("Tenant user membership")
        if (
            current["subject_status"] != "ACTIVE"
            or current["membership_status"] != "ACTIVE"
        ):
            raise _conflict("initial credential requires an active Tenant membership")
        if (
            _json_value(current["membership_metadata"], {}).get(
                "credential_bootstrap_ref"
            )
            != command["credential_bootstrap_ref"]
        ):
            raise _conflict("credential bootstrap reference does not match membership")
        employee_id = str(command["employee_id"])
        normalized_employee_id = normalize_employee_id(employee_id)
        lock_clause = (
            " FOR UPDATE" if session.get_bind().dialect.name == "postgresql" else ""
        )
        rows = (
            session.execute(
                text(f"""
                SELECT credential_id, subject_id, status, metadata
                FROM oa_local_credentials
                WHERE tenant_id = :tenant_id
                  AND (normalized_employee_id = :normalized_employee_id
                       OR subject_id = :subject_id)
                {lock_clause}
                """),
                {
                    "tenant_id": tenant_id,
                    "normalized_employee_id": normalized_employee_id,
                    "subject_id": subject_id,
                },
            )
            .mappings()
            .all()
        )
        if rows:
            existing = rows[0]
            if len(rows) != 1 or str(existing["subject_id"]) != subject_id:
                raise _conflict("employee ID is already bound to another Tenant user")
            if (
                _json_value(existing["metadata"], {}).get("credential_bootstrap_ref")
                != command["credential_bootstrap_ref"]
            ):
                raise _conflict(
                    "local credential was activated by another bootstrap reference"
                )
            credential_id = str(existing["credential_id"])
            credential_status = str(existing["status"])
            credential_replay = True
        else:
            now = _utc_now()
            password_hash = hash_password(str(command["password"]))
            credential_id = stable_credential_id(
                tenant_id=tenant_id,
                normalized_employee_id=normalized_employee_id,
            )
            credential_status = "ACTIVE"
            session.execute(
                text("""
                    INSERT INTO oa_local_credentials (
                        credential_id, credential_schema_version, tenant_id,
                        subject_ref_type, subject_id, employee_id,
                        normalized_employee_id, status, password_hash,
                        password_hash_algorithm, failed_attempt_count, locked_at,
                        password_changed_at, metadata, created_at, updated_at
                    ) VALUES (
                        :credential_id, :credential_schema_version, :tenant_id,
                        'oa.user', :subject_id, :employee_id,
                        :normalized_employee_id, 'ACTIVE', :password_hash,
                        :password_hash_algorithm, 0, NULL,
                        :now, :metadata, :now, :now
                    )
                    """),
                {
                    "credential_id": credential_id,
                    "credential_schema_version": OA_LOCAL_CREDENTIAL_SCHEMA_VERSION,
                    "tenant_id": tenant_id,
                    "subject_id": subject_id,
                    "employee_id": employee_id,
                    "normalized_employee_id": normalized_employee_id,
                    "password_hash": password_hash,
                    "password_hash_algorithm": password_hash_algorithm(password_hash),
                    "metadata": _json_param(
                        session,
                        {
                            "credential_bootstrap_ref": command[
                                "credential_bootstrap_ref"
                            ],
                            "activation_source": "tenant_user_administration",
                        },
                    ),
                    "now": now,
                },
            )
            credential_replay = False
        result = _credential_activation_result(
            command,
            credential_id=credential_id,
            credential_status=credential_status,
            replay=credential_replay,
        )
        revision = max(
            int(current["subject_revision"]), int(current["membership_revision"])
        )
        self._insert_admin_event(
            session,
            command=command,
            context=context,
            event_type="TENANT_USER_INITIAL_CREDENTIAL_ACTIVATED",
            previous_revision=revision,
            next_revision=revision,
            result=result,
        )
        return result

    def _select_user(
        self, session: Session, tenant_id: str, subject_id: str
    ) -> dict[str, Any] | None:
        row = (
            session.execute(
                text("""
                    SELECT s.tenant_id, s.subject_id, s.display_name,
                           s.status AS subject_status,
                           s.revision AS subject_revision,
                           s.metadata AS subject_metadata,
                           m.status AS membership_status,
                           m.revision AS membership_revision,
                           m.roles, m.scopes, m.metadata AS membership_metadata
                    FROM oa_subjects s
                    JOIN oa_tenant_memberships m
                      ON m.tenant_id = s.tenant_id
                     AND m.subject_ref_type = s.subject_ref_type
                     AND m.subject_id = s.subject_id
                    WHERE s.tenant_id = :tenant_id
                      AND s.subject_ref_type = 'oa.user'
                      AND s.subject_id = :subject_id
                    """),
                {"tenant_id": tenant_id, "subject_id": subject_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            return None
        return {
            **dict(row),
            "status": row["subject_status"],
            "revision": row["subject_revision"],
        }

    def _is_last_admin(self, session: Session, tenant_id: str, subject_id: str) -> bool:
        target = session.execute(
            text("""
                SELECT 1 FROM oa_group_members
                WHERE tenant_id = :tenant_id AND group_id = :group_id
                  AND subject_id = :subject_id AND status = 'ACTIVE'
                """),
            {
                "tenant_id": tenant_id,
                "group_id": OA_TENANT_ADMIN_GROUP_ID,
                "subject_id": subject_id,
            },
        ).first()
        if target is None:
            return False
        count = session.execute(
            text("""
                SELECT COUNT(*) FROM oa_group_members
                WHERE tenant_id = :tenant_id AND group_id = :group_id
                  AND status = 'ACTIVE'
                """),
            {"tenant_id": tenant_id, "group_id": OA_TENANT_ADMIN_GROUP_ID},
        ).scalar_one()
        return int(count) <= 1

    def _replay(
        self, session: Session, command: Mapping[str, Any]
    ) -> dict[str, Any] | None:
        row = (
            session.execute(
                text("""
                    SELECT payload_hash, details FROM oa_admin_event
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
            raise _conflict("command identity was reused with different semantics")
        details = _json_value(row["details"], {})
        result = details.get("result")
        if not isinstance(result, Mapping):
            raise _unavailable()
        return deepcopy(dict(result))

    def _insert_admin_event(
        self,
        session: Session,
        *,
        command: Mapping[str, Any],
        context: Mapping[str, Any],
        event_type: str,
        previous_revision: int,
        next_revision: int,
        result: Mapping[str, Any],
    ) -> None:
        session.execute(
            text("""
                INSERT INTO oa_admin_event (
                    event_id, event_schema_version, event_type, command_id,
                    target_tenant_id, target_subject_id,
                    previous_revision, next_revision, actor_ref,
                    request_id, trace_id, payload_hash, details, occurred_at
                ) VALUES (
                    :event_id, 'oa_admin_event.v1', :event_type, :command_id,
                    :target_tenant_id, :target_subject_id,
                    :previous_revision, :next_revision, :actor_ref,
                    :request_id, :trace_id, :payload_hash, :details, :occurred_at
                )
                """),
            {
                "event_id": _stable_id("admin-event", command["command_id"]),
                "event_type": event_type,
                "command_id": command["command_id"],
                "target_tenant_id": command["tenant_id"],
                "target_subject_id": command["subject_id"],
                "previous_revision": previous_revision,
                "next_revision": next_revision,
                "actor_ref": (
                    f"oa.user:{context['actor_tenant_id']}:{context['actor_subject_id']}"
                ),
                "request_id": context["request_id"],
                "trace_id": context["trace_id"],
                "payload_hash": command["payload_hash"],
                "details": _json_param(session, {"result": dict(result)}),
                "occurred_at": _utc_now(),
            },
        )

    def _insert_auth_event(self, session: Session, event: Mapping[str, Any]) -> None:
        now = _utc_now()
        session.execute(
            text("""
                INSERT INTO oa_auth_events (
                    event_id, event_schema_version, event_type, outcome,
                    tenant_id, subject_id, credential_id, actor_ref,
                    request_id, trace_id, details, occurred_at, created_at
                ) VALUES (
                    :event_id, 'oa_auth_event.v1', :event_type, :outcome,
                    :tenant_id, :subject_id, NULL, :actor_ref,
                    :request_id, :trace_id, :details, :occurred_at, :created_at
                )
                """),
            {
                **event,
                "event_id": _stable_id("auth-event", event["request_id"]),
                "details": _json_param(session, event["details"]),
                "occurred_at": now,
                "created_at": now,
            },
        )


def build_tenant_user_administration_repository_for_runtime(
    runtime: ServicePersistenceRuntime,
    *,
    subject_registry: Any,
    membership_registry: Any,
    credential_registry: Any,
    session_registry: Any,
    authorization_repository: Any,
    auth_event_repository: OaAuthEventRepository,
) -> OaTenantUserAdministrationRepository:
    if (
        runtime.mode == PERSISTENCE_MODE_POSTGRES
        and runtime.api_session_factory is not None
    ):
        return SqlAlchemyOaTenantUserAdministrationRepository(
            runtime.api_session_factory
        )
    dependencies = (
        (subject_registry, InMemoryOaSubjectRegistry, "subject registry"),
        (
            membership_registry,
            InMemoryOaTenantMembershipRegistry,
            "membership registry",
        ),
        (credential_registry, InMemoryOaCredentialRegistry, "credential registry"),
        (session_registry, InMemoryOaSessionRegistry, "session registry"),
        (
            authorization_repository,
            InMemoryOaAuthorizationRepository,
            "authorization repository",
        ),
    )
    for dependency, expected_type, label in dependencies:
        if not isinstance(dependency, expected_type):
            raise TypeError(f"in-memory Tenant user administration requires {label}")
    return InMemoryOaTenantUserAdministrationRepository(
        subject_registry=subject_registry,
        membership_registry=membership_registry,
        credential_registry=credential_registry,
        session_registry=session_registry,
        authorization_repository=authorization_repository,
        auth_event_repository=auth_event_repository,
    )


def _json_param(session: Session, value: Any) -> Any:
    # Textual SQL does not carry a JSONB bind type, so psycopg cannot adapt a
    # raw dict/list here. PostgreSQL and SQLite both accept the canonical JSON
    # text representation used by the persisted columns.
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _json_value(value: Any, default: Any) -> Any:
    if value is None:
        return deepcopy(default)
    if isinstance(value, (dict, list)):
        return deepcopy(value)
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    return json.loads(value) if isinstance(value, str) else deepcopy(default)


def _stable_id(*parts: object) -> str:
    return str(uuid5(NAMESPACE_URL, "nex-oa:" + ":".join(map(str, parts))))


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _unavailable() -> OaTenantUserAdministrationError:
    return OaTenantUserAdministrationError(
        503,
        "oa.tenant_user_repository_unavailable",
        "Tenant user administration repository is unavailable",
        True,
    )
