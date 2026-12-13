from __future__ import annotations

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from nex_runtime import build_unit_of_work
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import (
    Boolean,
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
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .approval_policies import (
    EOS_APPROVAL_POLICY_STAGE_TABLE,
    EOS_APPROVAL_POLICY_TABLE,
)
from .business_transactions import EOS_METADATA

EOS_APPROVAL_REVISION_LINE_TYPES = frozenset({"APPROVAL", "CONSENT", "REFERENCE"})
EOS_APPROVAL_REVISION_ROUTING_MODES = frozenset(
    {"ORGANIZATION_LADDER", "DIRECT_PRINCIPAL", "AUTHORITY_ROLE", "REFERENCE"}
)
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_DOCUMENT_KIND = re.compile(r"^[A-Z][A-Z0-9_.]{0,63}$")
_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")


EOS_APPROVAL_LINE_REVISION_TABLE = Table(
    "eos_approval_line_revision",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("line_revision_id", Uuid(as_uuid=False), primary_key=True),
    Column("idempotency_key", String(256), nullable=False),
    Column("document_kind", String(64), nullable=False),
    Column("document_id", String(128), nullable=False),
    Column("document_revision", Integer, nullable=False),
    Column("document_hash", String(71), nullable=False),
    Column("approval_policy_id", Uuid(as_uuid=False), nullable=False),
    Column("policy_version", Integer, nullable=False),
    Column("policy_hash", String(71), nullable=False),
    Column("requester_subject_id", String(128), nullable=False),
    Column("requester_org_authority_hash", String(71), nullable=False),
    Column("approval_count", Integer, nullable=False),
    Column("consent_count", Integer, nullable=False),
    Column("reference_count", Integer, nullable=False),
    Column("entry_count", Integer, nullable=False),
    Column("semantic_hash", String(71), nullable=False),
    Column("created_by", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "idempotency_key",
        name="ux_eos_approval_line_revision_idempotency",
    ),
    UniqueConstraint(
        "tenant_id",
        "document_kind",
        "document_id",
        "document_revision",
        name="ux_eos_approval_line_revision_document",
    ),
    UniqueConstraint(
        "tenant_id",
        "semantic_hash",
        name="ux_eos_approval_line_revision_hash",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "approval_policy_id"),
        ("eos_approval_policy.tenant_id", "eos_approval_policy.approval_policy_id"),
        name="fk_eos_approval_line_revision_policy",
    ),
    CheckConstraint(
        "document_revision > 0",
        name="ck_eos_approval_line_revision_document_revision",
    ),
    CheckConstraint(
        "policy_version > 0", name="ck_eos_approval_line_revision_policy_version"
    ),
    CheckConstraint(
        "approval_count BETWEEN 0 AND 4 "
        "AND consent_count BETWEEN 0 AND 5 "
        "AND reference_count BETWEEN 0 AND 5 "
        "AND entry_count = approval_count + consent_count + reference_count "
        "AND approval_count + consent_count BETWEEN 1 AND 9",
        name="ck_eos_approval_line_revision_counts",
    ),
)

EOS_APPROVAL_LINE_ENTRY_TABLE = Table(
    "eos_approval_line_entry",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("line_revision_id", Uuid(as_uuid=False), primary_key=True),
    Column("line_type", String(16), primary_key=True),
    Column("line_order", Integer, primary_key=True),
    Column("execution_order", Integer, nullable=True),
    Column("routing_mode", String(32), nullable=False),
    Column("position_type", String(32), nullable=True),
    Column("principal_ref", String(128), nullable=True),
    Column("authority_role", String(64), nullable=True),
    Column("mandatory", Boolean, nullable=False),
    Column("manually_changed", Boolean, nullable=False),
    Column("manual_change_reason", String(1000), nullable=True),
    Column("authority_hash", String(71), nullable=False),
    ForeignKeyConstraint(
        ("tenant_id", "line_revision_id"),
        (
            "eos_approval_line_revision.tenant_id",
            "eos_approval_line_revision.line_revision_id",
        ),
        name="fk_eos_approval_line_entry_revision",
    ),
    CheckConstraint(
        "line_type IN ('APPROVAL', 'CONSENT', 'REFERENCE')",
        name="ck_eos_approval_line_entry_type",
    ),
    CheckConstraint(
        "(line_type = 'APPROVAL' AND line_order BETWEEN 1 AND 4) OR "
        "(line_type IN ('CONSENT', 'REFERENCE') AND line_order BETWEEN 1 AND 5)",
        name="ck_eos_approval_line_entry_order",
    ),
    CheckConstraint(
        "(line_type IN ('APPROVAL', 'CONSENT') "
        "AND execution_order BETWEEN 1 AND 9) OR "
        "(line_type = 'REFERENCE' AND execution_order IS NULL)",
        name="ck_eos_approval_line_entry_execution",
    ),
    CheckConstraint(
        "(line_type IN ('APPROVAL', 'CONSENT') AND mandatory = 1) OR "
        "(line_type = 'REFERENCE' AND mandatory = 0)",
        name="ck_eos_approval_line_entry_blocking",
    ),
    CheckConstraint(
        "(manually_changed = 0 AND manual_change_reason IS NULL) OR "
        "(manually_changed = 1 AND manual_change_reason IS NOT NULL)",
        name="ck_eos_approval_line_entry_manual_reason",
    ),
)
Index(
    "ux_eos_approval_line_entry_execution",
    EOS_APPROVAL_LINE_ENTRY_TABLE.c.tenant_id,
    EOS_APPROVAL_LINE_ENTRY_TABLE.c.line_revision_id,
    EOS_APPROVAL_LINE_ENTRY_TABLE.c.execution_order,
    unique=True,
    sqlite_where=EOS_APPROVAL_LINE_ENTRY_TABLE.c.execution_order.is_not(None),
    postgresql_where=EOS_APPROVAL_LINE_ENTRY_TABLE.c.execution_order.is_not(None),
)


class EosApprovalLineError(RuntimeError):
    def __init__(self, error_code: str, detail: str, *, status_code: int) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


@dataclass(frozen=True)
class ApprovalLineEntryInput:
    line_type: str
    line_order: int
    routing_mode: str
    authority_hash: str
    execution_order: int | None = None
    position_type: str | None = None
    principal_ref: str | None = None
    authority_role: str | None = None
    mandatory: bool = True
    manually_changed: bool = False
    manual_change_reason: str | None = None


@dataclass(frozen=True)
class ApprovalLineRevisionInput:
    tenant_id: str
    line_revision_id: str
    idempotency_key: str
    document_kind: str
    document_id: str
    document_revision: int
    document_hash: str
    approval_policy_id: str
    policy_version: int
    policy_hash: str
    requester_subject_id: str
    requester_org_authority_hash: str
    entries: Sequence[ApprovalLineEntryInput]
    created_by: str


class SqlAlchemyEosApprovalLineRevisionRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def freeze(self, value: ApprovalLineRevisionInput) -> dict[str, Any]:
        header, entries, _semantic = _records(value)
        try:
            with build_unit_of_work(self._session_factory) as transaction:
                policy, policy_stages = _load_policy(
                    transaction.db,
                    tenant_id=header["tenant_id"],
                    policy_id=header["approval_policy_id"],
                )
                _require_policy_match(header, entries, policy, policy_stages)
                existing = _load_existing(
                    transaction.db,
                    tenant_id=header["tenant_id"],
                    line_revision_id=header["line_revision_id"],
                    idempotency_key=header["idempotency_key"],
                )
                if existing is not None:
                    if existing["semantic_hash"] != header["semantic_hash"]:
                        raise _conflict(
                            "Approval line replay changed immutable semantics"
                        )
                    persisted_entries = _load_entries(
                        transaction.db,
                        tenant_id=header["tenant_id"],
                        line_revision_id=header["line_revision_id"],
                    )
                    return _projection(existing, persisted_entries, replay=True)
                transaction.db.execute(
                    EOS_APPROVAL_LINE_REVISION_TABLE.insert().values(**header)
                )
                transaction.db.execute(EOS_APPROVAL_LINE_ENTRY_TABLE.insert(), entries)
        except EosApprovalLineError:
            raise
        except IntegrityError as exc:
            raise _conflict(
                "Approval line revision conflicts with stored evidence"
            ) from exc
        except SQLAlchemyError as exc:
            raise EosApprovalLineError(
                "EOS_APPROVAL_LINE_PERSISTENCE_FAILED",
                "Approval line persistence is unavailable",
                status_code=503,
            ) from exc
        return _projection(header, entries, replay=False)

    def get(self, *, tenant_id: str, line_revision_id: str) -> dict[str, Any] | None:
        tenant = _scoped_id("tenant_id", tenant_id, 128)
        revision_id = _uuid("line_revision_id", line_revision_id)
        try:
            with self._session_factory() as session:
                header = (
                    session.execute(
                        select(EOS_APPROVAL_LINE_REVISION_TABLE).where(
                            EOS_APPROVAL_LINE_REVISION_TABLE.c.tenant_id == tenant,
                            EOS_APPROVAL_LINE_REVISION_TABLE.c.line_revision_id
                            == revision_id,
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if header is None:
                    return None
                entries = _load_entries(
                    session, tenant_id=tenant, line_revision_id=revision_id
                )
        except SQLAlchemyError as exc:
            raise EosApprovalLineError(
                "EOS_APPROVAL_LINE_PERSISTENCE_FAILED",
                "Approval line persistence is unavailable",
                status_code=503,
            ) from exc
        return _projection(dict(header), entries, replay=False)


def _records(
    value: ApprovalLineRevisionInput,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    tenant_id = _scoped_id("tenant_id", value.tenant_id, 128)
    line_revision_id = _uuid("line_revision_id", value.line_revision_id)
    entries = _entries(value.entries, requester_subject_id=value.requester_subject_id)
    counts = {
        line_type: sum(item["line_type"] == line_type for item in entries)
        for line_type in EOS_APPROVAL_REVISION_LINE_TYPES
    }
    semantic = {
        "schema_version": "eos_approval_line_revision.v1",
        "tenant_id": tenant_id,
        "line_revision_id": line_revision_id,
        "idempotency_key": _scoped_id("idempotency_key", value.idempotency_key, 256),
        "document_kind": _document_kind(value.document_kind),
        "document_id": _scoped_id("document_id", value.document_id, 128),
        "document_revision": _positive_int(
            "document_revision", value.document_revision
        ),
        "document_hash": _hash_ref("document_hash", value.document_hash),
        "approval_policy_id": _uuid("approval_policy_id", value.approval_policy_id),
        "policy_version": _positive_int("policy_version", value.policy_version),
        "policy_hash": _hash_ref("policy_hash", value.policy_hash),
        "requester_subject_id": _scoped_id(
            "requester_subject_id", value.requester_subject_id, 128
        ),
        "requester_org_authority_hash": _hash_ref(
            "requester_org_authority_hash", value.requester_org_authority_hash
        ),
        "entries": [
            {
                key: item[key]
                for key in item
                if key not in {"tenant_id", "line_revision_id"}
            }
            for item in entries
        ],
        "created_by": _scoped_id("created_by", value.created_by, 128),
    }
    semantic_hash = semantic_sha256_hash_ref(
        {"domain": "EOS-ORGANIZATIONAL-APPROVAL-LINE-REVISION-V1", **semantic}
    )
    now = datetime.now(UTC)
    header = {
        **{
            key: semantic[key]
            for key in semantic
            if key not in {"entries", "schema_version"}
        },
        "approval_count": counts["APPROVAL"],
        "consent_count": counts["CONSENT"],
        "reference_count": counts["REFERENCE"],
        "entry_count": len(entries),
        "semantic_hash": semantic_hash,
        "created_at": now,
    }
    persisted_entries = [
        {"tenant_id": tenant_id, "line_revision_id": line_revision_id, **item}
        for item in entries
    ]
    return header, persisted_entries, semantic


def _entries(
    values: Sequence[ApprovalLineEntryInput], *, requester_subject_id: str
) -> list[dict[str, Any]]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise _invalid("entries", "must be a sequence")
    requester = _scoped_id("requester_subject_id", requester_subject_id, 128)
    result: list[dict[str, Any]] = []
    counts = {line_type: 0 for line_type in EOS_APPROVAL_REVISION_LINE_TYPES}
    blocking_principals: set[str] = set()
    consent_roles: set[str] = set()
    execution_orders: list[int] = []
    for value in values:
        if not isinstance(value, ApprovalLineEntryInput):
            raise _invalid("entries", "must contain ApprovalLineEntryInput values")
        line_type = _choice(
            "line_type", value.line_type, EOS_APPROVAL_REVISION_LINE_TYPES
        )
        counts[line_type] += 1
        line_order = _positive_int("line_order", value.line_order)
        if line_order != counts[line_type]:
            raise _invalid("line_order", "must be contiguous within each line")
        max_count = 4 if line_type == "APPROVAL" else 5
        if counts[line_type] > max_count:
            raise _invalid("entries", f"{line_type} line exceeds {max_count} entries")
        routing_mode = _choice(
            "routing_mode", value.routing_mode, EOS_APPROVAL_REVISION_ROUTING_MODES
        )
        position_type = _optional_scoped_id("position_type", value.position_type, 32)
        principal_ref = _optional_scoped_id("principal_ref", value.principal_ref, 128)
        authority_role = _optional_scoped_id("authority_role", value.authority_role, 64)
        execution_order = (
            _positive_int("execution_order", value.execution_order)
            if value.execution_order is not None
            else None
        )
        mandatory = _bool("mandatory", value.mandatory)
        manually_changed = _bool("manually_changed", value.manually_changed)
        reason = _optional_text(
            "manual_change_reason", value.manual_change_reason, 1000
        )
        if manually_changed != (reason is not None):
            raise _invalid(
                "manual_change_reason",
                "is required exactly when an entry was manually changed",
            )
        if line_type == "APPROVAL":
            if (
                routing_mode != "ORGANIZATION_LADDER"
                or position_type is None
                or principal_ref is None
                or authority_role is not None
                or execution_order is None
                or not mandatory
            ):
                raise _invalid("entries", "APPROVAL entry routing is invalid")
        elif line_type == "CONSENT":
            direct = (
                routing_mode == "DIRECT_PRINCIPAL"
                and principal_ref is not None
                and authority_role is not None
            )
            pooled = (
                routing_mode == "AUTHORITY_ROLE"
                and principal_ref is None
                and authority_role is not None
            )
            if (
                position_type is not None
                or execution_order is None
                or not (direct or pooled)
                or not mandatory
            ):
                raise _invalid("entries", "CONSENT entry routing is invalid")
        else:
            if (
                routing_mode != "REFERENCE"
                or position_type is not None
                or principal_ref is None
                or authority_role is not None
                or execution_order is not None
                or mandatory
            ):
                raise _invalid("entries", "REFERENCE entry routing is invalid")
        if line_type != "REFERENCE":
            execution_orders.append(execution_order or 0)
            if principal_ref is not None:
                if principal_ref == requester:
                    raise _invalid(
                        "principal_ref", "requester cannot decide own document"
                    )
                if principal_ref in blocking_principals:
                    raise _invalid(
                        "principal_ref", "blocking principals must be unique"
                    )
                blocking_principals.add(principal_ref)
            if authority_role is not None:
                if authority_role in consent_roles:
                    raise _invalid("authority_role", "consent roles must be unique")
                consent_roles.add(authority_role)
        result.append(
            {
                "line_type": line_type,
                "line_order": line_order,
                "execution_order": execution_order,
                "routing_mode": routing_mode,
                "position_type": position_type,
                "principal_ref": principal_ref,
                "authority_role": authority_role,
                "mandatory": mandatory,
                "manually_changed": manually_changed,
                "manual_change_reason": reason,
                "authority_hash": _hash_ref("authority_hash", value.authority_hash),
            }
        )
    if not execution_orders or sorted(execution_orders) != list(
        range(1, len(execution_orders) + 1)
    ):
        raise _invalid("execution_order", "must be one contiguous blocking order")
    return result


def _require_policy_match(
    header: Mapping[str, Any],
    entries: Sequence[Mapping[str, Any]],
    policy: Mapping[str, Any],
    stages: Sequence[Mapping[str, Any]],
) -> None:
    if (
        int(policy["version"]) != int(header["policy_version"])
        or policy["policy_hash"] != header["policy_hash"]
    ):
        raise _conflict("Approval policy revision differs from frozen line")
    blocking = sorted(
        (item for item in entries if item["line_type"] != "REFERENCE"),
        key=lambda item: int(item["execution_order"]),
    )
    if len(blocking) != len(stages):
        raise _conflict("Approval policy blocking gate count differs")
    for entry, stage in zip(blocking, stages, strict=True):
        expected = {
            "line_type": stage.get("line_type") or "APPROVAL",
            "line_order": int(stage.get("line_order") or stage["stage_order"]),
            "execution_order": int(stage["stage_order"]),
            "routing_mode": stage.get("routing_mode") or "ORGANIZATION_LADDER",
            "position_type": stage.get("position_type"),
            "authority_role": stage.get("authority_role"),
        }
        direct_consent = (
            expected["line_type"] == "CONSENT"
            and expected["routing_mode"] == "AUTHORITY_ROLE"
            and entry.get("routing_mode") == "DIRECT_PRINCIPAL"
            and entry.get("principal_ref") is not None
            and entry.get("authority_role") == expected["authority_role"]
        )
        compared_keys = (
            (
                "line_type",
                "line_order",
                "execution_order",
                "position_type",
            )
            if direct_consent
            else tuple(expected)
        )
        if any(entry.get(key) != expected[key] for key in compared_keys):
            raise _conflict("Approval line differs from admitted policy")


def _load_policy(
    session: Session, *, tenant_id: str, policy_id: str
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    policy = (
        session.execute(
            select(EOS_APPROVAL_POLICY_TABLE).where(
                EOS_APPROVAL_POLICY_TABLE.c.tenant_id == tenant_id,
                EOS_APPROVAL_POLICY_TABLE.c.approval_policy_id == policy_id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if policy is None:
        raise EosApprovalLineError(
            "EOS_APPROVAL_LINE_POLICY_NOT_FOUND",
            "Approval policy was not found",
            status_code=404,
        )
    stages = list(
        session.execute(
            select(EOS_APPROVAL_POLICY_STAGE_TABLE)
            .where(
                EOS_APPROVAL_POLICY_STAGE_TABLE.c.tenant_id == tenant_id,
                EOS_APPROVAL_POLICY_STAGE_TABLE.c.approval_policy_id == policy_id,
            )
            .order_by(EOS_APPROVAL_POLICY_STAGE_TABLE.c.stage_order)
        ).mappings()
    )
    return dict(policy), [dict(stage) for stage in stages]


def _load_existing(
    session: Session,
    *,
    tenant_id: str,
    line_revision_id: str,
    idempotency_key: str,
) -> dict[str, Any] | None:
    row = (
        session.execute(
            select(EOS_APPROVAL_LINE_REVISION_TABLE).where(
                EOS_APPROVAL_LINE_REVISION_TABLE.c.tenant_id == tenant_id,
                (
                    EOS_APPROVAL_LINE_REVISION_TABLE.c.line_revision_id
                    == line_revision_id
                )
                | (
                    EOS_APPROVAL_LINE_REVISION_TABLE.c.idempotency_key
                    == idempotency_key
                ),
            )
        )
        .mappings()
        .one_or_none()
    )
    return dict(row) if row is not None else None


def _load_entries(
    session: Session, *, tenant_id: str, line_revision_id: str
) -> list[dict[str, Any]]:
    rows = session.execute(
        select(EOS_APPROVAL_LINE_ENTRY_TABLE)
        .where(
            EOS_APPROVAL_LINE_ENTRY_TABLE.c.tenant_id == tenant_id,
            EOS_APPROVAL_LINE_ENTRY_TABLE.c.line_revision_id == line_revision_id,
        )
        .order_by(
            EOS_APPROVAL_LINE_ENTRY_TABLE.c.line_type,
            EOS_APPROVAL_LINE_ENTRY_TABLE.c.line_order,
        )
    ).mappings()
    return [dict(row) for row in rows]


def _projection(
    header: Mapping[str, Any], entries: Sequence[Mapping[str, Any]], *, replay: bool
) -> dict[str, Any]:
    ordered = sorted(
        entries,
        key=lambda item: (
            {"APPROVAL": 0, "CONSENT": 1, "REFERENCE": 2}[str(item["line_type"])],
            int(item["line_order"]),
        ),
    )
    return {
        "schema_version": "eos_approval_line_revision.v1",
        "tenant_id": header["tenant_id"],
        "line_revision_id": str(header["line_revision_id"]),
        "idempotency_key": header["idempotency_key"],
        "document_ref": {
            "kind": header["document_kind"],
            "id": header["document_id"],
            "revision": int(header["document_revision"]),
            "hash": header["document_hash"],
        },
        "policy_ref": {
            "id": str(header["approval_policy_id"]),
            "version": int(header["policy_version"]),
            "hash": header["policy_hash"],
        },
        "requester_subject_id": header["requester_subject_id"],
        "requester_org_authority_hash": header["requester_org_authority_hash"],
        "counts": {
            "approval": int(header["approval_count"]),
            "consent": int(header["consent_count"]),
            "reference": int(header["reference_count"]),
        },
        "entries": [
            {
                key: item[key]
                for key in (
                    "line_type",
                    "line_order",
                    "execution_order",
                    "routing_mode",
                    "position_type",
                    "principal_ref",
                    "authority_role",
                    "mandatory",
                    "manually_changed",
                    "manual_change_reason",
                    "authority_hash",
                )
            }
            for item in ordered
        ],
        "semantic_hash": header["semantic_hash"],
        "created_by": header["created_by"],
        "created_at": _timestamp(header["created_at"]),
        "replay": replay,
    }


def _choice(field: str, value: object, allowed: frozenset[str]) -> str:
    normalized = str(value).strip().upper() if value is not None else ""
    if normalized not in allowed:
        raise _invalid(field, f"must be one of {sorted(allowed)}")
    return normalized


def _uuid(field: str, value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise _invalid(field, "must be a UUID") from exc


def _scoped_id(field: str, value: object, maximum: int) -> str:
    normalized = str(value).strip() if value is not None else ""
    if len(normalized) > maximum or not _SCOPED_ID.fullmatch(normalized):
        raise _invalid(field, "has invalid scoped identity syntax")
    return normalized


def _optional_scoped_id(field: str, value: object, maximum: int) -> str | None:
    return None if value is None else _scoped_id(field, value, maximum)


def _document_kind(value: object) -> str:
    normalized = str(value).strip().upper() if value is not None else ""
    if not _DOCUMENT_KIND.fullmatch(normalized):
        raise _invalid("document_kind", "has invalid document kind syntax")
    return normalized


def _hash_ref(field: str, value: object) -> str:
    normalized = str(value).strip() if value is not None else ""
    if not _HASH_REF.fullmatch(normalized):
        raise _invalid(field, "must be a sha256 hash reference")
    return normalized


def _positive_int(field: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise _invalid(field, "must be a positive integer")
    return value


def _bool(field: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise _invalid(field, "must be a boolean")
    return value


def _optional_text(field: str, value: object, maximum: int) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip()
    if not normalized or len(normalized) > maximum:
        raise _invalid(field, f"must contain 1..{maximum} characters")
    return normalized


def _timestamp(value: datetime) -> str:
    normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _invalid(field: str, detail: str) -> EosApprovalLineError:
    return EosApprovalLineError(
        "EOS_APPROVAL_LINE_INVALID", f"{field} {detail}", status_code=422
    )


def _conflict(detail: str) -> EosApprovalLineError:
    return EosApprovalLineError("EOS_APPROVAL_LINE_CONFLICT", detail, status_code=409)
