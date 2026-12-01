from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import problem_response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from nex_cx.authorization import authorize_cx_operations_request

CX_TENANT_OBSERVABILITY_PATH = "/internal/v1/tenant-observability/{tenant_id}"


@dataclass(frozen=True)
class CxTenantObservabilityError(Exception):
    error_code: str
    detail: str
    status_code: int = 503
    retryable: bool = True

    def __str__(self) -> str:
        return self.detail


class CxTenantObservabilitySource(Protocol):
    def get_tenant_usage(self, tenant_id: str) -> Mapping[str, Any]: ...


@dataclass
class InMemoryCxTenantObservabilitySource:
    usage_by_tenant: dict[str, dict[str, Any]] = field(default_factory=dict)

    def get_tenant_usage(self, tenant_id: str) -> Mapping[str, Any]:
        return dict(self.usage_by_tenant.get(tenant_id, {}))


class SqlAlchemyCxTenantObservabilitySource:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get_tenant_usage(self, tenant_id: str) -> Mapping[str, Any]:
        try:
            with self._session_factory() as session:
                content = (
                    session.execute(
                        text(
                            """
                        SELECT count(*) AS document_count,
                               COALESCE(sum(size_bytes), 0) AS storage_bytes,
                               max(updated_at) AS last_content_at
                        FROM cx_content_objects
                        WHERE tenant_ref_type = 'oa.tenant'
                          AND tenant_ref_id = :tenant_id
                          AND lifecycle_status = 'ACTIVE'
                        """
                        ),
                        {"tenant_id": tenant_id},
                    )
                    .mappings()
                    .one()
                )
                index = (
                    session.execute(
                        text(
                            """
                        SELECT count(DISTINCT CASE
                                   WHEN embeddings.chunk_id IS NOT NULL
                                   THEN chunks.content_object_id
                               END) AS indexed_document_count,
                               count(DISTINCT embeddings.chunk_id) AS chunk_count,
                               max(embeddings.created_at) AS last_indexed_at
                        FROM cx_chunks AS chunks
                        JOIN cx_content_objects AS content
                          ON content.content_object_id = chunks.content_object_id
                        LEFT JOIN cx_chunk_embeddings AS embeddings
                          ON embeddings.chunk_id = chunks.chunk_id
                         AND embeddings.status = 'READY'
                        WHERE content.tenant_ref_type = 'oa.tenant'
                          AND content.tenant_ref_id = :tenant_id
                          AND content.lifecycle_status = 'ACTIVE'
                        """
                        ),
                        {"tenant_id": tenant_id},
                    )
                    .mappings()
                    .one()
                )
                processing = (
                    session.execute(
                        text(
                            """
                        SELECT count(*) AS failed_job_count,
                               max(runs.updated_at) AS last_processing_at
                        FROM cx_document_processing_runs AS runs
                        WHERE runs.tenant_ref_type = 'oa.tenant'
                          AND runs.tenant_ref_id = :tenant_id
                          AND runs.status = 'FAILED'
                        """
                        ),
                        {"tenant_id": tenant_id},
                    )
                    .mappings()
                    .one()
                )
        except SQLAlchemyError as exc:
            raise CxTenantObservabilityError(
                "cx.tenant_observability_source_unavailable",
                "CX Tenant usage is temporarily unavailable.",
            ) from exc
        return {
            "document_count": int(content["document_count"] or 0),
            "storage_bytes": int(content["storage_bytes"] or 0),
            "last_content_at": content["last_content_at"],
            "indexed_document_count": int(index["indexed_document_count"] or 0),
            "chunk_count": int(index["chunk_count"] or 0),
            "last_indexed_at": index["last_indexed_at"],
            "failed_job_count": int(processing["failed_job_count"] or 0),
            "last_processing_at": processing["last_processing_at"],
        }


def build_cx_tenant_observability_projection(
    tenant_id: str,
    usage: Mapping[str, Any],
    *,
    checked_at: datetime,
) -> dict[str, Any]:
    normalized_tenant_id = _tenant_id(tenant_id)
    if checked_at.tzinfo is None:
        raise CxTenantObservabilityError(
            "cx.tenant_observability_clock_invalid",
            "CX Tenant observability clock must be timezone-aware.",
            status_code=500,
            retryable=False,
        )
    document_count = _count(usage.get("document_count"))
    indexed_document_count = _count(usage.get("indexed_document_count"))
    index_status = "EMPTY"
    if document_count > 0:
        index_status = (
            "READY" if indexed_document_count >= document_count else "PARTIAL"
        )
    return {
        "projection_schema_version": "cx_tenant_observability.v1",
        "service_id": "nex-cx",
        "tenant_ref": {"type": "oa.tenant", "id": normalized_tenant_id},
        "source_attribution": "TENANT",
        "checked_at": _timestamp(checked_at),
        "storage": {
            "active_document_count": document_count,
            "active_storage_bytes": _count(usage.get("storage_bytes")),
            "quota_status": "NOT_CONFIGURED",
            "quota_bytes": None,
        },
        "index": {
            "status": index_status,
            "indexed_document_count": indexed_document_count,
            "chunk_count": _count(usage.get("chunk_count")),
            "last_observed_at": _optional_timestamp(usage.get("last_indexed_at")),
        },
        "processing": {
            "failed_job_count": _count(usage.get("failed_job_count")),
            "last_observed_at": _optional_timestamp(
                usage.get("last_processing_at") or usage.get("last_content_at")
            ),
        },
        "privacy": {
            "private_payload_included": False,
            "object_reference_included": False,
            "owner_identity_included": False,
            "cross_tenant_total_included": False,
        },
    }


def register_cx_tenant_observability_routes(
    app: FastAPI,
    *,
    source: CxTenantObservabilitySource,
    clock: Callable[[], datetime] | None = None,
) -> None:
    selected_clock = clock or (lambda: datetime.now(UTC))

    @app.get(CX_TENANT_OBSERVABILITY_PATH, response_model=None)
    def get_cx_tenant_observability(
        tenant_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        denied = authorize_cx_operations_request(request, authorization)
        if denied is not None:
            return denied
        try:
            normalized_tenant_id = _tenant_id(tenant_id)
            return build_cx_tenant_observability_projection(
                normalized_tenant_id,
                source.get_tenant_usage(normalized_tenant_id),
                checked_at=selected_clock(),
            )
        except CxTenantObservabilityError as exc:
            return _problem(request, exc)


def _tenant_id(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > 128
    ):
        raise CxTenantObservabilityError(
            "cx.tenant_observability_tenant_invalid",
            "CX Tenant reference is invalid.",
            status_code=422,
            retryable=False,
        )
    return value


def _count(value: object) -> int:
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise CxTenantObservabilityError(
            "cx.tenant_observability_source_invalid",
            "CX Tenant usage source is invalid.",
            status_code=500,
            retryable=False,
        )
    return value


def _optional_timestamp(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise CxTenantObservabilityError(
                "cx.tenant_observability_source_invalid",
                "CX Tenant usage timestamp is invalid.",
                status_code=500,
                retryable=False,
            )
        return _timestamp(value)
    if isinstance(value, str) and value and value == value.strip():
        return value
    raise CxTenantObservabilityError(
        "cx.tenant_observability_source_invalid",
        "CX Tenant usage timestamp is invalid.",
        status_code=500,
        retryable=False,
    )


def _timestamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _problem(request: Request, exc: CxTenantObservabilityError) -> JSONResponse:
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="CX Tenant observability unavailable",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri="https://nex-platform.local/problems/cx-tenant-observability",
    )
