"""Bounded opt-in human HR duties and existing Tenant Role/Group commands."""

import pytest
from nex_oa.authorization import OaAuthorizationError
from nex_oa.authorization_repository import InMemoryOaAuthorizationRepository
from nex_oa.human_authority_profiles import (
    OA_HR_PRODUCT_DELEGABLE_SCOPES,
    OA_HUMAN_AUTHORITY_PROFILES,
    resolve_human_authority_profile,
)
from nex_oa.tenant_authorization_administration import (
    OaTenantAuthorizationAdministrationError,
)
from test_oa_mybee_w80_ca00m4_tenant_authorization_administration import (
    _context,
    _stack,
)


@pytest.mark.parametrize(
    "profile,role,actions",
    [
        (
            "HR_DOCUMENT_REQUESTER",
            "employee",
            {"hr:attendance:self:read", "hr:document:submit"},
        ),
        (
            "HR_CONSENT_APPROVER",
            "hr_approver",
            {"approval:read", "approval:decide", "approval:consent"},
        ),
    ],
)
def test_profiles_are_opt_in_separate_and_not_admin_or_finance(profile, role, actions):
    ordinary = resolve_human_authority_profile("ORDINARY_USER")
    value = resolve_human_authority_profile(profile)
    assert role in value.roles
    assert set(value.scopes) - set(ordinary.scopes) == actions
    assert not {"tenant_admin", "platform_admin", "finance_approver"}.intersection(
        value.roles
    )
    assert not {
        "hr:leave:cancel",
        "hr:leave-cancellation:retry",
        "hr:document-catalog:manage",
        "hr:leave-entitlement:issue",
    }.intersection(value.scopes)
    for name, previous in OA_HUMAN_AUTHORITY_PROFILES.items():
        if name not in {"HR_DOCUMENT_REQUESTER", "HR_CONSENT_APPROVER"}:
            assert "hr:document:submit" not in previous.scopes
            assert "hr_approver" not in previous.roles


@pytest.mark.parametrize("scope", sorted(OA_HR_PRODUCT_DELEGABLE_SCOPES))
def test_explicit_hr_actions_use_existing_role_commands_without_backfill(scope):
    service, repository, memberships = _stack()
    before = memberships.get_membership(tenant_id="tenant-one", subject_id="user-1")
    command = {
        "command_id": "explicit-hr-role",
        "scopes": [scope],
        "expected_revision": 0,
    }
    created = service.upsert_role(
        tenant_id="tenant-one",
        role_id="explicit-hr",
        payload=command,
        context=_context(),
    )
    assert (
        service.upsert_role(
            tenant_id="tenant-one",
            role_id="explicit-hr",
            payload=command,
            context=_context(),
        )
        == created
    )
    assert created["record"]["scopes"] == [scope] and len(repository.events) == 1
    assert (
        memberships.get_membership(tenant_id="tenant-one", subject_id="user-1")
        == before
    )
    assert (
        scope
        not in service.effective_authorization(
            tenant_id="tenant-one", subject_id="user-1", context=_context()
        )["authorization"]["scopes"]
    )


@pytest.mark.parametrize(
    "scope",
    [
        "hr:*",
        "hr:unreviewed:write",
        "hr:document-catalog:manage",
        "hr:leave-entitlement:issue",
        "hr:leave-entitlement:adjust",
        "hr:work-schedule:write",
        "service:call",
        "platform:tenant:admin",
        "tenant:identity:admin",
    ],
)
def test_mixed_hr_grant_never_opens_a_prefix_or_mutates_on_denial(scope):
    service, repository, _ = _stack()
    with pytest.raises(OaTenantAuthorizationAdministrationError) as error:
        service.upsert_role(
            tenant_id="tenant-one",
            role_id="hr-duty",
            payload={
                "command_id": "denied",
                "scopes": ["hr:document:submit", scope],
                "expected_revision": 0,
            },
            context=_context(),
        )
    assert (
        error.value.status_code == 403
        and not repository.events
        and not repository.roles
    )


def test_hr_delegation_is_explicitly_tenant_scoped():
    service, repository, _ = _stack()
    with pytest.raises(OaTenantAuthorizationAdministrationError) as error:
        service.upsert_role(
            tenant_id="tenant-two",
            role_id="hr-duty",
            payload={
                "command_id": "cross",
                "scopes": ["approval:consent"],
                "expected_revision": 0,
            },
            context=_context(),
        )
    assert error.value.status_code == 403 and not repository.events


def test_role_group_keys_preserve_tenant_subject_case_and_normalize_only_role_group():
    repository = InMemoryOaAuthorizationRepository()
    context = {"actor_ref": "oa.user:admin", "request_id": "case", "trace_id": "case"}
    for tenant in ("VO00", "vo00"):
        repository.upsert_role(
            {
                "tenant_id": tenant,
                "role_id": "HR_APPROVER",
                "scopes": ["approval:consent"],
            },
            context=context,
        )
        repository.upsert_group(
            {"tenant_id": tenant, "group_id": "HR_REVIEWERS"}, context=context
        )
        repository.upsert_group_role(
            {"tenant_id": tenant, "group_id": "HR_REVIEWERS", "role_id": "HR_APPROVER"},
            context=context,
        )
        for subject in ("Employee-A", "employee-a"):
            repository.upsert_group_member(
                {
                    "tenant_id": tenant,
                    "group_id": "HR_REVIEWERS",
                    "subject_id": subject,
                },
                context=context,
            )
    operations = (
        (
            repository.upsert_role,
            {"role_id": "HR_APPROVER", "scopes": ["approval:read"]},
        ),
        (repository.upsert_group, {"group_id": "HR_REVIEWERS", "display_name": "HR"}),
        (
            repository.upsert_group_role,
            {"group_id": "HR_REVIEWERS", "role_id": "HR_APPROVER"},
        ),
        (
            repository.upsert_group_member,
            {"group_id": "HR_REVIEWERS", "subject_id": "Employee-A"},
        ),
    )
    for index, (command, fields) in enumerate(operations):
        payload = {
            "tenant_id": "VO00",
            **fields,
            "status": "DISABLED",
            "expected_revision": 1,
        }
        replay_context = {
            **context,
            "command_id": f"case-{index}",
            "payload_hash": "sha256:" + str(index) * 64,
        }
        result = command(payload, context=replay_context)
        assert result["record"]["revision"] == 2
        assert command(payload, context=replay_context) == result
        before = len(repository.events)
        with pytest.raises(OaAuthorizationError) as stale:
            command(payload, context=context)
        assert stale.value.status_code == 409 and len(repository.events) == before
    upper = repository.administration_snapshot(tenant_id="VO00")
    lower = repository.administration_snapshot(tenant_id="vo00")
    assert upper["roles"][0]["status"] == "DISABLED"
    assert lower["roles"][0]["status"] == "ACTIVE"
    assert {row["subject_id"]: row["status"] for row in upper["group_members"]} == {
        "Employee-A": "DISABLED",
        "employee-a": "ACTIVE",
    }
    assert all(row["status"] == "ACTIVE" for row in lower["group_members"])
