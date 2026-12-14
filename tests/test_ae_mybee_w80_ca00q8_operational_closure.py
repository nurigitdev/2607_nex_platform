from __future__ import annotations

from pathlib import Path
from subprocess import CompletedProcess

import pytest
import run_mybee_w80_ca00q8_operational_closure as journey
from mybee_product_live_journey import (
    CANONICAL_STAGES,
    ProductLiveJourneyCheckpointStore,
)
from nex_runtime.canonical_generation_binding import CANONICAL_GENERATION_BINDING
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref


def _predecessor() -> dict:
    required_checks = {name: True for name in journey._REQUIRED_LIVE_CHECKS}
    return {
        "status": "PASS",
        "actual_compose": True,
        "actual_openbao": True,
        "actual_playwright": True,
        "actual_postgres": True,
        "actual_rustfs": True,
        "actual_test_postgres": True,
        "release_set_digest": "sha256:" + "a" * 64,
        "ae_runtime_image_id": "sha256:" + "b" * 64,
        "screenshot_count": 2,
        "zero_residue": True,
        "pre_activation_queue_counts": {
            "ae_runtime_jobs": 0,
            "wc_delivery_rows": 0,
            "eos_outbox_rows": 0,
        },
        "post_restart_queue_counts": {
            "ae_runtime_jobs": 0,
            "wc_delivery_rows": 0,
            "eos_outbox_rows": 0,
        },
        "database_isolation": {
            "migration_count": 234,
            "cleanup": {"residue_count": 0, "zero_residue": True},
        },
        "post_restart_acceptance": {"status": "PASS"},
        "extended_acceptance": {
            "checks": required_checks,
            "provider_model_revision": CANONICAL_GENERATION_BINDING.model_revision,
            "secret_included": False,
            "contact_values_included": False,
            "raw_prompt_included": False,
        },
        "secret_included": False,
        "contact_values_included": False,
        "raw_prompt_included": False,
        "token_value_included": False,
    }


def _screen_manifest(tmp_path: Path) -> dict:
    directory = tmp_path / "screens"
    directory.mkdir()
    (directory / "01.png").write_bytes(b"first-png")
    (directory / "02.png").write_bytes(b"second-png")
    return journey._build_screen_manifest(directory, expected_count=2)


def _resilience() -> dict:
    checks = {
        "approval_event_ack_loss_recovered_once": True,
        "journal_outbox_ack_loss_reconciled": True,
        "atomic_claim_restart_projection": True,
        "fresh_claim_authority_revocation_denied": True,
        "approval_authority_revocation_zero_mutation": True,
        "finance_authority_revocation_zero_mutation": True,
        "reference_delivery_ack_loss_converged": True,
    }
    payload = {
        "schema_version": "mybee_w80_ca00u8_resilience_matrix.v1",
        "status": "PASS",
        "source_revision": "c" * 40,
        "actual_postgres": True,
        "test_nodes": list(journey._RESILIENCE_TEST_NODES),
        "checks": checks,
        "output_hash": semantic_sha256_hash_ref("passed"),
        "secret_included": False,
        "contact_values_included": False,
        "raw_prompt_included": False,
    }
    return {**payload, "receipt_hash": semantic_sha256_hash_ref(payload)}


def test_q8_source_admission_freezes_operational_and_full_gate_boundary():
    admitted = journey.run_operational_closure({}, execute=False)

    assert admitted["status"] == "SOURCE_ADMITTED"
    assert admitted["slice"] == "W80-CA00Q.8"
    assert admitted["canonical_full_gate_profile"] == "ca00i7"
    assert admitted["exact_head_full_gate_required"] is True
    assert admitted["database_migration_added"] is False
    assert admitted["new_queue_or_table_added"] is False


def test_q8_installed_runner_admits_the_parent_v2_profile_contract():
    source = Path(journey.__file__).read_text(encoding="utf-8")

    assert "mybee_product_live_profile.v2.schema.json" in source
    assert "mybee_product_live_profile.v1.schema.json" not in source


def test_q8_hashes_every_protected_screenshot(tmp_path):
    manifest = _screen_manifest(tmp_path)

    assert manifest["capture_count"] == 2
    assert manifest["manifest_hash"].startswith("sha256:")
    assert all(item["sha256"].startswith("sha256:") for item in manifest["captures"])

    with pytest.raises(journey.OperationalClosureError, match="inventory mismatch"):
        journey._build_screen_manifest(tmp_path / "screens", expected_count=3)


def test_q8_operational_evidence_admits_quiescent_restart_and_denial_matrix(tmp_path):
    evidence = journey._build_operational_evidence(
        _predecessor(),
        screen_manifest=_screen_manifest(tmp_path),
        source_revision="c" * 40,
        resilience=_resilience(),
    )

    assert evidence["status"] == "PASS"
    assert evidence["nested_check_count"] == len(journey._REQUIRED_LIVE_CHECKS)
    assert evidence["checks"]["post_restart_queues_empty"] is True
    assert evidence["checks"]["privacy_flags_clear"] is True
    assert evidence["provider_model_revision"] == CANONICAL_GENERATION_BINDING.model_revision


@pytest.mark.parametrize(
    ("mutator", "failed_check"),
    (
        (
            lambda value: value["post_restart_queue_counts"].__setitem__(
                "ae_runtime_jobs", 1
            ),
            "post_restart_queues_empty",
        ),
        (
            lambda value: value["extended_acceptance"]["checks"].__setitem__(
                "checkpoint_exact_replay", False
            ),
            "all_nested_checks_pass",
        ),
        (
            lambda value: value["extended_acceptance"].__setitem__(
                "secret_included", True
            ),
            "privacy_flags_clear",
        ),
        (
            lambda value: value["extended_acceptance"].__setitem__(
                "provider_model_revision", "hf:wrong"
            ),
            "canonical_generation_revision_observed",
        ),
    ),
)
def test_q8_operational_evidence_fails_closed(tmp_path, mutator, failed_check):
    predecessor = _predecessor()
    mutator(predecessor)

    with pytest.raises(journey.OperationalClosureError, match=failed_check):
        journey._build_operational_evidence(
            predecessor,
            screen_manifest=_screen_manifest(tmp_path),
            source_revision="c" * 40,
            resilience=_resilience(),
        )


def test_q8_resilience_matrix_binds_exact_nodes_and_source(
    monkeypatch, tmp_path
) -> None:
    captured = {}

    def completed(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return CompletedProcess(command, 0, stdout="7 passed\n", stderr="")

    monkeypatch.setattr(journey.subprocess, "run", completed)
    receipt = journey._run_resilience_matrix(
        {"NEX_WC_TEST_DATABASE_URL": "redacted"},
        root=tmp_path,
        source_revision="c" * 40,
        report_path=tmp_path / "resilience.json",
    )

    assert receipt["status"] == "PASS"
    assert receipt["actual_postgres"] is True
    assert set(receipt["test_nodes"]) == set(journey._RESILIENCE_TEST_NODES)
    assert receipt["receipt_hash"].startswith("sha256:")
    assert captured["command"][:4] == (
        journey.sys.executable,
        "-m",
        "pytest",
        "-q",
    )
    assert (
        captured["kwargs"]["env"][
            "NEX_AE_MYBEE_W70_CP_M1_01B6B4_POSTGRES_SMOKE"
        ]
        == "1"
    )


def test_q8_resilience_matrix_fails_closed(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        journey.subprocess,
        "run",
        lambda command, **kwargs: CompletedProcess(
            command, 1, stdout="failed\n", stderr="contract drift\n"
        ),
    )

    with pytest.raises(journey.OperationalClosureError, match="resilience matrix"):
        journey._run_resilience_matrix(
            {},
            root=tmp_path,
            source_revision="c" * 40,
            report_path=tmp_path / "resilience.json",
        )


def test_q8_checkpoint_requires_all_predecessors_and_is_exactly_replayable(tmp_path):
    store = ProductLiveJourneyCheckpointStore(
        tmp_path / "checkpoint",
        run_id="q8-run",
        scenario_manifest_hash="sha256:" + "d" * 64,
    )
    for index, stage in enumerate(CANONICAL_STAGES[:-1], start=1):
        started = store.begin_stage(
            stage,
            stage_semantics={"sequence": index},
            tenant_id="VO00",
            actor_aliases=("requester",),
        )
        store.complete_stage(
            stage,
            stage_semantic_hash=started["stage_semantic_hash"],
            terminal_status="PASSED",
            result_hashes={"result": semantic_sha256_hash_ref({"stage": stage})},
        )
    evidence = journey._build_operational_evidence(
        _predecessor(),
        screen_manifest=_screen_manifest(tmp_path),
        source_revision="c" * 40,
        resilience=_resilience(),
    )

    completed = journey._complete_operational_checkpoint(
        store,
        evidence=evidence,
        tenant_id="VO00",
        actor_aliases=("tenant_admin", "requester"),
        evidence_manifest_ref="reports/deployment/q8.json",
    )
    replay = journey._complete_operational_checkpoint(
        store,
        evidence=evidence,
        tenant_id="VO00",
        actor_aliases=("tenant_admin", "requester"),
        evidence_manifest_ref="reports/deployment/q8.json",
    )

    assert completed["terminal_status"] == "PASSED"
    assert replay["replay"] is True
    assert set(store.summary()["stages"].values()) == {"PASSED"}


def test_q8_checkpoint_rejects_incomplete_predecessor(tmp_path):
    store = ProductLiveJourneyCheckpointStore(
        tmp_path / "checkpoint",
        run_id="q8-incomplete",
        scenario_manifest_hash="sha256:" + "d" * 64,
    )

    with pytest.raises(journey.OperationalClosureError, match="predecessors"):
        journey._complete_operational_checkpoint(
            store,
            evidence={
                "source_revision": "c" * 40,
                "release_set_digest": "sha256:" + "a" * 64,
                "ae_runtime_image_id": "sha256:" + "b" * 64,
                "provider_model_revision": CANONICAL_GENERATION_BINDING.model_revision,
                "evidence_hash": "sha256:" + "e" * 64,
                "screen_manifest_hash": "sha256:" + "f" * 64,
                "migration_count": 1,
                "screenshot_count": 1,
            },
            tenant_id="VO00",
            actor_aliases=("requester",),
            evidence_manifest_ref="reports/deployment/q8.json",
        )
