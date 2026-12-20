from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import run_mybee_w80_ca00yb10_organization_read as journey


def _profile():
    return {
        "tenant": {"tenant_id": "VO00"},
        "actors": [
            {
                "alias": "research_team_lead",
                "employee_id": "41063543",
                "display_name": "손태영",
                "organization_alias": "research",
            },
            {
                "alias": "requester",
                "employee_id": "41063541",
                "display_name": "장수빈",
                "organization_alias": "research",
            },
        ],
        "organizations": [
            {
                "alias": "research",
                "organization_code": "RND",
                "display_name": "기술연구소",
            }
        ],
        "scenarios": {"project": {"start_date": "2026-12-08"}},
    }


def _values():
    return {
        "admitted": SimpleNamespace(profile=_profile(), initial_password="private"),
        "browser_env": {"NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE": "/chrome"},
    }


def _q7a_state():
    return {
        "tenant_id": "VO00",
        "project_code": "VO00D260001",
        "fiscal_year": 2026,
        "period_no": 12,
        "database": {
            "projection": {
                "projection_hash": "sha256:" + "a" * 64,
                "projection_version": 1,
            }
        },
    }


def _browser(phase: str):
    operations = list(journey.EXPECTED_OPERATIONS)
    if phase == "post-restart":
        operations = ["PROJECT.PROJECT.LIST"]
    outcomes = [
        {
            "id": "current-team-projects" if index == 0 else f"case-{index}",
            "operation_id": operation,
            "interaction_id": f"interaction-{phase}-{index}",
            "source_result_hash": "sha256:" + "b" * 64,
            "owner_projection_equivalent": True,
            "privacy_safe": True,
        }
        for index, operation in enumerate(operations)
    ]
    return {
        "status": "PASS",
        "phase": phase,
        "outcomes": outcomes,
        "cross_tenant_injection_denied": True,
    }


def _database():
    return {
        "checks": {
            "one_result_per_interaction": True,
            "all_results_succeeded": True,
            "expected_operations_executed": True,
            "temporal_summary_only": True,
            "owner_hashes_valid": True,
            "owner_internal_identity_absent": True,
            "pnl_projection_not_mutated": True,
            "pnl_projection_current_verified": True,
        }
    }


def test_source_admission_requires_all_eight_operations_and_no_new_topology() -> None:
    result = journey.run_organization_read_acceptance(execute=False)
    assert result["status"] == "SOURCE_ADMITTED"
    assert result["operation_count"] == 8
    assert result["new_process_or_queue_admissible"] is False
    assert set(result["business_approver_leader_scopes"]) == (
        journey.REQUIRED_LEADER_SCOPES
    )


def test_browser_environment_derives_leader_member_and_period_from_profile() -> None:
    result = journey._browser_environment(
        _values(),
        q7a_state=_q7a_state(),
        phase="live",
        observed_at=datetime(2026, 12, 20, 9, 30, tzinfo=UTC),
        observed_from=datetime(2026, 12, 20, 9, 0, tzinfo=UTC),
    )
    assert result["NEX_MYBEE_W80_CA00YB10_LEADER_EMPLOYEE_ID"] == "41063543"
    assert result["NEX_MYBEE_W80_CA00YB10_MEMBER_NAME"] == "장수빈"
    assert result["NEX_MYBEE_W80_CA00YB10_ORGANIZATION_NAME"] == "기술연구소"
    assert result["NEX_MYBEE_W80_CA00YB10_PERIOD_START"] == "2026-12-08"
    assert result["NEX_MYBEE_W80_CA00YB10_PERIOD_END"] == "2026-12-21"
    assert result["NEX_MYBEE_W80_CA00YB10_HISTORY_OBSERVED_FROM"] == (
        "2026-12-20T09:00:00.000000+00:00"
    )
    assert result["NEX_MYBEE_W80_CA00YB10_HISTORY_OBSERVED_UNTIL"] == (
        "2026-12-20T09:30:00.000000+00:00"
    )


def test_browser_environment_rejects_an_unelapsed_history_window() -> None:
    with pytest.raises(
        journey.OrganizationReadAcceptanceError,
        match="requires an elapsed interval",
    ):
        journey._browser_environment(
            _values(),
            q7a_state=_q7a_state(),
            phase="live",
            observed_at=datetime(2026, 12, 20, 9, 30, tzinfo=UTC),
            observed_from=datetime(2026, 12, 20, 9, 30, tzinfo=UTC),
        )


def test_browser_environment_caps_resource_period_at_accounting_period_end() -> None:
    result = journey._browser_environment(
        _values(),
        q7a_state=_q7a_state(),
        phase="live",
        observed_at=datetime(2027, 1, 2, 9, 30, tzinfo=UTC),
    )

    assert result["NEX_MYBEE_W80_CA00YB10_PERIOD_END"] == "2027-01-01"


def test_browser_environment_requires_timezone_aware_observation_time() -> None:
    with pytest.raises(
        journey.OrganizationReadAcceptanceError,
        match="must be timezone-aware",
    ):
        journey._browser_environment(
            _values(),
            q7a_state=_q7a_state(),
            phase="live",
            observed_at=datetime(2026, 12, 20, 9, 30),  # noqa: DTZ001
        )


def test_browser_environment_requires_timezone_aware_history_start() -> None:
    with pytest.raises(
        journey.OrganizationReadAcceptanceError,
        match="history start must be timezone-aware",
    ):
        journey._browser_environment(
            _values(),
            q7a_state=_q7a_state(),
            phase="live",
            observed_at=datetime(2026, 12, 20, 9, 30, tzinfo=UTC),
            observed_from=datetime(2026, 12, 20, 9, 0),  # noqa: DTZ001
        )


def test_profile_alias_resolution_is_strict() -> None:
    with pytest.raises(journey.OrganizationReadAcceptanceError):
        journey._profile_entry([], alias="missing")
    with pytest.raises(journey.OrganizationReadAcceptanceError):
        journey._profile_entry([{"alias": "same"}, {"alias": "same"}], alias="same")


def test_runner_composes_existing_q7a_chain_and_restart_without_new_state(
    monkeypatch,
) -> None:
    browser_results = iter((_browser("live"), _browser("post-restart")))
    monkeypatch.setattr(
        journey,
        "_run_browser_with_diagnostics",
        lambda *_args, **_kwargs: next(browser_results),
    )
    monkeypatch.setattr(
        journey.wb9, "_database_evidence", lambda *_args, **_kwargs: _database()
    )
    monkeypatch.setattr(
        journey.installed, "_write_report", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(journey, "_source_revision", lambda _root: "revision-1")
    monkeypatch.setattr(journey.q7a, "_number_screenshot_evidence", lambda _path: {})
    monkeypatch.setattr(
        journey.q7a, "_rewrite_screenshot_references", lambda value, _refs: value
    )

    def parent(_env, *, extension_live_hook, extension_post_restart_hook, **_kwargs):
        values = {
            **_values(),
            "q7a_state": _q7a_state(),
            "runtime_env": {},
            "urls": {},
        }
        live = extension_live_hook(**values)
        restarted = extension_post_restart_hook(**values)
        return {
            "status": "PASS",
            "zero_residue": True,
            "extensions": [live, restarted],
        }

    monkeypatch.setattr(journey.q7a, "run_project_pnl", parent)
    result = journey.run_organization_read_acceptance(
        {journey.EXECUTION_ENV: "1"}, execute=True
    )

    assert result["status"] == "PASS"
    assert result["source_revision"] == "revision-1"
    assert result["zero_residue"] is True
    assert (
        result["live"]["extension"]["checks"]["all_eight_operations_executed"] is True
    )
    assert (
        result["post_restart"]["extension"]["checks"]["owner_hash_restart_stable"]
        is True
    )
