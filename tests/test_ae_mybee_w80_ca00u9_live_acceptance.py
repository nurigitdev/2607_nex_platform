from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import run_mybee_w80_ca00u9_live_acceptance as acceptance
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref


def _write(path: Path, value: dict) -> Path:
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def _evidence(tmp_path: Path) -> dict[str, Path]:
    screens = tmp_path / "screens"
    screens.mkdir()
    captures = []
    for index in range(1, 3):
        name = f"{index:03d}_stage-{index}.png"
        content = f"screen-{index}".encode()
        (screens / name).write_bytes(content)
        captures.append(
            {
                "file": name,
                "size_bytes": len(content),
                "sha256": "sha256:" + hashlib.sha256(content).hexdigest(),
            }
        )
    manifest_payload = {
        "schema_version": "screen.v1",
        "capture_count": 2,
        "captures": captures,
        "secret_included": False,
        "contact_values_included": False,
    }
    manifest = {
        **manifest_payload,
        "manifest_hash": semantic_sha256_hash_ref(manifest_payload),
    }
    q8 = {
        "status": "PASS",
        "source_revision": "a" * 40,
        "actual_test_postgres": True,
        "actual_compose": True,
        "actual_playwright": True,
        "actual_remote_generation": True,
        "zero_residue": True,
        "checkpoint": {
            "journey_run_id": "q8-run",
            "result_hashes": {"operational_evidence": "sha256:" + "b" * 64},
        },
        "checkpoint_summary": {
            "stages": {f"TEST_MYBEE_{index:03d}": "PASSED" for index in range(1, 9)}
        },
        "resilience_report_hash": "sha256:" + "c" * 64,
        "secret_included": False,
    }
    operational = {
        "status": "PASS",
        "screenshot_count": 2,
        "checks": {"installed": True},
        "secret_included": False,
    }
    inventory = {
        "status": "PASS",
        "issues": [],
        "checks": {"mock_free": True},
        "journey_inventory": [
            {
                "journey_id": f"journey-{index}",
                "evidence_class": "CLASS_A_INSTALLED",
                "route_interception_paths": [],
                "mutating_sql": [],
                "direct_product_repository_imports": [],
                "direct_state_mutation_helpers": [],
            }
            for index in range(9)
        ],
    }
    return {
        "q8": _write(tmp_path / "q8.json", q8),
        "operational": _write(tmp_path / "operational.json", operational),
        "manifest": _write(tmp_path / "manifest.json", manifest),
        "screens": screens,
        "inventory": _write(tmp_path / "inventory.json", inventory),
        "report": tmp_path / "report.json",
    }


def _run(paths: dict[str, Path]) -> dict:
    return acceptance.run_live_acceptance(
        q8_report_path=paths["q8"],
        operational_evidence_path=paths["operational"],
        screen_manifest_path=paths["manifest"],
        screen_directory=paths["screens"],
        source_inventory_path=paths["inventory"],
        report_path=paths["report"],
    )


def test_ca00u9_admits_mock_free_installed_evidence(tmp_path: Path) -> None:
    result = _run(_evidence(tmp_path))

    assert result["status"] == "PASS"
    assert result["checks"]["class_a_mock_free"] is True
    assert result["screen_evidence"]["first_capture"] == "001_stage-1.png"
    assert result["screen_evidence"]["last_capture"] == "002_stage-2.png"
    assert result["acceptance_hash"].startswith("sha256:")


def test_ca00u9_rejects_non_contiguous_screen_sequence(tmp_path: Path) -> None:
    paths = _evidence(tmp_path)
    manifest = json.loads(paths["manifest"].read_text())
    (paths["screens"] / "002_stage-2.png").rename(paths["screens"] / "003_stage-2.png")
    manifest["captures"][1]["file"] = "003_stage-2.png"
    manifest_payload = {
        key: value for key, value in manifest.items() if key != "manifest_hash"
    }
    manifest["manifest_hash"] = semantic_sha256_hash_ref(manifest_payload)
    _write(paths["manifest"], manifest)

    result = _run(paths)

    assert result["status"] == "FAIL"
    assert "not contiguous" in result["issues"][0]


def test_ca00u9_rejects_class_a_route_mock(tmp_path: Path) -> None:
    paths = _evidence(tmp_path)
    inventory = json.loads(paths["inventory"].read_text())
    inventory["journey_inventory"][0]["route_interception_paths"] = ["mock.mjs"]
    _write(paths["inventory"], inventory)

    result = _run(paths)

    assert result["status"] == "FAIL"
    assert result["checks"]["class_a_mock_free"] is False


def test_ca00u9_screen_inventory_rejects_empty_drift_and_malformed_records(
    tmp_path: Path,
) -> None:
    paths = _evidence(tmp_path)
    manifest = json.loads(paths["manifest"].read_text())

    with pytest.raises(ValueError, match="non-empty"):
        acceptance._validate_screen_inventory(
            {"captures": []}, screen_directory=paths["screens"]
        )

    drifted_hash = {**manifest, "manifest_hash": "sha256:" + "0" * 64}
    with pytest.raises(ValueError, match="hash drifted"):
        acceptance._validate_screen_inventory(
            drifted_hash, screen_directory=paths["screens"]
        )

    malformed = {**manifest, "captures": ["not-an-object"]}
    malformed_payload = {
        key: value for key, value in malformed.items() if key != "manifest_hash"
    }
    malformed["manifest_hash"] = semantic_sha256_hash_ref(malformed_payload)
    with pytest.raises(TypeError, match="must be an object"):
        acceptance._validate_screen_inventory(
            malformed, screen_directory=paths["screens"]
        )

    bad_name = json.loads(paths["manifest"].read_text())
    bad_name["captures"][0]["file"] = "stage.png"
    bad_name_payload = {
        key: value for key, value in bad_name.items() if key != "manifest_hash"
    }
    bad_name["manifest_hash"] = semantic_sha256_hash_ref(bad_name_payload)
    with pytest.raises(ValueError, match="not canonical"):
        acceptance._validate_screen_inventory(
            bad_name, screen_directory=paths["screens"]
        )

    (paths["screens"] / "001_stage-1.png").write_bytes(b"drifted")
    with pytest.raises(ValueError, match="evidence drifted"):
        acceptance._validate_screen_inventory(
            manifest, screen_directory=paths["screens"]
        )


def test_ca00u9_rejects_non_object_evidence_and_detects_nested_disclosures(
    tmp_path: Path,
) -> None:
    evidence = tmp_path / "not-object.json"
    evidence.write_text("[]", encoding="utf-8")

    with pytest.raises(TypeError, match="must be a JSON object"):
        acceptance._load_object(evidence)

    assert acceptance._true_disclosure_paths(
        {"nested": [{"raw_prompt_included": True}], "secret_included": False}
    ) == ["nested[0].raw_prompt_included"]


def test_ca00u9_cli_reports_summary_and_failure(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.setattr(
        acceptance,
        "run_live_acceptance",
        lambda **_kwargs: {
            "status": "PASS",
            "class_a_journey_count": 9,
            "screen_evidence": {"capture_count": 71},
        },
    )
    assert acceptance.main(["--report", str(tmp_path / "pass.json"), "--summary"]) == 0
    assert "class_a=9" in capsys.readouterr().out

    monkeypatch.setattr(
        acceptance,
        "run_live_acceptance",
        lambda **_kwargs: {"status": "FAIL", "issues": ["drift"]},
    )
    assert acceptance.main(["--report", str(tmp_path / "fail.json")]) == 1
    assert '"status": "FAIL"' in capsys.readouterr().out
