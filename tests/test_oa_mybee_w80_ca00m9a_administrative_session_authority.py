from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from nex_ae_api.auth_sessions import normalize_credential_login_request
from nex_oa.authorization_repository import InMemoryOaAuthorizationRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.human_authority_profiles import (
    OA_AUTHORITY_PROFILE_ACCOUNTING_APPROVER,
    OA_AUTHORITY_PROFILE_BUSINESS_APPROVER,
    OA_AUTHORITY_PROFILE_ORDINARY_USER,
    OA_AUTHORITY_PROFILE_TENANT_ADMIN,
    resolve_human_authority_profile,
)
from nex_oa.memberships import InMemoryOaTenantMembershipRegistry
from nex_oa.sessions import InMemoryOaSessionRegistry
from nex_oa.subjects import InMemoryOaSubjectRegistry
from nex_oa.tenant_administration import (
    InMemoryOaTenantAdministrationRepository,
    build_platform_admin_command,
)
from nex_runtime.canonical_platform_trust import CANONICAL_PLATFORM_TRUST_GRANTS

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class _PlatformGrants:
    grants: tuple[dict[str, object], ...]

    def list_active_platform_grants(
        self, *, subject_tenant_id: str, subject_id: str
    ) -> tuple[dict[str, object], ...]:
        return self.grants


def test_scope_omitted_login_defers_effective_authority_to_oa() -> None:
    request = normalize_credential_login_request(
        {
            "tenant_id": "VO00",
            "employee_id": "EMP-1001",
            "password": "private",
        }
    )

    assert "requested_scopes" not in request
    assert "scopes" not in request
    explicit = normalize_credential_login_request(
        {
            "tenant_id": "VO00",
            "employee_id": "EMP-1001",
            "password": "private",
            "requested_scopes": ["workspace:use"],
        }
    )
    assert explicit["requested_scopes"] == ("workspace:use",)


def test_platform_grants_join_tenant_authority_in_effective_session_projection() -> (
    None
):
    repository = InMemoryOaAuthorizationRepository()
    resolver = OaEffectiveAuthorizationResolver(
        repository,
        platform_grant_source=_PlatformGrants(
            (
                {
                    "subject_tenant_id": "VO00",
                    "subject_id": "platform-admin",
                    "scope": "platform.operations:control",
                    "status": "ACTIVE",
                    "revision": 7,
                },
            )
        ),
    )

    projected = resolver.resolve(
        {
            "tenant_id": "VO00",
            "subject_id": "platform-admin",
            "status": "ACTIVE",
            "revision": 2,
            "roles": ["employee"],
            "scopes": ["workspace:use", "tenant.identity:read"],
        }
    )

    assert projected["roles"] == ("employee", "platform_admin")
    assert projected["scopes"] == (
        "platform:operations:control",
        "tenant:identity:read",
        "workspace:use",
    )
    assert projected["source_counts"]["platform_grant_count"] == 1


def test_human_profiles_are_bounded_and_separate_business_from_accounting_sod() -> None:
    ordinary = resolve_human_authority_profile(OA_AUTHORITY_PROFILE_ORDINARY_USER)
    business = resolve_human_authority_profile(OA_AUTHORITY_PROFILE_BUSINESS_APPROVER)
    accounting = resolve_human_authority_profile(
        OA_AUTHORITY_PROFILE_ACCOUNTING_APPROVER
    )
    tenant_admin = resolve_human_authority_profile(OA_AUTHORITY_PROFILE_TENANT_ADMIN)

    assert "approval:decide" not in ordinary.scopes
    assert "approval:decide" in business.scopes
    assert {
        "tenant:organization:read",
        "business:proposal:read",
        "finance:voucher:read",
    }.issubset(business.scopes)
    assert "finance:journal:approve" not in business.scopes
    assert "finance:journal:approve" in accounting.scopes
    assert "finance:budget:approve" not in business.scopes
    assert {"finance:budget:approve", "finance:budget:control"}.issubset(
        accounting.scopes
    )
    assert "tenant:identity:admin" in tenant_admin.scopes
    assert "platform:tenant:admin" not in tenant_admin.scopes


def test_platform_grant_revokes_existing_in_memory_session() -> None:
    subjects = InMemoryOaSubjectRegistry()
    memberships = InMemoryOaTenantMembershipRegistry(subject_registry=subjects)
    authorization = InMemoryOaAuthorizationRepository()
    subjects.ensure_subject(
        {
            "tenant_id": "VO00",
            "tenant_display_name": "VO00",
            "subject_id": "platform-admin",
            "display_name": "Platform Admin",
        }
    )
    memberships.ensure_membership(
        {
            "tenant_id": "VO00",
            "subject_id": "platform-admin",
            "roles": ["employee"],
            "scopes": ["workspace:use"],
        }
    )
    sessions = InMemoryOaSessionRegistry(memberships)
    issued = sessions.issue_session(
        {"tenant_id": "VO00", "subject_id": "platform-admin"}
    )["session"]
    repository = InMemoryOaTenantAdministrationRepository(
        subject_registry=subjects,
        membership_registry=memberships,
        authorization_repository=authorization,
        session_registry=sessions,
    )

    result = repository.grant_platform_admin(
        build_platform_admin_command(
            {
                "command_id": "grant-platform-admin",
                "subject_tenant_id": "VO00",
                "subject_id": "platform-admin",
            }
        ),
        context={
            "actor_service_id": "installation-bootstrap",
            "request_id": "request-1",
            "trace_id": "trace-1",
        },
    )

    assert result["revoked_session_count"] == 1
    assert sessions.sessions[issued["session_id"]]["status"] == "REVOKED"


def test_canonical_service_trust_and_openapi_emit_only_colon_admin_scopes() -> None:
    ae_to_oa = next(
        grant
        for grant in CANONICAL_PLATFORM_TRUST_GRANTS
        if grant.environment_name == "NEX_AE_TO_OA_SERVICE_TOKEN"
    )
    assert "platform:tenant:admin" in ae_to_oa.scopes
    assert "tenant:identity:admin" in ae_to_oa.scopes
    assert not any("." in scope.partition(":")[0] for scope in ae_to_oa.scopes)

    openapi = (ROOT / "contracts/openapi/nex-oa.openapi.yaml").read_text(
        encoding="utf-8"
    )
    assert '"platform:tenant:admin"' in openapi
    assert '"tenant:authorization:admin"' in openapi
    assert "platform.tenant:admin" not in openapi
    assert "tenant.authorization:admin" not in openapi
