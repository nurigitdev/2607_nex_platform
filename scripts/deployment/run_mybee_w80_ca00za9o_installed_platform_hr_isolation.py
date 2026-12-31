"""Administrative authority is not an employee-attendance grant."""

import argparse
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ("services/_shared", "scripts/deployment")]

import run_mybee_w80_ca00za9h4_installed_history as history
from nex_runtime import load_env_file
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref as digest
from run_mybee_w80_ca00za9m_installed_employee_self import DAY_KEYS
from run_mybee_w80_ca00za9n_installed_manager_review import observe_rows

EXECUTION_ENV = "NEX_MYBEE_W80_CA00ZA9O_INSTALLED"
REPORT = (
    ROOT / "reports/deployment/mybee-w80-ca00za9o-installed-platform-hr-isolation.json"
)
RUNNER = ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Za9oPlatformPrivacy.mjs"


def admit_image_reuse(image_report, ae_image_report):
    from build_canonical_platform_images import build_current_oci_definitions

    require = history.trust.require
    require(
        image_report is not None and ae_image_report is not None,
        "HR_HISTORY_O_IMAGE_IDENTITY_REQUIRED",
    )
    release = json.loads(Path(image_report).read_text())
    ae = json.loads(Path(ae_image_report).read_text())
    require(
        release["status"] == ae["status"] == "PASS"
        and release["source_revision"] == ae["source_base"]["source_revision"],
        "HR_HISTORY_O_IMAGE_SOURCE_DIFFERS",
    )
    source = release["source_revision"]
    contexts = sorted(
        {
            path
            for definition in build_current_oci_definitions()
            for path in (definition.containerfile, *definition.context_paths)
        }
    )
    guards = [
        "scripts/deployment/build_canonical_platform_images.py",
        "scripts/deployment/build_canonical_platform_ae_runtime_image.py",
    ]
    changes = subprocess.check_output(
        ["git", "diff", "--name-only", source, "--", *contexts, *guards],
        cwd=ROOT,
        text=True,
    ).splitlines()
    untracked = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard"], cwd=ROOT, text=True
    ).splitlines()
    untracked_inputs = [
        path
        for path in untracked
        if any(
            path == base or path.startswith(base + "/") for base in (*contexts, *guards)
        )
    ]
    require(not changes and not untracked_inputs, "HR_HISTORY_O_IMAGE_INPUT_DRIFT")
    return {
        "status": "PASS",
        "image_source_revision": source,
        "harness_base_revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "image_contexts": contexts,
        "builder_guards": guards,
        "image_input_drift": False,
        "new_image_build_claimed": False,
    }


def build_profile(project):
    return {
        **history.build_profile(project),
        "platform_tenant_id": "platform-home",
        "screen_sequence_start": 1,
        "reconcile_non_workdays": True,
        "screenshot_dir": str(ROOT / "reports/mybee" / ("w80-ca00za9o-" + project)),
    }


def browser_phase(config, profile, environ, phase, password):
    result = history.entry.browser_phase(
        environ, config, profile, phase, password, runner=RUNNER
    )
    config["screen_sequence_start"] += len(result.get("screenshots", []))
    return result


def validate_observation(rows, public, config):
    require = history.trust.require
    count = (
        date.fromisoformat(config["period_end"])
        - date.fromisoformat(config["period_start"])
    ).days + 1
    require(
        len(rows["days"]) == count
        and len(rows["closes"]) == len(rows["capacities"]) == 1,
        "HR_HISTORY_O_OWNER_COUNTS_DIFFER",
    )
    require(
        all(
            row["tenant_id"] == config["tenant_id"]
            and row["company_id"] == config["company_id"]
            and row["employee_ref"] == config["hr_user"]
            and row["revision"] == 1
            for row in rows["days"]
        )
        and len({row["business_date"] for row in rows["days"]}) == count,
        "HR_HISTORY_O_DAY_SCOPE_DIFFERS",
    )
    close, capacity = rows["closes"][0], rows["capacities"][0]
    require(
        close["close_id"] == config["expected_close_id"]
        and close["close_state"] == "CLOSED"
        and capacity["close_id"] == close["close_id"]
        and capacity["employee_ref"] == config["hr_user"]
        and capacity["close_revision"] == close["revision"] == 1,
        "HR_HISTORY_O_SNAPSHOT_LINEAGE_DIFFERS",
    )
    own = public["self"]
    expected = [
        {key: row[key] for key in DAY_KEYS}
        for row in sorted(
            rows["days"], key=lambda row: row["business_date"], reverse=True
        )
    ][:25]
    require(
        own["tenant_id"] == config["tenant_id"]
        and own["company_id"] == config["company_id"]
        and own["employee_ref"] == config["hr_user"]
        and own["items"] == expected
        and own["total_count"] == count
        and own["page"] == 1
        and own["page_size"] == 25,
        "HR_HISTORY_O_POSITIVE_READ_DIFFERS",
    )
    closes = public["closes"]
    require(
        closes["tenant_id"] == config["tenant_id"]
        and closes["company_id"] == config["company_id"]
        and closes["total_count"] == len(closes["items"]) == 1
        and closes["items"][0]["close_id"] == close["close_id"]
        and closes["items"][0]["semantic_hash"] == close["semantic_hash"],
        "HR_HISTORY_O_CLOSE_PROJECTION_DIFFERS",
    )
    return {
        "status": "PASS",
        "read_only_observation": True,
        "rows": rows,
        "snapshot_hash": digest(rows),
        "day_count": count,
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
    image_reuse = admit_image_reuse(image_report, ae_image_report)

    def after_setup(*, values, config, passwords, profile, environ):
        before = observe_rows(values, config)
        proof = browser_phase(config, profile, environ, "review", passwords["admin"])
        history.trust.require(
            before == observe_rows(values, config), "HR_HISTORY_O_PROBES_MUTATED_ROWS"
        )
        state.update(
            public=proof,
            observation=validate_observation(before, proof["hr_reads"], config),
        )
        return {
            "status": "PASS",
            "public_review": proof,
            "owner_observation": state["observation"],
        }

    def after_restart(*, values, config, passwords, profile, environ):
        history.trust.require(
            observe_rows(values, config) == state["observation"]["rows"],
            "HR_HISTORY_O_RESTART_MUTATED_ROWS",
        )
        proof = browser_phase(config, profile, environ, "restart", passwords["admin"])
        history.trust.require(
            proof["hr_reads"] == state["public"]["hr_reads"]
            and proof["authorities"] == state["public"]["authorities"],
            "HR_HISTORY_O_RESTART_PROJECTION_DIFFERS",
        )
        history.trust.require(
            validate_observation(
                observe_rows(values, config), proof["hr_reads"], config
            )
            == state["observation"],
            "HR_HISTORY_O_REPEAT_MUTATED_ROWS",
        )
        return {
            "status": "PASS",
            "public_recovery": proof,
            "owner_observation": state["observation"],
            "restart_replay_no_duplicate": True,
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
        schema_version="mybee_w80_ca00za9o_installed_platform_hr_isolation.v1",
        provider_contacted=False,
        payroll_acceptance="OPEN",
        parent_a9_installed_acceptance="NOT_GRANTED",
        stage_b_entry="BLOCK",
        image_reuse=image_reuse,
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
    print(
        "mybee_w80_ca00za9o_installed_platform_hr_isolation=" + result["status"].lower()
    )
    return int(result["status"] not in {"PASS", "SOURCE_ADMITTED"})


if __name__ == "__main__":
    raise SystemExit(main())
