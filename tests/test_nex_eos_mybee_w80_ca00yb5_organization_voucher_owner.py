from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos.accounts import EOS_ACCOUNT_TABLE
from nex_eos.authorization import AuthorizationSubjectDenied
from nex_eos.business_transactions import EOS_METADATA
from nex_eos.business_voucher_api import register_business_voucher_routes
from nex_eos.journals import EOS_JOURNAL_HEADER_TABLE
from nex_eos.organization_resource_cursor import EosOrganizationResourceCursorCodec
from nex_eos.organization_voucher_owner import (
    EosOrganizationVoucherOwnerError,
    EosOrganizationVoucherOwnerService,
    SqlAlchemyEosOrganizationVoucherQueryRepository,
)
from nex_eos.scoped_approvals import EOS_SCOPED_APPROVAL_CASE_TABLE
from nex_eos.voucher_candidates import (
    EOS_VOUCHER_CANDIDATE_LINE_TABLE,
    EOS_VOUCHER_CANDIDATE_REVISION_TABLE,
    EOS_VOUCHER_CANDIDATE_TABLE,
)
from nex_runtime import DEFAULT_SERVICE_SCOPE, issue_mock_service_token
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "T001"
LEADER = "leader-001"
REVISION = "sha256:" + "a" * 64
SECRET = b"w80-ca00yb5-organization-voucher-owner-secret"
FIRST = "82000000-0000-4000-8000-000000000001"
SECOND = "82000000-0000-4000-8000-000000000002"


class AuthoritySource:
    def __init__(self) -> None:
        self.scopes = ["tenant:organization:read", "finance:voucher:read"]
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
        if mode == "DURING":
            subjects = [
                {
                    "subject_id": "member-1",
                    "org_unit_id": "team-a",
                    "interval_start": "2026-01-01T00:00:00+00:00",
                    "interval_end": "2026-06-01T00:00:00+00:00",
                },
                {
                    "subject_id": "member-2",
                    "org_unit_id": "team-a",
                    "interval_start": "2026-01-01T00:00:00+00:00",
                    "interval_end": "2027-01-01T00:00:00+00:00",
                },
            ]
        else:
            observation = request.get("as_of") or datetime.fromisoformat(
                "2026-12-20T00:00:00+00:00"
            )
            selector["observation_time"] = observation.isoformat(
                timespec="microseconds"
            )
            subjects = [
                {
                    "subject_id": "member-1",
                    "org_unit_id": "team-a",
                    "observation_time": selector["observation_time"],
                },
                {
                    "subject_id": "member-2",
                    "org_unit_id": "team-a",
                    "observation_time": selector["observation_time"],
                },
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


def _case(candidate_id, revision, requester, submitted_at, state):
    return {
        "case_id": f"case-{candidate_id}-{revision}",
        "subject_ref": f"eos.voucher-candidate:{candidate_id}",
        "subject_revision": revision,
        "requester_id": requester,
        "state": state,
        "case_hash": "sha256:" + str(revision) * 64,
        "created_at": submitted_at,
        "decided_at": "2026-06-02T00:00:00+00:00" if state != "PENDING" else None,
    }


def _revision(candidate_id, revision, voucher_no):
    return {
        "candidate_id": candidate_id,
        "voucher_no": voucher_no,
        "company_id": "company-1",
        "project_code": "T001D260001",
        "preparer_subject_id": "ignored-candidate-preparer",
        "transaction_currency": "KRW",
        "recognition_date": date(2026, 6, 1),
        "candidate_state": "READY_FOR_REVIEW",
        "current_revision_no": revision,
        "document_envelope_id": "document-1",
        "spend_execution_id": "spend-1",
        "candidate_evidence_set_hash": "sha256:" + "d" * 64,
        "revision_no": revision,
        "revision_id": f"revision-{revision}",
        "candidate_hash": "sha256:" + "e" * 64,
        "source_evidence_hash": "sha256:" + "f" * 64,
        "approved_document_hash": "sha256:" + "1" * 64,
        "attachment_manifest_hash": "sha256:" + "2" * 64,
        "revision_evidence_set_hash": "sha256:" + "3" * 64,
        "revision_created_at": "2026-06-01T00:00:00+00:00",
    }


def _lines():
    return [
        {
            "line_no": 1,
            "account_code": "720100",
            "account_name": "복리후생비",
            "project_code": "T001D260001",
            "debit_original": Decimal("10000.0000"),
            "credit_original": Decimal("0.0000"),
            "original_currency": "KRW",
            "description": "저녁 식대",
            "evidence_hash": "sha256:" + "4" * 64,
            "budget_commitment_id": "commitment-1",
        },
        {
            "line_no": 2,
            "account_code": "111100",
            "account_name": "보통예금",
            "project_code": "T001D260001",
            "debit_original": Decimal("0.0000"),
            "credit_original": Decimal("10000.0000"),
            "original_currency": "KRW",
            "description": "지급",
            "evidence_hash": "sha256:" + "5" * 64,
            "budget_commitment_id": None,
        },
    ]


class Repository:
    def __init__(self) -> None:
        self.cases = [
            _case(FIRST, 2, "member-1", "2026-06-15T00:00:00+00:00", "APPROVED"),
            _case(FIRST, 1, "member-1", "2026-05-01T00:00:00+00:00", "REJECTED"),
            _case(SECOND, 1, "member-2", "2026-04-01T00:00:00+00:00", "PENDING"),
        ]
        self.revisions = {
            (FIRST, 1): _revision(FIRST, 1, "T001-V-2026-000000000001"),
            (FIRST, 2): _revision(FIRST, 2, "T001-V-2026-000000000001"),
            (SECOND, 1): _revision(SECOND, 1, "T001-V-2026-000000000002"),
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

    def voucher_revisions(self, *, identities, **_):
        return {
            identity: self.revisions[identity]
            for identity in identities
            if identity in self.revisions
        }

    def voucher_lines(self, *, identities, **_):
        return {identity: _lines() for identity in identities}

    def posted_journals(self, *, identities, **_):
        if (FIRST, 2) not in identities:
            return {}
        return {
            (FIRST, 2): {
                "journal_no": "T001-J-2026-000001",
                "posting_date": date(2026, 6, 20),
                "functional_currency": "KRW",
                "total_debit_functional": Decimal("10000.0000"),
                "total_credit_functional": Decimal("10000.0000"),
                "line_count": 2,
                "journal_hash": "sha256:" + "6" * 64,
                "posted_at": "2026-06-20T01:00:00+00:00",
            }
        }


def _service():
    authority = AuthoritySource()
    scope = ScopeService(authority)
    repository = Repository()
    service = EosOrganizationVoucherOwnerService(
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


def test_list_deduplicates_candidate_revisions_and_projects_lifecycle() -> None:
    _authority, _scope, repository, service = _service()
    result = service.list_vouchers(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb5-list",
    )

    assert [item["state"] for item in result["items"]] == ["POSTED", "SUBMITTED"]
    assert result["items"][0]["journal"]["journal_no"] == "T001-J-2026-000001"
    assert result["items"][0]["total_debit"] == "10000.0000"
    assert "candidate_id" not in str(result)
    assert "document-1" not in str(result)
    assert repository.case_requests[0]["requester_ids"] == ("member-1", "member-2")


def test_detail_exposes_accounting_projection_without_object_references() -> None:
    _authority, _scope, _repository, service = _service()
    result = service.get_voucher(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        voucher_no="T001-V-2026-000000000001",
        correlation_id="yb5-get",
    )

    assert result["item"]["lines"][0]["account_name"] == "복리후생비"
    assert result["item"]["journal_lineage"]["journal_hash"].startswith("sha256:")
    assert "spend-1" not in str(result)
    assert "document-1" not in str(result)

    with pytest.raises(EosOrganizationVoucherOwnerError) as missing:
        service.get_voucher(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            voucher_no="T001-V-2026-999999999999",
            correlation_id="yb5-missing",
        )
    assert missing.value.status_code == 404


def test_during_scope_intersects_accounting_submission_with_roster() -> None:
    _authority, _scope, _repository, service = _service()
    result = service.list_vouchers(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector("DURING"),
        limit=10,
        cursor=None,
        correlation_id="yb5-during",
    )

    assert [item["voucher_no"] for item in result["items"]] == [
        "T001-V-2026-000000000001",
        "T001-V-2026-000000000002",
    ]
    assert result["items"][0]["revision_no"] == 1
    assert result["items"][0]["state"] == "RETURNED_FOR_CORRECTION"


def test_state_filter_cursor_and_authority_revision_are_bound() -> None:
    authority, _scope, _repository, service = _service()
    first = service.list_vouchers(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(["POSTED", "SUBMITTED"]),
        organization_selector=_organization_selector(),
        limit=1,
        cursor=None,
        correlation_id="yb5-page-1",
    )
    assert first["next_cursor"]
    second = service.list_vouchers(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(["POSTED", "SUBMITTED"]),
        organization_selector=_organization_selector(),
        limit=1,
        cursor=first["next_cursor"],
        correlation_id="yb5-page-2",
    )
    assert second["items"][0]["state"] == "SUBMITTED"

    authority.revision = "sha256:" + "9" * 64
    with pytest.raises(EosOrganizationVoucherOwnerError) as changed:
        service.list_vouchers(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb5-drift",
        )
    assert changed.value.error_code == "ORGANIZATION_VOUCHER_AUTHORITY_CHANGED"


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda source: source.scopes.remove("finance:voucher:read"), "SCOPE_DENIED"),
        (lambda source: setattr(source, "active", False), "SCOPE_DENIED"),
        (
            lambda source: setattr(
                source, "failure", AuthorizationSubjectDenied("inactive")
            ),
            "SUBJECT_INACTIVE",
        ),
        (
            lambda source: setattr(source, "failure", RuntimeError("offline")),
            "UNAVAILABLE",
        ),
    ],
)
def test_authority_failures_are_typed(mutate, expected) -> None:
    authority, _scope, _repository, service = _service()
    mutate(authority)
    with pytest.raises(EosOrganizationVoucherOwnerError) as failure:
        service.list_vouchers(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb5-authority",
        )
    assert expected in failure.value.error_code


def test_invalid_selectors_and_scan_bound_fail_closed() -> None:
    _authority, _scope, repository, service = _service()
    with pytest.raises(EosOrganizationVoucherOwnerError):
        service.list_vouchers(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector={"period_start": "2026-01-01T00:00:00Z"},
            organization_selector={"scope_mode": "SELF"},
            limit=0,
            cursor=None,
            correlation_id="yb5-invalid",
        )

    service.maximum_scan = 1
    repository.cases = repository.cases[:2]
    with pytest.raises(EosOrganizationVoucherOwnerError) as broad:
        service.list_vouchers(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb5-broad",
        )
    assert broad.value.error_code == "ORGANIZATION_VOUCHER_SCAN_LIMIT_EXCEEDED"


def test_empty_roster_malformed_lineage_and_missing_business_number_are_omitted() -> (
    None
):
    _authority, scope, repository, service = _service()
    scope.authorized_override = []
    empty = service.list_vouchers(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb5-empty",
    )
    assert empty["items"] == []
    assert repository.case_requests == []

    scope.authorized_override = None
    repository.cases = [
        {**repository.cases[0], "subject_ref": "not-a-voucher"},
        {**repository.cases[1], "subject_revision": True},
        _case(SECOND, 1, "outsider", "2026-04-01T00:00:00+00:00", "PENDING"),
    ]
    malformed = service.list_vouchers(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb5-malformed",
    )
    assert malformed["items"] == []

    repository.cases = [
        _case(SECOND, 1, "member-2", "2026-04-01T00:00:00+00:00", "PENDING")
    ]
    repository.revisions[(SECOND, 1)]["voucher_no"] = None
    missing_number = service.list_vouchers(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb5-number",
    )
    assert missing_number["items"] == []


def test_as_of_and_withdrawn_lifecycle_variants_are_supported() -> None:
    _authority, scope, repository, service = _service()
    repository.cases = [
        _case(SECOND, 1, "member-2", "2026-04-01T00:00:00+00:00", "CANCELLED")
    ]
    result = service.list_vouchers(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(["WITHDRAWN"]),
        organization_selector=_organization_selector("AS_OF"),
        limit=10,
        cursor=None,
        correlation_id="yb5-as-of",
    )
    assert result["items"][0]["state"] == "WITHDRAWN"
    assert scope.requests[0]["as_of"] == datetime.fromisoformat(
        "2026-05-15T00:00:00+00:00"
    )


@pytest.mark.parametrize(
    ("resource_selector", "organization_selector", "limit"),
    [
        ([], _organization_selector(), 10),
        (
            {
                "period_start": "2027-01-01T00:00:00Z",
                "period_end": "2026-01-01T00:00:00Z",
            },
            _organization_selector(),
            10,
        ),
        (_resource_selector([]), _organization_selector(), 10),
        (_resource_selector(["UNKNOWN"]), _organization_selector(), 10),
        (_resource_selector(), [], 10),
        (_resource_selector(), {**_organization_selector(), "unknown": True}, 10),
        (_resource_selector(), {"scope_mode": "SELF"}, 10),
        (
            _resource_selector(),
            {**_organization_selector(), "roster_time_mode": "UNKNOWN"},
            10,
        ),
        (_resource_selector(), _organization_selector(), True),
    ],
)
def test_selector_validation_is_fail_closed(
    resource_selector, organization_selector, limit
) -> None:
    _authority, _scope, _repository, service = _service()
    with pytest.raises(EosOrganizationVoucherOwnerError):
        service.list_vouchers(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=resource_selector,
            organization_selector=organization_selector,
            limit=limit,
            cursor=None,
            correlation_id="yb5-invalid-matrix",
        )


def test_invalid_authority_revision_and_repository_failures_are_typed() -> None:
    authority, _scope, _repository, service = _service()
    authority.revision = REVISION.removeprefix("sha256:")
    accepted = service.list_vouchers(
        tenant_id=TENANT,
        subject_id=LEADER,
        resource_selector=_resource_selector(),
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb5-bare-authority",
    )
    assert accepted["authority"]["current_authorization_revision"] == REVISION

    authority.revision = "invalid"
    with pytest.raises(EosOrganizationVoucherOwnerError) as invalid:
        service.list_vouchers(
            tenant_id=TENANT,
            subject_id=LEADER,
            resource_selector=_resource_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb5-invalid-authority",
        )
    assert invalid.value.error_code == "ORGANIZATION_VOUCHER_AUTHORITY_INVALID"

    class BrokenFactory:
        def __call__(self):
            raise SQLAlchemyError("database unavailable")

    repository = SqlAlchemyEosOrganizationVoucherQueryRepository(BrokenFactory())
    operations = (
        lambda: repository.submitted_cases(
            tenant_id=TENANT,
            requester_ids=["member-1"],
            period_start=datetime(2026, 1, 1, tzinfo=UTC),
            period_end=datetime(2027, 1, 1, tzinfo=UTC),
            maximum_scan=10,
        ),
        lambda: repository.voucher_revisions(tenant_id=TENANT, identities=[(FIRST, 1)]),
        lambda: repository.voucher_lines(tenant_id=TENANT, identities=[(FIRST, 1)]),
        lambda: repository.posted_journals(tenant_id=TENANT, identities=[(FIRST, 1)]),
    )
    for operation in operations:
        with pytest.raises(EosOrganizationVoucherOwnerError) as unavailable:
            operation()
        assert unavailable.value.retryable is True


def test_temporal_routes_are_service_protected_and_shape_checked() -> None:
    _authority, _scope, _repository, service = _service()
    app = FastAPI()
    app.state.eos_business_voucher_drafts = None
    app.state.eos_organization_voucher_owner = service
    register_business_voucher_routes(app)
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

    listed = client.post(
        "/internal/v2/vouchers:temporal-list",
        headers=headers,
        json={
            "resource_selector": _resource_selector(),
            "organization_scope": _organization_selector(),
        },
    )
    fetched = client.post(
        "/internal/v2/vouchers:temporal-get",
        headers=headers,
        json={
            "resource_selector": _resource_selector(),
            "organization_scope": _organization_selector(),
            "voucher_no": "T001-V-2026-000000000001",
        },
    )
    invalid = client.post(
        "/internal/v2/vouchers:temporal-list",
        headers=headers,
        json={"resource_selector": [], "organization_scope": {}},
    )
    unauthenticated = client.post(
        "/internal/v2/vouchers:temporal-list",
        headers={"X-NeX-Tenant-Id": TENANT, "X-NeX-Subject-Id": LEADER},
        json={
            "resource_selector": _resource_selector(),
            "organization_scope": _organization_selector(),
        },
    )

    assert listed.status_code == 200
    assert fetched.status_code == 200
    assert invalid.status_code == 400
    assert unauthenticated.status_code == 401
    assert listed.headers["cache-control"] == "no-store, max-age=0"


def test_sqlalchemy_repository_joins_existing_voucher_lifecycle_records() -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    now = datetime(2026, 6, 20, tzinfo=UTC)
    company_id = "83000000-0000-4000-8000-000000000001"
    project_id = "84000000-0000-4000-8000-000000000001"
    envelope_id = "85000000-0000-4000-8000-000000000001"
    spend_id = "86000000-0000-4000-8000-000000000001"
    operation_id = "87000000-0000-4000-8000-000000000001"
    revision_id = "88000000-0000-4000-8000-000000000001"
    account_id = "89000000-0000-4000-8000-000000000001"
    case_id = "8a000000-0000-4000-8000-000000000001"
    policy_id = "8b000000-0000-4000-8000-000000000001"
    journal_id = "8c000000-0000-4000-8000-000000000001"
    acceptance_id = "8d000000-0000-4000-8000-000000000001"
    period_id = "8e000000-0000-4000-8000-000000000001"
    with factory.begin() as session:
        session.execute(
            EOS_ACCOUNT_TABLE.insert().values(
                tenant_id=TENANT,
                account_id=account_id,
                account_code="720100",
                name="복리후생비",
                category="EXPENSE",
                account_type="OPERATING_EXPENSE",
                status="ACTIVE",
                effective_from=date(2026, 1, 1),
                effective_until=None,
                version=1,
                created_at=now,
                updated_at=now,
            )
        )
        session.execute(
            EOS_VOUCHER_CANDIDATE_TABLE.insert().values(
                tenant_id=TENANT,
                candidate_id=FIRST,
                company_id=company_id,
                project_id=project_id,
                project_code="T001D260011",
                document_envelope_id=envelope_id,
                voucher_no="T001-V-2026-000000000011",
                spend_execution_id=spend_id,
                spend_execution_hash="sha256:" + "1" * 64,
                bound_execution_amount=Decimal("10000.0000"),
                evidence_set_hash="sha256:" + "2" * 64,
                preparer_subject_id="member-1",
                source_kind="EXPENSE",
                source_record_ref="expense-11",
                business_work_code="FL0000001",
                transaction_currency="KRW",
                recognition_date=date(2026, 6, 20),
                state="POSTED",
                current_revision_no=1,
                version=1,
                created_business_operation_id=operation_id,
                created_at=now,
                updated_at=now,
            )
        )
        session.execute(
            EOS_VOUCHER_CANDIDATE_REVISION_TABLE.insert().values(
                tenant_id=TENANT,
                candidate_id=FIRST,
                revision_no=1,
                revision_id=revision_id,
                candidate_hash="sha256:" + "3" * 64,
                source_evidence_hash="sha256:" + "4" * 64,
                approved_document_hash="sha256:" + "5" * 64,
                attachment_manifest_hash="sha256:" + "6" * 64,
                evidence_set_hash="sha256:" + "7" * 64,
                evidence_snapshot={},
                recognition_date=date(2026, 6, 20),
                fx_rate_set_hash=None,
                posting_rule_release_hash=None,
                account_policy_release_hash=None,
                journal_payload_hash="sha256:" + "8" * 64,
                created_by="member-1",
                created_at=now,
            )
        )
        session.execute(
            EOS_VOUCHER_CANDIDATE_LINE_TABLE.insert().values(
                tenant_id=TENANT,
                candidate_id=FIRST,
                revision_no=1,
                line_no=1,
                account_id=account_id,
                project_id=project_id,
                project_code="T001D260011",
                debit_original=Decimal("10000.0000"),
                credit_original=Decimal("0.0000"),
                original_currency="KRW",
                source_record_line_ref="expense-11:1",
                description="식대",
                evidence_hash="sha256:" + "9" * 64,
                budget_commitment_id=None,
            )
        )
        session.execute(
            EOS_SCOPED_APPROVAL_CASE_TABLE.insert().values(
                tenant_id=TENANT,
                case_id=case_id,
                idempotency_key="yb5-case-11",
                company_id=company_id,
                purpose="ACCOUNTING_POSTING",
                scope_type="PROJECT",
                project_set_hash="sha256:" + "a" * 64,
                subject_ref=f"eos.voucher-candidate:{FIRST}",
                subject_revision=1,
                subject_hash="sha256:" + "b" * 64,
                requester_ref_type="OA_SUBJECT",
                requester_id="member-1",
                approval_policy_id=policy_id,
                approval_policy_version=1,
                approval_policy_hash="sha256:" + "c" * 64,
                oa_decision_ref="oa-decision-11",
                authorization_revision_hash=REVISION,
                authorization_checked_at=now,
                state="APPROVED",
                active_stage_order=None,
                stage_count=1,
                target_role_ref="finance_approver",
                target_approver_ref=None,
                version=2,
                case_hash="sha256:" + "d" * 64,
                created_business_operation_id=operation_id,
                correlation_id="yb5-case-11",
                causation_id="yb5-case-11",
                expires_at=None,
                created_at=now,
                updated_at=now,
                decided_at=now,
            )
        )
        session.execute(
            EOS_JOURNAL_HEADER_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=company_id,
                journal_id=journal_id,
                candidate_id=FIRST,
                candidate_revision=1,
                candidate_hash="sha256:" + "3" * 64,
                period_id=period_id,
                posting_sequence=11,
                journal_no="T001-J-2026-000011",
                state="POSTED",
                transaction_kind="STANDARD",
                recognition_date=date(2026, 6, 20),
                posting_date=date(2026, 6, 20),
                functional_currency="KRW",
                source_document_id=envelope_id,
                source_document_revision=1,
                source_document_hash="sha256:" + "5" * 64,
                accounting_acceptance_id=acceptance_id,
                posting_rule_release_hash="sha256:" + "e" * 64,
                fx_rate_set_hash="sha256:" + "f" * 64,
                reversal_of_journal_id=None,
                business_operation_id=operation_id,
                idempotency_key="yb5-journal-11",
                payload_hash="sha256:" + "0" * 64,
                line_count=1,
                total_debit_functional=Decimal("10000.0000"),
                total_credit_functional=Decimal("10000.0000"),
                journal_hash="sha256:" + "1" * 64,
                posted_at=now,
            )
        )

    repository = SqlAlchemyEosOrganizationVoucherQueryRepository(factory)
    cases = repository.submitted_cases(
        tenant_id=TENANT,
        requester_ids=["member-1"],
        period_start=datetime(2026, 1, 1, tzinfo=UTC),
        period_end=datetime(2027, 1, 1, tzinfo=UTC),
        maximum_scan=10,
    )
    identities = [(FIRST, 1)]
    revisions = repository.voucher_revisions(tenant_id=TENANT, identities=identities)
    lines = repository.voucher_lines(tenant_id=TENANT, identities=identities)
    journals = repository.posted_journals(tenant_id=TENANT, identities=identities)

    assert [str(item["case_id"]) for item in cases] == [case_id]
    assert revisions[(FIRST, 1)]["voucher_no"] == "T001-V-2026-000000000011"
    assert lines[(FIRST, 1)][0]["account_name"] == "복리후생비"
    assert journals[(FIRST, 1)]["journal_no"] == "T001-J-2026-000011"
    with pytest.raises(ValueError, match="1..500"):
        repository.submitted_cases(
            tenant_id=TENANT,
            requester_ids=[],
            period_start=now,
            period_end=datetime(2027, 1, 1, tzinfo=UTC),
            maximum_scan=10,
        )
    for operation in (
        repository.voucher_revisions,
        repository.voucher_lines,
        repository.posted_journals,
    ):
        with pytest.raises(ValueError, match="1..5000"):
            operation(tenant_id=TENANT, identities=[])
    engine.dispose()
