from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts/deployment/run_mybee_w80_ca00r6_protected_acceptance.py"


def _module():
    spec = importlib.util.spec_from_file_location("w80_ca00r6_runner", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ca00r6_source_admission_requires_protected_product_acceptance() -> None:
    result = _module().run_protected_acceptance({}, root=ROOT)

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["actual_test_postgres_required"] is True
    assert result["actual_playwright_required"] is True
    assert result["actual_remote_provider_required"] is True
    assert result["numbered_screen_evidence_required"] is True
    assert result["direct_business_database_writes_admissible"] is False


def test_ca00r6_screen_manifest_uses_three_digit_sequence_and_hashes(
    tmp_path: Path,
    monkeypatch,
) -> None:
    module = _module()
    monkeypatch.setattr(module, "SCREEN_MANIFEST", tmp_path / "screen-manifest.json")
    (tmp_path / "first.png").write_bytes(b"first")
    (tmp_path / "later.png").write_bytes(b"later")

    result = module.build_numbered_screen_manifest(tmp_path)

    names = sorted(path.name for path in (tmp_path / "numbered").glob("*.png"))
    assert names == ["001-first.png", "002-later.png"]
    assert result["screen_count"] == 2
    assert result["first_sequence"] == 1
    assert result["last_sequence"] == 2
    assert result["manifest_hash"].startswith("sha256:")


def test_ca00r6_executes_q6_and_writes_bounded_receipt(
    tmp_path: Path,
    monkeypatch,
) -> None:
    module = _module()
    screenshots = tmp_path / "screens"
    screenshots.mkdir()
    (screenshots / "source.png").write_bytes(b"screen")
    report = tmp_path / "report.json"
    browser_report = tmp_path / "browser.json"
    monkeypatch.setattr(module, "SCREENSHOT_DIR", screenshots)
    monkeypatch.setattr(module, "SCREEN_MANIFEST", screenshots / "manifest.json")
    monkeypatch.setattr(module, "REPORT", report)
    monkeypatch.setattr(module, "BROWSER_REPORT", browser_report)
    monkeypatch.setattr(
        module.q6,
        "run_taxi_voucher",
        lambda *_args, **_kwargs: {
            "status": "PASS",
            "actual_test_postgres": True,
            "actual_playwright": True,
            "actual_remote_provider": True,
            "restarted_readiness": {"status": "READY"},
            "zero_residue": True,
        },
    )

    result = module.run_protected_acceptance(
        {module.EXECUTION_ENV: "1"}, execute=True, root=ROOT
    )

    assert result["status"] == "PASS"
    assert all(result["checks"].values())
    assert result["screen_evidence"]["screen_count"] == 1
    assert result["receipt_hash"].startswith("sha256:")
    assert report.with_name(report.stem + "-receipt.json").is_file()


def test_ca00r6_fails_closed_for_incomplete_live_receipt(monkeypatch) -> None:
    module = _module()
    monkeypatch.setattr(
        module.q6,
        "run_taxi_voucher",
        lambda *_args, **_kwargs: {"status": "PASS", "zero_residue": False},
    )

    with pytest.raises(module.ProtectedAcceptanceError, match="actual_test_postgres"):
        module.run_protected_acceptance(
            {module.EXECUTION_ENV: "1"}, execute=True, root=ROOT
        )


def test_ca00r6_rejects_missing_source_and_empty_screens(tmp_path: Path) -> None:
    module = _module()
    with pytest.raises(module.ProtectedAcceptanceError, match="source artifacts"):
        module._source_admission(tmp_path)
    with pytest.raises(
        module.ProtectedAcceptanceError, match="screen evidence is empty"
    ):
        module.build_numbered_screen_manifest(tmp_path)
