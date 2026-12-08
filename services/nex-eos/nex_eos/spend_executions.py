from __future__ import annotations

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    func,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .approved_documents import EOS_APPROVED_DOCUMENT_TABLE
from .attachments import (
    EOS_OBJECT_READY_STATUS,
    ObjectRefResolver,
    ResolvedObjectRef,
)
from .business_numbers import EosBusinessNumberError, EosBusinessNumberService
from .business_transactions import EOS_METADATA
from .project_authorization import (
    EosProjectAuthorizationError,
    EosProjectAuthorizationGate,
)
from .projects import EOS_PROJECT_TABLE

SPEND_EXECUTION_STATES = frozenset(
    {"DRAFT", "RECORDED", "EVIDENCE_READY", "VOUCHER_LINKED", "POSTED", "CANCELLED"}
)
SPEND_EXECUTION_ACTIVE_STATES = frozenset(
    {"RECORDED", "EVIDENCE_READY", "VOUCHER_LINKED", "POSTED"}
)
SPEND_EVIDENCE_TYPES = frozenset(
    {"RECEIPT", "TAX_INVOICE", "CARD_RECEIPT", "CONTRACT", "OTHER"}
)
SPEND_EXECUTION_RECORD_ACTION = "finance:spend-execution:record"
SPEND_EXECUTION_EVIDENCE_PURPOSE = "EOS_SPEND_EXECUTION_EVIDENCE"

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")
_OPAQUE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{15,255}$")
_MEDIA_TYPE = re.compile(r"^[a-z0-9][a-z0-9.+-]{0,63}/[a-z0-9][a-z0-9.+-]{0,127}$")
_MONEY_QUANTUM = Decimal("0.0001")
_MAX_MONEY = Decimal("9999999999999999.9999")


EOS_SPEND_EXECUTION_TABLE = Table(
    "eos_spend_execution",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("execution_id", Uuid(as_uuid=False), primary_key=True),
    Column("company_id", Uuid(as_uuid=False), nullable=False),
    Column("envelope_id", Uuid(as_uuid=False), nullable=False),
    Column("spend_execution_no", String(24), nullable=True),
    Column("recorder_subject_id", String(128), nullable=False),
    Column("state", String(24), nullable=False),
    Column("execution_date", Date, nullable=False),
    Column("original_currency", String(3), nullable=False),
    Column("executed_amount", Numeric(20, 4), nullable=False),
    Column("source_type", String(32), nullable=False),
    Column("source_ref", String(256), nullable=True),
    Column("replay_key", String(256), nullable=False),
    Column("approved_document_hash", String(71), nullable=False),
    Column("project_set_hash", String(71), nullable=False),
    Column("semantic_hash", String(71), nullable=False),
    Column("authorization_hash", String(71), nullable=True),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=True),
    Column("cancelled_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint(
        "tenant_id", "company_id", "replay_key", name="ux_eos_spend_replay"
    ),
    UniqueConstraint(
        "tenant_id",
        "company_id",
        "spend_execution_no",
        name="ux_eos_spend_number",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "company_id"),
        ("eos_legal_entity.tenant_id", "eos_legal_entity.company_id"),
        name="fk_eos_spend_company",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "envelope_id"),
        (
            "eos_approved_document_envelope.tenant_id",
            "eos_approved_document_envelope.envelope_id",
        ),
        name="fk_eos_spend_envelope",
    ),
    CheckConstraint(
        "state IN ('DRAFT', 'RECORDED', 'EVIDENCE_READY', 'VOUCHER_LINKED', "
        "'POSTED', 'CANCELLED')",
        name="ck_eos_spend_state",
    ),
    CheckConstraint("executed_amount > 0", name="ck_eos_spend_amount"),
    CheckConstraint(
        "spend_execution_no IS NULL OR length(spend_execution_no) = 24",
        name="ck_eos_spend_number_shape",
    ),
    CheckConstraint("version > 0", name="ck_eos_spend_version"),
)
Index(
    "ix_eos_spend_envelope_state",
    EOS_SPEND_EXECUTION_TABLE.c.tenant_id,
    EOS_SPEND_EXECUTION_TABLE.c.envelope_id,
    EOS_SPEND_EXECUTION_TABLE.c.state,
)


EOS_SPEND_ALLOCATION_TABLE = Table(
    "eos_spend_allocation",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("execution_id", Uuid(as_uuid=False), primary_key=True),
    Column("project_id", Uuid(as_uuid=False), primary_key=True),
    Column("project_code", String(11), nullable=False),
    Column("allocated_amount", Numeric(20, 4), nullable=False),
    Column("allocation_hash", String(71), nullable=False),
    ForeignKeyConstraint(
        ("tenant_id", "execution_id"),
        ("eos_spend_execution.tenant_id", "eos_spend_execution.execution_id"),
        name="fk_eos_spend_allocation_execution",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "project_id"),
        ("eos_project.tenant_id", "eos_project.project_id"),
        name="fk_eos_spend_allocation_project",
    ),
    UniqueConstraint(
        "tenant_id",
        "execution_id",
        "project_code",
        name="ux_eos_spend_allocation_code",
    ),
    CheckConstraint("allocated_amount > 0", name="ck_eos_spend_allocation_amount"),
)


EOS_SPEND_EVIDENCE_TABLE = Table(
    "eos_spend_evidence",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("evidence_id", Uuid(as_uuid=False), primary_key=True),
    Column("company_id", Uuid(as_uuid=False), nullable=False),
    Column("execution_id", Uuid(as_uuid=False), nullable=False),
    Column("evidence_type", String(24), nullable=False),
    Column("source_identity", String(256), nullable=True),
    Column("external_document_no", String(256), nullable=True),
    Column("issue_date", Date, nullable=True),
    Column("evidence_amount", Numeric(20, 4), nullable=True),
    Column("evidence_currency", String(3), nullable=True),
    Column("object_ref", String(256), nullable=False),
    Column("storage_owner", String(128), nullable=False),
    Column("object_version_ref", String(128), nullable=True),
    Column("display_name", String(512), nullable=False),
    Column("media_type", String(192), nullable=False),
    Column("size_bytes", BigInteger, nullable=False),
    Column("content_sha256", String(64), nullable=False),
    Column("source_fingerprint", String(71), nullable=False),
    Column("evidence_hash", String(71), nullable=False),
    Column("created_by_subject_id", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ("tenant_id", "execution_id"),
        ("eos_spend_execution.tenant_id", "eos_spend_execution.execution_id"),
        name="fk_eos_spend_evidence_execution",
        ondelete="RESTRICT",
    ),
    UniqueConstraint(
        "tenant_id",
        "company_id",
        "source_fingerprint",
        name="ux_eos_spend_evidence_fingerprint",
    ),
    UniqueConstraint(
        "tenant_id", "execution_id", "object_ref", name="ux_eos_spend_evidence_object"
    ),
    CheckConstraint(
        "evidence_type IN ('RECEIPT', 'TAX_INVOICE', 'CARD_RECEIPT', "
        "'CONTRACT', 'OTHER')",
        name="ck_eos_spend_evidence_type",
    ),
    CheckConstraint("size_bytes >= 0", name="ck_eos_spend_evidence_size"),
    CheckConstraint(
        "((evidence_amount IS NULL AND evidence_currency IS NULL) OR "
        "(evidence_amount > 0 AND evidence_currency IS NOT NULL))",
        name="ck_eos_spend_evidence_money",
    ),
)


class EosSpendExecutionError(RuntimeError):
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
class SpendAllocationInput:
    project_id: str
    project_code: str
    allocated_amount: Decimal


@dataclass(frozen=True)
class SpendExecutionDraftInput:
    tenant_id: str
    execution_id: str
    company_id: str
    envelope_id: str
    recorder_subject_id: str
    execution_date: date
    original_currency: str
    executed_amount: Decimal
    allocations: Sequence[SpendAllocationInput]
    replay_key: str
    approved_document_hash: str
    source_type: str = "OTHER"
    source_ref: str | None = None


@dataclass(frozen=True)
class SpendEvidenceInput:
    evidence_id: str
    evidence_type: str
    object_ref: str
    display_name: str
    media_type: str
    size_bytes: int
    content_sha256: str
    source_identity: str | None = None
    external_document_no: str | None = None
    issue_date: date | None = None
    evidence_amount: Decimal | None = None
    evidence_currency: str | None = None


class SqlAlchemyEosSpendExecutionRepository:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        business_numbers: EosBusinessNumberService,
        evidence_resolver: ObjectRefResolver | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._business_numbers = business_numbers
        self._evidence_resolver = evidence_resolver

    def create_draft(
        self,
        value: SpendExecutionDraftInput,
        *,
        created_at: datetime | None = None,
    ) -> dict[str, Any]:
        payload = _draft_payload(value)
        now = _instant(created_at or datetime.now(UTC))
        try:
            with self._session_factory.begin() as session:
                existing = self._execution(
                    session,
                    tenant_id=payload["tenant_id"],
                    execution_id=payload["execution_id"],
                    for_update=True,
                )
                if existing is not None:
                    if existing["semantic_hash"] == payload["semantic_hash"]:
                        return self._projection(session, existing)
                    raise _conflict("Spend execution identity has different semantics")
                replay = session.execute(
                    select(EOS_SPEND_EXECUTION_TABLE).where(
                        EOS_SPEND_EXECUTION_TABLE.c.tenant_id
                        == payload["tenant_id"],
                        EOS_SPEND_EXECUTION_TABLE.c.company_id
                        == payload["company_id"],
                        EOS_SPEND_EXECUTION_TABLE.c.replay_key
                        == payload["replay_key"],
                    )
                ).mappings().one_or_none()
                if replay is not None:
                    raise _conflict("Spend execution replay key has different semantics")
                envelope = self._required_envelope(session, payload, for_update=False)
                self._require_envelope_authority(envelope, payload)
                self._require_projects(session, envelope, payload["allocations"])
                record = {
                    "tenant_id": payload["tenant_id"],
                    "execution_id": payload["execution_id"],
                    "company_id": payload["company_id"],
                    "envelope_id": payload["envelope_id"],
                    "spend_execution_no": None,
                    "recorder_subject_id": payload["recorder_subject_id"],
                    "state": "DRAFT",
                    "execution_date": payload["execution_date"],
                    "original_currency": payload["original_currency"],
                    "executed_amount": payload["executed_amount"],
                    "source_type": payload["source_type"],
                    "source_ref": payload["source_ref"],
                    "replay_key": payload["replay_key"],
                    "approved_document_hash": payload["approved_document_hash"],
                    "project_set_hash": payload["project_set_hash"],
                    "semantic_hash": payload["semantic_hash"],
                    "authorization_hash": None,
                    "version": 1,
                    "created_at": now,
                    "updated_at": now,
                    "recorded_at": None,
                    "cancelled_at": None,
                }
                session.execute(EOS_SPEND_EXECUTION_TABLE.insert().values(**record))
                session.execute(
                    EOS_SPEND_ALLOCATION_TABLE.insert(),
                    [
                        {
                            "tenant_id": payload["tenant_id"],
                            "execution_id": payload["execution_id"],
                            **allocation,
                        }
                        for allocation in payload["allocations"]
                    ],
                )
                return self._projection(session, record)
        except EosSpendExecutionError:
            raise
        except IntegrityError as exc:
            raise _conflict("Spend execution identity or allocation conflicts") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def record(
        self,
        *,
        tenant_id: str,
        execution_id: str,
        actor_subject_id: str,
        authorization_hash: str,
        recorded_at: datetime | None = None,
    ) -> dict[str, Any]:
        tenant = _scoped_id("tenant_id", tenant_id)
        execution = _uuid("execution_id", execution_id)
        actor = _scoped_id("actor_subject_id", actor_subject_id)
        authority_hash = _hash_ref("authorization_hash", authorization_hash)
        now = _instant(recorded_at or datetime.now(UTC))
        try:
            with self._session_factory.begin() as session:
                current = self._required_execution(
                    session,
                    tenant_id=tenant,
                    execution_id=execution,
                    for_update=True,
                )
                self._require_owner(current, actor)
                if current["state"] in SPEND_EXECUTION_ACTIVE_STATES:
                    if current["authorization_hash"] == authority_hash:
                        return self._projection(session, current)
                    raise _conflict("Recorded spend execution authority conflicts")
                if current["state"] != "DRAFT":
                    raise _conflict("Only a DRAFT spend execution can be recorded")
                payload = self._stored_payload(session, current)
                envelope = self._required_envelope(session, payload, for_update=True)
                self._require_envelope_authority(envelope, payload)
                self._require_projects(session, envelope, payload["allocations"])
                active_total = self._active_total(
                    session, tenant_id=tenant, envelope_id=str(current["envelope_id"])
                )
                approved = _money(envelope["approved_amount"])
                if active_total + _money(current["executed_amount"]) > approved:
                    raise EosSpendExecutionError(
                        "EOS_SPEND_ALLOWANCE_EXCEEDED",
                        "Recorded spend would exceed the approved allowance",
                        status_code=409,
                    )
                try:
                    issue = self._business_numbers.issue_in_session(
                        session,
                        tenant_id=tenant,
                        company_id=str(current["company_id"]),
                        number_kind="SPEND_EXECUTION",
                        issuance_key=f"spend-execution:{execution}",
                        semantic_hash=str(current["semantic_hash"]),
                        issued_at=now,
                    )
                except EosBusinessNumberError as exc:
                    raise EosSpendExecutionError(
                        "EOS_SPEND_NUMBER_UNAVAILABLE"
                        if exc.retryable
                        else "EOS_SPEND_NUMBER_REJECTED",
                        exc.detail,
                        status_code=exc.status_code,
                        retryable=exc.retryable,
                    ) from exc
                values = {
                    "spend_execution_no": issue["business_number"],
                    "state": "RECORDED",
                    "authorization_hash": authority_hash,
                    "version": int(current["version"]) + 1,
                    "updated_at": now,
                    "recorded_at": now,
                }
                session.execute(
                    update(EOS_SPEND_EXECUTION_TABLE)
                    .where(
                        EOS_SPEND_EXECUTION_TABLE.c.tenant_id == tenant,
                        EOS_SPEND_EXECUTION_TABLE.c.execution_id == execution,
                        EOS_SPEND_EXECUTION_TABLE.c.version == current["version"],
                    )
                    .values(**values)
                )
                return self._projection(session, {**dict(current), **values})
        except EosSpendExecutionError:
            raise
        except IntegrityError as exc:
            raise _conflict("Spend execution recording conflicts") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def attach_evidence(
        self,
        *,
        tenant_id: str,
        execution_id: str,
        actor_subject_id: str,
        value: SpendEvidenceInput,
        created_at: datetime | None = None,
    ) -> dict[str, Any]:
        tenant = _scoped_id("tenant_id", tenant_id)
        execution = _uuid("execution_id", execution_id)
        actor = _scoped_id("actor_subject_id", actor_subject_id)
        evidence = self._resolve_evidence(tenant_id=tenant, value=value)
        now = _instant(created_at or datetime.now(UTC))
        try:
            with self._session_factory.begin() as session:
                current = self._required_execution(
                    session,
                    tenant_id=tenant,
                    execution_id=execution,
                    for_update=True,
                )
                self._require_owner(current, actor)
                if current["state"] not in {"RECORDED", "EVIDENCE_READY"}:
                    raise _conflict(
                        "Evidence can be attached only to an active unlinked execution"
                    )
                existing = session.execute(
                    select(EOS_SPEND_EVIDENCE_TABLE).where(
                        EOS_SPEND_EVIDENCE_TABLE.c.tenant_id == tenant,
                        EOS_SPEND_EVIDENCE_TABLE.c.evidence_id
                        == evidence["evidence_id"],
                    )
                ).mappings().one_or_none()
                if existing is not None:
                    if existing["evidence_hash"] == evidence["evidence_hash"]:
                        return self._projection(session, current)
                    raise _conflict("Spend evidence identity has different semantics")
                record = {
                    "tenant_id": tenant,
                    "company_id": str(current["company_id"]),
                    "execution_id": execution,
                    **{
                        key: value
                        for key, value in evidence.items()
                        if key != "schema_version"
                    },
                    "created_by_subject_id": actor,
                    "created_at": now,
                }
                session.execute(EOS_SPEND_EVIDENCE_TABLE.insert().values(**record))
                changed = {
                    "state": "EVIDENCE_READY",
                    "version": int(current["version"]) + 1,
                    "updated_at": now,
                }
                session.execute(
                    update(EOS_SPEND_EXECUTION_TABLE)
                    .where(
                        EOS_SPEND_EXECUTION_TABLE.c.tenant_id == tenant,
                        EOS_SPEND_EXECUTION_TABLE.c.execution_id == execution,
                    )
                    .values(**changed)
                )
                return self._projection(session, {**dict(current), **changed})
        except EosSpendExecutionError:
            raise
        except IntegrityError as exc:
            raise _conflict("Spend evidence is already bound") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def resolve_evidence(
        self, *, tenant_id: str, value: SpendEvidenceInput
    ) -> dict[str, Any]:
        return self._resolve_evidence(
            tenant_id=_scoped_id("tenant_id", tenant_id),
            value=value,
        )

    def append_correction_evidence_in_session(
        self,
        session: Session,
        *,
        tenant_id: str,
        execution_id: str,
        actor_subject_id: str,
        evidence: Mapping[str, Any],
        updated_at: datetime | None = None,
    ) -> dict[str, Any]:
        tenant = _scoped_id("tenant_id", tenant_id)
        execution = _uuid("execution_id", execution_id)
        actor = _scoped_id("actor_subject_id", actor_subject_id)
        now = _instant(updated_at or datetime.now(UTC))
        current = self._required_execution(
            session,
            tenant_id=tenant,
            execution_id=execution,
            for_update=True,
        )
        self._require_owner(current, actor)
        if current["state"] != "VOUCHER_LINKED":
            raise _conflict(
                "Correction evidence requires a linked VoucherCandidate execution"
            )
        resolved = _resolved_evidence(evidence)
        existing = session.execute(
            select(EOS_SPEND_EVIDENCE_TABLE).where(
                EOS_SPEND_EVIDENCE_TABLE.c.tenant_id == tenant,
                EOS_SPEND_EVIDENCE_TABLE.c.evidence_id
                == resolved["evidence_id"],
            )
        ).mappings().one_or_none()
        if existing is not None:
            if (
                str(existing["execution_id"]) == execution
                and existing["evidence_hash"] == resolved["evidence_hash"]
            ):
                return self._projection(session, current)
            raise _conflict("Spend evidence identity has different semantics")
        session.execute(
            EOS_SPEND_EVIDENCE_TABLE.insert().values(
                tenant_id=tenant,
                company_id=str(current["company_id"]),
                execution_id=execution,
                **{
                    key: value
                    for key, value in resolved.items()
                    if key != "schema_version"
                },
                created_by_subject_id=actor,
                created_at=now,
            )
        )
        changed = {
            "version": int(current["version"]) + 1,
            "updated_at": now,
        }
        result = session.execute(
            update(EOS_SPEND_EXECUTION_TABLE)
            .where(
                EOS_SPEND_EXECUTION_TABLE.c.tenant_id == tenant,
                EOS_SPEND_EXECUTION_TABLE.c.execution_id == execution,
                EOS_SPEND_EXECUTION_TABLE.c.state == "VOUCHER_LINKED",
                EOS_SPEND_EXECUTION_TABLE.c.version == current["version"],
            )
            .values(**changed)
        )
        if result.rowcount != 1:
            raise _conflict("Spend execution correction evidence update conflicted")
        return self._projection(session, {**dict(current), **changed})

    def cancel(
        self,
        *,
        tenant_id: str,
        execution_id: str,
        actor_subject_id: str,
        cancelled_at: datetime | None = None,
    ) -> dict[str, Any]:
        tenant = _scoped_id("tenant_id", tenant_id)
        execution = _uuid("execution_id", execution_id)
        actor = _scoped_id("actor_subject_id", actor_subject_id)
        now = _instant(cancelled_at or datetime.now(UTC))
        try:
            with self._session_factory.begin() as session:
                current = self._required_execution(
                    session,
                    tenant_id=tenant,
                    execution_id=execution,
                    for_update=True,
                )
                self._require_owner(current, actor)
                if current["state"] == "CANCELLED":
                    return self._projection(session, current)
                if current["state"] not in {"DRAFT", "RECORDED", "EVIDENCE_READY"}:
                    raise _conflict("Linked or posted spend execution cannot be cancelled")
                values = {
                    "state": "CANCELLED",
                    "version": int(current["version"]) + 1,
                    "updated_at": now,
                    "cancelled_at": now,
                }
                session.execute(
                    update(EOS_SPEND_EXECUTION_TABLE)
                    .where(
                        EOS_SPEND_EXECUTION_TABLE.c.tenant_id == tenant,
                        EOS_SPEND_EXECUTION_TABLE.c.execution_id == execution,
                    )
                    .values(**values)
                )
                return self._projection(session, {**dict(current), **values})
        except EosSpendExecutionError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def get(
        self,
        *,
        tenant_id: str,
        execution_id: str,
        actor_subject_id: str | None = None,
    ) -> dict[str, Any] | None:
        tenant = _scoped_id("tenant_id", tenant_id)
        execution = _uuid("execution_id", execution_id)
        actor = (
            _scoped_id("actor_subject_id", actor_subject_id)
            if actor_subject_id is not None
            else None
        )
        try:
            with self._session_factory() as session:
                current = self._execution(
                    session, tenant_id=tenant, execution_id=execution
                )
                if current is None or (
                    actor is not None and current["recorder_subject_id"] != actor
                ):
                    return None
                return self._projection(session, current)
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def _resolve_evidence(
        self, *, tenant_id: str, value: SpendEvidenceInput
    ) -> dict[str, Any]:
        if not isinstance(value, SpendEvidenceInput):
            raise _invalid("value must be SpendEvidenceInput")
        if self._evidence_resolver is None:
            raise EosSpendExecutionError(
                "EOS_SPEND_EVIDENCE_RESOLVER_UNAVAILABLE",
                "Spend evidence object resolver is unavailable",
                status_code=503,
                retryable=True,
            )
        evidence_id = _uuid("evidence_id", value.evidence_id)
        evidence_type = _choice("evidence_type", value.evidence_type, SPEND_EVIDENCE_TYPES)
        object_ref = _object_ref(value.object_ref)
        media_type = _media_type(value.media_type)
        size_bytes = _non_negative_int("size_bytes", value.size_bytes)
        content_sha256 = _sha256(value.content_sha256)
        amount, currency = _optional_money(value.evidence_amount, value.evidence_currency)
        source_identity = _optional_text(value.source_identity, 256)
        external_no = _optional_text(value.external_document_no, 256)
        try:
            resolved = self._evidence_resolver.resolve_object_ref(
                requester_service="nex-eos",
                tenant_id=tenant_id,
                object_ref=object_ref,
                required_purpose=SPEND_EXECUTION_EVIDENCE_PURPOSE,
            )
        except EosSpendExecutionError:
            raise
        except Exception as exc:
            raise EosSpendExecutionError(
                "EOS_SPEND_EVIDENCE_RESOLVER_UNAVAILABLE",
                "Spend evidence object resolver is unavailable",
                status_code=503,
                retryable=True,
            ) from exc
        _require_resolved_object(
            resolved,
            tenant_id=tenant_id,
            object_ref=object_ref,
            media_type=media_type,
            size_bytes=size_bytes,
            content_sha256=content_sha256,
        )
        fingerprint = semantic_sha256_hash_ref(
            {
                "schema_version": "eos_spend_evidence_fingerprint.v1",
                "evidence_type": evidence_type,
                "source_identity": source_identity.casefold() if source_identity else None,
                "external_document_no": external_no.casefold() if external_no else None,
                "issue_date": value.issue_date.isoformat() if value.issue_date else None,
                "evidence_amount": _decimal_text(amount) if amount is not None else None,
                "evidence_currency": currency,
                "content_sha256": content_sha256,
            }
        )
        semantics = {
            "schema_version": "eos_spend_evidence.v1",
            "evidence_id": evidence_id,
            "evidence_type": evidence_type,
            "source_identity": source_identity,
            "external_document_no": external_no,
            "issue_date": value.issue_date.isoformat() if value.issue_date else None,
            "evidence_amount": _decimal_text(amount) if amount is not None else None,
            "evidence_currency": currency,
            "object_ref": object_ref,
            "storage_owner": _scoped_id("storage_owner", resolved.storage_owner),
            "object_version_ref": _optional_text(resolved.version_ref, 128),
            "display_name": _text("display_name", value.display_name, 512),
            "media_type": media_type,
            "size_bytes": size_bytes,
            "content_sha256": content_sha256,
            "source_fingerprint": fingerprint,
        }
        return {
            **semantics,
            "issue_date": value.issue_date,
            "evidence_amount": amount,
            "evidence_hash": semantic_sha256_hash_ref(semantics),
        }

    @staticmethod
    def _require_owner(row: Mapping[str, Any], actor_subject_id: str) -> None:
        if row["recorder_subject_id"] != actor_subject_id:
            raise EosSpendExecutionError(
                "EOS_SPEND_EXECUTION_FORBIDDEN",
                "Only the spend recorder can mutate the execution",
                status_code=403,
            )

    @staticmethod
    def _execution(
        session: Session,
        *,
        tenant_id: str,
        execution_id: str,
        for_update: bool = False,
    ) -> Mapping[str, Any] | None:
        statement = select(EOS_SPEND_EXECUTION_TABLE).where(
            EOS_SPEND_EXECUTION_TABLE.c.tenant_id == tenant_id,
            EOS_SPEND_EXECUTION_TABLE.c.execution_id == execution_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return session.execute(statement).mappings().one_or_none()

    def _required_execution(self, session: Session, **kwargs) -> Mapping[str, Any]:
        current = self._execution(session, **kwargs)
        if current is None:
            raise EosSpendExecutionError(
                "EOS_SPEND_EXECUTION_NOT_FOUND",
                "Spend execution was not found in tenant scope",
                status_code=404,
            )
        return current

    @staticmethod
    def _required_envelope(
        session: Session,
        payload: Mapping[str, Any],
        *,
        for_update: bool,
    ) -> Mapping[str, Any]:
        statement = select(EOS_APPROVED_DOCUMENT_TABLE).where(
            EOS_APPROVED_DOCUMENT_TABLE.c.tenant_id == payload["tenant_id"],
            EOS_APPROVED_DOCUMENT_TABLE.c.envelope_id == payload["envelope_id"],
        )
        if for_update:
            statement = statement.with_for_update()
        envelope = session.execute(statement).mappings().one_or_none()
        if envelope is None:
            raise EosSpendExecutionError(
                "EOS_SPEND_APPROVAL_NOT_FOUND",
                "Approved document envelope was not found",
                status_code=404,
            )
        return envelope

    @staticmethod
    def _require_envelope_authority(
        envelope: Mapping[str, Any],
        payload: Mapping[str, Any],
    ) -> None:
        effective_date = payload["execution_date"]
        valid_from = _stored_instant(envelope["valid_from"])
        valid_until = _stored_instant(envelope["valid_until"])
        if (
            str(envelope["company_id"]) != payload["company_id"]
            or envelope["state"] != "ACTIVE"
            or envelope["approved_currency"] != payload["original_currency"]
            or envelope["payload_hash"] != payload["approved_document_hash"]
            or effective_date < valid_from.date()
            or (valid_until is not None and effective_date >= valid_until.date())
        ):
            raise EosSpendExecutionError(
                "EOS_SPEND_APPROVAL_INVALID",
                "Approved document authority is not valid for this execution",
                status_code=409,
            )

    @staticmethod
    def _require_projects(
        session: Session,
        envelope: Mapping[str, Any],
        allocations: Sequence[Mapping[str, Any]],
    ) -> None:
        allowed_ids = {str(value) for value in envelope["allowed_project_ids"]}
        allowed_codes = {str(value) for value in envelope["allowed_project_codes"]}
        for allocation in allocations:
            if (
                allocation["project_id"] not in allowed_ids
                or allocation["project_code"] not in allowed_codes
            ):
                raise EosSpendExecutionError(
                    "EOS_SPEND_PROJECT_SCOPE_INVALID",
                    "Spend allocation is outside the approved Project scope",
                    status_code=409,
                )
            matched = session.execute(
                select(EOS_PROJECT_TABLE.c.project_id).where(
                    EOS_PROJECT_TABLE.c.tenant_id == envelope["tenant_id"],
                    EOS_PROJECT_TABLE.c.project_id == allocation["project_id"],
                    EOS_PROJECT_TABLE.c.project_code == allocation["project_code"],
                    EOS_PROJECT_TABLE.c.status == "ACTIVE",
                )
            ).scalar_one_or_none()
            if matched is None:
                raise EosSpendExecutionError(
                    "EOS_SPEND_PROJECT_SCOPE_INVALID",
                    "Spend Project identity is inactive or mismatched",
                    status_code=409,
                )

    @staticmethod
    def _active_total(session: Session, *, tenant_id: str, envelope_id: str) -> Decimal:
        value = session.execute(
            select(func.coalesce(func.sum(EOS_SPEND_EXECUTION_TABLE.c.executed_amount), 0)).where(
                EOS_SPEND_EXECUTION_TABLE.c.tenant_id == tenant_id,
                EOS_SPEND_EXECUTION_TABLE.c.envelope_id == envelope_id,
                EOS_SPEND_EXECUTION_TABLE.c.state.in_(SPEND_EXECUTION_ACTIVE_STATES),
            )
        ).scalar_one()
        return _money_or_zero(value)

    @staticmethod
    def _stored_payload(
        session: Session, current: Mapping[str, Any]
    ) -> dict[str, Any]:
        allocations = session.execute(
            select(EOS_SPEND_ALLOCATION_TABLE)
            .where(
                EOS_SPEND_ALLOCATION_TABLE.c.tenant_id == current["tenant_id"],
                EOS_SPEND_ALLOCATION_TABLE.c.execution_id == current["execution_id"],
            )
            .order_by(EOS_SPEND_ALLOCATION_TABLE.c.project_code)
        ).mappings().all()
        return {**dict(current), "allocations": [dict(row) for row in allocations]}

    def _projection(
        self, session: Session, current: Mapping[str, Any]
    ) -> dict[str, Any]:
        allocations = session.execute(
            select(EOS_SPEND_ALLOCATION_TABLE)
            .where(
                EOS_SPEND_ALLOCATION_TABLE.c.tenant_id == current["tenant_id"],
                EOS_SPEND_ALLOCATION_TABLE.c.execution_id == current["execution_id"],
            )
            .order_by(EOS_SPEND_ALLOCATION_TABLE.c.project_code)
        ).mappings().all()
        evidence = session.execute(
            select(EOS_SPEND_EVIDENCE_TABLE)
            .where(
                EOS_SPEND_EVIDENCE_TABLE.c.tenant_id == current["tenant_id"],
                EOS_SPEND_EVIDENCE_TABLE.c.execution_id == current["execution_id"],
            )
            .order_by(
                EOS_SPEND_EVIDENCE_TABLE.c.created_at,
                EOS_SPEND_EVIDENCE_TABLE.c.evidence_id,
            )
        ).mappings().all()
        envelope = session.execute(
            select(EOS_APPROVED_DOCUMENT_TABLE.c.approved_amount).where(
                EOS_APPROVED_DOCUMENT_TABLE.c.tenant_id == current["tenant_id"],
                EOS_APPROVED_DOCUMENT_TABLE.c.envelope_id == current["envelope_id"],
            )
        ).scalar_one()
        active_total = self._active_total(
            session,
            tenant_id=str(current["tenant_id"]),
            envelope_id=str(current["envelope_id"]),
        )
        return {
            **_wire(current),
            "schema_version": "eos_spend_execution.v1",
            "allocations": [_wire(row) for row in allocations],
            "evidence": [_wire(row) for row in evidence],
            "approved_amount": _decimal_text(_money(envelope)),
            "active_execution_amount": _decimal_text(active_total),
            "available_amount": _decimal_text(_money(envelope) - active_total),
        }


class EosSpendExecutionService:
    def __init__(
        self,
        *,
        repository: SqlAlchemyEosSpendExecutionRepository,
        project_authorizer: EosProjectAuthorizationGate,
    ) -> None:
        self._repository = repository
        self._project_authorizer = project_authorizer

    def create_draft(self, value: SpendExecutionDraftInput) -> dict[str, Any]:
        return self._repository.create_draft(value)

    def record(
        self,
        *,
        tenant_id: str,
        execution_id: str,
        actor_subject_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        current = self._repository.get(
            tenant_id=tenant_id,
            execution_id=execution_id,
            actor_subject_id=actor_subject_id,
        )
        if current is None:
            raise EosSpendExecutionError(
                "EOS_SPEND_EXECUTION_NOT_FOUND",
                "Spend execution was not found in owner scope",
                status_code=404,
            )
        evidence: list[dict[str, Any]] = []
        try:
            for allocation in current["allocations"]:
                decision = self._project_authorizer.authorize(
                    tenant_id=tenant_id,
                    subject_id=actor_subject_id,
                    project_id=str(allocation["project_id"]),
                    action=SPEND_EXECUTION_RECORD_ACTION,
                    correlation_id=correlation_id,
                    expected_project_code=str(allocation["project_code"]),
                )
                evidence.append(
                    {
                        "project_id": allocation["project_id"],
                        "project_code": decision.project_code,
                        "decision_ref": decision.decision_ref,
                        "project_role": decision.project_role,
                        "source_version": decision.source_version,
                        "authorization_revision_hash": decision.authorization_revision_hash,
                    }
                )
        except EosProjectAuthorizationError as exc:
            raise EosSpendExecutionError(
                "EOS_SPEND_AUTHORIZATION_UNAVAILABLE"
                if exc.retryable
                else "EOS_SPEND_AUTHORIZATION_DENIED",
                exc.detail,
                status_code=exc.status_code,
                retryable=exc.retryable,
            ) from exc
        authority_hash = semantic_sha256_hash_ref(
            {
                "schema_version": "eos_spend_execution_authority.v1",
                "tenant_id": tenant_id,
                "execution_id": execution_id,
                "actor_subject_id": actor_subject_id,
                "project_evidence": sorted(
                    evidence, key=lambda item: (item["project_code"], item["project_id"])
                ),
            }
        )
        return self._repository.record(
            tenant_id=tenant_id,
            execution_id=execution_id,
            actor_subject_id=actor_subject_id,
            authorization_hash=authority_hash,
        )

    def attach_evidence(self, **kwargs) -> dict[str, Any]:
        return self._repository.attach_evidence(**kwargs)

    def cancel(self, **kwargs) -> dict[str, Any]:
        return self._repository.cancel(**kwargs)

    def get(self, **kwargs) -> dict[str, Any] | None:
        return self._repository.get(**kwargs)


def _draft_payload(value: SpendExecutionDraftInput) -> dict[str, Any]:
    if not isinstance(value, SpendExecutionDraftInput):
        raise _invalid("value must be SpendExecutionDraftInput")
    amount = _money(value.executed_amount)
    allocations = _allocations(value.allocations)
    if sum(item["allocated_amount"] for item in allocations) != amount:
        raise _invalid("Project allocations must equal executed_amount")
    project_set_hash = semantic_sha256_hash_ref(
        {
            "schema_version": "eos_spend_project_allocation.v1",
            "allocations": [
                {
                    "project_id": item["project_id"],
                    "project_code": item["project_code"],
                    "allocated_amount": _decimal_text(item["allocated_amount"]),
                }
                for item in allocations
            ],
        }
    )
    semantics = {
        "schema_version": "eos_spend_execution_semantics.v1",
        "tenant_id": _scoped_id("tenant_id", value.tenant_id),
        "execution_id": _uuid("execution_id", value.execution_id),
        "company_id": _uuid("company_id", value.company_id),
        "envelope_id": _uuid("envelope_id", value.envelope_id),
        "recorder_subject_id": _scoped_id(
            "recorder_subject_id", value.recorder_subject_id
        ),
        "execution_date": _date("execution_date", value.execution_date).isoformat(),
        "original_currency": _currency(value.original_currency),
        "executed_amount": _decimal_text(amount),
        "source_type": _scoped_id("source_type", value.source_type).upper(),
        "source_ref": _optional_text(value.source_ref, 256),
        "replay_key": _scoped_id("replay_key", value.replay_key),
        "approved_document_hash": _hash_ref(
            "approved_document_hash", value.approved_document_hash
        ),
        "project_set_hash": project_set_hash,
    }
    return {
        **semantics,
        "execution_date": _date("execution_date", value.execution_date),
        "executed_amount": amount,
        "allocations": allocations,
        "semantic_hash": semantic_sha256_hash_ref(semantics),
    }


def _allocations(values: Sequence[SpendAllocationInput]) -> list[dict[str, Any]]:
    if isinstance(values, (str, bytes)) or not values:
        raise _invalid("allocations must contain at least one Project")
    result: list[dict[str, Any]] = []
    for value in values:
        if not isinstance(value, SpendAllocationInput):
            raise _invalid("allocations must contain SpendAllocationInput values")
        item = {
            "project_id": _uuid("project_id", value.project_id),
            "project_code": _project_code(value.project_code),
            "allocated_amount": _money(value.allocated_amount),
        }
        item["allocation_hash"] = semantic_sha256_hash_ref(
            {
                "schema_version": "eos_spend_allocation.v1",
                "project_id": item["project_id"],
                "project_code": item["project_code"],
                "allocated_amount": _decimal_text(item["allocated_amount"]),
            }
        )
        result.append(item)
    if len({item["project_id"] for item in result}) != len(result):
        raise _invalid("allocation Project IDs must be unique")
    if len({item["project_code"] for item in result}) != len(result):
        raise _invalid("allocation Project codes must be unique")
    return sorted(result, key=lambda item: (item["project_code"], item["project_id"]))


def _require_resolved_object(
    value: object,
    *,
    tenant_id: str,
    object_ref: str,
    media_type: str,
    size_bytes: int,
    content_sha256: str,
) -> None:
    if not isinstance(value, ResolvedObjectRef):
        raise _evidence_rejected("Object resolver returned an invalid result")
    if (
        not value.authenticated
        or not value.immutable
        or value.status != EOS_OBJECT_READY_STATUS
        or value.purpose != SPEND_EXECUTION_EVIDENCE_PURPOSE
        or value.tenant_id != tenant_id
        or value.object_ref != object_ref
        or value.media_type != media_type
        or value.size_bytes != size_bytes
        or value.content_sha256 != content_sha256
    ):
        raise _evidence_rejected("Object resolver evidence does not match")


def _wire(value: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, item in dict(value).items():
        if isinstance(item, datetime):
            result[key] = _stored_instant(item).isoformat()
        elif isinstance(item, date):
            result[key] = item.isoformat()
        elif isinstance(item, Decimal):
            result[key] = _decimal_text(item)
        elif isinstance(item, uuid.UUID):
            result[key] = str(item)
        else:
            result[key] = item
    return result


def _resolved_evidence(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid("resolved evidence must be an object")
    amount, currency = _optional_money(
        value.get("evidence_amount"), value.get("evidence_currency")
    )
    issue_date = value.get("issue_date")
    if issue_date is not None:
        issue_date = _date("issue_date", issue_date)
    normalized = {
        "schema_version": "eos_spend_evidence.v1",
        "evidence_id": _uuid("evidence_id", value.get("evidence_id")),
        "evidence_type": _choice(
            "evidence_type", value.get("evidence_type"), SPEND_EVIDENCE_TYPES
        ),
        "source_identity": _optional_text(value.get("source_identity"), 256),
        "external_document_no": _optional_text(
            value.get("external_document_no"), 256
        ),
        "issue_date": issue_date,
        "evidence_amount": amount,
        "evidence_currency": currency,
        "object_ref": _object_ref(value.get("object_ref")),
        "storage_owner": _scoped_id("storage_owner", value.get("storage_owner")),
        "object_version_ref": _optional_text(
            value.get("object_version_ref"), 128
        ),
        "display_name": _text("display_name", value.get("display_name"), 512),
        "media_type": _media_type(value.get("media_type")),
        "size_bytes": _non_negative_int("size_bytes", value.get("size_bytes")),
        "content_sha256": _sha256(value.get("content_sha256")),
        "source_fingerprint": _hash_ref(
            "source_fingerprint", value.get("source_fingerprint")
        ),
    }
    semantics = {
        **normalized,
        "issue_date": issue_date.isoformat() if issue_date else None,
        "evidence_amount": _decimal_text(amount) if amount is not None else None,
    }
    expected_hash = semantic_sha256_hash_ref(semantics)
    if _hash_ref("evidence_hash", value.get("evidence_hash")) != expected_hash:
        raise _invalid("resolved evidence hash is invalid")
    return {**normalized, "evidence_hash": expected_hash}


def _uuid(field: str, value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _invalid(f"{field} must be a UUID") from exc


def _scoped_id(field: str, value: object) -> str:
    result = str(value or "").strip()
    if _SCOPED_ID.fullmatch(result) is None:
        raise _invalid(f"{field} is invalid")
    return result


def _optional_text(value: object, maximum: int) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    if not result or len(result) > maximum:
        raise _invalid("optional text value is invalid")
    return result


def _text(field: str, value: object, maximum: int) -> str:
    result = str(value or "").strip()
    if not result or len(result) > maximum:
        raise _invalid(f"{field} is invalid")
    return result


def _choice(field: str, value: object, choices: frozenset[str]) -> str:
    result = str(value or "").strip().upper()
    if result not in choices:
        raise _invalid(f"{field} is invalid")
    return result


def _project_code(value: object) -> str:
    result = str(value or "").strip().upper()
    if _PROJECT_CODE.fullmatch(result) is None:
        raise _invalid("project_code is invalid")
    return result


def _currency(value: object) -> str:
    result = str(value or "").strip().upper()
    if _CURRENCY.fullmatch(result) is None:
        raise _invalid("currency is invalid")
    return result


def _hash_ref(field: str, value: object) -> str:
    result = str(value or "").strip()
    if _HASH_REF.fullmatch(result) is None:
        raise _invalid(f"{field} is invalid")
    return result


def _object_ref(value: object) -> str:
    result = str(value or "").strip()
    if _OPAQUE_REF.fullmatch(result) is None or "/" in result or "?" in result:
        raise _invalid("object_ref is invalid")
    return result


def _media_type(value: object) -> str:
    result = str(value or "").strip().lower()
    if _MEDIA_TYPE.fullmatch(result) is None:
        raise _invalid("media_type is invalid")
    return result


def _sha256(value: object) -> str:
    result = str(value or "").strip()
    if _SHA256.fullmatch(result) is None:
        raise _invalid("content_sha256 is invalid")
    return result


def _money(value: object) -> Decimal:
    try:
        result = Decimal(str(value)).quantize(_MONEY_QUANTUM)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise _invalid("money value is invalid") from exc
    if result <= 0 or result > _MAX_MONEY:
        raise _invalid("money value is out of range")
    return result


def _money_or_zero(value: object) -> Decimal:
    result = Decimal(str(value or 0)).quantize(_MONEY_QUANTUM)
    if result < 0 or result > _MAX_MONEY:
        raise _unavailable()
    return result


def _optional_money(
    amount: object, currency: object
) -> tuple[Decimal | None, str | None]:
    if amount is None and currency is None:
        return None, None
    if amount is None or currency is None:
        raise _invalid("evidence amount and currency must be supplied together")
    return _money(amount), _currency(currency)


def _date(field: str, value: object) -> date:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise _invalid(f"{field} must be a date")
    return value


def _instant(value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("datetime must be timezone-aware")
    return value.astimezone(UTC)


def _optional_instant(value: object) -> datetime | None:
    return _instant(value) if value is not None else None


def _stored_instant(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, datetime):
        raise _unavailable()
    return (
        value.replace(tzinfo=UTC)
        if value.tzinfo is None
        else value.astimezone(UTC)
    )


def _non_negative_int(field: str, value: object) -> int:
    if isinstance(value, bool):
        raise _invalid(f"{field} is invalid")
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(f"{field} is invalid") from exc
    if result < 0:
        raise _invalid(f"{field} is invalid")
    return result


def _decimal_text(value: Decimal) -> str:
    return format(Decimal(str(value)).quantize(_MONEY_QUANTUM), "f")


def _invalid(detail: str) -> EosSpendExecutionError:
    return EosSpendExecutionError(
        "EOS_SPEND_EXECUTION_INVALID", detail, status_code=422
    )


def _conflict(detail: str) -> EosSpendExecutionError:
    return EosSpendExecutionError(
        "EOS_SPEND_EXECUTION_CONFLICT", detail, status_code=409
    )


def _evidence_rejected(detail: str) -> EosSpendExecutionError:
    return EosSpendExecutionError(
        "EOS_SPEND_EVIDENCE_REJECTED", detail, status_code=409
    )


def _unavailable() -> EosSpendExecutionError:
    return EosSpendExecutionError(
        "EOS_SPEND_EXECUTION_UNAVAILABLE",
        "Spend execution persistence is unavailable",
        status_code=503,
        retryable=True,
    )


__all__ = (
    "EOS_SPEND_ALLOCATION_TABLE",
    "EOS_SPEND_EVIDENCE_TABLE",
    "EOS_SPEND_EXECUTION_TABLE",
    "SPEND_EVIDENCE_TYPES",
    "SPEND_EXECUTION_ACTIVE_STATES",
    "SPEND_EXECUTION_EVIDENCE_PURPOSE",
    "SPEND_EXECUTION_RECORD_ACTION",
    "SPEND_EXECUTION_STATES",
    "EosSpendExecutionError",
    "EosSpendExecutionService",
    "SpendAllocationInput",
    "SpendEvidenceInput",
    "SpendExecutionDraftInput",
    "SqlAlchemyEosSpendExecutionRepository",
)
