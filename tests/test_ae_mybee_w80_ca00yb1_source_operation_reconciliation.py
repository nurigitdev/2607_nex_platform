from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/quality"))

import run_mybee_w80_ca00yb1_source_operation_reconciliation as audit


def test_source_operation_reconciliation_passes_exact_head() -> None:
    result = audit.run_audit()

    assert result["status"] == "PASS"
    assert result["issues"] == []
    assert len(result["operation_states"]) == 8
    assert result["decisions"] == {
        "new_tables": False,
        "new_submission_columns": False,
        "focused_index_migration": True,
        "new_process_worker_queue_or_image": False,
        "next_slice": "W80-CA00Y-B.2",
    }


def test_submission_authority_is_revision_scoped_approval_case() -> None:
    result = audit.run_audit()
    proposal = result["submission_authority"]["business_proposal"]
    voucher = result["submission_authority"]["voucher"]

    assert proposal["purpose"] == "DOCUMENT_SIGNOFF"
    assert proposal["subject_ref_prefix"] == "mybee.business-proposal:"
    assert voucher["purpose"] == "ACCOUNTING_POSTING"
    assert voucher["subject_ref_prefix"] == "eos.voucher-candidate:"
    assert (
        proposal["submitted_at_field"] == voucher["submitted_at_field"] == "created_at"
    )


def test_contract_rejects_browser_authority_and_n_plus_one() -> None:
    contract = json.loads((ROOT / audit.CONTRACT_PATH).read_text(encoding="utf-8"))

    assert (
        contract["organization_selector_contract"]["browser_or_model_trusted_fields"]
        == []
    )
    assert contract["query_contract"]["set_based_owner_query_required"] is True
    assert contract["query_contract"]["n_plus_one_self_queries_allowed"] is False
    assert (
        contract["authorization_contract"]["historical_authority_revival_allowed"]
        is False
    )


def test_operation_inventory_detects_drift(tmp_path: Path) -> None:
    contract = json.loads((ROOT / audit.CONTRACT_PATH).read_text(encoding="utf-8"))
    drifted = copy.deepcopy(contract)
    drifted["operation_family"] = drifted["operation_family"][:-1]
    path = tmp_path / audit.CONTRACT_PATH
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(drifted), encoding="utf-8")

    for source in (
        audit.STAGE_A_PATH,
        audit.TEMPORAL_PROJECT_PATH,
        audit.ORGANIZATION_HISTORY_PATH,
        audit.ORGANIZATION_AUTH_PATH,
        audit.PROPOSAL_API_PATH,
        audit.PROPOSAL_PATH,
        audit.VOUCHER_API_PATH,
        audit.VOUCHER_PATH,
        audit.SCOPED_APPROVAL_PATH,
        audit.OPERATION_NAMES_PATH,
        audit.REGISTRY_PATH,
        audit.ACTIVATION_PATH,
    ):
        target = tmp_path / source
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / source).read_bytes())
    for migration_dir in (audit.EOS_MIGRATIONS, audit.OA_MIGRATIONS):
        target_dir = tmp_path / migration_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        for source in (ROOT / migration_dir).glob("*.sql"):
            (target_dir / source.name).write_bytes(source.read_bytes())

    result = audit.run_audit(tmp_path)
    assert result["status"] == "FAIL"
    assert "operation_family_exact" in result["issues"]


def test_summary_is_stable() -> None:
    result = audit.run_audit()
    assert audit.summary_line(result) == (
        "mybee_w80_ca00yb1_source_operation_reconciliation=pass "
        "operations=8 "
        f"eos_head={audit._migration_head(ROOT / audit.EOS_MIGRATIONS)} "
        f"oa_head={audit._migration_head(ROOT / audit.OA_MIGRATIONS)} issues=0"
    )


def test_migration_and_json_helpers_fail_closed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="migration inventory is empty"):
        audit._migration_head(tmp_path)

    document = tmp_path / "array.json"
    document.write_text("[]", encoding="utf-8")
    with pytest.raises(TypeError, match="must be an object"):
        audit._json(document)


def test_cli_writes_the_exact_head_receipt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "nested/receipt.json"
    assert audit.main(("--output", str(output), "--summary")) == 0
    receipt = json.loads(output.read_text(encoding="utf-8"))
    assert receipt["status"] == "PASS"
    assert receipt["slice"] == "W80-CA00Y-B.1"
    assert "source_operation_reconciliation=pass" in capsys.readouterr().out
