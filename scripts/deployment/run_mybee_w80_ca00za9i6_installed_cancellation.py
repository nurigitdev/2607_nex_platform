#!/usr/bin/env python3
"""Extend H.4 with public leave/cancellation and real publisher recovery."""

import argparse
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ("services/_shared", "scripts/deployment")]

import run_mybee_w80_ca00za9h4_installed_history as history
from nex_runtime import load_env_file, psycopg_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9I6_INSTALLED"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00za9i6-installed-cancellation.json"
RUNNER = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9i6Cancellation.mjs"
LEAVE_CLASSES = (
    "ANNUAL_LEAVE",
    "HALF_DAY_LEAVE",
    "HOURLY_LEAVE",
    "SUMMER_LEAVE",
    "UNPAID_LEAVE",
)


def build_profile(project):
    config = history.build_profile(project)
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    config.update(
        screen_sequence_start=1,
        screenshot_dir=str(ROOT / "reports/mybee" / ("w80-ca00za9i6-" + project)),
        leave_start=str(today + timedelta(days=1)),
        leave_end=str(today + timedelta(days=2)),
        entitlement_start=str(today),
        entitlement_end=str(today + timedelta(days=364)),
        opening_minutes=1440,
        original_minutes=480,
        partial_minutes=120,
        leave_classes=list(LEAVE_CLASSES),
        leave_definition_id=config["definition_id"],
    )
    for name in (
        "cancel_policy_id",
        "cancel_rules_id",
        "cancel_definition_id",
    ):
        config[name] = str(uuid4())
    return config


def browser_phase(config, profile, environ, phase, password):
    result = history.entry.browser_phase(
        environ,
        config,
        profile,
        phase,
        password,
        runner=RUNNER,
    )
    config["screen_sequence_start"] += len(result.get("screenshots", []))
    return result


def read_rows(url, statement, parameters):
    with psycopg.connect(psycopg_database_url(url)) as connection:
        connection.read_only = True
        connection.execute("SET LOCAL statement_timeout = '5s'")
        return [row[0] for row in connection.execute(statement, parameters)]


def original_snapshot(values, config):
    ids = [item["document_id"] for item in config["originals"]]
    documents = read_rows(
        values["urls"]["nex-eos"],
        "SELECT to_jsonb(t) FROM eos_ea_document t WHERE tenant_id=%s "
        "AND document_id::text=ANY(%s) ORDER BY document_id",
        (config["tenant_id"], ids),
    )
    ledger = read_rows(
        values["urls"]["nex-hr"],
        "SELECT to_jsonb(t) FROM hr_leave_balance_event t WHERE tenant_id=%s "
        "AND event_kind IN ('CREDIT','ADJUST','RESERVE','USE') "
        "ORDER BY to_jsonb(t)::text",
        (config["tenant_id"],),
    )
    return {
        "documents": semantic_sha256_hash_ref(documents),
        "original_ledger": semantic_sha256_hash_ref(ledger),
    }


def blocked_event(values, config, *, timeout_seconds=180):
    deadline = time.monotonic() + timeout_seconds
    expected = config["fault_cancellation"]["status"]
    while time.monotonic() < deadline:
        rows = read_rows(
            values["urls"]["nex-eos"],
            "SELECT to_jsonb(t) FROM eos_outbox t WHERE tenant_id=%s AND event_id=%s",
            (config["tenant_id"], expected["event_id"]),
        )
        history.trust.require(len(rows) == 1, "HR_HISTORY_I6_EVENT_MISSING")
        row = rows[0]
        history.trust.require(
            row["event_payload_hash"] == expected["event_payload_hash"],
            "HR_HISTORY_I6_EVENT_CHANGED",
        )
        if row["delivery_state"] == "BLOCKED":
            history.trust.require(
                row["attempt_count"] >= 5, "HR_HISTORY_I6_NOT_EXHAUSTED"
            )
            return {
                key: row[key]
                for key in (
                    "event_id",
                    "event_payload_hash",
                    "delivery_state",
                    "attempt_count",
                    "last_error_code",
                )
            }
        time.sleep(1)
    raise RuntimeError("HR_HISTORY_I6_BOUNDED_PUBLICATION_NOT_BLOCKED")


def signed_balances(values, config):
    material = values["materials"]["nex-ae-api"]
    ca = values["runtime_dir"] / "tls/platform-ca.crt"
    status, body = history.installed._https_json(
        history.trust.HOSTS["nex-oa"],
        "/api/v1/auth/service-token",
        ca_file=ca,
        method="POST",
        body={
            "grant_type": "client_credentials",
            "credential_id": material.credential_id,
            "client_secret": material.client_secret,
            "audience": "nex-hr",
            "scope": "service:call hr:leave-balance:read",
        },
    )
    history.trust.require(
        status == 200 and isinstance(body.get("access_token"), str),
        "HR_HISTORY_I6_BALANCE_EXCHANGE_FAILED",
    )
    balances = {}
    for kind in config["leave_classes"]:
        status, balance = history.installed._https_json(
            history.trust.HOSTS["nex-hr"],
            "/internal/v1/leave-balances?"
            + urlencode(
                {
                    "tenant_id": config["tenant_id"],
                    "company_id": config["company_id"],
                    "employee_ref": config["hr_user"],
                    "leave_class": kind,
                }
            ),
            ca_file=ca,
            headers={"Authorization": "Bearer " + body["access_token"]},
        )
        history.trust.require(
            status == 200 and balance.get("basis") == "PROVEN_ENTITLEMENT_ONLY",
            "HR_HISTORY_I6_BALANCE_NOT_PROVEN",
        )
        history.trust.require(
            balance["available_minutes"]
            == balance["usable_minutes"]
            == config["opening_minutes"]
            and balance["reserved_minutes"] == 0,
            "HR_HISTORY_I6_BALANCE_NOT_RESTORED",
        )
        balances[kind] = balance
    return {"signed": True, "read_only_observation": True, "items": balances}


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

    def after_setup(*, values, config, passwords, profile, environ):
        proofs = {
            "provision": browser_phase(
                config, profile, environ, "provision", passwords["admin"]
            )
        }
        proofs["originals"] = browser_phase(
            config, profile, environ, "originals", passwords["hr"]
        )
        config["originals"] = proofs["originals"]["originals"]
        state["original_snapshot"] = original_snapshot(values, config)
        proofs["normal"] = browser_phase(
            config, profile, environ, "normal", passwords["hr"]
        )
        publisher = "nex-eos-outbox-publisher"
        compose = lambda *args: history.installed._compose(
            values["runtime_env"], root=ROOT, arguments=args
        )
        try:
            compose("stop", publisher)
            proofs["fault"] = browser_phase(
                config, profile, environ, "fault", passwords["hr"]
            )
            config["fault_cancellation"] = proofs["fault"]["cancellation"]
            compose("stop", "nex-hr")
            compose("up", "-d", publisher)
            proofs["blocked"] = blocked_event(values, config)
            state["ledger_before_restart"] = history.row_snapshot(
                values["urls"]["nex-hr"],
                config["tenant_id"],
                ("hr_leave_balance_event", "hr_approval_effect_receipt"),
            )
        finally:
            compose("up", "-d", "--wait", "--wait-timeout", "120", "nex-hr", publisher)
        history.trust.require(
            original_snapshot(values, config) == state["original_snapshot"],
            "HR_HISTORY_I6_ORIGINAL_MUTATED",
        )
        return {
            "status": "PASS",
            "public_commands": proofs,
            "real_owner_outage": True,
            "sql_business_mutation": False,
        }

    def after_restart(*, values, config, passwords, profile, environ):
        history.trust.require(
            history.row_snapshot(
                values["urls"]["nex-hr"],
                config["tenant_id"],
                ("hr_leave_balance_event", "hr_approval_effect_receipt"),
            )
            == state["ledger_before_restart"],
            "HR_HISTORY_I6_RESTART_LEDGER_CHANGED",
        )
        blocked = blocked_event(values, config, timeout_seconds=5)
        recovered = browser_phase(
            config, profile, environ, "recover", passwords["reviewer"]
        )
        config["retry_command"] = recovered["retry_command"]
        config["recovered_status"] = recovered["status_receipt"]
        ledger = history.row_snapshot(
            values["urls"]["nex-hr"],
            config["tenant_id"],
            ("hr_leave_balance_event", "hr_approval_effect_receipt"),
        )
        replay = browser_phase(
            config, profile, environ, "replay", passwords["reviewer"]
        )
        history.trust.require(
            ledger
            == history.row_snapshot(
                values["urls"]["nex-hr"],
                config["tenant_id"],
                ("hr_leave_balance_event", "hr_approval_effect_receipt"),
            ),
            "HR_HISTORY_I6_REPLAY_DUPLICATED_LEDGER",
        )
        history.trust.require(
            original_snapshot(values, config) == state["original_snapshot"],
            "HR_HISTORY_I6_ORIGINAL_MUTATED",
        )
        return {
            "status": "PASS",
            "blocked_before_recovery": blocked,
            "public_recovery": recovered,
            "public_replay": replay,
            "signed_balances": signed_balances(values, config),
            "originals_immutable": True,
            "restart_ledger_identical": True,
            "replay_no_duplicate_compensation": True,
            "ledger_snapshot": ledger,
        }

    arguments = {
        "execute": True,
        "profile_builder": build_profile,
        "after_setup_hook": after_setup,
        "after_restart_hook": after_restart,
    }
    if image_report is not None:
        arguments["image_report"] = image_report
    if ae_image_report is not None:
        arguments["ae_image_report"] = ae_image_report
    result = history.run_acceptance({**env, history.EXECUTION_ENV: "1"}, **arguments)
    result.update(
        schema_version="mybee_w80_ca00za9i6_installed_cancellation.v1",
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
    print("mybee_w80_ca00za9i6_installed_cancellation=" + result["status"].lower())
    return int(result["status"] not in {"PASS", "SOURCE_ADMITTED"})


if __name__ == "__main__":
    raise SystemExit(main())
