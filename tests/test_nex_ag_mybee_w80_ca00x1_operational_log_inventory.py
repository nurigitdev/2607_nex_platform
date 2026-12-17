from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/quality"))
sys.path.insert(0, str(ROOT / "services/_shared"))

import run_mybee_w80_ca00x1_operational_log_inventory as inventory
from nex_runtime.service_logs import SERVICE_IDS, build_service_log_entry


def test_source_inventory_freezes_exact_eight_owner_baseline() -> None:
    result = inventory.run_inventory()

    assert result["status"] == "PASS"
    assert result["issues"] == []
    assert all(result["checks"].values())
    assert result["counts"] == {
        "owner_services": 8,
        "owner_stores_active": 7,
        "retention_routes_active": 6,
        "owner_query_routes_active": 0,
        "emitter_source_files": 11,
        "installed_owner_processes": 13,
        "record_classes": 7,
        "known_gaps": 7,
    }
    assert result["inventory_hash"].startswith("sha256:")


def test_public_log_schema_admits_every_runtime_owner_service() -> None:
    schema = json.loads(
        (ROOT / inventory.CONTRACT_SCHEMA_PATH).read_text(encoding="utf-8")
    )

    assert schema["properties"]["service_id"]["enum"] == list(SERVICE_IDS)
    for service_id in SERVICE_IDS:
        entry = build_service_log_entry(
            service_id=service_id,
            severity="INFO",
            logger_name="tests.ca00x1",
            message="owner contract admission",
            observed_at="2026-12-17T00:00:00Z",
        )
        jsonschema.validate(entry, schema)


def test_inventory_exposes_structural_gaps_without_claiming_completion() -> None:
    result = inventory.run_inventory()
    owners = {item["service_id"]: item for item in result["owner_services"]}

    assert owners["nex-eos"]["persistence_state"] == "MISSING"
    assert owners["nex-eos"]["retention_route_state"] == "MISSING"
    assert owners["nex-wa"]["persistence_state"] == "ACTIVE"
    assert owners["nex-wa"]["retention_route_state"] == "MISSING"
    assert all(
        item["owner_query_route_state"] == "MISSING"
        for item in owners.values()
    )
    assert result["decisions"] == {
        "canonical_installed_source_mode": "api",
        "postgres_source_mode": "TEST_COMPATIBILITY_ONLY",
        "new_collector_required": False,
        "new_process_worker_or_queue": False,
        "database_migration_decision_required_before_next_slice": ["nex-eos"],
        "next_slice": "W80-CA00X.2",
    }


def test_inventory_distinguishes_normal_logs_from_diagnostic_evidence() -> None:
    result = inventory.run_inventory()

    assert result["record_classes"] == [
        "STRUCTURED_OPERATIONAL_LOG",
        "OPERATIONAL_EVENT",
        "SECURITY_AUTH_AUDIT",
        "BUSINESS_EVIDENCE",
        "METRIC_SLI",
        "RESTRICTED_DIAGNOSTIC_EVIDENCE",
        "DOCKER_STDOUT_STDERR",
    ]
    forbidden = set(result["envelope"]["forbidden_normal_log_payloads"])
    assert {
        "raw_prompt",
        "provider_request_body",
        "provider_response_body",
        "agent_plan",
        "executable_plan",
    } <= forbidden
    assert "tenant_ref" in result["envelope"]["additive_target_fields"]
    assert "operation_id" in result["envelope"]["additive_target_fields"]


def test_owner_or_source_mode_drift_fails_closed() -> None:
    expected = inventory._read_json(ROOT / inventory.INVENTORY_PATH)
    actual = inventory.collect_source_facts()
    drifted = copy.deepcopy(actual)
    drifted["owner_services"][0]["retention_route_state"] = "MISSING"
    drifted["canonical_source_mode"] = "postgres"

    issues = inventory.validate_inventory(expected, drifted)

    assert any(issue.startswith("owner_services:") for issue in issues)
    assert "canonical_source_mode:expected=api:actual=postgres" in issues


def test_all_installed_source_contract_drift_is_reported() -> None:
    expected = inventory._read_json(ROOT / inventory.INVENTORY_PATH)
    actual = inventory.collect_source_facts()
    drifted = copy.deepcopy(actual)
    drifted["public_schema_service_ids"] = drifted["public_schema_service_ids"][:-1]
    drifted["runtime_service_ids"] = drifted["runtime_service_ids"][:-1]
    drifted["installed_services"].remove("nex-eos")
    drifted["api_mode_registry_state"] = "ACTIVE_OR_DRIFTED"
    drifted["docker_logging"] = {"driver": "json-file", "options": {}}

    issues = inventory.validate_inventory(expected, drifted)

    assert any(issue.startswith("public_schema_service_ids:") for issue in issues)
    assert any(issue.startswith("runtime_service_ids:") for issue in issues)
    assert "installed_owner_processes:missing:nex-eos" in issues
    assert (
        "api_mode_registry_state:expected=MISSING:actual=ACTIVE_OR_DRIFTED"
        in issues
    )
    assert any(issue.startswith("docker_logging:") for issue in issues)


def test_known_gap_derivation_removes_closed_boundaries() -> None:
    expected = inventory._read_json(ROOT / inventory.INVENTORY_PATH)
    actual = inventory.collect_source_facts()
    closed = copy.deepcopy(actual)
    for owner in closed["owner_services"]:
        owner["owner_query_route_state"] = "ACTIVE"
        owner["emitter_sources"] = [f"services/{owner['service_id']}/runtime.py"]
    eos = next(
        owner for owner in closed["owner_services"] if owner["service_id"] == "nex-eos"
    )
    eos["persistence_state"] = "ACTIVE"
    eos["retention_route_state"] = "ACTIVE"
    wa = next(
        owner for owner in closed["owner_services"] if owner["service_id"] == "nex-wa"
    )
    wa["retention_route_state"] = "ACTIVE"
    closed["api_mode_registry_state"] = "ACTIVE"

    assert inventory._known_gaps(expected["owner_services"], closed) == [
        "TENANT_AND_OPERATION_FIELDS_NOT_FIRST_CLASS"
    ]


def test_inventory_file_and_migration_helpers_fail_closed(tmp_path: Path) -> None:
    assert inventory._service_log_migration_ref(tmp_path, "nex-missing") is None

    migration_dir = tmp_path / "database/nex-eos/migrations"
    migration_dir.mkdir(parents=True)
    ddl = "CREATE TABLE IF NOT EXISTS service_log_entries (log_id TEXT);\n"
    (migration_dir / "0001.sql").write_text(ddl, encoding="utf-8")
    assert inventory._service_log_migration_ref(tmp_path, "nex-eos") == (
        "database/nex-eos/migrations/0001.sql"
    )
    (migration_dir / "0002.sql").write_text(ddl, encoding="utf-8")
    try:
        inventory._service_log_migration_ref(tmp_path, "nex-eos")
    except ValueError as exc:
        assert "multiple service log migrations" in str(exc)
    else:
        raise AssertionError("multiple migrations must fail closed")

    invalid_json = tmp_path / "invalid.json"
    invalid_json.write_text("[]", encoding="utf-8")
    invalid_yaml = tmp_path / "invalid.yaml"
    invalid_yaml.write_text("- item\n", encoding="utf-8")
    for reader, path in (
        (inventory._read_json, invalid_json),
        (inventory._read_yaml, invalid_yaml),
    ):
        try:
            reader(path)
        except ValueError as exc:
            assert "expected object" in str(exc)
        else:
            raise AssertionError("non-object inventory source must fail closed")


def test_summary_and_cli_write_stable_evidence(tmp_path: Path, capsys) -> None:
    result = inventory.run_inventory()
    assert inventory.summary_line(result) == (
        "mybee_w80_ca00x1_operational_log_inventory=pass owners=8 stores=7 "
        "retention=6 emitters=11 gaps=7 issues=0"
    )

    report = tmp_path / "ca00x1-inventory.json"
    assert inventory.main(["--summary", "--output", str(report)]) == 0
    assert "operational_log_inventory=pass" in capsys.readouterr().out
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "PASS"


def test_cli_default_output_and_failure_exit(monkeypatch, capsys) -> None:
    assert inventory.main([]) == 0
    assert "operational_log_inventory=pass" in capsys.readouterr().out

    failed = inventory.run_inventory()
    failed["status"] = "FAIL"
    failed["issues"] = ["drift"]
    monkeypatch.setattr(inventory, "run_inventory", lambda: failed)
    assert inventory.main(["--summary"]) == 1
    assert "operational_log_inventory=fail" in capsys.readouterr().out
