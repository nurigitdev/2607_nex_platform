from __future__ import annotations

from pathlib import Path

import run_oa_contract_api_drift_audit as runner
from nex_oa.contract_api_drift_audit import (
    INVENTORY_BASELINE,
    ROOT,
    _index_entries,
    _load_mapping,
    _openapi_operations,
    _runtime_operations,
    build_oa_contract_api_drift_audit,
)


def test_repository_contract_api_audit_confirms_known_drift() -> None:
    result = build_oa_contract_api_drift_audit()

    assert result["status"] == "PASS"
    assert result["contract_readiness"] == "GAPS_CONFIRMED"
    assert all(result["checks"].values())
    assert result["issues"] == []
    summary = result["summary"]
    assert summary["runtime_operation_count"] >= INVENTORY_BASELINE[
        "runtime_operations"
    ]
    assert summary["openapi_operation_count"] >= INVENTORY_BASELINE[
        "openapi_operations"
    ]
    assert (
        summary["runtime_openapi_covered_count"]
        + summary["missing_openapi_operation_count"]
        == summary["runtime_operation_count"]
    )
    assert summary["undocumented_openapi_operation_count"] == 0
    expected_schema_count = len(
        tuple((ROOT / "contracts/schemas/service/nex_oa").glob("*.schema.json"))
    )
    assert summary["schema_count"] == expected_schema_count
    assert summary["positive_fixture_covered_count"] == summary["schema_count"]
    assert summary["negative_fixture_covered_count"] == summary["schema_count"]
    assert summary["drift_count"] == summary["missing_openapi_operation_count"]
    assert summary["audit_issue_count"] == 0
    assert result["openapi_version"] == "0.0.0-w80-ca00m4"
    assert result["hardening_handoff"]["target_requirement"] == "S123"
    assert len(result["missing_openapi_operations"]) == summary[
        "missing_openapi_operation_count"
    ]
    assert all(
        set(operation) == {"method", "path"}
        for operation in result["missing_openapi_operations"]
    )
    assert {
        "method": "POST",
        "path": "/internal/v1/identity/employees:resolve-candidates",
    } not in result["missing_openapi_operations"]
    assert summary["drift_count"] <= 21


def test_inventory_baseline_matches_repository_minimum() -> None:
    assert INVENTORY_BASELINE == {
        "runtime_operations": 34,
        "openapi_operations": 11,
        "oa_schemas": 6,
    }


def test_contract_api_audit_fails_closed_without_inputs(tmp_path: Path) -> None:
    result = build_oa_contract_api_drift_audit(tmp_path)

    assert result["status"] == "FAIL"
    assert result["contract_readiness"] == "BLOCKED"
    assert result["summary"]["audit_issue_count"] == 4
    assert result["checks"]["audit_inputs_present"] is False


def test_contract_parsers_cover_valid_invalid_and_dynamic_routes(
    tmp_path: Path,
) -> None:
    source_root = tmp_path / "source"
    source_root.mkdir()
    (source_root / "valid.py").write_text(
        '@app.get("/items")\ndef items():\n    pass\n'
        '@app.get(prefix + "/dynamic")\ndef dynamic():\n    pass\n',
        encoding="utf-8",
    )
    invalid = tmp_path / "invalid.py"
    invalid.write_text("def broken(:\n", encoding="utf-8")
    assert _runtime_operations((source_root, invalid)) == {("GET", "/items")}
    assert _runtime_operations((tmp_path / "missing.py",)) == set()

    yaml_path = tmp_path / "openapi.yaml"
    yaml_path.write_text("paths:\n  /x:\n    get: {}\n    parameters: []\n", encoding="utf-8")
    loaded = _load_mapping(yaml_path)
    assert _openapi_operations(loaded) == {("GET", "/x")}
    assert _openapi_operations({"paths": {1: {"get": {}}}}) == set()
    yaml_path.write_text("paths: [\n", encoding="utf-8")
    assert _load_mapping(yaml_path) == {}
    assert _load_mapping(tmp_path / "missing.yaml") == {}

    index_path = tmp_path / "index.json"
    index_path.write_text('{"examples":[{"schema":"a"},"bad"]}', encoding="utf-8")
    assert _index_entries(index_path, "examples") == [{"schema": "a"}]
    index_path.write_text("{bad", encoding="utf-8")
    assert _index_entries(index_path, "examples") == []
    assert _index_entries(tmp_path / "missing.json", "examples") == []


def test_summary_line_and_runner_main_paths(monkeypatch, capsys) -> None:
    passing = runner.run_oa_contract_api_drift_audit()

    summary = passing["summary"]
    assert "contract_api_drift_audit=pass" in runner.summary_line(passing)
    assert f"runtime_routes={summary['runtime_operation_count']}" in runner.summary_line(
        passing
    )
    assert f"drift={summary['drift_count']}" in runner.summary_line(passing)
    monkeypatch.setattr(runner, "run_oa_contract_api_drift_audit", lambda: passing)
    assert runner.main(["--summary"]) == 0
    assert f"openapi_missing={summary['missing_openapi_operation_count']}" in (
        capsys.readouterr().out
    )
    assert runner.main([]) == 0
    assert '"status": "PASS"' in capsys.readouterr().out

    monkeypatch.setattr(
        runner,
        "run_oa_contract_api_drift_audit",
        lambda: {"status": "FAIL", "summary": {}},
    )
    assert runner.main([]) == 1
    assert '"status": "FAIL"' in capsys.readouterr().out
