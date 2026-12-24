from __future__ import annotations

import pytest
from nex_eos.hr_workforce_authority import HrWorkforceAuthorityError
from nex_runtime.hr_authority_contracts import HrWorkforceQuery
from test_nex_eos_mybee_w80_ca00za9b_workforce_authority import NOW, TENANT, owner

__all__ = ["owner"]


@pytest.mark.parametrize(
    "action", ["hr:leave-entitlement:issue", "hr:leave-entitlement:adjust"]
)
def test_current_entitlement_actions_reuse_company_authority_but_reject_inactive_target(
    owner, action
):
    owner.add("inactive-current", owner.team, status="SUSPENDED")
    query = HrWorkforceQuery(
        company_id=owner.company,
        scope_kind="COMPANY",
        action=action,
        business_date=NOW.date(),
        employee_ref="member",
    )
    result = owner.service.resolve_workforce(
        tenant_id=TENANT, actor_subject_id="leader", query=query
    )
    assert result["items"][0]["employee_ref"] == "member"
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        owner.service.resolve_workforce(
            tenant_id=TENANT,
            actor_subject_id="leader",
            query=query.model_copy(update={"employee_ref": "inactive-current"}),
        )
    assert denied.value.code == "HR_EMPLOYEE_INACTIVE"
    owner.authorization.scopes = ["approval:decide"]
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        owner.service.resolve_workforce(
            tenant_id=TENANT, actor_subject_id="leader", query=query
        )
    assert denied.value.status_code == 403
