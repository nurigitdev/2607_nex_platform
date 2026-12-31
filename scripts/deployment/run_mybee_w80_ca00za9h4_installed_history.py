#!/usr/bin/env python3
"""Signed installed history admission; reuse canonical and G product commands."""

import argparse
import os
import re
import secrets
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ("services/_shared", "scripts/deployment")]

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w80_ca00m9_installed_administration as administration
import run_mybee_w80_ca00za9f_installed_trust as trust
import run_mybee_w80_ca00za9g_installed_product_entry as entry
from nex_runtime import load_env_file, psycopg_database_url
from nex_runtime.diagnostic_evidence import (
    DiagnosticEvidencePolicy,
    write_diagnostic_evidence_manifest,
)
from nex_runtime.hr_historical_authority_contracts import HrHistoricalRosterAuthority
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9H4_INSTALLED"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00za9h4-installed-history.json"
RUNNER = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9h4History.mjs"


def build_profile(project):
    config = entry.build_profile(project)
    config.update(
        custodian_user="HISTORY-CUSTODIAN",
        reviewer_user="HISTORY-REVIEWER",
        other_tenant_id="OTHER-" + project,
        history_title="Installed historical workforce review",
        source_ref="synthetic-input:" + project,
        screenshot_dir=str(ROOT / "reports/mybee" / ("w80-ca00za9h4-" + project)),
        screenshot_names={
            "003_attendance-product-review.png": "008_attendance-product-review.png",
            "004_attendance-month-closed.png": "009_attendance-month-closed.png",
            "005_attendance-after-restart.png": "010_attendance-after-restart.png",
        },
    )
    config.update(
        {
            key: str(uuid4())
            for key in (
                "custodian_command_id",
                "reviewer_command_id",
                "custodian_membership_id",
                "reviewer_membership_id",
                "reviewer_position_id",
                "reviewer_assignment_id",
                "history_definition_id",
                "history_document_id",
                "rejected_document_id",
                "correction_document_id",
            )
        }
    )
    return config


def public_inventory(env):
    evidence = {}
    for owner, _runtime, variable, _database, _role in trust.current_test_databases():
        with psycopg.connect(psycopg_database_url(env[variable])) as connection:
            connection.read_only = True
            tables = [
                row[0]
                for row in connection.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
                )
            ]
            counts = {
                name: connection.execute(
                    sql.SQL("SELECT count(*) FROM public.{}").format(
                        sql.Identifier(name)
                    )
                ).fetchone()[0]
                for name in tables
            }
            indexes = list(
                connection.execute(
                    "SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='public' ORDER BY tablename,indexname"
                )
            )
            triggers = list(
                connection.execute(
                    "SELECT c.relname,t.tgname,pg_get_triggerdef(t.oid) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND NOT t.tgisinternal ORDER BY c.relname,t.tgname"
                )
            )
            versions = (
                list(
                    connection.execute(
                        "SELECT version FROM public.schema_migrations ORDER BY version"
                    )
                )
                if "schema_migrations" in tables
                else []
            )
            evidence[owner] = semantic_sha256_hash_ref(
                {
                    "counts": counts,
                    "indexes": indexes,
                    "triggers": triggers,
                    "migrations": versions,
                }
            )
    return evidence


def row_snapshot(url, tenant, tables):
    result = {}
    with psycopg.connect(psycopg_database_url(url)) as connection:
        connection.read_only = True
        for table in tables:
            rows = [
                row[0]
                for row in connection.execute(
                    sql.SQL(
                        "SELECT to_jsonb(t) FROM {} t WHERE tenant_id=%s ORDER BY to_jsonb(t)::text"
                    ).format(sql.Identifier(table)),
                    (tenant,),
                )
            ]
            result[table] = {
                "count": len(rows),
                "digest": semantic_sha256_hash_ref(rows),
            }
    return result


def native_snapshot(url, tenant):
    return row_snapshot(
        url, tenant, ("eos_org_unit_history", "eos_org_membership_history")
    )


def close_snapshot(url, tenant):
    return row_snapshot(
        url,
        tenant,
        ("hr_attendance_period_close", "hr_monthly_attendance_capacity_snapshot"),
    )


def signed_workforce_response(values, config):
    material = values["materials"]["nex-hr"]
    ca = values["runtime_dir"] / "tls/platform-ca.crt"
    status, token = installed._https_json(
        trust.HOSTS["nex-oa"],
        "/api/v1/auth/service-token",
        ca_file=ca,
        method="POST",
        body={
            "grant_type": "client_credentials",
            "credential_id": material.credential_id,
            "client_secret": material.client_secret,
            "audience": "nex-eos",
            "scope": "service:call organization:attendance:resolve",
        },
    )
    trust.require(
        status == 200 and isinstance(token.get("access_token"), str),
        "HR_HISTORY_SIGNED_EXCHANGE_FAILED",
    )
    status, payload = installed._https_json(
        trust.HOSTS["nex-eos"],
        "/internal/v1/hr/attendance-roster:resolve",
        ca_file=ca,
        method="POST",
        headers={
            "Authorization": "Bearer " + token["access_token"],
            "X-NeX-Tenant-Id": config["tenant_id"],
            "X-NeX-Subject-Id": config["hr_user"],
        },
        body={
            "company_id": config["company_id"],
            "scope_kind": "COMPANY",
            "action": "hr:attendance:review",
            "period_start": config["period_start"],
            "period_end": config["period_end"],
        },
    )
    return status, payload


def signed_workforce_denial(values, config, expected_status, expected_code):
    status, payload = signed_workforce_response(values, config)
    trust.require(
        status == expected_status and payload.get("error_code") == expected_code,
        "HR_HISTORY_SIGNED_OWNER_DENIAL_DIFFERED",
    )
    return {"status": status, "error_code": expected_code, "signed": True}


def signed_workforce(values, config):
    status, payload = signed_workforce_response(values, config)
    trust.require(status == 200, "HR_HISTORY_SIGNED_OWNER_RECEIPT_DENIED")
    receipt = HrHistoricalRosterAuthority.model_validate(payload)
    now = datetime.now(UTC)
    trust.require(
        receipt.authorization.checked_at <= now + timedelta(seconds=5)
        and receipt.authorization.expires_at > now
        and receipt.authorization.expires_at - receipt.authorization.checked_at
        <= timedelta(seconds=60),
        "HR_HISTORY_OWNER_RECEIPT_STALE",
    )
    trust.require(
        receipt.history_complete
        and receipt.period_complete
        and receipt.tenant_id == config["tenant_id"]
        and str(receipt.company_id) == config["company_id"]
        and receipt.actor_subject_id == config["hr_user"],
        "HR_HISTORY_OWNER_BINDING_DIFFERED",
    )
    trust.require(
        {person.employee_ref for person in receipt.items}
        == set(config.get("history_population_subject_ids", [config["hr_user"]])),
        "HR_HISTORY_ROSTER_DIFFERED",
    )
    trust.require(
        config["expected_admission_hash"]
        in {proof.admission_hash for proof in receipt.source_admissions},
        "HR_HISTORY_SOURCE_PROOF_MISSING",
    )
    return {
        "schema_version": receipt.schema_version,
        "source_hash": receipt.source_hash,
        "history_complete": True,
        "period_complete": True,
        "employee_count": len(receipt.items),
        "signed": True,
    }


def collect_diagnostics(values, project, forbidden):
    directory = ROOT / "reports/private" / project
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.chmod(0o700)
    statuses = {}
    for service in (
        *installed.CANONICAL_PLATFORM_OWNERS,
        *installed.CURRENT_DOMAIN_PROCESSES,
    ):
        reply = installed._compose(
            values["runtime_env"],
            root=ROOT,
            arguments=("logs", "--no-color", "--timestamps", service),
            check=False,
        )
        content = reply.stdout
        for secret in sorted(forbidden, key=len, reverse=True):
            if secret:
                content = content.replace(secret, "<redacted>")
        content = re.sub(r"Bearer\s+[^\s\"']+", "Bearer <redacted>", content)
        content = re.sub(
            r"(postgres(?:ql)?(?:\+\w+)?://)[^\s@]+@", r"\1<redacted>@", content
        )
        path = directory / (service + ".log")
        path.write_text(content)
        path.chmod(0o600)
        statuses[service] = reply.returncode
    identifier = installed._compose(
        values["runtime_env"],
        root=ROOT,
        arguments=("ps", "--quiet", "nex-ae-api"),
        check=False,
    ).stdout.strip()
    copied = False
    if re.fullmatch(r"[a-f0-9]{12,64}", identifier):
        copied = (
            subprocess.run(
                [
                    "docker",
                    "cp",
                    f"{identifier}:/var/lib/nex-platform/diagnostics/{project}/.",
                    str(directory),
                ],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            ).returncode
            == 0
        )
    for path in directory.rglob("*"):
        if path.is_file():
            path.chmod(0o600)
            installed._assert_redacted({"content": path.read_text()}, set(forbidden))
    policy = DiagnosticEvidencePolicy.from_environment(
        {
            "NEX_DIAGNOSTIC_EVIDENCE_MODE": "LIVE_JOURNEY",
            "NEX_DIAGNOSTIC_EVIDENCE_ROOT": str(directory.parent),
            "NEX_DIAGNOSTIC_EVIDENCE_SESSION_ID": project,
            "NEX_DIAGNOSTIC_EVIDENCE_INCLUDE_RAW": "true",
        }
    )
    manifest = write_diagnostic_evidence_manifest(
        policy,
        metadata={
            "scope": "SIGNED_HISTORICAL_WORKFORCE_NOT_AGENT_PLANNING",
            "copied_api_evidence": copied,
        },
    )
    trust.require(copied, "HR_HISTORY_DIAGNOSTIC_SOURCE_UNAVAILABLE")
    return {
        "relative_path": directory.relative_to(ROOT).as_posix(),
        "manifest_sha256": manifest["manifest_sha256"],
        "service_status": statuses,
        "copied_api_evidence": copied,
        "agent_pipeline_exercised": False,
        "secrets_forbidden": True,
    }


def run_acceptance(
    env,
    *,
    execute=False,
    image_report=installed.DEFAULT_IMAGE_REPORT,
    ae_image_report=installed.DEFAULT_AE_IMAGE_REPORT,
    profile_builder=None,
    before_history_snapshot_hook=None,
    after_initial_close_hook=None,
    after_setup_hook=None,
    after_restart_hook=None,
    after_history_hook=None,
    runtime_provisioning_hook=None,
):
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {
            "status": "SOURCE_ADMITTED",
            "executed": False,
            "provider_contacted": False,
            "parent_a9_installed_acceptance": "NOT_GRANTED",
        }
    project = "nex-hr-history-" + secrets.token_hex(6)
    config = (profile_builder or build_profile)(project)
    passwords = {
        actor: secrets.token_urlsafe(28)
        for actor in ("platform", "admin", "hr", "custodian", "reviewer")
    }
    env = {
        **env,
        "NEX_CANONICAL_PLATFORM_COMPOSE_PROJECT": project,
        "NEX_AE_WEB_TENANT_ID": "platform-home",
        "NEX_DIAGNOSTIC_EVIDENCE_MODE": "LIVE_JOURNEY",
        "NEX_DIAGNOSTIC_EVIDENCE_SESSION_ID": project,
        "NEX_DIAGNOSTIC_EVIDENCE_INCLUDE_RAW": "true",
        **{
            f"NEX_HR_HISTORY_{actor.upper()}_PASSWORD": value
            for actor, value in passwords.items()
        },
    }
    before = public_inventory(env)
    isolation, result, state = None, None, {}
    try:
        runtime_env, isolation = administration._prepare_test_database_isolation(
            env,
            schema_prefix="w80_ca00za9h4",
            evidence_schema_version="mybee_w80_ca00za9h4_test_databases.v1",
            test_databases=trust.current_test_databases(),
        )
        with TemporaryDirectory(prefix="nex-hr-history-") as private:
            profile = Path(private) / "profile.json"

            def phase(name, actor, *, history=False):
                proof = entry.browser_phase(
                    env,
                    config,
                    profile,
                    name,
                    passwords[actor],
                    **({"runner": RUNNER} if history else {}),
                )
                installed._assert_redacted(proof, set(passwords.values()))
                if "screen_sequence_start" in config:
                    config["screen_sequence_start"] += len(proof.get("screenshots", []))
                return proof

            def initial(**values):
                values["owned_database_namespaces"] = {
                    target.target.service_id: handle["schema_name"]
                    for target, handle in zip(
                        isolation["targets"], isolation["handles"], strict=True
                    )
                }
                proofs = {"trust": trust.verify_installed_owners(values)}
                urls = values["urls"]
                administration._seed_platform_administrator(
                    urls["nex-oa"],
                    tenant_id="platform-home",
                    subject_id=config["platform_user"],
                    employee_id=config["platform_user"],
                    password=passwords["platform"],
                )
                proofs["platform"] = phase("platform", "platform")

                def credential(actor):
                    administration._seed_existing_subject_credential(
                        urls["nex-oa"],
                        tenant_id=config["tenant_id"],
                        subject_id=config[actor + "_user"],
                        employee_id=config[actor + "_user"],
                        password=passwords[actor],
                        display_name={
                            "admin": "Tenant Administrator",
                            "hr": "Attendance Setup Administrator",
                            "custodian": "과거자료 담당자",
                            "reviewer": "독립 검토자",
                        }[actor],
                    )

                credential("admin")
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
                proofs["provision"] = phase("provision", "admin")
                proofs["history_actors"] = phase(
                    "provision-history", "admin", history=True
                )
                for actor in ("hr", "custodian", "reviewer"):
                    credential(actor)
                if before_history_snapshot_hook is not None:
                    proofs["population_supplement"] = before_history_snapshot_hook(
                        values=values, config=config, passwords=passwords,
                        profile=profile, environ=env,
                    )
                state["native"] = native_snapshot(urls["nex-eos"], config["tenant_id"])
                proofs["missing_history"] = signed_workforce_denial(
                    values, config, 404, "HISTORICAL_ORGANIZATION_NOT_EFFECTIVE"
                )
                proofs["history_approval"] = phase(
                    "history-approve", "custodian", history=True
                )
                config.update(
                    expected_admission_hash=proofs["history_approval"][
                        "admission_hash"
                    ],
                    history_definition_version=proofs["history_approval"][
                        "definition_version"
                    ],
                )
                state["workforce"] = signed_workforce(values, config)
                proofs["setup"] = phase("setup", "hr")
                config["expected_close_id"] = proofs["setup"]["close_id"]
                if "attendance_source_id" in proofs["setup"]:
                    config["attendance_source_id"] = proofs["setup"]["attendance_source_id"]
                if after_initial_close_hook is not None:
                    proofs["period_supplement"] = after_initial_close_hook(
                        values=values, config=config, passwords=passwords,
                        profile=profile, environ=env,
                    )
                state["closed"] = close_snapshot(urls["nex-hr"], config["tenant_id"])
                trust.require(
                    state["native"]
                    == native_snapshot(urls["nex-eos"], config["tenant_id"]),
                    "HR_HISTORY_NATIVE_MUTATED",
                )
                if after_setup_hook is not None:
                    proofs["supplement"] = after_setup_hook(
                        values=values, config=config, passwords=passwords,
                        profile=profile, environ=env,
                    )
                return {
                    "status": "PASS",
                    "public_commands": proofs,
                    "signed_workforce": state["workforce"],
                    "native_history": state["native"],
                    "closed_snapshot": state["closed"],
                }

            def restarted(**values):
                proof = {
                    "trust": trust.verify_installed_owners(values),
                    "restart": phase("restart", "hr"),
                }
                receipt = signed_workforce(values, config)
                trust.require(
                    receipt["source_hash"] == state["workforce"]["source_hash"],
                    "HR_HISTORY_RESTART_SOURCE_CHANGED",
                )
                if after_restart_hook is not None:
                    proof["supplement"] = after_restart_hook(
                        values=values, config=config, passwords=passwords,
                        profile=profile, environ=env,
                    )
                proof["history_recovery"] = phase(
                    "history-restart-rollback", "custodian", history=True
                )
                proof["retired_source"] = signed_workforce_denial(
                    values, config, 409, "HR_HISTORY_SOURCE_INACTIVE"
                )
                if after_history_hook is not None:
                    proof["post_history_supplement"] = after_history_hook(
                        values=values, config=config, passwords=passwords,
                        profile=profile, environ=env,
                    )
                trust.require(
                    state["native"]
                    == native_snapshot(values["urls"]["nex-eos"], config["tenant_id"]),
                    "HR_HISTORY_NATIVE_MUTATED",
                )
                trust.require(
                    state["closed"]
                    == close_snapshot(values["urls"]["nex-hr"], config["tenant_id"]),
                    "HR_HISTORY_CLOSED_SNAPSHOT_MUTATED",
                )
                return {
                    "status": "PASS",
                    "public_commands": proof,
                    "signed_workforce": receipt,
                    "closed_snapshot_unchanged": True,
                    "native_history_unchanged": True,
                }

            def finalized(**values):
                forbidden = set(passwords.values()) | set(values["urls"].values())
                state["diagnostics"] = collect_diagnostics(values, project, forbidden)
                return state["diagnostics"]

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
                finalization_hook=finalized,
                **({"runtime_provisioning_hook": runtime_provisioning_hook} if runtime_provisioning_hook is not None else {}),
            )
            result.update(
                schema_version="mybee_w80_ca00za9h4_installed_history.v1",
                executed=True,
                provider_contacted=False,
                test_database_set=isolation["evidence"],
                screenshot_dir=config["screenshot_dir"],
                parent_a9_installed_acceptance="NOT_GRANTED",
                stage_b_entry="BLOCK",
                g_reentry="GRANTED_FOR_SEPARATE_RECONCILIATION",
            )
    except Exception as error:  # noqa: BLE001 - cleanup and bounded failure receipt are mandatory
        message = str(error)
        for password in passwords.values():
            message = message.replace(password, "<redacted>")
        result = {
            "status": "FAIL",
            "executed": True,
            "failure_type": type(error).__name__,
            "failure_code": message
            if message.startswith(("HR_SETUP_", "HR_HISTORY_"))
            else "INSTALLED_EXECUTION_FAILED",
            "diagnostics": state.get("diagnostics"),
            "screenshot_dir": config["screenshot_dir"],
            "parent_a9_installed_acceptance": "NOT_GRANTED",
            "provider_contacted": False,
            "stage_b_entry": "BLOCK",
        }
    finally:
        cleanup = (
            administration._drop_isolated_schemas(isolation["handles"])
            if isolation
            else {"zero_residue": True}
        )
        cleanup["docker"] = trust.docker_residue(project)
        cleanup["public_snapshots_unchanged"] = public_inventory(env) == before
        cleanup["zero_residue"] = (
            cleanup["zero_residue"]
            and cleanup["docker"]["zero_residue"]
            and cleanup["public_snapshots_unchanged"]
        )
        if result is not None:
            result["cleanup"] = cleanup
        trust.require(cleanup["zero_residue"], "HR_HISTORY_TEST_RESIDUE")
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
    print("mybee_w80_ca00za9h4_installed_history=" + result["status"].lower())
    return int(result["status"] not in {"PASS", "SOURCE_ADMITTED"})


if __name__ == "__main__":
    raise SystemExit(main())
