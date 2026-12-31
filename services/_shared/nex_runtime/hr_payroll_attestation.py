"""Hash-pinned HR-purpose verification metadata and bounded signed delivery."""

import json
from pathlib import Path
from typing import Literal

from cryptography.exceptions import InvalidSignature
from pydantic import AwareDatetime, Field, model_validator

from .hr_authority_contracts import AuthorityModel
from .hr_payroll_attendance_contracts import (
    HashRef,
    HrPayrollAttendanceSummary,
    Identity,
)
from .openbao_transit_signer import parse_openbao_transit_key_reference
from .rs256_envelope import (
    decode_rs256_envelope,
    public_rs256_key,
    verify_rs256_signature,
)
from .semantic_hashes import semantic_sha256_hash_ref, sha256_text
from .signed_token_verifier import SignedTokenVerificationError

PAYROLL_ATTESTATION_TYPE = "nex-hr-payroll-attendance+jwt"
PAYROLL_OWNER_PATH = "/internal/v1/payroll-attendance:resolve"
PAYROLL_PUBLIC_PATH = "/api/v1/hr/attendance/payroll-summary"
PAYROLL_NONCE_HEADER = "X-NeX-Payroll-Nonce"
Nonce = str


class PayrollAttestationError(ValueError):
    pass


class HrPayrollPublicJwk(AuthorityModel):
    kty: Literal["RSA"]
    use: Literal["sig"]
    alg: Literal["RS256"]
    kid: Identity
    n: str = Field(min_length=1, max_length=1024, pattern=r"^[A-Za-z0-9_-]+$")
    e: str = Field(min_length=1, max_length=16, pattern=r"^[A-Za-z0-9_-]+$")

    @property
    def fingerprint(self):
        numbers = public_rs256_key(self.model_dump()).public_numbers()
        return semantic_sha256_hash_ref(
            {
                "domain": "nex.rsa-public-key-fingerprint.v1",
                "n": str(numbers.n),
                "e": str(numbers.e),
            }
        )


class HrPayrollAdmittedKey(AuthorityModel):
    kid: Identity
    state: Literal["ACTIVE", "VERIFY_ONLY", "REVOKED"]
    custody_ref: str = Field(max_length=256)
    public_jwk: HrPayrollPublicJwk
    verify_from: AwareDatetime
    verify_until: AwareDatetime

    @model_validator(mode="after")
    def purpose_and_key(self):
        ref = parse_openbao_transit_key_reference(self.custody_ref)
        if (
            not ref.key_name.startswith("hr-payroll-attendance-")
            or not self.kid.startswith("hr-payroll-attendance:")
            or self.public_jwk.kid != self.kid
            or self.verify_until <= self.verify_from
        ):
            raise ValueError("HR-purpose key identity or lifetime differs")
        if public_rs256_key(self.public_jwk.model_dump()).key_size != 3072:
            raise ValueError("HR Transit key must be RSA-3072")
        return self


class HrPayrollKeyAdmission(AuthorityModel):
    schema_version: Literal["hr.payroll-attendance-key-admission.v1"]
    purpose: Literal["HR.PAYROLL_ATTENDANCE.GET"]
    issuer: Literal["nex-hr"]
    audience: Literal["nex-ae-api"]
    active_kid: Identity
    keys: tuple[HrPayrollAdmittedKey, ...] = Field(min_length=1, max_length=4)
    excluded_key_fingerprints: tuple[HashRef, ...] = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def unique_and_separate(self):
        active = [k.kid for k in self.keys if k.state == "ACTIVE"]
        fingerprints = [k.public_jwk.fingerprint for k in self.keys]
        if (
            active != [self.active_kid]
            or len({k.kid for k in self.keys}) != len(self.keys)
            or len(set(fingerprints)) != len(fingerprints)
            or set(fingerprints).intersection(self.excluded_key_fingerprints)
        ):
            raise ValueError("Key admission is not unique and purpose-separated")
        return self

    def key(self, kid, now, *, signing=False):
        key = next((k for k in self.keys if k.kid == kid), None)
        if (
            key is None
            or key.state == "REVOKED"
            or (signing and key.state != "ACTIVE")
            or not key.verify_from <= now < key.verify_until
        ):
            raise PayrollAttestationError(
                "HR-purpose signing key is not currently admitted"
            )
        return key


def load_payroll_key_admission(environ, *, prefix):
    filename, expected = environ.get(prefix + "_FILE"), environ.get(prefix + "_SHA256")
    if not filename and not expected:
        return None
    try:
        path = Path(filename)
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 65_536:
            raise ValueError("Invalid admission file")
        raw = path.read_text()
        if "sha256:" + sha256_text(raw) != expected:
            raise ValueError("Admission digest mismatch")
        return HrPayrollKeyAdmission.model_validate(json.loads(raw))
    except (OSError, TypeError, ValueError, SignedTokenVerificationError) as exc:
        raise PayrollAttestationError(
            "HR-purpose key admission is unavailable or invalid"
        ) from exc


class HrPayrollAttestationClaims(AuthorityModel):
    iss: Literal["nex-hr"]
    aud: Literal["nex-ae-api"]
    sub: Identity
    tenant_id: Identity
    company_id: str
    employee_ref: Identity
    period_start: str
    period_end: str
    summary_hash: HashRef
    snapshot_hash: HashRef
    close_hash: HashRef
    authorization_revision: HashRef
    company_authority_hash: HashRef
    observed_at: AwareDatetime
    authority_expires_at: AwareDatetime
    nonce: str = Field(min_length=32, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")
    iat: int = Field(strict=True, ge=0)
    nbf: int = Field(strict=True, ge=0)
    exp: int = Field(strict=True, ge=0)

    @model_validator(mode="after")
    def bounded_lifetime(self):
        observed = self.observed_at.timestamp()
        if (
            not self.nbf == self.iat < self.exp
            or self.exp - self.iat > 60
            or not self.iat <= observed < self.iat + 1
            or self.exp > self.authority_expires_at.timestamp()
        ):
            raise ValueError("Attestation lifetime is not authority-bound")
        return self


class HrPayrollAttendanceDelivery(AuthorityModel):
    schema_version: Literal["hr.payroll-attendance-delivery.v1"]
    summary: HrPayrollAttendanceSummary
    attestation_jws: str = Field(min_length=1, max_length=16_384)


def verify_payroll_delivery(
    value, admission, *, tenant_id, actor_subject_id, query, nonce, now
):
    try:
        delivery = HrPayrollAttendanceDelivery.model_validate(
            value.model_dump(mode="json")
            if isinstance(value, HrPayrollAttendanceDelivery)
            else value
        )
        headers, raw, signing_input, signature = decode_rs256_envelope(
            delivery.attestation_jws
        )
        if (
            set(headers) != {"typ", "alg", "kid"}
            or headers["typ"] != PAYROLL_ATTESTATION_TYPE
            or headers["alg"] != "RS256"
        ):
            raise ValueError("Attestation purpose differs")
        key = admission.key(headers["kid"], now)
        verify_rs256_signature(
            public_rs256_key(key.public_jwk.model_dump()), signing_input, signature
        )
        claims = HrPayrollAttestationClaims.model_validate(raw)
        summary = delivery.summary
        expected = {
            "tenant_id": tenant_id,
            "company_id": str(query.company_id),
            "employee_ref": query.employee_ref,
            "period_start": str(query.period_start),
            "period_end": str(query.period_end),
        }
        if (
            any(
                str(getattr(summary, k)) != v or getattr(claims, k) != v
                for k, v in expected.items()
            )
            or claims.sub != actor_subject_id
            or claims.nonce != nonce
            or any(
                getattr(claims, k) != getattr(summary, k)
                for k in ("summary_hash", "snapshot_hash", "close_hash")
            )
            or claims.iat > now.timestamp() + 5
            or claims.exp <= now.timestamp()
            or (
                query.expected_snapshot_hash is not None
                and query.expected_snapshot_hash != summary.snapshot_hash
            )
        ):
            raise ValueError("Signed delivery identity or currentness differs")
        return delivery
    except (
        InvalidSignature,
        ValueError,
        TypeError,
        KeyError,
        SignedTokenVerificationError,
    ) as exc:
        raise PayrollAttestationError(
            "Signed payroll delivery is invalid or unavailable"
        ) from exc
