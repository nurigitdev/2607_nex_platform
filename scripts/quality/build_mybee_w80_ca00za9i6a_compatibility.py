"""Admit two opt-in human HR duties; preserve every preceding contract byte."""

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
    str(ROOT / "services/nex-oa"),
]

from nex_oa.human_authority_profiles import (
    OA_HR_PRODUCT_DELEGABLE_SCOPES,
    OA_HUMAN_AUTHORITY_PROFILES,
)

from scripts.quality.build_mybee_w80_ca00za9cc_read_admission import (
    _bytes,
    _hash,
    _seal,
    _write_once,
)

SOURCE_REVISION = "a3396cd892f3fb943472b583301fff3af46c9704"
PREVIOUS = "domains/mybee/compatibility/platform.ca00za9i4.v2.lock.json"
SNAPSHOT = "domains/mybee/compatibility/platform.ca00za9i6a.v1.lock.json"
RECEIPT = (
    "contracts/admissions/mybee/w80_hr_human_authority_platform_compatibility.v1.json"
)
ACTIVATION = "deployment/locks/mybee-hr-human-authority-activation.v1.json"
ROLLBACK = "deployment/locks/mybee-hr-human-authority-rollback.v1.json"
ALIAS = "domains/mybee/compatibility/platform.lock.json"
PROFILES = ("HR_DOCUMENT_REQUESTER", "HR_CONSENT_APPROVER")
DELEGABLE = frozenset(
    {
        "hr:document:submit",
        "hr:attendance:self:read",
        "hr:leave:cancel",
        "hr:leave-cancellation:retry",
        "approval:read",
        "approval:decide",
        "approval:consent",
    }
)


def baseline(path):
    return subprocess.check_output(
        ["git", "show", SOURCE_REVISION + ":" + path], cwd=ROOT
    )


def render(before):
    old = yaml.safe_load(before)
    node = yaml.compose(before)
    for key in (
        "components",
        "schemas",
        "TenantUserCreateRequest",
        "properties",
        "authority_profile",
        "enum",
    ):
        node = next(value for name, value in node.value if name.value == key)
    profiles = old["components"]["schemas"]["TenantUserCreateRequest"]["properties"][
        "authority_profile"
    ]["enum"]
    if set(profiles) & set(PROFILES) or set(profiles) | set(PROFILES) != set(
        OA_HUMAN_AUTHORITY_PROFILES
    ):
        raise ValueError("Unreviewed human profile inventory delta")
    result = (
        before[: node.start_mark.index]
        + "["
        + ", ".join([*profiles, *PROFILES])
        + "]"
        + before[node.end_mark.index :]
    )
    expected = deepcopy(old)
    expected["components"]["schemas"]["TenantUserCreateRequest"]["properties"][
        "authority_profile"
    ]["enum"].extend(PROFILES)
    if yaml.safe_load(result) != expected:
        raise ValueError("Unreviewed OA contract delta")
    return result.encode()


def build():
    if "PAYROLL_ATTENDANCE_CONSUMER" in OA_HUMAN_AUTHORITY_PROFILES:
        archived = "53fa7142abcb4c6364770e1914b231ef130cdce4"
        def original(path):
            return subprocess.check_output(["git", "show", archived + ":" + path], cwd=ROOT)
        profiles = yaml.safe_load(original("contracts/openapi/nex-oa.openapi.yaml"))["components"]["schemas"]["TenantUserCreateRequest"]["properties"]["authority_profile"]["enum"]
        if set(OA_HUMAN_AUTHORITY_PROFILES) != set(profiles) | {"PAYROLL_ATTENDANCE_CONSUMER"}:
            raise ValueError("Unreviewed human profile inventory delta")
        if OA_HR_PRODUCT_DELEGABLE_SCOPES != DELEGABLE | {"hr:payroll-attendance:read"}:
            raise ValueError("Unreviewed HR delegation scope delta")
        return {path: json.loads(original(path)) for path in (SNAPSHOT, RECEIPT, ACTIVATION, ROLLBACK)}
    previous = (ROOT / PREVIOUS).read_bytes()
    if previous != baseline(PREVIOUS):
        raise ValueError("Immutable predecessor snapshot drift")
    if OA_HR_PRODUCT_DELEGABLE_SCOPES != DELEGABLE:
        raise ValueError("Unreviewed HR delegation scope delta")
    snapshot = deepcopy(json.loads(previous))
    for owner, item in snapshot["openapi"].items():
        before = baseline(item["path"])
        if _hash(before) != item["sha256"]:
            raise ValueError("Predecessor contract binding drift: " + owner)
        expected = render(before.decode()) if owner == "nex-oa" else before
        if (ROOT / item["path"]).read_bytes() != expected:
            raise ValueError("Unreviewed active contract drift: " + owner)
        item["sha256"] = _hash(expected)
    snapshot["compatibility_snapshot"] = {
        "snapshot_id": "mybee-w80-ca00za9i6a-hr-human-authority.v1",
        "snapshot_ref": SNAPSHOT,
        "predecessor_ref": PREVIOUS,
        "admission_ref": RECEIPT,
        "runtime_activation": False,
        "installed_acceptance_passed": False,
        "stage_b_entry": "BLOCK",
    }
    profiles = {
        key: {
            "roles": list(OA_HUMAN_AUTHORITY_PROFILES[key].roles),
            "scopes": list(OA_HUMAN_AUTHORITY_PROFILES[key].scopes),
        }
        for key in PROFILES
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
            "semantic_deltas": [
                {
                    "owner": "nex-oa",
                    "changed_schema": "TenantUserCreateRequest",
                    "profile_enum_additions": list(PROFILES),
                    "all_other_contract_fields_preserved": True,
                }
            ],
            "explicit_profiles": profiles,
            "tenant_delegable_hr_actions": sorted(DELEGABLE),
            "existing_accounts_auto_granted": False,
            "ordinary_profile_unchanged": True,
            "signed_service_grants_unchanged": True,
            "eos_hr_contracts_unchanged": True,
            "previous_immutable_artifacts_preserved": True,
            "new_table_queue_process_count": 0,
            "nsl_activation": False,
            "runtime_activation": False,
            "installed_acceptance_passed": False,
            "stage_b_entry": "BLOCK",
        }
    )
    activation = _seal(
        {
            "schema_version": "nex.hr-human-authority-activation.v1",
            "activation_id": "W80-CA00Z-A.9I.6A",
            "admission_ref": RECEIPT,
            "admission_sha256": _hash(_bytes(receipt)),
            "snapshot_ref": SNAPSHOT,
            "snapshot_sha256": _hash(_bytes(snapshot)),
            "automatic_account_grants": False,
            "automatic_tenant_catalog_activation": False,
            "existing_account_assignment": "EXPLICIT_TENANT_ROLE_GROUP_COMMANDS",
            "current_oa_and_requester_excluded_sod_required": True,
            "installed_acceptance_passed": False,
            "stage_b_entry": "BLOCK",
        }
    )
    rollback = _seal(
        {
            "schema_version": "nex.hr-human-authority-rollback.v1",
            "activation_ref": ACTIVATION,
            "activation_sha256": _hash(_bytes(activation)),
            "predecessor_snapshot_ref": PREVIOUS,
            "predecessor_snapshot_sha256": _hash(previous),
            "policy": "STOP_NEW_HR_DUTY_GRANTS_EXPLICITLY_REVOKE_EXISTING_ROLE_GROUP_ASSIGNMENTS",
            "matching_application_contract_release_required": True,
            "session_invalidation_required": True,
            "destructive_schema_rollback": False,
            "approved_effect_exact_recovery_preserved": True,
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
    alias = ROOT / ALIAS
    if json.loads(alias.read_bytes()).get("compatibility_snapshot", {}).get("snapshot_ref") == "domains/mybee/compatibility/platform.ca00za9p2.v1.lock.json":
        from scripts.quality import build_mybee_w80_ca00za9p2_compatibility as successor
        original_root = successor.ROOT
        try:
            successor.ROOT = ROOT
            successor.main([])
        finally:
            successor.ROOT = original_root
        for path, value in build().items():
            if (ROOT / path).read_bytes() != _bytes(value):
                raise ValueError("Immutable human authority admission drift")
        print("mybee_w80_ca00za9i6a_compatibility=pass historical=true active_successor=verified")
        return
    documents = build()
    alias = ROOT / ALIAS
    expected = _bytes(documents[SNAPSHOT])
    if alias.read_bytes() not in {(ROOT / PREVIOUS).read_bytes(), expected}:
        raise ValueError("Unreviewed compatibility alias drift")
    for path, value in documents.items():
        if args.write:
            _write_once(ROOT / path, value)
        elif (ROOT / path).read_bytes() != _bytes(value):
            raise ValueError("Immutable human authority admission drift")
    if args.write:
        alias.write_bytes(expected)
    elif alias.read_bytes() != expected:
        raise ValueError("Active compatibility alias drift")
    print("mybee_w80_ca00za9i6a_compatibility=pass installed_acceptance=not_granted")


if __name__ == "__main__":
    main()
