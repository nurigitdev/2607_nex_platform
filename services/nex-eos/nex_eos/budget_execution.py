from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, uuid5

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
    delete,
    select,
    update,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .accounts import EOS_ACCOUNT_TABLE
from .budget_books import EOS_BUDGET_BOOK_TABLE
from .budget_commitments import EOS_BUDGET_COMMITMENT_TABLE
from .budgets import EOS_BUDGET_TABLE
from .business_transactions import EOS_METADATA
from .project_budget_bindings import EOS_PROJECT_BUDGET_BINDING_TABLE

BUDGET_EXECUTION_PROJECTION_SCHEMA = "eos_budget_execution_projection.v1"


EOS_BUDGET_JOURNAL_CONSUMPTION_TABLE = Table(
    "eos_budget_journal_consumption",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("company_id", Uuid(as_uuid=False), nullable=False),
    Column("consumption_id", Uuid(as_uuid=False), primary_key=True),
    Column("commitment_id", Uuid(as_uuid=False), nullable=False),
    Column("journal_id", Uuid(as_uuid=False), nullable=False),
    Column("journal_line_no", Integer, nullable=False),
    Column("candidate_id", Uuid(as_uuid=False), nullable=False),
    Column("candidate_revision", Integer, nullable=False),
    Column("consumed_amount", Numeric(20, 4), nullable=False),
    Column("currency", String(3), nullable=False),
    Column("consumption_hash", String(71), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "commitment_id",
        "journal_id",
        "journal_line_no",
        name="ux_eos_budget_journal_consumption",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "commitment_id"),
        ("eos_budget_commitment.tenant_id", "eos_budget_commitment.commitment_id"),
        name="fk_eos_budget_journal_consumption_commitment",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "company_id", "journal_id"),
        (
            "eos_journal_header.tenant_id",
            "eos_journal_header.company_id",
            "eos_journal_header.journal_id",
        ),
        name="fk_eos_budget_journal_consumption_journal",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "candidate_id", "candidate_revision"),
        (
            "eos_voucher_candidate_revision.tenant_id",
            "eos_voucher_candidate_revision.candidate_id",
            "eos_voucher_candidate_revision.revision_no",
        ),
        name="fk_eos_budget_journal_consumption_candidate",
    ),
    CheckConstraint(
        "consumed_amount > 0", name="ck_eos_budget_journal_consumption_amount"
    ),
)

EOS_BUDGET_EXECUTION_PROJECTION_TABLE = Table(
    "eos_budget_execution_projection",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("company_id", Uuid(as_uuid=False), primary_key=True),
    Column("projection_id", Uuid(as_uuid=False), primary_key=True),
    Column("budget_book_id", Uuid(as_uuid=False), nullable=False),
    Column("book_version", Integer, nullable=False),
    Column("budget_id", Uuid(as_uuid=False), nullable=False),
    Column("budget_version", Integer, nullable=False),
    Column("binding_id", Uuid(as_uuid=False), nullable=False),
    Column("binding_version", Integer, nullable=False),
    Column("mother_project_id", Uuid(as_uuid=False), nullable=False),
    Column("project_id", Uuid(as_uuid=False), nullable=False),
    Column("project_code", String(11), nullable=False),
    Column("account_id", Uuid(as_uuid=False), nullable=False),
    Column("account_code", String(64), nullable=False),
    Column("currency", String(3), nullable=False),
    Column("partition_kind", String(16), nullable=False),
    Column("approved_amount", Numeric(20, 4), nullable=False),
    Column("reserved_amount", Numeric(20, 4), nullable=False),
    Column("committed_amount", Numeric(20, 4), nullable=False),
    Column("posted_amount", Numeric(20, 4), nullable=False),
    Column("available_amount", Numeric(20, 4), nullable=False),
    Column("authority_hash", String(71), nullable=False),
    Column("watermark_hash", String(71), nullable=False),
    Column("rebuilt_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "company_id",
        "binding_id",
        "binding_version",
        name="ux_eos_budget_execution_binding",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "company_id", "budget_book_id", "book_version"),
        (
            "eos_budget_book.tenant_id",
            "eos_budget_book.company_id",
            "eos_budget_book.budget_book_id",
            "eos_budget_book.book_version",
        ),
        name="fk_eos_budget_execution_book",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "company_id", "budget_id", "budget_version"),
        (
            "eos_budget.tenant_id",
            "eos_budget.company_id",
            "eos_budget.budget_id",
            "eos_budget.budget_version",
        ),
        name="fk_eos_budget_execution_budget",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "company_id", "project_id", "binding_id", "binding_version"),
        (
            "eos_project_budget_binding.tenant_id",
            "eos_project_budget_binding.company_id",
            "eos_project_budget_binding.project_id",
            "eos_project_budget_binding.binding_id",
            "eos_project_budget_binding.binding_version",
        ),
        name="fk_eos_budget_execution_binding",
    ),
)
Index(
    "ix_eos_budget_execution_lookup",
    EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.tenant_id,
    EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.company_id,
    EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.budget_book_id,
    EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.account_code,
    EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.project_code,
)


class EosBudgetExecutionError(RuntimeError):
    def __init__(self, error_code: str, detail: str, *, status_code: int) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        self.retryable = status_code >= 500
        super().__init__(detail)


class EosBudgetExecutionService:
    """Validates Voucher bindings and projects atomic Journal consumption."""

    def __init__(self, session_factory: sessionmaker[Session] | None) -> None:
        self._session_factory = session_factory

    def validate_submission_in_session(
        self,
        session: Session,
        *,
        tenant_id: str,
        company_id: str,
        recognition_date: date,
        lines: Sequence[Mapping[str, Any]],
    ) -> tuple[dict[str, Any], ...]:
        book = self._active_book(
            session,
            tenant_id=tenant_id,
            company_id=company_id,
            recognition_date=recognition_date,
        )
        if book is None:
            return ()
        accounts = self._account_categories(session, tenant_id=tenant_id, lines=lines)
        admitted: list[dict[str, Any]] = []
        seen: set[str] = set()
        for line in lines:
            commitment_id = line.get("budget_commitment_id")
            category = accounts[str(line["account_id"])]
            if category != "EXPENSE":
                if commitment_id is not None:
                    raise _conflict("Only EXPENSE lines can consume Budget commitments")
                continue
            if commitment_id is None:
                raise _conflict(
                    "Active Budget Book requires an exact commitment per EXPENSE line"
                )
            identity = str(commitment_id)
            if identity in seen:
                raise _conflict(
                    "A Budget commitment cannot bind multiple Candidate lines"
                )
            seen.add(identity)
            commitment = self._locked_commitment(
                session, tenant_id=tenant_id, commitment_id=identity
            )
            amount = Decimal(str(line["debit_original"]))
            if amount <= 0 or Decimal(str(line["credit_original"])) != 0:
                raise _conflict("Budget-controlled EXPENSE must be a debit line")
            self._require_exact_line(
                commitment,
                book=book,
                company_id=company_id,
                line=line,
                amount=amount,
            )
            admitted.append(
                {**commitment, "line_no": int(line["line_no"]), "amount": amount}
            )
        return tuple(admitted)

    def consume_posting_in_session(
        self,
        session: Session,
        *,
        tenant_id: str,
        company_id: str,
        candidate_id: str,
        candidate_revision: int,
        journal_id: str,
        recognition_date: date,
        lines: Sequence[Mapping[str, Any]],
        posted_at: datetime,
    ) -> tuple[dict[str, Any], ...]:
        admitted = self.validate_submission_in_session(
            session,
            tenant_id=tenant_id,
            company_id=company_id,
            recognition_date=recognition_date,
            lines=lines,
        )
        results: list[dict[str, Any]] = []
        bindings: set[tuple[str, int]] = set()
        for item in admitted:
            amount = Decimal(item["amount"])
            remaining = Decimal(item["authorized_amount"]) - Decimal(
                item["consumed_amount"]
            )
            if item["state"] != "COMMITTED" or amount > remaining:
                raise _conflict(
                    "Budget commitment is not committed or has insufficient remaining authority"
                )
            resulting_amount = Decimal(item["consumed_amount"]) + amount
            resulting_state = (
                "CONSUMED"
                if resulting_amount == Decimal(item["authorized_amount"])
                else "COMMITTED"
            )
            changed = session.execute(
                update(EOS_BUDGET_COMMITMENT_TABLE)
                .where(
                    EOS_BUDGET_COMMITMENT_TABLE.c.tenant_id == tenant_id,
                    EOS_BUDGET_COMMITMENT_TABLE.c.commitment_id
                    == item["commitment_id"],
                    EOS_BUDGET_COMMITMENT_TABLE.c.version == item["version"],
                    EOS_BUDGET_COMMITMENT_TABLE.c.state == "COMMITTED",
                )
                .values(
                    consumed_amount=resulting_amount,
                    state=resulting_state,
                    version=int(item["version"]) + 1,
                    consumed_at=posted_at if resulting_state == "CONSUMED" else None,
                    updated_at=posted_at,
                )
            )
            if changed.rowcount != 1:
                raise _conflict("Budget commitment changed before Journal posting")
            consumption_id = str(
                uuid5(
                    NAMESPACE_URL,
                    f"https://nex-platform.local/eos/budget-consumption/{tenant_id}/"
                    f"{journal_id}/{item['line_no']}/{item['commitment_id']}",
                )
            )
            record = {
                "tenant_id": tenant_id,
                "company_id": company_id,
                "consumption_id": consumption_id,
                "commitment_id": str(item["commitment_id"]),
                "journal_id": journal_id,
                "journal_line_no": int(item["line_no"]),
                "candidate_id": candidate_id,
                "candidate_revision": candidate_revision,
                "consumed_amount": amount,
                "currency": str(item["currency"]),
                "consumption_hash": "",
                "created_at": posted_at,
            }
            record["consumption_hash"] = semantic_sha256_hash_ref(
                {
                    key: format(value, "f") if isinstance(value, Decimal) else value
                    for key, value in record.items()
                    if key not in {"consumption_hash", "created_at"}
                }
            )
            session.execute(
                EOS_BUDGET_JOURNAL_CONSUMPTION_TABLE.insert().values(**record)
            )
            bindings.add((str(item["binding_id"]), int(item["binding_version"])))
            results.append(record)
        for binding_id, binding_version in bindings:
            self._rebuild_binding(
                session,
                tenant_id=tenant_id,
                company_id=company_id,
                binding_id=binding_id,
                binding_version=binding_version,
                rebuilt_at=posted_at,
            )
        return tuple(results)

    def rebuild(
        self, *, tenant_id: str, company_id: str, rebuilt_at: datetime | None = None
    ) -> dict[str, Any]:
        if self._session_factory is None:
            raise _unavailable("Budget execution persistence is unavailable")
        instant = rebuilt_at or datetime.now(UTC)
        try:
            with self._session_factory.begin() as session:
                bindings = session.execute(
                    select(
                        EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_id,
                        EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_version,
                    ).where(
                        EOS_PROJECT_BUDGET_BINDING_TABLE.c.tenant_id == tenant_id,
                        EOS_PROJECT_BUDGET_BINDING_TABLE.c.company_id == company_id,
                    )
                ).all()
                for binding_id, binding_version in bindings:
                    self._rebuild_binding(
                        session,
                        tenant_id=tenant_id,
                        company_id=company_id,
                        binding_id=str(binding_id),
                        binding_version=int(binding_version),
                        rebuilt_at=instant,
                    )
        except EosBudgetExecutionError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable("Budget execution rebuild failed") from exc
        return self.get(tenant_id=tenant_id, company_id=company_id)

    def get(self, *, tenant_id: str, company_id: str) -> dict[str, Any]:
        if self._session_factory is None:
            raise _unavailable("Budget execution persistence is unavailable")
        try:
            with self._session_factory() as session:
                rows = (
                    session.execute(
                        select(EOS_BUDGET_EXECUTION_PROJECTION_TABLE)
                        .where(
                            EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.tenant_id
                            == tenant_id,
                            EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.company_id
                            == company_id,
                        )
                        .order_by(
                            EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.account_code,
                            EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.project_code,
                        )
                    )
                    .mappings()
                    .all()
                )
        except SQLAlchemyError as exc:
            raise _unavailable("Budget execution projection is unavailable") from exc
        lines = [_projection(row) for row in rows]
        return {
            "schema_version": BUDGET_EXECUTION_PROJECTION_SCHEMA,
            "tenant_id": tenant_id,
            "company_id": company_id,
            "lines": lines,
            "views": _views(lines),
        }

    @staticmethod
    def _active_book(
        session: Session,
        *,
        tenant_id: str,
        company_id: str,
        recognition_date: date,
    ) -> dict[str, Any] | None:
        return (
            session.execute(
                select(EOS_BUDGET_BOOK_TABLE)
                .where(
                    EOS_BUDGET_BOOK_TABLE.c.tenant_id == tenant_id,
                    EOS_BUDGET_BOOK_TABLE.c.company_id == company_id,
                    EOS_BUDGET_BOOK_TABLE.c.fiscal_year == recognition_date.year,
                    EOS_BUDGET_BOOK_TABLE.c.state.in_(("ACTIVE", "CLOSING")),
                    EOS_BUDGET_BOOK_TABLE.c.effective_from <= recognition_date,
                    (
                        EOS_BUDGET_BOOK_TABLE.c.effective_until.is_(None)
                        | (EOS_BUDGET_BOOK_TABLE.c.effective_until >= recognition_date)
                    ),
                )
                .order_by(EOS_BUDGET_BOOK_TABLE.c.book_version.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )

    @staticmethod
    def _account_categories(
        session: Session, *, tenant_id: str, lines: Sequence[Mapping[str, Any]]
    ) -> dict[str, str]:
        account_ids = {str(line["account_id"]) for line in lines}
        rows = session.execute(
            select(EOS_ACCOUNT_TABLE.c.account_id, EOS_ACCOUNT_TABLE.c.category).where(
                EOS_ACCOUNT_TABLE.c.tenant_id == tenant_id,
                EOS_ACCOUNT_TABLE.c.account_id.in_(account_ids),
            )
        ).all()
        result = {str(account_id): str(category) for account_id, category in rows}
        if result.keys() != account_ids:
            raise _conflict("Candidate contains an unknown Account")
        return result

    @staticmethod
    def _locked_commitment(
        session: Session, *, tenant_id: str, commitment_id: str
    ) -> dict[str, Any]:
        row = (
            session.execute(
                select(EOS_BUDGET_COMMITMENT_TABLE)
                .where(
                    EOS_BUDGET_COMMITMENT_TABLE.c.tenant_id == tenant_id,
                    EOS_BUDGET_COMMITMENT_TABLE.c.commitment_id == commitment_id,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise _conflict("Budget commitment was not found")
        return dict(row)

    @staticmethod
    def _require_exact_line(
        commitment: Mapping[str, Any],
        *,
        book: Mapping[str, Any],
        company_id: str,
        line: Mapping[str, Any],
        amount: Decimal,
    ) -> None:
        remaining = Decimal(commitment["authorized_amount"]) - Decimal(
            commitment["consumed_amount"]
        )
        if (
            str(commitment["company_id"]) != company_id
            or str(commitment["budget_book_id"]) != str(book["budget_book_id"])
            or int(commitment["book_version"]) != int(book["book_version"])
            or str(commitment["project_id"]) != str(line["project_id"])
            or str(commitment["project_code"]) != str(line["project_code"])
            or str(commitment["account_id"]) != str(line["account_id"])
            or str(commitment["currency"]) != str(line["original_currency"])
            or commitment["state"] != "COMMITTED"
            or amount > remaining
        ):
            raise _conflict(
                "Candidate line differs from current Budget commitment authority"
            )

    def _rebuild_binding(
        self,
        session: Session,
        *,
        tenant_id: str,
        company_id: str,
        binding_id: str,
        binding_version: int,
        rebuilt_at: datetime,
    ) -> None:
        binding = (
            session.execute(
                select(EOS_PROJECT_BUDGET_BINDING_TABLE).where(
                    EOS_PROJECT_BUDGET_BINDING_TABLE.c.tenant_id == tenant_id,
                    EOS_PROJECT_BUDGET_BINDING_TABLE.c.company_id == company_id,
                    EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_id == binding_id,
                    EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_version
                    == binding_version,
                )
            )
            .mappings()
            .one()
        )
        budget = (
            session.execute(
                select(EOS_BUDGET_TABLE).where(
                    EOS_BUDGET_TABLE.c.tenant_id == tenant_id,
                    EOS_BUDGET_TABLE.c.company_id == company_id,
                    EOS_BUDGET_TABLE.c.budget_id == binding["budget_id"],
                    EOS_BUDGET_TABLE.c.budget_version == binding["budget_version"],
                )
            )
            .mappings()
            .one()
        )
        book = (
            session.execute(
                select(EOS_BUDGET_BOOK_TABLE)
                .where(
                    EOS_BUDGET_BOOK_TABLE.c.tenant_id == tenant_id,
                    EOS_BUDGET_BOOK_TABLE.c.company_id == company_id,
                    EOS_BUDGET_BOOK_TABLE.c.fiscal_year == budget["fiscal_year"],
                    EOS_BUDGET_BOOK_TABLE.c.state.in_(("ACTIVE", "CLOSING", "CLOSED")),
                )
                .order_by(EOS_BUDGET_BOOK_TABLE.c.book_version.desc())
                .limit(1)
            )
            .mappings()
            .one()
        )
        account = (
            session.execute(
                select(EOS_ACCOUNT_TABLE).where(
                    EOS_ACCOUNT_TABLE.c.tenant_id == tenant_id,
                    EOS_ACCOUNT_TABLE.c.account_id == budget["account_id"],
                )
            )
            .mappings()
            .one()
        )
        rows = (
            session.execute(
                select(EOS_BUDGET_COMMITMENT_TABLE).where(
                    EOS_BUDGET_COMMITMENT_TABLE.c.tenant_id == tenant_id,
                    EOS_BUDGET_COMMITMENT_TABLE.c.company_id == company_id,
                    EOS_BUDGET_COMMITMENT_TABLE.c.binding_id == binding_id,
                    EOS_BUDGET_COMMITMENT_TABLE.c.binding_version == binding_version,
                )
            )
            .mappings()
            .all()
        )
        reserved = committed = posted = Decimal(0)
        for row in rows:
            consumed = Decimal(row["consumed_amount"])
            remaining = Decimal(row["authorized_amount"]) - consumed
            posted += consumed
            if row["state"] == "RESERVED":
                reserved += remaining
            elif row["state"] == "COMMITTED":
                committed += remaining
        approved = (
            Decimal(binding["allocation_limit_amount"])
            if binding["allocation_mode"] == "LIMIT_AMOUNT"
            else Decimal(budget["approved_functional_amount"])
            * Decimal(binding["allocation_percent"])
        ).quantize(Decimal("0.0001"))
        available = approved - reserved - committed - posted
        projection_id = str(
            uuid5(
                NAMESPACE_URL,
                f"https://nex-platform.local/eos/budget-execution/{tenant_id}/{company_id}/{binding_id}/{binding_version}",
            )
        )
        authority = {
            "book_hash": str(book["book_hash"]),
            "budget_hash": str(budget["budget_hash"]),
            "binding_hash": str(binding["binding_hash"]),
        }
        watermark = [
            {
                "commitment_id": str(row["commitment_id"]),
                "version": int(row["version"]),
                "state": str(row["state"]),
                "consumed_amount": format(Decimal(row["consumed_amount"]), "f"),
            }
            for row in sorted(rows, key=lambda value: str(value["commitment_id"]))
        ]
        record = {
            "tenant_id": tenant_id,
            "company_id": company_id,
            "projection_id": projection_id,
            "budget_book_id": str(book["budget_book_id"]),
            "book_version": int(book["book_version"]),
            "budget_id": str(budget["budget_id"]),
            "budget_version": int(budget["budget_version"]),
            "binding_id": binding_id,
            "binding_version": binding_version,
            "mother_project_id": str(book["mother_project_id"]),
            "project_id": str(binding["project_id"]),
            "project_code": str(binding["project_code"]),
            "account_id": str(budget["account_id"]),
            "account_code": str(account["account_code"]),
            "currency": str(budget["approved_currency"]),
            "partition_kind": (
                "MOTHER_DIRECT"
                if str(binding["project_id"]) == str(book["mother_project_id"])
                else "CHILD_PROJECT"
            ),
            "approved_amount": approved,
            "reserved_amount": reserved,
            "committed_amount": committed,
            "posted_amount": posted,
            "available_amount": available,
            "authority_hash": semantic_sha256_hash_ref(authority),
            "watermark_hash": semantic_sha256_hash_ref(watermark),
            "rebuilt_at": rebuilt_at,
        }
        session.execute(
            delete(EOS_BUDGET_EXECUTION_PROJECTION_TABLE).where(
                EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.tenant_id == tenant_id,
                EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.company_id == company_id,
                EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.binding_id == binding_id,
                EOS_BUDGET_EXECUTION_PROJECTION_TABLE.c.binding_version
                == binding_version,
            )
        )
        session.execute(EOS_BUDGET_EXECUTION_PROJECTION_TABLE.insert().values(**record))


def _projection(row: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {"schema_version": BUDGET_EXECUTION_PROJECTION_SCHEMA}
    for key, value in row.items():
        if isinstance(value, Decimal):
            result[key] = format(value, "f")
        elif isinstance(value, (datetime, date)):
            result[key] = value.isoformat()
        elif isinstance(value, uuid.UUID):
            result[key] = str(value)
        else:
            result[key] = value
    return result


def _views(lines: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, Decimal]] = {
        key: {
            field: Decimal(0)
            for field in ("approved", "reserved", "committed", "posted", "available")
        }
        for key in ("DIRECT", "CHILDREN", "CONSOLIDATED")
    }
    for line in lines:
        target = "DIRECT" if line["partition_kind"] == "MOTHER_DIRECT" else "CHILDREN"
        for field in result[target]:
            result[target][field] += Decimal(str(line[f"{field}_amount"]))
            result["CONSOLIDATED"][field] += Decimal(str(line[f"{field}_amount"]))
    return {
        view: {field: format(amount, "f") for field, amount in values.items()}
        for view, values in result.items()
    }


def _conflict(detail: str) -> EosBudgetExecutionError:
    return EosBudgetExecutionError(
        "EOS_BUDGET_EXECUTION_CONFLICT", detail, status_code=409
    )


def _unavailable(detail: str) -> EosBudgetExecutionError:
    return EosBudgetExecutionError(
        "EOS_BUDGET_EXECUTION_UNAVAILABLE", detail, status_code=503
    )


__all__ = [
    "BUDGET_EXECUTION_PROJECTION_SCHEMA",
    "EOS_BUDGET_EXECUTION_PROJECTION_TABLE",
    "EOS_BUDGET_JOURNAL_CONSUMPTION_TABLE",
    "EosBudgetExecutionError",
    "EosBudgetExecutionService",
]
