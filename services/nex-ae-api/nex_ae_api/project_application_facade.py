from __future__ import annotations

import os
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

import httpx
from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_USER_SCOPE,
    SERVICE_SPECS,
    problem_response,
    request_id_from_headers,
    trace_id_from_headers,
)

from nex_ae_api.oa_session_client import OaUserSessionClient
from nex_ae_api.route_auth import authorize_ae_facade_route_request
from nex_ae_api.service_auth import (
    AeOutboundServiceTokenError,
    resolve_ae_outbound_service_token,
)
from nex_ae_api.voucher_attachment_manifest import (
    VoucherAttachmentManifestError,
    build_attachment_manifest,
    project_application_manifest_projection,
    validate_attachment_manifest,
)
from nex_ae_api.voucher_attachments import (
    SqlAlchemyVoucherAttachmentRepository,
    VoucherAttachmentPersistenceError,
)

DEFAULT_EOS_PROJECT_APPLICATION_BASE_URL = (
    f"http://127.0.0.1:{SERVICE_SPECS['nex-eos'].default_port}"
)
DEFAULT_OA_PROJECT_APPLICATION_BASE_URL = (
    f"http://127.0.0.1:{SERVICE_SPECS['nex-oa'].default_port}"
)
PROJECT_APPLICATION_SCHEMA_VERSION = "ae_project_application.v1"
PROJECT_APPLICATION_LIST_SCHEMA_VERSION = "ae_project_application_list.v1"
PROJECT_APPLICATION_NVT_LIST_SCHEMA_VERSION = (
    "ae_project_application_nvt_reference_list.v1"
)
PROJECT_APPLICATION_COMPANY_LIST_SCHEMA_VERSION = (
    "ae_project_application_company_reference_list.v1"
)
PROJECT_APPLICATION_SUBJECT_DIRECTORY_SCHEMA_VERSION = (
    "ae_project_application_subject_directory.v1"
)
PROJECT_APPLICATION_APPROVAL_RECEIPT_SCHEMA_VERSION = (
    "eos_project_application_approval_receipt.v1"
)
_APPLICATION_STATES = frozenset({"DRAFT", "SUBMITTED", "APPROVED", "REJECTED"})
_PURPOSE_TYPES = frozenset({"D", "M", "S", "O", "I", "G"})
_MEMBER_ROLES = frozenset({"OWNER", "MANAGER", "MEMBER", "VIEWER"})
_PROJECT_STATES = frozenset({"ACTIVE", "INACTIVE", "CLOSING", "CLOSED"})
_SYNC_STATES = frozenset({"PENDING", "IN_SYNC", "FAILED"})
_BUDGET_READINESS_STATES = frozenset(
    {
        "LEGACY_NOT_DECLARED",
        "BUDGET_DETAIL_REQUIRED",
        "INITIAL_FINALIZATION_PENDING",
        "BUDGET_APPROVED",
        "BUDGET_AMENDMENT_PENDING",
        "BUDGET_BLOCKED",
    }
)
_REQUEST_CODE = re.compile(r"^[A-Z0-9]{4}R[0-9]{6}$")
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")
_WRITE_FIELDS = frozenset(
    {
        "purpose_type",
        "name",
        "project_manager_subject_id",
        "initial_members",
        "reference_subject_ids",
        "start_date",
        "end_date",
        "currency",
        "overview",
        "attachment_manifest",
        "budget_intent",
    }
)


class EosProjectApplicationClient(Protocol):
    def request(
        self,
        method: str,
        path: str,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
        params: Mapping[str, Any] | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> tuple[Mapping[str, Any], int]: ...


class OaProjectApplicationDirectoryClient(Protocol):
    def request(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
    ) -> tuple[Mapping[str, Any], int]: ...


@dataclass(frozen=True)
class ProjectApplicationFacadeError(Exception):
    status_code: int
    error_code: str
    detail: str
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class HttpEosProjectApplicationClient:
    base_url: str = DEFAULT_EOS_PROJECT_APPLICATION_BASE_URL
    service_token: str | None = None
    timeout_seconds: float = 20.0

    def request(
        self,
        method: str,
        path: str,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
        params: Mapping[str, Any] | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> tuple[Mapping[str, Any], int]:
        try:
            token = resolve_ae_outbound_service_token(
                self.service_token, audience="nex-eos"
            )
            response = httpx.request(
                method,
                f"{self.base_url.rstrip('/')}{path}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "X-NeX-Tenant-Id": tenant_id,
                    "X-NeX-Subject-Id": subject_id,
                    "X-Request-ID": request_id,
                    "traceparent": f"00-{trace_id}-00f067aa0ba902b7-01",
                    "X-Service-ID": "nex-ae-api",
                },
                params=dict(params) if params is not None else None,
                json=dict(payload) if payload is not None else None,
                timeout=self.timeout_seconds,
            )
        except (httpx.HTTPError, AeOutboundServiceTokenError) as exc:
            raise ProjectApplicationFacadeError(
                503,
                "ae.project_application_unavailable",
                "Project application service is unavailable.",
                True,
            ) from exc
        body = _response_body(response)
        if response.status_code >= 400:
            raise ProjectApplicationFacadeError(
                response.status_code,
                str(body.get("error_code") or "ae.project_application_request_failed"),
                str(body.get("detail") or "Project application request failed."),
                bool(body.get("retryable", response.status_code >= 500)),
            )
        return body, response.status_code


@dataclass(frozen=True)
class HttpOaProjectApplicationDirectoryClient:
    base_url: str = DEFAULT_OA_PROJECT_APPLICATION_BASE_URL
    service_token: str | None = None
    timeout_seconds: float = 20.0

    def request(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
    ) -> tuple[Mapping[str, Any], int]:
        try:
            token = resolve_ae_outbound_service_token(
                self.service_token, audience="nex-oa"
            )
            response = httpx.get(
                f"{self.base_url.rstrip('/')}/internal/v1/tenants/"
                f"{tenant_id}/project-application-directory",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "X-NeX-Actor-Tenant-Id": tenant_id,
                    "X-NeX-Actor-Subject-Id": subject_id,
                    "X-Request-ID": request_id,
                    "traceparent": f"00-{trace_id}-00f067aa0ba902b7-01",
                    "X-Service-ID": "nex-ae-api",
                },
                params={"limit": 500},
                timeout=self.timeout_seconds,
            )
        except (httpx.HTTPError, AeOutboundServiceTokenError) as exc:
            raise ProjectApplicationFacadeError(
                503,
                "ae.project_application_directory_unavailable",
                "Project application user directory is unavailable.",
                True,
            ) from exc
        body = _response_body(response)
        if response.status_code >= 400:
            raise ProjectApplicationFacadeError(
                response.status_code,
                str(body.get("error_code") or "ae.project_application_directory_failed"),
                str(body.get("detail") or "Project application directory failed."),
                bool(body.get("retryable", response.status_code >= 500)),
            )
        return body, response.status_code


def build_default_eos_project_application_client(
    environ: Mapping[str, str] | None = None,
) -> HttpEosProjectApplicationClient:
    env = os.environ if environ is None else environ
    return HttpEosProjectApplicationClient(
        base_url=env.get("NEX_EOS_BASE_URL", DEFAULT_EOS_PROJECT_APPLICATION_BASE_URL),
        service_token=env.get("NEX_AE_TO_EOS_SERVICE_TOKEN"),
    )


def build_default_oa_project_application_directory_client(
    environ: Mapping[str, str] | None = None,
) -> HttpOaProjectApplicationDirectoryClient:
    env = os.environ if environ is None else environ
    return HttpOaProjectApplicationDirectoryClient(
        base_url=env.get("NEX_OA_BASE_URL", DEFAULT_OA_PROJECT_APPLICATION_BASE_URL),
        service_token=env.get("NEX_AE_TO_OA_SERVICE_TOKEN"),
    )


def register_project_application_facade_routes(
    app: FastAPI,
    *,
    eos_client: EosProjectApplicationClient | None = None,
    oa_directory_client: OaProjectApplicationDirectoryClient | None = None,
    oa_session_client: OaUserSessionClient | None = None,
    session_mode: str | None = None,
) -> None:
    client = eos_client or build_default_eos_project_application_client()
    directory_client = (
        oa_directory_client or build_default_oa_project_application_directory_client()
    )

    @app.get("/api/v1/project-applications", response_model=None)
    def list_project_applications(
        request: Request,
        state: str | None = Query(default=None),
        view: str | None = Query(default=None),
        cursor: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=100),
        authorization: str | None = Header(default=None),
    ):
        params = {"limit": limit}
        if state is not None:
            params["state"] = state
        if cursor is not None:
            params["cursor"] = cursor
        if view is not None:
            params["view"] = view
        return _forward(
            request,
            authorization,
            client,
            "GET",
            "/internal/v2/project-applications",
            params=params,
            list_response=True,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get("/api/v1/project-application-references/nvt-projects", response_model=None)
    def list_project_application_nvt_references(
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _forward(
            request,
            authorization,
            client,
            "GET",
            "/internal/v1/nvt-projects",
            params={"status": "ACTIVE", "limit": 100, "offset": 0},
            nvt_list_response=True,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        "/api/v1/project-application-references/legal-entities",
        response_model=None,
    )
    def list_project_application_company_references(
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _forward(
            request,
            authorization,
            client,
            "GET",
            "/internal/v2/project-application-references/legal-entities",
            company_list_response=True,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get(
        "/api/v1/project-application-references/subjects",
        response_model=None,
    )
    def list_project_application_subject_references(
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _forward_directory(
            request,
            authorization,
            client,
            directory_client,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.post("/api/v1/project-applications", response_model=None)
    def create_project_application(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        try:
            admitted = _write_payload(payload)
        except ProjectApplicationFacadeError as exc:
            return _problem(request, exc)
        admitted["application_id"] = str(uuid.uuid4())
        return _forward(
            request,
            authorization,
            client,
            "POST",
            "/internal/v2/project-applications",
            payload=admitted,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.get("/api/v1/project-applications/{project_request_code}", response_model=None)
    def get_project_application(
        project_request_code: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        try:
            path = _application_path(project_request_code)
        except ProjectApplicationFacadeError as exc:
            return _problem(request, exc)
        return _forward(
            request,
            authorization,
            client,
            "GET",
            path,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.patch(
        "/api/v1/project-applications/{project_request_code}", response_model=None
    )
    def revise_project_application(
        project_request_code: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        try:
            expected_version = _positive_int(payload, "expected_version")
            admitted = _write_payload(payload)
            path = _application_path(project_request_code)
        except ProjectApplicationFacadeError as exc:
            return _problem(request, exc)
        admitted["expected_version"] = expected_version
        return _forward(
            request,
            authorization,
            client,
            "PATCH",
            path,
            payload=admitted,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    for suffix in ("submit", "request-approval"):
        _register_command(
            app,
            suffix=suffix,
            client=client,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    @app.post(
        "/api/v1/project-applications/{project_request_code}:admit-budget-detail",
        response_model=None,
    )
    def admit_project_initial_budget_detail(
        project_request_code: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        try:
            if set(payload) != {"budget_intent"} or not isinstance(
                payload.get("budget_intent"), Mapping
            ):
                raise ProjectApplicationFacadeError(
                    422,
                    "ae.project_initial_budget_detail_invalid",
                    "budget_intent is the only admitted command field.",
                )
            path = _application_path(project_request_code)
        except ProjectApplicationFacadeError as exc:
            return _problem(request, exc)
        return _forward(
            request,
            authorization,
            client,
            "POST",
            f"{path}:admit-budget-detail",
            payload={"budget_intent": dict(payload["budget_intent"])},
            budget_detail_response=True,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )


def _register_command(
    app: FastAPI,
    *,
    suffix: str,
    client: EosProjectApplicationClient,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
) -> None:
    path = f"/api/v1/project-applications/{{project_request_code}}:{suffix}"

    def command(
        project_request_code: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        try:
            admitted = {"expected_version": _positive_int(payload, "expected_version")}
            if (
                suffix == "request-approval"
                and payload.get("approval_policy_id") is not None
            ):
                admitted["approval_policy_id"] = _required_uuid(
                    payload, "approval_policy_id"
                )
            application_path = _application_path(project_request_code)
        except ProjectApplicationFacadeError as exc:
            return _problem(request, exc)
        return _forward(
            request,
            authorization,
            client,
            "POST",
            f"{application_path}:{suffix}",
            payload=admitted,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )

    command.__name__ = f"project_application_{suffix.replace('-', '_')}"
    app.post(path, response_model=None)(command)


def _forward(
    request: Request,
    authorization: str | None,
    client: EosProjectApplicationClient,
    method: str,
    path: str,
    *,
    params: Mapping[str, Any] | None = None,
    payload: Mapping[str, Any] | None = None,
    list_response: bool = False,
    nvt_list_response: bool = False,
    company_list_response: bool = False,
    budget_detail_response: bool = False,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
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
        return problem_response(
            request,
            status_code=403,
            error_code="ae.project_application_browser_session_required",
            title="AE Project application browser session required",
            detail="Project application interaction requires an authenticated user.",
            retryable=False,
        )
    try:
        admitted_payload = _admit_project_attachment_manifest(
            request,
            payload,
            tenant_id=auth.browser_context.tenant_id,
            owner_subject_id=auth.browser_context.user_id,
        )
        body, status_code = client.request(
            method,
            path,
            tenant_id=auth.browser_context.tenant_id,
            subject_id=auth.browser_context.user_id,
            request_id=request_id_from_headers(request),
            trace_id=trace_id_from_headers(request),
            params=params,
            payload=admitted_payload,
        )
        if not budget_detail_response:
            body = _attach_requester_rejection_receipts(
                body,
                client=client,
                tenant_id=auth.browser_context.tenant_id,
                subject_id=auth.browser_context.user_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
                list_response=list_response,
            )
        if list_response:
            projected = _project_application_list(body)
        elif nvt_list_response:
            projected = _project_nvt_reference_list(body)
        elif company_list_response:
            projected = _project_company_reference_list(body)
        elif budget_detail_response:
            projected = _project_budget_detail_receipt(body)
        elif path.endswith(":request-approval"):
            projected = _project_application_approval_receipt(body)
        else:
            projected = _project_application(body)
    except ProjectApplicationFacadeError as exc:
        return problem_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title="AE Project application request failed",
            detail=exc.detail,
            retryable=exc.retryable,
        )
    return JSONResponse(projected, status_code=status_code)


def _project_budget_detail_receipt(body: Mapping[str, Any]) -> dict[str, Any]:
    if body.get("schema_version") != (
        "eos_project_initial_budget_detail_admission.v1"
    ):
        raise _invalid_response()
    spending_authority = body.get("spending_authority")
    if body.get("budget_readiness") != "BUDGET_APPROVED" or spending_authority not in {
        "AVAILABLE",
        "BLOCKED",
    }:
        raise _invalid_response()
    return {
        "schema_version": "ae_project_initial_budget_detail_admission.v1",
        "project_request_code": _required_text(body, "project_request_code"),
        "project_code": _required_text(body, "project_code"),
        "budget_readiness": "BUDGET_APPROVED",
        "spending_authority": spending_authority,
        "detail_admission_hash": _required_hash_ref(
            body, "detail_admission_hash"
        ),
    }


def _attach_requester_rejection_receipts(
    body: Mapping[str, Any],
    *,
    client: EosProjectApplicationClient,
    tenant_id: str,
    subject_id: str,
    request_id: str,
    trace_id: str,
    list_response: bool,
) -> Mapping[str, Any]:
    if list_response:
        raw_items = body.get("items")
        if not isinstance(raw_items, Sequence) or isinstance(raw_items, (str, bytes)):
            raise _invalid_response()
        items = list(raw_items)
    else:
        items = [body]
    rejected_codes: list[str] = []
    for item in items:
        if not isinstance(item, Mapping):
            raise _invalid_response()
        if item.get("state") == "REJECTED":
            code = _required_text(item, "project_request_code")
            if _REQUEST_CODE.fullmatch(code) is None:
                raise _invalid_response()
            rejected_codes.append(code)
    if not rejected_codes:
        return body
    receipts, _ = client.request(
        "POST",
        "/internal/v2/project-application-rejection-receipts:resolve",
        tenant_id=tenant_id,
        subject_id=subject_id,
        request_id=request_id,
        trace_id=trace_id,
        payload={"project_request_codes": rejected_codes},
    )
    if receipts.get("schema_version") != (
        "eos_project_application_rejection_receipt_list.v1"
    ):
        raise _invalid_response()
    raw_receipts = receipts.get("items")
    if not isinstance(raw_receipts, Sequence) or isinstance(
        raw_receipts, (str, bytes)
    ):
        raise _invalid_response()
    by_code: dict[str, Mapping[str, Any]] = {}
    for receipt in raw_receipts:
        if not isinstance(receipt, Mapping):
            raise _invalid_response()
        code = _required_text(receipt, "project_request_code")
        if code in by_code:
            raise _invalid_response()
        by_code[code] = receipt
    if set(by_code) != set(rejected_codes):
        raise _invalid_response()
    projected_items = [
        {
            **item,
            **(
                {"rejection_receipt": by_code[item["project_request_code"]]}
                if item.get("state") == "REJECTED"
                else {}
            ),
        }
        for item in items
    ]
    if list_response:
        return {**body, "items": projected_items}
    return projected_items[0]


def _forward_directory(
    request: Request,
    authorization: str | None,
    eos_client: EosProjectApplicationClient,
    oa_client: OaProjectApplicationDirectoryClient,
    *,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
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
        return problem_response(
            request,
            status_code=403,
            error_code="ae.project_application_browser_session_required",
            title="AE Project application browser session required",
            detail="Project application interaction requires an authenticated user.",
            retryable=False,
        )
    context = auth.browser_context
    request_id = request_id_from_headers(request)
    trace_id = trace_id_from_headers(request)
    try:
        identity_body, _ = oa_client.request(
            tenant_id=context.tenant_id,
            subject_id=context.user_id,
            request_id=request_id,
            trace_id=trace_id,
        )
        organization_body, _ = eos_client.request(
            "GET",
            "/internal/v2/project-application-references/directory-contexts",
            tenant_id=context.tenant_id,
            subject_id=context.user_id,
            request_id=request_id,
            trace_id=trace_id,
        )
        projected = _project_subject_directory(identity_body, organization_body)
    except ProjectApplicationFacadeError as exc:
        return _problem(request, exc)
    return JSONResponse(projected)


def _problem(request: Request, exc: ProjectApplicationFacadeError) -> JSONResponse:
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="AE Project application request failed",
        detail=exc.detail,
        retryable=exc.retryable,
    )


def _write_payload(value: Mapping[str, Any]) -> dict[str, Any]:
    forbidden = set(value).difference(_WRITE_FIELDS | {"expected_version"})
    if forbidden:
        raise ProjectApplicationFacadeError(
            422,
            "ae.project_application_payload_invalid",
            "Project application contains unsupported or authority-owned fields.",
        )
    return {key: value[key] for key in _WRITE_FIELDS if key in value}


def _admit_project_attachment_manifest(
    request: Request,
    payload: Mapping[str, Any] | None,
    *,
    tenant_id: str,
    owner_subject_id: str,
) -> Mapping[str, Any] | None:
    if payload is None or payload.get("attachment_manifest") is None:
        return payload
    repository = getattr(
        request.app.state, "ae_voucher_attachment_repository", None
    )
    if not isinstance(repository, SqlAlchemyVoucherAttachmentRepository):
        raise ProjectApplicationFacadeError(
            503,
            "ae.project_application_attachment_unavailable",
            "Project application attachment persistence is unavailable.",
            True,
        )
    try:
        supplied_manifest = payload["attachment_manifest"]
        if not isinstance(supplied_manifest, Mapping):
            raise VoucherAttachmentManifestError(
                "ae.voucher_attachment.invalid",
                "Project application attachment manifest must be an object.",
            )
        batch_id = supplied_manifest.get("attachment_batch_id")
        if not isinstance(batch_id, str) or not batch_id:
            raise VoucherAttachmentManifestError(
                "ae.voucher_attachment.invalid",
                "Project application attachment batch is invalid.",
            )
        batch = repository.get_batch(
            tenant_id=tenant_id,
            attachment_batch_id=batch_id,
        )
        if batch is None or batch["state"] != "LOCKED":
            raise ProjectApplicationFacadeError(
                409,
                "ae.project_application_attachment_not_locked",
                "Project application attachment manifest must be locked.",
            )
        persisted = build_attachment_manifest(batch)
        if supplied_manifest.get("schema_version") == (
            "ae_project_application_attachment_manifest.v1"
        ):
            if project_application_manifest_projection(persisted) != dict(
                supplied_manifest
            ):
                raise ProjectApplicationFacadeError(
                    409,
                    "ae.project_application_attachment_manifest_mismatch",
                    "Project application attachment manifest differs from persistence.",
                )
            manifest = persisted
        else:
            manifest = validate_attachment_manifest(supplied_manifest)
        if (
            manifest["tenant_id"] != tenant_id
            or manifest["owner_subject_ref"]
            != {"type": "oa.user", "id": owner_subject_id}
        ):
            raise ProjectApplicationFacadeError(
                403,
                "ae.project_application_attachment_owner_denied",
                "Project application attachment owner scope does not match.",
            )
        if persisted != manifest:
            raise ProjectApplicationFacadeError(
                409,
                "ae.project_application_attachment_manifest_mismatch",
                "Project application attachment manifest differs from persistence.",
            )
    except ProjectApplicationFacadeError:
        raise
    except (VoucherAttachmentManifestError, VoucherAttachmentPersistenceError) as exc:
        raise ProjectApplicationFacadeError(
            422,
            "ae.project_application_attachment_invalid",
            "Project application attachment manifest is invalid.",
        ) from exc
    return {**payload, "attachment_manifest": manifest}


def _project_application_list(body: Mapping[str, Any]) -> dict[str, Any]:
    if body.get("schema_version") != "eos_project_application_list.v1":
        raise _invalid_response()
    items = body.get("items")
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
        raise _invalid_response()
    cursor = body.get("next_cursor")
    if cursor is not None and (
        not isinstance(cursor, str) or _REQUEST_CODE.fullmatch(cursor) is None
    ):
        raise _invalid_response()
    return {
        "schema_version": PROJECT_APPLICATION_LIST_SCHEMA_VERSION,
        "items": [_project_application_item(item) for item in items],
        "next_cursor": cursor,
    }


def _project_subject_directory(
    identity_body: Mapping[str, Any],
    organization_body: Mapping[str, Any],
) -> dict[str, Any]:
    if identity_body.get("schema_version") != "oa_project_application_directory.v1":
        raise _invalid_response()
    if organization_body.get("schema_version") != (
        "eos_project_application_directory_context_list.v1"
    ):
        raise _invalid_response()
    identities = identity_body.get("items")
    contexts = organization_body.get("items")
    if (
        not isinstance(identities, Sequence)
        or isinstance(identities, (str, bytes))
        or not isinstance(contexts, Sequence)
        or isinstance(contexts, (str, bytes))
    ):
        raise _invalid_response()
    by_subject: dict[str, dict[str, str]] = {}
    for item in identities:
        if not isinstance(item, Mapping):
            raise _invalid_response()
        subject_id = _required_text(item, "subject_id")
        if subject_id in by_subject:
            raise _invalid_response()
        by_subject[subject_id] = {
            "subject_id": subject_id,
            "account_id": _required_text(item, "account_id"),
            "display_name": _required_text(item, "display_name"),
        }
    projected: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in contexts:
        if not isinstance(item, Mapping):
            raise _invalid_response()
        subject_id = _required_text(item, "subject_id")
        identity = by_subject.get(subject_id)
        if identity is None or subject_id in seen:
            continue
        seen.add(subject_id)
        projected.append(
            {
                **identity,
                "department_code": _required_text(item, "department_code"),
                "department_name": _required_text(item, "department_name"),
            }
        )
    projected.sort(
        key=lambda item: (
            item["department_code"],
            item["display_name"],
            item["account_id"],
        )
    )
    return {
        "schema_version": PROJECT_APPLICATION_SUBJECT_DIRECTORY_SCHEMA_VERSION,
        "items": projected,
    }


def _project_application(body: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": PROJECT_APPLICATION_SCHEMA_VERSION,
        **_project_application_item(body),
    }


def _project_application_approval_receipt(
    body: Mapping[str, Any],
) -> dict[str, Any]:
    if body.get("schema_version") != PROJECT_APPLICATION_APPROVAL_RECEIPT_SCHEMA_VERSION:
        raise _invalid_response()
    request_code = _required_text(body, "project_request_code")
    if _REQUEST_CODE.fullmatch(request_code) is None:
        raise _invalid_response()
    created = body.get("created")
    if not isinstance(created, bool):
        raise _invalid_response()
    if _required_text(body, "approval_domain") != "BUSINESS_FORMAL":
        raise _invalid_response()
    approval_case_id = _required_uuid(body, "approval_case_id")
    application_revision = _positive_projection_int(body, "application_revision")
    application_state = _enum(body, "application_state", _APPLICATION_STATES)
    approval_state = _enum(
        body, "approval_state", frozenset({"PENDING", "APPROVED", "REJECTED"})
    )
    active_stage_order = body.get("active_stage_order")
    if active_stage_order is not None and (
        isinstance(active_stage_order, bool)
        or not isinstance(active_stage_order, int)
        or active_stage_order < 1
    ):
        raise _invalid_response()
    stage_count = _positive_projection_int(body, "stage_count")
    if active_stage_order is not None and active_stage_order > stage_count:
        raise _invalid_response()
    approved_project_code = _optional_text(body, "approved_project_code")
    if (
        approved_project_code is not None
        and _PROJECT_CODE.fullmatch(approved_project_code) is None
    ):
        raise _invalid_response()
    if approval_state == "PENDING":
        if application_state != "SUBMITTED" or active_stage_order is None:
            raise _invalid_response()
    elif active_stage_order is not None:
        raise _invalid_response()
    if approval_state == "APPROVED" and (
        application_state != "APPROVED" or approved_project_code is None
    ):
        raise _invalid_response()
    if approval_state == "REJECTED" and application_state != "REJECTED":
        raise _invalid_response()
    approval_line_summary = _project_application_approval_line_summary(
        body, stage_count=stage_count
    )
    return {
        "schema_version": PROJECT_APPLICATION_APPROVAL_RECEIPT_SCHEMA_VERSION,
        "created": created,
        "approval_domain": "BUSINESS_FORMAL",
        "approval_case_id": approval_case_id,
        "project_request_code": request_code,
        "application_revision": application_revision,
        "application_state": application_state,
        "approval_state": approval_state,
        "active_stage_order": active_stage_order,
        "stage_count": stage_count,
        "approved_project_code": approved_project_code,
        **(
            {"approval_line_summary": approval_line_summary}
            if approval_line_summary is not None
            else {}
        ),
    }


def _project_application_approval_line_summary(
    body: Mapping[str, Any], *, stage_count: int
) -> dict[str, Any] | None:
    raw_line = body.get("approval_line_revision")
    if raw_line is None:
        return None
    if not isinstance(raw_line, Mapping):
        raise _invalid_response()
    counts = raw_line.get("counts")
    entries = raw_line.get("entries")
    if not isinstance(counts, Mapping) or not isinstance(entries, Sequence) or isinstance(
        entries, (str, bytes)
    ):
        raise _invalid_response()
    projected_counts = {
        name: _bounded_projection_count(counts, name, maximum)
        for name, maximum in (("approval", 4), ("consent", 5), ("reference", 5))
    }
    if projected_counts["approval"] + projected_counts["consent"] != stage_count:
        raise _invalid_response()
    references: list[str] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            raise _invalid_response()
        if entry.get("line_type") == "REFERENCE":
            references.append(_required_text(entry, "principal_ref"))
    if len(references) != projected_counts["reference"] or len(set(references)) != len(
        references
    ):
        raise _invalid_response()
    publication = body.get("reference_publication")
    if not isinstance(publication, Mapping):
        raise _invalid_response()
    delivered = publication.get("references")
    if not isinstance(delivered, Sequence) or isinstance(delivered, (str, bytes)):
        raise _invalid_response()
    delivered_subjects: list[str] = []
    for item in delivered:
        if not isinstance(item, Mapping) or not isinstance(item.get("created"), bool):
            raise _invalid_response()
        work_item = item.get("work_item")
        if not isinstance(work_item, Mapping) or work_item.get("routing_mode") != "REFERENCE":
            raise _invalid_response()
        delivered_subjects.append(_required_text(work_item, "target_approver_ref"))
    if sorted(delivered_subjects) != sorted(references):
        raise _invalid_response()
    return {
        "schema_version": "ae_project_application_approval_line_summary.v1",
        "line_revision_id": _required_uuid_text(raw_line, "line_revision_id"),
        "semantic_hash": _required_hash_ref(raw_line, "semantic_hash"),
        "counts": projected_counts,
        "reference_subject_ids": sorted(references),
        "reference_delivery_count": len(delivered_subjects),
    }


def _bounded_projection_count(
    value: Mapping[str, Any], field: str, maximum: int
) -> int:
    item = value.get(field)
    if isinstance(item, bool) or not isinstance(item, int) or not 0 <= item <= maximum:
        raise _invalid_response()
    return item


def _project_nvt_reference_list(body: Mapping[str, Any]) -> dict[str, Any]:
    items = body.get("items")
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
        raise _invalid_response()
    projected: list[dict[str, str]] = []
    for value in items:
        if not isinstance(value, Mapping):
            raise _invalid_response()
        status = _required_text(value, "status").upper()
        if status != "ACTIVE":
            raise _invalid_response()
        projected.append(
            {
                "nvt_project_id": _required_uuid_text(value, "nvt_project_id"),
                "nvt_project_code": _required_text(value, "nvt_project_code"),
                "name": _required_text(value, "name"),
            }
        )
    return {
        "schema_version": PROJECT_APPLICATION_NVT_LIST_SCHEMA_VERSION,
        "items": projected,
    }


def _project_company_reference_list(body: Mapping[str, Any]) -> dict[str, Any]:
    if body.get("schema_version") != (
        "eos_project_application_company_reference_list.v1"
    ):
        raise _invalid_response()
    items = body.get("items")
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
        raise _invalid_response()
    projected: list[dict[str, str]] = []
    for value in items:
        if not isinstance(value, Mapping):
            raise _invalid_response()
        projected.append(
            {
                "company_id": _required_uuid_text(value, "company_id"),
                "company_code": _required_text(value, "company_code"),
                "name": _required_text(value, "name"),
                "functional_currency": _required_text(
                    value, "functional_currency"
                ),
            }
        )
    return {
        "schema_version": PROJECT_APPLICATION_COMPANY_LIST_SCHEMA_VERSION,
        "items": projected,
    }


def _project_application_item(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid_response()
    payload = value.get("payload")
    if not isinstance(payload, Mapping):
        raise _invalid_response()
    request_code = _required_text(value, "project_request_code")
    if _REQUEST_CODE.fullmatch(request_code) is None:
        raise _invalid_response()
    state = _enum(value, "state", _APPLICATION_STATES)
    purpose = _enum(value, "purpose_type", _PURPOSE_TYPES)
    approved_code = _optional_text(value, "approved_project_code")
    if approved_code is not None and _PROJECT_CODE.fullmatch(approved_code) is None:
        raise _invalid_response()
    handoff_readiness = _project_handoff_readiness(
        value.get("handoff_readiness"),
        application_state=state,
        approved_project_code=approved_code,
    )
    members = payload.get("initial_members")
    if not isinstance(members, Sequence) or isinstance(members, (str, bytes)):
        raise _invalid_response()
    references = payload.get("reference_subject_ids", [])
    if (
        not isinstance(references, Sequence)
        or isinstance(references, (str, bytes))
        or any(not isinstance(item, str) for item in references)
        or len(references) > 5
    ):
        raise _invalid_response()
    decided_at = _optional_text(value, "decided_at")
    rejection_receipt = _project_application_rejection_receipt(
        value.get("rejection_receipt"),
        project_request_code=request_code,
        state=state,
        decided_at=decided_at,
    )
    if rejection_receipt is not None:
        decided_at = rejection_receipt["rejected_at"]
    return {
        "project_request_code": request_code,
        "approved_project_code": approved_code,
        "handoff_readiness": handoff_readiness,
        "state": state,
        "purpose_type": purpose,
        "applicant_subject_id": _required_text(value, "applicant_subject_id"),
        "project_owner_subject_id": _required_text(value, "project_owner_subject_id"),
        "project_manager_subject_id": _required_text(
            value, "project_manager_subject_id"
        ),
        "current_revision": _positive_projection_int(value, "current_revision"),
        "version": _positive_projection_int(value, "version"),
        "name": _required_text(payload, "name"),
        "initial_members": [_member(item) for item in members],
        "reference_subject_ids": [_required_subject_id(item) for item in references],
        "parent_project_id": _optional_uuid_text(payload, "parent_project_id"),
        "nvt_project_id": _optional_uuid_text(payload, "nvt_project_id"),
        "company_id": _required_uuid_text(payload, "company_id"),
        "start_date": _optional_text(payload, "start_date"),
        "end_date": _optional_text(payload, "end_date"),
        "currency": _required_text(payload, "currency"),
        "overview": _optional_text(payload, "overview") or "",
        "attachment_manifest": _project_attachment_manifest_projection(
            payload.get("attachment_manifest")
        ),
        "budget_intent": _project_budget_intent_projection(
            payload.get("budget_intent")
        ),
        "created_at": _optional_text(value, "created_at"),
        "updated_at": _optional_text(value, "updated_at"),
        "submitted_at": _optional_text(value, "submitted_at"),
        "decided_at": decided_at,
        "rejection_receipt": rejection_receipt,
    }


def _project_application_rejection_receipt(
    value: Any,
    *,
    project_request_code: str,
    state: str,
    decided_at: str | None,
) -> dict[str, Any] | None:
    if state != "REJECTED":
        if value is not None:
            raise _invalid_response()
        return None
    if not isinstance(value, Mapping):
        raise _invalid_response()
    if _required_text(value, "project_request_code") != project_request_code:
        raise _invalid_response()
    rejected_at = _required_text(value, "rejected_at")
    if decided_at is None or not _same_timestamp(rejected_at, decided_at):
        raise _invalid_response()
    reason = _required_text(value, "rejection_reason")
    stage_order = _positive_projection_int(value, "stage_order")
    return {
        "project_request_code": project_request_code,
        "rejected_at": rejected_at,
        "rejection_reason": reason,
        "stage_order": stage_order,
    }


def _same_timestamp(left: str, right: str) -> bool:
    try:
        left_time = datetime.fromisoformat(left.replace("Z", "+00:00"))
        right_time = datetime.fromisoformat(right.replace("Z", "+00:00"))
    except ValueError as exc:
        raise _invalid_response() from exc
    if left_time.tzinfo is None or right_time.tzinfo is None:
        raise _invalid_response()
    return left_time == right_time


def _project_attachment_manifest_projection(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    try:
        return project_application_manifest_projection(value)
    except VoucherAttachmentManifestError as exc:
        raise _invalid_response() from exc


def _project_budget_intent_projection(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping) or value.get("schema_version") != (
        "eos_project_budget_intent.v1"
    ):
        raise _invalid_response()
    mode = _enum(value, "mode", frozenset({"ROUGH", "ACCOUNT_DETAILED"}))
    context_kind = _enum(
        value, "context_kind", frozenset({"ANNUAL_MOTHER", "CHILD_PROJECT"})
    )
    account_lines = value.get("account_lines")
    if not isinstance(account_lines, Sequence) or isinstance(
        account_lines, (str, bytes)
    ):
        raise _invalid_response()
    projected_lines: list[dict[str, Any]] = []
    for line in account_lines:
        if not isinstance(line, Mapping):
            raise _invalid_response()
        projected_lines.append(
            {
                "line_no": _positive_projection_int(line, "line_no"),
                "account_code": _required_text(line, "account_code"),
                "currency": _required_text(line, "currency"),
                "amount": _required_text(line, "amount"),
                "partition_intent": _optional_text(line, "partition_intent"),
                "effective_from": _required_text(line, "effective_from"),
                "effective_until": _optional_text(line, "effective_until"),
                "rationale": _required_text(line, "rationale"),
            }
        )
    rough = value.get("rough")
    projected_rough = None
    if rough is not None:
        if not isinstance(rough, Mapping):
            raise _invalid_response()
        projected_rough = {
            "currency": _required_text(rough, "currency"),
            "total_amount": _required_text(rough, "total_amount"),
        }
    if (mode == "ROUGH") != (projected_rough is not None) or (
        mode == "ROUGH" and projected_lines
    ) or (mode == "ACCOUNT_DETAILED" and not projected_lines):
        raise _invalid_response()
    intent_hash = _required_hash_ref(value, "intent_hash")
    return {
        "schema_version": "ae_project_budget_intent.v1",
        "mode": mode,
        "context_kind": context_kind,
        "requested_posting_policy": _optional_text(
            value, "requested_posting_policy"
        ),
        "fiscal_year": _positive_projection_int(value, "fiscal_year"),
        "effective_from": _required_text(value, "effective_from"),
        "effective_until": _optional_text(value, "effective_until"),
        "rationale": _required_text(value, "rationale"),
        "rough": projected_rough,
        "account_lines": projected_lines,
        "intent_hash": intent_hash,
    }


def _member(value: Any) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise _invalid_response()
    return {
        "subject_id": _required_text(value, "subject_id"),
        "member_role": _enum(value, "member_role", _MEMBER_ROLES),
    }


def _project_handoff_readiness(
    value: Any,
    *,
    application_state: str,
    approved_project_code: str | None,
) -> dict[str, Any] | None:
    if application_state != "APPROVED":
        if value is not None or approved_project_code is not None:
            raise _invalid_response()
        return None
    if not isinstance(value, Mapping) or approved_project_code is None:
        raise _invalid_response()
    if value.get("schema_version") != "eos_project_handoff_readiness.v1":
        raise _invalid_response()
    project_code = _required_text(value, "project_code").upper()
    if project_code != approved_project_code:
        raise _invalid_response()
    project_status = _enum(value, "project_status", _PROJECT_STATES)
    authorization_sync_state = _enum(value, "authorization_sync_state", _SYNC_STATES)
    agent_sync_state = _enum(value, "agent_sync_state", _SYNC_STATES)
    budget_readiness = (
        "LEGACY_NOT_DECLARED"
        if value.get("budget_readiness") is None
        else _enum(value, "budget_readiness", _BUDGET_READINESS_STATES)
    )
    spending_authority = value.get("spending_authority", "BLOCKED")
    if spending_authority not in {"AVAILABLE", "BLOCKED"}:
        raise _invalid_response()
    if budget_readiness != "BUDGET_APPROVED" and spending_authority != "BLOCKED":
        raise _invalid_response()
    downstream_ready = value.get("downstream_ready")
    if not isinstance(downstream_ready, bool):
        raise _invalid_response()
    expected_ready = (
        project_status == "ACTIVE"
        and authorization_sync_state == "IN_SYNC"
        and agent_sync_state == "IN_SYNC"
    )
    if downstream_ready is not expected_ready:
        raise _invalid_response()
    return {
        "schema_version": "ae_project_handoff_readiness.v1",
        "project_code": project_code,
        "project_status": project_status,
        "project_version": _positive_projection_int(value, "project_version"),
        "authorization_sync_state": authorization_sync_state,
        "agent_sync_state": agent_sync_state,
        "budget_readiness": budget_readiness,
        "budget_block_reason": _optional_text(value, "budget_block_reason"),
        "spending_authority": spending_authority,
        "downstream_ready": downstream_ready,
    }


def _application_path(value: str) -> str:
    normalized = str(value).strip().upper()
    if _REQUEST_CODE.fullmatch(normalized) is None:
        raise ProjectApplicationFacadeError(
            422,
            "ae.project_application_request_code_invalid",
            "Project request code is invalid.",
        )
    return f"/internal/v2/project-applications/{normalized}"


def _positive_int(value: Mapping[str, Any], field: str) -> int:
    item = value.get(field)
    if isinstance(item, bool) or not isinstance(item, int) or item < 1:
        raise ProjectApplicationFacadeError(
            422,
            "ae.project_application_payload_invalid",
            f"{field} must be a positive integer.",
        )
    return item


def _required_uuid(value: Mapping[str, Any], field: str) -> str:
    try:
        return str(uuid.UUID(str(value.get(field))))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ProjectApplicationFacadeError(
            422,
            "ae.project_application_payload_invalid",
            f"{field} must be a UUID.",
        ) from exc


def _required_hash_ref(value: Mapping[str, Any], field: str) -> str:
    item = value.get(field)
    if not isinstance(item, str) or _HASH_REF.fullmatch(item) is None:
        raise _invalid_response()
    return item


def _required_text(value: Mapping[str, Any], field: str) -> str:
    item = value.get(field)
    if not isinstance(item, str) or not item.strip():
        raise _invalid_response()
    return item.strip()


def _required_subject_id(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise _invalid_response()
    return normalized


def _optional_text(value: Mapping[str, Any], field: str) -> str | None:
    item = value.get(field)
    if item is None:
        return None
    if not isinstance(item, str) or not item.strip():
        raise _invalid_response()
    return item.strip()


def _optional_uuid_text(value: Mapping[str, Any], field: str) -> str | None:
    item = _optional_text(value, field)
    if item is None:
        return None
    try:
        return str(uuid.UUID(item))
    except ValueError as exc:
        raise _invalid_response() from exc


def _required_uuid_text(value: Mapping[str, Any], field: str) -> str:
    item = _required_text(value, field)
    try:
        return str(uuid.UUID(item))
    except ValueError as exc:
        raise _invalid_response() from exc


def _positive_projection_int(value: Mapping[str, Any], field: str) -> int:
    item = value.get(field)
    if isinstance(item, bool) or not isinstance(item, int) or item < 1:
        raise _invalid_response()
    return item


def _enum(value: Mapping[str, Any], field: str, admitted: frozenset[str]) -> str:
    item = _required_text(value, field).upper()
    if item not in admitted:
        raise _invalid_response()
    return item


def _response_body(response: httpx.Response) -> Mapping[str, Any]:
    try:
        body = response.json()
    except ValueError as exc:
        raise _invalid_response() from exc
    if not isinstance(body, Mapping):
        raise _invalid_response()
    return body


def _invalid_response() -> ProjectApplicationFacadeError:
    return ProjectApplicationFacadeError(
        502,
        "ae.project_application_response_invalid",
        "Project application response is invalid.",
        True,
    )


__all__ = [
    "EosProjectApplicationClient",
    "HttpEosProjectApplicationClient",
    "ProjectApplicationFacadeError",
    "build_default_eos_project_application_client",
    "register_project_application_facade_routes",
]
