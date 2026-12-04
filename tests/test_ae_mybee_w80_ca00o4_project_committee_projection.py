from __future__ import annotations

import json

from nex_ae_api.approval_projection import build_user_approval_projection


def test_project_application_committee_projection_is_user_facing() -> None:
    request_code = "VO00R260001"
    summary = json.dumps(
        {
            "purpose": "PROJECT_APPLICATION",
            "project_request_code": request_code,
            "name": "차세대 개발",
            "purpose_type": "D",
            "requester_subject_id": "employee-1004",
            "project_owner_subject_id": "employee-2001",
            "project_manager_subject_id": "employee-2002",
            "stage_order": 1,
            "stage_count": 2,
        },
        separators=(",", ":"),
        ensure_ascii=False,
    )
    detail = {
        "schema_version": "wc_approval_gate_detail.v1",
        "gate": {
            "schema_version": "human_gate_view.p8.v1",
            "gate_id": "b4000000-0000-4000-8000-000000000010",
            "approval_domain": "BUSINESS_FORMAL",
            "state": "PENDING",
            "title": "Project 신청 결재",
            "summary": summary,
            "action_ref": "/api/v1/approval-gates/b4000000-0000-4000-8000-000000000010",
            "approval_provider_type": "EOS",
            "approval_target_ref": f"eos.project-application:{request_code}",
            "business_operation_id": "b4000000-0000-4000-8000-000000000002",
            "created_at": "2026-12-04T01:00:00Z",
            "expires_at": None,
            "formal_approval": {
                "schema_version": "business_formal_gate_view.p8.v1",
                "current_stage": 1,
                "stage_count": 2,
                "requested_role": "TEAM_LEAD",
                "eos_target_ref": f"eos.project-application:{request_code}",
                "org_unit_id": None,
                "project_id": None,
                "terminal_state": None,
            },
        },
        "created_at": "2026-12-04T01:00:00Z",
        "version": 1,
        "decision_options": ["APPROVE", "REJECT"],
    }

    projection = build_user_approval_projection(tenant_id="VO00", detail=detail)

    assert projection["title"] == "Project 신청 결재"
    assert projection["summary"] == (
        "차세대 개발 Project 신청을 검토해 주세요. (신청코드 VO00R260001)"
    )
    assert projection["requester"]["display_name"] == "employee-1004"
    assert projection["project"]["display_name"] == "VO00R260001 · 차세대 개발"
    assert "project_owner_subject_id" not in projection["summary"]
