from __future__ import annotations

import re
import uuid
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
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    select,
    text,
    update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .business_transactions import EOS_METADATA
from .electronic_approval_catalog import (
    EOS_EA_DOCUMENT_ACTIVATION_TABLE,
    EOS_EA_DOCUMENT_DEFINITION_TABLE,
)

ELECTRONIC_APPROVAL_DOCUMENT_STATES = frozenset(
    {"DRAFT", "SUBMITTED", "APPROVED", "REJECTED", "CANCELLED"}
)
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,191}$")
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_DECIMAL = re.compile(r"^-?(0|[1-9][0-9]*)(\.[0-9]+)?$")


EOS_EA_DOCUMENT_TABLE = Table(
    "eos_ea_document",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("document_id", Uuid(as_uuid=False), primary_key=True),
    Column("definition_id", Uuid(as_uuid=False), nullable=False),
    Column("document_type_code", String(192), nullable=False),
    Column("company_id", Uuid(as_uuid=False), nullable=False),
    Column("owner_subject_id", String(128), nullable=False),
    Column("state", String(16), nullable=False),
    Column("current_revision_no", Integer, nullable=False),
    Column("version", Integer, nullable=False),
    Column("submitted_revision_no", Integer, nullable=True),
    Column("submitted_content_hash", String(71), nullable=True),
    Column("approval_case_id", Uuid(as_uuid=False), nullable=True),
    Column("approval_line_hash", String(71), nullable=True),
    Column("approval_receipt_hash", String(71), nullable=True),
    Column("decided_by_subject_id", String(128), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("submitted_at", DateTime(timezone=True), nullable=True),
    Column("decided_at", DateTime(timezone=True), nullable=True),
    Column("cancelled_at", DateTime(timezone=True), nullable=True),
    ForeignKeyConstraint(
        ("tenant_id", "definition_id"),
        (
            "eos_ea_doc_definition.tenant_id",
            "eos_ea_doc_definition.definition_id",
        ),
        name="fk_eos_ea_document_definition",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "company_id"),
        ("eos_legal_entity.tenant_id", "eos_legal_entity.company_id"),
        name="fk_eos_ea_document_company",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "state IN ('DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED', 'CANCELLED')",
        name="ck_eos_ea_document_state",
    ),
    CheckConstraint(
        "current_revision_no > 0 AND version > 0",
        name="ck_eos_ea_document_versions",
    ),
)
Index(
    "ix_eos_ea_document_owner",
    EOS_EA_DOCUMENT_TABLE.c.tenant_id,
    EOS_EA_DOCUMENT_TABLE.c.owner_subject_id,
    EOS_EA_DOCUMENT_TABLE.c.state,
    EOS_EA_DOCUMENT_TABLE.c.updated_at,
)

EOS_EA_DOCUMENT_REVISION_TABLE = Table(
    "eos_ea_document_revision",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("document_id", Uuid(as_uuid=False), primary_key=True),
    Column("revision_no", Integer, primary_key=True),
    Column("revision_id", Uuid(as_uuid=False), nullable=False),
    Column("predecessor_revision_no", Integer, nullable=True),
    Column("definition_id", Uuid(as_uuid=False), nullable=False),
    Column("definition_digest", String(71), nullable=False),
    Column("template_digest", String(71), nullable=False),
    Column("title", String(300), nullable=False),
    Column("project_code", String(32), nullable=True),
    Column("payload", JSON, nullable=False),
    Column("payload_hash", String(71), nullable=False),
    Column("attachment_manifest", JSON, nullable=False),
    Column("attachment_manifest_hash", String(71), nullable=False),
    Column("content_hash", String(71), nullable=False),
    Column("created_by_subject_id", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("tenant_id", "revision_id", name="ux_eos_ea_document_revision_id"),
    UniqueConstraint(
        "tenant_id",
        "document_id",
        "content_hash",
        name="ux_eos_ea_document_content",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "document_id"),
        ("eos_ea_document.tenant_id", "eos_ea_document.document_id"),
        name="fk_eos_ea_document_revision",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "definition_id"),
        (
            "eos_ea_doc_definition.tenant_id",
            "eos_ea_doc_definition.definition_id",
        ),
        name="fk_eos_ea_document_revision_definition",
        ondelete="RESTRICT",
    ),
    CheckConstraint("revision_no > 0", name="ck_eos_ea_document_revision_number"),
)


class EosElectronicApprovalDocumentError(RuntimeError):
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
class ElectronicApprovalDocumentRevisionInput:
    tenant_id: str
    document_id: str
    revision_id: str
    definition_id: str
    company_id: str
    owner_subject_id: str
    title: str
    payload: Mapping[str, Any]
    project_code: str | None = None
    attachment_manifest: Sequence[Mapping[str, Any]] = ()


@dataclass(frozen=True)
class ElectronicApprovalDocumentSubmissionInput:
    tenant_id: str
    document_id: str
    owner_subject_id: str
    expected_version: int
    expected_revision: int
    content_hash: str
    approval_case_id: str
    approval_line_hash: str


@dataclass(frozen=True)
class ElectronicApprovalDocumentDecisionInput:
    tenant_id: str
    document_id: str
    approval_case_id: str
    decision: str
    approval_receipt_hash: str
    decided_by_subject_id: str


class SqlAlchemyEosElectronicApprovalDocumentRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create_draft(
        self,
        value: ElectronicApprovalDocumentRevisionInput,
        *,
        created_at: datetime | None = None,
    ) -> dict[str, Any]:
        return self._create_draft(value, created_at=created_at)

    def prepare_leave_cancellation(
        self, value: ElectronicApprovalDocumentRevisionInput, *, created_at: datetime
    ) -> dict[str, Any]:
        """Owner preparation only; does not activate a catalog or public entry."""
        return self._create_draft(value, created_at=created_at, cancellation=True)

    def _create_draft(
        self, value, *, created_at=None, cancellation=False
    ) -> dict[str, Any]:
        now = _instant(created_at)
        identity = _revision_identity(value)
        try:
            with self._session_factory.begin() as session:
                # An absent header cannot be serialized by SELECT FOR UPDATE.
                _lock_document_identity(
                    session,
                    tenant_id=identity["tenant_id"],
                    document_id=identity["document_id"],
                )
                existing = _document(
                    session,
                    tenant_id=identity["tenant_id"],
                    document_id=identity["document_id"],
                    for_update=True,
                )
                if existing is not None:
                    definition = _definition(
                        session,
                        tenant_id=identity["tenant_id"],
                        definition_id=identity["definition_id"],
                    )
                    payload = _revision_payload(value, definition=definition)
                    projection = _projection(session, existing)
                    if (
                        projection["owner_subject_id"] == payload["owner_subject_id"]
                        and projection["current_revision"]["content_hash"]
                        == payload["content_hash"]
                    ):
                        return projection
                    raise _conflict("Document identity has different semantics")
                definition = (
                    _prepared_cancellation_definition
                    if cancellation
                    else _active_definition
                )(
                    session,
                    tenant_id=identity["tenant_id"],
                    definition_id=identity["definition_id"],
                    at=now,
                )
                payload = _revision_payload(value, definition=definition)
                if definition["document_type_code"] == "HR.LEAVE.CANCEL" and not cancellation:
                    raise _definition_unavailable()
                aggregate = {
                    "tenant_id": payload["tenant_id"],
                    "document_id": payload["document_id"],
                    "definition_id": payload["definition_id"],
                    "document_type_code": definition["document_type_code"],
                    "company_id": payload["company_id"],
                    "owner_subject_id": payload["owner_subject_id"],
                    "state": "DRAFT",
                    "current_revision_no": 1,
                    "version": 1,
                    "submitted_revision_no": None,
                    "submitted_content_hash": None,
                    "approval_case_id": None,
                    "approval_line_hash": None,
                    "approval_receipt_hash": None,
                    "decided_by_subject_id": None,
                    "created_at": now,
                    "updated_at": now,
                    "submitted_at": None,
                    "decided_at": None,
                    "cancelled_at": None,
                }
                session.execute(EOS_EA_DOCUMENT_TABLE.insert().values(**aggregate))
                _insert_revision(
                    session,
                    aggregate=aggregate,
                    payload=payload,
                    revision_no=1,
                    predecessor_revision_no=None,
                    created_at=now,
                )
                return _projection(session, aggregate)
        except EosElectronicApprovalDocumentError:
            raise
        except IntegrityError as exc:
            raise _conflict("Document identity or revision conflicts") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def revise_draft(
        self,
        value: ElectronicApprovalDocumentRevisionInput,
        *,
        expected_version: int,
        expected_revision: int,
        actor_subject_id: str,
        changed_at: datetime | None = None,
        _cancellation: bool = False,
    ) -> dict[str, Any]:
        expected_version = _positive_int("expected_version", expected_version)
        expected_revision = _positive_int("expected_revision", expected_revision)
        actor = _scoped("actor_subject_id", actor_subject_id)
        identity = _revision_identity(value)
        now = _instant(changed_at)
        try:
            with self._session_factory.begin() as session:
                aggregate = _required_document(
                    session,
                    tenant_id=identity["tenant_id"],
                    document_id=identity["document_id"],
                    for_update=True,
                )
                _require_owner(aggregate, actor)
                _require_draft(aggregate)
                _require_version(aggregate, expected_version, expected_revision)
                if aggregate["definition_id"] != identity["definition_id"]:
                    raise _conflict("Definition cannot change within a document")
                if (
                    aggregate["company_id"] != identity["company_id"]
                    or aggregate["owner_subject_id"] != identity["owner_subject_id"]
                ):
                    raise _conflict("Document company and owner identity cannot change")
                definition = _definition(
                    session,
                    tenant_id=identity["tenant_id"],
                    definition_id=identity["definition_id"],
                )
                if definition["document_type_code"] == "HR.LEAVE.CANCEL" and not _cancellation:
                    raise _definition_unavailable()
                payload = _revision_payload(value, definition=definition)
                current = _current_revision(session, aggregate)
                if current["content_hash"] == payload["content_hash"]:
                    return _projection(session, aggregate)
                next_revision = expected_revision + 1
                _insert_revision(
                    session,
                    aggregate=aggregate,
                    payload=payload,
                    revision_no=next_revision,
                    predecessor_revision_no=expected_revision,
                    created_at=now,
                )
                values = {
                    "current_revision_no": next_revision,
                    "version": expected_version + 1,
                    "updated_at": now,
                }
                session.execute(
                    update(EOS_EA_DOCUMENT_TABLE)
                    .where(
                        EOS_EA_DOCUMENT_TABLE.c.tenant_id == aggregate["tenant_id"],
                        EOS_EA_DOCUMENT_TABLE.c.document_id == aggregate["document_id"],
                        EOS_EA_DOCUMENT_TABLE.c.version == expected_version,
                    )
                    .values(**values)
                )
                return _projection(session, {**aggregate, **values})
        except EosElectronicApprovalDocumentError:
            raise
        except IntegrityError as exc:
            raise _conflict("Document revision conflicts") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def submit(
        self,
        value: ElectronicApprovalDocumentSubmissionInput,
        *,
        submitted_at: datetime | None = None,
    ) -> dict[str, Any]:
        payload = {
            "tenant_id": _scoped("tenant_id", value.tenant_id),
            "document_id": _uuid("document_id", value.document_id),
            "owner_subject_id": _scoped("owner_subject_id", value.owner_subject_id),
            "expected_version": _positive_int(
                "expected_version", value.expected_version
            ),
            "expected_revision": _positive_int(
                "expected_revision", value.expected_revision
            ),
            "content_hash": _hash_ref("content_hash", value.content_hash),
            "approval_case_id": _uuid("approval_case_id", value.approval_case_id),
            "approval_line_hash": _hash_ref(
                "approval_line_hash", value.approval_line_hash
            ),
        }
        now = _instant(submitted_at)
        try:
            with self._session_factory.begin() as session:
                aggregate = _required_document(
                    session,
                    tenant_id=payload["tenant_id"],
                    document_id=payload["document_id"],
                    for_update=True,
                )
                _require_owner(aggregate, payload["owner_subject_id"])
                if aggregate["state"] == "SUBMITTED":
                    if (
                        aggregate["approval_case_id"] == payload["approval_case_id"]
                        and aggregate["submitted_content_hash"]
                        == payload["content_hash"]
                    ):
                        return _projection(session, aggregate)
                    raise _conflict("Submitted document has different semantics")
                _require_draft(aggregate)
                _require_version(
                    aggregate,
                    payload["expected_version"],
                    payload["expected_revision"],
                )
                revision = _current_revision(session, aggregate)
                if revision["content_hash"] != payload["content_hash"]:
                    raise _conflict("Submitted content hash is stale")
                values = {
                    "state": "SUBMITTED",
                    "submitted_revision_no": aggregate["current_revision_no"],
                    "submitted_content_hash": payload["content_hash"],
                    "approval_case_id": payload["approval_case_id"],
                    "approval_line_hash": payload["approval_line_hash"],
                    "version": aggregate["version"] + 1,
                    "updated_at": now,
                    "submitted_at": now,
                }
                session.execute(
                    update(EOS_EA_DOCUMENT_TABLE)
                    .where(
                        EOS_EA_DOCUMENT_TABLE.c.tenant_id == aggregate["tenant_id"],
                        EOS_EA_DOCUMENT_TABLE.c.document_id == aggregate["document_id"],
                        EOS_EA_DOCUMENT_TABLE.c.version == aggregate["version"],
                    )
                    .values(**values)
                )
                return _projection(session, {**aggregate, **values})
        except EosElectronicApprovalDocumentError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def apply_decision(
        self,
        value: ElectronicApprovalDocumentDecisionInput,
        *,
        decided_at: datetime | None = None,
    ) -> dict[str, Any]:
        try:
            with self._session_factory.begin() as session:
                return self.apply_decision_in_session(
                    session,
                    value,
                    decided_at=decided_at,
                )
        except EosElectronicApprovalDocumentError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def apply_decision_in_session(
        self,
        session: Session,
        value: ElectronicApprovalDocumentDecisionInput,
        *,
        decided_at: datetime | None = None,
    ) -> dict[str, Any]:
        tenant = _scoped("tenant_id", value.tenant_id)
        document_id = _uuid("document_id", value.document_id)
        case_id = _uuid("approval_case_id", value.approval_case_id)
        decision = _decision(value.decision)
        receipt = _hash_ref("approval_receipt_hash", value.approval_receipt_hash)
        actor = _scoped("decided_by_subject_id", value.decided_by_subject_id)
        now = _instant(decided_at)
        aggregate = _required_document(
            session,
            tenant_id=tenant,
            document_id=document_id,
            for_update=True,
        )
        if aggregate["state"] in {"APPROVED", "REJECTED"}:
            if (
                aggregate["state"] == decision
                and aggregate["approval_case_id"] == case_id
                and aggregate["approval_receipt_hash"] == receipt
            ):
                return _projection(session, aggregate)
            raise _conflict("Decision replay has different semantics")
        if aggregate["state"] != "SUBMITTED":
            raise _state_conflict("Document is not submitted")
        if aggregate["approval_case_id"] != case_id:
            raise _conflict("Approval case does not match the submission")
        values = {
            "state": decision,
            "approval_receipt_hash": receipt,
            "decided_by_subject_id": actor,
            "version": aggregate["version"] + 1,
            "updated_at": now,
            "decided_at": now,
        }
        result = session.execute(
            update(EOS_EA_DOCUMENT_TABLE)
            .where(
                EOS_EA_DOCUMENT_TABLE.c.tenant_id == tenant,
                EOS_EA_DOCUMENT_TABLE.c.document_id == document_id,
                EOS_EA_DOCUMENT_TABLE.c.version == aggregate["version"],
            )
            .values(**values)
        )
        if result.rowcount != 1:
            raise _conflict("Document decision changed concurrently")
        return _projection(session, {**aggregate, **values})

    def get_by_approval_case_in_session(
        self,
        session: Session,
        *,
        tenant_id: str,
        approval_case_id: str,
        for_update: bool = False,
    ) -> dict[str, Any] | None:
        tenant = _scoped("tenant_id", tenant_id)
        case_id = _uuid("approval_case_id", approval_case_id)
        statement = select(EOS_EA_DOCUMENT_TABLE).where(
            EOS_EA_DOCUMENT_TABLE.c.tenant_id == tenant,
            EOS_EA_DOCUMENT_TABLE.c.approval_case_id == case_id,
        )
        if for_update:
            statement = statement.with_for_update()
        aggregate = session.execute(statement).mappings().one_or_none()
        return _projection(session, dict(aggregate)) if aggregate is not None else None

    def cancel_draft(
        self,
        *,
        tenant_id: str,
        document_id: str,
        owner_subject_id: str,
        expected_version: int,
        cancelled_at: datetime | None = None,
    ) -> dict[str, Any]:
        tenant = _scoped("tenant_id", tenant_id)
        identity = _uuid("document_id", document_id)
        owner = _scoped("owner_subject_id", owner_subject_id)
        expected = _positive_int("expected_version", expected_version)
        now = _instant(cancelled_at)
        try:
            with self._session_factory.begin() as session:
                aggregate = _required_document(
                    session,
                    tenant_id=tenant,
                    document_id=identity,
                    for_update=True,
                )
                _require_owner(aggregate, owner)
                if aggregate["state"] == "CANCELLED":
                    return _projection(session, aggregate)
                _require_draft(aggregate)
                if aggregate["version"] != expected:
                    raise _version_conflict()
                values = {
                    "state": "CANCELLED",
                    "version": expected + 1,
                    "updated_at": now,
                    "cancelled_at": now,
                }
                session.execute(
                    update(EOS_EA_DOCUMENT_TABLE)
                    .where(
                        EOS_EA_DOCUMENT_TABLE.c.tenant_id == tenant,
                        EOS_EA_DOCUMENT_TABLE.c.document_id == identity,
                        EOS_EA_DOCUMENT_TABLE.c.version == expected,
                    )
                    .values(**values)
                )
                return _projection(session, {**aggregate, **values})
        except EosElectronicApprovalDocumentError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def get_owner(
        self,
        *,
        tenant_id: str,
        document_id: str,
        owner_subject_id: str,
    ) -> dict[str, Any] | None:
        tenant = _scoped("tenant_id", tenant_id)
        identity = _uuid("document_id", document_id)
        owner = _scoped("owner_subject_id", owner_subject_id)
        try:
            with self._session_factory() as session:
                aggregate = _document(
                    session,
                    tenant_id=tenant,
                    document_id=identity,
                    for_update=False,
                )
                if aggregate is None or aggregate["owner_subject_id"] != owner:
                    return None
                return _projection(session, aggregate)
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def list_owner(
        self,
        *,
        tenant_id: str,
        owner_subject_id: str,
        states: Sequence[str] | None = None,
    ) -> list[dict[str, Any]]:
        tenant = _scoped("tenant_id", tenant_id)
        owner = _scoped("owner_subject_id", owner_subject_id)
        statement = select(EOS_EA_DOCUMENT_TABLE).where(
            EOS_EA_DOCUMENT_TABLE.c.tenant_id == tenant,
            EOS_EA_DOCUMENT_TABLE.c.owner_subject_id == owner,
        )
        if states is not None:
            normalized = tuple(_state(value) for value in states)
            if not normalized:
                return []
            statement = statement.where(EOS_EA_DOCUMENT_TABLE.c.state.in_(normalized))
        statement = statement.order_by(
            EOS_EA_DOCUMENT_TABLE.c.updated_at.desc(),
            EOS_EA_DOCUMENT_TABLE.c.document_id,
        )
        try:
            with self._session_factory() as session:
                return [
                    _projection(session, dict(row))
                    for row in session.execute(statement).mappings()
                ]
        except SQLAlchemyError as exc:
            raise _unavailable() from exc


def electronic_document_revision_hashes(revision):
    payload_hash = semantic_sha256_hash_ref(
        {"domain": "EOS-EA-DOCUMENT-PAYLOAD-V1", "payload": revision["payload"]}
    )
    attachment_hash = semantic_sha256_hash_ref(
        {
            "domain": "EOS-EA-DOCUMENT-ATTACHMENTS-V1",
            "items": revision["attachment_manifest"],
        }
    )
    content_hash = semantic_sha256_hash_ref(
        {
            "domain": "EOS-EA-DOCUMENT-REVISION-V1",
            **{
                key: revision[key]
                for key in (
                    "tenant_id",
                    "document_id",
                    "definition_id",
                    "company_id",
                    "owner_subject_id",
                    "definition_digest",
                    "template_digest",
                    "title",
                    "project_code",
                )
            },
            "payload_hash": payload_hash,
            "attachment_manifest_hash": attachment_hash,
        }
    )
    return {
        "payload_hash": payload_hash,
        "attachment_manifest_hash": attachment_hash,
        "content_hash": content_hash,
    }


def electronic_document_subject_hash(document, policy_hash):
    revision = document["current_revision"]
    return semantic_sha256_hash_ref(
        {
            "schema_version": "eos_ea_document_signoff_subject.v1",
            "tenant_id": document["tenant_id"],
            "document_id": document["document_id"],
            "revision_no": int(document["submitted_revision_no"]),
            "content_hash": revision["content_hash"],
            "definition_digest": revision["definition_digest"],
            "approval_policy_hash": policy_hash,
            "approval_line_hash": document["approval_line_hash"],
        }
    )


def electronic_document_decision_receipt_hash(tenant, case_id, decision_hash, state):
    return semantic_sha256_hash_ref(
        {
            "schema_version": "eos_ea_document_decision_receipt.v1",
            "tenant_id": tenant,
            "case_id": str(case_id),
            "decision_hash": decision_hash,
            "state": state,
        }
    )


def _revision_identity(
    value: ElectronicApprovalDocumentRevisionInput,
) -> dict[str, str]:
    return {
        "tenant_id": _scoped("tenant_id", value.tenant_id),
        "document_id": _uuid("document_id", value.document_id),
        "revision_id": _uuid("revision_id", value.revision_id),
        "definition_id": _uuid("definition_id", value.definition_id),
        "company_id": _uuid("company_id", value.company_id),
        "owner_subject_id": _scoped("owner_subject_id", value.owner_subject_id),
    }


def _revision_payload(
    value: ElectronicApprovalDocumentRevisionInput,
    *,
    definition: Mapping[str, Any],
) -> dict[str, Any]:
    identity = _revision_identity(value)
    if definition["aggregate_class"] != "NON_FINANCIAL_APPROVAL":
        raise _invalid("definition_id", "is not a non-financial approval")
    project_code = _project_code(value.project_code)
    _require_project_policy(definition["project_policy"], project_code)
    from nex_runtime.hr_leave_cancellation_contracts import (
        CANCELLATION_OPERATION,
        HrLeaveCancellationRequest,
    )
    if definition["document_type_code"] == CANCELLATION_OPERATION:
        try:
            payload = HrLeaveCancellationRequest.model_validate(value.payload).model_dump(mode="json")
        except ValueError as exc:
            raise _invalid("payload", "does not match the cancellation request") from exc
    else:
        payload = _typed_payload(value.payload, definition["template_definition"])
    from .hr_approval_effects import effect_requests
    try:
        effect_requests(dict(definition), payload)
    except (KeyError, ValueError, TypeError) as exc:
        raise _invalid(
            "payload", "does not match the admitted HR effect contract"
        ) from exc
    from nex_runtime.organization_history_contracts import HISTORY_DOCUMENT_TYPE

    if definition["document_type_code"] == HISTORY_DOCUMENT_TYPE:
        from .organization_history_admission import (
            parse_history_payload,
            require_history_definition,
        )

        try:
            require_history_definition(definition)
            parse_history_payload(payload)
        except (KeyError, ValueError, TypeError) as exc:
            raise _invalid(
                "payload", "does not match the organization history input contract"
            ) from exc
    attachments = _attachments(value.attachment_manifest)
    normalized = {
        **identity,
        "definition_digest": definition["definition_digest"],
        "template_digest": definition["template_digest"],
        "title": _text("title", value.title, 300),
        "project_code": project_code,
        "payload": payload,
        "attachment_manifest": attachments,
        "created_by_subject_id": identity["owner_subject_id"],
    }
    normalized.update(electronic_document_revision_hashes(normalized))
    return normalized


def _prepared_cancellation_definition(session, *, tenant_id, definition_id, at):
    from nex_runtime.hr_leave_cancellation_contracts import CANCELLATION_HANDLER

    definition = _definition(session, tenant_id=tenant_id, definition_id=definition_id)
    activation = (
        session.execute(
            select(EOS_EA_DOCUMENT_ACTIVATION_TABLE).where(
                EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.tenant_id == tenant_id,
                EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.definition_id == definition_id,
            )
        )
        .mappings()
        .one()
    )
    if (
        definition["handler_key"] != CANCELLATION_HANDLER
        or activation["state"] not in {"ADMITTED_INACTIVE", "ACTIVE"}
    ):
        raise _definition_unavailable()
    return definition


def _active_definition(
    session: Session,
    *,
    tenant_id: str,
    definition_id: str,
    at: datetime,
) -> dict[str, Any]:
    row = (
        session.execute(
            select(EOS_EA_DOCUMENT_DEFINITION_TABLE)
            .join(
                EOS_EA_DOCUMENT_ACTIVATION_TABLE,
                (
                    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.tenant_id
                    == EOS_EA_DOCUMENT_DEFINITION_TABLE.c.tenant_id
                )
                & (
                    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.definition_id
                    == EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_id
                ),
            )
            .where(
                EOS_EA_DOCUMENT_DEFINITION_TABLE.c.tenant_id == tenant_id,
                EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_id == definition_id,
                EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.state == "ACTIVE",
                EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.effective_from <= at,
                (
                    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.effective_until.is_(None)
                    | (EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.effective_until > at)
                ),
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise _definition_unavailable()
    return dict(row)


def _definition(
    session: Session, *, tenant_id: str, definition_id: str
) -> dict[str, Any]:
    row = (
        session.execute(
            select(EOS_EA_DOCUMENT_DEFINITION_TABLE).where(
                EOS_EA_DOCUMENT_DEFINITION_TABLE.c.tenant_id == tenant_id,
                EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_id == definition_id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise _definition_unavailable()
    return dict(row)


def _lock_document_identity(
    session: Session, *, tenant_id: str, document_id: str
) -> None:
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:scope, 0))"),
            {"scope": f"electronic-approval-document:{tenant_id}:{document_id}"},
        )


def _document(
    session: Session,
    *,
    tenant_id: str,
    document_id: str,
    for_update: bool,
) -> dict[str, Any] | None:
    statement = select(EOS_EA_DOCUMENT_TABLE).where(
        EOS_EA_DOCUMENT_TABLE.c.tenant_id == tenant_id,
        EOS_EA_DOCUMENT_TABLE.c.document_id == document_id,
    )
    if for_update:
        statement = statement.with_for_update()
    row = session.execute(statement).mappings().one_or_none()
    return None if row is None else dict(row)


def _required_document(
    session: Session,
    *,
    tenant_id: str,
    document_id: str,
    for_update: bool,
) -> dict[str, Any]:
    aggregate = _document(
        session,
        tenant_id=tenant_id,
        document_id=document_id,
        for_update=for_update,
    )
    if aggregate is None:
        raise _not_found()
    return aggregate


def _current_revision(session: Session, aggregate: Mapping[str, Any]) -> dict[str, Any]:
    row = (
        session.execute(
            select(EOS_EA_DOCUMENT_REVISION_TABLE).where(
                EOS_EA_DOCUMENT_REVISION_TABLE.c.tenant_id == aggregate["tenant_id"],
                EOS_EA_DOCUMENT_REVISION_TABLE.c.document_id
                == aggregate["document_id"],
                EOS_EA_DOCUMENT_REVISION_TABLE.c.revision_no
                == aggregate["current_revision_no"],
            )
        )
        .mappings()
        .one()
    )
    return dict(row)


def _insert_revision(
    session: Session,
    *,
    aggregate: Mapping[str, Any],
    payload: Mapping[str, Any],
    revision_no: int,
    predecessor_revision_no: int | None,
    created_at: datetime,
) -> None:
    session.execute(
        EOS_EA_DOCUMENT_REVISION_TABLE.insert().values(
            tenant_id=aggregate["tenant_id"],
            document_id=aggregate["document_id"],
            revision_no=revision_no,
            revision_id=payload["revision_id"],
            predecessor_revision_no=predecessor_revision_no,
            definition_id=payload["definition_id"],
            definition_digest=payload["definition_digest"],
            template_digest=payload["template_digest"],
            title=payload["title"],
            project_code=payload["project_code"],
            payload=payload["payload"],
            payload_hash=payload["payload_hash"],
            attachment_manifest=payload["attachment_manifest"],
            attachment_manifest_hash=payload["attachment_manifest_hash"],
            content_hash=payload["content_hash"],
            created_by_subject_id=payload["created_by_subject_id"],
            created_at=created_at,
        )
    )


def _projection(session: Session, aggregate: Mapping[str, Any]) -> dict[str, Any]:
    revision = _current_revision(session, aggregate)
    projection = {
        "schema_version": "eos_ea_document.v1",
        **{
            key: aggregate[key]
            for key in (
                "tenant_id",
                "document_id",
                "definition_id",
                "document_type_code",
                "company_id",
                "owner_subject_id",
                "state",
                "current_revision_no",
                "version",
                "submitted_revision_no",
                "submitted_content_hash",
                "approval_case_id",
                "approval_line_hash",
                "approval_receipt_hash",
                "decided_by_subject_id",
                "created_at",
                "updated_at",
                "submitted_at",
                "decided_at",
                "cancelled_at",
            )
        },
        "current_revision": {
            key: revision[key]
            for key in (
                "revision_no",
                "revision_id",
                "predecessor_revision_no",
                "definition_digest",
                "template_digest",
                "title",
                "project_code",
                "payload",
                "payload_hash",
                "attachment_manifest",
                "attachment_manifest_hash",
                "content_hash",
                "created_by_subject_id",
                "created_at",
            )
        },
    }
    for key in (
        "created_at",
        "updated_at",
        "submitted_at",
        "decided_at",
        "cancelled_at",
    ):
        projection[key] = _project_instant(projection[key])
    projection["current_revision"]["created_at"] = _project_instant(
        projection["current_revision"]["created_at"]
    )
    projection["rejection_reason"] = _rejection_reason(session, aggregate)
    return projection


def _rejection_reason(
    session: Session,
    aggregate: Mapping[str, Any],
) -> str | None:
    if aggregate.get("state") != "REJECTED" or not aggregate.get(
        "approval_case_id"
    ):
        return None
    from .accounting_approval import EOS_SCOPED_APPROVAL_DECISION_TABLE

    return session.execute(
        select(EOS_SCOPED_APPROVAL_DECISION_TABLE.c.decision_comment)
        .where(
            EOS_SCOPED_APPROVAL_DECISION_TABLE.c.tenant_id
            == aggregate["tenant_id"],
            EOS_SCOPED_APPROVAL_DECISION_TABLE.c.case_id
            == aggregate["approval_case_id"],
            EOS_SCOPED_APPROVAL_DECISION_TABLE.c.decision == "REJECT",
        )
        .order_by(EOS_SCOPED_APPROVAL_DECISION_TABLE.c.stage_order.desc())
        .limit(1)
    ).scalar_one_or_none()


def _typed_payload(
    value: Mapping[str, Any], template: Mapping[str, Any]
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid("payload", "must be an object")
    definitions = {item["key"]: item for item in template["fields"]}
    if set(value) - set(definitions):
        raise _invalid("payload", "contains unknown fields")
    normalized = {}
    for key, field in definitions.items():
        raw = value.get(key)
        if raw is None:
            if field["required"]:
                raise _invalid(f"payload.{key}", "is required")
            continue
        normalized[key] = _field_value(key, raw, field)
    return normalized


def _field_value(key: str, value: Any, field: Mapping[str, Any]) -> Any:
    control = field["control"]
    if control in {"TEXT", "MULTILINE_TEXT", "EMPLOYEE", "COMPANY", "PROJECT"}:
        return _text(f"payload.{key}", value, 10000)
    if control == "DATE":
        try:
            return date.fromisoformat(_text(f"payload.{key}", value, 10)).isoformat()
        except ValueError as exc:
            raise _invalid(f"payload.{key}", "must be an ISO date") from exc
    if control == "DATE_RANGE":
        if not isinstance(value, Mapping) or set(value) != {"start", "end"}:
            raise _invalid(f"payload.{key}", "must be a date range")
        try:
            start = date.fromisoformat(
                _text(f"payload.{key}.start", value["start"], 10)
            )
            end = date.fromisoformat(_text(f"payload.{key}.end", value["end"], 10))
        except ValueError as exc:
            raise _invalid(f"payload.{key}", "must contain ISO dates") from exc
        if end < start:
            raise _invalid(f"payload.{key}", "date range is reversed")
        return {"start": start.isoformat(), "end": end.isoformat()}
    if control == "NUMBER":
        raw = str(value)
        if _DECIMAL.fullmatch(raw) is None:
            raise _invalid(f"payload.{key}", "must be a canonical decimal")
        try:
            Decimal(raw)
        except InvalidOperation as exc:
            raise _invalid(f"payload.{key}", "must be a canonical decimal") from exc
        return raw
    if control == "MONEY":
        if not isinstance(value, Mapping) or set(value) != {"currency_code", "amount"}:
            raise _invalid(f"payload.{key}", "must be money")
        currency = value["currency_code"]
        amount = str(value["amount"])
        if not isinstance(currency, str) or _CURRENCY.fullmatch(currency) is None:
            raise _invalid(f"payload.{key}.currency_code", "is invalid")
        if _DECIMAL.fullmatch(amount) is None:
            raise _invalid(f"payload.{key}.amount", "is invalid")
        return {"currency_code": currency, "amount": amount}
    if control == "SELECT":
        if value not in field["options"]:
            raise _invalid(f"payload.{key}", "is not an admitted option")
        return value
    raise _invalid(f"payload.{key}", "has unsupported control")


def _attachments(values: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if isinstance(values, (str, bytes)) or len(values) > 50:
        raise _invalid("attachment_manifest", "is invalid")
    result = []
    for item in values:
        if not isinstance(item, Mapping) or set(item) != {
            "object_ref",
            "size",
            "media_type",
            "content_hash",
        }:
            raise _invalid("attachment_manifest", "item is invalid")
        size = item["size"]
        if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
            raise _invalid("attachment_manifest.size", "is invalid")
        result.append(
            {
                "object_ref": _text(
                    "attachment_manifest.object_ref", item["object_ref"], 1024
                ),
                "size": size,
                "media_type": _text(
                    "attachment_manifest.media_type", item["media_type"], 255
                ),
                "content_hash": _hash_ref(
                    "attachment_manifest.content_hash", item["content_hash"]
                ),
            }
        )
    return result


def _require_project_policy(policy: str, project_code: str | None) -> None:
    if policy == "REQUIRED" and project_code is None:
        raise _invalid("project_code", "is required")
    if policy == "FORBIDDEN" and project_code is not None:
        raise _invalid("project_code", "is forbidden")


def _project_code(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or _PROJECT_CODE.fullmatch(value) is None:
        raise _invalid("project_code", "is invalid")
    return value


def _require_owner(aggregate: Mapping[str, Any], actor: str) -> None:
    if aggregate["owner_subject_id"] != actor:
        raise EosElectronicApprovalDocumentError(
            "EA_DOCUMENT_FORBIDDEN", "Document owner does not match", status_code=403
        )


def _require_draft(aggregate: Mapping[str, Any]) -> None:
    if aggregate["state"] != "DRAFT":
        raise _state_conflict("Document is not editable")


def _require_version(
    aggregate: Mapping[str, Any], expected_version: int, expected_revision: int
) -> None:
    if (
        aggregate["version"] != expected_version
        or aggregate["current_revision_no"] != expected_revision
    ):
        raise _version_conflict()


def _state(value: Any) -> str:
    if not isinstance(value, str) or value not in ELECTRONIC_APPROVAL_DOCUMENT_STATES:
        raise _invalid("state", "is invalid")
    return value


def _decision(value: Any) -> str:
    if value not in {"APPROVED", "REJECTED"}:
        raise _invalid("decision", "must be APPROVED or REJECTED")
    return value


def _scoped(field: str, value: Any) -> str:
    if not isinstance(value, str) or _SCOPED_ID.fullmatch(value) is None:
        raise _invalid(field, "is invalid")
    return value


def _uuid(field: str, value: Any) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _invalid(field, "must be a UUID") from exc


def _text(field: str, value: Any, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise _invalid(field, "is invalid")
    return value.strip()


def _hash_ref(field: str, value: Any) -> str:
    try:
        return validate_hash_ref(value)
    except ValueError as exc:
        raise _invalid(field, "must be a SHA-256 hash reference") from exc


def _positive_int(field: str, value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise _invalid(field, "must be a positive integer")
    return value


def _instant(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("datetime", "must be timezone-aware")
    return value.astimezone(UTC)


def _project_instant(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _invalid(field: str, detail: str) -> EosElectronicApprovalDocumentError:
    return EosElectronicApprovalDocumentError(
        "EA_DOCUMENT_INVALID", f"{field} {detail}", status_code=422
    )


def _conflict(detail: str) -> EosElectronicApprovalDocumentError:
    return EosElectronicApprovalDocumentError(
        "EA_DOCUMENT_CONFLICT", detail, status_code=409
    )


def _state_conflict(detail: str) -> EosElectronicApprovalDocumentError:
    return EosElectronicApprovalDocumentError(
        "EA_DOCUMENT_STATE_CONFLICT", detail, status_code=409
    )


def _version_conflict() -> EosElectronicApprovalDocumentError:
    return EosElectronicApprovalDocumentError(
        "EA_DOCUMENT_VERSION_CONFLICT", "Document version is stale", status_code=409
    )


def _not_found() -> EosElectronicApprovalDocumentError:
    return EosElectronicApprovalDocumentError(
        "EA_DOCUMENT_NOT_FOUND", "Document was not found", status_code=404
    )


def _definition_unavailable() -> EosElectronicApprovalDocumentError:
    return EosElectronicApprovalDocumentError(
        "EA_DOCUMENT_DEFINITION_UNAVAILABLE",
        "Active document definition was not found",
        status_code=409,
    )


def _unavailable() -> EosElectronicApprovalDocumentError:
    return EosElectronicApprovalDocumentError(
        "EA_DOCUMENT_UNAVAILABLE",
        "Electronic approval document storage is unavailable",
        status_code=503,
        retryable=True,
    )


__all__ = (
    "ELECTRONIC_APPROVAL_DOCUMENT_STATES",
    "EOS_EA_DOCUMENT_REVISION_TABLE",
    "EOS_EA_DOCUMENT_TABLE",
    "ElectronicApprovalDocumentDecisionInput",
    "ElectronicApprovalDocumentRevisionInput",
    "ElectronicApprovalDocumentSubmissionInput",
    "EosElectronicApprovalDocumentError",
    "SqlAlchemyEosElectronicApprovalDocumentRepository",
)
