"""Ordinary employee SELF proof through existing public and signed owner APIs."""

import argparse
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ("services/_shared", "scripts/deployment")]

import run_mybee_w80_ca00za9h4_installed_history as history
from nex_runtime import load_env_file
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref as digest
from run_mybee_w80_ca00za9i6_installed_cancellation import read_rows
from run_mybee_w80_ca00za9k_installed_entitlements import (
    validate_rows as validate_entitlements,
)

EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9M_INSTALLED"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00za9m-installed-employee-self.json"
RUNNER = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9mEmployeeSelf.mjs"
DAY_KEYS = (
    "business_date",
    "revision",
    "presence_class",
    "schedule_class",
    "pay_class",
    "capacity_class",
    "review_state",
    "required_minutes",
    "recognized_minutes",
    "paid_leave_minutes",
    "unpaid_minutes",
    "project_claimable_minutes",
    "non_project_paid_minutes",
    "unresolved_codes",
    "semantic_hash",
)


def build_profile(project):
    config = history.build_profile(project)
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    config.update(
        employee_user="EMPLOYEE-SELF",
        employee_name="일반 근태 직원",
        employee_command_id=str(uuid4()),
        employee_membership_id=str(uuid4()),
        screen_sequence_start=1,
        screenshot_dir=str(ROOT / "reports/mybee" / ("w80-ca00za9m-" + project)),
        entitlement_start=str(today),
        entitlement_end=str(today + timedelta(days=364)),
        operator_opening_minutes=120,
        employee_opening_minutes=240,
        reconcile_non_workdays=True,
    )
    config["history_population_subject_ids"] = [
        config["hr_user"],
        config["employee_user"],
    ]
    return config


def browser_phase(config, profile, environ, phase, password):
    result = history.entry.browser_phase(
        environ, config, profile, phase, password, runner=RUNNER
    )
    config["screen_sequence_start"] += len(result.get("screenshots", []))
    return result


def observe_rows(values, config):
    parameters = (config["tenant_id"], config["company_id"])
    url = values["urls"]["nex-hr"]
    return {
        "days": read_rows(
            url,
            "SELECT to_jsonb(d) FROM (SELECT DISTINCT ON (employee_ref,business_date) * "
            "FROM hr_attendance_day_revision WHERE tenant_id=%s AND company_id=%s "
            "AND business_date BETWEEN %s AND %s ORDER BY employee_ref,business_date,revision DESC) d "
            "ORDER BY employee_ref,business_date DESC",
            (*parameters, config["period_start"], config["period_end"]),
        ),
        "receipts": read_rows(
            url,
            "SELECT to_jsonb(r) FROM hr_approval_effect_receipt r WHERE tenant_id=%s AND company_id=%s "
            "AND canonical_operation_id='HR.LEAVE_ENTITLEMENT.ISSUE' ORDER BY effect_receipt_id",
            parameters,
        ),
        "events": read_rows(
            url,
            "SELECT to_jsonb(e) FROM hr_leave_balance_event e WHERE tenant_id=%s AND company_id=%s ORDER BY leave_event_id",
            parameters,
        ),
    }


def validate_observation(rows, config):
    require = history.trust.require
    population = config["history_population_subject_ids"]
    day_count = (
        datetime.fromisoformat(config["period_end"])
        - datetime.fromisoformat(config["period_start"])
    ).days + 1
    require(
        len(rows["days"]) == len(population) * day_count
        and {row["employee_ref"] for row in rows["days"]} == set(population),
        "HR_HISTORY_M_DAY_POPULATION_DIFFERS",
    )
    require(
        len(rows["receipts"])
        == len(rows["events"])
        == len(config["entitlement_commands"])
        == len(population),
        "HR_HISTORY_M_ENTITLEMENT_COUNT_DIFFERS",
    )
    for subject, view in config["self_reads"].items():
        expected = [row for row in rows["days"] if row["employee_ref"] == subject]
        require(
            len(expected) == day_count
            and all(
                row["tenant_id"] == config["tenant_id"]
                and row["company_id"] == config["company_id"]
                for row in expected
            ),
            "HR_HISTORY_M_DAY_SCOPE_DIFFERS",
        )
        require(
            view["employee_ref"] == subject
            and view["items"]
            == [{key: row[key] for key in DAY_KEYS} for row in expected],
            "HR_HISTORY_M_SELF_DAY_DISCLOSURE_DIFFERS",
        )
        entry = [
            entry
            for entry in config["entitlement_commands"]
            if entry["input"]["employee_ref"] == subject
        ]
        owner_config = {
            **config,
            "hr_user": subject,
            "entitlements": [{"leave_class": "ANNUAL_LEAVE"}],
            "entitlement_commands": entry,
        }
        selected = {
            "receipts": [
                row for row in rows["receipts"] if row["employee_ref"] == subject
            ],
            "events": [row for row in rows["events"] if row["employee_ref"] == subject],
        }
        require(
            len(entry) == len(selected["receipts"]) == len(selected["events"]) == 1,
            "HR_HISTORY_M_OWNER_ROWS_MISSING",
        )
        command = entry[0]["input"]
        validate_entitlements(selected, owner_config, expected_actor=config["hr_user"])
        balance = view["leave_balances"]
        require(
            len(balance) == 1
            and balance[0]["leave_class"] == "ANNUAL_LEAVE"
            and balance[0]["basis"] == "PROVEN_ENTITLEMENT_ONLY"
            and balance[0]["available_minutes"]
            == balance[0]["usable_minutes"]
            == command["quantity_minutes"]
            and balance[0]["reserved_minutes"] == 0,
            "HR_HISTORY_M_BALANCE_DISCLOSURE_DIFFERS",
        )
    require(
        set(config["self_reads"]) == set(population),
        "HR_HISTORY_M_SELF_READ_POPULATION_DIFFERS",
    )
    return {
        "status": "PASS",
        "snapshot_hash": digest(rows),
        "rows": rows,
        "read_only_observation": True,
        "day_count_per_employee": day_count,
        "employee_count": len(population),
    }


def run_acceptance(env, *, execute=False, image_report=None, ae_image_report=None):
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {
            "status": "SOURCE_ADMITTED",
            "executed": False,
            "provider_contacted": False,
            "parent_a9_installed_acceptance": "NOT_GRANTED",
            "stage_b_entry": "BLOCK",
        }
    state = {}

    def before_snapshot(*, values, config, passwords, profile, environ):
        passwords["employee"] = history.secrets.token_urlsafe(28)
        environ["NEX_HR_HISTORY_EMPLOYEE_PASSWORD"] = passwords["employee"]
        proof = browser_phase(config, profile, environ, "provision", passwords["admin"])
        history.administration._seed_existing_subject_credential(
            values["urls"]["nex-oa"],
            tenant_id=config["tenant_id"],
            subject_id=config["employee_user"],
            employee_id=config["employee_user"],
            password=passwords["employee"],
            display_name=config["employee_name"],
        )
        return {
            "status": "PASS",
            "public_provisioning": proof,
            "initial_credential_bootstrap_only": True,
        }

    def after_setup(*, values, config, passwords, profile, environ):
        proof = browser_phase(config, profile, environ, "self", passwords["employee"])
        config["entitlement_commands"] = proof["entries"]
        config["self_reads"] = proof["self_reads"]
        config["self_group_revision"] = proof["group_revision"]
        state["final"] = validate_observation(observe_rows(values, config), config)
        return {
            "status": "PASS",
            "public_self": proof,
            "owner_observation": state["final"],
            "sql_business_mutation": False,
        }

    def after_restart(*, values, config, passwords, profile, environ):
        history.trust.require(
            validate_observation(observe_rows(values, config), config)
            == state["final"],
            "HR_HISTORY_M_RESTART_MUTATED_ROWS",
        )
        proof = browser_phase(
            config, profile, environ, "restart-revoke", passwords["employee"]
        )
        history.trust.require(
            proof["self_reads"] == config["self_reads"],
            "HR_HISTORY_M_RESTART_OR_REGRANT_CHANGED_SELF",
        )
        history.trust.require(
            validate_observation(observe_rows(values, config), config)
            == state["final"],
            "HR_HISTORY_M_REPLAY_OR_DENIAL_APPENDED_ROWS",
        )
        return {
            "status": "PASS",
            "public_recovery": proof,
            "owner_observation": state["final"],
            "replay_no_duplicate": True,
        }

    arguments = {
        "execute": True,
        "profile_builder": build_profile,
        "before_history_snapshot_hook": before_snapshot,
        "after_setup_hook": after_setup,
        "after_restart_hook": after_restart,
    }
    for key, value in (
        ("image_report", image_report),
        ("ae_image_report", ae_image_report),
    ):
        if value is not None:
            arguments[key] = value
    result = history.run_acceptance({**env, history.EXECUTION_ENV: "1"}, **arguments)
    result.update(
        schema_version="mybee_w80_ca00za9m_installed_employee_self.v1",
        provider_contacted=False,
        parent_a9_installed_acceptance="NOT_GRANTED",
        stage_b_entry="BLOCK",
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
        raise ValueError("Preserve previous installed receipts; use a new report path")
    if args.env_file:
        load_env_file(args.env_file)
    result = run_acceptance(
        dict(os.environ),
        execute=args.execute,
        image_report=args.image_report,
        ae_image_report=args.ae_image_report,
    )
    history.installed._write_report(args.report, result)
    print("mybee_w80_ca00za9m_installed_employee_self=" + result["status"].lower())
    return int(result["status"] not in {"PASS", "SOURCE_ADMITTED"})


if __name__ == "__main__":
    raise SystemExit(main())
