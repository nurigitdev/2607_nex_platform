from __future__ import annotations

from dataclasses import dataclass

from nex_runtime.hr_authority_contracts import HR_PAYROLL_ATTENDANCE_SCOPE

from nex_oa.administrative_authority_contract import ADMINISTRATIVE_SCOPES
from nex_oa.memberships import DEFAULT_MEMBERSHIP_ROLES, DEFAULT_MEMBERSHIP_SCOPES

OA_AUTHORITY_PROFILE_ORDINARY_USER = "ORDINARY_USER"
OA_AUTHORITY_PROFILE_TENANT_OPERATOR = "TENANT_OPERATOR"
OA_AUTHORITY_PROFILE_BUSINESS_APPROVER = "BUSINESS_APPROVER"
OA_AUTHORITY_PROFILE_ACCOUNTING_APPROVER = "ACCOUNTING_APPROVER"
OA_AUTHORITY_PROFILE_TENANT_ADMIN = "TENANT_ADMIN"
OA_AUTHORITY_PROFILE_ATTENDANCE_EMPLOYEE = "ATTENDANCE_EMPLOYEE"
OA_AUTHORITY_PROFILE_ATTENDANCE_MANAGER = "ATTENDANCE_MANAGER"
OA_AUTHORITY_PROFILE_ATTENDANCE_OPERATOR = "ATTENDANCE_OPERATOR"
OA_AUTHORITY_PROFILE_ATTENDANCE_ADMINISTRATOR = "ATTENDANCE_ADMINISTRATOR"
OA_AUTHORITY_PROFILE_HR_DOCUMENT_REQUESTER = "HR_DOCUMENT_REQUESTER"
OA_AUTHORITY_PROFILE_HR_CONSENT_APPROVER = "HR_CONSENT_APPROVER"
OA_AUTHORITY_PROFILE_PAYROLL_ATTENDANCE_CONSUMER = "PAYROLL_ATTENDANCE_CONSUMER"
OA_HR_PRODUCT_DELEGABLE_SCOPES = frozenset({
    "hr:document:submit", "hr:attendance:self:read", "hr:leave:cancel",
    "hr:leave-cancellation:retry", "approval:read", "approval:decide", "approval:consent",
    HR_PAYROLL_ATTENDANCE_SCOPE,
})
OA_ORGANIZATION_LEADER_READ_SCOPES = (
    "tenant:organization:read",
    "business:proposal:read",
    "finance:voucher:read",
)


@dataclass(frozen=True)
class OaHumanAuthorityProfile:
    code: str
    roles: tuple[str, ...]
    scopes: tuple[str, ...]


def _merged(*values: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(item for group in values for item in group))


_TENANT_SCOPES = tuple(
    item.scope for item in ADMINISTRATIVE_SCOPES if item.domain == "TENANT"
)
_TENANT_OPERATOR_SCOPES = tuple(
    item.scope
    for item in ADMINISTRATIVE_SCOPES
    if item.domain == "TENANT" and item.authority_kind == "OBSERVE"
)

OA_HUMAN_AUTHORITY_PROFILES = {
    OA_AUTHORITY_PROFILE_PAYROLL_ATTENDANCE_CONSUMER: OaHumanAuthorityProfile(
        OA_AUTHORITY_PROFILE_PAYROLL_ATTENDANCE_CONSUMER,
        _merged(DEFAULT_MEMBERSHIP_ROLES, ("payroll_attendance_consumer",)),
        _merged(DEFAULT_MEMBERSHIP_SCOPES, (HR_PAYROLL_ATTENDANCE_SCOPE,)),
    ),
    OA_AUTHORITY_PROFILE_HR_DOCUMENT_REQUESTER: OaHumanAuthorityProfile(
        OA_AUTHORITY_PROFILE_HR_DOCUMENT_REQUESTER, DEFAULT_MEMBERSHIP_ROLES,
        _merged(DEFAULT_MEMBERSHIP_SCOPES, ("hr:attendance:self:read", "hr:document:submit")),
    ),
    OA_AUTHORITY_PROFILE_HR_CONSENT_APPROVER: OaHumanAuthorityProfile(
        OA_AUTHORITY_PROFILE_HR_CONSENT_APPROVER,
        _merged(DEFAULT_MEMBERSHIP_ROLES, ("hr_approver",)),
        _merged(DEFAULT_MEMBERSHIP_SCOPES, ("approval:read", "approval:decide", "approval:consent")),
    ),
    "LEAVE_CANCELLATION_EMPLOYEE": OaHumanAuthorityProfile(
        "LEAVE_CANCELLATION_EMPLOYEE", DEFAULT_MEMBERSHIP_ROLES,
        _merged(DEFAULT_MEMBERSHIP_SCOPES, ("hr:attendance:self:read", "hr:leave:cancel")),
    ),
    "LEAVE_CANCELLATION_OPERATOR": OaHumanAuthorityProfile(
        "LEAVE_CANCELLATION_OPERATOR", _merged(DEFAULT_MEMBERSHIP_ROLES, ("attendance_operator",)),
        _merged(DEFAULT_MEMBERSHIP_SCOPES, ("hr:leave-cancellation:retry",)),
    ),
    "ORGANIZATION_HISTORY_CUSTODIAN": OaHumanAuthorityProfile(
        "ORGANIZATION_HISTORY_CUSTODIAN",
        _merged(DEFAULT_MEMBERSHIP_ROLES, ("organization_history_custodian",)),
        _merged(DEFAULT_MEMBERSHIP_SCOPES, (
            "tenant:organization-history:manage", "tenant:organization-history:submit",
            "tenant:organization-history:read",
        )),
    ),
    "ORGANIZATION_HISTORY_REVIEWER": OaHumanAuthorityProfile(
        "ORGANIZATION_HISTORY_REVIEWER",
        _merged(DEFAULT_MEMBERSHIP_ROLES, ("business_approver", "organization_history_reviewer")),
        _merged(DEFAULT_MEMBERSHIP_SCOPES, (
            "approval:read", "approval:decide", "approval:consent",
            "tenant:organization-history:admit", "tenant:organization-history:read",
        )),
    ),
    OA_AUTHORITY_PROFILE_ATTENDANCE_ADMINISTRATOR: OaHumanAuthorityProfile(
        OA_AUTHORITY_PROFILE_ATTENDANCE_ADMINISTRATOR,
        _merged(DEFAULT_MEMBERSHIP_ROLES, ("attendance_administrator",)),
        _merged(DEFAULT_MEMBERSHIP_SCOPES, (
            "hr:attendance:self:read", "hr:attendance:review",
            "hr:attendance-period:preview", "hr:attendance-period:close",
            "hr:attendance-period:reopen", "hr:work-calendar:write",
            "hr:work-schedule:write", "hr:attendance-source:write",
            "hr:attendance-event:ingest", "hr:document-catalog:manage",
            "hr:attendance-day:reconcile", "hr:leave-entitlement:issue",
            "hr:leave-entitlement:adjust",
        )),
    ),
    OA_AUTHORITY_PROFILE_ATTENDANCE_EMPLOYEE: OaHumanAuthorityProfile(
        OA_AUTHORITY_PROFILE_ATTENDANCE_EMPLOYEE,
        DEFAULT_MEMBERSHIP_ROLES,
        _merged(DEFAULT_MEMBERSHIP_SCOPES, ("hr:attendance:self:read",)),
    ),
    OA_AUTHORITY_PROFILE_ATTENDANCE_MANAGER: OaHumanAuthorityProfile(
        OA_AUTHORITY_PROFILE_ATTENDANCE_MANAGER,
        _merged(DEFAULT_MEMBERSHIP_ROLES, ("attendance_manager",)),
        _merged(
            DEFAULT_MEMBERSHIP_SCOPES,
            (
                "hr:attendance:self:read",
                "hr:attendance:team:read",
            ),
        ),
    ),
    OA_AUTHORITY_PROFILE_ATTENDANCE_OPERATOR: OaHumanAuthorityProfile(
        OA_AUTHORITY_PROFILE_ATTENDANCE_OPERATOR,
        _merged(DEFAULT_MEMBERSHIP_ROLES, ("attendance_operator",)),
        _merged(
            DEFAULT_MEMBERSHIP_SCOPES,
            (
                "hr:attendance:self:read",
                "hr:attendance:review",
                "hr:attendance-period:preview",
                "hr:attendance-period:close",
                "hr:attendance-period:reopen",
            ),
        ),
    ),
    OA_AUTHORITY_PROFILE_ORDINARY_USER: OaHumanAuthorityProfile(
        OA_AUTHORITY_PROFILE_ORDINARY_USER,
        DEFAULT_MEMBERSHIP_ROLES,
        DEFAULT_MEMBERSHIP_SCOPES,
    ),
    OA_AUTHORITY_PROFILE_TENANT_OPERATOR: OaHumanAuthorityProfile(
        OA_AUTHORITY_PROFILE_TENANT_OPERATOR,
        _merged(DEFAULT_MEMBERSHIP_ROLES, ("tenant_operator",)),
        _merged(DEFAULT_MEMBERSHIP_SCOPES, _TENANT_OPERATOR_SCOPES),
    ),
    OA_AUTHORITY_PROFILE_BUSINESS_APPROVER: OaHumanAuthorityProfile(
        OA_AUTHORITY_PROFILE_BUSINESS_APPROVER,
        _merged(DEFAULT_MEMBERSHIP_ROLES, ("business_approver",)),
        _merged(
            DEFAULT_MEMBERSHIP_SCOPES,
            ("approval:read", "approval:decide"),
            OA_ORGANIZATION_LEADER_READ_SCOPES,
        ),
    ),
    OA_AUTHORITY_PROFILE_ACCOUNTING_APPROVER: OaHumanAuthorityProfile(
        OA_AUTHORITY_PROFILE_ACCOUNTING_APPROVER,
        _merged(DEFAULT_MEMBERSHIP_ROLES, ("finance_approver",)),
        _merged(
            DEFAULT_MEMBERSHIP_SCOPES,
            (
                "approval:read",
                "approval:decide",
                "finance:budget:approve",
                "finance:budget:control",
                "finance:journal:approve",
                "finance:cost-allocation-plan:approve",
                "finance:allocation:execute",
            ),
        ),
    ),
    OA_AUTHORITY_PROFILE_TENANT_ADMIN: OaHumanAuthorityProfile(
        OA_AUTHORITY_PROFILE_TENANT_ADMIN,
        ("tenant_admin",),
        _merged(DEFAULT_MEMBERSHIP_SCOPES, _TENANT_SCOPES),
    ),
}


def resolve_human_authority_profile(value: object) -> OaHumanAuthorityProfile:
    code = str(value or OA_AUTHORITY_PROFILE_ORDINARY_USER).strip().upper()
    try:
        return OA_HUMAN_AUTHORITY_PROFILES[code]
    except KeyError as exc:
        raise ValueError(f"unsupported OA human authority profile: {code}") from exc
