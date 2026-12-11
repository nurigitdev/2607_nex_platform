from __future__ import annotations

import os
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

import httpx
from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from nex_runtime import DEFAULT_USER_SCOPE, problem_response, request_id_from_headers, trace_id_from_headers

from nex_ae_api.oa_session_client import OaUserSessionClient
from nex_ae_api.route_auth import authorize_ae_facade_route_request
from nex_ae_api.service_auth import AeOutboundServiceTokenError, resolve_ae_outbound_service_token

PROJECT_BUDGET_OVERVIEW_SCHEMA = "ae_project_budget_overview.v1"
DEFAULT_EOS_PROJECT_BUDGET_BASE_URL = "http://127.0.0.1:8005"
_AMENDMENT_KINDS = frozenset({"INITIAL", "INCREASE", "DECREASE", "TRANSFER", "POLICY_CHANGE"})
_POSTING_POLICIES = frozenset({"CHILD_ONLY", "MOTHER_AND_CHILD"})


class EosProjectBudgetClient(Protocol):
    def request(
        self,
        method: str,
        path: str,
        *,
        tenant_id: str,
        subject_id: str,
        request_id: str,
        trace_id: str,
        company_id: str | None = None,
        params: Mapping[str, Any] | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> tuple[Mapping[str, Any], int]: ...


@dataclass(frozen=True)
class ProjectBudgetFacadeError(RuntimeError):
    status_code: int
    error_code: str
    detail: str
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class HttpEosProjectBudgetClient:
    base_url: str = DEFAULT_EOS_PROJECT_BUDGET_BASE_URL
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
        company_id: str | None = None,
        params: Mapping[str, Any] | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> tuple[Mapping[str, Any], int]:
        try:
            token = resolve_ae_outbound_service_token(self.service_token, audience="nex-eos")
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "X-NeX-Tenant-Id": tenant_id,
                "X-NeX-Subject-Id": subject_id,
                "X-Request-ID": request_id,
                "traceparent": f"00-{trace_id}-00f067aa0ba902b7-01",
                "X-Service-ID": "nex-ae-api",
            }
            if company_id is not None:
                headers["X-NeX-Company-Id"] = company_id
            response = httpx.request(
                method,
                f"{self.base_url.rstrip('/')}{path}",
                headers=headers,
                params=dict(params) if params is not None else None,
                json=dict(payload) if payload is not None else None,
                timeout=self.timeout_seconds,
            )
        except (httpx.HTTPError, AeOutboundServiceTokenError) as exc:
            raise ProjectBudgetFacadeError(
                503,
                "ae.project_budget_unavailable",
                "Project Budget service is unavailable.",
                True,
            ) from exc
        try:
            body = response.json()
        except ValueError as exc:
            raise ProjectBudgetFacadeError(502, "ae.project_budget_invalid_response", "Project Budget service returned malformed JSON.") from exc
        if not isinstance(body, Mapping):
            raise ProjectBudgetFacadeError(502, "ae.project_budget_invalid_response", "Project Budget service returned an invalid response.")
        if response.status_code >= 400:
            raise ProjectBudgetFacadeError(
                response.status_code,
                str(body.get("error_code") or "ae.project_budget_request_failed"),
                str(body.get("detail") or "Project Budget request failed."),
                bool(body.get("retryable", response.status_code >= 500)),
            )
        return body, response.status_code


def build_default_eos_project_budget_client(environ: Mapping[str, str] | None = None) -> HttpEosProjectBudgetClient:
    env = os.environ if environ is None else environ
    return HttpEosProjectBudgetClient(
        base_url=env.get("NEX_EOS_BASE_URL", DEFAULT_EOS_PROJECT_BUDGET_BASE_URL),
        service_token=env.get("NEX_AE_TO_EOS_SERVICE_TOKEN"),
    )


def register_project_budget_facade_routes(
    app: FastAPI,
    *,
    eos_client: EosProjectBudgetClient | None = None,
    oa_session_client: OaUserSessionClient | None = None,
    session_mode: str | None = None,
) -> None:
    client = eos_client or build_default_eos_project_budget_client()

    @app.get("/api/v1/project-budgets/overview", response_model=None)
    def get_project_budget_overview(
        request: Request,
        fiscal_year: int = Query(ge=2000, le=9999),
        company_id: str | None = Query(default=None),
        authorization: str | None = Header(default=None),
    ):
        return _with_browser(
            request,
            authorization,
            oa_session_client,
            session_mode,
            lambda tenant, subject, request_id, trace_id: _overview(
                client,
                tenant_id=tenant,
                subject_id=subject,
                request_id=request_id,
                trace_id=trace_id,
                fiscal_year=fiscal_year,
                requested_company_id=company_id,
            ),
        )

    @app.post("/api/v1/project-budgets/requests", response_model=None)
    def create_project_budget_request(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _with_browser(
            request,
            authorization,
            oa_session_client,
            session_mode,
            lambda tenant, subject, request_id, trace_id: _create_request(
                client, payload, tenant, subject, request_id, trace_id
            ),
        )

    @app.post("/api/v1/project-budgets/requests/{budget_request_id}/revisions", response_model=None)
    def revise_project_budget_request(
        budget_request_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _with_browser(
            request,
            authorization,
            oa_session_client,
            session_mode,
            lambda tenant, subject, request_id, trace_id: _revise_request(
                client, budget_request_id, payload, tenant, subject, request_id, trace_id
            ),
        )

    @app.post("/api/v1/project-budgets/requests/{budget_request_id}:submit", response_model=None)
    def submit_project_budget_request(
        budget_request_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _with_browser(
            request,
            authorization,
            oa_session_client,
            session_mode,
            lambda tenant, subject, request_id, trace_id: _submit_request(
                client, budget_request_id, payload, tenant, subject, request_id, trace_id
            ),
        )

    @app.post("/api/v1/project-budgets/requests/{budget_request_id}:request-approval", response_model=None)
    def start_project_budget_approval(
        budget_request_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        return _with_browser(
            request,
            authorization,
            oa_session_client,
            session_mode,
            lambda tenant, subject, request_id, trace_id: _approval_request(
                client, budget_request_id, payload, tenant, subject, request_id, trace_id
            ),
        )


def _with_browser(request, authorization, oa_session_client, session_mode, operation):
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
        return _problem(request, ProjectBudgetFacadeError(403, "ae.project_budget_browser_session_required", "Project Budget interaction requires an authenticated user."))
    try:
        body, status = operation(
            auth.browser_context.tenant_id,
            auth.browser_context.user_id,
            request_id_from_headers(request),
            trace_id_from_headers(request),
        )
    except ProjectBudgetFacadeError as exc:
        return _problem(request, exc)
    return JSONResponse(body, status_code=status)


def _overview(client, *, tenant_id, subject_id, request_id, trace_id, fiscal_year, requested_company_id):
    companies = _companies(client, tenant_id, subject_id, request_id, trace_id)
    company = _select_company(companies, requested_company_id)
    kwargs = _request_kwargs(tenant_id, subject_id, request_id, trace_id, company["company_id"])
    try:
        book, _ = client.request("GET", "/internal/v2/finance/budget-books/current", params={"fiscal_year": fiscal_year}, **kwargs)
    except ProjectBudgetFacadeError as exc:
        if exc.status_code != 404:
            raise
        book = None
    execution, _ = client.request("GET", "/internal/v2/finance/budget-execution", **kwargs)
    requests, _ = client.request(
        "GET",
        "/internal/v2/finance/budget-requests",
        params={"requester_subject_id": subject_id},
        **kwargs,
    )
    lines = execution.get("lines") if isinstance(execution, Mapping) else None
    views = execution.get("views") if isinstance(execution, Mapping) else None
    items = requests.get("items") if isinstance(requests, Mapping) else None
    if not isinstance(lines, Sequence) or isinstance(lines, (str, bytes)) or not isinstance(views, Mapping):
        raise ProjectBudgetFacadeError(502, "ae.project_budget_invalid_response", "Budget execution projection is malformed.")
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
        raise ProjectBudgetFacadeError(502, "ae.project_budget_invalid_response", "Budget request projection is malformed.")
    return ({
        "schema_version": PROJECT_BUDGET_OVERVIEW_SCHEMA,
        "fiscal_year": fiscal_year,
        "companies": companies,
        "selected_company": company,
        "budget_book": book,
        "execution": {"lines": list(lines), "views": dict(views)},
        "owner_requests": list(items),
    }, 200)


def _create_request(client, payload, tenant, subject, request_id, trace_id):
    company = _select_company(_companies(client, tenant, subject, request_id, trace_id), payload.get("company_id"))
    effective = _iso_date(payload.get("effective_date"))
    book, _ = client.request(
        "GET", "/internal/v2/finance/budget-books/current",
        params={"fiscal_year": effective.year},
        **_request_kwargs(tenant, subject, request_id, trace_id, company["company_id"]),
    )
    admitted = _revision_payload(payload, subject_id=subject, book=book)
    admitted["request_id"] = str(uuid.uuid4())
    admitted["revision_id"] = str(uuid.uuid4())
    return client.request(
        "POST", "/internal/v2/finance/budget-requests", payload=admitted,
        **_request_kwargs(tenant, subject, request_id, trace_id, company["company_id"]),
    )


def _revise_request(client, budget_request_id, payload, tenant, subject, request_id, trace_id):
    current, _ = _get_request(client, budget_request_id, tenant, subject, request_id, trace_id)
    company_id = str(current.get("company_id") or "")
    effective = _iso_date(payload.get("effective_date"))
    book, _ = client.request(
        "GET", "/internal/v2/finance/budget-books/current", params={"fiscal_year": effective.year},
        **_request_kwargs(tenant, subject, request_id, trace_id, company_id),
    )
    admitted = _revision_payload(payload, subject_id=subject, book=book)
    admitted.update({
        "request_id": budget_request_id,
        "revision_id": str(uuid.uuid4()),
        "expected_version": _positive_int(payload.get("expected_version"), "expected_version"),
        "expected_revision": _positive_int(payload.get("expected_revision"), "expected_revision"),
        "actor_subject_id": subject,
    })
    return client.request(
        "POST", f"/internal/v2/finance/budget-requests/{budget_request_id}/revisions",
        payload=admitted, **_request_kwargs(tenant, subject, request_id, trace_id, company_id),
    )


def _submit_request(client, budget_request_id, payload, tenant, subject, request_id, trace_id):
    current, _ = _get_request(client, budget_request_id, tenant, subject, request_id, trace_id)
    revision = current.get("current_revision")
    if not isinstance(revision, Mapping):
        raise ProjectBudgetFacadeError(502, "ae.project_budget_invalid_response", "Current Budget revision is missing.")
    expected_version = _positive_int(payload.get("expected_version"), "expected_version")
    if expected_version != current.get("version"):
        raise ProjectBudgetFacadeError(409, "ae.project_budget_stale", "Budget request version is stale.")
    return client.request(
        "POST", f"/internal/v2/finance/budget-requests/{budget_request_id}/submit",
        payload={
            "requester_subject_id": subject,
            "expected_version": expected_version,
            "expected_revision": revision.get("revision_no"),
            "revision_hash": revision.get("revision_hash"),
        }, **_request_kwargs(tenant, subject, request_id, trace_id),
    )


def _approval_request(client, budget_request_id, payload, tenant, subject, request_id, trace_id):
    return client.request(
        "POST", f"/internal/v2/finance/budget-requests/{budget_request_id}/approval",
        payload={
            "approval_policy_id": _required_text(payload.get("approval_policy_id"), "approval_policy_id"),
            "org_unit_id": _required_text(payload.get("org_unit_id"), "org_unit_id"),
            "requester_subject_id": subject,
        }, **_request_kwargs(tenant, subject, request_id, trace_id),
    )


def _get_request(client, budget_request_id, tenant, subject, request_id, trace_id):
    return client.request(
        "GET", f"/internal/v2/finance/budget-requests/{_uuid(budget_request_id, 'budget_request_id')}",
        **_request_kwargs(tenant, subject, request_id, trace_id),
    )


def _revision_payload(payload: Mapping[str, Any], *, subject_id: str, book: Mapping[str, Any]) -> dict[str, Any]:
    kind = _choice(payload.get("amendment_kind"), _AMENDMENT_KINDS, "amendment_kind")
    lines = payload.get("lines", [])
    if not isinstance(lines, list):
        raise ProjectBudgetFacadeError(422, "ae.project_budget_invalid", "lines must be an array.")
    requested_policy = payload.get("requested_posting_policy")
    if kind == "POLICY_CHANGE":
        requested_policy = _choice(requested_policy, _POSTING_POLICIES, "requested_posting_policy")
    elif requested_policy is not None:
        raise ProjectBudgetFacadeError(422, "ae.project_budget_invalid", "Only POLICY_CHANGE accepts requested_posting_policy.")
    return {
        "budget_book_id": _uuid(book.get("budget_book_id"), "budget_book_id"),
        "amendment_kind": kind,
        "requester_subject_id": subject_id,
        "expected_book_version": _positive_int(book.get("book_version"), "book_version"),
        "requested_posting_policy": requested_policy,
        "effective_date": _iso_date(payload.get("effective_date")).isoformat(),
        "rationale": _required_text(payload.get("rationale"), "rationale"),
        "lines": lines,
        "attachment_manifest": payload.get("attachment_manifest", []),
    }


def _companies(client, tenant, subject, request_id, trace_id):
    body, _ = client.request(
        "GET", "/internal/v2/project-application-references/legal-entities",
        **_request_kwargs(tenant, subject, request_id, trace_id),
    )
    items = body.get("items")
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)) or not items:
        raise ProjectBudgetFacadeError(409, "ae.project_budget_company_unavailable", "No authorized Company is available.")
    result = []
    for item in items:
        if not isinstance(item, Mapping):
            raise ProjectBudgetFacadeError(502, "ae.project_budget_invalid_response", "Company projection is malformed.")
        result.append({
            "company_id": _uuid(item.get("company_id"), "company_id"),
            "company_code": _required_text(item.get("company_code"), "company_code"),
            "name": _required_text(item.get("name"), "name"),
            "functional_currency": _required_text(item.get("functional_currency"), "functional_currency"),
        })
    return result


def _select_company(companies, requested):
    if requested is None:
        if len(companies) != 1:
            raise ProjectBudgetFacadeError(422, "ae.project_budget_company_required", "Select one authorized Company.")
        return companies[0]
    selected = _uuid(requested, "company_id")
    for company in companies:
        if company["company_id"] == selected:
            return company
    raise ProjectBudgetFacadeError(403, "ae.project_budget_company_forbidden", "Selected Company is outside the authorized Tenant scope.")


def _request_kwargs(tenant, subject, request_id, trace_id, company_id=None):
    return {"tenant_id": tenant, "subject_id": subject, "request_id": request_id, "trace_id": trace_id, "company_id": company_id}


def _choice(value, allowed, field):
    text = _required_text(value, field).upper()
    if text not in allowed:
        raise ProjectBudgetFacadeError(422, "ae.project_budget_invalid", f"{field} is not supported.")
    return text


def _required_text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ProjectBudgetFacadeError(422, "ae.project_budget_invalid", f"{field} is required.")
    return value.strip()


def _uuid(value, field):
    text = _required_text(value, field)
    try:
        return str(uuid.UUID(text))
    except ValueError as exc:
        raise ProjectBudgetFacadeError(422, "ae.project_budget_invalid", f"{field} must be a UUID.") from exc


def _positive_int(value, field):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ProjectBudgetFacadeError(422, "ae.project_budget_invalid", f"{field} must be a positive integer.")
    return value


def _iso_date(value):
    try:
        return date.fromisoformat(_required_text(value, "effective_date"))
    except ValueError as exc:
        raise ProjectBudgetFacadeError(422, "ae.project_budget_invalid", "effective_date must use YYYY-MM-DD.") from exc


def _problem(request: Request, exc: ProjectBudgetFacadeError):
    return problem_response(
        request,
        status_code=exc.status_code,
        error_code=exc.error_code,
        title="AE Project Budget request failed",
        detail=exc.detail,
        retryable=exc.retryable,
        type_uri="https://nex-platform.local/problems/ae-project-budget-request-failed",
    )


__all__ = [
    "HttpEosProjectBudgetClient",
    "PROJECT_BUDGET_OVERVIEW_SCHEMA",
    "ProjectBudgetFacadeError",
    "build_default_eos_project_budget_client",
    "register_project_budget_facade_routes",
]
