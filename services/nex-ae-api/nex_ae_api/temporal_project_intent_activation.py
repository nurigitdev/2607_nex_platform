from __future__ import annotations

import re
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Protocol

import httpx
from nex_runtime.semantic_hashes import canonical_json, semantic_sha256_hash_ref

from nex_ae_api.agent_context import TrustedContextResolution
from nex_ae_api.service_auth import resolve_ae_outbound_service_token
from nex_ae_api.typed_operation_binding import (
    TYPED_OPERATION_BINDING_FIELD,
    build_typed_operation_binding,
)
from nex_ae_api.work_intent import validate_work_intent

PROJECT_LIST_OPERATION = "PROJECT.PROJECT.LIST"
PROJECT_GET_OPERATION = "PROJECT.PROJECT.GET"
PROJECT_PNL_LIST_OPERATION = "FINANCE.PROJECT_PNL.LIST"
PROJECT_PNL_GET_OPERATION = "FINANCE.PROJECT_PNL.GET"
BUSINESS_PROPOSAL_LIST_OPERATION = "BUSINESS.PROPOSAL.LIST"
BUSINESS_PROPOSAL_GET_OPERATION = "BUSINESS.PROPOSAL.GET"
FINANCE_VOUCHER_LIST_OPERATION = "FINANCE.VOUCHER.LIST"
FINANCE_VOUCHER_GET_OPERATION = "FINANCE.VOUCHER.GET"
TEMPORAL_INTENT_PROFILE_VERSION = "mybee-organization-resource-read-intent.v3"
TEMPORAL_OPERATIONS = frozenset(
    {
        PROJECT_LIST_OPERATION,
        PROJECT_GET_OPERATION,
        PROJECT_PNL_LIST_OPERATION,
        PROJECT_PNL_GET_OPERATION,
        BUSINESS_PROPOSAL_LIST_OPERATION,
        BUSINESS_PROPOSAL_GET_OPERATION,
        FINANCE_VOUCHER_LIST_OPERATION,
        FINANCE_VOUCHER_GET_OPERATION,
    }
)
TEMPORAL_OPTIONAL_NONE = "__NONE__"

_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_PARAMETERS = frozenset(
    {
        "project_code",
        "project_name",
        "temporal_mode",
        "as_of",
        "range_start",
        "range_end",
        "fiscal_year",
        "fiscal_month",
        "status_filter",
        "limit",
        "cursor",
        "projection_version",
        "scope_mode",
        "organization_hint",
        "member_hint",
        "roster_time_mode",
        "roster_as_of",
        "roster_period_start",
        "roster_period_end",
        "include_descendants",
        "resource_states",
        "proposal_no",
        "voucher_no",
    }
)
_AUTHORITY_PARAMETERS = frozenset(
    {
        "tenant_id",
        "company_id",
        "requester_subject_id",
        "subject_id",
        "project_id",
        "decision_ref",
        "authority_ref",
        "organization_id",
        "organization_scope_receipt",
        "roster_digest",
    }
)
_MODES = frozenset({"CURRENT", "AS_OF", "DATE_RANGE", "FISCAL_YEAR", "FISCAL_MONTH"})
_STATUS_ALIASES = {
    "ACTIVE": "ACTIVE",
    "활성": "ACTIVE",
    "HOLD": "INACTIVE",
    "INACTIVE": "INACTIVE",
    "비활성": "INACTIVE",
    "CLOSING": "CLOSING",
    "종료중": "CLOSING",
    "CLOSED": "CLOSED",
    "종료됨": "CLOSED",
}


@dataclass(frozen=True)
class TemporalProjectIntentActivationError(ValueError):
    error_code: str
    detail: str
    retryable: bool = False
    user_safe: bool = False

    def __str__(self) -> str:
        return self.detail


class TemporalProjectAuthoritySource(Protocol):
    def resolve_subject_company(
        self, *, tenant_id: str, subject_id: str
    ) -> Mapping[str, Any]: ...

    def resolve_project_reference(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        selector: Mapping[str, Any],
        project_code: str | None,
        project_name: str | None,
        organization_scope: Mapping[str, Any] | None = None,
    ) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class HttpTemporalProjectAuthoritySource:
    base_url: str
    service_token: str = field(repr=False)
    timeout_seconds: float = 15.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def resolve_subject_company(
        self, *, tenant_id: str, subject_id: str
    ) -> Mapping[str, Any]:
        return self._request(
            "GET",
            "/internal/v1/organization/subject-company-context",
            tenant_id=tenant_id,
            subject_id=subject_id,
        )["context"]

    def resolve_project_reference(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        selector: Mapping[str, Any],
        project_code: str | None,
        project_name: str | None,
        organization_scope: Mapping[str, Any] | None = None,
    ) -> Mapping[str, Any]:
        payload: dict[str, Any] = {"selector": dict(selector)}
        if organization_scope is not None:
            payload["organization_scope"] = dict(organization_scope)
        if project_code is not None:
            payload["project_code"] = project_code
        if project_name is not None:
            payload["name_query"] = project_name
        return self._request(
            "POST",
            "/internal/v2/projects:temporal-get",
            tenant_id=tenant_id,
            subject_id=subject_id,
            payload=payload,
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        tenant_id: str,
        subject_id: str,
        payload: Mapping[str, Any] | None = None,
    ) -> Mapping[str, Any]:
        token = resolve_ae_outbound_service_token(
            self.service_token, audience="nex-eos"
        )
        try:
            with httpx.Client(
                transport=self.transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
            ) as client:
                response = client.request(
                    method,
                    self.base_url.rstrip("/") + path,
                    json=None if payload is None else dict(payload),
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                        "Cache-Control": "no-store, max-age=0",
                        "X-NeX-Tenant-Id": tenant_id,
                        "X-NeX-Subject-Id": subject_id,
                        "X-Service-ID": "nex-ae-api",
                    },
                )
        except httpx.HTTPError as exc:
            raise TemporalProjectIntentActivationError(
                "TEMPORAL_PROJECT_AUTHORITY_UNAVAILABLE",
                "Project authority resolution is temporarily unavailable.",
                retryable=True,
            ) from exc
        try:
            body = response.json()
        except ValueError as exc:
            raise _invalid("EOS returned an invalid authority response.") from exc
        if response.status_code != 200 or not isinstance(body, Mapping):
            error_code = (
                str(body.get("error_code") or "") if isinstance(body, Mapping) else ""
            )
            if response.status_code in {404, 409, 422}:
                raise _clarification(
                    "Project name, status, or period is ambiguous. Please provide a canonical Project Code and a more specific period."
                )
            raise TemporalProjectIntentActivationError(
                error_code or "TEMPORAL_PROJECT_AUTHORITY_REJECTED",
                "Project authority resolution was denied.",
                retryable=response.status_code >= 500,
            )
        return dict(body)


@dataclass(frozen=True)
class TemporalProjectIntentActivationResult:
    work_intent: Mapping[str, Any] = field(repr=False)
    context_resolver: Any = field(repr=False)


@dataclass(frozen=True)
class TemporalProjectIntentProfile:
    capability_id: str
    profile_version: str = TEMPORAL_INTENT_PROFILE_VERSION

    @property
    def source_identity(self) -> str:
        return "nex-ae:temporal-project-domain-intent:" + semantic_sha256_hash_ref(
            {
                "capability_id": self.capability_id,
                "profile_version": self.profile_version,
                "authority_boundary": "EOS_STAGE_A_OWNER_HANDLER",
            }
        )


@dataclass(frozen=True)
class TemporalProjectIntentActivator:
    authority: TemporalProjectAuthoritySource = field(repr=False)
    capability_id: str

    def __post_init__(self) -> None:
        if self.capability_id not in TEMPORAL_OPERATIONS:
            raise ValueError("Temporal Project capability is unsupported.")

    @property
    def profile(self) -> TemporalProjectIntentProfile:
        return TemporalProjectIntentProfile(self.capability_id)

    def activate(
        self,
        *,
        candidate: Mapping[str, Any],
        work_intent: Mapping[str, Any],
        tenant_id: str,
        principal_id: str,
        resolved_at: str,
    ) -> TemporalProjectIntentActivationResult:
        if work_intent.get("intent_label") != self.capability_id:
            raise _invalid("Temporal Project capability does not match WorkIntent.")
        parameters = _candidate_parameters(candidate)
        resource_operation = self.capability_id in {
            BUSINESS_PROPOSAL_LIST_OPERATION,
            BUSINESS_PROPOSAL_GET_OPERATION,
            FINANCE_VOUCHER_LIST_OPERATION,
            FINANCE_VOUCHER_GET_OPERATION,
        }
        selector = (
            _resource_selector(parameters)
            if resource_operation
            else _selector(parameters)
        )
        organization_scope = _organization_scope(
            parameters,
            selector=selector,
            required=resource_operation,
        )
        project_authority = None
        project_code = _optional_project_code(parameters.get("project_code"))
        project_name = _optional_text(
            parameters.get("project_name"), "project_name", 160
        )
        if self.capability_id in {PROJECT_GET_OPERATION, PROJECT_PNL_GET_OPERATION}:
            if project_code is None and project_name is None:
                raise _clarification(
                    "Please provide the Project Code or one unambiguous Project name."
                )
            project_authority = dict(
                self.authority.resolve_project_reference(
                    tenant_id=tenant_id,
                    subject_id=principal_id,
                    selector=selector,
                    project_code=project_code,
                    project_name=project_name,
                    **(
                        {"organization_scope": organization_scope}
                        if organization_scope is not None
                        else {}
                    ),
                )
            )
            item = project_authority.get("item")
            if not isinstance(item, Mapping):
                raise _clarification("The requested Project could not be resolved.")
            resolved_code = _optional_project_code(item.get("project_code"))
            if resolved_code is None or (
                project_code is not None and resolved_code != project_code
            ):
                raise _invalid("EOS Project resolution does not match the candidate.")
            project_code = resolved_code

        company_context = None
        if self.capability_id in {
            PROJECT_PNL_LIST_OPERATION,
            PROJECT_PNL_GET_OPERATION,
        }:
            company_context = dict(
                self.authority.resolve_subject_company(
                    tenant_id=tenant_id, subject_id=principal_id
                )
            )
            _validate_company_context(
                company_context, tenant_id=tenant_id, subject_id=principal_id
            )

        selector_argument = (
            "resource_selector_json" if resource_operation else "temporal_selector_json"
        )
        arguments: dict[str, Any] = {
            "tenant_id": tenant_id,
            "requester_subject_id": principal_id,
            selector_argument: canonical_json(selector),
        }
        if organization_scope is not None:
            arguments["organization_scope_json"] = canonical_json(organization_scope)
        if self.capability_id in {
            PROJECT_LIST_OPERATION,
            PROJECT_PNL_LIST_OPERATION,
            BUSINESS_PROPOSAL_LIST_OPERATION,
            FINANCE_VOUCHER_LIST_OPERATION,
        }:
            arguments.update(
                {
                    "limit": _bounded_int("limit", parameters.get("limit", 50), 1, 100),
                    "cursor": _optional_text(parameters.get("cursor"), "cursor", 4096)
                    or TEMPORAL_OPTIONAL_NONE,
                }
            )
        if project_code is not None:
            arguments["project_code"] = project_code
        if self.capability_id == BUSINESS_PROPOSAL_GET_OPERATION:
            arguments["proposal_no"] = _required_reference(
                parameters.get("proposal_no"), "proposal_no"
            )
        if self.capability_id == FINANCE_VOUCHER_GET_OPERATION:
            arguments["voucher_no"] = _required_reference(
                parameters.get("voucher_no"), "voucher_no"
            )
        if company_context is not None:
            arguments["company_id"] = str(company_context["company_id"])
        if self.capability_id == PROJECT_PNL_GET_OPERATION:
            arguments["projection_version"] = (
                TEMPORAL_OPTIONAL_NONE
                if parameters.get("projection_version") in {None, ""}
                else _bounded_int(
                    "projection_version", parameters["projection_version"], 1, 2**31 - 1
                )
            )
        activated = _activate_work_intent(
            work_intent,
            capability_id=self.capability_id,
            arguments=arguments,
        )
        return TemporalProjectIntentActivationResult(
            work_intent=activated,
            context_resolver=TemporalProjectContextResolver(
                tenant_id=tenant_id,
                principal_id=principal_id,
                capability_id=self.capability_id,
                selector=selector,
                organization_scope=organization_scope,
                project_authority=project_authority,
                company_context=company_context,
                resolved_at=resolved_at,
            ),
        )


@dataclass(frozen=True)
class TemporalProjectContextResolver:
    tenant_id: str
    principal_id: str
    capability_id: str
    selector: Mapping[str, Any] = field(repr=False)
    organization_scope: Mapping[str, Any] | None = field(repr=False)
    project_authority: Mapping[str, Any] | None = field(repr=False)
    company_context: Mapping[str, Any] | None = field(repr=False)
    resolved_at: str

    def resolve(self, request: Any) -> TrustedContextResolution:
        agent_type = "IA" if request is None else str(request.agent_type)
        if request is not None and (
            request.tenant_id != self.tenant_id
            or request.principal_id != self.principal_id
            or agent_type not in {"IA", "CA", "PA", "EA"}
            or (agent_type == "IA" and request.source_type != "IA_PROMPT")
            or (agent_type != "IA" and request.source_type != "CLAIMED_WORKITEM")
        ):
            raise _invalid("Temporal Project context scope does not match execution.")
        manifest = [
            {
                "kind": "EOS_TEMPORAL_STAGE_A_CONTRACT",
                "source_ref": f"EOS:TEMPORAL:{self.capability_id}",
                "source_version": TEMPORAL_INTENT_PROFILE_VERSION,
                "content_hash": semantic_sha256_hash_ref(
                    {
                        "capability_id": self.capability_id,
                        "tenant_id": self.tenant_id,
                        "subject_id": self.principal_id,
                        "selector": dict(self.selector),
                        "organization_scope": (
                            dict(self.organization_scope)
                            if self.organization_scope is not None
                            else None
                        ),
                        "authority_boundary": "OWNER_HANDLER_FRESH_STAGE_A",
                    }
                ),
                "as_of": self.resolved_at,
            }
        ]
        resolved_entities = []
        authority_ref = None
        if self.project_authority is not None:
            item = self.project_authority["item"]
            project_code = str(item["project_code"])
            resolved_entities.append(
                {
                    "selector_id": "E1",
                    "resource_ref": {
                        "system": "nex-eos",
                        "resource_type": "PROJECT",
                        "resource_id": project_code,
                        "version": str(self.project_authority.get("result_hash")),
                    },
                    "source_ref": f"EOS:TEMPORAL_PROJECT:{project_code}",
                    "resolved_at": self.resolved_at,
                }
            )
            manifest.append(
                {
                    "kind": "EOS_TEMPORAL_PROJECT_STAGE_A_EVIDENCE",
                    "source_ref": f"EOS:TEMPORAL_PROJECT:{project_code}",
                    "source_version": "eos.temporal-project-get.v1",
                    "content_hash": str(self.project_authority["result_hash"]),
                    "as_of": self.resolved_at,
                }
            )
        if self.company_context is not None:
            authority_ref = str(self.company_context["authority_hash"])
            manifest.append(
                {
                    "kind": "EOS_SUBJECT_COMPANY_AUTHORITY",
                    "source_ref": f"EOS:COMPANY:{self.company_context['company_code']}",
                    "source_version": str(self.company_context["company_version"]),
                    "content_hash": authority_ref,
                    "as_of": self.resolved_at,
                }
            )
        if self.organization_scope is not None:
            manifest.append(
                {
                    "kind": "EOS_ORGANIZATION_SCOPE_SELECTOR",
                    "source_ref": f"EOS:ORGANIZATION_SCOPE:{self.capability_id}",
                    "source_version": "eos.organization-scope-selector.v1",
                    "content_hash": semantic_sha256_hash_ref(
                        dict(self.organization_scope)
                    ),
                    "as_of": self.resolved_at,
                }
            )
        return TrustedContextResolution(
            project_ref=None,
            authority_ref=authority_ref,
            resolved_entities=tuple(resolved_entities),
            retrieval_refs=(),
            evidence_refs=(),
            conflicts=(),
            degradations=(),
            context_manifest=tuple(manifest),
            budget_tokens=1024,
            estimated_used_tokens=160 + 64 * len(manifest),
        )


def build_http_temporal_project_intent_activators(
    environ: Mapping[str, str],
) -> dict[str, TemporalProjectIntentActivator]:
    base_url = str(environ.get("NEX_EOS_BASE_URL") or "").strip()
    service_token = str(environ.get("NEX_AE_TO_EOS_SERVICE_TOKEN") or "").strip()
    if not any((base_url, service_token)):
        return {}
    if not all((base_url, service_token)):
        raise TemporalProjectIntentActivationError(
            "TEMPORAL_PROJECT_CONFIGURATION_INCOMPLETE",
            "Temporal Project activation requires EOS URL and service token.",
        )
    source = HttpTemporalProjectAuthoritySource(base_url, service_token)
    return {
        operation: TemporalProjectIntentActivator(source, operation)
        for operation in sorted(TEMPORAL_OPERATIONS)
    }


def _candidate_parameters(candidate: Mapping[str, Any]) -> dict[str, Any]:
    values = candidate.get("parameter_candidates")
    if not isinstance(values, list):
        raise _clarification("Project status and period candidates are required.")
    parameters: dict[str, Any] = {}
    for item in values:
        if not isinstance(item, Mapping):
            raise _invalid("Temporal Project parameter candidate is invalid.")
        name = str(item.get("name") or "")
        if name in _AUTHORITY_PARAMETERS:
            raise _invalid("Model-supplied authority parameters are forbidden.")
        if name not in _PARAMETERS:
            continue
        if name in parameters:
            raise _invalid("Temporal Project parameter is duplicated.")
        confidence = item.get("confidence")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            raise _invalid("Temporal Project parameter confidence is invalid.")
        parameters[name] = item.get("value")
    return parameters


def _selector(parameters: Mapping[str, Any]) -> dict[str, Any]:
    explicit_mode = _optional_text(parameters.get("temporal_mode"), "temporal_mode", 32)
    mode = explicit_mode.upper() if explicit_mode is not None else None
    present = {
        name
        for name in ("as_of", "range_start", "range_end", "fiscal_year", "fiscal_month")
        if parameters.get(name) not in {None, ""}
    }
    inferred = "CURRENT"
    if "as_of" in present:
        inferred = "AS_OF"
    elif present & {"range_start", "range_end"}:
        inferred = "DATE_RANGE"
    elif "fiscal_month" in present:
        inferred = "FISCAL_MONTH"
    elif "fiscal_year" in present:
        inferred = "FISCAL_YEAR"
    if mode is None:
        mode = inferred
    if mode not in _MODES:
        raise _clarification(
            "Please specify current, as-of, date-range, fiscal-year, or fiscal-month."
        )
    allowed = {
        "CURRENT": set(),
        "AS_OF": {"as_of"},
        "DATE_RANGE": {"range_start", "range_end"},
        "FISCAL_YEAR": {"fiscal_year"},
        "FISCAL_MONTH": {"fiscal_year", "fiscal_month"},
    }[mode]
    if present != allowed:
        raise _clarification(
            "The requested Project period is incomplete or conflicting."
        )
    selector: dict[str, Any] = {"mode": mode}
    for name in sorted(allowed):
        if name in {"fiscal_year", "fiscal_month"}:
            selector[name] = _bounded_int(
                name,
                parameters[name],
                2000 if name == "fiscal_year" else 1,
                9999 if name == "fiscal_year" else 12,
            )
        else:
            selector[name] = _date_text(name, parameters[name])
    if mode == "DATE_RANGE" and date.fromisoformat(
        selector["range_end"]
    ) <= date.fromisoformat(selector["range_start"]):
        raise _clarification("The end date must be later than the start date.")
    statuses = _status_filter(parameters.get("status_filter"))
    if statuses is not None:
        selector["status_filter"] = statuses
    return selector


def _resource_selector(parameters: Mapping[str, Any]) -> dict[str, Any]:
    start = parameters.get("range_start")
    end = parameters.get("range_end")
    if start in {None, ""} or end in {None, ""}:
        raise _clarification(
            "Please provide a bounded submission period with range_start and range_end."
        )
    start_date = date.fromisoformat(_date_text("range_start", start))
    end_date = date.fromisoformat(_date_text("range_end", end))
    if end_date < start_date:
        raise _clarification("The end date must not be earlier than the start date.")
    raw_states = parameters.get("resource_states")
    states = []
    if raw_states is not None and raw_states != "":
        values = (
            raw_states if isinstance(raw_states, list) else str(raw_states).split(",")
        )
        states = list(
            dict.fromkeys(
                str(item).strip().upper() for item in values if str(item).strip()
            )
        )
        if not states:
            raise _clarification("Please provide at least one resource state.")
    selector = {
        "period_start": f"{start_date.isoformat()}T00:00:00+00:00",
        "period_end": f"{date.fromordinal(end_date.toordinal() + 1).isoformat()}T00:00:00+00:00",
    }
    if states:
        selector["states"] = states
    return selector


def _organization_scope(
    parameters: Mapping[str, Any],
    *,
    selector: Mapping[str, Any],
    required: bool,
) -> dict[str, Any] | None:
    raw_mode = _optional_text(parameters.get("scope_mode"), "scope_mode", 32)
    if raw_mode is None:
        if required:
            raise _clarification(
                "Please specify that the request targets the organization you currently lead."
            )
        return None
    mode = raw_mode.upper()
    if mode == "SELF":
        if required:
            raise _clarification(
                "Proposal and Voucher organization reads require an admitted led-organization scope."
            )
        return None
    if mode != "LED_ORGANIZATION":
        raise _clarification("scope_mode must be SELF or LED_ORGANIZATION.")
    roster_mode = _optional_text(
        parameters.get("roster_time_mode"), "roster_time_mode", 16
    )
    has_roster_as_of = parameters.get("roster_as_of") not in {None, ""}
    has_roster_start = parameters.get("roster_period_start") not in {None, ""}
    has_roster_end = parameters.get("roster_period_end") not in {None, ""}
    if has_roster_as_of and (has_roster_start or has_roster_end):
        raise _clarification(
            "Organization history cannot combine roster_as_of with a roster period."
        )
    inferred_roster_mode = (
        "AS_OF"
        if has_roster_as_of
        else "DURING"
        if has_roster_start or has_roster_end
        else "CURRENT"
    )
    roster_mode = (roster_mode or inferred_roster_mode).upper()
    if roster_mode not in {"CURRENT", "AS_OF", "DURING"}:
        raise _clarification("roster_time_mode must be CURRENT, AS_OF, or DURING.")
    if roster_mode != inferred_roster_mode and inferred_roster_mode != "CURRENT":
        raise _clarification(
            "roster_time_mode conflicts with the explicit organization history period."
        )
    scope: dict[str, Any] = {
        "scope_mode": "LED_ORGANIZATION",
        "roster_time_mode": roster_mode,
        "include_descendants": _optional_bool(
            parameters.get("include_descendants"), default=True
        ),
    }
    organization_hint = _optional_text(
        parameters.get("organization_hint"), "organization_hint", 160
    )
    member_hint = _optional_text(parameters.get("member_hint"), "member_hint", 160)
    if organization_hint is not None:
        scope["organization_hint"] = organization_hint
    if member_hint is not None:
        scope["member_hint"] = member_hint
    if roster_mode == "AS_OF":
        explicit_as_of = parameters.get("roster_as_of")
        as_of = explicit_as_of or parameters.get("as_of")
        if as_of in {None, ""}:
            raise _clarification(
                "Historical organization scope requires roster_as_of or as_of."
            )
        scope["as_of"] = (
            _organization_observation_timestamp(
                as_of, name="roster_as_of", end_boundary=True
            )
            if explicit_as_of not in {None, ""}
            else f"{_date_text('as_of', as_of)}T23:59:59+00:00"
        )
    elif roster_mode == "DURING":
        explicit_start = parameters.get("roster_period_start")
        explicit_end = parameters.get("roster_period_end")
        if (explicit_start in {None, ""}) != (explicit_end in {None, ""}):
            raise _clarification(
                "Historical organization scope requires both roster_period_start "
                "and roster_period_end."
            )
        start = (
            explicit_start
            or selector.get("range_start")
            or selector.get("period_start")
        )
        end = explicit_end or selector.get("range_end") or selector.get("period_end")
        if start is None and selector.get("mode") == "FISCAL_YEAR":
            year = int(selector["fiscal_year"])
            start = f"{year:04d}-01-01T00:00:00+00:00"
            end = f"{year + 1:04d}-01-01T00:00:00+00:00"
        if start is None and selector.get("mode") == "FISCAL_MONTH":
            year = int(selector["fiscal_year"])
            month = int(selector["fiscal_month"])
            next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
            start = f"{year:04d}-{month:02d}-01T00:00:00+00:00"
            end = f"{next_year:04d}-{next_month:02d}-01T00:00:00+00:00"
        if start is None or end is None:
            raise _clarification(
                "Historical organization scope requires a complete bounded period."
            )
        if explicit_start not in {None, ""}:
            scope["period_start"] = _organization_observation_timestamp(
                start, name="roster_period_start", end_boundary=False
            )
            scope["period_end"] = _organization_observation_timestamp(
                end, name="roster_period_end", end_boundary=True
            )
        else:
            scope["period_start"] = _timestamp_text(start, end_boundary=False)
            scope["period_end"] = _timestamp_text(end, end_boundary=True)
        if datetime.fromisoformat(scope["period_start"]) >= datetime.fromisoformat(
            scope["period_end"]
        ):
            raise _clarification(
                "roster_period_end must be later than roster_period_start."
            )
    return scope


def _organization_observation_timestamp(
    value: object, *, name: str, end_boundary: bool
) -> str:
    text = str(value).strip()
    if "T" not in text:
        parsed_date = date.fromisoformat(_date_text(name, text))
        if end_boundary:
            parsed_date = date.fromordinal(parsed_date.toordinal() + 1)
        return f"{parsed_date.isoformat()}T00:00:00+00:00"
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise _clarification(f"{name} must be an ISO-8601 timestamp.") from exc
    if parsed.tzinfo is None:
        raise _clarification(f"{name} must include a timezone offset.")
    return parsed.astimezone(UTC).isoformat(timespec="microseconds")


def _timestamp_text(value: object, *, end_boundary: bool) -> str:
    text = str(value)
    if "T" in text:
        return text
    parsed = date.fromisoformat(text)
    if end_boundary:
        parsed = date.fromordinal(parsed.toordinal() + 1)
    return f"{parsed.isoformat()}T00:00:00+00:00"


def _optional_bool(value: object, *, default: bool) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "1", "yes"}:
        return True
    if text in {"false", "0", "no"}:
        return False
    raise _clarification("include_descendants must be true or false.")


def _required_reference(value: object, name: str) -> str:
    text = _optional_text(value, name, 128)
    if text is None:
        raise _clarification(f"Please provide {name} for the detail request.")
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}", text) is None:
        raise _clarification(f"{name} is invalid.")
    return text


def _status_filter(value: object) -> list[str] | None:
    if value is None or value == "":
        return None
    raw = value if isinstance(value, list) else str(value).split(",")
    if not raw:
        raise _clarification("Please provide at least one Project status.")
    result = []
    for item in raw:
        key = str(item).strip().upper()
        if key in {"CLOSE", "종료"}:
            raise _clarification("Please distinguish CLOSING from CLOSED.")
        normalized = _STATUS_ALIASES.get(key)
        if normalized is None:
            raise _clarification("The requested Project status is unsupported.")
        if normalized not in result:
            result.append(normalized)
    return result


def _activate_work_intent(
    work_intent: Mapping[str, Any],
    *,
    capability_id: str,
    arguments: Mapping[str, Any],
) -> dict[str, Any]:
    record = deepcopy(dict(work_intent))
    constraints = record.get("constraints")
    if not isinstance(constraints, list):
        raise _invalid("WorkIntent constraints are invalid.")
    record.update(
        {
            "intent_label": capability_id,
            "goal": "Return the authorized owner-service business resource view.",
            "work_class": "REPORTING",
            "required_capability_hints": [capability_id],
            "constraints": [
                *constraints,
                {
                    "constraint_type": "FRESH_TEMPORAL_OWNER_AUTHORITY",
                    "description": "Fresh EOS/OA authority and owner-safe projection are required.",
                },
            ],
            "completion_criteria": [
                {
                    "criterion_id": "C1",
                    "description": "An owner-authorized business result is returned.",
                    "required": True,
                    "result_contract_ref": f"contract://nex/mybee/{capability_id.lower()}/v1",
                }
            ],
            "clarification": {"status": "NOT_REQUIRED", "reasons": [], "questions": []},
            TYPED_OPERATION_BINDING_FIELD: build_typed_operation_binding(
                capability_id=capability_id, arguments=arguments
            ),
        }
    )
    record["intent_hash"] = semantic_sha256_hash_ref(
        {key: value for key, value in record.items() if key != "intent_hash"}
    )
    return validate_work_intent(record)


def _validate_company_context(
    value: Mapping[str, Any], *, tenant_id: str, subject_id: str
) -> None:
    expected = {
        "schema_version",
        "tenant_id",
        "subject_id",
        "company_id",
        "company_code",
        "company_version",
        "membership_id",
        "membership_version",
        "organization_lineage",
        "effective_at",
        "authority_hash",
    }
    if (
        set(value) != expected
        or value.get("schema_version") != "eos.subject-company-authority.v1"
    ):
        raise _invalid("EOS Company authority response is invalid.")
    if value.get("tenant_id") != tenant_id or value.get("subject_id") != subject_id:
        raise _invalid("EOS Company authority scope is invalid.")
    authority = {key: item for key, item in value.items() if key != "authority_hash"}
    if value.get("authority_hash") != semantic_sha256_hash_ref(authority):
        raise _invalid("EOS Company authority hash is invalid.")


def _optional_project_code(value: object) -> str | None:
    text = _optional_text(value, "project_code", 32)
    if text is None:
        return None
    code = text.upper()
    if _PROJECT_CODE.fullmatch(code) is None:
        raise _clarification("A canonical 11-character Project Code is required.")
    return code


def _optional_text(value: object, name: str, maximum: int) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) > maximum:
        raise _clarification(f"{name} is too long.")
    return text


def _date_text(name: str, value: object) -> str:
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError as exc:
        raise _clarification(f"{name} must use YYYY-MM-DD.") from exc


def _bounded_int(name: str, value: object, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        raise _clarification(f"{name} must be an integer.")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise _clarification(f"{name} must be an integer.") from exc
    if parsed < minimum or parsed > maximum:
        raise _clarification(f"{name} is outside the supported range.")
    return parsed


def _invalid(detail: str) -> TemporalProjectIntentActivationError:
    return TemporalProjectIntentActivationError(
        "TEMPORAL_PROJECT_INTENT_INVALID", detail
    )


def _clarification(detail: str) -> TemporalProjectIntentActivationError:
    return TemporalProjectIntentActivationError(
        "TEMPORAL_PROJECT_CLARIFICATION_REQUIRED", detail, user_safe=True
    )


__all__ = [
    "BUSINESS_PROPOSAL_GET_OPERATION",
    "BUSINESS_PROPOSAL_LIST_OPERATION",
    "FINANCE_VOUCHER_GET_OPERATION",
    "FINANCE_VOUCHER_LIST_OPERATION",
    "PROJECT_GET_OPERATION",
    "PROJECT_LIST_OPERATION",
    "PROJECT_PNL_GET_OPERATION",
    "PROJECT_PNL_LIST_OPERATION",
    "TEMPORAL_INTENT_PROFILE_VERSION",
    "TEMPORAL_OPTIONAL_NONE",
    "HttpTemporalProjectAuthoritySource",
    "TemporalProjectIntentActivationError",
    "TemporalProjectIntentActivator",
    "build_http_temporal_project_intent_activators",
]
