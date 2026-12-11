from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from nex_eos import (
    EOS_ACCOUNT_TABLE,
    EOS_BUDGET_BOOK_TABLE,
    EOS_COMPANY_ACCOUNT_POLICY_TABLE,
    EOS_LEGAL_ENTITY_TABLE,
    EOS_METADATA,
    EOS_NVT_PROJECT_TABLE,
    EOS_PROJECT_TABLE,
    EosProjectApplicationError,
    EosProjectApplicationService,
    ProjectApplicationDraft,
    SqlAlchemyEosProjectApplicationRepository,
    project_application_approvals,
)
from sqlalchemy import create_engine, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "VO00"
COMPANY = "11000000-0000-4000-8000-000000000001"
NVT = "11000000-0000-4000-8000-000000000002"
MOTHER = "11000000-0000-4000-8000-000000000003"
BOOK = "11000000-0000-4000-8000-000000000004"
ACCOUNT = "11000000-0000-4000-8000-000000000005"
POLICY = "11000000-0000-4000-8000-000000000006"
CATALOG = "11000000-0000-4000-8000-000000000007"
POSTING_RULE = "11000000-0000-4000-8000-000000000008"
OPERATION = "11000000-0000-4000-8000-000000000009"


@pytest.fixture
def admission_runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    now = datetime(2027, 1, 1, tzinfo=UTC)
    with factory.begin() as session:
        session.execute(
            EOS_LEGAL_ENTITY_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY,
                company_code="VO00",
                name="VO00 Company",
                functional_currency="KRW",
                presentation_currency="KRW",
                business_timezone="Asia/Seoul",
                status="ACTIVE",
                effective_from=date(2026, 1, 1),
                version=1,
                created_at=now,
                updated_at=now,
            )
        )
        session.execute(
            EOS_NVT_PROJECT_TABLE.insert().values(
                tenant_id=TENANT,
                nvt_project_id=NVT,
                nvt_project_code="DEFAULT",
                name="Default NVT",
                status="ACTIVE",
                version=1,
                created_at=now,
                updated_at=now,
            )
        )
        session.execute(
            EOS_ACCOUNT_TABLE.insert().values(
                tenant_id=TENANT,
                account_id=ACCOUNT,
                account_code="8110",
                name="External labor",
                category="EXPENSE",
                account_type="OPERATING_EXPENSE",
                status="ACTIVE",
                effective_from=date(2027, 1, 1),
                effective_until=None,
                version=1,
                created_at=now,
                updated_at=now,
            )
        )
        session.execute(
            EOS_COMPANY_ACCOUNT_POLICY_TABLE.insert().values(
                tenant_id=TENANT,
                policy_id=POLICY,
                company_id=COMPANY,
                account_id=ACCOUNT,
                catalog_release_id=CATALOG,
                posting_rule_id=POSTING_RULE,
                parent_account_id=None,
                is_postable_leaf=True,
                is_monetary=True,
                statement_line_ref="OPERATING_EXPENSE",
                allowed_currencies=["KRW"],
                valid_from=date(2027, 1, 1),
                valid_until=None,
                rule_revision=1,
                approved_proof_ref="sha256:" + "a" * 64,
                state="APPROVED",
                created_at=now,
            )
        )
    yield engine, factory, SqlAlchemyEosProjectApplicationRepository(factory)
    engine.dispose()


def _business_intent(*, mode="ACCOUNT_DETAILED", **overrides):
    value = {
        "schema_version": "eos_project_budget_intent.v1",
        "mode": mode,
        "requested_posting_policy": None,
        "fiscal_year": 2027,
        "effective_from": "2027-01-01",
        "effective_until": "2027-12-31",
        "rationale": "Initial Budget",
        "rough": None,
        "account_lines": [
            {
                "line_no": 1,
                "account_code": "8110",
                "currency": "KRW",
                "amount": "120000000.0000",
                "partition_intent": None,
                "effective_from": "2027-01-01",
                "effective_until": "2027-12-31",
                "rationale": "External labor",
            }
        ],
    }
    if mode == "ROUGH":
        value["rough"] = {"currency": "KRW", "total_amount": "300000000.0000"}
        value["account_lines"] = []
    value.update(overrides)
    return value


def _seed_active_book(factory, *, state="ACTIVE", effective_until=None):
    now = datetime(2027, 1, 1, tzinfo=UTC)
    with factory.begin() as session:
        session.execute(
            EOS_PROJECT_TABLE.insert().values(
                tenant_id=TENANT,
                project_id=MOTHER,
                project_code="VO00O270001",
                project_request_code="VO00R270001",
                purpose_type="O",
                origin="APPROVED_APPLICATION",
                approval_evidence_ref="approval:mother",
                approval_evidence_hash="sha256:" + "b" * 64,
                project_owner_subject_id="owner",
                project_manager_subject_id="manager",
                agent_sync_state="IN_SYNC",
                authorization_sync_state="IN_SYNC",
                authorization_version=1,
                name="2027 Mother",
                parent_project_id=None,
                nvt_project_id=NVT,
                hierarchy_depth=1,
                status="ACTIVE",
                start_date=date(2027, 1, 1),
                end_date=date(2027, 12, 31),
                currency="KRW",
                version=1,
                created_at=now,
                updated_at=now,
            )
        )
        session.execute(
            EOS_BUDGET_BOOK_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY,
                budget_book_id=BOOK,
                book_version=1,
                fiscal_year=2027,
                mother_project_id=MOTHER,
                mother_project_code="VO00O270001",
                posting_policy="CHILD_ONLY",
                effective_from=date(2027, 1, 1),
                effective_until=effective_until,
                approved_by="finance-approver",
                approved_proof="approval:book",
                source_ref="source:book",
                source_hash="sha256:" + "c" * 64,
                book_hash="sha256:" + "d" * 64,
                state=state,
                business_operation_id=OPERATION,
                created_at=now,
            )
        )


def test_no_book_derives_annual_mother_and_admits_company_coa(admission_runtime):
    _engine, _factory, repository = admission_runtime
    admitted = repository.admit_budget_intent(
        tenant_id=TENANT,
        company_id=COMPANY,
        default_nvt_project_id=NVT,
        budget_intent=_business_intent(
            requested_posting_policy="CHILD_ONLY",
        ),
    )
    assert admitted["parent_project_id"] is None
    assert admitted["nvt_project_id"] == NVT
    assert admitted["budget_intent"]["context_kind"] == "ANNUAL_MOTHER"
    assert admitted["budget_intent"]["account_lines"][0]["partition_intent"] == (
        "UNALLOCATED_POOL"
    )
    assert admitted["budget_authority_context"] == {
        "schema_version": "eos_project_budget_authority_context.v1",
        "context_kind": "ANNUAL_MOTHER",
        "fiscal_year": 2027,
        "budget_book_status": "PENDING_INITIAL_BOOK",
        "book_version": None,
        "mother_project_code": None,
        "posting_policy": None,
    }


def test_active_book_derives_child_and_hash_bound_v3_payload(admission_runtime):
    _engine, factory, repository = admission_runtime
    _seed_active_book(factory)
    admitted = repository.admit_budget_intent(
        tenant_id=TENANT,
        company_id=COMPANY,
        default_nvt_project_id=NVT,
        budget_intent=_business_intent(),
    )
    assert admitted["parent_project_id"] == MOTHER
    assert admitted["nvt_project_id"] is None
    assert admitted["budget_intent"]["context_kind"] == "CHILD_PROJECT"
    assert admitted["budget_authority_context"]["mother_project_code"] == (
        "VO00O270001"
    )

    draft = ProjectApplicationDraft(
        tenant_id=TENANT,
        application_id=str(uuid.uuid4()),
        purpose_type="D",
        applicant_subject_id="employee",
        name="Child Project",
        project_owner_subject_id="employee",
        project_manager_subject_id="manager",
        parent_project_id=admitted["parent_project_id"],
        nvt_project_id=admitted["nvt_project_id"],
        company_id=COMPANY,
        start_date=date(2027, 1, 1),
        end_date=date(2027, 12, 31),
        budget_intent=admitted["budget_intent"],
        budget_authority_context=admitted["budget_authority_context"],
    )
    created = repository.create_draft(
        draft, issued_at=datetime(2027, 1, 1, tzinfo=UTC)
    )
    assert created["payload"]["schema_version"] == (
        "eos_project_application_draft.v3"
    )
    assert created["payload"]["parent_project_id"] == MOTHER
    assert created["payload"]["budget_intent"] == admitted["budget_intent"]
    assert created["payload"]["budget_authority_context"] == (
        admitted["budget_authority_context"]
    )

    display = project_application_approvals._project_application_review_display(
        {
            "application": {
                "tenant_id": TENANT,
                "project_request_code": created["project_request_code"],
                "current_revision": 1,
                "state": "SUBMITTED",
                "purpose_type": "D",
                "project_owner_subject_id": "employee",
                "project_manager_subject_id": "manager",
            },
            "approval": {
                "state": "PENDING",
                "active_stage_order": 1,
                "stage_count": 2,
                "requester_subject_id": "employee",
                "application_revision": 1,
                "composite_approval_hash": "sha256:" + "0" * 64,
                "expert_advisory_policy": "OPTIONAL",
                "expert_advisory_ref": None,
                "expert_advisory_hash": None,
                "expert_advisory_json": None,
            },
            "revision": {
                "request_hash": created["request_hash"],
                "payload": created["payload"],
            },
        }
    )
    schema = json.loads(
        Path(
            "contracts/schemas/service/nex_eos/"
            "project_application_review_display.v2.schema.json"
        ).read_text(encoding="utf-8")
    )
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(display)
    assert display["schema_version"] == "eos_project_application_review_display.v2"
    assert display["parent_project_id"] == MOTHER
    assert display["nvt_project_id"] is None
    assert display["budget_intent"]["intent_hash"] == (
        admitted["budget_intent"]["intent_hash"]
    )


def test_service_ignores_browser_authority_targets_and_binds_budget_context(
    admission_runtime, monkeypatch
):
    _engine, factory, repository = admission_runtime
    _seed_active_book(factory)
    monkeypatch.setattr(
        repository,
        "resolve_application_defaults",
        lambda **_kwargs: {"company_id": COMPANY, "nvt_project_id": NVT},
    )

    class AuthorizationSource:
        @staticmethod
        def effective_authorization(*, tenant_id, subject_id):
            return {
                "active": True,
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "scopes": ["project:application:create"],
            }

    service = EosProjectApplicationService(
        repository,
        AuthorizationSource(),
        projects=object(),
    )
    created = service.create_draft(
        ProjectApplicationDraft(
            tenant_id=TENANT,
            application_id=str(uuid.uuid4()),
            purpose_type="D",
            applicant_subject_id="employee",
            name="Authority-bound child",
            project_owner_subject_id="browser-owner",
            project_manager_subject_id="manager",
            parent_project_id="22000000-0000-4000-8000-000000000001",
            nvt_project_id="22000000-0000-4000-8000-000000000002",
            company_id="22000000-0000-4000-8000-000000000003",
            start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31),
            budget_intent=_business_intent(),
        ),
        requester_subject_id="employee",
    )

    assert created["payload"]["project_owner_subject_id"] == "employee"
    assert created["payload"]["company_id"] == COMPANY
    assert created["payload"]["parent_project_id"] == MOTHER
    assert created["payload"]["nvt_project_id"] is None
    assert created["payload"]["budget_intent"]["context_kind"] == "CHILD_PROJECT"


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda value: value.update(context_kind="ANNUAL_MOTHER"), "authority-owned"),
        (lambda value: value.update(intent_hash="sha256:" + "0" * 64), "authority-owned"),
        (lambda value: value["account_lines"][0].update(account_code="9999"), "Company COA"),
        (lambda value: value["account_lines"][0].update(currency="USD"), "currency"),
    ],
)
def test_authority_and_coa_fail_closed(admission_runtime, mutation, message):
    _engine, _factory, repository = admission_runtime
    value = _business_intent()
    mutation(value)
    with pytest.raises(EosProjectApplicationError, match=message):
        repository.admit_budget_intent(
            tenant_id=TENANT,
            company_id=COMPANY,
            default_nvt_project_id=NVT,
            budget_intent=value,
        )


def test_non_active_or_incomplete_book_never_becomes_new_mother(admission_runtime):
    _engine, factory, repository = admission_runtime
    _seed_active_book(factory, state="CLOSING")
    with pytest.raises(EosProjectApplicationError, match="must be ACTIVE"):
        repository.admit_budget_intent(
            tenant_id=TENANT,
            company_id=COMPANY,
            default_nvt_project_id=NVT,
            budget_intent=_business_intent(mode="ROUGH"),
        )

    with factory.begin() as session:
        session.execute(
            update(EOS_BUDGET_BOOK_TABLE).values(
                state="ACTIVE", effective_until=date(2027, 6, 30)
            )
        )
    with pytest.raises(EosProjectApplicationError, match="does not cover"):
        repository.admit_budget_intent(
            tenant_id=TENANT,
            company_id=COMPANY,
            default_nvt_project_id=NVT,
            budget_intent=_business_intent(mode="ROUGH"),
        )
