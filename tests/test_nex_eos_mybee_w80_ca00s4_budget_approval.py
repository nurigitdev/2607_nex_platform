from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from nex_eos import (
    D12_CATALOG_DIGEST,
    EOS_ACCOUNT_TABLE,
    EOS_BUDGET_BOOK_TABLE,
    EOS_BUDGET_REQUEST_TABLE,
    EOS_BUDGET_TABLE,
    EOS_BUSINESS_OPERATION_TABLE,
    EOS_LEGAL_ENTITY_TABLE,
    EOS_NVT_PROJECT_TABLE,
    EOS_PROJECT_BUDGET_BINDING_TABLE,
    EOS_PROJECT_COMPANY_BINDING_TABLE,
    EOS_PROJECT_TABLE,
    EOS_PROJECT_WORK_CODE_ENTRY_TABLE,
    EOS_PROJECT_WORK_CODE_SET_TABLE,
    MANDATORY_D12_CODES_HASH,
    MANDATORY_D12_WORK_CODE_IDS,
    BudgetRequestLineInput,
    BudgetRequestRevisionInput,
    EosBudgetRequestService,
    EosBusinessOperationError,
    SqlAlchemyEosBudgetRequestRepository,
    SqlAlchemyEosBusinessTransactionCoordinator,
)
from nex_eos.budget_authority_materializer import (
    ProjectBudgetBindingAuthority,
    _wire_record,
)
from nex_eos.budget_request_api import register_budget_request_routes
from nex_eos.budget_request_approvals import (
    BUDGET_REQUEST_APPROVAL_OPERATION,
    EosBudgetRequestApprovalError,
    EosBudgetRequestApprovalService,
    _derived_uuid,
    _unavailable,
)
from nex_eos.budget_requests import EosBudgetRequestError
from nex_eos.business_transactions import EOS_METADATA
from nex_eos.project_budget_bindings import (
    EosProjectBudgetBindingError,
    ProjectBudgetBindingCommand,
    _resolve_authority_basis,
)
from sqlalchemy import create_engine, delete, func, select, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "VO00"
COMPANY = "b4000000-0000-4000-8000-000000000001"
MOTHER = "b4000000-0000-4000-8000-000000000002"
CHILD = "b4000000-0000-4000-8000-000000000003"
ACCOUNT = "b4000000-0000-4000-8000-000000000004"
BOOK = "b4000000-0000-4000-8000-000000000005"
REQUEST = "b4000000-0000-4000-8000-000000000006"
REVISION = "b4000000-0000-4000-8000-000000000007"
POLICY = "b4000000-0000-4000-8000-000000000008"
ORG = "b4000000-0000-4000-8000-000000000009"
WORK_SET = "b4000000-0000-4000-8000-000000000010"
PROOF = "b4000000-0000-4000-8000-000000000011"
NVT = "b4000000-0000-4000-8000-000000000014"
BOOK_OPERATION = "b4000000-0000-4000-8000-000000000015"
NOW = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)
HASH = "sha256:" + "a" * 64


class AuthorizationSource:
    def __init__(self, *, active=True, scopes=None):
        self.active = active
        self.scopes = scopes or [
            "finance:budget:request",
            "finance:budget:submit",
            "finance:budget:approve",
        ]

    def effective_authorization(self, *, tenant_id, subject_id):
        return {
            "active": self.active,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": self.scopes,
            "revision_hash": "f" * 64,
        }


class ApprovalInstances:
    def create_or_get_instance(self, value):
        return {
            "approval_instance_id": value.approval_instance_id,
            "payload_hash": value.payload_hash,
            "protected_operation_ref": value.protected_operation_ref,
        }, True


class WcAdapter:
    def project_active_stage(self, *, tenant_id, approval_instance_id):
        return {
            "tenant_id": tenant_id,
            "approval_instance_id": approval_instance_id,
            "work_item": {"state": "CREATED"},
        }


def _runtime(*, engine=None):
    engine = engine or create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    source = AuthorizationSource()
    coordinator = SqlAlchemyEosBusinessTransactionCoordinator(
        sessions,
        id_factory=iter(
            str(uuid.UUID(int=value)) for value in range(900, 1200)
        ).__next__,
        clock=lambda: NOW,
    )
    requests = SqlAlchemyEosBudgetRequestRepository(sessions)
    request_service = EosBudgetRequestService(
        repository=requests, authorization_source=source
    )
    approval_service = EosBudgetRequestApprovalService(
        session_factory=sessions,
        coordinator=coordinator,
        authorization_source=source,
        approval_instances=ApprovalInstances(),
        wc_adapter=WcAdapter(),
        clock=lambda: NOW,
    )
    runtime = SimpleNamespace(
        engine=engine,
        sessions=sessions,
        source=source,
        requests=requests,
        request_service=request_service,
        approval_service=approval_service,
    )
    _seed(runtime)
    return runtime


def _seed(runtime) -> None:
    with runtime.sessions.begin() as session:
        session.execute(
            EOS_NVT_PROJECT_TABLE.insert().values(
                tenant_id=TENANT,
                nvt_project_id=NVT,
                nvt_project_code="VO00-NVT",
                name="Budget NVT",
                status="ACTIVE",
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.execute(
            EOS_LEGAL_ENTITY_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY,
                company_code="VO00",
                name="Approval Company",
                functional_currency="KRW",
                presentation_currency="KRW",
                business_timezone="Asia/Seoul",
                status="ACTIVE",
                effective_from=date(2026, 1, 1),
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.execute(
            EOS_ACCOUNT_TABLE.insert().values(
                tenant_id=TENANT,
                account_id=ACCOUNT,
                account_code="61010001",
                name="Employee welfare",
                category="EXPENSE",
                account_type="OPERATING_EXPENSE",
                status="ACTIVE",
                effective_from=date(2026, 1, 1),
                effective_until=None,
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        for project_id, code, request_code, parent, nvt_project_id, depth in (
            (MOTHER, "VO00O260001", "VO00R260001", None, NVT, 1),
            (CHILD, "VO00O260002", "VO00R260002", MOTHER, None, 2),
        ):
            work_set_id = str(uuid.uuid5(uuid.UUID(WORK_SET), project_id))
            session.execute(
                EOS_PROJECT_TABLE.insert().values(
                    tenant_id=TENANT,
                    project_id=project_id,
                    project_code=code,
                    project_request_code=request_code,
                    purpose_type="O",
                    origin="APPROVED_APPLICATION",
                    approval_evidence_ref="eos.approval:project",
                    approval_evidence_hash=HASH,
                    project_owner_subject_id="employee-requester",
                    project_manager_subject_id="employee-pm",
                    agent_sync_state="IN_SYNC",
                    authorization_sync_state="IN_SYNC",
                    authorization_version=1,
                    name=code,
                    parent_project_id=parent,
                    nvt_project_id=nvt_project_id,
                    hierarchy_depth=depth,
                    status="ACTIVE",
                    start_date=date(2026, 1, 1),
                    end_date=date(2026, 12, 31),
                    currency="KRW",
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.execute(
                EOS_PROJECT_COMPANY_BINDING_TABLE.insert().values(
                    tenant_id=TENANT,
                    binding_id=str(uuid.uuid4()),
                    project_id=project_id,
                    company_id=COMPANY,
                    valid_from=date(2026, 1, 1),
                    valid_until=None,
                    approved_proof_hash=HASH,
                    state="APPROVED",
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.execute(
                EOS_PROJECT_WORK_CODE_SET_TABLE.insert().values(
                    tenant_id=TENANT,
                    project_id=project_id,
                    work_set_id=work_set_id,
                    revision=1,
                    catalog_id="mybee.fl.d12.project-governance",
                    catalog_version="1.0.0",
                    catalog_digest=D12_CATALOG_DIGEST,
                    template_ref="mybee.template:d12",
                    template_version="1.0.0",
                    mandatory_codes_hash=MANDATORY_D12_CODES_HASH,
                    approved_proof_hash=HASH,
                    approved_by_subject_id="employee-approver",
                    pm_subject_id="employee-pm",
                    pa_agent_id=f"pa-{code.lower()}",
                    pa_identity_evidence_hash=HASH,
                    state="APPROVED",
                    effective_from=date(2026, 1, 1),
                    work_set_hash=(
                        "sha256:" + ("a" if project_id == MOTHER else "b") * 64
                    ),
                    created_at=NOW,
                )
            )
            session.execute(
                EOS_PROJECT_WORK_CODE_ENTRY_TABLE.insert(),
                [
                    {
                        "tenant_id": TENANT,
                        "project_id": project_id,
                        "work_set_id": work_set_id,
                        "work_set_revision": 1,
                        "work_code_id": work_code_id,
                        "ordinal": ordinal,
                        "mandatory": True,
                    }
                    for ordinal, work_code_id in enumerate(
                        MANDATORY_D12_WORK_CODE_IDS, start=1
                    )
                ],
            )
        session.execute(
            EOS_BUSINESS_OPERATION_TABLE.insert().values(
                tenant_id=TENANT,
                business_operation_id=BOOK_OPERATION,
                idempotency_key="w80-ca00s4-book",
                operation="FINANCE.BUDGET_BOOK.CREATE",
                payload_hash=HASH,
                commit_state="COMMITTED",
                result_json={"budget_book_id": BOOK},
                created_at=NOW,
                committed_at=NOW,
            )
        )
        session.execute(
            EOS_BUDGET_BOOK_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY,
                budget_book_id=BOOK,
                book_version=1,
                fiscal_year=2026,
                mother_project_id=MOTHER,
                mother_project_code="VO00O260001",
                posting_policy="CHILD_ONLY",
                effective_from=date(2026, 1, 1),
                effective_until=None,
                approved_by="employee-approver",
                approved_proof="eos.approval-proof:book",
                source_ref="approved-document:book",
                source_hash=HASH,
                book_hash=HASH,
                state="ACTIVE",
                business_operation_id=BOOK_OPERATION,
                created_at=NOW,
            )
        )


def _request_input():
    return BudgetRequestRevisionInput(
        tenant_id=TENANT,
        request_id=REQUEST,
        revision_id=REVISION,
        company_id=COMPANY,
        budget_book_id=BOOK,
        amendment_kind="INITIAL",
        requester_subject_id="employee-requester",
        expected_book_version=1,
        effective_date=date(2026, 7, 1),
        rationale="Initial Project budget",
        lines=[
            BudgetRequestLineInput(
                allocation_target="CHILD_PROJECT",
                change_direction="INCREASE",
                project_code="VO00O260002",
                account_code="61010001",
                currency="KRW",
                amount=Decimal("1000.0000"),
            )
        ],
    )


def _policy_request_input():
    return BudgetRequestRevisionInput(
        tenant_id=TENANT,
        request_id=REQUEST,
        revision_id=REVISION,
        company_id=COMPANY,
        budget_book_id=BOOK,
        amendment_kind="POLICY_CHANGE",
        requester_subject_id="employee-requester",
        expected_book_version=1,
        requested_posting_policy="MOTHER_AND_CHILD",
        effective_date=date(2026, 7, 1),
        rationale="Permit approved Mother direct allocation",
        lines=[],
    )


def _prepare_submitted(runtime):
    created = runtime.request_service.create_draft(_request_input())
    submitted = runtime.request_service.submit(
        tenant_id=TENANT,
        request_id=REQUEST,
        requester_subject_id="employee-requester",
        expected_version=1,
        expected_revision=1,
        revision_hash=created["current_revision"]["revision_hash"],
    )
    return submitted


def _request_approval(runtime):
    return runtime.approval_service.request_approval(
        tenant_id=TENANT,
        request_id=REQUEST,
        approval_policy_id=POLICY,
        org_unit_id=ORG,
        requester_subject_id="employee-requester",
    )


def _proof(request):
    return {
        "approval_proof_id": PROOF,
        "approval_instance_id": request["approval_case_id"],
        "business_operation_id": request["operation"]["business_operation_id"],
        "approval_domain": "BUSINESS_FORMAL",
        "protected_operation_ref": (f"eos.budget-request:{REQUEST}:revision:1"),
        "payload_hash": request["approval_instance"]["payload_hash"],
        "policy_hash": HASH,
        "instance_state": "APPROVED",
        "operation": BUDGET_REQUEST_APPROVAL_OPERATION,
        "instance_payload_hash": request["approval_instance"]["payload_hash"],
        "instance_policy_hash": HASH,
        "instance_operation_id": request["operation"]["business_operation_id"],
        "decision": "APPROVE",
        "authorized_by_oa": True,
        "decided_by_id": "employee-approver",
        "approval_proof_ref": f"eos.approval-proof:{PROOF}",
    }


def test_request_approval_binds_exact_revision_and_projects_wc() -> None:
    runtime = _runtime()
    _prepare_submitted(runtime)
    result = _request_approval(runtime)
    replay = _request_approval(runtime)
    assert result["budget_request"]["approval_case_id"] == result["approval_case_id"]
    assert result["wc_projection"]["work_item"]["state"] == "CREATED"
    assert replay["approval_case_id"] == result["approval_case_id"]
    runtime.engine.dispose()


def test_finalizer_atomically_activates_budget_binding_and_exact_replay() -> None:
    runtime = _runtime()
    _prepare_submitted(runtime)
    approval_request = _request_approval(runtime)
    proof = _proof(approval_request)
    runtime.approval_service._load_approval = lambda *_args: proof

    result = runtime.approval_service.finalize(
        tenant_id=TENANT,
        request_id=REQUEST,
        revision_no=1,
        approval_proof_id=PROOF,
    )
    replay = runtime.approval_service.finalize(
        tenant_id=TENANT,
        request_id=REQUEST,
        revision_no=1,
        approval_proof_id=PROOF,
    )

    assert result["idempotency_disposition"] == "CREATED"
    assert replay["idempotency_disposition"] == "REPLAYED"
    assert result["result"]["budgets"][0]["approved_functional_amount"] == "1000.0000"
    assert result["result"]["bindings"][0]["allocation_limit_amount"] == "1000.0000"
    with runtime.sessions() as session:
        assert session.scalar(select(func.count()).select_from(EOS_BUDGET_TABLE)) == 1
        assert (
            session.scalar(
                select(func.count()).select_from(EOS_PROJECT_BUDGET_BINDING_TABLE)
            )
            == 1
        )
        assert (
            session.scalar(
                select(EOS_BUDGET_REQUEST_TABLE.c.state).where(
                    EOS_BUDGET_REQUEST_TABLE.c.tenant_id == TENANT,
                    EOS_BUDGET_REQUEST_TABLE.c.request_id == REQUEST,
                )
            )
            == "APPROVED"
        )
    runtime.engine.dispose()


def test_finalizer_rejects_sod_stale_and_cross_tenant() -> None:
    runtime = _runtime()
    _prepare_submitted(runtime)
    approval_request = _request_approval(runtime)
    proof = _proof(approval_request)
    proof["decided_by_id"] = "employee-requester"
    runtime.approval_service._load_approval = lambda *_args: proof
    with pytest.raises(EosBudgetRequestApprovalError) as sod:
        runtime.approval_service.finalize(
            tenant_id=TENANT,
            request_id=REQUEST,
            revision_no=1,
            approval_proof_id=PROOF,
        )
    assert sod.value.status_code == 403
    with pytest.raises(EosBudgetRequestApprovalError):
        runtime.approval_service.finalize(
            tenant_id="OTHER",
            request_id=REQUEST,
            revision_no=1,
            approval_proof_id=PROOF,
        )
    runtime.engine.dispose()


def test_policy_change_activates_next_immutable_book_revision() -> None:
    runtime = _runtime()
    created = runtime.request_service.create_draft(_policy_request_input())
    runtime.request_service.submit(
        tenant_id=TENANT,
        request_id=REQUEST,
        requester_subject_id="employee-requester",
        expected_version=1,
        expected_revision=1,
        revision_hash=created["current_revision"]["revision_hash"],
    )
    approval_request = _request_approval(runtime)
    runtime.approval_service._load_approval = lambda *_args: _proof(approval_request)
    result = runtime.approval_service.finalize(
        tenant_id=TENANT,
        request_id=REQUEST,
        revision_no=1,
        approval_proof_id=PROOF,
    )
    assert result["result"]["budget_book"]["book_version"] == 2
    assert result["result"]["budget_book"]["posting_policy"] == "MOTHER_AND_CHILD"
    assert result["result"]["budgets"] == []
    runtime.engine.dispose()


def test_increase_appends_budget_and_binding_revisions_without_rebinding() -> None:
    runtime = _runtime()
    _prepare_submitted(runtime)
    first_approval = _request_approval(runtime)
    runtime.approval_service._load_approval = lambda *_args: _proof(first_approval)
    first = runtime.approval_service.finalize(
        tenant_id=TENANT,
        request_id=REQUEST,
        revision_no=1,
        approval_proof_id=PROOF,
    )
    budget = first["result"]["budgets"][0]
    binding = first["result"]["bindings"][0]

    request_id = "b4000000-0000-4000-8000-000000000012"
    revision_id = "b4000000-0000-4000-8000-000000000013"
    value = BudgetRequestRevisionInput(
        tenant_id=TENANT,
        request_id=request_id,
        revision_id=revision_id,
        company_id=COMPANY,
        budget_book_id=BOOK,
        amendment_kind="INCREASE",
        requester_subject_id="employee-requester",
        expected_book_version=1,
        effective_date=date(2026, 8, 1),
        rationale="Approved additional child authority",
        lines=[
            BudgetRequestLineInput(
                allocation_target="CHILD_PROJECT",
                change_direction="INCREASE",
                project_code="VO00O260002",
                account_code="61010001",
                currency="KRW",
                amount=Decimal("250.0000"),
                current_budget_id=budget["budget_id"],
                expected_budget_version=1,
                current_binding_id=binding["binding_id"],
                expected_binding_version=1,
            )
        ],
    )
    created = runtime.request_service.create_draft(value)
    runtime.request_service.submit(
        tenant_id=TENANT,
        request_id=request_id,
        requester_subject_id="employee-requester",
        expected_version=1,
        expected_revision=1,
        revision_hash=created["current_revision"]["revision_hash"],
    )
    approval = runtime.approval_service.request_approval(
        tenant_id=TENANT,
        request_id=request_id,
        approval_policy_id=POLICY,
        org_unit_id=ORG,
        requester_subject_id="employee-requester",
    )
    proof = _proof(approval)
    proof.update(
        approval_instance_id=approval["approval_case_id"],
        business_operation_id=approval["operation"]["business_operation_id"],
        instance_operation_id=approval["operation"]["business_operation_id"],
        protected_operation_ref=f"eos.budget-request:{request_id}:revision:1",
        payload_hash=approval["approval_instance"]["payload_hash"],
        instance_payload_hash=approval["approval_instance"]["payload_hash"],
    )
    runtime.approval_service._load_approval = lambda *_args: proof
    increased = runtime.approval_service.finalize(
        tenant_id=TENANT,
        request_id=request_id,
        revision_no=1,
        approval_proof_id=PROOF,
    )
    assert increased["result"]["budgets"][0]["budget_version"] == 2
    assert (
        increased["result"]["budgets"][0]["approved_functional_amount"] == "1250.0000"
    )
    assert increased["result"]["bindings"][0]["binding_version"] == 2
    assert increased["result"]["bindings"][0]["allocation_limit_amount"] == "1250.0000"
    runtime.engine.dispose()


def test_request_approval_requires_submitted_owner_and_fresh_authority() -> None:
    runtime = _runtime()
    runtime.request_service.create_draft(_request_input())
    with pytest.raises(EosBudgetRequestApprovalError, match="SUBMITTED"):
        _request_approval(runtime)
    created = runtime.request_service.get(tenant_id=TENANT, request_id=REQUEST)
    runtime.request_service.submit(
        tenant_id=TENANT,
        request_id=REQUEST,
        requester_subject_id="employee-requester",
        expected_version=1,
        expected_revision=1,
        revision_hash=created["current_revision"]["revision_hash"],
    )
    with pytest.raises(EosBudgetRequestApprovalError) as owner:
        runtime.approval_service.request_approval(
            tenant_id=TENANT,
            request_id=REQUEST,
            approval_policy_id=POLICY,
            org_unit_id=ORG,
            requester_subject_id="employee-other",
        )
    assert owner.value.status_code == 403
    runtime.source.active = False
    with pytest.raises(EosBudgetRequestApprovalError) as inactive:
        _request_approval(runtime)
    assert inactive.value.status_code == 403
    runtime.engine.dispose()


def test_finalize_rejects_stale_revision_case_and_revoked_approver() -> None:
    runtime = _runtime()
    _prepare_submitted(runtime)
    approval_request = _request_approval(runtime)
    proof = _proof(approval_request)
    runtime.approval_service._load_approval = lambda *_args: proof
    with pytest.raises(EosBudgetRequestApprovalError, match="stale"):
        runtime.approval_service.finalize(
            tenant_id=TENANT,
            request_id=REQUEST,
            revision_no=2,
            approval_proof_id=PROOF,
        )
    proof["approval_instance_id"] = str(uuid.uuid4())
    with pytest.raises(EosBudgetRequestApprovalError, match="does not belong"):
        runtime.approval_service.finalize(
            tenant_id=TENANT,
            request_id=REQUEST,
            revision_no=1,
            approval_proof_id=PROOF,
        )
    proof.update(_proof(approval_request))
    runtime.source.active = False
    with pytest.raises(EosBudgetRequestApprovalError) as denied:
        runtime.approval_service.finalize(
            tenant_id=TENANT,
            request_id=REQUEST,
            revision_no=1,
            approval_proof_id=PROOF,
        )
    assert denied.value.status_code == 403
    runtime.engine.dispose()


def test_api_approval_and_activation_routes_and_fail_closed(monkeypatch) -> None:
    class Service:
        def request_approval(self, **kwargs):
            return {"kind": "approval", **kwargs}

        def finalize(self, **kwargs):
            return {"kind": "activation", **kwargs}

    from nex_eos import budget_request_api

    app = FastAPI()
    app.state.eos_budget_request_approval_service = Service()
    register_budget_request_routes(app)
    monkeypatch.setattr(budget_request_api, "_admit", lambda *args, **kwargs: None)
    client = TestClient(app)
    headers = {"X-NeX-Tenant-Id": TENANT}
    approval = client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST}/approval",
        json={
            "approval_policy_id": POLICY,
            "org_unit_id": ORG,
            "requester_subject_id": "employee-requester",
        },
        headers=headers,
    )
    activation = client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST}/activate",
        json={"revision_no": 1, "approval_proof_id": PROOF},
        headers=headers,
    )
    assert approval.json()["kind"] == "approval"
    assert activation.json()["kind"] == "activation"

    del app.state.eos_budget_request_approval_service
    assert (
        client.post(
            f"/internal/v2/finance/budget-requests/{REQUEST}/activate",
            json={"revision_no": 1, "approval_proof_id": PROOF},
            headers=headers,
        ).status_code
        == 503
    )


def test_api_approval_validation_and_typed_errors(monkeypatch) -> None:
    class FailingService:
        def request_approval(self, **kwargs):
            raise EosBudgetRequestApprovalError(
                "EOS_BUDGET_REQUEST_APPROVAL_CONFLICT",
                "approval conflict",
                status_code=409,
            )

        def finalize(self, **kwargs):
            raise EosBudgetRequestApprovalError(
                "EOS_BUDGET_REQUEST_APPROVAL_DENIED",
                "approval denied",
                status_code=403,
            )

    from nex_eos import budget_request_api

    app = FastAPI()
    app.state.eos_budget_request_approval_service = FailingService()
    register_budget_request_routes(app)
    monkeypatch.setattr(budget_request_api, "_admit", lambda *args, **kwargs: None)
    client = TestClient(app)
    headers = {"X-NeX-Tenant-Id": TENANT}
    malformed = client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST}/approval",
        json={},
        headers=headers,
    )
    conflict = client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST}/approval",
        json={
            "approval_policy_id": POLICY,
            "org_unit_id": ORG,
            "requester_subject_id": "employee-requester",
        },
        headers=headers,
    )
    invalid_revision = client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST}/activate",
        json={"revision_no": 0, "approval_proof_id": PROOF},
        headers=headers,
    )
    denied = client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST}/activate",
        json={"revision_no": 1, "approval_proof_id": PROOF},
        headers=headers,
    )
    assert malformed.status_code == 422
    assert conflict.status_code == 409
    assert invalid_revision.status_code == 422
    assert denied.status_code == 403


def test_latest_binding_revision_capacity_crosses_budget_versions() -> None:
    runtime = _runtime()
    repository = runtime.approval_service._materializer._bindings
    budget = {"approved_functional_amount": Decimal("1200.0000")}
    binding_a = str(uuid.uuid4())
    with runtime.sessions.begin() as session:
        for version, amount, budget_version in (
            (2, "500.0000", 2),
            (1, "600.0000", 1),
        ):
            session.execute(
                EOS_PROJECT_BUDGET_BINDING_TABLE.insert().values(
                    tenant_id=TENANT,
                    company_id=COMPANY,
                    project_id=CHILD,
                    binding_id=binding_a,
                    binding_version=version,
                    project_code="VO00O260002",
                    budget_id=BOOK,
                    budget_version=budget_version,
                    allocation_mode="LIMIT_AMOUNT",
                    allocation_limit_amount=Decimal(amount),
                    allocation_percent=None,
                    approved_work_set_revision=1,
                    authority_basis_kind="D12_WORK_SET",
                    authority_basis_ref=("eos.project-work-code-set:test:revision:1"),
                    authority_basis_hash="sha256:" + "a" * 64,
                    approved_by="employee-approver",
                    approved_proof="eos.approval-proof:test",
                    valid_from=date(2026, 1, 1),
                    valid_until=None,
                    binding_hash="sha256:" + str(version) * 64,
                    state="APPROVED",
                    business_operation_id=str(uuid.uuid4()),
                    created_at=NOW,
                )
            )
        command = SimpleNamespace(
            tenant_id=TENANT,
            company_id=COMPANY,
            budget_id=BOOK,
            binding_id=str(uuid.uuid4()),
            allocation_mode="LIMIT_AMOUNT",
            allocation_limit_amount=Decimal("700.0000"),
            allocation_percent=None,
        )
        repository._require_budget_capacity(session, command, budget)
        command.allocation_limit_amount = Decimal("700.0001")
        with pytest.raises(Exception, match="exceed"):
            repository._require_budget_capacity(session, command, budget)
        session.execute(
            EOS_PROJECT_BUDGET_BINDING_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY,
                project_id=MOTHER,
                binding_id=str(uuid.uuid4()),
                binding_version=1,
                project_code="VO00O260001",
                budget_id=BOOK,
                budget_version=2,
                allocation_mode="PERCENTAGE",
                allocation_limit_amount=None,
                allocation_percent=Decimal("0.100000"),
                approved_work_set_revision=1,
                authority_basis_kind="D12_WORK_SET",
                authority_basis_ref="eos.project-work-code-set:test:revision:1",
                authority_basis_hash="sha256:" + "a" * 64,
                approved_by="employee-approver",
                approved_proof="eos.approval-proof:test",
                valid_from=date(2026, 1, 1),
                valid_until=None,
                binding_hash="sha256:" + "c" * 64,
                state="APPROVED",
                business_operation_id=str(uuid.uuid4()),
                created_at=NOW,
            )
        )
        command.allocation_limit_amount = Decimal("100.0000")
        with pytest.raises(Exception, match="mix allocation modes"):
            repository._require_budget_capacity(session, command, budget)
    runtime.engine.dispose()


def test_helper_and_missing_authority_fail_closed_paths() -> None:
    runtime = _runtime()
    assert _derived_uuid("not-a-uuid", "purpose") == _derived_uuid(
        "not-a-uuid", "purpose"
    )
    with pytest.raises(EosBudgetRequestApprovalError) as missing_book:
        runtime.approval_service._load_book(
            tenant_id=TENANT,
            company_id=COMPANY,
            budget_book_id=str(uuid.uuid4()),
            book_version=1,
        )
    assert missing_book.value.status_code == 404
    with pytest.raises(EosBudgetRequestApprovalError) as missing_proof:
        runtime.approval_service._load_approval(TENANT, str(uuid.uuid4()))
    assert missing_proof.value.status_code == 404
    assert _wire_record({"identity": uuid.UUID(REQUEST)})["identity"] == REQUEST
    runtime.engine.dispose()


def test_internal_activation_guards_reject_malformed_revision_pairs() -> None:
    runtime = _runtime()
    materializer = runtime.approval_service._materializer
    request = {
        "tenant_id": TENANT,
        "company_id": COMPANY,
        "request_id": REQUEST,
        "budget_book_id": BOOK,
        "amendment_kind": "INITIAL",
    }
    revision = {
        "revision_no": 1,
        "effective_date": "2026-07-01",
        "revision_hash": HASH,
    }
    line = {
        "account_id": ACCOUNT,
        "account_code": "61010001",
        "currency": "KRW",
        "amount": "100.0000",
        "change_direction": "INCREASE",
        "current_budget_id": str(uuid.uuid4()),
        "expected_budget_version": 1,
    }
    with runtime.sessions() as session:
        with pytest.raises(EosBudgetRequestError, match="INITIAL"):
            materializer._budget_command(
                session,
                request=request,
                revision=revision,
                lines=[line],
                account_id=ACCOUNT,
                currency="KRW",
                approval_proof_id=PROOF,
            )
        request["amendment_kind"] = "INCREASE"
        line["current_budget_id"] = None
        line["expected_budget_version"] = None
        with pytest.raises(EosBudgetRequestError, match="exact current"):
            materializer._budget_command(
                session,
                request=request,
                revision=revision,
                lines=[line],
                account_id=ACCOUNT,
                currency="KRW",
                approval_proof_id=PROOF,
            )
        request["amendment_kind"] = "INITIAL"
        line["change_direction"] = "DECREASE"
        with pytest.raises(EosBudgetRequestError, match="remain positive"):
            materializer._budget_command(
                session,
                request=request,
                revision=revision,
                lines=[line],
                account_id=ACCOUNT,
                currency="KRW",
                approval_proof_id=PROOF,
            )
    runtime.engine.dispose()


def test_binding_guards_require_complete_revision_workset_and_mother_identity() -> None:
    runtime = _runtime()
    _prepare_submitted(runtime)
    request = runtime.request_service.get(tenant_id=TENANT, request_id=REQUEST)
    revision = request["current_revision"]
    line = dict(revision["lines"][0])
    materializer = runtime.approval_service._materializer
    with runtime.sessions.begin() as session:
        budget = materializer._budget_command(
            session,
            request=request,
            revision=revision,
            lines=[line],
            account_id=ACCOUNT,
            currency="KRW",
            approval_proof_id=PROOF,
        )
        with pytest.raises(EosBudgetRequestError, match="kind is unsupported"):
            materializer._binding_command(
                session,
                request=request,
                revision=revision,
                book={"mother_project_id": MOTHER},
                budget=budget,
                lines=[line],
                project_id=CHILD,
                approval_proof_id=PROOF,
                binding_authority=ProjectBudgetBindingAuthority(
                    kind="UNSUPPORTED",
                    ref="eos.project-application-approval:test",
                    hash=HASH,
                ),
            )
        line["expected_binding_version"] = 1
        with pytest.raises(EosBudgetRequestError, match="partial prior"):
            materializer._binding_command(
                session,
                request=request,
                revision=revision,
                book={"mother_project_id": MOTHER},
                budget=budget,
                lines=[line],
                project_id=CHILD,
                approval_proof_id=PROOF,
            )
        line["expected_binding_version"] = None
        session.execute(
            delete(EOS_PROJECT_WORK_CODE_SET_TABLE).where(
                EOS_PROJECT_WORK_CODE_SET_TABLE.c.tenant_id == TENANT,
                EOS_PROJECT_WORK_CODE_SET_TABLE.c.project_id == CHILD,
            )
        )
        with pytest.raises(EosBudgetRequestError, match="WorkCodeSet"):
            materializer._binding_command(
                session,
                request=request,
                revision=revision,
                book={"mother_project_id": MOTHER},
                budget=budget,
                lines=[line],
                project_id=CHILD,
                approval_proof_id=PROOF,
            )
    runtime.engine.dispose()


def test_binding_authority_basis_rejects_malformed_and_drifted_evidence() -> None:
    runtime = _runtime()
    command = ProjectBudgetBindingCommand(
        tenant_id=TENANT,
        company_id=COMPANY,
        business_operation_id=str(uuid.uuid4()),
        idempotency_key="authority-branch-test",
        payload_hash=HASH,
        approval_proof_id=PROOF,
        binding_id=str(uuid.uuid4()),
        binding_version=1,
        project_id=CHILD,
        project_code="VO00O260002",
        budget_id=BOOK,
        budget_version=1,
        allocation_mode="LIMIT_AMOUNT",
        allocation_limit_amount=Decimal("100.0000"),
        allocation_percent=None,
        approved_work_set_revision=1,
        valid_from=date(2026, 1, 1),
        valid_until=None,
    )
    with runtime.sessions() as session:
        with pytest.raises(EosProjectBudgetBindingError, match="kind is unsupported"):
            _resolve_authority_basis(
                session,
                replace(command, authority_basis_kind="UNSUPPORTED"),
                {},
            )
        with pytest.raises(EosProjectBudgetBindingError, match="requires an approved"):
            _resolve_authority_basis(
                session,
                replace(command, approved_work_set_revision=None),
                {},
            )
        with pytest.raises(EosProjectBudgetBindingError, match="differs"):
            _resolve_authority_basis(
                session,
                replace(command, authority_basis_ref="eos.project-work-code-set:wrong"),
                {},
            )

        committee_ref = f"eos.project-application-approval:{REQUEST}:revision:1"
        committee = replace(
            command,
            authority_basis_kind="PROJECT_COMMITTEE_INITIAL",
            authority_basis_ref=committee_ref,
            authority_basis_hash=HASH,
        )
        with pytest.raises(EosProjectBudgetBindingError, match="cannot cite"):
            _resolve_authority_basis(session, committee, {})
        with pytest.raises(EosProjectBudgetBindingError, match="is malformed"):
            _resolve_authority_basis(
                session,
                replace(
                    committee,
                    approved_work_set_revision=None,
                    authority_basis_ref="invalid",
                ),
                {},
            )
        with pytest.raises(EosProjectBudgetBindingError, match="evidence differs"):
            _resolve_authority_basis(
                session,
                replace(committee, approved_work_set_revision=None),
                {
                    "authority_kind": "PROJECT_COMMITTEE_INITIAL",
                    "authority_basis_ref": committee_ref,
                    "authority_basis_hash": "sha256:" + "b" * 64,
                },
            )
        assert (
            _resolve_authority_basis(
                session,
                replace(committee, approved_work_set_revision=None),
                {
                    "authority_kind": "PROJECT_COMMITTEE_INITIAL",
                    "authority_basis_ref": committee_ref,
                    "authority_basis_hash": HASH,
                },
            )["authority_basis_ref"]
            == committee_ref
        )
    runtime.engine.dispose()


def test_request_approval_missing_request_and_inactive_book_fail_closed() -> None:
    runtime = _runtime()
    with pytest.raises(EosBudgetRequestApprovalError) as missing:
        runtime.approval_service.request_approval(
            tenant_id=TENANT,
            request_id=str(uuid.uuid4()),
            approval_policy_id=POLICY,
            org_unit_id=ORG,
            requester_subject_id="employee-requester",
        )
    assert missing.value.status_code == 404
    _prepare_submitted(runtime)
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_BUDGET_BOOK_TABLE)
            .where(EOS_BUDGET_BOOK_TABLE.c.budget_book_id == BOOK)
            .values(state="CLOSED")
        )
    with pytest.raises(EosBudgetRequestApprovalError, match="ACTIVE"):
        _request_approval(runtime)
    runtime.engine.dispose()


def test_unallocated_pool_activates_budget_without_project_binding() -> None:
    runtime = _runtime()
    value = BudgetRequestRevisionInput(
        tenant_id=TENANT,
        request_id=REQUEST,
        revision_id=REVISION,
        company_id=COMPANY,
        budget_book_id=BOOK,
        amendment_kind="INITIAL",
        requester_subject_id="employee-requester",
        expected_book_version=1,
        effective_date=date(2026, 7, 1),
        rationale="Retain approved annual authority for later allocation",
        lines=[
            BudgetRequestLineInput(
                allocation_target="UNALLOCATED_POOL",
                change_direction="INCREASE",
                project_code="VO00O260001",
                account_code="61010001",
                currency="KRW",
                amount=Decimal("1000.0000"),
            )
        ],
    )
    created = runtime.request_service.create_draft(value)
    runtime.request_service.submit(
        tenant_id=TENANT,
        request_id=REQUEST,
        requester_subject_id="employee-requester",
        expected_version=1,
        expected_revision=1,
        revision_hash=created["current_revision"]["revision_hash"],
    )
    approval = _request_approval(runtime)
    runtime.approval_service._load_approval = lambda *_args: _proof(approval)
    result = runtime.approval_service.finalize(
        tenant_id=TENANT,
        request_id=REQUEST,
        revision_no=1,
        approval_proof_id=PROOF,
    )
    assert len(result["result"]["budgets"]) == 1
    assert result["result"]["bindings"] == []
    runtime.engine.dispose()


def test_finalize_requires_transaction_and_maps_coordinator_domain_error() -> None:
    runtime = _runtime()
    _prepare_submitted(runtime)
    approval = _request_approval(runtime)
    runtime.approval_service._load_approval = lambda *_args: _proof(approval)

    class TransactionlessCoordinator:
        def execute(self, _request, mutation):
            return mutation(None)

    runtime.approval_service._coordinator = TransactionlessCoordinator()
    with pytest.raises(EosBudgetRequestApprovalError, match="transaction"):
        runtime.approval_service.finalize(
            tenant_id=TENANT,
            request_id=REQUEST,
            revision_no=1,
            approval_proof_id=PROOF,
        )

    class FailingCoordinator:
        def execute(self, _request, _mutation):
            raise EosBusinessOperationError(
                "EOS_BUSINESS_OPERATION_CONFLICT",
                "conflicting operation",
                status_code=409,
            )

    runtime.approval_service._coordinator = FailingCoordinator()
    with pytest.raises(EosBudgetRequestApprovalError) as conflict:
        runtime.approval_service.finalize(
            tenant_id=TENANT,
            request_id=REQUEST,
            revision_no=1,
            approval_proof_id=PROOF,
        )
    assert conflict.value.status_code == 409
    runtime.engine.dispose()


def test_stale_authority_and_identity_guards_cover_budget_and_binding() -> None:
    runtime = _runtime()
    materializer = runtime.approval_service._materializer
    request = {
        "tenant_id": TENANT,
        "company_id": COMPANY,
        "request_id": REQUEST,
        "budget_book_id": BOOK,
        "amendment_kind": "INCREASE",
    }
    revision = {
        "revision_no": 2,
        "effective_date": "2026-08-01",
        "revision_hash": HASH,
        "expected_book_version": 1,
    }
    budget_id = str(uuid.uuid4())
    binding_id = str(uuid.uuid4())
    line = {
        "account_id": ACCOUNT,
        "account_code": "61010001",
        "currency": "KRW",
        "amount": "100.0000",
        "change_direction": "INCREASE",
        "allocation_target": "CHILD_PROJECT",
        "project_code": "VO00O260002",
        "project_id": CHILD,
        "current_budget_id": budget_id,
        "expected_budget_version": 1,
        "current_binding_id": binding_id,
        "expected_binding_version": 1,
    }
    with runtime.sessions.begin() as session:
        with pytest.raises(EosBudgetRequestError, match="latest revision"):
            materializer._current_budget(
                session,
                tenant_id=TENANT,
                company_id=COMPANY,
                budget_id=budget_id,
                expected_version=1,
            )
        with pytest.raises(EosBudgetRequestError, match="latest revision"):
            materializer._current_binding(
                session,
                tenant_id=TENANT,
                binding_id=binding_id,
                expected_version=1,
            )
        materializer._current_budget = lambda *_args, **_kwargs: {
            "account_id": str(uuid.uuid4()),
            "approved_currency": "KRW",
            "approved_functional_amount": Decimal("1000.0000"),
        }
        with pytest.raises(EosBudgetRequestError, match="Account or currency"):
            materializer._budget_command(
                session,
                request=request,
                revision=revision,
                lines=[line],
                account_id=ACCOUNT,
                currency="KRW",
                approval_proof_id=PROOF,
            )
        materializer._current_binding = lambda *_args, **_kwargs: {
            "project_id": MOTHER,
            "budget_id": budget_id,
            "allocation_limit_amount": Decimal("100.0000"),
        }
        budget = SimpleNamespace(budget_id=budget_id)
        mixed_binding_line = {
            **line,
            "current_binding_id": str(uuid.uuid4()),
        }
        with pytest.raises(EosBudgetRequestError, match="one exact current"):
            materializer._binding_command(
                session,
                request=request,
                revision=revision,
                book={"mother_project_id": MOTHER},
                budget=budget,
                lines=[line, mixed_binding_line],
                project_id=CHILD,
                approval_proof_id=PROOF,
            )
        with pytest.raises(EosBudgetRequestError, match="Project or Budget"):
            materializer._binding_command(
                session,
                request=request,
                revision=revision,
                book={"mother_project_id": MOTHER},
                budget=budget,
                lines=[line],
                project_id=CHILD,
                approval_proof_id=PROOF,
            )
        line["current_binding_id"] = None
        line["expected_binding_version"] = None
        line["change_direction"] = "DECREASE"
        with pytest.raises(EosBudgetRequestError, match="positive limit"):
            materializer._binding_command(
                session,
                request={**request, "amendment_kind": "INITIAL"},
                revision=revision,
                book={"mother_project_id": MOTHER},
                budget=budget,
                lines=[line],
                project_id=CHILD,
                approval_proof_id=PROOF,
            )
        line["change_direction"] = "INCREASE"
        line["allocation_target"] = "MOTHER_DIRECT"
        with pytest.raises(EosBudgetRequestError, match="annual Mother"):
            materializer._binding_command(
                session,
                request={**request, "amendment_kind": "INITIAL"},
                revision=revision,
                book={"mother_project_id": MOTHER},
                budget=budget,
                lines=[line],
                project_id=CHILD,
                approval_proof_id=PROOF,
            )
        with pytest.raises(EosBudgetRequestError, match="ACTIVE Budget Book"):
            materializer._book_in_session(
                session,
                request=request,
                revision={**revision, "expected_book_version": 99},
            )
    runtime.engine.dispose()


def test_approval_persistence_success_and_unavailable_paths(monkeypatch) -> None:
    runtime = _runtime()
    from nex_eos import budget_request_approvals

    expected = {"approval_proof_id": PROOF}
    monkeypatch.setattr(
        budget_request_approvals,
        "load_final_approval_context",
        lambda *_args, **_kwargs: expected,
    )
    assert runtime.approval_service._load_approval(TENANT, PROOF) is expected

    def fail(*_args, **_kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(budget_request_approvals, "load_final_approval_context", fail)
    with pytest.raises(EosBudgetRequestApprovalError) as unavailable:
        runtime.approval_service._load_approval(TENANT, PROOF)
    assert unavailable.value.status_code == 503
    assert _unavailable("unavailable").retryable is True
    runtime.engine.dispose()


def test_api_approval_admission_and_missing_service_paths(monkeypatch) -> None:
    from nex_eos import budget_request_api

    app = FastAPI()
    register_budget_request_routes(app)
    client = TestClient(app)
    headers = {"X-NeX-Tenant-Id": TENANT}
    monkeypatch.setattr(
        budget_request_api,
        "_admit",
        lambda *_args, **_kwargs: JSONResponse(
            status_code=401, content={"detail": "denied"}
        ),
    )
    assert (
        client.post(
            f"/internal/v2/finance/budget-requests/{REQUEST}/approval",
            json={},
            headers=headers,
        ).status_code
        == 401
    )
    assert (
        client.post(
            f"/internal/v2/finance/budget-requests/{REQUEST}/activate",
            json={},
            headers=headers,
        ).status_code
        == 401
    )
    monkeypatch.setattr(budget_request_api, "_admit", lambda *_args, **_kwargs: None)
    assert (
        client.post(
            f"/internal/v2/finance/budget-requests/{REQUEST}/approval",
            json={},
            headers=headers,
        ).status_code
        == 503
    )


def test_project_budget_binding_scalar_guards_fail_closed() -> None:
    from nex_eos.project_budget_bindings import (
        EosProjectBudgetBindingError,
        _aware_time,
        _text,
    )

    with pytest.raises(EosProjectBudgetBindingError, match="invalid format"):
        _text("approved_by", " employee-approver", 128)
    with pytest.raises(EosProjectBudgetBindingError, match="timezone-aware"):
        _aware_time(datetime(2026, 12, 11, 15, 0))  # noqa: DTZ001
