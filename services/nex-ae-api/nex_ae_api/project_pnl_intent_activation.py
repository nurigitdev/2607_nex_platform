from __future__ import annotations

import re
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from nex_ae_api.agent_context import TrustedContextResolution
from nex_ae_api.project_delegation_planning import (
    EosProjectResolutionSource,
    HttpEosProjectResolutionSource,
    HttpOaProjectDecisionSource,
    OaProjectDecisionSource,
)
from nex_ae_api.typed_operation_binding import (
    TYPED_OPERATION_BINDING_FIELD,
    build_typed_operation_binding,
)
from nex_ae_api.work_intent import validate_work_intent

PROJECT_PNL_RECONCILE_OPERATION = "FINANCE.PROJECT_PNL.RECONCILE"
PROJECT_PNL_INTENT_PROFILE_VERSION = "project-pnl-reconcile-domain-intent.v1"
PROJECT_PNL_REQUIRED_SCOPE = "finance:report:read"
PROJECT_PNL_RESULT_CONTRACT = (
    "contracts/schemas/service/nex_eos/project_pnl_reconcile.v1.schema.json"
)

_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_PARAMETERS = frozenset({"project_code", "fiscal_year", "period_no"})


@dataclass(frozen=True)
class ProjectPnlIntentActivationError(ValueError):
    error_code: str
    detail: str
    retryable: bool = False
    user_safe: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class ProjectPnlIntentActivationResult:
    work_intent: Mapping[str, Any] = field(repr=False)
    context_resolver: Any = field(repr=False)


@dataclass(frozen=True)
class ProjectPnlIntentActivationProfile:
    capability_id: str = PROJECT_PNL_RECONCILE_OPERATION
    profile_version: str = PROJECT_PNL_INTENT_PROFILE_VERSION
    required_scope: str = PROJECT_PNL_REQUIRED_SCOPE
    result_contract_ref: str = PROJECT_PNL_RESULT_CONTRACT

    @property
    def source_identity(self) -> str:
        return "nex-ae:project-pnl-domain-intent:" + semantic_sha256_hash_ref(
            {
                "capability_id": self.capability_id,
                "profile_version": self.profile_version,
                "required_scope": self.required_scope,
                "result_contract_ref": self.result_contract_ref,
            }
        )


@dataclass(frozen=True)
class ProjectPnlIntentActivator:
    eos: EosProjectResolutionSource = field(repr=False)
    oa: OaProjectDecisionSource = field(repr=False)
    profile: ProjectPnlIntentActivationProfile = field(
        default_factory=ProjectPnlIntentActivationProfile
    )

    def activate(
        self,
        *,
        candidate: Mapping[str, Any],
        work_intent: Mapping[str, Any],
        tenant_id: str,
        principal_id: str,
        resolved_at: str,
    ) -> ProjectPnlIntentActivationResult:
        if work_intent.get("intent_label") != self.profile.capability_id:
            raise _invalid("Project P&L capability does not match WorkIntent.")
        arguments = _candidate_arguments(candidate)
        project = dict(
            self.eos.resolve_active_project(
                tenant_id=tenant_id,
                subject_id=principal_id,
                project_code=str(arguments["project_code"]),
            )
        )
        if (
            project.get("project_code") != arguments["project_code"]
            or project.get("status") != "ACTIVE"
        ):
            raise _invalid("EOS did not resolve one active canonical Project.")
        project_version = _bounded_int("project version", project.get("version"), 1, 2**31 - 1)
        decision = dict(
            self.oa.decide(
                tenant_id=tenant_id,
                subject_id=principal_id,
                project_code=str(arguments["project_code"]),
                action=self.profile.required_scope,
                correlation_id=str(work_intent.get("execution_id")),
                minimum_source_version=project_version,
            )
        )
        _require_allow_decision(
            decision,
            tenant_id=tenant_id,
            principal_id=principal_id,
            project_code=str(arguments["project_code"]),
            action=self.profile.required_scope,
            minimum_source_version=project_version,
        )
        runtime_arguments = {
            "tenant_id": tenant_id,
            "requester_subject_id": principal_id,
            **arguments,
        }
        activated = _activate_work_intent(
            work_intent,
            profile=self.profile,
            runtime_arguments=runtime_arguments,
        )
        return ProjectPnlIntentActivationResult(
            work_intent=activated,
            context_resolver=ProjectPnlContextResolver(
                tenant_id=tenant_id,
                principal_id=principal_id,
                project=project,
                decision=decision,
                profile=self.profile,
                resolved_at=resolved_at,
            ),
        )


@dataclass(frozen=True)
class ProjectPnlContextResolver:
    tenant_id: str
    principal_id: str
    project: Mapping[str, Any] = field(repr=False)
    decision: Mapping[str, Any] = field(repr=False)
    profile: ProjectPnlIntentActivationProfile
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
            raise _invalid("Project P&L context scope does not match execution.")
        project_id = str(self.project["project_id"])
        project_code = str(self.project["project_code"])
        version = str(self.project["version"])
        project_ref = {
            "system": "nex-eos",
            "resource_type": "PROJECT",
            "resource_id": project_id,
            "version": version,
        }
        decision_ref = str(self.decision["decision_ref"])
        return TrustedContextResolution(
            project_ref=None if agent_type == "IA" else project_ref,
            authority_ref=decision_ref,
            resolved_entities=(
                {
                    "selector_id": "E1",
                    "resource_ref": project_ref,
                    "source_ref": f"EOS:PROJECT_CODE:{project_code}",
                    "resolved_at": self.resolved_at,
                },
            ),
            retrieval_refs=(),
            evidence_refs=(),
            conflicts=(),
            degradations=(),
            context_manifest=(
                {
                    "kind": "EOS_PROJECT_RESOLUTION",
                    "source_ref": f"EOS:PROJECT_CODE:{project_code}",
                    "source_version": version,
                    "content_hash": semantic_sha256_hash_ref(dict(self.project)),
                    "as_of": self.resolved_at,
                },
                {
                    "kind": "OA_PROJECT_AUTHORIZATION",
                    "source_ref": decision_ref,
                    "source_version": str(self.decision["source_version"]),
                    "content_hash": semantic_sha256_hash_ref(dict(self.decision)),
                    "as_of": self.resolved_at,
                },
            ),
            budget_tokens=1024,
            estimated_used_tokens=192,
        )


def build_http_project_pnl_intent_activator(
    environ: Mapping[str, str],
) -> ProjectPnlIntentActivator | None:
    eos_url = str(environ.get("NEX_EOS_BASE_URL") or "").strip()
    oa_url = str(environ.get("NEX_OA_BASE_URL") or "").strip()
    eos_token = str(environ.get("NEX_AE_TO_EOS_SERVICE_TOKEN") or "").strip()
    oa_token = str(environ.get("NEX_AE_TO_OA_SERVICE_TOKEN") or "").strip()
    if not any((eos_url, oa_url, eos_token, oa_token)):
        return None
    if not all((eos_url, oa_url, eos_token, oa_token)):
        raise ProjectPnlIntentActivationError(
            "PROJECT_PNL_CONFIGURATION_INCOMPLETE",
            "Project P&L activation requires EOS/OA URLs and AE service tokens.",
        )
    return ProjectPnlIntentActivator(
        eos=HttpEosProjectResolutionSource(eos_url, eos_token),
        oa=HttpOaProjectDecisionSource(oa_url, oa_token),
    )


def _candidate_arguments(candidate: Mapping[str, Any]) -> dict[str, Any]:
    values = candidate.get("parameter_candidates")
    if not isinstance(values, list):
        raise _clarification("Project Code, fiscal year, and period are required.")
    arguments: dict[str, Any] = {}
    for item in values:
        if not isinstance(item, Mapping) or item.get("name") not in _PARAMETERS:
            continue
        name = str(item["name"])
        if name in arguments:
            raise _invalid("Project P&L parameter is duplicated.")
        confidence = item.get("confidence")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            raise _invalid("Project P&L parameter confidence is invalid.")
        arguments[name] = item.get("value")
    if set(arguments) != _PARAMETERS:
        raise _clarification("Project Code, fiscal year, and period are required.")
    project_code = str(arguments["project_code"] or "").strip().upper()
    if _PROJECT_CODE.fullmatch(project_code) is None:
        raise _clarification("A canonical 11-character Project Code is required.")
    return {
        "project_code": project_code,
        "fiscal_year": _bounded_int("fiscal_year", arguments["fiscal_year"], 1900, 9999),
        "period_no": _bounded_int("period_no", arguments["period_no"], 1, 99),
    }


def _activate_work_intent(
    work_intent: Mapping[str, Any],
    *,
    profile: ProjectPnlIntentActivationProfile,
    runtime_arguments: Mapping[str, Any],
) -> dict[str, Any]:
    record = deepcopy(dict(work_intent))
    existing_constraints = record.get("constraints")
    if not isinstance(existing_constraints, list):
        raise _invalid("WorkIntent constraints are invalid.")
    record.update(
        {
            "intent_label": profile.capability_id,
            "goal": "Reconcile the authorized Project P&L for one accounting period.",
            "work_class": "INFORMATION_REQUEST",
            "required_capability_hints": [profile.capability_id],
            "constraints": [
                *existing_constraints,
                {
                    "constraint_type": "FRESH_PROJECT_REPORT_AUTHORITY",
                    "description": "EOS Project/period and fresh OA report authority are required.",
                }
            ],
            "completion_criteria": [
                {
                    "criterion_id": "C1",
                    "description": "An authorized Project P&L projection is returned.",
                    "required": True,
                    "result_contract_ref": profile.result_contract_ref,
                }
            ],
            "clarification": {"status": "NOT_REQUIRED", "reasons": [], "questions": []},
            TYPED_OPERATION_BINDING_FIELD: build_typed_operation_binding(
                capability_id=profile.capability_id,
                arguments=runtime_arguments,
            ),
        }
    )
    record["intent_hash"] = semantic_sha256_hash_ref(
        {key: value for key, value in record.items() if key != "intent_hash"}
    )
    return validate_work_intent(record)


def _require_allow_decision(
    decision: Mapping[str, Any],
    *,
    tenant_id: str,
    principal_id: str,
    project_code: str,
    action: str,
    minimum_source_version: int,
) -> None:
    source_version = _bounded_int("OA source version", decision.get("source_version"), 1, 2**31 - 1)
    if (
        decision.get("tenant_id") != tenant_id
        or decision.get("subject_id") != principal_id
        or decision.get("project_code") != project_code
        or decision.get("action") != action
        or decision.get("allowed") is not True
        or decision.get("reason_code") != "ALLOW"
        or not isinstance(decision.get("decision_ref"), str)
        or not str(decision["decision_ref"]).strip()
        or source_version < minimum_source_version
    ):
        raise ProjectPnlIntentActivationError(
            "PROJECT_PNL_AUTHORIZATION_DENIED",
            "OA denied or returned stale Project P&L authority.",
        )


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


def _invalid(detail: str) -> ProjectPnlIntentActivationError:
    return ProjectPnlIntentActivationError("PROJECT_PNL_INTENT_INVALID", detail)


def _clarification(detail: str) -> ProjectPnlIntentActivationError:
    return ProjectPnlIntentActivationError(
        "PROJECT_PNL_CLARIFICATION_REQUIRED", detail, user_safe=True
    )


__all__ = [
    "PROJECT_PNL_INTENT_PROFILE_VERSION",
    "PROJECT_PNL_RECONCILE_OPERATION",
    "PROJECT_PNL_REQUIRED_SCOPE",
    "ProjectPnlIntentActivationError",
    "ProjectPnlIntentActivator",
    "build_http_project_pnl_intent_activator",
]
