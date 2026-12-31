"""Current manager scopes over independently reviewed historical inputs."""

import argparse
import os
import sys
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ("services/_shared", "scripts/deployment")]

import run_mybee_w80_ca00za9h4_installed_history as history
from nex_runtime import load_env_file
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref as digest
from run_mybee_w80_ca00za9i6_installed_cancellation import read_rows

EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9N_INSTALLED"
REPORT = ROOT / "reports/deployment/mybee-w80-ca00za9n-installed-manager-review.json"
RUNNER = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9nManagerReview.mjs"


def build_profile(project):
    config = history.build_profile(project)
    group, team_a, team_b = (str(uuid4()) for _ in range(3))
    config.update(
        screen_sequence_start=1,
        screenshot_dir=str(ROOT / "reports/mybee" / ("w80-ca00za9n-" + project)),
        reopen_operation_id=str(uuid4()),
        replacement_assignment_id=str(uuid4()),
        reconcile_non_workdays=True,
        units=[
            {
                "org_unit_id": group,
                "org_unit_code": "N-GROUP",
                "name": "검토 그룹",
                "org_unit_type": "GROUP",
                "parent_org_unit_id": config["org_id"],
            },
            {
                "org_unit_id": team_a,
                "org_unit_code": "N-TEAM-A",
                "name": "검토 가팀",
                "org_unit_type": "TEAM",
                "parent_org_unit_id": group,
            },
            {
                "org_unit_id": team_b,
                "org_unit_code": "N-TEAM-B",
                "name": "검토 나팀",
                "org_unit_type": "TEAM",
                "parent_org_unit_id": group,
            },
        ],
    )
    people = []
    for alias, subject, name, unit, position in (
        ("manager", "TEAM-A-LEADER", "이전 팀장", team_a, "TEAM_LEAD"),
        ("peer", "TEAM-B-LEADER", "다른 팀장", team_b, "TEAM_LEAD"),
        ("group", "GROUP-LEADER", "검토 그룹장", group, "GROUP_LEAD"),
        ("replacement", "TEAM-A-NEXT", "새 팀장", team_a, None),
        ("member_a", "TEAM-A-MEMBER", "팀원 가", team_a, None),
        ("member_b", "TEAM-B-MEMBER", "팀원 나", team_b, None),
    ):
        config[alias + "_user"] = subject
        manager = alias in {"manager", "peer", "group", "replacement"}
        people.append(
            {
                "alias": alias,
                "subject_id": subject,
                "name": name,
                "org_unit_id": unit,
                "command_id": str(uuid4()),
                "membership_id": str(uuid4()),
                "profile": "ATTENDANCE_MANAGER" if manager else "ORDINARY_USER",
                **(
                    {
                        "position_id": str(uuid4()),
                        "assignment_id": str(uuid4()),
                        "position_type": position,
                    }
                    if position
                    else {}
                ),
            }
        )
    config["people"] = people
    population = [
        config[key]
        for key in ("hr_user", "manager_user", "member_a_user", "member_b_user")
    ]
    config["history_population_subject_ids"] = population
    first, last = (
        date.fromisoformat(config["period_start"]),
        date.fromisoformat(config["period_end"]),
    )
    period = {
        "valid_from": f"{first - timedelta(days=1)}T00:00:00+09:00",
        "valid_until": f"{last + timedelta(days=2)}T00:00:00+09:00",
    }
    by_subject = {person["subject_id"]: person for person in people}
    config["history_source_facts"] = {
        "organizations": [
            {"org_unit_id": config["org_id"], "org_unit_type": "COMPANY", **period},
            *[
                {
                    key: value
                    for key, value in unit.items()
                    if key in {"org_unit_id", "parent_org_unit_id", "org_unit_type"}
                }
                | period
                for unit in config["units"]
            ],
        ],
        "memberships": [
            {
                "source_record_ref": f"input:primary:{subject}",
                "org_unit_id": by_subject[subject]["org_unit_id"]
                if subject in by_subject
                else config["org_id"],
                "subject_id": subject,
                **period,
            }
            for subject in population
        ],
        "leadership": [
            {
                "source_record_ref": "input:past-team-leader",
                "org_unit_id": team_a,
                "subject_id": config["manager_user"],
                "position_type": "TEAM_LEAD",
                **period,
            }
        ],
    }
    review = first
    while review.weekday() >= 5:
        review += timedelta(days=1)
    config["review_date"] = review.isoformat()
    config["additional_input_digests"] = {
        subject: digest(
            {
                "employee_ref": subject,
                "occurred_at": f"{review}T17:00:00+09:00",
                "event_type": "ACCESS_IN",
            }
        )
        for subject in population
    }
    config["expected_subjects"] = {
        "manager": [config["manager_user"], config["member_a_user"]],
        "peer": [config["member_b_user"]],
        "group": [
            config["manager_user"],
            config["member_a_user"],
            config["member_b_user"],
        ],
    }
    return config


def browser_phase(config, profile, environ, phase, password):
    result = history.entry.browser_phase(
        environ, config, profile, phase, password, runner=RUNNER
    )
    config["screen_sequence_start"] += len(result.get("screenshots", []))
    return result


def observe_rows(values, config):
    parameters = (
        config["tenant_id"],
        config["company_id"],
        config["period_start"],
        config["period_end"],
    )
    where = "WHERE tenant_id=%s AND company_id=%s AND "
    return {
        "days": read_rows(
            values["urls"]["nex-hr"],
            "SELECT to_jsonb(d) FROM hr_attendance_day_revision d "
            + where
            + "business_date BETWEEN %s AND %s ORDER BY employee_ref,business_date,revision",
            parameters,
        ),
        "closes": read_rows(
            values["urls"]["nex-hr"],
            "SELECT to_jsonb(c) FROM hr_attendance_period_close c "
            + where
            + "period_start=%s AND period_end=%s ORDER BY revision",
            parameters,
        ),
        "capacities": read_rows(
            values["urls"]["nex-hr"],
            "SELECT to_jsonb(c) FROM hr_monthly_attendance_capacity_snapshot c "
            + where
            + "period_start=%s AND period_end=%s ORDER BY close_revision,employee_ref",
            parameters,
        ),
    }


def leadership_rows(values, config):
    return read_rows(
        values["urls"]["nex-eos"],
        "SELECT to_jsonb(h) FROM eos_position_assignment_history h WHERE tenant_id=%s ORDER BY recorded_at,assignment_history_id",
        (config["tenant_id"],),
    )


def validate_observation(rows, config, original):
    require = history.trust.require
    population = set(config["history_population_subject_ids"])
    days = (
        date.fromisoformat(config["period_end"])
        - date.fromisoformat(config["period_start"])
    ).days + 1
    require(
        len(rows["days"]) == len(population) * (days + 1),
        "HR_HISTORY_N_DAY_COUNT_DIFFERS",
    )
    before = {row["day_revision_id"]: row for row in original["days"]}
    after = {row["day_revision_id"]: row for row in rows["days"]}
    require(
        len(before) == len(population) * days
        and all(after.get(key) == value for key, value in before.items()),
        "HR_HISTORY_N_ORIGINAL_DAY_MUTATED",
    )
    additional = [row for key, row in after.items() if key not in before]
    require(
        {row["employee_ref"] for row in additional} == population
        and all(
            row["business_date"] == config["review_date"]
            and row["revision"] == 2
            and row["review_state"] == "UNRESOLVED"
            and row["unresolved_codes"]
            for row in additional
        )
        and all(
            row["tenant_id"] == config["tenant_id"]
            and row["company_id"] == config["company_id"]
            for row in rows["days"]
        ),
        "HR_HISTORY_N_REVIEW_ROWS_DIFFER",
    )
    require(
        [row["close_state"] for row in rows["closes"]] == ["CLOSED", "REOPENED"]
        and rows["closes"][:1] == original["closes"]
        and rows["capacities"] == original["capacities"],
        "HR_HISTORY_N_ORIGINAL_CLOSE_MUTATED",
    )
    require(
        len(rows["capacities"]) == len(population)
        and all(row["close_revision"] == 1 for row in rows["capacities"]),
        "HR_HISTORY_N_CAPACITY_DIFFERS",
    )
    return {
        "status": "PASS",
        "read_only_observation": True,
        "snapshot_hash": digest(rows),
        "rows": rows,
        "original_day_count": len(before),
        "review_day_count": len(additional),
    }


def validate_leadership(before, after, config):
    require = history.trust.require
    old = {row["assignment_history_id"]: row for row in before}
    new = {row["assignment_history_id"]: row for row in after}
    require(
        all(new.get(key) == value for key, value in old.items()),
        "HR_HISTORY_N_PAST_LEADERSHIP_MUTATED",
    )
    extra = [row for key, row in new.items() if key not in old]
    expected = {
        (person["assignment_id"], 2, "INACTIVE")
        for person in config["people"]
        if person["alias"] in {"manager", "group"}
    }
    expected.add((config["replacement_assignment_id"], 1, "ACTIVE"))
    require(
        len(extra) == len(expected)
        and {
            (
                row["position_assignment_id"],
                row["source_version"],
                row["assignment_status"],
            )
            for row in extra
        }
        == expected,
        "HR_HISTORY_N_LEADERSHIP_APPEND_DIFFERS",
    )
    return {
        "status": "PASS",
        "original_rows_immutable": True,
        "append_count": len(extra),
        "snapshot_hash": digest(after),
        "rows": after,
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
        proof = browser_phase(config, profile, environ, "provision", passwords["admin"])
        for person in config["people"]:
            actor = person["alias"]
            passwords[actor] = history.secrets.token_urlsafe(28)
            environ[f"NEX_HR_HISTORY_{actor.upper()}_PASSWORD"] = passwords[actor]
            history.administration._seed_existing_subject_credential(
                values["urls"]["nex-oa"],
                tenant_id=config["tenant_id"],
                subject_id=person["subject_id"],
                employee_id=person["subject_id"],
                password=passwords[actor],
                display_name=person["name"],
            )
        return {
            "status": "PASS",
            "public_provisioning": proof,
            "initial_credential_bootstrap_only": True,
        }

    def after_initial_close(*, values, config, passwords, profile, environ):
        state["original"] = observe_rows(values, config)
        proof = browser_phase(
            config, profile, environ, "prepare-review", passwords["hr"]
        )
        state["final"] = validate_observation(
            observe_rows(values, config), config, state["original"]
        )
        return {
            "status": "PASS",
            "public_commands": proof,
            "owner_observation": state["final"],
            "sql_business_mutation": False,
        }

    def after_setup(*, values, config, passwords, profile, environ):
        proof = browser_phase(config, profile, environ, "review", passwords["manager"])
        config["initial_views"] = proof["views"]
        state["leadership"] = leadership_rows(values, config)
        history.trust.require(
            validate_observation(
                observe_rows(values, config), config, state["original"]
            )
            == state["final"],
            "HR_HISTORY_N_READ_MUTATED_ROWS",
        )
        return {
            "status": "PASS",
            "public_review": proof,
            "owner_observation": state["final"],
        }

    def after_restart(*, values, config, passwords, profile, environ):
        history.trust.require(
            validate_observation(
                observe_rows(values, config), config, state["original"]
            )
            == state["final"],
            "HR_HISTORY_N_RESTART_MUTATED_ROWS",
        )
        proof = browser_phase(
            config, profile, environ, "restart-revoke", passwords["manager"]
        )
        history.trust.require(
            validate_observation(
                observe_rows(values, config), config, state["original"]
            )
            == state["final"],
            "HR_HISTORY_N_REPLAY_MUTATED_ROWS",
        )
        return {
            "status": "PASS",
            "public_recovery": proof,
            "owner_observation": state["final"],
            "leadership_observation": validate_leadership(
                state["leadership"], leadership_rows(values, config), config
            ),
            "restart_replay_no_duplicate": True,
        }

    arguments = {
        "execute": True,
        "profile_builder": build_profile,
        "before_history_snapshot_hook": before_snapshot,
        "after_initial_close_hook": after_initial_close,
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
        schema_version="mybee_w80_ca00za9n_installed_manager_review.v1",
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
    print("mybee_w80_ca00za9n_installed_manager_review=" + result["status"].lower())
    return int(result["status"] not in {"PASS", "SOURCE_ADMITTED"})


if __name__ == "__main__":
    raise SystemExit(main())
