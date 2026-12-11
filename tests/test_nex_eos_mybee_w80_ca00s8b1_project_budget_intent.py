from __future__ import annotations

from copy import deepcopy
from datetime import date

import pytest
from nex_eos import (
    EosProjectBudgetIntentError,
    bind_project_budget_intent_to_application,
    normalize_project_budget_intent,
    project_budget_intent_from_application,
    project_budget_intent_hash,
    project_initial_budget_approval_contract,
)


def _rough(**overrides):
    value = {
        "schema_version": "eos_project_budget_intent.v1",
        "mode": "ROUGH",
        "context_kind": "CHILD_PROJECT",
        "requested_posting_policy": None,
        "fiscal_year": 2027,
        "effective_from": "2027-01-01",
        "effective_until": "2027-12-31",
        "rationale": "Initial Project ceiling",
        "rough": {"currency": "KRW", "total_amount": "300000000"},
        "account_lines": [],
    }
    value.update(overrides)
    return value


def _line(
    line_no=1,
    account_code="8110",
    amount="120000000.0000",
    partition_intent=None,
    **overrides,
):
    value = {
        "line_no": line_no,
        "account_code": account_code,
        "currency": "KRW",
        "amount": amount,
        "partition_intent": partition_intent,
        "effective_from": "2027-01-01",
        "effective_until": "2027-12-31",
        "rationale": "External labor",
    }
    value.update(overrides)
    return value


def _detailed(**overrides):
    value = {
        "schema_version": "eos_project_budget_intent.v1",
        "mode": "ACCOUNT_DETAILED",
        "context_kind": "CHILD_PROJECT",
        "requested_posting_policy": None,
        "fiscal_year": 2027,
        "effective_from": "2027-01-01",
        "effective_until": "2027-12-31",
        "rationale": "Account Budget plan",
        "rough": None,
        "account_lines": [_line()],
    }
    value.update(overrides)
    return value


def _application(schema="eos_project_application_draft.v2", **overrides):
    value = {
        "schema_version": schema,
        "start_date": "2027-01-01",
        "end_date": "2027-12-31",
        "name": "Project",
    }
    value.update(overrides)
    return value


def test_rough_intent_is_normalized_and_hash_bound() -> None:
    admitted = normalize_project_budget_intent(_rough())
    assert admitted["rough"] == {
        "currency": "KRW",
        "total_amount": "300000000.0000",
    }
    assert admitted["intent_hash"] == project_budget_intent_hash(admitted)

    reordered = dict(reversed(list(_rough().items())))
    assert normalize_project_budget_intent(reordered) == admitted
    assert normalize_project_budget_intent({**admitted}) == admitted

    with pytest.raises(EosProjectBudgetIntentError, match="does not match"):
        normalize_project_budget_intent(
            {**admitted, "intent_hash": "sha256:" + "0" * 64}
        )
    with pytest.raises(EosProjectBudgetIntentError, match="lowercase SHA-256"):
        normalize_project_budget_intent({**admitted, "intent_hash": "invalid"})


def test_detailed_child_and_mother_semantics_are_canonical() -> None:
    child = normalize_project_budget_intent(_detailed())
    assert child["account_lines"][0]["partition_intent"] is None

    mother = normalize_project_budget_intent(
        _detailed(
            context_kind="ANNUAL_MOTHER",
            requested_posting_policy="CHILD_ONLY",
        )
    )
    assert mother["account_lines"][0]["partition_intent"] == "UNALLOCATED_POOL"

    direct = normalize_project_budget_intent(
        _detailed(
            context_kind="ANNUAL_MOTHER",
            requested_posting_policy="MOTHER_AND_CHILD",
            account_lines=[_line(partition_intent="MOTHER_DIRECT")],
        )
    )
    assert direct["account_lines"][0]["partition_intent"] == "MOTHER_DIRECT"


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (None, "must be an object"),
        ({**_rough(), "unexpected": True}, "fields"),
        ({key: value for key, value in _rough().items() if key != "mode"}, "fields"),
        ({**_rough(), "schema_version": "unknown"}, "unsupported"),
        ({**_rough(), "mode": "MIXED"}, "mode must be"),
        ({**_rough(), "context_kind": "UNKNOWN"}, "context_kind must be"),
        (
            {**_rough(), "requested_posting_policy": "CHILD_ONLY"},
            "cannot request",
        ),
        ({**_rough(), "fiscal_year": True}, "integer"),
        ({**_rough(), "fiscal_year": 1999}, "between"),
        ({**_rough(), "effective_from": "invalid"}, "ISO date"),
        ({**_rough(), "effective_from": object()}, "ISO date"),
        (
            {**_rough(), "effective_from": "2027-12-31", "effective_until": "2027-01-01"},
            "precede",
        ),
        ({**_rough(), "effective_from": "2026-12-31"}, "fiscal_year"),
        ({**_rough(), "effective_until": "2028-01-01"}, "fiscal_year"),
        ({**_rough(), "rationale": " "}, "1 to 2000"),
        ({**_rough(), "rationale": "x" * 2001}, "1 to 2000"),
        ({**_rough(), "rough": None}, "must be an object"),
        (
            {**_rough(), "rough": {"currency": "KRW"}},
            "requires currency",
        ),
        (
            {**_rough(), "rough": {"currency": "krw", "total_amount": "1"}},
            "three-letter",
        ),
        (
            {**_rough(), "rough": {"currency": "KRW", "total_amount": True}},
            "canonical decimal",
        ),
        (
            {**_rough(), "rough": {"currency": "KRW", "total_amount": "-1"}},
            "non-negative",
        ),
        (
            {**_rough(), "rough": {"currency": "KRW", "total_amount": "1.00001"}},
            "four decimal",
        ),
        (
            {**_rough(), "rough": {"currency": "KRW", "total_amount": "invalid"}},
            "canonical decimal",
        ),
        (
            {**_rough(), "rough": {"currency": "KRW", "total_amount": "NaN"}},
            "supported range",
        ),
        (
            {
                **_rough(),
                "rough": {
                    "currency": "KRW",
                    "total_amount": "10000000000000000.0000",
                },
            },
            "supported range",
        ),
        ({**_rough(), "account_lines": [_line()]}, "empty array"),
        ({**_detailed(), "rough": {"currency": "KRW", "total_amount": "1"}}, "cannot include"),
        ({**_detailed(), "account_lines": []}, "1 to 500"),
        ({**_detailed(), "account_lines": ["invalid"]}, "must be an object"),
        (
            {**_detailed(), "account_lines": [{**_line(), "extra": True}]},
            "fields",
        ),
        ({**_detailed(), "account_lines": [_line(line_no=2)]}, "contiguous"),
        ({**_detailed(), "account_lines": [_line(account_code="?")]}, "account_code"),
        ({**_detailed(), "account_lines": [_line(amount="0.0000")]}, "positive"),
        (
            {**_detailed(), "account_lines": [_line(effective_from="2026-12-31")]},
            "inside",
        ),
        (
            {
                **_detailed(),
                "account_lines": [
                    _line(
                        effective_from="2027-06-01",
                        effective_until="2027-05-31",
                    )
                ],
            },
            "precedes",
        ),
        (
            {**_detailed(), "account_lines": [_line(effective_until=None)]},
            "inside",
        ),
        (
            {**_detailed(), "account_lines": [_line(partition_intent="MOTHER_DIRECT")]},
            "cannot choose",
        ),
        (
            _detailed(account_lines=[_line(), _line(line_no=2)]),
            "duplicate",
        ),
        (
            _detailed(
                context_kind="ANNUAL_MOTHER",
                requested_posting_policy="CHILD_ONLY",
                account_lines=[_line(partition_intent="MOTHER_DIRECT")],
            ),
            "requires MOTHER_AND_CHILD",
        ),
    ],
)
def test_invalid_intent_contracts_fail_closed(value, message) -> None:
    with pytest.raises(EosProjectBudgetIntentError, match=message):
        normalize_project_budget_intent(value)


def test_application_v3_binding_preserves_legacy_read_compatibility() -> None:
    legacy = _application()
    assert project_budget_intent_from_application(legacy) is None
    assert project_budget_intent_from_application(
        _application("eos_project_application_draft.v1")
    ) is None

    bound = bind_project_budget_intent_to_application(legacy, _detailed())
    assert bound["schema_version"] == "eos_project_application_draft.v3"
    assert project_budget_intent_from_application(bound) == bound["budget_intent"]
    assert legacy["schema_version"] == "eos_project_application_draft.v2"

    with pytest.raises(EosProjectBudgetIntentError, match="inside Project period"):
        bind_project_budget_intent_to_application(
            _application(start_date="2027-02-01"), _detailed()
        )
    with pytest.raises(EosProjectBudgetIntentError, match="inside Project period"):
        bind_project_budget_intent_to_application(
            _application(end_date="2027-11-30"), _detailed()
        )
    with pytest.raises(EosProjectBudgetIntentError, match="unsupported"):
        bind_project_budget_intent_to_application(_application("unknown"), _detailed())
    with pytest.raises(EosProjectBudgetIntentError, match="requires budget_intent"):
        project_budget_intent_from_application(
            _application("eos_project_application_draft.v3")
        )
    with pytest.raises(EosProjectBudgetIntentError, match="unsupported"):
        project_budget_intent_from_application(_application("unknown"))

    dated = bind_project_budget_intent_to_application(
        _application(start_date=date(2027, 1, 1), end_date=date(2027, 12, 31)),
        _detailed(
            effective_from=date(2027, 1, 1),
            effective_until=date(2027, 12, 31),
            account_lines=[
                _line(
                    effective_from=date(2027, 1, 1),
                    effective_until=date(2027, 12, 31),
                )
            ],
        ),
    )
    assert dated["budget_intent"]["effective_from"] == "2027-01-01"


def test_composite_approval_contract_separates_initial_and_advisory_authority() -> None:
    revision_hash = "sha256:" + "1" * 64
    detailed = normalize_project_budget_intent(_detailed())
    contract = project_initial_budget_approval_contract(
        application_revision_hash=revision_hash,
        budget_intent=detailed,
        expert_advisory_policy="REQUIRED",
    )
    assert contract["finance_stage_required"] is True
    assert contract["finalization_mode"] == "ATOMIC_PROJECT_AND_INITIAL_BUDGET"
    assert contract["required_authorities"] == [
        {"kind": "PROJECT_COMMITTEE", "human_required": True},
        {
            "kind": "FINANCE_REVIEW",
            "human_required": True,
            "required_scope": "finance:budget:approve",
        },
        {"kind": "EXPERT_ADVISORY", "human_required": False, "required": True},
    ]
    replay = project_initial_budget_approval_contract(
        application_revision_hash=revision_hash,
        budget_intent=deepcopy(detailed),
        expert_advisory_policy="REQUIRED",
    )
    assert replay == contract

    rough = project_initial_budget_approval_contract(
        application_revision_hash=revision_hash,
        budget_intent=_rough(),
        expert_advisory_policy="DISABLED",
    )
    assert rough["finalization_mode"] == "PROJECT_WITH_BUDGET_DETAIL_REQUIRED"
    assert rough["finance_stage_required"] is True
    assert all(item["kind"] != "EXPERT_ADVISORY" for item in rough["required_authorities"])

    zero = project_initial_budget_approval_contract(
        application_revision_hash=revision_hash,
        budget_intent=_rough(
            rough={"currency": "KRW", "total_amount": "0.0000"}
        ),
    )
    assert zero["finalization_mode"] == "PROJECT_ONLY"
    assert zero["finance_stage_required"] is False
    assert all(item["kind"] != "FINANCE_REVIEW" for item in zero["required_authorities"])


@pytest.mark.parametrize(
    ("revision_hash", "expert_policy", "message"),
    [
        ("invalid", "OPTIONAL", "application_revision_hash"),
        ("sha256:" + "1" * 64, "UNKNOWN", "expert_advisory_policy"),
    ],
)
def test_composite_approval_contract_rejects_invalid_identity(
    revision_hash, expert_policy, message
) -> None:
    with pytest.raises(EosProjectBudgetIntentError, match=message):
        project_initial_budget_approval_contract(
            application_revision_hash=revision_hash,
            budget_intent=_detailed(),
            expert_advisory_policy=expert_policy,
        )
