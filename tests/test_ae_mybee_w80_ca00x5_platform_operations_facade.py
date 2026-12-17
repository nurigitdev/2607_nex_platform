from __future__ import annotations

import json
from pathlib import Path

import yaml

from nex_ae_api.administration_facade import (
    AE_PLATFORM_OPERATIONS_CONTROL_SCOPE,
    AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE,
)
from test_ae_mybee_w80_ca00m7_administration_facade import _app, _headers


ROOT = Path(__file__).resolve().parents[1]


def test_platform_operations_facade_forwards_exact_filters_and_authority() -> None:
    client, source = _app()
    response = client.get(
        "/api/v1/administration/platform/operations/logs",
        params={
            "service_ids": "nex-ae-api,nex-wc,nex-eos",
            "severity": "ERROR",
            "event_code": "wc.assignment.failed",
            "trace_id": "a" * 32,
            "limit": 37,
        },
        headers=_headers("PLAT", AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE),
    )

    assert response.status_code == 200
    call = source.calls[0]
    assert call["authority"] == "ag"
    assert call["path"] == "/admin/v1/operations/logs"
    assert call["params"] == [
        ("limit", "37"),
        ("service_ids", "nex-ae-api,nex-wc,nex-eos"),
        ("severity", "ERROR"),
        ("event_code", "wc.assignment.failed"),
        ("trace_id", "a" * 32),
    ]
    assert call["actor_scopes"] == (
        "workspace:use",
        AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE,
    )


def test_platform_operations_control_is_separate_and_owner_service_is_admitted() -> None:
    client, source = _app()
    observe_only = client.post(
        "/api/v1/administration/platform/operations/observability/alerts/alert-1/acknowledge",
        json={"operator_ref_hash": "operator"},
        headers=_headers("PLAT", AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE),
    )
    invalid_owner = client.get(
        "/api/v1/administration/platform/operations/logs",
        params={"service_ids": "nex-ae-api,unknown"},
        headers=_headers("PLAT", AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE),
    )
    controlled = client.post(
        "/api/v1/administration/platform/operations/observability/alerts/alert-1/acknowledge",
        json={"operator_ref_hash": "operator"},
        headers=_headers("PLAT", AE_PLATFORM_OPERATIONS_CONTROL_SCOPE),
    )

    assert observe_only.status_code == 401
    assert invalid_owner.status_code == 400
    assert controlled.status_code == 200
    assert len(source.calls) == 1
    assert source.calls[0]["path"] == (
        "/admin/v1/observability/alerts/alert-1/acknowledge"
    )
    assert source.calls[0]["actor_scopes"] == (
        "workspace:use",
        AE_PLATFORM_OPERATIONS_CONTROL_SCOPE,
    )


def test_platform_operations_optional_filters_are_forwarded_without_implicit_scope() -> None:
    client, source = _app()

    dry_run_default = client.get(
        "/api/v1/administration/platform/operations/logs/retention/dry-run",
        headers=_headers("PLAT", AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE),
    )
    dry_run_owner = client.get(
        "/api/v1/administration/platform/operations/logs/retention/dry-run",
        params={"service_id": " NEX-WC ", "retention_days": 14, "limit": 9},
        headers=_headers("PLAT", AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE),
    )
    history_default = client.get(
        "/api/v1/administration/platform/operations/logs/retention/history",
        headers=_headers("PLAT", AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE),
    )
    history_filtered = client.get(
        "/api/v1/administration/platform/operations/logs/retention/history",
        params={
            "service_id": "nex-eos",
            "mode": "   ",
            "execution_status": " COMPLETED ",
            "cursor": " next-page ",
            "limit": 12,
        },
        headers=_headers("PLAT", AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE),
    )
    logs_default = client.get(
        "/api/v1/administration/platform/operations/logs",
        params={"severity": "   ", "limit": 5},
        headers=_headers("PLAT", AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE),
    )

    assert all(
        response.status_code == 200
        for response in (
            dry_run_default,
            dry_run_owner,
            history_default,
            history_filtered,
            logs_default,
        )
    )
    assert source.calls[0]["params"] == [
        ("retention_days", "30"),
        ("limit", "100"),
    ]
    assert source.calls[1]["params"] == [
        ("retention_days", "14"),
        ("limit", "9"),
        ("service_id", "nex-wc"),
    ]
    assert source.calls[2]["params"] == [("limit", "100")]
    assert source.calls[3]["params"] == [
        ("limit", "12"),
        ("service_id", "nex-eos"),
        ("execution_status", "COMPLETED"),
        ("cursor", "next-page"),
    ]
    assert source.calls[4]["params"] == [("limit", "5")]


def test_platform_observability_filters_and_diagnostic_authority_are_fail_closed() -> None:
    client, source = _app()

    alerts_default = client.get(
        "/api/v1/administration/platform/operations/observability/alerts",
        headers=_headers("PLAT", AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE),
    )
    alerts_filtered = client.get(
        "/api/v1/administration/platform/operations/observability/alerts",
        params={"service_id": "nex-mo", "state": " FIRING ", "limit": 7},
        headers=_headers("PLAT", AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE),
    )
    diagnostic_denied = client.get(
        "/api/v1/administration/platform/operations/diagnostic-sessions",
        headers=_headers("TENANT", "tenant:operations:observe"),
    )

    assert alerts_default.status_code == 200
    assert alerts_filtered.status_code == 200
    assert diagnostic_denied.status_code == 401
    assert source.calls[0]["params"] == [("limit", "100")]
    assert source.calls[1]["params"] == [
        ("limit", "7"),
        ("service_id", "nex-mo"),
        ("state", "FIRING"),
    ]
    assert len(source.calls) == 2


def test_diagnostic_session_projection_is_metadata_only(
    tmp_path: Path,
    monkeypatch,
) -> None:
    evidence_root = tmp_path / "diagnostics"
    session_root = evidence_root / "session-001"
    session_root.mkdir(parents=True)
    (session_root / "manifest.json").write_text(
        json.dumps(
            {
                "session_id": "session-001",
                "mode": "DEBUG",
                "created_at": "2026-12-17T01:02:03Z",
                "retention_days": 7,
                "raw_payload_included": True,
                "manifest_sha256": "a" * 64,
                "secret_path": "/private/raw_prompt.json",
                "files": [
                    {
                        "path": "/private/raw_prompt.json",
                        "size_bytes": 41,
                        "content": "do not expose",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("NEX_DIAGNOSTIC_EVIDENCE_MODE", "DEBUG")
    monkeypatch.setenv("NEX_DIAGNOSTIC_EVIDENCE_ROOT", str(evidence_root))
    client, source = _app()

    response = client.get(
        "/api/v1/administration/platform/operations/diagnostic-sessions",
        headers=_headers("PLAT", AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE),
    )

    assert response.status_code == 200
    assert source.calls == []
    payload = response.json()
    assert payload["projection_schema_version"] == (
        "ae_platform_diagnostic_sessions.v1"
    )
    assert payload["sessions"][0] == {
        "session_id": "session-001",
        "mode": "DEBUG",
        "created_at": "2026-12-17T01:02:03Z",
        "retention_days": 7,
        "raw_content_present": True,
        "manifest_digest": "a" * 64,
        "integrity_status": "MANIFEST_AVAILABLE",
        "evidence_file_count": 1,
        "evidence_size_bytes": 41,
    }
    assert "/private" not in response.text
    assert "do not expose" not in response.text


def test_platform_operations_openapi_places_multi_owner_and_event_filters_correctly() -> None:
    ae_contract = yaml.safe_load(
        (ROOT / "contracts/openapi/nex-ae-api.openapi.yaml").read_text(
            encoding="utf-8"
        )
    )
    ag_contract = yaml.safe_load(
        (ROOT / "contracts/openapi/nex-ag.openapi.yaml").read_text(
            encoding="utf-8"
        )
    )

    ae_paths = ae_contract["paths"]
    assert ae_paths["/api/v1/administration/platform/operations/logs"]["get"][
        "x-nex-required-user-scopes"
    ] == ["workspace:use", AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE]
    assert ae_paths[
        "/api/v1/administration/platform/operations/logs/retention/{service_id}/purge"
    ]["post"]["x-nex-required-user-scopes"] == [
        "workspace:use",
        AE_PLATFORM_OPERATIONS_CONTROL_SCOPE,
    ]
    ag_paths = ag_contract["paths"]
    log_parameters = {
        item.get("name")
        for item in ag_paths["/admin/v1/operations/logs"]["get"]["parameters"]
        if isinstance(item, dict)
    }
    audit_parameters = {
        item.get("name")
        for item in ag_paths["/admin/v1/operations/audit-integrity"]["get"][
            "parameters"
        ]
        if isinstance(item, dict)
    }
    assert {"service_id", "service_ids", "event_code"} <= log_parameters
    assert "service_ids" not in audit_parameters
