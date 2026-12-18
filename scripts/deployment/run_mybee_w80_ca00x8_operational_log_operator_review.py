#!/usr/bin/env python3
from __future__ import annotations

import argparse
import http.client
import json
import os
import secrets
import ssl
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "services/_shared"),
    str(ROOT / "scripts/deployment"),
]

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w80_ca00m9_installed_administration as administration

EXECUTION_ENV = "NEX_MYBEE_W80_CA00X8_LIVE"
SCHEMA_VERSION = "mybee_w80_ca00x8_operational_log_review.v1"
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00x8-operational-log-review.json"
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00x8-operational-log-review"
PLAYWRIGHT_RUNNER = (
    ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00X8OperationalLogReview.mjs"
)
TRACE_ID = "8a" * 16
OWNER_HOSTS = {
    "nex-oa": "oa.nex-staging.test",
    "nex-ag": "ag.nex-staging.test",
    "nex-ae-api": "ae-api.nex-staging.test",
    "nex-cx": "cx.nex-staging.test",
    "nex-mo": "mo.nex-staging.test",
    "nex-wc": "wc.nex-staging.test",
    "nex-eos": "eos.nex-staging.test",
    "nex-wa": "wa.nex-staging.test",
}
NATURAL_TRAFFIC_ROUNDS = 5
OWNER_SERVICES = tuple(OWNER_HOSTS)


class OperationalLogReviewError(RuntimeError):
    pass


def run_operational_log_review(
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
    except Exception as exc:  # noqa: BLE001 - protected receipt records failure
        return {
            **source,
            "status": "FAIL",
            "executed": True,
            "issues": [str(exc)],
            "secret_included": False,
        }


def _source_admission(root: Path) -> dict[str, Any]:
    runner = root / PLAYWRIGHT_RUNNER.relative_to(ROOT)
    if not runner.is_file():
        raise OperationalLogReviewError("CA00X.8 Playwright runner is missing")
    package = json.loads(
        (root / "apps/nex-ae-web/package.json").read_text(encoding="utf-8")
    )
    if "smoke:mybee-w80-ca00x8-operational-log-review" not in package.get(
        "scripts", {}
    ):
        raise OperationalLogReviewError("CA00X.8 Playwright command is not registered")
    script = (
        root
        / "scripts/deployment/run_mybee_w80_ca00x8_operational_log_operator_review.py"
    ).read_text(encoding="utf-8")
    forbidden = (
        "build_" + "service_log_entry",
        "SqlAlchemy" + "ServiceLogStore",
    )
    if any(marker in script for marker in forbidden):
        raise OperationalLogReviewError("CA00X.8 must not insert service logs directly")
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00X.8",
        "source_admitted": True,
        "owner_service_count": len(OWNER_SERVICES),
        "natural_traffic_only": True,
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": False,
        "secret_included": False,
    }


def _execute(env: Mapping[str, str], *, root: Path) -> dict[str, Any]:
    tenant_id = f"X8{secrets.token_hex(3).upper()}"
    platform_tenant_id = "platform-home"
    platform_employee_id = "W80-X8-PLATFORM"
    tenant_admin_employee_id = "W80-X8-TENANT-ADMIN"
    platform_password = secrets.token_urlsafe(28)
    tenant_admin_password = secrets.token_urlsafe(28)
    query_canary = f"ca00x8-{secrets.token_hex(12)}"
    screenshot_dir = Path(
        env.get("NEX_MYBEE_W80_CA00X8_SCREENSHOT_DIR") or SCREENSHOT_DIR
    )
    screenshot_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    for existing in screenshot_dir.glob("*.png"):
        existing.unlink()

    runtime_env, isolation = administration._prepare_test_database_isolation(
        env,
        schema_prefix="w80_ca00x8",
        evidence_schema_version="mybee_w80_ca00x8_test_database_set.v1",
    )
    runtime_env.update(
        {
            "NEX_AE_WEB_TENANT_ID": platform_tenant_id,
            "NEX_CANONICAL_PLATFORM_SEMANTIC_CALIBRATION_POLICIES_JSON": "[]",
            "NEX_DIAGNOSTIC_EVIDENCE_MODE": "METADATA",
            "NEX_DIAGNOSTIC_EVIDENCE_SESSION_ID": (
                "mybee-w80-ca00x8-"
                + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                + "-"
                + secrets.token_hex(4)
            ),
            "NEX_DIAGNOSTIC_EVIDENCE_INCLUDE_RAW": "false",
            "NEX_DIAGNOSTIC_EVIDENCE_RETENTION_DAYS": "7",
        }
    )
    browser_env = {
        **runtime_env,
        "NEX_MYBEE_W80_CA00M9_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00M9_BROWSER_HOST_RESOLVER_RULES": env.get(
            "NEX_MYBEE_W80_CA00X8_BROWSER_HOST_RESOLVER_RULES",
            "MAP ae.nex-staging.test 127.0.0.1",
        ),
        "NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR": str(screenshot_dir / "bootstrap"),
        "NEX_MYBEE_W80_CA00M9_TENANT_ID": tenant_id,
        "NEX_MYBEE_W80_CA00M9_PLATFORM_EMPLOYEE_ID": platform_employee_id,
        "NEX_MYBEE_W80_CA00M9_PLATFORM_PASSWORD": platform_password,
        "NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_EMPLOYEE_ID": tenant_admin_employee_id,
        "NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_PASSWORD": tenant_admin_password,
        "NEX_MYBEE_W80_CA00M9_USER_EMPLOYEE_ID": "W80-X8-UNUSED",
        "NEX_MYBEE_W80_CA00M9_USER_PASSWORD": secrets.token_urlsafe(28),
        "NEX_MYBEE_W80_CA00X8_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00X8_BROWSER_HOST_RESOLVER_RULES": env.get(
            "NEX_MYBEE_W80_CA00X8_BROWSER_HOST_RESOLVER_RULES",
            "MAP ae.nex-staging.test 127.0.0.1",
        ),
        "NEX_MYBEE_W80_CA00X8_SCREENSHOT_DIR": str(screenshot_dir),
        "NEX_MYBEE_W80_CA00X8_TENANT_ID": tenant_id,
        "NEX_MYBEE_W80_CA00X8_PLATFORM_EMPLOYEE_ID": platform_employee_id,
        "NEX_MYBEE_W80_CA00X8_PLATFORM_PASSWORD": platform_password,
        "NEX_MYBEE_W80_CA00X8_TENANT_ADMIN_EMPLOYEE_ID": tenant_admin_employee_id,
        "NEX_MYBEE_W80_CA00X8_TENANT_ADMIN_PASSWORD": tenant_admin_password,
        "NEX_MYBEE_W80_CA00X8_TRACE_ID": TRACE_ID,
        "NEX_MYBEE_W80_CA00X8_QUERY_CANARY": query_canary,
        "NEX_MYBEE_W80_CA00X8_EXPECTED_TRACE_LOG_COUNT": str(
            len(OWNER_SERVICES) * 3 * NATURAL_TRAFFIC_ROUNDS
        ),
        "NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE": env.get(
            "NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE", "/usr/bin/google-chrome"
        ),
    }
    state: dict[str, Any] = {}

    def live_hook(**values: Any) -> Mapping[str, Any]:
        installed_runtime_env = values["runtime_env"]
        runtime_dir = values["runtime_dir"]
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
            raise OperationalLogReviewError("Tenant bootstrap browser invariant failed")
        administration._seed_existing_subject_credential(
            urls["nex-oa"],
            tenant_id=tenant_id,
            subject_id=tenant_admin_employee_id,
            employee_id=tenant_admin_employee_id,
            password=tenant_admin_password,
            display_name="CA00X8 Tenant Administrator",
        )

        traffic = _generate_natural_traffic(
            runtime_dir,
            trace_id=TRACE_ID,
            query_canary=query_canary,
        )
        platform = _run_playwright(browser_env, phase="platform-review")

        installed._compose(
            installed_runtime_env,
            root=root,
            arguments=("stop", "nex-mo"),
        )
        try:
            degraded = _run_playwright(browser_env, phase="platform-degraded")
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
        _wait_for_owner_ready(runtime_dir, "nex-mo")
        restored = _run_playwright(browser_env, phase="platform-restored")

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
        tenant = _run_playwright(browser_env, phase="tenant-safe")
        checks = _merge_checks(platform, degraded, restored, tenant)
        required = (
            "all_owner_ready",
            "period_search_all_owner",
            "trace_search_all_owner",
            "pagination_verified",
            "owner_samples_reviewed",
            "sensitive_values_hidden",
            "degraded_source_visible",
            "restored_source_available",
            "tenant_raw_log_denied",
            "tenant_safe_projection_ready",
        )
        if not all(checks.get(name) is True for name in required):
            raise OperationalLogReviewError("operator review browser checks failed")
        state.update(traffic=traffic, checks=checks)
        return {
            "status": "PASS",
            "actual_test_postgres": True,
            "actual_playwright": True,
            "natural_traffic": traffic,
            "platform": platform,
            "degraded": degraded,
            "restored": restored,
            "tenant": tenant,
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
        receipt = _run_playwright(browser_env, phase="post-restart")
        checks = _merge_checks(receipt)
        if not (
            checks.get("restart_projection_restored")
            and checks.get("trace_search_all_owner")
            and checks.get("sensitive_values_hidden")
        ):
            raise OperationalLogReviewError("post-restart operator review failed")
        return {
            "status": "PASS",
            "actual_playwright": True,
            "platform": receipt,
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
                additional_services=(
                    "nex-ag",
                    "nex-cx",
                    "nex-mo",
                    "nex-wa",
                    "nex-ae-web",
                ),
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
        raise OperationalLogReviewError(
            f"{execution_error}; zero_residue={cleanup['zero_residue']}"
        ) from execution_error
    if result is None or not cleanup["zero_residue"]:
        raise OperationalLogReviewError("CA00X.8 installed cleanup failed")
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
    installed._assert_redacted(
        result,
        {platform_password, tenant_admin_password, query_canary},
    )
    return result


def _generate_natural_traffic(
    runtime_dir: Path,
    *,
    trace_id: str,
    query_canary: str,
) -> dict[str, Any]:
    ca_file = runtime_dir / "tls/platform-ca.crt"
    calls: list[dict[str, Any]] = []
    for round_index in range(1, NATURAL_TRAFFIC_ROUNDS + 1):
        for service_index, (service_id, host) in enumerate(
            OWNER_HOSTS.items(), start=1
        ):
            for endpoint_index, endpoint in enumerate(
                ("/health", "/ready", "/version"), start=1
            ):
                span_number = round_index * 256 + service_index * 16 + endpoint_index
                span_id = f"{span_number:016x}"
                request_id = (
                    f"w80-ca00x8-{round_index:02d}-{service_index:02d}-"
                    f"{endpoint_index:02d}"
                )
                path = endpoint
                if endpoint == "/version":
                    path = (
                        f"{endpoint}?raw_prompt={query_canary}"
                        f"&api_key={query_canary}"
                    )
                try:
                    status, payload = installed._https_json(
                        host,
                        path,
                        ca_file=ca_file,
                        headers={
                            "traceparent": f"00-{trace_id}-{span_id}-01",
                            "X-Request-ID": request_id,
                        },
                    )
                except Exception as exc:  # noqa: BLE001 - preserve owner diagnostics
                    transport = _https_response_metadata(
                        host,
                        endpoint,
                        ca_file=ca_file,
                        headers={
                            "traceparent": f"00-{trace_id}-{span_id}-01",
                            "X-Request-ID": request_id + "-diagnostic",
                        },
                    )
                    raise OperationalLogReviewError(
                        f"natural traffic response invalid: {service_id}{endpoint}: "
                        f"{exc}; transport={json.dumps(transport, sort_keys=True)}"
                    ) from exc
                if status != 200:
                    raise OperationalLogReviewError(
                        f"natural traffic failed: {service_id}{endpoint}: {status}"
                    )
                if (
                    endpoint == "/health"
                    and payload.get("health_status") != "HEALTHY"
                ):
                    raise OperationalLogReviewError(f"{service_id} is not healthy")
                if (
                    endpoint == "/ready"
                    and payload.get("readiness_status") != "READY"
                ):
                    raise OperationalLogReviewError(f"{service_id} is not ready")
                calls.append(
                    {
                        "service_id": service_id,
                        "endpoint": endpoint,
                        "status_code": status,
                        "request_id": request_id,
                    }
                )
    return {
        "schema_version": "mybee_w80_ca00x8_natural_traffic.v1",
        "owner_count": len(OWNER_SERVICES),
        "call_count": len(calls),
        "trace_id": trace_id,
        "calls": calls,
        "database_log_insertion": False,
        "provider_contacted": False,
    }


def _https_response_metadata(
    server_hostname: str,
    path: str,
    *,
    ca_file: Path,
    headers: Mapping[str, str],
) -> dict[str, Any]:
    context = ssl.create_default_context(cafile=str(ca_file))
    connection = installed._ResolvedHttpsConnection(
        server_hostname,
        8443,
        connect_host="127.0.0.1",
        context=context,
        timeout=15,
    )
    response: http.client.HTTPResponse | None = None
    try:
        connection.request("GET", path, headers={"Accept": "application/json", **headers})
        response = connection.getresponse()
        body = response.read(2_097_153)
        return {
            "status_code": response.status,
            "content_type": str(response.getheader("Content-Type") or ""),
            "content_length": len(body),
        }
    except Exception as exc:  # noqa: BLE001 - metadata remains bounded
        return {
            "status_code": None,
            "content_type": None,
            "content_length": None,
            "transport_error": exc.__class__.__name__,
        }
    finally:
        connection.close()


def _wait_for_owner_ready(
    runtime_dir: Path,
    service_id: str,
    *,
    timeout_seconds: float = 90.0,
) -> None:
    host = OWNER_HOSTS[service_id]
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            status, payload = installed._https_json(
                host,
                "/ready",
                ca_file=runtime_dir / "tls/platform-ca.crt",
            )
            if status == 200 and payload.get("readiness_status") == "READY":
                return
        except OSError:
            pass
        time.sleep(0.5)
    raise OperationalLogReviewError(f"{service_id} did not recover readiness")


def _run_playwright(env: Mapping[str, str], *, phase: str) -> dict[str, Any]:
    completed = subprocess.run(
        ("node", str(PLAYWRIGHT_RUNNER)),
        cwd=ROOT / "apps/nex-ae-web",
        env={**env, "NEX_MYBEE_W80_CA00X8_PHASE": phase},
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        detail = (completed.stderr or completed.stdout)[-1000:]
        raise OperationalLogReviewError(
            f"{phase} Playwright output is invalid: {detail}"
        ) from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        raise OperationalLogReviewError(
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
        json.dumps(dict(result), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def summary_line(result: Mapping[str, Any]) -> str:
    return (
        "mybee_w80_ca00x8_operational_log_review="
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
    result = run_operational_log_review(execute=args.execute)
    _write_report(args.report, result)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True)
    )
    return 0 if result.get("status") in {"PASS", "SOURCE_ADMITTED"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
