from __future__ import annotations

from dataclasses import replace

import pytest
from nex_eos import (
    CANONICAL_NEW_WRITE_PATH,
    EOS_JOURNAL_HEADER_TABLE,
    EOS_JOURNAL_SEQUENCE_TABLE,
    EXPENSE_LINEAGE_STAGES,
    LEGACY_COMPATIBILITY_PATH,
    EosExpenseLineageContractError,
    EosJournalError,
    build_legacy_journal_no,
    expense_lineage_contract_digest,
    validate_expense_lineage_contract,
)


def test_contract_freezes_canonical_and_legacy_paths() -> None:
    stages = validate_expense_lineage_contract(EXPENSE_LINEAGE_STAGES)

    assert [stage.ordinal for stage in stages] == list(range(1, 11))
    assert tuple(stage.stage_code for stage in stages) == CANONICAL_NEW_WRITE_PATH
    assert "SPEND_EXECUTION" in CANONICAL_NEW_WRITE_PATH
    assert "EVIDENCE_PACKAGE" in CANONICAL_NEW_WRITE_PATH
    assert "SPEND_EXECUTION" not in LEGACY_COMPATIBILITY_PATH
    assert "EVIDENCE_PACKAGE" not in LEGACY_COMPATIBILITY_PATH
    assert [stage.stage_code for stage in stages if stage.write_state == "GAP"] == [
        "SPEND_EXECUTION",
        "EVIDENCE_PACKAGE",
    ]
    assert stages[-1].stage_code == "PROJECT_PNL"
    assert stages[-1].write_state == "DERIVED"
    assert expense_lineage_contract_digest().startswith("sha256:")


@pytest.mark.parametrize(
    ("replacement", "message"),
    (
        ({"stage_code": "bad"}, "stage code"),
        ({"aggregate": ""}, "aggregate"),
        ({"owner": "AE"}, "owner"),
        ({"fact_semantics": "bad"}, "fact semantics"),
        ({"write_state": "ACTIVE"}, "write state"),
    ),
)
def test_contract_rejects_malformed_stage(replacement, message) -> None:
    stages = list(EXPENSE_LINEAGE_STAGES)
    stages[0] = replace(stages[0], **replacement)

    with pytest.raises(EosExpenseLineageContractError, match=message):
        validate_expense_lineage_contract(stages)


def test_contract_rejects_empty_duplicate_order_and_gap_drift() -> None:
    with pytest.raises(EosExpenseLineageContractError, match="must not be empty"):
        validate_expense_lineage_contract(())

    cases = (
        (
            (
                EXPENSE_LINEAGE_STAGES[0],
                replace(EXPENSE_LINEAGE_STAGES[1], ordinal=1),
            ),
            "ordinals",
        ),
        (
            tuple(
                replace(stage, aggregate="Project") if stage.ordinal == 2 else stage
                for stage in EXPENSE_LINEAGE_STAGES
            ),
            "aggregate",
        ),
        (
            tuple(
                replace(stage, stage_code="PROJECT") if stage.ordinal == 2 else stage
                for stage in EXPENSE_LINEAGE_STAGES
            ),
            "duplicate expense lineage stage code",
        ),
        (
            (
                replace(EXPENSE_LINEAGE_STAGES[0], stage_code="BUSINESS_PROPOSAL"),
                replace(EXPENSE_LINEAGE_STAGES[1], stage_code="PROJECT"),
                *EXPENSE_LINEAGE_STAGES[2:],
            ),
            "canonical expense lineage order changed",
        ),
        (
            tuple(reversed(EXPENSE_LINEAGE_STAGES)),
            "ordinals",
        ),
        (
            tuple(
                replace(stage, write_state="REUSED")
                if stage.stage_code == "SPEND_EXECUTION"
                else stage
                for stage in EXPENSE_LINEAGE_STAGES
            ),
            "gap boundary",
        ),
        (
            tuple(
                replace(stage, write_state="REUSED")
                if stage.stage_code == "PROJECT_PNL"
                else stage
                for stage in EXPENSE_LINEAGE_STAGES
            ),
            "Project P&L",
        ),
    )
    for stages, message in cases:
        with pytest.raises(EosExpenseLineageContractError, match=message):
            validate_expense_lineage_contract(stages)


def test_current_period_scoped_sequence_can_project_the_same_journal_number() -> None:
    sequence_primary_key = tuple(
        column.name for column in EOS_JOURNAL_SEQUENCE_TABLE.primary_key.columns
    )
    journal_unique_constraints = {
        tuple(column.name for column in constraint.columns)
        for constraint in EOS_JOURNAL_HEADER_TABLE.constraints
        if getattr(constraint, "name", None) == "ux_eos_journal_no"
    }

    january_number = build_legacy_journal_no(
        tenant_id="VO00", fiscal_year=2026, posting_sequence=1
    )
    february_number = build_legacy_journal_no(
        tenant_id="VO00", fiscal_year=2026, posting_sequence=1
    )

    assert sequence_primary_key == ("tenant_id", "company_id", "period_id")
    assert journal_unique_constraints == {("tenant_id", "company_id", "journal_no")}
    assert january_number == february_number == "VO00-2026-000001"
    assert "period" not in january_number.lower()


@pytest.mark.parametrize(
    ("kwargs", "message"),
    (
        (
            {"tenant_id": "bad value", "fiscal_year": 2026, "posting_sequence": 1},
            "tenant_id",
        ),
        (
            {"tenant_id": "VO00", "fiscal_year": 0, "posting_sequence": 1},
            "fiscal_year",
        ),
        (
            {"tenant_id": "VO00", "fiscal_year": 2026, "posting_sequence": 0},
            "posting_sequence",
        ),
    ),
)
def test_legacy_journal_number_rejects_invalid_inputs(kwargs, message) -> None:
    with pytest.raises(EosJournalError, match=message):
        build_legacy_journal_no(**kwargs)
