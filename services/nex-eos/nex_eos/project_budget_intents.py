from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from nex_runtime.semantic_hashes import (
    semantic_sha256_hash_ref,
    validate_hash_ref,
)

PROJECT_BUDGET_INTENT_SCHEMA_VERSION = "eos_project_budget_intent.v1"
PROJECT_APPLICATION_DRAFT_V3_SCHEMA_VERSION = "eos_project_application_draft.v3"
PROJECT_INITIAL_BUDGET_APPROVAL_SCHEMA_VERSION = (
    "eos_project_initial_budget_composite_approval.v1"
)
PROJECT_BUDGET_INTENT_HASH_DOMAIN = "EOS-PROJECT-BUDGET-INTENT-V1"
PROJECT_INITIAL_BUDGET_APPROVAL_HASH_DOMAIN = (
    "EOS-PROJECT-INITIAL-BUDGET-APPROVAL-V1"
)
PROJECT_INITIAL_BUDGET_FINANCE_SCOPE = "finance:budget:approve"
PROJECT_BUDGET_EXPERT_ADVISORY_SCHEMA_VERSION = (
    "eos_project_budget_expert_advisory.v1"
)
PROJECT_BUDGET_EXPERT_ADVISORY_HASH_DOMAIN = (
    "EOS-PROJECT-BUDGET-EXPERT-ADVISORY-V1"
)

PROJECT_BUDGET_INTENT_MODES = frozenset({"ROUGH", "ACCOUNT_DETAILED"})
PROJECT_BUDGET_CONTEXT_KINDS = frozenset({"ANNUAL_MOTHER", "CHILD_PROJECT"})
PROJECT_BUDGET_POSTING_POLICIES = frozenset({"CHILD_ONLY", "MOTHER_AND_CHILD"})
PROJECT_BUDGET_PARTITION_INTENTS = frozenset(
    {"MOTHER_DIRECT", "UNALLOCATED_POOL"}
)
PROJECT_BUDGET_EXPERT_ADVISORY_POLICIES = frozenset(
    {"DISABLED", "OPTIONAL", "REQUIRED"}
)
PROJECT_BUDGET_EXPERT_RECOMMENDATIONS = frozenset(
    {"SUPPORT", "REVISE", "ESCALATE"}
)

_ACCOUNT_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_MONEY_QUANTUM = Decimal("0.0001")
_MAX_MONEY = Decimal("9999999999999999.9999")
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}$")
_INTENT_FIELDS = frozenset(
    {
        "schema_version",
        "mode",
        "context_kind",
        "requested_posting_policy",
        "fiscal_year",
        "effective_from",
        "effective_until",
        "rationale",
        "rough",
        "account_lines",
        "intent_hash",
    }
)
_BUSINESS_INPUT_FIELDS = _INTENT_FIELDS - {"context_kind", "intent_hash"}


class EosProjectBudgetIntentError(ValueError):
    def __init__(self, error_code: str, detail: str) -> None:
        self.error_code = error_code
        self.detail = detail
        super().__init__(detail)


def normalize_project_budget_intent(value: Mapping[str, Any]) -> dict[str, Any]:
    supplied = _mapping("budget_intent", value)
    unknown = set(supplied) - _INTENT_FIELDS
    required = _INTENT_FIELDS - {"intent_hash"}
    missing = required - set(supplied)
    if unknown or missing:
        raise _invalid("ProjectBudgetIntent fields are invalid")
    if supplied.get("schema_version") != PROJECT_BUDGET_INTENT_SCHEMA_VERSION:
        raise _invalid("ProjectBudgetIntent schema_version is unsupported")

    mode = _choice("mode", supplied.get("mode"), PROJECT_BUDGET_INTENT_MODES)
    context_kind = _choice(
        "context_kind",
        supplied.get("context_kind"),
        PROJECT_BUDGET_CONTEXT_KINDS,
    )
    posting_policy = _optional_choice(
        "requested_posting_policy",
        supplied.get("requested_posting_policy"),
        PROJECT_BUDGET_POSTING_POLICIES,
    )
    if context_kind == "CHILD_PROJECT" and posting_policy is not None:
        raise _invalid("Child Project Budget intent cannot request a posting policy")

    fiscal_year = _integer("fiscal_year", supplied.get("fiscal_year"))
    if not 2000 <= fiscal_year <= 9999:
        raise _invalid("fiscal_year must be between 2000 and 9999")
    effective_from = _date("effective_from", supplied.get("effective_from"))
    effective_until = _optional_date(
        "effective_until", supplied.get("effective_until")
    )
    if effective_until is not None and effective_until < effective_from:
        raise _invalid("effective_until must not precede effective_from")
    if effective_from.year != fiscal_year:
        raise _invalid("effective_from must belong to fiscal_year")
    if effective_until is not None and effective_until.year != fiscal_year:
        raise _invalid("effective_until must belong to fiscal_year")
    rationale = _text("rationale", supplied.get("rationale"), 2000)

    if mode == "ROUGH":
        rough = _rough(supplied.get("rough"))
        account_lines = _empty_account_lines(supplied.get("account_lines"))
    else:
        if supplied.get("rough") is not None:
            raise _invalid("ACCOUNT_DETAILED intent cannot include rough values")
        rough = None
        account_lines = _account_lines(
            supplied.get("account_lines"),
            context_kind=context_kind,
            posting_policy=posting_policy,
            intent_from=effective_from,
            intent_until=effective_until,
        )

    canonical = {
        "schema_version": PROJECT_BUDGET_INTENT_SCHEMA_VERSION,
        "mode": mode,
        "context_kind": context_kind,
        "requested_posting_policy": posting_policy,
        "fiscal_year": fiscal_year,
        "effective_from": effective_from.isoformat(),
        "effective_until": (
            effective_until.isoformat() if effective_until is not None else None
        ),
        "rationale": rationale,
        "rough": rough,
        "account_lines": account_lines,
    }
    expected_hash = project_budget_intent_hash(canonical)
    supplied_hash = supplied.get("intent_hash")
    if supplied_hash is not None:
        try:
            admitted_hash = validate_hash_ref(supplied_hash)
        except ValueError as exc:
            raise _invalid("intent_hash must be a lowercase SHA-256 hash reference") from exc
        if admitted_hash != expected_hash:
            raise _invalid("intent_hash does not match ProjectBudgetIntent semantics")
    return {**canonical, "intent_hash": expected_hash}


def project_budget_intent_hash(value: Mapping[str, Any]) -> str:
    semantic = dict(value)
    semantic.pop("intent_hash", None)
    return semantic_sha256_hash_ref(
        {"domain": PROJECT_BUDGET_INTENT_HASH_DOMAIN, "intent": semantic}
    )


def authority_bind_project_budget_intent(
    value: Mapping[str, Any], *, context_kind: str
) -> dict[str, Any]:
    supplied = _mapping("budget_intent", value)
    if set(supplied) != _BUSINESS_INPUT_FIELDS:
        raise _invalid(
            "ProjectBudgetIntent business input must not contain authority fields"
        )
    return normalize_project_budget_intent(
        {**supplied, "context_kind": context_kind}
    )


def bind_project_budget_intent_to_application(
    application_payload: Mapping[str, Any],
    budget_intent: Mapping[str, Any],
) -> dict[str, Any]:
    payload = _mapping("application_payload", application_payload)
    if payload.get("schema_version") not in {
        "eos_project_application_draft.v1",
        "eos_project_application_draft.v2",
        PROJECT_APPLICATION_DRAFT_V3_SCHEMA_VERSION,
    }:
        raise _invalid("Project application schema_version is unsupported")
    canonical = normalize_project_budget_intent(budget_intent)
    _require_intent_inside_project_period(payload, canonical)
    result = dict(payload)
    result["schema_version"] = PROJECT_APPLICATION_DRAFT_V3_SCHEMA_VERSION
    result["budget_intent"] = canonical
    return result


def project_budget_intent_from_application(
    application_payload: Mapping[str, Any],
) -> dict[str, Any] | None:
    payload = _mapping("application_payload", application_payload)
    schema_version = payload.get("schema_version")
    if schema_version in {
        "eos_project_application_draft.v1",
        "eos_project_application_draft.v2",
    }:
        return None
    if schema_version != PROJECT_APPLICATION_DRAFT_V3_SCHEMA_VERSION:
        raise _invalid("Project application schema_version is unsupported")
    value = payload.get("budget_intent")
    if not isinstance(value, Mapping):
        raise _invalid("v3 Project application requires budget_intent")
    canonical = normalize_project_budget_intent(value)
    _require_intent_inside_project_period(payload, canonical)
    return canonical


def project_initial_budget_approval_contract(
    *,
    application_revision_hash: str,
    budget_intent: Mapping[str, Any],
    expert_advisory_policy: str = "OPTIONAL",
) -> dict[str, Any]:
    try:
        revision_hash = validate_hash_ref(application_revision_hash)
    except ValueError as exc:
        raise _invalid(
            "application_revision_hash must be a lowercase SHA-256 hash reference"
        ) from exc
    canonical = normalize_project_budget_intent(budget_intent)
    expert_policy = _choice(
        "expert_advisory_policy",
        expert_advisory_policy,
        PROJECT_BUDGET_EXPERT_ADVISORY_POLICIES,
    )
    positive = _has_positive_initial_budget(canonical)
    authorities = [{"kind": "PROJECT_COMMITTEE", "human_required": True}]
    if positive:
        authorities.append(
            {
                "kind": "FINANCE_REVIEW",
                "human_required": True,
                "required_scope": PROJECT_INITIAL_BUDGET_FINANCE_SCOPE,
            }
        )
    if expert_policy != "DISABLED":
        authorities.append(
            {
                "kind": "EXPERT_ADVISORY",
                "human_required": False,
                "required": expert_policy == "REQUIRED",
            }
        )

    if not positive:
        finalization_mode = "PROJECT_ONLY"
    elif canonical["mode"] == "ACCOUNT_DETAILED":
        finalization_mode = "ATOMIC_PROJECT_AND_INITIAL_BUDGET"
    else:
        finalization_mode = "PROJECT_WITH_BUDGET_DETAIL_REQUIRED"
    semantic = {
        "schema_version": PROJECT_INITIAL_BUDGET_APPROVAL_SCHEMA_VERSION,
        "application_revision_hash": revision_hash,
        "budget_intent_hash": canonical["intent_hash"],
        "budget_mode": canonical["mode"],
        "positive_initial_budget": positive,
        "finance_stage_required": positive,
        "expert_advisory_policy": expert_policy,
        "required_authorities": authorities,
        "finalization_mode": finalization_mode,
    }
    return {
        **semantic,
        "approval_contract_hash": semantic_sha256_hash_ref(
            {
                "domain": PROJECT_INITIAL_BUDGET_APPROVAL_HASH_DOMAIN,
                "contract": semantic,
            }
        ),
    }


def normalize_project_budget_expert_advisory(
    value: Mapping[str, Any],
    *,
    application_revision_hash: str,
    budget_intent_hash: str,
    effective_at: datetime,
) -> dict[str, Any]:
    supplied = _mapping("expert_advisory_evidence", value)
    expected_fields = {
        "schema_version",
        "evidence_ref",
        "application_revision_hash",
        "budget_intent_hash",
        "recommendation",
        "summary",
        "generated_by_agent_ref",
        "created_at",
        "expires_at",
        "evidence_hash",
    }
    if set(supplied) != expected_fields:
        raise _invalid("Expert advisory evidence fields are invalid")
    if supplied.get("schema_version") != PROJECT_BUDGET_EXPERT_ADVISORY_SCHEMA_VERSION:
        raise _invalid("Expert advisory evidence schema_version is unsupported")
    expected_revision_hash = _hash_ref(
        "application_revision_hash", application_revision_hash
    )
    expected_intent_hash = _hash_ref("budget_intent_hash", budget_intent_hash)
    if _hash_ref(
        "application_revision_hash", supplied.get("application_revision_hash")
    ) != expected_revision_hash:
        raise _invalid("Expert advisory application revision hash differs")
    if _hash_ref(
        "budget_intent_hash", supplied.get("budget_intent_hash")
    ) != expected_intent_hash:
        raise _invalid("Expert advisory Budget intent hash differs")
    created_at = _datetime("created_at", supplied.get("created_at"))
    expires_at = _datetime("expires_at", supplied.get("expires_at"))
    now = _aware_datetime("effective_at", effective_at)
    if expires_at <= created_at:
        raise _invalid("Expert advisory expiry must follow creation")
    if created_at > now or expires_at <= now:
        raise _invalid("Expert advisory evidence is not currently fresh")
    semantic = {
        "schema_version": PROJECT_BUDGET_EXPERT_ADVISORY_SCHEMA_VERSION,
        "evidence_ref": _scoped_id(
            "evidence_ref", supplied.get("evidence_ref")
        ),
        "application_revision_hash": expected_revision_hash,
        "budget_intent_hash": expected_intent_hash,
        "recommendation": _choice(
            "recommendation",
            supplied.get("recommendation"),
            PROJECT_BUDGET_EXPERT_RECOMMENDATIONS,
        ),
        "summary": _text("summary", supplied.get("summary"), 4000),
        "generated_by_agent_ref": _scoped_id(
            "generated_by_agent_ref", supplied.get("generated_by_agent_ref")
        ),
        "created_at": created_at.isoformat(),
        "expires_at": expires_at.isoformat(),
    }
    expected_hash = semantic_sha256_hash_ref(
        {
            "domain": PROJECT_BUDGET_EXPERT_ADVISORY_HASH_DOMAIN,
            "evidence": semantic,
        }
    )
    if _hash_ref("evidence_hash", supplied.get("evidence_hash")) != expected_hash:
        raise _invalid("Expert advisory evidence hash differs")
    return {**semantic, "evidence_hash": expected_hash}


def project_budget_expert_advisory_hash(value: Mapping[str, Any]) -> str:
    semantic = dict(value)
    semantic.pop("evidence_hash", None)
    return semantic_sha256_hash_ref(
        {
            "domain": PROJECT_BUDGET_EXPERT_ADVISORY_HASH_DOMAIN,
            "evidence": semantic,
        }
    )


def _rough(value: object) -> dict[str, str]:
    supplied = _mapping("rough", value)
    if set(supplied) != {"currency", "total_amount"}:
        raise _invalid("ROUGH intent requires currency and total_amount")
    return {
        "currency": _currency(supplied.get("currency")),
        "total_amount": _money(
            "rough.total_amount", supplied.get("total_amount"), allow_zero=True
        ),
    }


def _empty_account_lines(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)) or value:
        raise _invalid("ROUGH intent account_lines must be an empty array")
    return []


def _account_lines(
    value: object,
    *,
    context_kind: str,
    posting_policy: str | None,
    intent_from: date,
    intent_until: date | None,
) -> list[dict[str, Any]]:
    if (
        not isinstance(value, Sequence)
        or isinstance(value, (str, bytes))
        or not 1 <= len(value) <= 500
    ):
        raise _invalid("ACCOUNT_DETAILED intent requires 1 to 500 account lines")
    normalized: list[dict[str, Any]] = []
    duplicate_keys: set[tuple[str, str, str, str | None]] = set()
    for index, raw in enumerate(value, start=1):
        supplied = _mapping("account_line", raw)
        expected_fields = {
            "line_no",
            "account_code",
            "currency",
            "amount",
            "partition_intent",
            "effective_from",
            "effective_until",
            "rationale",
        }
        if set(supplied) != expected_fields:
            raise _invalid("Project Budget account line fields are invalid")
        line_no = _integer("line_no", supplied.get("line_no"))
        if line_no != index:
            raise _invalid("Project Budget account line numbers must be contiguous")
        account_code = _account_code(supplied.get("account_code"))
        currency = _currency(supplied.get("currency"))
        line_from = _date("account_line.effective_from", supplied.get("effective_from"))
        line_until = _optional_date(
            "account_line.effective_until", supplied.get("effective_until")
        )
        if line_until is not None and line_until < line_from:
            raise _invalid("Account line effective_until precedes effective_from")
        if line_from < intent_from or (
            intent_until is not None
            and (line_until is None or line_until > intent_until)
        ):
            raise _invalid("Account line period must be inside Budget intent period")
        partition = _partition_intent(
            supplied.get("partition_intent"),
            context_kind=context_kind,
            posting_policy=posting_policy,
        )
        duplicate_key = (
            account_code,
            currency,
            line_from.isoformat(),
            line_until.isoformat() if line_until is not None else None,
        )
        if duplicate_key in duplicate_keys:
            raise _invalid("Project Budget account lines contain a duplicate")
        duplicate_keys.add(duplicate_key)
        normalized.append(
            {
                "line_no": line_no,
                "account_code": account_code,
                "currency": currency,
                "amount": _money("account_line.amount", supplied.get("amount")),
                "partition_intent": partition,
                "effective_from": line_from.isoformat(),
                "effective_until": (
                    line_until.isoformat() if line_until is not None else None
                ),
                "rationale": _text(
                    "account_line.rationale", supplied.get("rationale"), 1000
                ),
            }
        )
    return normalized


def _partition_intent(
    value: object, *, context_kind: str, posting_policy: str | None
) -> str | None:
    if context_kind == "CHILD_PROJECT":
        if value is not None:
            raise _invalid("Child Project account line cannot choose a partition")
        return None
    partition = "UNALLOCATED_POOL" if value is None else _choice(
        "partition_intent", value, PROJECT_BUDGET_PARTITION_INTENTS
    )
    if partition == "MOTHER_DIRECT" and posting_policy != "MOTHER_AND_CHILD":
        raise _invalid("MOTHER_DIRECT requires MOTHER_AND_CHILD posting policy")
    return partition


def _require_intent_inside_project_period(
    application_payload: Mapping[str, Any], budget_intent: Mapping[str, Any]
) -> None:
    project_from = _optional_date("start_date", application_payload.get("start_date"))
    project_until = _optional_date("end_date", application_payload.get("end_date"))
    intent_from = _date("effective_from", budget_intent.get("effective_from"))
    intent_until = _optional_date(
        "effective_until", budget_intent.get("effective_until")
    )
    if project_from is not None and intent_from < project_from:
        raise _invalid("Budget intent period must be inside Project period")
    if project_until is not None and (
        intent_until is None or intent_until > project_until
    ):
        raise _invalid("Budget intent period must be inside Project period")


def _has_positive_initial_budget(value: Mapping[str, Any]) -> bool:
    if value["mode"] == "ROUGH":
        return Decimal(value["rough"]["total_amount"]) > 0
    return any(Decimal(line["amount"]) > 0 for line in value["account_lines"])


def _mapping(field_name: str, value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid(f"{field_name} must be an object")
    return dict(value)


def _choice(field_name: str, value: object, choices: frozenset[str]) -> str:
    if not isinstance(value, str) or value not in choices:
        raise _invalid(f"{field_name} must be one of {', '.join(sorted(choices))}")
    return value


def _optional_choice(
    field_name: str, value: object, choices: frozenset[str]
) -> str | None:
    if value is None:
        return None
    return _choice(field_name, value, choices)


def _integer(field_name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid(f"{field_name} must be an integer")
    return value


def _date(field_name: str, value: object) -> date:
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise _invalid(f"{field_name} must be an ISO date")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise _invalid(f"{field_name} must be an ISO date") from exc


def _optional_date(field_name: str, value: object) -> date | None:
    if value is None:
        return None
    return _date(field_name, value)


def _text(field_name: str, value: object, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise _invalid(f"{field_name} must contain 1 to {maximum} characters")
    return value.strip()


def _scoped_id(field_name: str, value: object) -> str:
    if not isinstance(value, str) or _SCOPED_ID.fullmatch(value) is None:
        raise _invalid(f"{field_name} is invalid")
    return value


def _hash_ref(field_name: str, value: object) -> str:
    try:
        return validate_hash_ref(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(f"{field_name} must be a lowercase SHA-256 hash reference") from exc


def _datetime(field_name: str, value: object) -> datetime:
    if not isinstance(value, str):
        raise _invalid(f"{field_name} must be an ISO datetime")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise _invalid(f"{field_name} must be an ISO datetime") from exc
    return _aware_datetime(field_name, parsed)


def _aware_datetime(field_name: str, value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid(f"{field_name} must be timezone-aware")
    return value.astimezone(UTC)


def _currency(value: object) -> str:
    if not isinstance(value, str) or _CURRENCY.fullmatch(value) is None:
        raise _invalid("currency must be a three-letter uppercase code")
    return value


def _account_code(value: object) -> str:
    if not isinstance(value, str) or _ACCOUNT_CODE.fullmatch(value) is None:
        raise _invalid("account_code is invalid")
    return value


def _money(field_name: str, value: object, *, allow_zero: bool = False) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise _invalid(f"{field_name} must be a canonical decimal value")
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise _invalid(f"{field_name} must be a canonical decimal value") from exc
    if not amount.is_finite() or amount > _MAX_MONEY:
        raise _invalid(f"{field_name} is outside the supported range")
    if amount < 0 or (amount == 0 and not allow_zero):
        comparator = "non-negative" if allow_zero else "positive"
        raise _invalid(f"{field_name} must be {comparator}")
    quantized = amount.quantize(_MONEY_QUANTUM)
    if quantized != amount:
        raise _invalid(f"{field_name} supports at most four decimal places")
    return format(quantized, ".4f")


def _invalid(detail: str) -> EosProjectBudgetIntentError:
    return EosProjectBudgetIntentError("EOS_PROJECT_BUDGET_INTENT_INVALID", detail)
