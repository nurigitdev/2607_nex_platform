from __future__ import annotations

import base64
import json
import os
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx
from nex_runtime import (
    OWNER_SERVICE_LOG_DETAIL_SCHEMA_VERSION,
    OWNER_SERVICE_LOG_LIST_SCHEMA_VERSION,
    SERVICE_IDS,
    summarize_service_logs,
    validate_service_log_entry,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from nex_runtime.service_endpoints import resolve_service_endpoint

from nex_ag.service_auth import (
    AgOutboundServiceTokenError,
    resolve_ag_outbound_service_token,
)

AG_SERVICE_LOG_AGGREGATION_SCHEMA_VERSION = "ag_service_log_projection.v2"
AG_SERVICE_LOG_DETAIL_AGGREGATION_SCHEMA_VERSION = (
    "ag_service_log_detail_projection.v2"
)
AG_SERVICE_LOG_CURSOR_SCHEMA_VERSION = "ag_service_log_aggregation_cursor.v1"
AG_SERVICE_LOG_QUERY_PLAN_SCHEMA_VERSION = "ag_service_log_query_plan.v1"
AG_SERVICE_LOG_REQUIRED_SCOPES = ("service:call", "operations:read")
AG_SERVICE_LOG_SOURCE_PATH = "/internal/v1/operations/logs"
AG_SERVICE_LOG_DEFAULT_TIMEOUT_SECONDS = 5.0
AG_SERVICE_LOG_DEFAULT_MAX_WORKERS = 4
AG_SERVICE_LOG_MAX_WORKERS = 8
AG_SERVICE_LOG_OWNER_PAGE_SIZE = 200
AG_SERVICE_LOG_MAX_SOURCE_SCAN = 500
AG_SERVICE_LOG_SOURCE_IDS = tuple(SERVICE_IDS)
AG_SERVICE_LOG_MAX_AGGREGATE_SCAN = (
    len(AG_SERVICE_LOG_SOURCE_IDS) * AG_SERVICE_LOG_MAX_SOURCE_SCAN
)

HttpRequester = Callable[..., httpx.Response]


@dataclass(frozen=True)
class AgServiceLogAggregationError(Exception):
    error_code: str
    detail: str
    status_code: int = 422
    retryable: bool = False
    source_status: str | None = None

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class AgServiceLogQueryPlan:
    mode: str
    service_ids: tuple[str, ...]
    selection_reason: str

    def to_projection(self) -> dict[str, Any]:
        return {
            "query_plan_schema_version": AG_SERVICE_LOG_QUERY_PLAN_SCHEMA_VERSION,
            "mode": self.mode,
            "service_ids": list(self.service_ids),
            "selection_reason": self.selection_reason,
            "fan_out": "BOUNDED_PARALLEL",
        }


class AgOwnerServiceLogClient(Protocol):
    service_id: str

    def list_logs(
        self,
        *,
        filters: Mapping[str, str | None],
        cursor: str | None,
        limit: int,
        request_id: str,
        trace_id: str,
    ) -> dict[str, Any]: ...

    def get_log(
        self,
        log_id: str,
        *,
        request_id: str,
        trace_id: str,
    ) -> dict[str, Any] | None: ...


@dataclass(frozen=True)
class HttpAgOwnerServiceLogClient:
    service_id: str
    base_url: str
    service_token: str | None = field(default=None, repr=False)
    timeout_seconds: float = AG_SERVICE_LOG_DEFAULT_TIMEOUT_SECONDS
    requester: HttpRequester = field(
        default=httpx.request,
        repr=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        if self.service_id not in AG_SERVICE_LOG_SOURCE_IDS:
            raise ValueError("unsupported owner service log source")
        if not self.base_url or self.base_url != self.base_url.strip():
            raise ValueError("owner service log base URL is invalid")
        if self.timeout_seconds <= 0:
            raise ValueError("owner service log timeout must be positive")

    def list_logs(
        self,
        *,
        filters: Mapping[str, str | None],
        cursor: str | None,
        limit: int,
        request_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        payload = self._request(
            "GET",
            AG_SERVICE_LOG_SOURCE_PATH,
            request_id=request_id,
            trace_id=trace_id,
            params={
                **{key: value for key, value in filters.items() if value is not None},
                **({"cursor": cursor} if cursor is not None else {}),
                "limit": min(max(1, limit), AG_SERVICE_LOG_OWNER_PAGE_SIZE),
            },
        )
        if payload.get("projection_schema_version") != (
            OWNER_SERVICE_LOG_LIST_SCHEMA_VERSION
        ):
            raise _source_contract_error(self.service_id)
        if payload.get("source_service_id") != self.service_id:
            raise _source_contract_error(self.service_id)
        if payload.get("source_status") not in {"AVAILABLE", "EMPTY"}:
            raise _source_contract_error(self.service_id)
        items = payload.get("items")
        if not isinstance(items, list):
            raise _source_contract_error(self.service_id)
        validated_items = [self._validate_entry(item) for item in items]
        next_cursor = payload.get("next_cursor")
        if next_cursor is not None and not isinstance(next_cursor, str):
            raise _source_contract_error(self.service_id)
        return {
            "source_status": payload["source_status"],
            "items": validated_items,
            "next_cursor": next_cursor,
        }

    def get_log(
        self,
        log_id: str,
        *,
        request_id: str,
        trace_id: str,
    ) -> dict[str, Any] | None:
        try:
            payload = self._request(
                "GET",
                f"{AG_SERVICE_LOG_SOURCE_PATH}/{log_id}",
                request_id=request_id,
                trace_id=trace_id,
            )
        except AgServiceLogAggregationError as exc:
            if exc.status_code == 404:
                return None
            raise
        if payload.get("projection_schema_version") != (
            OWNER_SERVICE_LOG_DETAIL_SCHEMA_VERSION
        ):
            raise _source_contract_error(self.service_id)
        if payload.get("source_service_id") != self.service_id:
            raise _source_contract_error(self.service_id)
        return self._validate_entry(payload.get("item"))

    def _request(
        self,
        method: str,
        path: str,
        *,
        request_id: str,
        trace_id: str,
        params: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            token = resolve_ag_outbound_service_token(
                self.service_token,
                audience=self.service_id,
                required_scopes=AG_SERVICE_LOG_REQUIRED_SCOPES,
            )
            response = self.requester(
                method,
                f"{self.base_url.rstrip('/')}{path}",
                params=params,
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-Request-ID": request_id,
                    "traceparent": f"00-{trace_id}-00f067aa0ba902b7-01",
                    "X-Service-ID": "nex-ag",
                },
                timeout=self.timeout_seconds,
            )
        except AgOutboundServiceTokenError as exc:
            raise AgServiceLogAggregationError(
                exc.error_code,
                "owner service log authorization is unavailable",
                status_code=503,
                retryable=False,
                source_status="UNAVAILABLE",
            ) from exc
        except httpx.TimeoutException as exc:
            raise AgServiceLogAggregationError(
                "ag.service_log_source_timeout",
                "owner service log source timed out",
                status_code=503,
                retryable=True,
                source_status="UNAVAILABLE",
            ) from exc
        except httpx.HTTPError as exc:
            raise AgServiceLogAggregationError(
                "ag.service_log_source_transport_failed",
                "owner service log source is unavailable",
                status_code=503,
                retryable=True,
                source_status="UNAVAILABLE",
            ) from exc

        payload = _safe_response_json(response, service_id=self.service_id)
        if response.status_code >= 400:
            raise AgServiceLogAggregationError(
                _safe_error_code(payload.get("error_code")),
                "owner service log source rejected the request",
                status_code=response.status_code,
                retryable=bool(payload.get("retryable", response.status_code >= 500)),
                source_status=(
                    "DEGRADED" if response.status_code < 500 else "UNAVAILABLE"
                ),
            )
        return payload

    def _validate_entry(self, value: Any) -> dict[str, Any]:
        if not isinstance(value, Mapping):
            raise _source_contract_error(self.service_id)
        entry = deepcopy(dict(value))
        try:
            validate_service_log_entry(entry)
        except Exception as exc:
            raise _source_contract_error(self.service_id) from exc
        if entry["service_id"] != self.service_id:
            raise _source_contract_error(self.service_id)
        return entry


@dataclass(frozen=True)
class AgServiceLogApiAggregator:
    clients: Mapping[str, AgOwnerServiceLogClient]
    max_workers: int = AG_SERVICE_LOG_DEFAULT_MAX_WORKERS

    def __post_init__(self) -> None:
        unknown = sorted(set(self.clients) - set(AG_SERVICE_LOG_SOURCE_IDS))
        if unknown:
            raise ValueError("unsupported owner service log client")
        if self.max_workers < 1 or self.max_workers > AG_SERVICE_LOG_MAX_WORKERS:
            raise ValueError("service log aggregation worker count is invalid")

    def aggregate(
        self,
        *,
        plan: AgServiceLogQueryPlan,
        severity: str | None,
        logger_name: str | None,
        trace_id_filter: str | None,
        request_id_filter: str | None,
        job_id: str | None,
        subject_type: str | None,
        subject_id: str | None,
        q: str | None,
        observed_from: str | None,
        observed_to: str | None,
        cursor: str | None,
        limit: int,
        request_id: str,
        request_trace_id: str,
        event_code: str | None = None,
    ) -> dict[str, Any]:
        normalized_event_code = _optional_text(event_code)
        filters = {
            "severity": severity.upper() if severity is not None else None,
            "logger_name": _optional_text(logger_name),
            "trace_id": _optional_text(trace_id_filter),
            "request_id": _optional_text(request_id_filter),
            "job_id": _optional_text(job_id),
            "subject_type": _optional_text(subject_type),
            "subject_id": _optional_text(subject_id),
            "observed_from": observed_from,
            "observed_to": observed_to,
        }
        query_identity = {
            "service_ids": list(plan.service_ids),
            "filters": filters,
            "q": q,
            "event_code": normalized_event_code,
            "sort": "desc",
        }
        query_digest = semantic_sha256_hash_ref(query_identity)
        offset = decode_ag_service_log_cursor(cursor, query_digest=query_digest)
        normalized_limit = min(max(1, int(limit)), AG_SERVICE_LOG_MAX_SOURCE_SCAN)
        target_count = (
            AG_SERVICE_LOG_MAX_SOURCE_SCAN
            if q is not None or normalized_event_code is not None
            else min(AG_SERVICE_LOG_MAX_SOURCE_SCAN, offset + normalized_limit + 1)
        )

        source_results = self._fan_out_lists(
            plan.service_ids,
            filters=filters,
            target_count=target_count,
            request_id=request_id,
            trace_id=request_trace_id,
        )
        logs: list[dict[str, Any]] = []
        source_statuses: dict[str, dict[str, Any]] = {}
        has_more_source_data = False
        for service_id in plan.service_ids:
            result = source_results[service_id]
            source_statuses[service_id] = result["status"]
            logs.extend(result["items"])
            has_more_source_data = has_more_source_data or result["has_more"]
        if q is not None:
            logs = [entry for entry in logs if _matches_query(entry, q)]
        if normalized_event_code is not None:
            logs = [
                entry
                for entry in logs
                if _entry_event_code(entry) == normalized_event_code
            ]
        logs.sort(key=_service_log_sort_key, reverse=True)
        page = logs[offset : offset + normalized_limit]
        next_offset = offset + len(page)
        has_more = next_offset < len(logs) or has_more_source_data
        next_cursor = (
            encode_ag_service_log_cursor(
                query_digest=query_digest,
                offset=next_offset,
            )
            if page and has_more and next_offset < AG_SERVICE_LOG_MAX_AGGREGATE_SCAN
            else None
        )
        unavailable_count = sum(
            status["status"] in {"DEGRADED", "NOT_CONFIGURED", "UNAVAILABLE"}
            for status in source_statuses.values()
        )
        available_count = len(source_statuses) - unavailable_count
        projection_status = (
            "UNAVAILABLE"
            if available_count == 0
            else "DEGRADED" if unavailable_count else "READY"
        )
        return {
            "projection_schema_version": AG_SERVICE_LOG_AGGREGATION_SCHEMA_VERSION,
            "projection_status": projection_status,
            "checked_at": _utc_now(),
            "query_plan": plan.to_projection(),
            "query_digest": query_digest,
            "filters": {
                "service_id": (
                    plan.service_ids[0] if len(plan.service_ids) == 1 else None
                ),
                "service_ids": list(plan.service_ids),
                **filters,
                "q": q,
                "event_code": normalized_event_code,
                "since": observed_from,
                "until": observed_to,
                "sort": "desc",
                "cursor": cursor,
                "limit": normalized_limit,
            },
            "logs": page,
            "summary": summarize_service_logs(page),
            "source_statuses": source_statuses,
            "pagination": {
                "limit": normalized_limit,
                "cursor": cursor,
                "returned": len(page),
                "total_after_filters": len(logs),
                "total_scanned_after_filters": len(logs),
                "next_cursor": next_cursor,
            },
            "request_trace_id": request_trace_id,
        }

    def resolve_detail(
        self,
        log_id: str,
        *,
        service_ids: Sequence[str] | None,
        request_id: str,
        request_trace_id: str,
    ) -> dict[str, Any]:
        selected = normalize_ag_service_log_service_ids(service_ids)
        if selected is None:
            selected = AG_SERVICE_LOG_SOURCE_IDS
        results: dict[str, dict[str, Any]] = {}
        with ThreadPoolExecutor(
            max_workers=min(self.max_workers, len(selected))
        ) as executor:
            futures = {
                executor.submit(
                    self._get_from_source,
                    service_id,
                    log_id=log_id,
                    request_id=request_id,
                    trace_id=request_trace_id,
                ): service_id
                for service_id in selected
            }
            for future in as_completed(futures):
                service_id = futures[future]
                results[service_id] = future.result()
        matches = [
            result["item"]
            for result in results.values()
            if result["item"] is not None
        ]
        if len(matches) > 1:
            raise AgServiceLogAggregationError(
                "ag.service_log_identity_conflict",
                "service log identity is not unique across owner services",
                status_code=409,
            )
        if not matches:
            if all(
                result["status"]["status"] in {"NOT_CONFIGURED", "UNAVAILABLE"}
                for result in results.values()
            ):
                raise AgServiceLogAggregationError(
                    "ag.service_log_sources_unavailable",
                    "all selected owner service log sources are unavailable",
                    status_code=503,
                    retryable=True,
                )
            raise AgServiceLogAggregationError(
                "ag.service_log_not_found",
                f"Service log was not found: {log_id}",
                status_code=404,
            )
        entry = matches[0]
        source_statuses = {
            service_id: result["status"] for service_id, result in sorted(results.items())
        }
        degraded = any(
            status["status"] in {"DEGRADED", "NOT_CONFIGURED", "UNAVAILABLE"}
            for status in source_statuses.values()
        )
        return {
            "projection_schema_version": (
                AG_SERVICE_LOG_DETAIL_AGGREGATION_SCHEMA_VERSION
            ),
            "projection_status": "DEGRADED" if degraded else "READY",
            "checked_at": _utc_now(),
            "log": entry,
            "summary": _service_log_summary(entry),
            "source_statuses": source_statuses,
            "request_trace_id": request_trace_id,
        }

    def _fan_out_lists(
        self,
        service_ids: Sequence[str],
        *,
        filters: Mapping[str, str | None],
        target_count: int,
        request_id: str,
        trace_id: str,
    ) -> dict[str, dict[str, Any]]:
        results: dict[str, dict[str, Any]] = {}
        with ThreadPoolExecutor(
            max_workers=min(self.max_workers, len(service_ids))
        ) as executor:
            futures = {
                executor.submit(
                    self._collect_source_logs,
                    service_id,
                    filters=filters,
                    target_count=target_count,
                    request_id=request_id,
                    trace_id=trace_id,
                ): service_id
                for service_id in service_ids
            }
            for future in as_completed(futures):
                service_id = futures[future]
                results[service_id] = future.result()
        return results

    def _collect_source_logs(
        self,
        service_id: str,
        *,
        filters: Mapping[str, str | None],
        target_count: int,
        request_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        client = self.clients.get(service_id)
        if client is None:
            return _failed_source_result(
                "NOT_CONFIGURED",
                "ag.service_log_source_not_configured",
                retryable=False,
            )
        entries: list[dict[str, Any]] = []
        cursor: str | None = None
        try:
            while len(entries) < target_count:
                response = client.list_logs(
                    filters=filters,
                    cursor=cursor,
                    limit=min(
                        AG_SERVICE_LOG_OWNER_PAGE_SIZE,
                        target_count - len(entries),
                    ),
                    request_id=request_id,
                    trace_id=trace_id,
                )
                entries.extend(response["items"])
                cursor = response["next_cursor"]
                if cursor is None:
                    break
        except AgServiceLogAggregationError as exc:
            return _failed_source_result(
                exc.source_status or "UNAVAILABLE",
                exc.error_code,
                retryable=exc.retryable,
            )
        return {
            "items": entries,
            "has_more": cursor is not None,
            "status": {
                "status": "AVAILABLE" if entries else "EMPTY",
                "log_count": len(entries),
            },
        }

    def _get_from_source(
        self,
        service_id: str,
        *,
        log_id: str,
        request_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        client = self.clients.get(service_id)
        if client is None:
            return {
                **_failed_source_result(
                    "NOT_CONFIGURED",
                    "ag.service_log_source_not_configured",
                    retryable=False,
                ),
                "item": None,
            }
        try:
            item = client.get_log(
                log_id,
                request_id=request_id,
                trace_id=trace_id,
            )
        except AgServiceLogAggregationError as exc:
            return {
                **_failed_source_result(
                    exc.source_status or "UNAVAILABLE",
                    exc.error_code,
                    retryable=exc.retryable,
                ),
                "item": None,
            }
        return {
            "item": item,
            "items": [],
            "has_more": False,
            "status": {
                "status": "AVAILABLE" if item is not None else "EMPTY",
                "log_count": 1 if item is not None else 0,
            },
        }


def plan_ag_service_log_query(
    *,
    service_id: str | None,
    service_ids: Sequence[str] | str | None,
    trace_id: str | None,
    request_id: str | None,
    job_id: str | None,
) -> AgServiceLogQueryPlan:
    selected = normalize_ag_service_log_service_ids(service_ids)
    if service_id is not None:
        single = normalize_ag_service_log_service_ids((service_id,))
        if selected is not None and selected != single:
            raise AgServiceLogAggregationError(
                "ag.service_log_service_selection_conflict",
                "service_id and service_ids must identify the same service set",
            )
        selected = single
    correlated = any(
        _optional_text(value) is not None
        for value in (trace_id, request_id, job_id)
    )
    if correlated:
        return AgServiceLogQueryPlan(
            mode="CORRELATED",
            service_ids=AG_SERVICE_LOG_SOURCE_IDS,
            selection_reason="correlation_search_all_admitted_owner_services",
        )
    if selected is None:
        raise AgServiceLogAggregationError(
            "ag.service_log_service_selection_required",
            "ordinary time-range log queries require an explicit service selection",
            status_code=400,
        )
    return AgServiceLogQueryPlan(
        mode="TIME_RANGE",
        service_ids=selected,
        selection_reason="explicit_owner_service_selection",
    )


def normalize_ag_service_log_service_ids(
    value: Sequence[str] | str | None,
) -> tuple[str, ...] | None:
    if value is None:
        return None
    raw_values = value.split(",") if isinstance(value, str) else value
    normalized = tuple(
        dict.fromkeys(item.strip() for item in raw_values if item.strip())
    )
    if not normalized:
        raise AgServiceLogAggregationError(
            "ag.service_log_service_selection_invalid",
            "service selection must not be empty",
            status_code=400,
        )
    unknown = sorted(set(normalized) - set(AG_SERVICE_LOG_SOURCE_IDS))
    if unknown:
        raise AgServiceLogAggregationError(
            "ag.service_log_service_invalid",
            f"Unsupported service log service: {unknown[0]}",
            status_code=400,
        )
    return tuple(sorted(normalized))


def encode_ag_service_log_cursor(*, query_digest: str, offset: int) -> str:
    value = {
        "cursor_schema_version": AG_SERVICE_LOG_CURSOR_SCHEMA_VERSION,
        "query_digest": query_digest,
        "offset": offset,
    }
    envelope = {**value, "cursor_hash": semantic_sha256_hash_ref(value)}
    encoded = json.dumps(
        envelope,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(encoded).decode("ascii").rstrip("=")


def decode_ag_service_log_cursor(
    cursor: str | None,
    *,
    query_digest: str,
) -> int:
    if cursor is None:
        return 0
    try:
        padding = "=" * (-len(cursor) % 4)
        decoded = base64.urlsafe_b64decode((cursor + padding).encode("ascii"))
        value = json.loads(decoded.decode("utf-8"))
    except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
        raise _cursor_error() from exc
    required = {
        "cursor_schema_version",
        "query_digest",
        "offset",
        "cursor_hash",
    }
    if not isinstance(value, dict) or set(value) != required:
        raise _cursor_error()
    unsigned = {key: value[key] for key in required if key != "cursor_hash"}
    if value["cursor_hash"] != semantic_sha256_hash_ref(unsigned):
        raise _cursor_error()
    if (
        value["cursor_schema_version"] != AG_SERVICE_LOG_CURSOR_SCHEMA_VERSION
        or value["query_digest"] != query_digest
        or not isinstance(value["offset"], int)
        or value["offset"] < 0
        or value["offset"] >= AG_SERVICE_LOG_MAX_AGGREGATE_SCAN
    ):
        raise _cursor_error()
    return value["offset"]


def build_default_ag_service_log_api_aggregator(
    environ: Mapping[str, str] | None = None,
) -> AgServiceLogApiAggregator:
    env = os.environ if environ is None else environ
    timeout = _positive_float_env(
        env,
        "NEX_AG_SERVICE_LOG_SOURCE_TIMEOUT_SECONDS",
        AG_SERVICE_LOG_DEFAULT_TIMEOUT_SECONDS,
    )
    max_workers = _positive_int_env(
        env,
        "NEX_AG_SERVICE_LOG_MAX_WORKERS",
        AG_SERVICE_LOG_DEFAULT_MAX_WORKERS,
        maximum=AG_SERVICE_LOG_MAX_WORKERS,
    )
    clients = {
        service_id: HttpAgOwnerServiceLogClient(
            service_id=service_id,
            base_url=resolve_service_endpoint(service_id, environ=env).base_url,
            service_token=env.get(_ag_outbound_token_env(service_id)) or None,
            timeout_seconds=timeout,
        )
        for service_id in AG_SERVICE_LOG_SOURCE_IDS
    }
    return AgServiceLogApiAggregator(clients=clients, max_workers=max_workers)


def _ag_outbound_token_env(service_id: str) -> str:
    suffix = {
        "nex-oa": "OA",
        "nex-ag": "AG",
        "nex-ae-api": "AE",
        "nex-cx": "CX",
        "nex-mo": "MO",
        "nex-wc": "WC",
        "nex-eos": "EOS",
        "nex-wa": "WA",
    }[service_id]
    return f"NEX_AG_TO_{suffix}_SERVICE_TOKEN"


def _safe_response_json(
    response: httpx.Response,
    *,
    service_id: str,
) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError as exc:
        raise _source_contract_error(service_id) from exc
    if not isinstance(payload, dict):
        raise _source_contract_error(service_id)
    return payload


def _source_contract_error(service_id: str) -> AgServiceLogAggregationError:
    return AgServiceLogAggregationError(
        "ag.service_log_source_contract_invalid",
        f"owner service log response contract is invalid for {service_id}",
        status_code=502,
        retryable=False,
        source_status="DEGRADED",
    )


def _failed_source_result(
    status: str,
    error_code: str,
    *,
    retryable: bool,
) -> dict[str, Any]:
    return {
        "items": [],
        "has_more": False,
        "status": {
            "status": status,
            "log_count": 0,
            "error_code": error_code,
            "retryable": retryable,
        },
    }


def _service_log_sort_key(entry: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(entry["observed_at"]),
        str(entry["service_id"]),
        str(entry["log_id"]),
    )


def _matches_query(entry: Mapping[str, Any], query: str) -> bool:
    needle = query.casefold()
    searchable = {
        "message": entry.get("message"),
        "logger_name": entry.get("logger_name"),
        "event_code": entry.get("event_code"),
        "attributes": entry.get("attributes"),
    }
    return needle in json.dumps(
        searchable,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    ).casefold()


def _entry_event_code(entry: Mapping[str, Any]) -> str | None:
    direct = entry.get("event_code")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    attributes = entry.get("attributes")
    if isinstance(attributes, Mapping):
        nested = attributes.get("event_code")
        if isinstance(nested, str) and nested.strip():
            return nested.strip()
    return None


def _service_log_summary(entry: Mapping[str, Any]) -> dict[str, Any]:
    subject_ref = entry.get("subject_ref")
    return {
        "log_id": entry["log_id"],
        "service_id": entry["service_id"],
        "severity": entry["severity"],
        "logger_name": entry["logger_name"],
        "trace_id": entry.get("trace_id"),
        "request_id": entry.get("request_id"),
        "job_id": entry.get("job_id"),
        "subject_ref": deepcopy(subject_ref),
        "observed_at": entry["observed_at"],
        "redacted_attribute_keys": deepcopy(
            entry.get("redacted_attribute_keys", [])
        ),
    }


def _safe_error_code(value: Any) -> str:
    if isinstance(value, str) and value and len(value) <= 160:
        return value
    return "ag.service_log_source_request_failed"


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    return normalized or None


def _cursor_error() -> AgServiceLogAggregationError:
    return AgServiceLogAggregationError(
        "ag.service_log_cursor_invalid",
        "service log cursor is invalid or does not match the query",
        status_code=400,
    )


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _positive_float_env(
    env: Mapping[str, str],
    name: str,
    default: float,
) -> float:
    raw = env.get(name)
    try:
        value = default if raw in (None, "") else float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive number") from exc
    if value <= 0:
        raise ValueError(f"{name} must be a positive number")
    return value


def _positive_int_env(
    env: Mapping[str, str],
    name: str,
    default: int,
    *,
    maximum: int,
) -> int:
    raw = env.get(name)
    try:
        value = default if raw in (None, "") else int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if value < 1 or value > maximum:
        raise ValueError(f"{name} must be between 1 and {maximum}")
    return value
