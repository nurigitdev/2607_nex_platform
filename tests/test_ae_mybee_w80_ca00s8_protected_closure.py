from __future__ import annotations

from pathlib import Path

import pytest
import run_mybee_w80_ca00s8_protected_closure as closure


def test_ca00s8_source_admission_freezes_migrations_operations_and_release_set() -> None:
    result = closure.run_protected_closure({}, execute=False)

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["migration_heads"] == closure.expected_migration_heads()
    assert result["operations"] == closure.OPERATION_SCOPES
    assert result["capabilities"] == sorted(set(closure.OPERATION_SCOPES.values()))
    assert result["release_set_digest"].startswith("sha256:")
    assert result["corrective_slice"] == "W80-CA00S.8A"
    assert result["canonical_full_gate_profile"] == "ca00i7"
    assert result["database_migration_added"] is True
    assert result["migration_additions"] == [
        "2571_eos_budget_authority_immutability"
    ]
    assert result["new_queue_or_table_added"] is False
    assert result["remote_provider_required"] is False


def test_ca00s8_screen_manifest_requires_two_contiguous_nonempty_captures(tmp_path: Path) -> None:
    directory = tmp_path / "screens"
    directory.mkdir()
    (directory / "001-desktop.png").write_bytes(b"desktop")
    (directory / "002-mobile.png").write_bytes(b"mobile")

    manifest = closure._build_screen_manifest(directory)

    assert manifest["capture_count"] == 2
    assert manifest["manifest_digest"].startswith("sha256:")
    assert all(item["sha256"].startswith("sha256:") for item in manifest["captures"])


@pytest.mark.parametrize(
    ("files", "message"),
    (
        ((("002-mobile.png", b"mobile"),), "expected=001-"),
        (
            (("001-desktop.png", b"desktop"), ("002-mobile.png", b"")),
            "empty screenshot",
        ),
        ((("001-desktop.png", b"desktop"),), "expected=2 actual=1"),
    ),
)
def test_ca00s8_screen_manifest_fails_closed(tmp_path: Path, files, message: str) -> None:
    directory = tmp_path / "screens"
    directory.mkdir()
    for name, content in files:
        (directory / name).write_bytes(content)

    with pytest.raises(closure.ProtectedClosureError, match=message):
        closure._build_screen_manifest(directory)


def test_ca00s8_execute_runs_focused_postgres_and_playwright_then_checks_residue(
    tmp_path: Path, monkeypatch
) -> None:
    screenshots = tmp_path / "screens"
    screenshots.mkdir()
    (screenshots / "001-desktop.png").write_bytes(b"desktop")
    (screenshots / "002-mobile.png").write_bytes(b"mobile")
    monkeypatch.setattr(closure, "SCREENSHOT_DIRECTORY", screenshots)
    monkeypatch.setattr(closure, "DEFAULT_REPORT", tmp_path / "report.json")
    commands = []
    residue_urls = []

    def run_command(command, _environ, cwd):
        commands.append((tuple(command), cwd))

    def read_residue(database_url):
        residue_urls.append(database_url)
        return ()

    environ = {
        closure.EXECUTION_ENV: "1",
        **{name: f"postgresql://test/{name}" for name in closure.DATABASE_ENVS.values()},
    }
    result = closure.run_protected_closure(
        environ,
        execute=True,
        command_runner=run_command,
        residue_reader=read_residue,
    )

    assert result["status"] == "PASS"
    assert len(commands) == 3
    assert len(residue_urls) == 4
    assert result["actual_postgres"] is True
    assert result["actual_playwright"] is True
    assert result["restart_replay_matrix"] is True
    assert result["ack_loss_replay_matrix"] is True
    assert result["cross_tenant_denial_matrix"] is True
    assert result["zero_residue"] is True


def test_ca00s8_execute_requires_all_database_contracts() -> None:
    with pytest.raises(closure.ProtectedClosureError, match="NEX_AE_TEST_DATABASE_URL"):
        closure.run_protected_closure({closure.EXECUTION_ENV: "1"}, execute=True)


def test_ca00s8_execute_rejects_any_schema_residue(tmp_path: Path, monkeypatch) -> None:
    screenshots = tmp_path / "screens"
    screenshots.mkdir()
    (screenshots / "001-desktop.png").write_bytes(b"desktop")
    (screenshots / "002-mobile.png").write_bytes(b"mobile")
    monkeypatch.setattr(closure, "SCREENSHOT_DIRECTORY", screenshots)
    environ = {
        closure.EXECUTION_ENV: "1",
        **{name: f"postgresql://test/{name}" for name in closure.DATABASE_ENVS.values()},
    }

    with pytest.raises(closure.ProtectedClosureError, match="schema residue"):
        closure.run_protected_closure(
            environ,
            execute=True,
            command_runner=lambda *_args: None,
            residue_reader=lambda _url: ("w80_ca00s_residue",),
        )


def test_ca00s8_summary_is_bounded_and_secret_free() -> None:
    summary = closure.summary_line(
        {
            "status": "PASS",
            "operations": closure.OPERATION_SCOPES,
            "actual_postgres": True,
            "actual_playwright": True,
            "zero_residue": True,
        }
    )

    assert "mybee_w80_ca00s8=pass" in summary
    assert f"operations={len(closure.OPERATION_SCOPES)}" in summary
    assert "password" not in summary.lower()
