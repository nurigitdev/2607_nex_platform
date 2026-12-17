from __future__ import annotations

from copy import deepcopy

import pytest

import nex_ae_api.business_result_summary as summaries
from nex_ae_api.business_result_summary import (
    BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION,
    PROJECT_ALLOCATION_RESULT_TYPE,
    BusinessResultSummaryError,
    admit_business_result_summary,
    build_project_allocation_summary,
    build_temporal_read_summary,
    build_voucher_draft_summary,
    summary_from_step_results,
)

HASH_A = "sha256:" + "a" * 64


def _voucher() -> dict[str, object]:
    return build_voucher_draft_summary(
        commit_state="COMMITTED",
        verification_status="VERIFIED",
        approval_state="APPROVED",
        business_operation_id="operation-1",
        voucher_number="voucher-1",
        amount="1000",
        currency="KRW",
        account_codes=("EXPENSE", "CASH"),
        project_code="T001D260001",
    )


def _allocation() -> dict[str, object]:
    return build_project_allocation_summary(
        {
            "journal_ref": "journal-1",
            "source_pool_ref": "pool-1",
            "source_pool_hash": HASH_A,
            "allocation_batch_ref": "batch-1",
            "allocation_reconciliation_hash": HASH_A,
            "pnl_refresh_hash": HASH_A,
            "project_results": [
                {
                    "project_code": "T001D260001",
                    "projection_id": "projection-1",
                    "projection_version": 1,
                    "projection_hash": HASH_A,
                    "reconciliation_status": "VERIFIED",
                    "freshness_status": "CURRENT",
                    "data_classification": "INTERNAL",
                }
            ],
        }
    )


def _temporal() -> dict[str, object]:
    return build_temporal_read_summary(
        operation_id="PROJECT.PROJECT.LIST",
        owner_result={
            "operation_id": "PROJECT.PROJECT.LIST",
            "selector": {
                "mode": "CURRENT",
                "range_start": "2026-12-17T00:00:00Z",
                "range_end": "2026-12-17T00:00:00Z",
                "status_filter": ["ACTIVE"],
            },
            "items": [
                {
                    "project_code": "T001D260001",
                    "name": "Project",
                    "status": "ACTIVE",
                    "start_date": "2026-01-01",
                    "end_date": None,
                    "currency": "KRW",
                    "membership_role": "MEMBER",
                    "authorized_as_of": "2026-12-17T00:00:00Z",
                }
            ],
            "authority": {
                "fresh": True,
                "decided_at": "2026-12-17T00:00:00Z",
            },
            "omission_reason_codes": [],
            "result_hash": HASH_A,
        },
    )


def test_non_mapping_summary_is_optional_or_strictly_rejected() -> None:
    assert admit_business_result_summary([]) is None
    with pytest.raises(BusinessResultSummaryError, match="must be an object"):
        admit_business_result_summary([], strict=True)


@pytest.mark.parametrize(
    ("mutation", "message"),
    (
        (lambda value: value.update(extra=True), "fields"),
        (
            lambda value: value.update(summary_schema_version="unknown"),
            "schema version",
        ),
        (lambda value: value.update(summary=[]), "payload"),
        (
            lambda value: value["summary"].update(
                business_object_link="https://private"
            ),
            "owner-facing facade",
        ),
    ),
)
def test_voucher_admission_rejects_shape_schema_payload_and_link(
    mutation, message: str
) -> None:
    value = deepcopy(_voucher())
    mutation(value)
    with pytest.raises(BusinessResultSummaryError, match=message):
        admit_business_result_summary(value, strict=True)


def test_allocation_builder_requires_projects() -> None:
    with pytest.raises(BusinessResultSummaryError, match="requires Project"):
        build_project_allocation_summary({"project_results": []})


@pytest.mark.parametrize(
    ("mutation", "message"),
    (
        (lambda value: value.update(extra=True), "fields"),
        (
            lambda value: value.update(summary_schema_version="unknown"),
            "schema version",
        ),
        (lambda value: value.update(summary=[]), "payload"),
        (
            lambda value: value["summary"].update(outcome="PARTIAL"),
            "outcome",
        ),
        (
            lambda value: value["summary"].update(project_projections=[]),
            "non-empty list",
        ),
        (
            lambda value: value["summary"].update(
                project_projections=value["summary"]["project_projections"] * 2
            ),
            "unique and ordered",
        ),
    ),
)
def test_allocation_admission_rejects_noncanonical_owner_result(
    mutation, message: str
) -> None:
    value = deepcopy(_allocation())
    mutation(value)
    with pytest.raises(BusinessResultSummaryError, match=message):
        admit_business_result_summary(value, strict=True)


@pytest.mark.parametrize(
    ("operation_id", "owner_result", "message"),
    (
        ("UNKNOWN.OPERATION", {}, "unsupported"),
        (
            "PROJECT.PROJECT.LIST",
            {"operation_id": "PROJECT.PROJECT.GET"},
            "mismatched",
        ),
        (
            "PROJECT.PROJECT.LIST",
            {"operation_id": "PROJECT.PROJECT.LIST", "selector": []},
            "selector",
        ),
    ),
)
def test_temporal_builder_rejects_operation_and_selector_drift(
    operation_id: str, owner_result: dict[str, object], message: str
) -> None:
    with pytest.raises(BusinessResultSummaryError, match=message):
        build_temporal_read_summary(
            operation_id=operation_id, owner_result=owner_result
        )


def test_temporal_builder_rejects_items_authority_and_omissions() -> None:
    base = {
        "operation_id": "PROJECT.PROJECT.LIST",
        "selector": {
            "mode": "CURRENT",
            "range_start": None,
            "range_end": None,
            "status_filter": [],
        },
        "items": [],
        "authority": {"fresh": True},
        "omission_reason_codes": [],
        "result_hash": HASH_A,
    }
    for field, invalid, message in (
        ("items", "invalid", "items"),
        ("authority", [], "authority"),
        ("omission_reason_codes", "invalid", "omission"),
    ):
        value = {**base, field: invalid}
        with pytest.raises(BusinessResultSummaryError, match=message):
            build_temporal_read_summary(
                operation_id="PROJECT.PROJECT.LIST", owner_result=value
            )


@pytest.mark.parametrize(
    ("mutation", "message"),
    (
        (lambda value: value.update(extra=True), "fields"),
        (
            lambda value: value.update(summary_schema_version="unknown"),
            "schema version",
        ),
        (lambda value: value.update(summary=[]), "payload"),
        (
            lambda value: value["summary"].update(operation_id="UNKNOWN"),
            "operation",
        ),
        (
            lambda value: value["summary"].update(outcome="PARTIAL"),
            "outcome",
        ),
        (lambda value: value["summary"].update(items="invalid"), "items"),
        (
            lambda value: value["summary"].update(
                omission_reason_codes="invalid"
            ),
            "omission",
        ),
        (
            lambda value: value["summary"].update(
                next_page_available="true"
            ),
            "flags",
        ),
        (lambda value: value["summary"].update(filter=[]), "filter"),
        (
            lambda value: value["summary"]["filter"].update(
                status_filter="ACTIVE"
            ),
            "statuses",
        ),
        (
            lambda value: value["summary"].update(
                omission_reason_codes=["Z", "A"]
            ),
            "not canonical",
        ),
    ),
)
def test_temporal_admission_rejects_noncanonical_projection(
    mutation, message: str
) -> None:
    value = deepcopy(_temporal())
    mutation(value)
    with pytest.raises(BusinessResultSummaryError, match=message):
        admit_business_result_summary(value, strict=True)


def test_temporal_items_require_mapping_and_finance_period() -> None:
    with pytest.raises(BusinessResultSummaryError, match="item is invalid"):
        summaries._temporal_read_item("PROJECT.PROJECT.LIST", [])
    with pytest.raises(BusinessResultSummaryError, match="period_start"):
        summaries._temporal_read_item(
            "FINANCE.PROJECT_PNL.GET",
            {
                "project_code": "T001D260001",
                "project_name": "Project",
                "currency": "KRW",
            },
        )


def test_projection_and_scalar_helpers_fail_closed() -> None:
    projection = deepcopy(_allocation())["summary"]["project_projections"][0]
    projection["projection_version"] = 0
    with pytest.raises(BusinessResultSummaryError, match="positive"):
        summaries._project_projection(projection)

    assert summary_from_step_results(({"result_payload": {}},)) is None
    for call, message in (
        (lambda: summaries._amount("invalid"), "decimal"),
        (lambda: summaries._amount(0), "positive"),
        (lambda: summaries._enum("state", "UNKNOWN", frozenset({"READY"})), "invalid"),
        (lambda: summaries._required_text("name", " ", 10), "bounded"),
        (lambda: summaries._bounded_text_list("codes", [], maximum_items=2, maximum_length=8), "bounded list"),
        (lambda: summaries._bounded_text_list("codes", ["A", "A"], maximum_items=2, maximum_length=8), "duplicates"),
    ):
        with pytest.raises(BusinessResultSummaryError, match=message):
            call()


def test_allocation_type_constant_remains_canonical() -> None:
    assert _allocation()["result_type"] == PROJECT_ALLOCATION_RESULT_TYPE
    assert _allocation()["summary_schema_version"] == (
        BUSINESS_RESULT_SUMMARY_SCHEMA_VERSION
    )
