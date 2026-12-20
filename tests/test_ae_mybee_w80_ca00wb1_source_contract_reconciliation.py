from __future__ import annotations

import copy
import json
import runpy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/quality"))

import run_mybee_w80_ca00wb1_source_contract_reconciliation as audit


def test_source_contract_reconciliation_freezes_exact_entry_truth() -> None:
    result = audit.run_audit()
    eos_head = audit._migration_head(ROOT / audit.EOS_MIGRATIONS)
    oa_head = audit._migration_head(ROOT / audit.OA_MIGRATIONS)

    assert result["status"] == "PASS"
    assert result["issues"] == []
    assert result["migration_heads"] == {
        "nex-eos": eos_head,
        "nex-oa": oa_head,
    }
    assert set(result["operation_states"]) == {
        "PROJECT.PROJECT.LIST",
        "PROJECT.PROJECT.GET",
        "FINANCE.PROJECT_PNL.LIST",
        "FINANCE.PROJECT_PNL.GET",
    }
    assert result["decisions"] == {
        "project_source_recovery": "ADMITTED_2608_NSL_REVISION_AND_HASH",
        "project_query_owner": "NEX_EOS",
        "pnl_query_owner": "NEX_EOS",
        "historical_authorization": "STAGE_A_FRESH_RECEIPT",
        "database_migration_required": False,
        "runtime_changed": False,
        "nsl_changed": False,
        "new_process_worker_or_queue": False,
        "next_slice": "W80-CA00W-B.2",
    }


def test_contract_forbids_public_authority_and_implicit_reconcile() -> None:
    contract = json.loads((ROOT / audit.CONTRACT_PATH).read_text(encoding="utf-8"))

    selector = contract["temporal_selector_contract"]
    query = contract["query_contract"]
    authorization = contract["authorization_contract"]
    denial = contract["denial_contract"]
    identity = contract["query_result_identity"]

    assert selector["maximum_page_size"] == 100
    assert selector["interval_semantics"] == "HALF_OPEN"
    assert "requester_subject_id" in selector["server_bound_fields"]
    assert set(query["forbidden_public_authority_fields"]) >= {
        "internal_project_id",
        "membership_evidence",
        "authorization_receipt",
    }
    assert authorization["pnl_membership_rule"] == (
        "FULL_ACCOUNTING_PERIOD_CONTAINMENT"
    )
    assert authorization["wc_read_queue_allowed"] is False
    assert denial["implicit_pnl_reconcile_allowed"] is False
    assert denial["historical_fallback_to_current_allowed"] is False
    assert identity["offset_pagination_allowed"] is False
    assert "authority_revision" in identity["cursor_binding_fields"]


def test_project_source_provenance_drift_fails_closed(monkeypatch) -> None:
    original_json = audit._json

    def drifted_json(path: Path):
        value = original_json(path)
        if path.name == audit.PROJECT_ADMISSION_PATH.name:
            value = copy.deepcopy(value)
            for skill in value["skills"]:
                if skill["skill_id"] == "PROJECT.PROJECT.GET":
                    skill["semantic_hash"] = "sha256:" + "0" * 64
        return value

    monkeypatch.setattr(audit, "_json", drifted_json)
    result = audit.run_audit()

    assert result["status"] == "FAIL"
    assert result["checks"]["project_source_provenance_matches_admission"] is False
    assert "project_source_provenance_matches_admission" in result["issues"]


def test_source_match_helpers_reject_incomplete_and_each_binding_drift() -> None:
    contract = json.loads((ROOT / audit.CONTRACT_PATH).read_text(encoding="utf-8"))
    admission = json.loads(
        (ROOT / audit.PROJECT_ADMISSION_PATH).read_text(encoding="utf-8")
    )
    frozen = {
        item["operation_id"]: item
        for item in contract["project_read_source_provenance"]["skills"]
    }
    admitted = {item["skill_id"]: item for item in admission["skills"]}

    assert audit._project_sources_match(frozen, admitted) is True
    assert audit._project_sources_match({}, admitted) is False
    assert audit._project_sources_match(frozen, {}) is False

    for field in ("source_sha256", "semantic_hash"):
        drifted = copy.deepcopy(admitted)
        drifted["PROJECT.PROJECT.GET"][field] = "sha256:" + "0" * 64
        assert audit._project_sources_match(frozen, drifted) is False

    present = copy.deepcopy(frozen)
    present["PROJECT.PROJECT.GET"]["current_platform_source_present"] = True
    assert audit._project_sources_match(present, admitted) is False

    pnl_source = (ROOT / audit.PNL_SOURCE_PATH).read_text(encoding="utf-8")
    signed_release = json.loads(
        (ROOT / audit.SIGNED_RELEASE_PATH).read_text(encoding="utf-8")
    )
    signed = next(
        item
        for item in signed_release["skills"]
        if item["capability_id"] == "FINANCE.PROJECT_PNL.GET"
    )
    assert audit._pnl_source_matches(pnl_source, signed) is True
    for field, value in (
        ("source_ref", "wrong.ns"),
        ("source_sha256", "sha256:" + "0" * 64),
        ("capability_id", "FINANCE.PROJECT_PNL.LIST"),
    ):
        drifted = {**signed, field: value}
        assert audit._pnl_source_matches(pnl_source, drifted) is False
    assert audit._pnl_source_matches('language NSL "0.2";\n', signed) is False


def test_file_helpers_fail_closed_on_invalid_inventories(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "README.md").write_text("not a migration\n", encoding="utf-8")
    with pytest.raises(ValueError, match="migration inventory is empty"):
        audit._migration_head(migrations)

    (migrations / "1_first.sql").write_text("-- first\n", encoding="utf-8")
    (migrations / "not_a_migration.sql").write_text("-- ignored\n", encoding="utf-8")
    (migrations / "2_second.sql").write_text("-- second\n", encoding="utf-8")
    assert audit._migration_head(migrations) == "2_second"

    array_json = tmp_path / "array.json"
    array_json.write_text("[]\n", encoding="utf-8")
    with pytest.raises(TypeError, match="must be an object"):
        audit._json(array_json)
    assert audit._text(array_json) == "[]\n"


def test_summary_and_report_are_stable(tmp_path: Path, capsys) -> None:
    result = audit.run_audit()
    eos_head = audit._migration_head(ROOT / audit.EOS_MIGRATIONS)
    oa_head = audit._migration_head(ROOT / audit.OA_MIGRATIONS)
    assert audit.summary_line(result) == (
        "mybee_w80_ca00wb1_source_contract_reconciliation=pass "
        f"operations=4 eos_head={eos_head} "
        f"oa_head={oa_head} issues=0"
    )

    report = tmp_path / "source-contract-reconciliation.json"
    assert audit.main(["--summary", "--output", str(report)]) == 0
    assert "source_contract_reconciliation=pass" in capsys.readouterr().out
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "PASS"

    second_report = tmp_path / "without-summary.json"
    assert audit.main(["--output", str(second_report)]) == 0
    assert capsys.readouterr().out == ""
    assert audit.main(["--summary"]) == 0
    assert "source_contract_reconciliation=pass" in capsys.readouterr().out


def test_main_returns_failure_and_module_entrypoint_is_executable(
    monkeypatch, capsys
) -> None:
    failed = audit.run_audit()
    failed["status"] = "FAIL"
    failed["issues"] = ["synthetic"]
    monkeypatch.setattr(audit, "run_audit", lambda: failed)
    assert audit.main([]) == 1

    monkeypatch.setattr(sys, "argv", [str(ROOT / audit.__file__)])
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(Path(audit.__file__)), run_name="__main__")
    assert exc.value.code == 0
    assert capsys.readouterr().out == ""
