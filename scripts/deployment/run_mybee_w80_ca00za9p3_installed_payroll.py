"""Real HR-purpose custody and owner-scoped payroll read, without providers."""

import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ("services/_shared", "scripts/deployment")]

import run_mybee_w80_ca00za9h4_installed_history as history
from hr_payroll_custody import (
    provision_payroll_custody,
    rotate_payroll_custody,
    verify_signer_policy,
    write_admission,
    write_metadata_only_proxy_config,
)
from nex_oa.openbao_transit_keys import OpenBaoTransitKeyProvisioner
from nex_runtime import load_env_file
from nex_runtime.hr_payroll_attendance_contracts import HrPayrollAttendanceQuery
from nex_runtime.hr_payroll_attestation import (
    HrPayrollKeyAdmission,
    PayrollAttestationError,
    verify_payroll_delivery,
)
from nex_runtime.rs256_envelope import decode_rs256_envelope
from nex_runtime.s143_staging import OpenBaoAdminClient, S143StagingError
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref as digest
from run_mybee_w80_ca00za9n_installed_manager_review import observe_rows

EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9P3_INSTALLED"
RUNNER = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9p3Payroll.mjs"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00za9p3-installed-payroll.json"


def build_profile(project):
    config = history.build_profile(project)
    people = []
    for alias, name, profile in (
        ("payroll", "급여 근태 담당자", "ORDINARY_USER"),
        ("ordinary", "일반 근태 직원", "ORDINARY_USER"),
        ("manager", "급여 권한 없는 관리자", "ATTENDANCE_MANAGER"),
    ):
        subject = alias.upper() + "-" + uuid4().hex[:8]
        config[alias + "_user"] = subject
        people.append(
            {
                "alias": alias,
                "subject_id": subject,
                "display_name": name,
                "profile": profile,
                "command_id": str(uuid4()),
                "membership_id": str(uuid4()),
            }
        )
    config.update(
        payroll_people=people,
        payroll_group="payroll-" + uuid4().hex[:12],
        foreign_company_id=str(uuid4()),
        platform_tenant_id="platform-home",
        screen_sequence_start=1,
        reconcile_non_workdays=True,
        screenshot_dir=str(ROOT / "reports/mybee" / ("w80-ca00za9p3-" + project)),
        private_evidence_dir=str(ROOT / "reports/private" / project / "payroll-signed"),
    )
    return config


def browser_phase(config, profile, environ, phase, password):
    proof = history.entry.browser_phase(
        environ, config, profile, phase, password, runner=RUNNER
    )
    config["screen_sequence_start"] += len(proof.get("screenshots", []))
    return proof


def archive_public_custody(values, generation):
    project = values["runtime_env"]["NEX_CANONICAL_PLATFORM_COMPOSE_PROJECT"]
    directory = ROOT / "reports/private" / project / "payroll-custody"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    source = values["runtime_dir"] / "hr-payroll" / f"admission-v{generation}.json"
    destination = directory / source.name
    if destination.exists():
        raise ValueError("Preserve original public custody evidence")
    shutil.copyfile(source, destination)
    destination.chmod(0o600)
    return {
        "private_evidence_file": str(destination),
        "admission_generation": generation,
    }


def verify_signed_evidence(proof, admission, config):
    contents = json.loads(Path(proof["signed_evidence_file"]).read_text())
    summaries, tokens = [], []
    for value in contents.values():
        header, claims, _, _ = decode_rs256_envelope(value["attestation_jws"])
        query = HrPayrollAttendanceQuery.model_validate(
            {
                key: value["summary"][key]
                for key in ("company_id", "employee_ref", "period_start", "period_end")
            }
        )
        verified = verify_payroll_delivery(
            value,
            admission,
            tenant_id=config["tenant_id"],
            actor_subject_id=config["payroll_user"],
            query=query,
            nonce=claims["nonce"],
            now=datetime.fromisoformat(claims["observed_at"]),
        )
        summaries.append(verified.summary.model_dump(mode="json"))
        tokens.append(value["attestation_jws"])
        history.trust.require(
            header["kid"] == admission.active_kid, "HR_HISTORY_P3_WRONG_SIGNING_KEY"
        )
    history.trust.require(
        len(summaries) == 2 and summaries[0] == summaries[1] and tokens[0] != tokens[1],
        "HR_HISTORY_P3_SIGNED_REPLAY_DIFFERS",
    )
    return summaries[0]


def validate_owner_rows(rows, summary, config):
    require = history.trust.require
    require(
        [row["close_state"] for row in rows["closes"]]
        in (["CLOSED"], ["CLOSED", "REOPENED", "CLOSED"]),
        "HR_HISTORY_P3_CLOSE_SEQUENCE_DIFFERS",
    )
    close = rows["closes"][-1]
    snapshots = [
        row
        for row in rows["capacities"]
        if row["close_id"] == close["close_id"]
        and row["employee_ref"] == config["hr_user"]
    ]
    require(len(snapshots) == 1, "HR_HISTORY_P3_SNAPSHOT_AMBIGUOUS")
    source = snapshots[0]
    require(
        summary["close_id"] == close["close_id"]
        and summary["close_hash"] == close["semantic_hash"]
        and summary["snapshot_id"] == source["snapshot_id"]
        and summary["snapshot_hash"] == source["semantic_hash"]
        and summary["close_revision"] == close["revision"] == source["close_revision"],
        "HR_HISTORY_P3_SOURCE_LINEAGE_DIFFERS",
    )
    for field in (
        "scheduled_regular_minutes",
        "recognized_regular_work_minutes",
        "paid_non_project_minutes",
        "paid_leave_minutes",
        "approved_overtime_minutes",
    ):
        require(summary[field] == source[field], "HR_HISTORY_P3_PAYROLL_FACT_DIFFERS")
    require(
        summary["unpaid_classified_minutes"] == source["unpaid_absence_minutes"]
        and source["unresolved_minutes"] == 0,
        "HR_HISTORY_P3_CLASSIFIED_FACT_DIFFERS",
    )
    return {
        "status": "PASS",
        "read_only_observation": True,
        "row_set_hash": digest(rows),
        "day_count": len(rows["days"]),
        "close_count": len(rows["closes"]),
        "snapshot_count": len(rows["capacities"]),
        "summary_hash": summary["summary_hash"],
        "snapshot_hash": summary["snapshot_hash"],
    }


def inspect_metadata_only_evidence(directory):
    hits = {"nex-hr": 0, "nex-ae-api": 0}
    for path in Path(directory).rglob("*.jsonl"):
        for line in path.read_text().splitlines():
            row = json.loads(line)
            payload = row.get("payload", {})
            if payload.get("path") not in {
                "/internal/v1/payroll-attendance:resolve",
                "/api/v1/hr/attendance/payroll-summary",
            }:
                continue
            history.trust.require(
                set(payload)
                <= {
                    "method",
                    "path",
                    "response_status",
                    "duration_ms",
                    "payload_capture",
                }
                and payload.get("payload_capture") == "REDACTED_SENSITIVE_ROUTE",
                "HR_HISTORY_P3_PAYLOAD_LOG_DISCLOSURE",
            )
            owner = row.get("service_id") or row.get("owner")
            if owner in hits:
                hits[owner] += 1
    history.trust.require(
        all(hits.values()), "HR_HISTORY_P3_METADATA_LOG_EVIDENCE_MISSING"
    )
    return {
        "status": "PASS",
        "metadata_only_exchanges": hits,
        "payroll_payload_captured": False,
    }


def verify_custody_outage_and_recovery(values, config, admission):
    installed = history.installed
    material = values["materials"]["nex-ae-api"]
    ca = values["runtime_dir"] / "tls/platform-ca.crt"
    grant = next(
        item
        for item in history.trust.CANONICAL_PLATFORM_TRUST_GRANTS
        if item.owner == "nex-ae-api" and item.audience == "nex-hr"
    )
    status, exchanged = installed._https_json(
        history.trust.HOSTS["nex-oa"],
        "/api/v1/auth/service-token",
        ca_file=ca,
        method="POST",
        body={
            "grant_type": "client_credentials",
            "credential_id": material.credential_id,
            "client_secret": material.client_secret,
            "audience": "nex-hr",
            "scope": " ".join(grant.scopes),
        },
    )
    history.trust.require(status == 200, "HR_HISTORY_P3_REAL_SERVICE_EXCHANGE_FAILED")
    nonce = history.secrets.token_urlsafe(24)
    payload = {key: config[key] for key in ("company_id", "period_start", "period_end")}
    payload["employee_ref"] = config["hr_user"]

    def request():
        return installed._https_json(
            history.trust.HOSTS["nex-hr"],
            "/internal/v1/payroll-attendance:resolve",
            ca_file=ca,
            method="POST",
            body=payload,
            headers={
                "Authorization": "Bearer " + exchanged["access_token"],
                "X-NeX-Tenant-Id": config["tenant_id"],
                "X-NeX-Subject-Id": config["payroll_user"],
                "X-NeX-Payroll-Nonce": nonce,
            },
        )

    installed._compose(values["runtime_env"], root=ROOT, arguments=("stop", "openbao"))
    try:
        status, rejected = request()
        history.trust.require(
            status == 503
            and rejected.get("title") == "HR_PAYROLL_SIGNING_UNAVAILABLE"
            and "summary" not in rejected
            and "attestation_jws" not in rejected,
            "HR_HISTORY_P3_CUSTODY_OUTAGE_NOT_CLOSED",
        )
    finally:
        installed._compose(
            values["runtime_env"], root=ROOT, arguments=("up", "-d", "openbao")
        )
        admin = OpenBaoAdminClient(
            "https://127.0.0.1:8200",
            ca_certificate_file=values["runtime_dir"] / "tls/openbao-ca.crt",
        )
        deadline = time.monotonic() + 30
        while True:
            try:
                admin.request(
                    "PUT",
                    "/v1/sys/unseal",
                    payload={
                        "key": (values["runtime_dir"] / "admin/unseal-key")
                        .read_text()
                        .strip()
                    },
                )
                break
            except S143StagingError:
                if time.monotonic() >= deadline:
                    raise RuntimeError(
                        "HR_HISTORY_P3_CUSTODY_RECOVERY_FAILED"
                    ) from None
                time.sleep(0.5)
    status, recovered = request()
    history.trust.require(status == 200, "HR_HISTORY_P3_CUSTODY_RECOVERY_NOT_SIGNED")
    from datetime import UTC

    delivery = verify_payroll_delivery(
        recovered,
        admission,
        tenant_id=config["tenant_id"],
        actor_subject_id=config["payroll_user"],
        query=HrPayrollAttendanceQuery.model_validate(payload),
        nonce=nonce,
        now=datetime.now(UTC),
    )
    return {
        "status": "PASS",
        "actual_openbao_restart": True,
        "custody_outage_failed_closed": True,
        "recovered_signed_summary_hash": delivery.summary.summary_hash,
    }


def inspect_proxy_evidence(values, directory):
    paths = []
    accesses = 0
    for owner in ("traefik", "openbao"):
        content = history.installed._compose(
            values["runtime_env"],
            root=ROOT,
            arguments=("logs", "--no-color", "--no-log-prefix", owner),
        ).stdout
        history.trust.require(
            "attestation_jws" not in content
            and "scheduled_regular_minutes" not in content,
            "HR_HISTORY_P3_PROXY_PAYROLL_DISCLOSURE",
        )
        if owner == "traefik":
            for line in content.splitlines():
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if "DownstreamStatus" not in record:
                    continue
                history.trust.require(
                    not {
                        "RequestPath",
                        "RequestLine",
                        "RequestAddr",
                        "RequestHost",
                    }.intersection(record)
                    and not any("Header" in key for key in record),
                    "HR_HISTORY_P3_PROXY_QUERY_DISCLOSURE",
                )
                accesses += 1
        path = Path(directory) / (owner + "-metadata.log")
        path.write_text(content)
        path.chmod(0o600)
        paths.append(str(path))
    history.trust.require(accesses > 0, "HR_HISTORY_P3_PROXY_ACCESS_EVIDENCE_MISSING")
    return {
        "status": "PASS",
        "metadata_only_proxy_access_count": accesses,
        "private_log_files": paths,
    }


def run_acceptance(env, *, execute=False, image_report=None, ae_image_report=None):
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {
            "status": "SOURCE_ADMITTED",
            "executed": False,
            "provider_contacted": False,
            "payroll_installed_acceptance": "NOT_GRANTED",
            "parent_a9_installed_acceptance": "NOT_GRANTED",
            "stage_b_entry": "BLOCK",
        }
    state = {}

    def provision(**values):
        admin, root = values["admin"], values["root_token"]
        projection = OpenBaoTransitKeyProvisioner(admin, root).project_key_version(
            history.installed.TRANSIT_KEY_NAME,
            key_version=1,
            key_id=values["oa_signing_key_id"],
        )
        jwks = {"keys": [projection.public_jwk]}
        binding, receipt = provision_payroll_custody(
            admin, root_token=root, runtime_dir=values["runtime_dir"], oa_jwks=jwks
        )
        write_metadata_only_proxy_config(ROOT, values["runtime_dir"])
        values["runtime_env"].update(binding)
        state.update(admin=admin, oa_jwks=jwks)
        receipt["signer_policy_acceptance"] = verify_signer_policy(
            admin, values["runtime_dir"]
        )
        receipt["public_admission_evidence"] = archive_public_custody(values, 1)
        state["admission"] = HrPayrollKeyAdmission.model_validate_json(
            (values["runtime_dir"] / "hr-payroll/admission-v1.json").read_text()
        )
        return receipt

    def before_snapshot(*, values, config, passwords, profile, environ):
        for person in config["payroll_people"]:
            password = history.secrets.token_urlsafe(28)
            passwords[person["alias"]] = password
            environ[f"NEX_HR_HISTORY_{person['alias'].upper()}_PASSWORD"] = password
        proof = browser_phase(
            config, profile, environ, "provision-payroll", passwords["admin"]
        )
        config["payroll_group_revision"] = proof["group_revision"]
        for person in config["payroll_people"]:
            history.administration._seed_existing_subject_credential(
                values["urls"]["nex-oa"],
                tenant_id=config["tenant_id"],
                subject_id=person["subject_id"],
                employee_id=person["subject_id"],
                display_name=person["display_name"],
                password=passwords[person["alias"]],
            )
        return {
            "status": "PASS",
            "public_provisioning": proof,
            "initial_credential_bootstrap_only": True,
        }

    def initial_close(*, values, config, passwords, profile, environ):
        rows = observe_rows(values, config)
        initial = browser_phase(
            config, profile, environ, "review", passwords["payroll"]
        )
        summary = verify_signed_evidence(initial, state["admission"], config)
        history.trust.require(
            rows == observe_rows(values, config), "HR_HISTORY_P3_READ_APPENDED_ROWS"
        )
        first_observation = validate_owner_rows(rows, summary, config)
        config["original_summary_hash"] = summary["summary_hash"]
        corrected = browser_phase(
            config, profile, environ, "reopen-reclose", passwords["payroll"]
        )
        config["expected_close_id"] = corrected["close_id"]
        state["summary"] = verify_signed_evidence(corrected, state["admission"], config)
        final = observe_rows(values, config)
        history.trust.require(
            final["closes"][0] == rows["closes"][0]
            and final["capacities"][0] == rows["capacities"][0]
            and final["days"] == rows["days"],
            "HR_HISTORY_P3_PRIOR_HISTORY_MUTATED",
        )
        state["rows"] = final
        return {
            "status": "PASS",
            "initial": initial,
            "initial_observation": first_observation,
            "reopen_reclose": corrected,
            "owner_observation": validate_owner_rows(final, state["summary"], config),
        }

    def after_setup(*, values, config, passwords, profile, environ):
        binding, admission = rotate_payroll_custody(
            state["admin"], runtime_dir=values["runtime_dir"], oa_jwks=state["oa_jwks"]
        )
        state["admission"] = admission
        values["runtime_env"].update(binding)
        rotation_evidence = archive_public_custody(values, 2)
        history.installed._compose(
            values["runtime_env"],
            root=ROOT,
            arguments=(
                "up",
                "-d",
                "--force-recreate",
                "--wait",
                "--wait-timeout",
                "120",
                "nex-hr",
                "nex-ae-api",
            ),
        )
        proof = browser_phase(
            config, profile, environ, "rotation", passwords["payroll"]
        )
        history.trust.require(
            verify_signed_evidence(proof, admission, config) == state["summary"],
            "HR_HISTORY_P3_ROTATION_CHANGED_FACTS",
        )
        revoked = HrPayrollKeyAdmission.model_validate(
            {
                **admission.model_dump(mode="json"),
                "keys": [
                    {
                        **key.model_dump(mode="json"),
                        "state": "REVOKED"
                        if key.kid != admission.active_kid
                        else "ACTIVE",
                    }
                    for key in admission.keys
                ],
            }
        )
        old = json.loads(
            (Path(config["private_evidence_dir"]) / "reopen-reclose.json").read_text()
        )["first"]
        _, claims, _, _ = decode_rs256_envelope(old["attestation_jws"])
        try:
            verify_payroll_delivery(
                old,
                revoked,
                tenant_id=config["tenant_id"],
                actor_subject_id=config["payroll_user"],
                query=HrPayrollAttendanceQuery.model_validate(
                    {
                        key: old["summary"][key]
                        for key in (
                            "company_id",
                            "employee_ref",
                            "period_start",
                            "period_end",
                        )
                    }
                ),
                nonce=claims["nonce"],
                now=datetime.fromisoformat(claims["observed_at"]),
            )
        except PayrollAttestationError:
            pass
        else:
            raise RuntimeError("HR_HISTORY_P3_REVOKED_SIGNING_KEY_ACCEPTED")
        values["runtime_env"].update(
            write_admission(values["runtime_dir"], revoked, generation=3)
        )
        revocation_evidence = archive_public_custody(values, 3)
        state["admission"] = revoked
        history.installed._compose(
            values["runtime_env"],
            root=ROOT,
            arguments=(
                "up",
                "-d",
                "--force-recreate",
                "--wait",
                "--wait-timeout",
                "120",
                "nex-hr",
                "nex-ae-api",
            ),
        )
        history.trust.require(
            observe_rows(values, config) == state["rows"],
            "HR_HISTORY_P3_CUSTODY_CHANGED_BUSINESS_ROWS",
        )
        outage = verify_custody_outage_and_recovery(values, config, revoked)
        history.trust.require(
            outage["recovered_signed_summary_hash"] == state["summary"]["summary_hash"],
            "HR_HISTORY_P3_CUSTODY_RECOVERY_CHANGED_SUMMARY",
        )
        return {
            "status": "PASS",
            "rotation": proof,
            "old_key_revoked": True,
            "purpose_key_version": 2,
            "rotation_admission_evidence": rotation_evidence,
            "revoked_admission_evidence": revocation_evidence,
            "custody_outage_recovery": outage,
        }

    def after_restart(*, values, config, passwords, profile, environ):
        before = browser_phase(
            config, profile, environ, "restart", passwords["payroll"]
        )
        history.trust.require(
            verify_signed_evidence(before, state["admission"], config)
            == state["summary"],
            "HR_HISTORY_P3_RESTART_CHANGED_SUMMARY",
        )
        history.trust.require(
            observe_rows(values, config) == state["rows"],
            "HR_HISTORY_P3_RESTART_APPENDED_SOURCE",
        )
        return {
            "status": "PASS",
            "restart": before,
            "restart_replay_no_duplicate": True,
        }

    def after_history(*, values, config, passwords, profile, environ):
        proof = browser_phase(
            config, profile, environ, "retired-history", passwords["payroll"]
        )
        history.trust.require(
            verify_signed_evidence(proof, state["admission"], config)
            == state["summary"]
            and observe_rows(values, config) == state["rows"],
            "HR_HISTORY_P3_RETIRED_HISTORY_CHANGED_APPROVED_SUMMARY",
        )
        authority = browser_phase(
            config, profile, environ, "revocation", passwords["payroll"]
        )
        history.trust.require(
            verify_signed_evidence(authority, state["admission"], config)
            == state["summary"]
            and observe_rows(values, config) == state["rows"],
            "HR_HISTORY_P3_AUTHORITY_REPLAY_CHANGED_SOURCE",
        )
        return {
            "status": "PASS",
            "stored_close_current_access_not_recalculation": proof,
            "terminal_authority_review": authority,
            "proxy_evidence": inspect_proxy_evidence(
                values, Path(config["private_evidence_dir"]).parent
            ),
        }

    arguments = {
        "execute": True,
        "profile_builder": build_profile,
        "runtime_provisioning_hook": provision,
        "before_history_snapshot_hook": before_snapshot,
        "after_initial_close_hook": initial_close,
        "after_setup_hook": after_setup,
        "after_restart_hook": after_restart,
        "after_history_hook": after_history,
    }
    for key, value in (
        ("image_report", image_report),
        ("ae_image_report", ae_image_report),
    ):
        if value is not None:
            arguments[key] = value
    result = history.run_acceptance({**env, history.EXECUTION_ENV: "1"}, **arguments)
    if result["status"] == "PASS":
        try:
            history.trust.require(
                all(
                    result.get(key) is True
                    for key in ("actual_openbao", "actual_postgres", "actual_compose")
                )
                and result.get("cleanup", {}).get("zero_residue") is True
                and "summary" in state
                and "admission" in state,
                "HR_HISTORY_P3_REQUIRED_INSTALLED_PROOF_MISSING",
            )
            result["payroll_diagnostic_evidence"] = inspect_metadata_only_evidence(
                ROOT / result["finalization_evidence"]["relative_path"]
            )
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            result.update(
                status="FAIL",
                failure_type=type(exc).__name__,
                failure_code=str(exc)
                if str(exc).startswith("HR_HISTORY_P3_")
                else "HR_HISTORY_P3_EVIDENCE_REVIEW_FAILED",
            )
    result.update(
        schema_version="mybee_w80_ca00za9p3_installed_payroll.v1",
        payroll_installed_acceptance="GRANTED"
        if result["status"] == "PASS"
        else "NOT_GRANTED",
        parent_a9_installed_acceptance="NOT_GRANTED",
        stage_b_entry="BLOCK",
        provider_contacted=False,
    )
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--image-report", type=Path)
    parser.add_argument("--ae-image-report", type=Path)
    parser.add_argument("--report", type=Path, default=REPORT)
    args = parser.parse_args()
    if args.report.exists():
        raise ValueError("Preserve previous installed receipts; use a new report")
    if args.env_file:
        load_env_file(args.env_file)
    result = run_acceptance(
        dict(os.environ),
        execute=args.execute,
        image_report=args.image_report,
        ae_image_report=args.ae_image_report,
    )
    history.installed._write_report(args.report, result)
    print("mybee_payroll_installed=" + result["status"].lower())
    return int(result["status"] not in {"PASS", "SOURCE_ADMITTED"})


if __name__ == "__main__":
    raise SystemExit(main())
