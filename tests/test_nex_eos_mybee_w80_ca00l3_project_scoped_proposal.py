from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from nex_eos import (
    EOS_BUSINESS_PROPOSAL_REVISION_TABLE,
    EOS_BUSINESS_PROPOSAL_TABLE,
    EOS_LEGAL_ENTITY_TABLE,
    EOS_NUMBER_COUNTER_TABLE,
    EOS_NUMBER_ENTITY_TABLE,
    EOS_NUMBER_ISSUE_TABLE,
    EOS_NUMBER_TENANT_TABLE,
    EOS_NVT_PROJECT_TABLE,
    EOS_PROJECT_COMPANY_BINDING_TABLE,
    EOS_PROJECT_TABLE,
    BusinessNumberProfileInput,
    BusinessProposalRevisionInput,
    EosBusinessNumberService,
    EosBusinessProposalError,
    SqlAlchemyEosBusinessProposalRepository,
    create_eos_app,
)
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
TENANT = "VO00"
COMPANY = "c3000000-0000-4000-8000-000000000001"
REQUESTER = "employee-1001"
PROJECT_A = "d3000000-0000-4000-8000-000000000002"
PROJECT_B = "d3000000-0000-4000-8000-000000000001"
PROJECT_CODE_A = "VO00D260002"
PROJECT_CODE_B = "VO00D260001"
NVT = "d3000000-0000-4000-8000-000000000010"
NOW = datetime(2026, 11, 30, 1, 2, 3, tzinfo=UTC)


@pytest.fixture()
def runtime():
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    for table in (
        EOS_LEGAL_ENTITY_TABLE,
        EOS_NVT_PROJECT_TABLE,
        EOS_PROJECT_TABLE,
        EOS_PROJECT_COMPANY_BINDING_TABLE,
        EOS_NUMBER_TENANT_TABLE,
        EOS_NUMBER_ENTITY_TABLE,
        EOS_NUMBER_COUNTER_TABLE,
        EOS_NUMBER_ISSUE_TABLE,
        EOS_BUSINESS_PROPOSAL_TABLE,
        EOS_BUSINESS_PROPOSAL_REVISION_TABLE,
    ):
        table.create(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory.begin() as session:
        session.execute(
            EOS_LEGAL_ENTITY_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY,
                company_code="NVT",
                name="NVT Company",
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
            EOS_NVT_PROJECT_TABLE.insert().values(
                tenant_id=TENANT,
                nvt_project_id=NVT,
                nvt_project_code="NVT-PROJECT",
                name="NVT Root",
                status="ACTIVE",
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        for index, (project_id, project_code) in enumerate(
            ((PROJECT_A, PROJECT_CODE_A), (PROJECT_B, PROJECT_CODE_B)), start=1
        ):
            session.execute(
                EOS_PROJECT_TABLE.insert().values(
                    tenant_id=TENANT,
                    project_id=project_id,
                    project_code=project_code,
                    project_request_code=f"VO00R26000{index}",
                    purpose_type="D",
                    origin="APPROVED_APPLICATION",
                    approval_evidence_ref=f"eos.approval:w80-l3-{index}",
                    approval_evidence_hash="sha256:" + str(index) * 64,
                    project_owner_subject_id="employee-owner",
                    project_manager_subject_id="employee-pm",
                    agent_sync_state="IN_SYNC",
                    authorization_sync_state="IN_SYNC",
                    authorization_version=1,
                    name=f"Project {index}",
                    parent_project_id=None,
                    nvt_project_id=NVT,
                    hierarchy_depth=1,
                    status="ACTIVE",
                    start_date=date(2026, 1, 1),
                    end_date=None,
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
                    approved_proof_hash="sha256:" + "a" * 64,
                    state="APPROVED",
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
    numbers = EosBusinessNumberService(factory, clock=lambda: NOW)
    numbers.register_profile(
        BusinessNumberProfileInput(
            tenant_id=TENANT,
            company_id=COMPANY,
            tenant_code="VO00",
            entity_code="NVT0",
            business_timezone="Asia/Seoul",
        ),
        created_at=NOW,
    )
    repository = SqlAlchemyEosBusinessProposalRepository(
        factory,
        business_numbers=numbers,
        write_policy="PROJECT_SCOPED_NUMBERED",
    )
    yield factory, repository
    engine.dispose()


def _draft(**overrides) -> BusinessProposalRevisionInput:
    values = {
        "tenant_id": TENANT,
        "proposal_id": "e3000000-0000-4000-8000-000000000001",
        "revision_id": "e3000000-0000-4000-8000-000000000011",
        "company_id": COMPANY,
        "requester_subject_id": REQUESTER,
        "document_type": "EXPENSE_PROPOSAL",
        "work_code": "FL0000001",
        "title": "외부 인건비 품의",
        "purpose": "프로젝트 비용 사전 승인",
        "business_justification": "외부 인력 투입이 필요합니다.",
        "transaction_type": "EXTERNAL_LABOR",
        "requested_amount": Decimal("100000.0000"),
        "original_currency": "KRW",
        "valid_from": NOW,
        "scope_type": "PROJECT",
        "project_ids": (PROJECT_A,),
        "project_codes": (PROJECT_CODE_A,),
    }
    values.update(overrides)
    return BusinessProposalRevisionInput(**values)


def test_strict_policy_requires_number_service() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    factory = sessionmaker(engine)
    with pytest.raises(ValueError, match="business number service"):
        SqlAlchemyEosBusinessProposalRepository(
            factory, write_policy="PROJECT_SCOPED_NUMBERED"
        )
    with pytest.raises(ValueError, match="write_policy"):
        SqlAlchemyEosBusinessProposalRepository(factory, write_policy="UNKNOWN")
    engine.dispose()


def test_installed_eos_composition_activates_the_strict_write_policy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")

    class Runtime:
        session_factory = sessionmaker(engine, expire_on_commit=False)

        @staticmethod
        def dispose() -> None:
            engine.dispose()

    from nex_eos import dependencies

    monkeypatch.setattr(
        dependencies,
        "build_eos_database_runtime",
        lambda **_kwargs: Runtime(),
    )
    app = create_eos_app(
        environ={
            "NEX_EOS_SERVICE_ID": "nex-eos",
            "NEX_PROFILE": "test",
            "NEX_VERSION": "w80-ca00l3",
            "NEX_BUILD_SHA": "w80ca00l3",
            "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "TEST_MOCK",
            "NEX_EOS_DATABASE_URL": "sqlite+pysqlite:///:memory:",
        }
    )

    assert isinstance(app.state.eos_business_numbers, EosBusinessNumberService)
    assert app.state.eos_business_proposals.write_policy == "PROJECT_SCOPED_NUMBERED"
    app.state.eos_database_runtime.dispose()


def test_strict_create_issues_stable_proposal_number_and_exact_replay(runtime) -> None:
    factory, repository = runtime
    created = repository.create_draft(_draft(), created_at=NOW)
    replay = repository.create_draft(
        replace(_draft(), revision_id=str(uuid.uuid4())), created_at=NOW
    )

    assert repository.write_policy == "PROJECT_SCOPED_NUMBERED"
    assert created == replay
    assert created["proposal_no"] == "VO00-NVT0-BP-2026-000001"
    assert repository.get_by_number(
        tenant_id=TENANT,
        proposal_no=created["proposal_no"],
        requester_subject_id=REQUESTER,
    ) == created
    assert (
        repository.get_by_number(
            tenant_id=TENANT,
            proposal_no=created["proposal_no"],
            requester_subject_id="employee-other",
        )
        is None
    )
    revised = repository.revise_draft(
        replace(
            _draft(),
            revision_id=str(uuid.uuid4()),
            title="외부 인건비 품의 수정",
        ),
        expected_version=1,
        expected_revision=1,
        actor_subject_id=REQUESTER,
    )
    assert revised["proposal_no"] == created["proposal_no"]
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(EOS_NUMBER_ISSUE_TABLE)) == 1


def test_company_scope_and_invalid_project_authority_leave_no_residue(runtime) -> None:
    factory, repository = runtime
    with pytest.raises(EosBusinessProposalError) as company_scope:
        repository.create_draft(
            _draft(scope_type="COMPANY", project_ids=(), project_codes=()),
            created_at=NOW,
        )
    assert company_scope.value.error_code == "BUSINESS_PROPOSAL_PROJECT_SCOPE_REQUIRED"

    with pytest.raises(EosBusinessProposalError) as mismatched:
        repository.create_draft(
            _draft(project_ids=(PROJECT_A,), project_codes=(PROJECT_CODE_B,)),
            created_at=NOW,
        )
    assert mismatched.value.error_code == "BUSINESS_PROPOSAL_PROJECT_AUTHORITY_INVALID"
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(EOS_BUSINESS_PROPOSAL_TABLE)) == 0
        assert session.scalar(select(func.count()).select_from(EOS_NUMBER_ISSUE_TABLE)) == 0


def test_inactive_project_and_expired_binding_fail_closed(runtime) -> None:
    factory, repository = runtime
    with factory.begin() as session:
        session.execute(
            update(EOS_PROJECT_TABLE)
            .where(EOS_PROJECT_TABLE.c.project_id == PROJECT_A)
            .values(status="INACTIVE")
        )
    with pytest.raises(EosBusinessProposalError, match="binding is invalid"):
        repository.create_draft(_draft(), created_at=NOW)

    with factory.begin() as session:
        session.execute(
            update(EOS_PROJECT_TABLE)
            .where(EOS_PROJECT_TABLE.c.project_id == PROJECT_A)
            .values(status="ACTIVE")
        )
        session.execute(
            update(EOS_PROJECT_COMPANY_BINDING_TABLE)
            .where(EOS_PROJECT_COMPANY_BINDING_TABLE.c.project_id == PROJECT_A)
            .values(valid_until=date(2026, 1, 2))
        )
    with pytest.raises(EosBusinessProposalError, match="binding is invalid"):
        repository.create_draft(_draft(), created_at=NOW)


def test_project_set_preserves_id_code_pairs_in_canonical_code_order(runtime) -> None:
    _factory, repository = runtime
    created = repository.create_draft(
        _draft(
            scope_type="PROJECT_SET",
            project_ids=(PROJECT_A, PROJECT_B),
            project_codes=(PROJECT_CODE_A, PROJECT_CODE_B),
        ),
        created_at=NOW,
    )

    assert created["current_revision"]["project_codes"] == [
        PROJECT_CODE_B,
        PROJECT_CODE_A,
    ]
    assert created["current_revision"]["project_ids"] == [PROJECT_B, PROJECT_A]


def test_profile_missing_rolls_back_proposal_aggregate(runtime) -> None:
    factory, _repository = runtime
    missing_numbers = EosBusinessNumberService(factory, clock=lambda: NOW)
    repository = SqlAlchemyEosBusinessProposalRepository(
        factory,
        business_numbers=missing_numbers,
        write_policy="PROJECT_SCOPED_NUMBERED",
    )
    with factory.begin() as session:
        session.execute(EOS_NUMBER_ISSUE_TABLE.delete())
        session.execute(EOS_NUMBER_COUNTER_TABLE.delete())
        session.execute(EOS_NUMBER_ENTITY_TABLE.delete())
        session.execute(EOS_NUMBER_TENANT_TABLE.delete())

    with pytest.raises(EosBusinessProposalError) as rejected:
        repository.create_draft(_draft(), created_at=NOW)
    assert rejected.value.error_code == "BUSINESS_PROPOSAL_NUMBER_REJECTED"
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(EOS_BUSINESS_PROPOSAL_TABLE)) == 0


def test_migration_adds_nullable_historical_number_and_immutable_guard() -> None:
    source = (
        ROOT / "database/nex-eos/migrations/2556_eos_business_proposal_number.sql"
    ).read_text(encoding="utf-8")
    assert "ADD COLUMN IF NOT EXISTS proposal_no VARCHAR(24) NULL" in source
    assert "ux_eos_business_proposal_no" in source
    assert "trg_eos_business_proposal_number_immutable" in source
    assert "2556_eos_business_proposal_number" in source
