from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from nex_ae_api.agent_context import TrustedContextResolution
from nex_ae_api.project_application_facade import (
    EosProjectApplicationClient,
    OaProjectApplicationDirectoryClient,
    ProjectApplicationFacadeError,
    build_default_eos_project_application_client,
    build_default_oa_project_application_directory_client,
)
from nex_ae_api.work_intent import validate_work_intent

PROJECT_APPLICATION_DRAFT_OPERATION = "PROJECT.APPLICATION.CREATE"
PROJECT_APPLICATION_INTENT_PROFILE_VERSION = "project-application-domain-intent.v1"
PROJECT_APPLICATION_DRAFT_BINDING_FIELD = "project_application_draft_binding"
PROJECT_APPLICATION_RESULT_CONTRACT = (
    "contract://nex/ae/project-application-draft-result/v1"
)

_PURPOSE_TYPES = frozenset({"D", "M", "S", "O", "I", "G"})
_CURRENCIES = frozenset({"KRW", "USD", "JPY", "CNY", "VND", "EUR"})
_BUDGET_MODES = frozenset({"ROUGH", "ACCOUNT_DETAILED"})
_POSTING_POLICIES = frozenset({"CHILD_ONLY", "MOTHER_AND_CHILD"})
_MEMBER_ROLES = frozenset({"MEMBER", "VIEWER"})
_PARTITION_INTENTS = frozenset({"MOTHER_DIRECT", "UNALLOCATED_POOL"})
_ACCOUNT_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_INDEXED_PARAMETER = re.compile(
    r"^(member_account|member_role|budget_account_code|budget_amount|"
    r"budget_line_rationale|budget_partition_intent)_([1-9][0-9]{0,2})$"
)
_BASE_PARAMETERS = frozenset(
    {
        "purpose_type",
        "name",
        "project_manager_account",
        "start_date",
        "end_date",
        "currency",
        "overview",
        "budget_mode",
        "budget_fiscal_year",
        "budget_effective_from",
        "budget_effective_until",
        "budget_rationale",
        "budget_total_amount",
        "requested_posting_policy",
    }
)
_MAX_MONEY = Decimal("9999999999999999.9999")
_MONEY_QUANTUM = Decimal("0.0001")


@dataclass(frozen=True)
class ProjectApplicationIntentActivationError(ValueError):
    error_code: str
    detail: str
    retryable: bool = False
    user_safe: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class ProjectApplicationIntentActivationResult:
    work_intent: Mapping[str, Any] = field(repr=False)
    context_resolver: Any = field(repr=False)


@dataclass(frozen=True)
class ProjectApplicationIntentActivationProfile:
    capability_id: str = PROJECT_APPLICATION_DRAFT_OPERATION
    profile_version: str = PROJECT_APPLICATION_INTENT_PROFILE_VERSION
    result_contract_ref: str = PROJECT_APPLICATION_RESULT_CONTRACT

    @property
    def source_identity(self) -> str:
        return "nex-ae:project-application-domain-intent:" + semantic_sha256_hash_ref(
            {
                "capability_id": self.capability_id,
                "profile_version": self.profile_version,
                "result_contract_ref": self.result_contract_ref,
            }
        )


@dataclass(frozen=True)
class ProjectApplicationIntentActivator:
    eos_client: EosProjectApplicationClient = field(repr=False)
    directory_client: OaProjectApplicationDirectoryClient = field(repr=False)
    profile: ProjectApplicationIntentActivationProfile = field(
        default_factory=ProjectApplicationIntentActivationProfile
    )

    def activate(
        self,
        *,
        candidate: Mapping[str, Any],
        work_intent: Mapping[str, Any],
        tenant_id: str,
        principal_id: str,
        resolved_at: str,
    ) -> ProjectApplicationIntentActivationResult:
        if work_intent.get("intent_label") != self.profile.capability_id:
            raise _invalid("Project application capability does not match WorkIntent.")
        validated = validate_work_intent(work_intent)
        parameters = _candidate_parameters(candidate)
        request_id, trace_id = _transport_ids(str(validated["work_intent_id"]))
        directory = self._directory(
            tenant_id=tenant_id,
            principal_id=principal_id,
            request_id=request_id,
            trace_id=trace_id,
        )
        manager_id = _resolve_subject(
            directory,
            parameters["project_manager_account"],
            field_name="Project Manager",
        )
        members = _members(parameters, directory=directory)
        command = _draft_command(
            parameters,
            tenant_id=tenant_id,
            work_intent_id=str(validated["work_intent_id"]),
            manager_id=manager_id,
            members=members,
        )
        try:
            application, _status = self.eos_client.request(
                "POST",
                "/internal/v2/project-applications",
                tenant_id=tenant_id,
                subject_id=principal_id,
                request_id=request_id,
                trace_id=trace_id,
                payload=command,
            )
        except ProjectApplicationFacadeError as exc:
            raise _transport_error(exc) from exc
        binding = _draft_binding(
            application,
            command=command,
            tenant_id=tenant_id,
            principal_id=principal_id,
        )
        activated = _activate_work_intent(
            validated,
            candidate=candidate,
            binding=binding,
            profile=self.profile,
        )
        return ProjectApplicationIntentActivationResult(
            work_intent=activated,
            context_resolver=ProjectApplicationDraftContextResolver(
                tenant_id=tenant_id,
                principal_id=principal_id,
                binding=binding,
                source_ref=str(validated["source"]["source_ref"]),
                resolved_at=resolved_at,
            ),
        )

    def _directory(
        self,
        *,
        tenant_id: str,
        principal_id: str,
        request_id: str,
        trace_id: str,
    ) -> tuple[Mapping[str, Any], ...]:
        try:
            payload, _status = self.directory_client.request(
                tenant_id=tenant_id,
                subject_id=principal_id,
                request_id=request_id,
                trace_id=trace_id,
            )
        except ProjectApplicationFacadeError as exc:
            raise _transport_error(exc) from exc
        if payload.get("schema_version") != "oa_project_application_directory.v1":
            raise _invalid("Project application directory response is invalid.")
        items = payload.get("items")
        if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
            raise _invalid("Project application directory response is invalid.")
        result: list[Mapping[str, Any]] = []
        for item in items:
            if not isinstance(item, Mapping) or not all(
                isinstance(item.get(key), str) and str(item[key]).strip()
                for key in ("subject_id", "account_id", "display_name")
            ):
                raise _invalid("Project application directory response is invalid.")
            result.append(item)
        return tuple(result)


@dataclass(frozen=True)
class ProjectApplicationDraftContextResolver:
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
            raise ProjectApplicationIntentActivationError(
                "PROJECT_APPLICATION_CONTEXT_SCOPE_MISMATCH",
                "Project application context scope does not match the IA request.",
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
                    "kind": "PROJECT_APPLICATION_DRAFT",
                    "source_ref": self.source_ref,
                    "source_version": PROJECT_APPLICATION_INTENT_PROFILE_VERSION,
                    "content_hash": str(self.binding["binding_hash"]),
                    "as_of": self.resolved_at,
                },
            ),
            budget_tokens=1024,
            estimated_used_tokens=128,
        )


def build_http_project_application_intent_activator(
    environ: Mapping[str, str],
) -> ProjectApplicationIntentActivator:
    return ProjectApplicationIntentActivator(
        build_default_eos_project_application_client(environ),
        build_default_oa_project_application_directory_client(environ),
    )


def _candidate_parameters(candidate: Mapping[str, Any]) -> dict[str, Any]:
    values = candidate.get("parameter_candidates")
    if not isinstance(values, list):
        raise _clarification(
            "Project 이름, PM, 기간, 통화, 예산 방식과 금액을 포함해 요청해 주세요."
        )
    parameters: dict[str, Any] = {}
    for item in values:
        if not isinstance(item, Mapping) or not isinstance(item.get("name"), str):
            raise _invalid("Project application parameter candidate is invalid.")
        name = str(item["name"])
        if name not in _BASE_PARAMETERS and _INDEXED_PARAMETER.fullmatch(name) is None:
            raise _clarification(
                "Project 신청 항목을 확인할 수 없습니다. Project 이름, PM, 기간과 예산을 구체적으로 입력해 주세요."
            )
        value = item.get("value")
        if isinstance(value, (Mapping, list, tuple, set, bool)):
            raise _invalid("Project application parameters must be scalar values.")
        if name in parameters:
            raise _invalid("Project application parameters must be unique.")
        parameters[name] = value
    required = {
        "purpose_type",
        "name",
        "project_manager_account",
        "start_date",
        "currency",
        "budget_mode",
        "budget_fiscal_year",
        "budget_effective_from",
        "budget_rationale",
    }
    if not required.issubset(parameters):
        raise _clarification(
            "Project 이름, 목적 유형, PM, 시작일, 통화와 초기 예산 정보를 모두 입력해 주세요."
        )
    return parameters


def _draft_command(
    parameters: Mapping[str, Any],
    *,
    tenant_id: str,
    work_intent_id: str,
    manager_id: str,
    members: list[dict[str, str]],
) -> dict[str, Any]:
    purpose = _choice("purpose_type", parameters["purpose_type"], _PURPOSE_TYPES)
    name = _text("name", parameters["name"], maximum=200)
    start = _date("start_date", parameters["start_date"])
    end = _optional_date("end_date", parameters.get("end_date"))
    if end is not None and end < start:
        raise _clarification("Project 종료일은 시작일보다 빠를 수 없습니다.")
    currency = _choice("currency", parameters["currency"], _CURRENCIES)
    overview = _optional_text("overview", parameters.get("overview"), maximum=4000)
    application_id = str(
        uuid5(
            NAMESPACE_URL,
            f"nex:ae:project-application:{tenant_id}:{work_intent_id}",
        )
    )
    return {
        "application_id": application_id,
        "purpose_type": purpose,
        "name": name,
        "project_manager_subject_id": manager_id,
        "initial_members": members,
        "start_date": start.isoformat(),
        "end_date": end.isoformat() if end is not None else None,
        "currency": currency,
        "overview": overview,
        "attachment_manifest": None,
        "budget_intent": _budget_intent(
            parameters,
            project_currency=currency,
            project_start=start,
            project_end=end,
        ),
    }


def _budget_intent(
    parameters: Mapping[str, Any],
    *,
    project_currency: str,
    project_start: date,
    project_end: date | None,
) -> dict[str, Any]:
    mode = _choice("budget_mode", parameters["budget_mode"], _BUDGET_MODES)
    fiscal_year = _integer("budget_fiscal_year", parameters["budget_fiscal_year"])
    effective_from = _date("budget_effective_from", parameters["budget_effective_from"])
    effective_until = _optional_date(
        "budget_effective_until", parameters.get("budget_effective_until")
    )
    if effective_from.year != fiscal_year or (
        effective_until is not None and effective_until.year != fiscal_year
    ):
        raise _clarification("초기 예산 기간은 선택한 회계연도 안에 있어야 합니다.")
    if effective_until is not None and effective_until < effective_from:
        raise _clarification("초기 예산 종료일은 시작일보다 빠를 수 없습니다.")
    if effective_from < project_start or (
        project_end is not None
        and (effective_until is None or effective_until > project_end)
    ):
        raise _clarification("초기 예산 기간은 Project 기간 안에 있어야 합니다.")
    rationale = _text("budget_rationale", parameters["budget_rationale"], maximum=2000)
    posting_policy = _optional_choice(
        "requested_posting_policy",
        parameters.get("requested_posting_policy"),
        _POSTING_POLICIES,
    )
    base: dict[str, Any] = {
        "schema_version": "eos_project_budget_intent.v1",
        "mode": mode,
        "requested_posting_policy": posting_policy,
        "fiscal_year": fiscal_year,
        "effective_from": effective_from.isoformat(),
        "effective_until": (
            effective_until.isoformat() if effective_until is not None else None
        ),
        "rationale": rationale,
    }
    if mode == "ROUGH":
        if "budget_total_amount" not in parameters:
            raise _clarification("개략 예산 총액을 입력해 주세요.")
        if _indexed_values(parameters, "budget_account_code"):
            raise _invalid("ROUGH Budget intent cannot include Account detail.")
        return {
            **base,
            "rough": {
                "currency": project_currency,
                "total_amount": _money(
                    "budget_total_amount",
                    parameters["budget_total_amount"],
                    allow_zero=True,
                ),
            },
            "account_lines": [],
        }
    if "budget_total_amount" in parameters:
        raise _invalid("ACCOUNT_DETAILED Budget intent cannot include a rough total.")
    codes = _indexed_values(parameters, "budget_account_code")
    amounts = _indexed_values(parameters, "budget_amount")
    rationales = _indexed_values(parameters, "budget_line_rationale")
    partitions = _indexed_values(parameters, "budget_partition_intent")
    if not codes or set(codes) != set(amounts) or set(codes) != set(rationales):
        raise _clarification(
            "상세 예산의 계정과목, 금액, 산정 근거를 같은 순서로 모두 입력해 주세요."
        )
    if partitions and not set(partitions).issubset(codes):
        raise _invalid("Budget partition parameters are not contiguous.")
    lines = []
    for index in sorted(codes):
        account_code = _text(f"budget_account_code_{index}", codes[index], maximum=64)
        if _ACCOUNT_CODE.fullmatch(account_code) is None:
            raise _clarification("회사 계정과목 코드를 정확히 입력해 주세요.")
        partition = (
            _choice(
                f"budget_partition_intent_{index}",
                partitions[index],
                _PARTITION_INTENTS,
            )
            if index in partitions
            else None
        )
        lines.append(
            {
                "line_no": index,
                "account_code": account_code,
                "currency": project_currency,
                "amount": _money(
                    f"budget_amount_{index}", amounts[index], allow_zero=False
                ),
                "partition_intent": partition,
                "effective_from": effective_from.isoformat(),
                "effective_until": (
                    effective_until.isoformat() if effective_until is not None else None
                ),
                "rationale": _text(
                    f"budget_line_rationale_{index}",
                    rationales[index],
                    maximum=1000,
                ),
            }
        )
    return {**base, "rough": None, "account_lines": lines}


def _members(
    parameters: Mapping[str, Any], *, directory: Sequence[Mapping[str, Any]]
) -> list[dict[str, str]]:
    accounts = _indexed_values(parameters, "member_account")
    roles = _indexed_values(parameters, "member_role")
    if set(roles) - set(accounts):
        raise _invalid("Project member roles do not match member accounts.")
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for index in sorted(accounts):
        subject_id = _resolve_subject(
            directory, accounts[index], field_name=f"Project member {index}"
        )
        if subject_id in seen:
            raise _clarification("동일한 Project 멤버를 중복해서 지정할 수 없습니다.")
        seen.add(subject_id)
        role = (
            _choice(f"member_role_{index}", roles[index], _MEMBER_ROLES)
            if index in roles
            else "MEMBER"
        )
        result.append({"subject_id": subject_id, "member_role": role})
    return result


def _resolve_subject(
    directory: Sequence[Mapping[str, Any]], value: object, *, field_name: str
) -> str:
    query = _normalized_identity(value)
    if not query:
        raise _clarification(f"{field_name} 계정 또는 이름을 입력해 주세요.")
    matches = [
        item
        for item in directory
        if query
        in {
            _normalized_identity(item["account_id"]),
            _normalized_identity(item["display_name"]),
        }
    ]
    if len(matches) != 1:
        raise _clarification(
            f"{field_name}을(를) 한 명으로 확인할 수 없습니다. 사번을 정확히 입력해 주세요."
        )
    return str(matches[0]["subject_id"])


def _draft_binding(
    application: Mapping[str, Any],
    *,
    command: Mapping[str, Any],
    tenant_id: str,
    principal_id: str,
) -> dict[str, Any]:
    payload = application.get("payload")
    request_code = application.get("project_request_code")
    if (
        application.get("tenant_id") != tenant_id
        or application.get("state") != "DRAFT"
        or application.get("applicant_subject_id") != principal_id
        or application.get("project_owner_subject_id") != principal_id
        or application.get("application_id") != command["application_id"]
        or not isinstance(request_code, str)
        or re.fullmatch(r"[A-Z0-9]{4}R[0-9]{6}", request_code) is None
        or not isinstance(payload, Mapping)
        or payload.get("name") != command["name"]
        or payload.get("project_manager_subject_id")
        != command["project_manager_subject_id"]
        or not isinstance(application.get("current_revision"), int)
        or not isinstance(application.get("version"), int)
    ):
        raise _invalid("EOS returned an inconsistent Project application draft.")
    budget = payload.get("budget_intent")
    if (
        not isinstance(budget, Mapping)
        or budget.get("mode") != command["budget_intent"]["mode"]
    ):
        raise _invalid("EOS returned an inconsistent Project Budget intent.")
    binding = {
        "schema_version": "ae.project_application_draft_binding.v1",
        "project_request_code": request_code,
        "application_state": "DRAFT",
        "application_revision": int(application["current_revision"]),
        "application_version": int(application["version"]),
        "budget_mode": str(budget["mode"]),
        "budget_intent_hash": str(budget.get("intent_hash") or ""),
        "review_route": "/projects/applications",
        "automatic_submission": False,
        "command_hash": semantic_sha256_hash_ref(dict(command)),
    }
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", binding["budget_intent_hash"]):
        raise _invalid("EOS returned an invalid Project Budget intent hash.")
    binding["binding_hash"] = semantic_sha256_hash_ref(binding)
    return binding


def _activate_work_intent(
    work_intent: Mapping[str, Any],
    *,
    candidate: Mapping[str, Any],
    binding: Mapping[str, Any],
    profile: ProjectApplicationIntentActivationProfile,
) -> dict[str, Any]:
    record = deepcopy(dict(work_intent))
    record.update(
        {
            "intent_label": profile.capability_id,
            "goal": "Create one reviewable Project application draft and stop before submission.",
            "work_class": "DOCUMENT",
            "required_capability_hints": ["AE.CHAT.COMPATIBILITY"],
            "parameter_candidates": deepcopy(
                list(candidate.get("parameter_candidates", []))
            ),
            "constraints": [
                {
                    "constraint_type": "EXPLICIT_USER_REVIEW_REQUIRED",
                    "description": (
                        "The Project application and Budget intent must remain DRAFT "
                        "until the owner explicitly reviews and submits them."
                    ),
                },
                {
                    "constraint_type": "NO_BUDGET_AUTHORITY_FROM_AI",
                    "description": (
                        "The draft and any PA assistance cannot approve Budget authority."
                    ),
                },
            ],
            "completion_criteria": [
                {
                    "criterion_id": "C1",
                    "description": (
                        "The owner-visible Project application draft is ready for review "
                        "without automatic submission."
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
            PROJECT_APPLICATION_DRAFT_BINDING_FIELD: deepcopy(dict(binding)),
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
        {"domain": "AE-PROJECT-APPLICATION-TRANSPORT-V1", "work_intent_id": identity}
    ).removeprefix("sha256:")
    return f"ae-project-application-{identity}", digest[:32]


def _indexed_values(parameters: Mapping[str, Any], prefix: str) -> dict[int, Any]:
    values: dict[int, Any] = {}
    for name, value in parameters.items():
        match = _INDEXED_PARAMETER.fullmatch(name)
        if match is not None and match.group(1) == prefix:
            values[int(match.group(2))] = value
    if values and sorted(values) != list(range(1, max(values) + 1)):
        raise _invalid(f"{prefix} parameters must use contiguous indexes.")
    return values


def _money(field_name: str, value: object, *, allow_zero: bool) -> str:
    try:
        supplied = Decimal(str(value))
        amount = supplied.quantize(_MONEY_QUANTUM)
    except (InvalidOperation, ValueError) as exc:
        raise _clarification(f"{field_name} 금액을 정확히 입력해 주세요.") from exc
    if (
        not amount.is_finite()
        or supplied != amount
        or amount > _MAX_MONEY
        or (amount < 0 if allow_zero else amount <= 0)
    ):
        raise _clarification(f"{field_name} 금액을 정확히 입력해 주세요.")
    return format(amount, "f")


def _integer(field_name: str, value: object) -> int:
    if isinstance(value, bool):
        raise _clarification(f"{field_name} 값을 정확히 입력해 주세요.")
    try:
        parsed = int(str(value))
    except (TypeError, ValueError) as exc:
        raise _clarification(f"{field_name} 값을 정확히 입력해 주세요.") from exc
    if not 2000 <= parsed <= 9999:
        raise _clarification(f"{field_name} 값을 정확히 입력해 주세요.")
    return parsed


def _date(field_name: str, value: object) -> date:
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise _clarification(
            f"{field_name} 날짜를 YYYY-MM-DD 형식으로 입력해 주세요."
        ) from exc


def _optional_date(field_name: str, value: object) -> date | None:
    if value in {None, ""}:
        return None
    return _date(field_name, value)


def _choice(field_name: str, value: object, choices: frozenset[str]) -> str:
    normalized = str(value or "").strip().upper()
    if normalized not in choices:
        raise _clarification(f"{field_name} 값을 정확히 입력해 주세요.")
    return normalized


def _optional_choice(
    field_name: str, value: object, choices: frozenset[str]
) -> str | None:
    if value in {None, ""}:
        return None
    return _choice(field_name, value, choices)


def _text(field_name: str, value: object, *, maximum: int) -> str:
    normalized = str(value or "").strip()
    if not normalized or len(normalized) > maximum:
        raise _clarification(f"{field_name} 값을 정확히 입력해 주세요.")
    return normalized


def _optional_text(field_name: str, value: object, *, maximum: int) -> str:
    if value in {None, ""}:
        return ""
    return _text(field_name, value, maximum=maximum)


def _normalized_identity(value: object) -> str:
    return " ".join(str(value or "").strip().casefold().split())


def _transport_error(
    exc: ProjectApplicationFacadeError,
) -> ProjectApplicationIntentActivationError:
    if exc.status_code in {400, 404, 409, 422}:
        return _clarification(
            "Project 신청 항목을 현재 회사·조직·예산 기준으로 확인할 수 없습니다. "
            "PM, 기간, 통화, 계정과목과 금액을 확인해 다시 요청해 주세요."
        )
    return ProjectApplicationIntentActivationError(
        "PROJECT_APPLICATION_UNAVAILABLE",
        "Project application service is unavailable.",
        retryable=exc.retryable or exc.status_code >= 500,
    )


def _clarification(detail: str) -> ProjectApplicationIntentActivationError:
    return ProjectApplicationIntentActivationError(
        "PROJECT_APPLICATION_CLARIFICATION_REQUIRED",
        detail,
        user_safe=True,
    )


def _invalid(detail: str) -> ProjectApplicationIntentActivationError:
    return ProjectApplicationIntentActivationError(
        "PROJECT_APPLICATION_INTENT_INVALID", detail
    )


__all__ = [
    "PROJECT_APPLICATION_DRAFT_BINDING_FIELD",
    "PROJECT_APPLICATION_DRAFT_OPERATION",
    "PROJECT_APPLICATION_INTENT_PROFILE_VERSION",
    "ProjectApplicationDraftContextResolver",
    "ProjectApplicationIntentActivationError",
    "ProjectApplicationIntentActivationProfile",
    "ProjectApplicationIntentActivationResult",
    "ProjectApplicationIntentActivator",
    "build_http_project_application_intent_activator",
]
