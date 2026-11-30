from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXPENSE_LINEAGE_SCHEMA = "eos_project_expense_lineage_contract.v1"
EXPENSE_LINEAGE_OWNERS = frozenset({"EOS", "WC_EOS", "OBJECT_STORAGE_EOS"})
EXPENSE_LINEAGE_WRITE_STATES = frozenset({"REUSED", "GAP", "DERIVED"})


class EosExpenseLineageContractError(ValueError):
    pass


@dataclass(frozen=True)
class ExpenseLineageStage:
    ordinal: int
    stage_code: str
    aggregate: str
    owner: str
    fact_semantics: str
    write_state: str

    def projection(self) -> dict[str, object]:
        return asdict(self)


EXPENSE_LINEAGE_STAGES = (
    ExpenseLineageStage(1, "PROJECT", "Project", "EOS", "SCOPE", "REUSED"),
    ExpenseLineageStage(
        2,
        "BUSINESS_PROPOSAL",
        "BusinessProposal",
        "EOS",
        "REQUESTED_AUTHORITY",
        "REUSED",
    ),
    ExpenseLineageStage(
        3,
        "BUSINESS_APPROVAL",
        "BusinessFormalApproval",
        "WC_EOS",
        "APPROVAL_DECISION",
        "REUSED",
    ),
    ExpenseLineageStage(
        4,
        "APPROVED_DOCUMENT",
        "ApprovedDocumentEnvelope",
        "EOS",
        "APPROVED_ALLOWANCE",
        "REUSED",
    ),
    ExpenseLineageStage(
        5,
        "SPEND_EXECUTION",
        "SpendExecution",
        "EOS",
        "INCURRED_OR_COMMITTED_SPEND",
        "GAP",
    ),
    ExpenseLineageStage(
        6,
        "EVIDENCE_PACKAGE",
        "ExecutionEvidencePackage",
        "OBJECT_STORAGE_EOS",
        "EXTERNAL_TRANSACTION_EVIDENCE",
        "GAP",
    ),
    ExpenseLineageStage(
        7,
        "VOUCHER_CANDIDATE",
        "VoucherCandidate",
        "EOS",
        "ACCOUNTING_DRAFT",
        "REUSED",
    ),
    ExpenseLineageStage(
        8,
        "ACCOUNTING_APPROVAL",
        "AccountingPostingApproval",
        "WC_EOS",
        "ACCOUNTING_AUTHORITY",
        "REUSED",
    ),
    ExpenseLineageStage(
        9,
        "POSTED_JOURNAL",
        "PostedJournal",
        "EOS",
        "ACCOUNTING_ACTUAL",
        "REUSED",
    ),
    ExpenseLineageStage(
        10,
        "PROJECT_PNL",
        "ProjectPnlProjection",
        "EOS",
        "DERIVED_MANAGEMENT_VIEW",
        "DERIVED",
    ),
)

CANONICAL_NEW_WRITE_PATH = tuple(stage.stage_code for stage in EXPENSE_LINEAGE_STAGES)
LEGACY_COMPATIBILITY_PATH = tuple(
    stage.stage_code
    for stage in EXPENSE_LINEAGE_STAGES
    if stage.stage_code not in {"SPEND_EXECUTION", "EVIDENCE_PACKAGE"}
)


def validate_expense_lineage_contract(
    stages: Sequence[ExpenseLineageStage],
) -> tuple[ExpenseLineageStage, ...]:
    items = tuple(stages)
    if not items:
        raise EosExpenseLineageContractError("expense lineage must not be empty")
    if [item.ordinal for item in items] != list(range(1, len(items) + 1)):
        raise EosExpenseLineageContractError(
            "expense lineage ordinals must be contiguous from one"
        )
    codes: set[str] = set()
    aggregates: set[str] = set()
    for item in items:
        if not item.stage_code or item.stage_code != item.stage_code.upper():
            raise EosExpenseLineageContractError("invalid expense lineage stage code")
        if item.stage_code in codes:
            raise EosExpenseLineageContractError("duplicate expense lineage stage code")
        if not item.aggregate or item.aggregate in aggregates:
            raise EosExpenseLineageContractError(
                "duplicate or empty expense lineage aggregate"
            )
        if item.owner not in EXPENSE_LINEAGE_OWNERS:
            raise EosExpenseLineageContractError("invalid expense lineage owner")
        if not item.fact_semantics or item.fact_semantics != item.fact_semantics.upper():
            raise EosExpenseLineageContractError("invalid expense fact semantics")
        if item.write_state not in EXPENSE_LINEAGE_WRITE_STATES:
            raise EosExpenseLineageContractError("invalid expense write state")
        codes.add(item.stage_code)
        aggregates.add(item.aggregate)
    if tuple(item.stage_code for item in items) != CANONICAL_NEW_WRITE_PATH:
        raise EosExpenseLineageContractError("canonical expense lineage order changed")
    gaps = {item.stage_code for item in items if item.write_state == "GAP"}
    if gaps != {"SPEND_EXECUTION", "EVIDENCE_PACKAGE"}:
        raise EosExpenseLineageContractError("expense lineage gap boundary changed")
    if items[-1].write_state != "DERIVED":
        raise EosExpenseLineageContractError("Project P&L must remain derived")
    return items


def expense_lineage_contract_digest(
    stages: Sequence[ExpenseLineageStage] = EXPENSE_LINEAGE_STAGES,
) -> str:
    items = validate_expense_lineage_contract(stages)
    return semantic_sha256_hash_ref(
        {
            "schema_version": EXPENSE_LINEAGE_SCHEMA,
            "canonical_new_write_path": [item.projection() for item in items],
            "legacy_compatibility_path": list(LEGACY_COMPATIBILITY_PATH),
        }
    )


validate_expense_lineage_contract(EXPENSE_LINEAGE_STAGES)


__all__ = (
    "CANONICAL_NEW_WRITE_PATH",
    "EXPENSE_LINEAGE_OWNERS",
    "EXPENSE_LINEAGE_SCHEMA",
    "EXPENSE_LINEAGE_STAGES",
    "EXPENSE_LINEAGE_WRITE_STATES",
    "LEGACY_COMPATIBILITY_PATH",
    "EosExpenseLineageContractError",
    "ExpenseLineageStage",
    "expense_lineage_contract_digest",
    "validate_expense_lineage_contract",
)
