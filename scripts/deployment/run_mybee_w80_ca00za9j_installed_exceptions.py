"""Supplement parent row 5 through existing public approval and signed delivery."""

import argparse
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ("services/_shared", "scripts/deployment")]

import run_mybee_w80_ca00za9h4_installed_history as history
from nex_runtime import load_env_file
from nex_runtime.hr_effect_contracts import HrEffectSource
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from run_mybee_w80_ca00za9i6_installed_cancellation import read_rows

EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9J_INSTALLED"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00za9j-installed-exceptions.json"
RUNNER = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9jExceptions.mjs"
EXCEPTIONS = {
    "HR.DIRECT_ATTENDANCE.REQUEST": ("DIRECT_TO_SITE", "BUSINESS_TRIP", "REMOTE_WORK"),
    "HR.ATTENDANCE.ADJUST": (
        "MISSING_IN",
        "MISSING_OUT",
        "DEVICE_FAILURE",
        "ATTENDANCE_CORRECTION",
    ),
}


def build_profile(project):
    config = history.build_profile(project)
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    config.update(
        screen_sequence_start=1,
        screenshot_dir=str(ROOT / "reports/mybee" / ("w80-ca00za9j-" + project)),
        exception_definition_ids={operation: str(uuid4()) for operation in EXCEPTIONS},
        exception_inputs=[],
    )
    for operation, kinds in EXCEPTIONS.items():
        for kind in kinds:
            config["exception_inputs"].append(
                {
                    "operation": operation,
                    "kind": kind,
                    "document_id": str(uuid4()),
                    "revision_id": str(uuid4()),
                    "reject": False,
                    "day": str(
                        today + timedelta(days=len(config["exception_inputs"]) + 1)
                    ),
                }
            )
    config["exception_inputs"].insert(
        0,
        {
            **config["exception_inputs"][0],
            "document_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "reject": True,
        },
    )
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


def effect_rows(values, config):
    parameters = (
        config["tenant_id"],
        [x["document_id"] for x in config["exception_documents"]],
    )
    return {
        "sources": read_rows(
            values["urls"]["nex-eos"],
            "SELECT jsonb_build_object('operation',to_jsonb(o),'outbox',to_jsonb(b)) "
            "FROM eos_business_operation o LEFT JOIN eos_outbox b "
            "ON o.tenant_id=b.tenant_id AND o.business_operation_id=b.business_operation_id "
            "WHERE o.tenant_id=%s AND o.result_json->'hr_effect_authority'->>'document_id' "
            "=ANY(%s) ORDER BY o.business_operation_id",
            parameters,
        ),
        "receipts": read_rows(
            values["urls"]["nex-hr"],
            "SELECT to_jsonb(r) FROM hr_approval_effect_receipt r WHERE tenant_id=%s "
            "AND authority_receipt_json->>'document_id'=ANY(%s) ORDER BY effect_id",
            parameters,
        ),
        "exceptions": read_rows(
            values["urls"]["nex-hr"],
            "SELECT to_jsonb(e) FROM hr_attendance_exception e "
            "JOIN hr_approval_effect_receipt r ON e.tenant_id=r.tenant_id "
            "AND e.effect_receipt_id=r.effect_receipt_id WHERE r.tenant_id=%s "
            "AND r.authority_receipt_json->>'document_id'=ANY(%s) ORDER BY e.exception_id",
            parameters,
        ),
    }


def validate_effect_rows(rows, config):
    require = history.trust.require
    approved = {
        x["document_id"]: x for x in config["exception_documents"] if not x["reject"]
    }
    sources = {}
    for row in rows["sources"]:
        operation, event = row["operation"], row["outbox"]
        authority = operation["result_json"]["hr_effect_authority"]
        document = authority["document_id"]
        require(
            document in approved and document not in sources,
            "HR_J_UNEXPECTED_OR_DUPLICATE_EFFECT",
        )
        if event is None or event["delivery_state"] != "PUBLISHED":
            return False
        source = HrEffectSource.model_validate(
            {
                "authority": authority,
                "delivery": {
                    key: event[key]
                    for key in (
                        "event_id",
                        "tenant_id",
                        "business_operation_id",
                        "event_type",
                        "event_payload",
                        "event_payload_hash",
                    )
                },
            }
        )
        expected = approved[document]
        require(
            operation["commit_state"] == "COMMITTED"
            and source.authority.tenant_id == config["tenant_id"]
            and str(source.authority.company_id) == config["company_id"]
            and source.authority.employee_ref == config["hr_user"]
            and source.authority.canonical_operation_id == expected["operation"]
            and source.authority.document_content_hash == expected["content_hash"]
            and source.authority.effect.exception_kind == expected["kind"]
            and source.authority.effect.recognized_minutes == 480
            and source.authority.effect.effective_from.astimezone(
                ZoneInfo("Asia/Seoul")
            )
            .date()
            .isoformat()
            == expected["day"],
            "HR_J_SOURCE_BINDING_DIFFERS",
        )
        sources[document] = source
    require(
        len(rows["receipts"]) <= len(approved)
        and len(rows["exceptions"]) <= len(approved),
        "HR_J_DUPLICATE_MATERIALIZATION",
    )
    if (
        len(sources) != len(approved)
        or len(rows["receipts"]) != len(approved)
        or len(rows["exceptions"]) != len(approved)
    ):
        return False
    receipts = {row["effect_id"]: row for row in rows["receipts"]}
    exceptions = {row["effect_receipt_id"]: row for row in rows["exceptions"]}
    require(
        len(receipts) == len(exceptions) == len(approved), "HR_J_DUPLICATE_IDENTITY"
    )
    for source in sources.values():
        receipt = receipts.get(str(source.authority.effect_id), {})
        exception = exceptions.get(receipt.get("effect_receipt_id"), {})
        require(
            receipt.get("authority_receipt_json")
            == source.authority.model_dump(mode="json")
            and receipt.get("tenant_id") == source.authority.tenant_id
            and receipt.get("company_id") == str(source.authority.company_id)
            and receipt.get("employee_ref") == source.authority.employee_ref
            and receipt.get("source_schema_version") == source.authority.schema_version
            and receipt.get("effect_semantic_hash")
            == source.authority.effect_semantic_hash
            and receipt.get("event_id") == str(source.delivery.event_id)
            and receipt.get("event_payload_hash") == source.delivery.event_payload_hash
            and all(
                exception.get(key) == receipt.get(key)
                for key in ("tenant_id", "company_id", "employee_ref")
            )
            and exception.get("exception_kind")
            == source.authority.effect.exception_kind
            and exception.get("recognized_minutes")
            == source.authority.effect.recognized_minutes
            and exception.get("approval_proof_ref") == str(source.authority.case_id)
            and datetime.fromisoformat(exception["effective_from"])
            == source.authority.effect.effective_from
            and datetime.fromisoformat(exception["effective_until"])
            == source.authority.effect.effective_until,
            "HR_J_MATERIALIZATION_DIFFERS",
        )
    return True


def observe_effects(values, config, *, timeout_seconds=180):
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        rows = effect_rows(values, config)
        if validate_effect_rows(rows, config):
            return {
                "status": "PASS",
                "snapshot_hash": semantic_sha256_hash_ref(rows),
                "approved_effects": len(rows["sources"]),
                "rejected_effects": 0,
                "read_only_observation": True,
                "rows": rows,
            }
        time.sleep(1)
    raise RuntimeError("HR_J_BOUNDED_EFFECT_DELIVERY_TIMEOUT")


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
        provision = browser_phase(
            config, profile, environ, "provision", passwords["admin"]
        )
        documents = browser_phase(
            config, profile, environ, "exceptions", passwords["hr"]
        )
        config["exception_documents"] = documents["documents"]
        state["effects"] = observe_effects(values, config)
        return {
            "status": "PASS",
            "provision": provision,
            "documents": documents,
            "signed_effect_observation": state["effects"],
            "sql_business_mutation": False,
        }

    def after_restart(*, values, config, passwords, profile, environ):
        before = observe_effects(values, config)
        history.trust.require(
            before == state["effects"], "HR_J_RESTART_CHANGED_EFFECTS"
        )
        replay = browser_phase(config, profile, environ, "restart", passwords["hr"])
        after = observe_effects(values, config)
        history.trust.require(after == before, "HR_J_REPLAY_DUPLICATED_EFFECTS")
        return {
            "status": "PASS",
            "public_replay": replay,
            "effects_immutable": True,
            "replay_no_duplicate": True,
            "signed_effect_observation": after,
        }

    arguments = {
        "execute": True,
        "profile_builder": build_profile,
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
        schema_version="mybee_w80_ca00za9j_installed_exceptions.v1",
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
    print("mybee_w80_ca00za9j_installed_exceptions=" + result["status"].lower())
    return int(result["status"] not in {"PASS", "SOURCE_ADMITTED"})


if __name__ == "__main__":
    raise SystemExit(main())
