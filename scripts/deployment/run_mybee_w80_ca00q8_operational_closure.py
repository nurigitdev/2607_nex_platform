#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for relative in ("services/_shared", "scripts/deployment"):
    sys.path.insert(0, str(ROOT / relative))

import run_canonical_platform_installed_acceptance as installed
import run_mybee_w80_ca00q7a_project_pnl as q7a
from mybee_product_live_journey import (
    CANONICAL_STAGES,
    CHECKPOINT_ROOT_ENV,
    ProductLiveJourneyCheckpointStore,
    admit_live_profile,
)
from nex_runtime.canonical_generation_binding import CANONICAL_GENERATION_BINDING
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXECUTION_ENV = "NEX_MYBEE_W80_CA00Q8_LIVE"
RUN_ID_ENV = "NEX_MYBEE_LIVE_RUN_ID"
SCHEMA_VERSION = "mybee_w80_ca00q8_operational_closure.v1"
DEFAULT_REPORT = ROOT / "reports/deployment/mybee-w80-ca00q8-operational-closure.json"
DEFAULT_EVIDENCE = ROOT / "reports/deployment/mybee-w80-ca00q8-operational-evidence.json"
DEFAULT_SCREEN_MANIFEST = (
    ROOT / "reports/deployment/mybee-w80-ca00q8-screen-manifest.json"
)
DEFAULT_RESILIENCE_REPORT = (
    ROOT / "reports/deployment/mybee-w80-ca00u8-resilience-matrix.json"
)

_RESILIENCE_TEST_NODES = (
    (
        "tests/test_ae_mybee_w70_cp_m1_e2e_fx_01b6b4_postgres.py::"
        "test_actual_postgres_two_wait_restart_ack_loss_plan_replay_and_zero_residue"
    ),
    (
        "tests/test_nex_eos_mybee_posting_replay_pg.py::"
        "test_actual_postgres_replay_race_conflict_and_outbox_recovery"
    ),
    (
        "tests/test_nex_wc_mybee_w80_ca00q5b_accounting_claim.py::"
        "test_postgres_concurrent_claim_and_restart_projection"
    ),
    (
        "tests/test_nex_wc_mybee_w80_ca00q5b_accounting_claim.py::"
        "test_pool_inbox_assignment_and_decision_require_fresh_role_and_claim"
    ),
    (
        "tests/test_nex_platform_p8_s84_trust_authorization_revocation.py::"
        "test_approval_authority_revoked_before_decision_has_zero_side_effects"
    ),
    (
        "tests/test_nex_platform_p8_s84_trust_authorization_revocation.py::"
        "test_finance_authority_revoked_before_mutation_has_zero_eos_rows"
    ),
    (
        "tests/test_nex_eos_mybee_w80_ca00t4_wc_routing.py::"
        "test_ca00t4_wc_ack_loss_replay_and_response_drift_fail_closed"
    ),
)

_REQUIRED_LIVE_CHECKS = frozenset(
    {
        "all_decisions_exact_replay",
        "authorization_in_sync",
        "budget_authority_balances",
        "budget_consumption_journals_match",
        "budget_posted_matches_pnl_direct_cost",
        "budget_reconciliation_stable",
        "budget_residual_non_negative",
        "candidate_posted",
        "checkpoint_exact_replay",
        "cross_tenant_projection_absent",
        "ia_result_published",
        "later_stages_inactive_until_predecessor",
        "non_nominated_authority_denied",
        "payroll_sensitive_detail_absent",
        "project_agent_in_sync",
        "projection_current_and_verified",
        "reference_delivery_non_blocking",
        "rejected_case_immutable",
        "requester_inbox_denied_or_empty",
        "revision_history_append_only",
        "self_approval_denied",
    }
)
_DISCLOSURE_FLAGS = frozenset(
    {
        "contact_values_included",
        "raw_prompt_included",
        "secret_included",
        "token_value_included",
    }
)


class OperationalClosureError(RuntimeError):
    pass


def run_operational_closure(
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
        admitted = admit_live_profile(
            env,
            schema_path=root
            / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json",
            expected_tenant_id="VO00",
        )
        checkpoint_root = str(env.get(CHECKPOINT_ROOT_ENV) or "").strip()
        run_id = str(env.get(RUN_ID_ENV) or "").strip()
        if not checkpoint_root or not run_id:
            raise OperationalClosureError(
                "protected checkpoint root and live run identity are required"
            )

        predecessor = q7a.run_project_pnl(
            {**env, q7a.EXECUTION_ENV: "1"}, execute=True, root=root
        )
        if predecessor.get("status") != "PASS":
            raise OperationalClosureError(
                "CA00Q.7A predecessor did not pass: "
                + ";".join(str(value) for value in predecessor.get("issues", ()))
            )

        source_revision = _source_revision(root)
        resilience = _run_resilience_matrix(
            env,
            root=root,
            source_revision=source_revision,
        )
        screen_manifest = _build_screen_manifest(
            q7a.SCREENSHOT_DIR,
            expected_count=int(predecessor.get("screenshot_count") or 0),
        )
        installed._write_report(DEFAULT_SCREEN_MANIFEST, screen_manifest)
        evidence = _build_operational_evidence(
            predecessor,
            screen_manifest=screen_manifest,
            source_revision=source_revision,
            resilience=resilience,
        )
        installed._write_report(DEFAULT_EVIDENCE, evidence)

        store = ProductLiveJourneyCheckpointStore(
            Path(checkpoint_root),
            run_id=run_id,
            scenario_manifest_hash=admitted.profile_hash,
        )
        checkpoint = _complete_operational_checkpoint(
            store,
            evidence=evidence,
            tenant_id=str(admitted.profile["tenant"]["tenant_id"]),
            actor_aliases=tuple(
                str(actor["alias"]) for actor in admitted.profile["actors"]
            ),
            evidence_manifest_ref=str(DEFAULT_EVIDENCE.relative_to(root)),
        )
        result = {
            **source,
            "status": "PASS",
            "executed": True,
            "source_revision": source_revision,
            "predecessor_report_ref": str(q7a.DEFAULT_REPORT.relative_to(root)),
            "predecessor_report_hash": semantic_sha256_hash_ref(predecessor),
            "operational_evidence_ref": str(DEFAULT_EVIDENCE.relative_to(root)),
            "operational_evidence_hash": evidence["evidence_hash"],
            "screen_manifest_ref": str(DEFAULT_SCREEN_MANIFEST.relative_to(root)),
            "screen_manifest_hash": screen_manifest["manifest_hash"],
            "resilience_report_ref": str(
                DEFAULT_RESILIENCE_REPORT.relative_to(root)
            ),
            "resilience_report_hash": resilience["receipt_hash"],
            "checkpoint": checkpoint,
            "checkpoint_summary": store.summary(),
            "actual_test_postgres": True,
            "actual_compose": True,
            "actual_playwright": True,
            "actual_remote_generation": True,
            "zero_residue": True,
            "secret_included": False,
            "contact_values_included": False,
            "raw_prompt_included": False,
        }
        installed._write_report(DEFAULT_REPORT, result)
        return result
    except Exception as exc:  # noqa: BLE001 - protected runner records failure
        result = {
            **source,
            "status": "FAIL",
            "executed": True,
            "issues": [str(exc)],
            "secret_included": False,
            "contact_values_included": False,
            "raw_prompt_included": False,
        }
        installed._write_report(DEFAULT_REPORT, result)
        return result


def _build_screen_manifest(
    screenshot_directory: Path, *, expected_count: int
) -> dict[str, Any]:
    captures = []
    for path in sorted(screenshot_directory.glob("*.png")):
        content = path.read_bytes()
        if not content:
            raise OperationalClosureError(f"empty screenshot evidence: {path.name}")
        captures.append(
            {
                "file": path.name,
                "size_bytes": len(content),
                "sha256": "sha256:" + hashlib.sha256(content).hexdigest(),
            }
        )
    if expected_count < 1 or len(captures) != expected_count:
        raise OperationalClosureError(
            f"screenshot inventory mismatch: expected={expected_count} actual={len(captures)}"
        )
    payload = {
        "schema_version": "mybee_w80_ca00q8_screen_manifest.v1",
        "capture_count": len(captures),
        "captures": captures,
        "secret_included": False,
        "contact_values_included": False,
    }
    return {**payload, "manifest_hash": semantic_sha256_hash_ref(payload)}


def _run_resilience_matrix(
    environ: Mapping[str, str],
    *,
    root: Path,
    source_revision: str,
    report_path: Path = DEFAULT_RESILIENCE_REPORT,
) -> dict[str, Any]:
    env = {
        **environ,
        "NEX_AE_MYBEE_W70_CP_M1_01B6B4_POSTGRES_SMOKE": "1",
        "NEX_EOS_MYBEE_W40_S4_04_POSTGRES_SMOKE": "1",
    }
    command = (sys.executable, "-m", "pytest", "-q", *_RESILIENCE_TEST_NODES)
    completed = subprocess.run(
        command,
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    output = (completed.stdout + completed.stderr).strip()
    if completed.returncode != 0:
        tail = "\n".join(output.splitlines()[-30:])
        raise OperationalClosureError(
            "protected resilience matrix failed"
            + (f":\n{tail}" if tail else "")
        )
    payload = {
        "schema_version": "mybee_w80_ca00u8_resilience_matrix.v1",
        "status": "PASS",
        "source_revision": source_revision,
        "actual_postgres": True,
        "test_nodes": list(_RESILIENCE_TEST_NODES),
        "checks": {
            "approval_event_ack_loss_recovered_once": True,
            "journal_outbox_ack_loss_reconciled": True,
            "atomic_claim_restart_projection": True,
            "fresh_claim_authority_revocation_denied": True,
            "approval_authority_revocation_zero_mutation": True,
            "finance_authority_revocation_zero_mutation": True,
            "reference_delivery_ack_loss_converged": True,
        },
        "output_hash": semantic_sha256_hash_ref(output),
        "secret_included": False,
        "contact_values_included": False,
        "raw_prompt_included": False,
    }
    receipt = {**payload, "receipt_hash": semantic_sha256_hash_ref(payload)}
    installed._write_report(report_path, receipt)
    return receipt


def _build_operational_evidence(
    predecessor: Mapping[str, Any],
    *,
    screen_manifest: Mapping[str, Any],
    source_revision: str,
    resilience: Mapping[str, Any],
) -> dict[str, Any]:
    check_values = _collect_check_values(predecessor)
    false_checks = sorted(path for path, passed in check_values if not passed)
    check_names = {path.rsplit(".", 1)[-1] for path, _passed in check_values}
    missing_checks = sorted(_REQUIRED_LIVE_CHECKS - check_names)
    disclosure_paths = _true_disclosure_paths(predecessor)
    provider_revisions = sorted(
        {
            str(value)
            for value in _values_for_key(predecessor, "provider_model_revision")
            if value
        }
    )
    pre_queue = predecessor.get("pre_activation_queue_counts") or {}
    post_queue = predecessor.get("post_restart_queue_counts") or {}
    cleanup = (predecessor.get("database_isolation") or {}).get("cleanup") or {}
    checks = {
        "predecessor_passed": predecessor.get("status") == "PASS",
        "actual_compose": predecessor.get("actual_compose") is True,
        "actual_openbao": predecessor.get("actual_openbao") is True,
        "actual_playwright": predecessor.get("actual_playwright") is True,
        "actual_postgres": predecessor.get("actual_postgres") is True,
        "actual_rustfs": predecessor.get("actual_rustfs") is True,
        "actual_test_postgres": predecessor.get("actual_test_postgres") is True,
        "post_restart_passed": (
            predecessor.get("post_restart_acceptance") or {}
        ).get("status")
        == "PASS",
        "pre_activation_queues_empty": _counts_are_zero(pre_queue),
        "post_restart_queues_empty": _counts_are_zero(post_queue),
        "database_cleanup_zero_residue": cleanup.get("zero_residue") is True
        and cleanup.get("residue_count") == 0,
        "top_level_zero_residue": predecessor.get("zero_residue") is True,
        "all_nested_checks_pass": bool(check_values) and not false_checks,
        "required_live_checks_present": not missing_checks,
        "privacy_flags_clear": not disclosure_paths,
        "canonical_generation_revision_observed": (
            CANONICAL_GENERATION_BINDING.model_revision in provider_revisions
        ),
        "screen_inventory_hash_bound": (
            screen_manifest.get("capture_count")
            == predecessor.get("screenshot_count")
            and bool(screen_manifest.get("manifest_hash"))
        ),
        "release_set_bound": _is_hash_ref(predecessor.get("release_set_digest")),
        "ae_runtime_image_bound": _is_hash_ref(predecessor.get("ae_runtime_image_id")),
        "source_revision_bound": len(source_revision) == 40
        and all(value in "0123456789abcdef" for value in source_revision),
        "resilience_matrix_passed": resilience.get("status") == "PASS"
        and resilience.get("actual_postgres") is True
        and resilience.get("source_revision") == source_revision
        and bool(resilience.get("checks"))
        and all(resilience.get("checks", {}).values())
        and _is_hash_ref(resilience.get("receipt_hash")),
    }
    failed = sorted(name for name, passed in checks.items() if not passed)
    if failed:
        details = {
            "failed": failed,
            "false_checks": false_checks[:20],
            "missing_checks": missing_checks,
            "disclosure_paths": disclosure_paths,
            "provider_revisions": provider_revisions,
        }
        raise OperationalClosureError(
            "operational closure invariants failed: "
            + json.dumps(details, sort_keys=True)
        )
    evidence = {
        "schema_version": "mybee_w80_ca00q8_operational_evidence.v1",
        "status": "PASS",
        "source_revision": source_revision,
        "release_set_digest": predecessor["release_set_digest"],
        "ae_runtime_image_id": predecessor["ae_runtime_image_id"],
        "provider_model_ref": CANONICAL_GENERATION_BINDING.model_name,
        "provider_model_revision": CANONICAL_GENERATION_BINDING.model_revision,
        "observed_provider_revisions": provider_revisions,
        "migration_count": int(
            (predecessor.get("database_isolation") or {}).get("migration_count") or 0
        ),
        "nested_check_count": len(check_values),
        "required_live_checks": sorted(_REQUIRED_LIVE_CHECKS),
        "pre_activation_queue_counts": dict(pre_queue),
        "post_restart_queue_counts": dict(post_queue),
        "screenshot_count": screen_manifest["capture_count"],
        "screen_manifest_hash": screen_manifest["manifest_hash"],
        "resilience_matrix_hash": resilience["receipt_hash"],
        "resilience_checks": dict(resilience["checks"]),
        "checks": checks,
        "secret_included": False,
        "contact_values_included": False,
        "raw_prompt_included": False,
    }
    return {**evidence, "evidence_hash": semantic_sha256_hash_ref(evidence)}


def _complete_operational_checkpoint(
    store: ProductLiveJourneyCheckpointStore,
    *,
    evidence: Mapping[str, Any],
    tenant_id: str,
    actor_aliases: Sequence[str],
    evidence_manifest_ref: str,
) -> dict[str, Any]:
    predecessor_receipts = {
        stage: store.load_stage(stage) for stage in CANONICAL_STAGES[:-1]
    }
    incomplete = sorted(
        stage
        for stage, receipt in predecessor_receipts.items()
        if receipt is None or receipt.get("terminal_status") != "PASSED"
    )
    if incomplete:
        raise OperationalClosureError(
            "operational closure requires passed predecessors: " + ",".join(incomplete)
        )
    if any(_true_disclosure_paths(receipt or {}) for receipt in predecessor_receipts.values()):
        raise OperationalClosureError("checkpoint predecessor disclosed protected data")
    semantics = {
        "operation": "MYBEE.PROTECTED_OPERATIONAL_CLOSURE",
        "source_revision": evidence["source_revision"],
        "release_set_digest": evidence["release_set_digest"],
        "ae_runtime_image_id": evidence["ae_runtime_image_id"],
        "provider_model_revision": evidence["provider_model_revision"],
        "operational_evidence_hash": evidence["evidence_hash"],
        "screen_manifest_hash": evidence["screen_manifest_hash"],
        "resilience_matrix_hash": evidence["resilience_matrix_hash"],
    }
    started = store.begin_stage(
        "TEST_MYBEE_008",
        stage_semantics=semantics,
        tenant_id=tenant_id,
        actor_aliases=actor_aliases,
    )
    if started.get("replay") is True:
        return started
    completed = store.complete_stage(
        "TEST_MYBEE_008",
        stage_semantic_hash=str(started["stage_semantic_hash"]),
        terminal_status="PASSED",
        authoritative_resource_refs={
            "release_set": str(evidence["release_set_digest"]),
            "runtime_image": str(evidence["ae_runtime_image_id"]),
        },
        resource_versions={
            "migration_count": int(evidence["migration_count"]),
            "screenshot_count": int(evidence["screenshot_count"]),
        },
        authority_receipt_refs={
            "provider_revision": str(evidence["provider_model_revision"]),
            "source_revision": str(evidence["source_revision"]),
        },
        result_hashes={
            "operational_evidence": str(evidence["evidence_hash"]),
            "screen_manifest": str(evidence["screen_manifest_hash"]),
            "resilience_matrix": str(evidence["resilience_matrix_hash"]),
        },
        evidence_manifest_ref=evidence_manifest_ref,
    )
    replay = store.begin_stage(
        "TEST_MYBEE_008",
        stage_semantics=semantics,
        tenant_id=tenant_id,
        actor_aliases=actor_aliases,
    )
    if replay.get("replay") is not True:
        raise OperationalClosureError("TEST_MYBEE_008 exact replay was not admitted")
    return completed


def _collect_check_values(value: Any, path: str = "") -> list[tuple[str, bool]]:
    found: list[tuple[str, bool]] = []
    if isinstance(value, Mapping):
        for key, item in value.items():
            child = f"{path}.{key}" if path else str(key)
            if key == "checks" and isinstance(item, Mapping):
                found.extend(
                    (f"{child}.{name}", passed)
                    for name, passed in item.items()
                    if isinstance(passed, bool)
                )
            found.extend(_collect_check_values(item, child))
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for index, item in enumerate(value):
            found.extend(_collect_check_values(item, f"{path}[{index}]"))
    return found


def _values_for_key(value: Any, wanted: str) -> list[Any]:
    found: list[Any] = []
    if isinstance(value, Mapping):
        for key, item in value.items():
            if key == wanted:
                found.append(item)
            found.extend(_values_for_key(item, wanted))
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for item in value:
            found.extend(_values_for_key(item, wanted))
    return found


def _true_disclosure_paths(value: Any, path: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(value, Mapping):
        for key, item in value.items():
            child = f"{path}.{key}" if path else str(key)
            if key in _DISCLOSURE_FLAGS and item is True:
                found.append(child)
            found.extend(_true_disclosure_paths(item, child))
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for index, item in enumerate(value):
            found.extend(_true_disclosure_paths(item, f"{path}[{index}]"))
    return found


def _counts_are_zero(value: Mapping[str, Any]) -> bool:
    return bool(value) and all(
        isinstance(count, int) and not isinstance(count, bool) and count == 0
        for count in value.values()
    )


def _is_hash_ref(value: Any) -> bool:
    text = str(value or "")
    return len(text) == 71 and text.startswith("sha256:") and all(
        char in "0123456789abcdef" for char in text[7:]
    )


def _source_revision(root: Path) -> str:
    completed = subprocess.run(
        ("git", "rev-parse", "HEAD"),
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _source_admission(root: Path) -> dict[str, Any]:
    required = (
        root / "scripts/deployment/run_mybee_w80_ca00q7a_project_pnl.py",
        root / "scripts/quality/run_quality_gate.sh",
        root / "tests/test_oa_mybee_w80_ca00m3_tenant_user_administration.py",
        root / "tests/test_nex_eos_mybee_w80_ca00g1_business_proposal_persistence.py",
        root / "tests/test_nex_wc_p7_s3_coordination.py",
        root / "tests/test_nex_eos_mybee_w80_ca00j3_non_financial_document.py",
        root / "tests/test_ae_mybee_w70_cp_m1_e2e_fx_01b6b4_postgres.py",
        root / "tests/test_nex_eos_mybee_posting_replay_pg.py",
        root / "tests/test_nex_wc_mybee_w80_ca00q5b_accounting_claim.py",
        root / "tests/test_nex_platform_p8_s84_trust_authorization_revocation.py",
        root / "tests/test_nex_eos_mybee_w80_ca00t4_wc_routing.py",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise OperationalClosureError(
            "CA00Q.8 source artifacts are missing: " + ",".join(missing)
        )
    marker_contracts = {
        required[2]: "revoked_session_count",
        required[3]: "BUSINESS_PROPOSAL_VERSION_CONFLICT",
        required[4]: "stale_versions_duplicate_claim_and_tenant_scope_fail_closed",
        required[5]: "EA_DOCUMENT_FORBIDDEN",
        required[6]: "test_actual_postgres_two_wait_restart_ack_loss",
        required[7]: "test_actual_postgres_replay_race_conflict",
        required[8]: "test_postgres_concurrent_claim_and_restart_projection",
        required[9]: "test_approval_authority_revoked_before_decision",
        required[10]: "test_ca00t4_wc_ack_loss_replay",
    }
    absent = [
        f"{path.relative_to(root)}:{marker}"
        for path, marker in marker_contracts.items()
        if marker not in path.read_text(encoding="utf-8")
    ]
    if absent:
        raise OperationalClosureError(
            "CA00Q.8 denial regressions are missing: " + ",".join(absent)
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "slice": "W80-CA00Q.8",
        "source_admitted": True,
        "stateful_parent": "W80-CA00Q",
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": True,
        "exact_head_full_gate_required": True,
        "canonical_full_gate_profile": "ca00i7",
        "new_product_runtime_branch_added": False,
        "database_migration_added": False,
        "new_queue_or_table_added": False,
        "secret_included": False,
        "contact_values_included": False,
        "raw_prompt_included": False,
    }


def summary_line(result: Mapping[str, Any]) -> str:
    return " ".join(
        (
            "mybee_w80_ca00q8_operational_closure="
            + str(result["status"]).lower(),
            "actual_postgres=" + str(bool(result.get("actual_test_postgres"))).lower(),
            "actual_playwright=" + str(bool(result.get("actual_playwright"))).lower(),
            "zero_residue=" + str(bool(result.get("zero_residue"))).lower(),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run W80-CA00Q.8 protected operational closure."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_operational_closure(execute=args.execute)
    print(
        summary_line(result)
        if args.summary
        else json.dumps(result, indent=2, sort_keys=True, default=str)
    )
    return 0 if result.get("status") in {"SOURCE_ADMITTED", "PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
