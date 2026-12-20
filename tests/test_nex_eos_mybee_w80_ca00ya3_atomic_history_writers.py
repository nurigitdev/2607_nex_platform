from __future__ import annotations

import base64
import json
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from nex_eos import (
    EOS_METADATA,
    EOS_ORG_UNIT_HISTORY_TABLE,
    EOS_ORG_UNIT_TABLE,
    EosOrganizationError,
    OrganizationMembershipInput,
    OrgUnitInput,
    PositionAssignmentInput,
    PositionInput,
    SqlAlchemyEosOrganizationHistoryRepository,
    SqlAlchemyEosOrganizationRepository,
)
from nex_eos.app import create_eos_app
from nex_runtime import issue_mock_service_token
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "tenant-history-writer"
ROOT_ID = "20000000-0000-4000-8000-000000000001"
TEAM_ID = "20000000-0000-4000-8000-000000000002"
POSITION_ID = "20000000-0000-4000-8000-000000000003"
MEMBERSHIP_ID = "20000000-0000-4000-8000-000000000004"
ASSIGNMENT_ID = "20000000-0000-4000-8000-000000000005"
AT = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def _runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, factory, SqlAlchemyEosOrganizationRepository(factory)


def _seed(repository: SqlAlchemyEosOrganizationRepository) -> None:
    repository.create_org_unit(
        OrgUnitInput(TENANT, ROOT_ID, "ROOT", "Root", "COMPANY", AT),
        actor_subject_id="admin-a",
        correlation_id="corr-root",
    )
    repository.create_org_unit(
        OrgUnitInput(
            TENANT,
            TEAM_ID,
            "TEAM-A",
            "Team A",
            "TEAM",
            AT,
            parent_org_unit_id=ROOT_ID,
        ),
        actor_subject_id="admin-a",
        correlation_id="corr-team",
    )
    repository.create_position(
        PositionInput(TENANT, POSITION_ID, "TEAM_LEAD", TEAM_ID)
    )


def test_all_mutating_writers_append_complete_history_in_the_same_transaction() -> None:
    _engine, factory, repository = _runtime()
    _seed(repository)
    repository.assign_membership(
        OrganizationMembershipInput(
            TENANT,
            MEMBERSHIP_ID,
            TEAM_ID,
            {"type": "oa.user", "id": "member-a"},
            AT,
        ),
        actor_subject_id="admin-a",
        correlation_id="corr-member",
    )
    repository.assign_position(
        PositionAssignmentInput(
            TENANT,
            ASSIGNMENT_ID,
            POSITION_ID,
            {"type": "oa.user", "id": "leader-a"},
            AT,
        ),
        actor_subject_id="admin-a",
        correlation_id="corr-leader",
    )
    repository.revise_org_unit(
        tenant_id=TENANT,
        org_unit_id=TEAM_ID,
        expected_version=1,
        name="Team Alpha",
        actor_subject_id="admin-b",
        correlation_id="corr-revise",
    )
    ended_membership = repository.transition_membership(
        tenant_id=TENANT,
        org_membership_id=MEMBERSHIP_ID,
        expected_version=1,
        status="INACTIVE",
        actor_subject_id="admin-b",
        correlation_id="corr-member-end",
    )
    reactivated_membership = repository.transition_membership(
        tenant_id=TENANT,
        org_membership_id=MEMBERSHIP_ID,
        expected_version=2,
        status="ACTIVE",
        actor_subject_id="admin-b",
        correlation_id="corr-member-reactivate",
    )
    repository.transition_position_assignment(
        tenant_id=TENANT,
        position_assignment_id=ASSIGNMENT_ID,
        expected_version=1,
        status="INACTIVE",
        actor_subject_id="admin-b",
        correlation_id="corr-leader-end",
    )
    repository.transition_position_assignment(
        tenant_id=TENANT,
        position_assignment_id=ASSIGNMENT_ID,
        expected_version=2,
        status="ACTIVE",
        actor_subject_id="admin-b",
        correlation_id="corr-leader-reactivate",
    )

    history = SqlAlchemyEosOrganizationHistoryRepository(factory)
    unit_events = history.list_unit_history(tenant_id=TENANT, org_unit_id=TEAM_ID)
    membership_events = history.list_membership_history(
        tenant_id=TENANT, principal_id="member-a"
    )
    assignment_events = history.list_assignment_history(
        tenant_id=TENANT, principal_id="leader-a"
    )

    assert [event["event_kind"] for event in unit_events] == ["CREATED", "REVISED"]
    assert [event["source_version"] for event in unit_events] == [1, 2]
    assert unit_events[-1]["actor_subject_id"] == "admin-b"
    assert unit_events[-1]["correlation_id"] == "corr-revise"
    assert [event["event_kind"] for event in membership_events] == [
        "ASSIGNED",
        "ENDED",
        "REACTIVATED",
    ]
    assert [event["event_kind"] for event in assignment_events] == [
        "ASSIGNED",
        "ENDED",
        "REACTIVATED",
    ]
    assert ended_membership["effective_until"] is not None
    assert reactivated_membership["effective_until"] is None
    assert all(event["history_completeness"] == "COMPLETE" for event in unit_events)


def test_history_append_failure_rolls_back_current_projection(monkeypatch) -> None:
    engine, _factory, repository = _runtime()

    def fail_history(*_args, **_kwargs):
        raise ValueError("synthetic history failure")

    monkeypatch.setattr("nex_eos.organization.append_org_unit_history", fail_history)
    with pytest.raises(ValueError, match="synthetic history failure"):
        repository.create_org_unit(
            OrgUnitInput(TENANT, ROOT_ID, "ROOT", "Root", "COMPANY", AT)
        )

    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(EOS_ORG_UNIT_TABLE)) == 0
        assert (
            connection.scalar(
                select(func.count()).select_from(EOS_ORG_UNIT_HISTORY_TABLE)
            )
            == 0
        )


def test_exact_create_replay_preserves_one_projection_and_history_event() -> None:
    engine, factory, repository = _runtime()
    command = OrgUnitInput(TENANT, ROOT_ID, "ROOT", "Root", "COMPANY", AT)

    created = repository.create_org_unit(command, actor_subject_id="admin-a")
    replayed = repository.create_org_unit(command, actor_subject_id="admin-b")

    assert replayed["org_unit_id"] == created["org_unit_id"]
    assert replayed["org_unit_code"] == created["org_unit_code"]
    assert replayed["name"] == created["name"]
    assert replayed["version"] == created["version"] == 1
    with engine.connect() as connection:
        assert (
            connection.scalar(select(func.count()).select_from(EOS_ORG_UNIT_TABLE))
            == 1
        )
        assert (
            connection.scalar(
                select(func.count()).select_from(EOS_ORG_UNIT_HISTORY_TABLE)
            )
            == 1
        )
    history = SqlAlchemyEosOrganizationHistoryRepository(factory).list_unit_history(
        tenant_id=TENANT, org_unit_id=ROOT_ID
    )
    assert history[0]["actor_subject_id"] == "admin-a"


def test_changed_create_replay_conflicts_without_projection_or_history_mutation() -> None:
    engine, factory, repository = _runtime()
    repository.create_org_unit(
        OrgUnitInput(TENANT, ROOT_ID, "ROOT", "Root", "COMPANY", AT)
    )

    with pytest.raises(EosOrganizationError) as error:
        repository.create_org_unit(
            OrgUnitInput(TENANT, ROOT_ID, "ROOT", "Changed", "COMPANY", AT)
        )

    assert error.value.error_code == "EOS_ORGANIZATION_CONFLICT"
    with engine.connect() as connection:
        assert (
            connection.scalar(select(func.count()).select_from(EOS_ORG_UNIT_TABLE))
            == 1
        )
        assert (
            connection.scalar(
                select(func.count()).select_from(EOS_ORG_UNIT_HISTORY_TABLE)
            )
            == 1
        )
    history = SqlAlchemyEosOrganizationHistoryRepository(factory).list_unit_history(
        tenant_id=TENANT, org_unit_id=ROOT_ID
    )
    assert history[0]["name"] == "Root"


def test_no_change_transition_is_rejected_without_new_history() -> None:
    _engine, factory, repository = _runtime()
    _seed(repository)
    repository.assign_membership(
        OrganizationMembershipInput(
            TENANT,
            MEMBERSHIP_ID,
            TEAM_ID,
            {"type": "oa.user", "id": "member-a"},
            AT,
        )
    )
    with pytest.raises(EosOrganizationError) as error:
        repository.transition_membership(
            tenant_id=TENANT,
            org_membership_id=MEMBERSHIP_ID,
            expected_version=1,
            status="ACTIVE",
        )
    assert error.value.error_code == "EOS_ORGANIZATION_NO_CHANGE"
    assert len(
        SqlAlchemyEosOrganizationHistoryRepository(factory).list_membership_history(
            tenant_id=TENANT
        )
    ) == 1


def test_admin_api_derives_history_actor_and_lineage_from_admitted_context() -> None:
    _engine, factory, repository = _runtime()
    app = create_eos_app(
        environ={
            "NEX_EOS_SERVICE_ID": "nex-eos",
            "NEX_PROFILE": "test",
            "NEX_VERSION": "2.1.0-w80-ca00ya3",
            "NEX_BUILD_SHA": "w80ca00ya3",
            "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "TEST_MOCK",
        }
    )
    app.state.eos_organization = repository
    client = TestClient(app)
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-eos")
    context = base64.urlsafe_b64encode(
        json.dumps(
            {
                "tenant_id": TENANT,
                "subject_id": "tenant-admin-real",
                "scopes": ["tenant:organization:admin"],
            },
            separators=(",", ":"),
        ).encode()
    ).decode().rstrip("=")
    response = client.post(
        f"/internal/v1/admin/tenants/{TENANT}/organization/units",
        headers={
            "Authorization": f"Bearer {token.access_token}",
            "X-NEX-Federated-Operator-Context": context,
            "X-Request-ID": "request-organization-create",
        },
        json={
            "org_unit_id": ROOT_ID,
            "org_unit_code": "ROOT",
            "name": "Root",
            "org_unit_type": "COMPANY",
            "effective_from": AT.isoformat(),
            "actor_subject_id": "forged-browser-actor",
        },
    )
    assert response.status_code == 201

    event = SqlAlchemyEosOrganizationHistoryRepository(factory).list_unit_history(
        tenant_id=TENANT
    )[0]
    assert event["actor_subject_id"] == "tenant-admin-real"
    assert event["correlation_id"] == "request-organization-create"
    assert event["causation_id"] == "request-organization-create"
