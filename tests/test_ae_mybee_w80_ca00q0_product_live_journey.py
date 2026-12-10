from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/_shared"))
sys.path.insert(0, str(ROOT / "scripts/deployment"))

from mybee_product_live_journey import (
    CANONICAL_STAGES,
    CHECKPOINT_ROOT_ENV,
    INITIAL_PASSWORD_FILE_ENV,
    PROFILE_FILE_ENV,
    ProductLiveJourneyCheckpointStore,
    ProductLiveJourneyError,
    admit_live_profile,
    validate_profile_contract,
)

SCRIPT = ROOT / "scripts/deployment/run_mybee_w80_ca00q_product_live_journey.py"
SPEC = importlib.util.spec_from_file_location("w80_ca00q_product_live_journey", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)

SCHEMA = ROOT / "contracts/schemas/common/mybee_product_live_profile.v1.schema.json"
EXAMPLE = ROOT / "contracts/examples/common/mybee_product_live_profile.synthetic.json"
NEGATIVE = ROOT / (
    "contracts/tests/negative/common/mybee_product_live_profile.secret_leak.json"
)


def _protected_inputs(
    tmp_path: Path, *, tenant_id: str = "TST0"
) -> tuple[dict[str, str], str]:
    profile = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    profile["tenant"]["tenant_id"] = tenant_id
    profile_path = tmp_path / "profile.json"
    profile_path.write_text(json.dumps(profile), encoding="utf-8")
    profile_path.chmod(0o600)
    password = "synthetic-protected-password!"
    password_path = tmp_path / "initial-password"
    password_path.write_text(password + "\n", encoding="utf-8")
    password_path.chmod(0o600)
    return {
        PROFILE_FILE_ENV: str(profile_path),
        INITIAL_PASSWORD_FILE_ENV: str(password_path),
    }, password


def _store(tmp_path: Path) -> ProductLiveJourneyCheckpointStore:
    return ProductLiveJourneyCheckpointStore(
        tmp_path / "checkpoints",
        run_id="ca00q-test-run-001",
        scenario_manifest_hash="sha256:" + "a" * 64,
        observed_at="2026-12-07T00:00:00Z",
    )


def _pass_stage(
    store: ProductLiveJourneyCheckpointStore, stage_id: str
) -> dict[str, object]:
    started = store.begin_stage(
        stage_id,
        stage_semantics={"operation": stage_id.lower()},
        tenant_id="VO00",
        actor_aliases=("requester",),
        observed_at="2026-12-07T00:00:00Z",
    )
    return store.complete_stage(
        stage_id,
        stage_semantic_hash=str(started["stage_semantic_hash"]),
        terminal_status="PASSED",
        authoritative_resource_refs={"aggregate": f"ref:{stage_id.lower()}"},
        resource_versions={"aggregate": 1},
        authority_receipt_refs={"oa": "receipt:oa"},
        result_hashes={"result": "sha256:" + "b" * 64},
        evidence_manifest_ref=f"evidence/{stage_id.lower()}/manifest.json",
        observed_at="2026-12-07T00:01:00Z",
    )


def test_profile_contract_admits_synthetic_and_rejects_secret_example() -> None:
    result = validate_profile_contract(
        schema_path=SCHEMA, example_path=EXAMPLE, negative_path=NEGATIVE
    )

    assert result["schema_version"] == "mybee_product_live_profile.v1"
    assert result["example_hash"].startswith("sha256:")
    assert result["negative_example_rejected"] is True


def test_source_admission_freezes_eight_stages_and_seed_boundary() -> None:
    result = runner.run_source_admission({}, execute=False)

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["slice"] == "W80-CA00Q.0"
    assert result["canonical_stage_ids"] == list(CANONICAL_STAGES)
    assert result["legacy_business_seed_helpers"] == [
        "_seed_business_master",
        "_seed_existing_subject_credential",
    ]
    assert result["legacy_seed_evidence_admissible"] is False
    assert result["direct_business_database_writes_admissible"] is False
    assert result["product_scenario_residue"] == []
    assert result["business_mutation_performed"] is False


def test_protected_profile_admission_redacts_secret_and_contact_values(
    tmp_path: Path,
) -> None:
    environ, password = _protected_inputs(tmp_path)

    admitted = admit_live_profile(
        environ, schema_path=SCHEMA, expected_tenant_id="TST0"
    )
    receipt = admitted.receipt()

    assert admitted.initial_password == password
    assert receipt["profile_hash"].startswith("sha256:")
    assert receipt["tenant_id"] == "TST0"
    assert receipt["secret_included"] is False
    assert receipt["contact_values_included"] is False
    serialized = json.dumps(receipt)
    assert password not in serialized
    assert "requester@example.invalid" not in serialized


@pytest.mark.parametrize("mode", (0o604, 0o640, 0o644))
def test_profile_admission_rejects_group_or_other_readable_files(
    tmp_path: Path, mode: int
) -> None:
    environ, _ = _protected_inputs(tmp_path)
    Path(environ[PROFILE_FILE_ENV]).chmod(mode)

    with pytest.raises(ProductLiveJourneyError) as caught:
        admit_live_profile(environ, schema_path=SCHEMA)

    assert caught.value.error_code == "mybee_live_profile.protected_file_permissions"


def test_profile_admission_rejects_symlink_and_tenant_drift(tmp_path: Path) -> None:
    environ, _ = _protected_inputs(tmp_path)
    target = Path(environ[PROFILE_FILE_ENV])
    link = tmp_path / "profile-link.json"
    link.symlink_to(target)
    environ[PROFILE_FILE_ENV] = str(link)
    with pytest.raises(ProductLiveJourneyError) as linked:
        admit_live_profile(environ, schema_path=SCHEMA)
    assert linked.value.error_code == "mybee_live_profile.protected_file_invalid"

    environ[PROFILE_FILE_ENV] = str(target)
    with pytest.raises(ProductLiveJourneyError) as mismatch:
        admit_live_profile(environ, schema_path=SCHEMA, expected_tenant_id="VO00")
    assert mismatch.value.error_code == "mybee_live_profile.tenant_mismatch"


def test_profile_admission_requires_canonical_actor_inventory(tmp_path: Path) -> None:
    environ, _ = _protected_inputs(tmp_path)
    path = Path(environ[PROFILE_FILE_ENV])
    profile = json.loads(path.read_text(encoding="utf-8"))
    requester = next(
        actor for actor in profile["actors"] if actor["alias"] == "requester"
    )
    requester["alias"] = "requester_alt"
    path.write_text(json.dumps(profile), encoding="utf-8")
    path.chmod(0o600)

    with pytest.raises(ProductLiveJourneyError) as caught:
        admit_live_profile(environ, schema_path=SCHEMA)

    assert caught.value.error_code == "mybee_live_profile.actor_alias_missing"


def test_profile_admission_rejects_expense_outside_project_window(
    tmp_path: Path,
) -> None:
    environ, _ = _protected_inputs(tmp_path)
    path = Path(environ[PROFILE_FILE_ENV])
    profile = json.loads(path.read_text(encoding="utf-8"))
    profile["scenarios"]["expenses"]["dinner"]["expense_date"] = "2026-12-31"
    path.write_text(json.dumps(profile), encoding="utf-8")
    path.chmod(0o600)

    with pytest.raises(ProductLiveJourneyError) as caught:
        admit_live_profile(environ, schema_path=SCHEMA)

    assert (
        caught.value.error_code == "mybee_live_profile.expense_outside_project_window"
    )


def test_profile_admission_rejects_source_and_settlement_conflict(
    tmp_path: Path,
) -> None:
    environ, _ = _protected_inputs(tmp_path)
    path = Path(environ[PROFILE_FILE_ENV])
    profile = json.loads(path.read_text(encoding="utf-8"))
    profile["scenarios"]["expenses"]["dinner"][
        "settlement_method"
    ] = "PERSONAL_REIMBURSEMENT"
    path.write_text(json.dumps(profile), encoding="utf-8")
    path.chmod(0o600)

    with pytest.raises(ProductLiveJourneyError) as caught:
        admit_live_profile(environ, schema_path=SCHEMA)

    assert caught.value.error_code == "mybee_live_profile.expense_semantics_conflict"


def test_checkpoint_store_persists_pass_and_exact_replay(tmp_path: Path) -> None:
    store = _store(tmp_path)
    started = store.begin_stage(
        "TEST_MYBEE_001",
        stage_semantics={"operation": "tenant-provision"},
        tenant_id="VO00",
        actor_aliases=("tenant_admin", "ceo"),
        observed_at="2026-12-07T00:00:00Z",
    )
    completed = store.complete_stage(
        "TEST_MYBEE_001",
        stage_semantic_hash=started["stage_semantic_hash"],
        terminal_status="PASSED",
        authoritative_resource_refs={"tenant": "tenant:VO00"},
        resource_versions={"tenant": 1},
        authority_receipt_refs={"oa": "receipt:oa-001"},
        result_hashes={"provisioning": "sha256:" + "b" * 64},
        evidence_manifest_ref="evidence/test_mybee_001/manifest.json",
        observed_at="2026-12-07T00:01:00Z",
    )
    replay = store.begin_stage(
        "TEST_MYBEE_001",
        stage_semantics={"operation": "tenant-provision"},
        tenant_id="VO00",
        actor_aliases=("ceo", "tenant_admin"),
    )

    assert completed["terminal_status"] == "PASSED"
    assert replay["replay"] is True
    assert store.summary()["stages"]["TEST_MYBEE_001"] == "PASSED"
    assert (
        tmp_path / "checkpoints/ca00q-test-run-001/run.json"
    ).stat().st_mode & 0o777 == 0o600
    assert (
        tmp_path / "checkpoints/ca00q-test-run-001/TEST_MYBEE_001.json"
    ).stat().st_mode & 0o777 == 0o600


def test_checkpoint_store_enforces_order_and_semantic_identity(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(ProductLiveJourneyError) as predecessor:
        store.begin_stage(
            "TEST_MYBEE_002",
            stage_semantics={"operation": "project"},
            tenant_id="VO00",
            actor_aliases=("requester",),
        )
    assert (
        predecessor.value.error_code == "mybee_live_checkpoint.predecessor_incomplete"
    )

    _pass_stage(store, "TEST_MYBEE_001")
    store.begin_stage(
        "TEST_MYBEE_002",
        stage_semantics={"operation": "project"},
        tenant_id="VO00",
        actor_aliases=("requester",),
    )
    with pytest.raises(ProductLiveJourneyError) as conflict:
        store.begin_stage(
            "TEST_MYBEE_002",
            stage_semantics={"operation": "different-project"},
            tenant_id="VO00",
            actor_aliases=("requester",),
        )
    assert conflict.value.error_code == "mybee_live_checkpoint.stage_conflict"


def test_checkpoint_store_retries_only_retryable_failure(tmp_path: Path) -> None:
    store = _store(tmp_path)
    started = store.begin_stage(
        "TEST_MYBEE_001",
        stage_semantics={"operation": "tenant-provision"},
        tenant_id="VO00",
        actor_aliases=("tenant_admin",),
    )
    failed = store.complete_stage(
        "TEST_MYBEE_001",
        stage_semantic_hash=started["stage_semantic_hash"],
        terminal_status="FAILED_RETRYABLE",
        result_hashes={"failure": "sha256:" + "c" * 64},
    )
    retried = store.begin_stage(
        "TEST_MYBEE_001",
        stage_semantics={"operation": "tenant-provision"},
        tenant_id="VO00",
        actor_aliases=("tenant_admin",),
    )

    assert failed["terminal_status"] == "FAILED_RETRYABLE"
    assert retried["terminal_status"] == "RUNNING"
    assert retried["attempt"] == 2

    store.complete_stage(
        "TEST_MYBEE_001",
        stage_semantic_hash=retried["stage_semantic_hash"],
        terminal_status="FAILED_TERMINAL",
    )
    with pytest.raises(ProductLiveJourneyError) as terminal:
        store.begin_stage(
            "TEST_MYBEE_001",
            stage_semantics={"operation": "tenant-provision"},
            tenant_id="VO00",
            actor_aliases=("tenant_admin",),
        )
    assert terminal.value.error_code == "mybee_live_checkpoint.terminal_stage"


@pytest.mark.parametrize(
    "private_value",
    (
        {"password": "never"},
        {"contact": {"email": "private@example.invalid"}},
        {"provider": {"service_token": "never"}},
        {"storage": {"private_object_ref": "never"}},
    ),
)
def test_checkpoint_store_rejects_private_receipt_fields(
    tmp_path: Path, private_value: dict[str, object]
) -> None:
    store = _store(tmp_path)
    started = store.begin_stage(
        "TEST_MYBEE_001",
        stage_semantics={"operation": "tenant-provision"},
        tenant_id="VO00",
        actor_aliases=("tenant_admin",),
    )
    with pytest.raises(ProductLiveJourneyError) as caught:
        store.complete_stage(
            "TEST_MYBEE_001",
            stage_semantic_hash=started["stage_semantic_hash"],
            terminal_status="PASSED",
            authoritative_resource_refs=private_value,
        )
    assert caught.value.error_code == "mybee_live_checkpoint.private_field_forbidden"


def test_executable_admission_initializes_empty_store_without_mutation(
    tmp_path: Path,
) -> None:
    environ, password = _protected_inputs(tmp_path, tenant_id="VO00")
    environ.update(
        {
            runner.EXECUTION_ENV: "1",
            runner.RUN_ID_ENV: "ca00q-live-001",
            CHECKPOINT_ROOT_ENV: str(tmp_path / "checkpoints"),
        }
    )

    result = runner.run_source_admission(environ, execute=True)

    assert result["status"] == "ADMISSION_READY"
    assert result["profile"]["tenant_id"] == "VO00"
    assert result["checkpoint"]["stages"] == {stage: None for stage in CANONICAL_STAGES}
    assert result["business_mutation_performed"] is False
    assert password not in json.dumps(result)


def test_executable_admission_fails_closed_without_checkpoint_root(
    tmp_path: Path,
) -> None:
    environ, _ = _protected_inputs(tmp_path, tenant_id="VO00")
    environ.update({runner.EXECUTION_ENV: "1", runner.RUN_ID_ENV: "ca00q-live-001"})

    result = runner.run_source_admission(environ, execute=True)

    assert result["status"] == "FAIL"
    assert result["error_code"] == "mybee_live_checkpoint.root_required"
    assert result["business_mutation_performed"] is False


def test_summary_reports_only_source_admission_facts() -> None:
    result = runner.run_source_admission({}, execute=False)

    assert runner.summary_line(result) == (
        "mybee_w80_ca00q0_source_admission=source_admitted "
        "stages=8 legacy_seed_admissible=false business_mutation=false"
    )
