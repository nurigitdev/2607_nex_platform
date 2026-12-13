from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/deployment/run_mybee_w80_ca00t7_protected_acceptance.py"
SPEC = importlib.util.spec_from_file_location("ca00t7_acceptance", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


def test_ca00t7_source_admission_is_product_scoped() -> None:
    result = runner.run_protected_acceptance(environ={}, execute=False)
    assert result["status"] == "SOURCE_ADMITTED"
    assert result["focused_test_count"] == 10
    assert result["new_table_or_queue"] is False
    assert result["remote_provider_required"] is False


def test_ca00t7_requires_all_protected_databases() -> None:
    with pytest.raises(runner.ProtectedAcceptanceError, match="NEX_EOS_TEST_DATABASE_URL"):
        runner.run_protected_acceptance(
            environ={runner.EXECUTION_ENV: "1"}, execute=True
        )


def test_ca00t7_manifest_requires_exact_numbered_inventory(tmp_path: Path) -> None:
    for name in runner.EXPECTED_SCREENSHOTS:
        (tmp_path / name).write_bytes(name.encode())
    manifest = runner.build_screen_manifest(tmp_path)
    assert manifest["capture_count"] == 8
    assert manifest["captures"][0]["file"].startswith("001-")
    assert manifest["captures"][-1]["file"].startswith("008-")

    (tmp_path / "009-unexpected.png").write_bytes(b"drift")
    with pytest.raises(runner.ProtectedAcceptanceError, match="inventory drifted"):
        runner.build_screen_manifest(tmp_path)


def test_ca00t7_execute_composes_existing_gates_without_fixture_runtime(
    tmp_path: Path,
) -> None:
    commands = []
    env = {
        runner.EXECUTION_ENV: "1",
        "NEX_EOS_TEST_DATABASE_URL": "postgresql://eos",
        "NEX_WC_TEST_DATABASE_URL": "postgresql://wc",
        "NEX_OA_TEST_DATABASE_URL": "postgresql://oa",
        "NEX_MYBEE_W80_CA00T7_REPORT": str(tmp_path / "report.json"),
    }
    screen_dir = ROOT / "reports/mybee/w80-ca00t7-approval-lines"
    screen_dir.mkdir(parents=True, exist_ok=True)
    previous = {path.name: path.read_bytes() for path in screen_dir.glob("*.png")}
    try:
        for path in screen_dir.glob("*.png"):
            path.unlink()
        for name in runner.EXPECTED_SCREENSHOTS:
            (screen_dir / name).write_bytes(name.encode())

        result = runner.run_protected_acceptance(
            environ=env,
            execute=True,
            command_runner=lambda command, _env, cwd: commands.append(
                (tuple(command), cwd)
            ),
            database_reader=lambda url: {
                "database": {
                    "postgresql://eos": "nex_eos_test",
                    "postgresql://wc": "nex_wc_test",
                    "postgresql://oa": "nex_oa_test",
                }[url],
                "user": {
                    "postgresql://eos": "nex_eos_user",
                    "postgresql://wc": "nex_wc_user",
                    "postgresql://oa": "nex_oa_user",
                }[url],
                "migration_head": "head",
                "residue": [],
            },
        )
    finally:
        for path in screen_dir.glob("*.png"):
            path.unlink()
        for name, content in previous.items():
            (screen_dir / name).write_bytes(content)

    assert result["status"] == "PASS"
    assert result["screen_manifest"]["capture_count"] == 8
    assert len(commands) == 3
    assert commands[-1][0][0:3] == (
        "npm",
        "run",
        "smoke:mybee-w80-ca00t7-protected-acceptance",
    )
