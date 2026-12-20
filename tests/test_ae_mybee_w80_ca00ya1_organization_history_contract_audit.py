from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/quality"))

import run_mybee_w80_ca00ya1_organization_history_contract_audit as audit


def test_organization_history_contract_audit_freezes_source_backed_boundary() -> None:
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
    assert result["writer_inventory"] == [
        "assign_membership",
        "assign_position",
        "create_org_unit",
        "create_position",
        "revise_org_unit",
        "transition_membership",
        "transition_position_assignment",
    ]
    assert result["decisions"]["next_slice"] == "W80-CA00Y-A.2"


def test_contract_separates_current_authority_and_historical_observation() -> None:
    contract = json.loads((ROOT / audit.CONTRACT_PATH).read_text(encoding="utf-8"))

    temporal = contract["temporal_contract"]
    receipt = contract["observation_receipt_contract"]
    assert temporal["authorization_time"] == "CURRENT_SERVER_TIME"
    assert temporal["historical_authority_revival_allowed"] is False
    assert receipt["authority_owner"] == "OA_CURRENT_AUTHORIZATION"
    assert receipt["organization_owner"] == "EOS_ORGANIZATION_HISTORY"
    assert receipt["bearer_grant"] is False
    assert receipt["write_allowed"] is False
    assert receipt["browser_or_model_authority_fields"] == []
    assert "FORMER_LEADER_AUTHORITY_REVIVAL" in contract["prohibited_shortcuts"]


def test_direct_product_mutation_audit_detects_bypass(tmp_path: Path) -> None:
    (tmp_path / "services" / "bad").mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "services" / "bad" / "writer.py").write_text(
        "EOS_ORG_MEMBERSHIP_TABLE.update().where(True)\n",
        encoding="utf-8",
    )

    assert audit._direct_product_mutation_hits(tmp_path) == [
        "services/bad/writer.py"
    ]


def test_migration_inventory_is_dynamic_and_summary_is_stable(
    tmp_path: Path, capsys
) -> None:
    result = audit.run_audit()
    eos_head = audit._migration_head(ROOT / audit.EOS_MIGRATIONS)
    oa_head = audit._migration_head(ROOT / audit.OA_MIGRATIONS)
    assert audit.summary_line(result) == (
        "mybee_w80_ca00ya1_organization_history_contract_audit=pass "
        f"eos_head={eos_head} "
        f"oa_head={oa_head} writers=7 issues=0"
    )

    output = tmp_path / "organization-history-contract-audit.json"
    assert audit.main(["--summary", "--output", str(output)]) == 0
    assert "organization_history_contract_audit=pass" in capsys.readouterr().out
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "PASS"


def test_migration_inventory_rejects_empty_directory(tmp_path: Path) -> None:
    try:
        audit._migration_head(tmp_path)
    except ValueError as exc:
        assert "migration inventory is empty" in str(exc)
    else:
        raise AssertionError("empty migration inventory must fail closed")
