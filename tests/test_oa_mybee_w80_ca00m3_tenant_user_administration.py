from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from nex_oa.auth_events import InMemoryOaAuthEventRepository
from nex_oa.authorization_repository import InMemoryOaAuthorizationRepository
from nex_oa.credentials import InMemoryOaCredentialRegistry
from nex_oa.memberships import InMemoryOaTenantMembershipRegistry
from nex_oa.sessions import InMemoryOaSessionRegistry, register_user_session_routes
from nex_oa.subjects import InMemoryOaSubjectRegistry
from nex_oa.tenant_user_administration import (
    OA_TENANT_ADMIN_GROUP_ID,
    OA_TENANT_AUDIT_READ_SCOPE,
    OA_TENANT_IDENTITY_ADMIN_SCOPE,
    InMemoryOaTenantUserAdministrationRepository,
    OaTenantUserAdministrationError,
    OaTenantUserAdministrationService,
    build_initial_credential_activation_command,
    build_user_create_command,
    build_user_transition_command,
    build_user_update_command,
    register_tenant_user_administration_routes,
)
from nex_oa.tenant_user_administration_repository import (
    SqlAlchemyOaTenantUserAdministrationRepository,
    _json_value,
    build_tenant_user_administration_repository_for_runtime,
)
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    PERSISTENCE_MODE_POSTGRES,
    SERVICE_SPECS,
    build_service_app,
    issue_mock_service_token,
)
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]


def _context(tenant_id="tenant-one", subject_id="admin-1"):
    return {
        "actor_tenant_id": tenant_id,
        "actor_subject_id": subject_id,
        "actor_service_id": "nex-ae-api",
        "request_id": "req-admin",
        "trace_id": "trace-admin",
    }


def _create_payload(command_id="create-user-1", subject_id="user-1"):
    return {
        "command_id": command_id,
        "subject_id": subject_id,
        "display_name": "User One",
        "credential_bootstrap_ref": "oa.invitation:invite-user-1",
        "metadata": {"department": "finance"},
    }


def _memory_service():
    subjects = InMemoryOaSubjectRegistry()
    subjects.ensure_subject(
        {
            "tenant_id": "tenant-one",
            "tenant_display_name": "Tenant One",
            "subject_id": "admin-1",
            "display_name": "Tenant Admin",
        }
    )
    memberships = InMemoryOaTenantMembershipRegistry(subject_registry=subjects)
    memberships.ensure_membership(
        {
            "tenant_id": "tenant-one",
            "subject_id": "admin-1",
            "roles": ["tenant_admin"],
            "scopes": [
                OA_TENANT_IDENTITY_ADMIN_SCOPE,
                OA_TENANT_AUDIT_READ_SCOPE,
            ],
        }
    )
    credentials = InMemoryOaCredentialRegistry(subject_registry=subjects)
    sessions = InMemoryOaSessionRegistry(membership_registry=memberships)
    authorization = InMemoryOaAuthorizationRepository()
    authorization.group_members[("tenant-one", OA_TENANT_ADMIN_GROUP_ID, "admin-1")] = {
        "tenant_id": "tenant-one",
        "group_id": OA_TENANT_ADMIN_GROUP_ID,
        "subject_ref_type": "oa.user",
        "subject_id": "admin-1",
        "status": "ACTIVE",
        "revision": 1,
    }
    events = InMemoryOaAuthEventRepository()
    repository = InMemoryOaTenantUserAdministrationRepository(
        subject_registry=subjects,
        membership_registry=memberships,
        credential_registry=credentials,
        session_registry=sessions,
        authorization_repository=authorization,
        auth_event_repository=events,
    )
    return (
        OaTenantUserAdministrationService(repository, events),
        repository,
        subjects,
        memberships,
        credentials,
        sessions,
        authorization,
        events,
    )


def test_user_create_update_and_exact_replay() -> None:
    service, _, _, _, _, _, _, _ = _memory_service()
    created = service.create_user(
        tenant_id="tenant-one", payload=_create_payload(), context=_context()
    )
    assert created["user"] == {
        "subject_id": "user-1",
        "display_name": "User One",
        "lifecycle_state": "ACTIVE",
        "subject_revision": 1,
        "membership_revision": 1,
    }
    assert (
        service.create_user(
            tenant_id="tenant-one", payload=_create_payload(), context=_context()
        )
        == created
    )
    updated = service.update_user(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload={
            "command_id": "update-user-1",
            "expected_revision": 1,
            "display_name": "User Changed",
        },
        context=_context(),
    )
    assert updated["user"]["display_name"] == "User Changed"
    assert updated["user"]["subject_revision"] == 2
    assert service.get_user(
        tenant_id="tenant-one", subject_id="user-1", context=_context()
    )["user"] == updated["user"]
    assert (
        service.update_user(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                "command_id": "update-user-1",
                "expected_revision": 1,
                "display_name": "User Changed",
            },
            context=_context(),
        )
        == updated
    )
    metadata_updated = service.update_user(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload={
            "command_id": "update-user-metadata",
            "expected_revision": 2,
            "metadata": {"department": "accounting"},
        },
        context=_context(),
    )
    assert metadata_updated["user"]["subject_revision"] == 3
    with pytest.raises(OaTenantUserAdministrationError, match="different semantics"):
        service.create_user(
            tenant_id="tenant-one",
            payload=_create_payload(subject_id="user-2"),
            context=_context(),
        )


def test_initial_credential_activation_is_bootstrap_bound_and_secret_free() -> None:
    service, repository, _, memberships, credentials, _, _, _ = _memory_service()
    service.create_user(
        tenant_id="tenant-one", payload=_create_payload(), context=_context()
    )
    payload = {
        "command_id": "activate-user-credential",
        "employee_id": "E1001",
        "credential_bootstrap_ref": "oa.invitation:invite-user-1",
        "initial_password": "StrongPass123!",
    }
    command = build_initial_credential_activation_command(
        "tenant-one", "user-1", payload
    )
    assert "StrongPass123!" not in command["payload_hash"]
    activated = service.activate_initial_credential(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload=payload,
        context=_context(),
    )
    assert activated["operation"] == "INITIAL_CREDENTIAL_ACTIVATE"
    assert activated["credential_status"] == "ACTIVE"
    assert activated["secret_included"] is False
    assert "StrongPass123!" not in str(activated)
    assert (
        credentials.verify_credential(
            {
                "tenant_id": "tenant-one",
                "employee_id": "E1001",
                "password": "StrongPass123!",
            }
        )["subject_ref"]["id"]
        == "user-1"
    )
    assert (
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload=payload,
            context=_context(),
        )
        == activated
    )
    semantic_replay = service.activate_initial_credential(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload={**payload, "command_id": "activate-user-credential-retry"},
        context=_context(),
    )
    assert semantic_replay["replay"] is True
    assert "password" not in str(repository.events_by_command).lower()

    with pytest.raises(OaTenantUserAdministrationError, match="does not match"):
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                **payload,
                "command_id": "wrong-bootstrap",
                "credential_bootstrap_ref": "oa.invitation:wrong",
            },
            context=_context(),
        )
    memberships.memberships[("tenant-one", "user-1")]["status"] = "DISABLED"
    with pytest.raises(OaTenantUserAdministrationError, match="active Tenant"):
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={**payload, "command_id": "inactive-membership"},
            context=_context(),
        )


def test_initial_credential_activation_rejects_employee_identity_collision() -> None:
    service, _, _, _, credentials, _, _, _ = _memory_service()
    service.create_user(
        tenant_id="tenant-one", payload=_create_payload(), context=_context()
    )
    credentials.ensure_credential(
        {
            "tenant_id": "tenant-one",
            "subject_id": "other-user",
            "employee_id": "E1001",
            "password": "StrongPass123!",
        }
    )
    with pytest.raises(OaTenantUserAdministrationError, match="another Tenant user"):
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                "command_id": "employee-collision",
                "employee_id": "E1001",
                "credential_bootstrap_ref": "oa.invitation:invite-user-1",
                "initial_password": "StrongPass123!",
            },
            context=_context(),
        )


def test_initial_credential_activation_rejects_missing_and_duplicate_subject_binding() -> (
    None
):
    service, _, _, _, credentials, _, _, _ = _memory_service()
    payload = {
        "command_id": "missing-membership",
        "employee_id": "E1001",
        "credential_bootstrap_ref": "oa.invitation:invite-user-1",
        "initial_password": "StrongPass123!",
    }
    with pytest.raises(OaTenantUserAdministrationError, match="not found"):
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload=payload,
            context=_context(),
        )

    service.create_user(
        tenant_id="tenant-one", payload=_create_payload(), context=_context()
    )
    credentials.ensure_credential(
        {
            "tenant_id": "tenant-one",
            "subject_id": "user-1",
            "employee_id": "E9999",
            "password": "StrongPass123!",
        }
    )
    with pytest.raises(OaTenantUserAdministrationError, match="already has"):
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={**payload, "command_id": "duplicate-subject-binding"},
            context=_context(),
        )


def test_initial_credential_activation_rejects_corrupt_existing_bootstrap() -> None:
    service, _, _, _, credentials, _, _, _ = _memory_service()
    service.create_user(
        tenant_id="tenant-one", payload=_create_payload(), context=_context()
    )
    payload = {
        "command_id": "activate-before-corruption",
        "employee_id": "E1001",
        "credential_bootstrap_ref": "oa.invitation:invite-user-1",
        "initial_password": "StrongPass123!",
    }
    service.activate_initial_credential(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload=payload,
        context=_context(),
    )
    credential = next(iter(credentials.credentials.values()))
    credential["metadata"]["credential_bootstrap_ref"] = "oa.invitation:corrupt"
    with pytest.raises(OaTenantUserAdministrationError, match="another bootstrap"):
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={**payload, "command_id": "corrupt-bootstrap-retry"},
            context=_context(),
        )


def test_initial_credential_activation_rejects_short_password() -> None:
    with pytest.raises(OaTenantUserAdministrationError, match="at least 8"):
        build_initial_credential_activation_command(
            "tenant-one",
            "user-1",
            {
                "command_id": "short-password",
                "employee_id": "E1001",
                "credential_bootstrap_ref": "oa.invitation:invite-user-1",
                "initial_password": "short",
            },
        )


def test_suspend_revokes_access_without_deleting_identity() -> None:
    (
        service,
        _,
        subjects,
        memberships,
        credentials,
        sessions,
        authorization,
        events,
    ) = _memory_service()
    service.create_user(
        tenant_id="tenant-one", payload=_create_payload(), context=_context()
    )
    credentials.ensure_credential(
        {
            "tenant_id": "tenant-one",
            "subject_id": "user-1",
            "employee_id": "E1001",
            "password": "StrongPass123!",
        }
    )
    credentials.credentials["other-credential"] = {
        "credential_id": "other-credential",
        "status": "ACTIVE",
        "tenant_ref": {"type": "oa.tenant", "id": "tenant-one"},
        "subject_ref": {"type": "oa.user", "id": "other-user"},
    }
    sessions.sessions["session-1"] = {
        "session_id": "session-1",
        "status": "ACTIVE",
        "tenant_ref": {"type": "oa.tenant", "id": "tenant-one"},
        "subject_ref": {"type": "oa.user", "id": "user-1"},
    }
    sessions.sessions["other-session"] = {
        "session_id": "other-session",
        "status": "ACTIVE",
        "tenant_ref": {"type": "oa.tenant", "id": "tenant-one"},
        "subject_ref": {"type": "oa.user", "id": "other-user"},
    }
    authorization.group_members[("tenant-one", "finance-users", "user-1")] = {
        "tenant_id": "tenant-one",
        "group_id": "finance-users",
        "subject_ref_type": "oa.user",
        "subject_id": "user-1",
        "status": "ACTIVE",
        "revision": 1,
    }
    suspended = service.transition_user(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload={
            "command_id": "suspend-user-1",
            "target_state": "SUSPENDED",
            "expected_subject_revision": 1,
            "expected_membership_revision": 1,
            "reason_code": "EMPLOYMENT_ENDED",
        },
        context=_context(),
    )
    assert suspended["user"]["lifecycle_state"] == "SUSPENDED"
    assert suspended["revoked_session_count"] == 1
    assert suspended["disabled_group_count"] == 1
    assert subjects.get_subject(tenant_id="tenant-one", subject_id="user-1")
    assert (
        memberships.get_membership(tenant_id="tenant-one", subject_id="user-1")[
            "membership"
        ]["status"]
        == "DISABLED"
    )
    assert sessions.sessions["session-1"]["status"] == "REVOKED"
    assert next(iter(credentials.credentials.values()))["status"] == "DISABLED"
    assert events.events[-1]["event_type"] == "SESSION_REVOKED_ADMIN"
    assert set(events.events[-1]["details"]) == {
        "reason_code",
        "revoked_session_count",
    }
    assert credentials.credentials["other-credential"]["status"] == "ACTIVE"
    assert sessions.sessions["other-session"]["status"] == "ACTIVE"
    assert (
        service.transition_user(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                "command_id": "suspend-user-1",
                "target_state": "SUSPENDED",
                "expected_subject_revision": 1,
                "expected_membership_revision": 1,
                "reason_code": "EMPLOYMENT_ENDED",
            },
            context=_context(),
        )
        == suspended
    )

    reactivated = service.transition_user(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload={
            "command_id": "activate-user-1",
            "target_state": "ACTIVE",
            "expected_subject_revision": 2,
            "expected_membership_revision": 2,
            "reason_code": "RETURNED",
        },
        context=_context(),
    )
    assert reactivated["user"]["lifecycle_state"] == "ACTIVE"
    assert (
        next(iter(credentials.credentials.values()))["status"]
        == "PASSWORD_RESET_REQUIRED"
    )
    assert (
        authorization.group_members[("tenant-one", "finance-users", "user-1")]["status"]
        == "DISABLED"
    )


def test_tenant_scope_self_action_and_last_admin_fail_closed() -> None:
    service, repository, _, _, _, _, authorization, _ = _memory_service()
    with pytest.raises(OaTenantUserAdministrationError, match="cross-Tenant"):
        service.create_user(
            tenant_id="tenant-two", payload=_create_payload(), context=_context()
        )
    with pytest.raises(OaTenantUserAdministrationError, match="itself"):
        service.transition_user(
            tenant_id="tenant-one",
            subject_id="admin-1",
            payload={
                "command_id": "self-suspend",
                "target_state": "SUSPENDED",
                "expected_subject_revision": 1,
                "expected_membership_revision": 1,
                "reason_code": "NO",
            },
            context=_context(),
        )
    command = build_user_transition_command(
        "tenant-one",
        "admin-1",
        {
            "command_id": "last-admin-suspend",
            "target_state": "SUSPENDED",
            "expected_subject_revision": 1,
            "expected_membership_revision": 1,
            "reason_code": "NO",
        },
    )
    with pytest.raises(OaTenantUserAdministrationError, match="last active"):
        repository.transition_user(
            command,
            context={**_context(), "actor_subject_id": "platform-recovery"},
        )
    authorization.group_members[("tenant-one", OA_TENANT_ADMIN_GROUP_ID, "admin-2")] = {
        "tenant_id": "tenant-one",
        "group_id": OA_TENANT_ADMIN_GROUP_ID,
        "subject_id": "admin-2",
        "status": "ACTIVE",
        "revision": 1,
    }
    assert repository._is_last_active_tenant_admin("tenant-one", "admin-1") is False


def test_missing_authority_targets_and_stale_revisions_fail_closed() -> None:
    service, repository, _, memberships, _, _, _, _ = _memory_service()
    assert not repository.actor_has_scope(
        tenant_id="tenant-one", subject_id="missing", scope="tenant.identity:admin"
    )
    with pytest.raises(
        OaTenantUserAdministrationError, match="active Tenant authority"
    ):
        service.create_user(
            tenant_id="tenant-one",
            payload=_create_payload(),
            context={**_context(), "actor_subject_id": "missing"},
        )
    with pytest.raises(OaTenantUserAdministrationError, match="Tenant was not found"):
        repository.create_user(
            build_user_create_command("missing-tenant", _create_payload()),
            context=_context(),
        )
    service.create_user(
        tenant_id="tenant-one", payload=_create_payload(), context=_context()
    )
    with pytest.raises(OaTenantUserAdministrationError, match="already exists"):
        service.create_user(
            tenant_id="tenant-one",
            payload=_create_payload(command_id="create-user-again"),
            context=_context(),
        )
    with pytest.raises(OaTenantUserAdministrationError, match="revision is stale"):
        service.update_user(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                "command_id": "stale-update",
                "expected_revision": 2,
                "metadata": {"team": "finance"},
            },
            context=_context(),
        )
    memberships.memberships.pop(("tenant-one", "user-1"))
    with pytest.raises(OaTenantUserAdministrationError, match="not found"):
        repository.update_user(
            build_user_update_command(
                "tenant-one",
                "user-1",
                {
                    "command_id": "missing-membership-update",
                    "expected_revision": 1,
                    "metadata": {},
                },
            ),
            context=_context(),
        )


def test_same_state_and_missing_transition_target_fail_closed() -> None:
    service, repository, _, _, _, _, _, _ = _memory_service()
    service.create_user(
        tenant_id="tenant-one", payload=_create_payload(), context=_context()
    )
    with pytest.raises(OaTenantUserAdministrationError, match="already applied"):
        service.transition_user(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                "command_id": "same-state",
                "target_state": "ACTIVE",
                "expected_subject_revision": 1,
                "expected_membership_revision": 1,
                "reason_code": "NO_CHANGE",
            },
            context=_context(),
        )
    with pytest.raises(OaTenantUserAdministrationError, match="not found"):
        repository.transition_user(
            build_user_transition_command(
                "tenant-one",
                "missing",
                {
                    "command_id": "missing-transition",
                    "target_state": "SUSPENDED",
                    "expected_subject_revision": 1,
                    "expected_membership_revision": 1,
                    "reason_code": "NO_TARGET",
                },
            ),
            context=_context(),
        )


@pytest.mark.parametrize(
    "builder,args",
    [
        (build_user_create_command, ("tenant-one", {"command_id": "missing"})),
        (
            build_user_update_command,
            ("tenant-one", "user-1", {"command_id": "empty", "expected_revision": 1}),
        ),
        (
            build_user_transition_command,
            (
                "tenant-one",
                "user-1",
                {
                    "command_id": "invalid-state",
                    "target_state": "DELETED",
                    "expected_subject_revision": 1,
                    "expected_membership_revision": 1,
                    "reason_code": "NO",
                },
            ),
        ),
    ],
)
def test_command_contracts_reject_incomplete_or_delete_semantics(builder, args) -> None:
    with pytest.raises(OaTenantUserAdministrationError):
        builder(*args)


@pytest.mark.parametrize(
    "operation",
    [
        lambda: build_user_create_command(
            "tenant-one", {**_create_payload(), "metadata": "not-an-object"}
        ),
        lambda: build_user_update_command(
            "tenant-one",
            "user-1",
            {
                "command_id": "bad-metadata",
                "expected_revision": 1,
                "metadata": "not-an-object",
            },
        ),
        lambda: build_user_update_command(
            "tenant-one",
            "user-1",
            {
                "command_id": "bad-revision",
                "expected_revision": True,
                "display_name": "User",
            },
        ),
        lambda: build_user_create_command(
            "tenant-one", {**_create_payload(), "unsupported": True}
        ),
        lambda: build_user_create_command(
            "tenant-one", {**_create_payload(), "display_name": " "}
        ),
    ],
)
def test_command_contracts_reject_malformed_values(operation) -> None:
    with pytest.raises(OaTenantUserAdministrationError):
        operation()


def test_access_event_projection_is_tenant_bounded() -> None:
    service, _, subjects, _, _, _, _, events = _memory_service()
    subjects.ensure_subject(
        {
            "tenant_id": "tenant-one",
            "tenant_display_name": "Tenant One",
            "subject_id": "user-1",
            "display_name": "User One",
        }
    )
    events.record_event(
        {
            "event_type": "LOGIN_SUCCEEDED",
            "outcome": "SUCCEEDED",
            "tenant_id": "tenant-one",
            "subject_id": "user-1",
            "actor_ref": "nex.service:nex-oa",
            "request_id": "req-login",
            "trace_id": "trace-login",
            "details": {"auth_method": "password"},
        }
    )
    result = service.list_access_events(
        tenant_id="tenant-one",
        subject_id="user-1",
        event_type=None,
        limit=10,
        context=_context(),
    )
    assert result["count"] == 1
    assert result["events"][0]["details"] == {"auth_method": "password"}
    assert result["events"][0]["subject_identity"] == {
        "account_id": "user-1",
        "display_name": "User One",
    }
    events.record_event(
        {
            "event_type": "LOGIN_FAILED",
            "outcome": "BLOCKED",
            "tenant_id": "tenant-one",
            "subject_id": "unknown-user",
            "actor_ref": "nex.service:nex-oa",
            "details": {"error_code": "oa.login_denied"},
        }
    )
    unknown = service.list_access_events(
        tenant_id="tenant-one",
        subject_id="unknown-user",
        event_type=None,
        limit=10,
        context=_context(),
    )
    assert unknown["events"][0]["subject_identity"] == {
        "account_id": "unknown-user",
        "display_name": None,
    }
    events.record_event(
        {
            "event_type": "SERVICE_AUTH_FAILED",
            "outcome": "BLOCKED",
            "tenant_id": "tenant-one",
            "actor_ref": "nex.service:nex-oa",
            "details": {"error_code": "oa.service_auth_denied"},
        }
    )
    service_event = service.list_access_events(
        tenant_id="tenant-one",
        subject_id=None,
        event_type="SERVICE_AUTH_FAILED",
        limit=10,
        context=_context(),
    )["events"][0]
    assert "subject_identity" not in service_event
    assert "token" not in str(result).lower()
    with pytest.raises(OaTenantUserAdministrationError, match="unsupported"):
        service.list_access_events(
            tenant_id="tenant-one",
            subject_id=None,
            event_type="RAW_SECRET_EVENT",
            limit=10,
            context=_context(),
        )


def test_routes_require_tenant_scope_and_actor_binding() -> None:
    service, _, _, _, _, _, _, _ = _memory_service()
    app = build_service_app(SERVICE_SPECS["nex-oa"], include_oa_mock_auth_routes=False)
    register_tenant_user_administration_routes(app, service=service)
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-oa",
        scopes=(DEFAULT_SERVICE_SCOPE, OA_TENANT_IDENTITY_ADMIN_SCOPE),
    ).access_token
    response = TestClient(app).post(
        "/internal/v1/admin/tenants/tenant-one/users",
        headers={
            "Authorization": f"Bearer {token}",
            "X-NeX-Actor-Tenant-Id": "tenant-one",
            "X-NeX-Actor-Subject-Id": "admin-1",
        },
        json=_create_payload(),
    )
    assert response.status_code == 200
    headers = {
        "Authorization": f"Bearer {token}",
        "X-NeX-Actor-Tenant-Id": "tenant-one",
        "X-NeX-Actor-Subject-Id": "admin-1",
    }
    updated = TestClient(app).patch(
        "/internal/v1/admin/tenants/tenant-one/users/user-1",
        headers=headers,
        json={
            "command_id": "route-update",
            "expected_revision": 1,
            "display_name": "Route User",
        },
    )
    assert updated.status_code == 200
    fetched = TestClient(app).get(
        "/internal/v1/admin/tenants/tenant-one/users/user-1",
        headers={
            **headers,
            "X-NeX-Actor-Tenant-Id": "tenant-one",
            "X-NeX-Actor-Subject-Id": "admin-1",
        },
    )
    assert fetched.status_code == 200
    assert fetched.json()["user"]["display_name"] == "Route User"
    activated = TestClient(app).post(
        "/internal/v1/admin/tenants/tenant-one/users/user-1/"
        "credential-bootstrap/activate",
        headers=headers,
        json={
            "command_id": "route-credential-activate",
            "employee_id": "E1001",
            "credential_bootstrap_ref": "oa.invitation:invite-user-1",
            "initial_password": "StrongPass123!",
        },
    )
    assert activated.status_code == 200
    assert activated.json()["secret_included"] is False
    assert "StrongPass123!" not in activated.text
    suspended = TestClient(app).patch(
        "/internal/v1/admin/tenants/tenant-one/users/user-1/lifecycle",
        headers=headers,
        json={
            "command_id": "route-suspend",
            "target_state": "SUSPENDED",
            "expected_subject_revision": 2,
            "expected_membership_revision": 1,
            "reason_code": "ROUTE_TEST",
        },
    )
    assert suspended.status_code == 200
    conflict = TestClient(app).post(
        "/internal/v1/admin/tenants/tenant-one/users",
        headers=headers,
        json=_create_payload(command_id="route-duplicate"),
    )
    assert conflict.status_code == 409
    audit_token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-oa",
        scopes=(DEFAULT_SERVICE_SCOPE, OA_TENANT_AUDIT_READ_SCOPE),
    ).access_token
    events = TestClient(app).get(
        "/internal/v1/admin/tenants/tenant-one/access-events",
        headers={**headers, "Authorization": f"Bearer {audit_token}"},
    )
    assert events.status_code == 200
    denied = TestClient(app).post(
        "/internal/v1/admin/tenants/tenant-one/users",
        headers={
            "Authorization": f"Bearer {token}",
            "X-NeX-Actor-Tenant-Id": "tenant-two",
            "X-NeX-Actor-Subject-Id": "admin-1",
        },
        json=_create_payload(command_id="route-cross", subject_id="user-2"),
    )
    assert denied.status_code == 403
    missing_scope = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-oa",
        scopes=(DEFAULT_SERVICE_SCOPE,),
    ).access_token
    denied_scope = TestClient(app).post(
        "/internal/v1/admin/tenants/tenant-one/users",
        headers={
            "Authorization": f"Bearer {missing_scope}",
            "X-NeX-Actor-Tenant-Id": "tenant-one",
            "X-NeX-Actor-Subject-Id": "admin-1",
        },
        json=_create_payload(command_id="route-scope", subject_id="user-3"),
    )
    assert denied_scope.status_code == 403


def test_logout_and_expiry_events_are_distinct() -> None:
    subjects = InMemoryOaSubjectRegistry()
    subjects.ensure_subject(
        {
            "tenant_id": "tenant-one",
            "tenant_display_name": "Tenant One",
            "subject_id": "user-1",
            "display_name": "User One",
        }
    )
    memberships = InMemoryOaTenantMembershipRegistry(subject_registry=subjects)
    memberships.ensure_membership(
        {"tenant_id": "tenant-one", "subject_id": "user-1", "scopes": ["user:session"]}
    )
    sessions = InMemoryOaSessionRegistry(membership_registry=memberships)
    events = InMemoryOaAuthEventRepository()
    now = datetime.now(UTC)
    sessions.sessions["logout-session"] = _session_record(
        "logout-session", now + timedelta(hours=1), now + timedelta(minutes=30)
    )
    sessions.sessions["expired-session"] = _session_record(
        "expired-session", now - timedelta(seconds=1), now - timedelta(minutes=1)
    )
    sessions.sessions["idle-expired-session"] = _session_record(
        "idle-expired-session", now + timedelta(hours=1), now - timedelta(seconds=1)
    )
    app = build_service_app(SERVICE_SPECS["nex-oa"], include_oa_mock_auth_routes=False)
    register_user_session_routes(app, registry=sessions, auth_event_repository=events)
    token = issue_mock_service_token(
        service_id="nex-ae-api", audience="nex-oa", scopes=(DEFAULT_SERVICE_SCOPE,)
    ).access_token
    headers = {"Authorization": f"Bearer {token}"}
    assert (
        TestClient(app)
        .post("/internal/v1/auth/user-sessions/logout-session/logout")
        .status_code
        == 401
    )
    assert (
        TestClient(app)
        .post("/internal/v1/auth/user-sessions/missing/logout", headers=headers)
        .status_code
        == 200
    )
    assert (
        TestClient(app)
        .post("/internal/v1/auth/user-sessions/logout-session/logout", headers=headers)
        .status_code
        == 200
    )
    assert (
        TestClient(app)
        .post(
            "/internal/v1/auth/user-sessions/introspect",
            headers=headers,
            json={"session_id": "idle-expired-session"},
        )
        .status_code
        == 200
    )
    assert (
        TestClient(app)
        .post(
            "/internal/v1/auth/user-sessions/introspect",
            headers=headers,
            json={"session_id": "expired-session"},
        )
        .status_code
        == 200
    )
    event_types = [item["event_type"] for item in events.events]
    assert "LOGOUT_SUCCEEDED" in event_types
    assert "SESSION_REVOKED_USER_LOGOUT" in event_types
    assert "SESSION_EXPIRED_ABSOLUTE" in event_types
    assert "SESSION_EXPIRED_IDLE" in event_types


def _session_record(session_id: str, expires_at: datetime, idle_expires_at: datetime):
    now = datetime.now(UTC) - timedelta(minutes=5)
    wire = lambda value: value.isoformat().replace("+00:00", "Z")
    return {
        "session_schema_version": "oa_user_session.v1",
        "session_id": session_id,
        "status": "ACTIVE",
        "issuer": "nex-oa",
        "audience": "nex-ae-api",
        "token_use": "user",
        "tenant_ref": {"type": "oa.tenant", "id": "tenant-one"},
        "subject_ref": {"type": "oa.user", "id": "user-1"},
        "scopes": ["user:session"],
        "roles": [],
        "issued_at": wire(now),
        "expires_at": wire(expires_at),
        "auth_time": wire(now),
        "last_seen_at": wire(now),
        "idle_expires_at": wire(idle_expires_at),
        "revoked_at": None,
        "metadata": {},
        "created_at": wire(now),
        "updated_at": wire(now),
    }


def _create_sqlite_schema(engine) -> None:
    statements = [
        "CREATE TABLE oa_tenants (tenant_id TEXT PRIMARY KEY, display_name TEXT, status TEXT, lifecycle_state TEXT)",
        "CREATE TABLE oa_subjects (tenant_id TEXT, subject_ref_type TEXT, subject_id TEXT, display_name TEXT, status TEXT, revision INTEGER, metadata TEXT, created_at TEXT, updated_at TEXT, PRIMARY KEY (tenant_id, subject_ref_type, subject_id))",
        "CREATE TABLE oa_tenant_memberships (tenant_id TEXT, subject_ref_type TEXT, subject_id TEXT, status TEXT, revision INTEGER, roles TEXT, scopes TEXT, metadata TEXT, created_at TEXT, updated_at TEXT, PRIMARY KEY (tenant_id, subject_ref_type, subject_id))",
        "CREATE TABLE oa_local_credentials (credential_id TEXT PRIMARY KEY, credential_schema_version TEXT, tenant_id TEXT, subject_ref_type TEXT, subject_id TEXT, employee_id TEXT, normalized_employee_id TEXT, status TEXT, password_hash TEXT, password_hash_algorithm TEXT, failed_attempt_count INTEGER, locked_at TEXT, password_changed_at TEXT, metadata TEXT, created_at TEXT, updated_at TEXT)",
        "CREATE TABLE oa_user_sessions (session_id TEXT PRIMARY KEY, tenant_id TEXT, subject_ref_type TEXT, subject_id TEXT, status TEXT, revoked_at TEXT, updated_at TEXT)",
        "CREATE TABLE oa_group_members (tenant_id TEXT, group_id TEXT, subject_ref_type TEXT, subject_id TEXT, status TEXT, revision INTEGER, updated_at TEXT, PRIMARY KEY (tenant_id, group_id, subject_id))",
        "CREATE TABLE oa_admin_event (event_id TEXT PRIMARY KEY, event_schema_version TEXT, event_type TEXT, command_id TEXT UNIQUE, target_tenant_id TEXT, target_subject_id TEXT, previous_revision INTEGER, next_revision INTEGER, actor_ref TEXT, request_id TEXT, trace_id TEXT, payload_hash TEXT, details TEXT, occurred_at TEXT)",
        "CREATE TABLE oa_auth_events (event_id TEXT PRIMARY KEY, event_schema_version TEXT, event_type TEXT, outcome TEXT, tenant_id TEXT, subject_id TEXT, credential_id TEXT, actor_ref TEXT, request_id TEXT, trace_id TEXT, details TEXT, occurred_at TEXT, created_at TEXT)",
    ]
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
        connection.execute(
            text(
                "INSERT INTO oa_tenants VALUES ('tenant-one', 'Tenant One', 'ACTIVE', 'ACTIVE')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO oa_subjects VALUES ('tenant-one', 'oa.user', 'admin-1', 'Admin', 'ACTIVE', 1, '{}', 'now', 'now')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO oa_tenant_memberships VALUES ('tenant-one', 'oa.user', 'admin-1', 'ACTIVE', 1, '[\"tenant_admin\"]', '[\"tenant.identity:admin\",\"tenant.audit:read\"]', '{}', 'now', 'now')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO oa_group_members VALUES ('tenant-one', 'tenant-admins', 'oa.user', 'admin-1', 'ACTIVE', 1, 'now')"
            )
        )


def test_sql_repository_create_update_suspend_and_replay(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'tenant-user.db'}")
    _create_sqlite_schema(engine)
    repository = SqlAlchemyOaTenantUserAdministrationRepository(
        sessionmaker(engine, expire_on_commit=False)
    )
    service = OaTenantUserAdministrationService(
        repository, InMemoryOaAuthEventRepository()
    )
    created = service.create_user(
        tenant_id="tenant-one", payload=_create_payload(), context=_context()
    )
    assert created["user"]["lifecycle_state"] == "ACTIVE"
    credential = service.activate_initial_credential(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload={
            "command_id": "sql-credential-activate",
            "employee_id": "E1001",
            "credential_bootstrap_ref": "oa.invitation:invite-user-1",
            "initial_password": "StrongPass123!",
        },
        context=_context(),
    )
    assert credential["credential_status"] == "ACTIVE"
    assert credential["replay"] is False
    assert (
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                "command_id": "sql-credential-activate",
                "employee_id": "E1001",
                "credential_bootstrap_ref": "oa.invitation:invite-user-1",
                "initial_password": "StrongPass123!",
            },
            context=_context(),
        )
        == credential
    )
    credential_replay = service.activate_initial_credential(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload={
            "command_id": "sql-credential-activate-retry",
            "employee_id": "E1001",
            "credential_bootstrap_ref": "oa.invitation:invite-user-1",
            "initial_password": "DifferentPass123!",
        },
        context=_context(),
    )
    assert credential_replay["replay"] is True
    with engine.connect() as connection:
        stored = (
            connection.execute(
                text(
                    "SELECT password_hash, metadata FROM oa_local_credentials "
                    "WHERE credential_id = :credential_id"
                ),
                {"credential_id": credential["credential_id"]},
            )
            .mappings()
            .one()
        )
    assert "StrongPass123!" not in str(stored["password_hash"])
    assert "DifferentPass123!" not in str(stored["password_hash"])
    assert "oa.invitation:invite-user-1" in str(stored["metadata"])
    assert repository.resolve_user_identities(
        tenant_id="tenant-one", subject_ids=("user-1", "missing-user", "user-1")
    ) == {"user-1": {"account_id": "user-1", "display_name": "User One"}}
    assert (
        repository.resolve_user_identities(tenant_id="tenant-one", subject_ids=()) == {}
    )
    assert (
        service.create_user(
            tenant_id="tenant-one", payload=_create_payload(), context=_context()
        )
        == created
    )
    updated = service.update_user(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload={
            "command_id": "sql-update",
            "expected_revision": 1,
            "metadata": {"team": "accounting"},
        },
        context=_context(),
    )
    assert updated["user"]["subject_revision"] == 2
    assert updated["user"]["membership_revision"] == 1
    assert (
        service.update_user(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                "command_id": "sql-update",
                "expected_revision": 1,
                "metadata": {"team": "accounting"},
            },
            context=_context(),
        )
        == updated
    )
    with pytest.raises(OaTenantUserAdministrationError, match="already exists"):
        service.create_user(
            tenant_id="tenant-one",
            payload=_create_payload(command_id="sql-duplicate"),
            context=_context(),
        )
    with pytest.raises(OaTenantUserAdministrationError, match="revision is stale"):
        service.update_user(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                "command_id": "sql-stale-update",
                "expected_revision": 1,
                "metadata": {"team": "stale"},
            },
            context=_context(),
        )
    suspended = service.transition_user(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload={
            "command_id": "sql-suspend",
            "target_state": "SUSPENDED",
            "expected_subject_revision": 2,
            "expected_membership_revision": 1,
            "reason_code": "TENANT_ADMIN_ACTION",
        },
        context=_context(),
    )
    assert suspended["user"]["lifecycle_state"] == "SUSPENDED"
    assert suspended["user"]["subject_revision"] == 3
    assert suspended["user"]["membership_revision"] == 2
    assert (
        service.transition_user(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                "command_id": "sql-suspend",
                "target_state": "SUSPENDED",
                "expected_subject_revision": 2,
                "expected_membership_revision": 1,
                "reason_code": "TENANT_ADMIN_ACTION",
            },
            context=_context(),
        )
        == suspended
    )
    activated = service.transition_user(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload={
            "command_id": "sql-activate",
            "target_state": "ACTIVE",
            "expected_subject_revision": 3,
            "expected_membership_revision": 2,
            "reason_code": "RETURNED",
        },
        context=_context(),
    )
    assert activated["user"]["lifecycle_state"] == "ACTIVE"
    assert activated["user"]["subject_revision"] == 4
    assert activated["user"]["membership_revision"] == 3
    assert repository.actor_has_scope(
        tenant_id="tenant-one",
        subject_id="admin-1",
        scope=OA_TENANT_IDENTITY_ADMIN_SCOPE,
    )
    assert not repository.actor_has_scope(
        tenant_id="tenant-one", subject_id="missing", scope="tenant.identity:admin"
    )
    with engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT COUNT(*) FROM oa_subjects WHERE subject_id = 'user-1'")
            ).scalar_one()
            == 1
        )
        assert (
            connection.execute(text("SELECT COUNT(*) FROM oa_admin_event")).scalar_one()
            == 6
        )
        assert (
            connection.execute(
                text("SELECT event_type FROM oa_auth_events")
            ).scalar_one()
            == "SESSION_REVOKED_ADMIN"
        )


def test_sql_credential_activation_rejects_invalid_membership_and_binding(
    tmp_path: Path,
) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'credential-errors.db'}")
    _create_sqlite_schema(engine)
    repository = SqlAlchemyOaTenantUserAdministrationRepository(
        sessionmaker(engine, expire_on_commit=False)
    )
    service = OaTenantUserAdministrationService(
        repository, InMemoryOaAuthEventRepository()
    )
    payload = {
        "command_id": "sql-missing-user",
        "employee_id": "E1001",
        "credential_bootstrap_ref": "oa.invitation:invite-user-1",
        "initial_password": "StrongPass123!",
    }
    with pytest.raises(OaTenantUserAdministrationError, match="not found"):
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload=payload,
            context=_context(),
        )

    service.create_user(
        tenant_id="tenant-one", payload=_create_payload(), context=_context()
    )
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE oa_tenant_memberships SET status='DISABLED' "
                "WHERE tenant_id='tenant-one' AND subject_id='user-1'"
            )
        )
    with pytest.raises(OaTenantUserAdministrationError, match="active Tenant"):
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={**payload, "command_id": "sql-inactive-user"},
            context=_context(),
        )
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE oa_tenant_memberships SET status='ACTIVE' "
                "WHERE tenant_id='tenant-one' AND subject_id='user-1'"
            )
        )
    with pytest.raises(OaTenantUserAdministrationError, match="does not match"):
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                **payload,
                "command_id": "sql-bootstrap-mismatch",
                "credential_bootstrap_ref": "oa.invitation:wrong",
            },
            context=_context(),
        )

    activated = service.activate_initial_credential(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload={**payload, "command_id": "sql-valid-activation"},
        context=_context(),
    )
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE oa_local_credentials SET subject_id='other-user' "
                "WHERE credential_id=:credential_id"
            ),
            {"credential_id": activated["credential_id"]},
        )
    with pytest.raises(OaTenantUserAdministrationError, match="another Tenant user"):
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={**payload, "command_id": "sql-employee-collision"},
            context=_context(),
        )


def test_sql_credential_activation_rejects_corrupt_existing_bootstrap(
    tmp_path: Path,
) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'credential-drift.db'}")
    _create_sqlite_schema(engine)
    repository = SqlAlchemyOaTenantUserAdministrationRepository(
        sessionmaker(engine, expire_on_commit=False)
    )
    service = OaTenantUserAdministrationService(
        repository, InMemoryOaAuthEventRepository()
    )
    service.create_user(
        tenant_id="tenant-one", payload=_create_payload(), context=_context()
    )
    payload = {
        "command_id": "sql-activate-before-corruption",
        "employee_id": "E1001",
        "credential_bootstrap_ref": "oa.invitation:invite-user-1",
        "initial_password": "StrongPass123!",
    }
    activated = service.activate_initial_credential(
        tenant_id="tenant-one",
        subject_id="user-1",
        payload=payload,
        context=_context(),
    )
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE oa_local_credentials SET metadata='{}' WHERE credential_id=:id"
            ),
            {"id": activated["credential_id"]},
        )
    with pytest.raises(OaTenantUserAdministrationError, match="another bootstrap"):
        service.activate_initial_credential(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={**payload, "command_id": "sql-corrupt-bootstrap-retry"},
            context=_context(),
        )


def test_sql_missing_user_and_corrupt_replay_fail_closed(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'tenant-user-errors.db'}")
    _create_sqlite_schema(engine)
    repository = SqlAlchemyOaTenantUserAdministrationRepository(
        sessionmaker(engine, expire_on_commit=False)
    )
    service = OaTenantUserAdministrationService(
        repository, InMemoryOaAuthEventRepository()
    )
    with pytest.raises(OaTenantUserAdministrationError, match="not found"):
        service.update_user(
            tenant_id="tenant-one",
            subject_id="missing",
            payload={
                "command_id": "missing-sql-user",
                "expected_revision": 1,
                "display_name": "Missing",
            },
            context=_context(),
        )
    with pytest.raises(OaTenantUserAdministrationError, match="not found"):
        service.transition_user(
            tenant_id="tenant-one",
            subject_id="missing",
            payload={
                "command_id": "missing-sql-transition",
                "target_state": "SUSPENDED",
                "expected_subject_revision": 1,
                "expected_membership_revision": 1,
                "reason_code": "NO_TARGET",
            },
            context=_context(),
        )
    with pytest.raises(OaTenantUserAdministrationError, match="not found"):
        repository.create_user(
            build_user_create_command("missing-tenant", _create_payload()),
            context=_context(),
        )
    service.create_user(
        tenant_id="tenant-one", payload=_create_payload(), context=_context()
    )
    with pytest.raises(OaTenantUserAdministrationError, match="subject revision"):
        service.transition_user(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                "command_id": "stale-subject-transition",
                "target_state": "SUSPENDED",
                "expected_subject_revision": 2,
                "expected_membership_revision": 1,
                "reason_code": "STALE",
            },
            context=_context(),
        )
    with pytest.raises(OaTenantUserAdministrationError, match="membership revision"):
        service.transition_user(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                "command_id": "stale-membership-transition",
                "target_state": "SUSPENDED",
                "expected_subject_revision": 1,
                "expected_membership_revision": 2,
                "reason_code": "STALE",
            },
            context=_context(),
        )
    with pytest.raises(OaTenantUserAdministrationError, match="already applied"):
        service.transition_user(
            tenant_id="tenant-one",
            subject_id="user-1",
            payload={
                "command_id": "same-sql-transition",
                "target_state": "ACTIVE",
                "expected_subject_revision": 1,
                "expected_membership_revision": 1,
                "reason_code": "NO_CHANGE",
            },
            context=_context(),
        )
    with pytest.raises(OaTenantUserAdministrationError, match="different semantics"):
        service.create_user(
            tenant_id="tenant-one",
            payload=_create_payload(subject_id="different-user"),
            context=_context(),
        )
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE oa_admin_event SET details = :details "
                "WHERE command_id = 'create-user-1'"
            ),
            {"details": "{}"},
        )
    with pytest.raises(OaTenantUserAdministrationError, match="unavailable"):
        service.create_user(
            tenant_id="tenant-one", payload=_create_payload(), context=_context()
        )


def test_sql_last_tenant_admin_and_repository_failure_are_fail_closed(
    tmp_path: Path,
) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'tenant-user-admin.db'}")
    _create_sqlite_schema(engine)
    repository = SqlAlchemyOaTenantUserAdministrationRepository(
        sessionmaker(engine, expire_on_commit=False)
    )
    command = build_user_transition_command(
        "tenant-one",
        "admin-1",
        {
            "command_id": "sql-last-admin",
            "target_state": "SUSPENDED",
            "expected_subject_revision": 1,
            "expected_membership_revision": 1,
            "reason_code": "NOT_ALLOWED",
        },
    )
    with pytest.raises(OaTenantUserAdministrationError, match="last active"):
        repository.transition_user(
            command, context={**_context(), "actor_subject_id": "recovery-admin"}
        )

    broken = SqlAlchemyOaTenantUserAdministrationRepository(
        sessionmaker(
            create_engine(f"sqlite+pysqlite:///{tmp_path / 'missing-schema.db'}"),
            expire_on_commit=False,
        )
    )
    with pytest.raises(OaTenantUserAdministrationError, match="unavailable"):
        broken.actor_has_scope(
            tenant_id="tenant-one",
            subject_id="admin-1",
            scope=OA_TENANT_IDENTITY_ADMIN_SCOPE,
        )
    with pytest.raises(OaTenantUserAdministrationError, match="unavailable"):
        broken.resolve_user_identities(tenant_id="tenant-one", subject_ids=("admin-1",))
    with pytest.raises(OaTenantUserAdministrationError, match="unavailable"):
        broken.create_user(
            build_user_create_command("tenant-one", _create_payload()),
            context=_context(),
        )


def test_runtime_builder_and_json_helpers_cover_admitted_profiles() -> None:
    dependencies = _memory_service()[2:8]
    subjects, memberships, credentials, sessions, authorization, events = dependencies
    runtime = SimpleNamespace(mode="memory", api_session_factory=None)
    repository = build_tenant_user_administration_repository_for_runtime(
        runtime,
        subject_registry=subjects,
        membership_registry=memberships,
        credential_registry=credentials,
        session_registry=sessions,
        authorization_repository=authorization,
        auth_event_repository=events,
    )
    assert isinstance(repository, InMemoryOaTenantUserAdministrationRepository)
    for index in range(5):
        invalid = list(dependencies[:5])
        invalid[index] = object()
        with pytest.raises(TypeError, match="in-memory Tenant user administration"):
            build_tenant_user_administration_repository_for_runtime(
                runtime,
                subject_registry=invalid[0],
                membership_registry=invalid[1],
                credential_registry=invalid[2],
                session_registry=invalid[3],
                authorization_repository=invalid[4],
                auth_event_repository=events,
            )

    sql_repository = build_tenant_user_administration_repository_for_runtime(
        SimpleNamespace(
            mode=PERSISTENCE_MODE_POSTGRES,
            api_session_factory=SimpleNamespace(),
        ),
        subject_registry=object(),
        membership_registry=object(),
        credential_registry=object(),
        session_registry=object(),
        authorization_repository=object(),
        auth_event_repository=events,
    )
    assert isinstance(sql_repository, SqlAlchemyOaTenantUserAdministrationRepository)
    assert _json_value(None, {"safe": True}) == {"safe": True}
    assert _json_value(b'{"value": 1}', {}) == {"value": 1}
    assert _json_value(["value"], []) == ["value"]
    assert _json_value(1, {"fallback": True}) == {"fallback": True}


def test_openapi_admits_user_admin_and_logout_contracts() -> None:
    openapi = (ROOT / "contracts/openapi/nex-oa.openapi.yaml").read_text(
        encoding="utf-8"
    )
    assert "version: 0.0.0-w80-ca00m4" in openapi
    assert "/internal/v1/admin/tenants/{tenant_id}/users:" in openapi
    assert "/internal/v1/admin/tenants/{tenant_id}/access-events:" in openapi
    assert "/internal/v1/auth/user-sessions/{session_id}/logout:" in openapi
    assert "SESSION_REVOKED_ADMIN" in openapi
