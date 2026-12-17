#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "services/_shared"),
    str(ROOT / "scripts/deployment"),
]

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w80_ca00m9_installed_administration as administration
from nex_runtime import SqlAlchemyServiceLogStore, build_service_log_entry

EXECUTION_ENV = "NEX_MYBEE_W80_CA00X7_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00x7_protected_closure.v1"
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00x7-protected-closure.json"
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00x7-protected-closure"
PLAYWRIGHT_RUNNER = (
    ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00X7ProtectedClosure.mjs"
)
TRACE_ID = "7a" * 16
OWNER_SERVICES = (
    "nex-oa",
    "nex-ag",
    "nex-ae-api",
    "nex-cx",
    "nex-mo",
    "nex-wc",
    "nex-eos",
    "nex-wa",
)
PRE_RESTART_CHECKS = (
    "all_owner_trace_ready",
    "detail_and_timeline_ready",
    "slo_incident_ready",
    "partial_source_visible",
    "tenant_safe_projection_ready",
    "tenant_platform_route_denied",
    "cross_tenant_denied",
    "diagnostic_payload_hidden",
)


class ProtectedClosureError(RuntimeError):
    pass


def run_protected_closure(
    environ: Mapping[str, str] | None = None,
    *,
    execute: bool = False,
    root: Path = ROOT,
) -> dict[str, Any]:
    env = dict(os.environ if environ is None else environ)
    source = _source_admission(root)
    if not execute or env.get(EXECUTION_ENV) != "1":
        return {**source, "status": "SOURCE_ADMITTED", "executed": False}
    try:
        return {**source, **_execute(env, root=root), "executed": True}
    except Exception as exc:  # noqa: BLE001 - protected evidence records failure
        return {
            **source,
            "status": "FAIL",
            "executed": True,
            "issues": [str(exc)],
            "secret_included": False,
        }


def _source_admission(root: Path) -> dict[str, Any]:
    if not PLAYWRIGHT_RUNNER.is_file():
        raise ProtectedClosureError("CA00X.7 Playwright runner is missing")
    package = json.loads(
        (root / "apps/nex-ae-web/package.json").read_text(encoding="utf-8")
    )
    if "smoke:mybee-w80-ca00x7-protected-closure" not in package.get(
        "scripts", {}
    ):
        raise ProtectedClosureError("CA00X.7 Playwright command is not registered")
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00X.7",
        "source_admitted": True,
        "owner_service_count": len(OWNER_SERVICES),
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": False,
        "secret_included": False,
    }


def _execute(env: Mapping[str, str], *, root: Path) -> dict[str, Any]:
    tenant_id = f"X7{secrets.token_hex(3).upper()}"
    platform_tenant_id = "platform-home"
    platform_employee_id = "W80-X7-PLATFORM"
    tenant_admin_employee_id = "W80-X7-TENANT-ADMIN"
    platform_password = secrets.token_urlsafe(28)
    tenant_admin_password = secrets.token_urlsafe(28)
    screenshot_dir = Path(
        env.get("NEX_MYBEE_W80_CA00X7_SCREENSHOT_DIR") or SCREENSHOT_DIR
    )
    screenshot_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    for existing in screenshot_dir.glob("*.png"):
        existing.unlink()

    runtime_env, isolation = administration._prepare_test_database_isolation(
        env,
        schema_prefix="w80_ca00x7",
        evidence_schema_version="mybee_w80_ca00x7_test_database_set.v1",
    )
    runtime_env.update(
        {
            "NEX_AE_WEB_TENANT_ID": platform_tenant_id,
            "NEX_CANONICAL_PLATFORM_SEMANTIC_CALIBRATION_POLICIES_JSON": "[]",
            "NEX_DIAGNOSTIC_EVIDENCE_MODE": "METADATA",
            "NEX_DIAGNOSTIC_EVIDENCE_SESSION_ID": (
                "mybee-w80-ca00x7-"
                + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                + "-"
                + secrets.token_hex(4)
            ),
            "NEX_DIAGNOSTIC_EVIDENCE_INCLUDE_RAW": "false",
            "NEX_DIAGNOSTIC_EVIDENCE_RETENTION_DAYS": "7",
        }
    )
    bootstrap_screenshot_dir = screenshot_dir / "bootstrap"
    browser_env = {
        **runtime_env,
        "NEX_MYBEE_W80_CA00M9_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00M9_BROWSER_HOST_RESOLVER_RULES": env.get(
            "NEX_MYBEE_W80_CA00X7_BROWSER_HOST_RESOLVER_RULES",
            "MAP ae.nex-staging.test 127.0.0.1",
        ),
        "NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR": str(bootstrap_screenshot_dir),
        "NEX_MYBEE_W80_CA00M9_TENANT_ID": tenant_id,
        "NEX_MYBEE_W80_CA00M9_PLATFORM_EMPLOYEE_ID": platform_employee_id,
        "NEX_MYBEE_W80_CA00M9_PLATFORM_PASSWORD": platform_password,
        "NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_EMPLOYEE_ID": tenant_admin_employee_id,
        "NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_PASSWORD": tenant_admin_password,
        "NEX_MYBEE_W80_CA00M9_USER_EMPLOYEE_ID": "W80-X7-UNUSED",
        "NEX_MYBEE_W80_CA00M9_USER_PASSWORD": secrets.token_urlsafe(28),
        "NEX_MYBEE_W80_CA00X7_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00X7_BROWSER_HOST_RESOLVER_RULES": env.get(
            "NEX_MYBEE_W80_CA00X7_BROWSER_HOST_RESOLVER_RULES",
            "MAP ae.nex-staging.test 127.0.0.1",
        ),
        "NEX_MYBEE_W80_CA00X7_SCREENSHOT_DIR": str(screenshot_dir),
        "NEX_MYBEE_W80_CA00X7_TENANT_ID": tenant_id,
        "NEX_MYBEE_W80_CA00X7_PLATFORM_EMPLOYEE_ID": platform_employee_id,
        "NEX_MYBEE_W80_CA00X7_PLATFORM_PASSWORD": platform_password,
        "NEX_MYBEE_W80_CA00X7_TENANT_ADMIN_EMPLOYEE_ID": (
            tenant_admin_employee_id
        ),
        "NEX_MYBEE_W80_CA00X7_TENANT_ADMIN_PASSWORD": tenant_admin_password,
        "NEX_MYBEE_W80_CA00X7_TRACE_ID": TRACE_ID,
        "NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE": env.get(
            "NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE", "/usr/bin/google-chrome"
        ),
    }
    state: dict[str, Any] = {}

    def live_hook(**values: Any) -> Mapping[str, Any]:
        installed_runtime_env = values["runtime_env"]
        urls = dict(values["urls"])
        administration._seed_platform_administrator(
            urls["nex-oa"],
            tenant_id=platform_tenant_id,
            subject_id=platform_employee_id,
            employee_id=platform_employee_id,
            password=platform_password,
        )
        bootstrap = _run_playwright(browser_env, phase="bootstrap")
        if bootstrap.get("result", {}).get("tenant_created") is not True:
            raise ProtectedClosureError("Tenant bootstrap browser invariant failed")
        administration._seed_existing_subject_credential(
            urls["nex-oa"],
            tenant_id=tenant_id,
            subject_id=tenant_admin_employee_id,
            employee_id=tenant_admin_employee_id,
            password=tenant_admin_password,
            display_name="CA00X Tenant Administrator",
        )
        database = _append_owner_logs(urls, tenant_id=tenant_id)
        platform = _run_playwright(browser_env, phase="platform")

        installed._compose(
            installed_runtime_env,
            root=root,
            arguments=("stop", "nex-mo"),
        )
        try:
            partial = _run_playwright(browser_env, phase="platform-partial")
        finally:
            installed._compose(
                installed_runtime_env,
                root=root,
                arguments=(
                    "up",
                    "-d",
                    "--wait",
                    "--wait-timeout",
                    "120",
                    "nex-mo",
                ),
            )

        installed_runtime_env["NEX_AE_WEB_TENANT_ID"] = tenant_id
        browser_env["NEX_AE_WEB_TENANT_ID"] = tenant_id
        installed._compose(
            installed_runtime_env,
            root=root,
            arguments=(
                "up",
                "-d",
                "--force-recreate",
                "--wait",
                "--wait-timeout",
                "120",
                "nex-ae-web",
            ),
        )
        tenant = _run_playwright(browser_env, phase="tenant")
        checks = _merge_checks(platform, partial, tenant)
        if not all(checks.get(name) is True for name in PRE_RESTART_CHECKS):
            raise ProtectedClosureError("pre-restart protected browser checks failed")
        state.update(database=database, checks=checks)
        return {
            "status": "PASS",
            "actual_test_postgres": True,
            "actual_playwright": True,
            "platform": platform,
            "partial": partial,
            "tenant": tenant,
            "database": database,
            "checks": checks,
            "provider_contacted": False,
            "secret_included": False,
        }

    def post_restart_hook(**values: Any) -> Mapping[str, Any]:
        installed_runtime_env = values["runtime_env"]
        installed_runtime_env["NEX_AE_WEB_TENANT_ID"] = platform_tenant_id
        browser_env["NEX_AE_WEB_TENANT_ID"] = platform_tenant_id
        installed._compose(
            installed_runtime_env,
            root=root,
            arguments=(
                "up",
                "-d",
                "--force-recreate",
                "--wait",
                "--wait-timeout",
                "120",
                "nex-ae-web",
            ),
        )
        platform = _run_playwright(browser_env, phase="post-restart-platform")
        installed_runtime_env["NEX_AE_WEB_TENANT_ID"] = tenant_id
        browser_env["NEX_AE_WEB_TENANT_ID"] = tenant_id
        installed._compose(
            installed_runtime_env,
            root=root,
            arguments=(
                "up",
                "-d",
                "--force-recreate",
                "--wait",
                "--wait-timeout",
                "120",
                "nex-ae-web",
            ),
        )
        tenant = _run_playwright(browser_env, phase="post-restart-tenant")
        checks = _merge_checks(platform, tenant)
        if not (
            checks.get("restart_projection_restored")
            and checks.get("diagnostic_payload_hidden")
            and checks.get("tenant_safe_projection_ready")
        ):
            raise ProtectedClosureError("post-restart protected browser checks failed")
        return {
            "status": "PASS",
            "actual_playwright": True,
            "platform": platform,
            "tenant": tenant,
            "checks": checks,
            "secret_included": False,
        }

    execution_error: Exception | None = None
    result: dict[str, Any] | None = None
    try:
        result = dict(
            installed.execute_canonical_platform_acceptance(
                runtime_env,
                root=root,
                image_report_path=installed.DEFAULT_IMAGE_REPORT,
                ae_image_report_path=installed.DEFAULT_AE_IMAGE_REPORT,
                additional_services=("nex-ag", "nex-cx", "nex-mo", "nex-ae-web"),
                live_hook=live_hook,
                restart_services=(
                    *OWNER_SERVICES,
                    "nex-ae-web",
                    *installed.CURRENT_DOMAIN_PROCESSES,
                ),
                post_restart_hook=post_restart_hook,
                database_targets=isolation["targets"],
                database_profile="test",
            )
        )
    except Exception as exc:  # noqa: BLE001 - cleanup must always run
        execution_error = exc
    finally:
        cleanup = administration._drop_isolated_schemas(isolation["handles"])
    if execution_error is not None:
        raise ProtectedClosureError(
            f"{execution_error}; zero_residue={cleanup['zero_residue']}"
        ) from execution_error
    if result is None or not cleanup["zero_residue"]:
        raise ProtectedClosureError("CA00X.7 installed cleanup failed")
    result.update(
        actual_test_postgres=True,
        actual_playwright=True,
        database_isolation={**isolation["evidence"], "cleanup": cleanup},
        zero_residue=True,
        screenshot_directory=str(screenshot_dir.relative_to(root)),
        screenshot_count=len(tuple(screenshot_dir.glob("*.png"))),
        provider_contacted=False,
        secret_included=False,
    )
    installed._assert_redacted(result, {platform_password, tenant_admin_password})
    return result


def _append_owner_logs(
    urls: Mapping[str, str], *, tenant_id: str
) -> dict[str, Any]:
    now = datetime.now(UTC).replace(microsecond=0)
    appended: list[str] = []
    for index, service_id in enumerate(OWNER_SERVICES):
        engine = create_engine(urls[service_id], poolclass=NullPool)
        try:
            store = SqlAlchemyServiceLogStore(
                sessionmaker(engine, expire_on_commit=False)
            )
            log_id = f"w80-ca00x7-installed-{service_id}"
            entry = build_service_log_entry(
                service_id=service_id,
                severity="ERROR" if index % 2 == 0 else "WARNING",
                logger_name=f"{service_id}.protected",
                message="Protected owner operation failed safely.",
                trace_id=TRACE_ID,
                request_id=f"w80-ca00x7-{index}",
                subject_ref={"type": "runtime.job", "id": f"job-{index}"},
                attributes={
                    "event_code": "CA00X.PROTECTED.ACCEPTANCE",
                    "outcome": "FAILED",
                    "tenant_ref": {"type": "oa.tenant", "id": tenant_id},
                    "operation_id": "PLATFORM.OPERATIONS.PROTECTED_ACCEPTANCE",
                    "provider_endpoint": "http://private-provider.invalid:9111",
                    "nested": {"raw_prompt": "must-not-leak"},
                },
                observed_at=(now - timedelta(seconds=index)).isoformat().replace(
                    "+00:00", "Z"
                ),
                log_id=log_id,
            )
            if store.append(entry) != store.append(entry):
                raise ProtectedClosureError(f"{service_id} log replay drifted")
            appended.append(log_id)
        finally:
            engine.dispose()
    return {
        "schema_version": "mybee_w80_ca00x7_owner_log_evidence.v1",
        "owner_count": len(appended),
        "log_ids": appended,
        "replay_stable": True,
    }


def _run_playwright(env: Mapping[str, str], *, phase: str) -> dict[str, Any]:
    completed = subprocess.run(
        ("node", str(PLAYWRIGHT_RUNNER)),
        cwd=ROOT / "apps/nex-ae-web",
        env={**env, "NEX_MYBEE_W80_CA00X7_PHASE": phase},
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise ProtectedClosureError(f"{phase} Playwright output is invalid") from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        raise ProtectedClosureError(
            f"{phase} Playwright failed: {result.get('failure_code', 'unknown')}"
        )
    return result


def _merge_checks(*receipts: Mapping[str, Any]) -> dict[str, bool]:
    merged: dict[str, bool] = {}
    for receipt in receipts:
        for key, value in dict(receipt.get("result") or {}).items():
            if isinstance(value, bool):
                merged[key] = merged.get(key, False) or value
    return merged


def _write_report(path: Path, result: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(dict(result), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def summary_line(result: Mapping[str, Any]) -> str:
    return (
        "mybee_w80_ca00x7_protected_closure="
        f"{str(result.get('status', 'FAIL')).lower()} "
        f"postgres={str(bool(result.get('actual_test_postgres'))).lower()} "
        f"compose={str(bool(result.get('actual_compose'))).lower()} "
        f"playwright={str(bool(result.get('actual_playwright'))).lower()} "
        f"screens={result.get('screenshot_count', 0)} "
        f"zero_residue={str(bool(result.get('zero_residue'))).lower()}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    result = run_protected_closure(execute=args.execute)
    _write_report(args.report, result)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True)
    )
    return 0 if result.get("status") in {"PASS", "SOURCE_ADMITTED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
