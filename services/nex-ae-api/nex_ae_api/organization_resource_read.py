from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_USER_SCOPE, problem_response, request_id_from_headers
from nex_runtime.semantic_hashes import validate_hash_ref

from nex_ae_api.business_result_summary import build_temporal_read_summary
from nex_ae_api.oa_session_client import OaUserSessionClient
from nex_ae_api.route_auth import authorize_ae_facade_route_request
from nex_ae_api.service_auth import (
    AeOutboundServiceTokenError,
    resolve_ae_outbound_service_token,
)

_OPERATIONS = {
    "BUSINESS.PROPOSAL.LIST": (
        "/internal/v2/business-proposals:temporal-list",
        "eos.organization-proposal-list.v1",
    ),
    "BUSINESS.PROPOSAL.GET": (
        "/internal/v2/business-proposals:temporal-get",
        "eos.organization-proposal-get.v1",
    ),
    "FINANCE.VOUCHER.LIST": (
        "/internal/v2/vouchers:temporal-list",
        "eos.organization-voucher-list.v1",
    ),
    "FINANCE.VOUCHER.GET": (
        "/internal/v2/vouchers:temporal-get",
        "eos.organization-voucher-get.v1",
    ),
}
_NO_STORE = {"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"}


@dataclass(frozen=True)
class AeOrganizationResourceReadError(RuntimeError):
    error_code: str
    detail: str
    status_code: int = 503
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class HttpEosOrganizationResourceReadClient:
    base_url: str
    service_token: str | None = field(default=None, repr=False)
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def read(
        self,
        *,
        operation_id: str,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        try:
            path, schema_version = _OPERATIONS[operation_id]
        except KeyError as exc:
            raise ValueError("Organization resource operation is unsupported") from exc
        try:
            token = resolve_ae_outbound_service_token(
                self.service_token, audience="nex-eos"
            )
            with httpx.Client(
                transport=self.transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
            ) as client:
                response = client.post(
                    self.base_url.rstrip("/") + path,
                    json=dict(payload),
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                        "Cache-Control": "no-store, max-age=0",
                        "X-NeX-Tenant-Id": tenant_id,
                        "X-NeX-Subject-Id": subject_id,
                        "X-Request-ID": request_id,
                        "X-Service-ID": "nex-ae-api",
                    },
                )
        except (httpx.HTTPError, AeOutboundServiceTokenError) as exc:
            raise AeOrganizationResourceReadError(
                "ae.organization_resource_unavailable",
                "Organization resource service is unavailable.",
                retryable=True,
            ) from exc
        try:
            body = response.json()
        except ValueError as exc:
            raise _invalid_response() from exc
        if not isinstance(body, Mapping):
            raise _invalid_response()
        if response.status_code != 200:
            raise AeOrganizationResourceReadError(
                str(body.get("error_code") or "ae.organization_resource_failed"),
                str(body.get("detail") or "Organization resource request failed."),
                status_code=response.status_code,
                retryable=bool(body.get("retryable", response.status_code >= 500)),
            )
        if body.get("schema_version") != schema_version:
            raise _invalid_response()
        return _user_projection(operation_id, body)


def register_organization_resource_read_routes(
    app: FastAPI,
    *,
    eos_client: HttpEosOrganizationResourceReadClient,
    oa_session_client: OaUserSessionClient | None = None,
    session_mode: str | None = None,
) -> None:
    routes = (
        (
            "/api/v2/business-proposals:temporal-list",
            "BUSINESS.PROPOSAL.LIST",
            {"resource_selector", "organization_scope", "limit", "cursor"},
        ),
        (
            "/api/v2/business-proposals:temporal-get",
            "BUSINESS.PROPOSAL.GET",
            {"resource_selector", "organization_scope", "proposal_no"},
        ),
        (
            "/api/v2/vouchers:temporal-list",
            "FINANCE.VOUCHER.LIST",
            {"resource_selector", "organization_scope", "limit", "cursor"},
        ),
        (
            "/api/v2/vouchers:temporal-get",
            "FINANCE.VOUCHER.GET",
            {"resource_selector", "organization_scope", "voucher_no"},
        ),
    )
    for path, operation_id, fields in routes:
        app.add_api_route(
            path,
            _handler(
                eos_client,
                operation_id=operation_id,
                allowed_fields=fields,
                oa_session_client=oa_session_client,
                session_mode=session_mode,
            ),
            methods=["POST"],
            response_model=None,
            operation_id="AE." + operation_id + ".TEMPORAL",
        )


def _handler(
    client: HttpEosOrganizationResourceReadClient,
    *,
    operation_id: str,
    allowed_fields: set[str],
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
):
    def invoke(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        auth = authorize_ae_facade_route_request(
            request,
            authorization,
            required_user_scopes=(DEFAULT_USER_SCOPE,),
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        if auth.browser_context is None:
            return _problem(
                request,
                AeOrganizationResourceReadError(
                    "ae.organization_resource_browser_session_required",
                    "Organization resource read requires an authenticated user.",
                    status_code=403,
                ),
            )
        if (
            not isinstance(payload, Mapping)
            or set(payload) - allowed_fields
            or not isinstance(payload.get("resource_selector"), Mapping)
            or not isinstance(payload.get("organization_scope"), Mapping)
        ):
            return _problem(
                request,
                AeOrganizationResourceReadError(
                    "ae.organization_resource_request_invalid",
                    "Organization resource request shape is invalid.",
                    status_code=400,
                ),
            )
        try:
            result = client.read(
                operation_id=operation_id,
                tenant_id=auth.browser_context.tenant_id,
                subject_id=auth.browser_context.user_id,
                request_id=request_id_from_headers(request),
                payload=payload,
            )
        except AeOrganizationResourceReadError as exc:
            return _problem(request, exc)
        return JSONResponse(result, headers=_NO_STORE)

    invoke.__name__ = "read_" + operation_id.lower().replace(".", "_")
    return invoke


def _user_projection(operation_id: str, value: Mapping[str, Any]) -> dict[str, Any]:
    validate_hash_ref(value.get("query_hash"))
    result_hash = validate_hash_ref(value.get("result_hash"))
    projection_hash = validate_hash_ref(
        value.get("projection_hash") or result_hash
    )
    resource_period = value.get("resource_period")
    organization_scope = value.get("organization_scope")
    authority = value.get("authority")
    if (
        value.get("operation_id") != operation_id
        or not isinstance(resource_period, Mapping)
        or not isinstance(organization_scope, Mapping)
        or not isinstance(authority, Mapping)
        or authority.get("fresh") is not True
    ):
        raise _invalid_response()
    raw_items = value.get("items") if operation_id.endswith(".LIST") else [value.get("item")]
    if not isinstance(raw_items, Sequence) or isinstance(raw_items, (str, bytes)):
        raise _invalid_response()
    items = [_resource_item(operation_id, item) for item in raw_items]
    owner_result = {
        "operation_id": operation_id,
        "resource_period": dict(resource_period),
        "items": items,
        "next_cursor": value.get("next_cursor"),
        "authority": {"fresh": True, "decided_at": None},
        "result_hash": result_hash,
        "projection_hash": projection_hash,
    }
    summary = build_temporal_read_summary(
        operation_id=operation_id, owner_result=owner_result
    )
    return {
        "schema_version": "ae.organization-resource-read.v1",
        "operation_id": operation_id,
        "resource_period": dict(resource_period),
        "organization_scope": _safe_scope(organization_scope),
        "items": items,
        "next_cursor": value.get("next_cursor"),
        "fresh": True,
        "source_result_hash": projection_hash,
        "workspace_summary": summary,
    }


def _resource_item(operation_id: str, value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid_response()
    if operation_id.startswith("BUSINESS.PROPOSAL"):
        allowed = (
            "proposal_no",
            "revision_no",
            "document_type",
            "title",
            "state",
            "project_codes",
            "requested_amount",
            "currency",
            "submitted_at",
            "decided_at",
            "work_code",
            "content",
            "transaction_type",
            "valid_from",
            "valid_until",
            "attachment_count",
        )
    else:
        allowed = (
            "voucher_no",
            "revision_no",
            "state",
            "project_code",
            "recognition_date",
            "currency",
            "total_debit",
            "total_credit",
            "submitted_at",
            "decided_at",
            "journal",
            "lines",
            "journal_lineage",
        )
    result = {name: value.get(name) for name in allowed if name in value}
    if "journal" in result and isinstance(result["journal"], Mapping):
        result["journal"] = {
            key: result["journal"].get(key)
            for key in ("journal_no", "posting_date", "posted_at")
        }
    if "journal_lineage" in result and isinstance(result["journal_lineage"], Mapping):
        result["journal_lineage"] = {
            key: result["journal_lineage"].get(key)
            for key in (
                "journal_no",
                "line_count",
                "functional_currency",
                "total_debit",
                "total_credit",
            )
        }
    if "lines" in result and isinstance(result["lines"], Sequence):
        result["lines"] = [
            {
                key: line.get(key)
                for key in (
                    "line_no",
                    "account_code",
                    "account_name",
                    "project_code",
                    "debit",
                    "credit",
                    "currency",
                    "description",
                    "budget_committed",
                )
            }
            for line in result["lines"]
            if isinstance(line, Mapping)
        ]
    return result


def _safe_scope(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "root_org_unit_code": value.get("root_org_unit_code"),
        "selector": value.get("selector"),
        "selected_member": value.get("selected_member"),
        "authorized_subject_count": value.get("authorized_subject_count"),
    }


def _problem(request: Request, exc: AeOrganizationResourceReadError) -> JSONResponse:
    response = problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="AE organization resource read failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri="https://nex-platform.local/problems/ae-organization-resource-read",
    )
    response.headers.update(_NO_STORE)
    return response


def _invalid_response() -> AeOrganizationResourceReadError:
    return AeOrganizationResourceReadError(
        "ae.organization_resource_response_invalid",
        "Organization resource service returned an invalid response.",
    )


__all__ = [
    "AeOrganizationResourceReadError",
    "HttpEosOrganizationResourceReadClient",
    "register_organization_resource_read_routes",
]
