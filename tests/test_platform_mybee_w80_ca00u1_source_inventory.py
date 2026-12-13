from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/quality"))

import run_mybee_w80_ca00u1_source_inventory as inventory


def test_repository_inventory_classifies_installed_and_focused_evidence() -> None:
    result = inventory.run_inventory()

    assert result["status"] == "PASS"
    assert result["issues"] == []
    assert result["evidence_class_counts"] == {
        "CLASS_A_INSTALLED": 9,
        "CLASS_B_FOCUSED_UI": 1,
    }
    focused = next(
        item
        for item in result["journey_inventory"]
        if item["journey_id"] == "W80-CA00T.7"
    )
    assert focused["route_interception_paths"] == [
        "apps/nex-ae-web/scripts/runMyBeeW80Ca00T7ProtectedAcceptance.mjs"
    ]
    assert all(
        not item["route_interception_paths"]
        and not item["mutating_sql"]
        and not item["direct_state_mutation_helpers"]
        for item in result["journey_inventory"]
        if item["evidence_class"] == "CLASS_A_INSTALLED"
    )
    assert result["decisions"]["next_slice"] == "W80-CA00U.2"
    assert result["inventory_hash"].startswith("sha256:")


def test_inventory_keeps_historical_package_candidates_deferred_and_classified() -> None:
    result = inventory.run_inventory()
    package = result["package_inventory"]

    assert package["fixture_path_candidates"] == []
    assert package["legacy_symbol_aliases"] == [
        "P8DemoAeImageBuildError",
        "build_p8_demo_ae_runtime_image",
    ]
    assert package["historical_candidates"]
    assert all(
        item["classification"] == "HISTORICAL_COMPATIBILITY_CANDIDATE"
        and item["closure_required_by"] == "W80-CA00U.10"
        and item["active_selection"] is False
        for item in package["historical_candidates"]
    )
    assert result["historical_import_inventory"]["active_conflicts"] == []
    assert result["deferred_findings"] == [
        {
            "finding": "historical_compatibility_assets_in_ae_image_context",
            "count": len(package["historical_candidates"]),
            "required_slice": "W80-CA00U.10",
        }
    ]


def test_sql_inventory_detects_mutation_and_dynamic_non_sql_safely(tmp_path: Path) -> None:
    source = tmp_path / "runner.py"
    source.write_text(
        "from sqlalchemy import text\n"
        "def run(connection, query):\n"
        "    connection.execute(text('SELECT 1'))\n"
        "    connection.execute(text('UPDATE item SET value=1'))\n"
        "    connection.execute(query)\n",
        encoding="utf-8",
    )

    result = inventory._python_sql_inventory(source)

    assert result["statement_kinds"] == ["SELECT", "UPDATE"]
    assert len(result["mutating_statements"]) == 1
    assert "UPDATE item" in result["mutating_statements"][0]


def test_ast_helpers_cover_dynamic_sql_and_repository_imports(tmp_path: Path) -> None:
    source = tmp_path / "runner.py"
    source.write_text(
        "import product.repositories.items\n"
        "from product.repository_impl import ItemRepository\n"
        "def run(connection, table):\n"
        "    connection.execute()\n"
        "    connection.execute(text(f'SELECT * FROM {table}'))\n"
        "    connection.executemany('DELETE ' + 'FROM item')\n"
        "    connection.execute(123)\n",
        encoding="utf-8",
    )

    sql = inventory._python_sql_inventory(source)

    assert sql["statement_kinds"] == ["DELETE", "SELECT"]
    assert len(sql["mutating_statements"]) == 1
    assert inventory._direct_repository_imports(source) == [
        "product.repositories.items",
        "product.repository_impl",
    ]
    expression = inventory.ast.parse("module.text('SELECT 1')").body[0].value
    assert inventory._call_name(expression.func) == "text"
    assert inventory._call_name(expression) is None


def test_inventory_detects_indirect_database_seed_helpers(tmp_path: Path) -> None:
    source = tmp_path / "runner.py"
    source.write_text(
        "def run(administration):\n"
        "    administration._seed_platform_administrator('postgresql://db')\n",
        encoding="utf-8",
    )

    assert inventory._direct_state_mutation_helpers(source) == [
        "line:2:_seed_platform_administrator"
    ]


def test_environment_residue_scanner_reports_demo_profile(tmp_path: Path) -> None:
    for relative in inventory.CANONICAL_ENVIRONMENT_SOURCES:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("NEX_AE_DEMO_FIXTURE=/tmp/value\n", encoding="utf-8")

    assert inventory._canonical_environment_residue(tmp_path) == [
        {
            "path": relative,
            "environment": "NEX_AE_DEMO_FIXTURE",
        }
        for relative in inventory.CANONICAL_ENVIRONMENT_SOURCES
    ]


def test_missing_sources_and_unclassified_route_mock_fail_closed(tmp_path: Path) -> None:
    result = inventory.run_inventory(tmp_path)

    assert result["status"] == "FAIL"
    assert result["checks"]["all_declared_sources_exist"] is False
    assert result["checks"]["focused_ui_mock_is_explicitly_classified"] is False
    assert result["checks"]["canonical_environment_has_no_demo_profile"] is False
    assert result["issues"]


def test_summary_line_is_stable() -> None:
    assert inventory.summary_line(
        {
            "status": "PASS",
            "evidence_class_counts": {
                "CLASS_A_INSTALLED": 9,
                "CLASS_B_FOCUSED_UI": 1,
            },
            "package_inventory": {"historical_candidates": [{}, {}]},
            "issues": [],
        }
    ) == (
        "mybee_w80_ca00u1_source_inventory=pass class_a=9 class_b=1 "
        "package_candidates=2 issues=0"
    )


def test_main_writes_report_and_returns_failure(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    passing = {
        "status": "PASS",
        "evidence_class_counts": {
            "CLASS_A_INSTALLED": 9,
            "CLASS_B_FOCUSED_UI": 1,
        },
        "package_inventory": {"historical_candidates": []},
        "issues": [],
    }
    monkeypatch.setattr(inventory, "run_inventory", lambda: passing)
    report = tmp_path / "inventory.json"

    assert inventory.main(["--summary", "--output", str(report)]) == 0
    assert "source_inventory=pass" in capsys.readouterr().out
    assert report.is_file()

    monkeypatch.setattr(
        inventory,
        "run_inventory",
        lambda: {"status": "FAIL", "issues": ["failure"]},
    )
    assert inventory.main([]) == 1
    assert '"status": "FAIL"' in capsys.readouterr().out
