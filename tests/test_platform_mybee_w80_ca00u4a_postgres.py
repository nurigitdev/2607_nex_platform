from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from nex_eos import (
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    EosProjectApplicationApprovalService,
    LegalEntityInput,
    NvtProjectInput,
    ProjectApplicationDraft,
    ProjectApplicationMember,
    SqlAlchemyEosApprovalPolicyRepository,
    SqlAlchemyEosLegalEntityRepository,
    SqlAlchemyEosProjectApplicationRepository,
    SqlAlchemyEosProjectRepository,
    build_eos_database_runtime,
)
from nex_runtime import psycopg_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from nex_wc.approvals import (
    ApprovalWorkItemService,
    SqlAlchemyApprovalWorkItemRepository,
)
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

TENANT = "U4A0"
COMPANY_ID = "c4a00000-0000-4000-8000-000000000001"
NVT_ID = "c4a00000-0000-4000-8000-000000000002"
APPLICATION_ID = "c4a00000-0000-4000-8000-000000000003"
POLICY_ID = "c4a00000-0000-4000-8000-000000000004"
APPLICANT = "employee-u4a-applicant"
PROJECT_OWNER = "employee-u4a-owner"
PROJECT_MANAGER = "employee-u4a-manager"
PROJECT_MEMBER = "employee-u4a-member"
REFERENCE_RECIPIENT = "employee-u4a-reference"
TEAM_LEAD = "employee-u4a-team-lead"
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)

DATABASES = {
    "nex-eos": os.getenv("NEX_EOS_TEST_DATABASE_URL", ""),
    "nex-wc": os.getenv("NEX_WC_TEST_DATABASE_URL", ""),
    "nex-oa": os.getenv("NEX_OA_TEST_DATABASE_URL", ""),
}

postgres_smoke = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00U4A_POSTGRES_SMOKE") != "1"
    or not all(DATABASES.values()),
    reason="W80-CA00U.4A protected PostgreSQL smoke is disabled",
)


class _Authority:
    def effective_authorization(self, *, tenant_id: str, subject_id: str):
        scopes = (
            ["project:application:request-approval"]
            if subject_id == APPLICANT
            else ["approval:read"]
        )
        return {
            "active": True,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": scopes,
            "roles": ["EMPLOYEE"],
            "revision_hash": "sha256:" + "a" * 64,
            "decision_ref": f"oa-authz:{subject_id}:u4a",
        }


class _ApproverResolver:
    def resolve_project_committee_stage(
        self,
        *,
        tenant_id: str,
        scope_subject_id: str,
        requester_subject_id: str,
        position_type: str,
        stage_order: int,
        stage_count: int,
    ) -> dict[str, object]:
        semantic = {
            "schema_version": "eos_project_committee_stage_resolution_binding.v1",
            "tenant_id": tenant_id,
            "scope_subject_id": scope_subject_id,
            "requester_subject_id": requester_subject_id,
            "position_type": position_type,
            "stage_order": stage_order,
            "stage_count": stage_count,
            "principal_ref": {"type": "oa.user", "id": TEAM_LEAD},
            "org_unit_ref": {"type": "eos.org_unit", "id": _id("org")},
            "org_unit_version": 1,
            "position_ref": {"type": "eos.position", "id": _id("position")},
            "position_assignment_ref": {
                "type": "eos.position_assignment",
                "id": _id("assignment"),
            },
            "position_assignment_version": 1,
            "scope_membership_ref": {
                "type": "eos.org_membership",
                "id": _id("membership"),
            },
            "scope_membership_version": 1,
            "ancestry_depth": 0,
        }
        resolution_hash = semantic_sha256_hash_ref(semantic)
        return {
            **semantic,
            "schema_version": "eos_project_committee_stage_resolution.v1",
            "resolution_ref": (
                "eos.project-committee-resolution:"
                + resolution_hash.removeprefix("sha256:")
            ),
            "resolution_hash": resolution_hash,
            "resolved_at": NOW.isoformat(),
            "security_authorization": False,
        }


def _id(name: str) -> str:
    return str(uuid.uuid5(uuid.UUID(APPLICATION_ID), name))


def _assert_identity_and_migrations(service_id: str, engine) -> None:
    url = make_url(DATABASES[service_id])
    expected_database = service_id.replace("-", "_") + "_test"
    expected_user = service_id.replace("-", "_") + "_user"
    assert url.database == expected_database
    assert url.username == expected_user
    with engine.connect() as connection:
        assert tuple(
            connection.execute(text("SELECT current_database(), current_user")).one()
        ) == (expected_database, expected_user)
        applied = set(
            connection.execute(text("SELECT version FROM schema_migrations")).scalars()
        )
    assert applied == {item.version for item in load_migrations(service_id)}


def _cleanup_wc(wc_engine) -> None:
    with wc_engine.begin() as connection:
        connection.execute(
            text("DELETE FROM wc_approval_claim WHERE tenant_id = :tenant"),
            {"tenant": TENANT},
        )
        connection.execute(
            text("DELETE FROM wc_approval_outbox WHERE tenant_id = :tenant"),
            {"tenant": TENANT},
        )
        connection.execute(
            text("DELETE FROM wc_approval_decision WHERE tenant_id = :tenant"),
            {"tenant": TENANT},
        )
        connection.execute(
            text("DELETE FROM wc_approval_work_item WHERE tenant_id = :tenant"),
            {"tenant": TENANT},
        )


@postgres_smoke
def test_project_revision_freezes_line_and_delivers_reference_to_actual_wc() -> None:
    for service_id in ("nex-wc", "nex-oa"):
        run_service_migrations(
            service_id,
            database_url=DATABASES[service_id],
            profile="test",
        )
    engines = {
        service_id: create_engine(url, poolclass=NullPool)
        for service_id, url in DATABASES.items()
    }
    wc_engine = engines["nex-wc"]
    schema_name = f"mybee_w80ca00u4a_{uuid.uuid4().hex}"
    psycopg_url = psycopg_database_url(DATABASES["nex-eos"])
    with (
        psycopg.connect(psycopg_url, autocommit=True) as connection,
        connection.cursor() as cursor,
    ):
        cursor.execute("SELECT current_database(), current_user")
        assert cursor.fetchone() == ("nex_eos_test", "nex_eos_user")
        cursor.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name)))
    scoped_eos_url = (
        make_url(DATABASES["nex-eos"])
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )
    try:
        run_service_migrations(
            "nex-eos", database_url=scoped_eos_url, profile="test"
        )
        _assert_identity_and_migrations("nex-wc", wc_engine)
        _assert_identity_and_migrations("nex-oa", engines["nex-oa"])
        _cleanup_wc(wc_engine)

        database = build_eos_database_runtime(
            environ={"NEX_EOS_TEST_DATABASE_URL": scoped_eos_url},
            database_env="NEX_EOS_TEST_DATABASE_URL",
        )
        SqlAlchemyEosLegalEntityRepository(
            database.session_factory
        ).create_legal_entity(
            LegalEntityInput(
                TENANT,
                COMPANY_ID,
                "U4A0",
                "U4A Project Reference Company",
                "KRW",
                "KRW",
                "Asia/Seoul",
                NOW.date(),
            )
        )
        projects = SqlAlchemyEosProjectRepository(database.session_factory)
        projects.create_nvt_project(
            NvtProjectInput(TENANT, NVT_ID, "NVT-U4A", "U4A Portfolio")
        )
        SqlAlchemyEosApprovalPolicyRepository(
            database.session_factory
        ).create_policy(
            ApprovalPolicyInput(
                tenant_id=TENANT,
                approval_policy_id=POLICY_ID,
                policy_key="mybee.project-application.reference-postgres",
                name="Project reference protected PostgreSQL",
                approval_domain="BUSINESS_FORMAL",
                effective_from=NOW - timedelta(days=1),
                transaction_type="PROJECT_APPLICATION",
                stages=(ApprovalPolicyStageInput("TEAM_LEAD"),),
            )
        )
        applications = SqlAlchemyEosProjectApplicationRepository(
            database.session_factory
        )
        created = applications.create_draft(
            ProjectApplicationDraft(
                tenant_id=TENANT,
                application_id=APPLICATION_ID,
                purpose_type="D",
                applicant_subject_id=APPLICANT,
                name="Project reference PostgreSQL",
                project_owner_subject_id=PROJECT_OWNER,
                project_manager_subject_id=PROJECT_MANAGER,
                initial_members=(ProjectApplicationMember(PROJECT_MEMBER),),
                reference_subject_ids=(REFERENCE_RECIPIENT,),
                nvt_project_id=NVT_ID,
                company_id=COMPANY_ID,
            ),
            issued_at=NOW,
        )
        submitted = applications.submit(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            expected_version=1,
            actor_subject_id=APPLICANT,
        )
        wc_sessions = sessionmaker(wc_engine, expire_on_commit=False)
        wc_service = ApprovalWorkItemService(
            SqlAlchemyApprovalWorkItemRepository(wc_sessions)
        )
        service = EosProjectApplicationApprovalService(
            session_factory=database.session_factory,
            authorization_source=_Authority(),
            wc_client=wc_service,
            approver_resolver=_ApproverResolver(),
            project_agent_profile_policy_ref=(
                "policy://nex-platform/project-agent-lifecycle/v1"
            ),
            clock=lambda: NOW,
        )

        receipt = service.request_approval(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            approval_policy_id=POLICY_ID,
            expected_version=submitted["version"],
            requester_subject_id=APPLICANT,
        )
        replay = service.request_approval(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            approval_policy_id=POLICY_ID,
            expected_version=submitted["version"],
            requester_subject_id=APPLICANT,
        )

        assert receipt["created"] is True
        assert replay["created"] is False
        assert receipt["approval_line_revision"] == replay[
            "approval_line_revision"
        ]
        assert len(receipt["reference_publication"]["references"]) == 1
        assert receipt["reference_publication"]["references"][0]["work_item"][
            "target_approver_ref"
        ] == REFERENCE_RECIPIENT
        assert replay["reference_publication"]["references"][0]["created"] is False

        with database.session_factory() as session:
            assert session.execute(
                text(
                    "SELECT count(*) FROM eos_approval_line_revision "
                    "WHERE tenant_id = :tenant"
                ),
                {"tenant": TENANT},
            ).scalar_one() == 1
            assert session.execute(
                text(
                    "SELECT count(*) FROM eos_approval_line_entry "
                    "WHERE tenant_id = :tenant"
                ),
                {"tenant": TENANT},
            ).scalar_one() == 2
        with wc_engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT routing_mode, target_approver_ref, state "
                    "FROM wc_approval_work_item WHERE tenant_id = :tenant "
                    "ORDER BY routing_mode"
                ),
                {"tenant": TENANT},
            ).mappings().all()
        assert len(rows) == 2
        assert {row["routing_mode"] for row in rows} == {
            "LEGACY_TARGETS",
            "REFERENCE",
        }
        reference = next(row for row in rows if row["routing_mode"] == "REFERENCE")
        assert reference["target_approver_ref"] == REFERENCE_RECIPIENT
        assert reference["state"] == "PENDING"
        database.engine.dispose()
    finally:
        _cleanup_wc(wc_engine)
        with (
            psycopg.connect(psycopg_url, autocommit=True) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema_name)
                )
            )
            cursor.execute("SELECT to_regnamespace(%s)", (schema_name,))
            assert cursor.fetchone() == (None,)
        for engine in engines.values():
            engine.dispose()
