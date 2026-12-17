from __future__ import annotations

import base64
import json
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient
from nex_runtime import (
    SERVICE_RUNTIME_OPERATION_SPECS,
    SERVICE_SPECS,
    InMemoryServiceLogStore,
    ServiceLogError,
    build_service_app,
    build_service_log_entry,
    decode_owner_log_cursor,
    encode_owner_log_cursor,
    issue_mock_service_token,
    normalize_owner_log_filters,
    register_owner_service_log_projection_routes,
)
from run_migrations import load_migrations

ROOT = Path(__file__).resolve().parents[1]
TRACE_ID = "a" * 32


def _client() -> tuple[TestClient, InMemoryServiceLogStore]:
    app = build_service_app(SERVICE_SPECS["nex-cx"], environ={"NEX_PROFILE": "test"})
    store = InMemoryServiceLogStore()
    app.state._nex_service_log_store = store
    for suffix, observed_at, severity in (
        ("003", "2026-12-17T03:00:00Z", "ERROR"),
        ("002", "2026-12-17T02:00:00Z", "INFO"),
        ("001", "2026-12-17T01:00:00Z", "INFO"),
    ):
        store.append(
            build_service_log_entry(
                service_id="nex-cx",
                severity=severity,
                logger_name="nex_cx.worker",
                message=f"owner log {suffix}",
                trace_id=TRACE_ID,
                request_id=f"request-{suffix}",
                job_id=f"job-{suffix}",
                subject_ref={"type": "cx.job", "id": f"job-{suffix}"},
                attributes={
                    "operation_id": "CX.DOCUMENT.PROCESS",
                    "nested": {"authorization": "must-not-leak"},
                },
                observed_at=observed_at,
                log_id=f"log-{suffix}",
            )
        )
    return TestClient(app), store


def _headers(
    *,
    caller: str = "nex-ag",
    scopes: tuple[str, ...] = ("service:call", "operations:read"),
) -> dict[str, str]:
    token = issue_mock_service_token(
        service_id=caller,
        audience="nex-cx",
        scopes=scopes,
    )
    return {"Authorization": f"Bearer {token.access_token}"}


def test_owner_list_and_detail_projection_are_bounded_and_redacted() -> None:
    client, _ = _client()

    first = client.get(
        "/internal/v1/operations/logs",
        params={"trace_id": TRACE_ID, "limit": 2},
        headers=_headers(),
    )
    assert first.status_code == 200
    payload = first.json()
    assert payload["projection_schema_version"] == "owner_service_log_projection.v1"
    assert payload["source_service_id"] == "nex-cx"
    assert payload["source_status"] == "AVAILABLE"
    assert [item["log_id"] for item in payload["items"]] == ["log-003", "log-002"]
    assert payload["returned_count"] == 2
    assert payload["next_cursor"]
    assert payload["items"][0]["attributes"]["nested"]["authorization"] == "<redacted>"
    assert "nested.authorization" in payload["items"][0]["redacted_attribute_keys"]

    second = client.get(
        "/internal/v1/operations/logs",
        params={
            "trace_id": TRACE_ID,
            "limit": 2,
            "cursor": payload["next_cursor"],
        },
        headers=_headers(),
    )
    assert second.status_code == 200
    assert [item["log_id"] for item in second.json()["items"]] == ["log-001"]
    assert second.json()["next_cursor"] is None

    detail = client.get(
        "/internal/v1/operations/logs/log-002",
        headers=_headers(),
    )
    assert detail.status_code == 200
    assert detail.json()["item"]["log_id"] == "log-002"

    list_schema = json.loads(
        (
            ROOT
            / "contracts/schemas/common/owner_service_log_projection.v1.schema.json"
        ).read_text(encoding="utf-8")
    )
    detail_schema = json.loads(
        (
            ROOT / "contracts/schemas/common/owner_service_log_detail.v1.schema.json"
        ).read_text(encoding="utf-8")
    )
    jsonschema.validate(payload, list_schema)
    jsonschema.validate(detail.json(), detail_schema)


def test_owner_projection_filters_time_and_reports_empty_source() -> None:
    client, _ = _client()

    response = client.get(
        "/internal/v1/operations/logs",
        params={
            "severity": "info",
            "observed_from": "2026-12-17T01:30:00Z",
            "observed_to": "2026-12-17T02:30:00Z",
        },
        headers=_headers(),
    )
    assert response.status_code == 200
    assert [item["log_id"] for item in response.json()["items"]] == ["log-002"]

    empty = client.get(
        "/internal/v1/operations/logs",
        params={"request_id": "missing"},
        headers=_headers(),
    )
    assert empty.status_code == 200
    assert empty.json()["source_status"] == "EMPTY"
    assert empty.json()["items"] == []


def test_owner_projection_fails_closed_for_cursor_filter_and_authority_drift() -> None:
    client, _ = _client()
    first = client.get(
        "/internal/v1/operations/logs",
        params={"limit": 1},
        headers=_headers(),
    ).json()

    mismatched = client.get(
        "/internal/v1/operations/logs",
        params={"limit": 1, "severity": "ERROR", "cursor": first["next_cursor"]},
        headers=_headers(),
    )
    assert mismatched.status_code == 422
    assert mismatched.json()["error_code"] == "service_log_projection.cursor_invalid"

    invalid_time = client.get(
        "/internal/v1/operations/logs",
        params={
            "observed_from": "2026-12-18T00:00:00Z",
            "observed_to": "2026-12-17T00:00:00Z",
        },
        headers=_headers(),
    )
    assert invalid_time.status_code == 422
    assert invalid_time.json()["error_code"] == (
        "service_log_projection.time_range_invalid"
    )

    missing_scope = client.get(
        "/internal/v1/operations/logs",
        headers=_headers(scopes=("service:call",)),
    )
    assert missing_scope.status_code == 401

    wrong_caller = client.get(
        "/internal/v1/operations/logs",
        headers=_headers(caller="nex-mo"),
    )
    assert wrong_caller.status_code == 403
    assert wrong_caller.json()["error_code"] == (
        "SERVICE_LOG_PROJECTION_CALLER_FORBIDDEN"
    )


def test_owner_projection_rejects_invalid_filters_and_reports_missing_detail() -> None:
    client, _ = _client()

    for params, error_code in (
        ({"severity": "NOTICE"}, "service_log_projection.severity_invalid"),
        ({"logger_name": " "}, "service_log_projection.logger_name_invalid"),
        (
            {"observed_from": "not-a-time"},
            "service_log_projection.observed_from_invalid",
        ),
    ):
        response = client.get(
            "/internal/v1/operations/logs",
            params=params,
            headers=_headers(),
        )
        assert response.status_code == 422
        assert response.json()["error_code"] == error_code

    missing = client.get(
        "/internal/v1/operations/logs/missing",
        headers=_headers(),
    )
    assert missing.status_code == 404
    assert missing.json()["error_code"] == "service_log_projection.not_found"


def test_owner_projection_fails_closed_for_owner_and_store_failures() -> None:
    class MismatchedStore(InMemoryServiceLogStore):
        def list_logs(self, **kwargs):  # type: ignore[no-untyped-def]
            return [
                build_service_log_entry(
                    service_id="nex-mo",
                    severity="ERROR",
                    logger_name="nex_mo.runtime",
                    message="wrong owner",
                    observed_at="2026-12-17T03:00:00Z",
                    log_id="wrong-owner",
                )
            ]

    class TypedFailureStore(InMemoryServiceLogStore):
        def list_logs(self, **kwargs):  # type: ignore[no-untyped-def]
            raise ServiceLogError(
                error_code="service_log.store_unavailable",
                detail="service log store is unavailable",
                status_code=503,
            )

        def get_log(self, log_id: str):  # type: ignore[no-untyped-def]
            raise ServiceLogError(
                error_code="service_log.store_unavailable",
                detail="service log store is unavailable",
                status_code=503,
            )

    class UnexpectedFailureStore(InMemoryServiceLogStore):
        def list_logs(self, **kwargs):  # type: ignore[no-untyped-def]
            raise RuntimeError("private database detail")

        def get_log(self, log_id: str):  # type: ignore[no-untyped-def]
            raise RuntimeError("private database detail")

    for store, expected_error in (
        (MismatchedStore(), "service_log_projection.owner_mismatch"),
        (TypedFailureStore(), "service_log.store_unavailable"),
        (UnexpectedFailureStore(), "service_log_projection.unavailable"),
    ):
        app = build_service_app(
            SERVICE_SPECS["nex-cx"], environ={"NEX_PROFILE": "test"}
        )
        app.state._nex_service_log_store = store
        response = TestClient(app).get(
            "/internal/v1/operations/logs",
            headers=_headers(),
        )
        assert response.status_code == 503
        assert response.json()["error_code"] == expected_error
        assert "private database detail" not in response.text

    for store, expected_error in (
        (TypedFailureStore(), "service_log.store_unavailable"),
        (UnexpectedFailureStore(), "service_log_projection.unavailable"),
    ):
        app = build_service_app(
            SERVICE_SPECS["nex-cx"], environ={"NEX_PROFILE": "test"}
        )
        app.state._nex_service_log_store = store
        response = TestClient(app).get(
            "/internal/v1/operations/logs/log-001",
            headers=_headers(),
        )
        assert response.status_code == 503
        assert response.json()["error_code"] == expected_error
        assert "private database detail" not in response.text


def test_owner_cursor_and_filter_helpers_reject_tampering() -> None:
    filters = normalize_owner_log_filters(
        service_id=" nex-cx ",
        observed_from="2026-12-17T01:00:00",
    )
    assert filters["service_id"] == "nex-cx"
    assert filters["observed_from"] == "2026-12-17T01:00:00Z"

    cursor = encode_owner_log_cursor(
        service_id="nex-cx",
        query_digest="sha256:" + "1" * 64,
        observed_at="2026-12-17T03:00:00Z",
        log_id="log-003",
    )
    assert decode_owner_log_cursor(
        cursor,
        service_id="nex-cx",
        query_digest="sha256:" + "1" * 64,
    ) == {"observed_at": "2026-12-17T03:00:00Z", "log_id": "log-003"}

    decoded = json.loads(
        base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode("utf-8")
    )
    malformed_shape = base64.urlsafe_b64encode(b"[]").decode("ascii").rstrip("=")
    decoded["cursor_hash"] = "sha256:" + "0" * 64
    tampered = (
        base64.urlsafe_b64encode(
            json.dumps(decoded, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
        .decode("ascii")
        .rstrip("=")
    )
    for invalid in ("%%%", malformed_shape, tampered):
        with pytest.raises(ServiceLogError) as exc_info:
            decode_owner_log_cursor(
                invalid,
                service_id="nex-cx",
                query_digest="sha256:" + "1" * 64,
            )
        assert exc_info.value.error_code == "service_log_projection.cursor_invalid"

    with pytest.raises(ServiceLogError, match="ISO-8601"):
        encode_owner_log_cursor(
            service_id="nex-cx",
            query_digest="sha256:" + "1" * 64,
            observed_at="not-a-time",
            log_id="log-003",
        )
    with pytest.raises(ServiceLogError) as empty_service:
        normalize_owner_log_filters(service_id=" ")
    assert empty_service.value.error_code == "service_log_projection.service_id_invalid"


def test_all_owner_apps_register_the_shared_projection_contract() -> None:
    assert set(SERVICE_RUNTIME_OPERATION_SPECS) < set(SERVICE_SPECS)
    for service_id, spec in SERVICE_SPECS.items():
        app = build_service_app(spec, environ={"NEX_PROFILE": "test"})
        paths = {route.path for route in app.routes}
        assert "/internal/v1/operations/logs" in paths, service_id
        assert "/internal/v1/operations/logs/{log_id}" in paths, service_id
        route_count = len(app.routes)
        register_owner_service_log_projection_routes(app, service_id=service_id)
        assert len(app.routes) == route_count


def test_owner_migrations_complete_log_and_retention_storage() -> None:
    expected = {
        "nex-eos": "2578_eos_service_log_projection_foundation",
        "nex-wc": "1010_wc_service_log_retention_history",
        "nex-wa": "2608_wa_service_log_retention_history",
    }
    for service_id, version in expected.items():
        migration = next(
            item for item in load_migrations(service_id) if item.version == version
        )
        compact = " ".join(migration.sql.lower().split())
        assert "create table if not exists service_log_retention_history" in compact
        if service_id == "nex-eos":
            assert "create table if not exists service_log_entries" in compact
