from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from nex_runtime import (
    SERVICE_SPECS,
    InMemoryServiceLogStore,
    InstalledProcessLogEmitter,
    OperationalLogInstrumentationError,
    bind_authoritative_log_tenant,
    build_operational_log_attributes,
    build_service_app,
    service_log_store_from_app,
)
from nex_runtime import service_log_instrumentation as instrumentation


def test_operational_attributes_bind_additive_identity_and_reject_raw_payload() -> None:
    attributes = build_operational_log_attributes(
        event_code="queue.retry_scheduled",
        outcome="retry_scheduled",
        operation_id="PLATFORM.JOB.RETRY",
        tenant_id="VO00",
        latency_ms=12.3456,
        retryable=True,
        error_code="UPSTREAM_UNAVAILABLE",
        attributes={"attempt_count": 2},
    )

    assert attributes == {
        "event_code": "QUEUE.RETRY_SCHEDULED",
        "outcome": "RETRY_SCHEDULED",
        "operation_id": "PLATFORM.JOB.RETRY",
        "tenant_ref": {"type": "oa.tenant", "id": "VO00"},
        "latency_ms": 12.346,
        "retryable": True,
        "error_code": "UPSTREAM_UNAVAILABLE",
        "attempt_count": 2,
    }
    with pytest.raises(OperationalLogInstrumentationError, match="raw_prompt"):
        build_operational_log_attributes(
            event_code="AGENT.PLAN_COMPLETED",
            outcome="SUCCEEDED",
            attributes={"nested": {"raw_prompt": "private"}},
        )
    assert build_operational_log_attributes(
        event_code="QUEUE.WORK_COMPLETED",
        outcome="SUCCEEDED",
        attributes={"items": [{"attempt": 1}]},
    )["items"] == [{"attempt": 1}]


@pytest.mark.parametrize(
    "values",
    [
        {"event_code": "bad value", "outcome": "SUCCEEDED"},
        {"event_code": "QUEUE.WORK", "outcome": "UNKNOWN"},
        {"event_code": "QUEUE.WORK", "outcome": "SUCCEEDED", "latency_ms": -1},
        {
            "event_code": "QUEUE.WORK",
            "outcome": "SUCCEEDED",
            "retryable": "yes",
        },
        {"event_code": "QUEUE.WORK", "outcome": "SUCCEEDED", "latency_ms": True},
        {"event_code": "QUEUE.WORK", "outcome": "SUCCEEDED", "attributes": []},
        {"event_code": " ", "outcome": "SUCCEEDED"},
    ],
)
def test_operational_attribute_contract_fails_closed(values) -> None:
    with pytest.raises(OperationalLogInstrumentationError):
        build_operational_log_attributes(**values)


def test_installed_process_emitter_is_fail_open_for_logging_only() -> None:
    store = InMemoryServiceLogStore()
    emitter = InstalledProcessLogEmitter(
        service_id="nex-eos",
        process_id="nex-eos-outbox-publisher",
        deployment_profile="test",
        store=store,
    )

    emitted = emitter.safe_emit(
        event_code="OUTBOX.PUBLICATION_RETRY_SCHEDULED",
        outcome="RETRY_SCHEDULED",
        message="Outbox retry scheduled.",
        operation_id="PLATFORM.OUTBOX.PUBLISH",
        job_id="job-1",
        retryable=True,
        attributes={"attempt_count": 2},
    )
    rejected = emitter.safe_emit(
        event_code="OUTBOX.PUBLICATION_COMPLETED",
        outcome="SUCCEEDED",
        message="Must not persist raw content.",
        attributes={"provider_response_body": {"private": True}},
    )

    assert emitted.ok is True
    assert emitted.entry is not None
    assert emitted.entry["attributes"]["process_id"] == (
        "nex-eos-outbox-publisher"
    )
    assert emitted.entry["attributes"]["event_code"] == (
        "OUTBOX.PUBLICATION_RETRY_SCHEDULED"
    )
    assert rejected.ok is False
    assert rejected.error_code == "service_log.instrumentation_invalid"
    assert len(store.list_logs(service_id="nex-eos")) == 1


def test_http_instrumentation_records_only_safe_route_metadata() -> None:
    app = build_service_app(
        SERVICE_SPECS["nex-ae-api"],
        environ={"NEX_PROFILE": "test"},
    )

    @app.post("/tenants/{tenant_id}/prompt")
    def submit_prompt(
        request: Request, tenant_id: str, payload: dict[str, object]
    ) -> dict[str, object]:
        bind_authoritative_log_tenant(request, tenant_id)
        return {"accepted": bool(payload)}

    store = service_log_store_from_app(app)
    client = TestClient(app)
    response = client.post(
        "/tenants/VO00/prompt?secret_query=private",
        headers={
            "X-Request-ID": "Request-CA00X3",
            "traceparent": "00-0123456789abcdef0123456789abcdef-0123456789abcdef-01",
        },
        json={"raw_prompt": "private user content"},
    )

    assert response.status_code == 200
    entries = store.list_logs(logger_name="nex-ae-api.http")
    assert len(entries) == 1
    entry = entries[0]
    assert entry["trace_id"] == "0123456789abcdef0123456789abcdef"
    assert entry["request_id"] == "request-ca00x3"
    assert entry["attributes"] == {
        "deployment_profile": "test",
        "event_code": "HTTP.REQUEST_COMPLETED",
        "http_method": "POST",
        "http_route_template": "/tenants/{tenant_id}/prompt",
        "http_status_code": 200,
        "latency_ms": entry["attributes"]["latency_ms"],
        "operation_id": "submit_prompt",
        "outcome": "SUCCEEDED",
        "process_id": "nex-ae-api",
        "retryable": False,
        "tenant_attribution": "AUTHORITATIVE",
        "tenant_ref": {"type": "oa.tenant", "id": "VO00"},
    }
    assert entry["attributes"]["latency_ms"] >= 0
    serialized = str(entry)
    assert "private user content" not in serialized
    assert "secret_query" not in serialized
    assert "private" not in serialized


def test_http_instrumentation_classifies_denied_unmatched_and_failure() -> None:
    app = build_service_app(
        SERVICE_SPECS["nex-oa"],
        environ={"NEX_PROFILE": "test"},
    )

    @app.get("/denied")
    def denied():
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=403, content={"detail": "denied"})

    @app.get("/failure")
    def failure():
        raise RuntimeError("private failure detail")

    store = service_log_store_from_app(app)
    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/denied").status_code == 403
    assert client.get("/missing").status_code == 404
    assert client.get("/failure").status_code == 500

    entries = store.list_logs(logger_name="nex-oa.http", limit=10)
    by_status = {
        item["attributes"]["http_status_code"]: item for item in entries
    }
    assert by_status[403]["attributes"]["event_code"] == (
        "HTTP.AUTHORIZATION_DENIED"
    )
    assert by_status[403]["attributes"]["outcome"] == "DENIED"
    assert by_status[404]["attributes"]["http_route_template"] == "UNMATCHED"
    assert by_status[404]["attributes"]["outcome"] == "NOT_FOUND"
    assert by_status[500]["severity"] == "ERROR"
    assert by_status[500]["attributes"]["retryable"] is True
    assert "private failure detail" not in str(entries)


def test_http_status_helpers_cover_conflict_throttle_and_rejection() -> None:
    assert instrumentation._http_outcome(400) == "REJECTED"
    assert instrumentation._http_outcome(409) == "CONFLICT"
    assert instrumentation._http_outcome(429) == "THROTTLED"
    assert instrumentation._http_severity(399) == "INFO"
    assert instrumentation._authoritative_tenant_id({"state": None}) is None
    assert instrumentation._authoritative_tenant_id(
        {"state": {"nex_authoritative_log_tenant_id": " "}}
    ) is None


def test_http_emitter_ignores_scope_without_application() -> None:
    async def downstream(scope, receive, send):
        return None

    middleware = instrumentation.ServiceLogHttpMiddleware(
        downstream,
        service_id="nex-mo",
        deployment_profile="test",
    )
    middleware._emit_request(
        scope={},
        request_id="request-1",
        trace_id="0123456789abcdef0123456789abcdef",
        status_code=200,
        latency_ms=1,
    )


def test_http_middleware_ignores_non_http_scope_without_emitting() -> None:
    calls: list[str] = []

    async def downstream(scope, receive, send):
        calls.append(scope["type"])

    from nex_runtime import ServiceLogHttpMiddleware

    middleware = ServiceLogHttpMiddleware(
        downstream,
        service_id="nex-mo",
        deployment_profile="test",
    )
    scope = {"type": "lifespan"}
    receive = SimpleNamespace()
    send = SimpleNamespace()

    import asyncio

    asyncio.run(middleware(scope, receive, send))
    assert calls == ["lifespan"]
