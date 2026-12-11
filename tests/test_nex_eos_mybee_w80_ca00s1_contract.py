from __future__ import annotations

import json
from pathlib import Path

from nex_eos import EOS_BUDGET_TABLE, EOS_PROJECT_BUDGET_BINDING_TABLE
from run_migrations import load_migrations

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = (
    ROOT
    / "docs/transition/MyBee_Phase1"
    / "NeX_MyBee_W80_CA00S_Canonical_Budget_Contract_v1.0.json"
)


def _contract() -> dict[str, object]:
    return json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))


def test_ca00s_contract_reconciles_existing_budget_source() -> None:
    contract = _contract()
    baseline = contract["source_baseline"]
    assert baseline["approved_budget_table"] == EOS_BUDGET_TABLE.name
    assert baseline["project_binding_table"] == EOS_PROJECT_BUDGET_BINDING_TABLE.name
    assert baseline["existing_budget_operation"] == "FINANCE.BUDGET.COMMIT"
    assert baseline["existing_binding_operation"] == "PROJECT.BUDGET_BINDING.COMMIT"

    migrations = {item.version for item in load_migrations("nex-eos")}
    assert baseline["nex_eos_migration_head"] in migrations
    assert "2542_eos_budget_project_binding" in migrations


def test_ca00s_contract_freezes_partition_and_revision_semantics() -> None:
    contract = _contract()
    policies = contract["posting_policies"]
    assert policies["default"] == "CHILD_ONLY"
    assert policies["allowed"] == ["CHILD_ONLY", "MOTHER_AND_CHILD"]
    assert policies["requires_business_formal_for_change"] is True

    assert contract["allocation_targets"] == [
        "MOTHER_DIRECT",
        "CHILD_PROJECT",
        "UNALLOCATED_POOL",
    ]
    assert contract["authority_partition"]["equation"] == (
        "APPROVED=MOTHER_DIRECT+SUM(CHILD_PROJECT)+UNALLOCATED_POOL"
    )
    assert contract["revision_rules"] == {
        "budget_current": "MAX_BUDGET_VERSION_PER_BUDGET_ID",
        "binding_current": "MAX_BINDING_VERSION_PER_BINDING_ID",
        "prior_binding_revision_counts_toward_capacity": False,
        "new_budget_revision_implicitly_rebinds_children": False,
        "exact_replay_returns_same_revision": True,
        "same_identity_different_semantics": "CONFLICT",
    }
    assert contract["approved_authority_immutability"] == {
        "tables": [
            "eos_budget_book",
            "eos_budget",
            "eos_project_budget_binding",
        ],
        "database_enforced": True,
        "mutation_policy": "INSERT_NEW_REVISION_ONLY",
    }


def test_ca00s_contract_reserves_additive_migrations_and_product_guards() -> None:
    contract = _contract()
    reservations = contract["migration_reservations"]
    assert [item["version"].split("_", 1)[0] for item in reservations] == [
        "2567",
        "2568",
        "2569",
        "2570",
        "2571",
    ]
    assert [item["slice"] for item in reservations] == [
        "W80-CA00S.2",
        "W80-CA00S.3",
        "W80-CA00S.5",
        "W80-CA00S.6",
        "W80-CA00S.8A",
    ]
    assert all(len(name) <= 63 for name in contract["new_tables"])
    assert contract["reuse"]["new_queue_allowed"] is False
    assert all(contract["productization_guards"].values())
