from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/quality"))

import run_mybee_w80_ca00v2_handler_convergence as convergence


def test_active_capabilities_converge_on_exact_owner_handlers() -> None:
    result = convergence.run_audit()

    assert result["status"] == "PASS"
    assert result["issues"] == []
    assert result["binding_count"] == 4
    assert result["checks"] == {
        "binding_schema_valid": True,
        "exact_active_set_bound": True,
        "all_ae_entries_use_owner_api": True,
        "all_owner_routes_resolve_one_handler": True,
        "no_new_process_worker_or_queue": True,
        "handler_identity_is_one_per_operation": True,
    }
    assert all(
        item["openapi_match"]
        and item["ae_owner_api_match"]
        and item["owner_handler_match"]
        for item in result["bindings"]
    )
    assert result["audit_hash"].startswith("sha256:")


def test_bindings_use_four_distinct_eos_application_service_methods() -> None:
    bindings = convergence.run_audit()["bindings"]

    identities = {
        (
            item["owner_handler_source"],
            item["owner_handler_class"],
            item["owner_handler_method"],
        )
        for item in bindings
    }
    assert len(identities) == 4
    assert all(item["owner_api_source"].startswith("services/nex-eos/") for item in bindings)
    assert all(item["new_process_worker_or_queue"] is False for item in bindings)


def test_handler_contract_drift_fails_closed(monkeypatch) -> None:
    original_json = convergence._json

    def drifted_json(path: Path):
        value = original_json(path)
        if path.name == convergence.BINDING_PATH.name:
            value = copy.deepcopy(value)
            value["bindings"][0]["owner_handler_method"] = "missing_method"
        return value

    monkeypatch.setattr(convergence, "_json", drifted_json)
    result = convergence.run_audit()

    assert result["status"] == "FAIL"
    assert (
        "owner_handler_dispatch_missing:FINANCE.COST_ALLOCATION.RUN"
        in result["issues"]
    )
    assert "owner_handler_symbol_missing:FINANCE.COST_ALLOCATION.RUN" in result["issues"]


def test_activation_growth_without_binding_fails_closed(monkeypatch) -> None:
    original_json = convergence._json

    def drifted_json(path: Path):
        value = original_json(path)
        if path.name == convergence.ACTIVATION_PATH.name:
            value = copy.deepcopy(value)
            value["runtime_selectable_capabilities"].append(
                "FINANCE.PROJECT_PNL.GET"
            )
        return value

    monkeypatch.setattr(convergence, "_json", drifted_json)
    result = convergence.run_audit()

    assert result["status"] == "FAIL"
    assert result["checks"]["exact_active_set_bound"] is False
    assert "binding_active_set_mismatch" in result["issues"]


def test_binding_manifest_is_reviewable_and_summary_is_stable(tmp_path: Path) -> None:
    manifest = json.loads(
        (ROOT / convergence.BINDING_PATH).read_text(encoding="utf-8")
    )
    assert len(manifest["bindings"]) == 4
    result = convergence.run_audit()
    assert convergence.summary_line(result) == (
        "mybee_w80_ca00v2_handler_convergence=pass active=4 bindings=4 issues=0"
    )
    report = tmp_path / "handler-convergence.json"
    assert convergence.main(["--summary", "--output", str(report)]) == 0
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "PASS"
