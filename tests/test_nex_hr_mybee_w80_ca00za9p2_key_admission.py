"""Operator enrollment uses real public projections; test transports are not custody proof."""

from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from nex_oa.openbao_transit_keys import OpenBaoTransitKeyProvisioner
from nex_oa.signed_tokens import OaSignedTokenError
from nex_oa.token_signing import public_jwk_from_key
from nex_runtime.openbao_transit_signer import build_transit_signing_provider
from test_nex_hr_mybee_w80_ca00za9p2_signed_payroll import (
    keys as key_materials,  # noqa: F401
)
from test_nex_oa_openbao_transit_keys import ProvisioningTransport, _metadata

from scripts.deployment import admit_hr_payroll_key as operator


def enrollment(request):
    keys = request.getfixturevalue("key_materials")
    transport = ProvisioningTransport(metadata=_metadata(keys[0]))
    provisioner = OpenBaoTransitKeyProvisioner(transport, "operator-token-12345")
    fields = {
        "key_name": "hr-payroll-attendance-primary",
        "key_version": 1,
        "kid": "hr-payroll-attendance:one",
        "oa_jwks": {"keys": [public_jwk_from_key(keys[1], key_id="oa-key")]},
        "now": datetime.now(UTC),
        "verify_until": datetime.now(UTC) + timedelta(days=1),
    }
    return provisioner, transport, fields


def test_enrollment_reads_nonexportable_public_metadata_without_provisioning_or_oa_registration(
    request,
):
    provisioner, transport, fields = enrollment(request)
    admission = operator.admit_key(provisioner, **fields)
    assert admission.active_kid == fields["kid"]
    assert transport.requests and all(
        method == "GET" for method, *_ in transport.requests
    )
    assert not any(
        "private" in key for key in admission.keys[0].public_jwk.model_dump()
    )
    policy = operator.signing_policy(fields["key_name"])
    assert "update" in policy and "oa-signing" not in policy and "*" not in policy


def test_rotation_preserves_old_verification_for_only_bounded_overlap(request):
    provisioner, transport, fields = enrollment(request)
    original = operator.admit_key(provisioner, **fields)
    transport.metadata = _metadata(
        rsa.generate_private_key(public_exponent=65537, key_size=3072)
    )
    newer = operator.admit_key(
        provisioner,
        **{**fields, "kid": "hr-payroll-attendance:two", "previous": original},
    )
    assert newer.keys[0].state == "VERIFY_ONLY"
    assert newer.keys[0].verify_until == fields["now"] + timedelta(seconds=60)
    assert newer.keys[1].state == "ACTIVE"


@pytest.mark.parametrize(
    "case", ["oa-name", "no-oa-evidence", "same-key", "exportable", "policy", "backup"]
)
def test_unreviewed_or_shared_custody_is_rejected(request, case):
    provisioner, transport, fields = enrollment(request)
    if case == "oa-name":
        fields["key_name"] = "oa-signing"
    elif case == "no-oa-evidence":
        fields["oa_jwks"] = {"keys": []}
    elif case == "same-key":
        keys = request.getfixturevalue("key_materials")
        fields["oa_jwks"] = {"keys": [public_jwk_from_key(keys[0], key_id="oa-key")]}
    elif case == "exportable":
        transport.metadata["exportable"] = True
    elif case == "policy":
        transport.metadata["supports_signing"] = False
    else:
        transport.metadata["allow_plaintext_backup"] = True
    with pytest.raises((ValueError, OaSignedTokenError)):
        operator.admit_key(provisioner, **fields)


@pytest.mark.parametrize(
    "name",
    [
        "oa-signing",
        "hr-payroll-attendance-../../oa",
        "hr-payroll-attendance-*",
        "HR-payroll-attendance-upper",
    ],
)
def test_signing_policy_cannot_escape_the_dedicated_resource(name):
    with pytest.raises(ValueError):
        operator.signing_policy(name)


def test_runtime_requires_separate_dedicated_credentials_not_generic_bootstrap():
    with pytest.raises(ValueError, match="configuration"):
        build_transit_signing_provider(
            {"NEX_PROFILE": "staging_live"},
            credential_prefix="NEX_HR_PAYROLL_TRANSIT",
            require_dedicated=True,
        )
