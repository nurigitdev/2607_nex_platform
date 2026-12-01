from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_cx.tenant_observability import (
    CxTenantObservabilityError,
    InMemoryCxTenantObservabilitySource,
    SqlAlchemyCxTenantObservabilitySource,
    build_cx_tenant_observability_projection,
    register_cx_tenant_observability_routes,
)
from nex_runtime import build_service_token_admission_runtime, issue_mock_service_token
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

NOW = datetime(2026, 12, 1, 2, 0, tzinfo=UTC)


def _service_headers(service_id: str = "nex-ag") -> dict[str, str]:
    token = issue_mock_service_token(
        service_id=service_id,
        audience="nex-cx",
        scopes=("service:call", "operations:read"),
    ).access_token
    return {"Authorization": f"Bearer {token}"}


def _app(source) -> FastAPI:
    app = FastAPI()
    app.state.service_token_admission = build_service_token_admission_runtime(
        expected_audience="nex-cx"
    )
    register_cx_tenant_observability_routes(app, source=source, clock=lambda: NOW)
    return app


def test_projection_is_tenant_attributed_and_private_payload_free() -> None:
    projection = build_cx_tenant_observability_projection(
        "VO00",
        {
            "document_count": 3,
            "storage_bytes": 2048,
            "indexed_document_count": 2,
            "chunk_count": 8,
            "failed_job_count": 1,
            "last_indexed_at": NOW,
        },
        checked_at=NOW,
    )

    assert projection["tenant_ref"] == {"type": "oa.tenant", "id": "VO00"}
    assert projection["storage"]["active_document_count"] == 3
    assert projection["storage"]["quota_status"] == "NOT_CONFIGURED"
    assert projection["index"]["status"] == "PARTIAL"
    assert projection["privacy"] == {
        "private_payload_included": False,
        "object_reference_included": False,
        "owner_identity_included": False,
        "cross_tenant_total_included": False,
    }
    assert "filename" not in str(projection).lower()


def test_projection_covers_empty_ready_and_fail_closed_source_values() -> None:
    empty = build_cx_tenant_observability_projection("VO00", {}, checked_at=NOW)
    ready = build_cx_tenant_observability_projection(
        "VO00",
        {
            "document_count": 1,
            "indexed_document_count": 1,
            "last_processing_at": "2026-12-01T02:00:00Z",
        },
        checked_at=NOW,
    )

    assert empty["index"]["status"] == "EMPTY"
    assert ready["index"]["status"] == "READY"
    assert ready["processing"]["last_observed_at"] == "2026-12-01T02:00:00Z"
    with pytest.raises(CxTenantObservabilityError, match="timezone-aware"):
        build_cx_tenant_observability_projection(
            "VO00",
            {},
            checked_at=datetime(2026, 12, 1, 2, 0),  # noqa: DTZ001
        )
    with pytest.raises(CxTenantObservabilityError, match="source is invalid"):
        build_cx_tenant_observability_projection(
            "VO00", {"document_count": True}, checked_at=NOW
        )
    with pytest.raises(CxTenantObservabilityError, match="timestamp is invalid"):
        build_cx_tenant_observability_projection(
            "VO00",
            {
                "last_indexed_at": datetime(2026, 12, 1, 2, 0),  # noqa: DTZ001
            },
            checked_at=NOW,
        )
    with pytest.raises(CxTenantObservabilityError, match="Tenant reference"):
        build_cx_tenant_observability_projection("", {}, checked_at=NOW)


def test_route_accepts_only_ag_operations_service() -> None:
    source = InMemoryCxTenantObservabilitySource(
        {"VO00": {"document_count": 1, "indexed_document_count": 1}}
    )
    client = TestClient(_app(source))

    assert (
        client.get(
            "/internal/v1/tenant-observability/VO00",
            headers=_service_headers(),
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/internal/v1/tenant-observability/VO00",
            headers=_service_headers("nex-ae-api"),
        ).status_code
        == 403
    )
    assert client.get("/internal/v1/tenant-observability/VO00").status_code == 401


def test_sql_source_filters_every_aggregate_by_tenant() -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as connection:
        statements = (
            """
                CREATE TABLE cx_content_objects (
                    content_object_id TEXT PRIMARY KEY,
                    tenant_ref_type TEXT NOT NULL,
                    tenant_ref_id TEXT NOT NULL,
                    lifecycle_status TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """,
            """
                CREATE TABLE cx_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    content_object_id TEXT NOT NULL
                )
                """,
            """
                CREATE TABLE cx_chunk_embeddings (
                    chunk_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """,
            """
                CREATE TABLE cx_document_processing_runs (
                    tenant_ref_type TEXT,
                    tenant_ref_id TEXT,
                    status TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """,
        )
        for statement in statements:
            connection.execute(text(statement))
        for tenant, suffix in (("VO00", "a"), ("OTHER", "b")):
            connection.execute(
                text(
                    "INSERT INTO cx_content_objects VALUES (:id, 'oa.tenant', :tenant, 'ACTIVE', 100, :now)"
                ),
                {"id": suffix, "tenant": tenant, "now": NOW.isoformat()},
            )
            connection.execute(
                text("INSERT INTO cx_chunks VALUES (:chunk, :id)"),
                {"chunk": f"chunk-{suffix}", "id": suffix},
            )
            connection.execute(
                text("INSERT INTO cx_chunk_embeddings VALUES (:chunk, 'READY', :now)"),
                {"chunk": f"chunk-{suffix}", "now": NOW.isoformat()},
            )
            connection.execute(
                text(
                    "INSERT INTO cx_document_processing_runs VALUES ('oa.tenant', :tenant, 'FAILED', :now)"
                ),
                {"tenant": tenant, "now": NOW.isoformat()},
            )
    factory: sessionmaker[Session] = sessionmaker(bind=engine)

    usage = SqlAlchemyCxTenantObservabilitySource(factory).get_tenant_usage("VO00")

    assert usage["document_count"] == 1
    assert usage["storage_bytes"] == 100
    assert usage["indexed_document_count"] == 1
    assert usage["chunk_count"] == 1
    assert usage["failed_job_count"] == 1


def test_sql_source_and_route_redact_persistence_failure() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    source = SqlAlchemyCxTenantObservabilitySource(sessionmaker(bind=engine))

    with pytest.raises(CxTenantObservabilityError) as captured:
        source.get_tenant_usage("VO00")
    assert str(captured.value) == "CX Tenant usage is temporarily unavailable."

    response = TestClient(_app(source)).get(
        "/internal/v1/tenant-observability/VO00",
        headers=_service_headers(),
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "CX Tenant usage is temporarily unavailable."
    assert "SQL" not in response.text
