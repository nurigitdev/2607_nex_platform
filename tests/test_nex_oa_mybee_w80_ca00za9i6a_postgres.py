"""Public AE -> signed OA TLS with real OA/WC DBs; not installed browser PKI."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.administration_facade import (
    HttpAdministrationAuthorityClient,
    register_administration_facade_routes,
)
from nex_oa.auth_events import SqlAlchemyOaAuthEventRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.credentials import SqlAlchemyOaCredentialRegistry
from nex_oa.service_auth import build_oa_local_service_token_admission
from nex_oa.service_principal_repository import SqlAlchemyOaServicePrincipalRepository
from nex_oa.service_principal_service import OaServicePrincipalService
from nex_oa.sessions import SqlAlchemyOaSessionRegistry
from nex_oa.signed_token_repository import SqlAlchemyOaSignedTokenRepository
from nex_oa.signing_key_policy import (
    MINIMUM_PUBLICATION_LEAD_SECONDS,
    MINIMUM_RSA_MODULUS_BITS,
    MINIMUM_VERIFICATION_OVERLAP_SECONDS,
)
from nex_oa.signing_key_service import OaSigningKeyService
from nex_oa.tenant_administration import OaTenantAdministrationService
from nex_oa.tenant_administration_repository import (
    SqlAlchemyOaTenantAdministrationRepository,
)
from nex_oa.tenant_authorization_administration import (
    OaTenantAuthorizationAdministrationService,
    register_tenant_authorization_administration_routes,
)
from nex_oa.tenant_user_administration import (
    OaTenantUserAdministrationService,
    register_tenant_user_administration_routes,
)
from nex_oa.tenant_user_administration_repository import (
    SqlAlchemyOaTenantUserAdministrationRepository,
)
from nex_oa.token_signing import TestFileOaRsaSigningProvider as FileSigningProvider
from nex_oa.token_signing import (
    encode_signed_jwt,
    public_jwk_from_key,
)
from nex_oa.token_validation_service import OaSignedTokenValidationService
from nex_oa.user_login import OaUserLoginError, OaUserLoginService
from nex_runtime import issue_mock_user_token
from nex_wc.approval_claims import (
    ApprovalClaimError,
    ApprovalClaimService,
    SqlAlchemyApprovalClaimRepository,
)
from nex_wc.approvals import (
    ApprovalDecisionAuthorizationError,
    ApprovalDecisionAuthorizer,
    ApprovalDecisionService,
    SqlAlchemyApprovalWorkItemRepository,
)
from test_nex_hr_mybee_w80_ca00za9i2a_postgres import owner_https
from test_nex_oa_eos_mybee_w80_ca00ya7_postgres import (
    OaAuthorizationAdapter,
    _oa_runtime,
)
from test_nex_runtime_service_token_admission import KEY_ID, _claims
from test_nex_wc_mybee_w80_ca00q5b_accounting_claim import _work_item
from test_platform_mybee_w80_ca00za9c_postgres import owner_schema

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9I6A_POSTGRES") != "1",
    reason="Explicit isolated HR human authority gate is disabled",
)


def context(tenant, actor):
    return {
        "actor_service_id": "nex-ae-api",
        "actor_tenant_id": tenant,
        "actor_subject_id": actor,
        "request_id": str(uuid4()),
        "trace_id": uuid4().hex,
    }


def business_receipt(value):
    assert value.get("request_id") and value.get("trace_id")
    return {
        key: item
        for key, item in value.items()
        if key not in {"request_id", "trace_id"}
    }


@pytest.fixture
def provisioned(tmp_path, monkeypatch, record_testsuite_property):
    with ExitStack() as stack:
        oa_engine, sessions = stack.enter_context(
            owner_schema("nex-oa", record_testsuite_property)
        )
        _, wc_sessions = stack.enter_context(
            owner_schema("nex-wc", record_testsuite_property)
        )
        subjects, memberships, auth = _oa_runtime(sessions)
        subjects.ensure_subject(
            {
                "tenant_id": "platform-home",
                "subject_id": "root",
                "subject_display_name": "Installation root",
                "tenant_display_name": "Platform home",
            }
        )
        memberships.ensure_membership(
            {"tenant_id": "platform-home", "subject_id": "root"}
        )
        tenants = OaTenantAdministrationService(
            SqlAlchemyOaTenantAdministrationRepository(sessions)
        )
        tenants.bootstrap_platform_admin(
            {
                "command_id": str(uuid4()),
                "subject_tenant_id": "platform-home",
                "subject_id": "root",
            },
            context={**context("platform-home", "root"), "bootstrap_authorized": True},
        )
        tenant = "H6" + secrets.token_hex(1).upper()
        tenants.provision_tenant(
            {
                "command_id": str(uuid4()),
                "tenant_id": tenant,
                "display_name": "Input-only HR tenant",
                "first_admin_subject_id": "admin",
                "first_admin_display_name": "Tenant administrator",
                "credential_bootstrap_ref": "oa.invitation:admin",
                "metadata": {},
            },
            context=context("platform-home", "root"),
        )
        users = OaTenantUserAdministrationService(
            SqlAlchemyOaTenantUserAdministrationRepository(sessions),
            SqlAlchemyOaAuthEventRepository(sessions),
        )
        commands = OaTenantAuthorizationAdministrationService(
            auth, auth.repository, memberships
        )
        session_registry = SqlAlchemyOaSessionRegistry(
            sessions,
            membership_registry=memberships,
            authorization_resolver=OaEffectiveAuthorizationResolver(auth.repository),
        )
        credentials = SqlAlchemyOaCredentialRegistry(
            sessions, subject_registry=subjects
        )
        login = OaUserLoginService(credentials, session_registry)
        app = FastAPI()
        now = int(datetime.now(UTC).timestamp())
        service_scopes = "service:call tenant.identity:admin tenant.authorization:admin tenant.authorization:read"
        principals = OaServicePrincipalService(
            SqlAlchemyOaServicePrincipalRepository(sessions)
        )
        principals.upsert_principal(
            {
                "principal_id": "i6a-ae",
                "service_id": "nex-ae-api",
                "display_name": "AE component",
                "allowed_audiences": ["nex-oa"],
                "allowed_scopes": service_scopes.split(),
                "expected_revision": 0,
            }
        )
        credential = principals.issue_credential(
            "i6a-ae", lifetime_days=1, now_epoch=now
        )
        private = rsa.generate_private_key(
            public_exponent=65537, key_size=MINIMUM_RSA_MODULUS_BITS
        )
        key_path = tmp_path / "service-signing.pem"
        with os.fdopen(
            os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as stream:
            stream.write(
                private.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
        stack.callback(key_path.unlink, missing_ok=True)
        keys = OaSigningKeyService(
            repository=SqlAlchemyOaSignedTokenRepository(sessions)
        )
        keys.register_key(
            {
                "key_id": KEY_ID,
                "issuer": "urn:nex-platform:oa",
                "public_jwk": public_jwk_from_key(private, key_id=KEY_ID),
                "private_key_ref": key_path.as_uri(),
                "published_at": now - MINIMUM_PUBLICATION_LEAD_SECONDS - 1,
                "activate_at": now - 1,
                "sign_until": now + 600,
                "verify_until": now + 600 + MINIMUM_VERIFICATION_OVERLAP_SECONDS,
            }
        )
        keys.set_key_state(
            KEY_ID, target_state="ACTIVE", expected_revision=1, now_epoch=now
        )
        app.state.service_token_admission = build_oa_local_service_token_admission(
            signing_key_service=keys,
            validation_service=OaSignedTokenValidationService(
                signing_key_service=keys, principal_service=principals
            ),
            environ={"NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "SIGNED_ONLY"},
        )
        register_tenant_user_administration_routes(app, service=users)
        register_tenant_authorization_administration_routes(app, service=commands)
        address, _ = stack.enter_context(owner_https(app, tmp_path))
        monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "owner.pem"))
        token = encode_signed_jwt(
            headers={"alg": "RS256", "typ": "at+jwt", "kid": KEY_ID},
            claims=_claims(
                aud="nex-oa",
                sub="service:nex-ae-api",
                service_id="nex-ae-api",
                scope=service_scopes,
                iat=now,
                nbf=now,
                exp=now + 300,
                credential_id=credential["credential"]["credential_id"],
                credential_revision=credential["credential"]["revision"],
            ),
            private_key_ref=key_path.as_uri(),
            signing_provider=FileSigningProvider(tmp_path),
        )
        ae = FastAPI()
        register_administration_facade_routes(
            ae,
            authority_client=HttpAdministrationAuthorityClient(
                oa_base_url=address, oa_service_token=token
            ),
        )
        api = TestClient(ae)
        actor = issue_mock_user_token(
            tenant_id=tenant,
            user_id="admin",
            audience="nex-ae-api",
            scopes=(
                "workspace:use",
                "tenant:identity:admin",
                "tenant:authorization:admin",
                "tenant:authorization:read",
            ),
        ).access_token
        headers = {"Authorization": "Bearer " + actor}
        base = f"/api/v1/administration/tenants/{tenant}"

        def request(method, path, payload=None, expected=200):
            reply = api.request(method, base + path, headers=headers, json=payload)
            assert reply.status_code == expected, reply.text
            return reply.json()

        passwords = {}

        def create(subject, profile="ORDINARY_USER"):
            payload = {
                "command_id": str(uuid4()),
                "subject_id": subject,
                "display_name": "Input " + subject,
                "authority_profile": profile,
                "credential_bootstrap_ref": "oa.invitation:" + subject,
            }
            first = request("POST", "/users", payload)
            assert business_receipt(
                request("POST", "/users", payload)
            ) == business_receipt(first)
            request(
                "POST",
                "/users",
                {**payload, "display_name": "Changed replay"},
                expected=409,
            )
            passwords[subject] = secrets.token_urlsafe(24)
            users.activate_initial_credential(
                tenant_id=tenant,
                subject_id=subject,
                payload={
                    "command_id": str(uuid4()),
                    "employee_id": subject,
                    "credential_bootstrap_ref": payload["credential_bootstrap_ref"],
                    "initial_password": passwords[subject],
                },
                context=context(tenant, "admin"),
            )
            return first

        def sign_in(subject, **updates):
            return login.login(
                {
                    "tenant_id": tenant,
                    "employee_id": subject,
                    "password": passwords[subject],
                    **updates,
                }
            )["session"]

        yield SimpleNamespace(
            tenant=tenant,
            engine=oa_engine,
            sessions=sessions,
            wc_sessions=wc_sessions,
            api=api,
            headers=headers,
            base=base,
            request=request,
            create=create,
            login=sign_in,
            session_registry=session_registry,
            auth=auth,
            memberships=memberships,
            login_service=login,
            credentials=credentials,
        )


def test_actual_public_profile_create_login_no_backfill_and_cross_tenant(provisioned):
    p = provisioned
    expected = {
        "ordinary": ("ORDINARY_USER", set()),
        "requester": (
            "HR_DOCUMENT_REQUESTER",
            {"hr:document:submit", "hr:attendance:self:read"},
        ),
        "consent": (
            "HR_CONSENT_APPROVER",
            {"approval:read", "approval:decide", "approval:consent"},
        ),
        "cancel": (
            "LEAVE_CANCELLATION_EMPLOYEE",
            {"hr:leave:cancel", "hr:attendance:self:read"},
        ),
        "retry": ("LEAVE_CANCELLATION_OPERATOR", {"hr:leave-cancellation:retry"}),
    }
    for subject, (profile, actions) in expected.items():
        p.create(subject, profile)
        current = p.login(subject)
        assert {
            scope
            for scope in current["scopes"]
            if scope.startswith(("hr:", "approval:"))
        } == actions
        assert ("hr_approver" in current["roles"]) == (subject == "consent")
    with pytest.raises(OaUserLoginError):
        p.login("requester", requested_scopes=["approval:consent"])
    assert p.login("requester", requested_scopes=["hr:document:submit"])["scopes"] == [
        "hr:document:submit"
    ]
    admin = p.memberships.get_membership(tenant_id=p.tenant, subject_id="admin")[
        "membership"
    ]
    assert not any(scope.startswith("hr:") for scope in admin["scopes"])
    reply = p.api.put(
        "/api/v1/administration/tenants/OTHER/authorization/roles/hr_approver",
        headers=p.headers,
        json={
            "command_id": str(uuid4()),
            "scopes": ["approval:consent"],
            "expected_revision": 0,
        },
    )
    assert reply.status_code == 403
    prior = p.login("consent")
    account = p.request("GET", "/users/consent")["user"]
    p.request(
        "PATCH",
        "/users/consent/lifecycle",
        {
            "command_id": str(uuid4()),
            "target_state": "SUSPENDED",
            "expected_subject_revision": account["subject_revision"],
            "expected_membership_revision": account["membership_revision"],
            "reason_code": "EXPLICIT_TEST_REVOCATION",
        },
    )
    assert (
        p.session_registry.get_session(prior["session_id"])["session"]["status"]
        == "REVOKED"
    )
    with pytest.raises(OaUserLoginError):
        p.login("consent")


def test_actual_existing_user_composition_revocation_restart_wc_claim_and_sod(
    provisioned,
):
    p = provisioned
    for subject in ("requester", "REVIEWER"):
        p.create(subject)
    before = {subject: p.login(subject) for subject in ("requester", "REVIEWER")}
    role_payload = {
        "command_id": str(uuid4()),
        "scopes": ["approval:read", "approval:decide", "approval:consent"],
        "expected_revision": 0,
    }
    role = p.request("PUT", "/authorization/roles/hr_approver", role_payload)
    assert business_receipt(
        p.request("PUT", "/authorization/roles/hr_approver", role_payload)
    ) == business_receipt(role)
    assert "approval:consent" not in p.login("REVIEWER")["scopes"]
    p.request(
        "PUT",
        "/authorization/groups/hr-reviewers",
        {"command_id": str(uuid4()), "expected_revision": 0},
    )
    p.request(
        "PUT",
        "/authorization/groups/hr-reviewers/roles/hr_approver",
        {"command_id": str(uuid4()), "expected_revision": 0},
    )
    for subject in ("requester", "REVIEWER"):
        p.request(
            "PUT",
            "/authorization/groups/hr-reviewers/members/" + subject,
            {"command_id": str(uuid4()), "expected_revision": 0},
        )
        assert (
            p.session_registry.get_session(before[subject]["session_id"])["session"][
                "status"
            ]
            == "REVOKED"
        )
    consent_session = p.login("REVIEWER")
    assert (
        "hr_approver" in consent_session["roles"]
        and "approval:consent" in consent_session["scopes"]
    )
    p.request(
        "PUT",
        "/authorization/roles/hr-request",
        {
            "command_id": str(uuid4()),
            "scopes": ["hr:document:submit", "hr:leave:cancel"],
            "expected_revision": 0,
        },
    )
    p.request(
        "PUT",
        "/authorization/groups/hr-requests",
        {"command_id": str(uuid4()), "expected_revision": 0},
    )
    p.request(
        "PUT",
        "/authorization/groups/hr-requests/roles/hr-request",
        {"command_id": str(uuid4()), "expected_revision": 0},
    )
    p.request(
        "PUT",
        "/authorization/groups/hr-requests/members/requester",
        {"command_id": str(uuid4()), "expected_revision": 0},
    )
    assert {"hr:document:submit", "hr:leave:cancel"} <= set(
        p.login("requester")["scopes"]
    )
    p.engine.dispose()
    assert {
        item["subject_id"]
        for item in p.auth.list_effective_role_candidates(
            tenant_id=p.tenant, role="hr_approver"
        )
    } == {"requester", "REVIEWER"}
    now, work_id = datetime.now(UTC), str(uuid4())
    item = _work_item(
        tenant_id=p.tenant,
        approval_work_item_id=work_id,
        required_authority_role_ref="hr_approver",
        target_role_ref="hr_approver",
        requester_subject_ref="requester",
        title="HR consent input",
        source_ref="eos.hr-case:" + work_id,
        approval_target_ref="eos.scoped-approval-case:" + work_id,
        protected_request_ref="eos.ea-document:" + work_id,
        created_at=now.isoformat(),
        expires_at=(now + timedelta(hours=1)).isoformat(),
    )
    repository = SqlAlchemyApprovalWorkItemRepository(p.wc_sessions)
    repository.create_or_get(item)
    claim_repo = SqlAlchemyApprovalClaimRepository(p.wc_sessions)
    claims = ApprovalClaimService(
        repository, claim_repo, authorization_source=OaAuthorizationAdapter(p.auth)
    )
    decisions = ApprovalDecisionService(
        repository,
        authorizer=ApprovalDecisionAuthorizer(
            OaAuthorizationAdapter(p.auth), claim_repo
        ),
    )
    with pytest.raises(ApprovalClaimError) as self_claim:
        claims.claim(
            tenant_id=p.tenant,
            approval_work_item_id=work_id,
            claimed_by="requester",
            client_command_id=str(uuid4()),
        )
    assert self_claim.value.status_code == 403
    command_id = str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        claimed = list(
            pool.map(
                lambda _: claims.claim(
                    tenant_id=p.tenant,
                    approval_work_item_id=work_id,
                    claimed_by="REVIEWER",
                    client_command_id=command_id,
                ),
                range(2),
            )
        )
    assert (
        claimed[0]["claim"] == claimed[1]["claim"]
        and sum(row["created"] for row in claimed) == 1
    )
    current_member = next(
        row
        for row in p.request("GET", "/authorization")["group_members"]
        if row["group_id"] == "hr-reviewers" and row["subject_id"] == "REVIEWER"
    )
    revoked_member = p.request(
        "PUT",
        "/authorization/groups/hr-reviewers/members/REVIEWER",
        {
            "command_id": str(uuid4()),
            "status": "DISABLED",
            "expected_revision": current_member["revision"],
        },
    )
    assert (
        p.session_registry.get_session(consent_session["session_id"])["session"][
            "status"
        ]
        == "REVOKED"
    )
    assert "approval:consent" not in p.login("REVIEWER")["scopes"]
    with pytest.raises(ApprovalDecisionAuthorizationError) as denied:
        decisions.decide(
            tenant_id=p.tenant,
            approval_work_item_id=work_id,
            decided_by="REVIEWER",
            decision="APPROVE",
            decision_comment="Not authorized",
        )
    assert denied.value.status_code == 403
    p.request(
        "PUT",
        "/authorization/roles/hr-recovery",
        {
            "command_id": str(uuid4()),
            "scopes": ["hr:leave-cancellation:retry"],
            "expected_revision": 0,
        },
    )
    p.request(
        "PUT",
        "/authorization/groups/hr-recovery",
        {"command_id": str(uuid4()), "expected_revision": 0},
    )
    p.request(
        "PUT",
        "/authorization/groups/hr-recovery/roles/hr-recovery",
        {"command_id": str(uuid4()), "expected_revision": 0},
    )
    p.request(
        "PUT",
        "/authorization/groups/hr-recovery/members/REVIEWER",
        {"command_id": str(uuid4()), "expected_revision": 0},
    )
    recovery = p.login("REVIEWER")
    assert (
        "hr:leave-cancellation:retry" in recovery["scopes"]
        and "approval:consent" not in recovery["scopes"]
    )
    p.request(
        "PUT",
        "/authorization/groups/hr-reviewers/members/REVIEWER",
        {
            "command_id": str(uuid4()),
            "status": "ACTIVE",
            "expected_revision": revoked_member["record"]["revision"],
        },
    )
    result = decisions.decide(
        tenant_id=p.tenant,
        approval_work_item_id=work_id,
        decided_by="REVIEWER",
        decision="APPROVE",
        decision_comment="Independent HR consent",
    )
    replay = decisions.decide(
        tenant_id=p.tenant,
        approval_work_item_id=work_id,
        decided_by="REVIEWER",
        decision="APPROVE",
        decision_comment="Independent HR consent",
    )
    assert result["decision"]["decision_id"] == replay["decision"]["decision_id"]
    assert (
        p.session_registry.get_session(consent_session["session_id"])["session"][
            "status"
        ]
        == "REVOKED"
    )
