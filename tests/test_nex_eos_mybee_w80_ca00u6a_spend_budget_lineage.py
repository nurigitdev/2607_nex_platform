from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from nex_eos import (
    EOS_ACCOUNT_TABLE,
    EOS_APPROVAL_POLICY_TABLE,
    EOS_APPROVED_DOCUMENT_TABLE,
    EOS_BUDGET_BOOK_TABLE,
    EOS_BUDGET_COMMITMENT_TABLE,
    EOS_BUDGET_TABLE,
    EOS_BUSINESS_OPERATION_TABLE,
    EOS_DOCUMENT_SIGNOFF_EVIDENCE_TABLE,
    EOS_PROJECT_BUDGET_BINDING_TABLE,
    EOS_PROJECT_TABLE,
    EOS_SCOPED_APPROVAL_CASE_TABLE,
    EOS_SCOPED_APPROVAL_DECISION_TABLE,
    EOS_SPEND_ALLOCATION_TABLE,
    EOS_SPEND_EXECUTION_TABLE,
    EosBudgetCommitmentError,
    EosBusinessOperationRequest,
    SqlAlchemyEosApprovedDocumentRepository,
    VoucherCandidateLineInput,
)
from sqlalchemy import delete, select, update
from test_nex_eos_mybee_w80_ca00s4_budget_approval import (
    CHILD,
    COMPANY,
    HASH,
    MOTHER,
    NOW,
    TENANT,
)
from test_nex_eos_mybee_w80_ca00s5_budget_commitment import _service_runtime

LIABILITY = "b6000000-0000-4000-8000-000000000001"
EXECUTION = "b6000000-0000-4000-8000-000000000002"
CANDIDATE = "b6000000-0000-4000-8000-000000000003"
ENVELOPE = "b6000000-0000-4000-8000-000000000004"
POLICY = "b6000000-0000-4000-8000-000000000005"
CASE = "b6000000-0000-4000-8000-000000000006"
EVIDENCE = "b6000000-0000-4000-8000-000000000007"
DOCUMENT_OPERATION = "b6000000-0000-4000-8000-000000000008"


def _seed_spend(runtime, *, amount: Decimal = Decimal("1000.0000")) -> None:
    with runtime.sessions.begin() as session:
        session.execute(
            EOS_BUSINESS_OPERATION_TABLE.insert().values(
                tenant_id=TENANT,
                business_operation_id=DOCUMENT_OPERATION,
                idempotency_key="w80-ca00u6a-approved-document",
                operation="APPROVE_BUSINESS_DOCUMENT",
                payload_hash=HASH,
                commit_state="COMMITTED",
                result_json={"envelope_id": ENVELOPE},
                created_at=NOW - timedelta(hours=2),
                committed_at=NOW - timedelta(hours=1),
            )
        )
        session.execute(
            EOS_APPROVAL_POLICY_TABLE.insert().values(
                tenant_id=TENANT,
                approval_policy_id=POLICY,
                policy_key="mybee.w80.ca00u6a.document",
                version=1,
                name="W80 CA00U.6A document approval",
                approval_domain="BUSINESS_FORMAL",
                risk_level="MEDIUM",
                minimum_amount=None,
                maximum_amount=None,
                project_id=CHILD,
                account_id=None,
                transaction_type="DOCUMENT_SIGNOFF",
                status="ACTIVE",
                effective_from=NOW - timedelta(days=2),
                effective_until=None,
                policy_hash=HASH,
                created_at=NOW - timedelta(days=2),
                updated_at=NOW - timedelta(days=2),
            )
        )
        session.execute(
            EOS_SCOPED_APPROVAL_CASE_TABLE.insert().values(
                tenant_id=TENANT,
                case_id=CASE,
                idempotency_key="w80-ca00u6a-scoped-case",
                company_id=COMPANY,
                purpose="DOCUMENT_SIGNOFF",
                scope_type="PROJECT",
                project_set_hash=HASH,
                subject_ref="mybee.proposal:w80-ca00u6a",
                subject_revision=1,
                subject_hash=HASH,
                requester_ref_type="oa.user",
                requester_id="employee-requester",
                approval_policy_id=POLICY,
                approval_policy_version=1,
                approval_policy_hash=HASH,
                oa_decision_ref="oa.authorization:w80-ca00u6a",
                authorization_revision_hash=HASH,
                authorization_checked_at=NOW - timedelta(days=1),
                state="APPROVED",
                active_stage_order=None,
                stage_count=1,
                target_role_ref="TEAM_LEAD",
                version=2,
                case_hash=HASH,
                created_business_operation_id=DOCUMENT_OPERATION,
                correlation_id="correlation-w80-ca00u6a",
                causation_id="causation-w80-ca00u6a",
                expires_at=NOW + timedelta(days=30),
                created_at=NOW - timedelta(days=1),
                updated_at=NOW - timedelta(hours=1),
                decided_at=NOW - timedelta(hours=1),
            )
        )
        session.execute(
            EOS_DOCUMENT_SIGNOFF_EVIDENCE_TABLE.insert().values(
                tenant_id=TENANT,
                case_id=CASE,
                evidence_id=EVIDENCE,
                company_id=COMPANY,
                envelope_id=ENVELOPE,
                context_hash=HASH,
                document_payload_hash=HASH,
                approver_subject_id="approver-2001",
                approval_policy_hash=HASH,
                wc_work_item_id="b6000000-0000-4000-8000-000000000009",
                wc_final_decision_id="b6000000-0000-4000-8000-000000000010",
                oa_authorization_revision_hash=HASH,
                decided_at=NOW - timedelta(hours=1),
                proof_hash=HASH,
                created_at=NOW - timedelta(hours=1),
            )
        )
        session.execute(
            EOS_APPROVED_DOCUMENT_TABLE.insert().values(
                tenant_id=TENANT,
                envelope_id=ENVELOPE,
                company_id=COMPANY,
                approved_document_id="w80-ca00u6a-proposal",
                document_revision=1,
                document_type="BUSINESS_PROPOSAL",
                work_code="FL0004011",
                document_content_hash=HASH,
                attachment_manifest_hash=HASH,
                business_approval_proof_id=None,
                scoped_document_evidence_id=EVIDENCE,
                business_proof_hash=HASH,
                approval_policy_id=POLICY,
                approval_policy_version=1,
                approval_policy_hash=HASH,
                scope_type="PROJECT",
                project_set_hash=HASH,
                allowed_project_ids=[CHILD],
                allowed_project_codes=["VO00O260002"],
                approved_amount=amount,
                approved_currency="KRW",
                tolerance_policy_hash=None,
                valid_from=NOW - timedelta(days=1),
                valid_until=NOW + timedelta(days=30),
                state="ACTIVE",
                approved_at=NOW - timedelta(days=1),
                approved_by_ref_type="oa.user",
                approved_by_id="approver-2001",
                source_work_item_ref="wc.approval:w80-ca00u6a",
                payload_hash=HASH,
                created_business_operation_id=DOCUMENT_OPERATION,
                created_at=NOW - timedelta(days=1),
            )
        )
        session.execute(
            EOS_ACCOUNT_TABLE.insert().values(
                tenant_id=TENANT,
                account_id=LIABILITY,
                account_code="21010001",
                name="Accrued payable",
                category="LIABILITY",
                account_type="TRADE_PAYABLE",
                status="ACTIVE",
                effective_from=date(2026, 1, 1),
                effective_until=None,
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.execute(
            EOS_SPEND_EXECUTION_TABLE.insert().values(
                tenant_id=TENANT,
                execution_id=EXECUTION,
                company_id=COMPANY,
                envelope_id=ENVELOPE,
                spend_execution_no="SE-VO00-2026-00000000001",
                recorder_subject_id="employee-requester",
                state="EVIDENCE_READY",
                execution_date=date(2026, 12, 11),
                original_currency="KRW",
                executed_amount=amount,
                source_type="CARD_PAYMENT",
                source_ref="expense:meal",
                replay_key="expense:meal:1",
                approved_document_hash=HASH,
                project_set_hash=HASH,
                semantic_hash=HASH,
                authorization_hash=HASH,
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
                execution_id=EXECUTION,
                project_id=CHILD,
                project_code="VO00O260002",
                allocated_amount=amount,
                allocation_hash=HASH,
            )
        )


def _lines(amount: str) -> tuple[VoucherCandidateLineInput, ...]:
    value = Decimal(amount)
    return (
        VoucherCandidateLineInput(
            account_id="b4000000-0000-4000-8000-000000000004",
            debit_original=value,
            credit_original=Decimal(0),
            source_record_line_ref="expense-line",
            description="Employee meal",
            evidence_hash=HASH,
        ),
        VoucherCandidateLineInput(
            account_id=LIABILITY,
            debit_original=Decimal(0),
            credit_original=value,
            source_record_line_ref="payable-line",
            description="Employee meal payable",
            evidence_hash=HASH,
        ),
    )


def _bind(service, *, operation_id: str, revision: int, lines, previous=()):
    request = EosBusinessOperationRequest(
        tenant_id=TENANT,
        business_operation_id=operation_id,
        idempotency_key=f"budget-lineage:{CANDIDATE}:{revision}",
        operation="FINANCE.VOUCHER_CANDIDATE.BIND_BUDGET",
        payload_hash="sha256:" + format(revision, "064x"),
        event_type="VOUCHER_CANDIDATE_REVISED",
    )

    def mutation(session):
        bound = service.bind_spend_expense_lines_in_session(
            session,
            tenant_id=TENANT,
            company_id=COMPANY,
            project_id=CHILD,
            project_code="VO00O260002",
            recognition_date=date(2026, 12, 11),
            currency="KRW",
            spend_execution_id=EXECUTION,
            candidate_id=CANDIDATE,
            revision_no=revision,
            lines=lines,
            business_operation_id=operation_id,
            authorization_revision_hash=HASH,
            previous_lines=previous,
            previous_recognition_date=(date(2026, 12, 11) if previous else None),
        )
        return {
            "business_result_ref": f"eos.voucher-candidate:{CANDIDATE}",
            "commitment_id": bound[0].budget_commitment_id,
        }

    return service._coordinator.execute(request, mutation)


def test_approved_envelope_recovers_complete_business_approver_lineage() -> None:
    runtime, _service, _activated = _service_runtime()
    _seed_spend(runtime)
    approvers = ("team-lead-2001", "group-lead-2001", "finance-consent-2001")
    with runtime.sessions.begin() as session:
        for stage_order, approver in enumerate(approvers, start=1):
            identity = uuid.uuid5(uuid.UUID(CASE), f"decision-{stage_order}")
            session.execute(
                EOS_SCOPED_APPROVAL_DECISION_TABLE.insert().values(
                    tenant_id=TENANT,
                    case_id=CASE,
                    stage_order=stage_order,
                    wc_work_item_id=str(
                        uuid.uuid5(identity, "work-item")
                    ),
                    wc_decision_id=str(uuid.uuid5(identity, "decision")),
                    wc_event_id=str(uuid.uuid5(identity, "event")),
                    wc_outbox_id=str(uuid.uuid5(identity, "outbox")),
                    decision="APPROVE",
                    decision_version=1,
                    decided_by=approver,
                    decision_comment=None,
                    wc_oa_decision_ref=f"oa-wc:{stage_order}",
                    wc_authorization_revision_hash=HASH,
                    oa_decision_ref=f"oa-eos:{stage_order}",
                    authorization_revision_hash=HASH,
                    authorization_checked_at=NOW,
                    decided_at=NOW,
                    decision_hash=HASH,
                    recorded_at=NOW,
                )
            )

    approver_subject_ids = SqlAlchemyEosApprovedDocumentRepository(
        runtime.sessions
    ).business_approver_subject_ids(
        tenant_id=TENANT,
        envelope_id=ENVELOPE,
    )

    assert approver_subject_ids == approvers


def _previous(lines, commitment_id: str):
    return (
        {
            "line_no": 1,
            "account_id": lines[0].account_id,
            "debit_original": lines[0].debit_original,
            "credit_original": lines[0].credit_original,
            "budget_commitment_id": commitment_id,
        },
        {
            "line_no": 2,
            "account_id": lines[1].account_id,
            "debit_original": lines[1].debit_original,
            "credit_original": lines[1].credit_original,
            "budget_commitment_id": None,
        },
    )


def _direct_bind(service, runtime, *, lines, **overrides):
    values = {
        "tenant_id": TENANT,
        "company_id": COMPANY,
        "project_id": CHILD,
        "project_code": "VO00O260002",
        "recognition_date": date(2026, 12, 11),
        "currency": "KRW",
        "spend_execution_id": EXECUTION,
        "candidate_id": CANDIDATE,
        "revision_no": 1,
        "lines": lines,
        "business_operation_id": "b6000000-0000-4000-8000-000000000051",
        "authorization_revision_hash": HASH,
    }
    values.update(overrides)
    with runtime.sessions.begin() as session:
        return service.bind_spend_expense_lines_in_session(session, **values)


def test_revision_releases_old_commitment_and_binds_latest_line() -> None:
    runtime, service, _activated = _service_runtime()
    _seed_spend(runtime)
    first_lines = _lines("400.0000")
    first = _bind(
        service,
        operation_id="b6000000-0000-4000-8000-000000000011",
        revision=1,
        lines=first_lines,
    )
    first_id = first.result["commitment_id"]

    second_lines = _lines("600.0000")
    second = _bind(
        service,
        operation_id="b6000000-0000-4000-8000-000000000012",
        revision=2,
        lines=second_lines,
        previous=_previous(first_lines, first_id),
    )
    second_id = second.result["commitment_id"]

    assert second_id != first_id
    with runtime.sessions() as session:
        rows = {
            str(row["commitment_id"]): row
            for row in session.execute(
                select(EOS_BUDGET_COMMITMENT_TABLE)
            ).mappings()
        }
    assert rows[first_id]["state"] == "RELEASED"
    assert rows[second_id]["state"] == "COMMITTED"
    assert Decimal(rows[second_id]["authorized_amount"]) == Decimal("600.0000")
    runtime.engine.dispose()


def test_unchanged_revision_reuses_commitment_and_replay_is_exact() -> None:
    runtime, service, _activated = _service_runtime()
    _seed_spend(runtime)
    lines = _lines("400.0000")
    first = _bind(
        service,
        operation_id="b6000000-0000-4000-8000-000000000021",
        revision=1,
        lines=lines,
    )
    first_id = first.result["commitment_id"]
    operation_id = "b6000000-0000-4000-8000-000000000022"
    second = _bind(
        service,
        operation_id=operation_id,
        revision=2,
        lines=lines,
        previous=_previous(lines, first_id),
    )
    replay = _bind(
        service,
        operation_id=operation_id,
        revision=2,
        lines=lines,
        previous=_previous(lines, first_id),
    )
    assert second.result["commitment_id"] == first_id
    assert replay.result == second.result
    assert replay.created is False
    with runtime.sessions() as session:
        assert session.execute(
            select(EOS_BUDGET_COMMITMENT_TABLE)
        ).mappings().all()[0]["state"] == "COMMITTED"
    runtime.engine.dispose()


def test_insufficient_rebind_rolls_back_release_and_cross_tenant_fails_closed() -> None:
    runtime, service, _activated = _service_runtime()
    _seed_spend(runtime, amount=Decimal("2000.0000"))
    lines = _lines("400.0000")
    first = _bind(
        service,
        operation_id="b6000000-0000-4000-8000-000000000031",
        revision=1,
        lines=lines,
    )
    first_id = first.result["commitment_id"]

    with pytest.raises(EosBudgetCommitmentError, match="exceeds"):
        _bind(
            service,
            operation_id="b6000000-0000-4000-8000-000000000032",
            revision=2,
            lines=_lines("1500.0000"),
            previous=_previous(lines, first_id),
        )
    with runtime.sessions() as session:
        row = session.execute(
            select(EOS_BUDGET_COMMITMENT_TABLE).where(
                EOS_BUDGET_COMMITMENT_TABLE.c.commitment_id == first_id
            )
        ).mappings().one()
        assert row["state"] == "COMMITTED"

    with runtime.sessions.begin() as session, pytest.raises(
        EosBudgetCommitmentError, match="not found"
    ):
        service.bind_spend_expense_lines_in_session(
            session,
            tenant_id="OTHER",
            company_id=COMPANY,
            project_id=CHILD,
            project_code="VO00O260002",
            recognition_date=date(2026, 12, 11),
            currency="KRW",
            spend_execution_id=EXECUTION,
            candidate_id=CANDIDATE,
            revision_no=1,
            lines=lines,
            business_operation_id="b6000000-0000-4000-8000-000000000033",
            authorization_revision_hash=HASH,
        )
    runtime.engine.dispose()


def test_no_active_book_passthrough_rejects_injected_commitment() -> None:
    runtime, service, _activated = _service_runtime()
    _seed_spend(runtime)
    lines = _lines("400.0000")
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_BUDGET_BOOK_TABLE).values(state="CLOSED")
        )
    assert _direct_bind(service, runtime, lines=lines) == lines
    injected = (
        replace(lines[0], budget_commitment_id=str(uuid.uuid4())),
        lines[1],
    )
    with pytest.raises(EosBudgetCommitmentError, match="without an ACTIVE Book"):
        _direct_bind(service, runtime, lines=injected)
    runtime.engine.dispose()


def test_nonexpense_and_invalid_expense_line_fail_closed() -> None:
    runtime, service, _activated = _service_runtime()
    _seed_spend(runtime)
    nonexpense = (
        VoucherCandidateLineInput(
            LIABILITY,
            Decimal("400.0000"),
            Decimal(0),
            "asset-debit",
            None,
            HASH,
        ),
        VoucherCandidateLineInput(
            LIABILITY,
            Decimal(0),
            Decimal("400.0000"),
            "asset-credit",
            None,
            HASH,
        ),
    )
    assert _direct_bind(service, runtime, lines=nonexpense) == nonexpense
    with pytest.raises(EosBudgetCommitmentError, match="Only EXPENSE"):
        _direct_bind(
            service,
            runtime,
            lines=(
                replace(
                    nonexpense[0], budget_commitment_id=str(uuid.uuid4())
                ),
                nonexpense[1],
            ),
        )
    mixed = _lines("400.0000")
    with pytest.raises(EosBudgetCommitmentError, match="Only EXPENSE"):
        _direct_bind(
            service,
            runtime,
            lines=(
                mixed[0],
                replace(mixed[1], budget_commitment_id=str(uuid.uuid4())),
            ),
        )
    with pytest.raises(EosBudgetCommitmentError, match="must be a debit"):
        _direct_bind(
            service,
            runtime,
            lines=(
                replace(
                    mixed[0],
                    debit_original=Decimal(0),
                    credit_original=Decimal("400.0000"),
                ),
                replace(
                    mixed[1],
                    debit_original=Decimal("400.0000"),
                    credit_original=Decimal(0),
                ),
            ),
        )
    runtime.engine.dispose()


def test_supplied_exact_commitment_is_admitted_but_mismatch_is_rejected() -> None:
    runtime, service, _activated = _service_runtime()
    _seed_spend(runtime)
    lines = _lines("400.0000")
    first = _bind(
        service,
        operation_id="b6000000-0000-4000-8000-000000000061",
        revision=1,
        lines=lines,
    )
    commitment_id = first.result["commitment_id"]
    supplied = (replace(lines[0], budget_commitment_id=commitment_id), lines[1])
    assert _direct_bind(service, runtime, lines=supplied)[0].budget_commitment_id == (
        commitment_id
    )
    with pytest.raises(EosBudgetCommitmentError, match="exactly match"):
        _direct_bind(
            service,
            runtime,
            lines=(
                replace(
                    lines[0],
                    debit_original=Decimal("399.0000"),
                    budget_commitment_id=commitment_id,
                ),
                replace(lines[1], credit_original=Decimal("399.0000")),
            ),
        )
    runtime.engine.dispose()


@pytest.mark.parametrize(
    ("column", "value"),
    (
        ("state", "RECORDED"),
        ("authorization_hash", None),
        ("original_currency", "USD"),
    ),
)
def test_stale_spend_authority_variants_fail_closed(column, value) -> None:
    runtime, service, _activated = _service_runtime()
    _seed_spend(runtime)
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_SPEND_EXECUTION_TABLE).values({column: value})
        )
    with pytest.raises(EosBudgetCommitmentError, match="stale or incompatible"):
        _direct_bind(service, runtime, lines=_lines("400.0000"))
    runtime.engine.dispose()


@pytest.mark.parametrize("failure_kind", ("missing", "allocation", "execution"))
def test_spend_amount_authority_variants_fail_closed(failure_kind) -> None:
    runtime, service, _activated = _service_runtime()
    _seed_spend(runtime)
    with runtime.sessions.begin() as session:
        if failure_kind == "missing":
            session.execute(delete(EOS_SPEND_ALLOCATION_TABLE))
        elif failure_kind == "allocation":
            session.execute(
                update(EOS_SPEND_ALLOCATION_TABLE).values(
                    allocated_amount=Decimal("100.0000")
                )
            )
        else:
            session.execute(
                update(EOS_SPEND_EXECUTION_TABLE).values(
                    executed_amount=Decimal("100.0000")
                )
            )
    with pytest.raises(EosBudgetCommitmentError, match="does not authorize"):
        _direct_bind(service, runtime, lines=_lines("400.0000"))
    runtime.engine.dispose()


def test_unknown_account_and_missing_budget_or_binding_fail_closed() -> None:
    for mutation, expected in (
        ("account", "inactive or unknown"),
        ("budget", "one latest Account Budget"),
        ("binding", "one latest Project Budget binding"),
    ):
        runtime, service, _activated = _service_runtime()
        _seed_spend(runtime)
        lines = _lines("400.0000")
        with runtime.sessions.begin() as session:
            if mutation == "account":
                lines = (
                    replace(lines[0], account_id=str(uuid.uuid4())),
                    lines[1],
                )
            elif mutation == "budget":
                session.execute(
                    update(EOS_BUDGET_TABLE).values(approved_currency="USD")
                )
            else:
                session.execute(delete(EOS_PROJECT_BUDGET_BINDING_TABLE))
        with pytest.raises(EosBudgetCommitmentError, match=expected):
            _direct_bind(service, runtime, lines=lines)
        runtime.engine.dispose()


def test_replaced_commitment_missing_or_terminal_fails_closed() -> None:
    runtime, service, _activated = _service_runtime()
    _seed_spend(runtime)
    missing = _previous(_lines("400.0000"), str(uuid.uuid4()))
    with runtime.sessions.begin() as session, pytest.raises(
        EosBudgetCommitmentError, match="was not found"
    ):
        service._release_replaced_commitments(
            session,
            tenant_id=TENANT,
            previous_lines=missing,
            reused_commitment_ids=set(),
            authorization_revision_hash=HASH,
        )

    first = _bind(
        service,
        operation_id="b6000000-0000-4000-8000-000000000071",
        revision=1,
        lines=_lines("400.0000"),
    )
    identity = first.result["commitment_id"]
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_BUDGET_COMMITMENT_TABLE)
            .where(EOS_BUDGET_COMMITMENT_TABLE.c.commitment_id == identity)
            .values(state="CONSUMED", consumed_amount=Decimal("400.0000"))
        )
    with runtime.sessions.begin() as session, pytest.raises(
        EosBudgetCommitmentError, match="not replaceable"
    ):
        service._release_replaced_commitments(
            session,
            tenant_id=TENANT,
            previous_lines=_previous(_lines("400.0000"), identity),
            reused_commitment_ids=set(),
            authorization_revision_hash=HASH,
        )
    runtime.engine.dispose()


def test_missing_exact_commitment_and_invalid_boundary_inputs_are_rejected() -> None:
    runtime, service, _activated = _service_runtime()
    _seed_spend(runtime)
    with runtime.sessions.begin() as session:
        book = service._resolve_active_book(
            session,
            tenant_id=TENANT,
            company_id=COMPANY,
            recognition_date=date(2026, 12, 11),
        )
        assert book is not None
        with pytest.raises(EosBudgetCommitmentError, match="was not found"):
            service._require_exact_committed_line(
                session,
                tenant_id=TENANT,
                commitment_id=str(uuid.uuid4()),
                company_id=COMPANY,
                project_id=CHILD,
                account_id="b4000000-0000-4000-8000-000000000004",
                currency="KRW",
                amount=Decimal("400.0000"),
                book=book,
            )
    with pytest.raises(EosBudgetCommitmentError, match="must be a date"):
        _direct_bind(
            service,
            runtime,
            lines=_lines("400.0000"),
            recognition_date=NOW,
        )
    with pytest.raises(EosBudgetCommitmentError, match="1..128"):
        _direct_bind(
            service,
            runtime,
            lines=_lines("400.0000"),
            authorization_revision_hash="",
        )
    runtime.engine.dispose()


def test_missing_outside_and_mother_project_authorities_are_rejected() -> None:
    runtime, service, _activated = _service_runtime()
    _seed_spend(runtime)
    with runtime.sessions.begin() as session:
        book = service._resolve_active_book(
            session,
            tenant_id=TENANT,
            company_id=COMPANY,
            recognition_date=date(2026, 12, 11),
        )
        assert book is not None
        with pytest.raises(EosBudgetCommitmentError, match="Project was not found"):
            service._resolve_latest_authority(
                session,
                tenant_id=TENANT,
                company_id=COMPANY,
                project_id=str(uuid.uuid4()),
                project_code="VO00O260099",
                account_id="b4000000-0000-4000-8000-000000000004",
                account_code="61010001",
                currency="KRW",
                recognition_date=date(2026, 12, 11),
                book=book,
            )
        session.execute(
            update(EOS_SPEND_ALLOCATION_TABLE)
            .values(project_id=MOTHER, project_code="VO00O260001")
        )
    with pytest.raises(EosBudgetCommitmentError, match="CHILD_ONLY"):
        _direct_bind(
            service,
            runtime,
            lines=_lines("400.0000"),
            project_id=MOTHER,
            project_code="VO00O260001",
        )

    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_SPEND_ALLOCATION_TABLE)
            .values(project_id=CHILD, project_code="VO00O260002")
        )
        session.execute(
            update(EOS_PROJECT_TABLE)
            .where(EOS_PROJECT_TABLE.c.project_id == CHILD)
            .values(parent_project_id=CHILD)
        )
    with pytest.raises(EosBudgetCommitmentError, match="outside the annual book"):
        _direct_bind(service, runtime, lines=_lines("400.0000"))
    runtime.engine.dispose()


def test_mother_direct_policy_uses_only_latest_budget_and_binding_versions() -> None:
    runtime, service, _activated = _service_runtime()
    _seed_spend(runtime)
    with runtime.sessions.begin() as session:
        budget = dict(session.execute(select(EOS_BUDGET_TABLE)).mappings().one())
        binding = dict(
            session.execute(select(EOS_PROJECT_BUDGET_BINDING_TABLE))
            .mappings()
            .one()
        )
        session.execute(
            update(EOS_BUDGET_BOOK_TABLE).values(
                posting_policy="MOTHER_AND_CHILD"
            )
        )
        session.execute(
            update(EOS_SPEND_ALLOCATION_TABLE).values(
                project_id=MOTHER,
                project_code="VO00O260001",
            )
        )
        operation_ids = (
            "b6000000-0000-4000-8000-000000000082",
            "b6000000-0000-4000-8000-000000000083",
            "b6000000-0000-4000-8000-000000000084",
        )
        for index, operation_id in enumerate(operation_ids, start=1):
            session.execute(
                EOS_BUSINESS_OPERATION_TABLE.insert().values(
                    tenant_id=TENANT,
                    business_operation_id=operation_id,
                    idempotency_key=f"w80-ca00u6a-versioned-authority:{index}",
                    operation="FINANCE.BUDGET.AUTHORITY.VERSION",
                    payload_hash="sha256:" + format(100 + index, "064x"),
                    commit_state="COMMITTED",
                    result_json={"version": index},
                    created_at=NOW,
                    committed_at=NOW,
                )
            )
        session.execute(
            EOS_BUDGET_TABLE.insert().values(
                **{
                    **budget,
                    "budget_version": int(budget["budget_version"]) + 1,
                    "approved_functional_amount": Decimal("1000.0000"),
                    "source_ref": "w80-ca00u6a:budget:v2",
                    "source_hash": "sha256:" + format(201, "064x"),
                    "budget_hash": "sha256:" + format(202, "064x"),
                    "business_operation_id": operation_ids[0],
                }
            )
        )
        mother_binding_id = "b6000000-0000-4000-8000-000000000081"
        for version, amount in ((1, Decimal("500.0000")), (2, Decimal("1000.0000"))):
            session.execute(
                EOS_PROJECT_BUDGET_BINDING_TABLE.insert().values(
                    **{
                        **binding,
                        "binding_id": mother_binding_id,
                        "binding_version": version,
                        "project_id": MOTHER,
                        "project_code": "VO00O260001",
                        "budget_version": int(budget["budget_version"]) + 1,
                        "allocation_limit_amount": amount,
                        "approved_work_set_revision": None,
                        "authority_basis_kind": "PROJECT_COMMITTEE_INITIAL",
                        "authority_basis_ref": f"w80-ca00u6a:mother:v{version}",
                        "authority_basis_hash": "sha256:"
                        + format(210 + version, "064x"),
                        "binding_hash": "sha256:"
                        + format(220 + version, "064x"),
                        "business_operation_id": operation_ids[version],
                    }
                )
            )

    bound = _direct_bind(
        service,
        runtime,
        lines=_lines("400.0000"),
        project_id=MOTHER,
        project_code="VO00O260001",
    )
    assert bound[0].budget_commitment_id
    with runtime.sessions() as session:
        commitment = session.execute(
            select(EOS_BUDGET_COMMITMENT_TABLE).where(
                EOS_BUDGET_COMMITMENT_TABLE.c.commitment_id
                == bound[0].budget_commitment_id
            )
        ).mappings().one()
    assert commitment["budget_version"] == int(budget["budget_version"]) + 1
    assert commitment["binding_id"] == mother_binding_id
    assert commitment["binding_version"] == 2
    runtime.engine.dispose()
