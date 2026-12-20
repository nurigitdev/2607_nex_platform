from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from nex_eos import (
    EOS_METADATA,
    EOS_ORG_MEMBERSHIP_TABLE,
    EOS_ORG_UNIT_TABLE,
    EOS_POSITION_ASSIGNMENT_TABLE,
    EOS_POSITION_TABLE,
    EosOrganizationObservationAuthorizationError,
    EosOrganizationScopeError,
    EosOrganizationScopeService,
    SqlAlchemyEosOrganizationHistoryRepository,
    SqlAlchemyEosOrganizationRepository,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "tenant-org-scope"
COMPANY_ID = "71000000-0000-4000-8000-000000000001"
TEAM_ID = "71000000-0000-4000-8000-000000000002"
OTHER_TEAM_ID = "71000000-0000-4000-8000-000000000003"
POSITION_ID = "71000000-0000-4000-8000-000000000004"
OTHER_POSITION_ID = "71000000-0000-4000-8000-000000000005"
ASSIGNMENT_ID = "71000000-0000-4000-8000-000000000006"
OTHER_ASSIGNMENT_ID = "71000000-0000-4000-8000-000000000007"
BASELINE = datetime(2026, 1, 1, tzinfo=UTC)
NOW = datetime(2026, 12, 15, tzinfo=UTC)


class MutableAuthorizationSource:
    def __init__(self) -> None:
        self.scopes = ["tenant:organization:read"]
        self.revision = "a" * 64

    def effective_authorization(self, *, tenant_id: str, subject_id: str):
        return {
            "active": True,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": list(self.scopes),
            "revision_hash": self.revision,
        }


class IdentitySource:
    def __init__(self, candidates):
        self.candidates = list(candidates)

    def resolve_candidates(self, *, tenant_id: str, member_hint: str):
        return {
            "tenant_id": tenant_id,
            "source_revision": "directory-v3",
            "candidates": list(self.candidates),
        }


class WrongTenantIdentitySource:
    def resolve_candidates(self, *, tenant_id: str, member_hint: str):
        return {"tenant_id": "other-tenant", "candidates": []}


class MutableClock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value


def _runtime(*, second_leadership: bool = False, member_count: int = 3):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    created = BASELINE - timedelta(days=365)
    with engine.begin() as connection:
        for unit_id, code, kind, parent in (
            (COMPANY_ID, "COMPANY", "COMPANY", None),
            (TEAM_ID, "TEAM-A", "TEAM", COMPANY_ID),
            (OTHER_TEAM_ID, "TEAM-B", "TEAM", COMPANY_ID),
        ):
            connection.execute(
                EOS_ORG_UNIT_TABLE.insert().values(
                    tenant_id=TENANT,
                    org_unit_id=unit_id,
                    org_unit_code=code,
                    name=code,
                    org_unit_type=kind,
                    parent_org_unit_id=parent,
                    status="ACTIVE",
                    effective_from=created,
                    effective_until=None,
                    version=1,
                    created_at=created,
                    updated_at=BASELINE,
                )
            )
        for position_id, org_unit_id in (
            (POSITION_ID, TEAM_ID),
            (OTHER_POSITION_ID, OTHER_TEAM_ID),
        ):
            connection.execute(
                EOS_POSITION_TABLE.insert().values(
                    tenant_id=TENANT,
                    position_id=position_id,
                    position_type="TEAM_LEAD",
                    org_unit_id=org_unit_id,
                    status="ACTIVE",
                    created_at=created,
                    updated_at=BASELINE,
                )
            )
        assignments = [(ASSIGNMENT_ID, POSITION_ID)]
        if second_leadership:
            assignments.append((OTHER_ASSIGNMENT_ID, OTHER_POSITION_ID))
        for assignment_id, position_id in assignments:
            connection.execute(
                EOS_POSITION_ASSIGNMENT_TABLE.insert().values(
                    tenant_id=TENANT,
                    position_assignment_id=assignment_id,
                    position_id=position_id,
                    principal_ref_type="oa.user",
                    principal_id="leader-a",
                    status="ACTIVE",
                    effective_from=created,
                    effective_until=None,
                    version=1,
                    created_at=created,
                    updated_at=BASELINE,
                )
            )
        for index in range(member_count):
            connection.execute(
                EOS_ORG_MEMBERSHIP_TABLE.insert().values(
                    tenant_id=TENANT,
                    org_membership_id=(
                        f"71000000-0000-4000-8000-{100 + index:012d}"
                    ),
                    org_unit_id=TEAM_ID,
                    principal_ref_type="oa.user",
                    principal_id=f"member-{index + 1}",
                    membership_kind="PRIMARY",
                    status="ACTIVE",
                    effective_from=created,
                    effective_until=None,
                    version=1,
                    created_at=created,
                    updated_at=BASELINE,
                )
            )
    history = SqlAlchemyEosOrganizationHistoryRepository(factory)
    history.backfill_current_projection(tenant_id=TENANT)
    authority = MutableAuthorizationSource()
    from nex_eos import EosOrganizationObservationAuthorizationService

    observation = EosOrganizationObservationAuthorizationService(
        authorization_source=authority,
        organization=SqlAlchemyEosOrganizationRepository(factory),
        history=history,
        clock=lambda: NOW,
    )
    return authority, observation


def _service(*, candidates=(), **runtime_options):
    authority, observation = _runtime(**runtime_options)
    return authority, EosOrganizationScopeService(
        observation_authorizer=observation,
        identity_source=IdentitySource(candidates),
        page_size=1,
        max_total_subjects=10,
        clock=lambda: NOW,
    )


def test_current_scope_aggregates_pages_and_revalidates_every_receipt() -> None:
    authority, service = _service()
    result = service.resolve(
        tenant_id=TENANT,
        actor_subject_id="leader-a",
        query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
    )

    assert result["receipt"]["root_org_unit_code"] == "TEAM-A"
    assert result["receipt"]["page_count"] == 3
    assert result["receipt"]["authorized_subject_count"] == 3
    assert len(result["authorized_subjects"]) == 3
    admitted = service.consume(
        result["receipt"],
        page_receipts=result["page_receipts"],
        expected_query_digest=result["receipt"]["query_digest"],
    )
    assert admitted["receipt_hash"] == result["receipt"]["receipt_hash"]

    authority.revision = "b" * 64
    with pytest.raises(EosOrganizationObservationAuthorizationError) as changed:
        service.consume(
            result["receipt"],
            page_receipts=result["page_receipts"],
            expected_query_digest=result["receipt"]["query_digest"],
        )
    assert changed.value.error_code == "ORGANIZATION_OBSERVATION_AUTHORITY_CHANGED"


def test_during_scope_returns_clipped_membership_intervals() -> None:
    _authority, service = _service()
    result = service.resolve(
        tenant_id=TENANT,
        actor_subject_id="leader-a",
        query_semantics={"operation_id": "BUSINESS.PROPOSAL.LIST"},
        roster_time_mode="DURING",
        period_start=BASELINE + timedelta(days=1),
        period_end=BASELINE + timedelta(days=31),
    )

    assert result["receipt"]["selector"]["roster_time_mode"] == "DURING"
    assert result["receipt"]["authorized_interval_count"] == 3
    assert {
        item["interval_start"] for item in result["authorized_subjects"]
    } == {(BASELINE + timedelta(days=1)).isoformat(timespec="microseconds")}
    assert {
        item["interval_end"] for item in result["authorized_subjects"]
    } == {(BASELINE + timedelta(days=31)).isoformat(timespec="microseconds")}


def test_member_hint_is_resolved_by_identity_then_proven_against_roster() -> None:
    _authority, service = _service(
        candidates=(
            {
                "subject_id": "member-2",
                "employee_id": "E002",
                "display_name": "Same Name",
            },
            {
                "subject_id": "outside-member",
                "employee_id": "E999",
                "display_name": "Same Name",
            },
        )
    )
    result = service.resolve(
        tenant_id=TENANT,
        actor_subject_id="leader-a",
        query_semantics={"operation_id": "FINANCE.VOUCHER.LIST"},
        member_hint="Same Name",
    )

    assert result["receipt"]["selected_member"] == {
        "employee_id": "E002",
        "display_name": "Same Name",
    }
    assert {item["subject_id"] for item in result["authorized_subjects"]} == {
        "member-2"
    }
    assert "subject_id" not in result["receipt"]["selected_member"]


def test_ambiguous_roster_member_returns_only_safe_clarification_choices() -> None:
    _authority, service = _service(
        candidates=(
            {
                "subject_id": "member-1",
                "employee_id": "E001",
                "display_name": "Same Name",
            },
            {
                "subject_id": "member-2",
                "employee_id": "E002",
                "display_name": "Same Name",
            },
        )
    )

    with pytest.raises(EosOrganizationScopeError) as ambiguous:
        service.resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
            member_hint="Same Name",
        )
    assert ambiguous.value.error_code == "ORGANIZATION_MEMBER_AMBIGUOUS"
    assert ambiguous.value.safe_candidates == (
        {"employee_id": "E001", "display_name": "Same Name"},
        {"employee_id": "E002", "display_name": "Same Name"},
    )


def test_multiple_current_leadership_scopes_require_an_exact_hint() -> None:
    _authority, service = _service(second_leadership=True)
    with pytest.raises(EosOrganizationObservationAuthorizationError) as ambiguous:
        service.resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
        )
    assert (
        ambiguous.value.error_code
        == "ORGANIZATION_OBSERVATION_CURRENT_LEADERSHIP_AMBIGUOUS"
    )

    resolved = service.resolve(
        tenant_id=TENANT,
        actor_subject_id="leader-a",
        query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
        organization_hint="TEAM-A",
    )
    assert resolved["receipt"]["root_org_unit_id"] == TEAM_ID


def test_total_subject_bound_and_cross_tenant_identity_fail_closed() -> None:
    authority, observation = _runtime(member_count=3)
    service = EosOrganizationScopeService(
        observation_authorizer=observation,
        identity_source=IdentitySource(()),
        page_size=1,
        max_total_subjects=2,
        clock=lambda: NOW,
    )
    with pytest.raises(EosOrganizationScopeError) as broad:
        service.resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
        )
    assert broad.value.error_code == "ORGANIZATION_SCOPE_TOO_BROAD"

    authority.scopes = []
    with pytest.raises(EosOrganizationObservationAuthorizationError) as denied:
        service.resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
            member_hint="E001",
        )
    assert denied.value.error_code == "ORGANIZATION_OBSERVATION_CURRENT_SCOPE_DENIED"


def test_selector_and_aggregate_receipt_tampering_are_rejected() -> None:
    _authority, service = _service()
    with pytest.raises(EosOrganizationScopeError) as invalid:
        service.resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
            roster_time_mode="DURING",
            period_start=BASELINE,
        )
    assert invalid.value.error_code == "ORGANIZATION_SCOPE_SELECTOR_INVALID"

    result = service.resolve(
        tenant_id=TENANT,
        actor_subject_id="leader-a",
        query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
    )
    with pytest.raises(EosOrganizationScopeError) as tampered:
        service.consume(
            result["receipt"],
            page_receipts=result["page_receipts"][:-1],
            expected_query_digest=result["receipt"]["query_digest"],
        )
    assert tampered.value.error_code == "ORGANIZATION_SCOPE_RECEIPT_INVALID"


@pytest.mark.parametrize(
    ("options", "detail"),
    (
        ({"roster_time_mode": "UNKNOWN"}, "roster_time_mode"),
        ({"membership_kinds": ("OWNER",)}, "membership_kinds"),
        ({"include_descendants": "yes"}, "include_descendants"),
        (
            {"roster_time_mode": "CURRENT", "as_of": BASELINE},
            "CURRENT",
        ),
        ({"roster_time_mode": "AS_OF"}, "AS_OF"),
        (
            {
                "roster_time_mode": "AS_OF",
                "as_of": NOW + timedelta(seconds=1),
            },
            "future",
        ),
        (
            {
                "roster_time_mode": "DURING",
                "period_start": BASELINE + timedelta(days=2),
                "period_end": BASELINE + timedelta(days=1),
            },
            "invalid",
        ),
    ),
)
def test_selector_validation_is_typed(options, detail) -> None:
    _authority, service = _service()
    with pytest.raises(EosOrganizationScopeError) as invalid:
        service.resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
            **options,
        )
    assert invalid.value.error_code == "ORGANIZATION_SCOPE_SELECTOR_INVALID"
    assert detail in invalid.value.detail


def test_as_of_scope_and_missing_organization_hint_are_explicit() -> None:
    _authority, service = _service()
    result = service.resolve(
        tenant_id=TENANT,
        actor_subject_id="leader-a",
        query_semantics={"operation_id": "PROJECT.PROJECT.GET"},
        roster_time_mode="AS_OF",
        as_of=BASELINE + timedelta(days=1),
    )
    assert result["receipt"]["selector"]["observation_time"] == (
        BASELINE + timedelta(days=1)
    ).isoformat(timespec="microseconds")

    with pytest.raises(EosOrganizationObservationAuthorizationError) as missing:
        service.resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            query_semantics={"operation_id": "PROJECT.PROJECT.GET"},
            organization_hint="UNKNOWN-TEAM",
        )
    assert (
        missing.value.error_code
        == "ORGANIZATION_OBSERVATION_CURRENT_LEADERSHIP_MISSING"
    )


def test_member_identity_dependency_and_roster_membership_fail_closed() -> None:
    _authority, observation = _runtime()
    unavailable = EosOrganizationScopeService(
        observation_authorizer=observation,
        identity_source=None,
        clock=lambda: NOW,
    )
    with pytest.raises(EosOrganizationScopeError) as dependency:
        unavailable.resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
            member_hint="E999",
        )
    assert dependency.value.error_code == "ORGANIZATION_MEMBER_IDENTITY_UNAVAILABLE"

    invalid_contract = EosOrganizationScopeService(
        observation_authorizer=observation,
        identity_source=WrongTenantIdentitySource(),
        clock=lambda: NOW,
    )
    with pytest.raises(EosOrganizationScopeError) as invalid:
        invalid_contract.resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
            member_hint="E999",
        )
    assert invalid.value.error_code == "ORGANIZATION_MEMBER_IDENTITY_INVALID"

    _authority, absent = _service(
        candidates=(
            {
                "subject_id": "outside-member",
                "employee_id": "E999",
                "display_name": "Outside Member",
            },
        )
    )
    with pytest.raises(EosOrganizationScopeError) as outside:
        absent.resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
            member_hint="E999",
        )
    assert outside.value.error_code == "ORGANIZATION_MEMBER_NOT_IN_SCOPE"


def test_receipt_expiry_query_and_page_hash_are_fail_closed() -> None:
    _authority, observation = _runtime()
    clock = MutableClock(NOW)
    service = EosOrganizationScopeService(
        observation_authorizer=observation,
        identity_source=IdentitySource(()),
        page_size=2,
        clock=clock,
    )
    result = service.resolve(
        tenant_id=TENANT,
        actor_subject_id="leader-a",
        query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
    )
    with pytest.raises(EosOrganizationScopeError) as query:
        service.consume(
            result["receipt"],
            page_receipts=result["page_receipts"],
            expected_query_digest="sha256:" + "0" * 64,
        )
    assert query.value.error_code == "ORGANIZATION_SCOPE_RECEIPT_INVALID"

    changed_page = [dict(item) for item in result["page_receipts"]]
    changed_page[0]["receipt_hash"] = "sha256:" + "0" * 64
    with pytest.raises(EosOrganizationScopeError) as page:
        service.consume(
            result["receipt"],
            page_receipts=changed_page,
            expected_query_digest=result["receipt"]["query_digest"],
        )
    assert page.value.error_code == "ORGANIZATION_SCOPE_RECEIPT_INVALID"

    clock.value = NOW + timedelta(minutes=2)
    with pytest.raises(EosOrganizationScopeError) as expired:
        service.consume(
            result["receipt"],
            page_receipts=result["page_receipts"],
            expected_query_digest=result["receipt"]["query_digest"],
        )
    assert expired.value.error_code == "ORGANIZATION_SCOPE_RECEIPT_EXPIRED"


def test_invalid_clock_and_member_scan_bound_are_typed() -> None:
    _authority, observation = _runtime()
    invalid_clock = EosOrganizationScopeService(
        observation_authorizer=observation,
        clock=lambda: NOW.replace(tzinfo=None),
    )
    with pytest.raises(EosOrganizationScopeError) as clock:
        invalid_clock.resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
        )
    assert clock.value.error_code == "ORGANIZATION_SCOPE_CLOCK_INVALID"

    bounded = EosOrganizationScopeService(
        observation_authorizer=observation,
        identity_source=IdentitySource(
            (
                {
                    "subject_id": "outside-member",
                    "employee_id": "E999",
                    "display_name": "Outside Member",
                },
            )
        ),
        page_size=1,
        max_member_scan_entries=2,
        clock=lambda: NOW,
    )
    with pytest.raises(EosOrganizationScopeError) as broad:
        bounded.resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
            member_hint="Outside Member",
        )
    assert broad.value.error_code == "ORGANIZATION_SCOPE_TOO_BROAD"
