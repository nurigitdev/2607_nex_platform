from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable, Mapping, MutableMapping
from copy import deepcopy
from typing import Any

from fastapi import Request

from .problem import request_id_from_headers, trace_id_from_headers
from .service_logs import (
    ServiceLogEmitResult,
    ServiceLogEmitter,
    ServiceLogStore,
    service_log_store_from_app,
)

AsgiReceive = Callable[[], Awaitable[MutableMapping[str, Any]]]
AsgiSend = Callable[[MutableMapping[str, Any]], Awaitable[None]]
AsgiApplication = Callable[
    [MutableMapping[str, Any], AsgiReceive, AsgiSend], Awaitable[None]
]

FORBIDDEN_NORMAL_LOG_PAYLOAD_KEYS = frozenset(
    {
        "agent_plan",
        "executable_plan",
        "private_document_content",
        "provider_request_body",
        "provider_response_body",
        "raw_prompt",
        "raw_user_message",
        "request_body",
        "response_body",
        "source_text",
    }
)
OPERATIONAL_LOG_OUTCOMES = frozenset(
    {
        "SUCCEEDED",
        "FAILED",
        "DENIED",
        "REJECTED",
        "NOT_FOUND",
        "CONFLICT",
        "THROTTLED",
        "RETRY_SCHEDULED",
        "IDLE",
        "STARTED",
        "STOPPED",
        "PARTIAL_FAILURE",
    }
)
_EVENT_CODE = re.compile(r"^[A-Z][A-Z0-9_.]{2,127}$")
_STATE_TENANT_KEY = "nex_authoritative_log_tenant_id"


class OperationalLogInstrumentationError(ValueError):
    pass


class InstalledProcessLogEmitter:
    def __init__(
        self,
        *,
        service_id: str,
        process_id: str,
        deployment_profile: str,
        store: ServiceLogStore,
        logger_name: str | None = None,
    ) -> None:
        self._emitter = ServiceLogEmitter(
            service_id=service_id,
            logger_name=logger_name or process_id,
            store=store,
            default_attributes={
                "process_id": _required_text(process_id, "process_id"),
                "deployment_profile": _required_text(
                    deployment_profile, "deployment_profile"
                ),
            },
        )

    def safe_emit(
        self,
        *,
        event_code: str,
        outcome: str,
        message: str,
        severity: str = "INFO",
        operation_id: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
        job_id: str | None = None,
        tenant_id: str | None = None,
        latency_ms: float | None = None,
        retryable: bool | None = None,
        error_code: str | None = None,
        attributes: Mapping[str, Any] | None = None,
    ) -> ServiceLogEmitResult:
        try:
            normalized = build_operational_log_attributes(
                event_code=event_code,
                outcome=outcome,
                operation_id=operation_id,
                tenant_id=tenant_id,
                latency_ms=latency_ms,
                retryable=retryable,
                error_code=error_code,
                attributes=attributes,
            )
        except OperationalLogInstrumentationError as exc:
            return ServiceLogEmitResult.failed(
                error_code="service_log.instrumentation_invalid",
                detail=str(exc),
                status_code=422,
            )
        return self._emitter.safe_emit(
            severity=severity,
            message=message,
            trace_id=trace_id,
            request_id=request_id,
            job_id=job_id,
            attributes=normalized,
        )


class ServiceLogHttpMiddleware:
    """Emit safe request metadata without capturing query values or bodies."""

    def __init__(
        self,
        app: AsgiApplication,
        *,
        service_id: str,
        deployment_profile: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._app = app
        self._service_id = _required_text(service_id, "service_id")
        self._deployment_profile = _required_text(
            deployment_profile, "deployment_profile"
        )
        self._clock = clock

    async def __call__(
        self,
        scope: MutableMapping[str, Any],
        receive: AsgiReceive,
        send: AsgiSend,
    ) -> None:
        if scope.get("type") != "http":
            await self._app(scope, receive, send)
            return

        request = Request(scope)
        request_id = request_id_from_headers(request)
        trace_id = trace_id_from_headers(request)
        status_code = 500
        started = self._clock()

        async def observed_send(message: MutableMapping[str, Any]) -> None:
            nonlocal status_code
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status") or 500)
            await send(message)

        try:
            await self._app(scope, receive, observed_send)
        finally:
            self._emit_request(
                scope=scope,
                request_id=request_id,
                trace_id=trace_id,
                status_code=status_code,
                latency_ms=max(0.0, (self._clock() - started) * 1000),
            )

    def _emit_request(
        self,
        *,
        scope: Mapping[str, Any],
        request_id: str,
        trace_id: str,
        status_code: int,
        latency_ms: float,
    ) -> None:
        app = scope.get("app")
        if app is None:
            return
        route = scope.get("route")
        route_template = getattr(route, "path", None) or "UNMATCHED"
        route_name = getattr(route, "name", None)
        method = str(scope.get("method") or "UNKNOWN").upper()
        outcome = _http_outcome(status_code)
        event_code = (
            "HTTP.AUTHORIZATION_DENIED"
            if status_code in {401, 403}
            else "HTTP.REQUEST_COMPLETED"
        )
        emitter = InstalledProcessLogEmitter(
            service_id=self._service_id,
            process_id=self._service_id,
            deployment_profile=self._deployment_profile,
            store=service_log_store_from_app(app),
            logger_name=f"{self._service_id}.http",
        )
        emitter.safe_emit(
            event_code=event_code,
            outcome=outcome,
            message="HTTP request completed.",
            severity=_http_severity(status_code),
            operation_id=(
                str(route_name) if isinstance(route_name, str) and route_name else None
            ),
            trace_id=trace_id,
            request_id=request_id,
            tenant_id=_authoritative_tenant_id(scope),
            latency_ms=round(latency_ms, 3),
            retryable=status_code == 429 or status_code >= 500,
            error_code=f"HTTP_{status_code}" if status_code >= 400 else None,
            attributes={
                "http_method": method,
                "http_route_template": str(route_template),
                "http_status_code": status_code,
                "tenant_attribution": (
                    "AUTHORITATIVE"
                    if _authoritative_tenant_id(scope) is not None
                    else "PLATFORM_SHARED_OR_UNAVAILABLE"
                ),
            },
        )


def bind_authoritative_log_tenant(request: Request, tenant_id: str) -> None:
    request.state.nex_authoritative_log_tenant_id = _required_text(
        tenant_id, "tenant_id"
    )


def build_operational_log_attributes(
    *,
    event_code: str,
    outcome: str,
    operation_id: str | None = None,
    tenant_id: str | None = None,
    latency_ms: float | None = None,
    retryable: bool | None = None,
    error_code: str | None = None,
    attributes: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    normalized_event = _required_text(event_code, "event_code").upper()
    if _EVENT_CODE.fullmatch(normalized_event) is None:
        raise OperationalLogInstrumentationError("event_code is invalid")
    normalized_outcome = _required_text(outcome, "outcome").upper()
    if normalized_outcome not in OPERATIONAL_LOG_OUTCOMES:
        raise OperationalLogInstrumentationError("outcome is invalid")
    if attributes is not None and not isinstance(attributes, Mapping):
        raise OperationalLogInstrumentationError("attributes must be an object")
    extra = deepcopy(dict(attributes or {}))
    _reject_forbidden_payload_keys(extra)
    result: dict[str, Any] = {
        "event_code": normalized_event,
        "outcome": normalized_outcome,
        **extra,
    }
    if operation_id is not None:
        result["operation_id"] = _required_text(operation_id, "operation_id")
    if tenant_id is not None:
        result["tenant_ref"] = {
            "type": "oa.tenant",
            "id": _required_text(tenant_id, "tenant_id"),
        }
    if latency_ms is not None:
        if isinstance(latency_ms, bool) or not isinstance(latency_ms, (int, float)):
            raise OperationalLogInstrumentationError("latency_ms must be numeric")
        if latency_ms < 0:
            raise OperationalLogInstrumentationError("latency_ms must be non-negative")
        result["latency_ms"] = round(float(latency_ms), 3)
    if retryable is not None:
        if not isinstance(retryable, bool):
            raise OperationalLogInstrumentationError("retryable must be a boolean")
        result["retryable"] = retryable
    if error_code is not None:
        result["error_code"] = _required_text(error_code, "error_code")
    return result


def _reject_forbidden_payload_keys(value: Any, path: str = "attributes") -> None:
    if isinstance(value, Mapping):
        for key, nested in value.items():
            normalized = str(key).strip().lower()
            if normalized in FORBIDDEN_NORMAL_LOG_PAYLOAD_KEYS:
                raise OperationalLogInstrumentationError(
                    f"normal operational logs must omit {path}.{key}"
                )
            _reject_forbidden_payload_keys(nested, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, nested in enumerate(value):
            _reject_forbidden_payload_keys(nested, f"{path}[{index}]")


def _authoritative_tenant_id(scope: Mapping[str, Any]) -> str | None:
    state = scope.get("state")
    if not isinstance(state, Mapping):
        return None
    tenant_id = state.get(_STATE_TENANT_KEY)
    return tenant_id if isinstance(tenant_id, str) and tenant_id.strip() else None


def _http_outcome(status_code: int) -> str:
    if status_code < 400:
        return "SUCCEEDED"
    if status_code in {401, 403}:
        return "DENIED"
    if status_code == 404:
        return "NOT_FOUND"
    if status_code == 409:
        return "CONFLICT"
    if status_code == 429:
        return "THROTTLED"
    if status_code >= 500:
        return "FAILED"
    return "REJECTED"


def _http_severity(status_code: int) -> str:
    if status_code >= 500:
        return "ERROR"
    if status_code >= 400:
        return "WARNING"
    return "INFO"


def _required_text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OperationalLogInstrumentationError(
            f"{field_name} must be a non-empty string"
        )
    return value.strip()
