#!/usr/bin/env python3
"""Installed consistent nine-schema logical recovery through existing APIs."""

import argparse
import os
import subprocess
from pathlib import Path

import run_mybee_w80_ca00za9i6_installed_cancellation as cancellation
from installed_schema_recovery import recover_owned_schemas, require

history = cancellation.history
ROOT = history.ROOT
EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9R_INSTALLED"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00za9r-installed-logical-dr.json"
RUNNER = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9rLogicalDr.mjs"
WRITERS = (
    "nex-oa",
    "nex-ae-api",
    "nex-wc",
    "nex-eos",
    "nex-hr",
    *history.installed.CURRENT_DOMAIN_PROCESSES,
)
TABLES = ("hr_approval_effect_receipt", "hr_leave_balance_event")


def build_profile(project):
    config = cancellation.build_profile(project)
    config.update(
        leave_classes=["ANNUAL_LEAVE"],
        leave_end=config["leave_start"],
        screenshot_dir=str(ROOT / "reports/mybee" / ("w80-ca00za9r-" + project)),
        replay_commands_file=str(
            ROOT / "reports/private" / project / "dr-replay.jsonl"
        ),
    )
    return config


def browser(config, profile, environ, phase, password):
    proof = history.entry.browser_phase(
        environ, config, profile, phase, password, runner=RUNNER
    )
    config["screen_sequence_start"] += len(proof.get("screenshots", []))
    return proof


def compose(values, *args):
    return history.installed._compose(values["runtime_env"], root=ROOT, arguments=args)


def require_stopped(values):
    identities = compose(values, "ps", "-a", "-q", *WRITERS).stdout.split()
    require(len(identities) == len(WRITERS), "WRITER_INVENTORY_DIFFERS")
    states = subprocess.check_output(
        ["docker", "inspect", "--format", "{{.State.Running}}", *identities],
        env=values["runtime_env"],
        text=True,
    ).split()
    require(
        len(states) == len(WRITERS) and set(states) == {"false"}, "WRITER_STILL_RUNNING"
    )
    return {"status": "ALL_STOPPED", "service_count": len(states), "running_count": 0}


def run_acceptance(env, *, execute=False, image_report=None, ae_image_report=None):
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {
            "status": "SOURCE_ADMITTED",
            "executed": False,
            "logical_dr_installed_acceptance": "NOT_GRANTED",
            "provider_contacted": False,
            "parent_a9_installed_acceptance": "NOT_GRANTED",
            "stage_b_entry": "BLOCK",
        }
    state = {}

    def setup(*, values, config, passwords, profile, environ):
        proof = {
            "provision": browser(
                config, profile, environ, "provision", passwords["admin"]
            )
        }
        proof["originals"] = browser(
            config, profile, environ, "originals", passwords["hr"]
        )
        config["originals"] = proof["originals"]["originals"]
        state["originals"] = cancellation.original_snapshot(values, config)
        state["close"] = history.close_snapshot(
            values["urls"]["nex-hr"], config["tenant_id"]
        )
        state["before_cancel"] = history.row_snapshot(
            values["urls"]["nex-hr"], config["tenant_id"], TABLES
        )
        compose(values, "stop", "nex-eos-outbox-publisher")
        proof["pending"] = browser(config, profile, environ, "fault", passwords["hr"])
        config["fault_cancellation"] = proof["pending"]["cancellation"]
        compose(values, "stop", *WRITERS)
        quiesced = require_stopped(values)
        private = Path(config["replay_commands_file"]).parent
        backup_root = private.parent / (private.name + "-logical-backups")
        recovery = recover_owned_schemas(
            values["urls"],
            history.trust.current_test_databases(),
            backup_root,
            database_root=ROOT / "database",
            owned_namespaces=values["owned_database_namespaces"],
            quiesced=quiesced,
        )
        recovery["archive_relative_path"] = backup_root.relative_to(ROOT).as_posix()
        state["recovery"] = recovery
        require(
            cancellation.original_snapshot(values, config) == state["originals"],
            "RECOVERY_CHANGED_ORIGINAL",
        )
        require(
            history.row_snapshot(values["urls"]["nex-hr"], config["tenant_id"], TABLES)
            == state["before_cancel"],
            "PENDING_EFFECT_EARLY_APPLIED",
        )
        return {
            "status": "PASS",
            "public_commands": proof,
            "quiesced": quiesced,
            "logical_recovery": recovery,
        }

    def restarted(*, values, config, passwords, profile, environ):
        first = browser(config, profile, environ, "restored", passwords["hr"])
        committed = history.row_snapshot(
            values["urls"]["nex-hr"], config["tenant_id"], TABLES
        )
        require(
            committed[TABLES[0]]["count"]
            == state["before_cancel"][TABLES[0]]["count"] + 1
            and committed[TABLES[1]]["count"]
            == state["before_cancel"][TABLES[1]]["count"] + 2,
            "COMPENSATION_COUNT_DIFFERS",
        )
        workers = history.installed.CURRENT_JOURNEY_WORKERS
        previous = history.installed._heartbeats(
            values["urls"], worker_inventory=workers
        )
        compose(values, "restart", *WRITERS)
        history.installed._wait_for_service_readiness(values["runtime_dir"])
        history.trust.wait_for_hr_readiness(
            values["runtime_dir"] / "tls/platform-ca.crt"
        )
        heartbeat = history.installed._wait_for_heartbeats(
            values["urls"], previous=previous, worker_inventory=workers
        )
        second = browser(config, profile, environ, "restarted-again", passwords["hr"])
        require(
            history.row_snapshot(values["urls"]["nex-hr"], config["tenant_id"], TABLES)
            == committed,
            "RESTART_REPLAY_DUPLICATED_ROWS",
        )
        require(
            cancellation.original_snapshot(values, config) == state["originals"],
            "ORIGINAL_HISTORY_CHANGED",
        )
        require(
            history.close_snapshot(values["urls"]["nex-hr"], config["tenant_id"])
            == state["close"],
            "CONFIRMED_CLOSE_CHANGED",
        )
        state["restart"] = {
            "status": "PASS",
            "first": first,
            "second": second,
            "business_rows_unchanged_after_replay_restart": True,
            "committed": committed,
            "second_restart_heartbeats": heartbeat,
            "signed_balances": cancellation.signed_balances(values, config),
        }
        return state["restart"]

    arguments = {
        "execute": True,
        "profile_builder": build_profile,
        "after_setup_hook": setup,
        "after_restart_hook": restarted,
    }
    if image_report is not None:
        arguments["image_report"] = image_report
    if ae_image_report is not None:
        arguments["ae_image_report"] = ae_image_report
    result = history.run_acceptance({**env, history.EXECUTION_ENV: "1"}, **arguments)
    if result.get("status") == "PASS":
        try:
            require(
                all(
                    result.get(k) is True
                    for k in ("actual_postgres", "actual_openbao", "actual_compose")
                )
                and result.get("cleanup", {}).get("zero_residue") is True
                and state.get("recovery", {}).get("status") == "PASS"
                and state.get("restart", {}).get("status") == "PASS",
                "REQUIRED_INSTALLED_PROOF_MISSING",
            )
        except RuntimeError as error:
            result.update(status="FAIL", failure_code=str(error))
    result.update(
        schema_version="mybee_w80_ca00za9r_installed_logical_dr.v1",
        logical_dr_installed_acceptance="GRANTED"
        if result["status"] == "PASS"
        else "NOT_GRANTED",
        recovery=state.get("recovery", {}),
        recovery_restart=state.get("restart", {}),
        provider_contacted=False,
        parent_a9_installed_acceptance="NOT_GRANTED",
        stage_b_entry="BLOCK",
    )
    return result


def main():
    from nex_runtime import load_env_file

    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--image-report", type=Path)
    parser.add_argument("--ae-image-report", type=Path)
    parser.add_argument("--report", type=Path, default=REPORT)
    args = parser.parse_args()
    if args.report.exists():
        raise ValueError("Preserve prior installed DR receipts")
    if args.env_file:
        load_env_file(args.env_file)
    result = run_acceptance(
        dict(os.environ),
        execute=args.execute,
        image_report=args.image_report,
        ae_image_report=args.ae_image_report,
    )
    history.installed._write_report(args.report, result)
    print("mybee_w80_ca00za9r_installed_logical_dr=" + result["status"].lower())
    return int(result["status"] not in {"PASS", "SOURCE_ADMITTED"})


if __name__ == "__main__":
    raise SystemExit(main())
