from __future__ import annotations

from mybee_ax.integrations import (
    M1_PROJECT_GET_CAPABILITY_ID,
    M1_PROJECT_LIST_CAPABILITY_ID,
    M1_PROJECT_PNL_GET_CAPABILITY_ID,
    M1_PROJECT_PNL_LIST_CAPABILITY_ID,
    M1_PROPOSAL_GET_CAPABILITY_ID,
    M1_PROPOSAL_LIST_CAPABILITY_ID,
    M1_VOUCHER_GET_CAPABILITY_ID,
    M1_VOUCHER_LIST_CAPABILITY_ID,
)
from nex_ae_api.m1_installed_skill_runtime import (
    _PROJECT_NEUTRAL_READ_CAPABILITIES,
    _TEMPORAL_READ_RESULT_FIELDS,
)


def test_organization_resource_reads_do_not_require_one_project_context() -> None:
    assert _PROJECT_NEUTRAL_READ_CAPABILITIES == {
        M1_PROJECT_LIST_CAPABILITY_ID,
        M1_PROJECT_PNL_LIST_CAPABILITY_ID,
        M1_PROPOSAL_GET_CAPABILITY_ID,
        M1_PROPOSAL_LIST_CAPABILITY_ID,
        M1_VOUCHER_GET_CAPABILITY_ID,
        M1_VOUCHER_LIST_CAPABILITY_ID,
    }
    assert M1_PROJECT_GET_CAPABILITY_ID not in _PROJECT_NEUTRAL_READ_CAPABILITIES
    assert M1_PROJECT_PNL_GET_CAPABILITY_ID not in _PROJECT_NEUTRAL_READ_CAPABILITIES


def test_all_temporal_reads_publish_the_canonical_business_summary() -> None:
    assert _TEMPORAL_READ_RESULT_FIELDS == {
        M1_PROJECT_LIST_CAPABILITY_ID: "project_list_result_json",
        M1_PROJECT_GET_CAPABILITY_ID: "project_get_result_json",
        M1_PROJECT_PNL_LIST_CAPABILITY_ID: "project_pnl_list_result_json",
        M1_PROJECT_PNL_GET_CAPABILITY_ID: "project_pnl_get_result_json",
        M1_PROPOSAL_LIST_CAPABILITY_ID: "proposal_list_result_json",
        M1_PROPOSAL_GET_CAPABILITY_ID: "proposal_get_result_json",
        M1_VOUCHER_LIST_CAPABILITY_ID: "voucher_list_result_json",
        M1_VOUCHER_GET_CAPABILITY_ID: "voucher_get_result_json",
    }
