#!/usr/bin/env python3
"""Reuse canonical installed acceptance for HR trust/readiness, without providers."""

import argparse
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/_shared"), str(ROOT / "scripts/deployment")]

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w80_ca00m9_installed_administration as administration
from nex_oa.service_principals import OaServicePrincipalError
from nex_runtime import issue_mock_service_token, load_env_file
from nex_runtime.canonical_platform_trust import CANONICAL_PLATFORM_TRUST_GRANTS
from nex_runtime.demo_database import CURRENT_PLATFORM_DEVELOPMENT_DATABASE_TARGETS

EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9F_INSTALLED"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00za9f-installed-trust.json"
HOSTS = {
    "nex-oa": "oa.nex-staging.test",
    "nex-eos": "eos.nex-staging.test",
    "nex-hr": "hr.nex-staging.test",
    "nex-ae-api": "ae-api.nex-staging.test",
}
REQUIRED_ROUTES = {
    "nex-eos": {
        "/internal/v1/hr/workforce:resolve",
        "/internal/v1/hr/attendance-roster:resolve",
        "/internal/v1/hr/attendance-context:resolve",
        "/internal/v1/hr/approval-effects/{effect_id}",
    },
    "nex-hr": {
        "/internal/v1/approval-effects",
        "/internal/v1/attendance-periods:preview-close",
        "/internal/v1/attendance-periods:close",
        "/internal/v1/attendance-periods:reopen",
        "/internal/v1/attendance-projections/context",
    },
    "nex-ae-api": {
        "/api/v1/hr/attendance/context",
        "/api/v1/hr/attendance/periods:preview-close",
        "/api/v1/hr/attendance/periods:close",
        "/api/v1/hr/attendance/periods:reopen",
    },
}


def current_test_databases():
    return tuple(
        (
            target.service_id,
            target.database_env,
            target.database_env.replace("_DATABASE_URL", "_TEST_DATABASE_URL"),
            target.expected_database_name.removesuffix("_dev") + "_test",
            target.expected_role_name,
        )
        for target in CURRENT_PLATFORM_DEVELOPMENT_DATABASE_TARGETS
    )


def require(condition, code):
    if not condition:
        raise RuntimeError(code)


def wait_for_hr_readiness(ca, *, timeout_seconds=60):
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        status, ready = installed._https_json(HOSTS["nex-hr"], "/ready", ca_file=ca)
        checks = {row["name"]: row for row in ready.get("checks", [])}
        check = checks.get("hr_authenticated_owner_dependencies", {})
        if (
            status == 200
            and ready.get("readiness_status") == "READY"
            and check.get("ok") is True
            and check.get("installed_runtime") is True
        ):
            return
        time.sleep(0.5)
    raise RuntimeError("HR_AUTHENTICATED_READINESS_TIMED_OUT")


def verify_installed_owners(values):
    runtime_dir = values["runtime_dir"]
    materials = values["materials"]
    ca = runtime_dir / "tls/platform-ca.crt"
    wait_for_hr_readiness(ca)

    def exchange(owner, audience, scopes):
        material = materials[owner]
        return installed._https_json(
            HOSTS["nex-oa"],
            "/api/v1/auth/service-token",
            ca_file=ca,
            method="POST",
            body={
                "grant_type": "client_credentials",
                "credential_id": material.credential_id,
                "client_secret": material.client_secret,
                "audience": audience,
                "scope": " ".join(scopes),
            },
        )

    claims_verified = []
    for owner, audience in (
        ("nex-hr", "nex-oa"),
        ("nex-hr", "nex-eos"),
        ("nex-eos", "nex-hr"),
        ("nex-ae-api", "nex-hr"),
    ):
        grant = next(
            g
            for g in CANONICAL_PLATFORM_TRUST_GRANTS
            if g.owner == owner and g.audience == audience
        )
        status, issued = exchange(owner, audience, grant.scopes)
        require(
            status == 200 and isinstance(issued.get("access_token"), str),
            "SIGNED_EXCHANGE_FAILED",
        )
        status, receipt = installed._https_json(
            HOSTS[audience],
            "/internal/v1/auth/service-claim/active",
            ca_file=ca,
            method="POST",
            headers={"Authorization": "Bearer " + issued["access_token"]},
        )
        claims = receipt.get("claims", {})
        require(
            status == 200
            and receipt.get("service_id") == audience
            and receipt.get("claim_status") == "ACTIVE"
            and claims.get("service_id") == owner
            and claims.get("audience") == audience
            and claims.get("token_kind") == "SIGNED"
            and claims.get("introspection_status") == "ACTIVE"
            and set(claims.get("scopes", [])) == set(grant.scopes),
            "SIGNED_CLAIM_BINDING_FAILED",
        )
        claims_verified.append(
            {"owner": owner, "audience": audience, "active": True, "signed": True}
        )
    status, _ = exchange("nex-wc", "nex-hr", ("service:call",))
    require(status == 403, "RETIRED_WC_HR_AUDIENCE_ACCEPTED")
    status, _ = exchange("nex-hr", "nex-eos", ("service:call", "organization:admin"))
    require(status == 403, "UNGRANTED_OWNER_SCOPE_ACCEPTED")
    forged = issue_mock_service_token(
        service_id="nex-eos",
        audience="nex-hr",
        scopes=("service:call", "hr:approval-effect:write"),
    ).access_token
    status, _ = installed._https_json(
        HOSTS["nex-hr"],
        "/internal/v1/auth/service-claim",
        ca_file=ca,
        headers={"Authorization": "Bearer " + forged},
    )
    require(status == 401, "MOCK_TOKEN_ACCEPTED_BY_INSTALLED_HR")
    for owner, routes in REQUIRED_ROUTES.items():
        status, spec = installed._https_json(HOSTS[owner], "/openapi.json", ca_file=ca)
        require(
            status == 200 and routes.issubset(spec.get("paths", {})),
            "INSTALLED_OWNER_ROUTE_MISSING",
        )
    status, ready = installed._https_json(HOSTS["nex-hr"], "/ready", ca_file=ca)
    checks = {row["name"]: row for row in ready.get("checks", [])}
    check = checks.get("hr_authenticated_owner_dependencies", {})
    require(
        status == 200
        and ready.get("readiness_status") == "READY"
        and check.get("ok") is True
        and check.get("installed_runtime") is True,
        "HR_AUTHENTICATED_READINESS_FAILED",
    )
    return {
        "status": "PASS",
        "signed_claims": claims_verified,
        "retired_wc_audience_denied": True,
        "ungranted_owner_scope_denied": True,
        "mock_denied": True,
        "owner_routes_present": True,
        "hr_installed_readiness": True,
        "provider_contacted": False,
        "token_values_included": False,
        "secret_included": False,
    }


def verify_dependency_recovery(values):
    ca = values["runtime_dir"] / "tls/platform-ca.crt"
    env = values["runtime_env"]
    installed._compose(env, root=ROOT, arguments=("stop", "nex-eos"))
    try:
        status, ready = installed._https_json(HOSTS["nex-hr"], "/ready", ca_file=ca)
        require(
            status == 503 and ready.get("readiness_status") == "NOT_READY",
            "HR_ACCEPTED_UNAVAILABLE_EOS",
        )
        status, live = installed._https_json(HOSTS["nex-hr"], "/health", ca_file=ca)
        require(
            status == 200 and live.get("health_status") == "HEALTHY",
            "HR_LIVENESS_DEPENDS_ON_EOS",
        )
    finally:
        installed._compose(
            env,
            root=ROOT,
            arguments=("up", "-d", "--wait", "--wait-timeout", "90", "nex-eos"),
        )
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        status, ready = installed._https_json(HOSTS["nex-hr"], "/ready", ca_file=ca)
        if status == 200 and ready.get("readiness_status") == "READY":
            return {
                "owner_stop_denied_readiness": True,
                "liveness_preserved": True,
                "readiness_recovered": True,
            }
        time.sleep(0.5)
    raise RuntimeError("HR_OWNER_RECOVERY_TIMED_OUT")


def run_acceptance(
    env,
    *,
    execute=False,
    image_report=installed.DEFAULT_IMAGE_REPORT,
    ae_image_report=installed.DEFAULT_AE_IMAGE_REPORT,
):
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {
            "status": "NOT_EXECUTED",
            "executed": False,
            "provider_contacted": False,
        }
    project = "nex-platform-hr-admission-" + secrets.token_hex(6)
    env = {**env, "NEX_CANONICAL_PLATFORM_COMPOSE_PROJECT": project}
    runtime_env, isolation = administration._prepare_test_database_isolation(
        env,
        schema_prefix="w80_ca00za9f",
        evidence_schema_version="mybee_w80_ca00za9f_test_databases.v1",
        test_databases=current_test_databases(),
    )
    result = None
    try:

        def initial(**values):
            proof = verify_installed_owners(values)
            proof["dependency_recovery"] = verify_dependency_recovery(values)
            return proof

        result = installed.execute_canonical_platform_acceptance(
            runtime_env,
            root=ROOT,
            image_report_path=image_report,
            ae_image_report_path=ae_image_report,
            additional_services=("nex-hr",),
            database_targets=isolation["targets"],
            database_profile="test",
            restart_services=(
                "nex-oa",
                "nex-ae-api",
                "nex-wc",
                "nex-eos",
                "nex-hr",
                *installed.CURRENT_DOMAIN_PROCESSES,
            ),
            live_hook=initial,
            post_restart_hook=lambda **values: verify_installed_owners(values),
        )
        result = {
            **result,
            "schema_version": "mybee_w80_ca00za9f_installed_trust.v1",
            "slice": "W80-CA00Z-A.9F",
            "executed": True,
            "test_database_set": isolation["evidence"],
            "parent_a9_installed_acceptance": "NOT_GRANTED",
            "stage_b_entry": "BLOCK",
        }
    except Exception as exc:  # noqa: BLE001 - retain cleanup evidence without private error text
        result = {
            "status": "FAIL",
            "failure_type": type(exc).__name__,
            "executed": True,
            "provider_contacted": False,
            "secret_included": False,
            "parent_a9_installed_acceptance": "NOT_GRANTED",
        }
        if isinstance(exc, OaServicePrincipalError):
            result["failure_code"] = exc.error_code
    finally:
        cleanup = administration._drop_isolated_schemas(isolation["handles"])
        cleanup["docker"] = docker_residue(project)
        cleanup["zero_residue"] = (
            cleanup["zero_residue"] and cleanup["docker"]["zero_residue"]
        )
        if result is not None:
            result["cleanup"] = cleanup
        require(cleanup["zero_residue"], "TEST_SCHEMA_RESIDUE")
    return result


def docker_residue(project):
    counts = {}
    for kind, command in (
        ("containers", ["docker", "ps", "-aq"]),
        ("volumes", ["docker", "volume", "ls", "-q"]),
        ("networks", ["docker", "network", "ls", "-q"]),
    ):
        observed = subprocess.run(
            [*command, "--filter", f"label=com.docker.compose.project={project}"],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
        counts[kind] = len(observed.stdout.split())
    return {**counts, "zero_residue": not any(counts.values())}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument(
        "--image-report", type=Path, default=installed.DEFAULT_IMAGE_REPORT
    )
    parser.add_argument(
        "--ae-image-report", type=Path, default=installed.DEFAULT_AE_IMAGE_REPORT
    )
    parser.add_argument("--report", type=Path, default=REPORT)
    args = parser.parse_args()
    if args.env_file:
        load_env_file(args.env_file)
    try:
        result = run_acceptance(
            dict(os.environ),
            execute=args.execute,
            image_report=args.image_report,
            ae_image_report=args.ae_image_report,
        )
    except Exception as exc:  # noqa: BLE001 - public failures must not expose credential details
        result = {
            "status": "FAIL",
            "failure_type": type(exc).__name__,
            "executed": True,
            "secret_included": False,
            "parent_a9_installed_acceptance": "NOT_GRANTED",
        }
    installed._write_report(args.report, result)
    print("mybee_w80_ca00za9f_installed_trust=" + result["status"].lower())
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
