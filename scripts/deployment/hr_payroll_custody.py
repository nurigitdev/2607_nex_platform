"""Operator-only HR purpose custody enrollment; never imported by HR runtime."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/_shared"), str(ROOT / "services/nex-oa")]

import yaml
from admit_hr_payroll_key import admit_key, signing_policy
from nex_oa.openbao_transit_keys import OpenBaoTransitKeyProvisioner
from nex_runtime.hr_payroll_attestation import HrPayrollKeyAdmission
from nex_runtime.s143_staging import OpenBaoAdminClient
from nex_runtime.semantic_hashes import sha256_text

KEY_NAME = "hr-payroll-attendance-main"
SIGNER_ROLE = "nex-hr-payroll-signer"
PROVISIONER_ROLE = "nex-hr-payroll-provisioner"


def _role(client, root_token, name, policy):
    client.request(
        "PUT",
        f"/v1/sys/policies/acl/{name}",
        token=root_token,
        payload={"policy": policy},
    )
    client.request(
        "POST",
        f"/v1/auth/approle/role/{name}",
        token=root_token,
        payload={
            "token_policies": [name],
            "token_ttl": "5m",
            "token_max_ttl": "10m",
            "secret_id_ttl": "24h",
            "secret_id_num_uses": 0,
        },
    )
    role = client.request(
        "GET", f"/v1/auth/approle/role/{name}/role-id", token=root_token
    )["data"]["role_id"]
    secret = client.request(
        "POST", f"/v1/auth/approle/role/{name}/secret-id", token=root_token, payload={}
    )["data"]["secret_id"]
    if not all(isinstance(value, str) and value.strip() for value in (role, secret)):
        raise ValueError("HR payroll custody credential is unavailable")
    return role, secret


def write_admission(runtime_dir, admission, *, generation):
    if type(generation) is not int or generation < 1:
        raise ValueError("Positive admission generation is required")
    directory = Path(runtime_dir) / "hr-payroll"
    directory.mkdir(mode=0o755, exist_ok=True)
    path = directory / f"admission-v{generation}.json"
    value = admission.model_dump_json(indent=2) + "\n"
    with path.open("x") as stream:
        stream.write(value)
    path.chmod(0o444)
    return {
        "NEX_HR_PAYROLL_KEY_ADMISSION_NAME": path.name,
        "NEX_HR_PAYROLL_KEY_ADMISSION_SHA256": "sha256:" + sha256_text(value),
    }


def write_metadata_only_proxy_config(root, runtime_dir):
    config = yaml.safe_load(
        (Path(root) / "deployment/compose/traefik/static.yaml").read_text()
    )
    config["accessLog"] = {
        "format": "json",
        "fields": {
            "defaultMode": "drop",
            "names": {
                key: "keep"
                for key in (
                    "StartUTC",
                    "Duration",
                    "DownstreamStatus",
                    "RouterName",
                    "ServiceName",
                    "RequestMethod",
                )
            },
            "headers": {"defaultMode": "drop"},
        },
    }
    path = Path(runtime_dir) / "hr-payroll/traefik-static.yaml"
    with path.open("x") as stream:
        yaml.safe_dump(config, stream, sort_keys=False)
    path.chmod(0o444)


def verify_signer_policy(client, runtime_dir):
    credentials = Path(runtime_dir) / "credentials"
    login = client.request(
        "POST",
        "/v1/auth/approle/login",
        payload={
            "role_id": (credentials / "hr-payroll-signer.role-id").read_text().strip(),
            "secret_id": (credentials / "hr-payroll-signer.secret-id")
            .read_text()
            .strip(),
        },
    )
    token = login["auth"]["client_token"]
    paths = [
        f"transit/sign/{KEY_NAME}/sha2-256",
        "transit/sign/oa-signing/sha2-256",
        f"transit/keys/{KEY_NAME}",
        f"transit/keys/{KEY_NAME}/rotate",
        "sys/policies/acl/nex-hr-payroll-signer",
    ]
    try:
        body = client.request(
            "POST", "/v1/sys/capabilities-self", token=token, payload={"paths": paths}
        )
        capabilities = body.get("data", body)
        if set(capabilities[paths[0]]) != {"update"} or any(
            capabilities[path] != ["deny"] for path in paths[1:]
        ):
            raise ValueError("HR payroll runtime custody privilege differs")
    finally:
        client.request("POST", "/v1/auth/token/revoke-self", token=token, payload={})
    return {
        "status": "PASS",
        "dedicated_sign_update_only": True,
        "oa_sign_metadata_rotation_policy_denied": True,
    }


def provision_payroll_custody(client, *, root_token, runtime_dir, oa_jwks, now=None):
    if (Path(runtime_dir) / "hr-payroll/admission-v1.json").exists() or any(
        (Path(runtime_dir) / "credentials" / name).exists()
        for name in (
            "hr-payroll-signer.role-id",
            "hr-payroll-signer.secret-id",
            "hr-payroll-provisioner.role-id",
            "hr-payroll-provisioner.secret-id",
        )
    ):
        raise ValueError(
            "Existing payroll custody requires explicit rotation, not reprovisioning"
        )
    now = now or datetime.now(UTC)
    # Installer bootstrap creates custody only; employee/OA business rights are separate.
    bootstrap = OpenBaoTransitKeyProvisioner(client, root_token)
    version = bootstrap.provision_rsa3072(KEY_NAME)
    runtime = _role(client, root_token, SIGNER_ROLE, signing_policy(KEY_NAME))
    operator = _role(
        client,
        root_token,
        PROVISIONER_ROLE,
        f'path "transit/keys/{KEY_NAME}" {{ capabilities = ["read"] }}\n'
        f'path "transit/keys/{KEY_NAME}/rotate" {{ capabilities = ["update"] }}\n',
    )
    credentials = Path(runtime_dir) / "credentials"
    for prefix, pair in (
        ("hr-payroll-signer", runtime),
        ("hr-payroll-provisioner", operator),
    ):
        for suffix, value in zip(("role-id", "secret-id"), pair, strict=True):
            path = credentials / f"{prefix}.{suffix}"
            with path.open("x") as stream:
                stream.write(value + "\n")
            # Compose file secrets are read-only mounts under a private installer directory.
            path.chmod(0o444)
    provisioner = OpenBaoTransitKeyProvisioner.authenticate(
        client, role_id=operator[0], secret_id=operator[1]
    )
    try:
        admission = admit_key(
            provisioner,
            key_name=KEY_NAME,
            key_version=version,
            kid=f"hr-payroll-attendance:v{version}",
            oa_jwks=oa_jwks,
            now=now,
            verify_until=now + timedelta(days=1),
        )
    finally:
        provisioner.close()
    env = write_admission(runtime_dir, admission, generation=1)
    return env, {
        "status": "PROVISIONED",
        "key_version": version,
        "key_name": KEY_NAME,
        "purpose": admission.purpose,
        "non_exportable": True,
        "private_material_exported": False,
        "oa_key_excluded": True,
        "runtime_policy": signing_policy(KEY_NAME),
        "automatic_human_grants": False,
        "admission_digest": env["NEX_HR_PAYROLL_KEY_ADMISSION_SHA256"],
    }


def rotate_payroll_custody(client, *, runtime_dir, oa_jwks, generation=2):
    directory = Path(runtime_dir)
    previous = HrPayrollKeyAdmission.model_validate_json(
        (directory / "hr-payroll" / f"admission-v{generation - 1}.json").read_text()
    )
    credentials = directory / "credentials"
    provisioner = OpenBaoTransitKeyProvisioner.authenticate(
        client,
        role_id=(credentials / "hr-payroll-provisioner.role-id").read_text().strip(),
        secret_id=(credentials / "hr-payroll-provisioner.secret-id")
        .read_text()
        .strip(),
    )
    now = datetime.now(UTC)
    try:
        current = int(previous.keys[-1].custody_ref.rsplit("/", 1)[-1])
        version = provisioner.rotate_rsa3072(KEY_NAME, expected_current_version=current)
        admission = admit_key(
            provisioner,
            key_name=KEY_NAME,
            key_version=version,
            kid=f"hr-payroll-attendance:v{version}",
            oa_jwks=oa_jwks,
            now=now,
            verify_until=now + timedelta(days=1),
            previous=previous,
        )
    finally:
        provisioner.close()
    return write_admission(runtime_dir, admission, generation=generation), admission


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Explicit operator-only HR-purpose custody provisioning/rotation; no employee grants."
    )
    parser.add_argument(
        "--address",
        default=os.getenv("NEX_OPENBAO_ADDR"),
        required=not os.getenv("NEX_OPENBAO_ADDR"),
    )
    parser.add_argument("--ca-file", type=Path, required=True)
    parser.add_argument("--runtime-dir", type=Path, required=True)
    parser.add_argument("--oa-jwks", type=Path, required=True)
    parser.add_argument("--oa-jwks-sha256", required=True)
    parser.add_argument("--root-token-file", type=Path)
    parser.add_argument("--rotate", action="store_true")
    parser.add_argument("--generation", type=int, default=2)
    args = parser.parse_args(argv)
    raw = args.oa_jwks.read_text()
    if "sha256:" + sha256_text(raw) != args.oa_jwks_sha256:
        raise ValueError("OA public exclusion evidence digest differs")
    if (
        not args.runtime_dir.is_absolute()
        or not (args.runtime_dir / "credentials").is_dir()
    ):
        raise ValueError("Prepared absolute operator runtime directory is required")
    client = OpenBaoAdminClient(args.address, ca_certificate_file=args.ca_file)
    if args.rotate:
        if args.generation < 2:
            raise ValueError("Rotation admission generation must be at least two")
        env, admission = rotate_payroll_custody(
            client,
            runtime_dir=args.runtime_dir,
            oa_jwks=json.loads(raw),
            generation=args.generation,
        )
        proof = {
            "status": "ROTATED",
            "active_kid": admission.active_kid,
            "private_material_exported": False,
        }
    else:
        if args.root_token_file is None or args.root_token_file.is_symlink():
            raise ValueError(
                "Explicit private installer-root credential file is required"
            )
        env, proof = provision_payroll_custody(
            client,
            root_token=args.root_token_file.read_text().strip(),
            runtime_dir=args.runtime_dir,
            oa_jwks=json.loads(raw),
        )
        write_metadata_only_proxy_config(ROOT, args.runtime_dir)
        proof["signer_policy_acceptance"] = verify_signer_policy(
            client, args.runtime_dir
        )
    print(
        json.dumps(
            {"environment": env, "custody": proof, "automatic_human_grants": False},
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
