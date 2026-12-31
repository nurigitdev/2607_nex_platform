"""Authenticated composition and bounded, fresh owner service-claim readiness."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI
from nex_runtime.canonical_platform_trust import CANONICAL_PLATFORM_TRUST_GRANTS
from nex_runtime.service_token_admission import ServiceTokenAdmissionRuntime

from .attendance_authority import AuthenticatedAttendanceCommands
from .attendance_review import AuthenticatedAttendanceReview
from .leave_entitlements import HrLeaveEntitlementService
from .owner_authority_client import HttpEosHrAuthorityClient
from .setup_authority import AuthenticatedHrSetupCommands
from .verified_approval_effects import VerifiedHrApprovalEffectService

INSTALLED_PROFILES = frozenset({"local_live", "staging_live", "production"})
REQUIRED_COMPONENTS = {
    "hr_owner_authority_client": HttpEosHrAuthorityClient,
    "hr_authenticated_attendance_commands": AuthenticatedAttendanceCommands,
    "hr_authenticated_attendance_review": AuthenticatedAttendanceReview,
    "hr_verified_approval_effect_service": VerifiedHrApprovalEffectService,
    "hr_leave_entitlement_service": HrLeaveEntitlementService,
    "hr_authenticated_setup_commands": AuthenticatedHrSetupCommands,
}


@dataclass(frozen=True)
class HrRuntimeReadiness:
    app: FastAPI = field(repr=False)
    environ: Mapping[str, str] = field(repr=False)
    requester: Callable = field(default=httpx.request, repr=False)

    def __call__(self):
        checks = {
            name: isinstance(getattr(self.app.state, name, None), expected)
            for name, expected in REQUIRED_COMPONENTS.items()
        }
        checks["owner_persistence"] = (
            getattr(self.app.state, "hr_persistence", None) is not None
        )
        checks["compatibility_disabled"] = (
            getattr(self.app.state, "hr_component_compatibility_enabled", None) is False
        )
        if self.environ.get("NEX_HR_PAYROLL_REQUIRED") == "1":
            from .payroll_attestation import SignedPayrollAttendanceService

            service = getattr(self.app.state, "hr_signed_payroll_service", None)
            checks["payroll_purpose_admission"] = isinstance(service, SignedPayrollAttendanceService) and service.ready()
        installed = (
            self.environ.get("NEX_PROFILE") in INSTALLED_PROFILES
            or self.environ.get("NEX_DEPLOYMENT_BOUNDARY") == "CANONICAL_PLATFORM"
        )
        if installed:
            runtime = getattr(self.app.state, "hr_service_token_admission", None)
            checks["signed_only"] = (
                isinstance(runtime, ServiceTokenAdmissionRuntime)
                and runtime.rollout_profile == "SIGNED_ONLY"
                and runtime.introspector is not None
            )
            for audience, url_name in (
                ("nex-oa", "NEX_OA_BASE_URL"),
                ("nex-eos", "NEX_EOS_BASE_URL"),
            ):
                grant = next(
                    item
                    for item in CANONICAL_PLATFORM_TRUST_GRANTS
                    if item.owner == "nex-hr" and item.audience == audience
                )
                checks[audience] = all(checks.values()) and self._owner_active(
                    self.environ.get(url_name, ""),
                    self.environ.get(grant.environment_name, ""),
                    audience,
                    grant.scopes,
                )
        ready = all(checks.values())
        return {
            "name": "hr_authenticated_owner_dependencies",
            "ok": ready,
            "installed_runtime": installed,
            "checks": checks,
            **(
                {}
                if ready
                else {"error_code": "HR_AUTHENTICATED_DEPENDENCIES_NOT_READY"}
            ),
        }

    def _owner_active(self, base_url, token, audience, scopes):
        try:
            if not isinstance(base_url, str):
                return False
            address = urlsplit(base_url)
            if (
                address.scheme != "https"
                or not address.hostname
                or address.username is not None
                or address.password is not None
                or address.query
                or address.fragment
                or address.path not in {"", "/"}
                or not isinstance(token, str)
                or not token.strip()
            ):
                return False
            response = self.requester(
                "POST",
                base_url.rstrip("/") + "/internal/v1/auth/service-claim/active",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Cache-Control": "no-store",
                },
                timeout=1.0,
                follow_redirects=False,
            )
            if response.status_code != 200:
                return False
            body = response.json()
            claims = body["claims"]
            return (
                body["service_id"] == audience
                and body["claim_status"] == "ACTIVE"
                and claims["service_id"] == "nex-hr"
                and claims["audience"] == audience
                and claims["token_kind"] == "SIGNED"
                and claims["introspection_status"] == "ACTIVE"
                and isinstance(claims["scopes"], list)
                and len(claims["scopes"]) == len(set(claims["scopes"]))
                and set(claims["scopes"]) == set(scopes)
            )
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return False
