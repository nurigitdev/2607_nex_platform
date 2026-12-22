from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/quality"))

import run_mybee_w80_ca00za1_owner_boundary_audit as audit


def test_pre_bootstrap_owner_boundary_is_source_backed_and_complete() -> None:
    result = audit.run_audit()

    assert result["status"] == "PASS"
    assert result["activation_state"] in {"PRE_BOOTSTRAP", "ACTIVE"}
    assert result["issues"] == []
    assert all(result["checks"].values())
    assert result["target_owner_service"]["default_port"] == 8109
    assert result["target_owner_service"]["background_processes"] == []
    assert result["receipt_hash"].startswith("sha256:")


def test_historical_eight_owner_inventory_remains_immutable() -> None:
    inventory = audit._read_json(ROOT / audit.INVENTORY_PATH)
    historical = audit._read_json(ROOT / audit.HISTORICAL_INVENTORY_PATH)

    assert inventory["historical_baseline"]["owner_service_count"] == 8
    assert inventory["historical_baseline"]["mutation_policy"] == (
        "PRESERVE_IMMUTABLE"
    )
    assert len(historical["owner_services"]) == 8
    assert all(item["service_id"] != "nex-hr" for item in historical["owner_services"])


def test_partial_owner_service_promotion_fails_closed() -> None:
    inventory = audit._read_json(ROOT / audit.INVENTORY_PATH)
    facts = audit.collect_source_facts()
    partial = copy.deepcopy(facts)
    partial["activation_state"] = "PARTIAL"
    partial["activation_markers"]["service_package"] = True

    issues = audit.validate_inventory(inventory, partial)

    assert "activation:partial_owner_service_promotion" in issues


def test_active_service_spec_must_match_frozen_identity() -> None:
    inventory = audit._read_json(ROOT / audit.INVENTORY_PATH)
    facts = audit.collect_source_facts()
    active = copy.deepcopy(facts)
    active["activation_state"] = "ACTIVE"
    active["service_spec"] = {
        "service_id": "nex-hr",
        "package_name": "nex_hr",
        "display_name": "NeX Human Resources",
        "default_port": 9999,
        "database_env": "NEX_HR_DATABASE_URL",
    }
    active["runtime_service_ids"] = [*facts["historical_owner_ids"], "nex-hr"]
    active["metadata_owner_ids"] = [*facts["historical_owner_ids"], "nex-hr"]

    issues = audit.validate_inventory(inventory, active)

    assert "activation:service_spec_mismatch" in issues


def test_privacy_and_existing_approval_effect_boundaries_are_disjoint() -> None:
    inventory = audit._read_json(ROOT / audit.INVENTORY_PATH)

    privacy = inventory["privacy"]
    assert not set(privacy["restricted"]) & set(privacy["stage_b_projection"])
    assert {
        "raw_access_timestamp",
        "leave_reason",
        "employee_level_capacity",
    } <= set(privacy["ordinary_log_exclusions"])
    assert {
        item["operation_id"] for item in inventory["electronic_approval_effects"]
    } == {
        "HR.LEAVE.REQUEST",
        "HR.ATTENDANCE.ADJUST",
        "HR.DIRECT_ATTENDANCE.REQUEST",
        "HR.FLEXIBLE_SCHEDULE.REQUEST",
    }


def test_cli_writes_stable_receipt(tmp_path: Path, capsys) -> None:
    output = tmp_path / "owner-boundary.json"

    assert audit.main(["--summary", "--output", str(output)]) == 0
    assert "owner_boundary=pass" in capsys.readouterr().out
    assert audit._read_json(output)["status"] == "PASS"
