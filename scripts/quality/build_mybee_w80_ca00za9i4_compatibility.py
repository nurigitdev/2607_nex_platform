"""Additive public entry admission, retaining every predecessor operation/schema."""

import argparse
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
from nex_ae_api.electronic_approval_facade import (
    register_electronic_approval_facade_routes,
)
from nex_ae_api.hr_setup_facade import register_hr_setup_facade
from nex_eos.hr_leave_cancellation_api import register_hr_cancellation_routes
from nex_eos.hr_product_api import register_hr_product_routes
from nex_hr.leave_cancellation_basis_api import (
    register_leave_cancellation_inspection_routes,
)
from nex_oa.human_authority_profiles import OA_HUMAN_AUTHORITY_PROFILES
from nex_runtime.canonical_platform_trust import CANONICAL_PLATFORM_TRUST_GRANTS

from scripts.quality.build_mybee_w80_ca00za9cc_read_admission import (
    _bytes,
    _hash,
    _seal,
    _write_once,
)

SOURCE_REVISION = "d18853e7"
PREVIOUS = "domains/mybee/compatibility/platform.ca00za9i2.v1.lock.json"
PRIOR_ENTRY = "domains/mybee/compatibility/platform.ca00za9i4.v1.lock.json"
SNAPSHOT = "domains/mybee/compatibility/platform.ca00za9i4.v2.lock.json"
RECEIPT = "contracts/admissions/mybee/w80_leave_cancellation_public_entry_platform_compatibility.v2.json"
ACTIVATION = "deployment/locks/mybee-hr-leave-cancellation-entry-activation.v2.json"
ROLLBACK = "deployment/locks/mybee-hr-leave-cancellation-entry-rollback.v2.json"
OWNERS = {"nex-eos", "nex-hr", "nex-ae-api"}


def _member(node, key):
    return next(v for k, v in node.value if k.value == key)


def live_contracts():
    eos, hr, ae = FastAPI(), FastAPI(), FastAPI()
    register_hr_cancellation_routes(eos)
    register_hr_product_routes(eos)
    register_leave_cancellation_inspection_routes(hr)
    register_electronic_approval_facade_routes(ae)
    register_hr_setup_facade(ae, hr_client=None)
    return {
        "nex-eos": eos.openapi(),
        "nex-hr": hr.openapi(),
        "nex-ae-api": ae.openapi(),
    }


def render(before, live, owner):
    old = yaml.safe_load(before)
    paths = {p: deepcopy(v) for p, v in live["paths"].items() if p not in old["paths"]}
    for path, methods in paths.items():
        if "cancellation" not in path:
            raise ValueError("Unreviewed new public entry route: " + path)
        for operation in methods.values():
            if not isinstance(operation, dict) or "operationId" not in operation:
                continue
            operation["x-nex-owner-slice"] = "W80-CA00Z-A.9I.4"
            if owner != "nex-ae-api":
                operation["x-nex-signed-only"] = True
                operation["x-nex-service-caller"] = (
                    "nex-eos" if owner == "nex-hr" else "nex-ae-api"
                )
    schemas = {}
    for name, value in live.get("components", {}).get("schemas", {}).items():
        if name in old["components"]["schemas"]:
            if old["components"]["schemas"][name] != value:
                raise ValueError("Predecessor schema would change: " + name)
        else:
            schemas[name] = value
    tree = yaml.compose(before)
    changes = [
        (
            _member(tree, "paths").end_mark.line,
            yaml.safe_dump(paths, allow_unicode=True, sort_keys=False),
            2,
        ),
        (
            _member(_member(tree, "components"), "schemas").end_mark.line,
            yaml.safe_dump(schemas, allow_unicode=True, sort_keys=False),
            4,
        ),
    ]
    lines = before.splitlines(keepends=True)
    for line, content, indent in sorted(changes, reverse=True):
        if content.strip() != "{}":
            lines[line:line] = [
                (" " * indent + text if text.strip() else text)
                for text in content.splitlines(keepends=True)
            ]
    result = "".join(lines).encode()
    actual = yaml.safe_load(result)
    expected = deepcopy(old)
    expected["paths"].update(paths)
    expected["components"]["schemas"].update(schemas)
    if actual != expected:
        raise ValueError("Unreviewed contract rendering delta")
    return result, {
        "owner": owner,
        "added_paths": sorted(paths),
        "added_schemas": sorted(schemas),
        "old_operations_and_schemas_preserved": True,
    }


def render_profiles(before):
    old = yaml.safe_load(before)
    profiles = old["components"]["schemas"]["TenantUserCreateRequest"]["properties"][
        "authority_profile"
    ]["enum"]
    additions = ["LEAVE_CANCELLATION_EMPLOYEE", "LEAVE_CANCELLATION_OPERATOR"]
    if set(profiles) & set(additions) or not set(profiles).issubset(OA_HUMAN_AUTHORITY_PROFILES):
        raise ValueError("Unreviewed OA authority profile delta")
    node = yaml.compose(before)
    for key in (
        "components",
        "schemas",
        "TenantUserCreateRequest",
        "properties",
        "authority_profile",
        "enum",
    ):
        node = _member(node, key)
    result = (
        before[: node.start_mark.index]
        + "["
        + ", ".join([*profiles, *additions])
        + "]"
        + before[node.end_mark.index :]
    ).encode()
    return result, {
        "owner": "nex-oa",
        "changed_schema": "TenantUserCreateRequest",
        "profile_enum_additions": additions,
        "all_other_contract_fields_preserved": True,
    }


def build(*, write_contracts=False, historical=False):
    previous = (ROOT / PREVIOUS).read_bytes()
    snapshot = deepcopy(json.loads(previous))
    live = live_contracts()
    deltas = []
    for owner, contract in snapshot["openapi"].items():
        path = contract["path"]
        old = subprocess.check_output(
            ["git", "show", SOURCE_REVISION + ":" + path], cwd=ROOT
        )
        if _hash(old) != contract["sha256"]:
            raise ValueError("Predecessor API/lock binding differs: " + owner)
        expected, delta = (
            render_profiles(old.decode())
            if owner == "nex-oa"
            else render(old.decode(), live[owner], owner)
            if owner in OWNERS
            else (old, None)
        )
        current = (
            subprocess.check_output(["git", "show", "a3396cd8:" + path], cwd=ROOT)
            if historical else (ROOT / path).read_bytes()
        )
        if write_contracts:
            if historical:
                raise ValueError("Historical verification cannot rewrite contracts")
            if current not in {old, expected}:
                raise ValueError("Refusing to overwrite unreviewed API drift")
            (ROOT / path).write_bytes(expected)
        elif current != expected:
            raise ValueError("Public entry contract drift: " + owner)
        contract["sha256"] = _hash(expected)
        if delta:
            deltas.append(delta)
    snapshot["compatibility_snapshot"] = {
        "snapshot_id": "mybee-w80-ca00za9i4-public-cancellation.v2",
        "snapshot_ref": SNAPSHOT,
        "predecessor_ref": PREVIOUS,
        "admission_ref": RECEIPT,
        "runtime_activation": False,
        "installed_acceptance_passed": False,
        "stage_b_entry": "BLOCK",
        "supersedes_ref": PRIOR_ENTRY,
        "supersedes_sha256": _hash((ROOT / PRIOR_ENTRY).read_bytes()),
    }
    profiles = {
        key: {
            "roles": list(OA_HUMAN_AUTHORITY_PROFILES[key].roles),
            "scopes": list(OA_HUMAN_AUTHORITY_PROFILES[key].scopes),
        }
        for key in ("LEAVE_CANCELLATION_EMPLOYEE", "LEAVE_CANCELLATION_OPERATOR")
    }
    grants = {
        g.environment_name: list(g.scopes)
        for g in CANONICAL_PLATFORM_TRUST_GRANTS
        if g.environment_name
        in {"NEX_AE_TO_EOS_SERVICE_TOKEN", "NEX_EOS_TO_HR_SERVICE_TOKEN"}
    }
    receipt = _seal(
        {
            "schema_version": "nex.mybee.platform-compatibility-admission.v1",
            "reviewed_source_revision": SOURCE_REVISION,
            "source_is_clean": False,
            "predecessor_ref": PREVIOUS,
            "predecessor_sha256": _hash(previous),
            "active_snapshot_ref": SNAPSHOT,
            "active_snapshot_sha256": _hash(_bytes(snapshot)),
            "semantic_deltas": deltas,
            "explicit_profiles": profiles,
            "existing_accounts_auto_granted": False,
            "signed_service_grants": grants,
            "required_migrations": {
                "nex-eos": "2584_eos_outbox_recovery_history",
                "nex-hr": "2711_hr_leave_cancellation_day_binding",
            },
            "old_v2_models_preserved": True,
            "new_table_queue_process_count": 0,
            "nsl_activation": False,
            "runtime_activation": False,
            "installed_acceptance_passed": False,
            "stage_b_entry": "BLOCK",
        }
    )
    activation = _seal(
        {
            "schema_version": "nex.hr-cancellation-public-entry-activation.v1",
            "activation_id": "W80-CA00Z-A.9I.4",
            "admission_ref": RECEIPT,
            "admission_sha256": _hash(_bytes(receipt)),
            "snapshot_ref": SNAPSHOT,
            "snapshot_sha256": _hash(_bytes(snapshot)),
            "renderer_min": 2,
            "catalog_state_required": "ACTIVE",
            "automatic_tenant_catalog_activation": False,
            "automatic_account_grants": False,
            "installed_acceptance_passed": False,
            "stage_b_entry": "BLOCK",
        }
    )
    rollback = _seal(
        {
            "schema_version": "nex.hr-cancellation-public-entry-rollback.v1",
            "activation_ref": ACTIVATION,
            "activation_sha256": _hash(_bytes(activation)),
            "predecessor_snapshot_ref": PREVIOUS,
            "predecessor_snapshot_sha256": _hash(previous),
            "policy": "STOP_NEW_SUBMISSIONS_KEEP_SIGNED_EXACT_EFFECT_RECOVERY",
            "destructive_schema_rollback": False,
            "original_and_compensation_history_preserved": True,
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
    args = parser.parse_args(argv)
    alias = ROOT / "domains/mybee/compatibility/platform.lock.json"
    from scripts.quality import build_mybee_w80_ca00za9i6a_compatibility as successor
    promoted = json.loads(alias.read_bytes()).get("compatibility_snapshot", {}).get("snapshot_ref") in {successor.SNAPSHOT, "domains/mybee/compatibility/platform.ca00za9p2.v1.lock.json"}
    if promoted:
        original_root = successor.ROOT
        try:
            successor.ROOT = ROOT
            successor.main([])
        finally:
            successor.ROOT = original_root
        for path, value in build(historical=True).items():
            if (ROOT / path).read_bytes() != _bytes(value):
                raise ValueError("Immutable historical entry admission drift")
        print("mybee_w80_ca00za9i4_compatibility=pass historical=true active_successor=verified")
        return
    documents = build(write_contracts=args.write)
    for path, value in documents.items():
        if args.write:
            _write_once(ROOT / path, value)
        elif (ROOT / path).read_bytes() != _bytes(value):
            raise ValueError("Immutable entry admission drift")
    alias = ROOT / "domains/mybee/compatibility/platform.lock.json"
    expected = _bytes(documents[SNAPSHOT])
    if args.write:
        predecessor = (ROOT / PREVIOUS).read_bytes()
        if alias.read_bytes() not in {
            predecessor,
            (ROOT / PRIOR_ENTRY).read_bytes(),
            expected,
        }:
            raise ValueError("Unreviewed compatibility alias drift")
        alias.write_bytes(expected)
    elif alias.read_bytes() != expected:
        raise ValueError("Active compatibility alias drift")
    print("mybee_w80_ca00za9i4_compatibility=pass installed_acceptance=not_granted")


if __name__ == "__main__":
    main()
