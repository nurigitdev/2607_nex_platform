"""Real organization resolver/repository and OA service; not installed proof."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from nex_eos import (
    OrganizationMembershipInput,
    OrgUnitInput,
    PositionAssignmentInput,
    PositionInput,
)
from nex_eos.business_proposal_approval import EosOrganizationApprovalAuthoritySource
from nex_eos.electronic_approval_workflow import ElectronicApprovalWorkflowError
from nex_oa.human_authority_profiles import resolve_human_authority_profile
from nex_runtime.organization_history_contracts import HISTORY_REVIEW_SCOPE
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from test_nex_eos_mybee_w80_ca00za9h2_history_admission import (
    build_runtime,
    call,
    create_draft,
)


class ComponentMembershipAuthority:
    """Adapt current OA service/registry results, never canned candidate grants."""

    def __init__(self, runtime):
        self.runtime = runtime
        self.calls = []

    def get_requester_authority(self, *, tenant_id, subject_id, effective_at):
        self.calls.append((tenant_id, subject_id, effective_at))
        current = self.runtime.memberships.get_membership(
            tenant_id=tenant_id, subject_id=subject_id
        )
        authorization = self.runtime.oa.effective_authorization(
            tenant_id=tenant_id, subject_id=subject_id
        )
        membership = current["membership"]
        authority = {
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "display_name": current["subject_registry_snapshot"]["subject"][
                "display_name"
            ],
            "status": membership["status"],
            "membership_revision": membership["revision"],
            "roles": authorization["roles"],
            "scopes": authorization["scopes"],
        }
        return {**authority, "authority_hash": semantic_sha256_hash_ref(authority)}


def build_owner():
    runtime = build_runtime()
    membership = ComponentMembershipAuthority(runtime)
    workflow = runtime.eos.app.state.eos_electronic_approval_workflow
    workflow._candidates = EosOrganizationApprovalAuthoritySource(
        runtime.org, membership, effective_authorization_source=runtime.oa
    )
    runtime.workflow = workflow
    runtime.current_membership = membership
    return runtime


@pytest.fixture
def owner():
    runtime = build_owner()
    try:
        yield runtime
    finally:
        runtime.engine.dispose()


def candidates(owner, requester, *, tenant=None):
    return owner.workflow._eligible_candidates(
        tenant_id=tenant or owner.tenant,
        company_id=owner.company,
        project_ids=(),
        requester_subject_id=requester,
        stage={"position_type": "TEAM_LEAD", "separation_policy": "REQUESTER_EXCLUDED"},
        effective_at=datetime.now(UTC),
    )


def add_team(owner, suffix):
    now = datetime.now(UTC) - timedelta(days=1)
    team, part, position = (str(uuid4()) for _ in range(3))
    author, leader = "author-" + suffix, "leader-" + suffix
    for identifier, kind, parent in (
        (team, "TEAM", owner.root),
        (part, "PART", team),
    ):
        owner.org.create_org_unit(
            OrgUnitInput(
                owner.tenant, identifier, kind + suffix, kind, kind, now, parent
            )
        )
    for subject, unit, profile_id in (
        (author, part, "ORDINARY_USER"),
        (leader, team, "ORGANIZATION_HISTORY_REVIEWER"),
    ):
        profile = resolve_human_authority_profile(profile_id)
        owner.memberships.ensure_membership(
            {
                "tenant_id": owner.tenant,
                "subject_id": subject,
                "subject_display_name": subject,
                "roles": list(profile.roles),
                "scopes": list(profile.scopes),
            }
        )
        owner.org.assign_membership(
            OrganizationMembershipInput(
                owner.tenant,
                str(uuid4()),
                unit,
                {"type": "oa.user", "id": subject},
                now,
            )
        )
    owner.org.create_position(PositionInput(owner.tenant, position, "TEAM_LEAD", team))
    owner.org.assign_position(
        PositionAssignmentInput(
            owner.tenant, str(uuid4()), position, {"type": "oa.user", "id": leader}, now
        )
    )
    return author, leader


def test_distinct_requesters_resolve_their_own_current_organization_ancestry(owner):
    first, first_leader = add_team(owner, "alpha")
    second, second_leader = add_team(owner, "beta")
    assert [row["subject_id"] for row in candidates(owner, first)] == [first_leader]
    assert [row["subject_id"] for row in candidates(owner, second)] == [second_leader]
    assert [call[1] for call in owner.current_membership.calls] == [
        first_leader,
        second_leader,
    ]


def test_missing_requester_cross_tenant_and_self_approval_never_choose_a_default(owner):
    with pytest.raises(ElectronicApprovalWorkflowError) as missing:
        candidates(owner, None)
    assert missing.value.status_code == 503
    assert "requester_subject_id" in str(missing.value.__cause__)
    assert candidates(owner, "custodian", tenant="OTHER") == []
    assert owner.current_membership.calls == []
    assert candidates(owner, "reviewer") == []


@pytest.mark.parametrize("removed", ["approval:decide", HISTORY_REVIEW_SCOPE])
def test_public_history_preview_rechecks_current_oa_and_keeps_draft_immutable(
    owner, removed
):
    draft, _ = create_draft(owner)
    before = owner.documents.get_owner(
        tenant_id=owner.tenant,
        document_id=draft["document_id"],
        owner_subject_id="custodian",
    )
    path = (
        f"/api/v1/electronic-approval/documents/{draft['document_id']}:preview-approval"
    )
    payload = {"effective_at": datetime.now(UTC).isoformat()}
    response = call(owner, "POST", path, payload)
    assert response.status_code == 200, response.text
    assert [
        item["subject_id"]
        for item in response.json()["required_stages"][0]["candidates"]
    ] == ["reviewer"]
    assert call(owner, "POST", path, payload, tenant="OTHER").status_code == 404
    current = owner.memberships.get_membership(
        tenant_id=owner.tenant, subject_id="reviewer"
    )["membership"]
    owner.memberships.replace_authority(
        tenant_id=owner.tenant,
        subject_id="reviewer",
        payload={
            "expected_revision": current["revision"],
            "roles": current["roles"],
            "scopes": [scope for scope in current["scopes"] if scope != removed],
        },
    )
    denied = call(owner, "POST", path, payload)
    assert denied.status_code == 503, denied.text
    assert denied.json()["error_code"] == "EOS_EA_WORKFLOW_UNAVAILABLE"
    assert (
        owner.documents.get_owner(
            tenant_id=owner.tenant,
            document_id=draft["document_id"],
            owner_subject_id="custodian",
        )
        == before
    )
