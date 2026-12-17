from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
import run_mybee_w80_ca00wb9_temporal_read as journey


def _q7a_state():
    return {
        "tenant_id": "VO00",
        "requester": {"employee_id": "41063541"},
        "project_code": "VO00D260001",
        "fiscal_year": 2026,
        "period_no": 11,
        "database": {
            "projection": {
                "projection_hash": "sha256:" + "a" * 64,
                "projection_version": 1,
            }
        },
    }


def _browser(phase: str):
    operations = (
        ["PROJECT.PROJECT.LIST"]
        if phase == "post-restart"
        else [
            "PROJECT.PROJECT.LIST",
            "PROJECT.PROJECT.LIST",
            "PROJECT.PROJECT.GET",
            "FINANCE.PROJECT_PNL.LIST",
            "FINANCE.PROJECT_PNL.GET",
        ]
    )
    return {
        "status": "PASS",
        "phase": phase,
        "outcomes": [
            {
                "interaction_id": f"{phase}-{index}",
                "operation_id": operation,
                "owner_projection_equivalent": True,
            }
            for index, operation in enumerate(operations, start=1)
        ],
        "screen_evidence": [],
    }


def _database():
    return {
        "checks": {
            "expected_operations_executed": True,
            "pnl_projection_not_mutated": True,
        },
        "projection": {
            "projection_hash": "sha256:" + "a" * 64,
            "projection_version": 1,
        },
    }


def test_source_admission_binds_v10_release_and_product_only_runtime() -> None:
    admitted = journey.run_temporal_read_acceptance({}, execute=False)

    assert admitted["status"] == "SOURCE_ADMITTED"
    assert admitted["canonical_registry_version"] == 10
    assert admitted["rollback_lock_present"] is True
    assert admitted["new_process_or_queue_admissible"] is False
    assert admitted["direct_business_database_writes_admissible"] is False


def test_acceptance_extends_existing_q7a_journey_and_revalidates_restart(
    monkeypatch, tmp_path: Path,
) -> None:
    seen_phases: list[str] = []
    screenshot_dir = tmp_path / "screenshots"
    monkeypatch.setattr(journey, "SCREENSHOT_DIR", screenshot_dir)

    def browser(environment):
        phase = environment["NEX_MYBEE_W80_CA00WB9_PHASE"]
        seen_phases.append(phase)
        return _browser(phase)

    monkeypatch.setattr(journey, "_run_browser", browser)
    monkeypatch.setattr(
        journey,
        "_database_evidence",
        lambda *_args, **_kwargs: deepcopy(_database()),
    )
    monkeypatch.setattr(journey.q7a, "_number_screenshot_evidence", lambda _path: {})
    monkeypatch.setattr(
        journey.q7a, "_rewrite_screenshot_references", lambda value, _refs: value
    )
    monkeypatch.setattr(journey.installed, "_write_report", lambda *_args: None)

    def parent(
        _environment, *, extension_live_hook, extension_post_restart_hook, **_kwargs
    ):
        values = {
            "admitted": SimpleNamespace(
                initial_password="secret",
                profile={"tenant": {"tenant_id": "VO00"}},
            ),
            "browser_env": {},
            "runtime_env": {},
            "urls": {"nex-ae-api": "unused", "nex-eos": "unused"},
        }
        state = _q7a_state()
        live = extension_live_hook(**values, q7a_state=state)
        post_restart = extension_post_restart_hook(**values, q7a_state=state)
        return {
            "status": "PASS",
            "extended_acceptance": {
                "browser": {"extension": {"extension": live}},
                "extension": {"extension": live},
            },
            "post_restart_acceptance": {
                "extension": {"extension": post_restart}
            },
            "zero_residue": True,
        }

    monkeypatch.setattr(journey.q7a, "run_project_pnl", parent)

    result = journey.run_temporal_read_acceptance(
        {journey.EXECUTION_ENV: "1"}, execute=True
    )

    assert result["status"] == "PASS"
    assert result["zero_residue"] is True
    assert result["actual_remote_generation"] is True
    assert result["live"]["extension"]["menu_ia_equivalence"] is True
    assert result["post_restart"]["extension"]["actual_restart"] is True
    assert seen_phases == ["live", "post-restart"]


def test_screenshot_directory_removes_only_previous_acceptance_evidence(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "screenshots"
    directory.mkdir()
    (directory / "001_previous.png").write_bytes(b"png")
    (directory / "previous-screen-manifest.json").write_text("{}")
    retained = directory / "operator-note.txt"
    retained.write_text("retain")

    journey._prepare_screenshot_directory(directory)

    assert sorted(path.name for path in directory.iterdir()) == [retained.name]


def test_extension_projection_fails_closed_when_evidence_is_ambiguous() -> None:
    first = {
        "schema_version": journey.EXTENSION_SCHEMA_VERSION,
        "phase": "live",
        "status": "PASS",
        "browser": {"status": "PASS"},
    }
    second = {**first, "browser": {"status": "FAIL"}}

    with pytest.raises(journey.TemporalReadAcceptanceError, match="ambiguous"):
        journey._find_temporal_extension(
            {"first": first, "second": second}, phase="live"
        )


def test_browser_environment_contains_authoritative_scope_not_business_fixture() -> (
    None
):
    environment = journey._browser_environment(
        {
            "admitted": SimpleNamespace(initial_password="secret"),
            "browser_env": {"NEX_BROWSER_HEADLESS": "1"},
        },
        q7a_state=_q7a_state(),
        phase="live",
    )

    assert environment["NEX_MYBEE_W80_CA00WB9_PROJECT_CODE"] == "VO00D260001"
    assert environment["NEX_MYBEE_W80_CA00WB9_FISCAL_YEAR"] == "2026"
    assert environment["NEX_MYBEE_W80_CA00WB9_PERIOD_NO"] == "11"
    assert not any("FIXTURE" in key or "M1" in key for key in environment)


def test_acceptance_guards_report_failed_invariants() -> None:
    journey._require_checks({"first": True}, "live")
    with pytest.raises(journey.TemporalReadAcceptanceError, match="first"):
        journey._require_checks({"first": False, "second": True}, "restart")


def test_json_evidence_requires_object() -> None:
    assert journey._json_object('{"status":"PASS"}') == {"status": "PASS"}
    with pytest.raises(journey.TemporalReadAcceptanceError):
        journey._json_object([])


def test_outer_failure_preserves_live_runtime_diagnostic(
    monkeypatch, tmp_path: Path
) -> None:
    log_path = tmp_path / "reports/private/mybee-w80-ca00wb9-runtime-failure.log"
    log_path.parent.mkdir(parents=True)
    log_path.write_text("live compose evidence\n", encoding="utf-8")
    monkeypatch.setattr(journey, "PRIVATE_FAILURE_LOG", log_path)
    monkeypatch.setattr(
        journey,
        "_capture_runtime_failure_logs",
        lambda *_args, **_kwargs: pytest.fail("preserved evidence was overwritten"),
    )

    evidence = journey._preserve_or_capture_runtime_failure_logs(
        RuntimeError("failed; runtime_diagnostic={}"), {}, root=tmp_path
    )

    assert evidence["status"] == "PRESERVED"
    assert evidence["log_bytes"] == len("live compose evidence\n")


def test_failure_state_diagnostic_is_protected_and_payload_free(
    monkeypatch, tmp_path: Path
) -> None:
    class Rows:
        def __init__(self, rows):
            self.rows = rows

        def mappings(self):
            return self

        def first(self):
            return self.rows[0] if self.rows else None

        def __iter__(self):
            return iter(self.rows)

    class Connection:
        def __init__(self):
            self.calls = 0

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def execute(self, _statement, _params):
            self.calls += 1
            if self.calls == 1:
                return Rows(
                    [
                        {
                            "agent_execution_id": "execution-1",
                            "legacy_interaction_id": "interaction-1",
                            "state": "FAILED",
                            "phase": "RESULT_PUBLISH",
                            "result_id": "result-1",
                        }
                    ]
                )
            if self.calls == 2:
                return Rows(
                    [
                        {
                            "compiled_step_key": "E1",
                            "required_capability": "PROJECT.PROJECT.LIST",
                            "state": "FAILED",
                            "error_ref": "ae.product_temporal_read_summary_invalid",
                            "result_status": "FAILED",
                            "result_error_ref": "ae.product_temporal_read_summary_invalid",
                        }
                    ]
                )
            return Rows([{"status": "FAILED"}])

    class Engine:
        def __init__(self):
            self.connection = Connection()
            self.disposed = False

        def connect(self):
            return self.connection

        def dispose(self):
            self.disposed = True

    engine = Engine()
    state_path = tmp_path / "reports/private/failure-state.json"
    monkeypatch.setattr(journey, "PRIVATE_FAILURE_STATE", state_path)
    monkeypatch.setattr(journey, "create_engine", lambda *_args, **_kwargs: engine)
    monkeypatch.setattr(journey, "sqlalchemy_database_url", lambda value: value)

    evidence = journey._capture_runtime_failure_state(
        {"nex-ae-api": "postgresql://unused"}, tenant_id="VO00", root=tmp_path
    )

    payload = journey._json_object(state_path.read_text(encoding="utf-8"))
    assert evidence == {
        "status": "CAPTURED",
        "state_ref": "reports/private/failure-state.json",
        "protected_evidence": True,
    }
    assert payload["steps"][0]["error_ref"] == (
        "ae.product_temporal_read_summary_invalid"
    )
    assert payload["raw_prompt_included"] is False
    assert payload["result_payload_included"] is False
    assert engine.disposed is True


@pytest.mark.parametrize(
    ("completed", "message"),
    (
        (
            SimpleNamespace(stdout="not-json\n", stderr="parse failed", returncode=0),
            "output is invalid",
        ),
        (
            SimpleNamespace(
                stdout='{"status":"FAIL"}\n',
                stderr="browser failed",
                returncode=1,
            ),
            "Playwright failed",
        ),
    ),
)
def test_browser_runner_reports_typed_failures(
    monkeypatch: pytest.MonkeyPatch, completed: SimpleNamespace, message: str
) -> None:
    monkeypatch.setattr(journey.subprocess, "run", lambda *args, **kwargs: completed)

    with pytest.raises(journey.TemporalReadAcceptanceError, match=message):
        journey._run_browser({})


def test_browser_runner_returns_last_json_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        journey.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout='diagnostic\n{"status":"PASS","outcomes":[]}\n',
            stderr="",
            returncode=0,
        ),
    )

    assert journey._run_browser({}) == {"status": "PASS", "outcomes": []}


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def first(self):
        return self.rows[0] if self.rows else None

    def __iter__(self):
        return iter(self.rows)


class _QueryConnection:
    def __init__(self, rows):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def execute(self, _statement, _params):
        return _Rows(self.rows)


class _QueryEngine:
    def __init__(self, rows):
        self.connection = _QueryConnection(rows)
        self.disposed = False

    def connect(self):
        return self.connection

    def dispose(self):
        self.disposed = True


def test_database_evidence_projects_owner_results_and_rejects_invalid_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    interaction_ids = ("interaction-1", "interaction-2")
    ae_rows = [
        {
            "legacy_interaction_id": interaction_id,
            "intent_json": {"intent_label": operation_id},
            "status": "SUCCEEDED",
            "structured_result_json": {
                "business_summary": {
                    "result_type": "MYBEE.TEMPORAL_READ",
                    "summary": {"source_result_hash": source_hash},
                }
            },
        }
        for interaction_id, operation_id, source_hash in (
            (
                "interaction-1",
                "PROJECT.PROJECT.LIST",
                "sha256:" + "a" * 64,
            ),
            ("interaction-2", "PROJECT.PROJECT.GET", "invalid"),
        )
    ]
    eos_rows = [
        {
            "projection_id": "projection-1",
            "projection_version": 3,
            "project_code": "VO00D260001",
            "projection_hash": "sha256:" + "b" * 64,
            "freshness_status": "CURRENT",
            "reconciliation_status": "VERIFIED",
        }
    ]
    engines = iter((_QueryEngine(ae_rows), _QueryEngine(eos_rows)))
    monkeypatch.setattr(journey, "create_engine", lambda *args, **kwargs: next(engines))
    monkeypatch.setattr(journey, "sqlalchemy_database_url", lambda value: value)

    evidence = journey._database_evidence(
        {"nex-ae-api": "ae", "nex-eos": "eos"},
        tenant_id="VO00",
        project_code="VO00D260001",
        interaction_ids=interaction_ids,
        expected_operations=frozenset(
            {"PROJECT.PROJECT.LIST", "PROJECT.PROJECT.GET"}
        ),
        expected_projection={
            "projection_hash": "sha256:" + "b" * 64,
            "projection_version": 3,
        },
    )

    assert evidence["checks"]["expected_operations_executed"] is True
    assert evidence["checks"]["owner_hashes_valid"] is False
    assert evidence["checks"]["pnl_projection_not_mutated"] is True
    assert evidence["evidence_hash"].startswith("sha256:")


def test_database_evidence_requires_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engines = iter((_QueryEngine([]), _QueryEngine([])))
    monkeypatch.setattr(journey, "create_engine", lambda *args, **kwargs: next(engines))
    monkeypatch.setattr(journey, "sqlalchemy_database_url", lambda value: value)

    with pytest.raises(journey.TemporalReadAcceptanceError, match="projection is missing"):
        journey._database_evidence(
            {"nex-ae-api": "ae", "nex-eos": "eos"},
            tenant_id="VO00",
            project_code="VO00D260001",
            interaction_ids=(),
            expected_operations=frozenset(),
            expected_projection={},
        )


def test_runtime_log_capture_and_fallback_are_protected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    log_path = tmp_path / "reports/private/runtime.log"
    monkeypatch.setattr(journey, "PRIVATE_FAILURE_LOG", log_path)
    monkeypatch.setattr(
        journey.installed,
        "_compose",
        lambda *args, **kwargs: SimpleNamespace(stdout="owner-service log\n"),
    )

    captured = journey._capture_runtime_failure_logs({}, root=tmp_path)
    fallback = journey._preserve_or_capture_runtime_failure_logs(
        RuntimeError("new failure"), {}, root=tmp_path
    )

    assert captured["status"] == "CAPTURED"
    assert captured["log_bytes"] == len("owner-service log\n")
    assert fallback["status"] == "CAPTURED"
    assert log_path.stat().st_mode & 0o777 == 0o600


def test_failure_state_handles_no_execution_and_database_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state_path = tmp_path / "reports/private/state.json"
    monkeypatch.setattr(journey, "PRIVATE_FAILURE_STATE", state_path)
    monkeypatch.setattr(journey, "sqlalchemy_database_url", lambda value: value)

    no_execution = _QueryEngine([])
    monkeypatch.setattr(journey, "create_engine", lambda *args, **kwargs: no_execution)
    evidence = journey._capture_runtime_failure_state(
        {"nex-ae-api": "ae"}, tenant_id="VO00", root=tmp_path
    )
    assert evidence["status"] == "NO_EXECUTION"

    class FailedEngine(_QueryEngine):
        def connect(self):
            raise RuntimeError("database unavailable")

    monkeypatch.setattr(
        journey, "create_engine", lambda *args, **kwargs: FailedEngine([])
    )
    evidence = journey._capture_runtime_failure_state(
        {"nex-ae-api": "ae"}, tenant_id="VO00", root=tmp_path
    )
    assert evidence["status"] == "UNAVAILABLE"
    assert "database unavailable" not in state_path.read_text(encoding="utf-8")


def test_source_admission_fails_for_missing_artifact_and_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    missing_runner = tmp_path / "missing.mjs"
    monkeypatch.setattr(journey, "PLAYWRIGHT_RUNNER", missing_runner)
    with pytest.raises(journey.TemporalReadAcceptanceError, match="artifacts are missing"):
        journey._source_admission(tmp_path)

    required = (
        tmp_path / "scripts/deployment/run_mybee_w80_ca00q7a_project_pnl.py",
        tmp_path
        / "deployment/environments/ae-product-capability-registry.mybee-m1.v10.json",
        tmp_path / "deployment/locks/ae-mybee-m1-runtime-admission.v10.json",
        tmp_path / "deployment/locks/ae-mybee-m1-runtime-activation.v10.json",
        tmp_path
        / "deployment/locks/ae-mybee-w80-ca00wb7-temporal-read-rollback.v1.json",
        tmp_path / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v9.json",
        missing_runner,
    )
    for path in required:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    package = tmp_path / "apps/nex-ae-web/package.json"
    package.parent.mkdir(parents=True)
    package.write_text('{"scripts": {}}', encoding="utf-8")

    with pytest.raises(journey.TemporalReadAcceptanceError, match="not registered"):
        journey._source_admission(tmp_path)


def test_summary_and_main_exit_status(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    line = journey.summary_line(
        {
            "status": "PASS",
            "actual_test_postgres": True,
            "actual_playwright": True,
            "actual_remote_generation": True,
            "zero_residue": True,
        }
    )
    assert "live_generation=true" in line

    monkeypatch.setattr(
        journey,
        "run_temporal_read_acceptance",
        lambda **kwargs: {"status": "SOURCE_ADMITTED"},
    )
    assert journey.main(["--summary"]) == 0
    assert "source_admitted" in capsys.readouterr().out

    monkeypatch.setattr(
        journey, "run_temporal_read_acceptance", lambda **kwargs: {"status": "FAIL"}
    )
    assert journey.main([]) == 1
    assert '"status": "FAIL"' in capsys.readouterr().out


@pytest.mark.parametrize("phase", ("live", "post-restart"))
def test_acceptance_preserves_phase_specific_runtime_diagnostic(
    phase: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        journey,
        "_source_admission",
        lambda root: {"schema_version": journey.SCHEMA_VERSION},
    )
    monkeypatch.setattr(journey, "SCREENSHOT_DIR", tmp_path / "screens")
    monkeypatch.setattr(
        journey,
        "_run_browser",
        lambda environment: (_ for _ in ()).throw(
            journey.TemporalReadAcceptanceError("browser failed")
        ),
    )
    monkeypatch.setattr(
        journey,
        "_capture_runtime_failure_logs",
        lambda *args, **kwargs: {"status": "CAPTURED"},
    )
    monkeypatch.setattr(
        journey,
        "_capture_runtime_failure_state",
        lambda *args, **kwargs: {"status": "CAPTURED"},
    )
    monkeypatch.setattr(
        journey,
        "_preserve_or_capture_runtime_failure_logs",
        lambda *args, **kwargs: {"status": "PRESERVED"},
    )

    def parent(
        _environment, *, extension_live_hook, extension_post_restart_hook, **_kwargs
    ):
        values = {
            "admitted": SimpleNamespace(initial_password="secret"),
            "browser_env": {},
            "runtime_env": {},
            "urls": {"nex-ae-api": "ae", "nex-eos": "eos"},
            "q7a_state": _q7a_state(),
        }
        hook = (
            extension_live_hook
            if phase == "live"
            else extension_post_restart_hook
        )
        return hook(**values)

    monkeypatch.setattr(journey.q7a, "run_project_pnl", parent)

    with pytest.raises(
        journey.TemporalReadAcceptanceError, match="runtime_diagnostic"
    ) as raised:
        journey.run_temporal_read_acceptance(
            {journey.EXECUTION_ENV: "1"}, execute=True, root=tmp_path
        )
    assert "browser failed" in str(raised.value)
