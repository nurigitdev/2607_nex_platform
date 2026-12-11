from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    select,
    update,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .accounts import EOS_ACCOUNT_TABLE
from .authorization import AuthorizationSource
from .budget_books import EOS_BUDGET_BOOK_TABLE
from .budgets import EOS_BUDGET_TABLE, EosBudgetError, require_fresh_authorization
from .business_transactions import (
    EOS_METADATA,
    EosBusinessOperationError,
    EosBusinessOperationRequest,
    EosBusinessTransactionCoordinator,
)
from .project_budget_bindings import EOS_PROJECT_BUDGET_BINDING_TABLE
from .projects import EOS_PROJECT_TABLE

BUDGET_COMMITMENT_RESERVE_OPERATION = "FINANCE.BUDGET_COMMITMENT.RESERVE"
BUDGET_COMMITMENT_COMMIT_OPERATION = "FINANCE.BUDGET_COMMITMENT.COMMIT"
BUDGET_COMMITMENT_RELEASE_OPERATION = "FINANCE.BUDGET_COMMITMENT.RELEASE"
BUDGET_COMMITMENT_EXPIRE_OPERATION = "FINANCE.BUDGET_COMMITMENT.EXPIRE"
BUDGET_COMMITMENT_CONSUME_OPERATION = "FINANCE.BUDGET_COMMITMENT.CONSUME"
BUDGET_COMMITMENT_GET_OPERATION = "FINANCE.BUDGET_COMMITMENT.GET"
BUDGET_CONTROL_SCOPE = "finance:budget:control"
BUDGET_READ_SCOPE = "finance:budget:read"
BUDGET_COMMITMENT_SCHEMA = "eos_budget_commitment.v1"

BUDGET_COMMITMENT_STATES = frozenset(
    {"RESERVED", "COMMITTED", "CONSUMED", "RELEASED", "EXPIRED"}
)

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_ACCOUNT_CODE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,63}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")
_MONEY_QUANTUM = Decimal("0.0001")
_MAX_MONEY = Decimal("9999999999999999.9999")


EOS_BUDGET_COMMITMENT_TABLE = Table(
    "eos_budget_commitment",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("commitment_id", Uuid(as_uuid=False), primary_key=True),
    Column("company_id", Uuid(as_uuid=False), nullable=False),
    Column("budget_book_id", Uuid(as_uuid=False), nullable=False),
    Column("book_version", Integer, nullable=False),
    Column("budget_id", Uuid(as_uuid=False), nullable=False),
    Column("budget_version", Integer, nullable=False),
    Column("binding_id", Uuid(as_uuid=False), nullable=False),
    Column("binding_version", Integer, nullable=False),
    Column("project_id", Uuid(as_uuid=False), nullable=False),
    Column("project_code", String(11), nullable=False),
    Column("account_id", Uuid(as_uuid=False), nullable=False),
    Column("account_code", String(64), nullable=False),
    Column("currency", String(3), nullable=False),
    Column("authorized_amount", Numeric(20, 4), nullable=False),
    Column("consumed_amount", Numeric(20, 4), nullable=False),
    Column("state", String(16), nullable=False),
    Column("source_kind", String(64), nullable=False),
    Column("source_ref", String(256), nullable=False),
    Column("source_hash", String(71), nullable=False),
    Column("semantic_hash", String(71), nullable=False),
    Column("authorization_revision_hash", String(128), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=True),
    Column("version", Integer, nullable=False),
    Column("business_operation_id", Uuid(as_uuid=False), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("committed_at", DateTime(timezone=True), nullable=True),
    Column("released_at", DateTime(timezone=True), nullable=True),
    Column("expired_at", DateTime(timezone=True), nullable=True),
    Column("consumed_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint(
        "tenant_id",
        "company_id",
        "source_kind",
        "source_ref",
        name="ux_eos_budget_commitment_source",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "company_id"),
        ("eos_legal_entity.tenant_id", "eos_legal_entity.company_id"),
        name="fk_eos_budget_commitment_company",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "company_id", "budget_book_id", "book_version"),
        (
            "eos_budget_book.tenant_id",
            "eos_budget_book.company_id",
            "eos_budget_book.budget_book_id",
            "eos_budget_book.book_version",
        ),
        name="fk_eos_budget_commitment_book",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "company_id", "budget_id", "budget_version"),
        (
            "eos_budget.tenant_id",
            "eos_budget.company_id",
            "eos_budget.budget_id",
            "eos_budget.budget_version",
        ),
        name="fk_eos_budget_commitment_budget",
    ),
    ForeignKeyConstraint(
        (
            "tenant_id",
            "company_id",
            "project_id",
            "binding_id",
            "binding_version",
        ),
        (
            "eos_project_budget_binding.tenant_id",
            "eos_project_budget_binding.company_id",
            "eos_project_budget_binding.project_id",
            "eos_project_budget_binding.binding_id",
            "eos_project_budget_binding.binding_version",
        ),
        name="fk_eos_budget_commitment_binding",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "project_id"),
        ("eos_project.tenant_id", "eos_project.project_id"),
        name="fk_eos_budget_commitment_project",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "account_id"),
        ("eos_account.tenant_id", "eos_account.account_id"),
        name="fk_eos_budget_commitment_account",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "business_operation_id"),
        (
            "eos_business_operation.tenant_id",
            "eos_business_operation.business_operation_id",
        ),
        name="fk_eos_budget_commitment_operation",
    ),
    CheckConstraint(
        "state IN ('RESERVED','COMMITTED','CONSUMED','RELEASED','EXPIRED')",
        name="ck_eos_budget_commitment_state",
    ),
    CheckConstraint(
        "authorized_amount > 0 AND consumed_amount >= 0 "
        "AND consumed_amount <= authorized_amount",
        name="ck_eos_budget_commitment_amount",
    ),
    CheckConstraint(
        "book_version > 0 AND budget_version > 0 "
        "AND binding_version > 0 AND version > 0",
        name="ck_eos_budget_commitment_versions",
    ),
)
Index(
    "ix_eos_budget_commitment_budget_state",
    EOS_BUDGET_COMMITMENT_TABLE.c.tenant_id,
    EOS_BUDGET_COMMITMENT_TABLE.c.company_id,
    EOS_BUDGET_COMMITMENT_TABLE.c.budget_id,
    EOS_BUDGET_COMMITMENT_TABLE.c.state,
    EOS_BUDGET_COMMITMENT_TABLE.c.created_at,
)
Index(
    "ix_eos_budget_commitment_binding_state",
    EOS_BUDGET_COMMITMENT_TABLE.c.tenant_id,
    EOS_BUDGET_COMMITMENT_TABLE.c.binding_id,
    EOS_BUDGET_COMMITMENT_TABLE.c.state,
    EOS_BUDGET_COMMITMENT_TABLE.c.created_at,
)


class EosBudgetCommitmentError(EosBusinessOperationError):
    def __init__(
        self,
        error_code: str,
        detail: str,
        *,
        status_code: int,
        retryable: bool = False,
    ) -> None:
        super().__init__(
            error_code,
            detail,
            status_code=status_code,
            retryable=retryable,
        )


@dataclass(frozen=True)
class BudgetCommitmentReserveInput:
    tenant_id: str
    commitment_id: str
    company_id: str
    budget_book_id: str
    expected_book_version: int
    budget_id: str
    expected_budget_version: int
    binding_id: str
    expected_binding_version: int
    project_code: str
    account_code: str
    currency: str
    amount: Decimal
    source_kind: str
    source_ref: str
    source_hash: str
    requester_subject_id: str
    business_operation_id: str
    idempotency_key: str
    expires_at: datetime | None = None


@dataclass(frozen=True)
class BudgetCommitmentTransitionInput:
    tenant_id: str
    commitment_id: str
    expected_version: int
    actor_subject_id: str
    business_operation_id: str
    idempotency_key: str
    amount: Decimal | None = None


class EosBudgetCommitmentService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        coordinator: EosBusinessTransactionCoordinator,
        authorization_source: AuthorizationSource,
        clock=None,
    ) -> None:
        self._session_factory = session_factory
        self._coordinator = coordinator
        self._authorization = authorization_source
        self._clock = clock or (lambda: datetime.now(UTC))

    def reserve(self, value: BudgetCommitmentReserveInput) -> dict[str, Any]:
        command = _reserve_command(value)
        authorization_revision = self._authorize(
            tenant_id=command["tenant_id"],
            subject_id=command["requester_subject_id"],
            scope=BUDGET_CONTROL_SCOPE,
        )
        semantic_hash = semantic_sha256_hash_ref(
            {**command, "authorization_revision_hash": authorization_revision}
        )

        def mutation(session: Session | None) -> Mapping[str, Any]:
            if session is None:
                raise EosBusinessOperationError(
                    "EOS_BUDGET_COMMITMENT_TRANSACTION_REQUIRED",
                    "Budget reservation requires an EOS database transaction",
                    status_code=500,
                )
            record = self._reserve_in_session(
                session,
                command=command,
                semantic_hash=semantic_hash,
                authorization_revision=authorization_revision,
            )
            return {
                "business_result_ref": (
                    f"eos.budget-commitment:{record['commitment_id']}"
                ),
                "commitment": _projection(record),
            }

        return self._execute(
            tenant_id=command["tenant_id"],
            business_operation_id=command["business_operation_id"],
            idempotency_key=command["idempotency_key"],
            operation=BUDGET_COMMITMENT_RESERVE_OPERATION,
            payload_hash=semantic_hash,
            mutation=mutation,
        )

    def commit(self, value: BudgetCommitmentTransitionInput) -> dict[str, Any]:
        return self._transition(value, action="COMMIT")

    def release(self, value: BudgetCommitmentTransitionInput) -> dict[str, Any]:
        return self._transition(value, action="RELEASE")

    def expire(self, value: BudgetCommitmentTransitionInput) -> dict[str, Any]:
        return self._transition(value, action="EXPIRE")

    def consume(self, value: BudgetCommitmentTransitionInput) -> dict[str, Any]:
        return self._transition(value, action="CONSUME")

    def get(
        self, *, tenant_id: str, commitment_id: str, subject_id: str
    ) -> dict[str, Any]:
        tenant = _scoped("tenant_id", tenant_id)
        identity = _uuid("commitment_id", commitment_id)
        self._authorize(tenant_id=tenant, subject_id=subject_id, scope=BUDGET_READ_SCOPE)
        try:
            with self._session_factory() as session:
                row = session.execute(
                    select(EOS_BUDGET_COMMITMENT_TABLE).where(
                        EOS_BUDGET_COMMITMENT_TABLE.c.tenant_id == tenant,
                        EOS_BUDGET_COMMITMENT_TABLE.c.commitment_id == identity,
                    )
                ).mappings().one_or_none()
        except SQLAlchemyError as exc:
            raise _unavailable("Budget commitment persistence is unavailable") from exc
        if row is None:
            raise _not_found("Budget commitment was not found")
        return _projection(row)

    def _transition(
        self, value: BudgetCommitmentTransitionInput, *, action: str
    ) -> dict[str, Any]:
        command = _transition_command(value, action=action)
        authorization_revision = self._authorize(
            tenant_id=command["tenant_id"],
            subject_id=command["actor_subject_id"],
            scope=BUDGET_CONTROL_SCOPE,
        )
        semantic_hash = semantic_sha256_hash_ref(
            {**command, "authorization_revision_hash": authorization_revision}
        )

        def mutation(session: Session | None) -> Mapping[str, Any]:
            if session is None:
                raise EosBusinessOperationError(
                    "EOS_BUDGET_COMMITMENT_TRANSACTION_REQUIRED",
                    "Budget commitment transition requires an EOS transaction",
                    status_code=500,
                )
            record = self._transition_in_session(
                session, command=command, authorization_revision=authorization_revision
            )
            return {
                "business_result_ref": (
                    f"eos.budget-commitment:{record['commitment_id']}"
                ),
                "commitment": _projection(record),
            }

        operation = {
            "COMMIT": BUDGET_COMMITMENT_COMMIT_OPERATION,
            "RELEASE": BUDGET_COMMITMENT_RELEASE_OPERATION,
            "EXPIRE": BUDGET_COMMITMENT_EXPIRE_OPERATION,
            "CONSUME": BUDGET_COMMITMENT_CONSUME_OPERATION,
        }[action]
        return self._execute(
            tenant_id=command["tenant_id"],
            business_operation_id=command["business_operation_id"],
            idempotency_key=command["idempotency_key"],
            operation=operation,
            payload_hash=semantic_hash,
            mutation=mutation,
        )

    def _reserve_in_session(
        self,
        session: Session,
        *,
        command: Mapping[str, Any],
        semantic_hash: str,
        authorization_revision: str,
    ) -> Mapping[str, Any]:
        existing = session.execute(
            select(EOS_BUDGET_COMMITMENT_TABLE).where(
                EOS_BUDGET_COMMITMENT_TABLE.c.tenant_id == command["tenant_id"],
                EOS_BUDGET_COMMITMENT_TABLE.c.commitment_id
                == command["commitment_id"],
            )
        ).mappings().one_or_none()
        if existing is not None:
            if existing["semantic_hash"] != semantic_hash:
                raise _conflict("Commitment identity is bound to different semantics")
            return existing
        source_bound = session.execute(
            select(EOS_BUDGET_COMMITMENT_TABLE).where(
                EOS_BUDGET_COMMITMENT_TABLE.c.tenant_id == command["tenant_id"],
                EOS_BUDGET_COMMITMENT_TABLE.c.company_id == command["company_id"],
                EOS_BUDGET_COMMITMENT_TABLE.c.source_kind == command["source_kind"],
                EOS_BUDGET_COMMITMENT_TABLE.c.source_ref == command["source_ref"],
            )
        ).mappings().one_or_none()
        if source_bound is not None:
            raise _conflict("Budget source is already bound to another commitment")

        book = self._active_book(session, command)
        budget = self._latest_budget(session, command)
        binding = self._latest_binding(session, command)
        project = session.execute(
            select(EOS_PROJECT_TABLE).where(
                EOS_PROJECT_TABLE.c.tenant_id == command["tenant_id"],
                EOS_PROJECT_TABLE.c.project_code == command["project_code"],
            )
        ).mappings().one_or_none()
        account = session.execute(
            select(EOS_ACCOUNT_TABLE).where(
                EOS_ACCOUNT_TABLE.c.tenant_id == command["tenant_id"],
                EOS_ACCOUNT_TABLE.c.account_code == command["account_code"],
                EOS_ACCOUNT_TABLE.c.status == "ACTIVE",
            )
        ).mappings().one_or_none()
        if project is None or project["status"] != "ACTIVE":
            raise _not_found("Active Budget Project was not found")
        if account is None:
            raise _not_found("Active Budget Account was not found")
        if (
            str(project["project_id"]) != str(binding["project_id"])
            or str(account["account_id"]) != str(budget["account_id"])
            or str(budget["approved_currency"]) != command["currency"]
        ):
            raise _conflict("Budget, binding, Project, Account, or currency drifted")
        mother_id = str(book["mother_project_id"])
        if str(project["project_id"]) == mother_id:
            if book["posting_policy"] != "MOTHER_AND_CHILD":
                raise _conflict("CHILD_ONLY does not admit Mother direct commitment")
        elif str(project["parent_project_id"] or "") != mother_id:
            raise _conflict("Budget commitment Project is outside the annual book")

        amount = Decimal(command["amount"])
        self._require_available_capacity(
            session, command=command, budget=budget, binding=binding, amount=amount
        )
        now = _aware_time(self._clock())
        expires_at = _optional_time(command["expires_at"])
        if expires_at is not None and expires_at <= now:
            raise _conflict("Budget reservation expiry must be in the future")
        record = {
            "tenant_id": command["tenant_id"],
            "commitment_id": command["commitment_id"],
            "company_id": command["company_id"],
            "budget_book_id": command["budget_book_id"],
            "book_version": command["expected_book_version"],
            "budget_id": command["budget_id"],
            "budget_version": command["expected_budget_version"],
            "binding_id": command["binding_id"],
            "binding_version": command["expected_binding_version"],
            "project_id": str(project["project_id"]),
            "project_code": command["project_code"],
            "account_id": str(account["account_id"]),
            "account_code": command["account_code"],
            "currency": command["currency"],
            "authorized_amount": amount,
            "consumed_amount": Decimal(0),
            "state": "RESERVED",
            "source_kind": command["source_kind"],
            "source_ref": command["source_ref"],
            "source_hash": command["source_hash"],
            "semantic_hash": semantic_hash,
            "authorization_revision_hash": authorization_revision,
            "expires_at": expires_at,
            "version": 1,
            "business_operation_id": command["business_operation_id"],
            "created_at": now,
            "updated_at": now,
            "committed_at": None,
            "released_at": None,
            "expired_at": None,
            "consumed_at": None,
        }
        session.execute(EOS_BUDGET_COMMITMENT_TABLE.insert().values(**record))
        return record

    def _transition_in_session(
        self,
        session: Session,
        *,
        command: Mapping[str, Any],
        authorization_revision: str,
    ) -> Mapping[str, Any]:
        row = session.execute(
            select(EOS_BUDGET_COMMITMENT_TABLE)
            .where(
                EOS_BUDGET_COMMITMENT_TABLE.c.tenant_id == command["tenant_id"],
                EOS_BUDGET_COMMITMENT_TABLE.c.commitment_id
                == command["commitment_id"],
            )
            .with_for_update()
        ).mappings().one_or_none()
        if row is None:
            raise _not_found("Budget commitment was not found")
        if int(row["version"]) != command["expected_version"]:
            raise _conflict("Budget commitment version is stale")
        state = str(row["state"])
        action = command["action"]
        now = _aware_time(self._clock())
        values: dict[str, Any] = {
            "authorization_revision_hash": authorization_revision,
            "version": int(row["version"]) + 1,
            "updated_at": now,
        }
        if action == "COMMIT":
            if state != "RESERVED":
                raise _conflict("Only a RESERVED Budget commitment can commit")
            expires_at = _database_time(row["expires_at"])
            if expires_at is not None and expires_at <= now:
                raise _conflict("Expired Budget reservation cannot commit")
            values.update(state="COMMITTED", committed_at=now)
        elif action == "RELEASE":
            if state not in {"RESERVED", "COMMITTED"}:
                raise _conflict("Only an outstanding Budget commitment can release")
            values.update(state="RELEASED", released_at=now)
        elif action == "EXPIRE":
            expires_at = _database_time(row["expires_at"])
            if state != "RESERVED" or expires_at is None:
                raise _conflict("Only an expiring RESERVED commitment can expire")
            if expires_at > now:
                raise _conflict("Budget reservation has not reached expiry")
            values.update(state="EXPIRED", expired_at=now)
        else:
            if state != "COMMITTED":
                raise _conflict("Only a COMMITTED Budget commitment can consume")
            amount = Decimal(command["amount"])
            consumed = Decimal(row["consumed_amount"]) + amount
            if consumed > Decimal(row["authorized_amount"]):
                raise _conflict("Budget consumption exceeds committed amount")
            values["consumed_amount"] = consumed
            if consumed == Decimal(row["authorized_amount"]):
                values.update(state="CONSUMED", consumed_at=now)
        session.execute(
            update(EOS_BUDGET_COMMITMENT_TABLE)
            .where(
                EOS_BUDGET_COMMITMENT_TABLE.c.tenant_id == command["tenant_id"],
                EOS_BUDGET_COMMITMENT_TABLE.c.commitment_id
                == command["commitment_id"],
                EOS_BUDGET_COMMITMENT_TABLE.c.version == command["expected_version"],
            )
            .values(**values)
        )
        return {**dict(row), **values}

    @staticmethod
    def _active_book(
        session: Session, command: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        row = session.execute(
            select(EOS_BUDGET_BOOK_TABLE)
            .where(
                EOS_BUDGET_BOOK_TABLE.c.tenant_id == command["tenant_id"],
                EOS_BUDGET_BOOK_TABLE.c.company_id == command["company_id"],
                EOS_BUDGET_BOOK_TABLE.c.budget_book_id
                == command["budget_book_id"],
                EOS_BUDGET_BOOK_TABLE.c.book_version
                == command["expected_book_version"],
                EOS_BUDGET_BOOK_TABLE.c.state == "ACTIVE",
            )
            .with_for_update()
        ).mappings().one_or_none()
        if row is None:
            raise _conflict("Exact ACTIVE Budget Book revision is required")
        return row

    @staticmethod
    def _latest_budget(
        session: Session, command: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        rows = list(
            session.execute(
                select(EOS_BUDGET_TABLE)
                .where(
                    EOS_BUDGET_TABLE.c.tenant_id == command["tenant_id"],
                    EOS_BUDGET_TABLE.c.company_id == command["company_id"],
                    EOS_BUDGET_TABLE.c.budget_id == command["budget_id"],
                )
                .order_by(EOS_BUDGET_TABLE.c.budget_version.desc())
                .with_for_update()
            ).mappings()
        )
        if (
            not rows
            or int(rows[0]["budget_version"])
            != command["expected_budget_version"]
        ):
            raise _conflict("Budget commitment does not reference the latest Budget")
        return rows[0]

    @staticmethod
    def _latest_binding(
        session: Session, command: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        rows = list(
            session.execute(
                select(EOS_PROJECT_BUDGET_BINDING_TABLE)
                .where(
                    EOS_PROJECT_BUDGET_BINDING_TABLE.c.tenant_id
                    == command["tenant_id"],
                    EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_id
                    == command["binding_id"],
                )
                .order_by(
                    EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_version.desc()
                )
                .with_for_update()
            ).mappings()
        )
        if (
            not rows
            or int(rows[0]["binding_version"])
            != command["expected_binding_version"]
            or str(rows[0]["budget_id"]) != command["budget_id"]
            or int(rows[0]["budget_version"])
            != command["expected_budget_version"]
            or rows[0]["allocation_mode"] != "LIMIT_AMOUNT"
        ):
            raise _conflict("Exact latest amount-limit Project binding is required")
        return rows[0]

    @staticmethod
    def _require_available_capacity(
        session: Session,
        *,
        command: Mapping[str, Any],
        budget: Mapping[str, Any],
        binding: Mapping[str, Any],
        amount: Decimal,
    ) -> None:
        table = EOS_BUDGET_COMMITMENT_TABLE
        rows = session.execute(
            select(
                table.c.binding_id,
                table.c.authorized_amount,
                table.c.consumed_amount,
                table.c.state,
            ).where(
                table.c.tenant_id == command["tenant_id"],
                table.c.company_id == command["company_id"],
                table.c.budget_id == command["budget_id"],
            )
        ).mappings()
        budget_used = Decimal(0)
        binding_used = Decimal(0)
        for row in rows:
            used = (
                Decimal(row["consumed_amount"])
                if row["state"] in {"RELEASED", "EXPIRED"}
                else Decimal(row["authorized_amount"])
            )
            budget_used += used
            if str(row["binding_id"]) == command["binding_id"]:
                binding_used += used
        if budget_used + amount > Decimal(budget["approved_functional_amount"]):
            raise _conflict("Budget reservation exceeds approved Account authority")
        if binding_used + amount > Decimal(binding["allocation_limit_amount"]):
            raise _conflict("Budget reservation exceeds Project binding authority")

    def _authorize(self, *, tenant_id: str, subject_id: str, scope: str) -> str:
        try:
            return require_fresh_authorization(
                self._authorization,
                tenant_id=tenant_id,
                subject_id=_scoped("subject_id", subject_id),
                required_scope=scope,
            )
        except EosBudgetError as exc:
            raise _from_domain(exc) from exc

    def _execute(self, **values: Any) -> dict[str, Any]:
        mutation = values.pop("mutation")
        try:
            transaction = self._coordinator.execute(
                EosBusinessOperationRequest(**values), mutation
            )
        except (EosBusinessOperationError, EosBudgetCommitmentError) as exc:
            raise _from_domain(exc) from exc
        return {
            "schema_version": BUDGET_COMMITMENT_SCHEMA,
            **transaction.to_public_projection(),
            "idempotency_disposition": (
                "CREATED" if transaction.created else "REPLAYED"
            ),
        }


def _reserve_command(value: BudgetCommitmentReserveInput) -> dict[str, Any]:
    expires_at = None if value.expires_at is None else _aware_time(value.expires_at)
    return {
        "tenant_id": _scoped("tenant_id", value.tenant_id),
        "commitment_id": _uuid("commitment_id", value.commitment_id),
        "company_id": _uuid("company_id", value.company_id),
        "budget_book_id": _uuid("budget_book_id", value.budget_book_id),
        "expected_book_version": _positive_int(
            "expected_book_version", value.expected_book_version
        ),
        "budget_id": _uuid("budget_id", value.budget_id),
        "expected_budget_version": _positive_int(
            "expected_budget_version", value.expected_budget_version
        ),
        "binding_id": _uuid("binding_id", value.binding_id),
        "expected_binding_version": _positive_int(
            "expected_binding_version", value.expected_binding_version
        ),
        "project_code": _pattern("project_code", value.project_code, _PROJECT_CODE),
        "account_code": _pattern("account_code", value.account_code, _ACCOUNT_CODE),
        "currency": _pattern("currency", value.currency, _CURRENCY),
        "amount": format(_money("amount", value.amount), "f"),
        "source_kind": _scoped("source_kind", value.source_kind),
        "source_ref": _scoped("source_ref", value.source_ref),
        "source_hash": _pattern("source_hash", value.source_hash, _HASH_REF),
        "requester_subject_id": _scoped(
            "requester_subject_id", value.requester_subject_id
        ),
        "business_operation_id": _uuid(
            "business_operation_id", value.business_operation_id
        ),
        "idempotency_key": _scoped("idempotency_key", value.idempotency_key),
        "expires_at": None if expires_at is None else expires_at.isoformat(),
    }


def _transition_command(
    value: BudgetCommitmentTransitionInput, *, action: str
) -> dict[str, Any]:
    amount = None
    if action == "CONSUME":
        amount = format(_money("amount", value.amount), "f")
    elif value.amount is not None:
        raise _invalid("amount", "is admitted only for consumption")
    return {
        "tenant_id": _scoped("tenant_id", value.tenant_id),
        "commitment_id": _uuid("commitment_id", value.commitment_id),
        "expected_version": _positive_int("expected_version", value.expected_version),
        "actor_subject_id": _scoped("actor_subject_id", value.actor_subject_id),
        "business_operation_id": _uuid(
            "business_operation_id", value.business_operation_id
        ),
        "idempotency_key": _scoped("idempotency_key", value.idempotency_key),
        "action": action,
        "amount": amount,
    }


def _projection(record: Mapping[str, Any]) -> dict[str, Any]:
    projected: dict[str, Any] = {"schema_version": BUDGET_COMMITMENT_SCHEMA}
    for key, value in record.items():
        if isinstance(value, Decimal):
            projected[key] = format(value, "f")
        elif isinstance(value, datetime):
            projected[key] = value.isoformat()
        elif isinstance(value, uuid.UUID):
            projected[key] = str(value)
        else:
            projected[key] = value
    projected["remaining_amount"] = format(
        Decimal(record["authorized_amount"]) - Decimal(record["consumed_amount"]),
        "f",
    )
    return projected


def _money(field_name: str, value: object) -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(_MONEY_QUANTUM)
    except (InvalidOperation, ValueError) as exc:
        raise _invalid(field_name, "must be a monetary amount") from exc
    if amount <= 0 or amount > _MAX_MONEY:
        raise _invalid(field_name, "is outside the admitted range")
    return amount


def _positive_int(field_name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise _invalid(field_name, "must be a positive integer")
    return value


def _scoped(field_name: str, value: object) -> str:
    if not isinstance(value, str) or _SCOPED_ID.fullmatch(value) is None:
        raise _invalid(field_name, "has an invalid format")
    return value


def _pattern(field_name: str, value: object, pattern: re.Pattern[str]) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise _invalid(field_name, "has an invalid format")
    return value


def _uuid(field_name: str, value: object) -> str:
    if not isinstance(value, str):
        raise _invalid(field_name, "must be a UUID")
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise _invalid(field_name, "must be a UUID") from exc


def _aware_time(value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("time", "must be timezone-aware")
    return value


def _optional_time(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _invalid("expires_at", "must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise _invalid("expires_at", "must be an ISO timestamp") from exc
    return _aware_time(parsed)


def _database_time(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, datetime):
        raise _unavailable("Budget commitment timestamp is malformed")
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _from_domain(exc: Exception) -> EosBudgetCommitmentError:
    return EosBudgetCommitmentError(
        getattr(exc, "error_code", "EOS_BUDGET_COMMITMENT_CONFLICT"),
        getattr(exc, "detail", str(exc)),
        status_code=int(getattr(exc, "status_code", 409)),
        retryable=bool(getattr(exc, "retryable", False)),
    )


def _invalid(field_name: str, detail: str) -> EosBudgetCommitmentError:
    return EosBudgetCommitmentError(
        "EOS_BUDGET_COMMITMENT_INVALID",
        f"{field_name} {detail}",
        status_code=422,
    )


def _not_found(detail: str) -> EosBudgetCommitmentError:
    return EosBudgetCommitmentError(
        "EOS_BUDGET_COMMITMENT_NOT_FOUND", detail, status_code=404
    )


def _conflict(detail: str) -> EosBudgetCommitmentError:
    return EosBudgetCommitmentError(
        "EOS_BUDGET_COMMITMENT_CONFLICT", detail, status_code=409
    )


def _unavailable(detail: str) -> EosBudgetCommitmentError:
    return EosBudgetCommitmentError(
        "EOS_BUDGET_COMMITMENT_UNAVAILABLE",
        detail,
        status_code=503,
        retryable=True,
    )


__all__ = [
    "BUDGET_COMMITMENT_COMMIT_OPERATION",
    "BUDGET_COMMITMENT_CONSUME_OPERATION",
    "BUDGET_COMMITMENT_EXPIRE_OPERATION",
    "BUDGET_COMMITMENT_GET_OPERATION",
    "BUDGET_COMMITMENT_RELEASE_OPERATION",
    "BUDGET_COMMITMENT_RESERVE_OPERATION",
    "BUDGET_COMMITMENT_SCHEMA",
    "BUDGET_COMMITMENT_STATES",
    "BUDGET_CONTROL_SCOPE",
    "BUDGET_READ_SCOPE",
    "EOS_BUDGET_COMMITMENT_TABLE",
    "BudgetCommitmentReserveInput",
    "BudgetCommitmentTransitionInput",
    "EosBudgetCommitmentError",
    "EosBudgetCommitmentService",
]
