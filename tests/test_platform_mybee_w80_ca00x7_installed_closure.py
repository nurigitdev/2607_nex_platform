from __future__ import annotations

import importlib.util
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/deployment/run_mybee_w80_ca00x7_protected_closure.py"
SPEC = importlib.util.spec_from_file_location("w80_ca00x7_installed", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
acceptance = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(acceptance)


def test_source_admission_requires_all_owner_postgres_compose_and_playwright() -> None:
    result = acceptance.run_protected_closure({}, execute=False)

    assert result == {
        "schema_version": "mybee_w80_ca00x7_protected_closure.v1",
        "slice": "W80-CA00X.7",
        "source_admitted": True,
        "owner_service_count": 8,
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": False,
        "secret_included": False,
        "status": "SOURCE_ADMITTED",
        "executed": False,
    }


def test_installed_closure_reuses_canonical_processes_and_isolated_databases() -> None:
    source = inspect.getsource(acceptance._execute)

    assert "administration._prepare_test_database_isolation" in source
    assert "installed.execute_canonical_platform_acceptance" in source
    assert "*installed.CURRENT_DOMAIN_PROCESSES" in source
    assert 'arguments=("stop", "nex-mo")' in source
    assert "post_restart_hook=post_restart_hook" in source
    assert "_drop_isolated_schemas" in source


def test_summary_excludes_credentials_and_reports_protected_evidence() -> None:
    assert acceptance.summary_line(
        {
            "status": "PASS",
            "actual_test_postgres": True,
            "actual_compose": True,
            "actual_playwright": True,
            "screenshot_count": 8,
            "zero_residue": True,
        }
    ) == (
        "mybee_w80_ca00x7_protected_closure=pass postgres=true compose=true "
        "playwright=true screens=8 zero_residue=true"
    )


def test_playwright_evidence_uses_numbered_screens_and_same_origin_routes() -> None:
    playwright = acceptance.PLAYWRIGHT_RUNNER.read_text(encoding="utf-8")

    assert "padStart(3" in playwright
    assert '`${String(sequence).padStart(3, "0")}_${name}.png`' in playwright
    assert "/ae-api/api/v1/administration/tenants/" in playwright
    assert "private-provider.invalid" in playwright
    assert "Cross-service timeline" in playwright
    assert '`${required("NEX_MYBEE_W80_CA00X7_WEB_URL")}/platform-administration`' in playwright
    assert "Tenant 생성" in playwright


def test_pre_restart_gate_does_not_require_post_restart_projection() -> None:
    checks = {name: True for name in acceptance.PRE_RESTART_CHECKS}
    checks["restart_projection_restored"] = False

    assert all(
        checks.get(name) is True for name in acceptance.PRE_RESTART_CHECKS
    )


def test_source_admission_fails_closed_for_missing_runner_and_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(acceptance, "PLAYWRIGHT_RUNNER", tmp_path / "missing.mjs")
    with pytest.raises(acceptance.ProtectedClosureError, match="runner is missing"):
        acceptance._source_admission(tmp_path)

    runner = tmp_path / "runner.mjs"
    runner.write_text("// admitted\n", encoding="utf-8")
    package = tmp_path / "apps/nex-ae-web/package.json"
    package.parent.mkdir(parents=True)
    package.write_text('{"scripts": {}}\n', encoding="utf-8")
    monkeypatch.setattr(acceptance, "PLAYWRIGHT_RUNNER", runner)
    with pytest.raises(acceptance.ProtectedClosureError, match="not registered"):
        acceptance._source_admission(tmp_path)


def _playwright_receipt() -> dict[str, object]:
    return {
        "status": "PASS",
        "result": {
            "tenant_created": True,
            **{name: True for name in acceptance.PRE_RESTART_CHECKS},
            "restart_projection_restored": True,
        },
    }


def _install_execute_stubs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    cleanup_zero_residue: bool = True,
    installed_result: dict[str, object] | None = None,
    installed_error: Exception | None = None,
) -> list[tuple[str, tuple[str, ...]]]:
    compose_calls: list[tuple[str, tuple[str, ...]]] = []
    monkeypatch.setattr(
        acceptance.administration,
        "_prepare_test_database_isolation",
        lambda *args, **kwargs: (
            {"NEX_PROFILE": "test"},
            {
                "handles": ("handle",),
                "targets": {"nex-oa": "postgresql://test"},
                "evidence": {"schema_version": kwargs["evidence_schema_version"]},
            },
        ),
    )
    monkeypatch.setattr(
        acceptance.administration, "_seed_platform_administrator", lambda *a, **k: None
    )
    monkeypatch.setattr(
        acceptance.administration,
        "_seed_existing_subject_credential",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        acceptance.administration,
        "_drop_isolated_schemas",
        lambda handles: {"zero_residue": cleanup_zero_residue, "handles": list(handles)},
    )
    monkeypatch.setattr(acceptance, "_run_playwright", lambda *a, **k: _playwright_receipt())
    monkeypatch.setattr(
        acceptance,
        "_append_owner_logs",
        lambda *a, **k: {"owner_count": len(acceptance.OWNER_SERVICES)},
    )
    monkeypatch.setattr(
        acceptance.installed,
        "_compose",
        lambda env, *, root, arguments: compose_calls.append(
            (str(root), tuple(arguments))
        ),
    )
    monkeypatch.setattr(acceptance.installed, "_assert_redacted", lambda *a, **k: None)

    def execute(runtime_env, **kwargs):
        if installed_error is not None:
            raise installed_error
        urls = {service_id: f"postgresql://{service_id}" for service_id in acceptance.OWNER_SERVICES}
        live = kwargs["live_hook"](runtime_env=runtime_env, urls=urls)
        restarted = kwargs["post_restart_hook"](runtime_env=runtime_env, urls=urls)
        return installed_result or {
            "status": "PASS",
            "actual_compose": True,
            "live": live,
            "restarted": restarted,
        }

    monkeypatch.setattr(
        acceptance.installed, "execute_canonical_platform_acceptance", execute
    )
    return compose_calls


def test_execute_runs_both_authority_views_and_restart_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    screenshot_dir = tmp_path / "screens"
    screenshot_dir.mkdir()
    (screenshot_dir / "stale.png").write_bytes(b"stale")
    compose_calls = _install_execute_stubs(monkeypatch, tmp_path)

    result = acceptance._execute(
        {"NEX_MYBEE_W80_CA00X7_SCREENSHOT_DIR": str(screenshot_dir)}, root=tmp_path
    )

    assert result["status"] == "PASS"
    assert result["actual_test_postgres"] is True
    assert result["actual_playwright"] is True
    assert result["zero_residue"] is True
    assert result["screenshot_count"] == 0
    assert result["database_isolation"]["cleanup"]["zero_residue"] is True
    assert not (screenshot_dir / "stale.png").exists()
    assert any(arguments == ("stop", "nex-mo") for _, arguments in compose_calls)
    assert sum("nex-ae-web" in arguments for _, arguments in compose_calls) == 3


@pytest.mark.parametrize(
    ("error", "cleanup", "message"),
    (
        (RuntimeError("installed failed"), True, "installed failed; zero_residue=True"),
        (None, False, "installed cleanup failed"),
    ),
)
def test_execute_preserves_failure_and_zero_residue_diagnostics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception | None,
    cleanup: bool,
    message: str,
) -> None:
    _install_execute_stubs(
        monkeypatch,
        tmp_path,
        cleanup_zero_residue=cleanup,
        installed_result={},
        installed_error=error,
    )
    with pytest.raises(acceptance.ProtectedClosureError, match=message):
        acceptance._execute(
            {"NEX_MYBEE_W80_CA00X7_SCREENSHOT_DIR": str(tmp_path / "screens")},
            root=tmp_path,
        )


def test_execute_browser_invariants_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_execute_stubs(monkeypatch, tmp_path)
    monkeypatch.setattr(
        acceptance,
        "_run_playwright",
        lambda *a, **k: {"status": "PASS", "result": {}},
    )
    with pytest.raises(acceptance.ProtectedClosureError, match="Tenant bootstrap"):
        acceptance._execute(
            {"NEX_MYBEE_W80_CA00X7_SCREENSHOT_DIR": str(tmp_path / "screens")},
            root=tmp_path,
        )


def test_run_protected_closure_redacts_execute_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        acceptance,
        "_source_admission",
        lambda root: {"schema_version": acceptance.SCHEMA_VERSION},
    )
    monkeypatch.setattr(
        acceptance, "_execute", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("nope"))
    )

    result = acceptance.run_protected_closure(
        {acceptance.EXECUTION_ENV: "1"}, execute=True
    )

    assert result == {
        "schema_version": acceptance.SCHEMA_VERSION,
        "status": "FAIL",
        "executed": True,
        "issues": ["nope"],
        "secret_included": False,
    }


def test_owner_log_append_replay_and_drift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    disposed: list[bool] = []

    class Engine:
        def dispose(self) -> None:
            disposed.append(True)

    class StableStore:
        def __init__(self, factory) -> None:
            del factory

        def append(self, entry):
            return entry

    monkeypatch.setattr(acceptance, "create_engine", lambda *a, **k: Engine())
    monkeypatch.setattr(acceptance, "sessionmaker", lambda *a, **k: object())
    monkeypatch.setattr(acceptance, "SqlAlchemyServiceLogStore", StableStore)
    monkeypatch.setattr(
        acceptance,
        "build_service_log_entry",
        lambda **values: {"log_id": values["log_id"]},
    )

    result = acceptance._append_owner_logs(
        {service_id: service_id for service_id in acceptance.OWNER_SERVICES},
        tenant_id="VO00",
    )
    assert result["owner_count"] == len(acceptance.OWNER_SERVICES)
    assert result["replay_stable"] is True
    assert len(disposed) == len(acceptance.OWNER_SERVICES)

    class DriftStore(StableStore):
        def __init__(self, factory) -> None:
            super().__init__(factory)
            self.calls = 0

        def append(self, entry):
            self.calls += 1
            return self.calls

    monkeypatch.setattr(acceptance, "SqlAlchemyServiceLogStore", DriftStore)
    with pytest.raises(acceptance.ProtectedClosureError, match="log replay drifted"):
        acceptance._append_owner_logs(
            {service_id: service_id for service_id in acceptance.OWNER_SERVICES},
            tenant_id="VO00",
        )


@pytest.mark.parametrize(
    ("completed", "message"),
    (
        (SimpleNamespace(stdout="not-json\n", returncode=0), "output is invalid"),
        (
            SimpleNamespace(
                stdout='{"status":"FAIL","failure_code":"ui.failed"}\n',
                returncode=1,
            ),
            "Playwright failed: ui.failed",
        ),
    ),
)
def test_playwright_runner_reports_typed_failures(
    monkeypatch: pytest.MonkeyPatch, completed: SimpleNamespace, message: str
) -> None:
    monkeypatch.setattr(acceptance.subprocess, "run", lambda *a, **k: completed)
    with pytest.raises(acceptance.ProtectedClosureError, match=message):
        acceptance._run_playwright({}, phase="platform")


def test_playwright_runner_merge_report_and_main(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        acceptance.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(
            stdout='noise\n{"status":"PASS","result":{"ready":true}}\n',
            returncode=0,
        ),
    )
    assert acceptance._run_playwright({}, phase="platform")["status"] == "PASS"
    assert acceptance._merge_checks(
        {"result": {"ready": False, "ignored": "text"}},
        {"result": {"ready": True, "other": True}},
    ) == {"ready": True, "other": True}

    report = tmp_path / "report.json"
    acceptance._write_report(report, {"status": "PASS"})
    assert json.loads(report.read_text(encoding="utf-8")) == {"status": "PASS"}

    monkeypatch.setattr(
        acceptance,
        "run_protected_closure",
        lambda **kwargs: {"status": "SOURCE_ADMITTED"},
    )
    assert acceptance.main(["--report", str(report), "--summary"]) == 0
    assert "source_admitted" in capsys.readouterr().out

    monkeypatch.setattr(
        acceptance, "run_protected_closure", lambda **kwargs: {"status": "FAIL"}
    )
    assert acceptance.main(["--report", str(report)]) == 1
    assert '"status": "FAIL"' in capsys.readouterr().out
