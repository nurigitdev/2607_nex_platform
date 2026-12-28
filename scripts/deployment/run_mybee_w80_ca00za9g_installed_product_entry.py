#!/usr/bin/env python3
"""Actual public AE commands over canonical Compose; no business DB seeding."""

import argparse
import json
import os
import secrets
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / p)
    for p in ("services/_shared", "services/nex-eos", "scripts/deployment")
]

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w80_ca00m9_installed_administration as administration
import run_mybee_w80_ca00za9f_installed_trust as trust
from nex_eos.tenant_business_foundation_profile import (
    load_tenant_business_foundation_profile,
)
from nex_runtime import load_env_file

EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9G_INSTALLED"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00za9g-installed-product-entry.json"
RUNNER = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9gHrSetup.mjs"


def browser_phase(env, config, profile_file, phase, password, *, runner=RUNNER):
    profile_file.write_text(json.dumps(config), encoding="utf-8")
    profile_file.chmod(0o600)
    result = subprocess.run(
        ["node", str(runner)],
        cwd=ROOT / "apps/nex-ae-web",
        env={
            **env,
            "NEX_HR_SETUP_PROFILE_FILE": str(profile_file),
            "NEX_HR_SETUP_PHASE": phase,
            "NEX_HR_SETUP_PASSWORD": password,
        },
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    try:
        proof = json.loads(result.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as exc:
        raise RuntimeError("HR_SETUP_BROWSER_RECEIPT_INVALID:" + phase) from exc
    if result.returncode or proof.get("status") != "PASS":
        receipt = Path(config["screenshot_dir"]) / (phase + "-failure-receipt.json")
        receipt.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        receipt.write_text(json.dumps(proof, indent=2), encoding="utf-8")
        receipt.chmod(0o600)
        # Browser errors contain only public path/status/typed error, never bodies.
        raise RuntimeError(
            "HR_SETUP_BROWSER_FAILED:"
            + phase
            + ":"
            + str(proof.get("error", "unknown"))
        )
    return proof


def build_profile(project):
    previous = datetime.now(ZoneInfo("Asia/Seoul")).date().replace(day=1) - timedelta(
        days=1
    )
    first = previous.replace(day=1)
    profile = load_tenant_business_foundation_profile(ROOT)
    return {
        "tenant_id": "G" + secrets.token_hex(2).upper()[:3],
        "company_code": "HRCO",
        "platform_user": "HR-ROOT",
        "admin_user": "HR-TENANT-ADMIN",
        "hr_user": "HR-SETUP-ADMIN",
        "period_start": first.isoformat(),
        "period_end": previous.isoformat(),
        "activation_time": datetime.now(UTC).isoformat(),
        "foundation_profile_id": profile.profile_id,
        "foundation_profile_digest": profile.profile_digest,
        "screenshot_dir": str(ROOT / "reports/mybee" / ("w80-ca00za9g-" + project)),
        **{
            key: str(uuid4())
            for key in (
                "tenant_command_id",
                "company_id",
                "foundation_id",
                "period_id",
                "org_id",
                "hr_user_command_id",
                "membership_id",
                "approval_policy_id",
                "calendar_operation_id",
                "close_operation_id",
                "definition_id",
            )
        },
    }


def run_acceptance(
    env,
    *,
    execute=False,
    image_report=installed.DEFAULT_IMAGE_REPORT,
    ae_image_report=installed.DEFAULT_AE_IMAGE_REPORT,
):
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {
            "status": "SOURCE_ADMITTED",
            "executed": False,
            "provider_contacted": False,
        }
    project = "nex-hr-product-entry-" + secrets.token_hex(6)
    env = {
        **env,
        "NEX_CANONICAL_PLATFORM_COMPOSE_PROJECT": project,
        "NEX_AE_WEB_TENANT_ID": "platform-home",
    }
    runtime_env, isolation = administration._prepare_test_database_isolation(
        env,
        schema_prefix="w80_ca00za9g",
        evidence_schema_version="mybee_w80_ca00za9g_test_databases.v1",
        test_databases=trust.current_test_databases(),
    )
    config = build_profile(project)
    passwords = {key: secrets.token_urlsafe(28) for key in ("platform", "admin", "hr")}
    state, result = {}, None
    try:
        with TemporaryDirectory(prefix="nex-hr-product-entry-") as private:
            profile_file = Path(private) / "profile.json"

            def initial(**values):
                trust_proof = trust.verify_installed_owners(values)
                urls = values["urls"]
                administration._seed_platform_administrator(
                    urls["nex-oa"],
                    tenant_id="platform-home",
                    subject_id=config["platform_user"],
                    employee_id=config["platform_user"],
                    password=passwords["platform"],
                )
                proofs = {
                    "platform": browser_phase(
                        env, config, profile_file, "platform", passwords["platform"]
                    )
                }
                administration._seed_existing_subject_credential(
                    urls["nex-oa"],
                    tenant_id=config["tenant_id"],
                    subject_id=config["admin_user"],
                    employee_id=config["admin_user"],
                    password=passwords["admin"],
                    display_name="Tenant Administrator",
                )
                values["runtime_env"]["NEX_AE_WEB_TENANT_ID"] = config["tenant_id"]
                installed._compose(
                    values["runtime_env"],
                    root=ROOT,
                    arguments=(
                        "up",
                        "-d",
                        "--force-recreate",
                        "--wait",
                        "--wait-timeout",
                        "120",
                        "nex-ae-web",
                    ),
                )
                proofs["provision"] = browser_phase(
                    env, config, profile_file, "provision", passwords["admin"]
                )
                administration._seed_existing_subject_credential(
                    urls["nex-oa"],
                    tenant_id=config["tenant_id"],
                    subject_id=config["hr_user"],
                    employee_id=config["hr_user"],
                    password=passwords["hr"],
                    display_name="Attendance Setup Administrator",
                )
                proofs["setup"] = browser_phase(
                    env, config, profile_file, "setup", passwords["hr"]
                )
                config["expected_close_id"] = proofs["setup"]["close_id"]
                state["proofs"] = proofs
                return {
                    "status": "PASS",
                    "signed_trust": trust_proof,
                    "public_commands": proofs,
                }

            def restarted(**values):
                return {
                    "status": "PASS",
                    "signed_trust": trust.verify_installed_owners(values),
                    "public_restart": browser_phase(
                        env, config, profile_file, "restart", passwords["hr"]
                    ),
                }

            result = installed.execute_canonical_platform_acceptance(
                runtime_env,
                root=ROOT,
                image_report_path=image_report,
                ae_image_report_path=ae_image_report,
                additional_services=("nex-hr", "nex-ae-web"),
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
                post_restart_hook=restarted,
            )
            result.update(
                schema_version="mybee_w80_ca00za9g_installed_product_entry.v1",
                executed=True,
                provider_contacted=False,
                parent_a9_installed_acceptance="NOT_GRANTED",
                stage_b_entry="BLOCK",
                test_database_set=isolation["evidence"],
            )
    except Exception as exc:  # noqa: BLE001 - retain bounded public failure and cleanup
        result = {
            "status": "FAIL",
            "executed": True,
            "failure_type": type(exc).__name__,
            "failure_code": str(exc)
            if str(exc).startswith("HR_SETUP_")
            else "INSTALLED_EXECUTION_FAILED",
            "provider_contacted": False,
            "secret_included": False,
            "parent_a9_installed_acceptance": "NOT_GRANTED",
        }
    finally:
        cleanup = administration._drop_isolated_schemas(isolation["handles"])
        cleanup["docker"] = trust.docker_residue(project)
        cleanup["zero_residue"] = (
            cleanup["zero_residue"] and cleanup["docker"]["zero_residue"]
        )
        if result is not None:
            result["cleanup"] = cleanup
        trust.require(cleanup["zero_residue"], "TEST_SCHEMA_RESIDUE")
    return result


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
    result = run_acceptance(
        dict(os.environ),
        execute=args.execute,
        image_report=args.image_report,
        ae_image_report=args.ae_image_report,
    )
    installed._write_report(args.report, result)
    print("mybee_w80_ca00za9g_installed_product_entry=" + result["status"].lower())
    return 0 if result["status"] in {"PASS", "SOURCE_ADMITTED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
