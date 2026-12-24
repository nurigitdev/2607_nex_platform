from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/quality"))

import run_mybee_w80_ca00v1_operation_inventory as inventory
import yaml


def expected_owner_operation_count() -> int:
    document = yaml.safe_load((ROOT / inventory.OPENAPI_PATH).read_text())
    ids = [
        operation["operationId"]
        for methods in document["paths"].values()
        for method, operation in methods.items()
        if method
        in {"get", "post", "put", "patch", "delete", "head", "options", "trace"}
        and isinstance(operation, dict)
        and operation.get("operationId")
    ]
    assert len(ids) == len(set(ids))
    return len(ids)


def test_repository_inventory_freezes_exact_installed_and_activation_truth() -> None:
    result = inventory.run_inventory()

    assert result["status"] == "PASS"
    assert result["issues"] == []
    assert result["counts"] == {
        "protected_web_routes": 17,
        "feature_families": 18,
        "owner_service_openapi_operations": expected_owner_operation_count(),
        "finance_project_openapi_operations": 100,
        "frozen_w70_tools": 18,
        "current_canonical_tools": 19,
        "active_capabilities": 11,
    }
    assert result["active_without_w70_inventory"] == [
        {
            "canonical_operation_id": "FINANCE.PROJECT_PNL.RECONCILE",
            "admission_ref": (
                "contracts/admissions/nex_eos/"
                "w80_project_pnl_operation_admission.v1.json"
            ),
            "reason": "ADMITTED_AFTER_FROZEN_W70_TOOL_INVENTORY",
        }
    ]
    assert len({tuple(value) for value in result["active_sets"].values()}) == 1
    assert result["inventory_hash"].startswith("sha256:")
    assert result["decisions"] == {
        "frozen_w70_inventory_modified": False,
        "runtime_changed": False,
        "database_migration_required": False,
        "new_process_worker_or_queue": False,
        "next_slice": "W80-CA00V.2",
    }


def test_feature_inventory_covers_all_protected_routes_and_four_classes() -> None:
    result = inventory.run_inventory()
    features = result["feature_inventory"]

    represented_routes = {
        route for feature in features for route in feature["web_routes"]
    }
    assert represented_routes == inventory._protected_routes(ROOT)
    assert set(result["feature_class_counts"]) == inventory.EXECUTION_CLASSES
    assert all(
        feature["source_refs_exist"] and feature["operations_exist"]
        for feature in features
    )
    assert {
        operation_id
        for feature in features
        if feature["runtime_state"] == "NSL_ACTIVE"
        for operation_id in feature["canonical_operation_ids"]
    } == {
        "FINANCE.COST_ALLOCATION.RUN",
        "FINANCE.PROJECT_PNL.RECONCILE",
        "FINANCE.VOUCHER.APPROVE_AND_POST",
        "PROJECT.WORK_CODE_SET.GET",
    }


def test_current_canonical_matrix_distinguishes_descriptor_and_runtime_state() -> None:
    result = inventory.run_inventory()
    matrix = {
        item["canonical_operation_id"]: item
        for item in result["canonical_tool_matrix"]
    }

    assert matrix["FINANCE.COST_ALLOCATION.RUN"]["descriptor_state"] == "CANDIDATE"
    assert matrix["FINANCE.COST_ALLOCATION.RUN"]["runtime_state"] == "ACTIVE"
    assert matrix["FINANCE.PROJECT_PNL.GET"]["runtime_state"] == "ACTIVE"
    assert matrix["FINANCE.PROJECT_PNL.RECONCILE"] == {
        **matrix["FINANCE.PROJECT_PNL.RECONCILE"],
        "inventory_origin": "W80_EXTENSION",
        "descriptor_state": "POST_W70_ADMITTED",
        "runtime_state": "ACTIVE",
        "execution_class": "NSL_READ",
        "oa_action": "finance:report:read",
    }
    assert matrix["FINANCE.VOUCHER.APPROVE_AND_POST"][
        "idempotency_contract"
    ]["duplicate_behavior"] == "RETURN_ORIGINAL_RESULT"


def test_activation_lock_drift_fails_closed(monkeypatch) -> None:
    original_json = inventory._json

    def drifted_json(path: Path):
        value = original_json(path)
        if path.name == inventory.ACTIVATION_PATH.name:
            value = copy.deepcopy(value)
            value["runtime_selectable_capabilities"] = value[
                "runtime_selectable_capabilities"
            ][:-1]
        return value

    monkeypatch.setattr(inventory, "_json", drifted_json)
    result = inventory.run_inventory()

    assert result["status"] == "FAIL"
    assert result["checks"]["activation_authorities_are_identical"] is False
    assert "activation_authorities_are_identical" in result["issues"]


def test_feature_surface_drift_is_reported_without_runtime_mutation() -> None:
    surface = json.loads((ROOT / inventory.SURFACE_PATH).read_text(encoding="utf-8"))
    surface = copy.deepcopy(surface)
    feature = next(item for item in surface["feature_families"] if item["feature_id"] == "WORKSPACE.CHAT_AND_PROGRESS")
    feature["canonical_operation_ids"] = [
        "FINANCE.NOT_INSTALLED.GET"
    ]
    openapi = inventory._openapi_operations(
        inventory._yaml(ROOT / inventory.OPENAPI_PATH)
    )
    active = set(inventory.run_inventory()["active_sets"]["activation"])

    _, issues = inventory._feature_inventory(ROOT, surface, openapi, active)

    assert issues == [
        "operation_missing:WORKSPACE.CHAT_AND_PROGRESS:FINANCE.NOT_INSTALLED.GET"
    ]


def test_summary_and_main_write_stable_evidence(tmp_path: Path, capsys) -> None:
    result = inventory.run_inventory()
    assert inventory.summary_line(result) == (
        f"mybee_w80_ca00v1_operation_inventory=pass features=18 owner_ops={expected_owner_operation_count()} "
        "canonical_tools=19 active=11 issues=0"
    )

    report = tmp_path / "operation-inventory.json"
    assert inventory.main(["--summary", "--output", str(report)]) == 0
    assert "operation_inventory=pass" in capsys.readouterr().out
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "PASS"
