from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION = "ae_business_result_summary.v1"
VOUCHER_DRAFT_RESULT_TYPE = "FINANCE.VOUCHER_DRAFT"
PROJECT_ALLOCATION_RESULT_TYPE = "FINANCE.PROJECT_ALLOCATION"
PROJECT_PNL_RESULT_TYPE = "FINANCE.PROJECT_PNL"
TEMPORAL_READ_RESULT_TYPE = "MYBEE.TEMPORAL_READ"
_TEMPORAL_READ_OPERATIONS = frozenset(
    {
        "PROJECT.PROJECT.LIST",
        "PROJECT.PROJECT.GET",
        "FINANCE.PROJECT_PNL.LIST",
        "FINANCE.PROJECT_PNL.GET",
        "BUSINESS.PROPOSAL.LIST",
        "BUSINESS.PROPOSAL.GET",
        "FINANCE.VOUCHER.LIST",
        "FINANCE.VOUCHER.GET",
    }
)
_VOUCHER_OUTCOMES = frozenset(
    {"COMMITTED", "NOT_COMMITTED", "UNKNOWN_COMMIT_STATE"}
)
_APPROVAL_STATES = frozenset({"APPROVED", "DENIED", "NOT_REQUIRED", "UNKNOWN"})


class BusinessResultSummaryError(ValueError):
    pass


def build_voucher_draft_summary(
    *,
    commit_state: str,
    verification_status: str | None,
    approval_state: str,
    business_operation_id: str,
    voucher_number: str | None,
    amount: object,
    currency: str,
    account_codes: Sequence[str],
    project_code: str,
) -> dict[str, Any]:
    summary = {
        "result_type": VOUCHER_DRAFT_RESULT_TYPE,
        "summary_schema_version": BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION,
        "summary": {
            "outcome": _enum("commit_state", commit_state, _VOUCHER_OUTCOMES),
            "verification_status": _optional_text(
                "verification_status", verification_status, 64
            ),
            "approval_state": _enum(
                "approval_state", approval_state, _APPROVAL_STATES
            ),
            "business_operation_id": _required_text(
                "business_operation_id", business_operation_id, 128
            ),
            "voucher_number": _optional_text(
                "voucher_number", voucher_number, 128
            ),
            "amount": _amount(amount),
            "currency": _required_text("currency", currency, 16).upper(),
            "account_codes": _bounded_text_list(
                "account_codes", account_codes, maximum_items=8, maximum_length=64
            ),
            "project_code": _required_text("project_code", project_code, 128),
            # A link requires an admitted owner-facing EOS facade. None exists yet.
            "business_object_link": None,
        },
    }
    admitted = admit_business_result_summary(summary, strict=True)
    assert admitted is not None
    return admitted


def admit_business_result_summary(
    value: object, *, strict: bool = False
) -> dict[str, Any] | None:
    if not isinstance(value, Mapping):
        if strict:
            raise BusinessResultSummaryError("Business result summary must be an object.")
        return None
    result_type = value.get("result_type")
    if result_type == PROJECT_ALLOCATION_RESULT_TYPE:
        return _admit_project_allocation_summary(value)
    if result_type == PROJECT_PNL_RESULT_TYPE:
        return _admit_project_pnl_summary(value)
    if result_type == TEMPORAL_READ_RESULT_TYPE:
        return _admit_temporal_read_summary(value)
    if result_type != VOUCHER_DRAFT_RESULT_TYPE:
        return None
    if set(value) != {"result_type", "summary_schema_version", "summary"}:
        raise BusinessResultSummaryError("Business result summary fields are invalid.")
    if value.get("summary_schema_version") != BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION:
        raise BusinessResultSummaryError(
            "Business result summary schema version is invalid."
        )
    summary = value.get("summary")
    if not isinstance(summary, Mapping):
        raise BusinessResultSummaryError("Business result summary payload is invalid.")
    expected = {
        "outcome",
        "verification_status",
        "approval_state",
        "business_operation_id",
        "voucher_number",
        "amount",
        "currency",
        "account_codes",
        "project_code",
        "business_object_link",
    }
    if set(summary) != expected:
        raise BusinessResultSummaryError("Voucher result summary fields are invalid.")
    if summary.get("business_object_link") is not None:
        raise BusinessResultSummaryError(
            "Voucher result link requires an admitted owner-facing facade."
        )
    return {
        "result_type": VOUCHER_DRAFT_RESULT_TYPE,
        "summary_schema_version": BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION,
        "summary": {
            "outcome": _enum("outcome", summary.get("outcome"), _VOUCHER_OUTCOMES),
            "verification_status": _optional_text(
                "verification_status", summary.get("verification_status"), 64
            ),
            "approval_state": _enum(
                "approval_state", summary.get("approval_state"), _APPROVAL_STATES
            ),
            "business_operation_id": _required_text(
                "business_operation_id", summary.get("business_operation_id"), 128
            ),
            "voucher_number": _optional_text(
                "voucher_number", summary.get("voucher_number"), 128
            ),
            "amount": _amount(summary.get("amount")),
            "currency": _required_text(
                "currency", summary.get("currency"), 16
            ).upper(),
            "account_codes": _bounded_text_list(
                "account_codes",
                summary.get("account_codes"),
                maximum_items=8,
                maximum_length=64,
            ),
            "project_code": _required_text(
                "project_code", summary.get("project_code"), 128
            ),
            "business_object_link": None,
        },
    }


def build_project_allocation_summary(
    financial_result: Mapping[str, Any],
) -> dict[str, Any]:
    projects = financial_result.get("project_results")
    if not isinstance(projects, (list, tuple)) or not projects:
        raise BusinessResultSummaryError(
            "Project allocation result requires Project projections."
        )
    summary = {
        "result_type": PROJECT_ALLOCATION_RESULT_TYPE,
        "summary_schema_version": BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION,
        "summary": {
            "outcome": "ALLOCATED_AND_VERIFIED",
            "journal_ref": financial_result.get("journal_ref"),
            "source_pool_ref": financial_result.get("source_pool_ref"),
            "source_pool_hash": financial_result.get("source_pool_hash"),
            "allocation_batch_ref": financial_result.get("allocation_batch_ref"),
            "allocation_reconciliation_hash": financial_result.get(
                "allocation_reconciliation_hash"
            ),
            "pnl_refresh_hash": financial_result.get("pnl_refresh_hash"),
            "project_projections": [
                {
                    "project_code": item.get("project_code"),
                    "projection_id": item.get("projection_id"),
                    "projection_version": item.get("projection_version"),
                    "projection_hash": item.get("projection_hash"),
                    "reconciliation_status": item.get("reconciliation_status"),
                    "freshness_status": item.get("freshness_status"),
                    "data_classification": item.get("data_classification"),
                }
                for item in projects
                if isinstance(item, Mapping)
            ],
        },
    }
    admitted = admit_business_result_summary(summary, strict=True)
    assert admitted is not None
    return admitted


def build_project_pnl_summary(
    financial_result: Mapping[str, Any],
) -> dict[str, Any]:
    period = financial_result.get("accounting_period")
    projection = financial_result.get("projection")
    pools = financial_result.get("direct_source_pools")
    if (
        not isinstance(period, Mapping)
        or not isinstance(projection, Mapping)
        or not isinstance(pools, Sequence)
        or isinstance(pools, (str, bytes))
    ):
        raise BusinessResultSummaryError(
            "Project P&L result requires period, projection, and source pools."
        )
    summary = {
        "result_type": PROJECT_PNL_RESULT_TYPE,
        "summary_schema_version": BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION,
        "summary": {
            "outcome": "RECONCILED_AND_VERIFIED",
            "project_code": financial_result.get("project_code"),
            "fiscal_year": period.get("fiscal_year"),
            "period_no": period.get("period_no"),
            "functional_currency": projection.get("functional_currency"),
            "posted_revenue": projection.get("posted_revenue"),
            "posted_direct_cost": projection.get("posted_direct_cost"),
            "posted_allocated_cost": projection.get("posted_allocated_cost"),
            "posted_operating_result": projection.get("posted_operating_result"),
            "reconciliation_status": projection.get("reconciliation_status"),
            "freshness_status": projection.get("freshness_status"),
            "projection_version": projection.get("projection_version"),
            "projection_hash": projection.get("projection_hash"),
            "direct_source_pool_count": len(pools),
        },
    }
    admitted = admit_business_result_summary(summary, strict=True)
    assert admitted is not None
    return admitted


def build_temporal_read_summary(
    *, operation_id: str, owner_result: Mapping[str, Any]
) -> dict[str, Any]:
    if operation_id not in _TEMPORAL_READ_OPERATIONS:
        raise BusinessResultSummaryError("Temporal READ operation is unsupported.")
    if owner_result.get("operation_id") != operation_id:
        raise BusinessResultSummaryError("Temporal READ owner result is mismatched.")
    if operation_id.startswith("PROJECT."):
        selector = owner_result.get("selector")
    elif operation_id.startswith("FINANCE.PROJECT_PNL"):
        selector = owner_result.get("applied_selector")
    else:
        selector = owner_result.get("resource_period")
    if not isinstance(selector, Mapping):
        raise BusinessResultSummaryError("Temporal READ selector is invalid.")
    if operation_id.endswith(".LIST"):
        raw_items = owner_result.get("items")
    else:
        item = owner_result.get("item")
        raw_items = [] if item is None else [item]
    if (
        not isinstance(raw_items, Sequence)
        or isinstance(raw_items, (str, bytes))
        or len(raw_items) > 100
    ):
        raise BusinessResultSummaryError("Temporal READ items are invalid.")
    items = [_temporal_read_item(operation_id, item) for item in raw_items]
    authority = owner_result.get("authority")
    if not isinstance(authority, Mapping):
        raise BusinessResultSummaryError("Temporal READ authority is invalid.")
    omissions = owner_result.get("omission_reason_codes", [])
    if (
        not isinstance(omissions, Sequence)
        or isinstance(omissions, (str, bytes))
        or len(omissions) > 32
    ):
        raise BusinessResultSummaryError("Temporal READ omission reasons are invalid.")
    summary = {
        "result_type": TEMPORAL_READ_RESULT_TYPE,
        "summary_schema_version": BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION,
        "summary": {
            "operation_id": operation_id,
            "outcome": "QUERY_COMPLETED",
            "filter": _temporal_filter(selector),
            "items": items,
            "next_page_available": bool(owner_result.get("next_cursor")),
            "omission_reason_codes": sorted(
                {
                    _required_text("omission_reason_code", value, 96)
                    for value in omissions
                }
            ),
            "fresh": authority.get("fresh") is True,
            "decided_at": _optional_text(
                "decided_at", authority.get("decided_at"), 64
            ),
            "source_result_hash": _hash_ref(
                "source_result_hash",
                owner_result.get("projection_hash") or owner_result.get("result_hash"),
            ),
        },
    }
    admitted = admit_business_result_summary(summary, strict=True)
    assert admitted is not None
    return admitted


def _admit_project_allocation_summary(value: Mapping[str, Any]) -> dict[str, Any]:
    if set(value) != {"result_type", "summary_schema_version", "summary"}:
        raise BusinessResultSummaryError(
            "Project allocation result summary fields are invalid."
        )
    if value.get("summary_schema_version") != BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION:
        raise BusinessResultSummaryError(
            "Project allocation result schema version is invalid."
        )
    summary = value.get("summary")
    expected = {
        "outcome",
        "journal_ref",
        "source_pool_ref",
        "source_pool_hash",
        "allocation_batch_ref",
        "allocation_reconciliation_hash",
        "pnl_refresh_hash",
        "project_projections",
    }
    if not isinstance(summary, Mapping) or set(summary) != expected:
        raise BusinessResultSummaryError(
            "Project allocation result payload is invalid."
        )
    if summary.get("outcome") != "ALLOCATED_AND_VERIFIED":
        raise BusinessResultSummaryError("Project allocation outcome is invalid.")
    projections = summary.get("project_projections")
    if (
        not isinstance(projections, Sequence)
        or isinstance(projections, (str, bytes))
        or not projections
    ):
        raise BusinessResultSummaryError(
            "Project allocation projections must be a non-empty list."
        )
    admitted_projects = [_project_projection(item) for item in projections]
    codes = [item["project_code"] for item in admitted_projects]
    if codes != sorted(codes) or len(codes) != len(set(codes)):
        raise BusinessResultSummaryError(
            "Project allocation projections must be unique and ordered."
        )
    return {
        "result_type": PROJECT_ALLOCATION_RESULT_TYPE,
        "summary_schema_version": BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION,
        "summary": {
            "outcome": "ALLOCATED_AND_VERIFIED",
            "journal_ref": _required_text(
                "journal_ref", summary.get("journal_ref"), 256
            ),
            "source_pool_ref": _required_text(
                "source_pool_ref", summary.get("source_pool_ref"), 256
            ),
            "source_pool_hash": _hash_ref(
                "source_pool_hash", summary.get("source_pool_hash")
            ),
            "allocation_batch_ref": _required_text(
                "allocation_batch_ref", summary.get("allocation_batch_ref"), 256
            ),
            "allocation_reconciliation_hash": _hash_ref(
                "allocation_reconciliation_hash",
                summary.get("allocation_reconciliation_hash"),
            ),
            "pnl_refresh_hash": _hash_ref(
                "pnl_refresh_hash", summary.get("pnl_refresh_hash")
            ),
            "project_projections": admitted_projects,
        },
    }


def _admit_project_pnl_summary(value: Mapping[str, Any]) -> dict[str, Any]:
    if set(value) != {"result_type", "summary_schema_version", "summary"}:
        raise BusinessResultSummaryError(
            "Project P&L result summary fields are invalid."
        )
    if value.get("summary_schema_version") != BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION:
        raise BusinessResultSummaryError(
            "Project P&L result schema version is invalid."
        )
    summary = value.get("summary")
    expected = {
        "outcome",
        "project_code",
        "fiscal_year",
        "period_no",
        "functional_currency",
        "posted_revenue",
        "posted_direct_cost",
        "posted_allocated_cost",
        "posted_operating_result",
        "reconciliation_status",
        "freshness_status",
        "projection_version",
        "projection_hash",
        "direct_source_pool_count",
    }
    if not isinstance(summary, Mapping) or set(summary) != expected:
        raise BusinessResultSummaryError("Project P&L result payload is invalid.")
    if summary.get("outcome") != "RECONCILED_AND_VERIFIED":
        raise BusinessResultSummaryError("Project P&L outcome is invalid.")
    return {
        "result_type": PROJECT_PNL_RESULT_TYPE,
        "summary_schema_version": BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION,
        "summary": {
            "outcome": "RECONCILED_AND_VERIFIED",
            "project_code": _required_text(
                "project_code", summary.get("project_code"), 128
            ),
            "fiscal_year": _positive_int("fiscal_year", summary.get("fiscal_year")),
            "period_no": _positive_int("period_no", summary.get("period_no")),
            "functional_currency": _required_text(
                "functional_currency", summary.get("functional_currency"), 16
            ).upper(),
            "posted_revenue": _signed_amount(
                "posted_revenue", summary.get("posted_revenue")
            ),
            "posted_direct_cost": _signed_amount(
                "posted_direct_cost", summary.get("posted_direct_cost")
            ),
            "posted_allocated_cost": _signed_amount(
                "posted_allocated_cost", summary.get("posted_allocated_cost")
            ),
            "posted_operating_result": _signed_amount(
                "posted_operating_result", summary.get("posted_operating_result")
            ),
            "reconciliation_status": _required_text(
                "reconciliation_status", summary.get("reconciliation_status"), 32
            ),
            "freshness_status": _required_text(
                "freshness_status", summary.get("freshness_status"), 32
            ),
            "projection_version": _positive_int(
                "projection_version", summary.get("projection_version")
            ),
            "projection_hash": _hash_ref(
                "projection_hash", summary.get("projection_hash")
            ),
            "direct_source_pool_count": _positive_int(
                "direct_source_pool_count", summary.get("direct_source_pool_count")
            ),
        },
    }


def _admit_temporal_read_summary(value: Mapping[str, Any]) -> dict[str, Any]:
    if set(value) != {"result_type", "summary_schema_version", "summary"}:
        raise BusinessResultSummaryError("Temporal READ summary fields are invalid.")
    if value.get("summary_schema_version") != BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION:
        raise BusinessResultSummaryError("Temporal READ schema version is invalid.")
    summary = value.get("summary")
    expected = {
        "operation_id",
        "outcome",
        "filter",
        "items",
        "next_page_available",
        "omission_reason_codes",
        "fresh",
        "decided_at",
        "source_result_hash",
    }
    if not isinstance(summary, Mapping) or set(summary) != expected:
        raise BusinessResultSummaryError("Temporal READ payload is invalid.")
    operation_id = _required_text("operation_id", summary.get("operation_id"), 160)
    if operation_id not in _TEMPORAL_READ_OPERATIONS:
        raise BusinessResultSummaryError("Temporal READ operation is invalid.")
    if summary.get("outcome") != "QUERY_COMPLETED":
        raise BusinessResultSummaryError("Temporal READ outcome is invalid.")
    items = summary.get("items")
    if (
        not isinstance(items, Sequence)
        or isinstance(items, (str, bytes))
        or len(items) > 100
    ):
        raise BusinessResultSummaryError("Temporal READ items are invalid.")
    codes = []
    admitted_items = []
    for item in items:
        admitted_item = _admit_temporal_read_item(operation_id, item)
        admitted_items.append(admitted_item)
        codes.append(_temporal_item_order_key(operation_id, admitted_item))
    if (
        operation_id.endswith(".LIST")
        and operation_id.startswith(("PROJECT.", "FINANCE.PROJECT_PNL"))
        and codes != sorted(codes)
    ):
        raise BusinessResultSummaryError("Temporal READ items must be ordered.")
    omissions = summary.get("omission_reason_codes")
    if (
        not isinstance(omissions, Sequence)
        or isinstance(omissions, (str, bytes))
        or len(omissions) > 32
    ):
        raise BusinessResultSummaryError("Temporal READ omission reasons are invalid.")
    admitted_omissions = [
        _required_text("omission_reason_code", item, 96) for item in omissions
    ]
    if admitted_omissions != sorted(set(admitted_omissions)):
        raise BusinessResultSummaryError("Temporal READ omission reasons are not canonical.")
    if not isinstance(summary.get("next_page_available"), bool) or not isinstance(
        summary.get("fresh"), bool
    ):
        raise BusinessResultSummaryError("Temporal READ flags are invalid.")
    return {
        "result_type": TEMPORAL_READ_RESULT_TYPE,
        "summary_schema_version": BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION,
        "summary": {
            "operation_id": operation_id,
            "outcome": "QUERY_COMPLETED",
            "filter": _admit_temporal_filter(summary.get("filter")),
            "items": admitted_items,
            "next_page_available": summary["next_page_available"],
            "omission_reason_codes": admitted_omissions,
            "fresh": summary["fresh"],
            "decided_at": _optional_text("decided_at", summary.get("decided_at"), 64),
            "source_result_hash": _hash_ref(
                "source_result_hash", summary.get("source_result_hash")
            ),
        },
    }


def _temporal_filter(value: Mapping[str, Any]) -> dict[str, Any]:
    if "period_start" in value or "period_end" in value:
        states = value.get("states", [])
        if not isinstance(states, Sequence) or isinstance(states, (str, bytes)):
            raise BusinessResultSummaryError("Temporal READ resource states are invalid.")
        return {
            "mode": "RESOURCE_PERIOD",
            "range_start": _required_text(
                "period_start", value.get("period_start"), 64
            ),
            "range_end": _required_text("period_end", value.get("period_end"), 64),
            "status_filter": [
                _required_text("state", item, 32) for item in states
            ],
        }
    return {
        "mode": _required_text("mode", value.get("mode"), 32),
        "range_start": _optional_text("range_start", value.get("range_start"), 64),
        "range_end": _optional_text("range_end", value.get("range_end"), 64),
        "status_filter": [
            _required_text("status_filter", item, 32)
            for item in value.get("status_filter", [])
        ],
    }


def _admit_temporal_filter(value: object) -> dict[str, Any]:
    expected = {"mode", "range_start", "range_end", "status_filter"}
    if not isinstance(value, Mapping) or set(value) != expected:
        raise BusinessResultSummaryError("Temporal READ filter is invalid.")
    statuses = value.get("status_filter")
    if not isinstance(statuses, Sequence) or isinstance(statuses, (str, bytes)):
        raise BusinessResultSummaryError("Temporal READ statuses are invalid.")
    return {
        "mode": _required_text("mode", value.get("mode"), 32),
        "range_start": _optional_text("range_start", value.get("range_start"), 64),
        "range_end": _optional_text("range_end", value.get("range_end"), 64),
        "status_filter": [_required_text("status_filter", item, 32) for item in statuses],
    }


def _temporal_read_item(operation_id: str, value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise BusinessResultSummaryError("Temporal READ item is invalid.")
    if operation_id.startswith("BUSINESS.PROPOSAL"):
        return {
            "resource_kind": "BUSINESS_PROPOSAL",
            "reference_no": _required_text(
                "proposal_no", value.get("proposal_no"), 128
            ),
            "revision_no": _positive_int("revision_no", value.get("revision_no")),
            "title": _required_text("title", value.get("title"), 512),
            "state": _required_text("state", value.get("state"), 32),
            "project_codes": _bounded_text_list(
                "project_codes",
                value.get("project_codes", []),
                maximum_items=32,
                maximum_length=128,
            ),
            "amount": _signed_amount(
                "requested_amount", value.get("requested_amount")
            ),
            "currency": _required_text(
                "currency", value.get("currency"), 16
            ).upper(),
            "submitted_at": _required_text(
                "submitted_at", value.get("submitted_at"), 64
            ),
            "decided_at": _optional_text(
                "decided_at", value.get("decided_at"), 64
            ),
            "content": _optional_text("content", value.get("content"), 8192),
            "attachment_count": (
                None
                if value.get("attachment_count") is None
                else _nonnegative_int(
                    "attachment_count", value.get("attachment_count")
                )
            ),
        }
    if operation_id.startswith("FINANCE.VOUCHER"):
        journal = value.get("journal")
        journal_no = (
            _optional_text("journal_no", journal.get("journal_no"), 128)
            if isinstance(journal, Mapping)
            else None
        )
        return {
            "resource_kind": "VOUCHER",
            "reference_no": _required_text(
                "voucher_no", value.get("voucher_no"), 128
            ),
            "revision_no": _positive_int("revision_no", value.get("revision_no")),
            "state": _required_text("state", value.get("state"), 32),
            "project_code": _required_text(
                "project_code", value.get("project_code"), 128
            ),
            "recognition_date": _required_text(
                "recognition_date", value.get("recognition_date"), 32
            ),
            "currency": _required_text(
                "currency", value.get("currency"), 16
            ).upper(),
            "total_debit": _signed_amount(
                "total_debit", value.get("total_debit")
            ),
            "total_credit": _signed_amount(
                "total_credit", value.get("total_credit")
            ),
            "submitted_at": _required_text(
                "submitted_at", value.get("submitted_at"), 64
            ),
            "decided_at": _optional_text(
                "decided_at", value.get("decided_at"), 64
            ),
            "journal_no": journal_no,
            "line_count": (
                len(value.get("lines", []))
                if isinstance(value.get("lines", []), Sequence)
                and not isinstance(value.get("lines", []), (str, bytes))
                else 0
            ),
        }
    pnl = operation_id.startswith("FINANCE.")
    period_label = None
    if pnl:
        period_label = (
            f"{_required_text('period_start', value.get('period_start'), 32)}"
            f" ~ {_required_text('period_end', value.get('period_end'), 32)}"
        )
    return {
        "project_code": _required_text("project_code", value.get("project_code"), 128),
        "project_name": _required_text(
            "project_name", value.get("project_name" if pnl else "name"), 256
        ),
        "status": _optional_text("status", value.get("status"), 32),
        "start_date": _optional_text("start_date", value.get("start_date"), 32),
        "end_date": _optional_text("end_date", value.get("end_date"), 32),
        "currency": _required_text("currency", value.get("currency"), 16).upper(),
        "membership_role": _optional_text(
            "membership_role", value.get("membership_role"), 64
        ),
        "authorized_as_of": _optional_text(
            "authorized_as_of", value.get("authorized_as_of"), 64
        ),
        "period_label": period_label,
        "freshness": _optional_text("freshness", value.get("freshness"), 32),
        "reconciliation_status": _optional_text(
            "reconciliation_status", value.get("reconciliation_status"), 32
        ),
        "posted_revenue": _signed_amount("posted_revenue", value.get("posted_revenue")) if pnl else None,
        "posted_direct_cost": _signed_amount("posted_direct_cost", value.get("posted_direct_cost")) if pnl else None,
        "posted_allocated_cost": _signed_amount("posted_allocated_cost", value.get("posted_allocated_cost")) if pnl else None,
        "posted_operating_result": _signed_amount("posted_operating_result", value.get("posted_operating_result")) if pnl else None,
    }


def _admit_temporal_read_item(
    operation_id: str, value: object
) -> dict[str, Any]:
    if operation_id.startswith("BUSINESS.PROPOSAL"):
        expected = {
            "resource_kind",
            "reference_no",
            "revision_no",
            "title",
            "state",
            "project_codes",
            "amount",
            "currency",
            "submitted_at",
            "decided_at",
            "content",
            "attachment_count",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise BusinessResultSummaryError("Proposal READ item fields are invalid.")
        return {
            "resource_kind": "BUSINESS_PROPOSAL",
            "reference_no": _required_text(
                "reference_no", value.get("reference_no"), 128
            ),
            "revision_no": _positive_int("revision_no", value.get("revision_no")),
            "title": _required_text("title", value.get("title"), 512),
            "state": _required_text("state", value.get("state"), 32),
            "project_codes": _bounded_text_list(
                "project_codes",
                value.get("project_codes"),
                maximum_items=32,
                maximum_length=128,
            ),
            "amount": _signed_amount("amount", value.get("amount")),
            "currency": _required_text(
                "currency", value.get("currency"), 16
            ).upper(),
            "submitted_at": _required_text(
                "submitted_at", value.get("submitted_at"), 64
            ),
            "decided_at": _optional_text(
                "decided_at", value.get("decided_at"), 64
            ),
            "content": _optional_text("content", value.get("content"), 8192),
            "attachment_count": (
                None
                if value.get("attachment_count") is None
                else _nonnegative_int(
                    "attachment_count", value.get("attachment_count")
                )
            ),
        }
    if operation_id.startswith("FINANCE.VOUCHER"):
        expected = {
            "resource_kind",
            "reference_no",
            "revision_no",
            "state",
            "project_code",
            "recognition_date",
            "currency",
            "total_debit",
            "total_credit",
            "submitted_at",
            "decided_at",
            "journal_no",
            "line_count",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise BusinessResultSummaryError("Voucher READ item fields are invalid.")
        return {
            "resource_kind": "VOUCHER",
            "reference_no": _required_text(
                "reference_no", value.get("reference_no"), 128
            ),
            "revision_no": _positive_int("revision_no", value.get("revision_no")),
            "state": _required_text("state", value.get("state"), 32),
            "project_code": _required_text(
                "project_code", value.get("project_code"), 128
            ),
            "recognition_date": _required_text(
                "recognition_date", value.get("recognition_date"), 32
            ),
            "currency": _required_text(
                "currency", value.get("currency"), 16
            ).upper(),
            "total_debit": _signed_amount(
                "total_debit", value.get("total_debit")
            ),
            "total_credit": _signed_amount(
                "total_credit", value.get("total_credit")
            ),
            "submitted_at": _required_text(
                "submitted_at", value.get("submitted_at"), 64
            ),
            "decided_at": _optional_text(
                "decided_at", value.get("decided_at"), 64
            ),
            "journal_no": _optional_text(
                "journal_no", value.get("journal_no"), 128
            ),
            "line_count": _nonnegative_int("line_count", value.get("line_count")),
        }
    expected = {
        "project_code",
        "project_name",
        "status",
        "start_date",
        "end_date",
        "currency",
        "membership_role",
        "authorized_as_of",
        "period_label",
        "freshness",
        "reconciliation_status",
        "posted_revenue",
        "posted_direct_cost",
        "posted_allocated_cost",
        "posted_operating_result",
    }
    if not isinstance(value, Mapping) or set(value) != expected:
        raise BusinessResultSummaryError("Temporal READ item fields are invalid.")
    amounts = {}
    for name in (
        "posted_revenue",
        "posted_direct_cost",
        "posted_allocated_cost",
        "posted_operating_result",
    ):
        amounts[name] = None if value.get(name) is None else _signed_amount(name, value.get(name))
    return {
        "project_code": _required_text("project_code", value.get("project_code"), 128),
        "project_name": _required_text("project_name", value.get("project_name"), 256),
        "status": _optional_text("status", value.get("status"), 32),
        "start_date": _optional_text("start_date", value.get("start_date"), 32),
        "end_date": _optional_text("end_date", value.get("end_date"), 32),
        "currency": _required_text("currency", value.get("currency"), 16).upper(),
        "membership_role": _optional_text("membership_role", value.get("membership_role"), 64),
        "authorized_as_of": _optional_text("authorized_as_of", value.get("authorized_as_of"), 64),
        "period_label": _optional_text("period_label", value.get("period_label"), 80),
        "freshness": _optional_text("freshness", value.get("freshness"), 32),
        "reconciliation_status": _optional_text(
            "reconciliation_status", value.get("reconciliation_status"), 32
        ),
        **amounts,
    }


def _temporal_item_order_key(
    operation_id: str, value: Mapping[str, Any]
) -> tuple[str, str]:
    if operation_id.startswith(("BUSINESS.PROPOSAL", "FINANCE.VOUCHER")):
        return str(value["reference_no"]), str(value.get("submitted_at") or "")
    return str(value["project_code"]), str(value.get("period_label") or "")


def _project_projection(value: object) -> dict[str, Any]:
    expected = {
        "project_code",
        "projection_id",
        "projection_version",
        "projection_hash",
        "reconciliation_status",
        "freshness_status",
        "data_classification",
    }
    if not isinstance(value, Mapping) or set(value) != expected:
        raise BusinessResultSummaryError("Project projection fields are invalid.")
    version = value.get("projection_version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise BusinessResultSummaryError("projection_version must be positive.")
    return {
        "project_code": _required_text(
            "project_code", value.get("project_code"), 128
        ),
        "projection_id": _required_text(
            "projection_id", value.get("projection_id"), 64
        ),
        "projection_version": version,
        "projection_hash": _hash_ref(
            "projection_hash", value.get("projection_hash")
        ),
        "reconciliation_status": _required_text(
            "reconciliation_status", value.get("reconciliation_status"), 32
        ),
        "freshness_status": _required_text(
            "freshness_status", value.get("freshness_status"), 32
        ),
        "data_classification": _required_text(
            "data_classification", value.get("data_classification"), 64
        ),
    }


def _hash_ref(name: str, value: object) -> str:
    text = _required_text(name, value, 71)
    if not text.startswith("sha256:") or len(text) != 71:
        raise BusinessResultSummaryError(f"{name} must be a SHA-256 reference.")
    try:
        int(text[7:], 16)
    except ValueError as exc:
        raise BusinessResultSummaryError(
            f"{name} must be a SHA-256 reference."
        ) from exc
    return text


def summary_from_step_results(
    step_results: Iterable[Mapping[str, Any]],
) -> dict[str, Any] | None:
    admitted: list[dict[str, Any]] = []
    for result in step_results:
        payload = result.get("result_payload")
        if not isinstance(payload, Mapping) or "business_summary" not in payload:
            continue
        summary = admit_business_result_summary(payload["business_summary"], strict=True)
        if summary is not None:
            admitted.append(summary)
    if not admitted:
        return None
    if any(item != admitted[0] for item in admitted[1:]):
        raise BusinessResultSummaryError(
            "Step results contain conflicting business summaries."
        )
    return admitted[0]


def _amount(value: object) -> str:
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError) as exc:
        raise BusinessResultSummaryError("amount must be a decimal value.") from exc
    if amount <= 0:
        raise BusinessResultSummaryError("amount must be positive.")
    return f"{amount:.2f}"


def _signed_amount(name: str, value: object) -> str:
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.0000"))
    except (InvalidOperation, ValueError) as exc:
        raise BusinessResultSummaryError(f"{name} must be a decimal value.") from exc
    return f"{amount:.4f}"


def _positive_int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise BusinessResultSummaryError(f"{name} must be a positive integer.")
    return value


def _nonnegative_int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise BusinessResultSummaryError(
            f"{name} must be a non-negative integer."
        )
    return value


def _enum(name: str, value: object, allowed: frozenset[str]) -> str:
    normalized = _required_text(name, value, 64).upper()
    if normalized not in allowed:
        raise BusinessResultSummaryError(f"{name} is invalid.")
    return normalized


def _required_text(name: str, value: object, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise BusinessResultSummaryError(
            f"{name} must be a bounded non-empty string."
        )
    return value.strip()


def _optional_text(name: str, value: object, maximum: int) -> str | None:
    if value is None:
        return None
    return _required_text(name, value, maximum)


def _bounded_text_list(
    name: str,
    value: object,
    *,
    maximum_items: int,
    maximum_length: int,
) -> list[str]:
    if (
        not isinstance(value, Sequence)
        or isinstance(value, (str, bytes))
        or not 1 <= len(value) <= maximum_items
    ):
        raise BusinessResultSummaryError(f"{name} must be a bounded list.")
    normalized = [_required_text(name, item, maximum_length) for item in value]
    if len(set(normalized)) != len(normalized):
        raise BusinessResultSummaryError(f"{name} must not contain duplicates.")
    return normalized
