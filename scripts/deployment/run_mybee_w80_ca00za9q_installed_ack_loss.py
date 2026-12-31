#!/usr/bin/env python3
"""Installed post-commit response loss over actual signed EOS-to-HR delivery."""

import argparse
import ipaddress
import json
import os
import subprocess
import time
from pathlib import Path

import run_mybee_w80_ca00za9i6_installed_cancellation as cancellation
from installed_response_loss import write_control
from nex_runtime import load_env_file
from nex_runtime.hr_effect_contracts import HrEffectAck, HrEffectDelivery

history = cancellation.history
ROOT = history.ROOT
EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9Q_INSTALLED"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00za9q-installed-ack-loss.json"
RUNNER = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9qAckLoss.mjs"
PUBLISHER = "nex-eos-outbox-publisher"
TABLES = ("hr_approval_effect_receipt", "hr_leave_balance_event")


def build_profile(project):
    config = cancellation.build_profile(project)
    config.update(
        leave_classes=["ANNUAL_LEAVE"],
        leave_end=config["leave_start"],
        screenshot_dir=str(ROOT / "reports/mybee" / ("w80-ca00za9q-" + project)),
    )
    return config


def browser(config, profile, environ, phase, password):
    result = history.entry.browser_phase(
        environ, config, profile, phase, password, runner=RUNNER
    )
    config["screen_sequence_start"] += len(result.get("screenshots", []))
    return result


def outbox(values, config):
    target = config["fault_cancellation"]["status"]
    rows = cancellation.read_rows(
        values["urls"]["nex-eos"],
        "SELECT to_jsonb(t) FROM eos_outbox t WHERE tenant_id=%s AND event_id=%s",
        (config["tenant_id"], target["event_id"]),
    )
    history.trust.require(
        len(rows) == 1
        and rows[0]["event_payload_hash"] == target["event_payload_hash"],
        "HR_ACK_LOSS_EVENT_IDENTITY_CHANGED",
    )
    return rows[0]


def observe_commit(values, config, body, status, raw_ack):
    delivery = HrEffectDelivery.model_validate(body)
    ack = HrEffectAck.model_validate(raw_ack)
    expected = config["fault_cancellation"]["status"]
    history.trust.require(
        status == 200
        and str(delivery.event_id) == expected["event_id"]
        and delivery.event_payload_hash == expected["event_payload_hash"]
        and ack.event_id == delivery.event_id
        and ack.event_payload_hash == delivery.event_payload_hash
        and ack.effect_id == delivery.event_payload.effect_id
        and ack.effect_semantic_hash == delivery.event_payload.effect_semantic_hash,
        "HR_ACK_LOSS_REAL_ACK_DIFFERS",
    )
    receipts = cancellation.read_rows(
        values["urls"]["nex-hr"],
        "SELECT to_jsonb(t) FROM hr_approval_effect_receipt t "
        "WHERE tenant_id=%s AND effect_id=%s",
        (config["tenant_id"], str(ack.effect_id)),
    )
    history.trust.require(
        len(receipts) == 1
        and receipts[0]["effect_receipt_id"] == str(ack.effect_receipt_id)
        and receipts[0]["event_id"] == str(ack.event_id)
        and receipts[0]["event_payload_hash"] == ack.event_payload_hash,
        "HR_ACK_LOSS_COMMITTED_RECEIPT_MISSING",
    )
    return {
        "receipt_id": str(ack.effect_receipt_id),
        "event_id": str(ack.event_id),
        "effect_id": str(ack.effect_id),
        "ledger": history.row_snapshot(
            values["urls"]["nex-hr"], config["tenant_id"], TABLES
        ),
        "select_only": True,
    }


def wait_outbox(values, config, state, *, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        row = outbox(values, config)
        if row["delivery_state"] == state and row["attempt_count"] >= 1:
            return {
                key: row[key]
                for key in (
                    "event_id",
                    "event_payload_hash",
                    "delivery_state",
                    "attempt_count",
                    "last_error_code",
                    "published_at",
                    "recovery_history",
                )
            }
        time.sleep(0.1)
    raise RuntimeError("HR_ACK_LOSS_OUTBOX_STATE_NOT_OBSERVED")


def publisher_override(values, control, address=None):
    path = values["runtime_dir"] / "ack-loss-publisher.json"
    services = {
        "ack-response-loss": {
            "image": values["runtime_env"]["NEX_HR_RUNTIME_IMAGE"],
            "entrypoint": ["python", "/gate.py", "/control"],
            "user": f"{os.getuid()}:{os.getgid()}",
            "read_only": True,
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "networks": ["service"],
            "pids_limit": 32,
            "mem_limit": "128m",
            "volumes": [
                f"{control}:/control",
                f"{ROOT / 'scripts/deployment/installed_response_loss.py'}:/gate.py:ro",
                *[
                    f"{values['runtime_dir'] / 'tls' / name}:/tls/{name}:ro"
                    for name in ("platform.crt", "platform.key", "platform-ca.crt")
                ],
            ],
        }
    }
    if address is not None:
        ipaddress.ip_address(address)
        services[PUBLISHER] = {
            "environment": {"NEX_HR_BASE_URL": "https://hr.nex-staging.test:9443"},
            "extra_hosts": [f"hr.nex-staging.test:{address}"],
        }
    path.write_text(json.dumps({"services": services}))
    path.chmod(0o600)
    return path


def read_control(path, *, timeout=90, predicate=lambda value: True):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            value = json.loads(path.read_text())
            if value.get("errors"):
                raise RuntimeError("HR_ACK_LOSS_FORWARDER_REJECTED_REAL_RESPONSE")
            if predicate(value):
                return value
        time.sleep(0.1)
    raise RuntimeError("HR_ACK_LOSS_CONTROL_DEADLINE")


def forwarder_address(values, compose, override):
    identity = compose(
        values, "-f", str(override), "ps", "-q", "ack-response-loss"
    ).stdout.strip()
    history.trust.require(bool(identity), "HR_ACK_LOSS_FORWARDER_NOT_CREATED")
    networks = json.loads(
        subprocess.check_output(
            [
                "docker",
                "inspect",
                "--format",
                "{{json .NetworkSettings.Networks}}",
                identity,
            ],
            env=values["runtime_env"],
            text=True,
        )
    )
    project = values["runtime_env"]["NEX_CANONICAL_PLATFORM_COMPOSE_PROJECT"]
    address = networks[project + "_service"]["IPAddress"]
    ipaddress.ip_address(address)
    return address


def require_installed_proof(result, state):
    history.trust.require(
        result.get("status") == "PASS"
        and all(
            result.get(key) is True
            for key in ("actual_compose", "actual_postgres", "actual_openbao")
        )
        and result.get("cleanup", {}).get("zero_residue") is True
        and state.get("proof", {}).get("status") == "PASS"
        and state.get("restarted", {}).get("status") == "PASS",
        "HR_ACK_LOSS_REQUIRED_INSTALLED_PROOF_MISSING",
    )


def run_acceptance(env, *, execute=False, image_report=None, ae_image_report=None):
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {
            "status": "SOURCE_ADMITTED",
            "executed": False,
            "ack_loss_installed_acceptance": "NOT_GRANTED",
            "provider_contacted": False,
            "stage_b_entry": "BLOCK",
        }
    state = {}

    def compose(values, *args):
        return history.installed._compose(
            values["runtime_env"], root=ROOT, arguments=args
        )

    def setup(*, values, config, passwords, profile, environ):
        proofs = {
            "provision": browser(
                config, profile, environ, "provision", passwords["admin"]
            )
        }
        proofs["originals"] = browser(
            config, profile, environ, "originals", passwords["hr"]
        )
        config["originals"] = proofs["originals"]["originals"]
        state["originals"] = cancellation.original_snapshot(values, config)
        compose(values, "stop", PUBLISHER)
        proofs["approved_cancellation"] = browser(
            config, profile, environ, "fault", passwords["hr"]
        )
        config["fault_cancellation"] = proofs["approved_cancellation"]["cancellation"]
        state["before"] = history.row_snapshot(
            values["urls"]["nex-hr"], config["tenant_id"], TABLES
        )
        target = config["fault_cancellation"]["status"]
        control = values["runtime_dir"] / "ack-loss"
        control.mkdir(mode=0o700)
        write_control(
            control / "config.json",
            {
                "certificate": "/tls/platform.crt",
                "private_key": "/tls/platform.key",
                "ca_file": "/tls/platform-ca.crt",
                "upstream_host": "hr.nex-staging.test",
                "upstream_port": 8443,
                "connect_host": "traefik",
                "bind_port": 9443,
                "path": "/internal/v1/approval-effects",
                "identity": {
                    "tenant_id": config["tenant_id"],
                    "event_id": target["event_id"],
                    "event_payload_hash": target["event_payload_hash"],
                },
            },
        )
        state["control"] = control
        override = publisher_override(values, control)
        compose(
            values, "-f", str(override), "up", "-d", "--no-deps", "ack-response-loss"
        )
        read_control(control / "ready.json")
        override = publisher_override(
            values, control, forwarder_address(values, compose, override)
        )
        compose(
            values,
            "-f",
            str(override),
            "up",
            "-d",
            "--no-deps",
            "--force-recreate",
            PUBLISHER,
        )
        observed = read_control(control / "awaiting-commit.json")
        commit = observe_commit(
            values, config, observed["body"], observed["status"], observed["ack"]
        )
        from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

        write_control(
            control / "approved.json",
            {
                "request_hash": semantic_sha256_hash_ref(observed["body"]),
                "response_hash": semantic_sha256_hash_ref(observed["ack"]),
                "committed": commit,
            },
        )
        discarded = read_control(
            control / "state.json", predicate=lambda value: value["dropped"]
        )
        pending = wait_outbox(values, config, "PENDING")
        history.trust.require(
            pending["published_at"] is None
            and pending["last_error_code"] == "EOS_HR_EFFECT_DELIVERY_UNCONFIRMED",
            "HR_ACK_LOSS_NOT_RETRYABLE",
        )
        compose(values, "stop", PUBLISHER)
        committed = history.row_snapshot(
            values["urls"]["nex-hr"], config["tenant_id"], TABLES
        )
        history.trust.require(
            committed[TABLES[0]]["count"] == state["before"][TABLES[0]]["count"] + 1
            and committed[TABLES[1]]["count"]
            == state["before"][TABLES[1]]["count"] + 2,
            "HR_ACK_LOSS_COMPENSATION_COUNTS_DIFFER",
        )
        state["committed"] = committed
        state["proof"] = {
            "status": "PASS",
            "pending": pending,
            "committed": committed,
            "real_ack_discarded": True,
            "forwarded_responses": discarded["proofs"],
            "public_commands": proofs,
        }
        proofs["pending_public_view"] = browser(
            config, profile, environ, "pending", passwords["hr"]
        )
        (control / "allow-retry").touch(mode=0o600)
        return state["proof"]

    def restarted(*, values, config, passwords, profile, environ):
        published = wait_outbox(values, config, "PUBLISHED")
        control = state["control"]
        gate = read_control(
            control / "state.json", predicate=lambda value: len(value["proofs"]) >= 2
        )
        acknowledged = [p for p in gate["proofs"] if p["upstream_status"] == 200]
        history.trust.require(
            published["attempt_count"] >= 2
            and not published["recovery_history"]
            and published["published_at"] is not None
            and not gate["errors"]
            and len(acknowledged) >= 2
            and len({p["request_hash"] for p in gate["proofs"]}) == 1
            and len({p["response_hash"] for p in acknowledged}) == 1
            and history.row_snapshot(
                values["urls"]["nex-hr"], config["tenant_id"], TABLES
            )
            == state["committed"]
            and cancellation.original_snapshot(values, config) == state["originals"],
            "HR_ACK_LOSS_RESTART_REPLAY_DIFFERS",
        )
        public = browser(config, profile, environ, "applied", passwords["hr"])
        state["restarted"] = {
            "status": "PASS",
            "published": published,
            "forwarded_responses": gate["proofs"],
            "public_read": public,
            "signed_balances": cancellation.signed_balances(values, config),
            "originals_immutable": True,
            "same_receipt_no_duplicate_compensation": True,
            "temporary_gate_cleanup": "CANONICAL_COMPOSE_FINALIZER",
        }
        return state["restarted"]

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
            require_installed_proof(result, state)
        except RuntimeError:
            result.update(
                status="FAIL",
                failure_code="HR_ACK_LOSS_REQUIRED_INSTALLED_PROOF_MISSING",
            )
    result.update(
        schema_version="mybee_w80_ca00za9q_installed_ack_loss.v1",
        ack_loss_installed_acceptance="GRANTED"
        if result["status"] == "PASS"
        else "NOT_GRANTED",
        provider_contacted=False,
        parent_a9_installed_acceptance="NOT_GRANTED",
        stage_b_entry="BLOCK",
    )
    result["ack_loss_fault_observation"] = state.get("proof", {})
    result["ack_loss_restart_observation"] = state.get("restarted", {})
    result["temporary_gate_removed"] = (
        result.get("cleanup", {}).get("docker", {}).get("zero_residue") is True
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
        raise ValueError("Preserve prior installed receipts")
    if args.env_file:
        load_env_file(args.env_file)
    result = run_acceptance(
        dict(os.environ),
        execute=args.execute,
        image_report=args.image_report,
        ae_image_report=args.ae_image_report,
    )
    history.installed._write_report(args.report, result)
    print("mybee_w80_ca00za9q_installed_ack_loss=" + result["status"].lower())
    return int(result["status"] not in {"PASS", "SOURCE_ADMITTED"})


if __name__ == "__main__":
    raise SystemExit(main())
