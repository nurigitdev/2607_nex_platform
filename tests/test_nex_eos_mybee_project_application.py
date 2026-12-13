from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import MagicMock

import psycopg
import pytest
from fastapi.testclient import TestClient
from nex_eos import (
    EOS_LEGAL_ENTITY_TABLE,
    EOS_METADATA,
    EOS_NVT_PROJECT_TABLE,
    EOS_PROJECT_APP_REVISION_TABLE,
    EOS_PROJECT_CODE_COUNTER_TABLE,
    EOS_PROJECT_TABLE,
    AuthorizationSubjectDenied,
    EosProjectApplicationError,
    EosProjectApplicationService,
    EosProjectError,
    LegalEntityInput,
    NvtProjectInput,
    ProjectApplicationDraft,
    ProjectApplicationMember,
    ProjectInput,
    SqlAlchemyEosLegalEntityRepository,
    SqlAlchemyEosProjectApplicationRepository,
    SqlAlchemyEosProjectRepository,
    build_eos_database_runtime,
    create_eos_app,
)
from nex_eos.organization import EOS_ORG_MEMBERSHIP_TABLE, EOS_ORG_UNIT_TABLE
from nex_runtime import issue_mock_service_token, psycopg_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, delete, make_url, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
POSTGRES_SMOKE = os.getenv("NEX_EOS_MYBEE_W30_S00A_POSTGRES_SMOKE") == "1"

TENANT = "VO00"
APPLICANT = "employee-1004"
PROJECT_OWNER = "employee-2001"
PROJECT_MANAGER = "employee-2002"
PROJECT_MEMBER = "employee-2003"
NVT_ID = "b1000000-0000-4000-8000-000000000001"
COMPANY_ID = "b1000000-0000-4000-8000-000000000002"
APPLICATION_ID = "b2000000-0000-4000-8000-000000000001"
PROJECT_ID = "b3000000-0000-4000-8000-000000000001"
COMPANY_UNIT_ID = "b4000000-0000-4000-8000-000000000001"
TEAM_UNIT_ID = "b4000000-0000-4000-8000-000000000002"
MEMBERSHIP_ID = "b4000000-0000-4000-8000-000000000003"


class AuthorizationSource:
    def __init__(self) -> None:
        self.denied_subjects: set[str] = set()
        self.unavailable_subjects: set[str] = set()
        self.value: object = {
            "active": True,
            "tenant_id": TENANT,
            "subject_id": APPLICANT,
            "scopes": [
                "project:application:create",
                "project:application:read",
                "project:application:submit",
                "project:project:read",
            ],
            "revision_hash": "a" * 64,
        }

    def effective_authorization(self, *, tenant_id: str, subject_id: str):
        if subject_id in self.denied_subjects:
            raise AuthorizationSubjectDenied("inactive")
        if subject_id in self.unavailable_subjects:
            raise RuntimeError("OA unavailable")
        if isinstance(self.value, BaseException):
            raise self.value
        if isinstance(self.value, dict):
            return {**self.value, "tenant_id": tenant_id, "subject_id": subject_id}
        return self.value


@pytest.fixture
def runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    SqlAlchemyEosLegalEntityRepository(factory).create_legal_entity(
        LegalEntityInput(
            TENANT,
            COMPANY_ID,
            "VO00",
            "VO00 Company",
            "KRW",
            "KRW",
            "Asia/Seoul",
            date(2026, 1, 1),
        )
    )
    now = datetime(2026, 1, 1, tzinfo=UTC)
    with factory.begin() as session:
        session.execute(
            EOS_ORG_UNIT_TABLE.insert(),
            [
                {
                    "tenant_id": TENANT,
                    "org_unit_id": COMPANY_UNIT_ID,
                    "org_unit_code": "VO00",
                    "name": "VO00 Company",
                    "org_unit_type": "COMPANY",
                    "parent_org_unit_id": None,
                    "status": "ACTIVE",
                    "effective_from": now,
                    "effective_until": None,
                    "version": 1,
                    "created_at": now,
                    "updated_at": now,
                },
                {
                    "tenant_id": TENANT,
                    "org_unit_id": TEAM_UNIT_ID,
                    "org_unit_code": "FIN",
                    "name": "Finance Team",
                    "org_unit_type": "TEAM",
                    "parent_org_unit_id": COMPANY_UNIT_ID,
                    "status": "ACTIVE",
                    "effective_from": now,
                    "effective_until": None,
                    "version": 1,
                    "created_at": now,
                    "updated_at": now,
                },
            ],
        )
        session.execute(
            EOS_ORG_MEMBERSHIP_TABLE.insert().values(
                tenant_id=TENANT,
                org_membership_id=MEMBERSHIP_ID,
                org_unit_id=TEAM_UNIT_ID,
                principal_ref_type="oa.user",
                principal_id=APPLICANT,
                membership_kind="PRIMARY",
                status="ACTIVE",
                effective_from=now,
                effective_until=None,
                version=1,
                created_at=now,
                updated_at=now,
            )
        )
    projects = SqlAlchemyEosProjectRepository(factory)
    projects.create_nvt_project(
        NvtProjectInput(TENANT, NVT_ID, "NVT-W30", "W30 Portfolio")
    )
    applications = SqlAlchemyEosProjectApplicationRepository(factory)
    authorization = AuthorizationSource()
    service = EosProjectApplicationService(applications, authorization, projects)
    yield engine, factory, projects, applications, authorization, service
    engine.dispose()


def _draft(
    application_id: str = APPLICATION_ID,
    *,
    name: str = "NeX Project",
    purpose_type: str = "D",
) -> ProjectApplicationDraft:
    return ProjectApplicationDraft(
        tenant_id=TENANT,
        application_id=application_id,
        purpose_type=purpose_type,
        applicant_subject_id=APPLICANT,
        name=name,
        project_owner_subject_id=PROJECT_OWNER,
        project_manager_subject_id=PROJECT_MANAGER,
        initial_members=(ProjectApplicationMember(PROJECT_MEMBER),),
        nvt_project_id=NVT_ID,
        company_id=COMPANY_ID,
        currency="KRW",
    )


def test_application_code_revision_submission_and_exact_replay(runtime) -> None:
    _engine, factory, _projects, applications, _authorization, _service = runtime
    issued_at = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)
    created = applications.create_draft(_draft(), issued_at=issued_at)
    replay = applications.create_draft(_draft(), issued_at=issued_at)
    assert replay == created
    assert created["project_request_code"] == "VO00R270001"
    assert created["state"] == "DRAFT"
    assert created["current_revision"] == 1
    assert created["payload"]["name"] == "NeX Project"
    assert created["payload"]["schema_version"] == (
        "eos_project_application_draft.v2"
    )
    assert created["payload"]["initial_members"] == [
        {"subject_id": PROJECT_OWNER, "member_role": "OWNER"},
        {"subject_id": PROJECT_MANAGER, "member_role": "MANAGER"},
        {"subject_id": PROJECT_MEMBER, "member_role": "MEMBER"},
    ]
    assert APPLICANT not in {
        item["subject_id"] for item in created["payload"]["initial_members"]
    }

    second = applications.create_draft(
        _draft(str(uuid.uuid4()), name="Second Project"),
        issued_at=issued_at,
    )
    assert second["project_request_code"] == "VO00R270002"
    with pytest.raises(EosProjectApplicationError, match="different semantics"):
        applications.create_draft(
            _draft(name="Changed under same identity"), issued_at=issued_at
        )

    revised = applications.revise_draft(
        replace(_draft(), name="Revised Project", purpose_type="M"),
        expected_version=1,
        actor_subject_id=APPLICANT,
    )
    assert revised["project_request_code"] == created["project_request_code"]
    assert revised["current_revision"] == 2
    assert revised["version"] == 2
    assert revised["payload"]["purpose_type"] == "M"
    exact_revision = applications.revise_draft(
        replace(_draft(), name="Revised Project", purpose_type="M"),
        expected_version=2,
        actor_subject_id=APPLICANT,
    )
    assert exact_revision == revised

    submitted = applications.submit(
        tenant_id=TENANT,
        project_request_code=created["project_request_code"],
        expected_version=2,
        actor_subject_id=APPLICANT,
    )
    assert submitted["state"] == "SUBMITTED"
    assert submitted["version"] == 3
    with pytest.raises(EosProjectApplicationError, match="DRAFT"):
        applications.submit(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            expected_version=3,
            actor_subject_id=APPLICANT,
        )
    assert (
        applications.submit(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            expected_version=2,
            actor_subject_id=APPLICANT,
        )
        == submitted
    )
    with pytest.raises(EosProjectApplicationError, match="DRAFT"):
        applications.revise_draft(
            replace(_draft(), name="Too late"),
            expected_version=3,
            actor_subject_id=APPLICANT,
        )

    with factory() as session:
        revisions = (
            session.execute(
                select(EOS_PROJECT_APP_REVISION_TABLE.c.revision).where(
                    EOS_PROJECT_APP_REVISION_TABLE.c.application_id == APPLICATION_ID
                )
            )
            .scalars()
            .all()
        )
    assert revisions == [1, 2]


def test_repository_rejects_missing_and_stale_submission_targets(runtime) -> None:
    _engine, _factory, _projects, applications, _authorization, _service = runtime
    created = applications.create_draft(_draft())

    with pytest.raises(EosProjectApplicationError, match="version"):
        applications.submit(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            expected_version=2,
            actor_subject_id=APPLICANT,
        )
    with pytest.raises(EosProjectApplicationError, match="not found"):
        applications.revise_draft(
            _draft(str(uuid.uuid4())),
            expected_version=1,
            actor_subject_id=APPLICANT,
        )
    with pytest.raises(EosProjectApplicationError, match="not found"):
        applications.submit(
            tenant_id=TENANT,
            project_request_code="VO00R269999",
            expected_version=1,
            actor_subject_id=APPLICANT,
        )


def test_overview_and_attachment_manifest_are_immutable_revision_semantics(
    runtime,
) -> None:
    _engine, _factory, _projects, applications, _authorization, _service = runtime
    created = applications.create_draft(_draft())
    request_code = created["project_request_code"]
    binding_id = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            "https://nex-platform.local/ae/project-application-attachment/"
            f"{TENANT}/{request_code}",
        )
    )
    manifest = {
        "schema_version": "ae_voucher_attachment_manifest.v1",
        "tenant_id": TENANT,
        "attachment_batch_id": "b5000000-0000-4000-8000-000000000001",
        "owner_subject_ref": {"type": "oa.user", "id": PROJECT_OWNER},
        "conversation_id": binding_id,
        "interaction_id": binding_id,
        "attachment_count": 1,
        "total_size_bytes": 7,
        "items": [
            {
                "attachment_id": "b5000000-0000-4000-8000-000000000002",
                "object_ref": "opaque-project-attachment-0001",
                "object_version_ref": None,
                "display_name": "scope.pdf",
                "media_type": "application/pdf",
                "size_bytes": 7,
                "content_sha256": "a" * 64,
                "evidence_ref": None,
            }
        ],
    }
    manifest["attachment_manifest_hash"] = semantic_sha256_hash_ref(manifest)
    revised = applications.revise_draft(
        replace(
            _draft(),
            overview="Project scope and expected outcome",
            attachment_manifest=manifest,
        ),
        expected_version=1,
        actor_subject_id=APPLICANT,
    )
    assert revised["payload"]["overview"] == "Project scope and expected outcome"
    assert revised["payload"]["attachment_manifest"] == manifest
    assert revised["request_hash"] != created["request_hash"]

    tampered = {**manifest, "total_size_bytes": 8}
    with pytest.raises(EosProjectApplicationError, match="does not match"):
        applications.revise_draft(
            replace(_draft(), attachment_manifest=tampered),
            expected_version=2,
            actor_subject_id=APPLICANT,
        )

    invalid_manifests = [
        ("invalid", "must be an object"),
        ({key: item for key, item in manifest.items() if key != "items"}, "fields"),
        ({**manifest, "owner_subject_ref": {"type": "oa.user", "id": "other"}}, "owner"),
        ({**manifest, "tenant_id": "OTHR"}, "tenant"),
        ({**manifest, "interaction_id": str(uuid.uuid4())}, "binding is inconsistent"),
        ({**manifest, "attachment_count": 2}, "totals"),
        ({**manifest, "items": "invalid"}, "totals"),
        ({**manifest, "items": ["invalid"]}, "item is invalid"),
        (
            {
                **manifest,
                "items": [{**manifest["items"][0], "size_bytes": True}],
            },
            "item size",
        ),
        ({**manifest, "attachment_manifest_hash": "sha256:" + "0" * 64}, "hash"),
    ]
    for invalid_manifest, expected in invalid_manifests:
        with pytest.raises(EosProjectApplicationError, match=expected):
            applications.revise_draft(
                replace(_draft(), attachment_manifest=invalid_manifest),
                expected_version=2,
                actor_subject_id=APPLICANT,
            )

    wrong_binding = {**manifest, "conversation_id": str(uuid.uuid4())}
    wrong_binding["interaction_id"] = wrong_binding["conversation_id"]
    wrong_binding["attachment_manifest_hash"] = semantic_sha256_hash_ref(
        {
            key: item
            for key, item in wrong_binding.items()
            if key != "attachment_manifest_hash"
        }
    )
    with pytest.raises(EosProjectApplicationError, match="not bound"):
        applications.revise_draft(
            replace(_draft(), attachment_manifest=wrong_binding),
            expected_version=2,
            actor_subject_id=APPLICANT,
        )

    with pytest.raises(EosProjectApplicationError, match="persisted DRAFT"):
        applications.create_draft(
            replace(_draft(str(uuid.uuid4())), attachment_manifest=manifest)
        )

    with pytest.raises(EosProjectApplicationError, match="at most 4000"):
        applications.revise_draft(
            replace(_draft(), overview="x" * 4001),
            expected_version=2,
            actor_subject_id=APPLICANT,
        )

    applications.submit(
        tenant_id=TENANT,
        project_request_code=request_code,
        expected_version=2,
        actor_subject_id=APPLICANT,
    )
    with pytest.raises(EosProjectApplicationError, match="Only a DRAFT"):
        applications.revise_draft(
            replace(_draft(), overview="late mutation", attachment_manifest=manifest),
            expected_version=3,
            actor_subject_id=APPLICANT,
        )

def test_application_list_is_applicant_scoped_filtered_and_cursor_paginated(
    runtime,
) -> None:
    _engine, _factory, _projects, applications, _authorization, service = runtime
    first = applications.create_draft(
        _draft(name="First owned Project"),
        issued_at=datetime(2026, 6, 1, tzinfo=UTC),
    )
    second = applications.create_draft(
        _draft(str(uuid.uuid4()), name="Second owned Project"),
        issued_at=datetime(2026, 6, 1, tzinfo=UTC),
    )
    applications.create_draft(
        replace(
            _draft(str(uuid.uuid4()), name="Other applicant Project"),
            applicant_subject_id="employee-9000",
        ),
        issued_at=datetime(2026, 6, 1, tzinfo=UTC),
    )
    applications.submit(
        tenant_id=TENANT,
        project_request_code=first["project_request_code"],
        expected_version=1,
        actor_subject_id=APPLICANT,
    )

    page = service.list_applications(
        tenant_id=TENANT,
        requester_subject_id=APPLICANT,
        limit=1,
    )
    assert page["schema_version"] == "eos_project_application_list.v1"
    assert [item["project_request_code"] for item in page["items"]] == [
        second["project_request_code"]
    ]
    assert page["next_cursor"] == second["project_request_code"]

    next_page = service.list_applications(
        tenant_id=TENANT,
        requester_subject_id=APPLICANT,
        cursor=page["next_cursor"],
        limit=1,
    )
    assert [item["project_request_code"] for item in next_page["items"]] == [
        first["project_request_code"]
    ]
    assert next_page["next_cursor"] is None
    empty_page = service.list_applications(
        tenant_id=TENANT,
        requester_subject_id=APPLICANT,
        cursor=first["project_request_code"],
    )
    assert empty_page == {
        "schema_version": "eos_project_application_list.v1",
        "items": [],
        "next_cursor": None,
    }
    submitted = service.list_applications(
        tenant_id=TENANT,
        requester_subject_id=APPLICANT,
        state="submitted",
    )
    assert [item["project_request_code"] for item in submitted["items"]] == [
        first["project_request_code"]
    ]
    with pytest.raises(EosProjectApplicationError, match="state must be"):
        service.list_applications(
            tenant_id=TENANT,
            requester_subject_id=APPLICANT,
            state="UNKNOWN",
        )
    with pytest.raises(EosProjectApplicationError, match="limit must be"):
        service.list_applications(
            tenant_id=TENANT,
            requester_subject_id=APPLICANT,
            limit=101,
        )
    with pytest.raises(EosProjectApplicationError, match="invalid syntax"):
        service.list_applications(
            tenant_id=TENANT,
            requester_subject_id=APPLICANT,
            cursor="bad-cursor",
        )

    class UnavailableSessionFactory:
        def __call__(self):
            raise SQLAlchemyError("database unavailable")

    unavailable_repository = SqlAlchemyEosProjectApplicationRepository(
        UnavailableSessionFactory()
    )
    with pytest.raises(EosProjectApplicationError) as unavailable:
        unavailable_repository.list_by_applicant(
            tenant_id=TENANT,
            applicant_subject_id=APPLICANT,
        )
    assert unavailable.value.error_code == "EOS_PROJECT_APPLICATION_PERSISTENCE_FAILED"


def test_budget_detail_review_list_requires_finance_authority(runtime) -> None:
    _engine, _factory, projects, _applications, authorization, _service = runtime
    repository = MagicMock()
    repository.list_budget_detail_reviews.return_value = {
        "schema_version": "eos_project_application_list.v1",
        "items": [],
        "next_cursor": None,
    }
    service = EosProjectApplicationService(repository, authorization, projects)

    with pytest.raises(EosProjectApplicationError) as denied:
        service.list_budget_detail_reviews(
            tenant_id=TENANT,
            requester_subject_id="finance-approver",
        )
    assert denied.value.error_code == "EOS_PROJECT_APPLICATION_AUTHORIZATION_DENIED"
    repository.list_budget_detail_reviews.assert_not_called()

    authorization.value["scopes"].append("finance:budget:approve")
    result = service.list_budget_detail_reviews(
        tenant_id=TENANT,
        requester_subject_id="finance-approver",
        cursor="VO00R260010",
        limit=10,
    )
    assert result["items"] == []
    repository.list_budget_detail_reviews.assert_called_once_with(
        tenant_id=TENANT,
        cursor="VO00R260010",
        limit=10,
    )


def test_budget_detail_review_repository_filters_and_paginates_readiness() -> None:
    session = MagicMock()
    context = MagicMock()
    context.__enter__.return_value = session
    factory = MagicMock(return_value=context)
    repository = SqlAlchemyEosProjectApplicationRepository(factory)
    repository._projection = lambda _session, row: row["projection"]  # type: ignore[method-assign]
    session.execute.return_value.mappings.return_value = [
        {
            "projection": {
                "project_request_code": "VO00R260004",
                "handoff_readiness": None,
            }
        },
        {
            "projection": {
                "project_request_code": "VO00R260003",
                "handoff_readiness": {"budget_readiness": "BUDGET_APPROVED"},
            }
        },
        {
            "projection": {
                "project_request_code": "VO00R260002",
                "handoff_readiness": {
                    "budget_readiness": "BUDGET_DETAIL_REQUIRED"
                },
            }
        },
        {
            "projection": {
                "project_request_code": "VO00R260001",
                "handoff_readiness": {
                    "budget_readiness": "BUDGET_DETAIL_REQUIRED"
                },
            }
        },
    ]

    first = repository.list_budget_detail_reviews(
        tenant_id=TENANT,
        cursor="VO00R260010",
        limit=1,
    )
    assert [item["project_request_code"] for item in first["items"]] == [
        "VO00R260002"
    ]
    assert first["next_cursor"] == "VO00R260002"

    session.execute.return_value.mappings.return_value = [
        {
            "projection": {
                "project_request_code": "VO00R260001",
                "handoff_readiness": {
                    "budget_readiness": "BUDGET_DETAIL_REQUIRED"
                },
            }
        }
    ]
    final = repository.list_budget_detail_reviews(tenant_id=TENANT, limit=2)
    assert final["next_cursor"] is None

    unavailable = SqlAlchemyEosProjectApplicationRepository(
        MagicMock(side_effect=SQLAlchemyError("database unavailable"))
    )
    with pytest.raises(EosProjectApplicationError) as failed:
        unavailable.list_budget_detail_reviews(tenant_id=TENANT)
    assert failed.value.error_code == "EOS_PROJECT_APPLICATION_PERSISTENCE_FAILED"


def test_code_kinds_year_boundaries_exhaustion_and_validation(runtime) -> None:
    _engine, factory, _projects, applications, _authorization, _service = runtime
    before = datetime(2026, 6, 1, tzinfo=UTC)
    after = datetime(2027, 6, 1, tzinfo=UTC)
    assert (
        applications.allocate_registration_code(
            tenant_id=TENANT, purpose_type="D", issued_at=before
        )
        == "VO00D260001"
    )
    assert (
        applications.allocate_registration_code(
            tenant_id=TENANT, purpose_type="D", issued_at=before
        )
        == "VO00D260002"
    )
    with factory.begin() as session:
        assert (
            applications.allocate_registration_code_in_session(
                session,
                tenant_id=TENANT,
                purpose_type="D",
                issued_at=before,
            )
            == "VO00D260003"
        )
    assert (
        applications.allocate_registration_code(
            tenant_id=TENANT, purpose_type="M", issued_at=before
        )
        == "VO00M260001"
    )
    assert (
        applications.allocate_registration_code(
            tenant_id=TENANT, purpose_type="D", issued_at=after
        )
        == "VO00D270001"
    )

    with factory.begin() as session:
        session.execute(
            update(EOS_PROJECT_CODE_COUNTER_TABLE)
            .where(
                EOS_PROJECT_CODE_COUNTER_TABLE.c.tenant_id == TENANT,
                EOS_PROJECT_CODE_COUNTER_TABLE.c.code_kind == "REGISTRATION",
                EOS_PROJECT_CODE_COUNTER_TABLE.c.purpose_type == "D",
                EOS_PROJECT_CODE_COUNTER_TABLE.c.code_year == 27,
            )
            .values(last_serial=9999)
        )
    with pytest.raises(EosProjectApplicationError) as exhausted:
        applications.allocate_registration_code(
            tenant_id=TENANT, purpose_type="D", issued_at=after
        )
    assert exhausted.value.error_code == "EOS_PROJECT_CODE_EXHAUSTED"

    invalid = [
        replace(_draft(), tenant_id="tenant-a"),
        replace(_draft(), purpose_type="X"),
        replace(_draft(), nvt_project_id=None),
        replace(_draft(), parent_project_id=PROJECT_ID),
    ]
    for value in invalid:
        with pytest.raises(EosProjectApplicationError):
            applications.create_draft(value)

    party_invalid = [
        replace(_draft(str(uuid.uuid4())), project_owner_subject_id=""),
        replace(_draft(str(uuid.uuid4())), project_manager_subject_id="!"),
        replace(
            _draft(str(uuid.uuid4())),
            initial_members=(
                ProjectApplicationMember(PROJECT_MEMBER),
                ProjectApplicationMember(PROJECT_MEMBER),
            ),
        ),
        replace(
            _draft(str(uuid.uuid4())),
            initial_members=(ProjectApplicationMember(PROJECT_OWNER, "VIEWER"),),
        ),
        replace(
            _draft(str(uuid.uuid4())),
            initial_members=(ProjectApplicationMember("employee-2004", "INVALID"),),
        ),
        replace(
            _draft(str(uuid.uuid4())),
            reference_subject_ids=("employee-reference", "employee-reference"),
        ),
        replace(
            _draft(str(uuid.uuid4())),
            reference_subject_ids=(APPLICANT,),
        ),
        replace(
            _draft(str(uuid.uuid4())),
            reference_subject_ids=tuple(f"employee-reference-{i}" for i in range(6)),
        ),
        replace(
            _draft(str(uuid.uuid4())),
            reference_subject_ids=["employee-reference"],  # type: ignore[arg-type]
        ),
    ]
    for value in party_invalid:
        with pytest.raises(EosProjectApplicationError):
            applications.create_draft(value)

    combined = applications.create_draft(
        replace(
            _draft(str(uuid.uuid4())),
            project_owner_subject_id=PROJECT_OWNER,
            project_manager_subject_id=PROJECT_OWNER,
            initial_members=(),
        )
    )
    assert combined["payload"]["initial_members"] == [
        {"subject_id": PROJECT_OWNER, "member_role": "OWNER"}
    ]

    fallback_values = {
        "tenant_id": TENANT,
        "tenant_code": TENANT,
        "code_kind": "REGISTRATION",
        "purpose_type": "S",
        "code_year": 28,
        "last_serial": 1,
        "version": 1,
        "updated_at": datetime.now(UTC),
    }
    with factory.begin() as session:
        assert (
            applications._allocate_locked_fallback(session, fallback_values)
            == "VO00S280001"
        )
        assert (
            applications._allocate_locked_fallback(session, fallback_values)
            == "VO00S280002"
        )
        session.execute(
            update(EOS_PROJECT_CODE_COUNTER_TABLE)
            .where(
                EOS_PROJECT_CODE_COUNTER_TABLE.c.tenant_id == TENANT,
                EOS_PROJECT_CODE_COUNTER_TABLE.c.purpose_type == "S",
                EOS_PROJECT_CODE_COUNTER_TABLE.c.code_year == 28,
            )
            .values(last_serial=9999)
        )
        with pytest.raises(EosProjectApplicationError) as fallback_exhausted:
            applications._allocate_locked_fallback(session, fallback_values)
    assert fallback_exhausted.value.error_code == "EOS_PROJECT_CODE_EXHAUSTED"


def test_application_validation_hierarchy_and_corruption_guards(runtime) -> None:
    _engine, factory, projects, applications, _authorization, _service = runtime
    parent_id = str(uuid.uuid4())
    projects.create_project(
        ProjectInput(
            tenant_id=TENANT,
            project_id=parent_id,
            project_code="PARENT-W30",
            name="Parent Project",
            nvt_project_id=NVT_ID,
        )
    )
    child = applications.create_draft(
        replace(
            _draft(str(uuid.uuid4())),
            parent_project_id=parent_id,
            nvt_project_id=None,
            company_id=COMPANY_ID,
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
    )
    assert child["payload"]["start_date"] == "2026-01-01"
    assert child["payload"]["company_id"] == COMPANY_ID

    with pytest.raises(EosProjectApplicationError) as company_not_effective:
        applications.create_draft(
            replace(
                _draft(str(uuid.uuid4())),
                start_date=date(2025, 12, 31),
            )
        )
    assert (
        company_not_effective.value.error_code
        == "EOS_PROJECT_COMPANY_NOT_EFFECTIVE"
    )

    with pytest.raises(EosProjectApplicationError) as absent_nvt:
        applications.create_draft(
            replace(_draft(str(uuid.uuid4())), nvt_project_id=str(uuid.uuid4()))
        )
    assert absent_nvt.value.error_code == "EOS_NVT_PROJECT_NOT_FOUND"
    with pytest.raises(EosProjectApplicationError) as absent_company:
        applications.create_draft(
            replace(_draft(str(uuid.uuid4())), company_id=str(uuid.uuid4()))
        )
    assert absent_company.value.error_code == "EOS_PROJECT_COMPANY_NOT_FOUND"
    with factory.begin() as session:
        session.execute(
            update(EOS_LEGAL_ENTITY_TABLE)
            .where(EOS_LEGAL_ENTITY_TABLE.c.company_id == COMPANY_ID)
            .values(status="INACTIVE")
        )
    with pytest.raises(EosProjectApplicationError, match="company must be ACTIVE"):
        applications.create_draft(_draft(str(uuid.uuid4())))
    with factory.begin() as session:
        session.execute(
            update(EOS_LEGAL_ENTITY_TABLE)
            .where(EOS_LEGAL_ENTITY_TABLE.c.company_id == COMPANY_ID)
            .values(status="ACTIVE")
        )

    with factory.begin() as session:
        session.execute(
            update(EOS_NVT_PROJECT_TABLE)
            .where(EOS_NVT_PROJECT_TABLE.c.nvt_project_id == NVT_ID)
            .values(status="INACTIVE")
        )
    with pytest.raises(EosProjectApplicationError, match="NVTProject must be ACTIVE"):
        applications.create_draft(_draft(str(uuid.uuid4())))
    with factory.begin() as session:
        session.execute(
            update(EOS_NVT_PROJECT_TABLE)
            .where(EOS_NVT_PROJECT_TABLE.c.nvt_project_id == NVT_ID)
            .values(status="ACTIVE")
        )
        session.execute(
            update(EOS_PROJECT_TABLE)
            .where(EOS_PROJECT_TABLE.c.project_id == parent_id)
            .values(status="INACTIVE")
        )
    with pytest.raises(
        EosProjectApplicationError, match="Parent Project must be ACTIVE"
    ):
        applications.create_draft(
            replace(
                _draft(str(uuid.uuid4())),
                parent_project_id=parent_id,
                nvt_project_id=None,
            )
        )
    with pytest.raises(EosProjectApplicationError) as absent_parent:
        applications.create_draft(
            replace(
                _draft(str(uuid.uuid4())),
                parent_project_id=str(uuid.uuid4()),
                nvt_project_id=None,
            )
        )
    assert absent_parent.value.error_code == "EOS_PROJECT_PARENT_NOT_FOUND"

    invalid_values = [
        replace(_draft(str(uuid.uuid4())), application_id="not-a-uuid"),
        replace(_draft(str(uuid.uuid4())), name=""),
        replace(_draft(str(uuid.uuid4())), currency="KRWW"),
        replace(_draft(str(uuid.uuid4())), company_id="not-a-uuid"),
        replace(_draft(str(uuid.uuid4())), start_date=datetime.now(UTC)),
        replace(
            _draft(str(uuid.uuid4())),
            start_date=date(2026, 2, 1),
            end_date=date(2026, 1, 1),
        ),
    ]
    for value in invalid_values:
        with pytest.raises(EosProjectApplicationError):
            applications.create_draft(value)
    with pytest.raises(EosProjectApplicationError, match="timezone-aware"):
        applications.create_draft(
            _draft(str(uuid.uuid4())),
            issued_at=datetime(2026, 1, 1),  # noqa: DTZ001 - invalid-input case
        )

    corrupt = applications.create_draft(_draft(str(uuid.uuid4())))
    with factory.begin() as session:
        session.execute(
            delete(EOS_PROJECT_APP_REVISION_TABLE).where(
                EOS_PROJECT_APP_REVISION_TABLE.c.application_id
                == corrupt["application_id"]
            )
        )
    with pytest.raises(EosProjectApplicationError) as corruption:
        applications.get_by_request_code(
            tenant_id=TENANT,
            project_request_code=corrupt["project_request_code"],
        )
    assert corruption.value.error_code == "EOS_PROJECT_APPLICATION_CORRUPT"


def test_owner_scope_authorization_and_exact_request_resolver(runtime) -> None:
    _engine, _factory, _projects, applications, authorization, service = runtime
    created = service.create_draft(_draft(), requester_subject_id=APPLICANT)
    assert created["project_owner_subject_id"] == APPLICANT
    assert created["payload"]["company_id"] == COMPANY_ID
    assert created["payload"]["nvt_project_id"] != NVT_ID
    assert (
        service.get_application(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            requester_subject_id=APPLICANT,
        )["request_hash"]
        == created["request_hash"]
    )

    with pytest.raises(EosProjectApplicationError) as mismatch:
        service.create_draft(
            replace(_draft(), applicant_subject_id="another-user"),
            requester_subject_id=APPLICANT,
        )
    assert mismatch.value.status_code == 403
    authorization.value = {
        "active": True,
        "tenant_id": TENANT,
        "subject_id": APPLICANT,
        "scopes": ["project:application:read"],
        "revision_hash": "b" * 64,
    }
    with pytest.raises(EosProjectApplicationError) as denied:
        service.submit(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            expected_version=1,
            requester_subject_id=APPLICANT,
        )
    assert denied.value.error_code == "EOS_PROJECT_APPLICATION_AUTHORIZATION_DENIED"
    assert (
        applications.get_by_request_code(
            tenant_id=TENANT, project_request_code="VO00R269999"
        )
        is None
    )


def test_authority_defaults_fail_closed_without_primary_membership(runtime) -> None:
    _engine, factory, _projects, applications, _authorization, service = runtime
    with factory.begin() as session:
        session.execute(
            delete(EOS_ORG_MEMBERSHIP_TABLE).where(
                EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id == TENANT,
                EOS_ORG_MEMBERSHIP_TABLE.c.principal_id == APPLICANT,
            )
        )
    with pytest.raises(EosProjectApplicationError) as denied:
        service.create_draft(_draft(), requester_subject_id=APPLICANT)
    assert denied.value.error_code == (
        "EOS_PROJECT_APPLICATION_COMPANY_AUTHORITY_AMBIGUOUS"
    )
    assert applications.get_by_request_code(
        tenant_id=TENANT,
        project_request_code="VO00R260001",
    ) is None


def test_authority_defaults_reject_broken_company_and_default_nvt(runtime) -> None:
    _engine, factory, _projects, applications, _authorization, service = runtime
    directory = service.list_directory_contexts(
        tenant_id=TENANT,
        requester_subject_id=APPLICANT,
    )
    assert directory["items"] == [
        {
            "subject_id": APPLICANT,
            "department_code": "FIN",
            "department_name": "Finance Team",
        }
    ]

    with factory.begin() as session:
        session.execute(
            update(EOS_ORG_UNIT_TABLE)
            .where(EOS_ORG_UNIT_TABLE.c.org_unit_id == TEAM_UNIT_ID)
            .values(parent_org_unit_id=None)
        )
    with pytest.raises(EosProjectApplicationError, match="COMPANY ancestor"):
        applications.resolve_application_defaults(
            tenant_id=TENANT,
            applicant_subject_id=APPLICANT,
        )
    with factory.begin() as session:
        session.execute(
            update(EOS_ORG_UNIT_TABLE)
            .where(EOS_ORG_UNIT_TABLE.c.org_unit_id == TEAM_UNIT_ID)
            .values(parent_org_unit_id=COMPANY_UNIT_ID)
        )
        session.execute(
            update(EOS_ORG_UNIT_TABLE)
            .where(EOS_ORG_UNIT_TABLE.c.org_unit_id == COMPANY_UNIT_ID)
            .values(org_unit_code="UNMAPPED")
        )
    with pytest.raises(EosProjectApplicationError, match="Legal Entity"):
        applications.resolve_application_defaults(
            tenant_id=TENANT,
            applicant_subject_id=APPLICANT,
        )

    with factory.begin() as session:
        session.execute(
            update(EOS_ORG_UNIT_TABLE)
            .where(EOS_ORG_UNIT_TABLE.c.org_unit_id == COMPANY_UNIT_ID)
            .values(org_unit_code=TENANT)
        )
    defaults = applications.resolve_application_defaults(
        tenant_id=TENANT,
        applicant_subject_id=APPLICANT,
    )
    with factory.begin() as session:
        session.execute(
            update(EOS_NVT_PROJECT_TABLE)
            .where(EOS_NVT_PROJECT_TABLE.c.nvt_project_id == defaults["nvt_project_id"])
            .values(status="INACTIVE")
        )
    with pytest.raises(EosProjectApplicationError, match="default NVT"):
        applications.resolve_application_defaults(
            tenant_id=TENANT,
            applicant_subject_id=APPLICANT,
        )


def test_authority_defaults_reject_missing_organization_unit(runtime) -> None:
    _engine, factory, _projects, applications, _authorization, _service = runtime
    with factory.begin() as session:
        session.execute(
            delete(EOS_ORG_UNIT_TABLE).where(
                EOS_ORG_UNIT_TABLE.c.org_unit_id == TEAM_UNIT_ID
            )
        )
    with pytest.raises(EosProjectApplicationError, match="COMPANY ancestor"):
        applications.resolve_application_defaults(
            tenant_id=TENANT,
            applicant_subject_id=APPLICANT,
        )


def test_authority_default_repository_maps_database_failures() -> None:
    unavailable_factory = MagicMock()
    unavailable_factory.side_effect = SQLAlchemyError("offline")
    unavailable_factory.begin.side_effect = SQLAlchemyError("offline")
    repository = SqlAlchemyEosProjectApplicationRepository(unavailable_factory)

    with pytest.raises(EosProjectApplicationError, match="persistence"):
        repository.list_active_directory_contexts(tenant_id=TENANT)
    with pytest.raises(EosProjectApplicationError, match="persistence"):
        repository.resolve_application_defaults(
            tenant_id=TENANT,
            applicant_subject_id=APPLICANT,
        )

    conflict_factory = MagicMock()
    conflict_factory.begin.side_effect = IntegrityError(
        "insert", {}, RuntimeError("conflict")
    )
    conflict_repository = SqlAlchemyEosProjectApplicationRepository(conflict_factory)
    with pytest.raises(EosProjectApplicationError, match="conflicts"):
        conflict_repository.resolve_application_defaults(
            tenant_id=TENANT,
            applicant_subject_id=APPLICANT,
        )


def test_default_nvt_fallback_dialect_inserts_once(monkeypatch) -> None:
    session = MagicMock()
    session.get_bind.return_value.dialect.name = "other"
    missing = MagicMock()
    missing.scalar_one_or_none.return_value = None
    found = MagicMock()
    found.mappings.return_value.one_or_none.return_value = {
        "nvt_project_id": NVT_ID,
        "status": "ACTIVE",
    }
    session.execute.side_effect = [missing, MagicMock(), found]

    assert (
        SqlAlchemyEosProjectApplicationRepository._resolve_default_nvt_project(
            session,
            tenant_id=TENANT,
        )
        == NVT_ID
    )
    assert session.execute.call_count == 3

    monkeypatch.setattr(
        SqlAlchemyEosProjectApplicationRepository,
        "_allocate_locked_fallback",
        lambda *_args, **_kwargs: "VO00D260001",
    )
    counter_session = MagicMock()
    counter_session.get_bind.return_value.dialect.name = "other"
    assert (
        SqlAlchemyEosProjectApplicationRepository._allocate_code_in_session(
            counter_session,
            tenant_id=TENANT,
            tenant_code=TENANT,
            code_kind="REGISTRATION",
            purpose_type="D",
            code_year=26,
            now=datetime.now(UTC),
        )
        == "VO00D260001"
    )


def test_submit_rechecks_all_project_parties_with_oa(runtime) -> None:
    _engine, _factory, _projects, applications, authorization, service = runtime
    created = service.create_draft(_draft(), requester_subject_id=APPLICANT)
    authorization.denied_subjects.add(PROJECT_MANAGER)
    with pytest.raises(EosProjectApplicationError) as denied:
        service.submit(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            expected_version=1,
            requester_subject_id=APPLICANT,
        )
    assert denied.value.error_code == "EOS_PROJECT_APPLICATION_PARTY_DENIED"
    assert applications.get_by_request_code(
        tenant_id=TENANT,
        project_request_code=created["project_request_code"],
    )["state"] == "DRAFT"

    authorization.denied_subjects.clear()
    authorization.unavailable_subjects.add(PROJECT_MEMBER)
    with pytest.raises(EosProjectApplicationError) as unavailable:
        service.submit(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            expected_version=1,
            requester_subject_id=APPLICANT,
        )
    assert unavailable.value.error_code == (
        "EOS_PROJECT_APPLICATION_PARTY_UNAVAILABLE"
    )
    assert unavailable.value.retryable is True

    authorization.unavailable_subjects.clear()
    submitted = service.submit(
        tenant_id=TENANT,
        project_request_code=created["project_request_code"],
        expected_version=1,
        requester_subject_id=APPLICANT,
    )
    assert submitted["state"] == "SUBMITTED"


def test_authorization_failure_and_cross_owner_read_matrix(runtime) -> None:
    _engine, _factory, _projects, applications, authorization, service = runtime
    created = applications.create_draft(_draft())
    with pytest.raises(EosProjectApplicationError) as owner_denied:
        applications.revise_draft(
            replace(_draft(), name="Denied"),
            expected_version=1,
            actor_subject_id="employee-2000",
        )
    assert owner_denied.value.error_code == "EOS_PROJECT_APPLICATION_OWNER_DENIED"
    with pytest.raises(EosProjectApplicationError) as version_conflict:
        applications.revise_draft(
            replace(_draft(), name="Wrong version"),
            expected_version=2,
            actor_subject_id=APPLICANT,
        )
    assert (
        version_conflict.value.error_code == "EOS_PROJECT_APPLICATION_VERSION_CONFLICT"
    )

    other = "employee-2000"
    authorization.value = {
        "active": True,
        "tenant_id": TENANT,
        "subject_id": other,
        "scopes": ["project:application:read"],
    }
    with pytest.raises(EosProjectApplicationError) as read_denied:
        service.get_application(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            requester_subject_id=other,
        )
    assert read_denied.value.error_code == "EOS_PROJECT_APPLICATION_READ_DENIED"
    authorization.value["scopes"].append("project:application:admin")
    assert (
        service.get_application(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            requester_subject_id=other,
        )["application_id"]
        == APPLICATION_ID
    )

    authorization.value = AuthorizationSubjectDenied("inactive")
    with pytest.raises(EosProjectApplicationError) as inactive:
        service.get_application(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            requester_subject_id=other,
        )
    assert inactive.value.status_code == 403
    authorization.value = RuntimeError("OA unavailable")
    with pytest.raises(EosProjectApplicationError) as unavailable:
        service.get_application(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            requester_subject_id=other,
        )
    assert unavailable.value.retryable is True
    authorization.value = "malformed"
    with pytest.raises(EosProjectApplicationError) as malformed:
        service.get_application(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            requester_subject_id=other,
        )
    assert malformed.value.status_code == 503

    authorization.value = {
        "active": False,
        "tenant_id": TENANT,
        "subject_id": other,
        "scopes": ["project:application:read"],
    }
    with pytest.raises(EosProjectApplicationError) as denied:
        service.get_application(
            tenant_id=TENANT,
            project_request_code="VO00R269999",
            requester_subject_id=other,
        )
    assert denied.value.status_code == 403


def test_project_code_resolver_and_lifecycle_matrix(runtime) -> None:
    _engine, _factory, projects, _applications, _authorization, service = runtime
    projects.create_project(
        ProjectInput(
            tenant_id=TENANT,
            project_id=PROJECT_ID,
            project_code="LEGACY-W30",
            name="Legacy Project",
            nvt_project_id=NVT_ID,
        )
    )
    resolved = service.resolve_project(
        tenant_id=TENANT,
        project_code="LEGACY-W30",
        requester_subject_id=APPLICANT,
    )
    assert resolved["project_code"] == "LEGACY-W30"
    assert "project_id" not in resolved
    assert (
        projects.get_project_by_code(
            tenant_id=TENANT, project_code="LEGACY-W30", active_only=True
        )
        is not None
    )

    transitions = [
        ("CLOSING", 1),
        ("ACTIVE", 2),
        ("INACTIVE", 3),
        ("ACTIVE", 4),
        ("CLOSING", 5),
        ("CLOSED", 6),
    ]
    for target, version in transitions:
        changed = projects.transition_project_status(
            tenant_id=TENANT,
            project_code="LEGACY-W30",
            target_status=target,
            expected_version=version,
        )
        assert changed["status"] == target
        assert changed["version"] == version + 1
    with pytest.raises(EosProjectError) as terminal:
        projects.transition_project_status(
            tenant_id=TENANT,
            project_code="LEGACY-W30",
            target_status="ACTIVE",
            expected_version=7,
        )
    assert terminal.value.error_code == "EOS_PROJECT_TRANSITION_DENIED"

    with pytest.raises(EosProjectError, match="approved Project registration code"):
        projects.create_project(
            ProjectInput(
                tenant_id=TENANT,
                project_id=str(uuid.uuid4()),
                project_code="VO00D26X001",
                project_request_code="VO00R260001",
                purpose_type="D",
                origin="APPROVED_APPLICATION",
                approval_evidence_ref="approval://wc/case-1",
                approval_evidence_hash=f"sha256:{'a' * 64}",
                project_owner_subject_id=PROJECT_OWNER,
                project_manager_subject_id=PROJECT_MANAGER,
                name="Malformed approved Project",
                nvt_project_id=NVT_ID,
            )
        )


def test_internal_application_api_signed_trust_and_validation(runtime) -> None:
    _engine, _factory, _projects, _applications, _authorization, service = runtime
    app = create_eos_app(environ={})
    app.state.eos_project_application_service = service
    client = TestClient(app)
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-eos")
    headers = {
        "Authorization": f"Bearer {token.access_token}",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": APPLICANT,
    }
    payload = {
        "application_id": APPLICATION_ID,
        "purpose_type": "D",
        "name": "API Project",
        "project_owner_subject_id": PROJECT_OWNER,
        "project_manager_subject_id": PROJECT_MANAGER,
        "initial_members": [
            {"subject_id": PROJECT_MEMBER, "member_role": "MEMBER"}
        ],
        "nvt_project_id": NVT_ID,
        "company_id": COMPANY_ID,
        "currency": "KRW",
    }
    assert (
        client.post(
            "/internal/v2/project-applications",
            json=payload,
            headers={
                "X-NeX-Tenant-Id": TENANT,
                "X-NeX-Subject-Id": APPLICANT,
            },
        ).status_code
        == 401
    )
    created = client.post(
        "/internal/v2/project-applications", json=payload, headers=headers
    )
    assert created.status_code == 201
    code = created.json()["project_request_code"]
    listed = client.get(
        "/internal/v2/project-applications",
        params={"state": "DRAFT", "limit": 1},
        headers=headers,
    )
    assert listed.status_code == 200
    assert listed.json()["items"][0]["project_request_code"] == code
    assert listed.json()["next_cursor"] is None
    invalid_view = client.get(
        "/internal/v2/project-applications",
        params={"view": "UNKNOWN"},
        headers=headers,
    )
    assert invalid_view.status_code == 422
    _authorization.value["scopes"].append("finance:budget:approve")
    budget_reviews = client.get(
        "/internal/v2/project-applications",
        params={"view": "BUDGET_DETAIL_REVIEW"},
        headers=headers,
    )
    assert budget_reviews.status_code == 200
    assert budget_reviews.json() == {
        "schema_version": "eos_project_application_list.v1",
        "items": [],
        "next_cursor": None,
    }
    companies = client.get(
        "/internal/v2/project-application-references/legal-entities",
        headers=headers,
    )
    assert companies.status_code == 200
    assert companies.json() == {
        "schema_version": "eos_project_application_company_reference_list.v1",
        "items": [
            {
                "company_id": COMPANY_ID,
                "company_code": "VO00",
                "name": "VO00 Company",
                "functional_currency": "KRW",
            }
        ],
    }
    directory = client.get(
        "/internal/v2/project-application-references/directory-contexts",
        headers=headers,
    )
    assert directory.status_code == 200
    assert directory.json()["items"][0]["subject_id"] == APPLICANT

    for invalid_members in ("invalid", ["invalid"]):
        invalid = client.post(
            "/internal/v2/project-applications",
            headers=headers,
            json={
                **payload,
                "application_id": str(uuid.uuid4()),
                "initial_members": invalid_members,
            },
        )
        assert invalid.status_code == 422
    invalid_date = client.post(
        "/internal/v2/project-applications",
        headers=headers,
        json={
            **payload,
            "application_id": str(uuid.uuid4()),
            "start_date": "2026-99-99",
        },
    )
    assert invalid_date.status_code == 422
    assert (
        client.post(
            f"/internal/v2/project-applications/{code}:request-approval",
            headers={
                "X-NeX-Tenant-Id": TENANT,
                "X-NeX-Subject-Id": APPLICANT,
            },
            json={"expected_version": 1},
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/internal/v2/project-applications",
            params={"cursor": "not-a-request-code"},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.get(
            f"/internal/v2/project-applications/{code}", headers=headers
        ).status_code
        == 200
    )
    malformed = client.post(
        f"/internal/v2/project-applications/{code}:submit",
        json={"expected_version": 0},
        headers=headers,
    )
    assert malformed.status_code == 422
    submitted = client.post(
        f"/internal/v2/project-applications/{code}:submit",
        json={"expected_version": 1},
        headers=headers,
    )
    assert submitted.status_code == 200
    assert submitted.json()["state"] == "SUBMITTED"


def test_internal_application_api_revision_resolver_and_failure_paths(runtime) -> None:
    _engine, _factory, projects, _applications, _authorization, service = runtime
    projects.create_project(
        ProjectInput(
            tenant_id=TENANT,
            project_id=PROJECT_ID,
            project_code="API-RESOLVE",
            name="Resolvable Project",
            nvt_project_id=NVT_ID,
        )
    )
    app = create_eos_app(environ={})
    app.state.eos_project_application_service = service
    client = TestClient(app)
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-eos")
    headers = {
        "Authorization": f"Bearer {token.access_token}",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": APPLICANT,
    }
    created = client.post(
        "/internal/v2/project-applications",
        headers=headers,
        json={
            "application_id": APPLICATION_ID,
            "purpose_type": "D",
            "name": "API revision",
            "project_owner_subject_id": PROJECT_OWNER,
            "project_manager_subject_id": PROJECT_MANAGER,
            "nvt_project_id": NVT_ID,
            "company_id": COMPANY_ID,
            "start_date": "2026-01-01",
        },
    )
    assert created.status_code == 201
    code = created.json()["project_request_code"]
    revised = client.patch(
        f"/internal/v2/project-applications/{code}",
        headers=headers,
        json={
            "expected_version": 1,
            "purpose_type": "M",
            "name": "API revised",
            "nvt_project_id": NVT_ID,
            "company_id": COMPANY_ID,
            "end_date": "2026-12-31",
        },
    )
    assert revised.status_code == 200
    assert revised.json()["current_revision"] == 2
    resolved = client.get(
        "/internal/v2/projects:resolve",
        params={"project_code": "API-RESOLVE", "active_only": True},
        headers=headers,
    )
    assert resolved.status_code == 200
    assert "project_id" not in resolved.json()
    assert (
        client.get(
            "/internal/v2/projects:resolve",
            params={"project_code": "MISSING"},
            headers=headers,
        ).status_code
        == 404
    )
    invalid_date = client.post(
        "/internal/v2/project-applications",
        headers=headers,
        json={
            "application_id": str(uuid.uuid4()),
            "purpose_type": "D",
            "name": "Invalid date",
            "project_owner_subject_id": PROJECT_OWNER,
            "project_manager_subject_id": PROJECT_MANAGER,
            "nvt_project_id": NVT_ID,
            "start_date": 20260101,
        },
    )
    assert invalid_date.status_code == 422

    app.state.eos_project_application_service = None
    assert (
        client.get(
            f"/internal/v2/project-applications/{code}", headers=headers
        ).status_code
        == 503
    )


def test_migration_contract_and_operation_registry() -> None:
    from nex_runtime import DEFAULT_OPERATION_REGISTRY

    migration = "database/nex-eos/migrations/2531_eos_project_application_lifecycle.sql"
    sql_text = Path(migration).read_text(encoding="utf-8")
    assert "eos_project_application" in sql_text
    assert "eos_project_app_revision" in sql_text
    assert "eos_project_code_counter" in sql_text
    assert "trg_eos_project_app_revision_immutable" in sql_text
    assert "trg_eos_project_business_identity" in sql_text
    assert "CLOSING" in sql_text and "CLOSED" in sql_text
    party_migration = Path(
        "database/nex-eos/migrations/2536_eos_project_application_parties.sql"
    ).read_text(encoding="utf-8")
    assert "project_owner_subject_id" in party_migration
    assert "project_manager_subject_id" in party_migration
    assert "Project parties may change only in a new DRAFT revision" in (
        party_migration
    )
    for operation in (
        "PROJECT.APPLICATION.CREATE",
        "PROJECT.APPLICATION.REVISE",
        "PROJECT.APPLICATION.SUBMIT",
        "PROJECT.APPLICATION.GET",
        "PROJECT.APPLICATION.LIST",
        "PROJECT.COMPANY_REFERENCE.LIST",
        "PROJECT.PROJECT.RESOLVE",
    ):
        assert (
            DEFAULT_OPERATION_REGISTRY.resolve(operation).canonical_operation
            == operation
        )

    import yaml

    contract = yaml.safe_load(
        Path("contracts/openapi/nex-eos.openapi.yaml").read_text(encoding="utf-8")
    )
    application_path = contract["paths"]["/internal/v2/project-applications"]
    assert application_path["get"]["operationId"] == "PROJECT.APPLICATION.LIST"
    draft_schema = contract["components"]["schemas"][
        "ProjectApplicationDraftCommand"
    ]
    assert "project_manager_subject_id" in draft_schema["required"]
    # The immutable D04/D12 release signs the complete EOS OpenAPI artifact,
    # so historical compatibility fields remain there. Runtime AE/EOS tests
    # prove that browser values are not forwarded or trusted.
    assert "project_manager_subject_id" in draft_schema["properties"]
    assert "initial_members" in draft_schema["properties"]
    assert draft_schema["properties"]["reference_subject_ids"] == {
        "type": "array",
        "maxItems": 5,
        "uniqueItems": True,
        "default": [],
        "items": {"type": "string", "minLength": 1, "maxLength": 128},
    }


@pytest.mark.skipif(
    not DATABASE_URL or not POSTGRES_SMOKE,
    reason="Protected W30-S00A EOS PostgreSQL smoke is disabled",
)
def test_actual_postgres_migration_concurrent_codes_and_zero_residue() -> None:
    schema_name = f"mybee_w30s00a_{uuid.uuid4().hex}"
    psycopg_url = psycopg_database_url(DATABASE_URL)
    with (
        psycopg.connect(psycopg_url, autocommit=True) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute("SELECT current_database(), current_user")
        assert cursor.fetchone() == ("nex_eos_test", "nex_eos_user")
        cursor.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name)))
    scoped_url = (
        make_url(DATABASE_URL)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )
    try:
        result = run_service_migrations(
            "nex-eos", database_url=scoped_url, profile="test"
        )
        assert "2531_eos_project_application_lifecycle" in result.applied
        db = build_eos_database_runtime(
            environ={"NEX_EOS_TEST_DATABASE_URL": scoped_url},
            database_env="NEX_EOS_TEST_DATABASE_URL",
        )
        SqlAlchemyEosLegalEntityRepository(
            db.session_factory
        ).create_legal_entity(
            LegalEntityInput(
                TENANT,
                COMPANY_ID,
                "VO00",
                "VO00 Company",
                "KRW",
                "KRW",
                "Asia/Seoul",
                date(2026, 1, 1),
            )
        )
        projects = SqlAlchemyEosProjectRepository(db.session_factory)
        projects.create_nvt_project(
            NvtProjectInput(TENANT, NVT_ID, "NVT-W30-PG", "W30 PG Portfolio")
        )

        def create(index: int) -> str:
            repository = SqlAlchemyEosProjectApplicationRepository(db.session_factory)
            return repository.create_draft(
                _draft(
                    str(uuid.uuid4()),
                    name=f"Concurrent Project {index}",
                ),
                issued_at=datetime(2026, 6, 1, tzinfo=UTC),
            )["project_request_code"]

        with ThreadPoolExecutor(max_workers=8) as executor:
            codes = list(executor.map(create, range(32)))
        assert len(set(codes)) == 32
        assert min(codes) == "VO00R260001"
        assert max(codes) == "VO00R260032"

        repository = SqlAlchemyEosProjectApplicationRepository(db.session_factory)
        sample = repository.get_by_request_code(
            tenant_id=TENANT, project_request_code=codes[0]
        )
        assert sample is not None
        assert sample["payload"]["name"].startswith("Concurrent Project")
        with db.session_factory.begin() as session:
            row = (
                session.execute(
                    select(EOS_PROJECT_CODE_COUNTER_TABLE).where(
                        EOS_PROJECT_CODE_COUNTER_TABLE.c.tenant_id == TENANT,
                        EOS_PROJECT_CODE_COUNTER_TABLE.c.code_kind == "REQUEST",
                        EOS_PROJECT_CODE_COUNTER_TABLE.c.code_year == 26,
                    )
                )
                .mappings()
                .one()
            )
        assert row["last_serial"] == 32
        db.engine.dispose()
    finally:
        with (
            psycopg.connect(psycopg_url, autocommit=True) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema_name)
                )
            )
            cursor.execute(
                "SELECT to_regnamespace(%s)",
                (schema_name,),
            )
            assert cursor.fetchone() == (None,)
