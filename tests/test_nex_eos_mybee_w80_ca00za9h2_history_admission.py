"""Public AE composition with real OA/WC services; in-process component transport."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.approval_facade import (
    ApprovalFacadeError,
    register_approval_facade_routes,
)
from nex_ae_api.electronic_approval_facade import (
    ElectronicApprovalFacadeError,
    register_electronic_approval_facade_routes,
)
from nex_ae_api.organization_history_admission_facade import (
    PREFIX,
    register_organization_history_admission_facade,
)
from nex_eos import (
    EOS_METADATA,
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    EosDocumentSignoffService,
    EosScopedApprovalDecisionRouter,
    EosScopedApprovalService,
    LegalEntityInput,
    OrganizationMembershipInput,
    OrgUnitInput,
    PositionAssignmentInput,
    PositionInput,
    SqlAlchemyDocumentSignoffContextRepository,
    SqlAlchemyEosApprovalPolicyRepository,
    SqlAlchemyEosApprovedDocumentRepository,
    SqlAlchemyEosBusinessTransactionCoordinator,
    SqlAlchemyEosElectronicApprovalCatalogRepository,
    SqlAlchemyEosElectronicApprovalDocumentRepository,
    SqlAlchemyEosLegalEntityRepository,
    SqlAlchemyEosOrganizationHistoryRepository,
    SqlAlchemyEosOrganizationRepository,
    SqlAlchemyEosProjectRepository,
    SqlAlchemyEosScopedApprovalRepository,
)
from nex_eos.approval_decision_api import register_approval_decision_routes
from nex_eos.authorization import AuthorizationSubjectDenied
from nex_eos.electronic_approval_api import register_electronic_approval_routes
from nex_eos.electronic_approval_workflow import EosElectronicApprovalWorkflowService
from nex_eos.employee_directory import (
    EmployeeProfileInput,
    SqlAlchemyEosEmployeeDirectoryRepository,
)
from nex_eos.organization_history_admission import (
    EosOrganizationHistoryAdmissionService,
)
from nex_eos.organization_history_admission_api import (
    register_organization_history_admission_routes,
)
from nex_eos.scoped_approval_api import register_scoped_approval_routes
from nex_oa.authorization import OaAuthorizationError
from nex_oa.authorization_repository import InMemoryOaAuthorizationRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.authorization_service import OaAuthorizationService
from nex_oa.human_authority_profiles import resolve_human_authority_profile
from nex_oa.memberships import InMemoryOaTenantMembershipRegistry
from nex_runtime import issue_mock_service_token, issue_mock_user_token
from nex_runtime.organization_history_contracts import HISTORY_READ_SCOPE
from nex_wc.approval_api import register_approval_routes
from nex_wc.approvals import (
    ApprovalDecisionAuthorizer,
    ApprovalDecisionService,
    ApprovalDetailService,
    ApprovalInboxService,
    ApprovalWorkItemService,
    InMemoryApprovalWorkItemRepository,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


class OaSource:
    def __init__(self, service):
        self.service = service

    def effective_authorization(self, *, tenant_id, subject_id):
        try:
            value = self.service.effective_authorization(
                tenant_id=tenant_id, subject_id=subject_id
            )
        except OaAuthorizationError as exc:
            if exc.error_code in {
                "oa.authorization_membership_inactive",
                "oa.authorization_membership_not_found",
            }:
                raise AuthorizationSubjectDenied(exc.detail) from exc
            raise
        return {**value["authorization"], "active": True}


def headers(tenant, subject, scopes):
    token = issue_mock_user_token(
        tenant_id=tenant,
        user_id=subject,
        audience="nex-ae-api",
        scopes=("workspace:use", *scopes),
    )
    return {"Authorization": "Bearer " + token.access_token}


def service_headers(service, audience, tenant, actor):
    token = issue_mock_service_token(
        service_id=service, audience=audience, scopes=("service:call",)
    )
    return {
        "Authorization": "Bearer " + token.access_token,
        "X-NeX-Tenant-Id": tenant,
        "X-NeX-Subject-Id": actor,
    }


def build_runtime(
    *,
    engine=None,
    memberships=None,
    authorization_repository=None,
    wc_repository=None,
    tenant="H200",
    stages=("TEAM_LEAD",),
):
    now = datetime.now(UTC)
    engine = engine or create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    memberships = memberships or InMemoryOaTenantMembershipRegistry()
    auth_repo = authorization_repository or InMemoryOaAuthorizationRepository()
    oa = OaSource(
        OaAuthorizationService(
            auth_repo, OaEffectiveAuthorizationResolver(auth_repo), memberships
        )
    )
    org = SqlAlchemyEosOrganizationRepository(sessions)
    employees = SqlAlchemyEosEmployeeDirectoryRepository(sessions)
    company, root, policy = (str(uuid4()) for _ in range(3))
    SqlAlchemyEosLegalEntityRepository(sessions).create_legal_entity(
        LegalEntityInput(
            tenant,
            company,
            "HISTORY-CO",
            "Company",
            "KRW",
            "KRW",
            "Asia/Seoul",
            (now - timedelta(days=400)).date(),
        )
    )
    org.create_org_unit(
        OrgUnitInput(
            tenant, root, "HISTORY-CO", "Company", "COMPANY", now - timedelta(days=400)
        )
    )
    people = [
        ("custodian", "ORGANIZATION_HISTORY_CUSTODIAN", "EMPLOYEE"),
        ("reviewer", "ORGANIZATION_HISTORY_REVIEWER", "TEAM_LEAD"),
        ("ceo", "ORGANIZATION_HISTORY_REVIEWER", "CEO"),
        ("worker", "ORDINARY_USER", "EMPLOYEE"),
    ]
    scopes = {}
    for subject, code, role in people:
        profile = resolve_human_authority_profile(code)
        scopes[subject] = tuple(profile.scopes)
        memberships.ensure_membership(
            {
                "tenant_id": tenant,
                "subject_id": subject,
                "tenant_display_name": "History component",
                "subject_display_name": subject,
                "roles": sorted({item.lower() for item in (*profile.roles, role)}),
                "scopes": list(profile.scopes),
            }
        )
        org.assign_membership(
            OrganizationMembershipInput(
                tenant,
                str(uuid4()),
                root,
                {"type": "oa.user", "id": subject},
                now - timedelta(days=400),
            )
        )
        employees.create_or_replay(
            EmployeeProfileInput(
                tenant,
                subject,
                "E-" + subject,
                subject,
                root,
                role,
                subject + "@example.test",
                "010-0000-0000",
            )
        )
        if role in {"TEAM_LEAD", "CEO"}:
            position = str(uuid4())
            org.create_position(PositionInput(tenant, position, role, root))
            org.assign_position(
                PositionAssignmentInput(
                    tenant,
                    str(uuid4()),
                    position,
                    {"type": "oa.user", "id": subject},
                    now - timedelta(days=400),
                )
            )
    policies = SqlAlchemyEosApprovalPolicyRepository(sessions)
    policies.create_policy(
        ApprovalPolicyInput(
            tenant_id=tenant,
            approval_policy_id=policy,
            policy_key="history-review",
            name="Independent source review",
            approval_domain="BUSINESS_FORMAL",
            effective_from=now - timedelta(days=1),
            transaction_type="DOCUMENT_SIGNOFF",
            stages=tuple(ApprovalPolicyStageInput(role) for role in stages),
        )
    )
    wc_repository = wc_repository or InMemoryApprovalWorkItemRepository()
    wc_work = ApprovalWorkItemService(wc_repository)
    wc_app = FastAPI()
    register_approval_routes(
        wc_app,
        work_item_service=wc_work,
        inbox_service=ApprovalInboxService(wc_repository, authorization_source=oa),
        detail_service=ApprovalDetailService(wc_repository, authorization_source=oa),
        decision_service=ApprovalDecisionService(
            wc_repository, authorizer=ApprovalDecisionAuthorizer(oa)
        ),
    )
    wc_http = TestClient(wc_app)

    class WcPublication:
        def create_or_get(self, work_item):
            response = wc_http.post(
                "/api/v1/approval-work-items",
                headers=service_headers("nex-eos", "nex-wc", tenant, "custodian"),
                json=work_item,
            )
            response.raise_for_status()
            return response.json()

    scoped = EosScopedApprovalService(
        repository=SqlAlchemyEosScopedApprovalRepository(sessions),
        coordinator=SqlAlchemyEosBusinessTransactionCoordinator(sessions),
        authorization_source=oa,
        wc_client=WcPublication(),
    )
    documents = SqlAlchemyEosElectronicApprovalDocumentRepository(sessions)
    catalog = SqlAlchemyEosElectronicApprovalCatalogRepository(sessions)
    finalizer = EosDocumentSignoffService(
        session_factory=sessions,
        authorization_source=oa,
        wc_client=WcPublication(),
        document_repository=SqlAlchemyEosApprovedDocumentRepository(sessions),
        electronic_document_repository=documents,
    )
    router = EosScopedApprovalDecisionRouter(
        session_factory=sessions,
        accounting_service=None,
        document_signoff_service=finalizer,
    )

    class Candidates:
        def list_eligible_candidates(self, **query):
            assignments = org.resolve_active_leadership_assignments(
                tenant_id=tenant,
                subject_id="reviewer"
                if query["position_type"] == "TEAM_LEAD"
                else "ceo",
                effective_at=datetime.now(UTC),
            )
            result = []
            for item in assignments:
                if item["position_type"] == query["position_type"]:
                    subject = item["principal_id"]
                    auth = oa.effective_authorization(
                        tenant_id=tenant, subject_id=subject
                    )
                    result.append(
                        {
                            "subject_id": subject,
                            "display_name": subject,
                            "position_type": item["position_type"],
                            "active": auth["active"],
                            "authority_hash": auth["revision_hash"]
                            if auth["revision_hash"].startswith("sha256:")
                            else "sha256:" + auth["revision_hash"],
                        }
                    )
            return result

    workflow = EosElectronicApprovalWorkflowService(
        documents=documents,
        catalog=catalog,
        policies=policies,
        candidates=Candidates(),
        scoped_approvals=scoped,
        projects=SqlAlchemyEosProjectRepository(sessions),
        authorization_source=oa,
    )
    service = EosOrganizationHistoryAdmissionService(
        sessions, oa, catalog=catalog, documents=documents, policies=policies
    )
    eos_app = FastAPI()
    eos_app.state.eos_organization_history_admissions = service
    eos_app.state.eos_electronic_approval_catalog = catalog
    eos_app.state.eos_electronic_approval_documents = documents
    eos_app.state.eos_electronic_approval_workflow = workflow
    eos_app.state.eos_scoped_approval_decision_router = router
    eos_app.state.eos_document_signoff_contexts = (
        SqlAlchemyDocumentSignoffContextRepository(sessions)
    )
    register_organization_history_admission_routes(eos_app)
    register_electronic_approval_routes(eos_app)
    register_approval_decision_routes(eos_app)
    register_scoped_approval_routes(eos_app)
    eos_http = TestClient(eos_app)

    class EosTransport:
        def get_document_signoff_display(self, case_id, **context):
            response = eos_http.get(
                f"/internal/v2/finance/document-signoff-cases/{case_id}/review-display",
                headers=service_headers(
                    "nex-ae-api", "nex-eos", context["tenant_id"], "nex-ae-api"
                ),
            )
            if response.status_code >= 400:
                value = response.json()
                raise ApprovalFacadeError(
                    response.status_code, value["error_code"], value["detail"]
                )
            return response.json()

        def request(self, method, path, **kwargs):
            response = eos_http.request(
                method,
                path,
                headers=service_headers(
                    "nex-ae-api", "nex-eos", kwargs["tenant_id"], kwargs["subject_id"]
                ),
                json=kwargs.get("payload"),
                params=kwargs.get("params"),
            )
            if response.status_code >= 400:
                value = response.json()
                raise ElectronicApprovalFacadeError(
                    response.status_code, value["error_code"], value["detail"]
                )
            return response.json(), response.status_code

    class WcTransport:
        def get_gate(self, identity, **kwargs):
            response = wc_http.get(
                f"/api/v1/approval-gates/{identity}",
                headers=service_headers(
                    "nex-ae-api", "nex-wc", kwargs["tenant_id"], kwargs["subject_id"]
                ),
            )
            if response.status_code >= 400:
                value = response.json()
                raise ApprovalFacadeError(
                    response.status_code, value["error_code"], value["detail"]
                )
            return response.json()

        def list_gates(self, **kwargs):
            response = wc_http.get(
                "/api/v1/approval-gates",
                headers=service_headers(
                    "nex-ae-api", "nex-wc", kwargs["tenant_id"], kwargs["subject_id"]
                ),
                params={"limit": kwargs["limit"]},
            )
            if response.status_code >= 400:
                value = response.json()
                raise ApprovalFacadeError(
                    response.status_code, value["error_code"], value["detail"]
                )
            return response.json()

        def decide_gate(self, identity, payload, **kwargs):
            response = wc_http.post(
                f"/api/v1/approval-gates/{identity}/decisions",
                headers=service_headers(
                    "nex-ae-api", "nex-wc", kwargs["tenant_id"], kwargs["subject_id"]
                ),
                json=payload,
            )
            if response.status_code >= 400:
                value = response.json()
                raise ApprovalFacadeError(
                    response.status_code, value["error_code"], value["detail"]
                )
            return response.json(), response.status_code

    ae_app = FastAPI()
    register_organization_history_admission_facade(ae_app, eos_client=EosTransport())
    register_electronic_approval_facade_routes(ae_app, eos_client=EosTransport())
    register_approval_facade_routes(
        ae_app, wc_client=WcTransport(), eos_accounting_client=EosTransport()
    )
    return SimpleNamespace(
        engine=engine,
        sessions=sessions,
        tenant=tenant,
        company=company,
        root=root,
        policy=policy,
        service=service,
        org=org,
        catalog=catalog,
        documents=documents,
        oa=oa,
        memberships=memberships,
        scopes=scopes,
        wc=wc_repository,
        ae=TestClient(ae_app),
        eos=eos_http,
        finalizer=finalizer,
    )


@pytest.fixture
def runtime():
    value = build_runtime()
    try:
        yield value
    finally:
        value.engine.dispose()


def call(runtime, method, path, body=None, actor="custodian", tenant=None):
    return runtime.ae.request(
        method,
        path,
        json=body,
        headers=headers(tenant or runtime.tenant, actor, runtime.scopes[actor]),
    )


def source_input(runtime):
    now = datetime.now(UTC)
    start, end = now - timedelta(days=60), now - timedelta(days=30)
    period = {"valid_from": start.isoformat(), "valid_until": end.isoformat()}
    return {
        "schema_version": "eos.organization-history-input.v1",
        "source_kind": "CUSTODIAN_LEDGER",
        "source_ref": "test-input:unapproved-personnel-ledger",
        "custodian_attestation": "Input prepared for an isolated product-path review, not real-world historical proof.",
        "root_org_unit_id": runtime.root,
        "population_subject_ids": ["worker"],
        "organizations": [
            {"org_unit_id": runtime.root, "org_unit_type": "COMPANY", **period}
        ],
        "memberships": [
            {
                "source_record_ref": "ledger:worker:1",
                "subject_id": "worker",
                "org_unit_id": runtime.root,
                **period,
            }
        ],
        **period,
    }


def prepare_definition(runtime):
    payload = {
        "company_id": runtime.company,
        "definition_id": str(uuid4()),
        "approval_policy_id": runtime.policy,
        "catalog_version": "history-product-test",
        "definition_version": 1,
    }
    response = call(runtime, "POST", PREFIX + "/definitions", payload)
    assert response.status_code == 200, response.text
    definition = response.json()
    for state in ("REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"):
        command = {
            "company_id": runtime.company,
            "expected_version": definition["activation"]["version"],
            "target_state": state,
            **(
                {"effective_from": datetime.now(UTC).isoformat()}
                if state == "ACTIVE"
                else {}
            ),
        }
        response = call(
            runtime,
            "POST",
            PREFIX + f"/definitions/{definition['definition_id']}:transition",
            command,
        )
        assert response.status_code == 200, response.text
        definition = response.json()
    return definition


def create_draft(runtime, *, source=None):
    definition = prepare_definition(runtime)
    payload = {
        "company_id": runtime.company,
        "definition_id": definition["definition_id"],
        "document_id": str(uuid4()),
        "revision_id": str(uuid4()),
        "title": "Historical organization source review",
        "source_input": source or source_input(runtime),
    }
    response = call(runtime, "POST", PREFIX, payload)
    assert response.status_code == 200, response.text
    return response.json(), payload


def submit(runtime, document, reviewers=("reviewer",)):
    path = f"/api/v1/electronic-approval/documents/{document['document_id']}"
    at = datetime.now(UTC).isoformat()
    response = call(runtime, "POST", path + ":preview-approval", {"effective_at": at})
    assert response.status_code == 200, response.text
    preview = response.json()
    response = call(
        runtime,
        "POST",
        path + ":submit",
        {
            "effective_at": at,
            "expected_version": document["version"],
            "expected_revision": document["current_revision_no"],
            "content_hash": document["current_revision"]["content_hash"],
            "preview_hash": preview["preview_hash"],
            "selected_approvers": [
                {"stage_order": index, "subject_id": actor}
                for index, actor in enumerate(reviewers, start=1)
            ],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def decide(runtime, item, *, actor="reviewer", decision="APPROVE", deliver=True):
    response = call(
        runtime,
        "POST",
        f"/api/v1/approval-gates/{item['approval_work_item_id']}/decisions",
        {
            "schema_version": "wc_approval_decision_request.v1",
            "decision": decision,
            "decision_comment": "Independent reviewed source"
            if decision == "APPROVE"
            else "Source is not complete",
            "correlation_id": None,
            "causation_id": None,
        },
        actor=actor,
    )
    assert response.status_code in (200, 201), response.text
    outbox = next(
        row
        for row in runtime.wc.list_pending_approval_events(limit=100)
        if row["decision_id"] == response.json()["decision_id"]
    )
    delivery = {
        "schema_version": "wc_approval_delivery.v1",
        "outbox_id": outbox["outbox_id"],
        "event": outbox["event_payload"],
        "decision": response.json(),
        "work_item": runtime.wc.get(
            tenant_id=runtime.tenant,
            approval_work_item_id=item["approval_work_item_id"],
        ),
    }
    if not deliver:
        return None, delivery
    return runtime.eos.post(
        "/internal/v1/approval-decision-events",
        headers=service_headers("nex-ae-api", "nex-eos", runtime.tenant, actor),
        json=delivery,
    ), delivery


def test_public_input_gains_authority_only_after_real_wc_eos_approval(runtime):
    history = SqlAlchemyEosOrganizationHistoryRepository(runtime.sessions)
    before = history.list_unit_history(tenant_id=runtime.tenant)
    draft, payload = create_draft(runtime)
    assert (
        call(runtime, "GET", PREFIX + "/" + draft["document_id"]).json()["admission"]
        is None
    )
    replay = call(runtime, "POST", PREFIX, payload)
    assert replay.status_code == 200 and replay.json()["current_revision_no"] == 1
    submitted = submit(runtime, draft)
    assert (
        call(runtime, "GET", PREFIX + "/" + draft["document_id"]).json()["admission"]
        is None
    )
    response, delivery = decide(
        runtime, submitted["approval_receipt"]["wc_publication"]["work_item"]
    )
    assert response.status_code == 200, response.text
    assert response.json()["case_state"] == "APPROVED"
    result = call(runtime, "GET", PREFIX + "/" + draft["document_id"])
    assert result.status_code == 200, result.text
    proof = result.json()
    assert proof["admission"]["document_revision"] == 1
    assert proof["admission"]["admission_hash"].startswith("sha256:")
    assert proof["admission"]["admitted_at"] > payload["source_input"]["valid_until"]
    assert proof["bearer_grant"] is proof["write_allowed"] is False
    replay = runtime.eos.post(
        "/internal/v1/approval-decision-events",
        headers=service_headers("nex-ae-api", "nex-eos", runtime.tenant, "reviewer"),
        json=delivery,
    )
    assert replay.status_code == 200 and replay.json()["created"] is False
    assert (
        call(runtime, "GET", PREFIX + "/" + draft["document_id"]).json()["admission"]
        == proof["admission"]
    )
    assert history.list_unit_history(tenant_id=runtime.tenant) == before


def test_rejection_never_produces_admission(runtime):
    draft, _ = create_draft(runtime)
    submitted = submit(runtime, draft)
    response, _ = decide(
        runtime,
        submitted["approval_receipt"]["wc_publication"]["work_item"],
        decision="REJECT",
    )
    assert response.status_code == 200, response.text
    result = call(runtime, "GET", PREFIX + "/" + draft["document_id"])
    assert result.json()["state"] == "REJECTED" and result.json()["admission"] is None


@pytest.mark.parametrize(
    "field",
    ["admission", "approved", "tenant_id", "actor_subject_id", "authority_receipt"],
)
def test_fixture_authority_fields_are_rejected_before_mutation(runtime, field):
    response = call(
        runtime,
        "POST",
        PREFIX,
        {
            "company_id": runtime.company,
            "definition_id": str(uuid4()),
            "document_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "title": "Unapproved input",
            "source_input": {**source_input(runtime), field: True},
        },
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "case",
    ["future", "root-gap", "unknown-person", "unknown-unit", "overlap", "parent-cycle"],
)
def test_unproven_or_conflicting_inputs_fail_closed(runtime, case):
    definition = prepare_definition(runtime)
    value = source_input(runtime)
    if case == "future":
        value["valid_until"] = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    elif case == "root-gap":
        value["organizations"][0]["valid_from"] = (
            datetime.fromisoformat(value["valid_from"]) + timedelta(days=1)
        ).isoformat()
    elif case == "unknown-person":
        value["population_subject_ids"] = ["not-a-registered-person"]
        value["memberships"][0]["subject_id"] = value["population_subject_ids"][0]
    elif case == "unknown-unit":
        value["organizations"][0]["org_unit_id"] = str(uuid4())
    elif case == "overlap":
        value["memberships"].append(
            {**value["memberships"][0], "source_record_ref": "second-record"}
        )
    else:
        value["organizations"][0]["parent_org_unit_id"] = runtime.root
    response = call(
        runtime,
        "POST",
        PREFIX,
        {
            "company_id": runtime.company,
            "definition_id": definition["definition_id"],
            "document_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "title": "Source review",
            "source_input": value,
        },
    )
    assert response.status_code in (403, 409, 422), response.text


def test_revoked_history_review_scope_blocks_eos_finalization(runtime):
    draft, _ = create_draft(runtime)
    submitted = submit(runtime, draft)
    current = runtime.memberships.get_membership(
        tenant_id=runtime.tenant, subject_id="reviewer"
    )
    runtime.memberships.replace_authority(
        tenant_id=runtime.tenant,
        subject_id="reviewer",
        payload={
            "expected_revision": current["membership"]["revision"],
            "roles": ["TEAM_LEAD"],
            "scopes": [
                "workspace:use",
                "approval:decide",
                "approval:read",
                HISTORY_READ_SCOPE,
            ],
        },
    )
    response, _ = decide(
        runtime, submitted["approval_receipt"]["wc_publication"]["work_item"]
    )
    assert response.status_code == 403, response.text
    assert response.json()["error_code"] == "EOS_HISTORY_REVIEW_DENIED"
    assert (
        call(runtime, "GET", PREFIX + "/" + draft["document_id"]).json()["admission"]
        is None
    )


def test_ordinary_user_and_other_tenant_cannot_read_history(runtime):
    draft, _ = create_draft(runtime)
    assert (
        call(
            runtime, "GET", PREFIX + "/" + draft["document_id"], actor="worker"
        ).status_code
        == 403
    )
    assert (
        call(
            runtime, "GET", PREFIX + "/" + draft["document_id"], tenant="OTHER"
        ).status_code
        == 404
    )


def test_revision_is_immutable_latest_only_and_exact_replay_is_stable(runtime):
    draft, payload = create_draft(runtime)
    old_hash = draft["current_revision"]["content_hash"]
    command = {
        **payload,
        "revision_id": str(uuid4()),
        "expected_version": draft["version"],
        "expected_revision": 1,
        "title": "Reviewed input corrected before submission",
    }
    path = PREFIX + "/" + draft["document_id"]
    revised = call(runtime, "PATCH", path, command)
    assert revised.status_code == 200, revised.text
    assert revised.json()["current_revision_no"] == 2
    assert revised.json()["current_revision"]["content_hash"] != old_hash
    replay = call(runtime, "PATCH", path, command)
    assert replay.status_code == 200 and replay.json()["current_revision_no"] == 2
    assert (
        call(runtime, "PATCH", path, {**command, "title": "Changed replay"}).status_code
        == 409
    )
    assert (
        call(runtime, "PATCH", PREFIX + "/" + str(uuid4()), command).status_code == 422
    )
    submitted = submit(runtime, revised.json())
    assert (
        call(
            runtime,
            "PATCH",
            path,
            {
                **command,
                "revision_id": str(uuid4()),
                "expected_version": revised.json()["version"],
                "expected_revision": 2,
            },
        ).status_code
        == 409
    )
    response, _ = decide(
        runtime, submitted["approval_receipt"]["wc_publication"]["work_item"]
    )
    assert response.status_code == 200
    assert call(runtime, "GET", path).json()["admission"]["document_revision"] == 2


def test_multistage_admission_waits_for_every_real_blocking_decision():
    value = build_runtime(stages=("TEAM_LEAD", "CEO"))
    try:
        draft, _ = create_draft(value)
        submitted = submit(value, draft, reviewers=("reviewer", "ceo"))
        first, _ = decide(
            value, submitted["approval_receipt"]["wc_publication"]["work_item"]
        )
        assert first.status_code == 200, first.text
        assert first.json()["case_state"] == "PENDING"
        assert (
            call(value, "GET", PREFIX + "/" + draft["document_id"]).json()["admission"]
            is None
        )
        last, _ = decide(
            value, first.json()["next_stage_publication"]["work_item"], actor="ceo"
        )
        assert last.status_code == 200, last.text
        assert (
            call(value, "GET", PREFIX + "/" + draft["document_id"]).json()["admission"]
            is not None
        )
    finally:
        value.engine.dispose()


def test_current_leadership_revocation_prevents_history_admission(runtime):
    draft, _ = create_draft(runtime)
    submitted = submit(runtime, draft)
    assignment = runtime.org.resolve_active_leadership_assignments(
        tenant_id=runtime.tenant, subject_id="reviewer", effective_at=datetime.now(UTC)
    )[0]
    runtime.org.transition_position_assignment(
        tenant_id=runtime.tenant,
        position_assignment_id=assignment["position_assignment_id"],
        expected_version=assignment["position_assignment_version"],
        status="INACTIVE",
    )
    response, _ = decide(
        runtime, submitted["approval_receipt"]["wc_publication"]["work_item"]
    )
    assert response.status_code == 403
    assert response.json()["error_code"] == "EOS_HISTORY_REVIEW_DENIED"


@pytest.mark.parametrize(
    "change",
    ["company", "definition", "policy", "draft-definition", "unknown-transition"],
)
def test_unknown_owner_authorities_fail_closed(runtime, change):
    payload = {
        "company_id": runtime.company,
        "definition_id": str(uuid4()),
        "approval_policy_id": runtime.policy,
        "catalog_version": "input",
        "definition_version": 1,
    }
    if change == "company":
        payload["company_id"] = str(uuid4())
        response = call(runtime, "POST", PREFIX + "/definitions", payload)
        assert response.status_code == 403
    elif change == "policy":
        payload["approval_policy_id"] = str(uuid4())
        assert (
            call(runtime, "POST", PREFIX + "/definitions", payload).status_code == 409
        )
    elif change == "unknown-transition":
        assert (
            call(
                runtime,
                "POST",
                PREFIX + f"/definitions/{uuid4()}:transition",
                {
                    "company_id": runtime.company,
                    "expected_version": 1,
                    "target_state": "REVIEWED",
                },
            ).status_code
            == 404
        )
    elif change == "draft-definition":
        response = call(
            runtime,
            "POST",
            PREFIX,
            {
                "company_id": runtime.company,
                "definition_id": str(uuid4()),
                "document_id": str(uuid4()),
                "revision_id": str(uuid4()),
                "title": "Input",
                "source_input": source_input(runtime),
            },
        )
        assert response.status_code == 404
    else:
        first = call(runtime, "POST", PREFIX + "/definitions", payload)
        assert first.status_code == 200
        assert (
            call(
                runtime,
                "POST",
                PREFIX + "/definitions",
                {**payload, "definition_id": str(uuid4())},
            ).status_code
            == 409
        )


@pytest.mark.parametrize(
    "change",
    [
        "reversed",
        "duplicate-population",
        "missing-member",
        "duplicate-record",
        "out-of-bounds",
        "unknown-leader",
    ],
)
def test_typed_input_does_not_allow_population_or_interval_drift(runtime, change):
    from nex_runtime.organization_history_contracts import OrganizationHistoryInput

    value = source_input(runtime)
    if change == "reversed":
        value["valid_until"] = value["valid_from"]
    elif change == "duplicate-population":
        value["population_subject_ids"].append("worker")
    elif change == "missing-member":
        value["population_subject_ids"].append("custodian")
    elif change == "duplicate-record":
        value["memberships"].append(deepcopy(value["memberships"][0]))
    elif change == "out-of-bounds":
        value["memberships"][0]["valid_from"] = (
            datetime.fromisoformat(value["valid_from"]) - timedelta(days=1)
        ).isoformat()
    else:
        value["leadership"] = [
            {
                "source_record_ref": "unlisted-person",
                "subject_id": "custodian",
                "org_unit_id": runtime.root,
                "position_type": "CEO",
                "valid_from": value["valid_from"],
                "valid_until": value["valid_until"],
            }
        ]
    with pytest.raises(ValueError):
        OrganizationHistoryInput.model_validate(value)


@pytest.mark.parametrize(
    "payload", [{}, {"history_input": {}}, {"history_input": "x" * 10001}]
)
def test_raw_history_payload_is_bounded_and_typed(payload):
    from nex_eos.organization_history_admission import parse_history_payload

    with pytest.raises(ValueError):
        parse_history_payload(payload)


def test_serialized_source_input_remains_bounded(runtime):
    from nex_eos.organization_history_admission import history_payload
    from nex_runtime.organization_history_contracts import OrganizationHistoryInput

    value = source_input(runtime)
    value["memberships"] = [
        {
            **value["memberships"][0],
            "source_record_ref": f"record:{index}",
            "membership_kind": "SECONDARY",
        }
        for index in range(100)
    ]
    with pytest.raises(ValueError, match="bound"):
        history_payload(OrganizationHistoryInput.model_validate(value))


@pytest.mark.parametrize(
    "mode",
    [
        "denied",
        "outage",
        "wrong-tenant",
        "wrong-actor",
        "inactive",
        "scopes-string",
        "missing-scope",
        "bad-revision",
    ],
)
def test_owner_checks_fresh_oa_even_when_browser_scope_exists(
    runtime, monkeypatch, mode
):
    from nex_eos.authorization import AuthorizationSubjectDenied

    current = runtime.oa.effective_authorization(
        tenant_id=runtime.tenant, subject_id="custodian"
    )
    if mode == "wrong-tenant":
        current["tenant_id"] = "other"
    elif mode == "wrong-actor":
        current["subject_id"] = "someone-else"
    elif mode == "inactive":
        current["active"] = False
    elif mode == "scopes-string":
        current["scopes"] = "tenant:organization-history:manage"
    elif mode == "missing-scope":
        current["scopes"] = []
    elif mode == "bad-revision":
        current["revision_hash"] = "not-a-proven-revision"

    def authority(**kwargs):
        if mode == "denied":
            raise AuthorizationSubjectDenied("current user stopped")
        if mode == "outage":
            raise RuntimeError("OA offline")
        return current

    monkeypatch.setattr(runtime.oa, "effective_authorization", authority)
    response = call(
        runtime,
        "POST",
        PREFIX + "/definitions",
        {
            "company_id": runtime.company,
            "definition_id": str(uuid4()),
            "approval_policy_id": runtime.policy,
            "catalog_version": "input",
            "definition_version": 1,
        },
    )
    assert response.status_code == (503 if mode in {"outage", "bad-revision"} else 403)


@pytest.mark.parametrize(
    "failure",
    ["unauthenticated", "wrong-service", "unconfigured", "database", "malformed-owner"],
)
def test_internal_entry_requires_service_identity_and_available_owner(
    runtime, monkeypatch, failure
):
    from sqlalchemy.exc import SQLAlchemyError

    path = "/internal/v1/organization/history-admissions/" + str(uuid4())
    request_headers = service_headers(
        "nex-ae-api", "nex-eos", runtime.tenant, "custodian"
    )
    if failure == "unauthenticated":
        request_headers.pop("Authorization")
    elif failure == "wrong-service":
        request_headers = service_headers(
            "nex-hr", "nex-eos", runtime.tenant, "custodian"
        )
    elif failure == "unconfigured":
        runtime.eos.app.state.eos_organization_history_admissions = None
    else:

        def fail(*args, **kwargs):
            raise (
                SQLAlchemyError("unit persistence unavailable")
                if failure == "database"
                else ValueError("invalid unit owner state")
            )

        monkeypatch.setattr(runtime.service, "get", fail)
    response = runtime.eos.get(path, headers=request_headers)
    assert (
        response.status_code
        == {
            "unauthenticated": 401,
            "wrong-service": 403,
            "unconfigured": 503,
            "database": 503,
            "malformed-owner": 422,
        }[failure]
    )


@pytest.mark.parametrize(
    "change", ["policy-future", "policy-expired", "sod", "no-approval"]
)
def test_unsafe_source_review_policy_is_not_activatable(runtime, monkeypatch, change):
    policy = deepcopy(
        runtime.service.policies.get_policy(
            tenant_id=runtime.tenant, approval_policy_id=runtime.policy
        )
    )
    if change == "policy-future":
        policy["effective_from"] = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    elif change == "policy-expired":
        policy["effective_until"] = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    elif change == "sod":
        policy["stages"][0]["separation_policy"] = "ALLOW_REQUESTER"
    else:
        policy["stages"] = [
            {
                "stage_order": 1,
                "line_type": "CONSENT",
                "line_order": 1,
                "routing_mode": "AUTHORITY_ROLE",
                "authority_role": "hr_approver",
                "quorum_count": 1,
                "separation_policy": "REQUESTER_EXCLUDED",
                "position_type": None,
            }
        ]
    monkeypatch.setattr(runtime.service.policies, "get_policy", lambda **kwargs: policy)
    response = call(
        runtime,
        "POST",
        PREFIX + "/definitions",
        {
            "company_id": runtime.company,
            "definition_id": str(uuid4()),
            "approval_policy_id": runtime.policy,
            "catalog_version": "input",
            "definition_version": 1,
        },
    )
    assert response.status_code == 409, response.text


def test_definition_transition_replay_is_noop(runtime):
    definition = prepare_definition(runtime)
    command = {
        "company_id": runtime.company,
        "expected_version": definition["activation"]["version"],
        "target_state": "RETIRED",
        "effective_from": definition["activation"]["effective_from"],
        "effective_until": datetime.now(UTC).isoformat(),
    }
    path = PREFIX + f"/definitions/{definition['definition_id']}:transition"
    first = call(runtime, "POST", path, command)
    replay = call(runtime, "POST", path, command)
    assert first.status_code == replay.status_code == 200, first.text + replay.text
    assert first.json()["activation"] == replay.json()["activation"]


@pytest.mark.parametrize("tamper", ["input", "submitted-hash", "case", "receipt"])
def test_admission_recomputes_persisted_content_and_final_binding(runtime, tamper):
    import json

    from nex_eos.organization_history_admission import (
        HistoryAdmissionError,
        parse_history_payload,
    )

    draft, _ = create_draft(runtime)
    submitted = submit(runtime, draft)
    response, _ = decide(
        runtime, submitted["approval_receipt"]["wc_publication"]["work_item"]
    )
    assert response.status_code == 200
    document = deepcopy(
        runtime.documents.get_owner(
            tenant_id=runtime.tenant,
            document_id=draft["document_id"],
            owner_subject_id="custodian",
        )
    )
    definition = runtime.catalog.get_definition(
        tenant_id=runtime.tenant, definition_id=draft["definition_id"]
    )
    if tamper == "input":
        data = json.loads(document["current_revision"]["payload"]["history_input"])
        data["source_ref"] = "altered input"
        document["current_revision"]["payload"]["history_input"] = json.dumps(data)
    elif tamper == "submitted-hash":
        document["submitted_content_hash"] = "sha256:" + "1" * 64
    elif tamper == "case":
        document["approval_case_id"] = str(uuid4())
    else:
        document["approval_receipt_hash"] = "sha256:" + "2" * 64
    with runtime.sessions() as session, pytest.raises(HistoryAdmissionError):
        runtime.service.approved_authority(
            session,
            document,
            definition,
            parse_history_payload(document["current_revision"]["payload"]),
        )


def test_unproven_predecessor_cannot_certify_a_correction(runtime):
    source = source_input(runtime)
    source["supersedes_document_id"] = str(uuid4())
    definition = prepare_definition(runtime)
    response = call(
        runtime,
        "POST",
        PREFIX,
        {
            "company_id": runtime.company,
            "definition_id": definition["definition_id"],
            "document_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "title": "Unproven correction",
            "source_input": source,
        },
    )
    assert response.status_code == 409
    assert response.json()["error_code"] == "EOS_HISTORY_PREDECESSOR_UNPROVEN"


@pytest.mark.parametrize(
    "change",
    [
        "valid-partial",
        "duplicate-inactive",
        "second-company",
        "disconnected",
        "inactive-member",
        "wrong-root",
    ],
)
def test_bounded_graph_and_partial_membership_intervals(runtime, change):
    value = source_input(runtime)
    child = str(uuid4())
    runtime.org.create_org_unit(
        OrgUnitInput(
            runtime.tenant,
            child,
            "RESEARCH",
            "Research",
            "TEAM",
            datetime.now(UTC),
            parent_org_unit_id=runtime.root,
        )
    )
    interval = {key: value[key] for key in ("valid_from", "valid_until")}
    middle = (
        datetime.fromisoformat(value["valid_from"]) + timedelta(days=10)
    ).isoformat()
    child_fact = {
        "org_unit_id": child,
        "org_unit_type": "TEAM",
        "parent_org_unit_id": runtime.root,
        **interval,
    }
    value["organizations"].append(child_fact)
    value["memberships"].append(
        {
            **value["memberships"][0],
            "source_record_ref": "secondary",
            "org_unit_id": child,
            "membership_kind": "SECONDARY",
            "valid_from": middle,
        }
    )
    value["leadership"] = [
        {
            "source_record_ref": "leader",
            "subject_id": "worker",
            "org_unit_id": child,
            "position_type": "TEAM_LEAD",
            **interval,
            "valid_from": middle,
        }
    ]
    if change == "duplicate-inactive":
        child_fact["status"] = "INACTIVE"
        value["organizations"].append(deepcopy(child_fact))
    elif change == "second-company":
        child_fact["org_unit_type"] = "COMPANY"
    elif change == "disconnected":
        child_fact["parent_org_unit_id"] = None
    elif change == "inactive-member":
        child_fact["status"] = "INACTIVE"
    elif change == "wrong-root":
        value["root_org_unit_id"] = child
    if change == "valid-partial":
        draft, _ = create_draft(runtime, source=value)
        assert draft["state"] == "DRAFT"
        return
    definition = prepare_definition(runtime)
    response = call(
        runtime,
        "POST",
        PREFIX,
        {
            "company_id": runtime.company,
            "definition_id": definition["definition_id"],
            "document_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "title": "Bounded source",
            "source_input": value,
        },
    )
    assert response.status_code in (403, 409), response.text


def test_approved_correction_keeps_predecessor_and_live_history_unchanged(runtime):
    draft, payload = create_draft(runtime)
    submitted = submit(runtime, draft)
    response, _ = decide(
        runtime, submitted["approval_receipt"]["wc_publication"]["work_item"]
    )
    assert response.status_code == 200
    before = call(runtime, "GET", PREFIX + "/" + draft["document_id"]).json()[
        "admission"
    ]
    payload.update(
        document_id=str(uuid4()),
        revision_id=str(uuid4()),
        title="Independent correction review",
    )
    payload["source_input"]["supersedes_document_id"] = draft["document_id"]
    correction = call(runtime, "POST", PREFIX, payload)
    assert correction.status_code == 200, correction.text
    assert (
        call(runtime, "GET", PREFIX + "/" + correction.json()["document_id"]).json()[
            "admission"
        ]
        is None
    )
    assert (
        call(runtime, "GET", PREFIX + "/" + draft["document_id"]).json()["admission"]
        == before
    )


def test_definition_template_and_active_employee_are_required(runtime):
    from nex_eos.organization_history_admission import require_history_definition

    definition = prepare_definition(runtime)
    with pytest.raises(ValueError, match="typed handler/template"):
        require_history_definition({**definition, "handler_key": "unreviewed-handler"})
    runtime.memberships.ensure_membership(
        {
            "tenant_id": runtime.tenant,
            "subject_id": "unmapped",
            "roles": ["employee"],
            "scopes": list(runtime.scopes["custodian"]),
        }
    )
    runtime.scopes["unmapped"] = runtime.scopes["custodian"]
    response = call(
        runtime,
        "POST",
        PREFIX + "/definitions",
        {
            "company_id": runtime.company,
            "definition_id": str(uuid4()),
            "approval_policy_id": runtime.policy,
            "catalog_version": "unmapped",
            "definition_version": 1,
        },
        actor="unmapped",
    )
    assert response.status_code == 403
    assert response.json()["error_code"] == "EOS_HISTORY_ACTOR_DENIED"


def test_public_owner_openapi_and_typed_source_schema_match_runtime(runtime):
    import json
    from pathlib import Path

    import yaml
    from nex_runtime.organization_history_contracts import OrganizationHistoryInput

    root = Path(__file__).resolve().parents[1]
    schema = json.loads(
        (
            root
            / "contracts/schemas/service/nex_eos/organization_history_input.v1.schema.json"
        ).read_text()
    )
    assert {
        key: value for key, value in schema.items() if key not in {"$schema", "$id"}
    } == OrganizationHistoryInput.model_json_schema()
    for owner, app in (("nex-ae-api", runtime.ae.app), ("nex-eos", runtime.eos.app)):
        static = yaml.safe_load(
            (root / f"contracts/openapi/{owner}.openapi.yaml").read_text()
        )
        live = app.openapi()
        for path, methods in live["paths"].items():
            if "/organization/history-admissions" not in path:
                continue
            for method, operation in methods.items():
                assert (
                    static["paths"][path][method]["operationId"]
                    == operation["operationId"]
                )
                assert static["paths"][path][method].get(
                    "requestBody"
                ) == operation.get("requestBody")
        for name in (
            "HistoryDefinitionCommand",
            "HistoryDefinitionTransition",
            "HistoryDraftCommand",
            "HistoryRevisionCommand",
            "OrganizationHistoryInput",
            "OrganizationHistoryFact",
            "MembershipHistoryFact",
            "LeadershipHistoryFact",
        ):
            assert (
                static["components"]["schemas"][name]
                == live["components"]["schemas"][name]
            )
