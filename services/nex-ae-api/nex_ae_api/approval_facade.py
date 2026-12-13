from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import quote
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from nex_runtime import (
    DEFAULT_USER_SCOPE,
    SERVICE_SPECS,
    problem_response,
    request_id_from_headers,
    trace_id_from_headers,
)
from nex_runtime.semantic_hashes import (
    nsl_write_payload_hash_ref,
    semantic_sha256_hash_ref,
    validate_hash_ref,
)

from nex_ae_api.approval_projection import (
    ApprovalProjectionError,
    build_user_approval_projection,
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
from nex_ae_api.voucher_attachment_storage import (
    VoucherAttachmentObjectGateway,
    VoucherAttachmentStorageError,
)

DEFAULT_WC_APPROVAL_BASE_URL = (
    f"http://127.0.0.1:{SERVICE_SPECS['nex-wc'].default_port}"
)
DEFAULT_EOS_ACCOUNTING_BASE_URL = (
    f"http://127.0.0.1:{SERVICE_SPECS['nex-eos'].default_port}"
)


class WcApprovalClient(Protocol):
    def list_gates(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        limit: int,
        request_id: str,
        trace_id: str,
    ) -> Mapping[str, Any]: ...

    def get_gate(
        self,
        approval_work_item_id: str,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
    ) -> Mapping[str, Any]: ...

    def decide_gate(
        self,
        approval_work_item_id: str,
        payload: Mapping[str, Any],
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
    ) -> tuple[Mapping[str, Any], int]: ...

    def claim_gate(
        self,
        approval_work_item_id: str,
        payload: Mapping[str, Any],
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
    ) -> tuple[Mapping[str, Any], int]: ...


class EosAccountingDisplayClient(Protocol):
    def get_project_application_review_display(
        self,
        project_request_code: str,
        *,
        tenant_id: str,
        request_id: str,
        trace_id: str,
    ) -> Mapping[str, Any]: ...

    def get_document_signoff_display(
        self,
        case_id: str,
        *,
        tenant_id: str,
        request_id: str,
        trace_id: str,
    ) -> Mapping[str, Any]: ...

    def get_case_display(
        self,
        case_id: str,
        *,
        tenant_id: str,
        request_id: str,
        trace_id: str,
    ) -> Mapping[str, Any]: ...

    def get_candidate_display(
        self,
        candidate_id: str,
        *,
        expected_revision: int,
        expected_hash: str,
        tenant_id: str,
        request_id: str,
        trace_id: str,
    ) -> Mapping[str, Any]: ...

    def get_candidate_review(
        self,
        candidate_id: str,
        *,
        tenant_id: str,
        request_id: str,
        trace_id: str,
    ) -> Mapping[str, Any]: ...

    def correct_candidate_accounts(
        self,
        candidate_id: str,
        payload: Mapping[str, Any],
        *,
        tenant_id: str,
        request_id: str,
        trace_id: str,
    ) -> tuple[Mapping[str, Any], int]: ...


@dataclass(frozen=True)
class ApprovalFacadeError(Exception):
    status_code: int
    error_code: str
    detail: str
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class HttpWcApprovalClient:
    base_url: str = DEFAULT_WC_APPROVAL_BASE_URL
    service_token: str | None = None
    timeout_seconds: float = 15.0

    def list_gates(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        limit: int,
        request_id: str,
        trace_id: str,
    ) -> Mapping[str, Any]:
        body = self._request(
            "GET",
            "/api/v1/approval-gates",
            tenant_id=tenant_id,
            subject_id=subject_id,
            request_id=request_id,
            trace_id=trace_id,
            params={"limit": limit},
        )[0]
        _require_safe_approval_inbox(body)
        return body

    def get_gate(
        self,
        approval_work_item_id: str,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
    ) -> Mapping[str, Any]:
        body = self._request(
            "GET",
            f"/api/v1/approval-gates/{approval_work_item_id}",
            tenant_id=tenant_id,
            subject_id=subject_id,
            request_id=request_id,
            trace_id=trace_id,
        )[0]
        _require_safe_approval_detail(body)
        return body

    def decide_gate(
        self,
        approval_work_item_id: str,
        payload: Mapping[str, Any],
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
    ) -> tuple[Mapping[str, Any], int]:
        body, status_code = self._request(
            "POST",
            f"/api/v1/approval-gates/{approval_work_item_id}/decisions",
            tenant_id=tenant_id,
            subject_id=subject_id,
            request_id=request_id,
            trace_id=trace_id,
            json=dict(payload),
        )
        _require_safe_approval_decision(body)
        return body, status_code

    def claim_gate(
        self,
        approval_work_item_id: str,
        payload: Mapping[str, Any],
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
    ) -> tuple[Mapping[str, Any], int]:
        body, status_code = self._request(
            "POST",
            f"/api/v1/approval-gates/{approval_work_item_id}/claim",
            tenant_id=tenant_id,
            subject_id=subject_id,
            request_id=request_id,
            trace_id=trace_id,
            json=dict(payload),
        )
        if body.get("approval_work_item_id") != approval_work_item_id:
            raise ApprovalFacadeError(
                502,
                "ae.wc_approval_claim_response_invalid",
                "WC approval claim response is invalid.",
                True,
            )
        return body, status_code

    def _request(
        self,
        method: str,
        path: str,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
        params: Mapping[str, Any] | None = None,
        json: Mapping[str, Any] | None = None,
    ) -> tuple[Mapping[str, Any], int]:
        try:
            token = resolve_ae_outbound_service_token(
                self.service_token,
                audience="nex-wc",
            )
            response = httpx.request(
                method,
                f"{self.base_url.rstrip('/')}{path}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "X-NeX-Tenant-Id": tenant_id,
                    "X-NeX-Subject-Id": subject_id,
                    "X-Request-ID": request_id,
                    "traceparent": f"00-{trace_id}-00f067aa0ba902b7-01",
                    "X-Service-ID": "nex-ae-api",
                },
                params=params,
                json=json,
                timeout=self.timeout_seconds,
            )
        except (httpx.HTTPError, AeOutboundServiceTokenError) as exc:
            raise ApprovalFacadeError(
                503,
                "ae.wc_approval_unavailable",
                "WC approval service is unavailable.",
                True,
            ) from exc

        body = _safe_response_json(response)
        if response.status_code >= 400:
            problem = body or {}
            raise ApprovalFacadeError(
                response.status_code,
                str(problem.get("error_code") or "ae.wc_approval_request_failed"),
                str(problem.get("detail") or "WC approval request failed."),
                bool(problem.get("retryable", response.status_code >= 500)),
            )
        if body is None:
            raise ApprovalFacadeError(
                502,
                "ae.wc_approval_response_invalid",
                "WC approval response is invalid.",
                True,
            )
        return dict(body), response.status_code


def build_default_wc_approval_client() -> HttpWcApprovalClient:
    return HttpWcApprovalClient(
        base_url=os.getenv("NEX_WC_BASE_URL", DEFAULT_WC_APPROVAL_BASE_URL),
        service_token=os.getenv("NEX_AE_TO_WC_SERVICE_TOKEN"),
    )


@dataclass(frozen=True)
class HttpEosAccountingDisplayClient:
    base_url: str = DEFAULT_EOS_ACCOUNTING_BASE_URL
    service_token: str | None = None
    timeout_seconds: float = 15.0

    def get_project_application_review_display(
        self, project_request_code: str, **context
    ) -> Mapping[str, Any]:
        return self._request(
            "/internal/v2/project-applications/"
            f"{project_request_code}/approval-review-display",
            validate_document=False,
            **context,
        )

    def get_document_signoff_display(
        self, case_id: str, **context
    ) -> Mapping[str, Any]:
        return self._request(
            f"/internal/v2/finance/document-signoff-cases/{case_id}/review-display",
            validate_document=False,
            **context,
        )

    def get_case_display(self, case_id: str, **context) -> Mapping[str, Any]:
        return self._request(
            f"/internal/v2/finance/accounting-approval-cases/{case_id}/display",
            **context,
        )

    def get_candidate_display(
        self,
        candidate_id: str,
        *,
        expected_revision: int,
        expected_hash: str,
        **context,
    ) -> Mapping[str, Any]:
        return self._request(
            f"/internal/v2/finance/voucher-candidates/{candidate_id}/accounting-display",
            params={
                "expected_revision": expected_revision,
                "expected_hash": expected_hash,
            },
            **context,
        )

    def get_candidate_review(self, candidate_id: str, **context) -> Mapping[str, Any]:
        return self._request(
            f"/internal/v2/finance/voucher-candidates/{candidate_id}/review",
            validate_document=False,
            **context,
        )

    def correct_candidate_accounts(
        self,
        candidate_id: str,
        payload: Mapping[str, Any],
        **context,
    ) -> tuple[Mapping[str, Any], int]:
        body = self._request(
            f"/internal/v2/finance/voucher-candidates/{candidate_id}/account-corrections",
            method="POST",
            payload=payload,
            validate_document=False,
            **context,
        )
        return body, 201 if body.get("idempotency_disposition") == "CREATED" else 200

    def _request(
        self,
        path: str,
        *,
        method: str = "GET",
        tenant_id: str,
        request_id: str,
        trace_id: str,
        params: Mapping[str, Any] | None = None,
        payload: Mapping[str, Any] | None = None,
        validate_document: bool = True,
    ) -> Mapping[str, Any]:
        try:
            token = resolve_ae_outbound_service_token(
                self.service_token,
                audience="nex-eos",
            )
            response = httpx.request(
                method,
                f"{self.base_url.rstrip('/')}{path}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "X-NeX-Tenant-Id": tenant_id,
                    "X-Request-ID": request_id,
                    "traceparent": f"00-{trace_id}-00f067aa0ba902b7-01",
                    "X-Service-ID": "nex-ae-api",
                },
                params=params,
                json=dict(payload) if payload is not None else None,
                timeout=self.timeout_seconds,
            )
        except (httpx.HTTPError, AeOutboundServiceTokenError) as exc:
            raise ApprovalFacadeError(
                503,
                "ae.eos_accounting_display_unavailable",
                "EOS accounting display service is unavailable.",
                True,
            ) from exc
        body = _safe_response_json(response)
        if response.status_code >= 400:
            raise ApprovalFacadeError(
                response.status_code,
                "ae.eos_accounting_display_rejected",
                "EOS accounting display request was rejected.",
                response.status_code >= 500,
            )
        if body is None:
            raise ApprovalFacadeError(
                502,
                "ae.eos_accounting_display_invalid",
                "EOS accounting display response is invalid.",
                True,
            )
        if validate_document:
            _require_safe_accounting_document(body)
        return dict(body)


def build_default_eos_accounting_display_client() -> HttpEosAccountingDisplayClient:
    return HttpEosAccountingDisplayClient(
        base_url=os.getenv(
            "NEX_EOS_BASE_URL",
            DEFAULT_EOS_ACCOUNTING_BASE_URL,
        ),
        service_token=os.getenv("NEX_AE_TO_EOS_SERVICE_TOKEN"),
    )


def register_approval_facade_routes(
    app: FastAPI,
    *,
    wc_client: WcApprovalClient | None = None,
    eos_accounting_client: EosAccountingDisplayClient | None = None,
    oa_session_client: OaUserSessionClient | None = None,
    session_mode: str | None = None,
    attachment_gateway: VoucherAttachmentObjectGateway | None = None,
) -> None:
    client = wc_client or build_default_wc_approval_client()
    accounting_client = (
        eos_accounting_client or build_default_eos_accounting_display_client()
    )

    @app.get("/api/v1/approval-gates", response_model=None)
    def list_approval_gates(
        request: Request,
        limit: int = Query(default=50, ge=1, le=100),
        authorization: str | None = Header(default=None),
    ):
        auth = _browser_approval_context(
            request,
            authorization,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        try:
            return client.list_gates(
                tenant_id=auth.browser_context.tenant_id,
                subject_id=auth.browser_context.user_id,
                limit=limit,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
            )
        except ApprovalFacadeError as exc:
            return _approval_problem(request, exc)

    @app.get(
        "/api/v1/approval-gates/{approval_work_item_id}",
        response_model=None,
    )
    def get_approval_gate(
        approval_work_item_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        auth = _browser_approval_context(
            request,
            authorization,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        try:
            detail = client.get_gate(
                approval_work_item_id,
                tenant_id=auth.browser_context.tenant_id,
                subject_id=auth.browser_context.user_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
            )
            project_application_display = _load_project_application_review_display(
                detail=detail,
                accounting_client=accounting_client,
                tenant_id=auth.browser_context.tenant_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
            )
            display = _load_document_signoff_display(
                detail=detail,
                accounting_client=accounting_client,
                tenant_id=auth.browser_context.tenant_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
            )
            accounting_document = (
                _load_accounting_document(
                    detail=detail,
                    accounting_client=accounting_client,
                    tenant_id=auth.browser_context.tenant_id,
                    request_id=request_id_from_headers(request),
                    trace_id=trace_id_from_headers(request),
                )
                if display is None and project_application_display is None
                else None
            )
            return _detail_with_review_manifest(
                detail,
                display,
                accounting_document=accounting_document,
                project_application_display=project_application_display,
            )
        except ApprovalFacadeError as exc:
            return _approval_problem(request, exc)

    @app.get(
        "/api/v1/approval-gates/{approval_work_item_id}/user-projection",
        response_model=None,
    )
    def get_approval_gate_user_projection(
        approval_work_item_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        auth = _browser_approval_context(
            request,
            authorization,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        try:
            detail = client.get_gate(
                approval_work_item_id,
                tenant_id=auth.browser_context.tenant_id,
                subject_id=auth.browser_context.user_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
            )
            project_application_display = _load_project_application_review_display(
                detail=detail,
                accounting_client=accounting_client,
                tenant_id=auth.browser_context.tenant_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
            )
            accounting_ref = _accounting_reference(detail)
            document_signoff_display = _load_document_signoff_display(
                detail=detail,
                accounting_client=accounting_client,
                tenant_id=auth.browser_context.tenant_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
            )
            accounting_document = None
            diagnostic_code = None
            if accounting_ref is not None and document_signoff_display is None:
                if accounting_ref["kind"] == "INVALID":
                    diagnostic_code = "ae.accounting_reference_invalid"
                else:
                    try:
                        context = {
                            "tenant_id": auth.browser_context.tenant_id,
                            "request_id": request_id_from_headers(request),
                            "trace_id": trace_id_from_headers(request),
                        }
                        if accounting_ref["kind"] == "CASE":
                            accounting_document = accounting_client.get_case_display(
                                accounting_ref["case_id"],
                                **context,
                            )
                        else:
                            accounting_document = (
                                accounting_client.get_candidate_display(
                                    accounting_ref["candidate_id"],
                                    expected_revision=accounting_ref[
                                        "candidate_revision"
                                    ],
                                    expected_hash=accounting_ref["candidate_hash"],
                                    **context,
                                )
                            )
                    except ApprovalFacadeError as exc:
                        diagnostic_code = exc.error_code
            return build_user_approval_projection(
                tenant_id=auth.browser_context.tenant_id,
                detail=detail,
                accounting_document=accounting_document,
                accounting_diagnostic_code=diagnostic_code,
                document_signoff_display=document_signoff_display,
                project_application_display=project_application_display,
            )
        except ApprovalProjectionError as exc:
            return _approval_problem(
                request,
                ApprovalFacadeError(
                    502,
                    "ae.approval_projection_invalid",
                    str(exc),
                    True,
                ),
            )
        except ApprovalFacadeError as exc:
            return _approval_problem(request, exc)

    @app.get(
        "/api/v1/approval-gates/{approval_work_item_id}/attachments/"
        "{attachment_id}/content",
        response_model=None,
    )
    def get_approval_attachment_content(
        approval_work_item_id: str,
        attachment_id: str,
        request: Request,
        download: bool = Query(default=False),
        authorization: str | None = Header(default=None),
    ):
        auth = _browser_approval_context(
            request,
            authorization,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        if attachment_gateway is None:
            return _approval_problem(
                request,
                ApprovalFacadeError(
                    503,
                    "ae.approval_attachment_unavailable",
                    "Approval attachment storage is unavailable.",
                    True,
                ),
            )
        try:
            context = {
                "tenant_id": auth.browser_context.tenant_id,
                "subject_id": auth.browser_context.user_id,
                "request_id": request_id_from_headers(request),
                "trace_id": trace_id_from_headers(request),
            }
            detail = client.get_gate(approval_work_item_id, **context)
            project_application_display = _load_project_application_review_display(
                detail=detail,
                accounting_client=accounting_client,
                tenant_id=context["tenant_id"],
                request_id=context["request_id"],
                trace_id=context["trace_id"],
            )
            display = _load_document_signoff_display(
                detail=detail,
                accounting_client=accounting_client,
                tenant_id=context["tenant_id"],
                request_id=context["request_id"],
                trace_id=context["trace_id"],
            )
            accounting_document = (
                _load_accounting_document(
                    detail=detail,
                    accounting_client=accounting_client,
                    tenant_id=context["tenant_id"],
                    request_id=context["request_id"],
                    trace_id=context["trace_id"],
                )
                if display is None and project_application_display is None
                else None
            )
            if project_application_display is not None:
                item = _review_project_application_attachment(
                    project_application_display,
                    attachment_id,
                )
            elif display is not None:
                item = _review_attachment(display, attachment_id)
            else:
                item = _review_accounting_evidence(
                    accounting_document,
                    attachment_id,
                )
            opened = attachment_gateway.open_for_authorized_review(
                tenant_id=context["tenant_id"],
                object_ref=item["object_ref"],
            )
        except VoucherAttachmentStorageError as exc:
            return _approval_problem(
                request,
                ApprovalFacadeError(
                    exc.status_code,
                    exc.error_code,
                    exc.detail,
                    exc.retryable,
                ),
            )
        except ApprovalFacadeError as exc:
            return _approval_problem(request, exc)
        disposition = "attachment" if download else "inline"
        encoded_name = quote(opened.display_name, safe="")
        return StreamingResponse(
            _stream_and_close(opened.source),
            media_type=opened.media_type,
            headers={
                "Content-Length": str(opened.size_bytes),
                "Content-Disposition": (
                    f"{disposition}; filename*=UTF-8''{encoded_name}"
                ),
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.post(
        "/api/v1/approval-gates/{approval_work_item_id}/claim",
        response_model=None,
    )
    def claim_approval_gate(
        approval_work_item_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        auth = _browser_approval_context(
            request,
            authorization,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        try:
            if (
                set(payload) != {"schema_version", "client_command_id"}
                or payload.get("schema_version") != "wc_approval_claim_request.v1"
            ):
                raise ApprovalFacadeError(
                    422,
                    "ae.approval_claim_request_invalid",
                    "Approval claim request is invalid.",
                )
            result, status_code = client.claim_gate(
                approval_work_item_id,
                payload,
                tenant_id=auth.browser_context.tenant_id,
                subject_id=auth.browser_context.user_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
            )
            return JSONResponse(result, status_code=status_code)
        except ApprovalFacadeError as exc:
            return _approval_problem(request, exc)

    @app.post(
        "/api/v1/approval-gates/{approval_work_item_id}/decisions",
        response_model=None,
    )
    def decide_approval_gate(
        approval_work_item_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        auth = _browser_approval_context(
            request,
            authorization,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        try:
            result, status_code = client.decide_gate(
                approval_work_item_id,
                _decision_request(payload),
                tenant_id=auth.browser_context.tenant_id,
                subject_id=auth.browser_context.user_id,
                request_id=request_id_from_headers(request),
                trace_id=trace_id_from_headers(request),
            )
            return JSONResponse(dict(result), status_code=status_code)
        except ApprovalFacadeError as exc:
            return _approval_problem(request, exc)

    @app.post(
        "/api/v1/approval-gates/{approval_work_item_id}/account-corrections",
        response_model=None,
    )
    def reject_and_correct_accounting_accounts(
        approval_work_item_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        auth = _browser_approval_context(
            request,
            authorization,
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        try:
            correction = _account_correction_request(payload)
            context = {
                "tenant_id": auth.browser_context.tenant_id,
                "request_id": request_id_from_headers(request),
                "trace_id": trace_id_from_headers(request),
            }
            detail = client.get_gate(
                approval_work_item_id,
                subject_id=auth.browser_context.user_id,
                **context,
            )
            accounting_ref = _accounting_reference(detail)
            if accounting_ref is None or accounting_ref["kind"] == "INVALID":
                raise ApprovalFacadeError(
                    409,
                    "ae.accounting_correction_target_invalid",
                    "Approval gate is not bound to an accounting Candidate.",
                )
            if accounting_ref["kind"] == "CASE":
                document = accounting_client.get_case_display(
                    accounting_ref["case_id"], **context
                )
            else:
                document = accounting_client.get_candidate_display(
                    accounting_ref["candidate_id"],
                    expected_revision=accounting_ref["candidate_revision"],
                    expected_hash=accounting_ref["candidate_hash"],
                    **context,
                )
            _require_safe_accounting_document(document)
            decision, _ = client.decide_gate(
                approval_work_item_id,
                {
                    "schema_version": "wc_approval_decision_request.v1",
                    "decision": "REJECT",
                    "decision_comment": correction["decision_comment"],
                    "correlation_id": correction["correlation_id"],
                    "causation_id": correction["causation_id"],
                },
                subject_id=auth.browser_context.user_id,
                **context,
            )
            review = accounting_client.get_candidate_review(
                str(document["candidate_id"]), **context
            )
            return_event = _matching_accounting_return_event(
                review,
                candidate_id=str(document["candidate_id"]),
                candidate_revision=int(document["candidate_revision"]),
                candidate_hash=str(document["candidate_hash"]),
                actor_subject_id=auth.browser_context.user_id,
                reason=correction["decision_comment"],
            )
            command = _account_correction_command(
                tenant_id=auth.browser_context.tenant_id,
                subject_id=auth.browser_context.user_id,
                approval_work_item_id=approval_work_item_id,
                document=document,
                return_event=return_event,
                replacements=correction["account_replacements"],
                trace_id=context["trace_id"],
            )
            result, status_code = accounting_client.correct_candidate_accounts(
                str(document["candidate_id"]), command, **context
            )
            return JSONResponse(
                {
                    "schema_version": "ae_accounting_account_correction_result.v1",
                    "approval_decision": dict(decision),
                    "candidate_ref": result["candidate_ref"],
                    "revision_ref": result["revision_ref"],
                    "next_action": result["next_action"],
                },
                status_code=status_code,
            )
        except ApprovalFacadeError as exc:
            return _approval_problem(request, exc)


def _browser_approval_context(
    request: Request,
    authorization: str | None,
    *,
    oa_session_client: OaUserSessionClient | None,
    session_mode: str | None,
) -> AeFacadeRouteAuthContext | JSONResponse:
    result = authorize_ae_facade_route_request(
        request,
        authorization,
        required_user_scopes=(DEFAULT_USER_SCOPE,),
        oa_session_client=oa_session_client,
        session_mode=session_mode,
    )
    if isinstance(result, JSONResponse):
        return result
    if result.browser_context is None:
        return problem_response(
            request,
            status_code=403,
            error_code="ae.approval_browser_session_required",
            title="AE approval browser session required",
            detail="Approval interaction requires an authenticated browser user.",
            retryable=False,
        )
    return result


def _load_project_application_review_display(
    *,
    detail: Mapping[str, Any],
    accounting_client: EosAccountingDisplayClient,
    tenant_id: str,
    request_id: str,
    trace_id: str,
) -> Mapping[str, Any] | None:
    request_code = _project_application_request_code(detail)
    if request_code is None:
        return None
    display = accounting_client.get_project_application_review_display(
        request_code,
        tenant_id=tenant_id,
        request_id=request_id,
        trace_id=trace_id,
    )
    if (
        display.get("schema_version")
        not in {
            "eos_project_application_review_display.v1",
            "eos_project_application_review_display.v2",
        }
        or display.get("tenant_id") != tenant_id
        or display.get("project_request_code") != request_code
        or not isinstance(display.get("attachments"), list)
    ):
        raise ApprovalFacadeError(
            502,
            "ae.project_application_review_display_invalid",
            "EOS Project application review display is invalid.",
            True,
        )
    return display


def _project_application_request_code(detail: Mapping[str, Any]) -> str | None:
    gate = detail.get("gate")
    if not isinstance(gate, Mapping):
        return None
    try:
        summary = json.loads(str(gate.get("summary")))
    except (TypeError, ValueError):
        return None
    if not isinstance(summary, Mapping) or summary.get("purpose") != "PROJECT_APPLICATION":
        return None
    request_code = summary.get("project_request_code")
    target = gate.get("approval_target_ref")
    prefix = "eos.project-application:"
    if (
        not isinstance(request_code, str)
        or not request_code
        or not isinstance(target, str)
        or target != f"{prefix}{request_code}"
    ):
        raise ApprovalFacadeError(
            502,
            "ae.project_application_reference_invalid",
            "Project application approval reference is invalid.",
            True,
        )
    return request_code


def _load_document_signoff_display(
    *,
    detail: Mapping[str, Any],
    accounting_client: EosAccountingDisplayClient,
    tenant_id: str,
    request_id: str,
    trace_id: str,
) -> Mapping[str, Any] | None:
    case_id = _document_signoff_case_id(detail)
    if case_id is None:
        return None
    display = accounting_client.get_document_signoff_display(
        case_id,
        tenant_id=tenant_id,
        request_id=request_id,
        trace_id=trace_id,
    )
    if (
        display.get("schema_version") != "eos_document_signoff_review_display.v1"
        or display.get("tenant_id") != tenant_id
        or display.get("case_id") != case_id
        or not isinstance(display.get("title"), str)
        or not isinstance(display.get("content"), str)
        or not isinstance(display.get("attachments"), list)
        or not isinstance(display.get("attachment_manifest_hash"), str)
    ):
        raise ApprovalFacadeError(
            502,
            "ae.document_signoff_display_invalid",
            "EOS document signoff display is invalid.",
            True,
        )
    return display


def _document_signoff_case_id(detail: Mapping[str, Any]) -> str | None:
    gate = detail.get("gate")
    if not isinstance(gate, Mapping):
        return None
    summary = gate.get("summary")
    try:
        parsed = json.loads(str(summary))
    except (TypeError, ValueError):
        return None
    if not isinstance(parsed, Mapping) or parsed.get("purpose") != "DOCUMENT_SIGNOFF":
        return None
    target = gate.get("approval_target_ref")
    prefix = "eos.scoped-approval-case:"
    if not isinstance(target, str) or not target.startswith(prefix):
        raise ApprovalFacadeError(
            502,
            "ae.document_signoff_reference_invalid",
            "Document signoff approval reference is invalid.",
            True,
        )
    case_id = target.removeprefix(prefix)
    try:
        return str(UUID(case_id))
    except ValueError as exc:
        raise ApprovalFacadeError(
            502,
            "ae.document_signoff_reference_invalid",
            "Document signoff approval reference is invalid.",
            True,
        ) from exc


def _detail_with_review_manifest(
    detail: Mapping[str, Any],
    display: Mapping[str, Any] | None,
    *,
    accounting_document: Mapping[str, Any] | None = None,
    project_application_display: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    projected = dict(detail)
    if project_application_display is not None:
        gate = dict(projected["gate"])
        gate["project_application"] = _project_application_user_display(
            project_application_display
        )
        if project_application_display.get("attachments"):
            gate["attachment_manifest"] = _project_application_review_manifest(
                project_application_display,
                gate_id=str(gate["gate_id"]),
            )
        projected["gate"] = gate
        return projected
    if display is not None and display.get("attachments"):
        gate = dict(projected["gate"])
        gate["attachment_manifest"] = _attachment_review_manifest(
            display,
            gate_id=str(gate["gate_id"]),
        )
        projected["gate"] = gate
        return projected
    if accounting_document is not None and accounting_document.get("evidence"):
        gate = dict(projected["gate"])
        gate["attachment_manifest"] = _accounting_evidence_review_manifest(
            accounting_document,
            gate_id=str(gate["gate_id"]),
        )
        projected["gate"] = gate
    return projected


def _load_accounting_document(
    *,
    detail: Mapping[str, Any],
    accounting_client: EosAccountingDisplayClient,
    tenant_id: str,
    request_id: str,
    trace_id: str,
) -> Mapping[str, Any] | None:
    reference = _accounting_reference(detail)
    if reference is None or reference["kind"] == "INVALID":
        return None
    context = {
        "tenant_id": tenant_id,
        "request_id": request_id,
        "trace_id": trace_id,
    }
    if reference["kind"] == "CASE":
        return accounting_client.get_case_display(reference["case_id"], **context)
    return accounting_client.get_candidate_display(
        reference["candidate_id"],
        expected_revision=reference["candidate_revision"],
        expected_hash=reference["candidate_hash"],
        **context,
    )


def _project_application_user_display(
    display: Mapping[str, Any],
) -> dict[str, Any]:
    fields = (
        "schema_version",
        "tenant_id",
        "project_request_code",
        "application_revision",
        "application_request_hash",
        "application_state",
        "approval_state",
        "active_stage_order",
        "stage_count",
        "name",
        "overview",
        "purpose_type",
        "requester_subject_id",
        "project_owner_subject_id",
        "project_manager_subject_id",
        "company_id",
        "nvt_project_id",
        "start_date",
        "end_date",
        "currency",
        "initial_members",
        "reference_subject_ids",
        "budget_intent",
    )
    return {field: display.get(field) for field in fields}


def _project_application_review_manifest(
    display: Mapping[str, Any], *, gate_id: str
) -> dict[str, Any]:
    items = []
    for raw in display["attachments"]:
        item = _admit_project_application_attachment(raw)
        root = (
            f"/api/v1/approval-gates/{gate_id}/attachments/"
            f"{item['attachment_id']}/content"
        )
        items.append(
            {
                "attachment_id": item["attachment_id"],
                "display_name": item["display_name"],
                "media_type": item["media_type"],
                "size_bytes": item["size_bytes"],
                "content_route": f"{root}?download=false",
                "download_route": f"{root}?download=true",
            }
        )
    return {
        "schema_version": "ae_voucher_attachment_review_manifest.v1",
        "attachment_batch_id": display.get("attachment_batch_id"),
        "attachment_manifest_hash": display.get("attachment_manifest_hash"),
        "state": "LOCKED",
        "attachment_count": len(items),
        "total_size_bytes": sum(item["size_bytes"] for item in items),
        "items": items,
    }


def _attachment_review_manifest(
    display: Mapping[str, Any], *, gate_id: str
) -> dict[str, Any]:
    items = []
    for raw in display["attachments"]:
        if not isinstance(raw, Mapping):
            raise ApprovalFacadeError(
                502,
                "ae.document_signoff_display_invalid",
                "EOS document signoff attachment display is invalid.",
                True,
            )
        item = _admit_review_attachment(raw)
        root = f"/api/v1/approval-gates/{gate_id}/attachments/{item['attachment_id']}/content"
        items.append(
            {
                "attachment_id": item["attachment_id"],
                "display_name": item["display_name"],
                "media_type": item["media_type"],
                "size_bytes": item["size"],
                "content_route": f"{root}?download=false",
                "download_route": f"{root}?download=true",
            }
        )
    return {
        "schema_version": "ae_voucher_attachment_review_manifest.v1",
        "attachment_batch_id": f"document-signoff:{display['case_id']}",
        "attachment_manifest_hash": display["attachment_manifest_hash"],
        "state": "LOCKED",
        "attachment_count": len(items),
        "total_size_bytes": sum(item["size_bytes"] for item in items),
        "items": items,
    }


def _accounting_evidence_review_manifest(
    document: Mapping[str, Any], *, gate_id: str
) -> dict[str, Any]:
    evidence = document.get("evidence")
    if not isinstance(evidence, list):
        raise ApprovalFacadeError(
            502,
            "ae.accounting_evidence_display_invalid",
            "EOS accounting evidence display is invalid.",
            True,
        )
    items = []
    for raw in evidence:
        item = _admit_accounting_evidence(raw)
        root = f"/api/v1/approval-gates/{gate_id}/attachments/{item['evidence_id']}/content"
        items.append(
            {
                "attachment_id": item["evidence_id"],
                "display_name": item["display_name"],
                "media_type": item["media_type"],
                "size_bytes": item["size_bytes"],
                "content_route": f"{root}?download=false",
                "download_route": f"{root}?download=true",
            }
        )
    return {
        "schema_version": "ae_voucher_attachment_review_manifest.v1",
        "attachment_batch_id": (
            f"spend-execution:{document.get('candidate_id', 'unknown')}"
        ),
        "attachment_manifest_hash": semantic_sha256_hash_ref(
            {
                "schema_version": "ae_accounting_evidence_manifest.v1",
                "candidate_id": document.get("candidate_id"),
                "items": [
                    {
                        "evidence_id": item["attachment_id"],
                        "size_bytes": item["size_bytes"],
                    }
                    for item in items
                ],
            }
        ),
        "state": "LOCKED",
        "attachment_count": len(items),
        "total_size_bytes": sum(item["size_bytes"] for item in items),
        "items": items,
    }


def _review_attachment(
    display: Mapping[str, Any] | None, attachment_id: str
) -> dict[str, Any]:
    if display is None:
        raise ApprovalFacadeError(
            404,
            "ae.approval_attachment_not_found",
            "Approval attachment was not found.",
        )
    try:
        admitted_id = str(UUID(attachment_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ApprovalFacadeError(
            404,
            "ae.approval_attachment_not_found",
            "Approval attachment was not found.",
        ) from exc
    for raw in display["attachments"]:
        item = _admit_review_attachment(raw)
        if item["attachment_id"] == admitted_id:
            return item
    raise ApprovalFacadeError(
        404,
        "ae.approval_attachment_not_found",
        "Approval attachment was not found.",
    )


def _review_project_application_attachment(
    display: Mapping[str, Any], attachment_id: str
) -> dict[str, Any]:
    for raw in display["attachments"]:
        item = _admit_project_application_attachment(raw)
        if item["attachment_id"] == attachment_id:
            return item
    raise ApprovalFacadeError(
        404,
        "ae.approval_attachment_not_found",
        "Approval attachment was not found.",
    )


def _review_accounting_evidence(
    document: Mapping[str, Any] | None, evidence_id: str
) -> dict[str, Any]:
    if document is None or not isinstance(document.get("evidence"), list):
        raise ApprovalFacadeError(
            404,
            "ae.approval_attachment_not_found",
            "Approval attachment was not found.",
        )
    for raw in document["evidence"]:
        item = _admit_accounting_evidence(raw)
        if item["evidence_id"] == evidence_id:
            return item
    raise ApprovalFacadeError(
        404,
        "ae.approval_attachment_not_found",
        "Approval attachment was not found.",
    )


def _admit_accounting_evidence(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _accounting_evidence_invalid()
    try:
        evidence_id = str(UUID(str(value.get("evidence_id"))))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _accounting_evidence_invalid() from exc
    size = value.get("size_bytes")
    admitted = {
        "evidence_id": evidence_id,
        "object_ref": str(value.get("object_ref") or "").strip(),
        "display_name": str(value.get("display_name") or "").strip(),
        "media_type": str(value.get("media_type") or "").strip(),
        "size_bytes": size,
    }
    if (
        not admitted["object_ref"]
        or not admitted["display_name"]
        or not admitted["media_type"]
        or isinstance(size, bool)
        or not isinstance(size, int)
        or size < 0
    ):
        raise _accounting_evidence_invalid()
    return admitted


def _admit_project_application_attachment(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _project_application_display_invalid()
    try:
        attachment_id = str(UUID(str(value.get("attachment_id"))))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _project_application_display_invalid() from exc
    size = value.get("size_bytes")
    admitted = {
        "attachment_id": attachment_id,
        "object_ref": str(value.get("object_ref") or "").strip(),
        "display_name": str(value.get("display_name") or "").strip(),
        "media_type": str(value.get("media_type") or "").strip(),
        "size_bytes": size,
        "content_sha256": str(value.get("content_sha256") or "").strip(),
    }
    if (
        not admitted["object_ref"]
        or not admitted["display_name"]
        or not admitted["media_type"]
        or len(admitted["content_sha256"]) != 64
        or isinstance(size, bool)
        or not isinstance(size, int)
        or size < 1
    ):
        raise _project_application_display_invalid()
    return admitted


def _project_application_display_invalid() -> ApprovalFacadeError:
    return ApprovalFacadeError(
        502,
        "ae.project_application_review_display_invalid",
        "EOS Project application review display is invalid.",
        True,
    )


def _accounting_evidence_invalid() -> ApprovalFacadeError:
    return ApprovalFacadeError(
        502,
        "ae.accounting_evidence_display_invalid",
        "EOS accounting evidence display is invalid.",
        True,
    )


def _admit_review_attachment(value: Mapping[str, Any]) -> dict[str, Any]:
    try:
        attachment_id = str(UUID(str(value.get("attachment_id"))))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ApprovalFacadeError(
            502,
            "ae.document_signoff_display_invalid",
            "EOS document signoff attachment identity is invalid.",
            True,
        ) from exc
    display_name = value.get("display_name")
    media_type = value.get("media_type")
    object_ref = value.get("object_ref")
    size = value.get("size")
    if (
        not isinstance(display_name, str)
        or not display_name.strip()
        or not isinstance(media_type, str)
        or not media_type.strip()
        or not isinstance(object_ref, str)
        or not object_ref.strip()
        or isinstance(size, bool)
        or not isinstance(size, int)
        or size < 1
    ):
        raise ApprovalFacadeError(
            502,
            "ae.document_signoff_display_invalid",
            "EOS document signoff attachment display is invalid.",
            True,
        )
    return {
        **dict(value),
        "attachment_id": attachment_id,
        "display_name": display_name.strip(),
        "media_type": media_type.strip(),
        "object_ref": object_ref.strip(),
        "size": size,
    }


def _stream_and_close(source: Any) -> Iterator[bytes]:
    try:
        while chunk := source.read(256 * 1024):
            yield chunk
    finally:
        source.close()


def _decision_request(payload: object) -> dict[str, Any]:
    fields = {
        "schema_version",
        "decision",
        "decision_comment",
        "correlation_id",
        "causation_id",
    }
    if not isinstance(payload, Mapping) or set(payload) != fields:
        raise ApprovalFacadeError(
            422,
            "ae.approval_decision_request_invalid",
            "Approval decision request fields are invalid.",
        )
    if payload.get("schema_version") != "wc_approval_decision_request.v1":
        raise ApprovalFacadeError(
            422,
            "ae.approval_decision_request_invalid",
            "Approval decision request schema_version is invalid.",
        )
    if payload.get("decision") not in {"APPROVE", "REJECT"}:
        raise ApprovalFacadeError(
            422,
            "ae.approval_decision_request_invalid",
            "Approval decision action is invalid.",
        )
    comment = payload.get("decision_comment")
    if comment is not None and (
        not isinstance(comment, str) or not comment or len(comment) > 2000
    ):
        raise ApprovalFacadeError(
            422,
            "ae.approval_decision_request_invalid",
            "Approval decision comment is invalid.",
        )
    for field in ("correlation_id", "causation_id"):
        value = payload.get(field)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ApprovalFacadeError(
                422,
                "ae.approval_decision_request_invalid",
                f"Approval decision {field} is invalid.",
            )
    return dict(payload)


def _account_correction_request(payload: object) -> dict[str, Any]:
    fields = {
        "schema_version",
        "decision_comment",
        "account_replacements",
        "correlation_id",
        "causation_id",
    }
    if not isinstance(payload, Mapping) or set(payload) != fields:
        raise ApprovalFacadeError(
            422,
            "ae.accounting_account_correction_invalid",
            "Accounting account-correction request fields are invalid.",
        )
    if payload.get("schema_version") != "ae_accounting_account_correction.v1":
        raise ApprovalFacadeError(
            422,
            "ae.accounting_account_correction_invalid",
            "Accounting account-correction schema_version is invalid.",
        )
    comment = payload.get("decision_comment")
    if not isinstance(comment, str) or not comment.strip() or len(comment) > 2000:
        raise ApprovalFacadeError(
            422,
            "ae.accounting_account_correction_invalid",
            "A bounded accounting rejection reason is required.",
        )
    raw_replacements = payload.get("account_replacements")
    if not isinstance(raw_replacements, list) or not 1 <= len(raw_replacements) <= 1000:
        raise ApprovalFacadeError(
            422,
            "ae.accounting_account_correction_invalid",
            "At least one account replacement is required.",
        )
    replacements = []
    seen: set[int] = set()
    for raw in raw_replacements:
        if not isinstance(raw, Mapping) or set(raw) != {"line_no", "account_code"}:
            raise ApprovalFacadeError(
                422,
                "ae.accounting_account_correction_invalid",
                "Account replacement fields are invalid.",
            )
        line_no = raw.get("line_no")
        account_code = raw.get("account_code")
        if (
            isinstance(line_no, bool)
            or not isinstance(line_no, int)
            or line_no < 1
            or line_no in seen
            or not isinstance(account_code, str)
            or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", account_code.strip())
            is None
        ):
            raise ApprovalFacadeError(
                422,
                "ae.accounting_account_correction_invalid",
                "Account replacement values are invalid.",
            )
        seen.add(line_no)
        replacements.append({"line_no": line_no, "account_code": account_code.strip()})
    for field in ("correlation_id", "causation_id"):
        value = payload.get(field)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ApprovalFacadeError(
                422,
                "ae.accounting_account_correction_invalid",
                f"Accounting account-correction {field} is invalid.",
            )
    return {
        "decision_comment": comment.strip(),
        "account_replacements": replacements,
        "correlation_id": payload.get("correlation_id"),
        "causation_id": payload.get("causation_id"),
    }


def _matching_accounting_return_event(
    review: Mapping[str, Any],
    *,
    candidate_id: str,
    candidate_revision: int,
    candidate_hash: str,
    actor_subject_id: str,
    reason: str,
) -> Mapping[str, Any]:
    events = review.get("events")
    if not isinstance(events, list):
        raise ApprovalFacadeError(
            502,
            "ae.accounting_return_event_invalid",
            "EOS Candidate review response is invalid.",
            True,
        )
    matching = [
        event
        for event in events
        if isinstance(event, Mapping)
        and event.get("candidate_id") == candidate_id
        and event.get("candidate_revision") == candidate_revision
        and event.get("candidate_hash") == candidate_hash
        and event.get("transition_kind") == "RETURN"
        and event.get("to_state") == "RETURNED_FOR_CORRECTION"
        and event.get("actor_subject_id") == actor_subject_id
        and event.get("reason") == reason
    ]
    if len(matching) != 1:
        raise ApprovalFacadeError(
            409,
            "ae.accounting_return_event_unavailable",
            "The exact accounting rejection receipt is unavailable.",
            True,
        )
    event = matching[0]
    try:
        UUID(str(event.get("event_id")))
        resulting_version = int(event.get("resulting_version"))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ApprovalFacadeError(
            502,
            "ae.accounting_return_event_invalid",
            "EOS accounting rejection receipt is invalid.",
            True,
        ) from exc
    if resulting_version < 1:
        raise ApprovalFacadeError(
            502,
            "ae.accounting_return_event_invalid",
            "EOS accounting rejection receipt version is invalid.",
            True,
        )
    return event


def _account_correction_command(
    *,
    tenant_id: str,
    subject_id: str,
    approval_work_item_id: str,
    document: Mapping[str, Any],
    return_event: Mapping[str, Any],
    replacements: list[dict[str, Any]],
    trace_id: str,
) -> dict[str, Any]:
    operation_id = str(
        uuid5(
            NAMESPACE_URL,
            "https://nex-platform.local/ae/accounting-account-correction/"
            f"{tenant_id}/{approval_work_item_id}",
        )
    )
    command = {
        "schema_version": "eos_accounting_account_correction.v1",
        "tenant_id": tenant_id,
        "business_operation_id": operation_id,
        "idempotency_key": f"ae-account-correction:{approval_work_item_id}",
        "payload_hash": "sha256:" + "0" * 64,
        "actor_subject_id": subject_id,
        "candidate_ref": {
            "type": "eos.voucher_candidate",
            "id": str(document["candidate_id"]),
            "expected_version": int(return_event["resulting_version"]),
            "expected_revision_no": int(document["candidate_revision"]),
            "expected_hash": str(document["candidate_hash"]),
        },
        "return_event_ref": {
            "type": "eos.candidate_review_event",
            "id": str(return_event["event_id"]),
        },
        "account_replacements": replacements,
        "trace": {
            "trace_id": trace_id,
            "correlation_id": approval_work_item_id,
            "causation_id": approval_work_item_id,
        },
    }
    command["payload_hash"] = nsl_write_payload_hash_ref(
        {
            key: value
            for key, value in command.items()
            if key
            not in {"business_operation_id", "idempotency_key", "payload_hash", "trace"}
        }
    )
    return command


def _approval_problem(request: Request, exc: ApprovalFacadeError) -> JSONResponse:
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="AE approval request failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri="https://nex-platform.local/problems/ae-approval-request-failed",
    )


def _safe_response_json(response: httpx.Response) -> Mapping[str, Any] | None:
    try:
        body = response.json()
    except ValueError:
        return None
    return body if isinstance(body, Mapping) else None


def _accounting_reference(detail: Mapping[str, Any]) -> dict[str, Any] | None:
    gate = detail.get("gate")
    if not isinstance(gate, Mapping):
        return None
    target = gate.get("approval_target_ref")
    if (
        gate.get("approval_domain") == "BUSINESS_FORMAL"
        and gate.get("approval_provider_type") == "EOS"
        and isinstance(target, str)
        and target.startswith("eos.scoped-approval-case:")
    ):
        case_id = target.removeprefix("eos.scoped-approval-case:")
        try:
            case_id = str(UUID(case_id))
        except ValueError:
            return {"kind": "INVALID"}
        return {
            "kind": "CASE",
            "case_id": case_id,
        }
    if gate.get("approval_domain") != "NSL_WRITE":
        return None
    try:
        summary = json.loads(str(gate.get("summary") or ""))
    except (TypeError, ValueError):
        return None
    if not isinstance(summary, Mapping):
        return None
    reference = summary.get("accounting_document_ref")
    if (
        not isinstance(reference, Mapping)
        or set(reference)
        != {
            "schema_version",
            "candidate_id",
            "candidate_revision",
            "candidate_hash",
        }
        or reference.get("schema_version") != "ae_accounting_candidate_ref.v1"
    ):
        return None
    try:
        candidate_id = str(UUID(str(reference.get("candidate_id"))))
        candidate_hash = validate_hash_ref(reference.get("candidate_hash"))
    except (ValueError, TypeError, AttributeError):
        return {"kind": "INVALID"}
    candidate_revision = reference.get("candidate_revision")
    if (
        isinstance(candidate_revision, bool)
        or not isinstance(candidate_revision, int)
        or candidate_revision < 1
    ):
        return {"kind": "INVALID"}
    return {
        "kind": "CANDIDATE",
        "candidate_id": candidate_id,
        "candidate_revision": candidate_revision,
        "candidate_hash": candidate_hash,
    }


def _require_safe_accounting_document(value: Mapping[str, Any]) -> None:
    required = {
        "schema_version",
        "tenant_id",
        "candidate_id",
        "candidate_revision",
        "candidate_hash",
        "company_id",
        "project_code",
        "approved_document_ref",
        "recognition_date",
        "currency",
        "requester_subject_id",
        "approval_case_id",
        "approval_state",
        "lines",
        "totals",
    }
    if frozenset(value) not in {
        frozenset(required),
        frozenset(required | {"evidence"}),
    } or value.get("schema_version") != ("eos_accounting_document_projection.v1"):
        raise ApprovalFacadeError(
            502,
            "ae.eos_accounting_display_unsafe",
            "EOS accounting display response contains unsupported fields.",
            True,
        )
    evidence = value.get("evidence", [])
    if not isinstance(evidence, list):
        raise ApprovalFacadeError(
            502,
            "ae.eos_accounting_display_unsafe",
            "EOS accounting evidence response is invalid.",
            True,
        )
    for item in evidence:
        _admit_accounting_evidence(item)


_HUMAN_GATE_FIELDS = {
    "schema_version",
    "gate_id",
    "approval_domain",
    "state",
    "title",
    "summary",
    "action_ref",
    "approval_provider_type",
    "approval_target_ref",
    "business_operation_id",
    "expires_at",
}
_HUMAN_GATE_OPTIONAL_FIELDS = {"created_at", "assignment", "participation_type"}
_APPROVAL_ASSIGNMENT_FIELDS = {
    "routing_mode",
    "required_role",
    "claim_state",
    "claimed_by",
    "claimed_at",
}
_BUSINESS_FORMAL_FIELDS = {
    "schema_version",
    "current_stage",
    "stage_count",
    "requested_role",
    "eos_target_ref",
    "org_unit_id",
    "project_id",
    "terminal_state",
}


def _require_safe_approval_inbox(body: Mapping[str, Any]) -> None:
    _require_exact_fields(
        body,
        {
            "schema_version",
            "tenant_id",
            "subject_ref",
            "gates",
            "returned_count",
            "limit",
            "scan_truncated",
        },
    )
    subject = body.get("subject_ref")
    gates = body.get("gates")
    if not isinstance(subject, Mapping) or set(subject) != {"type", "id"}:
        _raise_unsafe_wc_response()
    if not isinstance(gates, list):
        _raise_unsafe_wc_response()
    for gate in gates:
        _require_safe_human_gate(gate)


def _require_safe_approval_detail(body: Mapping[str, Any]) -> None:
    _require_exact_fields(
        body,
        {"schema_version", "gate", "created_at", "version", "decision_options"},
    )
    _require_safe_human_gate(body.get("gate"))
    gate = body.get("gate")
    expected_options = (
        []
        if isinstance(gate, Mapping) and gate.get("participation_type") == "REFERENCE"
        else ["APPROVE", "REJECT"]
    )
    if body.get("decision_options") != expected_options:
        _raise_unsafe_wc_response()


def _require_safe_approval_decision(body: Mapping[str, Any]) -> None:
    required = {
        "schema_version",
        "tenant_id",
        "decision_id",
        "approval_work_item_id",
        "decision",
        "decided_by",
        "decision_version",
        "authorized_by_oa",
        "oa_decision_ref",
        "authorization_revision_hash",
        "authorization_checked_at",
        "decided_at",
    }
    fields = set(body)
    if not required.issubset(fields) or not fields.issubset(
        required | {"decision_comment"}
    ):
        _raise_unsafe_wc_response()


def _require_safe_human_gate(value: object) -> None:
    if not isinstance(value, Mapping):
        _raise_unsafe_wc_response()
    is_business_formal = value.get("approval_domain") == "BUSINESS_FORMAL"
    expected_fields = (
        _HUMAN_GATE_FIELDS | {"formal_approval"}
        if is_business_formal
        else _HUMAN_GATE_FIELDS
    )
    observed_fields = set(value)
    if not expected_fields.issubset(observed_fields) or not observed_fields.issubset(
        expected_fields | _HUMAN_GATE_OPTIONAL_FIELDS
    ):
        _raise_unsafe_wc_response()
    assignment = value.get("assignment")
    if assignment is not None:
        _require_safe_approval_assignment(assignment)
    participation_type = value.get("participation_type") or "DECISION"
    routing_mode = assignment.get("routing_mode") if isinstance(assignment, Mapping) else "LEGACY_TARGETS"
    if participation_type not in {"DECISION", "REFERENCE"} or (
        (routing_mode == "REFERENCE") != (participation_type == "REFERENCE")
    ):
        _raise_unsafe_wc_response()
    if not is_business_formal:
        return
    formal = value.get("formal_approval")
    _require_exact_fields(formal, _BUSINESS_FORMAL_FIELDS)
    if (
        value.get("approval_provider_type") != "EOS"
        or not value.get("business_operation_id")
        or formal.get("schema_version") != "business_formal_gate_view.p8.v1"
        or formal.get("eos_target_ref") != value.get("approval_target_ref")
    ):
        _raise_unsafe_wc_response()
    current_stage = formal.get("current_stage")
    stage_count = formal.get("stage_count")
    if current_stage is None or stage_count is None:
        if current_stage is not None or stage_count is not None:
            _raise_unsafe_wc_response()
    elif (
        isinstance(current_stage, bool)
        or isinstance(stage_count, bool)
        or not isinstance(current_stage, int)
        or not isinstance(stage_count, int)
        or not 1 <= current_stage <= stage_count <= 9
    ):
        _raise_unsafe_wc_response()
    expected_terminal = None if value.get("state") == "PENDING" else value.get("state")
    if formal.get("terminal_state") != expected_terminal:
        _raise_unsafe_wc_response()


def _require_safe_approval_assignment(value: object) -> None:
    _require_exact_fields(value, _APPROVAL_ASSIGNMENT_FIELDS)
    routing_mode = value.get("routing_mode")
    required_role = value.get("required_role")
    claim_state = value.get("claim_state")
    claimed_by = value.get("claimed_by")
    claimed_at = value.get("claimed_at")
    if routing_mode not in {
        "LEGACY_TARGETS",
        "DIRECT_PRINCIPAL",
        "AUTHORITY_ROLE_POOL",
        "REFERENCE",
    }:
        _raise_unsafe_wc_response()
    if required_role is not None and (
        not isinstance(required_role, str) or not required_role.strip()
    ):
        _raise_unsafe_wc_response()
    if routing_mode in {"DIRECT_PRINCIPAL", "AUTHORITY_ROLE_POOL"} and not isinstance(
        required_role, str
    ):
        _raise_unsafe_wc_response()
    if claim_state == "UNCLAIMED":
        if claimed_by is not None or claimed_at is not None:
            _raise_unsafe_wc_response()
        return
    if claim_state != "CLAIMED" or routing_mode != "AUTHORITY_ROLE_POOL":
        _raise_unsafe_wc_response()
    if (
        not isinstance(claimed_by, str)
        or not claimed_by.strip()
        or not isinstance(claimed_at, str)
        or not claimed_at.strip()
    ):
        _raise_unsafe_wc_response()


def _require_exact_fields(value: object, fields: set[str]) -> None:
    if not isinstance(value, Mapping) or set(value) != fields:
        _raise_unsafe_wc_response()


def _raise_unsafe_wc_response() -> None:
    raise ApprovalFacadeError(
        502,
        "ae.wc_approval_response_unsafe",
        "WC approval response contains unsupported fields.",
        True,
    )
