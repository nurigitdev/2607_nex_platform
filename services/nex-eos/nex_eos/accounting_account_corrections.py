from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from nex_runtime.semantic_hashes import nsl_write_payload_hash_ref
from sqlalchemy.orm import Session

from .accounts import EosAccountError, SqlAlchemyEosAccountRepository
from .authorization import (
    EosAuthorizationError,
    EosAuthorizationTarget,
    EosVoucherAuthorizationClient,
)
from .business_transactions import (
    EosBusinessOperationError,
    EosBusinessOperationRequest,
    EosBusinessTransactionCoordinator,
)
from .candidate_review import (
    EosCandidateReviewError,
    SqlAlchemyEosCandidateReviewRepository,
)
from .voucher_candidate_commands import EosVoucherCandidateCommandError
from .voucher_candidates import (
    EosVoucherCandidateError,
    SqlAlchemyEosVoucherCandidateRepository,
    VoucherCandidateLineInput,
    VoucherCandidateRevisionInput,
)
from .voucher_commands import EosServiceCaller

EOS_ACCOUNTING_ACCOUNT_CORRECTION_OPERATION = (
    "FINANCE.VOUCHER_CANDIDATE.CORRECT_ACCOUNTS"
)
EOS_ACCOUNTING_ACCOUNT_CORRECTION_SCHEMA = "eos_accounting_account_correction.v1"
EOS_ACCOUNTING_ACCOUNT_CORRECTION_RESULT_SCHEMA = (
    "eos_accounting_account_correction_result.v1"
)
EOS_ACCOUNTING_ACCOUNT_CORRECTION_SCOPE = "finance:journal:approve"

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_ACCOUNT_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")


@dataclass(frozen=True)
class AccountReplacement:
    line_no: int
    account_code: str


@dataclass(frozen=True)
class ParsedAccountingAccountCorrection:
    tenant_id: str
    business_operation_id: str
    idempotency_key: str
    payload_hash: str
    actor_subject_id: str
    candidate_id: str
    expected_candidate_version: int
    expected_revision_no: int
    expected_candidate_hash: str
    return_event_id: str
    replacements: tuple[AccountReplacement, ...]
    trace: dict[str, str]

    def business_payload(self) -> dict[str, Any]:
        return {
            "schema_version": EOS_ACCOUNTING_ACCOUNT_CORRECTION_SCHEMA,
            "tenant_id": self.tenant_id,
            "actor_subject_id": self.actor_subject_id,
            "candidate_ref": {
                "type": "eos.voucher_candidate",
                "id": self.candidate_id,
                "expected_version": self.expected_candidate_version,
                "expected_revision_no": self.expected_revision_no,
                "expected_hash": self.expected_candidate_hash,
            },
            "return_event_ref": {
                "type": "eos.candidate_review_event",
                "id": self.return_event_id,
            },
            "account_replacements": [
                {
                    "line_no": item.line_no,
                    "account_code": item.account_code,
                }
                for item in self.replacements
            ],
        }


class EosAccountingAccountCorrectionService:
    """Append an account-only correction after an accounting rejection."""

    def __init__(
        self,
        *,
        coordinator: EosBusinessTransactionCoordinator,
        candidates: SqlAlchemyEosVoucherCandidateRepository,
        reviews: SqlAlchemyEosCandidateReviewRepository,
        accounts: SqlAlchemyEosAccountRepository,
        authorizer: EosVoucherAuthorizationClient,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._coordinator = coordinator
        self._candidates = candidates
        self._reviews = reviews
        self._accounts = accounts
        self._authorizer = authorizer
        self._id_factory = id_factory or (lambda: str(uuid.uuid4()))
        self._clock = clock or (lambda: datetime.now(UTC))

    def execute(
        self,
        candidate_id: str,
        payload: Mapping[str, Any],
        *,
        caller: EosServiceCaller,
    ) -> dict[str, Any]:
        path_candidate_id = _uuid("candidate_id", candidate_id)
        command = parse_accounting_account_correction(payload)
        if command.candidate_id != path_candidate_id:
            raise _invalid("Path candidate_id differs from candidate_ref.id.")
        if accounting_account_correction_payload_hash(command) != command.payload_hash:
            raise EosVoucherCandidateCommandError(
                "EOS_VOUCHER_CANDIDATE_PAYLOAD_HASH_MISMATCH",
                "Canonical account-correction payload hash does not match.",
                status_code=422,
            )
        current = self._load_current(command)
        authorization = self._authorize(command, current=current, caller=caller)

        def mutation(session: Session | None) -> Mapping[str, Any]:
            if session is None:
                raise EosBusinessOperationError(
                    "EOS_VOUCHER_CANDIDATE_TRANSACTION_REQUIRED",
                    "Account correction requires a database transaction.",
                    status_code=500,
                )
            try:
                _require_expected_candidate(current, command)
                replacement_accounts = self._resolve_accounts(
                    command, current=current
                )
                corrected_lines = _corrected_lines(
                    current["lines"], replacements=replacement_accounts
                )
                return_event = self._reviews.require_return_event_in_session(
                    session,
                    tenant_id=command.tenant_id,
                    candidate_id=command.candidate_id,
                    candidate_revision=command.expected_revision_no,
                    event_id=command.return_event_id,
                )
                if return_event["transition_kind"] != "RETURN":
                    raise EosCandidateReviewError(
                        "EOS_CANDIDATE_REVIEW_CONFLICT",
                        "Account correction requires an accounting rejection event.",
                        status_code=409,
                    )
                if str(return_event["actor_subject_id"]) != command.actor_subject_id:
                    raise EosCandidateReviewError(
                        "EOS_CANDIDATE_REVIEW_ACTOR_MISMATCH",
                        "Only the rejecting accounting approver may correct accounts.",
                        status_code=403,
                    )
                revised = self._candidates.append_revision_in_session(
                    session,
                    VoucherCandidateRevisionInput(
                        tenant_id=command.tenant_id,
                        candidate_id=command.candidate_id,
                        revision_id=_uuid("revision_id", self._id_factory()),
                        expected_candidate_version=command.expected_candidate_version,
                        expected_revision_no=command.expected_revision_no,
                        expected_candidate_hash=command.expected_candidate_hash,
                        actor_subject_id=command.actor_subject_id,
                        lines=corrected_lines,
                    ),
                )
            except (
                EosCandidateReviewError,
                EosVoucherCandidateCommandError,
                EosVoucherCandidateError,
            ) as exc:
                raise EosBusinessOperationError(
                    exc.error_code,
                    exc.detail,
                    status_code=exc.status_code,
                    retryable=exc.retryable,
                ) from exc
            committed_at = _aware_time(self._clock())
            revision = revised["revision"]
            return {
                "candidate_id": command.candidate_id,
                "candidate_state": str(revised["state"]),
                "candidate_version": int(revised["version"]),
                "revision_id": str(revision["revision_id"]),
                "revision_no": int(revision["revision_no"]),
                "candidate_hash": str(revision["candidate_hash"]),
                "previous_revision_no": command.expected_revision_no,
                "return_event_id": command.return_event_id,
                "authorization_revision_hash": (
                    authorization.authorization_revision_hash
                ),
                "authorization_checked_at": _wire_time(
                    authorization.authorization_checked_at
                ),
                "committed_at": _wire_time(committed_at),
            }

        try:
            transaction = self._coordinator.execute(
                EosBusinessOperationRequest(
                    tenant_id=command.tenant_id,
                    business_operation_id=command.business_operation_id,
                    idempotency_key=command.idempotency_key,
                    operation=EOS_ACCOUNTING_ACCOUNT_CORRECTION_OPERATION,
                    payload_hash=command.payload_hash,
                    event_type="VOUCHER_CANDIDATE_REVISED",
                ),
                mutation,
            )
        except EosBusinessOperationError as exc:
            raise EosVoucherCandidateCommandError(
                exc.error_code,
                exc.detail,
                status_code=exc.status_code,
                retryable=exc.retryable,
            ) from exc
        result = transaction.result
        return {
            "schema_version": EOS_ACCOUNTING_ACCOUNT_CORRECTION_RESULT_SCHEMA,
            "tenant_id": transaction.tenant_id,
            "business_operation_id": transaction.business_operation_id,
            "idempotency_key": transaction.idempotency_key,
            "payload_hash": transaction.payload_hash,
            "commit_state": transaction.commit_state,
            "idempotency_disposition": (
                "CREATED" if transaction.created else "REPLAYED"
            ),
            "candidate_ref": {
                "type": "eos.voucher_candidate",
                "id": result["candidate_id"],
                "state": result["candidate_state"],
                "version": result["candidate_version"],
            },
            "previous_revision_no": result["previous_revision_no"],
            "revision_ref": {
                "type": "eos.voucher_candidate_revision",
                "id": result["revision_id"],
                "revision_no": result["revision_no"],
                "hash": result["candidate_hash"],
            },
            "return_event_ref": {
                "type": "eos.candidate_review_event",
                "id": result["return_event_id"],
            },
            "next_action": "REQUESTER_RESUBMISSION_REQUIRED",
            "committed_at": result["committed_at"],
            "outbox_event_ref": {
                "type": "eos.outbox_event",
                "id": transaction.event_id,
            },
        }

    def _load_current(
        self, command: ParsedAccountingAccountCorrection
    ) -> Mapping[str, Any]:
        try:
            current = self._candidates.get(
                tenant_id=command.tenant_id,
                candidate_id=command.candidate_id,
            )
        except EosVoucherCandidateError as exc:
            raise EosVoucherCandidateCommandError(
                exc.error_code,
                exc.detail,
                status_code=exc.status_code,
                retryable=exc.retryable,
            ) from exc
        if current is None:
            raise EosVoucherCandidateCommandError(
                "EOS_VOUCHER_CANDIDATE_NOT_FOUND",
                "VoucherCandidate was not found in tenant scope.",
                status_code=404,
            )
        return current

    def _authorize(
        self,
        command: ParsedAccountingAccountCorrection,
        *,
        current: Mapping[str, Any],
        caller: EosServiceCaller,
    ):
        try:
            return self._authorizer.authorize_create(
                EosAuthorizationTarget(
                    tenant_id=command.tenant_id,
                    subject_id=command.actor_subject_id,
                    service_subject=caller.subject,
                    service_audience=caller.audience,
                    service_scopes=caller.scopes,
                    project_id=str(current["project_id"]),
                    project_code=str(current["project_code"]),
                    resource_type="voucher_candidate_account_correction",
                    resource_id=command.candidate_id,
                    correlation_id=command.trace["correlation_id"],
                )
            )
        except EosAuthorizationError as exc:
            raise EosVoucherCandidateCommandError(
                exc.error_code,
                exc.detail,
                status_code=exc.status_code,
                retryable=exc.retryable,
            ) from exc

    def _resolve_accounts(
        self,
        command: ParsedAccountingAccountCorrection,
        *,
        current: Mapping[str, Any],
    ) -> dict[int, str]:
        recognition_date = current["recognition_date"]
        if not isinstance(recognition_date, date):
            raise _invalid("Candidate recognition_date is invalid.")
        line_numbers = {int(line["line_no"]) for line in current["lines"]}
        result: dict[int, str] = {}
        for replacement in command.replacements:
            if replacement.line_no not in line_numbers:
                raise _invalid("account_replacements contains an unknown line_no.")
            try:
                account = self._accounts.get_effective_account_by_code(
                    tenant_id=command.tenant_id,
                    account_code=replacement.account_code,
                    effective_at=recognition_date,
                )
            except EosAccountError as exc:
                raise EosVoucherCandidateCommandError(
                    exc.error_code,
                    exc.detail,
                    status_code=exc.status_code,
                ) from exc
            if account is None:
                raise EosVoucherCandidateCommandError(
                    "EOS_ACCOUNTING_ACCOUNT_NOT_EFFECTIVE",
                    "Replacement account is not active on the recognition date.",
                    status_code=422,
                )
            result[replacement.line_no] = str(account["account_id"])
        return result


def parse_accounting_account_correction(
    payload: Mapping[str, Any],
) -> ParsedAccountingAccountCorrection:
    value = _object(
        payload,
        "command",
        {
            "schema_version",
            "tenant_id",
            "business_operation_id",
            "idempotency_key",
            "payload_hash",
            "actor_subject_id",
            "candidate_ref",
            "return_event_ref",
            "account_replacements",
            "trace",
        },
    )
    if value["schema_version"] != EOS_ACCOUNTING_ACCOUNT_CORRECTION_SCHEMA:
        raise _invalid("schema_version is not supported.")
    candidate = _object(
        value["candidate_ref"],
        "candidate_ref",
        {"type", "id", "expected_version", "expected_revision_no", "expected_hash"},
    )
    if candidate["type"] != "eos.voucher_candidate":
        raise _invalid("candidate_ref.type must be eos.voucher_candidate.")
    return_event = _object(
        value["return_event_ref"], "return_event_ref", {"type", "id"}
    )
    if return_event["type"] != "eos.candidate_review_event":
        raise _invalid("return_event_ref.type must be eos.candidate_review_event.")
    return ParsedAccountingAccountCorrection(
        tenant_id=_scoped_id("tenant_id", value["tenant_id"], 128),
        business_operation_id=_uuid(
            "business_operation_id", value["business_operation_id"]
        ),
        idempotency_key=_text("idempotency_key", value["idempotency_key"], 256),
        payload_hash=_hash_ref("payload_hash", value["payload_hash"]),
        actor_subject_id=_scoped_id(
            "actor_subject_id", value["actor_subject_id"], 128
        ),
        candidate_id=_uuid("candidate_ref.id", candidate["id"]),
        expected_candidate_version=_positive_int(
            "candidate_ref.expected_version", candidate["expected_version"]
        ),
        expected_revision_no=_positive_int(
            "candidate_ref.expected_revision_no", candidate["expected_revision_no"]
        ),
        expected_candidate_hash=_hash_ref(
            "candidate_ref.expected_hash", candidate["expected_hash"]
        ),
        return_event_id=_uuid("return_event_ref.id", return_event["id"]),
        replacements=_replacements(value["account_replacements"]),
        trace=_trace(value["trace"]),
    )


def accounting_account_correction_payload_hash(
    value: ParsedAccountingAccountCorrection | Mapping[str, Any],
) -> str:
    command = (
        value
        if isinstance(value, ParsedAccountingAccountCorrection)
        else parse_accounting_account_correction(value)
    )
    return nsl_write_payload_hash_ref(command.business_payload())


def _require_expected_candidate(
    current: Mapping[str, Any], command: ParsedAccountingAccountCorrection
) -> None:
    revision = current["revision"]
    if (
        str(current["state"]) != "RETURNED_FOR_CORRECTION"
        or int(current["version"]) != command.expected_candidate_version
        or int(current["current_revision_no"]) != command.expected_revision_no
        or str(revision["candidate_hash"]) != command.expected_candidate_hash
    ):
        raise EosVoucherCandidateCommandError(
            "EOS_VOUCHER_CANDIDATE_REVISION_STALE",
            "VoucherCandidate is not the exact rejected revision.",
            status_code=409,
        )


def _corrected_lines(
    current_lines: Sequence[Mapping[str, Any]], *, replacements: Mapping[int, str]
) -> tuple[VoucherCandidateLineInput, ...]:
    result = []
    changed = False
    for raw in current_lines:
        line_no = int(raw["line_no"])
        current_account_id = str(raw["account_id"])
        account_id = replacements.get(line_no, current_account_id)
        changed = changed or account_id != current_account_id
        result.append(
            VoucherCandidateLineInput(
                account_id=account_id,
                debit_original=raw["debit_original"],
                credit_original=raw["credit_original"],
                source_record_line_ref=str(raw["source_record_line_ref"]),
                description=(
                    str(raw["description"]) if raw["description"] is not None else None
                ),
                evidence_hash=str(raw["evidence_hash"]),
                budget_commitment_id=(
                    str(raw["budget_commitment_id"])
                    if raw.get("budget_commitment_id") is not None
                    else None
                ),
            )
        )
    if not changed:
        raise EosVoucherCandidateCommandError(
            "EOS_VOUCHER_CANDIDATE_REVISION_NO_CHANGE",
            "Account correction must change at least one account.",
            status_code=409,
        )
    return tuple(result)


def _replacements(value: object) -> tuple[AccountReplacement, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise _invalid("account_replacements must be an array.")
    if not 1 <= len(value) <= 1000:
        raise _invalid("account_replacements must contain 1..1000 items.")
    result = []
    seen: set[int] = set()
    for raw in value:
        item = _object(raw, "account_replacement", {"line_no", "account_code"})
        line_no = _positive_int("account_replacement.line_no", item["line_no"])
        if line_no in seen:
            raise _invalid("account_replacements contains duplicate line_no.")
        seen.add(line_no)
        account_code = str(item["account_code"]).strip()
        if _ACCOUNT_CODE.fullmatch(account_code) is None:
            raise _invalid("account_replacement.account_code is invalid.")
        result.append(AccountReplacement(line_no=line_no, account_code=account_code))
    return tuple(sorted(result, key=lambda item: item.line_no))


def _trace(value: object) -> dict[str, str]:
    raw = _object(value, "trace", {"trace_id", "correlation_id", "causation_id"})
    return {
        name: _scoped_id(f"trace.{name}", raw[name], 128)
        for name in ("trace_id", "correlation_id", "causation_id")
    }


def _object(
    value: object, field_name: str, required: set[str]
) -> Mapping[str, Any]:
    if not isinstance(value, Mapping) or set(value) != required:
        raise _invalid(f"{field_name} must contain exactly {sorted(required)}.")
    return value


def _uuid(field_name: str, value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _invalid(f"{field_name} must be a UUID.") from exc


def _scoped_id(field_name: str, value: object, maximum: int) -> str:
    normalized = str(value).strip() if value is not None else ""
    if len(normalized) > maximum or _SCOPED_ID.fullmatch(normalized) is None:
        raise _invalid(f"{field_name} has invalid stable-reference syntax.")
    return normalized


def _text(field_name: str, value: object, maximum: int) -> str:
    normalized = str(value).strip() if value is not None else ""
    if not normalized or len(normalized) > maximum:
        raise _invalid(f"{field_name} must contain 1..{maximum} characters.")
    return normalized


def _hash_ref(field_name: str, value: object) -> str:
    normalized = str(value).strip() if value is not None else ""
    if _HASH_REF.fullmatch(normalized) is None:
        raise _invalid(f"{field_name} must be a SHA-256 hash reference.")
    return normalized


def _positive_int(field_name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _invalid(f"{field_name} must be a positive integer.")
    return value


def _aware_time(value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise EosVoucherCandidateCommandError(
            "EOS_VOUCHER_CANDIDATE_CLOCK_INVALID",
            "VoucherCandidate command clock must be timezone-aware.",
            status_code=500,
        )
    return value.astimezone(UTC)


def _wire_time(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _invalid(detail: str) -> EosVoucherCandidateCommandError:
    return EosVoucherCandidateCommandError(
        "EOS_VOUCHER_CANDIDATE_COMMAND_INVALID",
        detail,
        status_code=422,
    )
