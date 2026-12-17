from __future__ import annotations

import base64
import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote

import httpx
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_USER_SCOPE,
    SERVICE_SPECS,
    problem_response,
    request_id_from_headers,
    trace_id_from_headers,
)

from nex_ae_api.oa_session_client import OaUserSessionClient
from nex_ae_api.route_auth import (
    AeFacadeRouteAuthContext,
    authorize_ae_facade_route_request,
)
from nex_ae_api.service_auth import (
    AeOutboundServiceTokenError,
    resolve_ae_outbound_service_token,
)

AE_ADMINISTRATION_CAPABILITIES_PATH = "/api/v1/administration/capabilities"
AE_PLATFORM_TENANT_ADMIN_SCOPE = "platform:tenant:admin"
AE_TENANT_IDENTITY_ADMIN_SCOPE = "tenant:identity:admin"
AE_TENANT_AUTHORIZATION_ADMIN_SCOPE = "tenant:authorization:admin"
AE_TENANT_AUTHORIZATION_READ_SCOPE = "tenant:authorization:read"
AE_TENANT_ORGANIZATION_READ_SCOPE = "tenant:organization:read"
AE_TENANT_ORGANIZATION_ADMIN_SCOPE = "tenant:organization:admin"
AE_TENANT_BUSINESS_FOUNDATION_READ_SCOPE = "tenant:foundation:read"
AE_TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE = "tenant:foundation:admin"
AE_TENANT_AUDIT_READ_SCOPE = "tenant:audit:read"
AE_TENANT_OPERATIONS_OBSERVE_SCOPE = "tenant:operations:observe"
AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE = "platform:operations:observe"
AE_PLATFORM_OPERATIONS_CONTROL_SCOPE = "platform:operations:control"

AE_PLATFORM_OPERATIONS_BASE_PATH = "/api/v1/administration/platform/operations"
_OWNER_SERVICE_IDS = (
    "nex-oa",
    "nex-ag",
    "nex-ae-api",
    "nex-cx",
    "nex-mo",
    "nex-wc",
    "nex-eos",
    "nex-wa",
)

DEFAULT_OA_BASE_URL = f"http://127.0.0.1:{SERVICE_SPECS['nex-oa'].default_port}"
DEFAULT_AG_BASE_URL = f"http://127.0.0.1:{SERVICE_SPECS['nex-ag'].default_port}"
DEFAULT_EOS_BASE_URL = f"http://127.0.0.1:{SERVICE_SPECS['nex-eos'].default_port}"


@dataclass(frozen=True)
class AdministrationFacadeError(Exception):
    status_code: int
    error_code: str
    detail: str
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


class AdministrationAuthorityClient(Protocol):
    def request(
        self,
        authority: str,
        method: str,
        path: str,
        *,
        actor_tenant_id: str,
        actor_subject_id: str,
        actor_roles: Sequence[str],
        actor_scopes: Sequence[str],
        session_digest: str,
        request_id: str,
        trace_id: str,
        params: Sequence[tuple[str, str]] | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> tuple[Mapping[str, Any], int]: ...


@dataclass(frozen=True)
class HttpAdministrationAuthorityClient:
    oa_base_url: str = DEFAULT_OA_BASE_URL
    ag_base_url: str = DEFAULT_AG_BASE_URL
    eos_base_url: str = DEFAULT_EOS_BASE_URL
    oa_service_token: str | None = None
    ag_service_token: str | None = None
    eos_service_token: str | None = None
    timeout_seconds: float = 20.0

    def request(
        self,
        authority: str,
        method: str,
        path: str,
        *,
        actor_tenant_id: str,
        actor_subject_id: str,
        actor_roles: Sequence[str],
        actor_scopes: Sequence[str],
        session_digest: str,
        request_id: str,
        trace_id: str,
        params: Sequence[tuple[str, str]] | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> tuple[Mapping[str, Any], int]:
        audience, base_url, configured_token = self._authority(authority)
        try:
            token = resolve_ae_outbound_service_token(
                configured_token,
                audience=audience,
            )
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "X-Request-ID": request_id,
                "traceparent": f"00-{trace_id}-00f067aa0ba902b7-01",
                "X-Service-ID": "nex-ae-api",
            }
            if authority == "oa":
                headers.update(
                    {
                        "X-NeX-Actor-Tenant-Id": actor_tenant_id,
                        "X-NeX-Actor-Subject-Id": actor_subject_id,
                    }
                )
            else:
                headers["X-NEX-Federated-Operator-Context"] = (
                    _federated_operator_context(
                        tenant_id=actor_tenant_id,
                        subject_id=actor_subject_id,
                        roles=actor_roles,
                        scopes=actor_scopes,
                        session_digest=session_digest,
                    )
                )
            response = httpx.request(
                method,
                f"{base_url.rstrip('/')}{path}",
                headers=headers,
                params=list(params or ()),
                json=dict(payload) if payload is not None else None,
                timeout=self.timeout_seconds,
            )
        except (httpx.HTTPError, AeOutboundServiceTokenError) as exc:
            raise AdministrationFacadeError(
                503,
                "ae.administration_authority_unavailable",
                "Administration authority is temporarily unavailable.",
                True,
            ) from exc
        body = _response_body(response)
        if response.status_code >= 400:
            raise AdministrationFacadeError(
                response.status_code,
                _safe_error_code(body.get("error_code")),
                str(body.get("detail") or "Administration request was rejected."),
                bool(body.get("retryable", response.status_code >= 500)),
            )
        return body, response.status_code

    def _authority(self, authority: str) -> tuple[str, str, str | None]:
        if authority == "oa":
            return "nex-oa", self.oa_base_url, self.oa_service_token
        if authority == "ag":
            return "nex-ag", self.ag_base_url, self.ag_service_token
        if authority == "eos":
            return "nex-eos", self.eos_base_url, self.eos_service_token
        raise AdministrationFacadeError(
            500,
            "ae.administration_authority_invalid",
            "Administration authority configuration is invalid.",
        )


def build_default_administration_authority_client(
    environ: Mapping[str, str] | None = None,
) -> HttpAdministrationAuthorityClient:
    env = os.environ if environ is None else environ
    return HttpAdministrationAuthorityClient(
        oa_base_url=env.get("NEX_OA_BASE_URL", DEFAULT_OA_BASE_URL),
        ag_base_url=env.get("NEX_AG_BASE_URL", DEFAULT_AG_BASE_URL),
        eos_base_url=env.get("NEX_EOS_BASE_URL", DEFAULT_EOS_BASE_URL),
        oa_service_token=env.get("NEX_AE_TO_OA_SERVICE_TOKEN"),
        ag_service_token=env.get("NEX_AE_TO_AG_SERVICE_TOKEN"),
        eos_service_token=env.get("NEX_AE_TO_EOS_SERVICE_TOKEN"),
    )


def register_administration_facade_routes(
    app: FastAPI,
    *,
    authority_client: AdministrationAuthorityClient | None = None,
    oa_session_client: OaUserSessionClient | None = None,
    session_mode: str | None = None,
) -> None:
    client = authority_client or build_default_administration_authority_client()

    @app.get(AE_ADMINISTRATION_CAPABILITIES_PATH, response_model=None)
    def capabilities(
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        auth = _browser_auth(
            request,
            authorization,
            required_scope=DEFAULT_USER_SCOPE,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        context = auth.browser_context
        assert context is not None
        scopes = set(context.scopes)
        return {
            "projection_schema_version": "ae_administration_capabilities.v1",
            "tenant_ref": {"type": "oa.tenant", "id": context.tenant_id},
            "subject_ref": {"type": "oa.user", "id": context.user_id},
            "capabilities": {
                "platform_tenant_admin": AE_PLATFORM_TENANT_ADMIN_SCOPE in scopes,
                "platform_observe": AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE in scopes,
                "platform_control": AE_PLATFORM_OPERATIONS_CONTROL_SCOPE in scopes,
                "tenant_identity_admin": AE_TENANT_IDENTITY_ADMIN_SCOPE in scopes,
                "tenant_authorization_admin": (
                    AE_TENANT_AUTHORIZATION_ADMIN_SCOPE in scopes
                ),
                "tenant_authorization_read": (
                    AE_TENANT_AUTHORIZATION_READ_SCOPE in scopes
                ),
                "tenant_organization_read": (
                    AE_TENANT_ORGANIZATION_READ_SCOPE in scopes
                ),
                "tenant_organization_admin": (
                    AE_TENANT_ORGANIZATION_ADMIN_SCOPE in scopes
                ),
                "tenant_business_foundation_read": (
                    AE_TENANT_BUSINESS_FOUNDATION_READ_SCOPE in scopes
                ),
                "tenant_business_foundation_admin": (
                    AE_TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE in scopes
                ),
                "tenant_audit_read": AE_TENANT_AUDIT_READ_SCOPE in scopes,
                "tenant_observe": AE_TENANT_OPERATIONS_OBSERVE_SCOPE in scopes,
            },
            "privacy": {
                "raw_scope_list_included": False,
                "service_token_included": False,
            },
        }

    @app.get(
        AE_PLATFORM_OPERATIONS_BASE_PATH + "/logs/policy",
        response_model=None,
    )
    def platform_log_policy(
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _platform_operations_forward(
            request,
            authorization,
            client,
            method="GET",
            suffix="logs/policy",
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        AE_PLATFORM_OPERATIONS_BASE_PATH + "/logs/retention/dry-run",
        response_model=None,
    )
    def platform_log_retention_dry_run(
        request: Request,
        service_id: str | None = None,
        retention_days: int = Query(default=30, ge=1, le=365),
        limit: int = Query(default=100, ge=1, le=500),
        authorization: str | None = Header(default=None),
    ):
        params = [
            ("retention_days", str(retention_days)),
            ("limit", str(limit)),
        ]
        if service_id is not None:
            params.append(("service_id", _owner_service_id(service_id)))
        return _platform_operations_forward(
            request,
            authorization,
            client,
            method="GET",
            suffix="logs/retention/dry-run",
            params=params,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        AE_PLATFORM_OPERATIONS_BASE_PATH + "/logs/retention/history",
        response_model=None,
    )
    def platform_log_retention_history(
        request: Request,
        service_id: str | None = None,
        mode: str | None = None,
        execution_status: str | None = None,
        cursor: str | None = None,
        limit: int = Query(default=100, ge=1, le=500),
        authorization: str | None = Header(default=None),
    ):
        params = [("limit", str(limit))]
        if service_id is not None:
            params.append(("service_id", _owner_service_id(service_id)))
        for key, value in (
            ("mode", mode),
            ("execution_status", execution_status),
            ("cursor", cursor),
        ):
            if value is not None and value.strip():
                params.append((key, value.strip()))
        return _platform_operations_forward(
            request,
            authorization,
            client,
            method="GET",
            suffix="logs/retention/history",
            params=params,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(AE_PLATFORM_OPERATIONS_BASE_PATH + "/logs", response_model=None)
    def platform_logs(
        request: Request,
        service_ids: str | None = None,
        severity: str | None = None,
        event_code: str | None = None,
        q: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
        job_id: str | None = None,
        since: str | None = None,
        until: str | None = None,
        cursor: str | None = None,
        limit: int = Query(default=100, ge=1, le=500),
        authorization: str | None = Header(default=None),
    ):
        params = [("limit", str(limit))]
        if service_ids is not None:
            params.append(("service_ids", _owner_service_ids(service_ids)))
        for key, value in (
            ("severity", severity),
            ("event_code", event_code),
            ("q", q),
            ("trace_id", trace_id),
            ("request_id", request_id),
            ("job_id", job_id),
            ("since", since),
            ("until", until),
            ("cursor", cursor),
        ):
            if value is not None and value.strip():
                params.append((key, value.strip()))
        return _platform_operations_forward(
            request,
            authorization,
            client,
            method="GET",
            suffix="logs",
            params=params,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        AE_PLATFORM_OPERATIONS_BASE_PATH + "/logs/{log_id}",
        response_model=None,
    )
    def platform_log_detail(
        log_id: str,
        request: Request,
        service_id: str | None = None,
        authorization: str | None = Header(default=None),
    ):
        params = (
            [("service_id", _owner_service_id(service_id))]
            if service_id is not None
            else None
        )
        return _platform_operations_forward(
            request,
            authorization,
            client,
            method="GET",
            suffix=f"logs/{_path(log_id)}",
            params=params,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        AE_PLATFORM_OPERATIONS_BASE_PATH + "/observability/dashboard",
        response_model=None,
    )
    def platform_observability_dashboard(
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _platform_observability_forward(
            request,
            authorization,
            client,
            suffix="dashboard",
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        AE_PLATFORM_OPERATIONS_BASE_PATH + "/observability/slos",
        response_model=None,
    )
    def platform_slos(
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _platform_observability_forward(
            request,
            authorization,
            client,
            suffix="slos",
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        AE_PLATFORM_OPERATIONS_BASE_PATH + "/observability/alerts",
        response_model=None,
    )
    def platform_alerts(
        request: Request,
        service_id: str | None = None,
        state: str | None = None,
        limit: int = Query(default=100, ge=1, le=200),
        authorization: str | None = Header(default=None),
    ):
        params = [("limit", str(limit))]
        if service_id is not None:
            params.append(("service_id", _owner_service_id(service_id)))
        if state is not None and state.strip():
            params.append(("state", state.strip()))
        return _platform_observability_forward(
            request,
            authorization,
            client,
            suffix="alerts",
            params=params,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        AE_PLATFORM_OPERATIONS_BASE_PATH + "/diagnostic-sessions",
        response_model=None,
    )
    def platform_diagnostic_sessions(
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        auth = _browser_auth(
            request,
            authorization,
            required_scope=AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        return _diagnostic_session_metadata()

    @app.post(
        AE_PLATFORM_OPERATIONS_BASE_PATH
        + "/observability/alerts/{alert_id}/acknowledge",
        response_model=None,
    )
    def acknowledge_platform_alert(
        alert_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _platform_operations_control_forward(
            request,
            authorization,
            client,
            suffix=f"observability/alerts/{_path(alert_id)}/acknowledge",
            payload=payload,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.post(
        AE_PLATFORM_OPERATIONS_BASE_PATH
        + "/observability/alerts/{alert_id}/suppress",
        response_model=None,
    )
    def suppress_platform_alert(
        alert_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _platform_operations_control_forward(
            request,
            authorization,
            client,
            suffix=f"observability/alerts/{_path(alert_id)}/suppress",
            payload=payload,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.post(
        AE_PLATFORM_OPERATIONS_BASE_PATH
        + "/logs/retention/{service_id}/purge",
        response_model=None,
    )
    def purge_platform_logs(
        service_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _platform_operations_control_forward(
            request,
            authorization,
            client,
            suffix=f"logs/retention/{_owner_service_id(service_id)}/purge",
            payload=payload,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.post("/api/v1/administration/platform/tenants", response_model=None)
    def provision_tenant(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _forward(
            request,
            authorization,
            client,
            authority="oa",
            required_scope=AE_PLATFORM_TENANT_ADMIN_SCOPE,
            method="POST",
            path="/internal/v1/admin/tenants",
            payload=payload,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.patch(
        "/api/v1/administration/platform/tenants/{tenant_id}/lifecycle",
        response_model=None,
    )
    def transition_tenant(
        tenant_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _forward(
            request,
            authorization,
            client,
            authority="oa",
            required_scope=AE_PLATFORM_TENANT_ADMIN_SCOPE,
            method="PATCH",
            path=f"/internal/v1/admin/tenants/{_path(tenant_id)}/lifecycle",
            payload=payload,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.post("/api/v1/administration/tenants/{tenant_id}/users", response_model=None)
    def create_user(
        tenant_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _tenant_oa_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_IDENTITY_ADMIN_SCOPE,
            method="POST",
            suffix="users",
            payload=payload,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        "/api/v1/administration/tenants/{tenant_id}/users/{subject_id}",
        response_model=None,
    )
    def get_user(
        tenant_id: str,
        subject_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _tenant_oa_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_IDENTITY_ADMIN_SCOPE,
            method="GET",
            suffix=f"users/{_path(subject_id)}",
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.patch(
        "/api/v1/administration/tenants/{tenant_id}/users/{subject_id}",
        response_model=None,
    )
    def update_user(
        tenant_id: str,
        subject_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _tenant_oa_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_IDENTITY_ADMIN_SCOPE,
            method="PATCH",
            suffix=f"users/{_path(subject_id)}",
            payload=payload,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.patch(
        "/api/v1/administration/tenants/{tenant_id}/users/{subject_id}/lifecycle",
        response_model=None,
    )
    def transition_user(
        tenant_id: str,
        subject_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _tenant_oa_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_IDENTITY_ADMIN_SCOPE,
            method="PATCH",
            suffix=f"users/{_path(subject_id)}/lifecycle",
            payload=payload,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        "/api/v1/administration/tenants/{tenant_id}/access-events",
        response_model=None,
    )
    def access_events(
        tenant_id: str,
        request: Request,
        subject_id: str | None = None,
        event_type: str | None = None,
        limit: int = Query(default=100, ge=1, le=200),
        authorization: str | None = Header(default=None),
    ):
        params = [("limit", str(limit))]
        if subject_id:
            params.append(("subject_id", subject_id))
        if event_type:
            params.append(("event_type", event_type))
        return _tenant_oa_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_AUDIT_READ_SCOPE,
            method="GET",
            suffix="access-events",
            params=params,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        "/api/v1/administration/tenants/{tenant_id}/authorization",
        response_model=None,
    )
    def authorization_snapshot(
        tenant_id: str,
        request: Request,
        limit: int = Query(default=200, ge=1, le=500),
        authorization: str | None = Header(default=None),
    ):
        return _tenant_authorization_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_AUTHORIZATION_READ_SCOPE,
            method="GET",
            suffix="",
            params=[("limit", str(limit))],
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        "/api/v1/administration/tenants/{tenant_id}/organization",
        response_model=None,
    )
    def organization_snapshot(
        tenant_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _tenant_eos_organization_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_ORGANIZATION_READ_SCOPE,
            method="GET",
            suffix="",
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.post(
        "/api/v1/administration/tenants/{tenant_id}/business-foundations",
        response_model=None,
    )
    def provision_tenant_business_foundation(
        tenant_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _tenant_eos_business_foundation_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE,
            method="POST",
            suffix="",
            payload=payload,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.post(
        "/api/v1/administration/tenants/{tenant_id}/approval-policies",
        response_model=None,
    )
    def register_tenant_approval_policy(
        tenant_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _forward(
            request,
            authorization,
            client,
            authority="eos",
            required_scope=AE_TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE,
            method="POST",
            path=(
                f"/internal/v1/admin/tenants/{_path(tenant_id)}/approval-policies"
            ),
            target_tenant_id=tenant_id,
            payload=payload,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        "/api/v1/administration/tenants/{tenant_id}/business-foundations/"
        "{foundation_id}",
        response_model=None,
    )
    def get_tenant_business_foundation(
        tenant_id: str,
        foundation_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _tenant_eos_business_foundation_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_BUSINESS_FOUNDATION_READ_SCOPE,
            method="GET",
            suffix=_path(foundation_id),
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    def register_organization_mutation(
        path: str,
        method: str,
        suffix: str,
        operation_name: str,
    ) -> None:
        def mutation(
            tenant_id: str,
            payload: dict[str, Any],
            request: Request,
            authorization: str | None = Header(default=None),
            org_unit_id: str | None = None,
            org_membership_id: str | None = None,
            position_assignment_id: str | None = None,
        ):
            values = {
                "org_unit_id": org_unit_id,
                "org_membership_id": org_membership_id,
                "position_assignment_id": position_assignment_id,
            }
            resolved = suffix.format(
                **{key: _path(value or "") for key, value in values.items()}
            )
            return _tenant_eos_organization_forward(
                request,
                authorization,
                client,
                tenant_id=tenant_id,
                required_scope=AE_TENANT_ORGANIZATION_ADMIN_SCOPE,
                method=method,
                suffix=resolved,
                payload=payload,
                oa_session_client=oa_session_client,
                session_mode=session_mode,
            )

        mutation.__name__ = operation_name
        app.add_api_route(path, mutation, methods=[method], response_model=None)

    register_organization_mutation(
        "/api/v1/administration/tenants/{tenant_id}/organization/units",
        "POST",
        "units",
        "create_administration_org_unit",
    )
    register_organization_mutation(
        "/api/v1/administration/tenants/{tenant_id}/organization/units/{org_unit_id}",
        "PATCH",
        "units/{org_unit_id}",
        "revise_administration_org_unit",
    )
    register_organization_mutation(
        "/api/v1/administration/tenants/{tenant_id}/organization/positions",
        "POST",
        "positions",
        "create_administration_position",
    )
    register_organization_mutation(
        "/api/v1/administration/tenants/{tenant_id}/organization/memberships",
        "POST",
        "memberships",
        "create_administration_org_membership",
    )
    register_organization_mutation(
        "/api/v1/administration/tenants/{tenant_id}/organization/memberships/"
        "{org_membership_id}/lifecycle",
        "PATCH",
        "memberships/{org_membership_id}/lifecycle",
        "transition_administration_org_membership",
    )
    register_organization_mutation(
        "/api/v1/administration/tenants/{tenant_id}/organization/position-assignments",
        "POST",
        "position-assignments",
        "create_administration_position_assignment",
    )
    register_organization_mutation(
        "/api/v1/administration/tenants/{tenant_id}/organization/"
        "position-assignments/{position_assignment_id}/lifecycle",
        "PATCH",
        "position-assignments/{position_assignment_id}/lifecycle",
        "transition_administration_position_assignment",
    )

    @app.post(
        "/api/v1/administration/tenants/{tenant_id}/employee-directory",
        response_model=None,
    )
    def create_employee_profile(
        tenant_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _tenant_eos_employee_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_ORGANIZATION_ADMIN_SCOPE,
            method="POST",
            payload=payload,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        "/api/v1/administration/tenants/{tenant_id}/employee-directory",
        response_model=None,
    )
    def list_employee_profiles(
        tenant_id: str,
        request: Request,
        include_suspended: bool = Query(default=False),
        include_contact: bool = Query(default=False),
        authorization: str | None = Header(default=None),
    ):
        return _tenant_eos_employee_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_ORGANIZATION_READ_SCOPE,
            method="GET",
            params=(
                ("include_suspended", str(include_suspended).lower()),
                ("include_contact", str(include_contact).lower()),
            ),
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        "/api/v1/administration/tenants/{tenant_id}/employee-directory/{subject_id}",
        response_model=None,
    )
    def get_employee_profile(
        tenant_id: str,
        subject_id: str,
        request: Request,
        include_contact: bool = Query(default=False),
        authorization: str | None = Header(default=None),
    ):
        return _tenant_eos_employee_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            subject_id=subject_id,
            required_scope=AE_TENANT_ORGANIZATION_READ_SCOPE,
            method="GET",
            params=(("include_contact", str(include_contact).lower()),),
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.patch(
        "/api/v1/administration/tenants/{tenant_id}/employee-directory/{subject_id}",
        response_model=None,
    )
    def update_employee_profile(
        tenant_id: str,
        subject_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _tenant_eos_employee_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            subject_id=subject_id,
            required_scope=AE_TENANT_ORGANIZATION_ADMIN_SCOPE,
            method="PATCH",
            payload=payload,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    def register_authorization_mutation(
        path: str,
        suffix: str,
        operation_name: str,
    ) -> None:
        def mutation(
            tenant_id: str,
            payload: dict[str, Any],
            request: Request,
            authorization: str | None = Header(default=None),
            role_id: str | None = None,
            group_id: str | None = None,
            subject_id: str | None = None,
        ):
            values = {
                "role_id": role_id,
                "group_id": group_id,
                "subject_id": subject_id,
            }
            resolved = suffix.format(
                **{key: _path(value or "") for key, value in values.items()}
            )
            return _tenant_authorization_forward(
                request,
                authorization,
                client,
                tenant_id=tenant_id,
                required_scope=AE_TENANT_AUTHORIZATION_ADMIN_SCOPE,
                method="PUT",
                suffix=resolved,
                payload=payload,
                oa_session_client=oa_session_client,
                session_mode=session_mode,
            )

        mutation.__name__ = operation_name
        app.put(path, response_model=None)(mutation)

    register_authorization_mutation(
        "/api/v1/administration/tenants/{tenant_id}/authorization/roles/{role_id}",
        "roles/{role_id}",
        "upsert_administration_role",
    )
    register_authorization_mutation(
        "/api/v1/administration/tenants/{tenant_id}/authorization/groups/{group_id}",
        "groups/{group_id}",
        "upsert_administration_group",
    )
    register_authorization_mutation(
        "/api/v1/administration/tenants/{tenant_id}/authorization/groups/{group_id}/members/{subject_id}",
        "groups/{group_id}/members/{subject_id}",
        "upsert_administration_group_member",
    )
    register_authorization_mutation(
        "/api/v1/administration/tenants/{tenant_id}/authorization/groups/{group_id}/roles/{role_id}",
        "groups/{group_id}/roles/{role_id}",
        "upsert_administration_group_role",
    )

    @app.get(
        "/api/v1/administration/tenants/{tenant_id}/authorization/subjects/"
        "{subject_id}/effective-authorization",
        response_model=None,
    )
    def effective_authorization(
        tenant_id: str,
        subject_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _tenant_authorization_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_AUTHORIZATION_READ_SCOPE,
            method="GET",
            suffix=f"subjects/{_path(subject_id)}/effective-authorization",
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        "/api/v1/administration/tenants/{tenant_id}/authorization/events",
        response_model=None,
    )
    def authorization_events(
        tenant_id: str,
        request: Request,
        limit: int = Query(default=100, ge=1, le=500),
        authorization: str | None = Header(default=None),
    ):
        return _tenant_authorization_forward(
            request,
            authorization,
            client,
            tenant_id=tenant_id,
            required_scope=AE_TENANT_AUTHORIZATION_READ_SCOPE,
            method="GET",
            suffix="events",
            params=[("limit", str(limit))],
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        "/api/v1/administration/tenants/{tenant_id}/observability",
        response_model=None,
    )
    def tenant_observability(
        tenant_id: str,
        request: Request,
        window_hours: int = Query(default=24),
        cursor: str | None = None,
        limit: int = Query(default=25, ge=1, le=100),
        authorization: str | None = Header(default=None),
    ):
        params = [
            ("window_hours", str(window_hours)),
            ("limit", str(limit)),
        ]
        if cursor is not None and cursor.strip():
            params.append(("cursor", cursor.strip()))
        return _forward(
            request,
            authorization,
            client,
            authority="ag",
            required_scope=AE_TENANT_OPERATIONS_OBSERVE_SCOPE,
            method="GET",
            path=f"/admin/v1/observability/tenants/{_path(tenant_id)}",
            params=params,
            target_tenant_id=tenant_id,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )


def _platform_operations_forward(
    request: Request,
    authorization: str | None,
    client: AdministrationAuthorityClient,
    *,
    method: str,
    suffix: str,
    params: Sequence[tuple[str, str]] | None = None,
    payload: Mapping[str, Any] | None = None,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
):
    return _forward(
        request,
        authorization,
        client,
        authority="ag",
        required_scope=AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE,
        method=method,
        path=f"/admin/v1/operations/{suffix}",
        params=params,
        payload=payload,
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )


def _platform_observability_forward(
    request: Request,
    authorization: str | None,
    client: AdministrationAuthorityClient,
    *,
    suffix: str,
    params: Sequence[tuple[str, str]] | None = None,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
):
    return _forward(
        request,
        authorization,
        client,
        authority="ag",
        required_scope=AE_PLATFORM_OPERATIONS_OBSERVE_SCOPE,
        method="GET",
        path=f"/admin/v1/observability/{suffix}",
        params=params,
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )


def _platform_operations_control_forward(
    request: Request,
    authorization: str | None,
    client: AdministrationAuthorityClient,
    *,
    suffix: str,
    payload: Mapping[str, Any],
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
):
    path_root = (
        "/admin/v1/observability/"
        if suffix.startswith("observability/")
        else "/admin/v1/operations/"
    )
    normalized_suffix = (
        suffix.removeprefix("observability/")
        if suffix.startswith("observability/")
        else suffix
    )
    return _forward(
        request,
        authorization,
        client,
        authority="ag",
        required_scope=AE_PLATFORM_OPERATIONS_CONTROL_SCOPE,
        method="POST",
        path=path_root + normalized_suffix,
        payload=payload,
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )


def _owner_service_id(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in _OWNER_SERVICE_IDS:
        raise HTTPException(status_code=400, detail="owner service is not admitted")
    return normalized


def _owner_service_ids(value: str) -> str:
    selected = tuple(
        dict.fromkeys(
            _owner_service_id(item)
            for item in value.split(",")
            if item.strip()
        )
    )
    if not selected:
        raise HTTPException(status_code=400, detail="owner service selection is required")
    return ",".join(selected)


def _diagnostic_session_metadata(
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    env = os.environ if environ is None else environ
    mode = str(env.get("NEX_DIAGNOSTIC_EVIDENCE_MODE", "OFF")).strip().upper()
    root_value = str(env.get("NEX_DIAGNOSTIC_EVIDENCE_ROOT", "")).strip()
    root = Path(root_value).resolve() if root_value else None
    items: list[dict[str, Any]] = []
    if root is not None and root.is_dir():
        for session in sorted(root.iterdir(), key=lambda item: item.name, reverse=True):
            if len(items) >= 100 or not session.is_dir() or session.is_symlink():
                continue
            manifest_path = session / "manifest.json"
            manifest: Mapping[str, Any] = {}
            integrity_status = "MANIFEST_MISSING"
            if manifest_path.is_file() and not manifest_path.is_symlink():
                try:
                    candidate = json.loads(manifest_path.read_text(encoding="utf-8"))
                    if isinstance(candidate, Mapping):
                        manifest = candidate
                        integrity_status = "MANIFEST_AVAILABLE"
                    else:
                        integrity_status = "MANIFEST_INVALID"
                except (OSError, ValueError):
                    integrity_status = "MANIFEST_INVALID"
            files = manifest.get("files")
            safe_files = files if isinstance(files, list) else []
            items.append(
                {
                    "session_id": str(manifest.get("session_id") or session.name),
                    "mode": str(manifest.get("mode") or mode),
                    "created_at": manifest.get("created_at"),
                    "retention_days": manifest.get("retention_days"),
                    "raw_content_present": manifest.get("raw_payload_included") is True,
                    "manifest_digest": manifest.get("manifest_sha256"),
                    "integrity_status": integrity_status,
                    "evidence_file_count": len(safe_files),
                    "evidence_size_bytes": sum(
                        int(item.get("size_bytes") or 0)
                        for item in safe_files
                        if isinstance(item, Mapping)
                    ),
                }
            )
    return {
        "projection_schema_version": "ae_platform_diagnostic_sessions.v1",
        "projection_status": (
            "READY" if root is not None and root.is_dir() else "NOT_CONFIGURED"
        ),
        "evidence_mode": mode,
        "sessions": items,
        "metadata": {
            "raw_payload_included": False,
            "private_path_included": False,
            "manifest_only": True,
        },
    }


def _tenant_oa_forward(
    request: Request,
    authorization: str | None,
    client: AdministrationAuthorityClient,
    *,
    tenant_id: str,
    required_scope: str,
    method: str,
    suffix: str,
    params: Sequence[tuple[str, str]] | None = None,
    payload: Mapping[str, Any] | None = None,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
):
    return _forward(
        request,
        authorization,
        client,
        authority="oa",
        required_scope=required_scope,
        method=method,
        path=f"/internal/v1/admin/tenants/{_path(tenant_id)}/{suffix}",
        target_tenant_id=tenant_id,
        params=params,
        payload=payload,
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )


def _tenant_authorization_forward(
    request: Request,
    authorization: str | None,
    client: AdministrationAuthorityClient,
    *,
    tenant_id: str,
    required_scope: str,
    method: str,
    suffix: str,
    params: Sequence[tuple[str, str]] | None = None,
    payload: Mapping[str, Any] | None = None,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
):
    tail = f"/{suffix}" if suffix else ""
    return _forward(
        request,
        authorization,
        client,
        authority="oa",
        required_scope=required_scope,
        method=method,
        path=(f"/internal/v1/admin/tenants/{_path(tenant_id)}/authorization{tail}"),
        target_tenant_id=tenant_id,
        params=params,
        payload=payload,
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )


def _tenant_eos_organization_forward(
    request: Request,
    authorization: str | None,
    client: AdministrationAuthorityClient,
    *,
    tenant_id: str,
    required_scope: str,
    method: str,
    suffix: str,
    payload: Mapping[str, Any] | None = None,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
):
    tail = f"/{suffix}" if suffix else ""
    return _forward(
        request,
        authorization,
        client,
        authority="eos",
        required_scope=required_scope,
        method=method,
        path=(f"/internal/v1/admin/tenants/{_path(tenant_id)}/organization{tail}"),
        target_tenant_id=tenant_id,
        payload=payload,
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )


def _tenant_eos_employee_forward(
    request: Request,
    authorization: str | None,
    client: AdministrationAuthorityClient,
    *,
    tenant_id: str,
    subject_id: str | None = None,
    required_scope: str,
    method: str,
    params: Sequence[tuple[str, str]] | None = None,
    payload: Mapping[str, Any] | None = None,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
):
    return _forward(
        request,
        authorization,
        client,
        authority="eos",
        required_scope=required_scope,
        method=method,
        path=(
            f"/internal/v1/admin/tenants/{_path(tenant_id)}/employee-directory"
            + (f"/{_path(subject_id)}" if subject_id is not None else "")
        ),
        target_tenant_id=tenant_id,
        params=params,
        payload=payload,
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )


def _tenant_eos_business_foundation_forward(
    request: Request,
    authorization: str | None,
    client: AdministrationAuthorityClient,
    *,
    tenant_id: str,
    required_scope: str,
    method: str,
    suffix: str,
    payload: Mapping[str, Any] | None = None,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
):
    tail = f"/{suffix}" if suffix else ""
    return _forward(
        request,
        authorization,
        client,
        authority="eos",
        required_scope=required_scope,
        method=method,
        path=(
            f"/internal/v1/admin/tenants/{_path(tenant_id)}/"
            f"business-foundations{tail}"
        ),
        target_tenant_id=tenant_id,
        payload=payload,
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )


def _forward(
    request: Request,
    authorization: str | None,
    client: AdministrationAuthorityClient,
    *,
    authority: str,
    required_scope: str,
    method: str,
    path: str,
    target_tenant_id: str | None = None,
    params: Sequence[tuple[str, str]] | None = None,
    payload: Mapping[str, Any] | None = None,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
):
    auth = _browser_auth(
        request,
        authorization,
        required_scope=required_scope,
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )
    if isinstance(auth, JSONResponse):
        return auth
    context = auth.browser_context
    assert context is not None
    if target_tenant_id is not None and context.tenant_id != target_tenant_id:
        return problem_response(
            request,
            status_code=403,
            error_code="ae.administration_tenant_mismatch",
            title="Administration request denied",
            detail="Administration target Tenant does not match the admitted authority.",
            retryable=False,
        )
    try:
        body, status_code = client.request(
            authority,
            method,
            path,
            actor_tenant_id=context.tenant_id,
            actor_subject_id=context.user_id,
            actor_roles=context.roles,
            actor_scopes=context.scopes,
            session_digest=_session_digest(request, context.tenant_id, context.user_id),
            request_id=request_id_from_headers(request),
            trace_id=trace_id_from_headers(request),
            params=params,
            payload=payload,
        )
    except AdministrationFacadeError as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="Administration request failed",
            detail=exc.detail,
            retryable=exc.retryable,
        )
    return JSONResponse(dict(body), status_code=status_code)


def _browser_auth(
    request: Request,
    authorization: str | None,
    *,
    required_scope: str,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
) -> AeFacadeRouteAuthContext | JSONResponse:
    required = [DEFAULT_USER_SCOPE]
    if required_scope != DEFAULT_USER_SCOPE:
        required.append(required_scope)
    auth = authorize_ae_facade_route_request(
        request,
        authorization,
        required_user_scopes=tuple(required),
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )
    if isinstance(auth, JSONResponse):
        return auth
    if auth.browser_context is None:
        return problem_response(
            request,
            status_code=403,
            error_code="ae.administration_browser_session_required",
            title="Administration browser session required",
            detail="Administration interaction requires an authenticated user.",
            retryable=False,
        )
    return auth


def _federated_operator_context(
    *,
    tenant_id: str,
    subject_id: str,
    roles: Sequence[str],
    scopes: Sequence[str],
    session_digest: str,
) -> str:
    payload = {
        "tenant_id": tenant_id,
        "subject_id": subject_id,
        "roles": list(roles),
        "scopes": list(scopes),
        "auth_method": "federated_oidc",
        "session_id_digest": session_digest,
    }
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).decode("ascii")
    return encoded.rstrip("=")


def _session_digest(request: Request, tenant_id: str, subject_id: str) -> str:
    session = request.cookies.get("nex_ae_session") or request.headers.get(
        "authorization", ""
    )
    source = session or f"{tenant_id}:{subject_id}"
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def _response_body(response: httpx.Response) -> Mapping[str, Any]:
    try:
        body = response.json()
    except ValueError as exc:
        raise AdministrationFacadeError(
            502,
            "ae.administration_response_invalid",
            "Administration authority response is invalid.",
            True,
        ) from exc
    if not isinstance(body, Mapping):
        raise AdministrationFacadeError(
            502,
            "ae.administration_response_invalid",
            "Administration authority response is invalid.",
            True,
        )
    return body


def _safe_error_code(value: object) -> str:
    candidate = str(value or "ae.administration_request_failed")
    return (
        candidate if 0 < len(candidate) <= 128 else "ae.administration_request_failed"
    )


def _path(value: str) -> str:
    return quote(value, safe="")


__all__ = [
    "AdministrationFacadeError",
    "HttpAdministrationAuthorityClient",
    "build_default_administration_authority_client",
    "register_administration_facade_routes",
]
