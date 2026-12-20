from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos.authorization import AuthorizationSubjectDenied
from nex_eos.business_proposal_api import register_business_proposal_routes
from nex_eos.business_proposals import (
    EOS_BUSINESS_PROPOSAL_REVISION_TABLE,
    EOS_BUSINESS_PROPOSAL_TABLE,
)
from nex_eos.business_transactions import EOS_METADATA
from nex_eos.organization_proposal_owner import (
    EosOrganizationProposalOwnerError,
    EosOrganizationProposalOwnerService,
    SqlAlchemyEosOrganizationProposalQueryRepository,
)
from nex_eos.organization_resource_cursor import (
    EosOrganizationResourceCursorCodec,
    EosOrganizationResourceCursorError,
)
from nex_eos.scoped_approvals import EOS_SCOPED_APPROVAL_CASE_TABLE
from nex_runtime import DEFAULT_SERVICE_SCOPE, issue_mock_service_token
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "T001"
LEADER = "leader-001"
REVISION = "sha256:" + "a" * 64
SECRET = b"w80-ca00yb4-organization-proposal-owner-secret"
ROOT = Path(__file__).resolve().parents[1]


class AuthoritySource:
    def __init__(self) -> None:
        self.scopes = ["tenant:organization:read", "business:proposal:read"]
        self.revision = REVISION
        self.active = True
        self.failure = None

    def effective_authorization(self, *, tenant_id: str, subject_id: str):
        if self.failure is not None:
            raise self.failure
        return {
            "active": self.active,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": list(self.scopes),
            "revision_hash": self.revision,
        }


class ScopeService:
    def __init__(self, source: AuthoritySource) -> None:
        self.observation_authorizer = SimpleNamespace(authorization_source=source)
        self.requests = []
        self.authorized_override = None

    def resolve(self, **request):
        self.requests.append(request)
        mode = request["roster_time_mode"]
        selector = {"roster_time_mode": mode}
        if mode == "CURRENT":
            subjects = [
                {
                    "subject_id": "member-1",
                    "org_unit_id": "team-a",
                    "observation_time": "2026-12-20T00:00:00.000000+00:00",
                },
                {
                    "subject_id": "member-2",
                    "org_unit_id": "team-a",
                    "observation_time": "2026-12-20T00:00:00.000000+00:00",
                },
            ]
        elif mode == "DURING":
            selector.update(
                period_start=request["period_start"].isoformat(timespec="microseconds"),
                period_end=request["period_end"].isoformat(timespec="microseconds"),
            )
            subjects = [
                {
                    "subject_id": "member-1",
                    "org_unit_id": "team-a",
                    "interval_start": "2026-01-01T00:00:00.000000+00:00",
                    "interval_end": "2026-07-01T00:00:00.000000+00:00",
                },
                {
                    "subject_id": "member-2",
                    "org_unit_id": "team-a",
                    "interval_start": "2026-01-01T00:00:00.000000+00:00",
                    "interval_end": "2027-01-01T00:00:00.000000+00:00",
                },
            ]
        else:
            selector["observation_time"] = request["as_of"].isoformat(
                timespec="microseconds"
            )
            subjects = [
                {
                    "subject_id": "member-1",
                    "org_unit_id": "team-a",
                    "observation_time": selector["observation_time"],
                }
            ]
        if self.authorized_override is not None:
            subjects = self.authorized_override
        return {
            "receipt": {
                "tenant_id": request["tenant_id"],
                "actor_subject_id": request["actor_subject_id"],
                "root_org_unit_id": "team-a",
                "root_org_unit_code": "TEAM-A",
                "oa_current_authority_hash": REVISION,
                "selector": selector,
                "roster_digest": "sha256:" + "b" * 64,
                "selected_member": None,
                "authorized_subject_count": len(subjects),
                "receipt_hash": "sha256:" + "c" * 64,
            },
            "authorized_subjects": subjects,
            "page_receipts": [],
        }


def _case(
    proposal_id: str,
    revision: int,
    requester: str,
    submitted_at: str,
    *,
    state: str = "PENDING",
):
    return {
        "case_id": str(
            uuid.uuid5(uuid.NAMESPACE_URL, f"case:{proposal_id}:{revision}")
        ),
        "subject_ref": f"mybee.business-proposal:{proposal_id}:revision:{revision}",
        "subject_revision": revision,
        "requester_id": requester,
        "state": state,
        "case_hash": "sha256:" + str(revision) * 64,
        "created_at": submitted_at,
        "decided_at": None,
    }


def _proposal(proposal_id: str, revision: int, number: str, title: str):
    return {
        "proposal_id": proposal_id,
        "proposal_no": number,
        "revision_no": revision,
        "document_type": "BUSINESS_PROPOSAL",
        "work_code": "FL0000001",
        "title": title,
        "purpose": "Business purpose",
        "business_justification": "Business justification",
        "transaction_type": "EXPENSE",
        "requested_amount": Decimal(10000),
        "original_currency": "KRW",
        "valid_from": "2026-01-01T00:00:00+00:00",
        "valid_until": None,
        "project_codes": ["T001D260001"],
        "attachment_manifest": [{"attachment_id": "private-id"}],
        "attachment_manifest_hash": "sha256:" + "d" * 64,
        "content_hash": "sha256:" + "e" * 64,
    }


class Repository:
    def __init__(self) -> None:
        first = "81000000-0000-4000-8000-000000000001"
        second = "81000000-0000-4000-8000-000000000002"
        self.cases = [
            _case(first, 2, "member-1", "2026-06-01T00:00:00+00:00", state="APPROVED"),
            _case(first, 1, "member-1", "2026-05-01T00:00:00+00:00", state="REJECTED"),
            _case(second, 1, "member-2", "2026-04-01T00:00:00+00:00"),
        ]
        self.proposals = {
            (first, 1): _proposal(first, 1, "T001-0001-BP-2026-000001", "First v1"),
            (first, 2): _proposal(first, 2, "T001-0001-BP-2026-000001", "First v2"),
            (second, 1): _proposal(second, 1, "T001-0001-BP-2026-000002", "Second"),
        }
        self.case_requests = []

    def submitted_cases(self, **request):
        self.case_requests.append(request)
        return [
            item
            for item in self.cases
            if item["requester_id"] in request["requester_ids"]
            and request["period_start"]
            <= datetime.fromisoformat(item["created_at"])
            < request["period_end"]
        ][: request["maximum_scan"] + 1]

    def proposal_revisions(self, *, identities, **_):
        return {
            identity: self.proposals[identity]
            for identity in identities
            if identity in self.proposals
        }


def _service():
    authority = AuthoritySource()
    scope = ScopeService(authority)
    repository = Repository()
    service = EosOrganizationProposalOwnerService(
        repository=repository,
        organization_scope=scope,
        cursor_codec=EosOrganizationResourceCursorCodec(SECRET),
    )
    return authority, scope, repository, service


def _resource_selector(states=None):
    value = {
        "period_start": "2026-01-01T00:00:00Z",
        "period_end": "2027-01-01T00:00:00Z",
    }
    if states is not None:
        value["states"] = states
    return value


def _organization_selector(mode="CURRENT"):
    value = {
        "scope_mode": "LED_ORGANIZATION",
        "organization_hint": "TEAM-A",
        "roster_time_mode": mode,
    }
    if mode == "AS_OF":
        value["as_of"] = "2026-05-15T00:00:00Z"
    return value


def test_list_deduplicates_revision_cases_and_keeps_private_ids_hidden() -> None:
    _authority, scope, repository, service = _service()
    result = service.list_proposals(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb4-list",
    )

    assert [item["title"] for item in result["items"]] == ["First v2", "Second"]
    assert result["items"][0]["state"] == "APPROVED"
    assert "proposal_id" not in str(result)
    assert "member-1" not in str(result)
    assert "private-id" not in str(result)
    assert repository.case_requests[0]["requester_ids"] == ("member-1", "member-2")
    assert scope.requests[0]["roster_time_mode"] == "CURRENT"


def test_detail_is_separately_authorized_and_omits_attachment_references() -> None:
    _authority, _scope, _repository, service = _service()
    result = service.get_proposal(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        proposal_no="T001-0001-BP-2026-000001",
        correlation_id="yb4-get",
    )

    assert result["item"]["title"] == "First v2"
    assert result["item"]["attachment_count"] == 1
    assert "private-id" not in str(result)

    with pytest.raises(EosOrganizationProposalOwnerError) as missing:
        service.get_proposal(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            proposal_no="T001-0001-BP-2026-999999",
            correlation_id="yb4-missing",
        )
    assert missing.value.status_code == 404


def test_during_scope_applies_submission_time_membership_intersection() -> None:
    _authority, scope, _repository, service = _service()
    result = service.list_proposals(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector("DURING"),
        limit=10,
        cursor=None,
        correlation_id="yb4-during",
    )

    assert [item["title"] for item in result["items"]] == ["First v2", "Second"]
    assert scope.requests[0]["period_start"] == datetime(2026, 1, 1, tzinfo=UTC)


def test_as_of_scope_excludes_later_submission() -> None:
    _authority, _scope, _repository, service = _service()
    result = service.list_proposals(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector("AS_OF"),
        limit=10,
        cursor=None,
        correlation_id="yb4-as-of",
    )

    assert [item["title"] for item in result["items"]] == ["First v1"]


def test_cursor_is_query_bound_and_state_filter_is_applied() -> None:
    _authority, _scope, _repository, service = _service()
    first = service.list_proposals(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        limit=1,
        cursor=None,
        correlation_id="yb4-page-1",
    )
    second = service.list_proposals(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        limit=1,
        cursor=first["next_cursor"],
        correlation_id="yb4-page-2",
    )
    approved = service.list_proposals(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(["APPROVED"]),
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb4-approved",
    )

    assert first["items"][0]["title"] == "First v2"
    assert second["items"][0]["title"] == "Second"
    assert [item["title"] for item in approved["items"]] == ["First v2"]
    with pytest.raises(EosOrganizationResourceCursorError):
        service.list_proposals(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(["SUBMITTED"]),
            organization_selector=_organization_selector(),
            limit=1,
            cursor=first["next_cursor"],
            correlation_id="yb4-cursor-drift",
        )


def test_current_authority_scope_and_selector_fail_closed() -> None:
    authority, _scope, _repository, service = _service()
    authority.scopes = ["tenant:organization:read"]
    with pytest.raises(EosOrganizationProposalOwnerError) as denied:
        service.list_proposals(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb4-denied",
        )
    assert denied.value.error_code == "ORGANIZATION_PROPOSAL_SCOPE_DENIED"

    with pytest.raises(EosOrganizationProposalOwnerError):
        service.list_proposals(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector={"period_start": "2026-01-01T00:00:00Z"},
            organization_selector={"scope_mode": "SELF"},
            limit=0,
            cursor=None,
            correlation_id="yb4-invalid",
        )


def test_temporal_product_routes_are_service_protected_and_shape_checked() -> None:
    _authority, _scope, _repository, service = _service()
    app = FastAPI()
    app.state.eos_business_proposals = None
    app.state.eos_organization_proposal_owner = service
    register_business_proposal_routes(app)
    client = TestClient(app)
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-eos",
        scopes=(DEFAULT_SERVICE_SCOPE,),
    )
    headers = {
        "Authorization": f"Bearer {token.access_token}",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": LEADER,
    }
    payload = {
        "resource_selector": _resource_selector(),
        "organization_scope": _organization_selector(),
        "limit": 10,
    }

    listed = client.post(
        "/internal/v2/business-proposals:temporal-list",
        headers=headers,
        json=payload,
    )
    fetched = client.post(
        "/internal/v2/business-proposals:temporal-get",
        headers=headers,
        json={
            "resource_selector": _resource_selector(),
            "organization_scope": _organization_selector(),
            "proposal_no": "T001-0001-BP-2026-000001",
        },
    )
    invalid = client.post(
        "/internal/v2/business-proposals:temporal-list",
        headers=headers,
        json={"resource_selector": [], "organization_scope": {}},
    )

    assert listed.status_code == 200
    assert fetched.status_code == 200
    assert invalid.status_code == 400
    assert listed.headers["cache-control"] == "no-store, max-age=0"


def test_sqlalchemy_repository_uses_set_queries_and_bounded_scan() -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    proposal_id = "81000000-0000-4000-8000-000000000011"
    case_id = "82000000-0000-4000-8000-000000000011"
    operation_id = "83000000-0000-4000-8000-000000000011"
    company_id = "84000000-0000-4000-8000-000000000011"
    policy_id = "85000000-0000-4000-8000-000000000011"
    submitted_at = datetime(2026, 6, 1, tzinfo=UTC)
    aggregate = {
        "tenant_id": TENANT,
        "proposal_id": proposal_id,
        "company_id": company_id,
        "proposal_no": "T001-0001-BP-2026-000011",
        "requester_subject_id": "member-1",
        "state": "SUBMITTED",
        "current_revision_no": 1,
        "version": 2,
        "submitted_revision_no": 1,
        "approval_policy_id": policy_id,
        "approval_policy_hash": "sha256:" + "1" * 64,
        "approval_preview_hash": "sha256:" + "2" * 64,
        "candidate_evidence_hash": "sha256:" + "3" * 64,
        "approval_line_hash": "sha256:" + "4" * 64,
        "approval_line": [],
        "normalized_amount": Decimal(10000),
        "functional_currency": "KRW",
        "normalization_hash": "sha256:" + "5" * 64,
        "approval_case_id": case_id,
        "approved_envelope_id": None,
        "created_at": submitted_at,
        "updated_at": submitted_at,
        "submitted_at": submitted_at,
        "decided_at": None,
        "withdrawn_at": None,
    }
    revision = {
        "tenant_id": TENANT,
        "proposal_id": proposal_id,
        "revision_no": 1,
        "revision_id": "86000000-0000-4000-8000-000000000011",
        "predecessor_revision_no": None,
        "document_type": "BUSINESS_PROPOSAL",
        "work_code": "FL0000001",
        "title": "Repository proposal",
        "purpose": "Purpose",
        "business_justification": "Justification",
        "transaction_type": "EXPENSE",
        "requested_amount": Decimal(10000),
        "original_currency": "KRW",
        "valid_from": submitted_at,
        "valid_until": None,
        "scope_type": "PROJECT",
        "project_ids": ["87000000-0000-4000-8000-000000000011"],
        "project_codes": ["T001D260011"],
        "attachment_manifest": [],
        "content_hash": "sha256:" + "6" * 64,
        "attachment_manifest_hash": "sha256:" + "7" * 64,
        "policy_selection_input_hash": "sha256:" + "8" * 64,
        "created_by_subject_id": "member-1",
        "created_at": submitted_at,
    }
    case = {
        "tenant_id": TENANT,
        "case_id": case_id,
        "idempotency_key": "yb4-case-11",
        "company_id": company_id,
        "purpose": "DOCUMENT_SIGNOFF",
        "scope_type": "PROJECT",
        "project_set_hash": "sha256:" + "9" * 64,
        "subject_ref": f"mybee.business-proposal:{proposal_id}:revision:1",
        "subject_revision": 1,
        "subject_hash": "sha256:" + "a" * 64,
        "requester_ref_type": "OA_SUBJECT",
        "requester_id": "member-1",
        "approval_policy_id": policy_id,
        "approval_policy_version": 1,
        "approval_policy_hash": "sha256:" + "b" * 64,
        "oa_decision_ref": "oa-decision-11",
        "authorization_revision_hash": REVISION,
        "authorization_checked_at": submitted_at,
        "state": "PENDING",
        "active_stage_order": 1,
        "stage_count": 1,
        "target_role_ref": "TEAM_LEAD",
        "target_approver_ref": None,
        "version": 1,
        "case_hash": "sha256:" + "c" * 64,
        "created_business_operation_id": operation_id,
        "correlation_id": "yb4-case-11",
        "causation_id": "yb4-case-11",
        "expires_at": None,
        "created_at": submitted_at,
        "updated_at": submitted_at,
        "decided_at": None,
    }
    with factory.begin() as session:
        session.execute(EOS_BUSINESS_PROPOSAL_TABLE.insert().values(**aggregate))
        session.execute(
            EOS_BUSINESS_PROPOSAL_REVISION_TABLE.insert().values(**revision)
        )
        session.execute(EOS_SCOPED_APPROVAL_CASE_TABLE.insert().values(**case))

    repository = SqlAlchemyEosOrganizationProposalQueryRepository(factory)
    cases = repository.submitted_cases(
        tenant_id=TENANT,
        requester_ids=["member-1"],
        period_start=datetime(2026, 1, 1, tzinfo=UTC),
        period_end=datetime(2027, 1, 1, tzinfo=UTC),
        maximum_scan=10,
    )
    revisions = repository.proposal_revisions(
        tenant_id=TENANT,
        identities=[(proposal_id, 1)],
    )

    assert [str(item["case_id"]) for item in cases] == [case_id]
    assert revisions[(proposal_id, 1)]["title"] == "Repository proposal"
    with pytest.raises(ValueError, match="1..500"):
        repository.submitted_cases(
            tenant_id=TENANT,
            requester_ids=[],
            period_start=submitted_at,
            period_end=datetime(2027, 1, 1, tzinfo=UTC),
            maximum_scan=10,
        )
    with pytest.raises(ValueError, match="1..5000"):
        repository.proposal_revisions(tenant_id=TENANT, identities=[])
    engine.dispose()


def test_empty_roster_and_scan_limit_fail_closed() -> None:
    _authority, scope, repository, service = _service()
    scope.authorized_override = []
    result = service.list_proposals(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb4-empty",
    )
    assert result["items"] == []
    assert repository.case_requests == []

    scope.authorized_override = None
    service.maximum_scan = 1
    with pytest.raises(EosOrganizationProposalOwnerError) as broad:
        service.list_proposals(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb4-broad",
        )
    assert broad.value.error_code == "ORGANIZATION_PROPOSAL_SCAN_LIMIT_EXCEEDED"


def test_cursor_tamper_and_constructor_bounds_are_rejected() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        EosOrganizationResourceCursorCodec(b"short")
    _authority, _scope, _repository, service = _service()
    first = service.list_proposals(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        limit=1,
        cursor=None,
        correlation_id="yb4-cursor",
    )
    with pytest.raises(EosOrganizationResourceCursorError):
        service.list_proposals(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            limit=1,
            cursor=first["next_cursor"][:-1] + "x",
            correlation_id="yb4-tamper",
        )

    inspected = service.cursor_codec.inspect(
        first["next_cursor"],
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_kind="BUSINESS_PROPOSAL",
    )
    assert inspected["authority_revision"] == REVISION
    with pytest.raises(EosOrganizationResourceCursorError):
        service.cursor_codec.inspect(
            first["next_cursor"],
            tenant_id="OTHER",
            subject_id=LEADER,
            resource_kind="BUSINESS_PROPOSAL",
        )


def test_authority_failures_and_selector_variants_are_typed() -> None:
    authority, _scope, _repository, service = _service()
    authority.failure = AuthorizationSubjectDenied("inactive")
    with pytest.raises(EosOrganizationProposalOwnerError) as inactive:
        service.list_proposals(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb4-inactive",
        )
    assert inactive.value.error_code == "ORGANIZATION_PROPOSAL_SUBJECT_INACTIVE"

    authority.failure = RuntimeError("oa unavailable")
    with pytest.raises(EosOrganizationProposalOwnerError) as unavailable:
        service.list_proposals(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb4-unavailable",
        )
    assert unavailable.value.retryable is True

    authority.failure = None
    authority.revision = REVISION.removeprefix("sha256:")
    accepted = service.list_proposals(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb4-bare-authority",
    )
    assert accepted["authority"]["current_authorization_revision"] == REVISION

    authority.revision = "invalid"
    with pytest.raises(EosOrganizationProposalOwnerError) as invalid_authority:
        service.list_proposals(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb4-invalid-authority",
        )
    assert (
        invalid_authority.value.error_code == "ORGANIZATION_PROPOSAL_AUTHORITY_INVALID"
    )

    authority.revision = "sha256:" + "f" * 64
    with pytest.raises(EosOrganizationProposalOwnerError) as changed:
        service.list_proposals(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb4-changed",
        )
    assert changed.value.error_code == "ORGANIZATION_PROPOSAL_AUTHORITY_CHANGED"


@pytest.mark.parametrize(
    ("resource_selector", "organization_selector"),
    (
        ([], _organization_selector()),
        (
            {
                "period_start": "2027-01-01T00:00:00Z",
                "period_end": "2026-01-01T00:00:00Z",
            },
            _organization_selector(),
        ),
        ({**_resource_selector(), "states": "APPROVED"}, _organization_selector()),
        ({**_resource_selector(), "states": ["UNKNOWN"]}, _organization_selector()),
        (_resource_selector(), {**_organization_selector(), "unknown": True}),
        (_resource_selector(), {**_organization_selector(), "roster_time_mode": "BAD"}),
        (_resource_selector(), None),
    ),
)
def test_invalid_selector_shapes_fail_closed(
    resource_selector, organization_selector
) -> None:
    _authority, _scope, _repository, service = _service()
    with pytest.raises(EosOrganizationProposalOwnerError):
        service.list_proposals(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=resource_selector,
            organization_selector=organization_selector,
            limit=10,
            cursor=None,
            correlation_id="yb4-invalid-selector",
        )


def test_malformed_and_unresolved_submission_cases_are_omitted() -> None:
    _authority, _scope, repository, service = _service()
    repository.cases[0]["subject_ref"] = "not-a-proposal"
    repository.proposals.pop(next(iter(repository.proposals)))

    result = service.list_proposals(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb4-malformed",
    )

    assert [item["title"] for item in result["items"]] == ["Second"]


def test_focused_requester_time_index_migration_is_additive() -> None:
    migration = (
        ROOT / "database/nex-eos/migrations/2581_eos_scoped_approval_requester_time.sql"
    ).read_text(encoding="utf-8")
    compact = " ".join(migration.lower().split())

    assert "create index if not exists ix_eos_scoped_approval_requester_time" in compact
    assert "tenant_id, purpose, requester_id, created_at, case_id" in compact
    assert "drop table" not in compact
    assert "delete from" not in compact
