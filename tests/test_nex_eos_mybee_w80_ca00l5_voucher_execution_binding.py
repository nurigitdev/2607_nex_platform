from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from nex_eos import (
    EOS_SPEND_ALLOCATION_TABLE,
    EOS_SPEND_EVIDENCE_TABLE,
    EOS_SPEND_EXECUTION_TABLE,
    BusinessNumberProfileInput,
    EosCreateVoucherCandidateService,
    EosBusinessNumberService,
    EosVoucherAuthorizationClient,
    EosVoucherCandidateError,
    ParsedVoucherCandidateCreateCommand,
    SqlAlchemyEosVoucherCandidateRepository,
    SqlAlchemyEosBusinessTransactionCoordinator,
    VoucherCandidateInput,
    VoucherCandidateLineInput,
    VoucherCandidateRevisionInput,
    parse_create_voucher_candidate_command,
    spend_evidence_set_hash,
    voucher_candidate_payload_hash,
)
from run_migrations import load_migrations
from sqlalchemy import delete, select, update
from test_nex_eos_mybee_voucher_candidate import (
    ATTACHMENT_HASH,
    AuthorizationSource,
    BUSINESS_OPERATION_ID,
    CALLER,
    COMPANY_ID,
    CREDIT_ID,
    DEBIT_ID,
    DOCUMENT_HASH,
    ENVELOPE_ID,
    NOW,
    PAYLOAD_HASH,
    PROJECT_CODE,
    PROJECT_ID,
    TENANT,
    _payload,
    _runtime,
)

EXECUTION_ID = "c5000000-0000-4000-8000-000000000001"
SPEND_HASH = "sha256:" + "6" * 64
EVIDENCE_ID = "c5000000-0000-4000-8000-000000000002"
EVIDENCE_HASH = "sha256:" + "7" * 64
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def runtime():
    engine, sessions, _legacy, _service, _authorization = _runtime()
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
        "evidence_id": EVIDENCE_ID,
        "company_id": COMPANY_ID,
        "execution_id": EXECUTION_ID,
        "evidence_type": "TAX_INVOICE",
        "source_identity": "supplier-1001",
        "external_document_no": "INV-W80-L5-001",
        "issue_date": NOW.date(),
        "evidence_amount": Decimal("10000.0000"),
        "evidence_currency": "KRW",
        "object_ref": "obj_w80_ca00l5_000001",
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
                executed_amount=Decimal("10000.0000"),
                source_type="SUPPLIER_INVOICE",
                source_ref="supplier:invoice-001",
                replay_key="w80-ca00l5-spend-001",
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
                allocated_amount=Decimal("10000.0000"),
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
    yield sessions, repository, evidence
    engine.dispose()


def _lines(amount: str, *, evidence_hash: str = EVIDENCE_HASH):
    value = Decimal(amount)
    return (
        VoucherCandidateLineInput(
            account_id=DEBIT_ID,
            debit_original=value,
            credit_original=Decimal(0),
            source_record_line_ref=f"expense:{amount}:debit",
            evidence_hash=evidence_hash,
            description="Project expense",
        ),
        VoucherCandidateLineInput(
            account_id=CREDIT_ID,
            debit_original=Decimal(0),
            credit_original=value,
            source_record_line_ref=f"expense:{amount}:credit",
            evidence_hash=evidence_hash,
            description="Cash offset",
        ),
    )


def _candidate(
    evidence_set_hash: str,
    *,
    index: int = 1,
    amount: str = "6000.0000",
) -> VoucherCandidateInput:
    return VoucherCandidateInput(
        tenant_id=TENANT,
        candidate_id=f"c5000000-0000-4000-8001-{index:012d}",
        revision_id=f"c5000000-0000-4000-8002-{index:012d}",
        company_id=COMPANY_ID,
        project_id=PROJECT_ID,
        project_code=PROJECT_CODE,
        document_envelope_id=ENVELOPE_ID,
        approved_document_id="travel-proposal-2026-0001",
        document_revision=1,
        approved_document_hash=DOCUMENT_HASH,
        attachment_manifest_hash=ATTACHMENT_HASH,
        preparer_subject_id="employee-1001",
        source_kind="EXPENSE_CLAIM",
        source_record_ref=f"expense:w80-ca00l5:{index}",
        business_work_code="FL0004011",
        transaction_currency="KRW",
        recognition_date=date(2026, 11, 12),
        lines=_lines(amount),
        created_business_operation_id=(
            f"c5000000-0000-4000-8003-{index:012d}"
        ),
        spend_execution_id=EXECUTION_ID,
        spend_execution_hash=SPEND_HASH,
        bound_execution_amount=Decimal(amount),
        evidence_set_hash=evidence_set_hash,
    )


def test_spend_bound_command_serializes_transaction_result_before_commit(runtime) -> None:
    sessions, repository, evidence = runtime
    authorization = AuthorizationSource()
    ids = iter(
        (
            "c5000000-0000-4000-8100-000000000001",
            "c5000000-0000-4000-8100-000000000002",
        )
    )
    service = EosCreateVoucherCandidateService(
        coordinator=SqlAlchemyEosBusinessTransactionCoordinator(
            sessions,
            clock=lambda: NOW,
        ),
        candidates=repository,
        authorizer=EosVoucherAuthorizationClient(
            authorization,
            required_scope="finance:voucher-candidate:create",
            clock=lambda: NOW,
        ),
        id_factory=lambda: next(ids),
        clock=lambda: NOW,
    )
    evidence_set_hash = spend_evidence_set_hash(EXECUTION_ID, (evidence,))
    payload = _payload(
        schema_version="eos_voucher_candidate_create.v3",
        business_operation_id="c5000000-0000-4000-8100-000000000003",
        idempotency_key="w80-ca00m10a-spend-bound-candidate",
        spend_execution={
            "type": "eos.spend_execution",
            "id": EXECUTION_ID,
            "hash": SPEND_HASH,
            "bound_amount": "10000.0000",
            "evidence_set_hash": evidence_set_hash,
        },
    )
    payload["candidate"]["lines"][0]["evidence_hash"] = EVIDENCE_HASH
    payload["candidate"]["lines"][1]["evidence_hash"] = EVIDENCE_HASH
    payload["payload_hash"] = voucher_candidate_payload_hash(payload)

    created = service.execute(payload, caller=CALLER)
    replayed = service.execute(payload, caller=CALLER)

    assert created["business_operation_id"] != BUSINESS_OPERATION_ID
    assert created["spend_execution_ref"] == {
        "type": "eos.spend_execution",
        "id": EXECUTION_ID,
        "hash": SPEND_HASH,
        "bound_amount": "10000.0000",
        "evidence_set_hash": evidence_set_hash,
    }
    assert replayed["idempotency_disposition"] == "REPLAYED"
    assert replayed["spend_execution_ref"] == created["spend_execution_ref"]


def test_strict_policy_requires_number_service_and_spend_binding(runtime) -> None:
    sessions, repository, evidence = runtime
    with pytest.raises(ValueError, match="write_policy"):
        SqlAlchemyEosVoucherCandidateRepository(sessions, write_policy="unknown")
    with pytest.raises(ValueError, match="business number"):
        SqlAlchemyEosVoucherCandidateRepository(
            sessions, write_policy="SPEND_BOUND_NUMBERED"
        )
    evidence_hash = spend_evidence_set_hash(EXECUTION_ID, (evidence,))
    with pytest.raises(EosVoucherCandidateError) as missing:
        repository.create(
            replace(
                _candidate(evidence_hash),
                spend_execution_id=None,
                spend_execution_hash=None,
                bound_execution_amount=None,
                evidence_set_hash=None,
            )
        )
    assert missing.value.error_code == "EOS_VOUCHER_SPEND_BINDING_REQUIRED"


def test_spend_binding_rejects_missing_number_service_and_execution(runtime) -> None:
    sessions, repository, evidence = runtime
    evidence_set = spend_evidence_set_hash(EXECUTION_ID, (evidence,))
    compatibility = SqlAlchemyEosVoucherCandidateRepository(
        sessions,
        write_policy="LEGACY_COMPATIBILITY",
        clock=lambda: NOW,
    )
    with pytest.raises(EosVoucherCandidateError) as unavailable:
        compatibility.create(_candidate(evidence_set, index=11))
    assert unavailable.value.error_code == "EOS_VOUCHER_NUMBER_UNAVAILABLE"

    with pytest.raises(EosVoucherCandidateError) as missing:
        repository.create(
            replace(
                _candidate(evidence_set, index=12),
                spend_execution_id="c5000000-0000-4000-8999-000000000012",
            )
        )
    assert missing.value.error_code == "EOS_VOUCHER_SPEND_EXECUTION_NOT_FOUND"


def test_spend_binding_rejects_authority_project_and_amount_drift(runtime) -> None:
    sessions, repository, evidence = runtime
    evidence_set = spend_evidence_set_hash(EXECUTION_ID, (evidence,))
    with pytest.raises(EosVoucherCandidateError) as invalid_execution:
        repository.create(
            replace(
                _candidate(evidence_set, index=13),
                spend_execution_hash="sha256:" + "f" * 64,
            )
        )
    assert invalid_execution.value.error_code == "EOS_VOUCHER_SPEND_EXECUTION_INVALID"

    with pytest.raises(EosVoucherCandidateError) as amount_mismatch:
        repository.create(
            replace(
                _candidate(evidence_set, index=14),
                bound_execution_amount=Decimal("5999.0000"),
            )
        )
    assert amount_mismatch.value.error_code == "EOS_VOUCHER_SPEND_AMOUNT_MISMATCH"

    with sessions.begin() as session:
        session.execute(
            delete(EOS_SPEND_ALLOCATION_TABLE).where(
                EOS_SPEND_ALLOCATION_TABLE.c.execution_id == EXECUTION_ID
            )
        )
    with pytest.raises(EosVoucherCandidateError) as project_invalid:
        repository.create(_candidate(evidence_set, index=15))
    assert project_invalid.value.error_code == "EOS_VOUCHER_SPEND_PROJECT_INVALID"


def test_spend_binding_rejects_missing_or_unadmitted_evidence(runtime) -> None:
    sessions, repository, evidence = runtime
    evidence_set = spend_evidence_set_hash(EXECUTION_ID, (evidence,))
    with pytest.raises(EosVoucherCandidateError) as line_invalid:
        repository.create(
            replace(
                _candidate(evidence_set, index=16),
                lines=_lines("6000.0000", evidence_hash="sha256:" + "e" * 64),
            )
        )
    assert line_invalid.value.error_code == "EOS_VOUCHER_LINE_EVIDENCE_INVALID"

    with sessions.begin() as session:
        session.execute(
            delete(EOS_SPEND_EVIDENCE_TABLE).where(
                EOS_SPEND_EVIDENCE_TABLE.c.execution_id == EXECUTION_ID
            )
        )
    with pytest.raises(EosVoucherCandidateError) as evidence_required:
        repository.create(_candidate(evidence_set, index=17))
    assert evidence_required.value.error_code == "EOS_VOUCHER_SPEND_EVIDENCE_REQUIRED"


def test_spend_binding_fields_are_all_or_none_and_amount_is_positive(runtime) -> None:
    _sessions, repository, evidence = runtime
    evidence_set = spend_evidence_set_hash(EXECUTION_ID, (evidence,))
    with pytest.raises(EosVoucherCandidateError, match="supplied together"):
        repository.create(
            replace(_candidate(evidence_set, index=18), evidence_set_hash=None)
        )
    with pytest.raises(EosVoucherCandidateError, match="must be positive"):
        repository.create(
            replace(
                _candidate(evidence_set, index=19),
                bound_execution_amount=Decimal("0.0000"),
            )
        )


def test_numbered_candidate_binds_execution_and_preserves_revision(runtime) -> None:
    sessions, repository, evidence = runtime
    evidence_set = spend_evidence_set_hash(EXECUTION_ID, (evidence,))
    created = repository.create(_candidate(evidence_set))
    assert created["voucher_no"] == "VO00-NVT0-VC-2026-000001"
    assert created["spend_execution_id"] == EXECUTION_ID
    assert created["bound_execution_amount"] == Decimal("6000.0000")
    with sessions() as session:
        assert session.scalar(
            select(EOS_SPEND_EXECUTION_TABLE.c.state).where(
                EOS_SPEND_EXECUTION_TABLE.c.execution_id == EXECUTION_ID
            )
        ) == "VOUCHER_LINKED"

    revised = repository.append_draft_revision(
        VoucherCandidateRevisionInput(
            tenant_id=TENANT,
            candidate_id=created["candidate_id"],
            revision_id="c5000000-0000-4000-8004-000000000001",
            expected_candidate_version=1,
            expected_revision_no=1,
            expected_candidate_hash=created["revision"]["candidate_hash"],
            actor_subject_id="employee-1001",
            recognition_date=date(2026, 11, 13),
            lines=_lines("6000.0000"),
        )
    )
    assert revised["voucher_no"] == created["voucher_no"]
    assert revised["spend_execution_id"] == EXECUTION_ID

    with pytest.raises(EosVoucherCandidateError) as amount_drift:
        repository.append_draft_revision(
            VoucherCandidateRevisionInput(
                tenant_id=TENANT,
                candidate_id=created["candidate_id"],
                revision_id="c5000000-0000-4000-8004-000000000002",
                expected_candidate_version=2,
                expected_revision_no=2,
                expected_candidate_hash=revised["revision"]["candidate_hash"],
                actor_subject_id="employee-1001",
                lines=_lines("5999.0000"),
            )
        )
    assert amount_drift.value.error_code == "EOS_VOUCHER_SPEND_AMOUNT_MISMATCH"


def test_revision_revalidates_execution_and_line_evidence(runtime) -> None:
    sessions, repository, evidence = runtime
    evidence_set = spend_evidence_set_hash(EXECUTION_ID, (evidence,))
    created = repository.create(_candidate(evidence_set, index=21))

    with pytest.raises(EosVoucherCandidateError) as line_invalid:
        repository.append_draft_revision(
            VoucherCandidateRevisionInput(
                tenant_id=TENANT,
                candidate_id=created["candidate_id"],
                revision_id="c5000000-0000-4000-8021-000000000001",
                expected_candidate_version=1,
                expected_revision_no=1,
                expected_candidate_hash=created["revision"]["candidate_hash"],
                actor_subject_id="employee-1001",
                lines=_lines(
                    "6000.0000", evidence_hash="sha256:" + "e" * 64
                ),
            )
        )
    assert line_invalid.value.error_code == "EOS_VOUCHER_LINE_EVIDENCE_INVALID"

    with sessions.begin() as session:
        session.execute(
            update(EOS_SPEND_EXECUTION_TABLE)
            .where(EOS_SPEND_EXECUTION_TABLE.c.execution_id == EXECUTION_ID)
            .values(semantic_hash="sha256:" + "f" * 64)
        )
    with pytest.raises(EosVoucherCandidateError) as execution_invalid:
        repository.append_draft_revision(
            VoucherCandidateRevisionInput(
                tenant_id=TENANT,
                candidate_id=created["candidate_id"],
                revision_id="c5000000-0000-4000-8021-000000000002",
                expected_candidate_version=1,
                expected_revision_no=1,
                expected_candidate_hash=created["revision"]["candidate_hash"],
                actor_subject_id="employee-1001",
                lines=_lines("6000.0000"),
            )
        )
    assert execution_invalid.value.error_code == "EOS_VOUCHER_SPEND_EXECUTION_INVALID"


def test_revision_rejects_evidence_set_drift(runtime) -> None:
    sessions, repository, evidence = runtime
    evidence_set = spend_evidence_set_hash(EXECUTION_ID, (evidence,))
    created = repository.create(_candidate(evidence_set, index=22))
    with sessions.begin() as session:
        session.execute(
            update(EOS_SPEND_EVIDENCE_TABLE)
            .where(EOS_SPEND_EVIDENCE_TABLE.c.execution_id == EXECUTION_ID)
            .values(evidence_hash="sha256:" + "f" * 64)
        )
    with pytest.raises(EosVoucherCandidateError) as evidence_drift:
        repository.append_draft_revision(
            VoucherCandidateRevisionInput(
                tenant_id=TENANT,
                candidate_id=created["candidate_id"],
                revision_id="c5000000-0000-4000-8022-000000000001",
                expected_candidate_version=1,
                expected_revision_no=1,
                expected_candidate_hash=created["revision"]["candidate_hash"],
                actor_subject_id="employee-1001",
                lines=_lines("6000.0000"),
            )
        )
    assert evidence_drift.value.error_code == "EOS_VOUCHER_SPEND_EVIDENCE_DRIFT"


def test_partial_candidates_conserve_execution_and_reject_evidence_drift(runtime) -> None:
    _sessions, repository, evidence = runtime
    evidence_set = spend_evidence_set_hash(EXECUTION_ID, (evidence,))
    first = repository.create(_candidate(evidence_set))
    with pytest.raises(EosVoucherCandidateError) as evidence_drift:
        repository.create(
            replace(
                _candidate("sha256:" + "d" * 64, index=4, amount="1.0000"),
                lines=_lines("1.0000", evidence_hash="sha256:" + "e" * 64),
            )
        )
    assert evidence_drift.value.error_code == "EOS_VOUCHER_SPEND_EVIDENCE_DRIFT"

    second = repository.create(_candidate(evidence_set, index=2, amount="4000.0000"))
    assert first["voucher_no"].endswith("000001")
    assert second["voucher_no"].endswith("000002")

    with pytest.raises(EosVoucherCandidateError) as exceeded:
        repository.create(_candidate(evidence_set, index=3, amount="1.0000"))
    assert exceeded.value.error_code == "EOS_VOUCHER_SPEND_AMOUNT_EXCEEDED"


def test_v3_command_hash_is_spend_bound_and_v2_remains_readable(runtime) -> None:
    _sessions, _repository, evidence = runtime
    evidence_set = spend_evidence_set_hash(EXECUTION_ID, (evidence,))
    command = ParsedVoucherCandidateCreateCommand(
        tenant_id=TENANT,
        company_id=COMPANY_ID,
        business_operation_id="c5000000-0000-4000-8005-000000000001",
        idempotency_key="w80-ca00l5-command-001",
        payload_hash="sha256:" + "0" * 64,
        preparer_subject_id="employee-1001",
        project_id=PROJECT_ID,
        project_code=PROJECT_CODE,
        document_envelope_id=ENVELOPE_ID,
        approved_document_id="travel-proposal-2026-0001",
        document_revision=1,
        approved_document_hash=DOCUMENT_HASH,
        attachment_manifest_hash=ATTACHMENT_HASH,
        source_kind="EXPENSE_CLAIM",
        source_record_ref="expense:w80-ca00l5:command",
        business_work_code="FL0004011",
        transaction_currency="KRW",
        recognition_date=date(2026, 11, 12),
        lines=_lines("10000.0000"),
        trace={
            "trace_id": "trace-w80-ca00l5",
            "correlation_id": "correlation-w80-ca00l5",
            "causation_id": "causation-w80-ca00l5",
        },
        spend_execution_id=EXECUTION_ID,
        spend_execution_hash=SPEND_HASH,
        bound_execution_amount=Decimal("10000.0000"),
        evidence_set_hash=evidence_set,
    )
    payload = {
        **command.business_payload(),
        "business_operation_id": command.business_operation_id,
        "idempotency_key": command.idempotency_key,
        "payload_hash": voucher_candidate_payload_hash(command),
        "trace": command.trace,
    }
    parsed = parse_create_voucher_candidate_command(payload)
    assert parsed.spend_execution_id == EXECUTION_ID
    assert parsed.business_payload()["schema_version"].endswith(".v3")

    legacy = replace(
        command,
        spend_execution_id=None,
        spend_execution_hash=None,
        bound_execution_amount=None,
        evidence_set_hash=None,
    )
    legacy_payload = {
        **legacy.business_payload(),
        "business_operation_id": legacy.business_operation_id,
        "idempotency_key": legacy.idempotency_key,
        "payload_hash": voucher_candidate_payload_hash(legacy),
        "trace": legacy.trace,
    }
    assert parse_create_voucher_candidate_command(legacy_payload).spend_execution_id is None

    invalid_type = deepcopy(payload)
    invalid_type["spend_execution"]["type"] = "eos.invalid"
    with pytest.raises(Exception, match="spend_execution.type"):
        parse_create_voucher_candidate_command(invalid_type)

    nonpositive = deepcopy(payload)
    nonpositive["spend_execution"]["bound_amount"] = "0.0000"
    with pytest.raises(Exception, match="must be positive"):
        parse_create_voucher_candidate_command(nonpositive)

    unsupported = deepcopy(legacy_payload)
    unsupported["schema_version"] = "eos_voucher_candidate_create.v999"
    with pytest.raises(Exception, match="schema_version"):
        parse_create_voucher_candidate_command(unsupported)


def test_migration_is_additive_short_named_and_inventory_admitted() -> None:
    path = ROOT / "database/nex-eos/migrations/2558_eos_voucher_execution_binding.sql"
    sql = path.read_text(encoding="utf-8")
    assert "ALTER TABLE eos_voucher_candidate" in sql
    assert "eos_voucher_candidate_binding" not in sql
    assert "trg_eos_voucher_execution_binding" in sql
    assert "Voucher execution binding is immutable" in sql
    versions = [migration.version for migration in load_migrations("nex-eos")]
    assert versions.count("2558_eos_voucher_execution_binding") == 1
