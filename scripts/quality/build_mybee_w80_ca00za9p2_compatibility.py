"""Additive payroll signed-read admission; preserve immutable predecessor bytes."""

import argparse
import ast
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT),
    str(ROOT / "services/_shared"),
    *(str(p) for p in (ROOT / "services").iterdir() if p.is_dir()),
]

from fastapi import FastAPI
from nex_ae_api.hr_payroll_facade import register_hr_payroll_facade
from nex_hr.payroll_attendance_api import register_payroll_attendance_routes
from nex_oa.human_authority_profiles import (
    OA_HR_PRODUCT_DELEGABLE_SCOPES,
    OA_HUMAN_AUTHORITY_PROFILES,
)
from nex_runtime.canonical_platform_trust import CANONICAL_PLATFORM_TRUST_GRANTS

from scripts.quality.build_mybee_w80_ca00za9cc_read_admission import (
    _bytes,
    _hash,
    _seal,
    _write_once,
)

SOURCE_REVISION = "53fa7142abcb4c6364770e1914b231ef130cdce4"
PREVIOUS = "domains/mybee/compatibility/platform.ca00za9i6a.v1.lock.json"
SNAPSHOT = "domains/mybee/compatibility/platform.ca00za9p2.v1.lock.json"
RECEIPT = "contracts/admissions/mybee/w80_hr_payroll_signed_read_platform_compatibility.v1.json"
ACTIVATION = "deployment/locks/mybee-hr-payroll-signed-read-activation.v1.json"
ROLLBACK = "deployment/locks/mybee-hr-payroll-signed-read-rollback.v1.json"
ALIAS = "domains/mybee/compatibility/platform.lock.json"
PAYROLL_PROFILE = "PAYROLL_ATTENDANCE_CONSUMER"
PAYROLL_SCOPE = "hr:payroll-attendance:read"


def baseline(path):
    return subprocess.check_output(
        ["git", "show", SOURCE_REVISION + ":" + path], cwd=ROOT
    )


def member(node, key):
    return next(v for k, v in node.value if k.value == key)


def render(before, live, owner):
    old = yaml.safe_load(before)
    additions = {
        p: deepcopy(v) for p, v in live["paths"].items() if p not in old["paths"]
    }
    expected_path = (
        "/internal/v1/payroll-attendance:resolve"
        if owner == "nex-hr"
        else "/api/v1/hr/attendance/payroll-summary"
    )
    if set(additions) != {expected_path}:
        raise ValueError("Unreviewed payroll route delta")
    for methods in additions.values():
        for operation in methods.values():
            operation.update(
                {
                    "security": [{"bearerAuth": []}],
                    "x-nex-owner-slice": "W80-CA00Z-A.9P.2",
                    "x-nex-payload-capture": "METADATA_ONLY",
                }
            )
            if owner == "nex-hr":
                operation.update(
                    {
                        "x-nex-signed-only": True,
                        "x-nex-service-caller": "nex-ae-api",
                        "x-nex-required-scope": PAYROLL_SCOPE,
                    }
                )
    schemas = {}
    for name, value in live.get("components", {}).get("schemas", {}).items():
        if name in old["components"]["schemas"]:
            if old["components"]["schemas"][name] != value:
                raise ValueError("Predecessor schema drift: " + name)
        else:
            schemas[name] = value
    tree = yaml.compose(before)
    lines = before.splitlines(keepends=True)
    for index, value, indent in sorted(
        [
            (member(tree, "paths").end_mark.line, additions, 2),
            (member(member(tree, "components"), "schemas").end_mark.line, schemas, 4),
        ],
        reverse=True,
    ):
        content = yaml.safe_dump(value, allow_unicode=True, sort_keys=False)
        if value:
            lines[index:index] = [
                (" " * indent + s if s.strip() else s)
                for s in content.splitlines(keepends=True)
            ]
    result = "".join(lines).encode()
    expected = deepcopy(old)
    expected["paths"].update(additions)
    expected["components"]["schemas"].update(schemas)
    if yaml.safe_load(result) != expected:
        raise ValueError("Unreviewed payroll rendering delta")
    return result


def contracts():
    ae, hr = FastAPI(), FastAPI()
    register_hr_payroll_facade(ae, hr_client=None)
    register_payroll_attendance_routes(hr)
    result = {
        owner: render(
            baseline(f"contracts/openapi/{owner}.openapi.yaml").decode(),
            app.openapi(),
            owner,
        )
        for owner, app in (("nex-ae-api", ae), ("nex-hr", hr))
    }
    before = baseline("contracts/openapi/nex-oa.openapi.yaml").decode()
    old = yaml.safe_load(before)
    profiles = old["components"]["schemas"]["TenantUserCreateRequest"]["properties"][
        "authority_profile"
    ]["enum"]
    if set(OA_HUMAN_AUTHORITY_PROFILES) != set(profiles) | {PAYROLL_PROFILE}:
        raise ValueError("Unreviewed human profile inventory")
    payroll = OA_HUMAN_AUTHORITY_PROFILES[PAYROLL_PROFILE]
    ordinary = OA_HUMAN_AUTHORITY_PROFILES["ORDINARY_USER"]
    if (
        set(payroll.scopes) != set(ordinary.scopes) | {PAYROLL_SCOPE}
        or {s for s in payroll.scopes if s.startswith("hr:")} != {PAYROLL_SCOPE}
        or set(payroll.roles) != set(ordinary.roles) | {"payroll_attendance_consumer"}
    ):
        raise ValueError("Unreviewed payroll human authority")
    node = yaml.compose(before)
    for key in (
        "components",
        "schemas",
        "TenantUserCreateRequest",
        "properties",
        "authority_profile",
        "enum",
    ):
        node = member(node, key)
    result["nex-oa"] = (
        before[: node.start_mark.index]
        + "["
        + ", ".join([*profiles, PAYROLL_PROFILE])
        + "]"
        + before[node.end_mark.index :]
    ).encode()
    prior_delegable = {
        "hr:document:submit",
        "hr:attendance:self:read",
        "hr:leave:cancel",
        "hr:leave-cancellation:retry",
        "approval:read",
        "approval:decide",
        "approval:consent",
    }
    if OA_HR_PRODUCT_DELEGABLE_SCOPES != prior_delegable | {PAYROLL_SCOPE}:
        raise ValueError("Unreviewed HR delegation scope")
    return result


def build(*, write_contracts=False):
    previous = (ROOT / PREVIOUS).read_bytes()
    if previous != baseline(PREVIOUS):
        raise ValueError("Immutable predecessor drift")
    expected = contracts()
    snapshot = deepcopy(json.loads(previous))
    deltas = []
    for owner, item in snapshot["openapi"].items():
        old = baseline(item["path"])
        if _hash(old) != item["sha256"]:
            raise ValueError("Predecessor source binding drift")
        new = expected.get(owner, old)
        current = (ROOT / item["path"]).read_bytes()
        if write_contracts and current in {old, new}:
            (ROOT / item["path"]).write_bytes(new)
        elif current != new:
            raise ValueError("Unreviewed active contract drift: " + owner)
        item["sha256"] = _hash(new)
        if new != old:
            deltas.append(owner)
    snapshot["compatibility_snapshot"] = {
        "snapshot_id": "mybee-w80-ca00za9p2-signed-payroll-read.v1",
        "snapshot_ref": SNAPSHOT,
        "predecessor_ref": PREVIOUS,
        "admission_ref": RECEIPT,
        "runtime_activation": False,
        "installed_acceptance_passed": False,
        "stage_b_entry": "BLOCK",
    }
    grant = next(
        g
        for g in CANONICAL_PLATFORM_TRUST_GRANTS
        if g.environment_name == "NEX_AE_TO_HR_SERVICE_TOKEN"
    )
    tree = ast.parse(
        baseline("services/_shared/nex_runtime/canonical_platform_trust.py")
    )
    prior_scopes = next(
        ast.literal_eval(node.args[3])
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "CanonicalTrustGrant"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "NEX_AE_TO_HR_SERVICE_TOKEN"
    )
    if (
        grant.owner != "nex-ae-api"
        or grant.audience != "nex-hr"
        or set(grant.scopes) != set(prior_scopes) | {PAYROLL_SCOPE}
    ):
        raise ValueError("Unreviewed payroll service scope delta")
    if PAYROLL_SCOPE not in grant.scopes or any(
        PAYROLL_SCOPE in g.scopes for g in CANONICAL_PLATFORM_TRUST_GRANTS if g != grant
    ):
        raise ValueError("Payroll service scope owner drift")
    receipt = _seal(
        {
            "schema_version": "nex.mybee.platform-compatibility-admission.v1",
            "reviewed_source_revision": SOURCE_REVISION,
            "source_is_clean": False,
            "predecessor_ref": PREVIOUS,
            "predecessor_sha256": _hash(previous),
            "active_snapshot_ref": SNAPSHOT,
            "active_snapshot_sha256": _hash(_bytes(snapshot)),
            "changed_owners": deltas,
            "preserved_old_operations_and_models": True,
            "new_profile": PAYROLL_PROFILE,
            "new_service_scope": {
                "owner": "nex-ae-api",
                "audience": "nex-hr",
                "scope": PAYROLL_SCOPE,
            },
            "key_admission": "EXTERNAL_HASH_PINNED_HR_PURPOSE_NO_KEY_MATERIAL_IN_RELEASE",
            "automatic_grants": False,
            "new_table_queue_process_count": 0,
            "runtime_activation": False,
            "installed_acceptance_passed": False,
            "stage_b_entry": "BLOCK",
        }
    )
    activation = _seal(
        {
            "schema_version": "nex.hr-payroll-read-activation.v1",
            "admission_ref": RECEIPT,
            "admission_sha256": _hash(_bytes(receipt)),
            "snapshot_ref": SNAPSHOT,
            "snapshot_sha256": _hash(_bytes(snapshot)),
            "default_state": "UNAVAILABLE_WITHOUT_HR_PURPOSE_ADMISSION_AND_CUSTODY",
            "current_oa_and_latest_close_required": True,
            "no_unsigned_fallback": True,
            "raw_capture": False,
            "installed_acceptance_passed": False,
            "stage_b_entry": "BLOCK",
        }
    )
    rollback = _seal(
        {
            "schema_version": "nex.hr-payroll-read-rollback.v1",
            "activation_ref": ACTIVATION,
            "activation_sha256": _hash(_bytes(activation)),
            "predecessor_snapshot_ref": PREVIOUS,
            "predecessor_sha256": _hash(previous),
            "policy": "DISABLE_NEW_PAYROLL_READ_REMOVE_KEY_ADMISSION_REVOKE_EXPLICIT_PAYROLL_GRANTS",
            "matching_application_contract_release_required": True,
            "destructive_schema_rollback": False,
            "no_grant_revival": True,
        }
    )
    return {
        SNAPSHOT: snapshot,
        RECEIPT: receipt,
        ACTIVATION: activation,
        ROLLBACK: rollback,
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--write-contracts", action="store_true")
    args = parser.parse_args(argv)
    docs = build(write_contracts=args.write_contracts)
    if args.write_contracts and not args.write:
        return 0
    expected = _bytes(docs[SNAPSHOT])
    alias = ROOT / ALIAS
    if alias.read_bytes() not in {(ROOT / PREVIOUS).read_bytes(), expected}:
        raise ValueError("Unreviewed active alias drift")
    for path, value in docs.items():
        if args.write:
            _write_once(ROOT / path, value)
        elif (ROOT / path).read_bytes() != _bytes(value):
            raise ValueError("Immutable payroll admission drift")
    if args.write:
        alias.write_bytes(expected)
    elif alias.read_bytes() != expected:
        raise ValueError("Active payroll alias drift")
    print("mybee_payroll_signed_read_admission=pass installed_acceptance=not_granted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
