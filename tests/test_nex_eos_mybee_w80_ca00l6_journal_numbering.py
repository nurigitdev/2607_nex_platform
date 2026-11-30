from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest
from nex_eos import (
    EOS_BUSINESS_OPERATION_TABLE,
    EOS_NUMBER_ISSUE_TABLE,
    EOS_SPEND_ALLOCATION_TABLE,
    EOS_SPEND_EVIDENCE_TABLE,
    EOS_SPEND_EXECUTION_TABLE,
    BusinessNumberProfileInput,
    EosBusinessNumberService,
    EosJournalPostingError,
    EosJournalPostingService,
    SqlAlchemyEosVoucherCandidateRepository,
    spend_evidence_set_hash,
)
from sqlalchemy import func, select, update
from test_nex_eos_mybee_voucher_candidate import (
    BUSINESS_OPERATION_ID,
    CALLER,
    CANDIDATE_ID,
    COMPANY_ID,
    ENVELOPE_ID,
    EVIDENCE_HASH,
    NOW,
    PAYLOAD_HASH,
    PROJECT_CODE,
    PROJECT_ID,
    TENANT,
    _candidate_input,
    _payload,
    _prepare_atomic_posting,
    _runtime,
)

EXECUTION_ID = "c6000000-0000-4000-8000-000000000001"
SPEND_EVIDENCE_ID = "c6000000-0000-4000-8000-000000000002"
SPEND_HASH = "sha256:" + "6" * 64


def _strict_runtime(*, engine=None, executed_amount: str = "10000.0000"):
    engine, sessions, _legacy, _command, _authorization = _runtime(engine=engine)
    numbers = EosBusinessNumberService(sessions, clock=lambda: NOW)
    numbers.register_profile(
        BusinessNumberProfileInput(
            tenant_id=TENANT,
            company_id=COMPANY_ID,
            tenant_code="VO00",
            entity_code="NVT0",
            business_timezone="Asia/Seoul",
        ),
        created_at=NOW,
    )
    evidence = {
        "tenant_id": TENANT,
        "evidence_id": SPEND_EVIDENCE_ID,
        "company_id": COMPANY_ID,
        "execution_id": EXECUTION_ID,
        "evidence_type": "TAX_INVOICE",
        "source_identity": "supplier-w80-ca00l6",
        "external_document_no": "INV-W80-L6-001",
        "issue_date": NOW.date(),
        "evidence_amount": Decimal("10000.0000"),
        "evidence_currency": "KRW",
        "object_ref": "obj_w80_ca00l6_000001",
        "storage_owner": "nex-ae-api",
        "object_version_ref": "version-001",
        "display_name": "invoice.pdf",
        "media_type": "application/pdf",
        "size_bytes": 321,
        "content_sha256": "8" * 64,
        "source_fingerprint": "sha256:" + "9" * 64,
        "evidence_hash": EVIDENCE_HASH,
        "created_by_subject_id": "employee-1001",
        "created_at": NOW,
    }
    with sessions.begin() as session:
        session.execute(
            EOS_BUSINESS_OPERATION_TABLE.insert().values(
                tenant_id=TENANT,
                business_operation_id=BUSINESS_OPERATION_ID,
                idempotency_key="w80-ca00l6-candidate",
                operation="FINANCE.VOUCHER_CANDIDATE.CREATE_V2",
                payload_hash="sha256:" + "5" * 64,
                commit_state="COMMITTED",
                result_json={},
                created_at=NOW,
                committed_at=NOW,
            )
        )
        session.execute(
            EOS_SPEND_EXECUTION_TABLE.insert().values(
                tenant_id=TENANT,
                execution_id=EXECUTION_ID,
                company_id=COMPANY_ID,
                envelope_id=ENVELOPE_ID,
                spend_execution_no="VO00-NVT0-SE-2026-000001",
                recorder_subject_id="employee-1001",
                state="EVIDENCE_READY",
                execution_date=NOW.date(),
                original_currency="KRW",
                executed_amount=Decimal(executed_amount),
                source_type="SUPPLIER_INVOICE",
                source_ref="supplier:invoice-w80-ca00l6",
                replay_key="w80-ca00l6-spend",
                approved_document_hash=PAYLOAD_HASH,
                project_set_hash="sha256:" + "a" * 64,
                semantic_hash=SPEND_HASH,
                authorization_hash="sha256:" + "b" * 64,
                version=3,
                created_at=NOW,
                updated_at=NOW,
                recorded_at=NOW,
                cancelled_at=None,
            )
        )
        session.execute(
            EOS_SPEND_ALLOCATION_TABLE.insert().values(
                tenant_id=TENANT,
                execution_id=EXECUTION_ID,
                project_id=PROJECT_ID,
                project_code=PROJECT_CODE,
                allocated_amount=Decimal(executed_amount),
                allocation_hash="sha256:" + "c" * 64,
            )
        )
        session.execute(EOS_SPEND_EVIDENCE_TABLE.insert().values(**evidence))
    repository = SqlAlchemyEosVoucherCandidateRepository(
        sessions,
        business_numbers=numbers,
        write_policy="SPEND_BOUND_NUMBERED",
        clock=lambda: NOW,
    )
    evidence_set = spend_evidence_set_hash(EXECUTION_ID, (evidence,))
    candidate = repository.create(
        replace(
            _candidate_input(),
            spend_execution_id=EXECUTION_ID,
            spend_execution_hash=SPEND_HASH,
            bound_execution_amount=Decimal("10000.0000"),
            evidence_set_hash=evidence_set,
        )
    )
    assert candidate["voucher_no"] == "VO00-NVT0-VC-2026-000001"
    return engine, sessions, repository, numbers


def test_strict_posting_requires_number_service() -> None:
    with pytest.raises(ValueError, match="write_policy"):
        EosJournalPostingService(
            session_factory=None,
            coordinator=None,
            validation_service=None,
            admission_service=None,
            journals=None,
            write_policy="invalid",
        )
    with pytest.raises(ValueError, match="business number"):
        EosJournalPostingService(
            session_factory=None,
            coordinator=None,
            validation_service=None,
            admission_service=None,
            journals=None,
            write_policy="SPEND_BOUND_NUMBERED",
        )


def test_atomic_posting_issues_journal_number_and_finalizes_execution() -> None:
    engine, sessions, repository, numbers = _strict_runtime()
    service, payload = _prepare_atomic_posting(
        sessions,
        repository,
        business_numbers=numbers,
        posting_write_policy="SPEND_BOUND_NUMBERED",
    )
    created = service.execute(CANDIDATE_ID, payload)
    replayed = service.execute(CANDIDATE_ID, payload)

    assert created["result"]["journal_no"] == "VO00-NVT0-JE-2026-000001"
    assert created["result"]["spend_execution_id"] == EXECUTION_ID
    assert created["result"]["spend_execution_state"] == "POSTED"
    assert replayed["result"] == created["result"]
    with sessions() as session:
        assert session.scalar(
            select(EOS_SPEND_EXECUTION_TABLE.c.state).where(
                EOS_SPEND_EXECUTION_TABLE.c.execution_id == EXECUTION_ID
            )
        ) == "POSTED"
        assert session.scalar(
            select(func.count())
            .select_from(EOS_NUMBER_ISSUE_TABLE)
            .where(EOS_NUMBER_ISSUE_TABLE.c.number_kind == "POSTED_JOURNAL")
        ) == 1
    engine.dispose()


def test_partial_posting_keeps_execution_voucher_linked() -> None:
    engine, sessions, repository, numbers = _strict_runtime(
        executed_amount="12000.0000"
    )
    service, payload = _prepare_atomic_posting(
        sessions,
        repository,
        business_numbers=numbers,
        posting_write_policy="SPEND_BOUND_NUMBERED",
    )
    created = service.execute(CANDIDATE_ID, payload)
    assert created["result"]["spend_execution_state"] == "VOUCHER_LINKED"
    with sessions() as session:
        assert session.scalar(
            select(EOS_SPEND_EXECUTION_TABLE.c.state).where(
                EOS_SPEND_EXECUTION_TABLE.c.execution_id == EXECUTION_ID
            )
        ) == "VOUCHER_LINKED"
    engine.dispose()


def test_strict_posting_rejects_legacy_candidate_without_spend_binding() -> None:
    engine, sessions, repository, command, _authorization = _runtime()
    command.execute(_payload(), caller=CALLER)
    numbers = EosBusinessNumberService(sessions, clock=lambda: NOW)
    numbers.register_profile(
        BusinessNumberProfileInput(
            tenant_id=TENANT,
            company_id=COMPANY_ID,
            tenant_code="VO00",
            entity_code="NVT0",
            business_timezone="Asia/Seoul",
        ),
        created_at=NOW,
    )
    service, payload = _prepare_atomic_posting(
        sessions,
        repository,
        business_numbers=numbers,
        posting_write_policy="SPEND_BOUND_NUMBERED",
    )
    with pytest.raises(EosJournalPostingError) as missing:
        service.execute(CANDIDATE_ID, payload)
    assert missing.value.error_code == "EOS_JOURNAL_SPEND_BINDING_REQUIRED"
    engine.dispose()


@pytest.mark.parametrize(
    ("mutation", "expected_code"),
    (
        ({"state": "CANCELLED"}, "EOS_JOURNAL_SPEND_EXECUTION_INVALID"),
        ({"executed_amount": Decimal("9000.0000")}, "EOS_JOURNAL_SPEND_AMOUNT_EXCEEDED"),
    ),
)
def test_strict_posting_rejects_invalid_or_overposted_execution(
    mutation, expected_code: str
) -> None:
    engine, sessions, repository, numbers = _strict_runtime()
    service, payload = _prepare_atomic_posting(
        sessions,
        repository,
        business_numbers=numbers,
        posting_write_policy="SPEND_BOUND_NUMBERED",
    )
    with sessions.begin() as session:
        session.execute(
            update(EOS_SPEND_EXECUTION_TABLE)
            .where(EOS_SPEND_EXECUTION_TABLE.c.execution_id == EXECUTION_ID)
            .values(**mutation)
        )
    with pytest.raises(EosJournalPostingError) as rejected:
        service.execute(CANDIDATE_ID, payload)
    assert rejected.value.error_code == expected_code
    engine.dispose()
