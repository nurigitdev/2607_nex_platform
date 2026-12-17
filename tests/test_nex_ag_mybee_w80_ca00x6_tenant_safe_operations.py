from __future__ import annotations

from datetime import UTC, datetime

import pytest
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
