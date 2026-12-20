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
from nex_ae_api.agent_results import _contains_private_content
from nex_ae_api.business_result_summary import build_temporal_read_summary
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


def test_proposal_temporal_summary_omits_private_body_content() -> None:
    summary = build_temporal_read_summary(
        operation_id=M1_PROPOSAL_GET_CAPABILITY_ID,
        owner_result={
            "operation_id": M1_PROPOSAL_GET_CAPABILITY_ID,
            "resource_period": {
                "period_start": "2026-12-01T00:00:00+00:00",
                "period_end": "2027-01-01T00:00:00+00:00",
                "states": ["APPROVED"],
            },
            "item": {
                "proposal_no": "VO00-BP-2026-000001",
                "revision_no": 1,
                "title": "Project 비용 품의",
                "state": "APPROVED",
                "project_codes": ["VO00D260001"],
                "requested_amount": "100000.0000",
                "currency": "KRW",
                "submitted_at": "2026-12-20T01:00:00+00:00",
                "decided_at": "2026-12-20T02:00:00+00:00",
                "content": "private proposal body",
                "attachment_count": 1,
            },
            "authority": {"fresh": True},
            "projection_hash": "sha256:" + "a" * 64,
        },
    )

    assert "content" not in summary["summary"]["items"][0]
    assert _contains_private_content(summary) is False
