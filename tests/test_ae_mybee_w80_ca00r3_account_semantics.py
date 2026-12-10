from __future__ import annotations

import json
from pathlib import Path

import pytest
from mybee_ax.orchestration import (
    DEFAULT_EXPENSE_ACCOUNT_POLICY,
    ExpenseAccountPolicyError,
    load_expense_account_policy,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref


def _transaction(**values: str) -> dict[str, str]:
    result = {
        "counterparty_selector": "merchant",
        "amount": "12000.00",
        "currency": "KRW",
        "recognition_date": "2026-12-10",
        "description": "employee expense",
    }
    result.update(values)
    return result


@pytest.mark.parametrize(
    ("purpose", "settlement", "evidence", "debit", "credit"),
    (
        (
            "EMPLOYEE_MEAL",
            "CORPORATE_CARD",
            "CARD_RECEIPT",
            "MB-COA-SGA-EMPLOYEE-BENEFIT",
            "MB-COA-OTHER-PAYABLES",
        ),
        (
            "TRANSPORTATION",
            "PERSONAL_REIMBURSEMENT",
            "RECEIPT",
            "MB-COA-SGA-TRAVEL",
            "MB-COA-OTHER-PAYABLES",
        ),
    ),
)
def test_policy_selects_account_semantics_without_business_identity(
    purpose: str,
    settlement: str,
    evidence: str,
    debit: str,
    credit: str,
) -> None:
    policy = load_expense_account_policy()

    selected = policy.select(
        _transaction(
            expense_purpose=purpose,
            settlement_method=settlement,
            evidence_kind=evidence,
        )
    )

    assert selected.selection_mode == "TYPED_POLICY"
    assert selected.debit_semantic_key == debit
    assert selected.credit_semantic_key == credit
    serialized = json.dumps(selected.__dict__, sort_keys=True)
    assert "VO00" not in serialized
    assert "project" not in serialized.lower()


def test_historical_context_uses_explicit_replay_only_pair() -> None:
    selected = load_expense_account_policy().select(_transaction())

    assert selected.selection_mode == "HISTORICAL_REPLAY_ONLY"
    assert selected.rule_id == "HISTORICAL_REPLAY"
    assert selected.debit_semantic_key == "MB-COA-OTHER-EXPENSE"
    assert selected.credit_semantic_key == "MB-COA-ACCOUNTS-PAYABLE-FX"


@pytest.mark.parametrize(
    "transaction",
    (
        _transaction(expense_purpose="EMPLOYEE_MEAL"),
        _transaction(
            expense_purpose="EMPLOYEE_MEAL",
            settlement_method="PERSONAL_REIMBURSEMENT",
            evidence_kind="RECEIPT",
        ),
        _transaction(
            expense_purpose="EMPLOYEE_MEAL",
            settlement_method="CORPORATE_CARD",
            evidence_kind="CARD_RECEIPT",
            currency="USD",
        ),
    ),
)
def test_incomplete_or_unsupported_semantics_fail_closed(
    transaction: dict[str, str],
) -> None:
    with pytest.raises(ExpenseAccountPolicyError):
        load_expense_account_policy().select(transaction)


def test_policy_loader_rejects_digest_and_ambiguous_rule_drift(
    tmp_path: Path,
) -> None:
    value = json.loads(DEFAULT_EXPENSE_ACCOUNT_POLICY.read_text(encoding="utf-8"))
    value["policy_hash"] = "sha256:" + "0" * 64
    drifted = tmp_path / "drifted.json"
    drifted.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ExpenseAccountPolicyError, match="admission"):
        load_expense_account_policy(drifted)

    value = json.loads(DEFAULT_EXPENSE_ACCOUNT_POLICY.read_text(encoding="utf-8"))
    duplicate = dict(value["rules"][0])
    duplicate["rule_id"] = "ambiguous-copy"
    value["rules"].append(duplicate)
    value["policy_hash"] = semantic_sha256_hash_ref(
        {key: item for key, item in value.items() if key != "policy_hash"}
    )
    ambiguous = tmp_path / "ambiguous.json"
    ambiguous.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ExpenseAccountPolicyError, match="ambiguous"):
        load_expense_account_policy(ambiguous)
