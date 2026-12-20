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
    EosOrganizationObservationAuthorizationService,
    SqlAlchemyEosOrganizationHistoryRepository,
    SqlAlchemyEosOrganizationRepository,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "tenant-dual-time"
COMPANY_ID = "60000000-0000-4000-8000-000000000001"
TEAM_ID = "60000000-0000-4000-8000-000000000002"
POSITION_ID = "60000000-0000-4000-8000-000000000003"
ASSIGNMENT_ID = "60000000-0000-4000-8000-000000000004"
MEMBERSHIP_ID = "60000000-0000-4000-8000-000000000005"
BASELINE = datetime(2026, 1, 1, tzinfo=UTC)
NOW = datetime(2026, 6, 1, tzinfo=UTC)


class MutableAuthorizationSource:
    def __init__(self) -> None:
        self.active = True
        self.scopes = ["tenant:organization:read"]
        self.revision = "a" * 64

    def effective_authorization(self, *, tenant_id: str, subject_id: str):
        return {
            "active": self.active,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": list(self.scopes),
            "revision_hash": self.revision,
        }


def _runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with engine.begin() as connection:
        for unit_id, code, kind, parent in (
            (COMPANY_ID, "COMPANY", "COMPANY", None),
            (TEAM_ID, "TEAM-A", "TEAM", COMPANY_ID),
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
                    effective_from=BASELINE - timedelta(days=365),
                    effective_until=None,
                    version=1,
                    created_at=BASELINE - timedelta(days=365),
                    updated_at=BASELINE,
                )
            )
        connection.execute(
            EOS_POSITION_TABLE.insert().values(
                tenant_id=TENANT,
                position_id=POSITION_ID,
                position_type="TEAM_LEAD",
                org_unit_id=TEAM_ID,
                status="ACTIVE",
                created_at=BASELINE - timedelta(days=365),
                updated_at=BASELINE,
            )
        )
        connection.execute(
            EOS_POSITION_ASSIGNMENT_TABLE.insert().values(
                tenant_id=TENANT,
                position_assignment_id=ASSIGNMENT_ID,
                position_id=POSITION_ID,
                principal_ref_type="oa.user",
                principal_id="leader-a",
                status="ACTIVE",
                effective_from=BASELINE - timedelta(days=365),
                effective_until=None,
                version=1,
                created_at=BASELINE - timedelta(days=365),
                updated_at=BASELINE,
            )
        )
        connection.execute(
            EOS_ORG_MEMBERSHIP_TABLE.insert().values(
                tenant_id=TENANT,
                org_membership_id=MEMBERSHIP_ID,
                org_unit_id=TEAM_ID,
                principal_ref_type="oa.user",
                principal_id="member-a",
                membership_kind="PRIMARY",
                status="ACTIVE",
                effective_from=BASELINE - timedelta(days=365),
                effective_until=None,
                version=1,
                created_at=BASELINE - timedelta(days=365),
                updated_at=BASELINE,
            )
        )
    history = SqlAlchemyEosOrganizationHistoryRepository(factory)
    history.backfill_current_projection(tenant_id=TENANT)
    authority = MutableAuthorizationSource()
    service = EosOrganizationObservationAuthorizationService(
        authorization_source=authority,
        organization=SqlAlchemyEosOrganizationRepository(factory),
        history=history,
        clock=lambda: NOW,
    )
    return engine, factory, authority, service


def test_fresh_current_authority_and_historical_evidence_are_hash_bound() -> None:
    _engine, _factory, _authority, service = _runtime()
    result = service.authorize_and_resolve(
        tenant_id=TENANT,
        actor_subject_id="leader-a",
        observation_time=BASELINE + timedelta(days=1),
        query_semantics={"operation_id": "PROJECT.PROJECT.LIST", "status": ["ACTIVE"]},
    )
    receipt = result["receipt"]

    assert receipt["root_org_unit_id"] == TEAM_ID
    assert receipt["current_leadership_position_type"] == "TEAM_LEAD"
    assert receipt["oa_current_authority_hash"] == "sha256:" + "a" * 64
    assert receipt["roster_count"] == 1
    assert receipt["bearer_grant"] is False
    assert receipt["write_allowed"] is False
    assert "roster" not in receipt
    assert result["evidence"]["roster"][0]["principal_id"] == "member-a"
    admitted = service.consume_receipt(
        receipt, expected_query_digest=receipt["query_digest"]
    )
    assert admitted["receipt_hash"] == receipt["receipt_hash"]


def test_authority_change_revokes_an_existing_short_lived_receipt() -> None:
    _engine, _factory, authority, service = _runtime()
    receipt = service.authorize_and_resolve(
        tenant_id=TENANT,
        actor_subject_id="leader-a",
        observation_time=BASELINE + timedelta(days=1),
        query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
    )["receipt"]
    authority.revision = "b" * 64

    with pytest.raises(EosOrganizationObservationAuthorizationError) as error:
        service.consume_receipt(
            receipt, expected_query_digest=receipt["query_digest"]
        )
    assert error.value.error_code == "ORGANIZATION_OBSERVATION_AUTHORITY_CHANGED"


def test_former_leader_history_does_not_restore_current_authority() -> None:
    _engine, factory, _authority, service = _runtime()
    SqlAlchemyEosOrganizationRepository(factory).transition_position_assignment(
        tenant_id=TENANT,
        position_assignment_id=ASSIGNMENT_ID,
        expected_version=1,
        status="INACTIVE",
        actor_subject_id="tenant-admin",
    )

    with pytest.raises(EosOrganizationObservationAuthorizationError) as error:
        service.authorize_and_resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            observation_time=BASELINE + timedelta(days=1),
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
        )
    assert (
        error.value.error_code
        == "ORGANIZATION_OBSERVATION_CURRENT_LEADERSHIP_MISSING"
    )


def test_missing_scope_and_query_tampering_fail_closed() -> None:
    _engine, _factory, authority, service = _runtime()
    authority.scopes = []
    with pytest.raises(EosOrganizationObservationAuthorizationError) as denied:
        service.authorize_and_resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-a",
            observation_time=BASELINE + timedelta(days=1),
            query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
        )
    assert denied.value.error_code == "ORGANIZATION_OBSERVATION_CURRENT_SCOPE_DENIED"

    authority.scopes = ["tenant:organization:read"]
    receipt = service.authorize_and_resolve(
        tenant_id=TENANT,
        actor_subject_id="leader-a",
        observation_time=BASELINE + timedelta(days=1),
        query_semantics={"operation_id": "PROJECT.PROJECT.LIST"},
    )["receipt"]
    with pytest.raises(EosOrganizationObservationAuthorizationError) as tampered:
        service.consume_receipt(
            receipt, expected_query_digest="sha256:" + "0" * 64
        )
    assert tampered.value.error_code == "ORGANIZATION_OBSERVATION_RECEIPT_INVALID"
