"""Real RSA component signatures; no installed OpenBao/TLS acceptance implied."""

import base64
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.attendance_facade import AttendanceFacadeError, HttpHrAttendanceClient
from nex_ae_api.hr_payroll_facade import (
    HttpHrPayrollAttendanceClient,
    register_hr_payroll_facade,
)
from nex_hr.app import create_hr_app
from nex_hr.payroll_attendance import PayrollAttendanceError
from nex_hr.payroll_attestation import (
    SignedPayrollAttendanceService,
    build_signed_payroll_service,
)
from nex_oa.token_signing import public_jwk_from_key
from nex_runtime import issue_mock_service_token, issue_mock_user_token
from nex_runtime.diagnostic_evidence import (
    DiagnosticEvidencePolicy,
    DiagnosticEvidenceRecorder,
)
from nex_runtime.diagnostic_http import DiagnosticHttpEvidenceMiddleware
from nex_runtime.hr_authority_contracts import HR_PAYROLL_ATTENDANCE_SCOPE
from nex_runtime.hr_payroll_attendance_contracts import HrPayrollAttendanceQuery
from nex_runtime.hr_payroll_attestation import (
    PAYROLL_ATTESTATION_TYPE,
    PAYROLL_OWNER_PATH,
    PAYROLL_PUBLIC_PATH,
    HrPayrollKeyAdmission,
    HrPayrollPublicJwk,
    PayrollAttestationError,
    load_payroll_key_admission,
    verify_payroll_delivery,
)
from nex_runtime.openbao_transit_signer import OpenBaoTransitRsaSigningProvider
from nex_runtime.rs256_envelope import decode_rs256_envelope, encode_rs256_envelope
from nex_runtime.semantic_hashes import sha256_text
from pydantic import ValidationError
from test_nex_hr_mybee_w80_ca00za9p1_payroll_attendance import (
    NOW,
    TENANT,
    closed_unit,
    context,
    query,
)
from test_nex_oa_openbao_transit_signer import TransitTransport

NONCE = "nonce_bound_to_request_12345678901"
KID = "hr-payroll-attendance:revision-2"
REFERENCE = "vault://openbao/transit/keys/hr-payroll-attendance-primary/versions/2"


@pytest.fixture(scope="module")
def keys():
    return [
        rsa.generate_private_key(public_exponent=65537, key_size=3072) for _ in range(2)
    ]


def admitted(keys, now=NOW):
    excluded = HrPayrollPublicJwk.model_validate(
        public_jwk_from_key(keys[1], key_id="oa-separate")
    ).fingerprint
    return HrPayrollKeyAdmission.model_validate(
        {
            "schema_version": "hr.payroll-attendance-key-admission.v1",
            "purpose": "HR.PAYROLL_ATTENDANCE.GET",
            "issuer": "nex-hr",
            "audience": "nex-ae-api",
            "active_kid": KID,
            "excluded_key_fingerprints": [excluded],
            "keys": [
                {
                    "kid": KID,
                    "state": "ACTIVE",
                    "custody_ref": REFERENCE,
                    "public_jwk": public_jwk_from_key(keys[0], key_id=KID),
                    "verify_from": now - timedelta(days=1),
                    "verify_until": now + timedelta(days=1),
                }
            ],
        }
    )


def signed_unit(keys):
    commands, closed, reader, calls = closed_unit()
    transport = TransitTransport(key=keys[0])
    signer = OpenBaoTransitRsaSigningProvider(transport, "unit-transit-token-12345")
    service = SignedPayrollAttendanceService(
        reader, admitted(keys), signer, clock=lambda: NOW
    )
    return service, commands, closed, calls, transport


def resolve(service, nonce=NONCE, **updates):
    return service.resolve(
        tenant_id=TENANT,
        actor_subject_id="payroll-reader",
        payload=query(**updates),
        nonce=nonce,
    )


def verify(value, admission, **updates):
    fields = {
        "tenant_id": TENANT,
        "actor_subject_id": "payroll-reader",
        "query": HrPayrollAttendanceQuery.model_validate(query()),
        "nonce": NONCE,
        "now": NOW,
        **updates,
    }
    return verify_payroll_delivery(value, admission, **fields)


def test_real_rs256_has_distinct_identity_and_replay_semantics(keys):
    service, _, _, calls, transport = signed_unit(keys)
    first, second = (
        resolve(service),
        resolve(service, nonce="another_request_nonce_123456789012"),
    )
    assert (
        first.summary == second.summary
        and first.attestation_jws != second.attestation_jws
    )
    assert len(calls) == 4
    assert verify(first.model_dump(mode="json"), service.admission) == first
    assert verify(first, service.admission) == first
    headers, claims, _, _ = decode_rs256_envelope(first.attestation_jws)
    assert headers == {"alg": "RS256", "typ": PAYROLL_ATTESTATION_TYPE, "kid": KID}
    assert claims["exp"] - claims["iat"] == 60
    assert all(
        r[1] == "/v1/transit/sign/hr-payroll-attendance-primary/sha2-256"
        for r in transport.requests
    )


@pytest.mark.parametrize(
    "case",
    [
        "unsigned",
        "signature",
        "wrong-key",
        "tampered-summary",
        "extra-field",
        "nonce",
        "actor",
        "tenant",
        "company",
        "expired",
        "future",
    ],
)
def test_signed_consumer_rejects_invalid_identity_content_signature_and_times(
    keys, case
):
    service, *_ = signed_unit(keys)
    value = resolve(service).model_dump(mode="json")
    arguments = {}
    if case == "unsigned":
        value.pop("attestation_jws")
    elif case == "signature":
        value["attestation_jws"] = value["attestation_jws"][:-8] + "abcdefgh"
    elif case == "wrong-key":
        service.admission = service.admission.model_copy(
            update={
                "keys": (
                    service.admission.keys[0].model_copy(
                        update={
                            "public_jwk": HrPayrollPublicJwk.model_validate(
                                public_jwk_from_key(keys[1], key_id=KID)
                            )
                        }
                    ),
                )
            }
        )
    elif case == "tampered-summary":
        value["summary"]["paid_leave_minutes"] += 1
    elif case == "extra-field":
        value["raw_events"] = ["private"]
    elif case == "nonce":
        arguments["nonce"] = "wrong_request_nonce_12345678901234"
    elif case == "actor":
        arguments["actor_subject_id"] = "other"
    elif case == "tenant":
        arguments["tenant_id"] = "foreign"
    elif case == "company":
        arguments["query"] = HrPayrollAttendanceQuery.model_validate(
            query(employee_ref="other")
        )
    elif case == "expired":
        arguments["now"] = NOW + timedelta(seconds=60)
    else:
        arguments["now"] = NOW - timedelta(seconds=6)
    with pytest.raises(PayrollAttestationError):
        verify(value, service.admission, **arguments)


@pytest.mark.parametrize(
    "field,value",
    [
        ("alg", "none"),
        ("typ", "at+jwt"),
        ("kid", "oa-key"),
        ("jku", "https://untrusted.invalid/key"),
        ("crit", []),
    ],
)
def test_even_valid_signature_cannot_change_purpose_or_supply_key_material(
    keys, field, value
):
    service, *_ = signed_unit(keys)
    delivery = resolve(service).model_dump(mode="json")
    headers, claims, *_ = decode_rs256_envelope(delivery["attestation_jws"])
    delivery["attestation_jws"] = encode_rs256_envelope(
        headers={**headers, field: value},
        claims=claims,
        private_key_ref=REFERENCE,
        signing_provider=service.signer,
    )
    with pytest.raises(PayrollAttestationError):
        verify(delivery, service.admission)


@pytest.mark.parametrize(
    "field,value",
    [
        ("iss", "urn:nex-platform:oa"),
        ("aud", "nex-eos"),
        ("summary_hash", "sha256:" + "f" * 64),
        ("exp", int(NOW.timestamp()) + 61),
        ("nbf", int(NOW.timestamp()) - 1),
        ("iat", True),
        ("salary", 100),
    ],
)
def test_valid_signature_does_not_bypass_typed_claim_contract(keys, field, value):
    service, *_ = signed_unit(keys)
    delivery = resolve(service).model_dump(mode="json")
    headers, claims, *_ = decode_rs256_envelope(delivery["attestation_jws"])
    delivery["attestation_jws"] = encode_rs256_envelope(
        headers=headers,
        claims={**claims, field: value},
        private_key_ref=REFERENCE,
        signing_provider=service.signer,
    )
    with pytest.raises(PayrollAttestationError):
        verify(delivery, service.admission)


@pytest.mark.parametrize(
    "case",
    ["unavailable", "wrong-signer", "reopen", "revoked", "changed", "expired-final"],
)
def test_signing_failure_or_authority_drift_never_releases_old_summary(keys, case):
    service, commands, closed, _, _ = signed_unit(keys)
    original = service.signer

    def sign(reference, value):
        if case == "unavailable":
            raise RuntimeError("private vault detail")
        if case == "reopen":
            from test_nex_hr_mybee_w80_ca00za9d1_authority_composition import (
                month_payload,
            )

            commands.month(
                "reopen",
                tenant_id=TENANT,
                actor_subject_id="actor",
                payload={
                    **month_payload(),
                    "operation_id": "signing-reopen",
                    "reason": "Correction",
                    "expected_close_id": closed["close_id"],
                },
            )
        elif case == "revoked":
            from nex_hr.owner_authority_client import HrOwnerAuthorityError

            def reject(**_):
                raise HrOwnerAuthorityError("denied", "private authority detail", 403)

            service.reader.owner_client.resolve_context = reject
        elif case == "changed":
            auth = context().authorization.model_dump()
            auth["revision_hash"] = "sha256:" + "c" * 64
            service.reader.owner_client.resolve_context = lambda **_: context(
                authorization=auth
            )
        elif case == "expired-final":
            native = service.reader.prepare
            calls = [0]

            def prepare(**kwargs):
                result = native(**kwargs)
                calls[0] += 1
                service.clock = lambda: NOW + timedelta(seconds=60)
                return result

            service.reader.prepare = prepare
        return original.sign_rs256(reference, value)

    service.signer = (
        OpenBaoTransitRsaSigningProvider(
            TransitTransport(key=keys[1]), "wrong-signer-token"
        )
        if case == "wrong-signer"
        else SimpleNamespace(sign_rs256=sign)
    )
    with pytest.raises(PayrollAttendanceError) as error:
        resolve(service)
    assert error.value.status_code == (
        409 if case in {"reopen", "changed"} else 403 if case == "revoked" else 503
    )
    assert "private" not in str(error.value)


@pytest.mark.parametrize("nonce", [None, "short", "x" * 129, "contains spaces" * 3])
def test_nonce_is_not_caller_authority_and_is_required_before_source(keys, nonce):
    service, *_ = signed_unit(keys)
    with pytest.raises(PayrollAttendanceError) as error:
        resolve(service, nonce=nonce)
    assert error.value.status_code == 422


def test_key_rotation_overlap_and_revocation_are_explicit(keys):
    service, *_ = signed_unit(keys)
    delivery = resolve(service).model_dump(mode="json")
    active = service.admission.keys[0]
    overlap = service.admission.model_copy(
        update={"keys": (active.model_copy(update={"state": "VERIFY_ONLY"}),)}
    )
    assert verify(delivery, overlap)
    with pytest.raises(PayrollAttestationError):
        overlap.key(KID, NOW, signing=True)
    for key in (
        active.model_copy(update={"state": "REVOKED"}),
        active.model_copy(update={"verify_until": NOW}),
    ):
        with pytest.raises(PayrollAttestationError):
            verify(delivery, service.admission.model_copy(update={"keys": (key,)}))


def test_company_observation_hash_is_not_a_business_or_oa_revision(keys):
    service, *_ = signed_unit(keys)
    calls = [0]

    def observe(**_):
        calls[0] += 1
        auth = context().authorization.model_dump()
        auth["company_authority_hash"] = (
            "sha256:" + ("a" if calls[0] == 1 else "b") * 64
        )
        return context(authorization=auth)

    service.reader.owner_client.resolve_context = observe
    assert resolve(service).summary.completeness_state == "COMPLETE" and calls[0] == 2


def test_key_admission_is_digest_pinned_and_public_only(keys, tmp_path):
    admission = admitted(keys)
    path = tmp_path / "admission.json"
    path.write_text(admission.model_dump_json())
    env = {
        "BOUND_FILE": str(path),
        "BOUND_SHA256": "sha256:" + sha256_text(path.read_text()),
    }
    assert load_payroll_key_admission(env, prefix="BOUND") == admission
    assert load_payroll_key_admission({}, prefix="BOUND") is None
    for changes in (
        {"BOUND_SHA256": "sha256:" + "0" * 64},
        {"BOUND_FILE": str(tmp_path / "missing")},
        {"BOUND_FILE": None},
    ):
        with pytest.raises(PayrollAttestationError):
            load_payroll_key_admission({**env, **changes}, prefix="BOUND")
    link = tmp_path / "symlink"
    link.symlink_to(path)
    with pytest.raises(PayrollAttestationError):
        load_payroll_key_admission({**env, "BOUND_FILE": str(link)}, prefix="BOUND")


@pytest.mark.parametrize(
    "case",
    [
        "oa-purpose",
        "oa-custody",
        "same-oa-key",
        "no-active",
        "duplicate",
        "private-material",
        "oversized-key",
        "lifetime",
        "kid",
    ],
)
def test_unreviewed_admission_metadata_is_rejected(keys, case):
    value = admitted(keys).model_dump(mode="json")
    key = value["keys"][0]
    if case == "oa-purpose":
        value["purpose"] = "OA.SERVICE_TOKEN.ISSUE"
    elif case == "oa-custody":
        key["custody_ref"] = "vault://openbao/transit/keys/oa-signing/versions/2"
    elif case == "same-oa-key":
        value["excluded_key_fingerprints"] = [
            HrPayrollPublicJwk.model_validate(key["public_jwk"]).fingerprint
        ]
    elif case == "no-active":
        key["state"] = "VERIFY_ONLY"
    elif case == "duplicate":
        value["keys"].append(deepcopy(key))
    elif case == "private-material":
        key["public_jwk"]["d"] = "private"
    elif case == "oversized-key":
        key["public_jwk"]["n"] = "A" * 1025
    elif case == "lifetime":
        key["verify_until"] = key["verify_from"]
    else:
        key["kid"] = "hr-payroll-attendance:other"
    with pytest.raises((ValidationError, ValueError)):
        HrPayrollKeyAdmission.model_validate(value)


def test_factory_never_uses_test_keys_or_generic_custody_credentials(
    keys, tmp_path, monkeypatch
):
    service, *_ = signed_unit(keys)
    assert build_signed_payroll_service({}, service.reader) is None
    path = tmp_path / "keys.json"
    path.write_text(service.admission.model_dump_json())
    env = {
        "NEX_HR_PAYROLL_KEY_ADMISSION_FILE": str(path),
        "NEX_HR_PAYROLL_KEY_ADMISSION_SHA256": "sha256:"
        + sha256_text(path.read_text()),
    }
    assert build_signed_payroll_service(env, None) is None
    with pytest.raises(ValueError):
        build_signed_payroll_service(env, service.reader)
    captured = {}

    def build(values, **kwargs):
        captured.update(kwargs)
        return service.signer

    monkeypatch.setattr(
        "nex_hr.payroll_attestation.build_transit_signing_provider", build
    )
    assert (
        build_signed_payroll_service(env, service.reader).admission == service.admission
    )
    assert captured == {
        "credential_prefix": "NEX_HR_PAYROLL_TRANSIT",
        "require_dedicated": True,
    }


def make_facade(service, *, admission=None, corrupt=None):
    hr = create_hr_app(environ={})
    hr.state.hr_signed_payroll_service = service
    api = TestClient(hr)

    def send(request):
        response = api.request(
            request.method,
            request.url.path,
            content=request.content,
            headers=dict(request.headers),
        )
        value = response.json()
        if corrupt:
            value = corrupt(value)
        return httpx.Response(response.status_code, json=value)

    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-hr",
        scopes=("service:call", HR_PAYROLL_ATTENDANCE_SCOPE),
    ).access_token
    transport = HttpHrAttendanceClient(
        "http://hr.component", token, transport=httpx.MockTransport(send)
    )
    consumer = HttpHrPayrollAttendanceClient(
        transport, admission or service.admission, clock=lambda: NOW
    )
    ae = FastAPI()
    register_hr_payroll_facade(ae, hr_client=transport, payroll_client=consumer)
    return TestClient(ae), hr


def user_headers(*scopes):
    return {
        "Authorization": "Bearer "
        + issue_mock_user_token(
            tenant_id=TENANT,
            user_id="payroll-reader",
            audience="nex-ae-api",
            scopes=("workspace:use", *scopes),
        ).access_token
    }


def test_actual_handlers_and_strict_ae_consumer_converge_on_signed_owner_data(keys):
    service, *_ = signed_unit(keys)
    ae, hr = make_facade(service)
    response = ae.get(
        PAYROLL_PUBLIC_PATH,
        params=query(),
        headers=user_headers(HR_PAYROLL_ATTENDANCE_SCOPE),
    )
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["summary"]["recognized_regular_work_minutes"] == 480
    assert (
        ae.get(PAYROLL_PUBLIC_PATH, params=query(), headers=user_headers()).status_code
        == 403
    )
    assert (
        ae.get(
            PAYROLL_PUBLIC_PATH,
            params={**query(), "authority_receipt": "fake"},
            headers=user_headers(HR_PAYROLL_ATTENDANCE_SCOPE),
        ).status_code
        == 422
    )
    assert (
        ae.get(
            PAYROLL_PUBLIC_PATH,
            params=[*query().items(), ("employee_ref", "ambiguous")],
            headers=user_headers(HR_PAYROLL_ATTENDANCE_SCOPE),
        ).status_code
        == 422
    )
    hr.state.hr_signed_payroll_service = None
    assert (
        ae.get(
            PAYROLL_PUBLIC_PATH,
            params=query(),
            headers=user_headers(HR_PAYROLL_ATTENDANCE_SCOPE),
        ).status_code
        == 503
    )


def test_owner_service_admission_and_invalid_upstream_are_not_success(keys):
    service, *_ = signed_unit(keys)
    ae, hr = make_facade(
        service, corrupt=lambda value: {"summary": value.get("summary")}
    )
    assert (
        ae.get(
            PAYROLL_PUBLIC_PATH,
            params=query(),
            headers=user_headers(HR_PAYROLL_ATTENDANCE_SCOPE),
        ).status_code
        == 503
    )
    owner = TestClient(hr)
    for caller, scopes, expected in (
        ("nex-eos", ("service:call", HR_PAYROLL_ATTENDANCE_SCOPE), 403),
        ("nex-ae-api", ("service:call",), 403),
    ):
        token = issue_mock_service_token(
            service_id=caller, audience="nex-hr", scopes=scopes
        ).access_token
        assert (
            owner.post(
                PAYROLL_OWNER_PATH,
                json=query(),
                headers={
                    "Authorization": "Bearer " + token,
                    "X-NeX-Payroll-Nonce": NONCE,
                },
            ).status_code
            == expected
        )


def test_debug_raw_mode_does_not_capture_payroll_selectors_summary_or_jws(
    keys, tmp_path
):
    service, *_ = signed_unit(keys)
    ae, hr = make_facade(service)
    for app, name in ((ae.app, "ae"), (hr, "hr")):
        recorder = DiagnosticEvidenceRecorder(
            DiagnosticEvidencePolicy(
                mode="LIVE_JOURNEY", root=tmp_path, session_id=name, include_raw=True
            ),
            service_id="nex-hr" if name == "hr" else "nex-ae-api",
            component="http-api",
        )
        app.add_middleware(DiagnosticHttpEvidenceMiddleware, recorder=recorder)
    response = ae.get(
        PAYROLL_PUBLIC_PATH,
        params=query(),
        headers=user_headers(HR_PAYROLL_ATTENDANCE_SCOPE),
    )
    assert response.status_code == 200
    for path in tmp_path.rglob("*.jsonl"):
        raw = path.read_text()
        assert all(
            secret not in raw
            for secret in (
                response.json()["attestation_jws"],
                "recognized_regular_work_minutes",
                query()["employee_ref"],
                "request_body",
                "response_body",
                "query_parameters",
            )
        )
        assert "REDACTED_SENSITIVE_ROUTE" in raw


def test_public_key_identity_is_canonical_and_rsa_size_policy_is_exact(keys):
    key = HrPayrollPublicJwk.model_validate(public_jwk_from_key(keys[0], key_id=KID))
    raw = key.model_dump()
    raw["n"] = (
        base64.urlsafe_b64encode(
            b"\x00" + base64.urlsafe_b64decode(raw["n"] + "=" * (-len(raw["n"]) % 4))
        )
        .decode()
        .rstrip("=")
    )
    assert HrPayrollPublicJwk.model_validate(raw).fingerprint == key.fingerprint
    value = admitted(keys).model_dump(mode="json")
    large = rsa.generate_private_key(public_exponent=65537, key_size=4096)
    value["keys"][0]["public_jwk"] = public_jwk_from_key(large, key_id=KID)
    with pytest.raises(ValidationError):
        HrPayrollKeyAdmission.model_validate(value)


def test_missing_browser_and_missing_verification_trust_never_contact_owner(keys):
    service, *_ = signed_unit(keys)
    ae, _ = make_facade(service)
    assert ae.get(PAYROLL_PUBLIC_PATH, params=query()).status_code == 401
    client = HttpHrPayrollAttendanceClient(
        SimpleNamespace(
            project=lambda **_: pytest.fail("No owner call before admission")
        ),
        None,
    )
    with pytest.raises(AttendanceFacadeError) as error:
        client.resolve(
            tenant_id=TENANT,
            subject_id="payroll-reader",
            request_id="unit",
            query=HrPayrollAttendanceQuery.model_validate(query()),
        )
    assert error.value.status_code == 503
