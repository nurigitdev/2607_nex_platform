#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CONTRACT_PATH = Path(
    "domains/mybee/config/project_history/w80_ca00wb_temporal_query_contract.v1.json"
)
STAGE_A_PATH = Path(
    "domains/mybee/config/project_history/w80_ca00wa_temporal_foundation.v1.json"
)
PROJECT_ADMISSION_PATH = Path(
    "contracts/examples/common/nsl_project_read_artifact_admission.pass.json"
)
PROJECT_API_PATH = Path("services/nex-eos/nex_eos/project_api.py")
PROJECT_SERVICE_PATH = Path("services/nex-eos/nex_eos/project_operations.py")
MEMBERSHIP_HISTORY_PATH = Path("services/nex-eos/nex_eos/project_membership_history.py")
OA_HISTORICAL_PATH = Path("services/nex-oa/nex_oa/project_historical_authorization.py")
PNL_API_PATH = Path("services/nex-eos/nex_eos/project_pnl_api.py")
PNL_QUERY_PATH = Path("services/nex-eos/nex_eos/project_pnl_query.py")
PNL_SOURCE_PATH = Path("domains/mybee/skills/d04_accounting/project_pnl_get.v1.ns")
REGISTRY_PATH = Path(
    "deployment/environments/ae-product-capability-registry.mybee-m1.v9.json"
)
ACTIVATION_PATH = Path("deployment/locks/ae-mybee-m1-runtime-activation.v9.json")
SIGNED_RELEASE_PATH = Path(
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v8.json"
)
TEMPORAL_ARTIFACT_ADMISSION_PATH = Path(
    "deployment/locks/ae-mybee-w80-ca00wb-temporal-read-artifact-admission.v1.json"
)
OPENAPI_PATH = Path("contracts/openapi/nex-eos.openapi.yaml")
EOS_MIGRATIONS = Path("database/nex-eos/migrations")
OA_MIGRATIONS = Path("database/nex-oa/migrations")

SCHEMA_VERSION = "nex.mybee.w80.ca00wb1.source-contract-audit.v1"
SLICE_ID = "W80-CA00W-B.1"
_MIGRATION = re.compile(r"^(\d+_[a-z0-9_]+)\.sql$")


def run_audit(root: Path = ROOT) -> dict[str, Any]:
    contract = _json(root / CONTRACT_PATH)
    stage_a = _json(root / STAGE_A_PATH)
    project_admission = _json(root / PROJECT_ADMISSION_PATH)
    registry = _json(root / REGISTRY_PATH)
    activation = _json(root / ACTIVATION_PATH)
    signed_release = _json(root / SIGNED_RELEASE_PATH)
    temporal_artifact_admission = (
        _json(root / TEMPORAL_ARTIFACT_ADMISSION_PATH)
        if (root / TEMPORAL_ARTIFACT_ADMISSION_PATH).is_file()
        else None
    )
    project_api = _text(root / PROJECT_API_PATH)
    project_service = _text(root / PROJECT_SERVICE_PATH)
    membership_history = _text(root / MEMBERSHIP_HISTORY_PATH)
    oa_historical = _text(root / OA_HISTORICAL_PATH)
    pnl_api = _text(root / PNL_API_PATH)
    pnl_query = _text(root / PNL_QUERY_PATH)
    pnl_source = _text(root / PNL_SOURCE_PATH)
    openapi = _text(root / OPENAPI_PATH)

    source_baseline = contract.get("source_baseline", {})
    selector = contract.get("temporal_selector_contract", {})
    authorization = contract.get("authorization_contract", {})
    identity = contract.get("query_result_identity", {})
    denial = contract.get("denial_contract", {})
    decisions = contract.get("implementation_decisions", {})
    operations = {
        item.get("operation_id"): item
        for item in contract.get("operation_family", [])
        if isinstance(item, Mapping)
    }
    admitted_project_skills = {
        item.get("skill_id"): item
        for item in project_admission.get("skills", [])
        if isinstance(item, Mapping)
    }
    frozen_project_skills = {
        item.get("operation_id"): item
        for item in contract.get("project_read_source_provenance", {}).get("skills", [])
        if isinstance(item, Mapping)
    }
    registry_active = {
        item.get("capability", {}).get("capability_id")
        for item in registry.get("registrations", [])
        if item.get("capability", {}).get("status") == "ACTIVE"
    }
    activation_active = set(activation.get("runtime_selectable_capabilities", []))
    signed_by_capability = {
        item.get("capability_id"): item
        for item in signed_release.get("skills", [])
        if isinstance(item, Mapping)
    }
    expected_operations = {
        "PROJECT.PROJECT.LIST",
        "PROJECT.PROJECT.GET",
        "FINANCE.PROJECT_PNL.LIST",
        "FINANCE.PROJECT_PNL.GET",
    }

    checks = {
        "contract_schema_exact": contract.get("schema_version")
        == "nex.mybee.w80.ca00wb.temporal-query-contract.v1",
        "contract_slice_exact": contract.get("slice") == SLICE_ID,
        "stage_a_contract_closed_for_entry": (
            stage_a.get("schema_version")
            == "nex.mybee.w80.ca00wa.temporal-foundation.v1"
            and stage_a.get("next_slice") == "W80-CA00W-A.2"
        ),
        "migration_baselines_present_and_not_regressed": (
            source_baseline.get("eos_migration_head")
            == "2577_eos_project_membership_history"
            and (
                root / EOS_MIGRATIONS / f"{source_baseline['eos_migration_head']}.sql"
            ).is_file()
            and int(_migration_head(root / EOS_MIGRATIONS).split("_", 1)[0]) >= 2577
            and source_baseline.get("oa_migration_head")
            == "2560_oa_administrative_session_authority"
            and (
                root / OA_MIGRATIONS / f"{source_baseline['oa_migration_head']}.sql"
            ).is_file()
            and int(_migration_head(root / OA_MIGRATIONS).split("_", 1)[0]) >= 2560
        ),
        "operation_family_exact": set(operations) == expected_operations,
        "current_project_routes_exist": all(
            token in project_api
            for token in (
                'operation_id="PROJECT.PROJECT.GET"',
                'operation_id="PROJECT.PROJECT.LIST"',
                "membership_scope: str | None = None",
            )
        ),
        "current_project_list_is_active_projection": all(
            token in project_service
            for token in (
                'membership_scope == "MEMBER_OF"',
                'EOS_PROJECT_MEMBER_TABLE.c.status == "ACTIVE"',
                ".offset(offset)",
            )
        ),
        "stage_a_range_and_point_evidence_exist": all(
            token in membership_history
            for token in (
                "def resolve_point_evidence(",
                "def resolve_range_evidence(",
                '"history_completeness"',
                '"evidence_hash"',
            )
        ),
        "stage_a_fresh_decision_supports_both_read_actions": all(
            token in oa_historical
            for token in (
                'HISTORICAL_PROJECT_DECISION_MODE = "HISTORICAL_SELF"',
                '"project:project:read"',
                '"project:pnl:read"',
                '"current_authorization_revision"',
            )
        ),
        "pnl_get_v1_shape_is_current_only": all(
            token in pnl_api + pnl_query
            for token in (
                'operation_id="FINANCE.PROJECT_PNL.GET"',
                '_ALLOWED_QUERY_FIELDS = frozenset({"projection_version"})',
                'project_id = _uuid("project_id", project_id)',
                'period_id = _uuid("period_id", period_id)',
            )
        ),
        "pnl_list_entry_baseline_or_inactive_successor_is_exact": (
            (
                "FINANCE.PROJECT_PNL.LIST" not in openapi
                and "FINANCE.PROJECT_PNL.LIST" not in pnl_api
            )
            or _inactive_temporal_successor_is_exact(temporal_artifact_admission)
        )
        and operations["FINANCE.PROJECT_PNL.LIST"].get("route_state") == "ABSENT",
        "project_source_provenance_matches_admission": _project_sources_match(
            frozen_project_skills, admitted_project_skills
        ),
        "pnl_get_source_and_signed_release_match": _pnl_source_matches(
            pnl_source,
            signed_by_capability.get("FINANCE.PROJECT_PNL.GET", {}),
        ),
        "installed_registry_and_activation_agree": (
            registry.get("registry_version")
            == source_baseline.get("installed_registry_version")
            == 11
            and registry_active == activation_active
            and "FINANCE.PROJECT_PNL.GET" in registry_active
            and not {
                "PROJECT.PROJECT.GET",
                "PROJECT.PROJECT.LIST",
                "FINANCE.PROJECT_PNL.LIST",
            }
            & registry_active
        ),
        "selector_is_bounded_and_server_bound": (
            selector.get("modes")
            == ["CURRENT", "AS_OF", "DATE_RANGE", "FISCAL_YEAR", "FISCAL_MONTH"]
            and selector.get("interval_semantics") == "HALF_OPEN"
            and selector.get("maximum_page_size") == 100
            and {
                "tenant_id",
                "company_id",
                "requester_subject_id",
                "internal_project_id",
                "membership_evidence",
                "authorization_receipt",
            }
            <= set(selector.get("server_bound_fields", []))
        ),
        "authorization_and_privacy_are_fail_closed": (
            authorization.get("current_authority_revalidation_required") is True
            and authorization.get("stage_a_receipt_required") is True
            and authorization.get("pnl_membership_rule")
            == "FULL_ACCOUNTING_PERIOD_CONTAINMENT"
            and authorization.get("wc_read_queue_allowed") is False
            and denial.get("implicit_pnl_reconcile_allowed") is False
            and denial.get("historical_fallback_to_current_allowed") is False
        ),
        "query_cursor_identity_is_authority_bound": (
            identity.get("result_hash_scope")
            == "POST_AUTHORIZATION_POST_PRIVACY_PROJECTION"
            and identity.get("offset_pagination_allowed") is False
            and "authority_revision" in identity.get("cursor_binding_fields", [])
            and "authorization_receipt_hashes" in identity.get("query_hash_fields", [])
        ),
        "runtime_and_schema_are_unchanged": (
            decisions.get("database_migration_expected") is False
            and decisions.get("runtime_changed") is False
            and decisions.get("nsl_changed") is False
            and decisions.get("new_process_worker_queue_or_image") is False
            and decisions.get("remote_provider_required") is False
        ),
        "next_slice_exact": decisions.get("next_slice") == "W80-CA00W-B.2",
    }
    issues = sorted(name for name, passed in checks.items() if not passed)
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "slice": SLICE_ID,
        "status": "PASS" if not issues else "FAIL",
        "checks": checks,
        "issues": issues,
        "migration_heads": {
            "nex-eos": _migration_head(root / EOS_MIGRATIONS),
            "nex-oa": _migration_head(root / OA_MIGRATIONS),
        },
        "operation_states": {
            key: {
                "route_state": value.get("route_state"),
                "nsl_state": value.get("nsl_state"),
                "target_contract_version": value.get("target_contract_version"),
            }
            for key, value in sorted(operations.items())
        },
        "source_refs": {
            "contract": str(CONTRACT_PATH),
            "stage_a": str(STAGE_A_PATH),
            "project_admission": str(PROJECT_ADMISSION_PATH),
            "project_api": str(PROJECT_API_PATH),
            "project_service": str(PROJECT_SERVICE_PATH),
            "membership_history": str(MEMBERSHIP_HISTORY_PATH),
            "oa_historical": str(OA_HISTORICAL_PATH),
            "pnl_api": str(PNL_API_PATH),
            "pnl_query": str(PNL_QUERY_PATH),
            "pnl_source": str(PNL_SOURCE_PATH),
            "registry": str(REGISTRY_PATH),
            "activation": str(ACTIVATION_PATH),
            "temporal_artifact_admission": str(TEMPORAL_ARTIFACT_ADMISSION_PATH),
        },
        "decisions": {
            "project_source_recovery": "ADMITTED_2608_NSL_REVISION_AND_HASH",
            "project_query_owner": "NEX_EOS",
            "pnl_query_owner": "NEX_EOS",
            "historical_authorization": "STAGE_A_FRESH_RECEIPT",
            "database_migration_required": False,
            "runtime_changed": False,
            "nsl_changed": False,
            "new_process_worker_or_queue": False,
            "next_slice": "W80-CA00W-B.2",
        },
    }
    return result


def _project_sources_match(
    frozen: Mapping[str, Mapping[str, Any]],
    admitted: Mapping[str, Mapping[str, Any]],
) -> bool:
    expected = {"PROJECT.PROJECT.GET", "PROJECT.PROJECT.LIST"}
    if set(frozen) != expected or not expected <= set(admitted):
        return False
    return all(
        frozen[key].get("source_sha256") == admitted[key].get("source_sha256")
        and frozen[key].get("semantic_hash") == admitted[key].get("semantic_hash")
        and frozen[key].get("current_platform_source_present") is False
        for key in expected
    )


def _pnl_source_matches(source: str, signed: Mapping[str, Any]) -> bool:
    digest = "sha256:" + hashlib.sha256(source.encode("utf-8")).hexdigest()
    return (
        signed.get("source_ref") == str(PNL_SOURCE_PATH)
        and signed.get("source_sha256") == digest
        and signed.get("capability_id") == "FINANCE.PROJECT_PNL.GET"
        and 'tool FINANCE.PROJECT_PNL.GET version "1.0.0"' in source
    )


def _inactive_temporal_successor_is_exact(
    admission: Mapping[str, Any] | None,
) -> bool:
    if admission is None:
        return False
    operations = {
        item.get("canonical_operation_id")
        for item in admission.get("operations", [])
        if isinstance(item, Mapping)
    }
    return (
        admission.get("state") == "SIGNED_ARTIFACT_ADMITTED_NOT_ACTIVE"
        and admission.get("runtime_selectable") is False
        and operations
        == {
            "PROJECT.PROJECT.LIST",
            "PROJECT.PROJECT.GET",
            "FINANCE.PROJECT_PNL.LIST",
            "FINANCE.PROJECT_PNL.GET",
        }
        and admission.get("activation_boundary")
        == {
            "owner": "W80-CA00W-B.7",
            "registry_changed": False,
            "activation_lock_changed": False,
            "compose_changed": False,
        }
    )


def _migration_head(path: Path) -> str:
    versions = []
    for item in path.glob("*.sql"):
        matched = _MIGRATION.fullmatch(item.name)
        if matched:
            versions.append(matched.group(1))
    if not versions:
        raise ValueError(f"migration inventory is empty: {path}")
    return max(versions, key=lambda value: (int(value.split("_", 1)[0]), value))


def _json(path: Path) -> Mapping[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"JSON document must be an object: {path}")
    return value


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def summary_line(result: Mapping[str, Any]) -> str:
    return (
        "mybee_w80_ca00wb1_source_contract_reconciliation="
        f"{str(result['status']).lower()} "
        f"operations={len(result['operation_states'])} "
        f"eos_head={result['migration_heads']['nex-eos']} "
        f"oa_head={result['migration_heads']['nex-oa']} "
        f"issues={len(result['issues'])}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args(argv)
    result = run_audit()
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    if args.summary:
        print(summary_line(result))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
