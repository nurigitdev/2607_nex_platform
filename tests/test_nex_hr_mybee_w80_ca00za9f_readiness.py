"""Unit dependency receipts are not installed/signed Compose acceptance."""

from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from nex_hr.attendance_authority import AuthenticatedAttendanceCommands
from nex_hr.attendance_review import AuthenticatedAttendanceReview
from nex_hr.leave_entitlements import HrLeaveEntitlementService
from nex_hr.owner_authority_client import HttpEosHrAuthorityClient
from nex_hr.readiness import REQUIRED_COMPONENTS, HrRuntimeReadiness
from nex_hr.verified_approval_effects import VerifiedHrApprovalEffectService
from nex_hr.setup_authority import AuthenticatedHrSetupCommands
from nex_runtime.canonical_platform_trust import CANONICAL_PLATFORM_TRUST_GRANTS
from nex_runtime.service_token_admission import build_service_token_admission_runtime


def runtime():
    env = {
        "NEX_PROFILE": "staging_live",
        "NEX_DEPLOYMENT_BOUNDARY": "CANONICAL_PLATFORM",
        "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "SIGNED_ONLY",
        "NEX_OA_BASE_URL": "https://oa.example.test",
        "NEX_EOS_BASE_URL": "https://eos.example.test",
        "NEX_HR_TO_OA_SERVICE_TOKEN": "unit-oa-token",
        "NEX_HR_TO_EOS_SERVICE_TOKEN": "unit-eos-token",
        "NEX_OA_INTROSPECTION_SERVICE_TOKEN": "unit-introspection-token",
    }
    app = FastAPI()
    client = HttpEosHrAuthorityClient(
        env["NEX_EOS_BASE_URL"], env["NEX_HR_TO_EOS_SERVICE_TOKEN"]
    )
    app.state.hr_persistence = SimpleNamespace()
    app.state.hr_owner_authority_client = client
    app.state.hr_component_compatibility_enabled = False
    app.state.hr_authenticated_attendance_commands = AuthenticatedAttendanceCommands(
        client, None, None
    )
    app.state.hr_authenticated_attendance_review = AuthenticatedAttendanceReview(
        client, None
    )
    app.state.hr_verified_approval_effect_service = VerifiedHrApprovalEffectService(
        client, None, None
    )
    app.state.hr_leave_entitlement_service = HrLeaveEntitlementService(None, None)
    app.state.hr_authenticated_setup_commands = AuthenticatedHrSetupCommands(client, None, None)
    app.state.hr_service_token_admission = build_service_token_admission_runtime(
        expected_audience="nex-hr", environ=env
    )
    calls = []

    def request(method, url, **kwargs):
        audience = "nex-oa" if "oa.example" in url else "nex-eos"
        grant = next(
            g
            for g in CANONICAL_PLATFORM_TRUST_GRANTS
            if g.owner == "nex-hr" and g.audience == audience
        )
        calls.append((method, url, kwargs))
        return httpx.Response(
            200,
            json={
                "service_id": audience,
                "claim_status": "ACTIVE",
                "claims": {
                    "service_id": "nex-hr",
                    "audience": audience,
                    "token_kind": "SIGNED",
                    "introspection_status": "ACTIVE",
                    "scopes": list(grant.scopes),
                },
            },
        )

    return app, env, calls, request


@pytest.mark.parametrize(
    "profile", ["test", "production", "staging_live", "local_live"]
)
def test_installed_profile_requires_bounded_fresh_own_claims(profile):
    app, env, calls, request = runtime()
    env["NEX_PROFILE"] = profile
    result = HrRuntimeReadiness(app, env, request)()
    assert result["ok"] and result["installed_runtime"]
    assert len(calls) == 2
    for method, url, kwargs in calls:
        assert method == "POST" and url.endswith(
            "/internal/v1/auth/service-claim/active"
        )
        assert kwargs["timeout"] == 1.0 and kwargs["follow_redirects"] is False
    assert "unit-" not in str(result) and "https://" not in str(result)


def test_component_test_is_not_mislabelled_installed():
    app, env, calls, request = runtime()
    env["NEX_PROFILE"] = "test"
    env.pop("NEX_DEPLOYMENT_BOUNDARY")
    env["NEX_SERVICE_TOKEN_ROLLOUT_PROFILE"] = "TEST_MOCK"
    app.state.hr_service_token_admission = build_service_token_admission_runtime(
        expected_audience="nex-hr", environ=env
    )
    assert HrRuntimeReadiness(app, env, request)() == {
        "name": "hr_authenticated_owner_dependencies",
        "ok": True,
        "installed_runtime": False,
        "checks": {
            **dict.fromkeys(REQUIRED_COMPONENTS, True),
            "owner_persistence": True,
            "compatibility_disabled": True,
        },
    }
    assert not calls


@pytest.mark.parametrize(
    "name",
    [*REQUIRED_COMPONENTS, "hr_persistence", "hr_component_compatibility_enabled"],
)
def test_missing_or_compatibility_dependencies_fail_before_network(name):
    app, env, calls, request = runtime()
    setattr(app.state, name, None)
    assert not HrRuntimeReadiness(app, env, request)()["ok"]
    assert not calls


@pytest.mark.parametrize(
    "failure", ["missing", "mock", "no_introspection", "compatibility"]
)
def test_installed_test_cannot_fall_back_to_mock_or_hash_only(failure):
    app, env, calls, request = runtime()
    if failure == "missing":
        app.state.hr_service_token_admission = None
    elif failure == "mock":
        app.state.hr_service_token_admission = build_service_token_admission_runtime(
            expected_audience="nex-hr", environ={}
        )
    elif failure == "no_introspection":
        app.state.hr_service_token_admission.introspector = None
    else:
        app.state.hr_component_compatibility_enabled = True
    assert not HrRuntimeReadiness(app, env, request)()["ok"]
    assert not calls


@pytest.mark.parametrize(
    "address",
    [
        "",
        "http://oa.example.test",
        "https://user:secret@oa.example.test",
        "https://oa.example.test/path",
        "https://oa.example.test?x=1",
        "https://oa.example.test#x",
        "https://",
        7,
    ],
)
def test_installed_owner_location_is_explicit_https_without_embedded_secrets(address):
    app, env, calls, request = runtime()
    env["NEX_OA_BASE_URL"] = address
    assert not HrRuntimeReadiness(app, env, request)()["ok"]
    assert not calls


@pytest.mark.parametrize(
    "name,value",
    [("NEX_HR_TO_OA_SERVICE_TOKEN", ""), ("NEX_HR_TO_EOS_SERVICE_TOKEN", " ")],
)
def test_missing_owner_token_is_not_authority(name, value):
    app, env, _calls, request = runtime()
    env[name] = value
    assert not HrRuntimeReadiness(app, env, request)()["ok"]


@pytest.mark.parametrize("mode", ["http", "json", "null", "list", "401", "403", "503"])
def test_owner_outage_denial_and_malformed_response_are_not_ready(mode):
    app, env, _, _ = runtime()

    def request(*args, **kwargs):
        if mode == "http":
            raise httpx.ConnectError("private-transport-detail")
        if mode == "json":
            return httpx.Response(200, content=b"not-json")
        if mode in {"null", "list"}:
            return httpx.Response(200, json=None if mode == "null" else [])
        return httpx.Response(int(mode), json={"private": "private-transport-detail"})

    result = HrRuntimeReadiness(app, env, request)()
    assert not result["ok"] and "private-transport-detail" not in str(result)


@pytest.mark.parametrize(
    "field,value",
    [
        ("service_id", "nex-wc"),
        ("audience", "nex-oa"),
        ("token_kind", "MOCK"),
        ("introspection_status", "INACTIVE"),
        ("scopes", []),
        ("scopes", ["service:call", "organization:admin"]),
        ("scopes", [["service:call"]]),
        ("scopes", "service:call"),
    ],
)
def test_wrong_or_excess_authority_is_not_accepted(field, value):
    app, env, _, valid = runtime()

    def request(method, url, **kwargs):
        response = valid(method, url, **kwargs)
        if "eos.example" in url:
            body = response.json()
            body["claims"][field] = value
            return httpx.Response(200, json=body)
        return response

    assert not HrRuntimeReadiness(app, env, request)()["ok"]


@pytest.mark.parametrize(
    "mode", ["missing_claim", "duplicate_scope", "wrong_owner", "inactive"]
)
def test_claim_receipt_must_be_exact(mode):
    app, env, _, valid = runtime()

    def request(method, url, **kwargs):
        body = valid(method, url, **kwargs).json()
        if mode == "missing_claim":
            body.pop("claims")
        elif mode == "duplicate_scope":
            body["claims"]["scopes"].append("service:call")
        elif mode == "wrong_owner":
            body["service_id"] = "nex-wc"
        else:
            body["claim_status"] = "INACTIVE"
        return httpx.Response(200, json=body)

    assert not HrRuntimeReadiness(app, env, request)()["ok"]


def test_stop_and_restore_owner_changes_readiness_without_mutating_business_state():
    app, env, _, valid = runtime()
    healthy = {"value": True}

    def request(method, url, **kwargs):
        return valid(method, url, **kwargs) if healthy["value"] else httpx.Response(503)

    check = HrRuntimeReadiness(app, env, request)
    assert check()["ok"]
    healthy["value"] = False
    assert not check()["ok"]
    healthy["value"] = True
    assert check()["ok"]
