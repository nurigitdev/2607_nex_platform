"""Operator-only enrollment of public HR-purpose Transit metadata, not runtime."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/_shared"), str(ROOT / "services/nex-oa")]

from nex_oa.openbao_transit_keys import OpenBaoTransitKeyProvisioner
from nex_runtime.hr_payroll_attestation import HrPayrollKeyAdmission, HrPayrollPublicJwk
from nex_runtime.openbao_secret_resolver import (
    UrllibOpenBaoTransport,
    load_openbao_client_settings,
)
from nex_runtime.semantic_hashes import sha256_text


def admit_key(
    provisioner,
    *,
    key_name,
    key_version,
    kid,
    oa_jwks,
    now,
    verify_until,
    previous=None,
):
    if not key_name.startswith("hr-payroll-attendance-"):
        raise ValueError("Dedicated HR-purpose key name is required")
    excluded = [
        HrPayrollPublicJwk.model_validate(k).fingerprint for k in oa_jwks["keys"]
    ]
    if not excluded:
        raise ValueError("OA public key exclusion evidence is required")
    projected = provisioner.project_key_version(
        key_name, key_version=key_version, key_id=kid
    )
    keys = []
    if previous is not None:
        for key in previous.keys:
            keys.append(
                {
                    **key.model_dump(mode="json"),
                    "state": "VERIFY_ONLY" if key.state == "ACTIVE" else key.state,
                    "verify_until": min(
                        key.verify_until, now + timedelta(seconds=60)
                    ).isoformat(),
                }
            )
    keys.append(
        {
            "kid": kid,
            "state": "ACTIVE",
            "custody_ref": projected.custody_reference,
            "public_jwk": projected.public_jwk,
            "verify_from": now.isoformat(),
            "verify_until": verify_until.isoformat(),
        }
    )
    return HrPayrollKeyAdmission.model_validate(
        {
            "schema_version": "hr.payroll-attendance-key-admission.v1",
            "purpose": "HR.PAYROLL_ATTENDANCE.GET",
            "issuer": "nex-hr",
            "audience": "nex-ae-api",
            "active_kid": kid,
            "keys": keys,
            "excluded_key_fingerprints": excluded,
        }
    )


def signing_policy(key_name):
    if not key_name.startswith("hr-payroll-attendance-") or any(
        c not in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in key_name
    ):
        raise ValueError("Dedicated HR-purpose key name is invalid")
    return f'path "transit/sign/{key_name}/sha2-256" {{ capabilities = ["update"] }}\n'


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--key-name", required=True)
    parser.add_argument("--key-version", type=int, required=True)
    parser.add_argument("--kid", required=True)
    parser.add_argument("--oa-jwks", type=Path, required=True)
    parser.add_argument("--oa-jwks-sha256", required=True)
    parser.add_argument("--verify-until", required=True)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    signing_policy(args.key_name)
    raw = args.oa_jwks.read_text()
    if "sha256:" + sha256_text(raw) != args.oa_jwks_sha256:
        raise ValueError("OA exclusion evidence digest differs")
    env = dict(os.environ)
    for suffix in ("ROLE_ID_FILE", "SECRET_ID_FILE"):
        env["NEX_OPENBAO_" + suffix] = env["NEX_HR_PAYROLL_PROVISIONING_" + suffix]
    settings = load_openbao_client_settings(env)
    provisioner = OpenBaoTransitKeyProvisioner.authenticate(
        UrllibOpenBaoTransport(
            settings.address,
            ca_certificate_file=settings.ca_certificate_file,
            timeout_seconds=settings.timeout_seconds,
        ),
        role_id=settings.role_id,
        secret_id=settings.secret_id,
    )
    try:
        admission = admit_key(
            provisioner,
            key_name=args.key_name,
            key_version=args.key_version,
            kid=args.kid,
            oa_jwks=json.loads(raw),
            now=datetime.now(UTC),
            verify_until=datetime.fromisoformat(args.verify_until),
            previous=HrPayrollKeyAdmission.model_validate_json(
                args.previous.read_text()
            )
            if args.previous
            else None,
        )
    finally:
        provisioner.close()
    value = admission.model_dump_json(indent=2) + "\n"
    with args.output.open("x") as stream:
        stream.write(value)
    args.output.chmod(0o600)
    print("hr_payroll_key_admission=pass digest=sha256:" + sha256_text(value))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
