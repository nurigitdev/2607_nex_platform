from __future__ import annotations

import base64
import json
from datetime import UTC, datetime

import pytest

import nex_ag.tenant_safe_operations as tenant_safe
from nex_ag.tenant_safe_operations import (
    AgTenantSafeIssueProjector,
    AgTenantSafeOperationsError,
    build_tenant_safe_issue_projection,
)
from nex_runtime import build_service_log_entry

NOW = datetime(2026, 12, 17, 8, 0, tzinfo=UTC)


def _entry(
    *,
    tenant_id: str | None,
    event_code: str,
    severity: str = "ERROR",
    outcome: str = "FAILED",
    observed_at: str = "2026-12-17T07:00:00Z",
    request_id: str = "request-1",
    incident_state: str | None = None,
) -> dict[str, object]:
    attributes: dict[str, object] = {
        "event_code": event_code,
        "outcome": outcome,
        "private_host": "redacted-by-contract",
    }
    if tenant_id is not None:
        attributes["tenant_ref"] = {"type": "oa.tenant", "id": tenant_id}
    if incident_state is not None:
        attributes.update(
            public_incident_ref="incident-private-id",
            public_incident_state=incident_state,
        )
    return build_service_log_entry(
        service_id="nex-eos",
        severity=severity,
        logger_name="private.module",
        message="private stack and business payload must not escape",
        request_id=request_id,
        attributes=attributes,
        observed_at=observed_at,
    )


def _source_statuses() -> dict[str, dict[str, object]]:
    return {
        "nex-oa": {"status": "AVAILABLE", "log_count": 0},
        "nex-ag": {"status": "AVAILABLE", "log_count": 0},
        "nex-ae-api": {"status": "AVAILABLE", "log_count": 0},
        "nex-cx": {"status": "AVAILABLE", "log_count": 0},
        "nex-mo": {"status": "DEGRADED", "error_code": "private.error"},
        "nex-wc": {"status": "AVAILABLE", "log_count": 0},
        "nex-eos": {"status": "AVAILABLE", "log_count": 2},
        "nex-wa": {"status": "NOT_CONFIGURED", "private_endpoint": "wa:8109"},
    }


def test_tenant_safe_projection_excludes_cross_tenant_raw_and_infrastructure_data() -> None:
    logs = [
        _entry(
            tenant_id="VO00",
            event_code="ACCOUNTING.POSTING.FAILED",
            incident_state="INVESTIGATING",
        ),
        _entry(
            tenant_id="VO00",
            event_code="ACCOUNTING.POSTING.FAILED",
            observed_at="2026-12-17T07:30:00Z",
            request_id="request-2",
        ),
        _entry(tenant_id="OTHER", event_code="OTHER.SECRET.FAILED"),
        _entry(tenant_id=None, event_code="PLATFORM.SHARED.FAILED"),
    ]

    projection = build_tenant_safe_issue_projection(
        "VO00",
        logs=logs,
        source_statuses=_source_statuses(),
        window_hours=24,
        window_start=datetime(2026, 12, 16, 8, 0, tzinfo=UTC),
        window_end=NOW,
        offset=0,
        limit=25,
        source_scan_truncated=False,
    )

    assert projection["projection_status"] == "PARTIAL"
    assert len(projection["issues"]) == 1
    issue = projection["issues"][0]
    assert issue | {
        "affected_reference": None,
        "support_correlation_reference": None,
    } == {
        "service_id": "nex-eos",
        "event_code": "ACCOUNTING.POSTING.FAILED",
        "category": "SERVICE",
        "reason_code": "SERVICE_ACTIVE",
        "severity_band": "ERROR",
        "current_status": "ACTIVE",
        "first_observed_at": "2026-12-17T07:00:00Z",
        "last_observed_at": "2026-12-17T07:30:00Z",
        "occurrence_band": "1-2",
        "affected_reference": None,
        "support_correlation_reference": None,
    }
    assert issue["affected_reference"]["type"] == "request"
    assert issue["affected_reference"]["id_hash"].startswith("sha256:")
    assert issue["support_correlation_reference"].startswith("sha256:")
    assert projection["public_incidents"][0]["status"] == "INVESTIGATING"
    assert projection["service_statuses"]["nex-mo"] == {
        "availability": "DEGRADED",
        "last_observed_at": None,
    }
    serialized = str(projection)
    for private_value in (
        "OTHER.SECRET.FAILED",
        "PLATFORM.SHARED.FAILED",
        "private stack",
        "private.module",
        "private.error",
        "wa:8109",
        "incident-private-id",
    ):
        assert private_value not in serialized
    assert projection["privacy"]["exact_small_cohort_count_included"] is False


class _FakeAggregator:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def aggregate(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "logs": [
                _entry(tenant_id="VO00", event_code="WORKFLOW.APPROVAL.FAILED"),
                _entry(
                    tenant_id="VO00",
                    event_code="AUTHORIZATION.SCOPE.DENIED",
                    observed_at="2026-12-17T06:00:00Z",
                ),
            ],
            "source_statuses": _source_statuses(),
            "pagination": {"next_cursor": None},
        }


def test_projector_cursor_is_window_and_tenant_bound() -> None:
    source = _FakeAggregator()
    projector = AgTenantSafeIssueProjector(source)  # type: ignore[arg-type]
    first = projector.project(
        "VO00",
        window_hours=24,
        cursor=None,
        limit=1,
        request_id="request",
        trace_id="a" * 32,
        checked_at=NOW,
    )
    cursor = first["pagination"]["next_cursor"]

    assert cursor
    assert len(first["issues"]) == 1
    second = projector.project(
        "VO00",
        window_hours=24,
        cursor=cursor,
        limit=1,
        request_id="request",
        trace_id="a" * 32,
        checked_at=datetime(2026, 12, 17, 9, 0, tzinfo=UTC),
    )
    assert len(second["issues"]) == 1
    assert second["query_window"]["observed_to"] == "2026-12-17T08:00:00Z"
    assert source.calls[0]["plan"].mode == "TENANT_SAFE"
    assert source.calls[0]["plan"].service_ids == (
        "nex-oa",
        "nex-ag",
        "nex-ae-api",
        "nex-cx",
        "nex-mo",
        "nex-wc",
        "nex-eos",
        "nex-wa",
        "nex-hr",
    )

    with pytest.raises(AgTenantSafeOperationsError, match="another scope"):
        projector.project(
            "OTHER",
            window_hours=24,
            cursor=cursor,
            limit=1,
            request_id="request",
            trace_id="a" * 32,
            checked_at=NOW,
        )
    with pytest.raises(AgTenantSafeOperationsError, match="not admitted"):
        projector.project(
            "VO00",
            window_hours=1,
            cursor=None,
            limit=1,
            request_id="request",
            trace_id="a" * 32,
            checked_at=NOW,
        )


def test_projector_rejects_invalid_budget_input_and_clock() -> None:
    with pytest.raises(ValueError, match="page budget"):
        AgTenantSafeIssueProjector(_FakeAggregator(), max_source_pages=0)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="page budget"):
        AgTenantSafeIssueProjector(  # type: ignore[arg-type]
            _FakeAggregator(), max_source_pages=tenant_safe.TENANT_SAFE_MAX_SOURCE_PAGES + 1
        )

    projector = AgTenantSafeIssueProjector(_FakeAggregator())  # type: ignore[arg-type]
    with pytest.raises(AgTenantSafeOperationsError, match="tenant_id is required"):
        projector.project(
            " ",
            window_hours=24,
            cursor=None,
            limit=1,
            request_id="request",
            trace_id="a" * 32,
            checked_at=NOW,
        )
    with pytest.raises(AgTenantSafeOperationsError, match="timezone-aware"):
        projector.project(
            "VO00",
            window_hours=24,
            cursor=None,
            limit=1,
            request_id="request",
            trace_id="a" * 32,
            checked_at=datetime(2026, 12, 17, 8, 0),
        )


def test_projector_deduplicates_pages_and_reports_truncation() -> None:
    class Source:
        def __init__(self) -> None:
            self.calls = 0

        def aggregate(self, **kwargs):
            self.calls += 1
            return {
                "logs": [
                    "ignored",
                    {"service_id": "nex-eos"},
                    _entry(tenant_id="VO00", event_code="WORK.JOB.FAILED"),
                ],
                "source_statuses": {
                    **{
                        service_id: {"status": "AVAILABLE"}
                        for service_id in tenant_safe.AG_SERVICE_LOG_SOURCE_IDS
                    },
                    "nex-eos": {
                        "status": "AVAILABLE"
                        if self.calls == 1
                        else "UNAVAILABLE"
                    },
                },
                "pagination": {"next_cursor": f"page-{self.calls}"},
            }

    source = Source()
    projector = AgTenantSafeIssueProjector(source, max_source_pages=2)  # type: ignore[arg-type]
    projection = projector.project(
        "VO00",
        window_hours=24,
        cursor=None,
        limit=500,
        request_id="request",
        trace_id="a" * 32,
        checked_at=NOW,
    )

    assert source.calls == 2
    assert projection["projection_status"] == "PARTIAL"
    assert projection["pagination"]["limit"] == 100
    assert projection["service_statuses"]["nex-eos"]["availability"] == "UNAVAILABLE"


def test_projection_handles_resolved_invalid_and_all_unavailable_sources() -> None:
    logs = [
        {**_entry(tenant_id="VO00", event_code="IGNORED.INFO", severity="INFO", outcome="SUCCESS"), "attributes": "invalid"},
        _entry(
            tenant_id="VO00",
            event_code="invalid event code",
            severity="INFO",
            outcome="SUCCESS",
        ),
        _entry(
            tenant_id="VO00",
            event_code="MODEL.PROVIDER.COMPLETED",
            severity="WARNING",
            outcome="COMPLETED",
            request_id="request-resolved",
        ),
    ]
    statuses = {
        service_id: {"status": "UNAVAILABLE"}
        for service_id in tenant_safe.AG_SERVICE_LOG_SOURCE_IDS
    }
    projection = build_tenant_safe_issue_projection(
        "VO00",
        logs=logs,
        source_statuses=statuses,
        window_hours=24,
        window_start=NOW,
        window_end=NOW,
        offset=0,
        limit=25,
        source_scan_truncated=False,
    )

    assert projection["projection_status"] == "UNAVAILABLE"
    assert projection["issues"][0]["current_status"] == "RESOLVED"
    assert projection["issues"][0]["category"] == "AI_CAPABILITY"


def test_cursor_rejects_malformed_hash_scope_offset_and_timestamp() -> None:
    def encode(value: object) -> str:
        return base64.urlsafe_b64encode(
            json.dumps(value, separators=(",", ":")).encode("utf-8")
        ).decode("ascii").rstrip("=")

    invalid_values = (
        "not-base64",
        encode([]),
        encode(
            {
                "cursor_schema_version": tenant_safe.TENANT_SAFE_CURSOR_SCHEMA_VERSION,
                "tenant_id": "VO00",
                "window_hours": 24,
                "window_end": "2026-12-17T08:00:00Z",
                "offset": 0,
                "cursor_hash": "sha256:wrong",
            }
        ),
    )
    for value in invalid_values:
        with pytest.raises(AgTenantSafeOperationsError, match="another scope"):
            tenant_safe.decode_tenant_safe_cursor(
                value, tenant_id="VO00", window_hours=24
            )

    valid = tenant_safe.encode_tenant_safe_cursor(
        tenant_id="VO00", window_hours=24, window_end=NOW, offset=0
    )
    with pytest.raises(AgTenantSafeOperationsError, match="another scope"):
        tenant_safe.decode_tenant_safe_cursor(
            valid, tenant_id="OTHER", window_hours=24
        )

    for value in (None, "bad", "2026-12-17T08:00:00"):
        with pytest.raises(AgTenantSafeOperationsError, match="another scope"):
            tenant_safe._parse_timestamp(value)


def test_private_projection_helpers_cover_categories_bands_and_incidents() -> None:
    assert tenant_safe._issue_category("AUTH.SCOPE.DENIED") == "AUTHORIZATION"
    assert tenant_safe._issue_category("WORK.JOB.FAILED") == "WORKFLOW"
    assert tenant_safe._issue_category("DATABASE.STORAGE.FAILED") == "DATA"
    assert tenant_safe._issue_category("MODEL.RERANK.FAILED") == "AI_CAPABILITY"
    assert tenant_safe._issue_category("SERVICE.UNKNOWN") == "SERVICE"
    assert [tenant_safe._occurrence_band(value) for value in (1, 3, 10, 50)] == [
        "1-2",
        "3-9",
        "10-49",
        "50+",
    ]
    assert tenant_safe._safe_source_availability({"status": "EMPTY"}) == "AVAILABLE"
    assert tenant_safe._safe_source_availability({"status": "unexpected"}) == "NOT_CONFIGURED"
    assert tenant_safe._tenant_id({"attributes": []}) is None
    assert tenant_safe._tenant_id({"attributes": {"tenant_ref": {"type": "other", "id": "VO00"}}}) is None

    incidents: dict[str, dict[str, object]] = {}
    tenant_safe._collect_public_incident(
        incidents,
        {"observed_at": "2026-12-17T07:00:00Z"},
        {"public_incident_ref": " ", "public_incident_state": "UNKNOWN"},
    )
    assert incidents == {}
    for observed_at, status in (
        ("2026-12-17T07:00:00Z", "INVESTIGATING"),
        ("2026-12-17T08:00:00Z", "RESOLVED"),
    ):
        tenant_safe._collect_public_incident(
            incidents,
            {"observed_at": observed_at},
            {
                "public_incident_ref": "incident-1",
                "public_incident_state": status,
            },
        )
    assert next(iter(incidents.values()))["status"] == "RESOLVED"


def test_source_status_merge_is_bounded_and_prefers_worse_availability() -> None:
    target: dict[str, dict[str, object]] = {}
    tenant_safe._merge_source_statuses(target, [])
    tenant_safe._merge_source_statuses(
        target,
        {
            "unknown": {"status": "UNAVAILABLE"},
            "nex-eos": "invalid",
            "nex-ag": {"status": "AVAILABLE"},
        },
    )
    tenant_safe._merge_source_statuses(
        target,
        {
            "nex-ag": {"status": "DEGRADED"},
            "nex-eos": {"status": "UNAVAILABLE"},
        },
    )
    tenant_safe._merge_source_statuses(
        target, {"nex-ag": {"status": "AVAILABLE"}}
    )
    assert target == {
        "nex-ag": {"status": "DEGRADED"},
        "nex-eos": {"status": "UNAVAILABLE"},
    }
