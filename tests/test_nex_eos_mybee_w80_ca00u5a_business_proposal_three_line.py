from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import nex_eos.scoped_approvals as scoped_module
import pytest
from nex_eos import (
    EOS_METADATA,
    ApprovalLineSelectionInput,
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    EosApprovalLineAuthorityService,
    EosBusinessProposalApprovalError,
    EosBusinessProposalApprovalService,
    EosBusinessProposalError,
    SqlAlchemyEosApprovalLineRevisionRepository,
    SqlAlchemyEosApprovalPolicyRepository,
)
from nex_eos.business_proposal_lifecycle import (
    EosBusinessProposalLifecycleService,
    _reference_routing_time,
    _same_generic_selection,
    _stage_nominations,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "tenant-ca00u5a"
PROPOSAL = "ca00a05a-0000-4000-8000-000000000001"
COMPANY = "ca00a05a-0000-4000-8000-000000000002"
PROJECT = "ca00a05a-0000-4000-8000-000000000003"
POLICY = "ca00a05a-0000-4000-8000-000000000004"
NOW = datetime(2026, 12, 14, 1, 0, tzinfo=UTC)


def _hash(marker: str) -> str:
    return semantic_sha256_hash_ref({"marker": marker})


class _Proposals:
    def get(self, **_kwargs):
        return {
            "tenant_id": TENANT,
            "proposal_id": PROPOSAL,
            "company_id": COMPANY,
            "requester_subject_id": "requester",
            "state": "DRAFT",
            "version": 1,
            "current_revision": {
                "revision_no": 1,
                "transaction_type": "OPERATING_EXPENSE",
                "requested_amount": "1500000.00",
                "original_currency": "KRW",
                "project_ids": [PROJECT],
                "content_hash": _hash("content"),
                "policy_selection_input_hash": _hash("policy-input"),
            },
        }


class _Companies:
    def get_legal_entity(self, **_kwargs):
        return {"company_id": COMPANY, "functional_currency": "KRW"}


class _Fx:
    def resolve_rate(self, **_kwargs):
        raise AssertionError("KRW identity conversion must not request FX")


class _Policies:
    def __init__(self, policy):
        self.policy = policy

    def resolve_policy(self, _selection):
        return self.policy


class _Candidates:
    def __init__(self, values):
        self.values = values

    def list_eligible_candidates(self, *, position_type, **_kwargs):
        return self.values.get(position_type, ())


class _Authorization:
    def effective_authorization(self, *, tenant_id, subject_id):
        roles = ["finance_approver"] if subject_id.startswith("finance-") else ["employee"]
        return {
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "active": True,
            "roles": roles,
            "scopes": ["approval:read", "approval:decide"],
            "revision_hash": _hash(f"authority:{subject_id}").removeprefix("sha256:"),
        }


def _candidate(subject_id: str, display_name: str, role: str):
    return {
        "subject_id": subject_id,
        "display_name": display_name,
        "position_type": role,
        "authority_role": role,
        "active": True,
        "authority_hash": _hash(f"candidate:{subject_id}"),
    }


def _runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    policy = SqlAlchemyEosApprovalPolicyRepository(sessions).create_policy(
        ApprovalPolicyInput(
            tenant_id=TENANT,
            approval_policy_id=POLICY,
            policy_key="mybee.proposal.ca00u5a",
            name="CA00U.5A proposal policy",
            approval_domain="BUSINESS_FORMAL",
            effective_from=NOW,
            transaction_type="OPERATING_EXPENSE",
            minimum_amount=Decimal(0),
            maximum_amount=Decimal(2000000),
            stages=(
                ApprovalPolicyStageInput("TEAM_LEAD"),
                ApprovalPolicyStageInput(
                    routing_mode="AUTHORITY_ROLE",
                    authority_role="finance_approver",
                    line_type="CONSENT",
                ),
            ),
        )
    )
    organization = _Candidates(
        {
            "TEAM_LEAD": (
                _candidate("team-lead", "Team Lead", "TEAM_LEAD"),
            )
        }
    )
    roles = _Candidates(
        {
            "finance_approver": (
                _candidate("finance-1", "Finance One", "finance_approver"),
                _candidate("finance-2", "Finance Two", "finance_approver"),
            )
        }
    )
    authority = EosApprovalLineAuthorityService(
        organization_candidates=organization,
        role_candidates=roles,
        effective_authorization=_Authorization(),
    )
    revisions = SqlAlchemyEosApprovalLineRevisionRepository(sessions)
    service = EosBusinessProposalApprovalService(
        _Proposals(),
        _Companies(),
        _Fx(),
        _Policies(policy),
        organization,
        line_authority=authority,
        line_revisions=revisions,
    )
    return service, revisions


def _preview(service):
    return service.preview(
        tenant_id=TENANT,
        proposal_id=PROPOSAL,
        requester_subject_id="requester",
        effective_at=NOW,
    )


def test_role_pool_consent_and_reference_freeze_with_legacy_approver_projection():
    service, revisions = _runtime()
    preview = _preview(service)

    line = service.select_line(
        preview=preview,
        selection=ApprovalLineSelectionInput(
            preview_hash=preview["preview_hash"],
            proposal_id=PROPOSAL,
            revision_no=1,
            selected_approvers=(
                {"stage_order": 1, "subject_id": "team-lead"},
            ),
            selected_references=({"subject_id": "reference-1"},),
        ),
    )

    assert line["approval_line_hash"] == line["line_revision_hash"]
    assert line["approvers"][0]["subject_id"] == "team-lead"
    assert [entry["line_type"] for entry in line["entries"]] == [
        "APPROVAL",
        "CONSENT",
        "REFERENCE",
    ]
    assert line["entries"][1]["routing_mode"] == "AUTHORITY_ROLE"
    assert line["entries"][2]["principal_ref"] == "reference-1"
    assert revisions.get(
        tenant_id=TENANT, line_revision_id=line["line_revision_id"]
    )["semantic_hash"] == line["line_revision_hash"]

    replay = service.select_line(
        preview=preview,
        selection=ApprovalLineSelectionInput(
            preview_hash=preview["preview_hash"],
            proposal_id=PROPOSAL,
            revision_no=1,
            selected_approvers=(
                {"stage_order": 1, "subject_id": "team-lead"},
            ),
            selected_references=({"subject_id": "reference-1"},),
        ),
    )
    assert replay["replay"] is True
    assert replay["line_revision_hash"] == line["line_revision_hash"]


def test_direct_consent_freezes_and_changed_replay_conflicts():
    service, _revisions = _runtime()
    preview = _preview(service)
    selection = ApprovalLineSelectionInput(
        preview_hash=preview["preview_hash"],
        proposal_id=PROPOSAL,
        revision_no=1,
        selected_approvers=({"stage_order": 1, "subject_id": "team-lead"},),
        selected_consents=(
            {
                "line_order": 1,
                "subject_id": "finance-2",
                "manual_change_reason": "Named finance owner",
            },
        ),
    )

    line = service.select_line(preview=preview, selection=selection)

    assert line["entries"][1]["routing_mode"] == "DIRECT_PRINCIPAL"
    assert line["entries"][1]["principal_ref"] == "finance-2"

    with pytest.raises(EosBusinessProposalApprovalError) as exc:
        service.select_line(
            preview=preview,
            selection=ApprovalLineSelectionInput(
                preview_hash=preview["preview_hash"],
                proposal_id=PROPOSAL,
                revision_no=1,
                selected_approvers=(
                    {"stage_order": 1, "subject_id": "team-lead"},
                ),
            ),
        )
    assert exc.value.status_code == 409


def test_reference_cannot_duplicate_blocking_principal():
    service, _revisions = _runtime()
    preview = _preview(service)

    with pytest.raises(EosBusinessProposalApprovalError) as exc:
        service.select_line(
            preview=preview,
            selection=ApprovalLineSelectionInput(
                preview_hash=preview["preview_hash"],
                proposal_id=PROPOSAL,
                revision_no=1,
                selected_approvers=(
                    {"stage_order": 1, "subject_id": "team-lead"},
                ),
                selected_references=({"subject_id": "team-lead"},),
            ),
        )

    assert exc.value.status_code == 403


def test_scoped_approval_admits_direct_consent_nomination_without_requiring_pool_nomination():
    stages = (
        {
            "stage_order": 1,
            "line_type": "APPROVAL",
            "line_order": 1,
            "position_type": "TEAM_LEAD",
            "routing_mode": "ORGANIZATION_LADDER",
        },
        {
            "stage_order": 2,
            "line_type": "CONSENT",
            "line_order": 1,
            "position_type": None,
            "authority_role": "finance_approver",
            "routing_mode": "AUTHORITY_ROLE",
        },
    )
    line_hash = _hash("line")
    approval = {
        "stage_order": 1,
        "position_type": "TEAM_LEAD",
        "subject_id": "team-lead",
        "authority_hash": _hash("team-lead"),
        "approval_line_hash": line_hash,
    }
    direct_consent = {
        "stage_order": 2,
        "line_order": 1,
        "line_type": "CONSENT",
        "routing_mode": "DIRECT_PRINCIPAL",
        "authority_role": "finance_approver",
        "subject_id": "finance-2",
        "authority_hash": _hash("finance-2"),
        "approval_line_hash": line_hash,
    }

    admitted = scoped_module._stage_nominations(
        (approval, direct_consent), stages=stages, requester_id="requester"
    )
    role_pool = scoped_module._stage_nominations(
        (approval,), stages=stages, requester_id="requester"
    )

    assert admitted[1]["routing_mode"] == "DIRECT_PRINCIPAL"
    assert admitted[1]["subject_id"] == "finance-2"
    assert role_pool == [approval]


class _ReferenceRouter:
    def __init__(self):
        self.request = None

    def route_references(self, request):
        self.request = request
        return {
            "schema_version": "eos_approval_line_wc_reference_route.v1",
            "references": [{"created": True}],
            "route_hash": _hash("reference-route"),
        }


def test_lifecycle_routes_reference_once_and_preserves_generic_replay_semantics():
    service, revisions = _runtime()
    preview = _preview(service)
    line = service.select_line(
        preview=preview,
        selection=ApprovalLineSelectionInput(
            preview_hash=preview["preview_hash"],
            proposal_id=PROPOSAL,
            revision_no=1,
            selected_approvers=(
                {"stage_order": 1, "subject_id": "team-lead"},
            ),
            selected_references=({"subject_id": "reference-1"},),
        ),
    )
    frozen = revisions.get(
        tenant_id=TENANT, line_revision_id=line["line_revision_id"]
    )
    router = _ReferenceRouter()
    lifecycle = EosBusinessProposalLifecycleService(
        proposals=object(),
        scoped_approvals=object(),
        line_revisions=revisions,
        reference_router=router,
    )
    proposal = {
        "tenant_id": TENANT,
        "company_id": COMPANY,
        "proposal_id": PROPOSAL,
        "proposal_no": "VO00-NVT0-BP-2026-000001",
        "submitted_revision_no": 1,
        "submitted_at": NOW.isoformat(),
        "updated_at": (NOW.replace(hour=2)).isoformat(),
        "current_revision": {
            "title": "Project 비용 품의",
            "project_codes": ["VO00D260001"],
            "requested_amount": "1500000.0000",
            "original_currency": "KRW",
        },
    }

    receipt = lifecycle._route_references(
        proposal, line_revision=frozen, routed_at=NOW
    )
    nominations = _stage_nominations(
        line["approvers"],
        line_revision=frozen,
        approval_line_hash=line["approval_line_hash"],
    )

    assert receipt["references"] == [{"created": True}]
    assert router.request.line_revision_id == line["line_revision_id"]
    assert router.request.target_project_scope_ref == "VO00D260001"
    assert nominations == [
        {
            "stage_order": 1,
            "position_type": "TEAM_LEAD",
            "subject_id": "team-lead",
            "authority_hash": _hash("candidate:team-lead"),
            "approval_line_hash": line["approval_line_hash"],
        }
    ]
    assert _same_generic_selection(
        frozen,
        selected_approvers=(
            {"stage_order": 1, "subject_id": "team-lead"},
        ),
        selected_consents=(),
        selected_references=({"subject_id": "reference-1"},),
    )
    assert not _same_generic_selection(
        frozen,
        selected_approvers=(
            {"stage_order": 1, "subject_id": "team-lead"},
        ),
        selected_consents=(),
        selected_references=({"subject_id": "another-reference"},),
    )

    replay_receipt = lifecycle._route_references(
        proposal, line_revision=frozen, routed_at=None
    )
    assert replay_receipt["references"] == [{"created": True}]
    assert router.request.created_at == NOW


@pytest.mark.parametrize(
    "value",
    (None, "not-an-instant", NOW.replace(tzinfo=None)),
)
def test_reference_routing_time_fails_closed_without_canonical_submission_time(value):
    with pytest.raises(EosBusinessProposalError) as exc:
        _reference_routing_time({"submitted_at": value}, routed_at=None)

    assert exc.value.status_code == 409
