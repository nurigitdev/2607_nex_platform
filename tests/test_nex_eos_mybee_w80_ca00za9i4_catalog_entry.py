"""Owner command composition using real repositories; not installed authority."""

from datetime import timedelta
from uuid import uuid4

import pytest
from nex_eos.approval_policies import ApprovalPolicyInput, ApprovalPolicyStageInput
from nex_eos.hr_product_commands import HrProductCommandError
from test_nex_eos_mybee_w80_ca00za9g_product_commands import NOW
from test_nex_eos_mybee_w80_ca00za9g_product_commands import product as _product
from test_nex_eos_mybee_w80_ca00za9i1_cancellation_catalog import definition_input
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import policy

product = _product


def command(product):
    service, _, company, _ = product
    identity = str(uuid4())
    service.policies.register_policy(
        ApprovalPolicyInput(
            tenant_id="T100",
            approval_policy_id=identity,
            policy_key="CANCELLATION",
            name="Independent leave cancellation",
            approval_domain="BUSINESS_FORMAL",
            effective_from=NOW - timedelta(days=1),
            stages=(
                ApprovalPolicyStageInput(
                    position_type="TEAM_LEAD", line_type="APPROVAL"
                ),
                ApprovalPolicyStageInput(
                    line_type="CONSENT",
                    routing_mode="AUTHORITY_ROLE",
                    authority_role="hr_approver",
                ),
            ),
        )
    )
    definition = definition_input(
        tenant="T100", rules=policy(approval_policy_id=identity)
    )
    return {
        "company_id": company,
        "definition_id": definition.definition_id,
        "document_type_code": "HR.LEAVE.CANCEL",
        "catalog_version": "cancellation-unit",
        "definition_version": 2,
        "approval_policy_ref": identity,
        "renderer_compatibility_version": 2,
        "template_definition": definition.template_definition,
    }


def test_opt_in_catalog_command_and_replay_preserve_legacy_product(product):
    service, _, company, _ = product
    payload = command(product)
    value = service.publish_cancellation(
        tenant_id="T100", actor_subject_id="operator", payload=payload
    )
    assert value["handler_key"] == "nex_hr.leave_cancellation.v1"
    assert value["canonical_operation_id"] == "HR.LEAVE_CANCELLATION_DEFINITION.PUBLISH"
    assert (
        service.publish_cancellation(
            tenant_id="T100", actor_subject_id="operator", payload=payload
        )
        == value
    )
    for state in ("REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"):
        change = {
            "company_id": company,
            "expected_version": value["activation"]["version"],
            "target_state": state,
            **({"effective_from": NOW.isoformat()} if state == "ACTIVE" else {}),
        }
        value = service.transition_cancellation(
            value["definition_id"],
            tenant_id="T100",
            actor_subject_id="operator",
            payload=change,
        )
        assert value["activation"]["state"] == state
        assert service.transition_cancellation(
            value["definition_id"],
            tenant_id="T100",
            actor_subject_id="operator",
            payload=change,
        )["replayed"]
    with pytest.raises(HrProductCommandError, match="admitted typed HR"):
        service.transition(
            value["definition_id"],
            tenant_id="T100",
            actor_subject_id="operator",
            payload={
                "company_id": company,
                "expected_version": value["activation"]["version"],
                "target_state": "RETIRED",
                "effective_from": NOW.isoformat(),
                "effective_until": (NOW + timedelta(days=1)).isoformat(),
            },
        )


def test_catalog_authority_is_current_company_and_not_an_admin_title(product):
    service, authority, _, _ = product
    payload = command(product)
    authority.denied = True
    from nex_eos.hr_workforce_authority import HrWorkforceAuthorityError

    with pytest.raises(HrWorkforceAuthorityError):
        service.publish_cancellation(
            tenant_id="T100", actor_subject_id="operator", payload=payload
        )
