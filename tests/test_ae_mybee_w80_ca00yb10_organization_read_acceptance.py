from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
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


def test_browser_environment_rejects_period_before_project_inception() -> None:
    with pytest.raises(
        journey.OrganizationReadAcceptanceError,
        match="requires an elapsed interval",
    ):
        journey._browser_environment(
            _values(),
            q7a_state=_q7a_state(),
            phase="live",
            observed_at=datetime(2026, 12, 1, 9, 30, tzinfo=UTC),
        )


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
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(journey, "SCREENSHOT_DIR", tmp_path / "screens")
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


def test_parent_live_failure_is_wrapped_as_acceptance_error(monkeypatch) -> None:
    monkeypatch.setattr(
        journey.q7a,
        "run_project_pnl",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("parent failed")),
    )
    with pytest.raises(
        journey.OrganizationReadAcceptanceError, match="live acceptance failed"
    ):
        journey.run_organization_read_acceptance(
            {journey.EXECUTION_ENV: "1"}, execute=True
        )


@pytest.mark.parametrize(
    ("completed", "message"),
    (
        (
            SimpleNamespace(stdout="not-json", stderr="invalid", returncode=0),
            "output is invalid",
        ),
        (
            SimpleNamespace(
                stdout=json.dumps({"status": "FAIL"}),
                stderr="browser failure",
                returncode=1,
            ),
            "Playwright failed",
        ),
    ),
)
def test_browser_failure_captures_bounded_runtime_diagnostics(
    tmp_path: Path, monkeypatch, completed: SimpleNamespace, message: str
) -> None:
    monkeypatch.setattr(journey.subprocess, "run", lambda *_args, **_kwargs: completed)
    monkeypatch.setattr(
        journey,
        "_capture_runtime_failure_logs",
        lambda *_args, **_kwargs: {"status": "CAPTURED", "log_bytes": 12},
    )
    with pytest.raises(journey.OrganizationReadAcceptanceError, match=message):
        journey._run_browser_with_diagnostics({}, {}, root=tmp_path)


def test_browser_success_returns_the_pass_receipt(tmp_path: Path, monkeypatch) -> None:
    expected = {"status": "PASS", "outcomes": []}
    monkeypatch.setattr(
        journey.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            stdout=json.dumps(expected), stderr="", returncode=0
        ),
    )
    assert journey._run_browser_with_diagnostics({}, {}, root=tmp_path) == expected


def test_runtime_failure_log_capture_is_private_and_bounded(
    tmp_path: Path, monkeypatch
) -> None:
    log_path = tmp_path / "reports/private/failure.log"
    monkeypatch.setattr(journey, "PRIVATE_FAILURE_LOG", log_path)
    monkeypatch.setattr(
        journey.installed,
        "_compose",
        lambda *_args, **_kwargs: SimpleNamespace(stdout="bounded runtime log\n"),
    )
    receipt = journey._capture_runtime_failure_logs({}, root=tmp_path)
    assert receipt["status"] == "CAPTURED"
    assert receipt["log_ref"] == "reports/private/failure.log"
    assert log_path.stat().st_mode & 0o777 == 0o600


def test_extension_lookup_rejects_missing_and_ambiguous_evidence() -> None:
    with pytest.raises(journey.OrganizationReadAcceptanceError, match="missing or ambiguous"):
        journey._find_extension({}, phase="live")
    first = {
        "schema_version": journey.EXTENSION_SCHEMA_VERSION,
        "phase": "live",
        "value": 1,
    }
    second = {**first, "value": 2}
    with pytest.raises(journey.OrganizationReadAcceptanceError, match="missing or ambiguous"):
        journey._find_extension([first, second], phase="live")


def test_screenshot_cleanup_revision_summary_and_cli(
    tmp_path: Path, monkeypatch, capsys: pytest.CaptureFixture[str]
) -> None:
    directory = tmp_path / "screens"
    directory.mkdir()
    (directory / "old.png").write_bytes(b"old")
    (directory / "keep.txt").write_text("keep")
    journey._prepare_screenshot_directory(directory)
    assert not (directory / "old.png").exists()
    assert (directory / "keep.txt").exists()

    monkeypatch.setattr(
        journey.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(stdout="revision-1\n"),
    )
    assert journey._source_revision(tmp_path) == "revision-1"
    assert "operations=8" in journey.summary_line(
        {
            "status": "PASS",
            "operation_count": 8,
            "actual_playwright": True,
            "actual_remote_generation": True,
            "zero_residue": True,
        }
    )
    monkeypatch.setattr(
        journey,
        "run_organization_read_acceptance",
        lambda **_kwargs: {"status": "SOURCE_ADMITTED", "operation_count": 8},
    )
    assert journey.main(("--summary",)) == 0
    assert "source_admitted" in capsys.readouterr().out


def test_source_admission_fails_closed_for_missing_artifact_and_scope_drift(
    tmp_path: Path, monkeypatch
) -> None:
    with pytest.raises(journey.OrganizationReadAcceptanceError, match="artifacts are missing"):
        journey._source_admission(tmp_path)

    monkeypatch.setattr(
        journey,
        "resolve_human_authority_profile",
        lambda _profile: SimpleNamespace(scopes=()),
    )
    original_is_file = Path.is_file
    monkeypatch.setattr(
        Path,
        "is_file",
        lambda self: True if str(self).startswith(str(tmp_path)) else original_is_file(self),
    )
    package = tmp_path / "apps/nex-ae-web/package.json"
    package.parent.mkdir(parents=True)
    package.write_text(
        json.dumps({"scripts": {"smoke:mybee-w80-ca00yb10-organization-read": "node x"}})
    )
    with pytest.raises(journey.OrganizationReadAcceptanceError, match="scopes are incomplete"):
        journey._source_admission(tmp_path)


def test_source_admission_rejects_missing_playwright_command(
    tmp_path: Path, monkeypatch
) -> None:
    original_is_file = Path.is_file
    monkeypatch.setattr(
        Path,
        "is_file",
        lambda self: True if str(self).startswith(str(tmp_path)) else original_is_file(self),
    )
    package = tmp_path / "apps/nex-ae-web/package.json"
    package.parent.mkdir(parents=True)
    package.write_text(json.dumps({"scripts": {}}))
    with pytest.raises(journey.OrganizationReadAcceptanceError, match="not registered"):
        journey._source_admission(tmp_path)
