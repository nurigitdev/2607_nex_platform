#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
for relative in (
    "services/_shared",
    "services/nex-eos",
    "scripts/deployment",
):
    sys.path.insert(0, str(ROOT / relative))

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w80_ca00m9_installed_administration as administration
from mybee_product_live_journey import (
    CA00U_PROFILE_SCHEMA_VERSION,
    CHECKPOINT_ROOT_ENV,
    ProductLiveJourneyCheckpointStore,
    admit_live_profile,
)
from nex_eos.tenant_business_foundation_profile import (
    load_tenant_business_foundation_profile,
)
from nex_runtime.current_platform_installation import CURRENT_JOURNEY_WORKERS

EXECUTION_ENV = "NEX_MYBEE_W80_CA00Q1_LIVE"
RUN_ID_ENV = "NEX_MYBEE_LIVE_RUN_ID"
SCHEMA_VERSION = "mybee_w80_ca00q1_product_provisioning.v1"
PROFILE_SCHEMA = (
    ROOT / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json"
)
PLAYWRIGHT_RUNNER = (
    ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q1ProductProvisioning.mjs"
)
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00q1-product-provisioning.json"
DEFAULT_BROWSER_REPORT = (
    ROOT / "reports/deployment/mybee-w80-ca00q1-browser-evidence.json"
)
SCREENSHOT_DIR = ROOT / "reports/mybee/w80-ca00q1-product-provisioning"


class ProductProvisioningJourneyError(RuntimeError):
    pass


def run_product_provisioning(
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
    except Exception as exc:  # noqa: BLE001 - protected runner records failure
        return {
            **source,
            "status": "FAIL",
            "executed": True,
            "issues": [str(exc)],
            "secret_included": False,
            "contact_values_included": False,
        }


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        root / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q1ProductProvisioning.mjs",
        root / "scripts/deployment/mybee_product_live_journey.py",
        root / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise ProductProvisioningJourneyError(
            "CA00Q.1 source artifacts are missing: " + ",".join(missing)
        )
    package = json.loads(
        (root / "apps/nex-ae-web/package.json").read_text(encoding="utf-8")
    )
    command = "smoke:mybee-w80-ca00q1-product-provisioning"
    if command not in package.get("scripts", {}):
        raise ProductProvisioningJourneyError(
            "CA00Q.1 Playwright command is not registered"
        )
    source = required[0].read_text(encoding="utf-8")
    markers = (
        '"platform"',
        '"provision"',
        '"verify"',
        '"post-restart"',
        "business-foundations",
        "employee-directory",
        "credential_bootstrap_ref",
        "authority_profiles",
    )
    absent = [marker for marker in markers if marker not in source]
    if absent:
        raise ProductProvisioningJourneyError(
            "CA00Q.1 Playwright contract markers are missing: " + ",".join(absent)
        )
    product_residue = _product_scenario_residue(root)
    if product_residue:
        raise ProductProvisioningJourneyError(
            "CA00Q.1 scenario identity leaked into product runtime"
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.1",
        "source_admitted": True,
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": False,
        "direct_business_database_writes_admissible": False,
        "profile_driven": True,
        "profile_schema_version": CA00U_PROFILE_SCHEMA_VERSION,
        "reconciled_by": "W80-CA00U.3",
        "platform_admin_bootstrap_boundary": "PROTECTED_OA_API",
        "restart_replay_required": True,
        "product_scenario_residue": product_residue,
        "secret_included": False,
        "contact_values_included": False,
    }


def _product_scenario_residue(root: Path) -> list[str]:
    markers = ("TEST_MYBEE_", "W80-CA00Q", "w80-ca00q")
    roots = (
        root / "services/nex-ae-api",
        root / "services/nex-eos",
        root / "services/nex-oa",
        root / "services/nex-wc",
        root / "services/nex-wa",
        root / "domains/mybee/mybee_ax",
    )
    return sorted(
        str(path.relative_to(root))
        for product_root in roots
        for path in product_root.rglob("*.py")
        if any(marker in path.read_text(encoding="utf-8") for marker in markers)
    )


def _execute(env: Mapping[str, str], *, root: Path) -> dict[str, Any]:
    admitted = admit_live_profile(
        env,
        schema_path=root
        / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json",
        expected_tenant_id="VO00",
        required_schema_version=CA00U_PROFILE_SCHEMA_VERSION,
    )
    checkpoint_root = str(env.get(CHECKPOINT_ROOT_ENV) or "").strip()
    run_id = str(env.get(RUN_ID_ENV) or "").strip()
    if not checkpoint_root or not run_id:
        raise ProductProvisioningJourneyError(
            "protected checkpoint root and live run identity are required"
        )
    store = ProductLiveJourneyCheckpointStore(
        Path(checkpoint_root),
        run_id=run_id,
        scenario_manifest_hash=admitted.profile_hash,
    )
    tenant_id = str(admitted.profile["tenant"]["tenant_id"])
    tenant_admin = _actor(admitted.profile, "tenant_admin")
    foundation_profile = load_tenant_business_foundation_profile(root)
    session_id = (
        "mybee-w80-ca00q1-"
        + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        + "-"
        + secrets.token_hex(4)
    )
    runtime_env = {
        **env,
        "NEX_AE_WEB_TENANT_ID": "platform-home",
        "NEX_DIAGNOSTIC_EVIDENCE_MODE": "LIVE_JOURNEY",
        "NEX_DIAGNOSTIC_EVIDENCE_SESSION_ID": session_id,
        "NEX_DIAGNOSTIC_EVIDENCE_INCLUDE_RAW": "true",
    }
    runtime_env, isolation = administration._prepare_test_database_isolation(
        runtime_env,
        schema_prefix="w80_ca00q1",
        evidence_schema_version="mybee_w80_ca00q1_test_database_set.v1",
    )
    screenshot_dir = Path(
        env.get("NEX_MYBEE_W80_CA00Q1_SCREENSHOT_DIR") or SCREENSHOT_DIR
    )
    screenshot_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    for existing in screenshot_dir.glob("*"):
        if existing.is_file():
            existing.unlink()
    browser_env = {
        **runtime_env,
        "NEX_MYBEE_W80_CA00Q1_WEB_URL": "https://ae.nex-staging.test:8443",
        "NEX_MYBEE_W80_CA00Q1_SCREENSHOT_DIR": str(screenshot_dir),
        "NEX_MYBEE_W80_CA00Q1_TENANT_ID": tenant_id,
        "NEX_MYBEE_W80_CA00Q1_EFFECTIVE_DATE": datetime.now(UTC).date().isoformat(),
        "NEX_MYBEE_W80_CA00Q1_PLATFORM_EMPLOYEE_ID": "CA00Q1-PLATFORM",
        "NEX_MYBEE_W80_CA00Q1_FOUNDATION_PROFILE_ID": foundation_profile.profile_id,
        "NEX_MYBEE_W80_CA00Q1_FOUNDATION_PROFILE_DIGEST": (
            foundation_profile.profile_digest
        ),
        "NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE": env.get(
            "NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE", "/usr/bin/google-chrome"
        ),
    }
    stage_semantics = {
        "operation": "tenant-product-provisioning",
        "profile_hash": admitted.profile_hash,
        "foundation_profile_digest": foundation_profile.profile_digest,
    }
    state: dict[str, Any] = {}

    def live_hook(**values: Any) -> Mapping[str, Any]:
        urls = dict(values["urls"])
        installed_runtime_env = values["runtime_env"]
        runtime_dir = Path(values["runtime_dir"])
        materials = values["materials"]
        started = store.begin_stage(
            "TEST_MYBEE_001",
            stage_semantics=stage_semantics,
            tenant_id=tenant_id,
            actor_aliases=tuple(
                str(actor["alias"]) for actor in admitted.profile["actors"]
            ),
        )
        token = _issue_service_token(
            runtime_dir=runtime_dir, materials=materials, audience="nex-oa"
        )
        platform_bootstrap = _bootstrap_platform_administrator(
            runtime_dir=runtime_dir,
            token=token,
            tenant_id="platform-home",
            subject_id="CA00Q1-PLATFORM",
            employee_id="CA00Q1-PLATFORM",
            display_name="Installed Platform Administrator",
            password=admitted.initial_password,
            command_id=f"ca00u3:{admitted.profile['profile_id']}:platform-admin",
        )
        platform = _run_browser(browser_env, phase="platform")
        _require_pass(platform, "platform")
        admin_activation = _activate_credential(
            runtime_dir=runtime_dir,
            token=token,
            tenant_id=tenant_id,
            actor_subject_id=str(tenant_admin["employee_id"]),
            subject_id=str(tenant_admin["employee_id"]),
            employee_id=str(tenant_admin["employee_id"]),
            profile_id=str(admitted.profile["profile_id"]),
            actor_alias="tenant_admin",
            password=admitted.initial_password,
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
        provision = _run_browser(browser_env, phase="provision")
        _require_pass(provision, "provision")
        activations = [admin_activation]
        for actor in admitted.profile["actors"]:
            if actor["alias"] == "tenant_admin":
                continue
            activations.append(
                _activate_credential(
                    runtime_dir=runtime_dir,
                    token=token,
                    tenant_id=tenant_id,
                    actor_subject_id=str(tenant_admin["employee_id"]),
                    subject_id=str(actor["employee_id"]),
                    employee_id=str(actor["employee_id"]),
                    profile_id=str(admitted.profile["profile_id"]),
                    actor_alias=str(actor["alias"]),
                    password=admitted.initial_password,
                )
            )
        verify = _run_browser(browser_env, phase="verify")
        _require_pass(verify, "verify")
        database = _database_evidence(
            urls,
            tenant_id=tenant_id,
            expected_actor_count=len(admitted.profile["actors"]),
            expected_org_count=len(admitted.profile["organizations"]),
        )
        if not all(database["checks"].values()):
            raise ProductProvisioningJourneyError(
                "CA00Q.1 database invariants failed: "
                + ",".join(
                    key for key, passed in database["checks"].items() if not passed
                )
            )
        completed = store.complete_stage(
            "TEST_MYBEE_001",
            stage_semantic_hash=str(started["stage_semantic_hash"]),
            terminal_status="PASSED",
            authoritative_resource_refs={
                "tenant": f"oa.tenant:{tenant_id}",
                "foundation": f"eos.foundation:{provision['foundation_id']}",
            },
            resource_versions={
                "tenant": 1,
                "organization_count": int(provision["organization_count"]),
                "employee_profile_count": int(provision["employee_profile_count"]),
            },
            authority_receipt_refs={
                "platform_admin_bootstrap": str(
                    platform_bootstrap["bootstrap_receipt_hash"]
                ),
                "tenant_admin_bootstrap": str(admin_activation["bootstrap_ref_hash"])
            },
            result_hashes={
                "profile": admitted.profile_hash,
                "foundation_profile": foundation_profile.profile_digest,
                "database": str(database["evidence_hash"]),
            },
            evidence_manifest_ref=(
                "reports/deployment/mybee-w80-ca00q1-browser-evidence.json"
            ),
        )
        state.update(database=database, completed=completed)
        browser_receipt = {
            "schema_version": "mybee_w80_ca00q1_browser_evidence.v1",
            "platform": platform,
            "provision": _redacted_provision_receipt(provision),
            "verify": verify,
            "activation_count": len(activations),
            "platform_bootstrap": platform_bootstrap,
            "secret_included": False,
            "contact_values_included": False,
        }
        installed._write_report(DEFAULT_BROWSER_REPORT, browser_receipt)
        return {
            "status": "PASS",
            "checkpoint": completed,
            "browser": browser_receipt,
            "database": database,
            "actual_postgres": True,
            "actual_playwright": True,
            "remote_provider_contacted": False,
            "secret_included": False,
            "contact_values_included": False,
        }

    def post_restart_hook(**values: Any) -> Mapping[str, Any]:
        recovered = _run_browser(browser_env, phase="post-restart")
        _require_pass(recovered, "post-restart")
        urls = dict(values["urls"])
        database = _database_evidence(
            urls,
            tenant_id=tenant_id,
            expected_actor_count=len(admitted.profile["actors"]),
            expected_org_count=len(admitted.profile["organizations"]),
        )
        replay = store.begin_stage(
            "TEST_MYBEE_001",
            stage_semantics=stage_semantics,
            tenant_id=tenant_id,
            actor_aliases=tuple(
                str(actor["alias"]) for actor in admitted.profile["actors"]
            ),
        )
        checks = _post_restart_checks(
            initial=state["database"],
            recovered=database,
            authenticated_actor_count=int(recovered["authenticated_actor_count"]),
            expected_actor_count=len(admitted.profile["actors"]),
            checkpoint_replay=replay.get("replay"),
        )
        if not all(checks.values()):
            raise ProductProvisioningJourneyError(
                "CA00Q.1 post-restart invariants failed: "
                + ",".join(key for key, passed in checks.items() if not passed)
            )
        return {
            "status": "PASS",
            "checks": checks,
            "browser": recovered,
            "database": database,
            "secret_included": False,
            "contact_values_included": False,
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
                additional_services=("nex-ae-web",),
                live_hook=live_hook,
                restart_services=(
                    "nex-oa",
                    "nex-ae-api",
                    "nex-eos",
                    "nex-ae-web",
                    *installed.CURRENT_DOMAIN_PROCESSES,
                ),
                post_restart_hook=post_restart_hook,
                worker_inventory=CURRENT_JOURNEY_WORKERS,
                database_targets=isolation["targets"],
                database_profile="test",
            )
        )
    except Exception as exc:  # noqa: BLE001 - cleanup must always run
        execution_error = exc
    cleanup = administration._drop_isolated_schemas(isolation["handles"])
    if execution_error is not None:
        raise ProductProvisioningJourneyError(
            f"{execution_error}; zero_residue={cleanup['zero_residue']}"
        ) from execution_error
    if result is None or not cleanup["zero_residue"]:
        raise ProductProvisioningJourneyError(
            "CA00Q.1 installed cleanup did not converge"
        )
    result.update(
        status="PASS",
        actual_test_postgres=True,
        actual_playwright=True,
        actual_remote_provider=False,
        database_isolation={**isolation["evidence"], "cleanup": cleanup},
        zero_residue=True,
        screenshot_directory=str(screenshot_dir.relative_to(root)),
        screenshot_count=len(tuple(screenshot_dir.glob("*.png"))),
        secret_included=False,
        contact_values_included=False,
    )
    installed._assert_redacted(result, {admitted.initial_password})
    installed._write_report(DEFAULT_REPORT, result)
    return result


def _actor(profile: Mapping[str, Any], alias: str) -> Mapping[str, Any]:
    for actor in profile["actors"]:
        if actor["alias"] == alias:
            return actor
    raise ProductProvisioningJourneyError(f"profile actor is missing: {alias}")


def _issue_service_token(
    *, runtime_dir: Path, materials: Mapping[str, Any], audience: str
) -> str:
    material = materials["nex-ae-api"]
    status, payload = installed._https_json(
        "oa.nex-staging.test",
        "/api/v1/auth/service-token",
        ca_file=runtime_dir / "tls/platform-ca.crt",
        method="POST",
        body={
            "grant_type": "client_credentials",
            "credential_id": material.credential_id,
            "client_secret": material.client_secret,
            "audience": audience,
            "scope": (
                "service:call identity:bootstrap:write tenant:identity:admin"
            ),
        },
    )
    token = payload.get("access_token")
    if status != 200 or not isinstance(token, str) or not token:
        raise ProductProvisioningJourneyError(
            f"signed service token exchange failed for {audience}"
        )
    return token


def _bootstrap_platform_administrator(
    *,
    runtime_dir: Path,
    token: str,
    tenant_id: str,
    subject_id: str,
    employee_id: str,
    display_name: str,
    password: str,
    command_id: str,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    requests = (
        (
            "/internal/v1/auth/local-credentials/ensure",
            {
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "employee_id": employee_id,
                "subject_display_name": display_name,
                "password": password,
                "credential_status": "ACTIVE",
            },
            "credential",
        ),
        (
            "/internal/v1/identity/memberships/ensure",
            {
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "membership_status": "ACTIVE",
            },
            "membership",
        ),
        (
            "/internal/v1/admin/platform-grants/bootstrap",
            {
                "command_id": command_id,
                "subject_tenant_id": tenant_id,
                "subject_id": subject_id,
            },
            "platform_grant",
        ),
    )
    receipt_hashes: dict[str, str] = {}
    for path, body, receipt_name in requests:
        first_status, first = installed._https_json(
            "oa.nex-staging.test",
            path,
            ca_file=runtime_dir / "tls/platform-ca.crt",
            method="POST",
            headers=headers,
            body=body,
        )
        replay_status, replay = installed._https_json(
            "oa.nex-staging.test",
            path,
            ca_file=runtime_dir / "tls/platform-ca.crt",
            method="POST",
            headers=headers,
            body=body,
        )
        first_projection = _stable_oa_response_projection(first)
        replay_projection = _stable_oa_response_projection(replay)
        if (
            first_status != 200
            or replay_status != 200
            or first_projection != replay_projection
        ):
            diagnostic = _oa_bootstrap_drift_diagnostic(
                first_status=first_status,
                replay_status=replay_status,
                first=first_projection,
                replay=replay_projection,
            )
            raise ProductProvisioningJourneyError(
                f"installed Platform Admin {receipt_name} bootstrap drifted: "
                f"{json.dumps(diagnostic, sort_keys=True)}"
            )
        receipt_hashes[receipt_name] = _json_hash(first_projection)
    return {
        "schema_version": "mybee_installed_platform_admin_bootstrap.v1",
        "tenant_id": tenant_id,
        "subject_id": subject_id,
        "credential_receipt_hash": receipt_hashes["credential"],
        "membership_receipt_hash": receipt_hashes["membership"],
        "bootstrap_receipt_hash": receipt_hashes["platform_grant"],
        "replay_verified": True,
        "secret_included": False,
    }


def _stable_oa_response_projection(value: Mapping[str, Any]) -> dict[str, Any]:
    def stable(item: Any) -> Any:
        if isinstance(item, Mapping):
            return {
                str(key): stable(child)
                for key, child in sorted(item.items(), key=lambda pair: str(pair[0]))
                if str(key) not in {"request_id", "trace_id"}
            }
        if isinstance(item, Sequence) and not isinstance(
            item, (str, bytes, bytearray)
        ):
            return [stable(child) for child in item]
        return item

    projection = stable(value)
    if not isinstance(projection, dict):
        raise ProductProvisioningJourneyError("OA bootstrap response must be an object")
    return projection


def _oa_bootstrap_drift_diagnostic(
    *,
    first_status: int,
    replay_status: int,
    first: Mapping[str, Any],
    replay: Mapping[str, Any],
) -> dict[str, Any]:
    def changed_paths(left: Any, right: Any, *, prefix: str = "$") -> list[str]:
        if isinstance(left, Mapping) and isinstance(right, Mapping):
            paths: list[str] = []
            for key in sorted(set(left) | set(right), key=str):
                child = f"{prefix}.{key}"
                if key not in left or key not in right:
                    paths.append(child)
                    continue
                paths.extend(changed_paths(left[key], right[key], prefix=child))
            return paths
        if (
            isinstance(left, Sequence)
            and isinstance(right, Sequence)
            and not isinstance(left, (str, bytes, bytearray))
            and not isinstance(right, (str, bytes, bytearray))
        ):
            paths = []
            if len(left) != len(right):
                paths.append(f"{prefix}.length")
            for index, (left_item, right_item) in enumerate(zip(left, right)):
                paths.extend(
                    changed_paths(left_item, right_item, prefix=f"{prefix}[{index}]")
                )
            return paths
        return [] if left == right else [prefix]

    return {
        "first_status": first_status,
        "replay_status": replay_status,
        "first_error_code": first.get("error_code"),
        "replay_error_code": replay.get("error_code"),
        "changed_paths": changed_paths(first, replay),
        "payload_values_included": False,
    }


def _activate_credential(
    *,
    runtime_dir: Path,
    token: str,
    tenant_id: str,
    actor_subject_id: str,
    subject_id: str,
    employee_id: str,
    profile_id: str,
    actor_alias: str,
    password: str,
) -> dict[str, Any]:
    path = (
        f"/internal/v1/admin/tenants/{tenant_id}/users/{subject_id}/"
        "credential-bootstrap/activate"
    )
    payload = {
        "command_id": f"ca00q1:{profile_id}:credential:{actor_alias}",
        "employee_id": employee_id,
        "credential_bootstrap_ref": f"oa.invitation:{tenant_id}:{employee_id}",
        "initial_password": password,
    }
    headers = {
        "Authorization": f"Bearer {token}",
        "X-NeX-Actor-Tenant-Id": tenant_id,
        "X-NeX-Actor-Subject-Id": actor_subject_id,
    }
    status, response = installed._https_json(
        "oa.nex-staging.test",
        path,
        ca_file=runtime_dir / "tls/platform-ca.crt",
        method="POST",
        headers=headers,
        body=payload,
    )
    if status != 200 or response.get("secret_included") is not False:
        raise ProductProvisioningJourneyError(
            f"initial credential activation failed for {actor_alias}: {status}"
        )
    replay_status, replay = installed._https_json(
        "oa.nex-staging.test",
        path,
        ca_file=runtime_dir / "tls/platform-ca.crt",
        method="POST",
        headers=headers,
        body=payload,
    )
    comparison_fields = (
        "response_schema_version",
        "operation",
        "command_id",
        "tenant_id",
        "subject_id",
        "employee_id",
        "credential_id",
        "credential_status",
        "bootstrap_ref_hash",
        "secret_included",
    )
    if replay_status != 200 or any(
        replay.get(field) != response.get(field) for field in comparison_fields
    ):
        raise ProductProvisioningJourneyError(
            f"credential activation replay drifted for {actor_alias}"
        )
    first_replay = response.get("replay")
    second_replay = replay.get("replay")
    if (
        not isinstance(first_replay, bool)
        or not isinstance(second_replay, bool)
        or first_replay is not second_replay
    ):
        raise ProductProvisioningJourneyError(
            f"credential activation replay state is invalid for {actor_alias}"
        )
    return {
        "subject_id": subject_id,
        "credential_status": response["credential_status"],
        "bootstrap_ref_hash": response["bootstrap_ref_hash"],
        "replay": True,
        "secret_included": False,
    }


def _run_browser(env: Mapping[str, str], *, phase: str) -> dict[str, Any]:
    completed = subprocess.run(
        ("node", str(PLAYWRIGHT_RUNNER)),
        cwd=ROOT / "apps/nex-ae-web",
        env={**env, "NEX_MYBEE_W80_CA00Q1_PHASE": phase},
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    try:
        result = json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise ProductProvisioningJourneyError(
            f"CA00Q.1 {phase} Playwright output is invalid: " + completed.stderr[-1000:]
        ) from exc
    if completed.returncode != 0 or result.get("status") != "PASS":
        raise ProductProvisioningJourneyError(f"CA00Q.1 {phase} Playwright failed")
    return result


def _require_pass(result: Mapping[str, Any], phase: str) -> None:
    if result.get("status") != "PASS" or result.get("phase") != phase:
        raise ProductProvisioningJourneyError(
            f"CA00Q.1 {phase} browser receipt is invalid"
        )


def _redacted_provision_receipt(result: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: value for key, value in result.items() if key not in {"authority", "users"}
    }


def _database_evidence(
    urls: Mapping[str, str],
    *,
    tenant_id: str,
    expected_actor_count: int,
    expected_org_count: int,
) -> dict[str, Any]:
    oa = create_engine(urls["nex-oa"], poolclass=NullPool)
    eos = create_engine(urls["nex-eos"], poolclass=NullPool)
    try:
        with oa.connect() as connection:
            oa_counts = {
                "subjects": int(
                    connection.scalar(
                        text(
                            "SELECT count(*) FROM oa_subjects WHERE tenant_id=:tenant"
                        ),
                        {"tenant": tenant_id},
                    )
                    or 0
                ),
                "memberships": int(
                    connection.scalar(
                        text(
                            "SELECT count(*) FROM oa_tenant_memberships "
                            "WHERE tenant_id=:tenant AND status='ACTIVE'"
                        ),
                        {"tenant": tenant_id},
                    )
                    or 0
                ),
                "authority_memberships": int(
                    connection.scalar(
                        text(
                            "SELECT count(*) FROM oa_tenant_memberships "
                            "WHERE tenant_id=:tenant AND status='ACTIVE' "
                            "AND jsonb_array_length(scopes) > 0"
                        ),
                        {"tenant": tenant_id},
                    )
                    or 0
                ),
                "credentials": int(
                    connection.scalar(
                        text(
                            "SELECT count(*) FROM oa_local_credentials "
                            "WHERE tenant_id=:tenant AND status='ACTIVE'"
                        ),
                        {"tenant": tenant_id},
                    )
                    or 0
                ),
                "login_events": int(
                    connection.scalar(
                        text(
                            "SELECT count(*) FROM oa_auth_events "
                            "WHERE tenant_id=:tenant AND event_type='LOGIN_SUCCEEDED'"
                        ),
                        {"tenant": tenant_id},
                    )
                    or 0
                ),
            }
            oa_pii = int(
                connection.scalar(
                    text(
                        "SELECT count(*) FROM oa_subjects "
                        "WHERE tenant_id=:tenant AND "
                        "(metadata::text ILIKE '%email%' OR metadata::text ILIKE '%phone%')"
                    ),
                    {"tenant": tenant_id},
                )
                or 0
            )
        with eos.connect() as connection:
            eos_counts = {
                "foundations": _count(
                    connection, "eos_tenant_business_foundation", tenant_id
                ),
                "legal_entities": _count(connection, "eos_legal_entity", tenant_id),
                "org_units": _count(connection, "eos_org_unit", tenant_id),
                "org_memberships": _count(connection, "eos_org_membership", tenant_id),
                "positions": _count(connection, "eos_position", tenant_id),
                "position_assignments": _count(
                    connection, "eos_position_assignment", tenant_id
                ),
                "employee_profiles": _count(
                    connection, "eos_employee_profile", tenant_id
                ),
            }
    finally:
        oa.dispose()
        eos.dispose()
    counts = {"oa": oa_counts, "eos": eos_counts}
    checks = {
        "subject_count": oa_counts["subjects"] == expected_actor_count,
        "membership_count": oa_counts["memberships"] == expected_actor_count,
        "effective_authority_bound": oa_counts["authority_memberships"]
        == expected_actor_count,
        "credential_count": oa_counts["credentials"] == expected_actor_count,
        "all_users_logged_in": oa_counts["login_events"] >= expected_actor_count,
        "oa_contact_pii_absent": oa_pii == 0,
        "foundation_ready": eos_counts["foundations"] == 1,
        "legal_entity_ready": eos_counts["legal_entities"] == 1,
        "organization_count": eos_counts["org_units"] == expected_org_count,
        "organization_membership_count": eos_counts["org_memberships"]
        == expected_actor_count,
        "employee_profile_count": eos_counts["employee_profiles"]
        == expected_actor_count,
        "leadership_positions_bound": eos_counts["positions"]
        == eos_counts["position_assignments"],
    }
    return {
        "schema_version": "mybee_w80_ca00q1_database_evidence.v1",
        "checks": checks,
        "counts": counts,
        "evidence_hash": _json_hash({"tenant_id": tenant_id, "counts": counts}),
        "secret_included": False,
        "contact_values_included": False,
    }


def _post_restart_checks(
    *,
    initial: Mapping[str, Any],
    recovered: Mapping[str, Any],
    authenticated_actor_count: int,
    expected_actor_count: int,
    checkpoint_replay: object,
) -> dict[str, bool]:
    initial_counts = dict(initial["counts"])
    recovered_counts = dict(recovered["counts"])
    initial_oa = dict(initial_counts["oa"])
    recovered_oa = dict(recovered_counts["oa"])
    initial_login_events = int(initial_oa.pop("login_events"))
    recovered_login_events = int(recovered_oa.pop("login_events"))
    return {
        "all_users_reauthenticated": authenticated_actor_count
        == expected_actor_count,
        "identity_state_stable": recovered_oa == initial_oa,
        "business_state_stable": recovered_counts["eos"]
        == initial_counts["eos"],
        "login_audit_advanced": recovered_login_events
        >= initial_login_events + expected_actor_count,
        "database_checks_pass": all(recovered["checks"].values()),
        "checkpoint_exact_replay": checkpoint_replay is True,
    }


def _count(connection: Any, table: str, tenant_id: str) -> int:
    return int(
        connection.scalar(
            text(f"SELECT count(*) FROM {table} WHERE tenant_id=:tenant"),
            {"tenant": tenant_id},
        )
        or 0
    )


def _json_hash(value: Mapping[str, Any]) -> str:
    from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

    return semantic_sha256_hash_ref(value)


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00q1_product_provisioning=" + str(result["status"]).lower(),
            "actual_postgres=" + str(bool(result.get("actual_test_postgres"))).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00Q.1 installed product provisioning acceptance."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_product_provisioning(execute=args.execute)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True)
    )
    return 0 if result["status"] in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
