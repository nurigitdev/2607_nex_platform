from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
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


def test_q7a_reconciles_budget_authority_consumption_and_pnl_without_fixed_lines():
    projections = (
        {
            "project_code": "VO00D260001",
            "currency": "KRW",
            "approved_amount": "200.0000",
            "reserved_amount": "10.0000",
            "committed_amount": "20.0000",
            "posted_amount": "70.0000",
            "available_amount": "100.0000",
            "authority_hash": "sha256:" + "1" * 64,
            "watermark_hash": "sha256:" + "2" * 64,
        },
        {
            "project_code": "VO00D260001",
            "currency": "KRW",
            "approved_amount": "300.0000",
            "reserved_amount": "0.0000",
            "committed_amount": "30.0000",
            "posted_amount": "80.0000",
            "available_amount": "190.0000",
            "authority_hash": "sha256:" + "3" * 64,
            "watermark_hash": "sha256:" + "4" * 64,
        },
    )
    consumptions = (
        {"journal_id": "journal-a", "consumed_amount": "70.0000"},
        {"journal_id": "journal-b", "consumed_amount": "80.0000"},
    )

    result = journey._budget_reconciliation(
        projections=projections,
        consumptions=consumptions,
        direct_total=Decimal("150.0000"),
        journal_ids=("journal-a", "journal-b"),
        project_code="VO00D260001",
        functional_currency="KRW",
    )

    assert all(result["checks"].values())
    assert result["summary"]["approved_amount"] == "500.0000"
    assert result["summary"]["posted_amount"] == "150.0000"
    assert result["summary"]["available_amount"] == "290.0000"


def test_q7a_budget_reconciliation_fails_closed_on_lineage_or_balance_drift():
    result = journey._budget_reconciliation(
        projections=(
            {
                "project_code": "OTHER",
                "currency": "USD",
                "approved_amount": "100.0000",
                "reserved_amount": "0.0000",
                "committed_amount": "0.0000",
                "posted_amount": "60.0000",
                "available_amount": "50.0000",
                "authority_hash": "sha256:" + "5" * 64,
                "watermark_hash": "sha256:" + "6" * 64,
            },
        ),
        consumptions=({"journal_id": "unexpected", "consumed_amount": "40.0000"},),
        direct_total=Decimal("70.0000"),
        journal_ids=("journal-a",),
        project_code="VO00D260001",
        functional_currency="KRW",
    )

    assert result["checks"]["budget_projection_present"] is True
    assert result["checks"]["budget_residual_non_negative"] is True
    assert all(
        result["checks"][name] is False
        for name in (
            "budget_projection_project_scoped",
            "budget_projection_currency_matches_pnl",
            "budget_authority_balances",
            "budget_consumption_journals_match",
            "budget_consumption_matches_posted",
            "budget_posted_matches_pnl_direct_cost",
        )
    )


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
