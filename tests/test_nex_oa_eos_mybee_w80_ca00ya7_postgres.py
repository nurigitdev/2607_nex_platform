from __future__ import annotations

import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/db"))

import psycopg
import pytest
from nex_eos import (
    EOS_BUSINESS_PROPOSAL_TABLE,
    EOS_JOURNAL_HEADER_TABLE,
    EOS_PROJECT_PNL_PROJECTION_TABLE,
    EOS_PROJECT_TABLE,
    EOS_VOUCHER_CANDIDATE_TABLE,
    AuthorizationSubjectDenied,
    EosOrganizationError,
    EosOrganizationObservationAuthorizationError,
    EosOrganizationObservationAuthorizationService,
    OrganizationMembershipInput,
    OrgUnitInput,
    PositionAssignmentInput,
    PositionInput,
    SqlAlchemyEosOrganizationHistoryRepository,
    SqlAlchemyEosOrganizationRepository,
)
from nex_oa.authorization import OaAuthorizationError
from nex_oa.authorization_repository import SqlAlchemyOaAuthorizationRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.authorization_service import OaAuthorizationService
from nex_oa.identity_lifecycle_repository import (
    SqlAlchemyOaIdentityLifecycleRepository,
)
from nex_oa.identity_lifecycle_service import OaIdentityLifecycleService
from nex_oa.memberships import SqlAlchemyOaTenantMembershipRegistry
from nex_oa.subjects import SqlAlchemyOaSubjectRegistry
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

ENABLED = os.getenv("NEX_MYBEE_W80_CA00YA7_POSTGRES_GATE") == "1"
TENANT = "Y7A0"
OTHER_TENANT = "Y7B0"
COMPANY_ID = "70000000-0000-4000-8000-000000000001"
TEAM_A_ID = "70000000-0000-4000-8000-000000000002"
TEAM_B_ID = "70000000-0000-4000-8000-000000000003"
PART_ID = "70000000-0000-4000-8000-000000000004"
POSITION_ID = "70000000-0000-4000-8000-000000000005"
OLD_ASSIGNMENT_ID = "70000000-0000-4000-8000-000000000006"
NEW_ASSIGNMENT_ID = "70000000-0000-4000-8000-000000000007"
OLD_MEMBERSHIP_ID = "70000000-0000-4000-8000-000000000008"
NEW_MEMBERSHIP_ID = "70000000-0000-4000-8000-000000000009"
BYPASS_UNIT_ID = "70000000-0000-4000-8000-000000000010"


class OaAuthorizationAdapter:
    def __init__(self, service: OaAuthorizationService) -> None:
        self._service = service

    def effective_authorization(
        self, *, tenant_id: str, subject_id: str
    ) -> dict[str, Any]:
        try:
            response = self._service.effective_authorization(
                tenant_id=tenant_id, subject_id=subject_id
            )
        except OaAuthorizationError as exc:
            if exc.error_code in {
                "oa.authorization_membership_inactive",
                "oa.authorization_membership_not_found",
            }:
                raise AuthorizationSubjectDenied(
                    exc.detail, error_code=exc.error_code
                ) from exc
            raise
        return {**response["authorization"], "active": True}


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name},public"})
        .render_as_string(hide_password=False)
    )


def _create_schema(database_url: str, schema_name: str) -> None:
    with psycopg.connect(
        psycopg_database_url(database_url), autocommit=True
    ) as connection:
        connection.execute(
            sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
        )


def _drop_schema(database_url: str, schema_name: str) -> None:
    with psycopg.connect(
        psycopg_database_url(database_url), autocommit=True
    ) as connection:
        connection.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                sql.Identifier(schema_name)
            )
        )
        assert connection.execute(
            "SELECT to_regnamespace(%s)", (schema_name,)
        ).fetchone() == (None,)


def _database_identity(database_url: str) -> tuple[str, str]:
    with psycopg.connect(psycopg_database_url(database_url)) as connection:
        return connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone()  # type: ignore[return-value]


def _business_counts(factory) -> dict[str, int]:
    tables = (
        EOS_PROJECT_TABLE,
        EOS_BUSINESS_PROPOSAL_TABLE,
        EOS_VOUCHER_CANDIDATE_TABLE,
        EOS_JOURNAL_HEADER_TABLE,
        EOS_PROJECT_PNL_PROJECTION_TABLE,
    )
    with factory() as session:
        return {
            table.name: int(
                session.scalar(select(func.count()).select_from(table)) or 0
            )
            for table in tables
        }


def _oa_runtime(factory):
    subjects = SqlAlchemyOaSubjectRegistry(factory)
    memberships = SqlAlchemyOaTenantMembershipRegistry(
        factory, subject_registry=subjects
    )
    repository = SqlAlchemyOaAuthorizationRepository(factory)
    service = OaAuthorizationService(
        repository,
        OaEffectiveAuthorizationResolver(repository),
        memberships,
    )
    return subjects, memberships, service


def _ensure_reader(subjects, memberships, subject_id: str) -> dict[str, Any]:
    subjects.ensure_subject(
        {
            "tenant_id": TENANT,
            "tenant_display_name": "Y-A History Gate",
            "subject_id": subject_id,
            "subject_display_name": subject_id,
        }
    )
    return memberships.ensure_membership(
        {
            "tenant_id": TENANT,
            "subject_id": subject_id,
            "roles": ["organization_leader"],
            "scopes": ["tenant:organization:read"],
        }
    )


@pytest.mark.skipif(
    not ENABLED
    or not os.getenv("NEX_EOS_TEST_DATABASE_URL")
    or not os.getenv("NEX_OA_TEST_DATABASE_URL"),
    reason="Protected W80-CA00Y-A.7 PostgreSQL gate is disabled",
)
def test_actual_postgres_organization_history_authority_and_zero_residue() -> None:
    eos_url = os.environ["NEX_EOS_TEST_DATABASE_URL"]
    oa_url = os.environ["NEX_OA_TEST_DATABASE_URL"]
    assert _database_identity(eos_url) == ("nex_eos_test", "nex_eos_user")
    assert _database_identity(oa_url) == ("nex_oa_test", "nex_oa_user")
    suffix = uuid.uuid4().hex
    eos_schema = f"w80_ca00ya7_eos_{suffix}"
    oa_schema = f"w80_ca00ya7_oa_{suffix}"
    eos_engine = None
    oa_engine = None
    _create_schema(eos_url, eos_schema)
    _create_schema(oa_url, oa_schema)
    try:
        eos_migration = run_service_migrations(
            "nex-eos", database_url=_scoped_url(eos_url, eos_schema), profile="test"
        )
        oa_migration = run_service_migrations(
            "nex-oa", database_url=_scoped_url(oa_url, oa_schema), profile="test"
        )
        assert eos_migration.applied[-1] == load_migrations("nex-eos")[-1].version
        assert oa_migration.applied[-1] == load_migrations("nex-oa")[-1].version

        eos_engine = create_engine(
            _scoped_url(eos_url, eos_schema),
            poolclass=NullPool,
            pool_pre_ping=True,
        )
        oa_engine = create_engine(
            _scoped_url(oa_url, oa_schema),
            poolclass=NullPool,
            pool_pre_ping=True,
        )
        eos_factory = sessionmaker(eos_engine, expire_on_commit=False)
        oa_factory = sessionmaker(oa_engine, expire_on_commit=False)
        initial_business_counts = _business_counts(eos_factory)
        organization = SqlAlchemyEosOrganizationRepository(eos_factory)
        history = SqlAlchemyEosOrganizationHistoryRepository(eos_factory)
        effective_from = datetime.now(UTC) - timedelta(days=30)

        company_command = OrgUnitInput(
            TENANT,
            COMPANY_ID,
            "Y7A0",
            "Y7A Company",
            "COMPANY",
            effective_from,
        )
        organization.create_org_unit(company_command, actor_subject_id="tenant-admin")
        organization.create_org_unit(company_command, actor_subject_id="replay-actor")
        with pytest.raises(EosOrganizationError) as changed_replay:
            organization.create_org_unit(
                OrgUnitInput(
                    TENANT,
                    COMPANY_ID,
                    "Y7A0",
                    "Changed Company",
                    "COMPANY",
                    effective_from,
                )
            )
        assert changed_replay.value.error_code == "EOS_ORGANIZATION_CONFLICT"
        assert len(history.list_unit_history(tenant_id=TENANT, org_unit_id=COMPANY_ID)) == 1

        for unit_id, code, name, kind, parent in (
            (TEAM_A_ID, "TEAM-A", "Team A", "TEAM", COMPANY_ID),
            (TEAM_B_ID, "TEAM-B", "Team B", "TEAM", COMPANY_ID),
            (PART_ID, "PART-A", "Part A", "PART", TEAM_A_ID),
        ):
            organization.create_org_unit(
                OrgUnitInput(
                    TENANT,
                    unit_id,
                    code,
                    name,
                    kind,
                    effective_from,
                    parent_org_unit_id=parent,
                ),
                actor_subject_id="tenant-admin",
            )
        organization.create_position(
            PositionInput(TENANT, POSITION_ID, "TEAM_LEAD", TEAM_A_ID)
        )
        organization.assign_position(
            PositionAssignmentInput(
                TENANT,
                OLD_ASSIGNMENT_ID,
                POSITION_ID,
                {"type": "oa.user", "id": "leader-old"},
                effective_from,
            ),
            actor_subject_id="tenant-admin",
            correlation_id="leader-replacement",
        )
        organization.assign_membership(
            OrganizationMembershipInput(
                TENANT,
                OLD_MEMBERSHIP_ID,
                PART_ID,
                {"type": "oa.user", "id": "member-a"},
                effective_from,
            ),
            actor_subject_id="tenant-admin",
            correlation_id="member-transfer",
        )
        initial_observation = max(
            event["effective_at"]
            for event in (
                *history.list_unit_history(tenant_id=TENANT),
                *history.list_membership_history(tenant_id=TENANT),
                *history.list_assignment_history(tenant_id=TENANT),
            )
        )

        organization.revise_org_unit(
            tenant_id=TENANT,
            org_unit_id=PART_ID,
            expected_version=1,
            parent_org_unit_id=TEAM_B_ID,
            actor_subject_id="tenant-admin",
            correlation_id="part-reparent",
        )
        organization.transition_membership(
            tenant_id=TENANT,
            org_membership_id=OLD_MEMBERSHIP_ID,
            expected_version=1,
            status="INACTIVE",
            actor_subject_id="tenant-admin",
            correlation_id="member-transfer",
        )
        organization.assign_membership(
            OrganizationMembershipInput(
                TENANT,
                NEW_MEMBERSHIP_ID,
                TEAM_B_ID,
                {"type": "oa.user", "id": "member-a"},
                datetime.now(UTC),
            ),
            actor_subject_id="tenant-admin",
            correlation_id="member-transfer",
        )
        organization.transition_position_assignment(
            tenant_id=TENANT,
            position_assignment_id=OLD_ASSIGNMENT_ID,
            expected_version=1,
            status="INACTIVE",
            actor_subject_id="tenant-admin",
            correlation_id="leader-replacement",
        )
        organization.assign_position(
            PositionAssignmentInput(
                TENANT,
                NEW_ASSIGNMENT_ID,
                POSITION_ID,
                {"type": "oa.user", "id": "leader-new"},
                datetime.now(UTC),
            ),
            actor_subject_id="tenant-admin",
            correlation_id="leader-replacement",
        )

        historical = history.resolve_observation(
            tenant_id=TENANT,
            root_org_unit_id=TEAM_A_ID,
            observation_time=initial_observation,
        )
        current = history.resolve_observation(
            tenant_id=TENANT,
            root_org_unit_id=TEAM_A_ID,
            observation_time=datetime.now(UTC),
        )
        assert {row["org_unit_code"] for row in historical["subtree_units"]} == {
            "PART-A",
            "TEAM-A",
        }
        assert {row["org_unit_code"] for row in current["subtree_units"]} == {
            "TEAM-A"
        }
        assert historical["roster"][0]["principal_id"] == "member-a"
        assert current["roster"] == []

        def race(name: str) -> str:
            try:
                SqlAlchemyEosOrganizationRepository(eos_factory).revise_org_unit(
                    tenant_id=TENANT,
                    org_unit_id=TEAM_B_ID,
                    expected_version=1,
                    name=name,
                    actor_subject_id="concurrent-admin",
                )
                return "SUCCEEDED"
            except EosOrganizationError as exc:
                return exc.error_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(race, ("Team Beta", "Team Bravo")))
        assert sorted(outcomes) == ["EOS_ORGANIZATION_VERSION_CONFLICT", "SUCCEEDED"]
        assert [
            item["source_version"]
            for item in history.list_unit_history(
                tenant_id=TENANT, org_unit_id=TEAM_B_ID
            )
        ] == [1, 2]

        subjects, memberships, oa_authorization = _oa_runtime(oa_factory)
        _ensure_reader(subjects, memberships, "leader-old")
        current_membership = _ensure_reader(subjects, memberships, "leader-new")
        clock = [datetime.now(UTC)]
        authorization = EosOrganizationObservationAuthorizationService(
            authorization_source=OaAuthorizationAdapter(oa_authorization),
            organization=organization,
            history=history,
            ttl_seconds=60,
            clock=lambda: clock[0],
        )
        query = {"operation_id": "PROJECT.PROJECT.LIST", "status": ["ACTIVE"]}
        result = authorization.authorize_and_resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-new",
            observation_time=initial_observation,
            query_semantics=query,
        )
        receipt = result["receipt"]
        assert result["evidence"]["roster"][0]["principal_id"] == "member-a"
        assert authorization.consume_receipt(
            receipt, expected_query_digest=receipt["query_digest"]
        )["write_allowed"] is False

        with pytest.raises(EosOrganizationObservationAuthorizationError) as former:
            authorization.authorize_and_resolve(
                tenant_id=TENANT,
                actor_subject_id="leader-old",
                observation_time=initial_observation,
                query_semantics=query,
            )
        assert former.value.error_code == "ORGANIZATION_OBSERVATION_CURRENT_LEADERSHIP_MISSING"
        with pytest.raises(EosOrganizationObservationAuthorizationError):
            authorization.authorize_and_resolve(
                tenant_id=OTHER_TENANT,
                actor_subject_id="leader-new",
                observation_time=initial_observation,
                query_semantics=query,
            )

        eos_engine.dispose()
        oa_engine.dispose()
        eos_engine = create_engine(
            _scoped_url(eos_url, eos_schema), poolclass=NullPool, pool_pre_ping=True
        )
        oa_engine = create_engine(
            _scoped_url(oa_url, oa_schema), poolclass=NullPool, pool_pre_ping=True
        )
        eos_factory = sessionmaker(eos_engine, expire_on_commit=False)
        oa_factory = sessionmaker(oa_engine, expire_on_commit=False)
        organization = SqlAlchemyEosOrganizationRepository(eos_factory)
        history = SqlAlchemyEosOrganizationHistoryRepository(eos_factory)
        subjects, memberships, oa_authorization = _oa_runtime(oa_factory)
        restarted = EosOrganizationObservationAuthorizationService(
            authorization_source=OaAuthorizationAdapter(oa_authorization),
            organization=organization,
            history=history,
            clock=lambda: clock[0],
        )
        replayed = restarted.authorize_and_resolve(
            tenant_id=TENANT,
            actor_subject_id="leader-new",
            observation_time=initial_observation,
            query_semantics=query,
        )
        assert replayed["evidence"]["evidence_hash"] == result["evidence"]["evidence_hash"]
        backfill = history.backfill_current_projection(tenant_id=TENANT)
        assert sum(
            group["inserted"] for group in backfill["counts"].values()
        ) == 0

        clock[0] += timedelta(seconds=61)
        with pytest.raises(EosOrganizationObservationAuthorizationError) as expired:
            restarted.consume_receipt(
                receipt, expected_query_digest=receipt["query_digest"]
            )
        assert expired.value.error_code == "ORGANIZATION_OBSERVATION_RECEIPT_EXPIRED"
        clock[0] = datetime.now(UTC)

        revoked = memberships.replace_authority(
            tenant_id=TENANT,
            subject_id="leader-new",
            payload={
                "expected_revision": current_membership["membership"]["revision"],
                "roles": ["organization_leader"],
                "scopes": ["workspace:use"],
            },
        )
        with pytest.raises(EosOrganizationObservationAuthorizationError) as scope_denied:
            restarted.authorize_and_resolve(
                tenant_id=TENANT,
                actor_subject_id="leader-new",
                observation_time=initial_observation,
                query_semantics=query,
            )
        assert scope_denied.value.error_code == "ORGANIZATION_OBSERVATION_CURRENT_SCOPE_DENIED"
        restored = memberships.replace_authority(
            tenant_id=TENANT,
            subject_id="leader-new",
            payload={
                "expected_revision": revoked["membership"]["revision"],
                "roles": ["organization_leader"],
                "scopes": ["tenant:organization:read"],
            },
        )
        OaIdentityLifecycleService(
            subject_registry=subjects,
            membership_registry=memberships,
            repository=SqlAlchemyOaIdentityLifecycleRepository(oa_factory),
        ).transition_membership(
            tenant_id=TENANT,
            subject_id="leader-new",
            payload={
                "target_status": "DISABLED",
                "expected_revision": restored["membership"]["revision"],
                "reason_code": "w80.ca00ya7.suspend",
            },
            context={
                "actor_ref_type": "nex.service",
                "actor_ref_id": "nex-oa",
                "request_id": "w80-ca00ya7-suspend",
                "trace_id": "7" * 32,
            },
        )
        with pytest.raises(EosOrganizationObservationAuthorizationError) as inactive:
            restarted.authorize_and_resolve(
                tenant_id=TENANT,
                actor_subject_id="leader-new",
                observation_time=initial_observation,
                query_semantics=query,
            )
        assert inactive.value.error_code == "ORGANIZATION_OBSERVATION_SUBJECT_INACTIVE"

        with (
            eos_engine.connect() as connection,
            pytest.raises(DBAPIError, match="append-only"),
        ):
            connection.execute(
                text(
                    "UPDATE eos_org_unit_history SET name='tampered' "
                    "WHERE tenant_id=:tenant"
                ),
                {"tenant": TENANT},
            )
        with (
            pytest.raises(DBAPIError, match="requires matching history"),
            eos_engine.begin() as connection,
        ):
            connection.execute(
                text(
                    "INSERT INTO eos_org_unit "
                    "(tenant_id, org_unit_id, org_unit_code, name, org_unit_type, "
                    "parent_org_unit_id, status, effective_from, effective_until, "
                    "version, created_at, updated_at) VALUES "
                    "(:tenant, :unit, 'BYPASS', 'Bypass', 'TEAM', NULL, 'ACTIVE', "
                    ":now, NULL, 1, :now, :now)"
                ),
                {
                    "tenant": TENANT,
                    "unit": BYPASS_UNIT_ID,
                    "now": datetime.now(UTC),
                },
            )

        assert _business_counts(eos_factory) == initial_business_counts
    finally:
        if eos_engine is not None:
            eos_engine.dispose()
        if oa_engine is not None:
            oa_engine.dispose()
        _drop_schema(eos_url, eos_schema)
        _drop_schema(oa_url, oa_schema)
