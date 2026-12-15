from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx
from mybee_ax.integrations import (
    HttpProjectPnlProviderTransport,
    NexProjectPnlClient,
    ProjectPnlConsumerError,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from nex_ae_api.service_auth import (
    AeOutboundServiceTokenError,
    resolve_ae_outbound_service_token,
)

PROJECT_PNL_GET_OPERATION = "FINANCE.PROJECT_PNL.GET"
PROJECT_BUSINESS_READINESS_GET_OPERATION = "PROJECT.BUSINESS_READINESS.GET"
PROJECT_WORK_ASSIGNMENT_LIST_OPERATION = "PROJECT.WORK_ASSIGNMENT.LIST"

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_UUID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")
_WORK_CODE = re.compile(r"^FL[0-9]{7}$")


@dataclass
class EosCanonicalReadError(RuntimeError):
    error_code: str
    detail: str
    retryable: bool = False
    status_code: int | None = None

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class HttpEosProjectPnlGetAdapter:
    base_url: str
    service_token: str | None = None
    timeout_seconds: float = 15.0
    transport: Any | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        _validate_configuration(self.base_url, self.timeout_seconds)

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        expected = {
            "tenant_id",
            "company_id",
            "requester_subject_id",
            "correlation_id",
            "project_id",
            "project_code",
            "period_id",
            "projection_version",
        }
        if not isinstance(arguments, Mapping) or set(arguments) != expected:
            raise _invalid("Project P&L arguments do not match the admitted contract.")
        tenant_id = _scoped("tenant_id", arguments["tenant_id"])
        company_id = _scoped("company_id", arguments["company_id"])
        subject_id = _scoped("requester_subject_id", arguments["requester_subject_id"])
        correlation_id = _scoped("correlation_id", arguments["correlation_id"])
        project_id = _uuid("project_id", arguments["project_id"])
        project_code = str(arguments["project_code"] or "")
        if _PROJECT_CODE.fullmatch(project_code) is None:
            raise _invalid("Project P&L project_code is invalid.")
        period_id = _scoped("period_id", arguments["period_id"])
        projection_version = _optional_positive_int(arguments["projection_version"])
        try:
            token = resolve_ae_outbound_service_token(
                self.service_token, audience="nex-eos"
            )
            result = NexProjectPnlClient(
                HttpProjectPnlProviderTransport(
                    eos_base_url=self.base_url,
                    service_token=token,
                    timeout_seconds=self.timeout_seconds,
                )
                if self.transport is None
                else self.transport
            ).get(
                tenant_id=tenant_id,
                company_id=company_id,
                project_id=project_id,
                project_code=project_code,
                period_id=period_id,
                subject_id=subject_id,
                correlation_id=correlation_id,
                projection_version=projection_version,
            )
        except AeOutboundServiceTokenError as exc:
            raise EosCanonicalReadError(
                "ae.nsl_eos_read.service_token_unavailable",
                "EOS READ authentication is unavailable.",
            ) from exc
        except ProjectPnlConsumerError as exc:
            raise EosCanonicalReadError(
                "ae.nsl_eos_read.rejected",
                "EOS rejected the Project P&L read.",
                exc.retryable,
                exc.status_code,
            ) from exc
        return _json_result("project_pnl_result_json", result)


@dataclass(frozen=True)
class HttpEosProjectBusinessReadinessAdapter:
    base_url: str
    service_token: str | None = None
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        _validate_configuration(self.base_url, self.timeout_seconds)

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        values = _project_query_arguments(arguments, optional_field="effective_on")
        payload = self._get(
            f"/internal/v2/projects/{values['project_id']}/business-readiness",
            values,
            params=(
                {}
                if values["effective_on"] is None
                else {"effective_on": values["effective_on"]}
            ),
        )
        if (
            payload.get("tenant_id") != values["tenant_id"]
            or payload.get("project_id") != values["project_id"]
            or not isinstance(payload.get("business_ready"), bool)
            or not isinstance(payload.get("source_hash"), str)
            or _HASH_REF.fullmatch(str(payload["source_hash"])) is None
        ):
            raise _response_invalid("Project business-readiness lineage is invalid.")
        return _json_result("business_readiness_result_json", payload)

    def _get(
        self,
        path: str,
        values: Mapping[str, str | None],
        *,
        params: Mapping[str, str],
    ) -> Mapping[str, Any]:
        return _http_get(self, path, values, params=params)


@dataclass(frozen=True)
class HttpEosProjectWorkAssignmentListAdapter:
    base_url: str
    service_token: str | None = None
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        _validate_configuration(self.base_url, self.timeout_seconds)

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        values = _project_query_arguments(
            arguments, optional_field="effective_on", extra="work_code_id"
        )
        params = {
            name: str(values[name])
            for name in ("effective_on", "work_code_id")
            if values[name] is not None
        }
        payload = _http_get(
            self,
            f"/internal/v2/projects/{values['project_id']}/work-assignments",
            values,
            params=params,
        )
        items = payload.get("items")
        if (
            payload.get("tenant_id") != values["tenant_id"]
            or payload.get("project_id") != values["project_id"]
            or payload.get("private_payroll_excluded") is not True
            or not isinstance(items, list)
            or payload.get("count") != len(items)
        ):
            raise _response_invalid("Project WorkAssignment lineage is invalid.")
        return _json_result("work_assignment_result_json", payload)


def _http_get(
    adapter: Any,
    path: str,
    values: Mapping[str, str | None],
    *,
    params: Mapping[str, str],
) -> Mapping[str, Any]:
    try:
        token = resolve_ae_outbound_service_token(
            adapter.service_token, audience="nex-eos"
        )
    except AeOutboundServiceTokenError as exc:
        raise EosCanonicalReadError(
            "ae.nsl_eos_read.service_token_unavailable",
            "EOS READ authentication is unavailable.",
        ) from exc
    try:
        with httpx.Client(
            transport=adapter.transport,
            timeout=adapter.timeout_seconds,
            follow_redirects=False,
        ) as client:
            response = client.get(
                adapter.base_url.rstrip("/") + path,
                params=params,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "Cache-Control": "no-store, max-age=0",
                    "X-NeX-Tenant-Id": str(values["tenant_id"]),
                    "X-NeX-Subject-Id": str(values["requester_subject_id"]),
                    "X-Service-ID": "nex-ae-api",
                },
            )
    except httpx.TimeoutException as exc:
        raise EosCanonicalReadError(
            "ae.nsl_eos_read.timeout", "EOS READ timed out.", True
        ) from exc
    except httpx.NetworkError as exc:
        raise EosCanonicalReadError(
            "ae.nsl_eos_read.connection_lost",
            "EOS READ connection was lost.",
            True,
        ) from exc
    payload = _payload(response)
    if response.status_code != 200:
        raise EosCanonicalReadError(
            "ae.nsl_eos_read.rejected",
            "EOS rejected the canonical READ.",
            response.status_code >= 500,
            response.status_code,
        )
    return payload


def _project_query_arguments(
    value: Mapping[str, Any], *, optional_field: str, extra: str | None = None
) -> dict[str, str | None]:
    fields = {"tenant_id", "requester_subject_id", "project_id", optional_field}
    if extra:
        fields.add(extra)
    if not isinstance(value, Mapping) or set(value) != fields:
        raise _invalid("Project READ arguments do not match the admitted contract.")
    result: dict[str, str | None] = {
        "tenant_id": _scoped("tenant_id", value["tenant_id"]),
        "requester_subject_id": _scoped(
            "requester_subject_id", value["requester_subject_id"]
        ),
        "project_id": _uuid("project_id", value["project_id"]),
        optional_field: _optional_date(optional_field, value[optional_field]),
    }
    if extra:
        work_code_id = str(value[extra] or "") or None
        if work_code_id is not None and _WORK_CODE.fullmatch(work_code_id) is None:
            raise _invalid("Project WorkAssignment work_code_id is invalid.")
        result[extra] = work_code_id
    return result


def _payload(response: httpx.Response) -> Mapping[str, Any]:
    try:
        payload = response.json()
    except ValueError as exc:
        raise _response_invalid("EOS READ response is not JSON.") from exc
    if not isinstance(payload, Mapping):
        raise _response_invalid("EOS READ response is not an object.")
    return payload


def _json_result(name: str, value: Mapping[str, Any]) -> dict[str, str]:
    serializable = _json_value(value)
    return {
        name: json.dumps(
            serializable,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ),
        "result_hash": semantic_sha256_hash_ref(serializable),
    }


def _json_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


def _validate_configuration(base_url: str, timeout_seconds: float) -> None:
    url = httpx.URL(base_url)
    if (
        url.scheme not in {"http", "https"}
        or not url.host
        or bool(url.username)
        or bool(url.password)
        or url.query
        or url.fragment
    ):
        raise ValueError("EOS canonical READ base URL is invalid")
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or timeout_seconds <= 0
    ):
        raise ValueError("EOS canonical READ timeout must be positive")


def _scoped(name: str, value: object) -> str:
    text = str(value or "")
    if _SCOPED_ID.fullmatch(text) is None:
        raise _invalid(f"Project READ {name} is invalid.")
    return text


def _uuid(name: str, value: object) -> str:
    text = str(value or "")
    if _UUID.fullmatch(text) is None:
        raise _invalid(f"Project READ {name} is invalid.")
    return text


def _optional_date(name: str, value: object) -> str | None:
    text = str(value or "") or None
    if text is None:
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise _invalid(f"Project READ {name} is invalid.") from exc


def _optional_positive_int(value: object) -> int | None:
    text = str(value or "")
    if not text:
        return None
    try:
        parsed = int(text)
    except ValueError as exc:
        raise _invalid("Project P&L projection_version is invalid.") from exc
    if parsed < 1:
        raise _invalid("Project P&L projection_version is invalid.")
    return parsed


def _invalid(detail: str) -> EosCanonicalReadError:
    return EosCanonicalReadError("ae.nsl_eos_read.arguments_invalid", detail)


def _response_invalid(detail: str) -> EosCanonicalReadError:
    return EosCanonicalReadError("ae.nsl_eos_read.response_invalid", detail)
