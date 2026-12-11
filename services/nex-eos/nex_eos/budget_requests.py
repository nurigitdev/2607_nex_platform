from __future__ import annotations

import re
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .accounts import EOS_ACCOUNT_TABLE
from .authorization import AuthorizationSource
from .budget_books import (
    BUDGET_BOOK_POSTING_POLICIES,
    EOS_BUDGET_BOOK_TABLE,
)
from .business_transactions import EOS_METADATA
from .project_work_codes import EOS_PROJECT_COMPANY_BINDING_TABLE
from .projects import EOS_PROJECT_TABLE

BUDGET_REQUEST_AMENDMENT_KINDS = frozenset(
    {"INITIAL", "INCREASE", "DECREASE", "TRANSFER", "POLICY_CHANGE"}
)
BUDGET_REQUEST_STATES = frozenset(
    {"DRAFT", "SUBMITTED", "RETURNED_FOR_CORRECTION", "APPROVED", "REJECTED"}
)
BUDGET_ALLOCATION_TARGETS = frozenset(
    {"MOTHER_DIRECT", "CHILD_PROJECT", "UNALLOCATED_POOL"}
)
BUDGET_CHANGE_DIRECTIONS = frozenset({"INCREASE", "DECREASE"})
BUDGET_REQUEST_CREATE_OPERATION = "FINANCE.BUDGET_REQUEST.CREATE"
BUDGET_REQUEST_REVISE_OPERATION = "FINANCE.BUDGET_REQUEST.REVISE"
BUDGET_REQUEST_SUBMIT_OPERATION = "FINANCE.BUDGET_REQUEST.SUBMIT"
BUDGET_REQUEST_GET_OPERATION = "FINANCE.BUDGET_REQUEST.GET"
BUDGET_REQUEST_LIST_OPERATION = "FINANCE.BUDGET_REQUEST.LIST"
BUDGET_REQUEST_SCOPE = "finance:budget:request"
BUDGET_SUBMIT_SCOPE = "finance:budget:submit"

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_PROJECT_REQUEST_CODE = re.compile(r"^[A-Z0-9]{4}R[0-9]{6}$")
_ACCOUNT_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_MONEY_QUANTUM = Decimal("0.0001")
_MAX_MONEY = Decimal("9999999999999999.9999")


EOS_BUDGET_REQUEST_TABLE = Table(
    "eos_budget_request",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("request_id", Uuid(as_uuid=False), primary_key=True),
    Column("company_id", Uuid(as_uuid=False), nullable=False),
    Column("budget_book_id", Uuid(as_uuid=False), nullable=False),
    Column("amendment_kind", String(24), nullable=False),
    Column("requester_subject_id", String(128), nullable=False),
    Column("state", String(32), nullable=False),
    Column("current_revision_no", Integer, nullable=False),
    Column("submitted_revision_no", Integer, nullable=True),
    Column("version", Integer, nullable=False),
    Column("approval_case_id", Uuid(as_uuid=False), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("submitted_at", DateTime(timezone=True), nullable=True),
    Column("decided_at", DateTime(timezone=True), nullable=True),
    CheckConstraint(
        "amendment_kind IN ('INITIAL','INCREASE','DECREASE','TRANSFER','POLICY_CHANGE')",
        name="ck_eos_budget_request_kind",
    ),
    CheckConstraint(
        "state IN ('DRAFT','SUBMITTED','RETURNED_FOR_CORRECTION','APPROVED','REJECTED')",
        name="ck_eos_budget_request_state",
    ),
)

EOS_BUDGET_REQUEST_REVISION_TABLE = Table(
    "eos_budget_request_revision",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("request_id", Uuid(as_uuid=False), primary_key=True),
    Column("revision_no", Integer, primary_key=True),
    Column("revision_id", Uuid(as_uuid=False), nullable=False),
    Column("predecessor_revision_no", Integer, nullable=True),
    Column("expected_book_version", Integer, nullable=False),
    Column("requested_posting_policy", String(24), nullable=True),
    Column("effective_date", Date, nullable=False),
    Column("rationale", Text, nullable=False),
    Column("attachment_manifest", JSON, nullable=False),
    Column("attachment_manifest_hash", String(71), nullable=False),
    Column("revision_hash", String(71), nullable=False),
    Column("created_by_subject_id", String(128), nullable=False),
    Column("source_kind", String(64), nullable=True),
    Column("source_application_id", Uuid(as_uuid=False), nullable=True),
    Column("source_project_request_code", String(11), nullable=True),
    Column("source_application_revision", Integer, nullable=True),
    Column("source_application_request_hash", String(71), nullable=True),
    Column("source_budget_intent_hash", String(71), nullable=True),
    Column("authority_kind", String(32), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id", "revision_id", name="ux_eos_budget_request_revision_id"
    ),
    UniqueConstraint(
        "tenant_id",
        "request_id",
        "revision_hash",
        name="ux_eos_budget_request_revision_hash",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "request_id"),
        ("eos_budget_request.tenant_id", "eos_budget_request.request_id"),
        name="fk_eos_budget_request_revision",
    ),
    CheckConstraint(
        "(source_kind IS NULL AND source_application_id IS NULL "
        "AND source_project_request_code IS NULL "
        "AND source_application_revision IS NULL "
        "AND source_application_request_hash IS NULL "
        "AND source_budget_intent_hash IS NULL AND authority_kind IS NULL) OR "
        "(source_kind = 'PROJECT_APPLICATION_BUDGET_INTENT' "
        "AND source_application_id IS NOT NULL "
        "AND source_project_request_code IS NOT NULL "
        "AND source_application_revision > 0 "
        "AND source_application_request_hash IS NOT NULL "
        "AND source_budget_intent_hash IS NOT NULL "
        "AND authority_kind = 'PROJECT_COMMITTEE_INITIAL')",
        name="ck_eos_budget_request_source_lineage",
    ),
)

EOS_BUDGET_REQUEST_LINE_TABLE = Table(
    "eos_budget_request_line",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("request_id", Uuid(as_uuid=False), primary_key=True),
    Column("revision_no", Integer, primary_key=True),
    Column("line_no", Integer, primary_key=True),
    Column("allocation_target", String(24), nullable=False),
    Column("change_direction", String(16), nullable=False),
    Column("project_id", Uuid(as_uuid=False), nullable=False),
    Column("project_code", String(11), nullable=False),
    Column("account_id", Uuid(as_uuid=False), nullable=False),
    Column("account_code", String(64), nullable=False),
    Column("currency", String(3), nullable=False),
    Column("amount", Numeric(20, 4), nullable=False),
    Column("current_budget_id", Uuid(as_uuid=False), nullable=True),
    Column("expected_budget_version", Integer, nullable=True),
    Column("current_binding_id", Uuid(as_uuid=False), nullable=True),
    Column("expected_binding_version", Integer, nullable=True),
    Column("line_hash", String(71), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "request_id",
        "revision_no",
        "line_hash",
        name="ux_eos_budget_request_line_hash",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "request_id", "revision_no"),
        (
            "eos_budget_request_revision.tenant_id",
            "eos_budget_request_revision.request_id",
            "eos_budget_request_revision.revision_no",
        ),
        name="fk_eos_budget_request_line_revision",
    ),
)


class EosBudgetRequestError(RuntimeError):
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
class BudgetRequestLineInput:
    allocation_target: str
    change_direction: str
    project_code: str
    account_code: str
    currency: str
    amount: Decimal
    current_budget_id: str | None = None
    expected_budget_version: int | None = None
    current_binding_id: str | None = None
    expected_binding_version: int | None = None


@dataclass(frozen=True)
class BudgetRequestRevisionInput:
    tenant_id: str
    request_id: str
    revision_id: str
    company_id: str
    budget_book_id: str
    amendment_kind: str
    requester_subject_id: str
    expected_book_version: int
    effective_date: date
    rationale: str
    lines: Sequence[BudgetRequestLineInput]
    attachment_manifest: Sequence[Mapping[str, Any]] = ()
    requested_posting_policy: str | None = None
    source_lineage: Mapping[str, Any] | None = None


class SqlAlchemyEosBudgetRequestRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create_draft(
        self,
        value: BudgetRequestRevisionInput,
        *,
        created_at: datetime | None = None,
    ) -> dict[str, Any]:
        now = _instant(created_at)
        try:
            with self._session_factory.begin() as session:
                payload = _resolved_revision(session, value)
                existing = self._get_aggregate(
                    session, payload["tenant_id"], payload["request_id"]
                )
                if existing is not None:
                    projection = self._projection(session, existing)
                    if (
                        projection["current_revision"]["revision_hash"]
                        == payload["revision_hash"]
                    ):
                        return projection
                    raise _conflict(
                        "Budget request identity already has other semantics"
                    )
                aggregate = {
                    "tenant_id": payload["tenant_id"],
                    "request_id": payload["request_id"],
                    "company_id": payload["company_id"],
                    "budget_book_id": payload["budget_book_id"],
                    "amendment_kind": payload["amendment_kind"],
                    "requester_subject_id": payload["requester_subject_id"],
                    "state": "DRAFT",
                    "current_revision_no": 1,
                    "submitted_revision_no": None,
                    "version": 1,
                    "approval_case_id": None,
                    "created_at": now,
                    "updated_at": now,
                    "submitted_at": None,
                    "decided_at": None,
                }
                session.execute(EOS_BUDGET_REQUEST_TABLE.insert().values(**aggregate))
                self._insert_revision(
                    session,
                    payload,
                    revision_no=1,
                    predecessor_revision_no=None,
                    created_at=now,
                )
                return self._projection(session, aggregate)
        except EosBudgetRequestError:
            raise
        except IntegrityError as exc:
            raise _conflict("Budget request identity or revision conflicts") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def create_initial_approved_in_session(
        self,
        session: Session,
        value: BudgetRequestRevisionInput,
        *,
        approval_case_id: str,
        created_at: datetime,
    ) -> dict[str, Any]:
        payload = _resolved_revision(session, value)
        if payload["source_kind"] != "PROJECT_APPLICATION_BUDGET_INTENT":
            raise _invalid("Initial approved Budget request requires Project lineage")
        existing = self._get_aggregate(
            session, payload["tenant_id"], payload["request_id"], for_update=True
        )
        if existing is not None:
            projection = self._projection(session, existing)
            if (
                projection["state"] == "APPROVED"
                and projection["approval_case_id"] == approval_case_id
                and projection["current_revision"]["revision_hash"]
                == payload["revision_hash"]
            ):
                return projection
            raise _conflict("Initial Budget request identity has other semantics")
        now = _instant(created_at)
        aggregate = {
            "tenant_id": payload["tenant_id"],
            "request_id": payload["request_id"],
            "company_id": payload["company_id"],
            "budget_book_id": payload["budget_book_id"],
            "amendment_kind": "INITIAL",
            "requester_subject_id": payload["requester_subject_id"],
            "state": "APPROVED",
            "current_revision_no": 1,
            "submitted_revision_no": 1,
            "version": 1,
            "approval_case_id": _uuid("approval_case_id", approval_case_id),
            "created_at": now,
            "updated_at": now,
            "submitted_at": now,
            "decided_at": now,
        }
        session.execute(EOS_BUDGET_REQUEST_TABLE.insert().values(**aggregate))
        self._insert_revision(
            session,
            payload,
            revision_no=1,
            predecessor_revision_no=None,
            created_at=now,
        )
        return self._projection(session, aggregate)

    def revise_draft(
        self,
        value: BudgetRequestRevisionInput,
        *,
        expected_version: int,
        expected_revision: int,
        actor_subject_id: str,
    ) -> dict[str, Any]:
        expected_version = _positive_int("expected_version", expected_version)
        expected_revision = _positive_int("expected_revision", expected_revision)
        actor = _scoped_id("actor_subject_id", actor_subject_id)
        try:
            with self._session_factory.begin() as session:
                current = self._required_aggregate(
                    session, value.tenant_id, value.request_id, for_update=True
                )
                self._require_owner(current, actor)
                if current["state"] not in {"DRAFT", "RETURNED_FOR_CORRECTION"}:
                    raise _conflict("Only a reviewable Budget request can be revised")
                if (
                    int(current["version"]) != expected_version
                    or int(current["current_revision_no"]) != expected_revision
                ):
                    raise _stale("Budget request revision is stale")
                payload = _resolved_revision(session, value)
                if any(
                    (
                        str(current["company_id"]) != payload["company_id"],
                        str(current["budget_book_id"]) != payload["budget_book_id"],
                        current["amendment_kind"] != payload["amendment_kind"],
                        current["requester_subject_id"]
                        != payload["requester_subject_id"],
                    )
                ):
                    raise _conflict("Budget request identity fields are immutable")
                projection = self._projection(session, current)
                if (
                    projection["current_revision"]["revision_hash"]
                    == payload["revision_hash"]
                ):
                    return projection
                next_revision = expected_revision + 1
                values = {
                    "state": "DRAFT",
                    "current_revision_no": next_revision,
                    "submitted_revision_no": None,
                    "version": expected_version + 1,
                    "approval_case_id": None,
                    "updated_at": datetime.now(UTC),
                    "submitted_at": None,
                    "decided_at": None,
                }
                changed = session.execute(
                    update(EOS_BUDGET_REQUEST_TABLE)
                    .where(
                        EOS_BUDGET_REQUEST_TABLE.c.tenant_id == payload["tenant_id"],
                        EOS_BUDGET_REQUEST_TABLE.c.request_id == payload["request_id"],
                        EOS_BUDGET_REQUEST_TABLE.c.version == expected_version,
                    )
                    .values(**values)
                )
                if changed.rowcount != 1:
                    raise _stale("Budget request revision changed concurrently")
                updated = {**current, **values}
                self._insert_revision(
                    session,
                    payload,
                    revision_no=next_revision,
                    predecessor_revision_no=expected_revision,
                    created_at=values["updated_at"],
                )
                return self._projection(session, updated)
        except EosBudgetRequestError:
            raise
        except IntegrityError as exc:
            raise _conflict("Budget request revision conflicts") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def submit(
        self,
        *,
        tenant_id: str,
        request_id: str,
        requester_subject_id: str,
        expected_version: int,
        expected_revision: int,
        revision_hash: str,
        submitted_at: datetime | None = None,
    ) -> dict[str, Any]:
        identity = (
            _scoped_id("tenant_id", tenant_id),
            _uuid("request_id", request_id),
            _scoped_id("requester_subject_id", requester_subject_id),
            _positive_int("expected_version", expected_version),
            _positive_int("expected_revision", expected_revision),
            _hash_ref("revision_hash", revision_hash),
        )
        now = _instant(submitted_at)
        try:
            with self._session_factory.begin() as session:
                current = self._required_aggregate(
                    session, identity[0], identity[1], for_update=True
                )
                self._require_owner(current, identity[2])
                projection = self._projection(session, current)
                if current["state"] == "SUBMITTED":
                    if (
                        int(current["submitted_revision_no"]) == identity[4]
                        and projection["current_revision"]["revision_hash"]
                        == identity[5]
                    ):
                        return projection
                    raise _conflict("Budget request was submitted differently")
                if current["state"] != "DRAFT":
                    raise _conflict("Only a DRAFT Budget request can be submitted")
                if (
                    int(current["version"]) != identity[3]
                    or int(current["current_revision_no"]) != identity[4]
                    or projection["current_revision"]["revision_hash"] != identity[5]
                ):
                    raise _stale("Budget request submit revision is stale")
                values = {
                    "state": "SUBMITTED",
                    "submitted_revision_no": identity[4],
                    "version": identity[3] + 1,
                    "updated_at": now,
                    "submitted_at": now,
                }
                session.execute(
                    update(EOS_BUDGET_REQUEST_TABLE)
                    .where(
                        EOS_BUDGET_REQUEST_TABLE.c.tenant_id == identity[0],
                        EOS_BUDGET_REQUEST_TABLE.c.request_id == identity[1],
                    )
                    .values(**values)
                )
                return self._projection(session, {**current, **values})
        except EosBudgetRequestError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def get(self, *, tenant_id: str, request_id: str) -> dict[str, Any]:
        try:
            with self._session_factory() as session:
                aggregate = self._required_aggregate(session, tenant_id, request_id)
                return self._projection(session, aggregate)
        except EosBudgetRequestError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def list_for_owner(
        self, *, tenant_id: str, requester_subject_id: str
    ) -> list[dict[str, Any]]:
        tenant = _scoped_id("tenant_id", tenant_id)
        owner = _scoped_id("requester_subject_id", requester_subject_id)
        try:
            with self._session_factory() as session:
                rows = session.execute(
                    select(EOS_BUDGET_REQUEST_TABLE)
                    .where(
                        EOS_BUDGET_REQUEST_TABLE.c.tenant_id == tenant,
                        EOS_BUDGET_REQUEST_TABLE.c.requester_subject_id == owner,
                    )
                    .order_by(EOS_BUDGET_REQUEST_TABLE.c.updated_at.desc())
                ).mappings()
                return [self._projection(session, dict(row)) for row in rows]
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def bind_approval_case(
        self,
        *,
        tenant_id: str,
        request_id: str,
        revision_no: int,
        approval_case_id: str,
    ) -> dict[str, Any]:
        tenant = _scoped_id("tenant_id", tenant_id)
        request = _uuid("request_id", request_id)
        revision = _positive_int("revision_no", revision_no)
        approval_case = _uuid("approval_case_id", approval_case_id)
        try:
            with self._session_factory.begin() as session:
                aggregate = self._required_aggregate(
                    session, tenant, request, for_update=True
                )
                if (
                    aggregate["state"] != "SUBMITTED"
                    or int(aggregate["submitted_revision_no"] or 0) != revision
                ):
                    raise _conflict(
                        "Approval case requires the exact submitted Budget revision"
                    )
                existing = aggregate["approval_case_id"]
                if existing is not None:
                    if str(existing) != approval_case:
                        raise _conflict(
                            "Budget request is already bound to another approval case"
                        )
                    return self._projection(session, aggregate)
                values = {
                    "approval_case_id": approval_case,
                    "version": int(aggregate["version"]) + 1,
                    "updated_at": datetime.now(UTC),
                }
                session.execute(
                    update(EOS_BUDGET_REQUEST_TABLE)
                    .where(
                        EOS_BUDGET_REQUEST_TABLE.c.tenant_id == tenant,
                        EOS_BUDGET_REQUEST_TABLE.c.request_id == request,
                        EOS_BUDGET_REQUEST_TABLE.c.version == aggregate["version"],
                    )
                    .values(**values)
                )
                return self._projection(session, {**aggregate, **values})
        except EosBudgetRequestError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def load_for_activation_in_session(
        self,
        session: Session,
        *,
        tenant_id: str,
        request_id: str,
        revision_no: int,
    ) -> dict[str, Any]:
        aggregate = self._required_aggregate(
            session, tenant_id, request_id, for_update=True
        )
        revision = _positive_int("revision_no", revision_no)
        if (
            aggregate["state"] not in {"SUBMITTED", "APPROVED"}
            or int(aggregate["submitted_revision_no"] or 0) != revision
            or int(aggregate["current_revision_no"]) != revision
        ):
            raise _conflict(
                "Budget activation requires the exact current submitted revision"
            )
        return self._projection(session, aggregate)

    def mark_approved_in_session(
        self,
        session: Session,
        *,
        tenant_id: str,
        request_id: str,
        approval_case_id: str,
        decided_at: datetime,
    ) -> dict[str, Any]:
        aggregate = self._required_aggregate(
            session, tenant_id, request_id, for_update=True
        )
        approval_case = _uuid("approval_case_id", approval_case_id)
        if str(aggregate["approval_case_id"]) != approval_case:
            raise _conflict("Approval proof does not belong to this Budget request")
        if aggregate["state"] == "APPROVED":
            return self._projection(session, aggregate)
        if aggregate["state"] != "SUBMITTED":
            raise _conflict("Only a SUBMITTED Budget request can be approved")
        values = {
            "state": "APPROVED",
            "version": int(aggregate["version"]) + 1,
            "updated_at": decided_at,
            "decided_at": decided_at,
        }
        session.execute(
            update(EOS_BUDGET_REQUEST_TABLE)
            .where(
                EOS_BUDGET_REQUEST_TABLE.c.tenant_id == aggregate["tenant_id"],
                EOS_BUDGET_REQUEST_TABLE.c.request_id == aggregate["request_id"],
                EOS_BUDGET_REQUEST_TABLE.c.version == aggregate["version"],
            )
            .values(**values)
        )
        return self._projection(session, {**aggregate, **values})

    @staticmethod
    def _get_aggregate(
        session: Session, tenant_id: str, request_id: str, *, for_update=False
    ) -> dict[str, Any] | None:
        query = select(EOS_BUDGET_REQUEST_TABLE).where(
            EOS_BUDGET_REQUEST_TABLE.c.tenant_id == _scoped_id("tenant_id", tenant_id),
            EOS_BUDGET_REQUEST_TABLE.c.request_id == _uuid("request_id", request_id),
        )
        if for_update:
            query = query.with_for_update()
        row = session.execute(query).mappings().one_or_none()
        return None if row is None else dict(row)

    def _required_aggregate(
        self, session: Session, tenant_id: str, request_id: str, *, for_update=False
    ) -> dict[str, Any]:
        row = self._get_aggregate(session, tenant_id, request_id, for_update=for_update)
        if row is None:
            raise _not_found("Budget request was not found")
        return row

    @staticmethod
    def _require_owner(aggregate: Mapping[str, Any], actor: str) -> None:
        if aggregate["requester_subject_id"] != actor:
            raise _forbidden("Only the Budget requester can change this request")

    @staticmethod
    def _insert_revision(
        session: Session,
        payload: Mapping[str, Any],
        *,
        revision_no: int,
        predecessor_revision_no: int | None,
        created_at: datetime,
    ) -> None:
        session.execute(
            EOS_BUDGET_REQUEST_REVISION_TABLE.insert().values(
                tenant_id=payload["tenant_id"],
                request_id=payload["request_id"],
                revision_no=revision_no,
                revision_id=payload["revision_id"],
                predecessor_revision_no=predecessor_revision_no,
                expected_book_version=payload["expected_book_version"],
                requested_posting_policy=payload["requested_posting_policy"],
                effective_date=payload["effective_date"],
                rationale=payload["rationale"],
                attachment_manifest=payload["attachment_manifest"],
                attachment_manifest_hash=payload["attachment_manifest_hash"],
                revision_hash=payload["revision_hash"],
                created_by_subject_id=payload["requester_subject_id"],
                source_kind=payload["source_kind"],
                source_application_id=payload["source_application_id"],
                source_project_request_code=payload["source_project_request_code"],
                source_application_revision=payload["source_application_revision"],
                source_application_request_hash=payload[
                    "source_application_request_hash"
                ],
                source_budget_intent_hash=payload["source_budget_intent_hash"],
                authority_kind=payload["authority_kind"],
                created_at=created_at,
            )
        )
        if payload["lines"]:
            session.execute(
                EOS_BUDGET_REQUEST_LINE_TABLE.insert(),
                [
                    {
                        "tenant_id": payload["tenant_id"],
                        "request_id": payload["request_id"],
                        "revision_no": revision_no,
                        **line,
                    }
                    for line in payload["lines"]
                ],
            )

    @staticmethod
    def _projection(session: Session, aggregate: Mapping[str, Any]) -> dict[str, Any]:
        revision = (
            session.execute(
                select(EOS_BUDGET_REQUEST_REVISION_TABLE).where(
                    EOS_BUDGET_REQUEST_REVISION_TABLE.c.tenant_id
                    == aggregate["tenant_id"],
                    EOS_BUDGET_REQUEST_REVISION_TABLE.c.request_id
                    == aggregate["request_id"],
                    EOS_BUDGET_REQUEST_REVISION_TABLE.c.revision_no
                    == aggregate["current_revision_no"],
                )
            )
            .mappings()
            .one()
        )
        lines = session.execute(
            select(EOS_BUDGET_REQUEST_LINE_TABLE)
            .where(
                EOS_BUDGET_REQUEST_LINE_TABLE.c.tenant_id == aggregate["tenant_id"],
                EOS_BUDGET_REQUEST_LINE_TABLE.c.request_id == aggregate["request_id"],
                EOS_BUDGET_REQUEST_LINE_TABLE.c.revision_no
                == aggregate["current_revision_no"],
            )
            .order_by(EOS_BUDGET_REQUEST_LINE_TABLE.c.line_no)
        ).mappings()
        return _projection(aggregate, revision, list(lines))


class EosBudgetRequestService:
    def __init__(
        self,
        *,
        repository: SqlAlchemyEosBudgetRequestRepository,
        authorization_source: AuthorizationSource,
    ) -> None:
        self._repository = repository
        self._authorization_source = authorization_source

    def create_draft(self, value: BudgetRequestRevisionInput) -> dict[str, Any]:
        self._authorize(
            value.tenant_id, value.requester_subject_id, BUDGET_REQUEST_SCOPE
        )
        return self._repository.create_draft(value)

    def revise_draft(
        self,
        value: BudgetRequestRevisionInput,
        *,
        expected_version: int,
        expected_revision: int,
        actor_subject_id: str,
    ) -> dict[str, Any]:
        self._authorize(value.tenant_id, actor_subject_id, BUDGET_REQUEST_SCOPE)
        return self._repository.revise_draft(
            value,
            expected_version=expected_version,
            expected_revision=expected_revision,
            actor_subject_id=actor_subject_id,
        )

    def submit(self, **kwargs) -> dict[str, Any]:
        self._authorize(
            kwargs.get("tenant_id"),
            kwargs.get("requester_subject_id"),
            BUDGET_SUBMIT_SCOPE,
        )
        return self._repository.submit(**kwargs)

    def get(self, *, tenant_id: str, request_id: str) -> dict[str, Any]:
        return self._repository.get(tenant_id=tenant_id, request_id=request_id)

    def list_for_owner(
        self, *, tenant_id: str, requester_subject_id: str
    ) -> list[dict[str, Any]]:
        return self._repository.list_for_owner(
            tenant_id=tenant_id, requester_subject_id=requester_subject_id
        )

    def _authorize(self, tenant_id: object, subject_id: object, scope: str) -> None:
        tenant = _scoped_id("tenant_id", tenant_id)
        subject = _scoped_id("subject_id", subject_id)
        try:
            effective = self._authorization_source.effective_authorization(
                tenant_id=tenant, subject_id=subject
            )
        except Exception as exc:
            raise _unavailable("OA Budget authorization is unavailable") from exc
        if not effective.get("active") or effective.get("tenant_id") != tenant:
            raise _forbidden("Budget requester is inactive or outside Tenant scope")
        if scope not in set(effective.get("scopes", ())):
            raise _forbidden(f"Budget requester lacks {scope}")


def _resolved_revision(
    session: Session, value: BudgetRequestRevisionInput
) -> dict[str, Any]:
    tenant = _scoped_id("tenant_id", value.tenant_id)
    company = _uuid("company_id", value.company_id)
    request = _uuid("request_id", value.request_id)
    amendment = _choice(
        "amendment_kind", value.amendment_kind, BUDGET_REQUEST_AMENDMENT_KINDS
    )
    owner = _scoped_id("requester_subject_id", value.requester_subject_id)
    expected_book_version = _positive_int(
        "expected_book_version", value.expected_book_version
    )
    effective = _date("effective_date", value.effective_date)
    book = (
        session.execute(
            select(EOS_BUDGET_BOOK_TABLE).where(
                EOS_BUDGET_BOOK_TABLE.c.tenant_id == tenant,
                EOS_BUDGET_BOOK_TABLE.c.company_id == company,
                EOS_BUDGET_BOOK_TABLE.c.budget_book_id
                == _uuid("budget_book_id", value.budget_book_id),
                EOS_BUDGET_BOOK_TABLE.c.book_version == expected_book_version,
            )
        )
        .mappings()
        .one_or_none()
    )
    if book is None:
        raise _not_found("Exact annual Budget Book revision was not found")
    if book["state"] != "ACTIVE":
        raise _conflict("Budget request requires an ACTIVE Budget Book")
    if not (
        int(book["fiscal_year"]) == effective.year
        and book["effective_from"] <= effective
        and (book["effective_until"] is None or effective <= book["effective_until"])
    ):
        raise _conflict("Budget request effective date is outside the Book revision")

    requested_policy = value.requested_posting_policy
    if amendment == "POLICY_CHANGE":
        requested_policy = _choice(
            "requested_posting_policy",
            requested_policy,
            BUDGET_BOOK_POSTING_POLICIES,
        )
        if requested_policy == book["posting_policy"]:
            raise _conflict("Policy change must select a different posting policy")
        if value.lines:
            raise _invalid("POLICY_CHANGE cannot contain amount lines")
    elif requested_policy is not None:
        raise _invalid("Only POLICY_CHANGE can request a posting policy")
    elif not value.lines:
        raise _invalid("Budget amount request requires at least one line")

    lines = [
        _resolved_line(
            session,
            tenant=tenant,
            company=company,
            book=book,
            amendment=amendment,
            effective=effective,
            line_no=index,
            value=line,
        )
        for index, line in enumerate(value.lines, 1)
    ]
    _require_amendment_semantics(amendment, lines)
    attachments = _attachments(value.attachment_manifest)
    source_lineage = _source_lineage(value.source_lineage)
    attachment_hash = semantic_sha256_hash_ref(attachments)
    revision_payload = {
        "schema_version": "eos_budget_request_revision.v1",
        "tenant_id": tenant,
        "request_id": request,
        "revision_id": _uuid("revision_id", value.revision_id),
        "company_id": company,
        "budget_book_id": str(book["budget_book_id"]),
        "amendment_kind": amendment,
        "requester_subject_id": owner,
        "expected_book_version": expected_book_version,
        "requested_posting_policy": requested_policy,
        "effective_date": effective.isoformat(),
        "rationale": _text("rationale", value.rationale, 4000),
        "attachment_manifest": attachments,
        "attachment_manifest_hash": attachment_hash,
        "lines": lines,
        **source_lineage,
    }
    semantic_payload = {
        **revision_payload,
        "lines": [
            {
                key: str(item) if isinstance(item, Decimal) else item
                for key, item in line.items()
            }
            for line in lines
        ],
    }
    revision_hash = semantic_sha256_hash_ref(
        {"domain": "EOS-BUDGET-REQUEST-REVISION-V1", **semantic_payload}
    )
    return {
        **revision_payload,
        "effective_date": effective,
        "revision_hash": revision_hash,
    }


def _resolved_line(
    session: Session,
    *,
    tenant: str,
    company: str,
    book: Mapping[str, Any],
    amendment: str,
    effective: date,
    line_no: int,
    value: BudgetRequestLineInput,
) -> dict[str, Any]:
    target = _choice(
        "allocation_target", value.allocation_target, BUDGET_ALLOCATION_TARGETS
    )
    direction = _choice(
        "change_direction", value.change_direction, BUDGET_CHANGE_DIRECTIONS
    )
    project_code = _pattern("project_code", value.project_code, _PROJECT_CODE)
    project = (
        session.execute(
            select(EOS_PROJECT_TABLE).where(
                EOS_PROJECT_TABLE.c.tenant_id == tenant,
                EOS_PROJECT_TABLE.c.project_code == project_code,
            )
        )
        .mappings()
        .one_or_none()
    )
    if project is None or project["status"] != "ACTIVE":
        raise _not_found("Active Budget Project was not found")
    mother_id = str(book["mother_project_id"])
    if target in {"MOTHER_DIRECT", "UNALLOCATED_POOL"}:
        if str(project["project_id"]) != mother_id:
            raise _conflict(f"{target} must reference the annual Mother Project")
    elif str(project["parent_project_id"] or "") != mother_id:
        raise _conflict("CHILD_PROJECT must be an active direct child of the Mother")
    if target == "MOTHER_DIRECT" and book["posting_policy"] == "CHILD_ONLY":
        raise _conflict("CHILD_ONLY does not admit MOTHER_DIRECT authority")
    binding = session.scalar(
        select(EOS_PROJECT_COMPANY_BINDING_TABLE.c.binding_id).where(
            EOS_PROJECT_COMPANY_BINDING_TABLE.c.tenant_id == tenant,
            EOS_PROJECT_COMPANY_BINDING_TABLE.c.project_id == project["project_id"],
            EOS_PROJECT_COMPANY_BINDING_TABLE.c.company_id == company,
            EOS_PROJECT_COMPANY_BINDING_TABLE.c.state == "APPROVED",
            EOS_PROJECT_COMPANY_BINDING_TABLE.c.valid_from <= effective,
            (
                EOS_PROJECT_COMPANY_BINDING_TABLE.c.valid_until.is_(None)
                | (EOS_PROJECT_COMPANY_BINDING_TABLE.c.valid_until >= effective)
            ),
        )
    )
    if binding is None:
        raise _conflict("Budget Project lacks an effective Company binding")
    account_code = _pattern("account_code", value.account_code, _ACCOUNT_CODE)
    account = (
        session.execute(
            select(EOS_ACCOUNT_TABLE).where(
                EOS_ACCOUNT_TABLE.c.tenant_id == tenant,
                EOS_ACCOUNT_TABLE.c.account_code == account_code,
                EOS_ACCOUNT_TABLE.c.status == "ACTIVE",
                EOS_ACCOUNT_TABLE.c.effective_from <= effective,
                (
                    EOS_ACCOUNT_TABLE.c.effective_until.is_(None)
                    | (EOS_ACCOUNT_TABLE.c.effective_until >= effective)
                ),
            )
        )
        .mappings()
        .one_or_none()
    )
    if account is None:
        raise _not_found("Effective Company COA Account was not found")
    current_budget_id, expected_budget_version = _revision_pair(
        "budget", value.current_budget_id, value.expected_budget_version
    )
    current_binding_id, expected_binding_version = _revision_pair(
        "binding", value.current_binding_id, value.expected_binding_version
    )
    line = {
        "line_no": line_no,
        "allocation_target": target,
        "change_direction": direction,
        "project_id": str(project["project_id"]),
        "project_code": project_code,
        "account_id": str(account["account_id"]),
        "account_code": account_code,
        "currency": _pattern("currency", value.currency, _CURRENCY),
        "amount": _money("amount", value.amount),
        "current_budget_id": current_budget_id,
        "expected_budget_version": expected_budget_version,
        "current_binding_id": current_binding_id,
        "expected_binding_version": expected_binding_version,
    }
    line["line_hash"] = semantic_sha256_hash_ref(
        {
            "domain": "EOS-BUDGET-REQUEST-LINE-V1",
            **{
                key: str(item) if isinstance(item, Decimal) else item
                for key, item in line.items()
            },
            "amendment_kind": amendment,
        }
    )
    return line


def _require_amendment_semantics(
    amendment: str, lines: Sequence[Mapping[str, Any]]
) -> None:
    directions = {line["change_direction"] for line in lines}
    if amendment in {"INITIAL", "INCREASE"} and directions != {"INCREASE"}:
        raise _invalid(f"{amendment} requires only INCREASE lines")
    if amendment == "DECREASE" and directions != {"DECREASE"}:
        raise _invalid("DECREASE requires only DECREASE lines")
    if amendment == "TRANSFER":
        if directions != {"INCREASE", "DECREASE"}:
            raise _invalid("TRANSFER requires INCREASE and DECREASE lines")
        totals: dict[str, dict[str, Decimal]] = defaultdict(
            lambda: {"INCREASE": Decimal(0), "DECREASE": Decimal(0)}
        )
        for line in lines:
            totals[str(line["currency"])][str(line["change_direction"])] += Decimal(
                line["amount"]
            )
        if any(value["INCREASE"] != value["DECREASE"] for value in totals.values()):
            raise _invalid("TRANSFER must balance by currency")


def _attachments(values: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    result = []
    seen = set()
    for value in values:
        if not isinstance(value, Mapping) or set(value) != {
            "object_ref",
            "size",
            "media_type",
            "content_hash",
        }:
            raise _invalid("attachment_manifest entries are malformed")
        object_ref = _text("attachment.object_ref", value.get("object_ref"), 512)
        if object_ref in seen:
            raise _invalid("attachment object_ref values must be unique")
        seen.add(object_ref)
        size = value.get("size")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise _invalid("attachment.size must be non-negative")
        result.append(
            {
                "object_ref": object_ref,
                "size": size,
                "media_type": _text(
                    "attachment.media_type", value.get("media_type"), 128
                ),
                "content_hash": _hash_ref(
                    "attachment.content_hash", value.get("content_hash")
                ),
            }
        )
    return result


def _source_lineage(value: Mapping[str, Any] | None) -> dict[str, Any]:
    fields = {
        "source_kind",
        "source_application_id",
        "source_project_request_code",
        "source_application_revision",
        "source_application_request_hash",
        "source_budget_intent_hash",
        "authority_kind",
    }
    if value is None:
        return {field: None for field in fields}
    if not isinstance(value, Mapping) or set(value) != fields:
        raise _invalid("Budget request source lineage fields are invalid")
    if (
        value.get("source_kind") != "PROJECT_APPLICATION_BUDGET_INTENT"
        or value.get("authority_kind") != "PROJECT_COMMITTEE_INITIAL"
    ):
        raise _invalid("Budget request source lineage kind is unsupported")
    return {
        "source_kind": "PROJECT_APPLICATION_BUDGET_INTENT",
        "source_application_id": _uuid(
            "source_application_id", value.get("source_application_id")
        ),
        "source_project_request_code": _pattern(
            "source_project_request_code",
            value.get("source_project_request_code"),
            _PROJECT_REQUEST_CODE,
        ),
        "source_application_revision": _positive_int(
            "source_application_revision",
            value.get("source_application_revision"),
        ),
        "source_application_request_hash": _hash_ref(
            "source_application_request_hash",
            value.get("source_application_request_hash"),
        ),
        "source_budget_intent_hash": _hash_ref(
            "source_budget_intent_hash", value.get("source_budget_intent_hash")
        ),
        "authority_kind": "PROJECT_COMMITTEE_INITIAL",
    }


def _projection(
    aggregate: Mapping[str, Any],
    revision: Mapping[str, Any],
    lines: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    return {
        "tenant_id": str(aggregate["tenant_id"]),
        "request_id": str(aggregate["request_id"]),
        "company_id": str(aggregate["company_id"]),
        "budget_book_id": str(aggregate["budget_book_id"]),
        "amendment_kind": str(aggregate["amendment_kind"]),
        "requester_subject_id": str(aggregate["requester_subject_id"]),
        "state": str(aggregate["state"]),
        "current_revision_no": int(aggregate["current_revision_no"]),
        "submitted_revision_no": aggregate["submitted_revision_no"],
        "version": int(aggregate["version"]),
        "approval_case_id": (
            None
            if aggregate["approval_case_id"] is None
            else str(aggregate["approval_case_id"])
        ),
        "current_revision": {
            "revision_id": str(revision["revision_id"]),
            "revision_no": int(revision["revision_no"]),
            "predecessor_revision_no": revision["predecessor_revision_no"],
            "expected_book_version": int(revision["expected_book_version"]),
            "requested_posting_policy": revision["requested_posting_policy"],
            "effective_date": revision["effective_date"].isoformat(),
            "rationale": str(revision["rationale"]),
            "attachment_manifest": list(revision["attachment_manifest"]),
            "attachment_manifest_hash": str(revision["attachment_manifest_hash"]),
            "revision_hash": str(revision["revision_hash"]),
            "source_kind": revision["source_kind"],
            "source_application_id": (
                None
                if revision["source_application_id"] is None
                else str(revision["source_application_id"])
            ),
            "source_project_request_code": revision["source_project_request_code"],
            "source_application_revision": revision["source_application_revision"],
            "source_application_request_hash": revision[
                "source_application_request_hash"
            ],
            "source_budget_intent_hash": revision["source_budget_intent_hash"],
            "authority_kind": revision["authority_kind"],
            "lines": [
                {
                    key: (
                        None
                        if value is None
                        else (
                            str(value)
                            if key.endswith("_id") or isinstance(value, Decimal)
                            else value
                        )
                    )
                    for key, value in dict(line).items()
                    if key not in {"tenant_id", "request_id", "revision_no"}
                }
                for line in lines
            ],
        },
    }


def _revision_pair(
    field: str, identity: object, version: object
) -> tuple[str | None, int | None]:
    if identity is None and version is None:
        return None, None
    if identity is None or version is None:
        raise _invalid(f"{field} identity and version must be supplied together")
    return _uuid(f"current_{field}_id", identity), _positive_int(
        f"expected_{field}_version", version
    )


def _instant(value: datetime | None) -> datetime:
    result = value or datetime.now(UTC)
    if not isinstance(result, datetime) or result.tzinfo is None:
        raise _invalid("timestamp must be timezone-aware")
    return result


def _date(field: str, value: object) -> date:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise _invalid(f"{field} must be a date")
    return value


def _money(field: str, value: object) -> Decimal:
    if isinstance(value, bool):
        raise _invalid(f"{field} must be a positive amount")
    try:
        amount = Decimal(str(value)).quantize(_MONEY_QUANTUM)
    except (InvalidOperation, ValueError) as exc:
        raise _invalid(f"{field} must be a positive amount") from exc
    if amount <= 0 or amount > _MAX_MONEY:
        raise _invalid(f"{field} must be a positive amount")
    return amount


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
    return _pattern(field, value, _SCOPED_ID)


def _pattern(field: str, value: object, pattern: re.Pattern[str]) -> str:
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


def _hash_ref(field: str, value: object) -> str:
    try:
        return validate_hash_ref(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(f"{field} must be a sha256 hash reference") from exc


def _invalid(detail: str) -> EosBudgetRequestError:
    return EosBudgetRequestError("EOS_BUDGET_REQUEST_INVALID", detail, status_code=422)


def _not_found(detail: str) -> EosBudgetRequestError:
    return EosBudgetRequestError(
        "EOS_BUDGET_REQUEST_NOT_FOUND", detail, status_code=404
    )


def _forbidden(detail: str) -> EosBudgetRequestError:
    return EosBudgetRequestError(
        "EOS_BUDGET_REQUEST_FORBIDDEN", detail, status_code=403
    )


def _conflict(detail: str) -> EosBudgetRequestError:
    return EosBudgetRequestError("EOS_BUDGET_REQUEST_CONFLICT", detail, status_code=409)


def _stale(detail: str) -> EosBudgetRequestError:
    return EosBudgetRequestError("EOS_BUDGET_REQUEST_STALE", detail, status_code=409)


def _unavailable(
    detail: str = "Budget request persistence is unavailable",
) -> EosBudgetRequestError:
    return EosBudgetRequestError(
        "EOS_BUDGET_REQUEST_UNAVAILABLE",
        detail,
        status_code=503,
        retryable=True,
    )


__all__ = [
    "BUDGET_ALLOCATION_TARGETS",
    "BUDGET_CHANGE_DIRECTIONS",
    "BUDGET_REQUEST_AMENDMENT_KINDS",
    "BUDGET_REQUEST_CREATE_OPERATION",
    "BUDGET_REQUEST_GET_OPERATION",
    "BUDGET_REQUEST_LIST_OPERATION",
    "BUDGET_REQUEST_REVISE_OPERATION",
    "BUDGET_REQUEST_STATES",
    "BUDGET_REQUEST_SUBMIT_OPERATION",
    "EOS_BUDGET_REQUEST_LINE_TABLE",
    "EOS_BUDGET_REQUEST_REVISION_TABLE",
    "EOS_BUDGET_REQUEST_TABLE",
    "BudgetRequestLineInput",
    "BudgetRequestRevisionInput",
    "EosBudgetRequestError",
    "EosBudgetRequestService",
    "SqlAlchemyEosBudgetRequestRepository",
]
