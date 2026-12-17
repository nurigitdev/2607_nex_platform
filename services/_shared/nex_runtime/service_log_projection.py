from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse

from .auth import DEFAULT_SERVICE_SCOPE
from .problem import problem_response
from .semantic_hashes import semantic_sha256_hash_ref
from .service_logs import (
    DEFAULT_SERVICE_LOG_LIMIT,
    SERVICE_LOG_SCHEMA_VERSION,
    SERVICE_LOG_SEVERITIES,
    ServiceLogError,
    ServiceLogStore,
    normalize_service_log_limit,
    redact_service_log_attributes,
    service_log_store_from_app,
    validate_service_log_entry,
)
from .service_token_admission import admit_service_token_from_request

OWNER_SERVICE_LOG_LIST_SCHEMA_VERSION = "owner_service_log_projection.v1"
OWNER_SERVICE_LOG_DETAIL_SCHEMA_VERSION = "owner_service_log_detail.v1"
OWNER_SERVICE_LOG_CURSOR_SCHEMA_VERSION = "owner_service_log_cursor.v1"
OPERATIONS_READ_SCOPE = "operations:read"
OWNER_SOURCE_STATUSES = ("AVAILABLE", "EMPTY")
OWNER_SERVICE_LOG_MAX_PAGE_SIZE = 200


def register_owner_service_log_projection_routes(
    app: FastAPI,
    *,
    service_id: str,
    store: ServiceLogStore | None = None,
    expected_audience: str | None = None,
) -> None:
    if getattr(app.state, "owner_service_log_projection_routes_registered", False):
        return
    app.state.owner_service_log_projection_routes_registered = True
    audience = expected_audience or service_id

    @app.get("/internal/v1/operations/logs", response_model=None)
    def list_owner_service_logs(
        request: Request,
        authorization: str | None = Header(default=None),
        severity: str | None = None,
        logger_name: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
        job_id: str | None = None,
        subject_type: str | None = None,
        subject_id: str | None = None,
        observed_from: str | None = None,
        observed_to: str | None = None,
        cursor: str | None = None,
        limit: int = Query(default=DEFAULT_SERVICE_LOG_LIMIT, ge=1),
    ) -> dict[str, Any] | JSONResponse:
        auth_problem = _authorize_owner_log_read(
            request,
            authorization,
            expected_audience=audience,
        )
        if auth_problem is not None:
            return auth_problem
        try:
            filters = normalize_owner_log_filters(
                service_id=service_id,
                severity=severity,
                logger_name=logger_name,
                trace_id=trace_id,
                request_id=request_id,
                job_id=job_id,
                subject_type=subject_type,
                subject_id=subject_id,
                observed_from=observed_from,
                observed_to=observed_to,
            )
            query_digest = semantic_sha256_hash_ref(filters)
            boundary = decode_owner_log_cursor(
                cursor,
                service_id=service_id,
                query_digest=query_digest,
            )
            normalized_limit = min(
                normalize_service_log_limit(limit),
                OWNER_SERVICE_LOG_MAX_PAGE_SIZE,
            )
            target_store = store or service_log_store_from_app(request.app)
            entries = target_store.list_logs(
                service_id=service_id,
                severity=filters["severity"],
                logger_name=filters["logger_name"],
                trace_id=filters["trace_id"],
                request_id=filters["request_id"],
                job_id=filters["job_id"],
                subject_type=filters["subject_type"],
                subject_id=filters["subject_id"],
                observed_from=filters["observed_from"],
                observed_to=filters["observed_to"],
                before_observed_at=(
                    boundary["observed_at"] if boundary is not None else None
                ),
                before_log_id=boundary["log_id"] if boundary is not None else None,
                limit=normalized_limit + 1,
            )
            has_more = len(entries) > normalized_limit
            page = entries[:normalized_limit]
            projected = [
                _project_owner_entry(entry, service_id=service_id) for entry in page
            ]
            next_cursor = (
                encode_owner_log_cursor(
                    service_id=service_id,
                    query_digest=query_digest,
                    observed_at=projected[-1]["observed_at"],
                    log_id=projected[-1]["log_id"],
                )
                if has_more and projected
                else None
            )
            return {
                "projection_schema_version": OWNER_SERVICE_LOG_LIST_SCHEMA_VERSION,
                "source_schema_version": SERVICE_LOG_SCHEMA_VERSION,
                "source_service_id": service_id,
                "source_status": "AVAILABLE" if projected else "EMPTY",
                "query_digest": query_digest,
                "filters": filters,
                "returned_count": len(projected),
                "items": projected,
                "next_cursor": next_cursor,
            }
        except ServiceLogError as exc:
            return _owner_log_problem_response(request, exc)
        except Exception:  # noqa: BLE001 - fail closed at the store boundary.
            return _owner_log_problem_response(
                request,
                ServiceLogError(
                    error_code="service_log_projection.unavailable",
                    detail="owner service log projection is unavailable",
                    status_code=503,
                ),
            )

    @app.get("/internal/v1/operations/logs/{log_id}", response_model=None)
    def get_owner_service_log(
        log_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any] | JSONResponse:
        auth_problem = _authorize_owner_log_read(
            request,
            authorization,
            expected_audience=audience,
        )
        if auth_problem is not None:
            return auth_problem
        try:
            target_store = store or service_log_store_from_app(request.app)
            entry = target_store.get_log(log_id)
            if entry is None or entry.get("service_id") != service_id:
                return problem_response(
                    request,
                    status_code=404,
                    error_code="service_log_projection.not_found",
                    title="Service log not found",
                    detail=f"Service log was not found: {log_id}",
                    type_uri=(
                        "https://nex-platform.local/problems/"
                        "service-log-projection-not-found"
                    ),
                )
            return {
                "projection_schema_version": OWNER_SERVICE_LOG_DETAIL_SCHEMA_VERSION,
                "source_schema_version": SERVICE_LOG_SCHEMA_VERSION,
                "source_service_id": service_id,
                "source_status": "AVAILABLE",
                "item": _project_owner_entry(entry, service_id=service_id),
            }
        except ServiceLogError as exc:
            return _owner_log_problem_response(request, exc)
        except Exception:  # noqa: BLE001 - fail closed at the store boundary.
            return _owner_log_problem_response(
                request,
                ServiceLogError(
                    error_code="service_log_projection.unavailable",
                    detail="owner service log projection is unavailable",
                    status_code=503,
                ),
            )


def normalize_owner_log_filters(
    *,
    service_id: str,
    severity: str | None = None,
    logger_name: str | None = None,
    trace_id: str | None = None,
    request_id: str | None = None,
    job_id: str | None = None,
    subject_type: str | None = None,
    subject_id: str | None = None,
    observed_from: str | None = None,
    observed_to: str | None = None,
) -> dict[str, str | None]:
    normalized_severity = severity.upper() if severity is not None else None
    if (
        normalized_severity is not None
        and normalized_severity not in SERVICE_LOG_SEVERITIES
    ):
        raise ServiceLogError(
            error_code="service_log_projection.severity_invalid",
            detail="severity is not supported",
        )
    normalized_from = _optional_timestamp(observed_from, "observed_from")
    normalized_to = _optional_timestamp(observed_to, "observed_to")
    if (
        normalized_from is not None
        and normalized_to is not None
        and _parse_timestamp(normalized_from) > _parse_timestamp(normalized_to)
    ):
        raise ServiceLogError(
            error_code="service_log_projection.time_range_invalid",
            detail="observed_from must be earlier than or equal to observed_to",
        )
    return {
        "service_id": _required_text(service_id, "service_id"),
        "severity": normalized_severity,
        "logger_name": _optional_text(logger_name, "logger_name"),
        "trace_id": _optional_text(trace_id, "trace_id"),
        "request_id": _optional_text(request_id, "request_id"),
        "job_id": _optional_text(job_id, "job_id"),
        "subject_type": _optional_text(subject_type, "subject_type"),
        "subject_id": _optional_text(subject_id, "subject_id"),
        "observed_from": normalized_from,
        "observed_to": normalized_to,
    }


def encode_owner_log_cursor(
    *,
    service_id: str,
    query_digest: str,
    observed_at: str,
    log_id: str,
) -> str:
    value = {
        "cursor_schema_version": OWNER_SERVICE_LOG_CURSOR_SCHEMA_VERSION,
        "service_id": _required_text(service_id, "service_id"),
        "query_digest": _required_text(query_digest, "query_digest"),
        "observed_at": _required_timestamp(observed_at, "observed_at"),
        "log_id": _required_text(log_id, "log_id"),
    }
    envelope = {**value, "cursor_hash": semantic_sha256_hash_ref(value)}
    encoded = json.dumps(
        envelope,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(encoded).decode("ascii").rstrip("=")


def decode_owner_log_cursor(
    cursor: str | None,
    *,
    service_id: str,
    query_digest: str,
) -> dict[str, str] | None:
    if cursor is None:
        return None
    try:
        padding = "=" * (-len(cursor) % 4)
        decoded = base64.urlsafe_b64decode((cursor + padding).encode("ascii"))
        value = json.loads(decoded.decode("utf-8"))
    except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
        raise _cursor_error() from exc
    required = {
        "cursor_schema_version",
        "service_id",
        "query_digest",
        "observed_at",
        "log_id",
        "cursor_hash",
    }
    if not isinstance(value, dict) or set(value) != required:
        raise _cursor_error()
    unsigned = {key: value[key] for key in required if key != "cursor_hash"}
    if value["cursor_hash"] != semantic_sha256_hash_ref(unsigned):
        raise _cursor_error()
    if (
        value["cursor_schema_version"] != OWNER_SERVICE_LOG_CURSOR_SCHEMA_VERSION
        or value["service_id"] != service_id
        or value["query_digest"] != query_digest
    ):
        raise _cursor_error()
    return {
        "observed_at": _required_timestamp(value["observed_at"], "observed_at"),
        "log_id": _required_text(value["log_id"], "log_id"),
    }


def _project_owner_entry(
    entry: Mapping[str, Any], *, service_id: str
) -> dict[str, Any]:
    projected = deepcopy(dict(entry))
    validate_service_log_entry(projected)
    if projected["service_id"] != service_id:
        raise ServiceLogError(
            error_code="service_log_projection.owner_mismatch",
            detail="service log owner does not match the projection owner",
            status_code=503,
        )
    redaction = redact_service_log_attributes(projected["attributes"])
    projected["attributes"] = redaction["attributes"]
    projected["redacted_attribute_keys"] = sorted(
        set(projected["redacted_attribute_keys"])
        | set(redaction["redacted_attribute_keys"])
    )
    return projected


def _authorize_owner_log_read(
    request: Request,
    authorization: str | None,
    *,
    expected_audience: str,
) -> JSONResponse | None:
    admitted = admit_service_token_from_request(
        request,
        authorization,
        expected_audience=expected_audience,
        required_scopes=(DEFAULT_SERVICE_SCOPE, OPERATIONS_READ_SCOPE),
        route_class="ADMIN",
    )
    if isinstance(admitted, JSONResponse):
        return admitted
    if admitted.service_id != "nex-ag":
        return problem_response(
            request,
            status_code=403,
            error_code="SERVICE_LOG_PROJECTION_CALLER_FORBIDDEN",
            title="Authorization failed",
            detail="Owner service logs are available only to NeX-AG.",
            type_uri="https://nex-platform.local/problems/authorization-failed",
        )
    return None


def _owner_log_problem_response(request: Request, exc: ServiceLogError) -> JSONResponse:
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="Service log projection failed",
        detail=exc.detail,
        type_uri="https://nex-platform.local/problems/service-log-projection",
        retryable=exc.status_code >= 500,
    )


def _cursor_error() -> ServiceLogError:
    return ServiceLogError(
        error_code="service_log_projection.cursor_invalid",
        detail="service log cursor is invalid or does not match the query",
    )


def _optional_timestamp(value: str | None, field_name: str) -> str | None:
    return None if value is None else _required_timestamp(value, field_name)


def _required_timestamp(value: object, field_name: str) -> str:
    text = _required_text(value, field_name)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ServiceLogError(
            error_code=f"service_log_projection.{field_name}_invalid",
            detail=f"{field_name} must be an ISO-8601 timestamp",
        ) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def _optional_text(value: str | None, field_name: str) -> str | None:
    return None if value is None else _required_text(value, field_name)


def _required_text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ServiceLogError(
            error_code=f"service_log_projection.{field_name}_invalid",
            detail=f"{field_name} must be a non-empty string",
        )
    return value.strip()
