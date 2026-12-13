from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

APPROVAL_PROJECTION_SCHEMA_VERSION = "ae_user_approval_projection.v1"
_SOURCE_SCHEMA_VERSION = "wc_approval_gate_detail.v1"
_APPROVAL_DOMAINS = {"NSL_WRITE", "AGENT_FORMAL", "BUSINESS_FORMAL"}
_APPROVAL_STATES = {"PENDING", "APPROVED", "REJECTED", "EXPIRED", "CANCELLED"}
_PROTECTED_DISPLAY_MARKERS = {
    "access_token",
    "api_key",
    "authorization_header",
    "credential",
    "database_url",
    "password",
    "protected_request",
    "raw_payload",
    "raw_prompt",
    "service_token",
    "storage_path",
}


@dataclass(frozen=True)
class ApprovalProjectionError(ValueError):
    detail: str

    def __str__(self) -> str:
        return self.detail


def build_user_approval_projection(
    *,
    tenant_id: str,
    detail: Mapping[str, Any],
    accounting_document: Mapping[str, Any] | None = None,
    accounting_diagnostic_code: str | None = None,
    document_signoff_display: Mapping[str, Any] | None = None,
    project_application_display: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a display-safe projection without inferring absent business data."""

    admitted_tenant_id = _required_text(tenant_id, "tenant_id")
    if detail.get("schema_version") != _SOURCE_SCHEMA_VERSION:
        raise ApprovalProjectionError("Approval detail schema is invalid.")
    gate = detail.get("gate")
    if not isinstance(gate, Mapping):
        raise ApprovalProjectionError("Approval gate is invalid.")

    approval_domain = _required_text(gate.get("approval_domain"), "approval_domain")
    state = _required_text(gate.get("state"), "state")
    if approval_domain not in _APPROVAL_DOMAINS or state not in _APPROVAL_STATES:
        raise ApprovalProjectionError("Approval gate state is invalid.")

    project_id = _formal_project_id(gate, approval_domain)
    requested_at = _required_datetime(detail.get("created_at"), "created_at")
    summary_fields = _summary_projection_fields(gate.get("summary"))
    accounting_projection = (
        _accounting_document_projection(accounting_document)
        if accounting_document is not None
        else None
    )
    projected_fields = _authority_projection_fields(
        summary_fields=summary_fields,
        accounting_document=accounting_projection,
    )
    projection = {
        "schema_version": APPROVAL_PROJECTION_SCHEMA_VERSION,
        "tenant_id": admitted_tenant_id,
        "gate_id": _required_uuid(gate.get("gate_id"), "gate_id"),
        "approval_domain": approval_domain,
        "state": state,
        "title": _user_facing_title(
            gate.get("title"),
            approval_domain=approval_domain,
            summary_fields=summary_fields,
            accounting_document_available=(accounting_projection is not None),
            document_signoff_display=document_signoff_display,
        ),
        "summary": _user_facing_summary(
            gate.get("summary"),
            approval_domain=approval_domain,
            summary_fields=summary_fields,
            accounting_document_available=(
                accounting_document is not None
                or accounting_diagnostic_code is not None
            ),
            document_signoff_display=document_signoff_display,
        ),
        "expires_at": _optional_datetime(gate.get("expires_at"), "expires_at"),
        "approval_provider_type": _optional_text(gate.get("approval_provider_type")),
        "approval_target_ref": _optional_text(gate.get("approval_target_ref")),
        "business_operation_id": _optional_text(gate.get("business_operation_id")),
        "requester": {
            "status": (
                "AVAILABLE" if projected_fields["requester"] is not None else "OPEN"
            ),
            "display_name": projected_fields["requester"],
        },
        "requested_at": {
            "status": "AVAILABLE",
            "value": requested_at,
        },
        "project": {
            "id_status": "AVAILABLE" if project_id else "OPEN",
            "project_id": project_id,
            "display_status": (
                "AVAILABLE" if projected_fields["project"] is not None else "OPEN"
            ),
            "display_name": projected_fields["project"],
        },
        "amount": {
            "status": (
                "AVAILABLE" if projected_fields["amount"] is not None else "OPEN"
            ),
            "value": projected_fields["amount"],
            "currency": projected_fields["currency"],
        },
        "business_date": {
            "status": (
                "AVAILABLE" if projected_fields["business_date"] is not None else "OPEN"
            ),
            "value": projected_fields["business_date"],
        },
        "accounts": {
            "status": ("AVAILABLE" if projected_fields["accounts"] else "OPEN"),
            "items": projected_fields["accounts"],
        },
        "risk": {
            "status": "OPEN",
            "level": None,
            "explanation": None,
        },
        "line_items": {
            "status": ("AVAILABLE" if projected_fields["line_items"] else "OPEN"),
            "items": projected_fields["line_items"],
        },
        "metadata": {
            "source_contract": _SOURCE_SCHEMA_VERSION,
            "browser_join_required": False,
            "protected_fields_included": False,
        },
    }
    if accounting_projection is not None:
        projection["accounting_document"] = accounting_projection
    elif accounting_diagnostic_code is not None:
        projection["accounting_document"] = {
            "schema_version": "ae_accounting_document_projection.v1",
            "status": "UNAVAILABLE",
            "diagnostic_code": _required_text(
                accounting_diagnostic_code,
                "accounting_diagnostic_code",
            ),
            "header": None,
            "lines": [],
            "totals": None,
            "lineage": None,
        }
    if project_application_display is not None:
        projection["project_application"] = _project_application_projection(
            project_application_display,
            tenant_id=admitted_tenant_id,
        )
    return projection


def _summary_projection_fields(value: object) -> Mapping[str, Any]:
    admitted = _required_text(value, "summary")
    try:
        parsed = json.loads(admitted)
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, Mapping):
        return {}
    normalized = admitted.lower()
    if any(marker in normalized for marker in _PROTECTED_DISPLAY_MARKERS):
        raise ApprovalProjectionError("Approval summary is not display-safe.")
    return parsed


def _authority_projection_fields(
    *,
    summary_fields: Mapping[str, Any],
    accounting_document: Mapping[str, Any] | None,
) -> dict[str, Any]:
    requester = _optional_text(summary_fields.get("requester_subject_id"))
    project = None
    amount = None
    currency = None
    business_date = None
    accounts: list[dict[str, Any]] = []
    line_items: list[dict[str, Any]] = []

    if summary_fields.get("purpose") == "PROJECT_APPLICATION":
        request_code = _optional_text(summary_fields.get("project_request_code"))
        project_name = _optional_text(summary_fields.get("name"))
        project = (
            " · ".join(
                item for item in (request_code, project_name) if item is not None
            )
            or None
        )

    signoff = summary_fields.get("document_signoff")
    if isinstance(signoff, Mapping):
        project_codes = signoff.get("allowed_project_codes")
        if isinstance(project_codes, list):
            admitted_codes = [
                code
                for code in (_optional_text(item) for item in project_codes)
                if code
            ]
            if admitted_codes:
                project = ", ".join(admitted_codes)
        amount = _optional_amount(signoff.get("approved_amount"))
        currency = _optional_currency(signoff.get("approved_currency"))
        business_date = _optional_date(signoff.get("valid_from"))

    accounting_review = summary_fields.get("accounting_review")
    if isinstance(accounting_review, Mapping):
        amount = _optional_amount(accounting_review.get("functional_amount")) or amount
        currency = (
            _optional_currency(accounting_review.get("functional_currency")) or currency
        )
        business_date = (
            _optional_date(accounting_review.get("rate_reference_date"))
            or business_date
        )

    if accounting_document is not None:
        header = accounting_document.get("header")
        totals = accounting_document.get("totals")
        lines = accounting_document.get("lines")
        if isinstance(header, Mapping):
            requester = _optional_text(header.get("requester_subject_id")) or requester
            project = _optional_text(header.get("project_code")) or project
            currency = _optional_currency(header.get("currency")) or currency
            business_date = (
                _optional_date(header.get("recognition_date")) or business_date
            )
        if isinstance(totals, Mapping):
            amount = _optional_amount(totals.get("debit")) or amount
        if isinstance(lines, list):
            for line in lines:
                if not isinstance(line, Mapping):
                    continue
                account_code = _optional_text(line.get("account_code"))
                account_name = _optional_text(line.get("account_name"))
                if account_code:
                    accounts.append(
                        {"code": account_code, "display_name": account_name}
                    )
                debit = _optional_amount(line.get("debit"))
                credit = _optional_amount(line.get("credit"))
                line_amount = (
                    debit
                    if debit is not None and not _is_zero_amount(debit)
                    else credit
                )
                if account_code and line_amount and currency:
                    line_items.append(
                        {
                            "line_no": line.get("line_no"),
                            "description": _optional_text(line.get("description")),
                            "account_code": account_code,
                            "amount": line_amount,
                            "currency": currency,
                        }
                    )
    return {
        "requester": requester,
        "project": project,
        "amount": amount,
        "currency": currency if amount is not None else None,
        "business_date": business_date,
        "accounts": accounts,
        "line_items": line_items,
    }


def _user_facing_title(
    value: object,
    *,
    approval_domain: str,
    summary_fields: Mapping[str, Any],
    accounting_document_available: bool,
    document_signoff_display: Mapping[str, Any] | None,
) -> str:
    purpose = summary_fields.get("purpose")
    if purpose == "DOCUMENT_SIGNOFF":
        if document_signoff_display is not None:
            return _safe_display_text(
                document_signoff_display.get("title"), "document_signoff.title"
            )
        return "품의서 결재"
    if purpose == "ACCOUNTING_POSTING":
        return "전표 회계 승인"
    if purpose == "PROJECT_APPLICATION":
        return "Project 신청 결재"
    if accounting_document_available:
        return "전표 회계 승인"
    if approval_domain == "NSL_WRITE":
        if summary_fields.get("accounting_document_ref"):
            return "전표 등록 승인"
        return "보호된 업무 실행 승인"
    return _safe_display_text(value, "title")


def _optional_amount(value: object) -> str | None:
    if isinstance(value, bool):
        return None
    admitted = _optional_text(str(value)) if value is not None else None
    if admitted is None:
        return None
    try:
        number = Decimal(admitted)
    except InvalidOperation:
        return None
    return admitted if number.is_finite() and number >= 0 else None


def _is_zero_amount(value: str) -> bool:
    try:
        return Decimal(value).is_zero()
    except InvalidOperation:
        return False


def _optional_currency(value: object) -> str | None:
    admitted = _optional_text(value)
    if admitted is None:
        return None
    normalized = admitted.upper()
    return normalized if len(normalized) == 3 and normalized.isalpha() else None


def _optional_date(value: object) -> str | None:
    admitted = _optional_text(value)
    if admitted is None:
        return None
    candidate = admitted[:10]
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        return None
    return candidate


def _project_application_projection(
    value: Mapping[str, Any], *, tenant_id: str
) -> dict[str, Any]:
    if (
        value.get("schema_version")
        not in {
            "eos_project_application_review_display.v1",
            "eos_project_application_review_display.v2",
        }
        or value.get("tenant_id") != tenant_id
    ):
        raise ApprovalProjectionError("Project application display is invalid.")
    overview = value.get("overview")
    if not isinstance(overview, str) or len(overview) > 4000 or any(
        ord(character) < 32 and character not in "\n\r\t" for character in overview
    ):
        raise ApprovalProjectionError("Project application overview is invalid.")
    members = value.get("initial_members")
    if not isinstance(members, list) or not members:
        raise ApprovalProjectionError("Project application members are invalid.")
    attachments = value.get("attachments")
    currency = _optional_currency(value.get("currency"))
    if not isinstance(attachments, list) or currency is None:
        raise ApprovalProjectionError("Project application display is invalid.")
    projected_members = []
    for member in members:
        if not isinstance(member, Mapping):
            raise ApprovalProjectionError("Project application member is invalid.")
        projected_members.append(
            {
                "subject_id": _safe_display_text(
                    member.get("subject_id"), "project_application.member.subject_id"
                ),
                "member_role": _safe_display_text(
                    member.get("member_role"), "project_application.member.member_role"
                ),
            }
        )
    projection = {
        "schema_version": "ae_project_application_review_projection.v1",
        "project_request_code": _safe_display_text(
            value.get("project_request_code"), "project_application.project_request_code"
        ),
        "application_revision": _positive_integer(
            value.get("application_revision"), "project_application.application_revision"
        ),
        "application_state": _safe_display_text(
            value.get("application_state"), "project_application.application_state"
        ),
        "approval_state": _safe_display_text(
            value.get("approval_state"), "project_application.approval_state"
        ),
        "name": _safe_display_text(value.get("name"), "project_application.name"),
        "overview": overview,
        "purpose_type": _safe_display_text(
            value.get("purpose_type"), "project_application.purpose_type"
        ),
        "requester_subject_id": _safe_display_text(
            value.get("requester_subject_id"),
            "project_application.requester_subject_id",
        ),
        "project_owner_subject_id": _safe_display_text(
            value.get("project_owner_subject_id"),
            "project_application.project_owner_subject_id",
        ),
        "project_manager_subject_id": _safe_display_text(
            value.get("project_manager_subject_id"),
            "project_application.project_manager_subject_id",
        ),
        "company_id": _safe_display_text(
            value.get("company_id"), "project_application.company_id"
        ),
        "nvt_project_id": _optional_text(value.get("nvt_project_id")),
        "start_date": _optional_date(value.get("start_date")),
        "end_date": _optional_date(value.get("end_date")),
        "currency": currency,
        "initial_members": projected_members,
        "reference_subject_ids": _project_reference_subject_ids(
            value.get("reference_subject_ids", [])
        ),
        "attachment_count": len(attachments),
    }
    budget_intent = value.get("budget_intent")
    if value.get("schema_version") == "eos_project_application_review_display.v2":
        projection["budget_intent"] = _project_budget_intent_projection(
            budget_intent
        )
    elif budget_intent is not None:
        raise ApprovalProjectionError("Legacy Project application has Budget intent.")
    return projection


def _project_reference_subject_ids(value: object) -> list[str]:
    if (
        not isinstance(value, list)
        or len(value) > 5
        or any(not isinstance(item, str) for item in value)
        or len(set(value)) != len(value)
    ):
        raise ApprovalProjectionError("Project application references are invalid.")
    return [
        _safe_display_text(item, "project_application.reference_subject_id")
        for item in value
    ]


def _project_budget_intent_projection(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping) or value.get("schema_version") != (
        "eos_project_budget_intent.v1"
    ):
        raise ApprovalProjectionError("Project Budget intent is invalid.")
    mode = value.get("mode")
    context_kind = value.get("context_kind")
    lines = value.get("account_lines")
    if (
        mode not in {"ROUGH", "ACCOUNT_DETAILED"}
        or context_kind not in {"ANNUAL_MOTHER", "CHILD_PROJECT"}
        or not isinstance(lines, list)
    ):
        raise ApprovalProjectionError("Project Budget intent is invalid.")
    projected_lines: list[dict[str, Any]] = []
    for line in lines:
        if not isinstance(line, Mapping):
            raise ApprovalProjectionError("Project Budget line is invalid.")
        currency = _optional_currency(line.get("currency"))
        effective_from = _optional_date(line.get("effective_from"))
        if currency is None or effective_from is None:
            raise ApprovalProjectionError("Project Budget line is invalid.")
        projected_lines.append(
            {
                "line_no": _positive_integer(
                    line.get("line_no"), "project_budget.line_no"
                ),
                "account_code": _safe_display_text(
                    line.get("account_code"), "project_budget.account_code"
                ),
                "currency": currency,
                "amount": _safe_display_text(
                    line.get("amount"), "project_budget.amount"
                ),
                "effective_from": effective_from,
                "effective_until": _optional_date(line.get("effective_until")),
                "rationale": _safe_display_text(
                    line.get("rationale"), "project_budget.rationale"
                ),
                "partition_intent": _optional_text(line.get("partition_intent")),
            }
        )
    rough = value.get("rough")
    projected_rough = None
    if rough is not None:
        if not isinstance(rough, Mapping):
            raise ApprovalProjectionError("Project ROUGH Budget is invalid.")
        currency = _optional_currency(rough.get("currency"))
        if currency is None:
            raise ApprovalProjectionError("Project ROUGH Budget is invalid.")
        projected_rough = {
            "currency": currency,
            "total_amount": _safe_display_text(
                rough.get("total_amount"), "project_budget.total_amount"
            ),
        }
    if (mode == "ROUGH") != (projected_rough is not None) or (
        mode == "ROUGH" and projected_lines
    ) or (mode == "ACCOUNT_DETAILED" and not projected_lines):
        raise ApprovalProjectionError("Project Budget mode is inconsistent.")
    effective_from = _optional_date(value.get("effective_from"))
    if effective_from is None:
        raise ApprovalProjectionError("Project Budget effective period is invalid.")
    return {
        "schema_version": "ae_project_budget_intent.v1",
        "mode": mode,
        "context_kind": context_kind,
        "requested_posting_policy": _optional_text(
            value.get("requested_posting_policy")
        ),
        "fiscal_year": _positive_integer(
            value.get("fiscal_year"), "project_budget.fiscal_year"
        ),
        "effective_from": effective_from,
        "effective_until": _optional_date(value.get("effective_until")),
        "rationale": _safe_display_text(
            value.get("rationale"), "project_budget.rationale"
        ),
        "rough": projected_rough,
        "account_lines": projected_lines,
    }


def _positive_integer(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ApprovalProjectionError(f"Approval {field} is invalid.")
    return value


def _accounting_document_projection(value: Mapping[str, Any]) -> dict[str, Any]:
    if value.get("schema_version") != "eos_accounting_document_projection.v1":
        raise ApprovalProjectionError("Accounting document schema is invalid.")
    lines = value.get("lines")
    totals = value.get("totals")
    if not isinstance(lines, list) or not lines or not isinstance(totals, Mapping):
        raise ApprovalProjectionError("Accounting document content is invalid.")
    admitted_lines = []
    for line in lines:
        if not isinstance(line, Mapping):
            raise ApprovalProjectionError("Accounting document line is invalid.")
        line_no = line.get("line_no")
        if isinstance(line_no, bool) or not isinstance(line_no, int) or line_no < 1:
            raise ApprovalProjectionError("Accounting document line number is invalid.")
        admitted_lines.append(
            {
                "line_no": line_no,
                "account_code": _required_text(
                    line.get("account_code"), "account_code"
                ),
                "account_name": _safe_display_text(
                    line.get("account_name"), "account_name"
                ),
                "description": (
                    None
                    if line.get("description") is None
                    else _safe_display_text(line.get("description"), "description")
                ),
                "debit": _required_text(line.get("debit"), "debit"),
                "credit": _required_text(line.get("credit"), "credit"),
                "currency": _required_text(line.get("currency"), "currency"),
            }
        )
    balanced = totals.get("balanced")
    if not isinstance(balanced, bool):
        raise ApprovalProjectionError("Accounting document balance is invalid.")
    return {
        "schema_version": "ae_accounting_document_projection.v1",
        "status": "AVAILABLE",
        "diagnostic_code": None,
        "header": {
            "project_code": _required_text(value.get("project_code"), "project_code"),
            "company_id": _required_text(value.get("company_id"), "company_id"),
            "approved_document_ref": _required_text(
                value.get("approved_document_ref"), "approved_document_ref"
            ),
            "recognition_date": _required_text(
                value.get("recognition_date"), "recognition_date"
            ),
            "currency": _required_text(value.get("currency"), "currency"),
            "requester_subject_id": _required_text(
                value.get("requester_subject_id"), "requester_subject_id"
            ),
        },
        "lines": admitted_lines,
        "totals": {
            "debit": _required_text(totals.get("debit"), "debit_total"),
            "credit": _required_text(totals.get("credit"), "credit_total"),
            "difference": _required_text(totals.get("difference"), "difference"),
            "balanced": balanced,
        },
        "lineage": {
            "candidate_id": _required_uuid(value.get("candidate_id"), "candidate_id"),
            "candidate_revision": _positive_int(
                value.get("candidate_revision"), "candidate_revision"
            ),
            "candidate_hash": _required_text(
                value.get("candidate_hash"), "candidate_hash"
            ),
            "approval_case_id": _optional_text(value.get("approval_case_id")),
        },
    }


def _formal_project_id(gate: Mapping[str, Any], approval_domain: str) -> str | None:
    if approval_domain != "BUSINESS_FORMAL":
        return None
    formal = gate.get("formal_approval")
    if not isinstance(formal, Mapping):
        raise ApprovalProjectionError("Business formal approval is invalid.")
    return _optional_text(formal.get("project_id"))


def _required_text(value: object, field: str) -> str:
    admitted = _optional_text(value)
    if admitted is None:
        raise ApprovalProjectionError(f"Approval {field} is invalid.")
    return admitted


def _safe_display_text(value: object, field: str) -> str:
    admitted = _required_text(value, field)
    normalized = admitted.lower()
    if any(marker in normalized for marker in _PROTECTED_DISPLAY_MARKERS):
        raise ApprovalProjectionError(f"Approval {field} is not display-safe.")
    return admitted


def _user_facing_summary(
    value: object,
    *,
    approval_domain: str,
    summary_fields: Mapping[str, Any],
    accounting_document_available: bool,
    document_signoff_display: Mapping[str, Any] | None,
) -> str:
    if summary_fields.get("purpose") == "DOCUMENT_SIGNOFF":
        if document_signoff_display is not None:
            content = _safe_display_text(
                document_signoff_display.get("content"),
                "document_signoff.content",
            )
            if len(content) > 16002:
                raise ApprovalProjectionError(
                    "Approval document_signoff.content is not display-safe."
                )
            return content
        return "품의 내용을 검토해 주세요."
    if summary_fields.get("purpose") == "PROJECT_APPLICATION":
        request_code = _safe_display_text(
            summary_fields.get("project_request_code"), "project_request_code"
        )
        name = _safe_display_text(summary_fields.get("name"), "project_name")
        return f"{name} Project 신청을 검토해 주세요. (신청코드 {request_code})"
    if accounting_document_available:
        return "전표의 계정과목과 차대변 금액을 검토해 주세요."
    admitted = _required_text(value, "summary")
    try:
        structured = json.loads(admitted)
    except (TypeError, ValueError):
        structured = None
    if isinstance(structured, (Mapping, list)):
        normalized = admitted.lower()
        if any(marker in normalized for marker in _PROTECTED_DISPLAY_MARKERS):
            raise ApprovalProjectionError("Approval summary is not display-safe.")
        return {
            "NSL_WRITE": "보호된 업무 실행 요청입니다.",
            "AGENT_FORMAL": "Agent 공식 작업 요청입니다.",
            "BUSINESS_FORMAL": "업무 결재 요청입니다.",
        }[approval_domain]
    admitted = _safe_display_text(admitted, "summary")
    if len(admitted) > 500 or any(ord(character) < 32 for character in admitted):
        raise ApprovalProjectionError("Approval summary is not display-safe.")
    return admitted


def _required_uuid(value: object, field: str) -> str:
    admitted = _required_text(value, field)
    try:
        parsed = UUID(admitted)
    except ValueError as exc:
        raise ApprovalProjectionError(f"Approval {field} is invalid.") from exc
    if str(parsed) != admitted.lower():
        raise ApprovalProjectionError(f"Approval {field} is invalid.")
    return admitted


def _required_datetime(value: object, field: str) -> str:
    admitted = _required_text(value, field)
    try:
        parsed = datetime.fromisoformat(admitted.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ApprovalProjectionError(f"Approval {field} is invalid.") from exc
    if parsed.tzinfo is None:
        raise ApprovalProjectionError(f"Approval {field} is invalid.")
    return admitted


def _optional_datetime(value: object, field: str) -> str | None:
    if value is None:
        return None
    return _required_datetime(value, field)


def _optional_text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    return normalized or None


def _positive_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ApprovalProjectionError(f"Approval {field} is invalid.")
    return value
