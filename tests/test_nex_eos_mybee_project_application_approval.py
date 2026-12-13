from __future__ import annotations

import json
import os
import shutil
import uuid
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import psycopg
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from nex_eos import (
    EOS_APPROVAL_POLICY_STAGE_TABLE,
    EOS_APPROVAL_POLICY_TABLE,
    EOS_METADATA,
    EOS_OUTBOX_TABLE,
    EOS_PROJECT_APP_APPROVAL_TABLE,
    EOS_PROJECT_APP_DECISION_TABLE,
    EOS_PROJECT_APP_REVISION_TABLE,
    EOS_PROJECT_APPLICATION_TABLE,
    EOS_PROJECT_COMPANY_BINDING_TABLE,
    EOS_PROJECT_MEMBER_TABLE,
    EOS_PROJECT_TABLE,
    PROJECT_APPLICATION_APPROVAL_RESUME_PREFIX,
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    EosApproverResolutionError,
    EosGovernedProjectError,
    EosGovernedProjectService,
    EosProjectApplicationApprovalError,
    EosProjectApplicationApprovalService,
    EosProjectApplicationError,
    EosServiceCaller,
    LegalEntityInput,
    NvtProjectInput,
    ProjectApplicationDraft,
    ProjectApplicationMember,
    SqlAlchemyEosApprovalPolicyRepository,
    SqlAlchemyEosBusinessTransactionCoordinator,
    SqlAlchemyEosLegalEntityRepository,
    SqlAlchemyEosProjectApplicationRepository,
    SqlAlchemyEosProjectRepository,
    build_eos_database_runtime,
    create_eos_app,
    is_project_application_approval_delivery,
    project_application_approvals,
    project_applications,
)
from nex_eos.authorization import AuthorizationSubjectDenied
from nex_eos.project_application_approvals import (
    _parse_approval_resume_target,
    _project_parties,
)
from nex_eos.project_applications import _project_handoff_readiness
from nex_runtime import issue_mock_service_token, psycopg_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine, delete, func, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

NOW = datetime(2026, 11, 12, 5, 0, tzinfo=UTC)
TENANT = "VO00"
APPLICANT = "employee-1004"
PROJECT_OWNER = "employee-2001"
PROJECT_MANAGER = "employee-2002"
PROJECT_MEMBER = "employee-2003"
REFERENCE_RECIPIENT = "employee-2004"
TEAM_LEAD = "approver-team-lead"
CEO = "approver-ceo"
NVT_ID = "b4000000-0000-4000-8000-000000000001"
COMPANY_ID = "b4000000-0000-4000-8000-000000000009"
APPLICATION_ID = "b4000000-0000-4000-8000-000000000002"
POLICY_ID = "b4000000-0000-4000-8000-000000000003"
DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
POSTGRES_SMOKE = os.getenv("NEX_EOS_MYBEE_W30_S00B_POSTGRES_SMOKE") == "1"
REVISION_CASE_POSTGRES_SMOKE = (
    os.getenv("NEX_EOS_MYBEE_W80_CA00Q2A_POSTGRES_SMOKE") == "1"
)
PROJECT_AGENT_POLICY_REF = "policy://nex-platform/project-agent-lifecycle/v1"


class AuthorizationSource:
    def __init__(self) -> None:
        self.active = True
        self.unavailable = False
        self.inactive_subjects: set[str] = set()
        self.roles = {TEAM_LEAD: ["TEAM_LEAD"], CEO: ["CEO"]}

    def effective_authorization(self, *, tenant_id: str, subject_id: str):
        if self.unavailable:
            raise RuntimeError("OA unavailable")
        scopes = (
            [
                "project:application:create",
                "project:application:submit",
                "project:application:read",
                "project:application:request-approval",
                "approval:decide",
            ]
            if subject_id == APPLICANT
            else ["approval:decide"]
        )
        return {
            "active": self.active and subject_id not in self.inactive_subjects,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": scopes,
            "roles": self.roles.get(subject_id, ["EMPLOYEE"]),
            "revision_hash": "sha256:" + "a" * 64,
            "decision_ref": f"oa-authz:{subject_id}",
        }


class WcClient:
    def __init__(self) -> None:
        self.items: dict[str, dict] = {}
        self.unavailable = False

    def create_or_get(self, value):
        if self.unavailable:
            raise RuntimeError("WC unavailable")
        item = dict(value)
        existing = self.items.setdefault(item["approval_work_item_id"], item)
        return {"work_item": dict(existing), "created": existing is item}


class ApproverResolver:
    def __init__(
        self,
        *,
        error: Exception | None = None,
        mutation: dict | None = None,
    ) -> None:
        self.principals = {"TEAM_LEAD": TEAM_LEAD, "CEO": CEO}
        self.error = error
        self.mutation = mutation or {}

    def resolve_project_committee_stage(
        self,
        *,
        tenant_id: str,
        scope_subject_id: str,
        requester_subject_id: str,
        position_type: str,
        stage_order: int,
        stage_count: int,
    ) -> dict:
        if self.error is not None:
            raise self.error
        principal = self.principals[position_type]
        namespace = uuid.UUID(APPLICATION_ID)
        semantic = {
            "schema_version": "eos_project_committee_stage_resolution_binding.v1",
            "tenant_id": tenant_id,
            "scope_subject_id": scope_subject_id,
            "requester_subject_id": requester_subject_id,
            "position_type": position_type,
            "stage_order": stage_order,
            "stage_count": stage_count,
            "principal_ref": {"type": "oa.user", "id": principal},
            "org_unit_ref": {
                "type": "eos.org_unit",
                "id": str(uuid.uuid5(namespace, f"org-{position_type}")),
            },
            "org_unit_version": 1,
            "position_ref": {
                "type": "eos.position",
                "id": str(uuid.uuid5(namespace, f"position-{position_type}")),
            },
            "position_assignment_ref": {
                "type": "eos.position_assignment",
                "id": str(uuid.uuid5(namespace, f"assignment-{position_type}")),
            },
            "position_assignment_version": 1,
            "scope_membership_ref": {
                "type": "eos.org_membership",
                "id": str(uuid.uuid5(namespace, "manager-membership")),
            },
            "scope_membership_version": 1,
            "ancestry_depth": stage_order - 1,
        }
        resolution_hash = semantic_sha256_hash_ref(semantic)
        result = {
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
        result.update(self.mutation)
        return result


@pytest.fixture
def runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    SqlAlchemyEosLegalEntityRepository(sessions).create_legal_entity(
        LegalEntityInput(
            TENANT,
            COMPANY_ID,
            "VO00",
            "VO00 Company",
            "KRW",
            "KRW",
            "Asia/Seoul",
            NOW.date(),
        )
    )
    projects = SqlAlchemyEosProjectRepository(sessions)
    projects.create_nvt_project(
        NvtProjectInput(TENANT, NVT_ID, "NVT-W30", "W30 Portfolio")
    )
    SqlAlchemyEosApprovalPolicyRepository(sessions).create_policy(
        ApprovalPolicyInput(
            tenant_id=TENANT,
            approval_policy_id=POLICY_ID,
            policy_key="mybee.project-application.committee",
            name="MyBee Project Committee",
            approval_domain="BUSINESS_FORMAL",
            effective_from=NOW - timedelta(days=1),
            transaction_type="PROJECT_APPLICATION",
            stages=(
                ApprovalPolicyStageInput("TEAM_LEAD"),
                ApprovalPolicyStageInput("CEO"),
            ),
        )
    )
    applications = SqlAlchemyEosProjectApplicationRepository(sessions)
    created = applications.create_draft(
        ProjectApplicationDraft(
            tenant_id=TENANT,
            application_id=APPLICATION_ID,
            purpose_type="D",
            applicant_subject_id=APPLICANT,
            name="Project Committee Runtime",
            project_owner_subject_id=PROJECT_OWNER,
            project_manager_subject_id=PROJECT_MANAGER,
            initial_members=(ProjectApplicationMember(PROJECT_MEMBER),),
            reference_subject_ids=(REFERENCE_RECIPIENT,),
            nvt_project_id=NVT_ID,
            company_id=COMPANY_ID,
            currency="KRW",
            overview="Project committee review overview",
        ),
        issued_at=NOW,
    )
    submitted = applications.submit(
        tenant_id=TENANT,
        project_request_code=created["project_request_code"],
        expected_version=1,
        actor_subject_id=APPLICANT,
    )
    auth = AuthorizationSource()
    wc = WcClient()
    service = EosProjectApplicationApprovalService(
        session_factory=sessions,
        authorization_source=auth,
        wc_client=wc,
        approver_resolver=ApproverResolver(),
        project_agent_profile_policy_ref=PROJECT_AGENT_POLICY_REF,
        clock=lambda: NOW,
    )
    yield sessions, submitted, auth, wc, service
    engine.dispose()


def _request(service, application):
    return service.request_approval(
        tenant_id=TENANT,
        project_request_code=application["project_request_code"],
        approval_policy_id=None,
        expected_version=application["version"],
        requester_subject_id=APPLICANT,
    )


def _delivery(item, *, principal: str, decision: str, suffix: str):
    terminal = {
        **item,
        "state": "APPROVED" if decision == "APPROVE" else "REJECTED",
        "version": item["version"] + 1,
    }
    decided_at = (NOW + timedelta(minutes=int(suffix))).isoformat()
    namespace = uuid.UUID(APPLICATION_ID)
    decision_id = str(uuid.uuid5(namespace, f"decision-{suffix}"))
    return {
        "schema_version": "wc_approval_delivery.v1",
        "outbox_id": str(uuid.uuid5(namespace, f"outbox-{suffix}")),
        "work_item": terminal,
        "decision": {
            "schema_version": "wc_approval_decision.v1",
            "tenant_id": TENANT,
            "decision_id": decision_id,
            "approval_work_item_id": item["approval_work_item_id"],
            "decision": decision,
            "decided_by": principal,
            "decision_comment": "committee decision",
            "decision_version": 1,
            "authorized_by_oa": True,
            "oa_decision_ref": "oa-wc:project-committee",
            "authorization_revision_hash": "sha256:" + "b" * 64,
            "authorization_checked_at": decided_at,
            "decided_at": decided_at,
        },
        "event": {
            "schema_version": "wc_approval_event.v1",
            "tenant_id": TENANT,
            "event_id": str(uuid.uuid5(namespace, f"event-{suffix}")),
            "event_type": "BUSINESS_FORMAL_APPROVAL_DECIDED",
            "approval_work_item_id": item["approval_work_item_id"],
            "decision_id": decision_id,
            "approval_domain": "BUSINESS_FORMAL",
            "decision": decision,
            "decided_by": principal,
            "oa_decision_ref": "oa-wc:project-committee",
            "occurred_at": decided_at,
            "correlation_id": f"project-committee-correlation-{suffix}",
            "causation_id": f"project-committee-causation-{suffix}",
        },
    }


def _replace(payload: dict, path: str, value) -> dict:
    changed = deepcopy(payload)
    target = changed
    parts = path.split(".")
    for part in parts[:-1]:
        target = target[part]
    target[parts[-1]] = value
    return changed


def _party_payload() -> dict:
    return {
        "schema_version": "eos_project_application_draft.v2",
        "project_owner_subject_id": PROJECT_OWNER,
        "project_manager_subject_id": PROJECT_MANAGER,
        "initial_members": [
            {"subject_id": PROJECT_OWNER, "member_role": "OWNER"},
            {"subject_id": PROJECT_MANAGER, "member_role": "MANAGER"},
            {"subject_id": PROJECT_MEMBER, "member_role": "MEMBER"},
        ],
    }


def test_project_application_helpers_reject_malformed_boundaries() -> None:
    invalid_member_sets = ([], ("not-a-member",))
    for members in invalid_member_sets:
        with pytest.raises(EosProjectApplicationError):
            project_applications._normalized_initial_members(
                owner=PROJECT_OWNER,
                manager=PROJECT_MANAGER,
                members=members,
            )

    with pytest.raises(EosProjectApplicationError, match="generated Project code"):
        project_applications._format_code(
            tenant_code="BAD!",
            code_kind="REQUEST",
            purpose_type="D",
            code_year=26,
            serial=1,
        )
    with pytest.raises(EosProjectApplicationError, match="positive integer"):
        project_applications._positive_int("version", True)

    assert project_applications._wire({"effective_on": date(2026, 12, 5)}) == {
        "effective_on": "2026-12-05"
    }
    assert project_applications._not_found().status_code == 404


def test_project_application_service_fails_closed_on_missing_and_bad_parties() -> None:
    repository = MagicMock()
    repository.get_by_request_code.return_value = None
    authorization = MagicMock()
    authorization.effective_authorization.return_value = {
        "active": True,
        "tenant_id": TENANT,
        "subject_id": APPLICANT,
        "scopes": [
            "project:application:submit",
            "project:application:read",
        ],
    }
    service = project_applications.EosProjectApplicationService(
        repository,
        authorization,
        MagicMock(),
    )

    with pytest.raises(EosProjectApplicationError, match="not found"):
        service.submit(
            tenant_id=TENANT,
            project_request_code="VO00R260001",
            expected_version=1,
            requester_subject_id=APPLICANT,
        )
    with pytest.raises(EosProjectApplicationError, match="not found"):
        service.get_application(
            tenant_id=TENANT,
            project_request_code="VO00R260001",
            requester_subject_id=APPLICANT,
        )

    with pytest.raises(EosProjectApplicationError, match="parties are malformed"):
        service._require_active_project_parties(TENANT, {"initial_members": "bad"})
    with pytest.raises(EosProjectApplicationError, match="parties are malformed"):
        service._require_active_project_parties(TENANT, {"initial_members": [None]})

    authorization.effective_authorization.return_value = {
        "active": False,
        "tenant_id": TENANT,
        "subject_id": PROJECT_OWNER,
    }
    with pytest.raises(EosProjectApplicationError, match="inactive"):
        service._require_active_project_parties(
            TENANT,
            {"initial_members": [{"subject_id": PROJECT_OWNER}]},
        )


def test_project_application_repository_maps_persistence_failures() -> None:
    unavailable_factory = MagicMock()
    unavailable_factory.side_effect = SQLAlchemyError("offline")
    unavailable_factory.begin.side_effect = SQLAlchemyError("offline")
    repository = SqlAlchemyEosProjectApplicationRepository(unavailable_factory)
    draft = ProjectApplicationDraft(
        tenant_id=TENANT,
        application_id=APPLICATION_ID,
        purpose_type="D",
        applicant_subject_id=APPLICANT,
        name="Persistence Failure Boundary",
        project_owner_subject_id=PROJECT_OWNER,
        project_manager_subject_id=PROJECT_MANAGER,
        initial_members=(ProjectApplicationMember(PROJECT_MEMBER),),
        nvt_project_id=NVT_ID,
        company_id=COMPANY_ID,
        currency="KRW",
    )
    unavailable_calls = (
        lambda: repository.create_draft(draft, issued_at=NOW),
        lambda: repository.revise_draft(
            draft,
            expected_version=1,
            actor_subject_id=APPLICANT,
        ),
        lambda: repository.submit(
            tenant_id=TENANT,
            project_request_code="VO00R260001",
            expected_version=1,
            actor_subject_id=APPLICANT,
        ),
        lambda: repository.get_by_request_code(
            tenant_id=TENANT,
            project_request_code="VO00R260001",
        ),
        lambda: repository.list_active_company_references(tenant_id=TENANT),
        lambda: repository.allocate_registration_code(
            tenant_id=TENANT,
            purpose_type="D",
            issued_at=NOW,
        ),
    )
    for call in unavailable_calls:
        with pytest.raises(EosProjectApplicationError) as error:
            call()
        assert error.value.status_code == 503
        assert error.value.retryable is True

    integrity_factory = MagicMock()
    integrity_factory.begin.side_effect = IntegrityError(
        "conflict", {}, RuntimeError("duplicate")
    )
    conflicting = SqlAlchemyEosProjectApplicationRepository(integrity_factory)
    with pytest.raises(EosProjectApplicationError) as created:
        conflicting.create_draft(draft, issued_at=NOW)
    assert created.value.status_code == 409
    with pytest.raises(EosProjectApplicationError) as revised:
        conflicting.revise_draft(
            draft,
            expected_version=1,
            actor_subject_id=APPLICANT,
        )
    assert revised.value.status_code == 409


def test_project_approval_helpers_reject_non_publishable_and_invalid_authority() -> (
    None
):
    with pytest.raises(
        EosProjectApplicationApprovalError, match="no publishable stage"
    ):
        project_application_approvals.project_application_approval_work_item(
            {
                "application": {},
                "approval": {"state": "APPROVED", "active_stage_order": None},
            }
        )

    with pytest.raises(EosProjectApplicationApprovalError, match="Active OA"):
        project_application_approvals._require_approver_authorization(
            {"active": False},
            tenant_id=TENANT,
            decided_by=TEAM_LEAD,
            target_approver=TEAM_LEAD,
        )
    with pytest.raises(EosProjectApplicationApprovalError, match="identity"):
        project_application_approvals._require_approver_authorization(
            {
                "active": True,
                "tenant_id": "OTHER",
                "subject_id": TEAM_LEAD,
            },
            tenant_id=TENANT,
            decided_by=TEAM_LEAD,
            target_approver=TEAM_LEAD,
        )


@pytest.mark.parametrize(
    ("mode", "status_code"),
    (
        ("denied", 403),
        ("unavailable", 503),
        ("malformed", 503),
        ("inactive", 403),
        ("cross_tenant", 403),
        ("invalid_collections", 503),
    ),
)
def test_project_reference_authority_is_fresh_and_fail_closed(
    runtime, monkeypatch, mode, status_code
) -> None:
    _sessions, application, auth, _wc, service = runtime
    original = auth.effective_authorization

    def reference_authorization(*, tenant_id, subject_id):
        if subject_id != REFERENCE_RECIPIENT:
            return original(tenant_id=tenant_id, subject_id=subject_id)
        if mode == "denied":
            raise AuthorizationSubjectDenied("inactive")
        if mode == "unavailable":
            raise RuntimeError("OA offline")
        if mode == "malformed":
            return []
        value = original(tenant_id=tenant_id, subject_id=subject_id)
        if mode == "inactive":
            return {**value, "active": False}
        if mode == "cross_tenant":
            return {**value, "tenant_id": "OTHER"}
        return {**value, "roles": "EMPLOYEE"}

    monkeypatch.setattr(auth, "effective_authorization", reference_authorization)
    with pytest.raises(EosProjectApplicationApprovalError) as error:
        _request(service, application)
    assert error.value.status_code == status_code


@pytest.mark.parametrize(
    "references",
    (
        [TEAM_LEAD],
        [f"employee-reference-{index}" for index in range(6)],
    ),
)
def test_project_reference_line_rejects_blocking_or_malformed_recipients(
    runtime, references
) -> None:
    _sessions, _application, _auth, _wc, service = runtime
    with pytest.raises(EosProjectApplicationApprovalError, match="reference"):
        service._approval_line_entries(
            tenant_id=TENANT,
            requester_subject_id=APPLICANT,
            revision={"payload": {"reference_subject_ids": references}},
            stages=[
                {
                    "stage_order": 1,
                    "line_order": 1,
                    "position_type": "TEAM_LEAD",
                }
            ],
            stage_binding_records=[
                {
                    "line_type": "APPROVAL",
                    "routing_mode": "ORGANIZATION_LADDER",
                    "target_approver_ref": TEAM_LEAD,
                    "resolution_hash": "sha256:" + "c" * 64,
                }
            ],
        )


@pytest.mark.parametrize("value", (1, "not-a-date"))
def test_project_approval_payload_date_fails_closed(value) -> None:
    with pytest.raises(EosProjectApplicationApprovalError, match="start_date"):
        project_application_approvals._payload_date("start_date", value)


@pytest.mark.parametrize(
    ("mutator", "detail"),
    (
        (lambda value: value.update(project_owner_subject_id="different"), "malformed"),
        (
            lambda value: value.update(project_manager_subject_id="different"),
            "malformed",
        ),
        (lambda value: value.update(initial_members={}), "malformed"),
        (lambda value: value["initial_members"].append("bad"), "malformed"),
        (
            lambda value: value["initial_members"][2].update(member_role="ADMIN"),
            "malformed",
        ),
        (
            lambda value: value["initial_members"].append(
                {"subject_id": PROJECT_MEMBER, "member_role": "MEMBER"}
            ),
            "malformed",
        ),
        (lambda value: value["initial_members"].pop(0), "owner role"),
        (lambda value: value["initial_members"].pop(1), "manager role"),
        (lambda value: value["initial_members"].reverse(), "not canonical"),
    ),
)
def test_project_party_projection_fails_closed_on_corrupt_revision(
    mutator, detail
) -> None:
    payload = _party_payload()
    mutator(payload)
    application = {
        "project_owner_subject_id": PROJECT_OWNER,
        "project_manager_subject_id": PROJECT_MANAGER,
    }

    with pytest.raises(EosProjectApplicationApprovalError, match=detail):
        _project_parties(application, payload)


def test_legacy_project_party_projection_preserves_owner_manager_compatibility() -> (
    None
):
    distinct = _project_parties(
        {
            "project_owner_subject_id": PROJECT_OWNER,
            "project_manager_subject_id": PROJECT_MANAGER,
        },
        {"schema_version": "eos_project_application_draft.v1"},
    )
    shared = _project_parties(
        {
            "project_owner_subject_id": PROJECT_OWNER,
            "project_manager_subject_id": PROJECT_OWNER,
        },
        {"schema_version": "eos_project_application_draft.v1"},
    )
    assert distinct == (
        (PROJECT_OWNER, "OWNER"),
        (PROJECT_MANAGER, "MANAGER"),
    )
    assert shared == ((PROJECT_OWNER, "OWNER"),)


@pytest.mark.parametrize(
    "application",
    (
        {
            "state": "SUBMITTED",
            "approved_project_id": APPLICATION_ID,
            "approved_project_code": "VO00D260001",
        },
        {
            "state": "APPROVED",
            "approved_project_id": None,
            "approved_project_code": None,
        },
    ),
)
def test_project_handoff_readiness_rejects_inconsistent_application_binding(
    application,
) -> None:
    with pytest.raises(EosProjectApplicationError, match="Project binding"):
        _project_handoff_readiness(
            MagicMock(),
            application,
            application_payload={
                "schema_version": "eos_project_application_draft.v2"
            },
        )


@pytest.mark.parametrize("project", (None, {"project_code": "VO00D269999"}))
def test_project_handoff_readiness_rejects_missing_or_mismatched_project(
    project,
) -> None:
    session = MagicMock()
    session.execute.return_value.mappings.return_value.one_or_none.return_value = (
        project
    )
    with pytest.raises(EosProjectApplicationError, match="Project SoR"):
        _project_handoff_readiness(
            session,
            {
                "state": "APPROVED",
                "tenant_id": TENANT,
                "approved_project_id": APPLICATION_ID,
                "approved_project_code": "VO00D260001",
            },
            application_payload={
                "schema_version": "eos_project_application_draft.v2"
            },
        )


@pytest.mark.parametrize("mode", ("denied", "unavailable", "malformed", "cross_tenant"))
def test_project_party_final_authorization_is_typed_and_fail_closed(
    runtime, monkeypatch, mode
) -> None:
    _sessions, _application, auth, _wc, service = runtime

    def failed_authorization(*, tenant_id, subject_id):
        if mode == "denied":
            raise AuthorizationSubjectDenied("inactive")
        if mode == "unavailable":
            raise RuntimeError("OA offline")
        if mode == "malformed":
            return []
        return {
            **AuthorizationSource().effective_authorization(
                tenant_id=tenant_id, subject_id=subject_id
            ),
            "tenant_id": "OTHER",
        }

    monkeypatch.setattr(auth, "effective_authorization", failed_authorization)
    expected = "unavailable" if mode == "unavailable" else "denied"
    with pytest.raises(EosProjectApplicationApprovalError, match=expected):
        service._require_active_project_parties(
            tenant_id=TENANT,
            parties=((PROJECT_OWNER, "OWNER"),),
        )


def test_two_stage_committee_finalizes_one_project_and_exact_replay(runtime) -> None:
    sessions, application, _auth, _wc, service = runtime
    with pytest.raises(
        EosProjectApplicationApprovalError,
        match="approval was not found",
    ):
        service.get_review_display(
            tenant_id=TENANT,
            project_request_code=application["project_request_code"],
        )
    requested = _request(service, application)
    assert requested["approval_state"] == "PENDING"
    assert requested["active_stage_order"] == 1
    assert requested["approval_line_revision"]["counts"] == {
        "approval": 2,
        "consent": 0,
        "reference": 1,
    }
    reference_item = requested["reference_publication"]["references"][0]
    assert reference_item["created"] is True
    assert reference_item["work_item"]["routing_mode"] == "REFERENCE"
    assert reference_item["work_item"]["target_approver_ref"] == REFERENCE_RECIPIENT
    first_item = requested["wc_publication"]["work_item"]
    assert json.loads(first_item["display_safe_summary"]) == {
        "name": "Project Committee Runtime",
        "project_manager_subject_id": PROJECT_MANAGER,
        "project_owner_subject_id": PROJECT_OWNER,
        "project_request_code": application["project_request_code"],
        "purpose": "PROJECT_APPLICATION",
        "purpose_type": "D",
        "requester_subject_id": APPLICANT,
        "stage_count": 2,
        "stage_order": 1,
    }
    assert is_project_application_approval_delivery(
        _delivery(first_item, principal=TEAM_LEAD, decision="APPROVE", suffix="1")
    )
    display = service.get_review_display(
        tenant_id=TENANT,
        project_request_code=application["project_request_code"],
    )
    schema = json.loads(
        Path(
            "contracts/schemas/service/nex_eos/"
            "project_application_review_display.v1.schema.json"
        ).read_text(encoding="utf-8")
    )
    Draft202012Validator(schema).validate(display)
    assert display == {
        "schema_version": "eos_project_application_review_display.v1",
        "tenant_id": TENANT,
        "project_request_code": application["project_request_code"],
        "application_revision": 1,
        "application_request_hash": application["request_hash"],
        "application_state": "SUBMITTED",
        "approval_state": "PENDING",
        "active_stage_order": 1,
        "stage_count": 2,
        "name": "Project Committee Runtime",
        "overview": "Project committee review overview",
        "purpose_type": "D",
        "requester_subject_id": APPLICANT,
        "project_owner_subject_id": PROJECT_OWNER,
        "project_manager_subject_id": PROJECT_MANAGER,
        "company_id": COMPANY_ID,
        "nvt_project_id": NVT_ID,
        "start_date": None,
        "end_date": None,
        "currency": "KRW",
        "initial_members": [
            {"member_role": "OWNER", "subject_id": PROJECT_OWNER},
            {"member_role": "MANAGER", "subject_id": PROJECT_MANAGER},
            {"member_role": "MEMBER", "subject_id": PROJECT_MEMBER},
        ],
        "reference_subject_ids": [REFERENCE_RECIPIENT],
        "attachment_batch_id": None,
        "attachment_manifest_hash": None,
        "attachments": [],
    }

    first = service.ingest_wc_delivery(
        _delivery(first_item, principal=TEAM_LEAD, decision="APPROVE", suffix="1")
    )
    assert first["approval_state"] == "PENDING"
    assert first["active_stage_order"] == 2
    second_item = first["wc_publication"]["work_item"]
    assert second_item["target_role_ref"] == "CEO"

    final_delivery = _delivery(
        second_item, principal=CEO, decision="APPROVE", suffix="2"
    )
    final = service.ingest_wc_delivery(final_delivery)
    replay = service.ingest_wc_delivery(final_delivery)
    assert final["application_state"] == "APPROVED"
    assert final["approval_state"] == "APPROVED"
    assert final["approved_project_code"] == "VO00D260001"
    assert final["outbox_id"] == final_delivery["outbox_id"]
    assert final["event_id"] == final_delivery["event"]["event_id"]
    assert final["wc_outbox_id"] == final["outbox_id"]
    assert final["wc_event_id"] == final["event_id"]
    assert replay == {**final, "created": False}

    with sessions() as session:
        project = session.execute(select(EOS_PROJECT_TABLE)).mappings().one()
        memberships = list(
            session.execute(
                select(EOS_PROJECT_MEMBER_TABLE).order_by(
                    EOS_PROJECT_MEMBER_TABLE.c.subject_id
                )
            ).mappings()
        )
        assert project["project_code"] == "VO00D260001"
        assert project["project_request_code"] == application["project_request_code"]
        assert project["origin"] == "APPROVED_APPLICATION"
        assert project["agent_sync_state"] == "PENDING"
        assert project["project_owner_subject_id"] == PROJECT_OWNER
        assert project["project_manager_subject_id"] == PROJECT_MANAGER
        company_binding = (
            session.execute(select(EOS_PROJECT_COMPANY_BINDING_TABLE)).mappings().one()
        )
        assert company_binding["project_id"] == project["project_id"]
        assert company_binding["company_id"] == COMPANY_ID
        assert (
            company_binding["approved_proof_hash"] == project["approval_evidence_hash"]
        )
        lifecycle = (
            session.execute(
                select(EOS_OUTBOX_TABLE).where(
                    EOS_OUTBOX_TABLE.c.event_type == "PROJECT_LIFECYCLE_CHANGED"
                )
            )
            .mappings()
            .one()
        )
        assert lifecycle["delivery_state"] == "PENDING"
        assert lifecycle["event_payload"]["profile_policy_ref"] == (
            PROJECT_AGENT_POLICY_REF
        )
        assert [(row["subject_id"], row["member_role"]) for row in memberships] == [
            (PROJECT_OWNER, "OWNER"),
            (PROJECT_MANAGER, "MANAGER"),
            (PROJECT_MEMBER, "MEMBER"),
        ]
        assert APPLICANT not in {row["subject_id"] for row in memberships}
        assert (
            session.scalar(
                select(func.count()).select_from(EOS_PROJECT_APP_DECISION_TABLE)
            )
            == 2
        )

    applications = SqlAlchemyEosProjectApplicationRepository(sessions)
    pending = applications.get_by_request_code(
        tenant_id=TENANT,
        project_request_code=application["project_request_code"],
    )
    assert pending is not None
    assert pending["handoff_readiness"] == {
        "schema_version": "eos_project_handoff_readiness.v1",
        "project_code": "VO00D260001",
        "project_status": "ACTIVE",
        "project_version": 1,
        "authorization_sync_state": "PENDING",
        "agent_sync_state": "PENDING",
        "budget_readiness": "LEGACY_NOT_DECLARED",
        "budget_block_reason": None,
        "spending_authority": "BLOCKED",
        "downstream_ready": False,
    }

    with sessions.begin() as session:
        session.execute(
            update(EOS_PROJECT_TABLE).values(
                authorization_sync_state="IN_SYNC",
                agent_sync_state="IN_SYNC",
            )
        )
    ready = applications.get_by_request_code(
        tenant_id=TENANT,
        project_request_code=application["project_request_code"],
    )
    assert ready is not None
    assert ready["handoff_readiness"]["downstream_ready"] is True


def test_project_application_review_display_projects_private_attachment_refs() -> None:
    display = project_application_approvals._project_application_review_display(
        {
            "application": {
                "tenant_id": TENANT,
                "project_request_code": "VO00R260001",
                "current_revision": 2,
                "state": "SUBMITTED",
                "purpose_type": "D",
                "project_owner_subject_id": PROJECT_OWNER,
                "project_manager_subject_id": PROJECT_MANAGER,
            },
            "approval": {
                "state": "PENDING",
                "active_stage_order": 1,
                "stage_count": 2,
                "requester_subject_id": APPLICANT,
            },
            "revision": {
                "request_hash": "sha256:" + "1" * 64,
                "payload": {
                    "name": "Project evidence",
                    "overview": "Review the attached Project scope.",
                    "company_id": COMPANY_ID,
                    "nvt_project_id": NVT_ID,
                    "start_date": "2026-12-01",
                    "end_date": "2027-11-30",
                    "currency": "KRW",
                    "initial_members": [
                        {"subject_id": PROJECT_OWNER, "member_role": "OWNER"}
                    ],
                    "attachment_manifest": {
                        "attachment_batch_id": ("b4000000-0000-4000-8000-000000000071"),
                        "attachment_manifest_hash": "sha256:" + "2" * 64,
                        "items": [
                            {
                                "attachment_id": (
                                    "b4000000-0000-4000-8000-000000000072"
                                ),
                                "object_ref": "opaque-project-attachment-0001",
                                "display_name": "scope.pdf",
                                "media_type": "application/pdf",
                                "size_bytes": 7,
                                "content_sha256": "3" * 64,
                            }
                        ],
                    },
                },
            },
        }
    )

    assert display["attachment_batch_id"] == ("b4000000-0000-4000-8000-000000000071")
    assert display["attachments"] == [
        {
            "attachment_id": "b4000000-0000-4000-8000-000000000072",
            "object_ref": "opaque-project-attachment-0001",
            "display_name": "scope.pdf",
            "media_type": "application/pdf",
            "size_bytes": 7,
            "content_sha256": "3" * 64,
        }
    ]


def test_committee_rejection_retains_application_without_project(runtime) -> None:
    sessions, application, auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    rejected = service.ingest_wc_delivery(
        _delivery(item, principal=TEAM_LEAD, decision="REJECT", suffix="3")
    )
    assert rejected["application_state"] == "REJECTED"
    assert rejected["approval_state"] == "REJECTED"
    assert rejected["approved_project_code"] is None
    receipt = service.resolve_requester_rejection_receipts(
        tenant_id=TENANT,
        requester_subject_id=APPLICANT,
        project_request_codes=[application["project_request_code"]],
    )
    assert receipt == {
        "schema_version": "eos_project_application_rejection_receipt_list.v1",
        "items": [
            {
                "project_request_code": application["project_request_code"],
                "rejected_at": (NOW + timedelta(minutes=3)).isoformat(),
                "rejection_reason": "committee decision",
                "stage_order": 1,
            }
        ],
    }
    auth.effective_authorization = lambda **kwargs: {
        "active": True,
        "tenant_id": kwargs["tenant_id"],
        "subject_id": kwargs["subject_id"],
        "scopes": ["project:application:read"],
        "roles": ["TEAM_LEAD"],
        "revision_hash": "sha256:" + "a" * 64,
    }
    with pytest.raises(EosProjectApplicationApprovalError, match="outside requester"):
        service.resolve_requester_rejection_receipts(
            tenant_id=TENANT,
            requester_subject_id=TEAM_LEAD,
            project_request_codes=[application["project_request_code"]],
        )
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(EOS_PROJECT_TABLE)) == 0
        assert (
            session.scalar(select(func.count()).select_from(EOS_PROJECT_MEMBER_TABLE))
            == 0
        )


def test_rejected_application_appends_revision_scoped_approval_case(runtime) -> None:
    sessions, application, _auth, _wc, service = runtime
    applications = SqlAlchemyEosProjectApplicationRepository(sessions)

    first_request = _request(service, application)
    first_item = first_request["wc_publication"]["work_item"]
    first_rejection = _delivery(
        first_item,
        principal=TEAM_LEAD,
        decision="REJECT",
        suffix="31",
    )
    rejected = service.ingest_wc_delivery(first_rejection)
    assert rejected["approval_case_id"] == APPLICATION_ID
    assert rejected["application_revision"] == 1

    rejected_application = applications.get_by_request_code(
        tenant_id=TENANT,
        project_request_code=application["project_request_code"],
    )
    assert rejected_application is not None
    rejected_payload = rejected_application["payload"]

    def revision(overview: str) -> ProjectApplicationDraft:
        return ProjectApplicationDraft(
            tenant_id=TENANT,
            application_id=APPLICATION_ID,
            purpose_type=rejected_application["purpose_type"],
            applicant_subject_id=APPLICANT,
            name=rejected_payload["name"],
            project_owner_subject_id=PROJECT_OWNER,
            project_manager_subject_id=PROJECT_MANAGER,
            initial_members=tuple(
                ProjectApplicationMember(item["subject_id"], item["member_role"])
                for item in rejected_payload["initial_members"]
                if item["member_role"] not in {"OWNER", "MANAGER"}
            ),
            reference_subject_ids=tuple(rejected_payload["reference_subject_ids"]),
            nvt_project_id=NVT_ID,
            company_id=COMPANY_ID,
            currency="KRW",
            overview=overview,
        )

    with pytest.raises(EosProjectApplicationError, match="changed revision semantics"):
        applications.revise_draft(
            revision(rejected_payload["overview"]),
            expected_version=rejected_application["version"],
            actor_subject_id=APPLICANT,
        )

    corrected = applications.revise_draft(
        revision("Corrected committee review overview"),
        expected_version=rejected_application["version"],
        actor_subject_id=APPLICANT,
    )
    assert corrected["project_request_code"] == application["project_request_code"]
    assert corrected["state"] == "DRAFT"
    assert corrected["current_revision"] == 2
    assert corrected["decided_at"] is None

    submitted = applications.submit(
        tenant_id=TENANT,
        project_request_code=application["project_request_code"],
        expected_version=corrected["version"],
        actor_subject_id=APPLICANT,
    )
    second_request = _request(service, submitted)
    expected_case_id = (
        project_application_approvals.project_application_approval_case_id(
            APPLICATION_ID, 2
        )
    )
    assert second_request["approval_case_id"] == expected_case_id
    assert second_request["application_revision"] == 2
    second_item = second_request["wc_publication"]["work_item"]
    assert ":revision:2:case:" in second_item["resume_target_ref"]
    assert second_item["approval_request_id"] == expected_case_id
    assert second_item["approval_work_item_id"] != first_item["approval_work_item_id"]

    stage_one = service.ingest_wc_delivery(
        _delivery(
            second_item,
            principal=TEAM_LEAD,
            decision="APPROVE",
            suffix="32",
        )
    )
    final = service.ingest_wc_delivery(
        _delivery(
            stage_one["wc_publication"]["work_item"],
            principal=CEO,
            decision="APPROVE",
            suffix="33",
        )
    )
    assert final["application_state"] == "APPROVED"
    assert final["approval_state"] == "APPROVED"
    assert final["application_revision"] == 2
    assert final["approved_project_code"] is not None

    replay = service.ingest_wc_delivery(first_rejection)
    assert replay["approval_state"] == "REJECTED"
    assert replay["application_revision"] == 1
    with sessions() as session:
        cases = list(
            session.execute(
                select(EOS_PROJECT_APP_APPROVAL_TABLE)
                .where(
                    EOS_PROJECT_APP_APPROVAL_TABLE.c.tenant_id == TENANT,
                    EOS_PROJECT_APP_APPROVAL_TABLE.c.application_id == APPLICATION_ID,
                )
                .order_by(EOS_PROJECT_APP_APPROVAL_TABLE.c.application_revision)
            ).mappings()
        )
        assert [(row["application_revision"], row["state"]) for row in cases] == [
            (1, "REJECTED"),
            (2, "APPROVED"),
        ]
        assert session.scalar(select(func.count()).select_from(EOS_PROJECT_TABLE)) == 1


def test_committee_rejection_requires_non_empty_comment(runtime) -> None:
    _sessions, application, _auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    delivery = _delivery(item, principal=TEAM_LEAD, decision="REJECT", suffix="4")
    delivery["decision"]["decision_comment"] = None
    with pytest.raises(EosProjectApplicationApprovalError, match="requires"):
        service.ingest_wc_delivery(delivery)


@pytest.mark.parametrize(
    ("mode", "message"),
    (
        ("empty", "1..100"),
        ("duplicate", "duplicate"),
        ("not_found", "not found"),
        ("nonterminal", "terminal rejection"),
        ("missing_decision", "receipt is unavailable"),
        ("missing_reason", "reason is unavailable"),
        ("timestamp_drift", "timestamp is inconsistent"),
    ),
)
def test_requester_rejection_receipt_fails_closed_on_invalid_state(
    runtime, mode, message
) -> None:
    sessions, application, _auth, _wc, service = runtime
    code = application["project_request_code"]
    if mode == "empty":
        codes = []
    elif mode == "duplicate":
        codes = [code, code]
    elif mode == "not_found":
        codes = ["VO00R269999"]
    else:
        codes = [code]
        requested = _request(service, application)
        if mode == "missing_decision":
            with sessions.begin() as session:
                session.execute(
                    update(EOS_PROJECT_APPLICATION_TABLE)
                    .where(
                        EOS_PROJECT_APPLICATION_TABLE.c.tenant_id == TENANT,
                        EOS_PROJECT_APPLICATION_TABLE.c.application_id
                        == APPLICATION_ID,
                    )
                    .values(state="REJECTED", decided_at=NOW)
                )
        elif mode != "nonterminal":
            work_item = requested["wc_publication"]["work_item"]
            service.ingest_wc_delivery(
                _delivery(
                    work_item,
                    principal=TEAM_LEAD,
                    decision="REJECT",
                    suffix="8",
                )
            )
            with sessions.begin() as session:
                if mode == "missing_reason":
                    session.execute(
                        update(EOS_PROJECT_APP_DECISION_TABLE).values(
                            decision_comment=None
                        )
                    )
                elif mode == "timestamp_drift":
                    session.execute(
                        update(EOS_PROJECT_APPLICATION_TABLE).values(
                            decided_at=NOW + timedelta(hours=1)
                        )
                    )
    with pytest.raises(EosProjectApplicationApprovalError, match=message):
        service.resolve_requester_rejection_receipts(
            tenant_id=TENANT,
            requester_subject_id=APPLICANT,
            project_request_codes=codes,
        )


def test_requester_rejection_receipt_maps_persistence_failure(runtime) -> None:
    _sessions, application, _auth, _wc, service = runtime
    service._session_factory = MagicMock(side_effect=SQLAlchemyError("offline"))
    with pytest.raises(EosProjectApplicationApprovalError) as failed:
        service.resolve_requester_rejection_receipts(
            tenant_id=TENANT,
            requester_subject_id=APPLICANT,
            project_request_codes=[application["project_request_code"]],
        )
    assert failed.value.retryable is True


def test_final_approval_rechecks_all_project_parties_before_mutation(runtime) -> None:
    sessions, application, auth, _wc, service = runtime
    first_item = _request(service, application)["wc_publication"]["work_item"]
    first = service.ingest_wc_delivery(
        _delivery(first_item, principal=TEAM_LEAD, decision="APPROVE", suffix="31")
    )
    second_item = first["wc_publication"]["work_item"]
    auth.inactive_subjects.add(PROJECT_MANAGER)

    with pytest.raises(EosProjectApplicationApprovalError, match="Project party"):
        service.ingest_wc_delivery(
            _delivery(second_item, principal=CEO, decision="APPROVE", suffix="32")
        )

    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(EOS_PROJECT_TABLE)) == 0
        assert (
            session.scalar(select(func.count()).select_from(EOS_PROJECT_MEMBER_TABLE))
            == 0
        )
        assert (
            session.scalar(
                select(func.count()).select_from(EOS_PROJECT_APP_DECISION_TABLE)
            )
            == 1
        )

    auth.inactive_subjects.clear()
    assert (
        service.ingest_wc_delivery(
            _delivery(second_item, principal=CEO, decision="APPROVE", suffix="32")
        )["approval_state"]
        == "APPROVED"
    )


def test_request_and_delivery_fail_closed_on_drift_and_sod(runtime) -> None:
    _sessions, application, auth, _wc, service = runtime
    requested = _request(service, application)
    replay = _request(service, application)
    assert replay["created"] is False
    with pytest.raises(EosProjectApplicationApprovalError, match="version"):
        service.request_approval(
            tenant_id=TENANT,
            project_request_code=application["project_request_code"],
            approval_policy_id=POLICY_ID,
            expected_version=application["version"] + 1,
            requester_subject_id=APPLICANT,
        )

    item = requested["wc_publication"]["work_item"]
    auth.roles[APPLICANT] = ["TEAM_LEAD"]
    with pytest.raises(
        EosProjectApplicationApprovalError, match="resolved Project approver"
    ):
        service.ingest_wc_delivery(
            _delivery(item, principal=APPLICANT, decision="APPROVE", suffix="4")
        )
    with pytest.raises(
        EosProjectApplicationApprovalError, match="resolved Project approver"
    ):
        service.ingest_wc_delivery(
            _delivery(item, principal=CEO, decision="APPROVE", suffix="5")
        )


@pytest.mark.parametrize(
    ("resolver", "expected_status", "message"),
    (
        (
            ApproverResolver(
                error=EosApproverResolutionError(
                    "EOS_PROJECT_COMMITTEE_RESOLUTION_UNAVAILABLE",
                    "organization unavailable",
                    status_code=503,
                )
            ),
            503,
            "organization unavailable",
        ),
        (
            ApproverResolver(
                error=EosApproverResolutionError(
                    "EOS_PROJECT_COMMITTEE_APPROVER_NOT_FOUND",
                    "approver missing",
                    status_code=409,
                )
            ),
            409,
            "approver missing",
        ),
        (
            ApproverResolver(mutation={"tenant_id": "other-tenant"}),
            409,
            "resolution lineage differs",
        ),
        (
            ApproverResolver(mutation={"resolution_hash": "sha256:" + "f" * 64}),
            409,
            "resolution integrity differs",
        ),
        (
            ApproverResolver(mutation={"schema_version": "unexpected.v1"}),
            409,
            "resolution is malformed",
        ),
        (
            ApproverResolver(
                mutation={"principal_ref": {"type": "oa.service", "id": TEAM_LEAD}}
            ),
            409,
            "resolution references differ",
        ),
    ),
)
def test_project_committee_resolution_admission_fails_closed(
    runtime,
    resolver,
    expected_status: int,
    message: str,
) -> None:
    sessions, application, auth, wc, _service = runtime
    service = EosProjectApplicationApprovalService(
        session_factory=sessions,
        authorization_source=auth,
        wc_client=wc,
        approver_resolver=resolver,
        project_agent_profile_policy_ref=PROJECT_AGENT_POLICY_REF,
        clock=lambda: NOW,
    )

    with pytest.raises(EosProjectApplicationApprovalError, match=message) as error:
        _request(service, application)

    assert error.value.status_code == expected_status
    with sessions() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(EOS_PROJECT_APP_APPROVAL_TABLE)
            )
            == 0
        )


def test_pending_project_committee_case_requires_immutable_stage_binding(
    runtime,
) -> None:
    sessions, application, _auth, _wc, service = runtime
    requested = _request(service, application)
    with sessions.begin() as session:
        session.execute(
            delete(
                project_application_approvals.EOS_PROJECT_APP_STAGE_BINDING_TABLE
            ).where(
                project_application_approvals.EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.approval_case_id
                == requested["approval_case_id"],
                project_application_approvals.EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.stage_order
                == 1,
            )
        )

    with pytest.raises(
        EosProjectApplicationApprovalError,
        match="active stage binding is unavailable",
    ):
        service.get_review_display(
            tenant_id=TENANT,
            project_request_code=application["project_request_code"],
        )


def test_project_committee_stage_advance_requires_prebound_next_approver(
    runtime,
) -> None:
    sessions, application, _auth, _wc, service = runtime
    requested = _request(service, application)
    item = requested["wc_publication"]["work_item"]
    with sessions.begin() as session:
        session.execute(
            delete(
                project_application_approvals.EOS_PROJECT_APP_STAGE_BINDING_TABLE
            ).where(
                project_application_approvals.EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.approval_case_id
                == requested["approval_case_id"],
                project_application_approvals.EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.stage_order
                == 2,
            )
        )

    with pytest.raises(
        EosProjectApplicationApprovalError,
        match="next stage binding is unavailable",
    ):
        service.ingest_wc_delivery(
            _delivery(item, principal=TEAM_LEAD, decision="APPROVE", suffix="43")
        )


@pytest.mark.parametrize(
    "target",
    (
        f"{PROJECT_APPLICATION_APPROVAL_RESUME_PREFIX}{APPLICATION_ID}",
        (
            f"{PROJECT_APPLICATION_APPROVAL_RESUME_PREFIX}{APPLICATION_ID}"
            ":revision:2:stage:1"
        ),
        (
            f"{PROJECT_APPLICATION_APPROVAL_RESUME_PREFIX}{APPLICATION_ID}"
            f":revision:2:case:{APPLICATION_ID}:stage:1"
        ),
    ),
)
def test_revision_scoped_resume_target_rejects_malformed_lineage(target: str) -> None:
    with pytest.raises(EosProjectApplicationApprovalError):
        _parse_approval_resume_target(target)


def test_automatic_policy_resolution_fails_closed_when_ambiguous(runtime) -> None:
    sessions, application, _auth, _wc, service = runtime
    SqlAlchemyEosApprovalPolicyRepository(sessions).create_policy(
        ApprovalPolicyInput(
            tenant_id=TENANT,
            approval_policy_id="b4000000-0000-4000-8000-000000000099",
            policy_key="mybee.project-application.committee.alternate",
            name="Ambiguous Project Committee",
            approval_domain="BUSINESS_FORMAL",
            effective_from=NOW - timedelta(days=1),
            transaction_type="PROJECT_APPLICATION",
            stages=(ApprovalPolicyStageInput("TEAM_LEAD"),),
        )
    )

    with pytest.raises(EosProjectApplicationApprovalError, match="Multiple active"):
        _request(service, application)


@pytest.mark.parametrize(
    ("overrides", "detail"),
    (
        ({"tenant_id": "BAD"}, "tenant_id"),
        ({"project_request_code": "not-a-request-code"}, "project_request_code"),
        ({"approval_policy_id": "not-a-uuid"}, "UUID"),
        ({"expected_version": True}, "positive integer"),
        ({"expected_version": "01"}, "positive integer"),
        ({"requester_subject_id": "!"}, "requester_subject_id"),
    ),
)
def test_request_contract_rejects_malformed_boundary_values(
    runtime, overrides, detail
) -> None:
    _sessions, application, _auth, _wc, service = runtime
    values = {
        "tenant_id": TENANT,
        "project_request_code": application["project_request_code"],
        "approval_policy_id": POLICY_ID,
        "expected_version": application["version"],
        "requester_subject_id": APPLICANT,
    }
    values.update(overrides)

    with pytest.raises(EosProjectApplicationApprovalError, match=detail):
        service.request_approval(**values)


def test_project_committee_uses_concrete_principal_not_position_role(runtime) -> None:
    _sessions, application, auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    auth.roles[TEAM_LEAD] = ["business_approver"]

    receipt = service.ingest_wc_delivery(
        _delivery(item, principal=TEAM_LEAD, decision="APPROVE", suffix="6")
    )
    assert receipt["active_stage_order"] == 2


@pytest.mark.parametrize("payload", (None, [], "not-an-object"))
def test_project_committee_rejects_non_mapping_delivery(payload, runtime) -> None:
    _sessions, _application, _auth, _wc, service = runtime

    with pytest.raises(EosProjectApplicationApprovalError, match="schema"):
        service.ingest_wc_delivery(payload)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "mode",
    ("inactive", "tenant", "subject"),
)
def test_project_committee_rechecks_exact_oa_approver_identity(runtime, mode) -> None:
    _sessions, application, auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    if mode == "inactive":
        auth.active = False
    else:
        original = auth.effective_authorization

        def drifted_authorization(**kwargs):
            projection = dict(original(**kwargs))
            projection[mode + "_id"] = "DIFF" if mode == "tenant" else CEO
            return projection

        auth.effective_authorization = drifted_authorization

    with pytest.raises(EosProjectApplicationApprovalError, match="approval authority"):
        service.ingest_wc_delivery(
            _delivery(item, principal=TEAM_LEAD, decision="APPROVE", suffix="7")
        )


@pytest.mark.parametrize(
    ("path", "value", "detail"),
    (
        ("decision.authorization_checked_at", 1, "ISO-8601"),
        ("decision.decided_at", "not-a-time", "ISO-8601"),
        ("decision.decision_comment", 1, "decision_comment"),
    ),
)
def test_project_committee_rejects_malformed_time_and_comment_scalars(
    runtime, path, value, detail
) -> None:
    _sessions, application, _auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    delivery = _delivery(item, principal=TEAM_LEAD, decision="APPROVE", suffix="8")

    with pytest.raises(EosProjectApplicationApprovalError, match=detail):
        service.ingest_wc_delivery(_replace(delivery, path, value))


def test_project_committee_rejects_naive_runtime_clock(runtime) -> None:
    _sessions, application, _auth, _wc, service = runtime
    service._clock = lambda: NOW.replace(tzinfo=None)

    with pytest.raises(EosProjectApplicationApprovalError, match="timezone-aware"):
        _request(service, application)


@pytest.mark.parametrize(
    ("mode", "detail"),
    (
        ("missing_application", "not found"),
        ("different_applicant", "applicant"),
        ("draft_application", "SUBMITTED"),
        ("replay_policy_drift", "immutable semantics"),
        ("missing_policy", "policy was not found"),
        ("wrong_policy_type", "unscoped PROJECT_APPLICATION"),
        ("inactive_policy", "not effective"),
        ("missing_stages", "stages are incomplete"),
        ("invalid_quorum", "requester-excluded"),
    ),
)
def test_request_boundary_rejects_missing_drifted_or_ineligible_state(
    runtime, mode: str, detail: str
) -> None:
    sessions, application, _auth, _wc, service = runtime
    request_code = application["project_request_code"]
    policy_id = POLICY_ID

    if mode == "missing_application":
        request_code = "VO00R269999"
    elif mode == "different_applicant":
        with sessions.begin() as session:
            session.execute(
                update(EOS_PROJECT_APPLICATION_TABLE)
                .where(EOS_PROJECT_APPLICATION_TABLE.c.application_id == APPLICATION_ID)
                .values(applicant_subject_id=TEAM_LEAD)
            )
    elif mode == "draft_application":
        with sessions.begin() as session:
            session.execute(
                update(EOS_PROJECT_APPLICATION_TABLE)
                .where(EOS_PROJECT_APPLICATION_TABLE.c.application_id == APPLICATION_ID)
                .values(state="DRAFT")
            )
    elif mode == "replay_policy_drift":
        _request(service, application)
        policy_id = "b4000000-0000-4000-8000-000000000099"
    elif mode == "missing_policy":
        policy_id = "b4000000-0000-4000-8000-000000000099"
    elif mode == "wrong_policy_type":
        with sessions.begin() as session:
            session.execute(
                update(EOS_APPROVAL_POLICY_TABLE)
                .where(EOS_APPROVAL_POLICY_TABLE.c.approval_policy_id == POLICY_ID)
                .values(transaction_type="VOUCHER")
            )
    elif mode == "inactive_policy":
        with sessions.begin() as session:
            session.execute(
                update(EOS_APPROVAL_POLICY_TABLE)
                .where(EOS_APPROVAL_POLICY_TABLE.c.approval_policy_id == POLICY_ID)
                .values(status="INACTIVE")
            )
    elif mode == "missing_stages":
        with sessions.begin() as session:
            session.execute(
                delete(EOS_APPROVAL_POLICY_STAGE_TABLE).where(
                    EOS_APPROVAL_POLICY_STAGE_TABLE.c.approval_policy_id == POLICY_ID
                )
            )
    elif mode == "invalid_quorum":
        with sessions.begin() as session:
            session.execute(
                update(EOS_APPROVAL_POLICY_STAGE_TABLE)
                .where(
                    EOS_APPROVAL_POLICY_STAGE_TABLE.c.approval_policy_id == POLICY_ID,
                    EOS_APPROVAL_POLICY_STAGE_TABLE.c.stage_order == 1,
                )
                .values(quorum_count=2)
            )

    with pytest.raises(EosProjectApplicationApprovalError, match=detail):
        service.request_approval(
            tenant_id=TENANT,
            project_request_code=request_code,
            approval_policy_id=policy_id,
            expected_version=application["version"],
            requester_subject_id=APPLICANT,
        )


@pytest.mark.parametrize(
    ("mode", "detail"),
    (
        ("unavailable", "unavailable"),
        ("inactive", "denied"),
        ("malformed", "malformed"),
        ("missing_revision", "revision"),
        ("bad_revision", "revision"),
    ),
)
def test_request_fails_closed_on_oa_authorization_anomalies(
    runtime, monkeypatch, mode: str, detail: str
) -> None:
    _sessions, application, auth, _wc, service = runtime
    if mode == "unavailable":
        auth.unavailable = True
    elif mode == "inactive":
        auth.active = False
    elif mode == "malformed":
        monkeypatch.setattr(auth, "effective_authorization", lambda **_kwargs: [])
    elif mode in {"missing_revision", "bad_revision"}:
        original = auth.effective_authorization

        def invalid_revision(**kwargs):
            revision = None if mode == "missing_revision" else "not-a-hash"
            return {**original(**kwargs), "revision_hash": revision}

        monkeypatch.setattr(auth, "effective_authorization", invalid_revision)

    with pytest.raises(EosProjectApplicationApprovalError, match=detail):
        _request(service, application)


@pytest.mark.parametrize(
    ("path", "value", "detail"),
    (
        ("schema_version", "wc_approval_delivery.v0", "schema"),
        ("work_item.resume_target_ref", "eos.other:target", "does not target"),
        ("work_item.tenant_id", "NOPE", "lineage differs"),
        ("decision.decision", "DEFER", "decision is invalid"),
        ("work_item.state", "PENDING", "terminal state differs"),
        ("decision.schema_version", "wc_approval_decision.v0", "schema"),
        ("event.schema_version", "wc_approval_event.v0", "schema"),
        ("decision.authorized_by_oa", False, "lacks OA authorization"),
        ("event.decided_by", CEO, "principal differs"),
        ("human_principal", "agent:project-approver", "Human principal"),
        ("decision.decision_version", 2, "version is unsupported"),
        ("event.occurred_at", NOW.isoformat(), "timestamps differ"),
        ("decision.authorization_revision_hash", "bad", "sha256"),
    ),
)
def test_wc_delivery_contract_rejects_malformed_or_drifted_payloads(
    runtime, path: str, value, detail: str
) -> None:
    _sessions, application, _auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    delivery = _delivery(item, principal=TEAM_LEAD, decision="APPROVE", suffix="8")
    if path == "decision.decision":
        delivery["event"]["decision"] = value
    elif path == "human_principal":
        delivery["decision"]["decided_by"] = value
        delivery["event"]["decided_by"] = value
        path = "decision.decided_by"
    changed = _replace(delivery, path, value)
    with pytest.raises(EosProjectApplicationApprovalError, match=detail):
        service.ingest_wc_delivery(changed)


@pytest.mark.parametrize(
    ("mode", "detail"),
    (
        ("stage", "out of order"),
        ("semantic_hash", "semantic_hash differs"),
        ("version", "version is out of order"),
    ),
)
def test_wc_delivery_boundary_rejects_stale_or_drifted_work_item(
    runtime, mode: str, detail: str
) -> None:
    _sessions, application, _auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    delivery = _delivery(item, principal=TEAM_LEAD, decision="APPROVE", suffix="9")
    if mode == "stage":
        delivery["work_item"]["resume_target_ref"] = delivery["work_item"][
            "resume_target_ref"
        ].replace(":stage:1", ":stage:2")
    elif mode == "semantic_hash":
        delivery["work_item"]["semantic_hash"] = "sha256:" + "f" * 64
    elif mode == "version":
        delivery["work_item"]["version"] += 1

    with pytest.raises(EosProjectApplicationApprovalError, match=detail):
        service.ingest_wc_delivery(delivery)


def test_missing_current_revision_is_rejected_before_approval(runtime) -> None:
    sessions, application, _auth, _wc, service = runtime
    with sessions.begin() as session:
        session.execute(
            delete(EOS_PROJECT_APP_REVISION_TABLE).where(
                EOS_PROJECT_APP_REVISION_TABLE.c.application_id == APPLICATION_ID
            )
        )
    with pytest.raises(EosProjectApplicationApprovalError, match="revision"):
        _request(service, application)


def test_changed_decision_replay_and_terminal_redelivery_fail_closed(runtime) -> None:
    _sessions, application, _auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    rejected = _delivery(item, principal=TEAM_LEAD, decision="REJECT", suffix="10")
    service.ingest_wc_delivery(rejected)

    changed_replay = _replace(
        rejected, "decision.decision_comment", "changed immutable decision"
    )
    with pytest.raises(EosProjectApplicationApprovalError, match="immutable semantics"):
        service.ingest_wc_delivery(changed_replay)

    later = _delivery(item, principal=TEAM_LEAD, decision="REJECT", suffix="11")
    later_work_item_id = "b4000000-0000-4000-8000-000000000011"
    later["work_item"]["approval_work_item_id"] = later_work_item_id
    later["decision"]["approval_work_item_id"] = later_work_item_id
    later["event"]["approval_work_item_id"] = later_work_item_id
    with pytest.raises(EosProjectApplicationApprovalError, match="terminal"):
        service.ingest_wc_delivery(later)


@pytest.mark.parametrize("mode", ("malformed", "lineage"))
def test_wc_publication_response_fails_closed(runtime, monkeypatch, mode: str) -> None:
    _sessions, application, _auth, wc, service = runtime

    def invalid_publication(value):
        if mode == "malformed":
            return {}
        return {"work_item": {**value, "semantic_hash": "sha256:" + "f" * 64}}

    monkeypatch.setattr(wc, "create_or_get", invalid_publication)
    with pytest.raises(EosProjectApplicationApprovalError, match="publication"):
        _request(service, application)


def test_wc_unavailability_is_retryable_without_losing_approval(runtime) -> None:
    sessions, application, _auth, wc, service = runtime
    wc.unavailable = True
    with pytest.raises(EosProjectApplicationApprovalError) as unavailable:
        _request(service, application)
    assert unavailable.value.retryable is True
    with sessions() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(EOS_PROJECT_APP_APPROVAL_TABLE)
            )
            == 1
        )
    wc.unavailable = False
    assert _request(service, application)["created"] is False


def test_approval_authority_and_policy_absence_fail_closed(
    runtime, monkeypatch
) -> None:
    sessions, application, auth, _wc, service = runtime

    def denied_authorization(**_kwargs):
        raise AuthorizationSubjectDenied("inactive")

    monkeypatch.setattr(auth, "effective_authorization", denied_authorization)
    with pytest.raises(EosProjectApplicationApprovalError, match="OA denied"):
        _request(service, application)

    monkeypatch.undo()
    with sessions.begin() as session:
        session.execute(delete(EOS_APPROVAL_POLICY_STAGE_TABLE))
        session.execute(delete(EOS_APPROVAL_POLICY_TABLE))
    with pytest.raises(EosProjectApplicationApprovalError, match="No active"):
        _request(service, application)


def test_approval_review_and_replay_missing_state_fail_closed(runtime) -> None:
    _sessions, application, _auth, _wc, service = runtime
    with pytest.raises(EosProjectApplicationApprovalError, match="not found"):
        service.get_review_display(
            tenant_id=TENANT,
            project_request_code="VO00R269999",
        )
    with pytest.raises(EosProjectApplicationApprovalError, match="not found"):
        service._load_current_state(
            {
                "tenant_id": TENANT,
                "application_id": str(uuid.uuid4()),
            }
        )

    service._session_factory = MagicMock(side_effect=SQLAlchemyError("offline"))
    with pytest.raises(EosProjectApplicationApprovalError, match="review"):
        service.get_review_display(
            tenant_id=TENANT,
            project_request_code=application["project_request_code"],
        )
    with pytest.raises(EosProjectApplicationApprovalError, match="persistence"):
        service._load_replay({"tenant_id": TENANT})


@pytest.mark.parametrize("failure", ("integrity", "database"))
def test_approval_request_maps_transaction_failures(runtime, failure: str) -> None:
    _sessions, application, _auth, _wc, service = runtime
    factory = MagicMock()
    factory.begin.side_effect = (
        IntegrityError("insert", {}, RuntimeError("conflict"))
        if failure == "integrity"
        else SQLAlchemyError("offline")
    )
    service._session_factory = factory

    expected = "concurrently" if failure == "integrity" else "persistence"
    with pytest.raises(EosProjectApplicationApprovalError, match=expected):
        _request(service, application)


@pytest.mark.parametrize("failure", ("integrity", "database"))
def test_approval_delivery_maps_transaction_failures(runtime, failure: str) -> None:
    _sessions, application, _auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    delivery = _delivery(
        item,
        principal=TEAM_LEAD,
        decision="APPROVE",
        suffix="42",
    )

    factory = MagicMock()
    read_context = MagicMock()
    read_session = MagicMock()
    read_context.__enter__.return_value = read_session
    factory.return_value = read_context
    read_session.execute.return_value.mappings.return_value = []
    factory.begin.side_effect = (
        IntegrityError("insert", {}, RuntimeError("conflict"))
        if failure == "integrity"
        else SQLAlchemyError("offline")
    )
    service._session_factory = factory

    expected = "concurrently" if failure == "integrity" else "persistence"
    with pytest.raises(EosProjectApplicationApprovalError, match=expected):
        service.ingest_wc_delivery(delivery)


def test_approval_identity_helpers_reject_ambiguous_or_malformed_values() -> None:
    admitted = {
        "tenant_id": TENANT,
        "wc_work_item_id": str(uuid.uuid4()),
        "wc_decision_id": str(uuid.uuid4()),
        "wc_event_id": str(uuid.uuid4()),
    }
    session = MagicMock()
    session.execute.return_value.mappings.return_value = [{}, {}]
    with pytest.raises(EosProjectApplicationApprovalError, match="conflicting"):
        project_application_approvals._load_decision_by_identity(session, admitted)
    with pytest.raises(EosProjectApplicationApprovalError, match="must be an object"):
        project_application_approvals._mapping("decision", "invalid")

    stale_session = MagicMock()
    stale_session.execute.return_value.rowcount = 0
    approval = {
        "tenant_id": TENANT,
        "application_id": APPLICATION_ID,
        "version": 1,
    }
    application = {
        "tenant_id": TENANT,
        "application_id": APPLICATION_ID,
        "version": 2,
    }
    with pytest.raises(EosProjectApplicationApprovalError, match="committee decision"):
        project_application_approvals._update_approval_terminal(
            stale_session,
            approval,
            state="REJECTED",
            decided_at=NOW,
        )
    with pytest.raises(
        EosProjectApplicationApprovalError, match="application decision"
    ):
        project_application_approvals._update_application_terminal(
            stale_session,
            application,
            state="REJECTED",
            decided_at=NOW,
        )


def test_approval_delivery_rejects_missing_state_and_next_stage(runtime) -> None:
    sessions, application, _auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    with sessions.begin() as session:
        session.execute(
            delete(EOS_PROJECT_APP_APPROVAL_TABLE).where(
                EOS_PROJECT_APP_APPROVAL_TABLE.c.application_id == APPLICATION_ID
            )
        )
    with pytest.raises(EosProjectApplicationApprovalError, match="not found"):
        service.ingest_wc_delivery(
            _delivery(item, principal=TEAM_LEAD, decision="APPROVE", suffix="43")
        )


def test_approval_delivery_uses_immutable_stage_binding_after_policy_change(
    runtime,
) -> None:
    sessions, application, _auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    with sessions.begin() as session:
        session.execute(
            delete(EOS_APPROVAL_POLICY_STAGE_TABLE).where(
                EOS_APPROVAL_POLICY_STAGE_TABLE.c.approval_policy_id == POLICY_ID,
                EOS_APPROVAL_POLICY_STAGE_TABLE.c.stage_order == 2,
            )
        )
    receipt = service.ingest_wc_delivery(
        _delivery(item, principal=TEAM_LEAD, decision="APPROVE", suffix="44")
    )
    assert receipt["active_stage_order"] == 2
    assert receipt["wc_publication"]["work_item"]["target_approver_ref"] == CEO


@pytest.mark.parametrize("changed", (False, True))
def test_approval_delivery_handles_race_discovered_replay(
    runtime, monkeypatch, changed: bool
) -> None:
    _sessions, application, _auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    delivery = _delivery(
        item,
        principal=TEAM_LEAD,
        decision="APPROVE",
        suffix="45",
    )
    admitted = project_application_approvals._admit_delivery(delivery)
    replay = {
        "decision_hash": (
            "sha256:" + "0" * 64 if changed else admitted["decision_hash"]
        )
    }
    answers = iter((None, replay))
    monkeypatch.setattr(
        project_application_approvals,
        "_load_decision_by_identity",
        lambda *_args, **_kwargs: next(answers),
    )

    if changed:
        with pytest.raises(EosProjectApplicationApprovalError, match="immutable"):
            service.ingest_wc_delivery(delivery)
    else:
        receipt = service.ingest_wc_delivery(delivery)
        assert receipt["created"] is False


def test_approval_replay_requires_application_and_approval(
    runtime, monkeypatch
) -> None:
    sessions, application, _auth, _wc, service = runtime
    item = _request(service, application)["wc_publication"]["work_item"]
    delivery = _delivery(
        item,
        principal=TEAM_LEAD,
        decision="APPROVE",
        suffix="46",
    )
    admitted = project_application_approvals._admit_delivery(delivery)
    monkeypatch.setattr(
        project_application_approvals,
        "_load_decision_by_identity",
        lambda *_args, **_kwargs: {"decision_hash": admitted["decision_hash"]},
    )
    with sessions.begin() as session:
        session.execute(
            delete(EOS_PROJECT_APP_APPROVAL_TABLE).where(
                EOS_PROJECT_APP_APPROVAL_TABLE.c.application_id == APPLICATION_ID
            )
        )
    with pytest.raises(EosProjectApplicationApprovalError, match="not found"):
        service._load_replay(admitted)


def test_installed_runtime_retires_direct_project_creation(runtime) -> None:
    sessions, _application, auth, _wc, _service = runtime
    governed = EosGovernedProjectService(
        session_factory=sessions,
        coordinator=SqlAlchemyEosBusinessTransactionCoordinator(sessions),
        authorization_source=auth,
        allow_legacy_project_create=False,
    )
    with pytest.raises(EosGovernedProjectError) as retired:
        governed.create_project(
            {},
            caller=EosServiceCaller("nex-ae-api", "nex-eos", ("service:call",)),
        )
    assert retired.value.error_code == "EOS_PROJECT_DIRECT_CREATE_RETIRED"
    assert retired.value.status_code == 410


def test_signed_api_requests_approval_and_routes_wc_delivery(runtime) -> None:
    _sessions, application, _auth, _wc, service = runtime
    app = create_eos_app(environ={})
    app.state.eos_project_application_approval_service = service
    client = TestClient(app)
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-eos")
    headers = {
        "Authorization": f"Bearer {token.access_token}",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": APPLICANT,
    }
    requested = client.post(
        f"/internal/v2/project-applications/{application['project_request_code']}"
        ":request-approval",
        headers=headers,
        json={"expected_version": application["version"]},
    )
    assert requested.status_code == 200
    item = requested.json()["wc_publication"]["work_item"]
    review = client.get(
        f"/internal/v2/project-applications/{application['project_request_code']}"
        "/approval-review-display",
        headers=headers,
    )
    assert review.status_code == 200
    assert review.json()["overview"] == "Project committee review overview"
    delivered = client.post(
        "/internal/v1/approval-decision-events",
        headers={"Authorization": f"Bearer {token.access_token}"},
        json=_delivery(
            item,
            principal=TEAM_LEAD,
            decision="APPROVE",
            suffix="6",
        ),
    )
    assert delivered.status_code == 200
    assert delivered.json()["active_stage_order"] == 2

    invalid = client.post(
        f"/internal/v2/project-applications/{application['project_request_code']}"
        ":request-approval",
        headers=headers,
        json={"approval_policy_id": POLICY_ID, "expected_version": "bad"},
    )
    assert invalid.status_code == 422

    app.state.eos_project_application_approval_service = None
    unavailable = client.post(
        f"/internal/v2/project-applications/{application['project_request_code']}"
        ":request-approval",
        headers=headers,
        json={
            "approval_policy_id": POLICY_ID,
            "expected_version": application["version"],
        },
    )
    assert unavailable.status_code == 503
    assert (
        client.get(
            f"/internal/v2/project-applications/{application['project_request_code']}"
            "/approval-review-display",
            headers=headers,
        ).status_code
        == 503
    )


def test_signed_api_resolves_requester_rejection_receipt(runtime) -> None:
    _sessions, application, _auth, _wc, service = runtime
    requested = _request(service, application)
    service.ingest_wc_delivery(
        _delivery(
            requested["wc_publication"]["work_item"],
            principal=TEAM_LEAD,
            decision="REJECT",
            suffix="9",
        )
    )
    app = create_eos_app(environ={})
    app.state.eos_project_application_approval_service = service
    client = TestClient(app)
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-eos")
    headers = {
        "Authorization": f"Bearer {token.access_token}",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": APPLICANT,
    }
    path = "/internal/v2/project-application-rejection-receipts:resolve"
    invalid = client.post(path, headers=headers, json={"project_request_codes": "bad"})
    assert invalid.status_code == 422
    resolved = client.post(
        path,
        headers=headers,
        json={"project_request_codes": [application["project_request_code"]]},
    )
    assert resolved.status_code == 200
    assert resolved.json()["items"][0]["rejection_reason"] == "committee decision"


def test_project_approval_migration_and_operation_contract_are_admitted() -> None:
    migration = Path(
        "database/nex-eos/migrations/2532_eos_project_application_approval.sql"
    )
    sql = migration.read_text(encoding="utf-8")
    assert "eos_project_app_approval" in sql
    assert "eos_project_app_decision" in sql
    assert "eos_guard_project_app_decision_immutable" in sql
    parties_migration = Path(
        "database/nex-eos/migrations/2537_eos_project_approved_parties.sql"
    ).read_text(encoding="utf-8")
    assert "project_owner_subject_id" in parties_migration
    assert "ck_eos_project_approved_parties" in parties_migration
    assert "2537_eos_project_approved_parties" in parties_migration
    revision_case_migration = Path(
        "database/nex-eos/migrations/"
        "2563_eos_project_application_revision_scoped_approval.sql"
    ).read_text(encoding="utf-8")
    assert "approval_case_id" in revision_case_migration
    assert "application_revision" in revision_case_migration
    assert "ux_eos_project_app_approval_revision" in revision_case_migration
    assert "fk_eos_project_app_decision_approval" in revision_case_migration
    assert "2563_eos_project_application_revision_scoped_approval" in (
        revision_case_migration
    )
    stage_binding_migration = Path(
        "database/nex-eos/migrations/2564_eos_project_committee_stage_binding.sql"
    ).read_text(encoding="utf-8")
    assert "eos_project_app_stage_binding" in stage_binding_migration
    assert "target_approver_ref" in stage_binding_migration
    assert "resolution_hash" in stage_binding_migration
    assert "eos_guard_project_app_stage_binding_immutable" in (stage_binding_migration)
    assert is_project_application_approval_delivery({}) is False


@pytest.mark.skipif(
    not DATABASE_URL or not POSTGRES_SMOKE,
    reason="Protected W30-S00B EOS PostgreSQL smoke is disabled",
)
def test_actual_postgres_project_committee_finalization_and_zero_residue() -> None:
    schema_name = f"mybee_w30s00b_{uuid.uuid4().hex}"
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
        migrated = run_service_migrations(
            "nex-eos", database_url=scoped_url, profile="test"
        )
        assert "2532_eos_project_application_approval" in migrated.applied
        database = build_eos_database_runtime(
            environ={"NEX_EOS_TEST_DATABASE_URL": scoped_url},
            database_env="NEX_EOS_TEST_DATABASE_URL",
        )
        projects = SqlAlchemyEosProjectRepository(database.session_factory)
        SqlAlchemyEosLegalEntityRepository(
            database.session_factory
        ).create_legal_entity(
            LegalEntityInput(
                TENANT,
                COMPANY_ID,
                "VO00",
                "VO00 Company",
                "KRW",
                "KRW",
                "Asia/Seoul",
                NOW.date(),
            )
        )
        projects.create_nvt_project(
            NvtProjectInput(TENANT, NVT_ID, "NVT-W30-PG", "W30 PG Portfolio")
        )
        SqlAlchemyEosApprovalPolicyRepository(database.session_factory).create_policy(
            ApprovalPolicyInput(
                tenant_id=TENANT,
                approval_policy_id=POLICY_ID,
                policy_key="mybee.project-application.postgres",
                name="MyBee Project Committee PostgreSQL",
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
                name="PostgreSQL Project Committee",
                project_owner_subject_id=PROJECT_OWNER,
                project_manager_subject_id=PROJECT_MANAGER,
                initial_members=(ProjectApplicationMember(PROJECT_MEMBER),),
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
        service = EosProjectApplicationApprovalService(
            session_factory=database.session_factory,
            authorization_source=AuthorizationSource(),
            wc_client=WcClient(),
            approver_resolver=ApproverResolver(),
            project_agent_profile_policy_ref=PROJECT_AGENT_POLICY_REF,
            clock=lambda: NOW,
        )
        item = service.request_approval(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            approval_policy_id=POLICY_ID,
            expected_version=submitted["version"],
            requester_subject_id=APPLICANT,
        )["wc_publication"]["work_item"]
        delivery = _delivery(item, principal=TEAM_LEAD, decision="APPROVE", suffix="7")
        receipt = service.ingest_wc_delivery(delivery)
        replay = service.ingest_wc_delivery(delivery)
        assert receipt["approved_project_code"] == "VO00D260001"
        assert replay["created"] is False
        with database.session_factory() as session:
            assert (
                session.scalar(select(func.count()).select_from(EOS_PROJECT_TABLE)) == 1
            )
            assert (
                session.scalar(
                    select(func.count()).select_from(EOS_PROJECT_APP_DECISION_TABLE)
                )
                == 1
            )
            assert (
                session.scalar(
                    select(func.count()).select_from(EOS_PROJECT_MEMBER_TABLE)
                )
                == 3
            )
            assert (
                session.scalar(
                    select(func.count()).select_from(EOS_PROJECT_COMPANY_BINDING_TABLE)
                )
                == 1
            )
        database.engine.dispose()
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
            cursor.execute("SELECT to_regnamespace(%s)", (schema_name,))
            assert cursor.fetchone() == (None,)


@pytest.mark.skipif(
    not DATABASE_URL or not REVISION_CASE_POSTGRES_SMOKE,
    reason="Protected W80-CA00Q.2A EOS PostgreSQL smoke is disabled",
)
def test_actual_postgres_revision_scoped_project_approval_and_zero_residue() -> None:
    schema_name = f"mybee_w80ca00q2a_{uuid.uuid4().hex}"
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
        migrated = run_service_migrations(
            "nex-eos", database_url=scoped_url, profile="test"
        )
        assert migrated.applied[-1] == load_migrations("nex-eos")[-1].version
        database = build_eos_database_runtime(
            environ={"NEX_EOS_TEST_DATABASE_URL": scoped_url},
            database_env="NEX_EOS_TEST_DATABASE_URL",
        )
        projects = SqlAlchemyEosProjectRepository(database.session_factory)
        SqlAlchemyEosLegalEntityRepository(
            database.session_factory
        ).create_legal_entity(
            LegalEntityInput(
                TENANT,
                COMPANY_ID,
                "VO00",
                "VO00 Company",
                "KRW",
                "KRW",
                "Asia/Seoul",
                NOW.date(),
            )
        )
        projects.create_nvt_project(
            NvtProjectInput(TENANT, NVT_ID, "NVT-Q2A", "Q2A Portfolio")
        )
        SqlAlchemyEosApprovalPolicyRepository(database.session_factory).create_policy(
            ApprovalPolicyInput(
                tenant_id=TENANT,
                approval_policy_id=POLICY_ID,
                policy_key="mybee.project-application.revision-case",
                name="Revision-scoped Project Committee",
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
                name="Revision-scoped PostgreSQL Project",
                project_owner_subject_id=PROJECT_OWNER,
                project_manager_subject_id=PROJECT_MANAGER,
                initial_members=(ProjectApplicationMember(PROJECT_MEMBER),),
                nvt_project_id=NVT_ID,
                company_id=COMPANY_ID,
                overview="Initial committee scope",
            ),
            issued_at=NOW,
        )
        submitted = applications.submit(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            expected_version=created["version"],
            actor_subject_id=APPLICANT,
        )
        service = EosProjectApplicationApprovalService(
            session_factory=database.session_factory,
            authorization_source=AuthorizationSource(),
            wc_client=WcClient(),
            approver_resolver=ApproverResolver(),
            project_agent_profile_policy_ref=PROJECT_AGENT_POLICY_REF,
            clock=lambda: NOW,
        )
        first = service.request_approval(
            tenant_id=TENANT,
            project_request_code=submitted["project_request_code"],
            approval_policy_id=POLICY_ID,
            expected_version=submitted["version"],
            requester_subject_id=APPLICANT,
        )
        first_delivery = _delivery(
            first["wc_publication"]["work_item"],
            principal=TEAM_LEAD,
            decision="REJECT",
            suffix="41",
        )
        service.ingest_wc_delivery(first_delivery)
        rejected = applications.get_by_request_code(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
        )
        assert rejected is not None
        corrected = applications.revise_draft(
            ProjectApplicationDraft(
                tenant_id=TENANT,
                application_id=APPLICATION_ID,
                purpose_type="D",
                applicant_subject_id=APPLICANT,
                name="Revision-scoped PostgreSQL Project",
                project_owner_subject_id=PROJECT_OWNER,
                project_manager_subject_id=PROJECT_MANAGER,
                initial_members=(ProjectApplicationMember(PROJECT_MEMBER),),
                nvt_project_id=NVT_ID,
                company_id=COMPANY_ID,
                overview="Corrected committee scope",
            ),
            expected_version=rejected["version"],
            actor_subject_id=APPLICANT,
        )
        resubmitted = applications.submit(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            expected_version=corrected["version"],
            actor_subject_id=APPLICANT,
        )
        second = service.request_approval(
            tenant_id=TENANT,
            project_request_code=resubmitted["project_request_code"],
            approval_policy_id=POLICY_ID,
            expected_version=resubmitted["version"],
            requester_subject_id=APPLICANT,
        )
        second_delivery = _delivery(
            second["wc_publication"]["work_item"],
            principal=TEAM_LEAD,
            decision="APPROVE",
            suffix="42",
        )
        approved = service.ingest_wc_delivery(second_delivery)
        assert approved["application_revision"] == 2
        assert approved["approved_project_code"] == "VO00D260001"
        assert service.ingest_wc_delivery(first_delivery)["approval_state"] == (
            "REJECTED"
        )
        assert service.ingest_wc_delivery(second_delivery)["created"] is False
        with database.session_factory() as session:
            cases = list(
                session.execute(
                    select(EOS_PROJECT_APP_APPROVAL_TABLE)
                    .where(
                        EOS_PROJECT_APP_APPROVAL_TABLE.c.tenant_id == TENANT,
                        EOS_PROJECT_APP_APPROVAL_TABLE.c.application_id
                        == APPLICATION_ID,
                    )
                    .order_by(EOS_PROJECT_APP_APPROVAL_TABLE.c.application_revision)
                ).mappings()
            )
            assert [(row["application_revision"], row["state"]) for row in cases] == [
                (1, "REJECTED"),
                (2, "APPROVED"),
            ]
            assert (
                session.scalar(select(func.count()).select_from(EOS_PROJECT_TABLE)) == 1
            )
            assert (
                session.scalar(
                    select(func.count()).select_from(EOS_PROJECT_APP_DECISION_TABLE)
                )
                == 2
            )
            bindings = list(
                session.execute(
                    select(
                        project_application_approvals.EOS_PROJECT_APP_STAGE_BINDING_TABLE
                    )
                    .where(
                        project_application_approvals.EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.tenant_id
                        == TENANT,
                        project_application_approvals.EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.application_id
                        == APPLICATION_ID,
                    )
                    .order_by(
                        project_application_approvals.EOS_PROJECT_APP_STAGE_BINDING_TABLE.c.application_revision
                    )
                ).mappings()
            )
            assert [row["application_revision"] for row in bindings] == [1, 2]
            assert {row["target_approver_ref"] for row in bindings} == {TEAM_LEAD}
            assert all(row["resolution_hash"] for row in bindings)
        database.engine.dispose()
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
            cursor.execute("SELECT to_regnamespace(%s)", (schema_name,))
            assert cursor.fetchone() == (None,)


@pytest.mark.skipif(
    not DATABASE_URL or not REVISION_CASE_POSTGRES_SMOKE,
    reason="Protected W80-CA00Q.2A EOS PostgreSQL smoke is disabled",
)
def test_actual_postgres_revision_case_migration_backfills_existing_lineage(
    tmp_path: Path,
) -> None:
    schema_name = f"mybee_w80ca00q2a_upgrade_{uuid.uuid4().hex}"
    psycopg_url = psycopg_database_url(DATABASE_URL)
    old_database_root = tmp_path / "database"
    old_migrations = old_database_root / "nex-eos" / "migrations"
    old_migrations.mkdir(parents=True)
    excluded_migrations = {
        "2563_eos_project_application_revision_scoped_approval.sql",
        "2564_eos_project_committee_stage_binding.sql",
    }
    for source in Path("database/nex-eos/migrations").glob("*.sql"):
        if source.name not in excluded_migrations:
            shutil.copy2(source, old_migrations / source.name)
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
        old = run_service_migrations(
            "nex-eos",
            database_url=scoped_url,
            database_root=old_database_root,
            profile="test",
        )
        assert old.applied[-1] == "2562_eos_tenant_business_foundation"
        database = build_eos_database_runtime(
            environ={"NEX_EOS_TEST_DATABASE_URL": scoped_url},
            database_env="NEX_EOS_TEST_DATABASE_URL",
        )
        projects = SqlAlchemyEosProjectRepository(database.session_factory)
        SqlAlchemyEosLegalEntityRepository(
            database.session_factory
        ).create_legal_entity(
            LegalEntityInput(
                TENANT,
                COMPANY_ID,
                "VO00",
                "VO00 Company",
                "KRW",
                "KRW",
                "Asia/Seoul",
                NOW.date(),
            )
        )
        projects.create_nvt_project(
            NvtProjectInput(TENANT, NVT_ID, "NVT-Q2A-UPGRADE", "Q2A Upgrade")
        )
        policy = SqlAlchemyEosApprovalPolicyRepository(
            database.session_factory
        ).create_policy(
            ApprovalPolicyInput(
                tenant_id=TENANT,
                approval_policy_id=POLICY_ID,
                policy_key="mybee.project-application.upgrade-case",
                name="Upgrade Project Committee",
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
                name="Pre-migration Project",
                project_owner_subject_id=PROJECT_OWNER,
                project_manager_subject_id=PROJECT_MANAGER,
                initial_members=(ProjectApplicationMember(PROJECT_MEMBER),),
                nvt_project_id=NVT_ID,
                company_id=COMPANY_ID,
            ),
            issued_at=NOW,
        )
        submitted = applications.submit(
            tenant_id=TENANT,
            project_request_code=created["project_request_code"],
            expected_version=created["version"],
            actor_subject_id=APPLICANT,
        )
        decided_at = NOW + timedelta(minutes=51)
        work_item_id = str(uuid.uuid5(uuid.UUID(APPLICATION_ID), "upgrade-work-item"))
        decision_id = str(uuid.uuid5(uuid.UUID(APPLICATION_ID), "upgrade-decision"))
        event_id = str(uuid.uuid5(uuid.UUID(APPLICATION_ID), "upgrade-event"))
        outbox_id = str(uuid.uuid5(uuid.UUID(APPLICATION_ID), "upgrade-outbox"))
        with database.engine.begin() as connection:
            connection.execute(
                text(
                    """
                    UPDATE eos_project_application
                    SET state = 'REJECTED', version = version + 1,
                        updated_at = :decided_at, decided_at = :decided_at
                    WHERE tenant_id = :tenant_id AND application_id = :application_id
                    """
                ),
                {
                    "tenant_id": TENANT,
                    "application_id": APPLICATION_ID,
                    "decided_at": decided_at,
                },
            )
            connection.execute(
                text(
                    """
                    INSERT INTO eos_project_app_approval (
                        tenant_id, application_id, approval_policy_id,
                        policy_version, policy_hash, approval_hash,
                        requester_subject_id, state, active_stage_order,
                        stage_count, target_role_ref, version, created_at,
                        updated_at, decided_at
                    ) VALUES (
                        :tenant_id, :application_id, :approval_policy_id,
                        :policy_version, :policy_hash, :approval_hash,
                        :requester_subject_id, 'REJECTED', NULL,
                        1, NULL, 2, :created_at, :decided_at, :decided_at
                    )
                    """
                ),
                {
                    "tenant_id": TENANT,
                    "application_id": APPLICATION_ID,
                    "approval_policy_id": POLICY_ID,
                    "policy_version": policy["version"],
                    "policy_hash": policy["policy_hash"],
                    "approval_hash": "sha256:" + "c" * 64,
                    "requester_subject_id": APPLICANT,
                    "created_at": NOW,
                    "decided_at": decided_at,
                },
            )
            connection.execute(
                text(
                    """
                    INSERT INTO eos_project_app_decision (
                        tenant_id, application_id, stage_order,
                        wc_work_item_id, wc_decision_id, wc_event_id, wc_outbox_id,
                        decision, decision_version, decided_by, decision_comment,
                        wc_oa_decision_ref, wc_authorization_revision_hash,
                        oa_decision_ref, authorization_revision_hash,
                        authorization_checked_at, decided_at, decision_hash,
                        recorded_at
                    ) VALUES (
                        :tenant_id, :application_id, 1,
                        :work_item_id, :decision_id, :event_id, :outbox_id,
                        'REJECT', 1, :decided_by, 'pre-migration rejection',
                        'oa-wc:upgrade', :wc_revision,
                        'oa-authz:upgrade', :oa_revision,
                        :decided_at, :decided_at, :decision_hash, :decided_at
                    )
                    """
                ),
                {
                    "tenant_id": TENANT,
                    "application_id": APPLICATION_ID,
                    "work_item_id": work_item_id,
                    "decision_id": decision_id,
                    "event_id": event_id,
                    "outbox_id": outbox_id,
                    "decided_by": TEAM_LEAD,
                    "wc_revision": "sha256:" + "d" * 64,
                    "oa_revision": "sha256:" + "e" * 64,
                    "decided_at": decided_at,
                    "decision_hash": "sha256:" + "f" * 64,
                },
            )
        upgraded = run_service_migrations(
            "nex-eos", database_url=scoped_url, profile="test"
        )
        assert upgraded.applied == (
            "2563_eos_project_application_revision_scoped_approval",
            "2564_eos_project_committee_stage_binding",
        )
        with database.engine.connect() as connection:
            approval = connection.execute(
                text(
                    """
                    SELECT approval_case_id::text, application_revision, state
                    FROM eos_project_app_approval
                    WHERE tenant_id = :tenant_id AND application_id = :application_id
                    """
                ),
                {"tenant_id": TENANT, "application_id": APPLICATION_ID},
            ).one()
            decision = connection.execute(
                text(
                    """
                    SELECT approval_case_id::text, application_revision, decision
                    FROM eos_project_app_decision
                    WHERE tenant_id = :tenant_id AND application_id = :application_id
                    """
                ),
                {"tenant_id": TENANT, "application_id": APPLICATION_ID},
            ).one()
        assert tuple(approval) == (APPLICATION_ID, 1, "REJECTED")
        assert tuple(decision) == (APPLICATION_ID, 1, "REJECT")
        assert submitted["current_revision"] == 1
        database.engine.dispose()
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
            cursor.execute("SELECT to_regnamespace(%s)", (schema_name,))
            assert cursor.fetchone() == (None,)
