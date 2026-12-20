from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/quality"))

import run_mybee_w80_ca00wa1_temporal_contract_audit as audit


def test_temporal_contract_audit_freezes_source_backed_entry_decisions() -> None:
    result = audit.run_audit()
    eos_head = audit._migration_head(ROOT / audit.EOS_MIGRATIONS)
    oa_head = audit._migration_head(ROOT / audit.OA_MIGRATIONS)

    assert result["status"] == "PASS"
    assert result["issues"] == []
    assert result["migration_heads"] == {
        "nex-eos": eos_head,
        "nex-oa": oa_head,
    }
    assert all(result["checks"].values())
    assert result["decisions"] == {
        "eos_membership_history": "ADDITIVE_MIGRATION_REQUIRED",
        "oa_history_store": "REUSE_ENTITLEMENT_INBOX",
        "project_lifecycle_history": "REUSE_DURABLE_OUTBOX_PAYLOAD",
        "historical_authorization": "FRESH_AUTHORITY_PLUS_HISTORY",
        "runtime_changed": False,
        "nsl_changed": False,
        "new_process_worker_or_queue": False,
        "next_slice": "W80-CA00W-A.2",
    }


def test_temporal_contract_forbids_model_or_browser_authority() -> None:
    contract = json.loads((ROOT / audit.CONTRACT_PATH).read_text(encoding="utf-8"))

    request = contract["historical_decision_request_contract"]
    assert request["server_bound_fields"] == ["tenant_id", "subject_id"]
    assert request["browser_or_model_authority_fields"] == []
    assert contract["temporal_contract"]["historical_write_allowed"] is False
    assert "MODEL_SUPPLIED_SUBJECT" in contract["prohibited_shortcuts"]
    assert "HISTORICAL_TOKEN_REUSE" in contract["prohibited_shortcuts"]


def test_retention_delete_pattern_detects_product_cleanup_drift(tmp_path: Path) -> None:
    for relative in ("services", "scripts", "database"):
        (tmp_path / relative).mkdir()
    bad = tmp_path / "services" / "cleanup.py"
    bad.write_text(
        "cursor.execute('DELETE FROM oa_project_entitlement_inbox')\n",
        encoding="utf-8",
    )

    assert audit._retention_delete_hits(tmp_path) == ["services/cleanup.py"]


def test_summary_and_report_are_stable(tmp_path: Path, capsys) -> None:
    result = audit.run_audit()
    eos_head = audit._migration_head(ROOT / audit.EOS_MIGRATIONS)
    oa_head = audit._migration_head(ROOT / audit.OA_MIGRATIONS)
    assert audit.summary_line(result) == (
        "mybee_w80_ca00wa1_temporal_contract_audit=pass "
        f"eos_head={eos_head} "
        f"oa_head={oa_head} issues=0"
    )

    output = tmp_path / "temporal-contract-audit.json"
    assert audit.main(["--summary", "--output", str(output)]) == 0
    assert "temporal_contract_audit=pass" in capsys.readouterr().out
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "PASS"
