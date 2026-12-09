"""Strict MyBee consumer for Project Code and period P&L reconciliation."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from .nex_pnl_client import admit_project_pnl_projection

PROJECT_PNL_RECONCILE_OPERATION = "FINANCE.PROJECT_PNL.RECONCILE"
PROJECT_PNL_RECONCILE_PATH = (
    "/internal/v2/finance/projects/by-code/{project_code}/pnl/"
    "{fiscal_year}/{period_no}:reconcile"
)
PROJECT_PNL_RECONCILE_SCHEMA = "eos_project_pnl_reconcile.v1"

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")
_FIELDS = frozenset(
    {
        "schema_version",
        "operation",
        "disposition",
        "tenant_id",
        "company_id",
        "project_id",
        "project_code",
        "accounting_period",
        "direct_source_pools",
        "projection",
    }
)


class ProjectPnlReconcileConsumerError(RuntimeError):
    def __init__(
        self,
        error_code: str,
        detail: str,
        *,
        status_code: int,
        retryable: bool = False,
    ) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        self.retryable = retryable
        super().__init__(detail)


@dataclass(frozen=True)
class ProjectPnlReconcileProviderRequest:
    method: str
    path: str
    operation_id: str
    tenant_id: str
    subject_id: str
    correlation_id: str


class ProjectPnlReconcileProviderTransport(Protocol):
    def send(
        self, request: ProjectPnlReconcileProviderRequest
    ) -> Mapping[str, Any]: ...


class NexProjectPnlReconcileClient:
    def __init__(self, transport: ProjectPnlReconcileProviderTransport) -> None:
        self._transport = transport

    def reconcile(
        self,
        *,
        tenant_id: str,
        project_code: str,
        fiscal_year: int,
        period_no: int,
        subject_id: str,
        correlation_id: str,
    ) -> Mapping[str, Any]:
        request = build_project_pnl_reconcile_request(
            tenant_id=tenant_id,
            project_code=project_code,
            fiscal_year=fiscal_year,
            period_no=period_no,
            subject_id=subject_id,
            correlation_id=correlation_id,
        )
        return admit_project_pnl_reconciliation(
            self._transport.send(request),
            tenant_id=request.tenant_id,
            project_code=project_code,
            fiscal_year=fiscal_year,
            period_no=period_no,
        )


class HttpProjectPnlReconcileProviderTransport:
    def __init__(
        self,
        *,
        eos_base_url: str,
        service_token: str,
        timeout_seconds: float = 30.0,
    ) -> None:
        parsed = urlparse(eos_base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise _invalid("MYBEE_PNL_RECONCILE_BASE_URL_INVALID", "http(s) URL required")
        if not isinstance(service_token, str) or not service_token.strip():
            raise _invalid(
                "MYBEE_PNL_RECONCILE_SERVICE_TOKEN_MISSING",
                "service token is required",
            )
        if timeout_seconds <= 0:
            raise _invalid(
                "MYBEE_PNL_RECONCILE_TIMEOUT_INVALID", "positive timeout required"
            )
        self._base_url = eos_base_url.rstrip("/") + "/"
        self._service_token = service_token.strip()
        self._timeout_seconds = float(timeout_seconds)

    def send(
        self, request: ProjectPnlReconcileProviderRequest
    ) -> Mapping[str, Any]:
        outgoing = Request(
            urljoin(self._base_url, request.path.lstrip("/")),
            method=request.method,
            headers={
                "Authorization": f"Bearer {self._service_token}",
                "Accept": "application/json",
                "Cache-Control": "no-store",
                "X-NeX-Tenant-Id": request.tenant_id,
                "X-NeX-Subject-Id": request.subject_id,
                "X-NeX-Correlation-Id": request.correlation_id,
            },
        )
        try:
            with urlopen(outgoing, timeout=self._timeout_seconds) as response:
                return _json_object(response.read())
        except HTTPError as exc:
            problem = _optional_json_object(exc.read())
            raise ProjectPnlReconcileConsumerError(
                str(problem.get("error_code", "EOS_PROJECT_PNL_RECONCILE_REJECTED")),
                "EOS rejected Project P&L reconciliation",
                status_code=exc.code,
                retryable=bool(problem.get("retryable", exc.code >= 500)),
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise ProjectPnlReconcileConsumerError(
                "EOS_PROJECT_PNL_RECONCILE_UNAVAILABLE",
                "EOS Project P&L reconciliation endpoint is unavailable",
                status_code=503,
                retryable=True,
            ) from exc


def build_project_pnl_reconcile_request(
    *,
    tenant_id: str,
    project_code: str,
    fiscal_year: int,
    period_no: int,
    subject_id: str,
    correlation_id: str,
) -> ProjectPnlReconcileProviderRequest:
    tenant = _scoped_id("tenant_id", tenant_id, 128)
    code = _project_code(project_code)
    year = _bounded_int("fiscal_year", fiscal_year, 1900, 9999)
    period = _bounded_int("period_no", period_no, 1, 99)
    subject = _scoped_id("subject_id", subject_id, 128)
    correlation = _scoped_id("correlation_id", correlation_id, 128)
    return ProjectPnlReconcileProviderRequest(
        method="POST",
        path=PROJECT_PNL_RECONCILE_PATH.format(
            project_code=code, fiscal_year=year, period_no=period
        ),
        operation_id=PROJECT_PNL_RECONCILE_OPERATION,
        tenant_id=tenant,
        subject_id=subject,
        correlation_id=correlation,
    )


def admit_project_pnl_reconciliation(
    value: object,
    *,
    tenant_id: str,
    project_code: str,
    fiscal_year: int,
    period_no: int,
) -> Mapping[str, Any]:
    document = _exact_object("response", value, _FIELDS)
    expected_tenant = _scoped_id("tenant_id", tenant_id, 128)
    expected_code = _project_code(project_code)
    expected_year = _bounded_int("fiscal_year", fiscal_year, 1900, 9999)
    expected_period = _bounded_int("period_no", period_no, 1, 99)
    if document.get("schema_version") != PROJECT_PNL_RECONCILE_SCHEMA:
        raise _drift("schema_version")
    if document.get("operation") != PROJECT_PNL_RECONCILE_OPERATION:
        raise _drift("operation")
    if document.get("disposition") not in {"CREATED", "EXACT_REPLAY"}:
        raise _drift("disposition")
    if document.get("tenant_id") != expected_tenant:
        raise _drift("tenant_id")
    if document.get("project_code") != expected_code:
        raise _drift("project_code")
    company_id = _uuid("company_id", document.get("company_id"))
    project_id = _uuid("project_id", document.get("project_id"))
    accounting_period = _exact_object(
        "accounting_period",
        document.get("accounting_period"),
        frozenset({"period_id", "fiscal_year", "period_no"}),
    )
    period_id = _uuid("period_id", accounting_period.get("period_id"))
    if (
        accounting_period.get("fiscal_year") != expected_year
        or accounting_period.get("period_no") != expected_period
    ):
        raise _drift("accounting_period")
    pools = document.get("direct_source_pools")
    if not isinstance(pools, list):
        raise _drift("direct_source_pools")
    admitted_pools = tuple(_admit_pool(item) for item in pools)
    projection = admit_project_pnl_projection(
        document.get("projection"),
        tenant_id=expected_tenant,
        company_id=company_id,
        project_id=project_id,
        project_code=expected_code,
        period_id=period_id,
    )
    admitted = {
        **document,
        "accounting_period": MappingProxyType(dict(accounting_period)),
        "direct_source_pools": admitted_pools,
        "projection": projection,
    }
    admitted["result_hash"] = semantic_sha256_hash_ref(document)
    return MappingProxyType(admitted)


def _admit_pool(value: object) -> Mapping[str, Any]:
    fields = frozenset(
        {
            "pool_id",
            "journal_id",
            "journal_line_no",
            "source_kind",
            "source_hash",
            "disposition",
        }
    )
    pool = _exact_object("direct_source_pool", value, fields)
    _uuid("pool_id", pool.get("pool_id"))
    _uuid("journal_id", pool.get("journal_id"))
    _bounded_int("journal_line_no", pool.get("journal_line_no"), 1, 2**31 - 1)
    if pool.get("source_kind") not in {
        "PAYROLL",
        "PURCHASE",
        "SERVICE",
        "SHARED_EXPENSE",
        "REVENUE",
        "FX_GAIN_LOSS",
        "OTHER",
    }:
        raise _drift("source_kind")
    if not _HASH_REF.fullmatch(str(pool.get("source_hash", ""))):
        raise _drift("source_hash")
    if pool.get("disposition") not in {"CREATED", "EXACT_REPLAY"}:
        raise _drift("source_pool.disposition")
    return MappingProxyType(dict(pool))


def _exact_object(name: str, value: object, fields: frozenset[str]) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != fields:
        raise _drift(name)
    return dict(value)


def _project_code(value: object) -> str:
    text = str(value).strip().upper()
    if not _PROJECT_CODE.fullmatch(text):
        raise _invalid("MYBEE_PNL_RECONCILE_PROJECT_CODE_INVALID", "invalid Project Code")
    return text


def _scoped_id(name: str, value: object, limit: int) -> str:
    text = str(value).strip()
    if len(text) > limit or not _SCOPED_ID.fullmatch(text):
        raise _invalid("MYBEE_PNL_RECONCILE_SCOPE_INVALID", f"invalid {name}")
    return text


def _uuid(name: str, value: object) -> str:
    import uuid

    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise _drift(name) from exc


def _bounded_int(name: str, value: object, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        raise _invalid("MYBEE_PNL_RECONCILE_SELECTOR_INVALID", f"invalid {name}")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(
            "MYBEE_PNL_RECONCILE_SELECTOR_INVALID", f"invalid {name}"
        ) from exc
    if parsed < minimum or parsed > maximum:
        raise _invalid("MYBEE_PNL_RECONCILE_SELECTOR_INVALID", f"invalid {name}")
    return parsed


def _json_object(raw: bytes) -> Mapping[str, Any]:
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, Mapping):
        raise _drift("response")
    return value


def _optional_json_object(raw: bytes) -> Mapping[str, Any]:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, Mapping) else {}


def _drift(field: str) -> ProjectPnlReconcileConsumerError:
    return ProjectPnlReconcileConsumerError(
        "EOS_PROJECT_PNL_RECONCILE_CONTRACT_DRIFT",
        f"EOS Project P&L reconciliation response drifted at {field}",
        status_code=503,
        retryable=True,
    )


def _invalid(code: str, detail: str) -> ProjectPnlReconcileConsumerError:
    return ProjectPnlReconcileConsumerError(
        code, detail, status_code=400, retryable=False
    )
