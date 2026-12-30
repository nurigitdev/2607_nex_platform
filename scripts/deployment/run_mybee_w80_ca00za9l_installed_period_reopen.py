"""Installed period confirmation/reopen/reclose using existing owner commands."""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ("services/_shared", "scripts/deployment")]

import run_mybee_w80_ca00za9h4_installed_history as history
from nex_runtime import load_env_file
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref as digest
from run_mybee_w80_ca00za9i6_installed_cancellation import read_rows

EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9L_INSTALLED"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00za9l-installed-period-reopen.json"
RUNNER = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9lPeriodReopen.mjs"
TOTALS = (
    "scheduled_regular_minutes",
    "recognized_regular_work_minutes",
    "project_claimable_minutes",
    "paid_non_project_minutes",
    "paid_leave_minutes",
    "unpaid_absence_minutes",
    "approved_overtime_minutes",
    "unresolved_minutes",
)


def build_profile(project):
    return {
        **history.build_profile(project),
        "screen_sequence_start": 1,
        "screenshot_dir": str(ROOT / "reports/mybee" / ("w80-ca00za9l-" + project)),
    }


def browser_phase(config, profile, environ, phase, password):
    result = history.entry.browser_phase(
        environ, config, profile, phase, password, runner=RUNNER
    )
    config["screen_sequence_start"] += len(result.get("screenshots", []))
    return result


def period_rows(values, config):
    parameters = tuple(
        config[key] for key in ("tenant_id", "company_id", "period_start", "period_end")
    )
    where = (
        "WHERE tenant_id=%s AND company_id=%s AND period_start=%s AND period_end=%s "
    )
    return {
        "closes": read_rows(
            values["urls"]["nex-hr"],
            "SELECT to_jsonb(c) FROM hr_attendance_period_close c "
            + where
            + "ORDER BY revision",
            parameters,
        ),
        "capacities": read_rows(
            values["urls"]["nex-hr"],
            "SELECT to_jsonb(c) FROM hr_monthly_attendance_capacity_snapshot c "
            + where
            + "ORDER BY close_revision,employee_ref",
            parameters,
        ),
    }


def validate_rows(rows, config, *, original=None):
    require = history.trust.require
    closes, capacities = rows["closes"], rows["capacities"]
    expected = ["CLOSED"] if original is None else ["CLOSED", "REOPENED", "CLOSED"]
    require(
        [row["close_state"] for row in closes] == expected,
        "HR_HISTORY_L_CLOSE_SEQUENCE_DIFFERS",
    )
    require(
        len({row["operation_id"] for row in closes}) == len(expected)
        and len({row["close_id"] for row in closes}) == len(expected),
        "HR_HISTORY_L_DUPLICATE_IDENTITY",
    )
    for index, row in enumerate(closes):
        require(
            all(
                row[key] == config[key]
                for key in ("tenant_id", "company_id", "period_start", "period_end")
            )
            and row["revision"] == index + 1
            and row["decided_by"] == config["hr_user"]
            and row["unresolved_count"] == 0
            and row["supersedes_close_id"]
            == (closes[index - 1]["close_id"] if index else None),
            "HR_HISTORY_L_OWNER_BINDING_DIFFERS",
        )
        semantics = {
            key: value
            for key, value in row.items()
            if key not in ("close_id", "operation_id", "recorded_at", "semantic_hash")
        }
        require(
            row["semantic_hash"]
            == digest({"domain": "nex.hr.attendance-period-close.v1", **semantics}),
            "HR_HISTORY_L_CLOSE_HASH_DIFFERS",
        )
        require(
            all(
                row[key] == closes[0][key]
                for key in (
                    "roster_hash",
                    "daily_revision_set_hash",
                    "policy_hash",
                    "employee_count",
                    *TOTALS,
                )
            ),
            "HR_HISTORY_L_REOPEN_CHANGED_SOURCE_OR_TOTALS",
        )
        items = [item for item in capacities if item["close_id"] == row["close_id"]]
        require(
            len(items)
            == (row["employee_count"] if row["close_state"] == "CLOSED" else 0),
            "HR_HISTORY_L_CAPACITY_COUNT_DIFFERS",
        )
        require(
            len({item["employee_ref"] for item in items}) == len(items),
            "HR_HISTORY_L_DUPLICATE_EMPLOYEE",
        )
        for item in items:
            require(
                all(
                    item[key] == row[key]
                    for key in ("tenant_id", "company_id", "period_start", "period_end")
                )
                and item["close_revision"] == row["revision"]
                and item["completeness_state"] == "COMPLETE",
                "HR_HISTORY_L_CAPACITY_BINDING_DIFFERS",
            )
        if items:
            require(
                all(sum(item[key] for item in items) == row[key] for key in TOTALS),
                "HR_HISTORY_L_CAPACITY_TOTALS_DIFFER",
            )
    require(
        len(capacities)
        == sum(
            row["employee_count"] for row in closes if row["close_state"] == "CLOSED"
        )
        and len({item["snapshot_id"] for item in capacities}) == len(capacities),
        "HR_HISTORY_L_ORPHAN_OR_DUPLICATE_CAPACITY",
    )
    if original is not None:
        require(
            closes[:1] == original["closes"]
            and capacities[: len(original["capacities"])] == original["capacities"],
            "HR_HISTORY_L_ORIGINAL_MUTATED",
        )
        for entry, row in zip(config["period_commands"], closes[1:], strict=True):
            require(
                row["operation_id"] == entry["input"]["operation_id"]
                and row["close_id"] == entry["result"]["close_id"]
                and row["revision"] == entry["result"]["revision"],
                "HR_HISTORY_L_COMMAND_DIFFERS",
            )
        first = [
            {
                key: value
                for key, value in row.items()
                if key
                not in ("snapshot_id", "close_id", "close_revision", "semantic_hash")
            }
            for row in original["capacities"]
        ]
        latest = [
            {
                key: value
                for key, value in row.items()
                if key
                not in ("snapshot_id", "close_id", "close_revision", "semantic_hash")
            }
            for row in capacities
            if row["close_revision"] == 3
        ]
        require(first == latest, "HR_HISTORY_L_CAPACITY_SOURCE_CHANGED")
    return {
        "status": "PASS",
        "rows": rows,
        "snapshot_hash": digest(rows),
        "read_only_observation": True,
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

    def after_initial_close(*, values, config, passwords, profile, environ):
        original = period_rows(values, config)
        validate_rows(original, config)
        proof = browser_phase(
            config, profile, environ, "reopen-reclose", passwords["hr"]
        )
        config["period_commands"] = proof["entries"]
        state["original"] = original
        state["final"] = validate_rows(
            period_rows(values, config), config, original=original
        )
        config["expected_close_id"] = state["final"]["rows"]["closes"][-1]["close_id"]
        return {
            "status": "PASS",
            "public_commands": proof,
            "owner_observation": state["final"],
            "original_immutable": True,
            "sql_business_mutation": False,
        }

    def after_restart(*, values, config, passwords, profile, environ):
        require = history.trust.require
        require(
            validate_rows(
                period_rows(values, config), config, original=state["original"]
            )
            == state["final"],
            "HR_HISTORY_L_RESTART_MUTATED_HISTORY",
        )
        replay = browser_phase(config, profile, environ, "restart", passwords["hr"])
        require(
            validate_rows(
                period_rows(values, config), config, original=state["original"]
            )
            == state["final"],
            "HR_HISTORY_L_REPLAY_OR_DENIAL_APPENDED_ROWS",
        )
        return {
            "status": "PASS",
            "public_replay": replay,
            "owner_observation": state["final"],
            "replay_no_duplicate": True,
        }

    arguments = {
        "execute": True,
        "profile_builder": build_profile,
        "after_initial_close_hook": after_initial_close,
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
        schema_version="mybee_w80_ca00za9l_installed_period_reopen.v1",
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
    print("mybee_w80_ca00za9l_installed_period_reopen=" + result["status"].lower())
    return int(result["status"] not in {"PASS", "SOURCE_ADMITTED"})


if __name__ == "__main__":
    raise SystemExit(main())
