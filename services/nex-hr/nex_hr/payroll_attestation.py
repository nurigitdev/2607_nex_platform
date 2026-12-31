"""Sign only a current owner-bound summary, then recheck authority and source."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from nex_runtime.hr_payroll_attendance_contracts import HrPayrollAttendanceQuery
from nex_runtime.hr_payroll_attestation import (
    PAYROLL_ATTESTATION_TYPE,
    HrPayrollAttendanceDelivery,
    HrPayrollAttestationClaims,
    load_payroll_key_admission,
    verify_payroll_delivery,
)
from nex_runtime.openbao_transit_signer import build_transit_signing_provider
from nex_runtime.rs256_envelope import encode_rs256_envelope

from .payroll_attendance import PayrollAttendanceError


@dataclass
class SignedPayrollAttendanceService:
    reader: object
    admission: object
    signer: object
    clock: object = lambda: datetime.now(UTC)

    def ready(self):
        try:
            self.admission.key(self.admission.active_kid, self.clock(), signing=True)
            return self.signer is not None
        except ValueError:
            return False

    def resolve(self, *, tenant_id, actor_subject_id, payload, nonce):
        if (
            not isinstance(nonce, str)
            or re.fullmatch(r"[A-Za-z0-9_-]{32,128}", nonce) is None
        ):
            raise PayrollAttendanceError(
                "HR_PAYROLL_NONCE_INVALID", "Request binding is required", 422
            )
        prepared = self.reader.prepare(
            tenant_id=tenant_id, actor_subject_id=actor_subject_id, payload=payload
        )
        now = self.clock()
        try:
            key = self.admission.key(self.admission.active_kid, now, signing=True)
            summary = prepared.summary
            auth = prepared.context.authorization
            claims = HrPayrollAttestationClaims(
                iss="nex-hr",
                aud="nex-ae-api",
                sub=actor_subject_id,
                tenant_id=tenant_id,
                company_id=str(summary.company_id),
                employee_ref=summary.employee_ref,
                period_start=str(summary.period_start),
                period_end=str(summary.period_end),
                summary_hash=summary.summary_hash,
                snapshot_hash=summary.snapshot_hash,
                close_hash=summary.close_hash,
                authorization_revision=auth.revision_hash,
                company_authority_hash=auth.company_authority_hash,
                observed_at=now,
                authority_expires_at=auth.expires_at,
                nonce=nonce,
                iat=int(now.timestamp()),
                nbf=int(now.timestamp()),
                exp=int(
                    min(
                        now + timedelta(seconds=60), auth.expires_at, key.verify_until
                    ).timestamp()
                ),
            )
            token = encode_rs256_envelope(
                headers={
                    "typ": PAYROLL_ATTESTATION_TYPE,
                    "alg": "RS256",
                    "kid": key.kid,
                },
                claims=claims.model_dump(mode="json"),
                private_key_ref=key.custody_ref,
                signing_provider=self.signer,
            )
            delivery = HrPayrollAttendanceDelivery(
                schema_version="hr.payroll-attendance-delivery.v1",
                summary=summary,
                attestation_jws=token,
            )
            verify_payroll_delivery(
                delivery.model_dump(mode="json"),
                self.admission,
                tenant_id=tenant_id,
                actor_subject_id=actor_subject_id,
                query=HrPayrollAttendanceQuery.model_validate(payload),
                nonce=nonce,
                now=self.clock(),
            )
        except Exception as exc:
            raise PayrollAttendanceError(
                "HR_PAYROLL_SIGNING_UNAVAILABLE",
                "HR-purpose signed delivery is unavailable",
                503,
            ) from exc
        current = self.reader.prepare(
            tenant_id=tenant_id,
            actor_subject_id=actor_subject_id,
            payload={**payload, "expected_snapshot_hash": summary.snapshot_hash},
        )
        if (
            current.summary != summary
            or current.context.authorization.revision_hash != auth.revision_hash
        ):
            raise PayrollAttendanceError(
                "HR_PAYROLL_AUTHORITY_CHANGED",
                "Source or current authority changed during signing",
                409,
            )
        if self.clock().timestamp() >= claims.exp:
            raise PayrollAttendanceError(
                "HR_PAYROLL_DELIVERY_EXPIRED",
                "Signed delivery expired before release",
                503,
            )
        return delivery


def build_signed_payroll_service(environ, reader):
    admission = load_payroll_key_admission(
        environ, prefix="NEX_HR_PAYROLL_KEY_ADMISSION"
    )
    if admission is None or reader is None:
        return None
    signer = build_transit_signing_provider(
        environ, credential_prefix="NEX_HR_PAYROLL_TRANSIT", require_dedicated=True
    )
    return SignedPayrollAttendanceService(reader, admission, signer)
