from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
import run_mybee_w80_ca00za9a_contract_audit as audit

ROOT = Path(__file__).resolve().parents[1]


def _contract():
    return json.loads((ROOT / audit.INVENTORY_PATH).read_text(encoding="utf-8"))


def test_source_contract_audit_does_not_claim_installed_activation():
    result = audit.run_audit()
    assert result["status"] == "PASS" and not result["issues"]
    assert result["evidence_level"] == "SOURCE_CONTRACT_ONLY"
    assert result["runtime_activation"] is False
    assert result["installed_acceptance_passed"] is False
    assert result["stage_b_entry"] == "BLOCK"
    assert len(result["source_bindings"]) == 17
    assert result["contract_hash"].startswith("sha256:")
    assert result["receipt_hash"].startswith("sha256:")


@pytest.mark.parametrize(
    "key",
    [
        "hash_is_authentication",
        "browser_receipts_accepted",
        "operator_context_is_signed",
        "freshness_in_business_identity",
        "historical_approver_reauthorized_on_effect_retry",
        "team_scope_grants_company_access",
        "ordinary_leave_may_issue_credit",
    ],
)
def test_unsafe_authority_policy_is_rejected(key):
    contract = _contract()
    facts = audit.collect_source_facts(contract)
    contract["authority"][key] = True
    assert "authority:" + key in audit.validate_contract(contract, facts)


@pytest.mark.parametrize(
    "section,key,value,expected",
    [
        (
            "topology",
            "effect_chain",
            ["nex-wc", "nex-hr"],
            "ownership:authority_or_delivery_chain",
        ),
        (
            "topology",
            "new_queues",
            ["hr-effect-queue"],
            "topology:unexpected_new_runtime_primitive",
        ),
        (
            "topology",
            "new_tables",
            ["hr_inbox"],
            "topology:unexpected_new_runtime_primitive",
        ),
        (
            "identity",
            "legacy_mapping",
            "PREFIX_EMPLOYEE_NUMBER",
            "identity:unproven_mapping_or_historical_grant",
        ),
        ("delivery", "ack", "AFTER_HTTP_ACCEPT", "delivery:ack"),
        (
            "delivery",
            "committed_decision_replay",
            "REQUIRE_APPROVER_STILL_ACTIVE",
            "delivery:committed_decision_replay",
        ),
        (
            "delivery",
            "append_second_outbox_to_original_operation",
            True,
            "delivery:append_second_outbox_to_original_operation",
        ),
        (
            "delivery",
            "reference_ack_blocks_effect",
            True,
            "delivery:reference_ack_blocks_effect",
        ),
        (
            "delivery",
            "requires_all_blocking_lines",
            False,
            "delivery:requires_all_blocking_lines",
        ),
        (
            "validation_boundaries",
            "threshold_reduction_allowed",
            True,
            "validation:threshold_reduction_allowed",
        ),
        ("validation_boundaries", "full_gate_lanes", 4, "validation:full_gate_lanes"),
    ],
)
def test_reuse_delivery_and_quality_invariants_fail_closed(
    section, key, value, expected
):
    contract = _contract()
    facts = audit.collect_source_facts(contract)
    contract[section][key] = value
    assert expected in audit.validate_contract(contract, facts)


def test_source_symbol_and_table_column_drift_are_detected():
    contract = _contract()
    facts = audit.collect_source_facts(contract)
    facts["eos_transaction"]["symbol_lines"][
        "SqlAlchemyEosBusinessTransactionCoordinator.execute_in_session"
    ] = None
    facts["eos_identity"]["table_columns"]["EOS_EMPLOYEE_PROFILE_TABLE"].remove(
        "subject_id"
    )
    issues = audit.validate_contract(contract, facts)
    assert (
        "source:eos_transaction:SqlAlchemyEosBusinessTransactionCoordinator.execute_in_session"
        in issues
    )
    assert "storage:eos_identity:EOS_EMPLOYEE_PROFILE_TABLE" in issues


def test_source_paths_must_not_escape_repository(tmp_path):
    contract = _contract()
    contract["source_bindings"] = [
        {"id": "escape", "path": "../outside.py", "symbols": []}
    ]
    with pytest.raises(ValueError, match="inside the repository"):
        audit.collect_source_facts(contract, tmp_path)


def test_missing_or_duplicate_bindings_and_removed_operations_are_detected():
    contract = _contract()
    facts = audit.collect_source_facts(contract)
    duplicate = deepcopy(contract["source_bindings"][0])
    contract["source_bindings"].append(duplicate)
    contract["operations"].pop()
    contract["planned_owner_apis"].pop()
    issues = audit.validate_contract(contract, facts)
    assert "source:required_binding_inventory" in issues
    assert "operations:existing_identities_changed" in issues
    assert "operations:proposed_owner_inventory" in issues


def test_runtime_admission_and_resume_order_cannot_be_relabeled_as_closed():
    contract = _contract()
    facts = audit.collect_source_facts(contract)
    contract["runtime_activation"] = True
    contract["stage_b_entry"] = "ALLOW"
    contract["implementation_sequence"].reverse()
    issues = audit.validate_contract(contract, facts)
    assert "admission:contract_is_not_runtime_activation" in issues
    assert "plan:resume_order" in issues


def test_cli_writes_source_receipt_with_no_installation_claim(tmp_path, capsys):
    output = tmp_path / "contract.json"
    assert audit.main(["--summary", "--output", str(output)]) == 0
    assert "level=source_contract_only" in capsys.readouterr().out
    assert json.loads(output.read_text())["stage_b_entry"] == "BLOCK"
