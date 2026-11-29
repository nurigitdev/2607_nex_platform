from __future__ import annotations

from dataclasses import replace

import pytest
from nex_eos import (
    DOCUMENT_AGGREGATE_CLASSES,
    ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY,
    EosElectronicApprovalInventoryError,
    electronic_approval_inventory_digest,
    validate_electronic_approval_inventory,
)


def test_inventory_freezes_exact_46_unique_candidate_definitions() -> None:
    items = validate_electronic_approval_inventory(
        ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY
    )

    assert len(items) == 46
    assert [item.ordinal for item in items] == list(range(1, 47))
    assert len({item.document_type_code for item in items}) == 46
    assert len({item.display_name_ko for item in items}) == 46
    assert {item.aggregate_class for item in items} == DOCUMENT_AGGREGATE_CLASSES
    assert {item.activation_state for item in items} == {"DESIGN_CANDIDATE"}
    assert all(item.activation_blockers for item in items)
    assert (
        electronic_approval_inventory_digest()
        == electronic_approval_inventory_digest(tuple(items))
    )
    assert electronic_approval_inventory_digest().startswith("sha256:")


def test_inventory_preserves_amount_project_and_non_financial_boundaries() -> None:
    by_code = {
        item.document_type_code: item for item in ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY
    }

    leave = by_code["HR.LEAVE.REQUEST"]
    assert leave.aggregate_class == "NON_FINANCIAL_APPROVAL"
    assert leave.amount_policy == "FORBIDDEN"
    assert leave.project_policy == "FORBIDDEN"
    assert leave.current_contract == "NEW_ELECTRONIC_APPROVAL"

    expense = by_code["FINANCE.PERSONAL_EXPENSE.CLAIM"]
    assert expense.aggregate_class == "AMOUNT_PROPOSAL"
    assert expense.amount_policy == "REQUIRED"
    assert expense.project_policy == "REQUIRED"
    assert expense.current_contract == "BUSINESS_PROPOSAL"

    project = by_code["PROJECT.DEVELOPMENT.PROPOSE"]
    assert project.aggregate_class == "PROJECT_APPLICATION"
    assert project.project_policy == "REQUIRED"
    assert project.current_contract == "PROJECT_APPLICATION"

    report = by_code["LEGAL.SEALED_DOCUMENT.REGISTER"]
    assert report.aggregate_class == "DOMAIN_REPORT"
    assert report.amount_policy == "FORBIDDEN"
    assert report.current_contract == "DOMAIN_REPORT"


@pytest.mark.parametrize(
    ("field", "value", "message"),
    (
        ("ordinal", 0, "ordinal"),
        ("document_type_code", "bad.operation", "document type code"),
        ("display_name_ko", " ", "display name"),
        ("aggregate_class", "UNKNOWN", "aggregate class"),
        ("domain_owner", "x", "domain owner"),
        ("amount_policy", "UNKNOWN", "amount policy"),
        ("project_policy", "UNKNOWN", "project policy"),
        ("privacy_classification", "UNKNOWN", "privacy classification"),
        ("activation_state", "UNKNOWN", "activation state"),
        ("current_contract", "WRONG", "aggregate contract mismatch"),
    ),
)
def test_inventory_rejects_malformed_definition(field, value, message) -> None:
    item = ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[0]
    with pytest.raises(EosElectronicApprovalInventoryError, match=message):
        validate_electronic_approval_inventory((replace(item, **{field: value}),))


def test_inventory_rejects_policy_and_activation_contradictions() -> None:
    amount = ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[5]
    project = ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[1]
    non_financial = ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[0]

    invalid = (
        replace(amount, amount_policy="OPTIONAL_METADATA"),
        replace(project, project_policy="OPTIONAL"),
        replace(non_financial, amount_policy="REQUIRED"),
        replace(non_financial, activation_blockers=()),
        replace(non_financial, activation_blockers=("bad",)),
    )
    messages = (
        "amount proposal",
        "project application",
        "non-financial aggregate",
        "design candidate",
        "activation blocker",
    )
    for item, message in zip(invalid, messages, strict=True):
        with pytest.raises(EosElectronicApprovalInventoryError, match=message):
            validate_electronic_approval_inventory((item,))


def test_inventory_rejects_empty_duplicates_and_non_contiguous_ordinals() -> None:
    first, second = ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[:2]
    cases = (
        ((), "must not be empty"),
        (
            (first, replace(second, ordinal=first.ordinal)),
            "duplicate inventory ordinal",
        ),
        (
            (first, replace(second, document_type_code=first.document_type_code)),
            "duplicate document type code",
        ),
        (
            (first, replace(second, display_name_ko=first.display_name_ko)),
            "duplicate display name",
        ),
        ((first, replace(second, ordinal=3)), "contiguous"),
    )
    for items, message in cases:
        with pytest.raises(EosElectronicApprovalInventoryError, match=message):
            validate_electronic_approval_inventory(items)


def test_inventory_projection_is_json_ready_and_detached() -> None:
    item = ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[6]
    projected = item.projection()
    assert projected["document_type_code"] == "HR.DIRECT_ATTENDANCE.REQUEST"
    assert projected["activation_blockers"] == [
        "DOMAIN_MEANING_REVIEW_REQUIRED",
        "IMPLEMENTATION_NOT_ADMITTED",
    ]
    projected["activation_blockers"].append("MUTATED")
    assert "MUTATED" not in item.activation_blockers
