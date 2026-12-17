from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/quality"))

import run_mybee_w80_ca00x3_instrumentation_audit as audit


def test_installed_process_instrumentation_audit_passes_exact_baseline() -> None:
    result = audit.run_audit()

    assert result["status"] == "PASS"
    assert result["issues"] == []
    assert all(result["checks"].values())
    assert result["counts"] == {
        "installed_processes": 13,
        "api_processes": 8,
        "worker_processes": 5,
        "owner_services": 8,
        "forbidden_payload_keys": 10,
    }


def test_instrumentation_inventory_preserves_owner_store_and_process_boundary() -> None:
    result = audit.run_audit()
    by_id = {item["process_id"]: item for item in result["instrumentation"]}

    assert by_id["nex-oa"]["instrumentation"] == (
        "SHARED_HTTP_METADATA_MIDDLEWARE"
    )
    assert by_id["nex-ae-agent-runtime-worker"]["service_id"] == "nex-ae-api"
    assert by_id["nex-eos-outbox-publisher"]["service_id"] == "nex-eos"
    assert result["decisions"] == {
        "shared_library": "nex_runtime",
        "single_platform_log_store": False,
        "owner_service_store_isolation": True,
        "new_process_worker_or_queue": False,
        "next_slice": "W80-CA00X.4",
    }


def test_normal_log_policy_excludes_payload_and_payload_tenant_inference() -> None:
    result = audit.run_audit()

    assert result["normal_log_policy"] == {
        "request_body_capture": False,
        "response_body_capture": False,
        "query_value_capture": False,
        "tenant_inference_from_payload": False,
        "authoritative_tenant_binding_only": True,
        "restricted_diagnostic_evidence_separate": True,
    }


def test_audit_reports_inventory_source_and_guard_drift(tmp_path: Path) -> None:
    inventory = json.loads((ROOT / audit.INVENTORY_PATH).read_text(encoding="utf-8"))
    baseline = json.loads((ROOT / audit.BASELINE_PATH).read_text(encoding="utf-8"))
    copied = tmp_path
    (copied / audit.INVENTORY_PATH).parent.mkdir(parents=True)
    (copied / audit.BASELINE_PATH).parent.mkdir(parents=True, exist_ok=True)
    (copied / audit.INSTRUMENTATION_SOURCE).parent.mkdir(parents=True)
    drifted = copy.deepcopy(inventory)
    drifted["installed_processes"] = drifted["installed_processes"][:-1]
    (copied / audit.INVENTORY_PATH).write_text(json.dumps(drifted), encoding="utf-8")
    (copied / audit.BASELINE_PATH).write_text(json.dumps(baseline), encoding="utf-8")
    (copied / audit.INSTRUMENTATION_SOURCE).write_text(
        "bind_authoritative_log_tenant http_route_template tenant_attribution "
        "_reject_forbidden_payload_keys",
        encoding="utf-8",
    )
    for item in drifted["installed_processes"]:
        source = copied / item["source_ref"]
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(item["source_marker"], encoding="utf-8")

    result = audit.run_audit(copied)

    assert result["status"] == "FAIL"
    assert "installed_process_inventory_drift" in result["issues"]
    assert any(
        issue.startswith("forbidden_payload_guard_missing:")
        for issue in result["issues"]
    )


def test_audit_reports_missing_source_marker_tenant_guard_and_scenario_residue(
    tmp_path: Path,
) -> None:
    inventory = json.loads((ROOT / audit.INVENTORY_PATH).read_text(encoding="utf-8"))
    baseline = json.loads((ROOT / audit.BASELINE_PATH).read_text(encoding="utf-8"))
    inventory["installed_processes"][0]["source_ref"] = "missing.py"
    inventory["installed_processes"][1]["source_ref"] = "wrong.py"
    (tmp_path / audit.INVENTORY_PATH).parent.mkdir(parents=True)
    (tmp_path / audit.BASELINE_PATH).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / audit.INVENTORY_PATH).write_text(
        json.dumps(inventory), encoding="utf-8"
    )
    (tmp_path / audit.BASELINE_PATH).write_text(json.dumps(baseline), encoding="utf-8")
    for index, item in enumerate(inventory["installed_processes"]):
        if index == 0:
            continue
        source = tmp_path / item["source_ref"]
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(
            "wrong-marker" if index == 1 else item["source_marker"],
            encoding="utf-8",
        )
    instrumentation = tmp_path / audit.INSTRUMENTATION_SOURCE
    instrumentation.parent.mkdir(parents=True, exist_ok=True)
    instrumentation.write_text(
        "\n".join(
            [
                *(f'"{item}"' for item in inventory["forbidden_normal_log_payloads"]),
                "bind_authoritative_log_tenant",
                "http_route_template",
                "_reject_forbidden_payload_keys",
            ]
        ),
        encoding="utf-8",
    )
    agent_source = (
        tmp_path / "services/nex-ae-api/nex_ae_api/agent_runtime_process.py"
    )
    agent_source.write_text(
        agent_source.read_text(encoding="utf-8") + "\nfixture\n", encoding="utf-8"
    )

    result = audit.run_audit(tmp_path)

    assert "source_missing:nex-oa" in result["issues"]
    assert "instrumentation_missing:nex-ag" in result["issues"]
    assert "shared_instrumentation_marker_missing:tenant_attribution" in result[
        "issues"
    ]
    assert any(issue.startswith("scenario_residue:") for issue in result["issues"])


def test_cli_writes_stable_summary_and_evidence(tmp_path: Path, capsys) -> None:
    report = tmp_path / "ca00x3.json"

    assert audit.main(["--summary", "--output", str(report)]) == 0
    assert capsys.readouterr().out.strip() == (
        "mybee_w80_ca00x3_instrumentation_audit=pass processes=13 "
        "apis=8 workers=5 owners=8 issues=0"
    )
    assert json.loads(report.read_text(encoding="utf-8"))["status"] == "PASS"


def test_cli_default_json_failure_exit_and_json_type_guard(monkeypatch, tmp_path, capsys) -> None:
    assert audit.main([]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "PASS"

    failed = audit.run_audit()
    failed["status"] = "FAIL"
    failed["issues"] = ["drift"]
    monkeypatch.setattr(audit, "run_audit", lambda: failed)
    assert audit.main(["--summary"]) == 1
    assert "issues=1" in capsys.readouterr().out

    invalid = tmp_path / "invalid.json"
    invalid.write_text("[]", encoding="utf-8")
    try:
        audit._read_json(invalid)
    except TypeError as exc:
        assert "expected object" in str(exc)
    else:
        raise AssertionError("non-object inventory must fail closed")
