from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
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
FINANCE_COST_ALLOCATION_VERIFY_OPERATION = "FINANCE.COST_ALLOCATION.VERIFY"
FINANCE_FX_RATE_RESOLVE_OPERATION = "FINANCE.FX_RATE.RESOLVE"
FINANCE_FX_RATE_HISTORY_OPERATION = "FINANCE.FX_RATE.HISTORY"
PROJECT_PROJECT_LIST_OPERATION = "PROJECT.PROJECT.LIST"
PROJECT_PROJECT_GET_OPERATION = "PROJECT.PROJECT.GET"
PROJECT_PNL_LIST_OPERATION = "FINANCE.PROJECT_PNL.LIST"
BUSINESS_PROPOSAL_LIST_OPERATION = "BUSINESS.PROPOSAL.LIST"
BUSINESS_PROPOSAL_GET_OPERATION = "BUSINESS.PROPOSAL.GET"
FINANCE_VOUCHER_LIST_OPERATION = "FINANCE.VOUCHER.LIST"
FINANCE_VOUCHER_GET_OPERATION = "FINANCE.VOUCHER.GET"
TEMPORAL_OPTIONAL_NONE = "__NONE__"

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_UUID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")
_WORK_CODE = re.compile(r"^FL[0-9]{7}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_FX_PURPOSES = frozenset(
    {
        "TRANSACTION_SPOT",
        "MONETARY_CLOSE",
        "SETTLEMENT_REFERENCE",
        "TAX_VALUATION",
    }
)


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
class HttpEosTemporalProjectListAdapter:
    base_url: str
    service_token: str | None = None
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        _validate_configuration(self.base_url, self.timeout_seconds)

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        expected = {
            "tenant_id",
            "requester_subject_id",
            "temporal_selector_json",
            "limit",
            "cursor",
        }
        organization_expected = expected | {"organization_scope_json"}
        if not isinstance(arguments, Mapping) or set(arguments) not in {
            frozenset(expected),
            frozenset(organization_expected),
        }:
            raise _invalid(
                "Temporal Project list arguments do not match the admitted contract."
            )
        values = {
            "tenant_id": _scoped("tenant_id", arguments["tenant_id"]),
            "requester_subject_id": _scoped(
                "requester_subject_id", arguments["requester_subject_id"]
            ),
        }
        request_payload = {
            "selector": _selector(arguments["temporal_selector_json"]),
            "limit": _bounded_int("limit", arguments["limit"], 1, 100),
            "cursor": _optional_temporal_text(arguments["cursor"]),
        }
        if "organization_scope_json" in arguments:
            request_payload["organization_scope"] = _selector(
                arguments["organization_scope_json"]
            )
        payload = _http_post(
            self,
            "/internal/v2/projects:temporal-list",
            values,
            payload=request_payload,
        )
        if "organization_scope_json" in arguments:
            _validate_organization_response(
                payload,
                operation_id=PROJECT_PROJECT_LIST_OPERATION,
                schema_version="eos.organization-project-list.v1",
                collection=True,
            )
        else:
            _validate_temporal_response(
                payload,
                operation_id=PROJECT_PROJECT_LIST_OPERATION,
                schema_version="eos.temporal-project-list.v1",
                collection=True,
                selector_field="selector",
            )
        return _json_result("project_list_result_json", payload)


@dataclass(frozen=True)
class HttpEosTemporalProjectGetAdapter:
    base_url: str
    service_token: str | None = None
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        _validate_configuration(self.base_url, self.timeout_seconds)

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        expected = {
            "tenant_id",
            "requester_subject_id",
            "project_code",
            "temporal_selector_json",
        }
        organization_expected = expected | {"organization_scope_json"}
        if not isinstance(arguments, Mapping) or set(arguments) not in {
            frozenset(expected),
            frozenset(organization_expected),
        }:
            raise _invalid(
                "Temporal Project get arguments do not match the admitted contract."
            )
        project_code = str(arguments["project_code"] or "")
        if _PROJECT_CODE.fullmatch(project_code) is None:
            raise _invalid("Temporal Project project_code is invalid.")
        values = {
            "tenant_id": _scoped("tenant_id", arguments["tenant_id"]),
            "requester_subject_id": _scoped(
                "requester_subject_id", arguments["requester_subject_id"]
            ),
        }
        request_payload = {
            "project_code": project_code,
            "selector": _selector(arguments["temporal_selector_json"]),
        }
        if "organization_scope_json" in arguments:
            request_payload["organization_scope"] = _selector(
                arguments["organization_scope_json"]
            )
        payload = _http_post(
            self,
            "/internal/v2/projects:temporal-get",
            values,
            payload=request_payload,
        )
        if "organization_scope_json" in arguments:
            _validate_organization_response(
                payload,
                operation_id=PROJECT_PROJECT_GET_OPERATION,
                schema_version="eos.organization-project-get.v1",
                collection=False,
            )
        else:
            _validate_temporal_response(
                payload,
                operation_id=PROJECT_PROJECT_GET_OPERATION,
                schema_version="eos.temporal-project-get.v1",
                collection=False,
                selector_field="selector",
                allow_null_item=True,
            )
        return _json_result("project_get_result_json", payload)


@dataclass(frozen=True)
class HttpEosTemporalProjectPnlListAdapter:
    base_url: str
    service_token: str | None = None
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        _validate_configuration(self.base_url, self.timeout_seconds)

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        expected = {
            "tenant_id",
            "company_id",
            "requester_subject_id",
            "temporal_selector_json",
            "limit",
            "cursor",
        }
        organization_expected = expected | {"organization_scope_json"}
        if not isinstance(arguments, Mapping) or set(arguments) not in {
            frozenset(expected),
            frozenset(organization_expected),
        }:
            raise _invalid(
                "Temporal Project P&L list arguments do not match the admitted contract."
            )
        values = _temporal_pnl_scope(arguments)
        request_payload = {
            "selector": _selector(arguments["temporal_selector_json"]),
            "limit": _bounded_int("limit", arguments["limit"], 1, 100),
            "cursor": _optional_temporal_text(arguments["cursor"]),
        }
        if "organization_scope_json" in arguments:
            request_payload["organization_scope"] = _selector(
                arguments["organization_scope_json"]
            )
        payload = _http_post(
            self,
            "/internal/v2/finance/project-pnl:temporal-list",
            values,
            payload=request_payload,
        )
        if "organization_scope_json" in arguments:
            _validate_organization_response(
                payload,
                operation_id=PROJECT_PNL_LIST_OPERATION,
                schema_version="eos.organization-project-pnl-list.v1",
                collection=True,
            )
        else:
            _validate_temporal_response(
                payload,
                operation_id=PROJECT_PNL_LIST_OPERATION,
                schema_version="eos.temporal-project-pnl-list.v1",
                collection=True,
                selector_field="applied_selector",
            )
        return _json_result("project_pnl_list_result_json", payload)


@dataclass(frozen=True)
class HttpEosTemporalProjectPnlGetAdapter:
    base_url: str
    service_token: str | None = None
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        _validate_configuration(self.base_url, self.timeout_seconds)

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        expected = {
            "tenant_id",
            "company_id",
            "requester_subject_id",
            "project_code",
            "temporal_selector_json",
            "projection_version",
        }
        organization_expected = expected | {"organization_scope_json"}
        if not isinstance(arguments, Mapping) or set(arguments) not in {
            frozenset(expected),
            frozenset(organization_expected),
        }:
            raise _invalid(
                "Temporal Project P&L get arguments do not match the admitted contract."
            )
        values = _temporal_pnl_scope(arguments)
        project_code = str(arguments["project_code"] or "")
        if _PROJECT_CODE.fullmatch(project_code) is None:
            raise _invalid("Temporal Project P&L project_code is invalid.")
        request_payload = {
            "selector": _selector(arguments["temporal_selector_json"]),
            "project_code": project_code,
            "projection_version": _optional_positive_int(
                arguments["projection_version"]
            ),
        }
        if "organization_scope_json" in arguments:
            request_payload["organization_scope"] = _selector(
                arguments["organization_scope_json"]
            )
        payload = _http_post(
            self,
            "/internal/v2/finance/project-pnl:temporal-get",
            values,
            payload=request_payload,
        )
        if "organization_scope_json" in arguments:
            _validate_organization_response(
                payload,
                operation_id=PROJECT_PNL_GET_OPERATION,
                schema_version="eos.organization-project-pnl-get.v1",
                collection=False,
            )
        else:
            _validate_temporal_response(
                payload,
                operation_id=PROJECT_PNL_GET_OPERATION,
                schema_version="eos.temporal-project-pnl-get.v2",
                collection=False,
                selector_field="applied_selector",
            )
        return _json_result("project_pnl_get_result_json", payload)


@dataclass(frozen=True)
class HttpEosOrganizationResourceReadAdapter:
    """Strict adapter for organization-scoped proposal and Voucher reads."""

    base_url: str
    operation_id: str
    path: str
    schema_version: str
    output_field: str
    identity_field: str | None = None
    service_token: str | None = None
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        _validate_configuration(self.base_url, self.timeout_seconds)
        admitted = {
            BUSINESS_PROPOSAL_LIST_OPERATION,
            BUSINESS_PROPOSAL_GET_OPERATION,
            FINANCE_VOUCHER_LIST_OPERATION,
            FINANCE_VOUCHER_GET_OPERATION,
        }
        if self.operation_id not in admitted or not self.path.startswith(
            "/internal/v2/"
        ):
            raise ValueError("Organization resource READ identity is invalid")
        if self.identity_field not in {None, "proposal_no", "voucher_no"}:
            raise ValueError("Organization resource identity field is invalid")

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        expected = {
            "tenant_id",
            "requester_subject_id",
            "resource_selector_json",
            "organization_scope_json",
        }
        if self.identity_field is None:
            expected |= {"limit", "cursor"}
        else:
            expected.add(self.identity_field)
        if not isinstance(arguments, Mapping) or set(arguments) != expected:
            raise _invalid(
                "Organization resource READ arguments do not match the admitted contract."
            )
        values = {
            "tenant_id": _scoped("tenant_id", arguments["tenant_id"]),
            "requester_subject_id": _scoped(
                "requester_subject_id", arguments["requester_subject_id"]
            ),
        }
        payload: dict[str, Any] = {
            "resource_selector": _selector(arguments["resource_selector_json"]),
            "organization_scope": _selector(arguments["organization_scope_json"]),
        }
        if self.identity_field is None:
            payload.update(
                {
                    "limit": _bounded_int("limit", arguments["limit"], 1, 100),
                    "cursor": _optional_temporal_text(arguments["cursor"]),
                }
            )
        else:
            payload[self.identity_field] = _scoped(
                self.identity_field, arguments[self.identity_field]
            )
        result = _http_post(self, self.path, values, payload=payload)
        _validate_organization_response(
            result,
            operation_id=self.operation_id,
            schema_version=self.schema_version,
            collection=self.identity_field is None,
        )
        return _json_result(self.output_field, result)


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


@dataclass(frozen=True)
class HttpEosCostAllocationVerifyAdapter:
    base_url: str
    service_token: str | None = None
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        _validate_configuration(self.base_url, self.timeout_seconds)

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        expected = {
            "tenant_id",
            "company_id",
            "requester_subject_id",
            "batch_id",
        }
        if not isinstance(arguments, Mapping) or set(arguments) != expected:
            raise _invalid("Cost Allocation verification arguments are invalid.")
        values = {
            "tenant_id": _scoped("tenant_id", arguments["tenant_id"]),
            "company_id": _uuid("company_id", arguments["company_id"]),
            "requester_subject_id": _scoped(
                "requester_subject_id", arguments["requester_subject_id"]
            ),
            "batch_id": _uuid("batch_id", arguments["batch_id"]),
        }
        payload = _http_get(
            self,
            f"/internal/v2/finance/cost-allocation-batches/{values['batch_id']}"
            "/verification",
            values,
            params={},
        )
        batch = payload.get("batch")
        if (
            payload.get("schema_version") != "eos_cost_allocation_reconciliation.v1"
            or payload.get("operation") != FINANCE_COST_ALLOCATION_VERIFY_OPERATION
            or payload.get("tenant_id") != values["tenant_id"]
            or (
                batch is not None
                and (
                    not isinstance(batch, Mapping)
                    or batch.get("company_id") != values["company_id"]
                    or batch.get("batch_id") != values["batch_id"]
                )
            )
            or not _owner_result_hash_valid(payload)
        ):
            raise _response_invalid("Cost Allocation verification lineage is invalid.")
        return _json_result("cost_allocation_verification_json", payload)


@dataclass(frozen=True)
class HttpEosFxRateResolveAdapter:
    base_url: str
    service_token: str | None = None
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        _validate_configuration(self.base_url, self.timeout_seconds)

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        values = _fx_arguments(arguments, history=False)
        params = {
            key: value
            for key, value in values.items()
            if key not in {"tenant_id", "requester_subject_id"} and value is not None
        }
        payload = _http_get(
            self,
            "/internal/v2/finance/fx-rates:resolve",
            values,
            params=params,
        )
        if (
            payload.get("schema_version") != "eos_fx_rate_resolution.v1"
            or payload.get("operation") != FINANCE_FX_RATE_RESOLVE_OPERATION
            or payload.get("tenant_id") != values["tenant_id"]
            or payload.get("company_id") != values["company_id"]
            or payload.get("purpose") != values["purpose"]
            or payload.get("base_currency") != values["base_currency"]
            or payload.get("quote_currency") != values["quote_currency"]
            or payload.get("desired_rate_date") != values["desired_rate_date"]
            or not _owner_result_hash_valid(payload)
        ):
            raise _response_invalid("FX Rate resolution lineage is invalid.")
        return _json_result("fx_rate_resolution_json", payload)


@dataclass(frozen=True)
class HttpEosFxRateHistoryAdapter:
    base_url: str
    service_token: str | None = None
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        _validate_configuration(self.base_url, self.timeout_seconds)

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        values = _fx_arguments(arguments, history=True)
        params = {
            key: value
            for key, value in values.items()
            if key not in {"tenant_id", "requester_subject_id"}
        }
        payload = _http_get(
            self,
            "/internal/v2/finance/fx-rate-snapshots",
            values,
            params=params,
        )
        snapshots = payload.get("snapshots")
        if (
            payload.get("schema_version") != "eos_fx_rate_history.v1"
            or payload.get("operation") != FINANCE_FX_RATE_HISTORY_OPERATION
            or payload.get("tenant_id") != values["tenant_id"]
            or payload.get("company_id") != values["company_id"]
            or payload.get("purpose") != values["purpose"]
            or payload.get("base_currency") != values["base_currency"]
            or payload.get("quote_currency") != values["quote_currency"]
            or payload.get("date_from") != values["date_from"]
            or payload.get("date_to") != values["date_to"]
            or not isinstance(snapshots, list)
            or payload.get("count") != len(snapshots)
            or any(
                not isinstance(item, Mapping)
                or item.get("tenant_id") != values["tenant_id"]
                or item.get("company_id") != values["company_id"]
                for item in snapshots
            )
            or not _owner_result_hash_valid(payload)
        ):
            raise _response_invalid("FX Rate history lineage is invalid.")
        return _json_result("fx_rate_history_json", payload)


def _http_get(
    adapter: Any,
    path: str,
    values: Mapping[str, Any],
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
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Cache-Control": "no-store, max-age=0",
                "X-NeX-Tenant-Id": str(values["tenant_id"]),
                "X-NeX-Subject-Id": str(values["requester_subject_id"]),
                "X-Service-ID": "nex-ae-api",
            }
            if values.get("company_id") is not None:
                headers["X-NeX-Company-Id"] = str(values["company_id"])
            response = client.get(
                adapter.base_url.rstrip("/") + path,
                params=params,
                headers=headers,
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


def _http_post(
    adapter: Any,
    path: str,
    values: Mapping[str, Any],
    *,
    payload: Mapping[str, Any],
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
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Cache-Control": "no-store, max-age=0",
                "X-NeX-Tenant-Id": str(values["tenant_id"]),
                "X-NeX-Subject-Id": str(values["requester_subject_id"]),
                "X-Service-ID": "nex-ae-api",
            }
            if values.get("company_id") is not None:
                headers["X-NeX-Company-Id"] = str(values["company_id"])
            response = client.post(
                adapter.base_url.rstrip("/") + path,
                json=dict(payload),
                headers=headers,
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
    body = _payload(response)
    if response.status_code != 200:
        raise EosCanonicalReadError(
            str(body.get("error_code") or "ae.nsl_eos_read.rejected"),
            "EOS rejected the canonical temporal READ.",
            response.status_code >= 500,
            response.status_code,
        )
    return body


def _selector(value: object) -> dict[str, Any]:
    if not isinstance(value, str):
        raise _invalid("Temporal selector must be a JSON object string.")
    try:
        selector = json.loads(value)
    except (TypeError, ValueError) as exc:
        raise _invalid("Temporal selector is not valid JSON.") from exc
    if not isinstance(selector, dict):
        raise _invalid("Temporal selector must be a JSON object.")
    return selector


def _temporal_pnl_scope(value: Mapping[str, Any]) -> dict[str, str]:
    return {
        "tenant_id": _scoped("tenant_id", value["tenant_id"]),
        "company_id": _scoped("company_id", value["company_id"]),
        "requester_subject_id": _scoped(
            "requester_subject_id", value["requester_subject_id"]
        ),
    }


def _validate_temporal_response(
    payload: Mapping[str, Any],
    *,
    operation_id: str,
    schema_version: str,
    collection: bool,
    selector_field: str,
    allow_null_item: bool = False,
) -> None:
    authority = payload.get("authority")
    query_hash = payload.get("query_hash")
    if (
        payload.get("operation_id") != operation_id
        or payload.get("schema_version") != schema_version
        or not isinstance(payload.get(selector_field), Mapping)
        or not isinstance(authority, Mapping)
        or not _temporal_authority_valid(
            payload, authority=authority, collection=collection
        )
        or not isinstance(query_hash, str)
        or _HASH_REF.fullmatch(query_hash) is None
        or not _temporal_result_hash_valid(payload)
    ):
        raise _response_invalid("Temporal READ authority or lineage is invalid.")
    if collection:
        if not isinstance(payload.get("items"), list):
            raise _response_invalid("Temporal READ collection is invalid.")
        return
    item = payload.get("item")
    if not isinstance(item, Mapping) and not (allow_null_item and item is None):
        raise _response_invalid("Temporal READ item is invalid.")


def _validate_organization_response(
    payload: Mapping[str, Any],
    *,
    operation_id: str,
    schema_version: str,
    collection: bool,
) -> None:
    authority = payload.get("authority")
    projection_hash = payload.get("projection_hash")
    result = {
        key: item
        for key, item in payload.items()
        if key not in {"schema_version", "query_hash", "result_hash"}
    }
    if (
        payload.get("operation_id") != operation_id
        or payload.get("schema_version") != schema_version
        or payload.get("scope_mode") != "LED_ORGANIZATION"
        or not isinstance(payload.get("organization_scope"), Mapping)
        or not isinstance(authority, Mapping)
        or authority.get("fresh") is not True
        or not isinstance(payload.get("query_hash"), str)
        or _HASH_REF.fullmatch(str(payload["query_hash"])) is None
        or (
            projection_hash is not None
            and (
                not isinstance(projection_hash, str)
                or _HASH_REF.fullmatch(projection_hash) is None
            )
        )
        or payload.get("result_hash") != semantic_sha256_hash_ref(result)
    ):
        raise _response_invalid("Organization READ authority or lineage is invalid.")
    if collection and not isinstance(payload.get("items"), list):
        raise _response_invalid("Organization READ collection is invalid.")
    if not collection and not isinstance(payload.get("item"), Mapping):
        raise _response_invalid("Organization READ item is invalid.")


def _temporal_authority_valid(
    payload: Mapping[str, Any],
    *,
    authority: Mapping[str, Any],
    collection: bool,
) -> bool:
    if authority.get("fresh") is True:
        return True
    return (
        collection
        and authority.get("fresh") is False
        and authority.get("decided_at") is None
        and payload.get("items") == []
        and payload.get("next_cursor") is None
    )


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


def _owner_result_hash_valid(value: Mapping[str, Any]) -> bool:
    result_hash = value.get("result_hash")
    return isinstance(result_hash, str) and result_hash == semantic_sha256_hash_ref(
        {key: item for key, item in value.items() if key != "result_hash"}
    )


def _temporal_result_hash_valid(value: Mapping[str, Any]) -> bool:
    result_hash = value.get("result_hash")
    result = {
        key: item
        for key, item in value.items()
        if key not in {"schema_version", "query_hash", "result_hash"}
    }
    return isinstance(result_hash, str) and result_hash == semantic_sha256_hash_ref(
        result
    )


def _fx_arguments(value: Mapping[str, Any], *, history: bool) -> dict[str, Any]:
    shared = {
        "tenant_id",
        "company_id",
        "requester_subject_id",
        "purpose",
        "base_currency",
        "quote_currency",
    }
    expected = shared | (
        {"date_from", "date_to", "limit"} if history else {"desired_rate_date", "as_of"}
    )
    if not isinstance(value, Mapping) or set(value) != expected:
        raise _invalid("FX Rate READ arguments do not match the admitted contract.")
    purpose = str(value["purpose"] or "")
    base_currency = str(value["base_currency"] or "")
    quote_currency = str(value["quote_currency"] or "")
    if purpose not in _FX_PURPOSES:
        raise _invalid("FX Rate purpose is invalid.")
    if (
        _CURRENCY.fullmatch(base_currency) is None
        or _CURRENCY.fullmatch(quote_currency) is None
        or base_currency == quote_currency
    ):
        raise _invalid("FX Rate currency pair is invalid.")
    result: dict[str, Any] = {
        "tenant_id": _scoped("tenant_id", value["tenant_id"]),
        "company_id": _uuid("company_id", value["company_id"]),
        "requester_subject_id": _scoped(
            "requester_subject_id", value["requester_subject_id"]
        ),
        "purpose": purpose,
        "base_currency": base_currency,
        "quote_currency": quote_currency,
    }
    if history:
        result["date_from"] = _optional_date("date_from", value["date_from"])
        result["date_to"] = _optional_date("date_to", value["date_to"])
        if result["date_from"] is None or result["date_to"] is None:
            raise _invalid("FX Rate history dates are required.")
        if result["date_to"] < result["date_from"]:
            raise _invalid("FX Rate date_to must not precede date_from.")
        result["limit"] = _bounded_int("limit", value["limit"], 1, 500)
    else:
        result["desired_rate_date"] = _optional_date(
            "desired_rate_date", value["desired_rate_date"]
        )
        if result["desired_rate_date"] is None:
            raise _invalid("FX Rate desired_rate_date is required.")
        result["as_of"] = _optional_datetime("as_of", value["as_of"])
    return result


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
    if not text or text == TEMPORAL_OPTIONAL_NONE:
        return None
    try:
        parsed = int(text)
    except ValueError as exc:
        raise _invalid("Project P&L projection_version is invalid.") from exc
    if parsed < 1:
        raise _invalid("Project P&L projection_version is invalid.")
    return parsed


def _optional_temporal_text(value: object) -> str | None:
    text = str(value or "")
    return None if not text or text == TEMPORAL_OPTIONAL_NONE else text


def _optional_datetime(name: str, value: object) -> str | None:
    text = str(value or "") or None
    if text is None:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise _invalid(f"FX Rate {name} is invalid.") from exc
    if parsed.tzinfo is None:
        raise _invalid(f"FX Rate {name} must include a timezone.")
    return parsed.isoformat()


def _bounded_int(name: str, value: object, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(f"FX Rate {name} is invalid.") from exc
    if isinstance(value, bool) or parsed < minimum or parsed > maximum:
        raise _invalid(f"FX Rate {name} is invalid.")
    return parsed


def _invalid(detail: str) -> EosCanonicalReadError:
    return EosCanonicalReadError("ae.nsl_eos_read.arguments_invalid", detail)


def _response_invalid(detail: str) -> EosCanonicalReadError:
    return EosCanonicalReadError("ae.nsl_eos_read.response_invalid", detail)
