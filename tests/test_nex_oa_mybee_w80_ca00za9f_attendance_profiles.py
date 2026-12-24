from pathlib import Path

import pytest
import yaml
from nex_oa.human_authority_profiles import (
    OA_HUMAN_AUTHORITY_PROFILES,
    resolve_human_authority_profile,
)
from nex_runtime.canonical_platform_trust import (
    CANONICAL_PLATFORM_TRUST_GRANTS,
    canonical_secret_bindings_for_owner,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "profile,expected",
    [
        ("ATTENDANCE_EMPLOYEE", {"hr:attendance:self:read"}),
        ("ATTENDANCE_MANAGER", {"hr:attendance:self:read", "hr:attendance:team:read"}),
        (
            "ATTENDANCE_OPERATOR",
            {
                "hr:attendance:self:read",
                "hr:attendance:review",
                "hr:attendance-period:preview",
                "hr:attendance-period:close",
                "hr:attendance-period:reopen",
            },
        ),
    ],
)
def test_attendance_roles_are_explicit_bounded_and_do_not_confer_writer_or_finance_approval(
    profile, expected
):
    value = resolve_human_authority_profile(profile)
    assert {scope for scope in value.scopes if scope.startswith("hr:")} == expected
    assert "finance:journal:approve" not in value.scopes
    assert "tenant_admin" not in value.roles and "finance_approver" not in value.roles
    ordinary = resolve_human_authority_profile("ORDINARY_USER")
    assert not any(scope.startswith("hr:") for scope in ordinary.scopes)


def test_user_create_contract_admits_exact_current_profiles():
    contract = yaml.safe_load(
        (ROOT / "contracts/openapi/nex-oa.openapi.yaml").read_text()
    )
    profiles = contract["components"]["schemas"]["TenantUserCreateRequest"][
        "properties"
    ]["authority_profile"]["enum"]
    assert set(profiles) == set(OA_HUMAN_AUTHORITY_PROFILES)


def test_canonical_effect_producer_is_eos_not_wc_and_no_extra_writer_is_granted():
    assert not any(
        g.owner == "nex-wc" and g.audience == "nex-hr"
        for g in CANONICAL_PLATFORM_TRUST_GRANTS
    )
    assert not any(
        b.target_environment_name == "NEX_WC_TO_HR_SERVICE_TOKEN"
        for b in canonical_secret_bindings_for_owner("nex-wc")
    )
    for grant in CANONICAL_PLATFORM_TRUST_GRANTS:
        if grant.audience == "nex-hr":
            assert not any(
                scope.startswith(
                    (
                        "hr:work-calendar:",
                        "hr:work-schedule:",
                        "hr:attendance-source:",
                        "hr:attendance-event:",
                    )
                )
                for scope in grant.scopes
            )
            if "hr:approval-effect:write" in grant.scopes:
                assert grant.owner == "nex-eos"
