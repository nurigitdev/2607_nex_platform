from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/quality"))

import run_mybee_w80_ca00v3_boundary_guards as guards


def test_repository_boundaries_reuse_existing_topology() -> None:
    result = guards.run_audit()

    assert result["status"] == "PASS", result
    assert result["issues"] == []
    assert all(result["checks"].values())
    assert result["nsl_boundary"]["source_count"] == 21
    assert {
        item["operation_ids"][0]
        for item in result["nsl_boundary"]["sources"]
        if item["source_state"] == "SIGNED_ARTIFACT_ADMITTED_NOT_ACTIVE"
    } == {
        "PROJECT.PROJECT.LIST",
        "PROJECT.PROJECT.GET",
        "FINANCE.PROJECT_PNL.LIST",
        "FINANCE.PROJECT_PNL.GET",
    }
    assert result["wc_boundary"]["coordination_feature_count"] == 1
    assert result["process_topology"]["required_existing_processes"] == sorted(
        guards.REQUIRED_PROCESSES
    )
    assert result["decisions"]["new_process_worker_or_queue"] is False
    assert result["audit_hash"].startswith("sha256:")


def test_browser_direct_owner_service_coupling_fails_closed(tmp_path: Path) -> None:
    source = tmp_path / "apps/nex-ae-web/src/forbidden.ts"
    source.parent.mkdir(parents=True)
    source.write_text('fetch("/internal/v2/finance/projects")\n', encoding="utf-8")
    scripts = tmp_path / "apps/nex-ae-web/scripts"
    scripts.mkdir(parents=True)

    issues, scanned = guards._audit_browser_boundary(tmp_path)

    assert scanned == 1
    assert issues == [
        "browser_owner_service_coupling:apps/nex-ae-web/src/forbidden.ts:/internal/v2"
    ]


def test_undeclared_nsl_tool_promotion_fails_closed(tmp_path: Path) -> None:
    source = tmp_path / "domains/mybee/skills/ui_crud.ns"
    source.parent.mkdir(parents=True)
    source.write_text(
        'skill UI.Crud version "1.0.0" {\n'
        '  step mutate { tool BUSINESS.PROPOSAL.CREATE version "1.0.0"; }\n'
        '}\n',
        encoding="utf-8",
    )

    issues, rows = guards._audit_nsl_sources(
        tmp_path,
        allowed_operations={"FINANCE.PROJECT_PNL.GET"},
        signed_sources={},
    )

    assert len(rows) == 1
    assert issues == [
        "nsl_undeclared_operation:domains/mybee/skills/ui_crud.ns:BUSINESS.PROPOSAL.CREATE"
    ]


def test_wc_coordination_cannot_claim_erp_operation_identity() -> None:
    surface = {
        "feature_families": [
            {
                "feature_id": "APPROVAL.INBOX",
                "execution_class": "WC_COORDINATION_ONLY",
                "owner_service": "nex-wc",
                "wc_purpose": "APPROVAL",
                "canonical_operation_ids": ["FINANCE.VOUCHER.APPROVE_AND_POST"],
            }
        ]
    }

    issues, _ = guards._audit_wc_boundary(surface)

    assert issues == ["wc_coordination_has_erp_operation:APPROVAL.INBOX"]


def test_missing_existing_worker_and_new_ca00v_process_fail_closed() -> None:
    compose = {
        "services": {
            name: ({"command": ["python", "-m", module]} if module else {})
            for name, module in guards.REQUIRED_PROCESSES.items()
            if name != "nex-wc-event-delivery-worker"
        }
    }
    compose["services"]["mybee-product-operation-worker"] = {}

    issues, _ = guards._audit_process_topology(ROOT, compose)

    assert "required_process_missing:nex-wc-event-delivery-worker" in issues
    assert "forbidden_ca00v_process:mybee-product-operation-worker" in issues


def test_surface_drift_is_visible_in_full_audit(monkeypatch) -> None:
    original_json = guards._json

    def drifted_json(path: Path):
        value = original_json(path)
        if path.name == guards.SURFACE_PATH.name:
            value = copy.deepcopy(value)
            row = next(
                item
                for item in value["feature_families"]
                if item["execution_class"] == "WC_COORDINATION_ONLY"
            )
            row["canonical_operation_ids"] = ["PROJECT.APPLICATION.SUBMIT"]
        return value

    monkeypatch.setattr(guards, "_json", drifted_json)
    result = guards.run_audit()

    assert result["status"] == "FAIL"
    assert result["checks"]["wc_coordination_has_no_erp_operation_identity"] is False


def test_summary_and_report_are_stable(tmp_path: Path) -> None:
    result = guards.run_audit()
    assert guards.summary_line(result).startswith(
        "mybee_w80_ca00v3_boundary_guards=pass browser_files="
    )
    assert "nsl_sources=21 processes=7 issues=0" in guards.summary_line(result)

    report = tmp_path / "boundary-guards.json"
    assert guards.main(["--summary", "--output", str(report)]) == 0
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "PASS"
