from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace

import pytest

import run_mybee_w80_ca00q7a_project_pnl as journey


def _profile():
    return {
        "tenant": {"tenant_id": "VO00"},
        "scenarios": {
            "expenses": {
                "dinner": {"expense_date": "2026-11-18"},
                "night_taxi": {"expense_date": "2026-11-20"},
            }
        },
    }


def test_q7a_source_admission_requires_product_artifacts_and_natural_ia():
    admitted = journey.run_project_pnl({}, execute=False)

    assert admitted["status"] == "SOURCE_ADMITTED"
    assert admitted["stateful_parent"] == "W80-CA00Q.6"
    assert admitted["natural_language_ia_required"] is True
    assert admitted["direct_business_database_writes_admissible"] is False
    assert admitted["scenario_specific_runtime_branch_admissible"] is False


def test_q7a_derives_one_accounting_period_from_authoritative_expenses():
    assert journey._expense_period(_profile()) == (2026, 11)

    changed = deepcopy(_profile())
    changed["scenarios"]["expenses"]["night_taxi"]["expense_date"] = "2026-12-01"
    with pytest.raises(journey.ProjectPnlLiveJourneyError, match="one accounting period"):
        journey._expense_period(changed)


def test_q7a_requires_two_independent_product_journals():
    state = {
        "database": {
            "TEST_MYBEE_005": {"lineage": {"journal_id": "journal-2"}},
            "TEST_MYBEE_006": {"lineage": {"journal_id": "journal-1"}},
        }
    }
    assert journey._journal_ids(state) == ("journal-1", "journal-2")

    state["database"]["TEST_MYBEE_006"]["lineage"]["journal_id"] = "journal-2"
    with pytest.raises(journey.ProjectPnlLiveJourneyError, match="independent"):
        journey._journal_ids(state)


def test_q7a_browser_environment_binds_runtime_scope_without_business_fixture():
    environment = journey._browser_environment(
        {"NEX_BROWSER_HEADLESS": "1"},
        profile=_profile(),
        initial_password="secret",
        requester={"employee_id": "41063541"},
        project_code="VO00D260001",
        fiscal_year=2026,
        period_no=11,
        phase="live",
    )

    assert environment["NEX_MYBEE_W80_CA00Q7A_PROJECT_CODE"] == "VO00D260001"
    assert environment["NEX_MYBEE_W80_CA00Q7A_FISCAL_YEAR"] == "2026"
    assert environment["NEX_MYBEE_W80_CA00Q7A_PERIOD_NO"] == "11"
    assert environment["NEX_MYBEE_W80_CA00Q7A_PHASE"] == "live"
    assert not any("M1" in key or "FIXTURE" in key for key in environment)


def test_q7a_check_guard_reports_failed_invariants():
    journey._require_checks({"first": True, "second": True}, "live")
    with pytest.raises(journey.ProjectPnlLiveJourneyError, match="first"):
        journey._require_checks({"first": False, "second": True}, "post-restart")


def test_q7a_runtime_failure_diagnostic_is_owner_private(monkeypatch, tmp_path):
    target = tmp_path / "reports/private/q7a.log"
    monkeypatch.setattr(journey, "PRIVATE_FAILURE_LOG", target)
    monkeypatch.setattr(
        journey.installed,
        "_compose",
        lambda *_args, **_kwargs: SimpleNamespace(stdout="bounded diagnostic\n"),
    )

    evidence = journey._capture_runtime_failure_logs({}, root=tmp_path)

    assert evidence["status"] == "CAPTURED"
    assert evidence["secret_included"] is False
    assert evidence["log_ref"] == "reports/private/q7a.log"
    assert target.read_text(encoding="utf-8") == "bounded diagnostic\n"
    assert target.stat().st_mode & 0o777 == 0o600
