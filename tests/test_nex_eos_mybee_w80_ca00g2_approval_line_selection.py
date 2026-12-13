from __future__ import annotations

import copy
import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from urllib.error import URLError

import nex_eos.business_proposal_approval as approval_module
import pytest
from nex_eos import (
    ApprovalLineSelectionInput,
    EosBusinessProposalApprovalError,
    EosBusinessProposalApprovalService,
)
from nex_eos.business_proposal_approval import (
    EosOrganizationApprovalAuthoritySource,
    HttpOaApprovalCandidateAuthoritySource,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TENANT = "VO00"
PROPOSAL = str(uuid.UUID("00000000-0000-0000-0000-000000008001"))
COMPANY = str(uuid.UUID("00000000-0000-0000-0000-000000008002"))
PROJECT_A = str(uuid.UUID("00000000-0000-0000-0000-000000008003"))
PROJECT_B = str(uuid.UUID("00000000-0000-0000-0000-000000008004"))
POLICY = str(uuid.UUID("00000000-0000-0000-0000-000000008005"))
REQUESTER = "employee-requester"
NOW = datetime(2026, 11, 26, 1, 2, 3, tzinfo=UTC)


def _hash(value: str) -> str:
    return semantic_sha256_hash_ref({"value": value})


def _proposal(*, currency="KRW", state="DRAFT", projects=(PROJECT_A,)):
    return {
        "tenant_id": TENANT,
        "proposal_id": PROPOSAL,
        "company_id": COMPANY,
        "requester_subject_id": REQUESTER,
        "state": state,
        "version": 2,
        "current_revision": {
            "revision_no": 3,
            "transaction_type": "OPERATING_EXPENSE",
            "requested_amount": "1500000.0000",
            "original_currency": currency,
            "project_ids": list(projects),
            "content_hash": _hash("content"),
            "policy_selection_input_hash": _hash("policy-input"),
        },
    }


class Proposals:
    def __init__(self, value=None, *, failure=None):
        self.value = _proposal() if value is None else value
        self.failure = failure

    def get(self, **kwargs):
        if self.failure:
            raise self.failure
        if self.value == {}:
            return None
        if kwargs["requester_subject_id"] != REQUESTER:
            return None
        return copy.deepcopy(self.value)


class Companies:
    def __init__(self, currency="KRW", value=True):
        self.currency = currency
        self.value = value

    def get_legal_entity(self, **kwargs):
        return (
            {"company_id": COMPANY, "functional_currency": self.currency}
            if self.value
            else None
        )


class FxRates:
    def __init__(self, *, failure=None, response=None):
        self.failure = failure
        self.response = response
        self.calls = []

    def resolve_rate(self, **kwargs):
        self.calls.append(kwargs)
        if self.failure:
            raise self.failure
        return self.response or {
            "rate_snapshot_id": str(uuid.UUID("00000000-0000-0000-0000-000000008006")),
            "snapshot_hash": _hash("fx"),
            "normalized_rate": "1400.25",
            "quote_unit": "1",
            "selected_rate_date": "2026-11-26",
        }


def _policy(*, stages=("TEAM_LEAD",), marker="policy"):
    return {
        "approval_policy_id": POLICY,
        "policy_hash": _hash(marker),
        "stages": [
            {
                "stage_order": order,
                "position_type": position,
                "quorum_count": 1,
                "separation_policy": "REQUESTER_EXCLUDED",
            }
            for order, position in enumerate(stages, start=1)
        ],
    }


class Policies:
    def __init__(self, values=None):
        self.values = list(values) if values is not None else [_policy()]
        self.calls = []

    def resolve_policy(self, selection):
        self.calls.append(selection)
        index = min(len(self.calls) - 1, len(self.values) - 1)
        return copy.deepcopy(self.values[index])


class Candidates:
    def __init__(self, *, failure=None, values=None):
        self.failure = failure
        self.values = values
        self.calls = []

    def list_eligible_candidates(self, **kwargs):
        self.calls.append(kwargs)
        if self.failure:
            raise self.failure
        if self.values is not None:
            return copy.deepcopy(self.values)
        position = kwargs["position_type"]
        return [
            {
                "subject_id": f"approver-{position.lower()}",
                "display_name": f"{position} Approver",
                "position_type": position,
                "authority_hash": _hash(position),
                "active": True,
            }
        ]


class RequesterAuthority:
    def __init__(self, *, roles=(), status="ACTIVE", failure=None, revision=7):
        self.roles = list(roles)
        self.status = status
        self.failure = failure
        self.revision = revision
        self.calls = []

    def get_requester_authority(self, **kwargs):
        self.calls.append(kwargs)
        if self.failure:
            raise self.failure
        value = {
            "schema_version": "oa_requester_leadership_authority.v1",
            "tenant_id": kwargs["tenant_id"],
            "subject_id": kwargs["subject_id"],
            "membership_revision": self.revision,
            "status": self.status,
            "roles": self.roles,
        }
        return {**value, "authority_hash": semantic_sha256_hash_ref(value)}


def _runtime(
    *,
    proposal=None,
    company=None,
    fx=None,
    policies=None,
    candidates=None,
    requester_authority=None,
):
    return EosBusinessProposalApprovalService(
        proposal or Proposals(),
        company or Companies(),
        fx or FxRates(),
        policies or Policies(),
        candidates or Candidates(),
        requester_authority=requester_authority,
    )


def _preview(runtime=None, **kwargs):
    return (runtime or _runtime()).preview(
        tenant_id=TENANT,
        proposal_id=PROPOSAL,
        requester_subject_id=REQUESTER,
        effective_at=NOW,
        **kwargs,
    )


class _HttpResponse:
    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self._payload).encode("utf-8")


def test_http_oa_authority_source_admits_candidates_and_requester(monkeypatch):
    payloads = iter(
        (
            {
                "items": [
                    {
                        "subject_id": "approver-team",
                        "position_type": "TEAM_LEAD",
                    }
                ]
            },
            {
                "membership": {
                    "revision": 9,
                    "status": "ACTIVE",
                    "roles": ["TEAM_LEAD", "employee"],
                    "scopes": ["approval:decide", "approval:read"],
                },
                "subject_registry_snapshot": {
                    "subject": {"display_name": "Team Lead"}
                },
            },
        )
    )
    calls = []

    def fake_urlopen(request, *, timeout):
        calls.append((request.full_url, timeout, request.headers))
        return _HttpResponse(next(payloads))

    monkeypatch.setattr(approval_module, "urlopen", fake_urlopen)
    source = HttpOaApprovalCandidateAuthoritySource(
        base_url="http://nex-oa/", service_token=" service-token ", timeout_seconds=3
    )

    candidates = source.list_eligible_candidates(
        tenant_id=TENANT,
        company_id=COMPANY,
        project_ids=(PROJECT_A,),
        position_type="TEAM_LEAD",
        effective_at=NOW,
    )
    authority = source.get_requester_authority(
        tenant_id=TENANT, subject_id=REQUESTER
    )

    assert candidates[0]["subject_id"] == "approver-team"
    assert authority["roles"] == ["TEAM_LEAD", "employee"]
    assert authority["scopes"] == ["approval:decide", "approval:read"]
    assert authority["display_name"] == "Team Lead"
    assert authority["authority_hash"] == semantic_sha256_hash_ref(
        {key: value for key, value in authority.items() if key != "authority_hash"}
    )
    assert len(calls) == 2
    assert all(call[1] == 3 for call in calls)
    assert all(call[2]["Authorization"] == "Bearer service-token" for call in calls)


def test_http_oa_authority_source_fails_closed_for_token_transport_and_shapes(
    monkeypatch,
):
    source = HttpOaApprovalCandidateAuthoritySource(
        base_url="http://nex-oa", service_token=""
    )
    with pytest.raises(RuntimeError, match="service token"):
        source.list_eligible_candidates(
            tenant_id=TENANT,
            company_id=COMPANY,
            project_ids=(),
            position_type="TEAM_LEAD",
            effective_at=NOW,
        )
    with pytest.raises(RuntimeError, match="service token"):
        source.get_requester_authority(tenant_id=TENANT, subject_id=REQUESTER)

    admitted = HttpOaApprovalCandidateAuthoritySource(
        base_url="http://nex-oa", service_token="token"
    )
    monkeypatch.setattr(
        approval_module,
        "urlopen",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(URLError("offline")),
    )
    with pytest.raises(RuntimeError, match="candidate request failed"):
        admitted.list_eligible_candidates(
            tenant_id=TENANT,
            company_id=COMPANY,
            project_ids=(),
            position_type="TEAM_LEAD",
            effective_at=NOW,
        )
    with pytest.raises(RuntimeError, match="requester authority request failed"):
        admitted.get_requester_authority(tenant_id=TENANT, subject_id=REQUESTER)

    malformed = iter(
        (
            {"items": {}},
            {"membership": []},
            {"membership": {"roles": "TEAM_LEAD"}},
            {
                "membership": {
                    "revision": 9,
                    "status": "ACTIVE",
                    "roles": ["employee"],
                    "scopes": ["workspace:use"],
                },
                "subject_registry_snapshot": {},
            },
        )
    )
    monkeypatch.setattr(
        approval_module,
        "urlopen",
        lambda *_args, **_kwargs: _HttpResponse(next(malformed)),
    )
    with pytest.raises(TypeError, match="candidate response"):
        admitted.list_eligible_candidates(
            tenant_id=TENANT,
            company_id=COMPANY,
            project_ids=(),
            position_type="TEAM_LEAD",
            effective_at=NOW,
        )
    with pytest.raises(TypeError, match="authority response"):
        admitted.get_requester_authority(tenant_id=TENANT, subject_id=REQUESTER)
    with pytest.raises(TypeError, match="roles"):
        admitted.get_requester_authority(tenant_id=TENANT, subject_id=REQUESTER)
    with pytest.raises(TypeError, match="subject"):
        admitted.get_requester_authority(tenant_id=TENANT, subject_id=REQUESTER)


class _OrganizationAuthority:
    def __init__(self, assignments):
        self.assignments = assignments
        self.calls = []

    def resolve_active_approver_assignment_in_ancestry(self, **kwargs):
        self.calls.append(kwargs)
        value = self.assignments.get(kwargs["position_type"])
        return copy.deepcopy(value)


class _OaMembershipAuthority:
    def __init__(self, values):
        self.values = values
        self.calls = []

    def get_requester_authority(self, **kwargs):
        self.calls.append(kwargs)
        value = copy.deepcopy(self.values[kwargs["subject_id"]])
        semantic = {key: item for key, item in value.items() if key != "authority_hash"}
        return {**semantic, "authority_hash": semantic_sha256_hash_ref(semantic)}


class _EffectiveAuthorizationAuthority:
    def __init__(self, value):
        self.value = value
        self.calls = []

    def effective_authorization(self, **kwargs):
        self.calls.append(kwargs)
        return copy.deepcopy(self.value)


def _organization_assignment(position_type, subject_id, marker):
    return {
        "position_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"position:{marker}")),
        "position_type": position_type,
        "org_unit_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"unit:{marker}")),
        "position_assignment_id": str(
            uuid.uuid5(uuid.NAMESPACE_URL, f"assignment:{marker}")
        ),
        "principal_ref_type": "oa.user",
        "principal_id": subject_id,
        "position_assignment_version": 4,
        "org_unit_version": 3,
        "scope_membership_id": str(
            uuid.uuid5(uuid.NAMESPACE_URL, f"membership:{marker}")
        ),
        "scope_membership_version": 2,
    }


def test_organization_authority_resolves_leader_and_keeps_oa_as_identity_sor():
    organization = _OrganizationAuthority(
        {
            "TEAM_LEAD": _organization_assignment(
                "TEAM_LEAD", "team-lead", "team"
            )
        }
    )
    oa = _OaMembershipAuthority(
        {
            "team-lead": {
                "tenant_id": TENANT,
                "subject_id": "team-lead",
                "display_name": "김 팀장",
                "membership_revision": 7,
                "status": "ACTIVE",
                "roles": ["business_approver", "employee"],
                "scopes": ["approval:decide", "approval:read"],
            }
        }
    )
    source = EosOrganizationApprovalAuthoritySource(organization, oa)

    candidates = source.list_eligible_candidates(
        tenant_id=TENANT,
        company_id=COMPANY,
        project_ids=(PROJECT_A,),
        position_type="TEAM_LEAD",
        effective_at=NOW,
        requester_subject_id=REQUESTER,
    )

    assert len(candidates) == 1
    assert candidates[0]["subject_id"] == "team-lead"
    assert candidates[0]["position_type"] == "TEAM_LEAD"
    assert candidates[0]["display_name"] == "김 팀장"
    assert candidates[0]["authority_hash"].startswith("sha256:")
    assert organization.calls[0]["scope_subject_id"] == REQUESTER
    assert oa.calls[0]["subject_id"] == "team-lead"


@pytest.mark.parametrize(
    "status,scopes",
    (("DISABLED", ["approval:decide"]), ("ACTIVE", ["approval:read"])),
)
def test_organization_authority_rejects_inactive_or_unauthorized_leader(
    status, scopes
):
    source = EosOrganizationApprovalAuthoritySource(
        _OrganizationAuthority(
            {
                "TEAM_LEAD": _organization_assignment(
                    "TEAM_LEAD", "team-lead", "team"
                )
            }
        ),
        _OaMembershipAuthority(
            {
                "team-lead": {
                    "tenant_id": TENANT,
                    "subject_id": "team-lead",
                    "display_name": "김 팀장",
                    "membership_revision": 7,
                    "status": status,
                    "roles": ["business_approver"],
                    "scopes": scopes,
                }
            }
        ),
    )

    assert source.list_eligible_candidates(
        tenant_id=TENANT,
        company_id=COMPANY,
        project_ids=(),
        position_type="TEAM_LEAD",
        effective_at=NOW,
        requester_subject_id=REQUESTER,
    ) == ()


@pytest.mark.parametrize(
    "assignment",
    (
        None,
        {
            **_organization_assignment("TEAM_LEAD", "team-lead", "team"),
            "principal_ref_type": "external.user",
        },
    ),
)
def test_organization_authority_rejects_missing_or_non_oa_assignment(assignment):
    source = EosOrganizationApprovalAuthoritySource(
        _OrganizationAuthority({"TEAM_LEAD": assignment}),
        _OaMembershipAuthority({}),
    )

    assert source.list_eligible_candidates(
        tenant_id=TENANT,
        company_id=COMPANY,
        project_ids=(),
        position_type="TEAM_LEAD",
        effective_at=NOW,
        requester_subject_id=REQUESTER,
    ) == ()


def test_organization_authority_derives_requester_leadership_without_oa_role_copy():
    organization = _OrganizationAuthority(
        {
            "PART_LEAD": None,
            "TEAM_LEAD": _organization_assignment(
                "TEAM_LEAD", REQUESTER, "team"
            ),
            "GROUP_LEAD": _organization_assignment(
                "GROUP_LEAD", "group-lead", "group"
            ),
            "CEO": _organization_assignment("CEO", "ceo", "company"),
        }
    )
    source = EosOrganizationApprovalAuthoritySource(
        organization,
        _OaMembershipAuthority(
            {
                REQUESTER: {
                    "tenant_id": TENANT,
                    "subject_id": REQUESTER,
                    "display_name": "요청 팀장",
                    "membership_revision": 11,
                    "status": "ACTIVE",
                    "roles": ["employee"],
                    "scopes": ["workspace:use"],
                }
            }
        ),
    )

    authority = source.get_requester_authority(
        tenant_id=TENANT,
        subject_id=REQUESTER,
        effective_at=NOW,
    )

    assert authority["roles"] == ["employee"]
    assert authority["leadership_position_types"] == ["TEAM_LEAD"]
    assert authority["authority_hash"].startswith("sha256:")


def test_organization_authority_enriches_fresh_oa_authorization_for_signoff():
    organization = _OrganizationAuthority(
        {
            "PART_LEAD": None,
            "TEAM_LEAD": _organization_assignment(
                "TEAM_LEAD", "team-lead", "team"
            ),
            "GROUP_LEAD": _organization_assignment(
                "GROUP_LEAD", "another-lead", "group"
            ),
            "CEO": None,
        }
    )
    effective = _EffectiveAuthorizationAuthority(
        {
            "active": True,
            "tenant_id": TENANT,
            "subject_id": "team-lead",
            "roles": ["business_approver", "employee"],
            "scopes": ["approval:decide"],
            "revision_hash": "b" * 64,
        }
    )
    source = EosOrganizationApprovalAuthoritySource(
        organization,
        _OaMembershipAuthority({}),
        effective_authorization_source=effective,
        clock=lambda: NOW,
    )

    authority = source.effective_authorization(
        tenant_id=TENANT,
        subject_id="team-lead",
    )

    assert authority["roles"] == ["business_approver", "employee"]
    assert authority["leadership_position_types"] == ["TEAM_LEAD"]
    assert effective.calls == [{"tenant_id": TENANT, "subject_id": "team-lead"}]
    assert all(call["effective_at"] == NOW for call in organization.calls)


def test_organization_effective_authority_fails_closed_without_source_or_clock():
    source = EosOrganizationApprovalAuthoritySource(
        _OrganizationAuthority({}),
        _OaMembershipAuthority({}),
    )
    with pytest.raises(RuntimeError, match="not configured"):
        source.effective_authorization(tenant_id=TENANT, subject_id="team-lead")

    malformed_clock = EosOrganizationApprovalAuthoritySource(
        _OrganizationAuthority({}),
        _OaMembershipAuthority({}),
        effective_authorization_source=_EffectiveAuthorizationAuthority({}),
        clock=lambda: NOW.replace(tzinfo=None),
    )
    with pytest.raises(TypeError, match="timezone-aware"):
        malformed_clock.effective_authorization(
            tenant_id=TENANT,
            subject_id="team-lead",
        )


def test_identity_currency_preview_and_exact_line_selection_are_deterministic():
    fx = FxRates()
    runtime = _runtime(fx=fx)
    preview = _preview(runtime, risk_level="LOW")

    assert fx.calls == []
    assert preview["normalized_amount_evidence"]["conversion_kind"] == "IDENTITY"
    assert preview["normalized_amount_evidence"]["normalized_amount"] == "1500000"
    assert preview["approval_policy"]["stages"][0]["position_type"] == "TEAM_LEAD"
    assert preview["required_stages"][0]["candidates"][0]["subject_id"] == (
        "approver-team_lead"
    )
    assert preview["lines"] == {
        "schema_version": "eos_approval_line_preview.v1",
        "approval": [
            {
                "line_type": "APPROVAL",
                "line_order": 1,
                "execution_order": 1,
                "routing_mode": "ORGANIZATION_LADDER",
                "mandatory": True,
                "position_type": "TEAM_LEAD",
                "authority_role": None,
                "reason_code": "ORGANIZATION_HIERARCHY",
                "candidates": preview["required_stages"][0]["candidates"],
            }
        ],
        "consent": [],
        "reference": [],
        "limits": {"approval": 4, "consent": 5, "reference": 5},
    }
    assert preview["line_preview_hash"].startswith("sha256:")

    selection = ApprovalLineSelectionInput(
        preview_hash=preview["preview_hash"],
        proposal_id=PROPOSAL,
        revision_no=3,
        selected_approvers=({"stage_order": 1, "subject_id": "approver-team_lead"},),
    )
    first = runtime.select_line(preview=preview, selection=selection)
    second = runtime.select_line(preview=preview, selection=selection)
    assert first == second
    assert first["approval_line_hash"].startswith("sha256:")


def test_fx_normalization_and_three_stage_route_use_authoritative_inputs():
    fx = FxRates()
    policies = Policies([_policy(stages=("TEAM_LEAD", "GROUP_LEAD", "CEO"))])
    runtime = _runtime(
        proposal=Proposals(_proposal(currency="USD")), fx=fx, policies=policies
    )
    preview = _preview(runtime)

    amount = preview["normalized_amount_evidence"]
    assert amount["conversion_kind"] == "FX_SNAPSHOT"
    assert amount["normalized_amount"] == "2100375000"
    assert amount["rate_snapshot_hash"] == _hash("fx")
    assert fx.calls[0]["base_currency"] == "USD"
    assert fx.calls[0]["quote_currency"] == "KRW"
    assert policies.calls[0].amount == Decimal(2100375000)
    assert [item["position_type"] for item in preview["required_stages"]] == [
        "TEAM_LEAD",
        "GROUP_LEAD",
        "CEO",
    ]


@pytest.mark.parametrize(
    ("roles", "expected_requester", "expected_route"),
    [
        (("employee",), None, ("PART_LEAD", "TEAM_LEAD", "GROUP_LEAD", "CEO")),
        (("PART_LEAD",), "PART_LEAD", ("TEAM_LEAD", "GROUP_LEAD", "CEO")),
        (("TEAM_LEAD",), "TEAM_LEAD", ("GROUP_LEAD", "CEO")),
        (("GROUP_LEAD",), "GROUP_LEAD", ("CEO",)),
        (("PART_LEAD", "TEAM_LEAD"), "TEAM_LEAD", ("GROUP_LEAD", "CEO")),
    ],
)
def test_requester_relative_route_starts_above_fresh_oa_leadership(
    roles, expected_requester, expected_route
):
    authority = RequesterAuthority(roles=roles)
    runtime = _runtime(
        policies=Policies(
            [_policy(stages=("PART_LEAD", "TEAM_LEAD", "GROUP_LEAD", "CEO"))]
        ),
        requester_authority=authority,
    )

    preview = _preview(runtime)

    assert tuple(
        stage["position_type"] for stage in preview["required_stages"]
    ) == expected_route
    assert preview["requester_authority"]["requester_position_type"] == (
        expected_requester
    )
    assert preview["requester_authority"]["executable_route"] == list(
        expected_route
    )
    assert authority.calls == [
            {
                "tenant_id": TENANT,
                "subject_id": REQUESTER,
                "effective_at": NOW,
            }
    ]


@pytest.mark.parametrize(
    ("authority", "expected"),
    [
        (RequesterAuthority(status="SUSPENDED"), "DENIED"),
        (RequesterAuthority(roles=("CEO",)), "DENIED"),
        (RequesterAuthority(failure=RuntimeError("offline")), "UNAVAILABLE"),
    ],
)
def test_requester_relative_route_fails_closed(authority, expected):
    runtime = _runtime(
        policies=Policies(
            [_policy(stages=("PART_LEAD", "TEAM_LEAD", "GROUP_LEAD", "CEO"))]
        ),
        requester_authority=authority,
    )

    with pytest.raises(EosBusinessProposalApprovalError) as caught:
        _preview(runtime)

    assert expected in caught.value.error_code


def test_requester_relative_route_preserves_typed_errors_and_rejects_bad_evidence():
    typed = EosBusinessProposalApprovalError(
        "UPSTREAM_TYPED", "typed", status_code=503, retryable=True
    )
    with pytest.raises(EosBusinessProposalApprovalError) as caught:
        _preview(
            _runtime(
                policies=Policies([_policy(stages=("TEAM_LEAD",))]),
                requester_authority=RequesterAuthority(failure=typed),
            )
        )
    assert caught.value is typed

    for roles, revision in (("TEAM_LEAD", 7), (("employee",), "bad"), (("employee",), 0)):
        authority = RequesterAuthority()
        authority.get_requester_authority = lambda roles=roles, revision=revision, **_kwargs: {
            "status": "ACTIVE",
            "roles": roles,
            "membership_revision": revision,
            "authority_hash": _hash("requester"),
        }
        with pytest.raises(EosBusinessProposalApprovalError) as malformed:
            _preview(
                _runtime(
                    policies=Policies([_policy(stages=("TEAM_LEAD",))]),
                    requester_authority=authority,
                )
            )
        assert malformed.value.error_code.endswith(("UNAVAILABLE", "INVALID"))


@pytest.mark.parametrize(
    "stages",
    [
        ("TEAM_LEAD", "PART_LEAD"),
        ("TEAM_LEAD", "TEAM_LEAD"),
        ("CEO", "CHAIRMAN"),
    ],
)
def test_business_proposal_route_rejects_noncanonical_or_above_ceo(stages):
    runtime = _runtime(policies=Policies([_policy(stages=stages)]))

    with pytest.raises(EosBusinessProposalApprovalError) as caught:
        _preview(runtime)

    assert caught.value.error_code == "BUSINESS_PROPOSAL_APPROVAL_INVALID"


def test_project_set_requires_one_policy_semantics_and_passes_scope_to_oa():
    candidates = Candidates()
    runtime = _runtime(
        proposal=Proposals(_proposal(projects=(PROJECT_A, PROJECT_B))),
        policies=Policies([_policy(), _policy()]),
        candidates=candidates,
    )
    preview = _preview(runtime)
    assert preview["approval_policy_id"] == POLICY
    assert candidates.calls[0]["project_ids"] == (PROJECT_A, PROJECT_B)

    with pytest.raises(EosBusinessProposalApprovalError) as caught:
        _preview(
            _runtime(
                proposal=Proposals(_proposal(projects=(PROJECT_A, PROJECT_B))),
                policies=Policies([_policy(marker="a"), _policy(marker="b")]),
            )
        )
    assert caught.value.error_code == "BUSINESS_PROPOSAL_APPROVAL_CONFLICT"


@pytest.mark.parametrize(
    ("runtime", "expected"),
    [
        (_runtime(proposal=Proposals(value={})), "NOT_FOUND"),
        (_runtime(proposal=Proposals(_proposal(state="SUBMITTED"))), "CONFLICT"),
        (_runtime(company=Companies(value=False)), "UNAVAILABLE"),
        (_runtime(policies=Policies([None])), "UNAVAILABLE"),
        (_runtime(candidates=Candidates(values=[])), "UNAVAILABLE"),
        (
            _runtime(
                fx=FxRates(failure=RuntimeError("offline")),
                proposal=Proposals(_proposal(currency="USD")),
            ),
            "UNAVAILABLE",
        ),
        (
            _runtime(candidates=Candidates(failure=RuntimeError("offline"))),
            "UNAVAILABLE",
        ),
    ],
)
def test_preview_fails_closed_for_missing_or_unavailable_authority(runtime, expected):
    with pytest.raises(EosBusinessProposalApprovalError) as caught:
        _preview(runtime)
    assert caught.value.error_code.endswith(expected)


def test_candidate_filter_excludes_requester_inactive_duplicate_and_wrong_role():
    valid = {
        "subject_id": "approver-valid",
        "display_name": "Valid Approver",
        "position_type": "TEAM_LEAD",
        "authority_hash": _hash("valid"),
        "active": True,
    }
    values = [
        {**valid, "subject_id": REQUESTER},
        {**valid, "subject_id": "inactive", "active": False},
        {**valid, "subject_id": "wrong", "position_type": "CEO"},
        valid,
        valid,
    ]
    preview = _preview(_runtime(candidates=Candidates(values=values)))
    assert [
        item["subject_id"] for item in preview["required_stages"][0]["candidates"]
    ] == ["approver-valid"]


def test_candidate_filter_rejects_blank_display_name():
    with pytest.raises(EosBusinessProposalApprovalError) as caught:
        _preview(
            _runtime(
                candidates=Candidates(
                    values=[
                        {
                            "subject_id": "approver-valid",
                            "display_name": "",
                            "position_type": "TEAM_LEAD",
                            "authority_hash": _hash("valid"),
                            "active": True,
                        }
                    ]
                )
            )
        )
    assert caught.value.error_code == "BUSINESS_PROPOSAL_APPROVAL_INVALID"


def test_preview_changes_when_oa_candidate_evidence_changes():
    first = _preview()
    changed = _preview(
        _runtime(
            candidates=Candidates(
                values=[
                    {
                        "subject_id": "approver-team_lead",
                        "display_name": "Changed Authority",
                        "position_type": "TEAM_LEAD",
                        "authority_hash": _hash("changed"),
                        "active": True,
                    }
                ]
            )
        )
    )
    assert first["candidate_evidence_hash"] != changed["candidate_evidence_hash"]
    assert first["preview_hash"] != changed["preview_hash"]


def test_public_methods_rethrow_typed_authority_failures():
    failure = EosBusinessProposalApprovalError(
        "UPSTREAM_TYPED", "typed", status_code=503, retryable=True
    )
    with pytest.raises(EosBusinessProposalApprovalError) as fx_caught:
        _preview(
            _runtime(
                proposal=Proposals(_proposal(currency="USD")),
                fx=FxRates(failure=failure),
            )
        )
    assert fx_caught.value is failure

    with pytest.raises(EosBusinessProposalApprovalError) as oa_caught:
        _preview(_runtime(candidates=Candidates(failure=failure)))
    assert oa_caught.value is failure


@pytest.mark.parametrize(
    "mutator",
    [
        lambda proposal: proposal.pop("current_revision"),
        lambda proposal: proposal["current_revision"].update(requested_amount="bad"),
        lambda proposal: proposal["current_revision"].update(requested_amount="0"),
        lambda proposal: proposal["current_revision"].update(original_currency="K1"),
    ],
)
def test_preview_rejects_malformed_authoritative_proposal(mutator):
    proposal = _proposal()
    mutator(proposal)
    with pytest.raises(EosBusinessProposalApprovalError) as caught:
        _preview(_runtime(proposal=Proposals(proposal)))
    assert caught.value.error_code == "BUSINESS_PROPOSAL_APPROVAL_INVALID"


@pytest.mark.parametrize(
    "response",
    [
        {"normalized_rate": "bad", "quote_unit": "1"},
        {"normalized_rate": "0", "quote_unit": "1"},
        {"normalized_rate": "1", "quote_unit": "bad"},
        {"normalized_rate": "1", "quote_unit": "0"},
    ],
)
def test_preview_rejects_malformed_fx_snapshot(response):
    with pytest.raises(EosBusinessProposalApprovalError) as caught:
        _preview(
            _runtime(
                proposal=Proposals(_proposal(currency="USD")),
                fx=FxRates(response=response),
            )
        )
    assert caught.value.error_code == "BUSINESS_PROPOSAL_APPROVAL_INVALID"


def test_preview_rejects_naive_time_invalid_company_currency_and_candidate_shape():
    runtime = _runtime()
    with pytest.raises(EosBusinessProposalApprovalError):
        runtime.preview(
            tenant_id=TENANT,
            proposal_id=PROPOSAL,
            requester_subject_id=REQUESTER,
            effective_at=datetime(2026, 11, 26),  # noqa: DTZ001 - rejection case
        )
    with pytest.raises(EosBusinessProposalApprovalError):
        _preview(_runtime(company=Companies(currency="K1")))
    with pytest.raises(EosBusinessProposalApprovalError):
        _preview(
            _runtime(
                candidates=Candidates(
                    values=[
                        {
                            "subject_id": "bad subject",
                            "display_name": "Bad",
                            "position_type": "TEAM_LEAD",
                            "authority_hash": _hash("bad"),
                            "active": True,
                        }
                    ]
                )
            )
        )


@pytest.mark.parametrize(
    ("mutation", "expected"),
    [
        (
            lambda preview, selection: selection.__class__(
                **{**selection.__dict__, "preview_hash": _hash("stale")}
            ),
            "CONFLICT",
        ),
        (
            lambda preview, selection: selection.__class__(
                **{**selection.__dict__, "proposal_id": str(uuid.uuid4())}
            ),
            "CONFLICT",
        ),
        (
            lambda preview, selection: selection.__class__(
                **{**selection.__dict__, "revision_no": 2}
            ),
            "CONFLICT",
        ),
        (
            lambda preview, selection: selection.__class__(
                **{**selection.__dict__, "selected_approvers": ()}
            ),
            "INVALID",
        ),
        (
            lambda preview, selection: selection.__class__(
                **{
                    **selection.__dict__,
                    "selected_approvers": (
                        {"stage_order": 2, "subject_id": "approver-team_lead"},
                    ),
                }
            ),
            "INVALID",
        ),
        (
            lambda preview, selection: selection.__class__(
                **{
                    **selection.__dict__,
                    "selected_approvers": (
                        {"stage_order": 1, "subject_id": "unknown"},
                    ),
                }
            ),
            "DENIED",
        ),
    ],
)
def test_line_selection_rejects_stale_malformed_or_ineligible_choices(
    mutation, expected
):
    runtime = _runtime()
    preview = _preview(runtime)
    selection = ApprovalLineSelectionInput(
        preview_hash=preview["preview_hash"],
        proposal_id=PROPOSAL,
        revision_no=3,
        selected_approvers=({"stage_order": 1, "subject_id": "approver-team_lead"},),
    )
    with pytest.raises(EosBusinessProposalApprovalError) as caught:
        runtime.select_line(preview=preview, selection=mutation(preview, selection))
    assert caught.value.error_code.endswith(expected)


@pytest.mark.parametrize(
    "mutator",
    [
        lambda value: value.update(required_stages=[]),
        lambda value: value.update(required_stages="TEAM_LEAD"),
        lambda value: value["required_stages"][0].update(stage_order=2),
        lambda value: value["required_stages"][0].update(candidates="bad"),
        lambda value: value.pop("preview_hash"),
    ],
)
def test_line_selection_rejects_tampered_preview(mutator):
    runtime = _runtime()
    preview = _preview(runtime)
    selection = ApprovalLineSelectionInput(
        preview_hash=preview["preview_hash"],
        proposal_id=PROPOSAL,
        revision_no=3,
        selected_approvers=({"stage_order": 1, "subject_id": "approver-team_lead"},),
    )
    mutator(preview)
    with pytest.raises(EosBusinessProposalApprovalError):
        runtime.select_line(preview=preview, selection=selection)


def test_line_selection_rejects_invalid_input_types_and_scalar_shapes():
    runtime = _runtime()
    preview = _preview(runtime)
    valid = ApprovalLineSelectionInput(
        preview_hash=preview["preview_hash"],
        proposal_id=PROPOSAL,
        revision_no=3,
        selected_approvers=({"stage_order": 1, "subject_id": "approver-team_lead"},),
    )
    invalid = [
        ("not-a-preview", valid),
        (preview, {"selected": "bad"}),
        (
            preview,
            ApprovalLineSelectionInput(
                preview_hash=preview["preview_hash"],
                proposal_id=PROPOSAL,
                revision_no=True,
                selected_approvers=valid.selected_approvers,
            ),
        ),
        (
            preview,
            ApprovalLineSelectionInput(
                preview_hash=preview["preview_hash"],
                proposal_id=PROPOSAL,
                revision_no=3,
                selected_approvers="bad",  # type: ignore[arg-type]
            ),
        ),
        (
            preview,
            ApprovalLineSelectionInput(
                preview_hash=preview["preview_hash"],
                proposal_id=PROPOSAL,
                revision_no=3,
                selected_approvers=("bad",),  # type: ignore[arg-type]
            ),
        ),
    ]
    for preview_value, selection in invalid:
        with pytest.raises(EosBusinessProposalApprovalError):
            runtime.select_line(  # type: ignore[arg-type]
                preview=preview_value, selection=selection
            )


@pytest.mark.parametrize(
    "policy",
    [
        {**_policy(), "stages": []},
        {**_policy(), "stages": "TEAM_LEAD"},
        {**_policy(), "stages": [{**_policy()["stages"][0], "stage_order": 2}]},
        {**_policy(), "stages": [{**_policy()["stages"][0], "quorum_count": 2}]},
        {
            **_policy(),
            "stages": [
                {
                    **_policy()["stages"][0],
                    "line_type": "CONSENT",
                    "line_order": 1,
                    "position_type": None,
                    "routing_mode": "AUTHORITY_ROLE",
                    "authority_role": "finance_approver",
                }
            ],
        },
    ],
)
def test_policy_stage_shape_is_fail_closed(policy):
    with pytest.raises(EosBusinessProposalApprovalError) as caught:
        _preview(_runtime(policies=Policies([policy])))
    assert caught.value.error_code == "BUSINESS_PROPOSAL_APPROVAL_INVALID"
