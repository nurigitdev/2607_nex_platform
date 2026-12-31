"""Narrow opt-in payroll profile and real Role/Group command semantics."""

import pytest
from fastapi.testclient import TestClient
from nex_oa.human_authority_profiles import (
    OA_HUMAN_AUTHORITY_PROFILES,
    resolve_human_authority_profile,
)
from nex_oa.tenant_authorization_administration import (
    OaTenantAuthorizationAdministrationError,
)
from nex_oa.tenant_user_administration import register_tenant_user_administration_routes
from nex_runtime import SERVICE_SPECS, build_service_app, issue_mock_service_token
from nex_runtime.hr_authority_contracts import HR_PAYROLL_ATTENDANCE_SCOPE
from test_oa_mybee_w80_ca00m3_tenant_user_administration import (
    _create_payload,
    _memory_service,
)
from test_oa_mybee_w80_ca00m4_tenant_authorization_administration import (
    _context,
    _stack,
)


def test_profile_is_opt_in_payroll_only_and_not_inherited_by_any_other_profile():
    ordinary = resolve_human_authority_profile("ORDINARY_USER")
    payroll = resolve_human_authority_profile("PAYROLL_ATTENDANCE_CONSUMER")
    assert set(payroll.scopes) - set(ordinary.scopes) == {HR_PAYROLL_ATTENDANCE_SCOPE}
    assert set(payroll.roles) - set(ordinary.roles) == {"payroll_attendance_consumer"}
    for code, profile in OA_HUMAN_AUTHORITY_PROFILES.items():
        if code != payroll.code:
            assert HR_PAYROLL_ATTENDANCE_SCOPE not in profile.scopes


def test_existing_user_creation_route_accepts_the_explicit_profile_without_backfill():
    service, _, _, memberships, *_ = _memory_service()
    app = build_service_app(SERVICE_SPECS["nex-oa"], include_oa_mock_auth_routes=False)
    register_tenant_user_administration_routes(app, service=service)
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-oa",
        scopes=("service:call", "tenant:identity:admin"),
    ).access_token
    response = TestClient(app).post(
        "/internal/v1/admin/tenants/tenant-one/users",
        headers={
            "Authorization": "Bearer " + token,
            "X-NeX-Actor-Tenant-Id": "tenant-one",
            "X-NeX-Actor-Subject-Id": "admin-1",
        },
        json={**_create_payload(), "authority_profile": "PAYROLL_ATTENDANCE_CONSUMER"},
    )
    assert response.status_code == 200, response.text
    member = memberships.get_membership(tenant_id="tenant-one", subject_id="user-1")[
        "membership"
    ]
    assert HR_PAYROLL_ATTENDANCE_SCOPE in member["scopes"]
    assert "hr:attendance-period:close" not in member["scopes"]
    assert (
        HR_PAYROLL_ATTENDANCE_SCOPE
        not in memberships.get_membership(tenant_id="tenant-one", subject_id="admin-1")[
            "membership"
        ]["scopes"]
    )


def test_current_authority_changes_only_after_explicit_role_group_assignment():
    service, repository, memberships = _stack()
    membership = memberships.get_membership(tenant_id="tenant-one", subject_id="user-1")
    action = HR_PAYROLL_ATTENDANCE_SCOPE
    role = {"command_id": "payroll-role", "scopes": [action], "expected_revision": 0}
    first = service.upsert_role(
        tenant_id="tenant-one", role_id="payroll-read", payload=role, context=_context()
    )
    assert (
        service.upsert_role(
            tenant_id="tenant-one",
            role_id="payroll-read",
            payload=role,
            context=_context(),
        )
        == first
    )

    def effective(subject="user-1"):
        return service.effective_authorization(
            tenant_id="tenant-one", subject_id=subject, context=_context()
        )["authorization"]

    assert (
        action not in effective()["scopes"]
        and action not in effective("admin-1")["scopes"]
    )
    service.upsert_group(
        tenant_id="tenant-one",
        group_id="payroll",
        payload={"command_id": "payroll-group", "expected_revision": 0},
        context=_context(),
    )
    member = service.upsert_group_member(
        tenant_id="tenant-one",
        group_id="payroll",
        subject_id="user-1",
        payload={"command_id": "payroll-member", "expected_revision": 0},
        context=_context(),
    )
    service.upsert_group_role(
        tenant_id="tenant-one",
        group_id="payroll",
        role_id="payroll-read",
        payload={"command_id": "payroll-link", "expected_revision": 0},
        context=_context(),
    )
    granted = effective()
    assert action in granted["scopes"] and action not in effective("admin-1")["scopes"]
    assert membership == memberships.get_membership(
        tenant_id="tenant-one", subject_id="user-1"
    )
    service.upsert_group_member(
        tenant_id="tenant-one",
        group_id="payroll",
        subject_id="user-1",
        payload={
            "command_id": "payroll-revoke",
            "expected_revision": member["record"]["revision"],
            "status": "DISABLED",
        },
        context=_context(),
    )
    revoked = effective()
    assert (
        action not in revoked["scopes"]
        and revoked["revision_hash"] != granted["revision_hash"]
    )
    assert len(repository.events) == 5


@pytest.mark.parametrize("case", ["cross_tenant", "ordinary", "wildcard", "write"])
def test_payroll_delegation_never_grants_other_actions_or_other_tenants(case):
    service, repository, _ = _stack()
    context = _context(subject_id="user-1") if case == "ordinary" else _context()
    with pytest.raises(OaTenantAuthorizationAdministrationError) as error:
        service.upsert_role(
            tenant_id="tenant-two" if case == "cross_tenant" else "tenant-one",
            role_id="payroll",
            payload={
                "command_id": "denied",
                "expected_revision": 0,
                "scopes": [
                    HR_PAYROLL_ATTENDANCE_SCOPE,
                    *(
                        ["hr:payroll-attendance:*"]
                        if case == "wildcard"
                        else ["hr:attendance-period:close"]
                        if case == "write"
                        else []
                    ),
                ],
            },
            context=context,
        )
    assert error.value.status_code == 403 and not repository.events
