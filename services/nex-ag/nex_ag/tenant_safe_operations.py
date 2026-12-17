from __future__ import annotations

import base64
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from nex_ag.service_log_aggregation import (
    AG_SERVICE_LOG_MAX_AGGREGATE_SCAN,
    AG_SERVICE_LOG_SOURCE_IDS,
    AgServiceLogApiAggregator,
    AgServiceLogQueryPlan,
)

TENANT_SAFE_ISSUE_SCHEMA_VERSION = "ag_tenant_safe_issues.v1"
TENANT_SAFE_CURSOR_SCHEMA_VERSION = "ag_tenant_safe_issue_cursor.v1"
TENANT_SAFE_ALLOWED_WINDOW_HOURS = (24, 72, 168)
TENANT_SAFE_MAX_PAGE_SIZE = 100
TENANT_SAFE_DEFAULT_PAGE_SIZE = 25
TENANT_SAFE_SOURCE_PAGE_SIZE = 500
TENANT_SAFE_MAX_SOURCE_PAGES = max(
    1,
    AG_SERVICE_LOG_MAX_AGGREGATE_SCAN // TENANT_SAFE_SOURCE_PAGE_SIZE,
)

_EVENT_CODE = re.compile(r"^[A-Z][A-Z0-9_.-]{0,127}$")
_ISSUE_OUTCOMES = {
    "CONFLICT",
    "DENIED",
    "FAILED",
    "REJECTED",
    "THROTTLED",
    "UNKNOWN",
}
_RESOLVED_OUTCOMES = {"SUCCEEDED", "SUCCESS", "COMPLETED", "RESOLVED"}
_SEVERITY_ORDER = {"INFO": 0, "WARNING": 1, "ERROR": 2, "CRITICAL": 3}
_PUBLIC_INCIDENT_STATES = {"INVESTIGATING", "IDENTIFIED", "MONITORING", "RESOLVED"}


@dataclass(frozen=True)
class AgTenantSafeOperationsError(Exception):
    error_code: str
    detail: str
    status_code: int = 400
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class AgTenantSafeIssueProjector:
    log_aggregator: AgServiceLogApiAggregator
    max_source_pages: int = TENANT_SAFE_MAX_SOURCE_PAGES

    def __post_init__(self) -> None:
        if self.max_source_pages < 1 or self.max_source_pages > TENANT_SAFE_MAX_SOURCE_PAGES:
            raise ValueError("tenant-safe source page budget is invalid")

    def project(
        self,
        tenant_id: str,
        *,
        window_hours: int,
        cursor: str | None,
        limit: int,
        request_id: str,
        trace_id: str,
        checked_at: datetime,
    ) -> dict[str, Any]:
        normalized_tenant = _required_text(tenant_id, "tenant_id")
        if window_hours not in TENANT_SAFE_ALLOWED_WINDOW_HOURS:
            raise AgTenantSafeOperationsError(
                "ag.tenant_safe_window_invalid",
                "Tenant-safe observation window is not admitted.",
            )
        if checked_at.tzinfo is None:
            raise AgTenantSafeOperationsError(
                "ag.tenant_safe_clock_invalid",
                "Tenant-safe observation clock must be timezone-aware.",
                status_code=500,
            )
        normalized_limit = min(max(1, int(limit)), TENANT_SAFE_MAX_PAGE_SIZE)
        cursor_state = decode_tenant_safe_cursor(
            cursor,
            tenant_id=normalized_tenant,
            window_hours=window_hours,
        )
        window_end = (
            _parse_timestamp(cursor_state["window_end"])
            if cursor_state is not None
            else checked_at.astimezone(UTC)
        )
        offset = int(cursor_state["offset"]) if cursor_state is not None else 0
        window_start = window_end - timedelta(hours=window_hours)
        logs, source_statuses, source_scan_truncated = self._collect_logs(
            observed_from=_timestamp(window_start),
            observed_to=_timestamp(window_end),
            request_id=request_id,
            trace_id=trace_id,
        )
        return build_tenant_safe_issue_projection(
            normalized_tenant,
            logs=logs,
            source_statuses=source_statuses,
            window_hours=window_hours,
            window_start=window_start,
            window_end=window_end,
            offset=offset,
            limit=normalized_limit,
            source_scan_truncated=source_scan_truncated,
        )

    def _collect_logs(
        self,
        *,
        observed_from: str,
        observed_to: str,
        request_id: str,
        trace_id: str,
    ) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], bool]:
        plan = AgServiceLogQueryPlan(
            mode="TENANT_SAFE",
            service_ids=AG_SERVICE_LOG_SOURCE_IDS,
            selection_reason="authoritative_tenant_safe_all_owner_projection",
        )
        entries: dict[str, dict[str, Any]] = {}
        source_statuses: dict[str, dict[str, Any]] = {}
        source_cursor: str | None = None
        for _ in range(self.max_source_pages):
            page = self.log_aggregator.aggregate(
                plan=plan,
                severity=None,
                logger_name=None,
                trace_id_filter=None,
                request_id_filter=None,
                job_id=None,
                subject_type=None,
                subject_id=None,
                q=None,
                observed_from=observed_from,
                observed_to=observed_to,
                cursor=source_cursor,
                limit=TENANT_SAFE_SOURCE_PAGE_SIZE,
                request_id=request_id,
                request_trace_id=trace_id,
            )
            for entry in page.get("logs", []):
                if isinstance(entry, Mapping):
                    normalized = dict(entry)
                    log_id = normalized.get("log_id")
                    if isinstance(log_id, str):
                        entries[log_id] = normalized
            _merge_source_statuses(source_statuses, page.get("source_statuses"))
            pagination = page.get("pagination")
            source_cursor = (
                pagination.get("next_cursor")
                if isinstance(pagination, Mapping)
                and isinstance(pagination.get("next_cursor"), str)
                else None
            )
            if source_cursor is None:
                break
        return list(entries.values()), source_statuses, source_cursor is not None


def build_tenant_safe_issue_projection(
    tenant_id: str,
    *,
    logs: list[dict[str, Any]],
    source_statuses: Mapping[str, Any],
    window_hours: int,
    window_start: datetime,
    window_end: datetime,
    offset: int,
    limit: int,
    source_scan_truncated: bool,
) -> dict[str, Any]:
    tenant_logs = [entry for entry in logs if _tenant_id(entry) == tenant_id]
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    incidents: dict[str, dict[str, Any]] = {}
    last_by_service: dict[str, str] = {}
    for entry in tenant_logs:
        service_id = str(entry.get("service_id") or "")
        observed_at = str(entry.get("observed_at") or "")
        if service_id in AG_SERVICE_LOG_SOURCE_IDS and observed_at:
            previous = last_by_service.get(service_id)
            if previous is None or observed_at > previous:
                last_by_service[service_id] = observed_at
        attributes = entry.get("attributes")
        if not isinstance(attributes, Mapping):
            continue
        _collect_public_incident(incidents, entry, attributes)
        event_code = attributes.get("event_code")
        outcome = str(attributes.get("outcome") or "UNKNOWN").upper()
        severity = str(entry.get("severity") or "INFO").upper()
        if (
            not isinstance(event_code, str)
            or _EVENT_CODE.fullmatch(event_code) is None
            or not _is_issue(severity, outcome)
        ):
            continue
        key = (service_id, event_code)
        group = groups.setdefault(
            key,
            {
                "service_id": service_id,
                "event_code": event_code,
                "category": _issue_category(event_code),
                "occurrences": 0,
                "first_observed_at": observed_at,
                "last_observed_at": observed_at,
                "severity_band": severity,
                "latest_outcome": outcome,
                "latest_request_id": None,
            },
        )
        group["occurrences"] += 1
        group["first_observed_at"] = min(group["first_observed_at"], observed_at)
        if observed_at >= group["last_observed_at"]:
            group["last_observed_at"] = observed_at
            group["latest_outcome"] = outcome
            request_id = entry.get("request_id")
            group["latest_request_id"] = request_id if isinstance(request_id, str) else None
        if _SEVERITY_ORDER.get(severity, 0) > _SEVERITY_ORDER.get(
            str(group["severity_band"]), 0
        ):
            group["severity_band"] = severity

    issues = [_safe_issue(tenant_id, group) for group in groups.values()]
    issues.sort(
        key=lambda item: (
            str(item["last_observed_at"]),
            str(item["service_id"]),
            str(item["event_code"]),
        ),
        reverse=True,
    )
    page = issues[offset : offset + limit]
    next_offset = offset + len(page)
    next_cursor = (
        encode_tenant_safe_cursor(
            tenant_id=tenant_id,
            window_hours=window_hours,
            window_end=window_end,
            offset=next_offset,
        )
        if page and next_offset < len(issues)
        else None
    )
    safe_sources = {
        service_id: {
            "availability": _safe_source_availability(source_statuses.get(service_id)),
            "last_observed_at": last_by_service.get(service_id),
        }
        for service_id in AG_SERVICE_LOG_SOURCE_IDS
    }
    unavailable = sum(
        source["availability"] in {"DEGRADED", "UNAVAILABLE", "NOT_CONFIGURED"}
        for source in safe_sources.values()
    )
    projection_status = (
        "UNAVAILABLE"
        if unavailable == len(safe_sources)
        else "PARTIAL"
        if unavailable or source_scan_truncated
        else "READY"
    )
    return {
        "projection_schema_version": TENANT_SAFE_ISSUE_SCHEMA_VERSION,
        "projection_status": projection_status,
        "tenant_ref": {"type": "oa.tenant", "id": tenant_id},
        "query_window": {
            "window_hours": window_hours,
            "observed_from": _timestamp(window_start),
            "observed_to": _timestamp(window_end),
        },
        "service_statuses": safe_sources,
        "issues": page,
        "public_incidents": sorted(
            incidents.values(),
            key=lambda item: (str(item["last_observed_at"]), str(item["incident_ref"])),
            reverse=True,
        ),
        "pagination": {
            "limit": limit,
            "returned": len(page),
            "has_more": next_cursor is not None,
            "next_cursor": next_cursor,
        },
        "privacy": {
            "raw_log_included": False,
            "raw_message_included": False,
            "infrastructure_detail_included": False,
            "diagnostic_evidence_included": False,
            "cross_tenant_total_included": False,
            "exact_small_cohort_count_included": False,
        },
    }


def encode_tenant_safe_cursor(
    *,
    tenant_id: str,
    window_hours: int,
    window_end: datetime,
    offset: int,
) -> str:
    value = {
        "cursor_schema_version": TENANT_SAFE_CURSOR_SCHEMA_VERSION,
        "tenant_id": tenant_id,
        "window_hours": window_hours,
        "window_end": _timestamp(window_end),
        "offset": offset,
    }
    envelope = {**value, "cursor_hash": semantic_sha256_hash_ref(value)}
    return base64.urlsafe_b64encode(
        json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")


def decode_tenant_safe_cursor(
    cursor: str | None,
    *,
    tenant_id: str,
    window_hours: int,
) -> dict[str, Any] | None:
    if cursor is None:
        return None
    try:
        padding = "=" * (-len(cursor) % 4)
        value = json.loads(
            base64.urlsafe_b64decode((cursor + padding).encode("ascii")).decode("utf-8")
        )
    except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
        raise _cursor_error() from exc
    required = {
        "cursor_schema_version",
        "tenant_id",
        "window_hours",
        "window_end",
        "offset",
        "cursor_hash",
    }
    if not isinstance(value, dict) or set(value) != required:
        raise _cursor_error()
    unsigned = {key: value[key] for key in required if key != "cursor_hash"}
    if value["cursor_hash"] != semantic_sha256_hash_ref(unsigned):
        raise _cursor_error()
    if (
        value["cursor_schema_version"] != TENANT_SAFE_CURSOR_SCHEMA_VERSION
        or value["tenant_id"] != tenant_id
        or value["window_hours"] != window_hours
        or not isinstance(value["offset"], int)
        or value["offset"] < 0
        or value["offset"] > 10_000
    ):
        raise _cursor_error()
    _parse_timestamp(value["window_end"])
    return value


def _safe_issue(tenant_id: str, group: Mapping[str, Any]) -> dict[str, Any]:
    current_status = (
        "RESOLVED"
        if str(group["latest_outcome"]) in _RESOLVED_OUTCOMES
        else "ACTIVE"
    )
    latest_request_id = group.get("latest_request_id")
    affected_reference = (
        {
            "type": "request",
            "id_hash": semantic_sha256_hash_ref(
                {"tenant_id": tenant_id, "request_id": latest_request_id}
            ),
        }
        if isinstance(latest_request_id, str)
        else None
    )
    support_reference = semantic_sha256_hash_ref(
        {
            "tenant_id": tenant_id,
            "service_id": group["service_id"],
            "event_code": group["event_code"],
            "first_observed_at": group["first_observed_at"],
            "last_observed_at": group["last_observed_at"],
        }
    )
    return {
        "service_id": group["service_id"],
        "event_code": group["event_code"],
        "category": group["category"],
        "reason_code": f"{group['category']}_{current_status}",
        "severity_band": group["severity_band"],
        "current_status": current_status,
        "first_observed_at": group["first_observed_at"],
        "last_observed_at": group["last_observed_at"],
        "occurrence_band": _occurrence_band(int(group["occurrences"])),
        "affected_reference": affected_reference,
        "support_correlation_reference": support_reference,
    }


def _collect_public_incident(
    incidents: dict[str, dict[str, Any]],
    entry: Mapping[str, Any],
    attributes: Mapping[str, Any],
) -> None:
    incident_ref = attributes.get("public_incident_ref")
    incident_state = str(attributes.get("public_incident_state") or "").upper()
    observed_at = entry.get("observed_at")
    if (
        not isinstance(incident_ref, str)
        or not incident_ref.strip()
        or incident_state not in _PUBLIC_INCIDENT_STATES
        or not isinstance(observed_at, str)
    ):
        return
    safe_ref = semantic_sha256_hash_ref({"incident_ref": incident_ref.strip()})
    previous = incidents.get(safe_ref)
    if previous is None or observed_at >= previous["last_observed_at"]:
        incidents[safe_ref] = {
            "incident_ref": safe_ref,
            "status": incident_state,
            "message_code": f"TENANT_INCIDENT_{incident_state}",
            "last_observed_at": observed_at,
        }


def _tenant_id(entry: Mapping[str, Any]) -> str | None:
    attributes = entry.get("attributes")
    tenant_ref = attributes.get("tenant_ref") if isinstance(attributes, Mapping) else None
    if (
        not isinstance(tenant_ref, Mapping)
        or tenant_ref.get("type") != "oa.tenant"
        or not isinstance(tenant_ref.get("id"), str)
    ):
        return None
    return str(tenant_ref["id"])


def _is_issue(severity: str, outcome: str) -> bool:
    return severity in {"WARNING", "ERROR", "CRITICAL"} or outcome in _ISSUE_OUTCOMES


def _issue_category(event_code: str) -> str:
    if any(token in event_code for token in ("AUTH", "SCOPE", "DENIED", "TRUST")):
        return "AUTHORIZATION"
    if any(token in event_code for token in ("APPROVAL", "WORK", "JOB", "RUNTIME")):
        return "WORKFLOW"
    if any(token in event_code for token in ("STORAGE", "INDEX", "DOCUMENT", "DATABASE")):
        return "DATA"
    if any(token in event_code for token in ("PROVIDER", "MODEL", "EMBED", "RERANK")):
        return "AI_CAPABILITY"
    return "SERVICE"


def _occurrence_band(count: int) -> str:
    if count < 3:
        return "1-2"
    if count < 10:
        return "3-9"
    if count < 50:
        return "10-49"
    return "50+"


def _safe_source_availability(value: Any) -> str:
    status = value.get("status") if isinstance(value, Mapping) else None
    return {
        "AVAILABLE": "AVAILABLE",
        "EMPTY": "AVAILABLE",
        "DEGRADED": "DEGRADED",
        "UNAVAILABLE": "UNAVAILABLE",
        "NOT_CONFIGURED": "NOT_CONFIGURED",
    }.get(str(status), "NOT_CONFIGURED")


def _merge_source_statuses(target: dict[str, dict[str, Any]], value: Any) -> None:
    if not isinstance(value, Mapping):
        return
    priority = {"AVAILABLE": 0, "EMPTY": 0, "DEGRADED": 1, "NOT_CONFIGURED": 2, "UNAVAILABLE": 3}
    for service_id, status in value.items():
        if service_id not in AG_SERVICE_LOG_SOURCE_IDS or not isinstance(status, Mapping):
            continue
        selected = {"status": str(status.get("status") or "NOT_CONFIGURED")}
        previous = target.get(service_id)
        if previous is None or priority.get(selected["status"], 2) > priority.get(
            str(previous.get("status")), 2
        ):
            target[service_id] = selected


def _cursor_error() -> AgTenantSafeOperationsError:
    return AgTenantSafeOperationsError(
        "ag.tenant_safe_cursor_invalid",
        "Tenant-safe observation cursor is invalid or belongs to another scope.",
    )


def _required_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AgTenantSafeOperationsError(
            "ag.tenant_safe_input_invalid",
            f"{field} is required.",
        )
    return value.strip()


def _parse_timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise _cursor_error()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise _cursor_error() from exc
    if parsed.tzinfo is None:
        raise _cursor_error()
    return parsed.astimezone(UTC)


def _timestamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
