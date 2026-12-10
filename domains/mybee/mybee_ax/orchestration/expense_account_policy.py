"""Immutable, evidence-aware semantic Account selection for MyBee expenses."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

EXPENSE_ACCOUNT_POLICY_SCHEMA_VERSION = "nex.mybee.expense-account-semantic-policy.v1"
DEFAULT_EXPENSE_ACCOUNT_POLICY = (
    Path(__file__).resolve().parents[2]
    / "config/expense_account_semantic_policy.v1.json"
)


class ExpenseAccountPolicyError(ValueError):
    def __init__(self, error_code: str, detail: str) -> None:
        self.error_code = error_code
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class ExpenseAccountSelection:
    debit_semantic_key: str
    credit_semantic_key: str
    rule_id: str
    selection_mode: str
    policy_hash: str


@dataclass(frozen=True)
class ExpenseAccountRule:
    rule_id: str
    expense_purpose: str
    settlement_method: str
    currencies: tuple[str, ...]
    admitted_evidence_kinds: tuple[str, ...]
    debit_semantic_key: str
    credit_semantic_key: str

    @property
    def account_pair(self) -> tuple[str, str]:
        return self.debit_semantic_key, self.credit_semantic_key


@dataclass(frozen=True)
class ExpenseAccountPolicy:
    policy_id: str
    policy_version: str
    effective_from: date
    rules: tuple[ExpenseAccountRule, ...]
    legacy_debit_semantic_key: str
    legacy_credit_semantic_key: str
    policy_hash: str

    @property
    def admitted_account_pairs(self) -> tuple[tuple[str, str], ...]:
        return tuple(
            dict.fromkeys(
                (
                    *(rule.account_pair for rule in self.rules),
                    (
                        self.legacy_debit_semantic_key,
                        self.legacy_credit_semantic_key,
                    ),
                )
            )
        )

    def select(self, transaction: Mapping[str, object]) -> ExpenseAccountSelection:
        typed_fields = {
            "expense_purpose",
            "settlement_method",
            "evidence_kind",
        }
        present = typed_fields.intersection(transaction)
        if not present:
            return ExpenseAccountSelection(
                debit_semantic_key=self.legacy_debit_semantic_key,
                credit_semantic_key=self.legacy_credit_semantic_key,
                rule_id="HISTORICAL_REPLAY",
                selection_mode="HISTORICAL_REPLAY_ONLY",
                policy_hash=self.policy_hash,
            )
        if present != typed_fields:
            raise ExpenseAccountPolicyError(
                "EXPENSE_ACCOUNT_SEMANTICS_INCOMPLETE",
                "Expense purpose, settlement method, and evidence kind are required together.",
            )
        purpose = _enum("expense_purpose", transaction.get("expense_purpose"))
        settlement = _enum("settlement_method", transaction.get("settlement_method"))
        evidence = _enum("evidence_kind", transaction.get("evidence_kind"))
        currency = _enum("currency", transaction.get("currency"))
        matches = tuple(
            rule
            for rule in self.rules
            if rule.expense_purpose == purpose
            and rule.settlement_method == settlement
            and currency in rule.currencies
            and evidence in rule.admitted_evidence_kinds
        )
        if len(matches) != 1:
            raise ExpenseAccountPolicyError(
                "EXPENSE_ACCOUNT_SEMANTICS_UNSUPPORTED",
                "The expense semantics do not resolve to exactly one admitted Account policy.",
            )
        rule = matches[0]
        return ExpenseAccountSelection(
            debit_semantic_key=rule.debit_semantic_key,
            credit_semantic_key=rule.credit_semantic_key,
            rule_id=rule.rule_id,
            selection_mode="TYPED_POLICY",
            policy_hash=self.policy_hash,
        )


def load_expense_account_policy(
    path: Path = DEFAULT_EXPENSE_ACCOUNT_POLICY,
) -> ExpenseAccountPolicy:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ExpenseAccountPolicyError(
            "EXPENSE_ACCOUNT_POLICY_UNAVAILABLE",
            "Expense Account semantic policy is unavailable.",
        ) from exc
    expected_fields = {
        "schema_version",
        "policy_id",
        "policy_version",
        "effective_from",
        "rules",
        "legacy_replay",
        "policy_hash",
    }
    if not isinstance(value, Mapping) or set(value) != expected_fields:
        raise _invalid("Expense Account semantic policy fields are invalid.")
    expected_hash = semantic_sha256_hash_ref(
        {key: item for key, item in value.items() if key != "policy_hash"}
    )
    if (
        value.get("schema_version") != EXPENSE_ACCOUNT_POLICY_SCHEMA_VERSION
        or value.get("policy_hash") != expected_hash
    ):
        raise _invalid("Expense Account semantic policy admission failed.")
    try:
        effective_from = date.fromisoformat(str(value["effective_from"]))
    except ValueError as exc:
        raise _invalid("Expense Account policy effective date is invalid.") from exc
    raw_rules = value.get("rules")
    if not isinstance(raw_rules, list) or not raw_rules:
        raise _invalid("Expense Account semantic rules are unavailable.")
    rules = tuple(_rule(item) for item in raw_rules)
    identities = {
        (
            item.expense_purpose,
            item.settlement_method,
            item.currencies,
            item.admitted_evidence_kinds,
        )
        for item in rules
    }
    if len(identities) != len(rules) or len({item.rule_id for item in rules}) != len(
        rules
    ):
        raise _invalid("Expense Account semantic rules are ambiguous.")
    legacy = value.get("legacy_replay")
    if not isinstance(legacy, Mapping) or set(legacy) != {
        "mode",
        "debit_semantic_key",
        "credit_semantic_key",
    }:
        raise _invalid("Expense Account historical replay policy is invalid.")
    if legacy.get("mode") != "HISTORICAL_REPLAY_ONLY":
        raise _invalid("Expense Account historical fallback must remain replay-only.")
    return ExpenseAccountPolicy(
        policy_id=_text("policy_id", value["policy_id"]),
        policy_version=_text("policy_version", value["policy_version"]),
        effective_from=effective_from,
        rules=rules,
        legacy_debit_semantic_key=_semantic_key(
            "legacy debit semantic key", legacy["debit_semantic_key"]
        ),
        legacy_credit_semantic_key=_semantic_key(
            "legacy credit semantic key", legacy["credit_semantic_key"]
        ),
        policy_hash=expected_hash,
    )


def _rule(value: object) -> ExpenseAccountRule:
    fields = {
        "rule_id",
        "expense_purpose",
        "settlement_method",
        "currencies",
        "admitted_evidence_kinds",
        "debit_semantic_key",
        "credit_semantic_key",
    }
    if not isinstance(value, Mapping) or set(value) != fields:
        raise _invalid("Expense Account semantic rule fields are invalid.")
    currencies = _enums("currencies", value["currencies"])
    evidence = _enums("admitted_evidence_kinds", value["admitted_evidence_kinds"])
    return ExpenseAccountRule(
        rule_id=_text("rule_id", value["rule_id"]),
        expense_purpose=_enum("expense_purpose", value["expense_purpose"]),
        settlement_method=_enum("settlement_method", value["settlement_method"]),
        currencies=currencies,
        admitted_evidence_kinds=evidence,
        debit_semantic_key=_semantic_key(
            "debit_semantic_key", value["debit_semantic_key"]
        ),
        credit_semantic_key=_semantic_key(
            "credit_semantic_key", value["credit_semantic_key"]
        ),
    )


def _enums(field: str, value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise _invalid(f"{field} is invalid.")
    selected = tuple(_enum(field, item) for item in value)
    if len(selected) != len(set(selected)):
        raise _invalid(f"{field} must be unique.")
    return selected


def _enum(field: str, value: object) -> str:
    selected = _text(field, value)
    if selected != selected.upper() or any(
        character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
        for character in selected
    ):
        raise _invalid(f"{field} is invalid.")
    return selected


def _semantic_key(field: str, value: object) -> str:
    selected = _text(field, value)
    if not selected.startswith("MB-COA-"):
        raise _invalid(f"{field} is invalid.")
    return selected


def _text(field: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 160:
        raise _invalid(f"{field} is invalid.")
    return value.strip()


def _invalid(detail: str) -> ExpenseAccountPolicyError:
    return ExpenseAccountPolicyError("EXPENSE_ACCOUNT_POLICY_INVALID", detail)
