from __future__ import annotations

from datetime import UTC, datetime

import nex_eos.approval_line_authority as authority_contract
import pytest
from nex_eos import (
    EOS_METADATA,
    ApprovalLineAuthorityRequest,
    ApprovalLinePrincipalSelection,
    ApprovalLineReferenceSelection,
    ApprovalLineRevisionInput,
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    EosApprovalLineAuthorityError,
    EosApprovalLineAuthorityService,
    SqlAlchemyEosApprovalLineRevisionRepository,
    SqlAlchemyEosApprovalPolicyRepository,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "tenant-ca00t3"
POLICY_ID = "ca00a003-0000-4000-8000-000000000001"
LINE_REVISION_ID = "ca00a003-0000-4000-8000-000000000002"
NOW = datetime(2026, 12, 13, 5, 0, tzinfo=UTC)
HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64
HASH_C = "sha256:" + "c" * 64


class _Candidates:
    def __init__(self, values):
        self.values = values

    def list_eligible_candidates(self, *, position_type, **_kwargs):
        return self.values.get(position_type, ())


class _Authorization:
    def __init__(self, values):
        self.values = values

    def effective_authorization(self, *, tenant_id, subject_id):
        value = dict(self.values[subject_id])
        value.setdefault("tenant_id", tenant_id)
        value.setdefault("subject_id", subject_id)
        value.setdefault("active", True)
        value.setdefault("roles", ["employee"])
        value.setdefault("scopes", ["approval:read"])
        value.setdefault("revision_hash", "d" * 64)
        return value


def _candidate(subject_id: str, display_name: str, role: str, authority_hash: str):
    return {
        "subject_id": subject_id,
        "display_name": display_name,
        "position_type": role,
        "authority_role": role,
        "active": True,
        "authority_hash": authority_hash,
    }


def _stack():
    organization = _Candidates(
        {"TEAM_LEAD": (_candidate("team-lead", "Team Lead", "TEAM_LEAD", HASH_A),)}
    )
    roles = _Candidates(
        {
            "finance_approver": (
                _candidate("finance-1", "Finance One", "finance_approver", HASH_B),
                _candidate("finance-2", "Finance Two", "finance_approver", HASH_C),
            )
        }
    )
    authorization = _Authorization(
        {
            "requester": {},
            "reference-1": {},
            "team-lead": {"scopes": ["approval:decide"]},
            "finance-1": {
                "roles": ["finance_approver"],
                "scopes": ["approval:decide"],
            },
            "finance-2": {
                "roles": ["finance_approver"],
                "scopes": ["approval:decide"],
            },
        }
    )
    return EosApprovalLineAuthorityService(
        organization_candidates=organization,
        role_candidates=roles,
        effective_authorization=authorization,
    )


def _repositories():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    policy_repository = SqlAlchemyEosApprovalPolicyRepository(sessions)
    policy = policy_repository.create_policy(
        ApprovalPolicyInput(
            tenant_id=TENANT,
            approval_policy_id=POLICY_ID,
            policy_key="mybee.document.ca00t3",
            name="CA00T3 authority policy",
            approval_domain="BUSINESS_FORMAL",
            effective_from=NOW,
            transaction_type="MYBEE.DOCUMENT.SUBMIT",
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
    return policy, SqlAlchemyEosApprovalLineRevisionRepository(sessions)


def _request(policy, **overrides):
    values = {
        "tenant_id": TENANT,
        "company_id": "company-ca00t3",
        "project_ids": ("project-ca00t3",),
        "requester_subject_id": "requester",
        "policy": policy,
        "effective_at": NOW,
        "references": (
            ApprovalLineReferenceSelection(
                subject_id="reference-1",
                manual_change_reason="Keep the project controller informed",
            ),
        ),
    }
    values.update(overrides)
    return ApprovalLineAuthorityRequest(**values)


def test_ca00t3_resolves_organization_role_pool_and_reference_authority() -> None:
    policy, _repository = _repositories()

    resolution = _stack().resolve(_request(policy))
    projected = resolution.projection()

    assert [entry.line_type for entry in resolution.entries] == [
        "APPROVAL",
        "CONSENT",
        "REFERENCE",
    ]
    assert resolution.entries[0].principal_ref == "team-lead"
    assert resolution.entries[1].routing_mode == "AUTHORITY_ROLE"
    assert resolution.entries[1].authority_role == "finance_approver"
    assert resolution.entries[2].mandatory is False
    assert projected["requester_authority_hash"].startswith("sha256:")
    assert projected["resolution_hash"].startswith("sha256:")
    assert len(projected["candidate_sets"][1]["candidates"]) == 2


def test_ca00t3_direct_consent_selection_freezes_against_role_policy() -> None:
    policy, repository = _repositories()
    selection = ApprovalLinePrincipalSelection(
        line_type="CONSENT",
        line_order=1,
        subject_id="finance-2",
        manual_change_reason="Named controller owns this document class",
    )

    resolution = _stack().resolve(_request(policy, principal_selections=(selection,)))
    frozen = repository.freeze(
        ApprovalLineRevisionInput(
            tenant_id=TENANT,
            line_revision_id=LINE_REVISION_ID,
            idempotency_key="ca00t3-freeze-1",
            document_kind="BUSINESS.PROPOSAL",
            document_id="proposal-ca00t3",
            document_revision=1,
            document_hash=HASH_A,
            approval_policy_id=POLICY_ID,
            policy_version=1,
            policy_hash=policy["policy_hash"],
            requester_subject_id="requester",
            requester_org_authority_hash=resolution.requester_authority_hash,
            entries=resolution.entries,
            created_by="requester",
        )
    )

    assert resolution.entries[1].routing_mode == "DIRECT_PRINCIPAL"
    assert resolution.entries[1].principal_ref == "finance-2"
    assert resolution.entries[1].authority_role == "finance_approver"
    assert frozen["entries"][1]["principal_ref"] == "finance-2"


def test_ca00t3_authority_revision_changes_resolution_hash() -> None:
    policy, _repository = _repositories()
    service = _stack()
    original = service.resolve(_request(policy, references=()))
    service._effective_authorization.values["requester"]["revision_hash"] = "e" * 64

    changed = service.resolve(_request(policy, references=()))

    assert changed.requester_authority_hash != original.requester_authority_hash
    assert changed.resolution_hash != original.resolution_hash


@pytest.mark.parametrize(
    "request_update,error_code",
    (
        (
            {
                "principal_selections": (
                    ApprovalLinePrincipalSelection(
                        line_type="CONSENT",
                        line_order=1,
                        subject_id="not-authorized",
                        manual_change_reason="Invalid selection",
                    ),
                )
            },
            "EOS_APPROVAL_LINE_AUTHORITY_DENIED",
        ),
        (
            {"references": (ApprovalLineReferenceSelection(subject_id="team-lead"),)},
            "EOS_APPROVAL_LINE_AUTHORITY_DENIED",
        ),
        (
            {
                "principal_selections": (
                    ApprovalLinePrincipalSelection(
                        line_type="APPROVAL",
                        line_order=3,
                        subject_id="team-lead",
                        manual_change_reason="Wrong line",
                    ),
                )
            },
            "EOS_APPROVAL_LINE_AUTHORITY_INVALID",
        ),
    ),
)
def test_ca00t3_invalid_selection_fails_closed(request_update, error_code) -> None:
    policy, _repository = _repositories()

    with pytest.raises(EosApprovalLineAuthorityError) as caught:
        _stack().resolve(_request(policy, **request_update))

    assert caught.value.error_code == error_code


def test_ca00t3_inactive_or_cross_tenant_authority_fails_closed() -> None:
    policy, _repository = _repositories()
    service = _stack()
    service._effective_authorization.values["requester"]["active"] = False

    with pytest.raises(EosApprovalLineAuthorityError) as inactive:
        service.resolve(_request(policy))
    assert inactive.value.status_code == 403

    service = _stack()
    service._effective_authorization.values["requester"]["tenant_id"] = "other"
    with pytest.raises(EosApprovalLineAuthorityError) as cross_tenant:
        service.resolve(_request(policy))
    assert cross_tenant.value.status_code == 403


def test_ca00t3_ambiguous_organization_candidate_requires_selection() -> None:
    policy, _repository = _repositories()
    service = _stack()
    service._organization_candidates.values["TEAM_LEAD"] = (
        _candidate("team-lead", "Team Lead", "TEAM_LEAD", HASH_A),
        _candidate("other-lead", "Other Lead", "TEAM_LEAD", HASH_B),
    )

    with pytest.raises(EosApprovalLineAuthorityError) as caught:
        service.resolve(_request(policy))

    assert caught.value.error_code == "EOS_APPROVAL_LINE_AUTHORITY_UNAVAILABLE"


def test_ca00t3_rejects_invalid_request_and_unavailable_consent_pool() -> None:
    policy, _repository = _repositories()
    service = _stack()

    with pytest.raises(EosApprovalLineAuthorityError) as malformed:
        service.resolve(object())
    assert malformed.value.status_code == 422

    service._role_candidates.values["finance_approver"] = ()
    with pytest.raises(EosApprovalLineAuthorityError) as unavailable:
        service.resolve(_request(policy))
    assert unavailable.value.status_code == 503


@pytest.mark.parametrize(
    "authority_update,expected_status",
    (
        ({"revision_hash": "not-a-revision"}, 503),
        ({"roles": "employee"}, 503),
        ({"scopes": "approval:read"}, 503),
        ({"subject_id": "different-subject"}, 403),
    ),
)
def test_ca00t3_malformed_effective_authority_fails_closed(
    authority_update, expected_status
) -> None:
    policy, _repository = _repositories()
    service = _stack()
    service._effective_authorization.values["requester"].update(authority_update)

    with pytest.raises(EosApprovalLineAuthorityError) as caught:
        service.resolve(_request(policy))

    assert caught.value.status_code == expected_status


def test_ca00t3_effective_authority_source_failure_is_unavailable() -> None:
    class _UnavailableAuthorization:
        def effective_authorization(self, **_kwargs):
            raise ConnectionError("OA is unavailable")

    policy, _repository = _repositories()
    service = _stack()
    service._effective_authorization = _UnavailableAuthorization()

    with pytest.raises(EosApprovalLineAuthorityError) as caught:
        service.resolve(_request(policy))

    assert caught.value.status_code == 503
    assert "unavailable" in caught.value.detail


@pytest.mark.parametrize(
    "policy",
    (
        None,
        {"approval_policy_id": POLICY_ID, "version": 1, "policy_hash": HASH_A},
        {
            "approval_policy_id": POLICY_ID,
            "version": 1,
            "policy_hash": HASH_A,
            "stages": ["malformed"],
        },
        {
            "approval_policy_id": POLICY_ID,
            "version": 1,
            "policy_hash": HASH_A,
            "stages": [
                {
                    "execution_order": 2,
                    "line_order": 1,
                    "line_type": "APPROVAL",
                    "position_type": "TEAM_LEAD",
                }
            ],
        },
        {
            "approval_policy_id": POLICY_ID,
            "version": 1,
            "policy_hash": HASH_A,
            "stages": [
                {
                    "execution_order": 1,
                    "line_order": 1,
                    "line_type": "REFERENCE",
                }
            ],
        },
        {
            "approval_policy_id": POLICY_ID,
            "version": 1,
            "policy_hash": HASH_A,
            "stages": [
                {
                    "execution_order": 1,
                    "line_order": 1,
                    "line_type": "APPROVAL",
                    "authority_role": "finance_approver",
                }
            ],
        },
        {
            "approval_policy_id": POLICY_ID,
            "version": 1,
            "policy_hash": HASH_A,
            "stages": [
                {
                    "execution_order": 1,
                    "line_order": 1,
                    "line_type": "CONSENT",
                    "position_type": "TEAM_LEAD",
                }
            ],
        },
        {
            "approval_policy_id": POLICY_ID,
            "version": 1,
            "policy_hash": HASH_A,
            "stages": [],
        },
    ),
)
def test_ca00t3_policy_validation_rejects_malformed_contract(policy) -> None:
    persisted_policy, _repository = _repositories()
    del persisted_policy

    with pytest.raises(EosApprovalLineAuthorityError) as caught:
        _stack().resolve(_request(policy))

    assert caught.value.status_code == 422


def test_ca00t3_selection_and_reference_validation_is_fail_closed() -> None:
    invalid_selections = (
        "invalid",
        (object(),),
        (
            ApprovalLinePrincipalSelection(
                line_type="REFERENCE",
                line_order=1,
                subject_id="reference-1",
                manual_change_reason="Not a blocking line",
            ),
        ),
        (
            ApprovalLinePrincipalSelection(
                line_type="APPROVAL",
                line_order=1,
                subject_id="team-lead",
                manual_change_reason="First",
            ),
            ApprovalLinePrincipalSelection(
                line_type="APPROVAL",
                line_order=1,
                subject_id="team-lead",
                manual_change_reason="Duplicate",
            ),
        ),
    )
    invalid_references = (
        "invalid",
        tuple(
            ApprovalLineReferenceSelection(subject_id=f"reference-{index}")
            for index in range(6)
        ),
        (object(),),
        (
            ApprovalLineReferenceSelection(subject_id="reference-1"),
            ApprovalLineReferenceSelection(subject_id="reference-1"),
        ),
    )

    for selections in invalid_selections:
        with pytest.raises(EosApprovalLineAuthorityError) as caught:
            authority_contract._principal_selections(selections)
        assert caught.value.status_code == 422
    for references in invalid_references:
        with pytest.raises(EosApprovalLineAuthorityError) as caught:
            authority_contract._references(references)
        assert caught.value.status_code == 422


def test_ca00t3_candidate_normalization_skips_ineligible_and_sorts() -> None:
    normalized = authority_contract._candidates(
        (
            object(),
            {"active": False},
            _candidate("requester", "Requester", "TEAM_LEAD", HASH_A),
            _candidate("wrong-role", "Wrong", "GROUP_LEAD", HASH_A),
            _candidate("team-lead", "Zulu", "TEAM_LEAD", HASH_A),
            _candidate("team-lead", "Duplicate", "TEAM_LEAD", HASH_B),
            _candidate("other-lead", "Alpha", "TEAM_LEAD", HASH_C),
        ),
        tenant_id=TENANT,
        expected_role="TEAM_LEAD",
        excluded_subjects={"requester"},
    )

    assert [item["subject_id"] for item in normalized] == [
        "other-lead",
        "team-lead",
    ]

    with pytest.raises(EosApprovalLineAuthorityError) as caught:
        authority_contract._candidates(
            "malformed",
            tenant_id=TENANT,
            expected_role="TEAM_LEAD",
            excluded_subjects=set(),
        )
    assert caught.value.status_code == 503


@pytest.mark.parametrize(
    "call",
    (
        lambda: authority_contract._project_ids("project"),
        lambda: authority_contract._project_ids(("duplicate", "duplicate")),
        lambda: authority_contract._scoped_id("tenant_id", ""),
        lambda: authority_contract._hash_ref("hash", "invalid"),
        lambda: authority_contract._positive_int("version", True),
        lambda: authority_contract._text("reason", "", 10),
        lambda: authority_contract._instant(NOW.replace(tzinfo=None)),
    ),
)
def test_ca00t3_value_contract_helpers_reject_invalid_values(call) -> None:
    with pytest.raises(EosApprovalLineAuthorityError) as caught:
        call()

    assert caught.value.status_code == 422
