from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from nex_oa.authorization import OaAuthorizationError
from nex_oa.authorization_repository import InMemoryOaAuthorizationRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.authorization_service import OaAuthorizationService
from nex_oa.memberships import InMemoryOaTenantMembershipRegistry
from nex_oa.tenant_authorization_administration import (
    OA_TENANT_AUTHORIZATION_ADMIN_SCOPE,
    OA_TENANT_AUTHORIZATION_READ_SCOPE,
    OaTenantAuthorizationAdministrationError,
    OaTenantAuthorizationAdministrationService,
    register_tenant_authorization_administration_routes,
)

ROOT = Path(__file__).resolve().parents[1]
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    SERVICE_SPECS,
    build_service_app,
    issue_mock_service_token,
)


def _context(tenant_id: str = "tenant-one", subject_id: str = "admin-1"):
    return {
        "actor_tenant_id": tenant_id,
        "actor_subject_id": subject_id,
        "actor_service_id": "nex-ae-api",
        "request_id": "request-m4",
        "trace_id": "trace-m4",
    }


def _stack():
    memberships = InMemoryOaTenantMembershipRegistry()
    memberships.ensure_membership(
        {
            "tenant_id": "tenant-one",
            "subject_id": "admin-1",
            "roles": ["tenant_admin"],
            "scopes": [
                OA_TENANT_AUTHORIZATION_ADMIN_SCOPE,
                OA_TENANT_AUTHORIZATION_READ_SCOPE,
            ],
        }
    )
    memberships.ensure_membership(
        {
            "tenant_id": "tenant-one",
            "subject_id": "user-1",
            "roles": ["employee"],
            "scopes": ["user:session"],
        }
    )
    repository = InMemoryOaAuthorizationRepository()
    authorization = OaAuthorizationService(
        repository,
        OaEffectiveAuthorizationResolver(repository),
        memberships,
    )
    service = OaTenantAuthorizationAdministrationService(
        authorization_service=authorization,
        authorization_repository=repository,
        membership_registry=memberships,
    )
    return service, repository, memberships


def _role_payload(command_id: str = "role-create"):
    return {
        "command_id": command_id,
        "display_name": "Finance Reader",
        "scopes": ["finance:document:read"],
        "expected_revision": 0,
    }


def test_role_group_assignment_preview_and_exact_replay() -> None:
    service, repository, _ = _stack()
    role = service.upsert_role(
        tenant_id="tenant-one",
        role_id="finance-reader",
        payload=_role_payload(),
        context=_context(),
    )
    assert (
        service.upsert_role(
            tenant_id="tenant-one",
            role_id="finance-reader",
            payload=_role_payload(),
            context=_context(),
        )
        == role
    )
    assert len(repository.events) == 1
    group = service.upsert_group(
        tenant_id="tenant-one",
        group_id="finance-team",
        payload={"command_id": "group-create", "expected_revision": 0},
        context=_context(),
    )
    member = service.upsert_group_member(
        tenant_id="tenant-one",
        group_id="finance-team",
        subject_id="user-1",
        payload={"command_id": "member-create", "expected_revision": 0},
        context=_context(),
    )
    assignment = service.upsert_group_role(
        tenant_id="tenant-one",
        group_id="finance-team",
        role_id="finance-reader",
        payload={"command_id": "role-assign", "expected_revision": 0},
        context=_context(),
    )
    assert group["record"]["group_id"] == "finance-team"
    assert member["record"]["subject_id"] == "user-1"
    assert assignment["record"]["role_id"] == "finance-reader"

    preview = service.effective_authorization(
        tenant_id="tenant-one", subject_id="user-1", context=_context()
    )
    assert "finance:document:read" in preview["authorization"]["scopes"]
    snapshot = service.snapshot(tenant_id="tenant-one", limit=50, context=_context())
    assert snapshot["counts"] == {
        "roles": 1,
        "groups": 1,
        "group_members": 1,
        "group_roles": 1,
    }
    events = service.events(tenant_id="tenant-one", limit=20, context=_context())
    assert events["count"] == 4
    assert events["events"][0]["actor_ref"] == "oa.user:tenant-one:admin-1"


def test_tenant_admin_can_delegate_project_manager_capabilities() -> None:
    service, _, _ = _stack()
    project_scopes = [
        "project:membership:manage",
        "project:project:admin",
        "project:work-assignment:manage",
        "project:work-code:approve",
    ]

    role = service.upsert_role(
        tenant_id="tenant-one",
        role_id="project-manager",
        payload={
            "command_id": "project-manager-role",
            "display_name": "Project Manager",
            "scopes": project_scopes,
            "expected_revision": 0,
        },
        context=_context(),
    )

    assert role["record"]["scopes"] == project_scopes


def test_command_conflict_reserved_authority_and_cross_tenant_fail_closed() -> None:
    service, _, _ = _stack()
    service.upsert_role(
        tenant_id="tenant-one",
        role_id="finance-reader",
        payload=_role_payload(),
        context=_context(),
    )
    with pytest.raises(OaAuthorizationError, match="different semantics"):
        service.upsert_role(
            tenant_id="tenant-one",
            role_id="finance-reader",
            payload={**_role_payload(), "display_name": "Changed"},
            context=_context(),
        )
    with pytest.raises(
        OaTenantAuthorizationAdministrationError,
        match="reserved Tenant Administrator role",
    ):
        service.upsert_role(
            tenant_id="tenant-one",
            role_id="tenant-admin",
            payload=_role_payload("reserved-role"),
            context=_context(),
        )
    with pytest.raises(
        OaTenantAuthorizationAdministrationError,
        match="reserved Tenant Administrator group",
    ):
        service.upsert_group(
            tenant_id="tenant-one",
            group_id="tenant-admins",
            payload={"command_id": "reserved-group", "expected_revision": 0},
            context=_context(),
        )
    with pytest.raises(OaTenantAuthorizationAdministrationError, match="reserved"):
        service.upsert_role(
            tenant_id="tenant-one",
            role_id="escalated",
            payload={
                "command_id": "escalated-role",
                "scopes": ["tenant.authorization:admin"],
                "expected_revision": 0,
            },
            context=_context(),
        )
    with pytest.raises(OaTenantAuthorizationAdministrationError, match="cross-Tenant"):
        service.snapshot(tenant_id="tenant-two", limit=50, context=_context())


def test_commands_and_scope_delegation_fail_closed() -> None:
    service, _, _ = _stack()
    service.upsert_role(
        tenant_id="tenant-one",
        role_id="finance-reader",
        payload=_role_payload(),
        context=_context(),
    )
    with pytest.raises(OaAuthorizationError, match="scopes must be an array"):
        service.upsert_role(
            tenant_id="tenant-one",
            role_id="finance-reader",
            payload={
                "command_id": "role-rename",
                "display_name": "Finance Viewer",
                "expected_revision": 1,
            },
            context=_context(),
        )

    for payload, message in (
        ({"expected_revision": 2}, "command_id"),
        (
            {
                "command_id": "invalid-scopes",
                "scopes": "finance:document:read",
                "expected_revision": 2,
            },
            "array of strings",
        ),
        (
            {
                "command_id": "non-delegable",
                "scopes": ["custom:private"],
                "expected_revision": 2,
            },
            "not delegable",
        ),
    ):
        with pytest.raises(OaTenantAuthorizationAdministrationError, match=message):
            service.upsert_role(
                tenant_id="tenant-one",
                role_id="finance-reader",
                payload=payload,
                context=_context(),
            )

    with pytest.raises(OaTenantAuthorizationAdministrationError) as invalid_tenant:
        service.snapshot(
            tenant_id="",
            limit=50,
            context=_context(tenant_id=""),
        )
    assert invalid_tenant.value.status_code == 400


def test_inactive_or_missing_member_and_actor_authority_fail_closed() -> None:
    service, _, memberships = _stack()
    service.upsert_group(
        tenant_id="tenant-one",
        group_id="finance-team",
        payload={"command_id": "group-create", "expected_revision": 0},
        context=_context(),
    )
    memberships.memberships[("tenant-one", "user-1")]["status"] = "DISABLED"
    with pytest.raises(OaTenantAuthorizationAdministrationError, match="active Tenant"):
        service.upsert_group_member(
            tenant_id="tenant-one",
            group_id="finance-team",
            subject_id="user-1",
            payload={"command_id": "inactive-member", "expected_revision": 0},
            context=_context(),
        )
    with pytest.raises(OaTenantAuthorizationAdministrationError, match="not found"):
        service.effective_authorization(
            tenant_id="tenant-one", subject_id="missing", context=_context()
        )
    with pytest.raises(OaTenantAuthorizationAdministrationError, match="active Tenant"):
        service.snapshot(
            tenant_id="tenant-one",
            limit=50,
            context={**_context(), "actor_subject_id": "user-1"},
        )


def test_signed_routes_bind_service_and_human_tenant_authority() -> None:
    service, _, _ = _stack()
    app = build_service_app(SERVICE_SPECS["nex-oa"], include_oa_mock_auth_routes=False)
    register_tenant_authorization_administration_routes(app, service=service)
    admin_token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-oa",
        scopes=(DEFAULT_SERVICE_SCOPE, OA_TENANT_AUTHORIZATION_ADMIN_SCOPE),
    ).access_token
    headers = {
        "Authorization": f"Bearer {admin_token}",
        "X-NeX-Actor-Tenant-Id": "tenant-one",
        "X-NeX-Actor-Subject-Id": "admin-1",
    }
    path = "/internal/v1/admin/tenants/tenant-one/authorization/roles/finance-reader"
    assert (
        TestClient(app).put(path, headers=headers, json=_role_payload()).status_code
        == 200
    )
    group_path = (
        "/internal/v1/admin/tenants/tenant-one/authorization/groups/finance-team"
    )
    assert (
        TestClient(app)
        .put(
            group_path,
            headers=headers,
            json={"command_id": "group-create", "expected_revision": 0},
        )
        .status_code
        == 200
    )
    assert (
        TestClient(app)
        .put(
            f"{group_path}/members/user-1",
            headers=headers,
            json={"command_id": "member-create", "expected_revision": 0},
        )
        .status_code
        == 200
    )
    assert (
        TestClient(app)
        .put(
            f"{group_path}/roles/finance-reader",
            headers=headers,
            json={"command_id": "role-assign", "expected_revision": 0},
        )
        .status_code
        == 200
    )
    assert TestClient(app).put(path, json=_role_payload()).status_code == 401

    read_token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-oa",
        scopes=(DEFAULT_SERVICE_SCOPE, OA_TENANT_AUTHORIZATION_READ_SCOPE),
    ).access_token
    snapshot = TestClient(app).get(
        "/internal/v1/admin/tenants/tenant-one/authorization",
        headers={**headers, "Authorization": f"Bearer {read_token}"},
    )
    assert snapshot.status_code == 200
    assert snapshot.json()["counts"]["roles"] == 1
    preview = TestClient(app).get(
        "/internal/v1/admin/tenants/tenant-one/authorization/subjects/user-1/"
        "effective-authorization",
        headers={**headers, "Authorization": f"Bearer {read_token}"},
    )
    assert preview.status_code == 200
    assert "finance:document:read" in preview.json()["authorization"]["scopes"]
    events = TestClient(app).get(
        "/internal/v1/admin/tenants/tenant-one/authorization/events",
        headers={**headers, "Authorization": f"Bearer {read_token}"},
    )
    assert events.status_code == 200
    assert events.json()["count"] == 4
    denied = TestClient(app).get(
        "/internal/v1/admin/tenants/tenant-two/authorization",
        headers={**headers, "Authorization": f"Bearer {read_token}"},
    )
    assert denied.status_code == 403


def test_openapi_admits_tenant_authorization_administration_facade() -> None:
    openapi = (ROOT / "contracts/openapi/nex-oa.openapi.yaml").read_text(
        encoding="utf-8"
    )
    assert "version: 0.0.0-w80-ca00m4" in openapi
    assert "/internal/v1/admin/tenants/{tenant_id}/authorization:" in openapi
    assert (
        "/internal/v1/admin/tenants/{tenant_id}/authorization/roles/{role_id}:"
        in openapi
    )
    assert '"tenant:authorization:admin"' in openapi
    assert '"tenant:authorization:read"' in openapi
    assert "tenant.authorization:admin" not in openapi
    assert "TenantAuthorizationAdministrationSnapshot" in openapi
