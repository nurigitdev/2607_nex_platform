from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from nex_eos.accounting_account_corrections import (
    EOS_ACCOUNTING_ACCOUNT_CORRECTION_OPERATION,
    EosAccountingAccountCorrectionService,
    accounting_account_correction_payload_hash,
    parse_accounting_account_correction,
)
from nex_eos.accounts import EosAccountError
from nex_eos.authorization import EosAuthorizationError
from nex_eos.business_transactions import (
    EosBusinessOperationError,
    EosBusinessTransactionResult,
)
from nex_eos.voucher_candidates import EosVoucherCandidateError
from nex_eos.voucher_candidate_commands import EosVoucherCandidateCommandError
from nex_eos.voucher_commands import EosServiceCaller

TENANT = "tenant-ca00n"
CANDIDATE_ID = "10000000-0000-4000-8000-000000000001"
OPERATION_ID = "10000000-0000-4000-8000-000000000002"
RETURN_EVENT_ID = "10000000-0000-4000-8000-000000000003"
REVISION_ID = "10000000-0000-4000-8000-000000000004"
NEW_REVISION_ID = "10000000-0000-4000-8000-000000000005"
PROJECT_ID = "10000000-0000-4000-8000-000000000006"
DEBIT_ACCOUNT_ID = "10000000-0000-4000-8000-000000000007"
CREDIT_ACCOUNT_ID = "10000000-0000-4000-8000-000000000008"
NEW_ACCOUNT_ID = "10000000-0000-4000-8000-000000000009"
CANDIDATE_HASH = "sha256:" + "a" * 64
NEW_CANDIDATE_HASH = "sha256:" + "b" * 64
EVIDENCE_HASH = "sha256:" + "c" * 64
NOW = datetime(2026, 12, 3, 1, 2, 3, tzinfo=UTC)
CALLER = EosServiceCaller("nex-ae-api", "nex-eos", ("service:call",))


def _candidate(*, state: str = "RETURNED_FOR_CORRECTION") -> dict:
    return {
        "tenant_id": TENANT,
        "candidate_id": CANDIDATE_ID,
        "project_id": PROJECT_ID,
        "project_code": "VO00D260001",
        "recognition_date": date(2026, 12, 3),
        "state": state,
        "version": 3,
        "current_revision_no": 1,
        "revision": {
            "revision_id": REVISION_ID,
            "revision_no": 1,
            "candidate_hash": CANDIDATE_HASH,
        },
        "lines": [
            {
                "line_no": 1,
                "account_id": DEBIT_ACCOUNT_ID,
                "debit_original": Decimal("125000.0000"),
                "credit_original": Decimal("0.0000"),
                "source_record_line_ref": "expense-line-1",
                "description": "External labor",
                "evidence_hash": EVIDENCE_HASH,
            },
            {
                "line_no": 2,
                "account_id": CREDIT_ACCOUNT_ID,
                "debit_original": Decimal("0.0000"),
                "credit_original": Decimal("125000.0000"),
                "source_record_line_ref": "expense-line-2",
                "description": "Accounts payable",
                "evidence_hash": EVIDENCE_HASH,
            },
        ],
    }


def _payload(**overrides) -> dict:
    payload = {
        "schema_version": "eos_accounting_account_correction.v1",
        "tenant_id": TENANT,
        "business_operation_id": OPERATION_ID,
        "idempotency_key": "ca00n-account-correction-1",
        "payload_hash": "sha256:" + "0" * 64,
        "actor_subject_id": "accounting-approver",
        "candidate_ref": {
            "type": "eos.voucher_candidate",
            "id": CANDIDATE_ID,
            "expected_version": 3,
            "expected_revision_no": 1,
            "expected_hash": CANDIDATE_HASH,
        },
        "return_event_ref": {
            "type": "eos.candidate_review_event",
            "id": RETURN_EVENT_ID,
        },
        "account_replacements": [
            {"line_no": 1, "account_code": "520100"}
        ],
        "trace": {
            "trace_id": "trace-ca00n",
            "correlation_id": "correlation-ca00n",
            "causation_id": "causation-ca00n",
        },
    }
    payload.update(overrides)
    payload["payload_hash"] = accounting_account_correction_payload_hash(payload)
    return payload


class Coordinator:
    def __init__(self):
        self.request = None

    def execute(self, request, mutation):
        self.request = request
        result = dict(mutation(object()))
        return EosBusinessTransactionResult(
            created=True,
            tenant_id=request.tenant_id,
            business_operation_id=request.business_operation_id,
            idempotency_key=request.idempotency_key,
            operation=request.operation,
            payload_hash=request.payload_hash,
            commit_state="COMMITTED",
            result=result,
            outbox_id="10000000-0000-4000-8000-000000000010",
            event_id="10000000-0000-4000-8000-000000000011",
            event_type=request.event_type,
            event_payload_hash="sha256:" + "d" * 64,
        )


class Candidates:
    def __init__(self, current=None):
        self.current = current or _candidate()
        self.revision_input = None

    def get(self, *, tenant_id, candidate_id):
        assert (tenant_id, candidate_id) == (TENANT, CANDIDATE_ID)
        return self.current

    def append_revision_in_session(self, _session, value):
        self.revision_input = value
        return {
            **self.current,
            "state": "DRAFT",
            "version": 4,
            "current_revision_no": 2,
            "revision": {
                "revision_id": NEW_REVISION_ID,
                "revision_no": 2,
                "candidate_hash": NEW_CANDIDATE_HASH,
            },
        }


class Reviews:
    def __init__(self, *, actor="accounting-approver", kind="RETURN"):
        self.actor = actor
        self.kind = kind

    def require_return_event_in_session(self, _session, **kwargs):
        assert kwargs == {
            "tenant_id": TENANT,
            "candidate_id": CANDIDATE_ID,
            "candidate_revision": 1,
            "event_id": RETURN_EVENT_ID,
        }
        return {
            "event_id": RETURN_EVENT_ID,
            "transition_kind": self.kind,
            "actor_subject_id": self.actor,
            "reason": "Use the approved K-IFRS expense account.",
        }


class Accounts:
    def __init__(self, *, account_id=NEW_ACCOUNT_ID):
        self.account_id = account_id

    def get_effective_account_by_code(self, **kwargs):
        assert kwargs == {
            "tenant_id": TENANT,
            "account_code": "520100",
            "effective_at": date(2026, 12, 3),
        }
        if self.account_id is None:
            return None
        return {"account_id": self.account_id, "account_code": "520100"}


class Authorizer:
    def __init__(self):
        self.target = None

    def authorize_create(self, target):
        self.target = target
        return SimpleNamespace(
            authorization_revision_hash="e" * 64,
            authorization_checked_at=NOW,
        )


def _service(*, candidates=None, reviews=None, accounts=None, authorizer=None):
    coordinator = Coordinator()
    candidates = candidates or Candidates()
    authorizer = authorizer or Authorizer()
    return (
        EosAccountingAccountCorrectionService(
            coordinator=coordinator,
            candidates=candidates,
            reviews=reviews or Reviews(),
            accounts=accounts or Accounts(),
            authorizer=authorizer,
            id_factory=lambda: NEW_REVISION_ID,
            clock=lambda: NOW,
        ),
        coordinator,
        candidates,
        authorizer,
    )


def test_account_correction_appends_only_account_change_and_requires_resubmission():
    service, coordinator, candidates, authorizer = _service()

    result = service.execute(CANDIDATE_ID, _payload(), caller=CALLER)

    assert coordinator.request.operation == EOS_ACCOUNTING_ACCOUNT_CORRECTION_OPERATION
    assert result["candidate_ref"]["state"] == "DRAFT"
    assert result["revision_ref"]["revision_no"] == 2
    assert result["next_action"] == "REQUESTER_RESUBMISSION_REQUIRED"
    assert authorizer.target.subject_id == "accounting-approver"
    assert authorizer.target.project_code == "VO00D260001"
    lines = candidates.revision_input.lines
    assert lines[0].account_id == NEW_ACCOUNT_ID
    assert lines[0].debit_original == Decimal("125000.0000")
    assert lines[0].evidence_hash == EVIDENCE_HASH
    assert lines[1].account_id == CREDIT_ACCOUNT_ID
    assert lines[1].credit_original == Decimal("125000.0000")


def test_account_correction_schema_cannot_accept_amount_mutation():
    payload = _payload()
    payload["account_replacements"][0]["debit_original"] = "1.0000"

    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        parse_accounting_account_correction(payload)

    assert exc_info.value.error_code == "EOS_VOUCHER_CANDIDATE_COMMAND_INVALID"


@pytest.mark.parametrize(
    ("reviews", "expected_code", "expected_status"),
    [
        (Reviews(actor="different-approver"), "EOS_CANDIDATE_REVIEW_ACTOR_MISMATCH", 403),
        (Reviews(kind="INVALIDATE"), "EOS_CANDIDATE_REVIEW_CONFLICT", 409),
    ],
)
def test_account_correction_requires_exact_rejecting_approver(
    reviews, expected_code, expected_status
):
    service, *_ = _service(reviews=reviews)

    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        service.execute(CANDIDATE_ID, _payload(), caller=CALLER)

    assert exc_info.value.error_code == expected_code
    assert exc_info.value.status_code == expected_status


def test_account_correction_rejects_inactive_or_unchanged_account():
    unavailable, *_ = _service(accounts=Accounts(account_id=None))
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        unavailable.execute(CANDIDATE_ID, _payload(), caller=CALLER)
    assert exc_info.value.error_code == "EOS_ACCOUNTING_ACCOUNT_NOT_EFFECTIVE"

    unchanged, *_ = _service(accounts=Accounts(account_id=DEBIT_ACCOUNT_ID))
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        unchanged.execute(CANDIDATE_ID, _payload(), caller=CALLER)
    assert exc_info.value.error_code == "EOS_VOUCHER_CANDIDATE_REVISION_NO_CHANGE"


def test_account_correction_rejects_stale_candidate_and_hash_mismatch():
    stale, *_ = _service(candidates=Candidates(_candidate(state="READY_FOR_REVIEW")))
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        stale.execute(CANDIDATE_ID, _payload(), caller=CALLER)
    assert exc_info.value.error_code == "EOS_VOUCHER_CANDIDATE_REVISION_STALE"

    payload = _payload()
    payload["payload_hash"] = "sha256:" + "f" * 64
    service, *_ = _service()
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        service.execute(CANDIDATE_ID, payload, caller=CALLER)
    assert exc_info.value.error_code == "EOS_VOUCHER_CANDIDATE_PAYLOAD_HASH_MISMATCH"


def test_account_correction_rejects_unknown_line_and_duplicate_line():
    service, *_ = _service()
    payload = _payload(
        account_replacements=[{"line_no": 9, "account_code": "520100"}]
    )
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        service.execute(CANDIDATE_ID, payload, caller=CALLER)
    assert "unknown line_no" in exc_info.value.detail

    payload = _payload()
    payload["account_replacements"] = [
        {"line_no": 1, "account_code": "520100"},
        {"line_no": 1, "account_code": "520200"},
    ]
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        parse_accounting_account_correction(payload)
    assert "duplicate line_no" in exc_info.value.detail


def test_account_correction_translates_transaction_failure():
    class FailingCoordinator:
        def execute(self, _request, _mutation):
            raise EosBusinessOperationError(
                "EOS_ACCOUNT_CORRECTION_CONFLICT",
                "Concurrent correction.",
                status_code=409,
            )

    service, _, candidates, authorizer = _service()
    service._coordinator = FailingCoordinator()

    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        service.execute(CANDIDATE_ID, _payload(), caller=CALLER)

    assert exc_info.value.error_code == "EOS_ACCOUNT_CORRECTION_CONFLICT"
    assert candidates.revision_input is None
    assert authorizer.target is not None


def test_account_correction_rejects_path_mismatch_and_requires_transaction():
    service, *_ = _service()

    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        service.execute(
            "20000000-0000-4000-8000-000000000001",
            _payload(),
            caller=CALLER,
        )
    assert exc_info.value.error_code == "EOS_VOUCHER_CANDIDATE_COMMAND_INVALID"

    class MissingTransactionCoordinator:
        def execute(self, _request, mutation):
            return mutation(None)

    service, *_ = _service()
    service._coordinator = MissingTransactionCoordinator()
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        service.execute(CANDIDATE_ID, _payload(), caller=CALLER)
    assert exc_info.value.error_code == "EOS_VOUCHER_CANDIDATE_TRANSACTION_REQUIRED"


def test_account_correction_translates_candidate_authorization_and_account_failures():
    class BrokenCandidates(Candidates):
        def get(self, **_kwargs):
            raise EosVoucherCandidateError(
                "EOS_CANDIDATE_STORE_UNAVAILABLE",
                "candidate store unavailable",
                status_code=503,
                retryable=True,
            )

    service, *_ = _service(candidates=BrokenCandidates())
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        service.execute(CANDIDATE_ID, _payload(), caller=CALLER)
    assert exc_info.value.error_code == "EOS_CANDIDATE_STORE_UNAVAILABLE"
    assert exc_info.value.retryable is True

    class MissingCandidates(Candidates):
        def get(self, **_kwargs):
            return None

    service, *_ = _service(candidates=MissingCandidates())
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        service.execute(CANDIDATE_ID, _payload(), caller=CALLER)
    assert exc_info.value.error_code == "EOS_VOUCHER_CANDIDATE_NOT_FOUND"

    class DenyingAuthorizer(Authorizer):
        def authorize_create(self, _target):
            raise EosAuthorizationError(
                "EOS_AUTHORIZATION_DENIED",
                "account correction denied",
                status_code=403,
            )

    service, *_ = _service(authorizer=DenyingAuthorizer())
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        service.execute(CANDIDATE_ID, _payload(), caller=CALLER)
    assert exc_info.value.error_code == "EOS_AUTHORIZATION_DENIED"

    class BrokenAccounts(Accounts):
        def get_effective_account_by_code(self, **_kwargs):
            raise EosAccountError(
                "EOS_ACCOUNT_STORE_UNAVAILABLE",
                "account store unavailable",
                status_code=503,
            )

    service, *_ = _service(accounts=BrokenAccounts())
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        service.execute(CANDIDATE_ID, _payload(), caller=CALLER)
    assert exc_info.value.error_code == "EOS_ACCOUNT_STORE_UNAVAILABLE"


def test_account_correction_rejects_invalid_candidate_date_and_clock():
    invalid_date = _candidate()
    invalid_date["recognition_date"] = "2026-12-03"
    service, *_ = _service(candidates=Candidates(invalid_date))
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        service.execute(CANDIDATE_ID, _payload(), caller=CALLER)
    assert "recognition_date is invalid" in exc_info.value.detail

    service, *_ = _service()
    service._clock = lambda: datetime(2026, 12, 3, 1, 2, 3)
    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        service.execute(CANDIDATE_ID, _payload(), caller=CALLER)
    assert exc_info.value.error_code == "EOS_VOUCHER_CANDIDATE_CLOCK_INVALID"


@pytest.mark.parametrize(
    ("mutate", "detail"),
    [
        (lambda value: value.update(schema_version="v0"), "schema_version"),
        (
            lambda value: value["candidate_ref"].update(type="wrong"),
            "candidate_ref.type",
        ),
        (
            lambda value: value["return_event_ref"].update(type="wrong"),
            "return_event_ref.type",
        ),
        (
            lambda value: value.update(business_operation_id="not-a-uuid"),
            "business_operation_id",
        ),
        (lambda value: value.update(tenant_id="bad tenant"), "tenant_id"),
        (lambda value: value.update(idempotency_key=""), "idempotency_key"),
        (lambda value: value.update(payload_hash="bad-hash"), "payload_hash"),
        (
            lambda value: value["candidate_ref"].update(expected_version=True),
            "expected_version",
        ),
        (lambda value: value.update(account_replacements="bad"), "array"),
        (lambda value: value.update(account_replacements=[]), "1..1000"),
        (
            lambda value: value.update(
                account_replacements=[{"line_no": 1, "account_code": "bad code"}]
            ),
            "account_code",
        ),
        (lambda value: value["trace"].update(trace_id="bad trace"), "trace_id"),
    ],
)
def test_account_correction_parser_fails_closed_for_malformed_fields(mutate, detail):
    payload = _payload()
    mutate(payload)

    with pytest.raises(EosVoucherCandidateCommandError) as exc_info:
        parse_accounting_account_correction(payload)

    assert detail in exc_info.value.detail


def test_account_correction_hash_accepts_parsed_command_and_preserves_nullable_text():
    payload = _payload()
    command = parse_accounting_account_correction(payload)
    assert accounting_account_correction_payload_hash(command) == payload["payload_hash"]

    candidate = _candidate()
    candidate["lines"][0]["description"] = None
    service, _, candidates, _ = _service(candidates=Candidates(candidate))
    result = service.execute(CANDIDATE_ID, payload, caller=CALLER)
    assert result["idempotency_disposition"] == "CREATED"
    assert candidates.revision_input.lines[0].description is None
