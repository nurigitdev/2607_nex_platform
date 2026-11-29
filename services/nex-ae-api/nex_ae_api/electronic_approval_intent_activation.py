from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from nex_ae_api.agent_context import TrustedContextResolution
from nex_ae_api.electronic_approval_facade import (
    ElectronicApprovalFacadeError,
    EosElectronicApprovalClient,
)
from nex_ae_api.work_intent import validate_work_intent

ELECTRONIC_APPROVAL_DRAFT_OPERATION = (
    "GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.CREATE"
)
ELECTRONIC_APPROVAL_INTENT_PROFILE_VERSION = (
    "electronic-approval-draft-domain-intent.v1"
)
ELECTRONIC_APPROVAL_DRAFT_BINDING_FIELD = "electronic_approval_draft_binding"
ELECTRONIC_APPROVAL_RESULT_CONTRACT = (
    "contract://nex/ae/electronic-approval-draft-result/v1"
)

_PARAMETER_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_FIELD_KEY = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_COMPANY_CODE = re.compile(r"^[A-Z0-9][A-Z0-9_.-]{1,31}$")
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_BASE_PARAMETERS = frozenset(
    {
        "document_type_code",
        "document_type_query",
        "company_code",
        "title",
        "project_code",
    }
)


@dataclass(frozen=True)
class ElectronicApprovalIntentActivationError(ValueError):
    error_code: str
    detail: str
    retryable: bool = False
    user_safe: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class ElectronicApprovalIntentActivationResult:
    work_intent: Mapping[str, Any] = field(repr=False)
    context_resolver: Any = field(repr=False)


@dataclass(frozen=True)
class ElectronicApprovalIntentActivationProfile:
    capability_id: str = ELECTRONIC_APPROVAL_DRAFT_OPERATION
    profile_version: str = ELECTRONIC_APPROVAL_INTENT_PROFILE_VERSION
    result_contract_ref: str = ELECTRONIC_APPROVAL_RESULT_CONTRACT

    @property
    def source_identity(self) -> str:
        return "nex-ae:electronic-approval-domain-intent:" + semantic_sha256_hash_ref(
            {
                "capability_id": self.capability_id,
                "profile_version": self.profile_version,
                "result_contract_ref": self.result_contract_ref,
            }
        )


@dataclass(frozen=True)
class ElectronicApprovalIntentActivator:
    eos_client: EosElectronicApprovalClient = field(repr=False)
    profile: ElectronicApprovalIntentActivationProfile = field(
        default_factory=ElectronicApprovalIntentActivationProfile
    )

    def activate(
        self,
        *,
        candidate: Mapping[str, Any],
        work_intent: Mapping[str, Any],
        tenant_id: str,
        principal_id: str,
        resolved_at: str,
    ) -> ElectronicApprovalIntentActivationResult:
        if work_intent.get("intent_label") != self.profile.capability_id:
            raise _invalid("Electronic approval capability does not match WorkIntent.")
        validated = validate_work_intent(work_intent)
        parameters = _candidate_parameters(candidate)
        definition = self._resolve_definition(
            parameters=parameters,
            tenant_id=tenant_id,
            principal_id=principal_id,
            work_intent_id=str(validated["work_intent_id"]),
        )
        draft_command = _draft_command(
            parameters=parameters,
            definition=definition,
            tenant_id=tenant_id,
            work_intent_id=str(validated["work_intent_id"]),
        )
        request_id, trace_id = _transport_ids(str(validated["work_intent_id"]))
        try:
            document, _status_code = self.eos_client.request(
                "POST",
                "/internal/v1/electronic-approval/documents",
                tenant_id=tenant_id,
                subject_id=principal_id,
                request_id=request_id,
                trace_id=trace_id,
                payload=draft_command,
            )
        except ElectronicApprovalFacadeError as exc:
            raise _transport_error(exc, "Electronic approval draft creation failed.")
        binding = _draft_binding(
            definition=definition,
            document=document,
            draft_command=draft_command,
        )
        activated = _activate_work_intent(
            validated,
            candidate=candidate,
            binding=binding,
            profile=self.profile,
        )
        return ElectronicApprovalIntentActivationResult(
            work_intent=activated,
            context_resolver=ElectronicApprovalDraftContextResolver(
                tenant_id=tenant_id,
                principal_id=principal_id,
                binding=binding,
                source_ref=str(validated["source"]["source_ref"]),
                resolved_at=resolved_at,
            ),
        )

    def _resolve_definition(
        self,
        *,
        parameters: Mapping[str, Any],
        tenant_id: str,
        principal_id: str,
        work_intent_id: str,
    ) -> dict[str, Any]:
        request_id, trace_id = _transport_ids(work_intent_id)
        try:
            payload, _status_code = self.eos_client.request(
                "GET",
                "/internal/v1/electronic-approval/catalog",
                tenant_id=tenant_id,
                subject_id=principal_id,
                request_id=request_id,
                trace_id=trace_id,
                params=[("renderer_version", "1")],
            )
        except ElectronicApprovalFacadeError as exc:
            raise _transport_error(exc, "Electronic approval catalog is unavailable.")
        items = payload.get("items") if isinstance(payload, Mapping) else None
        if not isinstance(items, list) or any(
            not isinstance(item, Mapping) for item in items
        ):
            raise _invalid("Electronic approval catalog response is invalid.")
        return _select_active_definition(items, parameters)


@dataclass(frozen=True)
class ElectronicApprovalDraftContextResolver:
    tenant_id: str
    principal_id: str
    binding: Mapping[str, Any] = field(repr=False)
    source_ref: str
    resolved_at: str

    def resolve(self, request: Any) -> TrustedContextResolution:
        if request is not None and (
            request.tenant_id != self.tenant_id
            or request.principal_id != self.principal_id
            or request.agent_type != "IA"
            or request.source_type != "IA_PROMPT"
        ):
            raise ElectronicApprovalIntentActivationError(
                "ELECTRONIC_APPROVAL_CONTEXT_SCOPE_MISMATCH",
                "Electronic approval context scope does not match the IA request.",
            )
        return TrustedContextResolution(
            project_ref=None,
            authority_ref=None,
            resolved_entities=(),
            retrieval_refs=(),
            evidence_refs=(),
            conflicts=(),
            degradations=(),
            context_manifest=(
                {
                    "kind": "ELECTRONIC_APPROVAL_DRAFT",
                    "source_ref": self.source_ref,
                    "source_version": ELECTRONIC_APPROVAL_INTENT_PROFILE_VERSION,
                    "content_hash": str(self.binding["binding_hash"]),
                    "as_of": self.resolved_at,
                },
            ),
            budget_tokens=1024,
            estimated_used_tokens=128,
        )


def _candidate_parameters(candidate: Mapping[str, Any]) -> dict[str, Any]:
    values = candidate.get("parameter_candidates")
    if not isinstance(values, list):
        raise _clarification(
            "전자결재 문서 유형과 회사 코드를 포함해 더 구체적으로 요청해 주세요."
        )
    parameters: dict[str, Any] = {}
    for item in values:
        if not isinstance(item, Mapping) or not isinstance(item.get("name"), str):
            raise _invalid("Electronic approval parameter candidate is malformed.")
        name = str(item["name"])
        if _PARAMETER_NAME.fullmatch(name) is None:
            raise _invalid("Electronic approval parameter name is invalid.")
        if name in parameters:
            raise _invalid("Electronic approval parameter is duplicated.")
        if name not in _BASE_PARAMETERS and not name.startswith("field_"):
            raise _clarification(
                "전자결재 요청에 지원되지 않는 항목이 있습니다. 문서 유형과 필수 항목을 더 구체적으로 요청해 주세요."
            )
        value = item.get("value")
        if isinstance(value, bool) or value is None or not isinstance(
            value, (str, int, float)
        ):
            raise _clarification(
                "전자결재 문서 항목은 한 번에 확인할 수 있는 값으로 더 구체적으로 요청해 주세요."
            )
        parameters[name] = value
    if not ({"document_type_code", "document_type_query"} & set(parameters)):
        raise _clarification(
            "전자결재 문서 유형이 모호합니다. 활성 문서 유형명 또는 문서 유형 코드를 포함해 더 구체적으로 요청해 주세요."
        )
    company_code = str(parameters.get("company_code") or "").strip().upper()
    if _COMPANY_CODE.fullmatch(company_code) is None:
        raise _clarification(
            "전자결재 초안을 만들 회사 코드가 필요합니다. 회사 코드를 포함해 더 구체적으로 요청해 주세요."
        )
    parameters["company_code"] = company_code
    project_code = parameters.get("project_code")
    if project_code is not None:
        selected = str(project_code).strip().upper()
        if _PROJECT_CODE.fullmatch(selected) is None:
            raise _clarification(
                "Project Code를 확인할 수 없습니다. 승인된 Project Code를 포함해 더 구체적으로 요청해 주세요."
            )
        parameters["project_code"] = selected
    return parameters


def _select_active_definition(
    items: Sequence[Mapping[str, Any]], parameters: Mapping[str, Any]
) -> dict[str, Any]:
    queries = [
        str(parameters[name]).strip()
        for name in ("document_type_code", "document_type_query")
        if name in parameters and str(parameters[name]).strip()
    ]
    if not queries:
        raise _clarification(
            "전자결재 문서 유형이 모호합니다. 활성 문서 유형명 또는 문서 유형 코드를 포함해 더 구체적으로 요청해 주세요."
        )
    matches: list[dict[str, Any]] = []
    for item in items:
        definition = dict(item)
        activation = definition.get("activation")
        if not isinstance(activation, Mapping) or activation.get("state") != "ACTIVE":
            continue
        identities = {
            _normalized_identity(definition.get("document_type_code")),
            _normalized_identity(definition.get("display_name_ko")),
            *(
                _normalized_identity(alias)
                for alias in definition.get("aliases", [])
                if isinstance(alias, str)
            ),
        }
        if all(_normalized_identity(query) in identities for query in queries):
            matches.append(definition)
    unique = {str(item.get("definition_id")): item for item in matches}
    if len(unique) != 1:
        if not unique:
            raise _clarification(
                "요청한 전자결재 문서 유형이 활성 catalog에서 확인되지 않습니다. 활성 문서 유형명 또는 문서 유형 코드를 확인해 더 구체적으로 요청해 주세요."
            )
        raise _clarification(
            "전자결재 문서 유형이 여러 항목과 일치합니다. 문서 유형 코드를 포함해 더 구체적으로 요청해 주세요."
        )
    definition = next(iter(unique.values()))
    if definition.get("aggregate_class") != "NON_FINANCIAL_APPROVAL":
        raise _clarification(
            "이 문서 유형은 전용 업무 화면에서 작성해야 합니다. 비금액형 전자결재 문서 유형을 지정하거나 전용 화면을 이용해 주세요."
        )
    required = {
        "definition_id",
        "document_type_code",
        "display_name_ko",
        "definition_digest",
        "project_policy",
        "template_definition",
    }
    if not required.issubset(definition):
        raise _invalid("Electronic approval catalog definition is incomplete.")
    return definition


def _draft_command(
    *,
    parameters: Mapping[str, Any],
    definition: Mapping[str, Any],
    tenant_id: str,
    work_intent_id: str,
) -> dict[str, Any]:
    template = definition.get("template_definition")
    fields = template.get("fields") if isinstance(template, Mapping) else None
    title_contract = template.get("title") if isinstance(template, Mapping) else None
    if not isinstance(fields, list) or not isinstance(title_contract, Mapping):
        raise _invalid("Electronic approval template is invalid.")
    payload: dict[str, Any] = {}
    consumed = set(_BASE_PARAMETERS)
    missing: list[str] = []
    for value in fields:
        if not isinstance(value, Mapping):
            raise _invalid("Electronic approval template field is invalid.")
        key = str(value.get("key") or "")
        if _FIELD_KEY.fullmatch(key) is None:
            raise _invalid("Electronic approval template field key is invalid.")
        resolved, names = _field_parameter_value(value, parameters)
        consumed.update(names)
        if resolved is None:
            if value.get("required") is True:
                missing.append(str(value.get("label") or key))
            continue
        payload[key] = resolved
    unknown = sorted(
        name
        for name in parameters
        if name.startswith("field_") and name not in consumed
    )
    if unknown:
        raise _clarification(
            "선택한 문서 유형에 없는 항목이 포함되어 있습니다. catalog의 필드에 맞춰 더 구체적으로 요청해 주세요."
        )
    if missing:
        raise _clarification(
            "문서 유형은 확인했지만 필수 항목이 부족합니다: "
            + ", ".join(missing)
            + ". 필수 항목을 포함해 더 구체적으로 요청해 주세요."
        )
    project_policy = definition.get("project_policy")
    project_code = parameters.get("project_code")
    if project_policy == "REQUIRED" and project_code is None:
        raise _clarification(
            "이 문서 유형에는 승인된 Project Code가 필요합니다. Project Code를 포함해 더 구체적으로 요청해 주세요."
        )
    if project_policy == "FORBIDDEN" and project_code is not None:
        raise _clarification(
            "이 문서 유형에는 Project Code를 지정할 수 없습니다. Project Code를 제외해 다시 요청해 주세요."
        )
    title = str(parameters.get("title") or title_contract.get("default") or "").strip()
    if not title:
        raise _clarification("문서 제목을 포함해 더 구체적으로 요청해 주세요.")
    document_id = str(
        uuid5(
            NAMESPACE_URL,
            f"nex:ae:electronic-approval-draft:{tenant_id}:{work_intent_id}",
        )
    )
    return {
        "document_id": document_id,
        "revision_id": str(uuid5(NAMESPACE_URL, f"{document_id}:revision:1")),
        "definition_id": str(definition["definition_id"]),
        "company_code": str(parameters["company_code"]),
        "title": title,
        "project_code": project_code,
        "payload": payload,
        "attachment_manifest": [],
    }


def _field_parameter_value(
    field: Mapping[str, Any], parameters: Mapping[str, Any]
) -> tuple[Any | None, set[str]]:
    key = str(field["key"])
    control = field.get("control")
    direct = f"field_{key}"
    if key == "project_code" and "project_code" in parameters:
        return parameters["project_code"], {"project_code", direct}
    if control == "DATE_RANGE":
        start, end = f"{direct}_start", f"{direct}_end"
        names = {start, end}
        if start not in parameters and end not in parameters:
            return None, names
        if start not in parameters or end not in parameters:
            return None, names
        return {"start": str(parameters[start]), "end": str(parameters[end])}, names
    if control == "MONEY":
        amount, currency = f"{direct}_amount", f"{direct}_currency_code"
        names = {amount, currency}
        if amount not in parameters and currency not in parameters:
            return None, names
        if amount not in parameters or currency not in parameters:
            return None, names
        return {
            "amount": str(parameters[amount]),
            "currency_code": str(parameters[currency]).upper(),
        }, names
    if direct not in parameters:
        return None, {direct}
    value = parameters[direct]
    if control == "NUMBER":
        value = str(value)
    return value, {direct}


def _draft_binding(
    *,
    definition: Mapping[str, Any],
    document: Mapping[str, Any],
    draft_command: Mapping[str, Any],
) -> dict[str, Any]:
    revision = document.get("current_revision")
    if (
        document.get("state") != "DRAFT"
        or document.get("document_id") != draft_command["document_id"]
        or document.get("definition_id") != definition["definition_id"]
        or document.get("document_type_code") != definition["document_type_code"]
        or not isinstance(revision, Mapping)
        or not isinstance(revision.get("content_hash"), str)
    ):
        raise _invalid("EOS returned an inconsistent electronic approval draft.")
    binding = {
        "schema_version": "ae.electronic_approval_draft_binding.v1",
        "document_id": str(document["document_id"]),
        "definition_id": str(definition["definition_id"]),
        "document_type_code": str(definition["document_type_code"]),
        "definition_digest": str(definition["definition_digest"]),
        "document_state": "DRAFT",
        "document_version": int(document.get("version", 1)),
        "revision_no": int(document.get("current_revision_no", 1)),
        "content_hash": str(revision["content_hash"]),
        "review_route": "/electronic-approval",
        "automatic_submission": False,
        "command_hash": semantic_sha256_hash_ref(dict(draft_command)),
    }
    binding["binding_hash"] = semantic_sha256_hash_ref(binding)
    return binding


def _activate_work_intent(
    work_intent: Mapping[str, Any],
    *,
    candidate: Mapping[str, Any],
    binding: Mapping[str, Any],
    profile: ElectronicApprovalIntentActivationProfile,
) -> dict[str, Any]:
    record = deepcopy(dict(work_intent))
    record.update(
        {
            "intent_label": profile.capability_id,
            "goal": (
                "Create one reviewable electronic approval draft and stop before "
                "submission."
            ),
            "work_class": "DOCUMENT",
            "required_capability_hints": ["AE.CHAT.COMPATIBILITY"],
            "parameter_candidates": deepcopy(
                list(candidate.get("parameter_candidates", []))
            ),
            "constraints": [
                {
                    "constraint_type": "EXPLICIT_USER_REVIEW_REQUIRED",
                    "description": (
                        "The draft must remain DRAFT until the owner explicitly "
                        "reviews and submits it."
                    ),
                }
            ],
            "completion_criteria": [
                {
                    "criterion_id": "C1",
                    "description": (
                        "The owner-visible electronic approval draft is ready for "
                        "review without automatic submission."
                    ),
                    "required": True,
                    "result_contract_ref": profile.result_contract_ref,
                }
            ],
            "clarification": {
                "status": "NOT_REQUIRED",
                "reasons": [],
                "questions": [],
            },
            ELECTRONIC_APPROVAL_DRAFT_BINDING_FIELD: deepcopy(dict(binding)),
        }
    )
    record["intent_hash"] = semantic_sha256_hash_ref(
        {key: value for key, value in record.items() if key != "intent_hash"}
    )
    return validate_work_intent(record)


def _transport_ids(work_intent_id: str) -> tuple[str, str]:
    try:
        identity = str(UUID(work_intent_id))
    except (TypeError, ValueError, AttributeError) as exc:
        raise _invalid("WorkIntent identity is invalid.") from exc
    digest = semantic_sha256_hash_ref(
        {"domain": "AE-ELECTRONIC-APPROVAL-TRANSPORT-V1", "work_intent_id": identity}
    ).removeprefix("sha256:")
    return f"ae-ea-{identity}", digest[:32]


def _normalized_identity(value: object) -> str:
    return " ".join(str(value or "").strip().casefold().split())


def _transport_error(exc: Exception, fallback: str) -> ElectronicApprovalIntentActivationError:
    retryable = bool(getattr(exc, "retryable", False))
    code = str(getattr(exc, "error_code", "ELECTRONIC_APPROVAL_UNAVAILABLE"))
    status = getattr(exc, "status_code", None)
    if status == 409:
        return ElectronicApprovalIntentActivationError(
            "ELECTRONIC_APPROVAL_DRAFT_CONFLICT", fallback
        )
    return ElectronicApprovalIntentActivationError(
        code if retryable else "ELECTRONIC_APPROVAL_DRAFT_ACTIVATION_FAILED",
        fallback,
        retryable=retryable,
    )


def _clarification(detail: str) -> ElectronicApprovalIntentActivationError:
    return ElectronicApprovalIntentActivationError(
        "ELECTRONIC_APPROVAL_CLARIFICATION_REQUIRED",
        detail,
        user_safe=True,
    )


def _invalid(detail: str) -> ElectronicApprovalIntentActivationError:
    return ElectronicApprovalIntentActivationError(
        "ELECTRONIC_APPROVAL_INTENT_INVALID", detail
    )


__all__ = [
    "ELECTRONIC_APPROVAL_DRAFT_BINDING_FIELD",
    "ELECTRONIC_APPROVAL_DRAFT_OPERATION",
    "ELECTRONIC_APPROVAL_INTENT_PROFILE_VERSION",
    "ElectronicApprovalDraftContextResolver",
    "ElectronicApprovalIntentActivationError",
    "ElectronicApprovalIntentActivationProfile",
    "ElectronicApprovalIntentActivationResult",
    "ElectronicApprovalIntentActivator",
]
