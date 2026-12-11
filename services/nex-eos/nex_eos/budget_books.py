from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Integer,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    select,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .authorization import AuthorizationSource
from .budgets import (
    BUDGET_APPROVE_SCOPE,
    EosBudgetError,
    load_final_approval_context,
    require_exact_business_approval,
    require_fresh_authorization,
)
from .business_transactions import (
    EOS_METADATA,
    EosBusinessOperationError,
    EosBusinessOperationRequest,
    EosBusinessTransactionCoordinator,
)
from .legal_entities import EOS_LEGAL_ENTITY_TABLE
from .project_work_codes import EOS_PROJECT_COMPANY_BINDING_TABLE
from .projects import EOS_PROJECT_TABLE

BUDGET_BOOK_CREATE_OPERATION = "FINANCE.BUDGET_BOOK.CREATE"
BUDGET_BOOK_GET_OPERATION = "FINANCE.BUDGET_BOOK.GET"
BUDGET_BOOK_REVISE_OPERATION = "FINANCE.BUDGET_BOOK.REVISE"
BUDGET_BOOK_COMMIT_SCHEMA = "eos_budget_book_commit.v1"
BUDGET_BOOK_RESULT_SCHEMA = "eos_budget_book_result.v1"
BUDGET_BOOK_POSTING_POLICIES = frozenset({"CHILD_ONLY", "MOTHER_AND_CHILD"})
BUDGET_BOOK_STATES = frozenset({"ACTIVE", "CLOSING", "CLOSED"})

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")


EOS_BUDGET_BOOK_TABLE = Table(
    "eos_budget_book",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("company_id", Uuid(as_uuid=False), primary_key=True),
    Column("budget_book_id", Uuid(as_uuid=False), primary_key=True),
    Column("book_version", Integer, primary_key=True),
    Column("fiscal_year", Integer, nullable=False),
    Column("mother_project_id", Uuid(as_uuid=False), nullable=False),
    Column("mother_project_code", String(11), nullable=False),
    Column("posting_policy", String(24), nullable=False),
    Column("effective_from", Date, nullable=False),
    Column("effective_until", Date, nullable=True),
    Column("approved_by", String(128), nullable=False),
    Column("approved_proof", String(256), nullable=False),
    Column("source_ref", String(256), nullable=False),
    Column("source_hash", String(71), nullable=False),
    Column("book_hash", String(71), nullable=False),
    Column("state", String(16), nullable=False),
    Column("business_operation_id", Uuid(as_uuid=False), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "company_id",
        "fiscal_year",
        "book_version",
        name="ux_eos_budget_book_year_version",
    ),
    UniqueConstraint(
        "tenant_id", "company_id", "book_hash", name="ux_eos_budget_book_hash"
    ),
    UniqueConstraint(
        "tenant_id", "business_operation_id", name="ux_eos_budget_book_operation"
    ),
    ForeignKeyConstraint(
        ("tenant_id", "company_id"),
        ("eos_legal_entity.tenant_id", "eos_legal_entity.company_id"),
        name="fk_eos_budget_book_company",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "mother_project_id"),
        ("eos_project.tenant_id", "eos_project.project_id"),
        name="fk_eos_budget_book_mother",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "business_operation_id"),
        (
            "eos_business_operation.tenant_id",
            "eos_business_operation.business_operation_id",
        ),
        name="fk_eos_budget_book_operation",
    ),
    CheckConstraint("book_version > 0", name="ck_eos_budget_book_version"),
    CheckConstraint(
        "fiscal_year BETWEEN 2000 AND 9999", name="ck_eos_budget_book_year"
    ),
    CheckConstraint(
        "posting_policy IN ('CHILD_ONLY','MOTHER_AND_CHILD')",
        name="ck_eos_budget_book_policy",
    ),
    CheckConstraint(
        "state IN ('ACTIVE','CLOSING','CLOSED')",
        name="ck_eos_budget_book_state",
    ),
)


class EosBudgetBookError(RuntimeError):
    def __init__(
        self,
        error_code: str,
        detail: str,
        *,
        status_code: int,
        retryable: bool = False,
    ) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        self.retryable = retryable
        super().__init__(detail)


@dataclass(frozen=True)
class BudgetBookCommitCommand:
    tenant_id: str
    company_id: str
    business_operation_id: str
    idempotency_key: str
    payload_hash: str
    approval_proof_id: str
    budget_book_id: str
    book_version: int
    fiscal_year: int
    mother_project_id: str
    mother_project_code: str
    posting_policy: str
    effective_from: date
    effective_until: date | None
    state: str
    source_ref: str
    source_hash: str

    @property
    def operation(self) -> str:
        if self.book_version == 1:
            return BUDGET_BOOK_CREATE_OPERATION
        return BUDGET_BOOK_REVISE_OPERATION

    @property
    def protected_operation_ref(self) -> str:
        return (
            f"eos.budget-book:{self.budget_book_id}:version:{self.book_version}"
        )

    def business_payload(self) -> dict[str, Any]:
        return {
            "schema_version": BUDGET_BOOK_COMMIT_SCHEMA,
            "tenant_id": self.tenant_id,
            "company_id": self.company_id,
            "budget_book": {
                "budget_book_id": self.budget_book_id,
                "book_version": self.book_version,
                "fiscal_year": self.fiscal_year,
                "mother_project_id": self.mother_project_id,
                "mother_project_code": self.mother_project_code,
                "posting_policy": self.posting_policy,
                "effective_from": self.effective_from.isoformat(),
                "effective_until": None
                if self.effective_until is None
                else self.effective_until.isoformat(),
                "state": self.state,
                "source_ref": self.source_ref,
                "source_hash": self.source_hash,
            },
        }


class SqlAlchemyEosBudgetBookRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def load_approval_context(
        self, *, tenant_id: str, approval_proof_id: str
    ) -> Mapping[str, Any] | None:
        try:
            with self._session_factory() as session:
                return load_final_approval_context(
                    session,
                    tenant_id=tenant_id,
                    approval_proof_id=approval_proof_id,
                )
        except SQLAlchemyError as exc:
            raise _unavailable("Budget Book approval persistence is unavailable") from exc

    def create_in_session(
        self,
        session: Session,
        command: BudgetBookCommitCommand,
        approval: Mapping[str, Any],
        *,
        created_at: datetime,
    ) -> dict[str, Any]:
        company = (
            session.execute(
                select(EOS_LEGAL_ENTITY_TABLE)
                .where(
                    EOS_LEGAL_ENTITY_TABLE.c.tenant_id == command.tenant_id,
                    EOS_LEGAL_ENTITY_TABLE.c.company_id == command.company_id,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if company is None:
            raise _not_found("LegalEntity was not found in tenant scope")
        if company["status"] != "ACTIVE":
            raise _conflict("Budget Book requires an active LegalEntity")

        mother = (
            session.execute(
                select(EOS_PROJECT_TABLE).where(
                    EOS_PROJECT_TABLE.c.tenant_id == command.tenant_id,
                    EOS_PROJECT_TABLE.c.project_id == command.mother_project_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if mother is None or mother["project_code"] != command.mother_project_code:
            raise _not_found("Approved Mother Project identity was not found")
        if (
            mother["status"] != "ACTIVE"
            or mother["origin"] != "APPROVED_APPLICATION"
            or mother["parent_project_id"] is not None
        ):
            raise _conflict(
                "Mother Project must be an active approved root Project"
            )
        if int(str(mother["project_code"])[5:7]) != command.fiscal_year % 100:
            raise _conflict("Mother Project code year must match the Budget Book")

        company_binding = session.scalar(
            select(EOS_PROJECT_COMPANY_BINDING_TABLE.c.binding_id).where(
                EOS_PROJECT_COMPANY_BINDING_TABLE.c.tenant_id == command.tenant_id,
                EOS_PROJECT_COMPANY_BINDING_TABLE.c.project_id
                == command.mother_project_id,
                EOS_PROJECT_COMPANY_BINDING_TABLE.c.company_id == command.company_id,
                EOS_PROJECT_COMPANY_BINDING_TABLE.c.state == "APPROVED",
                EOS_PROJECT_COMPANY_BINDING_TABLE.c.valid_from
                <= command.effective_from,
                (
                    EOS_PROJECT_COMPANY_BINDING_TABLE.c.valid_until.is_(None)
                    | (
                        EOS_PROJECT_COMPANY_BINDING_TABLE.c.valid_until
                        >= command.effective_from
                    )
                ),
            )
        )
        if company_binding is None:
            raise _conflict(
                "Mother Project has no effective approved Company binding"
            )

        existing = self.get_exact_in_session(session, command)
        book_hash = budget_book_payload_hash(command)
        if existing is not None:
            if existing["book_hash"] != book_hash:
                raise _conflict(
                    "Budget Book revision has different immutable semantics"
                )
            return existing

        latest_row = (
            session.execute(
                select(EOS_BUDGET_BOOK_TABLE)
                .where(
                    EOS_BUDGET_BOOK_TABLE.c.tenant_id == command.tenant_id,
                    EOS_BUDGET_BOOK_TABLE.c.company_id == command.company_id,
                    EOS_BUDGET_BOOK_TABLE.c.fiscal_year == command.fiscal_year,
                )
                .order_by(EOS_BUDGET_BOOK_TABLE.c.book_version.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )
        if latest_row is None:
            if command.book_version != 1 or command.state != "ACTIVE":
                raise _conflict(
                    "Initial Budget Book revision must be version 1 and ACTIVE"
                )
        else:
            latest = dict(latest_row)
            if command.budget_book_id != str(latest["budget_book_id"]):
                raise _conflict(
                    "One Company and fiscal year cannot have another Budget Book"
                )
            if command.book_version != int(latest["book_version"]) + 1:
                raise _conflict(
                    "Budget Book version must be the next immutable revision"
                )
            if (
                command.mother_project_id != str(latest["mother_project_id"])
                or command.mother_project_code != latest["mother_project_code"]
            ):
                raise _conflict("Budget Book Mother Project cannot change")
            _require_state_transition(str(latest["state"]), command.state)
            if command.effective_from < latest["effective_from"]:
                raise _conflict("Budget Book effective date cannot move backward")

        record = {
            "tenant_id": command.tenant_id,
            "company_id": command.company_id,
            "budget_book_id": command.budget_book_id,
            "book_version": command.book_version,
            "fiscal_year": command.fiscal_year,
            "mother_project_id": command.mother_project_id,
            "mother_project_code": command.mother_project_code,
            "posting_policy": command.posting_policy,
            "effective_from": command.effective_from,
            "effective_until": command.effective_until,
            "approved_by": approval["decided_by_id"],
            "approved_proof": approval["approval_proof_ref"],
            "source_ref": command.source_ref,
            "source_hash": command.source_hash,
            "book_hash": book_hash,
            "state": command.state,
            "business_operation_id": command.business_operation_id,
            "created_at": created_at,
        }
        session.execute(EOS_BUDGET_BOOK_TABLE.insert().values(**record))
        return record

    @staticmethod
    def get_exact_in_session(
        session: Session, command: BudgetBookCommitCommand
    ) -> dict[str, Any] | None:
        row = (
            session.execute(
                select(EOS_BUDGET_BOOK_TABLE).where(
                    EOS_BUDGET_BOOK_TABLE.c.tenant_id == command.tenant_id,
                    EOS_BUDGET_BOOK_TABLE.c.company_id == command.company_id,
                    EOS_BUDGET_BOOK_TABLE.c.budget_book_id
                    == command.budget_book_id,
                    EOS_BUDGET_BOOK_TABLE.c.book_version == command.book_version,
                )
            )
            .mappings()
            .one_or_none()
        )
        return None if row is None else dict(row)

    def get_current(
        self,
        *,
        tenant_id: str,
        company_id: str,
        fiscal_year: int,
        as_of: date,
    ) -> dict[str, Any] | None:
        try:
            with self._session_factory() as session:
                row = (
                    session.execute(
                        select(EOS_BUDGET_BOOK_TABLE)
                        .where(
                            EOS_BUDGET_BOOK_TABLE.c.tenant_id == tenant_id,
                            EOS_BUDGET_BOOK_TABLE.c.company_id == company_id,
                            EOS_BUDGET_BOOK_TABLE.c.fiscal_year == fiscal_year,
                            EOS_BUDGET_BOOK_TABLE.c.effective_from <= as_of,
                            (
                                EOS_BUDGET_BOOK_TABLE.c.effective_until.is_(None)
                                | (EOS_BUDGET_BOOK_TABLE.c.effective_until >= as_of)
                            ),
                        )
                        .order_by(EOS_BUDGET_BOOK_TABLE.c.book_version.desc())
                        .limit(1)
                    )
                    .mappings()
                    .one_or_none()
                )
        except SQLAlchemyError as exc:
            raise _unavailable("Budget Book persistence is unavailable") from exc
        return None if row is None else dict(row)


class EosBudgetBookService:
    def __init__(
        self,
        *,
        repository: SqlAlchemyEosBudgetBookRepository,
        coordinator: EosBusinessTransactionCoordinator,
        authorization_source: AuthorizationSource,
        clock=None,
    ) -> None:
        self._repository = repository
        self._coordinator = coordinator
        self._authorization_source = authorization_source
        self._clock = clock or (lambda: datetime.now(UTC))

    def commit(
        self,
        *,
        tenant_id: str,
        company_id: str,
        payload: Mapping[str, Any],
        required_operation: str | None = None,
    ) -> dict[str, Any]:
        command = parse_budget_book_commit(
            tenant_id=tenant_id,
            company_id=company_id,
            payload=payload,
        )
        if required_operation is not None and command.operation != required_operation:
            raise _invalid("book_version does not match the requested operation")
        if budget_book_payload_hash(command) != command.payload_hash:
            raise _invalid("payload_hash does not match canonical Budget Book semantics")
        approval = self._repository.load_approval_context(
            tenant_id=command.tenant_id,
            approval_proof_id=command.approval_proof_id,
        )
        if approval is None:
            raise _not_found("Final BUSINESS_FORMAL approval proof was not found")
        try:
            require_exact_business_approval(
                approval,
                operation=command.operation,
                payload_hash=command.payload_hash,
                protected_operation_ref=command.protected_operation_ref,
            )
            authorization_revision = require_fresh_authorization(
                self._authorization_source,
                tenant_id=command.tenant_id,
                subject_id=str(approval["decided_by_id"]),
                required_scope=BUDGET_APPROVE_SCOPE,
            )
        except EosBudgetError as exc:
            raise _from_budget_error(exc) from exc

        def mutation(session: Session | None) -> Mapping[str, Any]:
            if session is None:
                raise EosBusinessOperationError(
                    "EOS_BUDGET_BOOK_TRANSACTION_REQUIRED",
                    "Budget Book commit requires an active EOS transaction",
                    status_code=500,
                )
            try:
                record = self._repository.create_in_session(
                    session,
                    command,
                    approval,
                    created_at=_aware_time(self._clock()),
                )
            except EosBudgetBookError as exc:
                raise EosBusinessOperationError(
                    exc.error_code,
                    exc.detail,
                    status_code=exc.status_code,
                    retryable=exc.retryable,
                ) from exc
            return {
                "business_result_ref": command.protected_operation_ref,
                **_book_projection(record),
                "authorization_revision_hash": authorization_revision,
            }

        try:
            transaction = self._coordinator.execute(
                EosBusinessOperationRequest(
                    tenant_id=command.tenant_id,
                    business_operation_id=command.business_operation_id,
                    idempotency_key=command.idempotency_key,
                    operation=command.operation,
                    payload_hash=command.payload_hash,
                ),
                mutation,
            )
        except EosBusinessOperationError as exc:
            raise EosBudgetBookError(
                exc.error_code,
                exc.detail,
                status_code=exc.status_code,
                retryable=exc.retryable,
            ) from exc
        return {
            "schema_version": BUDGET_BOOK_RESULT_SCHEMA,
            "tenant_id": transaction.tenant_id,
            "business_operation_id": transaction.business_operation_id,
            "idempotency_key": transaction.idempotency_key,
            "payload_hash": transaction.payload_hash,
            "commit_state": transaction.commit_state,
            "idempotency_disposition": (
                "CREATED" if transaction.created else "REPLAYED"
            ),
            **transaction.result,
            "outbox": {
                "outbox_id": transaction.outbox_id,
                "event_id": transaction.event_id,
                "event_type": transaction.event_type,
                "event_payload_hash": transaction.event_payload_hash,
            },
        }

    def get_current(
        self,
        *,
        tenant_id: str,
        company_id: str,
        fiscal_year: int,
        as_of: date | None = None,
    ) -> dict[str, Any]:
        identity = {
            "tenant_id": _scoped_id("tenant_id", tenant_id),
            "company_id": _uuid("company_id", company_id),
            "fiscal_year": _fiscal_year(fiscal_year),
            "as_of": as_of or datetime.now(tz=UTC).date(),
        }
        if not isinstance(identity["as_of"], date):
            raise _invalid("as_of must be a date")
        record = self._repository.get_current(**identity)
        if record is None:
            raise _not_found("Current Budget Book was not found")
        return {
            "schema_version": BUDGET_BOOK_RESULT_SCHEMA,
            "operation": BUDGET_BOOK_GET_OPERATION,
            **_book_projection(record),
        }


def parse_budget_book_commit(
    *, tenant_id: str, company_id: str, payload: Mapping[str, Any]
) -> BudgetBookCommitCommand:
    expected = {
        "schema_version",
        "business_operation_id",
        "idempotency_key",
        "payload_hash",
        "approval_proof_id",
        "budget_book",
    }
    if not isinstance(payload, Mapping) or set(payload) != expected:
        raise _invalid("payload must contain only canonical Budget Book fields")
    if payload.get("schema_version") != BUDGET_BOOK_COMMIT_SCHEMA:
        raise _invalid("schema_version is not supported")
    book = payload.get("budget_book")
    fields = {
        "budget_book_id",
        "book_version",
        "fiscal_year",
        "mother_project_id",
        "mother_project_code",
        "posting_policy",
        "effective_from",
        "effective_until",
        "state",
        "source_ref",
        "source_hash",
    }
    if not isinstance(book, Mapping) or set(book) != fields:
        raise _invalid("budget_book must contain only canonical fields")
    effective_from = _date_value("effective_from", book.get("effective_from"))
    effective_until = _optional_date("effective_until", book.get("effective_until"))
    if effective_until is not None and effective_until < effective_from:
        raise _invalid("effective_until cannot precede effective_from")
    fiscal_year = _fiscal_year(book.get("fiscal_year"))
    if effective_from.year != fiscal_year:
        raise _invalid("effective_from must belong to fiscal_year")
    if effective_until is not None and effective_until.year != fiscal_year:
        raise _invalid("effective_until must belong to fiscal_year")
    return BudgetBookCommitCommand(
        tenant_id=_scoped_id("tenant_id", tenant_id),
        company_id=_uuid("company_id", company_id),
        business_operation_id=_uuid(
            "business_operation_id", payload.get("business_operation_id")
        ),
        idempotency_key=_text(
            "idempotency_key", payload.get("idempotency_key"), 256
        ),
        payload_hash=_hash_ref("payload_hash", payload.get("payload_hash")),
        approval_proof_id=_uuid(
            "approval_proof_id", payload.get("approval_proof_id")
        ),
        budget_book_id=_uuid("budget_book_id", book.get("budget_book_id")),
        book_version=_positive_int("book_version", book.get("book_version")),
        fiscal_year=fiscal_year,
        mother_project_id=_uuid(
            "mother_project_id", book.get("mother_project_id")
        ),
        mother_project_code=_pattern_text(
            "mother_project_code", book.get("mother_project_code"), _PROJECT_CODE
        ),
        posting_policy=_choice(
            "posting_policy", book.get("posting_policy"), BUDGET_BOOK_POSTING_POLICIES
        ),
        effective_from=effective_from,
        effective_until=effective_until,
        state=_choice("state", book.get("state"), BUDGET_BOOK_STATES),
        source_ref=_text("source_ref", book.get("source_ref"), 256),
        source_hash=_hash_ref("source_hash", book.get("source_hash")),
    )


def budget_book_payload_hash(command: BudgetBookCommitCommand) -> str:
    return semantic_sha256_hash_ref(
        {"domain": "EOS-BUDGET-BOOK-V1", **command.business_payload()}
    )


def _book_projection(record: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "tenant_id": str(record["tenant_id"]),
        "company_id": str(record["company_id"]),
        "budget_book_id": str(record["budget_book_id"]),
        "book_version": int(record["book_version"]),
        "fiscal_year": int(record["fiscal_year"]),
        "mother_project_id": str(record["mother_project_id"]),
        "mother_project_code": str(record["mother_project_code"]),
        "posting_policy": str(record["posting_policy"]),
        "effective_from": record["effective_from"].isoformat(),
        "effective_until": None
        if record["effective_until"] is None
        else record["effective_until"].isoformat(),
        "approved_by": str(record["approved_by"]),
        "approved_proof": str(record["approved_proof"]),
        "source_ref": str(record["source_ref"]),
        "source_hash": str(record["source_hash"]),
        "book_hash": str(record["book_hash"]),
        "state": str(record["state"]),
    }


def _require_state_transition(current: str, target: str) -> None:
    allowed = {
        "ACTIVE": {"ACTIVE", "CLOSING"},
        "CLOSING": {"CLOSING", "CLOSED"},
        "CLOSED": set(),
    }
    if target not in allowed[current]:
        raise _conflict(f"Budget Book cannot transition from {current} to {target}")


def _from_budget_error(exc: EosBudgetError) -> EosBudgetBookError:
    return EosBudgetBookError(
        exc.error_code,
        exc.detail,
        status_code=exc.status_code,
        retryable=exc.retryable,
    )


def _fiscal_year(value: object) -> int:
    year = _positive_int("fiscal_year", value)
    if not 2000 <= year <= 9999:
        raise _invalid("fiscal_year must be between 2000 and 9999")
    return year


def _positive_int(field: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise _invalid(f"{field} must be a positive integer")
    return value


def _uuid(field: str, value: object) -> str:
    if not isinstance(value, str):
        raise _invalid(f"{field} must be a UUID")
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise _invalid(f"{field} must be a UUID") from exc


def _scoped_id(field: str, value: object) -> str:
    return _pattern_text(field, value, _SCOPED_ID)


def _hash_ref(field: str, value: object) -> str:
    return _pattern_text(field, value, _HASH_REF)


def _pattern_text(field: str, value: object, pattern: re.Pattern[str]) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise _invalid(f"{field} has an invalid format")
    return value


def _text(field: str, value: object, maximum: int) -> str:
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= maximum
        or value.strip() != value
        or not value.isprintable()
    ):
        raise _invalid(f"{field} has an invalid format")
    return value


def _choice(field: str, value: object, choices: frozenset[str]) -> str:
    if not isinstance(value, str) or value not in choices:
        raise _invalid(f"{field} must be one of {sorted(choices)}")
    return value


def _date_value(field: str, value: object) -> date:
    if not isinstance(value, str):
        raise _invalid(f"{field} must be an ISO date")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise _invalid(f"{field} must be an ISO date") from exc


def _optional_date(field: str, value: object) -> date | None:
    if value is None:
        return None
    return _date_value(field, value)


def _aware_time(value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("clock must return a timezone-aware datetime")
    return value


def _invalid(detail: str) -> EosBudgetBookError:
    return EosBudgetBookError(
        "EOS_BUDGET_BOOK_INVALID", detail, status_code=422
    )


def _not_found(detail: str) -> EosBudgetBookError:
    return EosBudgetBookError(
        "EOS_BUDGET_BOOK_NOT_FOUND", detail, status_code=404
    )


def _conflict(detail: str) -> EosBudgetBookError:
    return EosBudgetBookError(
        "EOS_BUDGET_BOOK_CONFLICT", detail, status_code=409
    )


def _unavailable(detail: str) -> EosBudgetBookError:
    return EosBudgetBookError(
        "EOS_BUDGET_BOOK_UNAVAILABLE",
        detail,
        status_code=503,
        retryable=True,
    )


__all__ = [
    "BUDGET_BOOK_COMMIT_SCHEMA",
    "BUDGET_BOOK_CREATE_OPERATION",
    "BUDGET_BOOK_GET_OPERATION",
    "BUDGET_BOOK_POSTING_POLICIES",
    "BUDGET_BOOK_RESULT_SCHEMA",
    "BUDGET_BOOK_REVISE_OPERATION",
    "BUDGET_BOOK_STATES",
    "EOS_BUDGET_BOOK_TABLE",
    "BudgetBookCommitCommand",
    "EosBudgetBookError",
    "EosBudgetBookService",
    "SqlAlchemyEosBudgetBookRepository",
    "budget_book_payload_hash",
    "parse_budget_book_commit",
]
