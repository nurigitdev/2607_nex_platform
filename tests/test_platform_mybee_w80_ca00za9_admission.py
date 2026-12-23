from __future__ import annotations

from run_mybee_w80_ca00za9_preflight import build_report, component_evidence
from run_parallel_quality_gate import REPOSITORY_OWNER_SOURCE_TOKENS
from run_tiered_quality_gate import SERVICE_PROFILES


def _database():
    return {
        "missing_migrations": [],
        "temporary_schema_residue": [],
        "minimum_privilege_admitted": True,
    }


def test_component_pass_cannot_authorize_installed_acceptance_or_stage_b():
    report = build_report(
        _database(), {"passed": True, "tests": 6, "skipped": 0}, {"failures": []}
    )
    assert report["status"] == "BLOCKED"
    assert report["stage_b_entry"] == "BLOCK"
    assert report["installed_acceptance_passed"] is False
    assert report["open_product_boundaries"]
    assert "REPOSITORY_FULL_GATE" in report["pending_installed_gates"]


def test_hr_has_independent_quality_owner_and_coverage_target():
    profile = SERVICE_PROFILES["nex-hr"]
    assert "test_nex_hr_*.py" in profile.test_patterns
    assert profile.coverage_targets == ("services/nex-hr/nex_hr",)
    assert "nex_hr" in REPOSITORY_OWNER_SOURCE_TOKENS["nex-hr"]


def test_skipped_or_missing_component_evidence_is_not_a_pass(tmp_path):
    path = tmp_path / "junit.xml"
    path.write_text(
        "<testsuites><testsuite><testcase><skipped/></testcase></testsuite></testsuites>"
    )
    evidence = component_evidence(path)
    assert evidence["passed"] is False and evidence["skipped"] == 1
    assert build_report(_database(), evidence, {"failures": []})["status"] == "FAIL"


def test_privileged_runtime_role_and_schema_residue_are_visible():
    database = {
        **_database(),
        "minimum_privilege_admitted": False,
        "temporary_schema_residue": ["w80_za9_orphan"],
    }
    report = build_report(database, {"passed": True}, {"failures": []})
    assert report["status"] == "FAIL"
    assert set(report["issues"]) == {
        "TEMPORARY_SCHEMA_RESIDUE",
        "RUNTIME_ROLE_IS_PRIVILEGED",
    }


def test_failed_owner_coverage_is_not_hidden_by_a_component_pass():
    report = build_report(
        _database(), {"passed": True}, {"failures": ["statement below threshold"]}
    )
    assert report["status"] == "FAIL"
    assert "HR_OWNER_COVERAGE_BELOW_UNCHANGED_THRESHOLDS" in report["issues"]
