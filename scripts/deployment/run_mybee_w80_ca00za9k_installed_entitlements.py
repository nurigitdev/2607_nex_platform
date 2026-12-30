"""Installed manual ADJUST supplement using existing public and signed owners."""

import argparse
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ("services/_shared", "scripts/deployment")]

import run_mybee_w80_ca00za9h4_installed_history as history
from nex_runtime import load_env_file
from nex_runtime.hr_entitlement_contracts import (
    ENTITLEMENT_ACTIONS,
    ENTITLEMENT_SCHEMA,
    HrEntitlementCommand,
    HrEntitlementResult,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from run_mybee_w80_ca00za9i6_installed_cancellation import LEAVE_CLASSES, read_rows

EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9K_INSTALLED"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00za9k-installed-entitlements.json"
RUNNER = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9kEntitlements.mjs"


def build_profile(project):
    config = history.build_profile(project)
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    config.update(
        screen_sequence_start=1,
        screenshot_dir=str(ROOT / "reports/mybee" / ("w80-ca00za9k-" + project)),
        entitlement_start=str(today),
        entitlement_end=str(today + timedelta(days=364)),
        increase_minutes=120,
        decrease_minutes=60,
        entitlements=[
            {"leave_class": kind, "opening_minutes": 720 + index * 120}
            for index, kind in enumerate(LEAVE_CLASSES)
        ],
    )
    return config


def browser_phase(config, profile, environ, phase, password):
    result = history.entry.browser_phase(
        environ, config, profile, phase, password, runner=RUNNER
    )
    config["screen_sequence_start"] += len(result.get("screenshots", []))
    return result


def entitlement_rows(values, config):
    parameters = (config["tenant_id"], config["company_id"], config["hr_user"])
    return {
        "receipts": read_rows(
            values["urls"]["nex-hr"],
            "SELECT to_jsonb(r) FROM hr_approval_effect_receipt r WHERE tenant_id=%s "
            "AND company_id=%s AND employee_ref=%s "
            "AND canonical_operation_id IN ('HR.LEAVE_ENTITLEMENT.ISSUE','HR.LEAVE_ENTITLEMENT.ADJUST') "
            "ORDER BY effect_receipt_id",
            parameters,
        ),
        "events": read_rows(
            values["urls"]["nex-hr"],
            "SELECT to_jsonb(e) FROM hr_leave_balance_event e WHERE tenant_id=%s "
            "AND company_id=%s AND employee_ref=%s ORDER BY leave_event_id",
            parameters,
        ),
    }


def validate_rows(rows, config, *, expected_actor=None):
    require = history.trust.require
    entries = config["entitlement_commands"]
    receipts = {row["effect_receipt_id"]: row for row in rows["receipts"]}
    events = {row["leave_event_id"]: row for row in rows["events"]}
    require(
        len(receipts)
        == len(rows["receipts"])
        == len(events)
        == len(rows["events"])
        == len(entries),
        "HR_HISTORY_K_DUPLICATE_OR_MISSING_ROWS",
    )
    require(
        len({entry["input"]["command_id"] for entry in entries}) == len(entries),
        "HR_HISTORY_K_DUPLICATE_COMMAND",
    )
    balances = {item["leave_class"]: 0 for item in config["entitlements"]}
    seen = {}
    for entry in entries:
        command = HrEntitlementCommand.model_validate(entry["input"])
        result = HrEntitlementResult.model_validate(entry["result"])
        operation, actor = entry["operation"], entry["actor"]
        require(
            actor == (config["hr_user"] if expected_actor is None else expected_actor),
            "HR_HISTORY_K_ACTOR_DIFFERS",
        )
        require(
            result.tenant_id == config["tenant_id"]
            and str(result.company_id)
            == str(command.company_id)
            == config["company_id"]
            and result.employee_ref == command.employee_ref == config["hr_user"]
            and result.command_id == command.command_id
            and result.canonical_operation_id == "HR.LEAVE_ENTITLEMENT." + operation
            and not result.replayed,
            "HR_HISTORY_K_RESULT_DIFFERS",
        )
        receipt = receipts.get(str(result.effect_receipt_id), {})
        event = events.get(str(result.leave_event_id), {})
        authority = receipt.get("authority_receipt_json", {})
        semantics = {
            "domain": "nex.hr.entitlement-command.v1",
            "tenant_id": config["tenant_id"],
            "actor_subject_id": actor,
            "operation": operation,
            "command": command.model_dump(mode="json"),
        }
        expected_hash = semantic_sha256_hash_ref(semantics)
        require(
            receipt.get("source_schema_version") == ENTITLEMENT_SCHEMA
            and receipt.get("canonical_operation_id") == result.canonical_operation_id
            and authority.get("schema_version") == ENTITLEMENT_SCHEMA
            and authority.get("issuer_service") == "nex-hr"
            and authority.get("decision_kind") == "MANUAL_HR_OWNER_DECISION"
            and all(authority.get(key) == value for key, value in semantics.items())
            and authority.get("command_semantic_hash") == expected_hash
            and receipt.get("effect_semantic_hash")
            == result.effect_semantic_hash
            == expected_hash
            and receipt.get("authority_hash") == semantic_sha256_hash_ref(authority)
            and receipt.get("approver_ref") == actor,
            "HR_HISTORY_K_OWNER_AUTHORITY_DIFFERS",
        )
        workforce = authority["workforce_authority"]
        current = workforce["current_context_authority"]
        checked = datetime.fromisoformat(workforce["authorization"]["checked_at"])
        expires = datetime.fromisoformat(workforce["authorization"]["expires_at"])
        decided = datetime.fromisoformat(authority["decided_at"])
        require(
            workforce["tenant_id"] == current["tenant_id"] == config["tenant_id"]
            and workforce["actor_subject_id"] == current["actor_subject_id"] == actor
            and workforce["company_id"] == current["company_id"] == config["company_id"]
            and workforce["action"]
            == current["action"]
            == ENTITLEMENT_ACTIONS[operation]
            and workforce["authorization"]["revision_hash"]
            == current["authorization"]["revision_hash"]
            and checked <= decided + timedelta(seconds=5)
            and decided < expires
            and timedelta(0) < expires - checked <= timedelta(seconds=60),
            "HR_HISTORY_K_DECISION_AUTHORITY_NOT_BOUND",
        )
        fields = {
            "tenant_id": config["tenant_id"],
            "company_id": config["company_id"],
            "employee_ref": config["hr_user"],
            "leave_class": command.leave_class,
            "event_kind": "CREDIT" if operation == "ISSUE" else "ADJUST",
            "quantity_minutes": command.quantity_minutes,
            "effective_date": command.effective_date.isoformat(),
            "prior_event_ref": str(command.prior_event_id)
            if command.prior_event_id
            else None,
        }
        require(
            all(event.get(key) == value for key, value in fields.items())
            and event.get("effect_receipt_id") == str(result.effect_receipt_id)
            and event.get("semantic_hash")
            == semantic_sha256_hash_ref(
                {"domain": "nex.hr.leave-balance-event.v1", **fields}
            ),
            "HR_HISTORY_K_LEDGER_BINDING_DIFFERS",
        )
        balances[command.leave_class] += command.quantity_minutes
        require(balances[command.leave_class] >= 0, "HR_HISTORY_K_NEGATIVE_BALANCE")
        if operation == "ADJUST":
            prior = seen.get(str(command.prior_event_id))
            require(
                prior is not None
                and prior.leave_class == command.leave_class
                and prior.period_start == command.period_start
                and prior.period_end == command.period_end,
                "HR_HISTORY_K_PRIOR_LINK_DIFFERS",
            )
        seen[str(result.leave_event_id)] = command
    return {
        "status": "PASS",
        "snapshot_hash": semantic_sha256_hash_ref(rows),
        "accepted_commands": len(entries),
        "balances": balances,
        "read_only_observation": True,
        "rows": rows,
    }


def opening_rows(rows):
    receipts = [
        row
        for row in rows["receipts"]
        if row["canonical_operation_id"] == "HR.LEAVE_ENTITLEMENT.ISSUE"
    ]
    return {
        "receipts": receipts,
        "events": [row for row in rows["events"] if row["event_kind"] == "CREDIT"],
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

    def observe(values, config):
        return validate_rows(entitlement_rows(values, config), config)

    def phase(config, profile, environ, passwords, name, actor):
        return browser_phase(config, profile, environ, name, passwords[actor])

    def after_setup(*, values, config, passwords, profile, environ):
        args = (config, profile, environ, passwords)
        provision = phase(*args, "provision", "admin")
        opening = phase(*args, "openings", "hr")
        config["entitlement_commands"] = list(opening["entries"])
        history.trust.require(
            len(opening["entries"]) == len(config["entitlements"]),
            "HR_HISTORY_K_OPENING_COUNT_DIFFERS",
        )
        state["openings"] = opening_rows(observe(values, config)["rows"])
        adjustments = phase(*args, "adjustments", "hr")
        config["entitlement_commands"] += adjustments["entries"]
        config["expected_balances"] = adjustments["expected_balances"]
        history.trust.require(
            len(config["entitlement_commands"]) == 3 * len(config["entitlements"]),
            "HR_HISTORY_K_ADJUST_COUNT_DIFFERS",
        )
        state["final"] = observe(values, config)
        history.trust.require(
            opening_rows(state["final"]["rows"]) == state["openings"]
            and state["final"]["balances"] == config["expected_balances"],
            "HR_HISTORY_K_OPENINGS_OR_BALANCES_CHANGED",
        )
        return {
            "status": "PASS",
            "provision": provision,
            "openings": opening,
            "adjustments": adjustments,
            "owner_observation": state["final"],
            "sql_business_mutation": False,
        }

    def after_restart(*, values, config, passwords, profile, environ):
        history.trust.require(
            observe(values, config) == state["final"],
            "HR_HISTORY_K_RESTART_CHANGED_LEDGER",
        )
        args = (config, profile, environ, passwords)
        replay = phase(*args, "restart", "hr")
        after = observe(values, config)
        history.trust.require(
            after == state["final"], "HR_HISTORY_K_REPLAY_OR_DENIAL_APPENDED_ROWS"
        )
        return {
            "status": "PASS",
            "public_replay": replay,
            "owner_observation": after,
            "replay_no_duplicate": True,
            "openings_immutable": True,
        }

    def after_history(*, values, config, passwords, profile, environ):
        suspension = phase(config, profile, environ, passwords, "suspend", "admin")
        credentials = read_rows(
            values["urls"]["nex-oa"],
            "SELECT jsonb_build_object('status',status) FROM oa_local_credentials "
            "WHERE tenant_id=%s AND subject_id=%s",
            (config["tenant_id"], config["hr_user"]),
        )
        history.trust.require(
            credentials == [{"status": "PASSWORD_RESET_REQUIRED"}],
            "HR_HISTORY_K_CREDENTIAL_RECOVERY_BYPASSED",
        )
        history.trust.require(
            observe(values, config) == state["final"],
            "HR_HISTORY_K_SUSPENSION_CHANGED_LEDGER",
        )
        return {
            "status": "PASS",
            "suspension_and_reactivation": suspension,
            "credential_state": credentials,
            "ledger_unchanged": True,
            "password_recovery_product_entry": "DEFERRED_NOT_BYPASSED",
        }

    arguments = {
        "execute": True,
        "profile_builder": build_profile,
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
    result.update(
        schema_version="mybee_w80_ca00za9k_installed_entitlements.v1",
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
    print("mybee_w80_ca00za9k_installed_entitlements=" + result["status"].lower())
    return int(result["status"] not in {"PASS", "SOURCE_ADMITTED"})


if __name__ == "__main__":
    raise SystemExit(main())
