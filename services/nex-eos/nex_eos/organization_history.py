from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import (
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
from sqlalchemy.orm import Session, sessionmaker

from .business_transactions import EOS_METADATA

EOS_ORGANIZATION_HISTORY_ORIGINS = frozenset({"LIVE", "BACKFILL"})
EOS_ORGANIZATION_HISTORY_COMPLETENESS = frozenset(
    {"COMPLETE", "COMPLETE_FROM_FOUNDATION", "PARTIAL_PRE_FOUNDATION"}
)
EOS_ORG_UNIT_HISTORY_EVENTS = frozenset(
    {
        "BASELINE_ACTIVE",
        "BASELINE_INACTIVE",
        "CREATED",
        "REVISED",
        "REPARENTED",
        "STATUS_CHANGED",
    }
)
EOS_ORG_MEMBERSHIP_HISTORY_EVENTS = frozenset(
    {
        "BASELINE_ACTIVE",
        "BASELINE_INACTIVE",
        "ASSIGNED",
        "REVISED",
        "ENDED",
        "REACTIVATED",
    }
)
EOS_POSITION_ASSIGNMENT_HISTORY_EVENTS = frozenset(
    {
        "BASELINE_ACTIVE",
        "BASELINE_INACTIVE",
        "ASSIGNED",
        "ENDED",
        "REACTIVATED",
    }
)


EOS_ORG_UNIT_HISTORY_TABLE = Table(
    "eos_org_unit_history",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("unit_history_id", Uuid(as_uuid=False), primary_key=True),
    Column("org_unit_id", Uuid(as_uuid=False), nullable=False),
    Column("event_kind", String(32), nullable=False),
    Column("org_unit_code", String(64), nullable=False),
    Column("name", String(256), nullable=False),
    Column("org_unit_type", String(16), nullable=False),
    Column("parent_org_unit_id", Uuid(as_uuid=False), nullable=True),
    Column("org_status", String(16), nullable=False),
    Column("source_version", Integer, nullable=False),
    Column("unit_valid_from", DateTime(timezone=True), nullable=False),
    Column("unit_valid_to", DateTime(timezone=True), nullable=True),
    Column("effective_at", DateTime(timezone=True), nullable=False),
    Column("actor_subject_id", String(128), nullable=False),
    Column("source_event_id", String(512), nullable=False),
    Column("source_event_hash", String(71), nullable=False),
    Column("correlation_id", String(512), nullable=False),
    Column("causation_id", String(512), nullable=False),
    Column("history_origin", String(16), nullable=False),
    Column("history_completeness", String(32), nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "org_unit_id",
        "source_version",
        name="ux_eos_org_unit_history_version",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "org_unit_id"),
        ("eos_org_unit.tenant_id", "eos_org_unit.org_unit_id"),
        name="fk_eos_org_unit_history_unit",
    ),
    CheckConstraint(
        "event_kind IN ('BASELINE_ACTIVE', 'BASELINE_INACTIVE', 'CREATED', "
        "'REVISED', 'REPARENTED', 'STATUS_CHANGED')",
        name="ck_eos_org_unit_history_event",
    ),
    CheckConstraint(
        "org_status IN ('ACTIVE', 'INACTIVE')",
        name="ck_eos_org_unit_history_status",
    ),
    CheckConstraint(
        "source_version > 0", name="ck_eos_org_unit_history_source_version"
    ),
    CheckConstraint(
        "unit_valid_to IS NULL OR unit_valid_to >= unit_valid_from",
        name="ck_eos_org_unit_history_period",
    ),
    CheckConstraint(
        "history_origin IN ('LIVE', 'BACKFILL')",
        name="ck_eos_org_unit_history_origin",
    ),
    CheckConstraint(
        "history_completeness IN ('COMPLETE', 'COMPLETE_FROM_FOUNDATION', "
        "'PARTIAL_PRE_FOUNDATION')",
        name="ck_eos_org_unit_history_completeness",
    ),
)
Index(
    "ix_eos_org_unit_history_unit",
    EOS_ORG_UNIT_HISTORY_TABLE.c.tenant_id,
    EOS_ORG_UNIT_HISTORY_TABLE.c.org_unit_id,
    EOS_ORG_UNIT_HISTORY_TABLE.c.effective_at,
    EOS_ORG_UNIT_HISTORY_TABLE.c.source_version,
)
Index(
    "ix_eos_org_unit_history_parent",
    EOS_ORG_UNIT_HISTORY_TABLE.c.tenant_id,
    EOS_ORG_UNIT_HISTORY_TABLE.c.parent_org_unit_id,
    EOS_ORG_UNIT_HISTORY_TABLE.c.effective_at,
)


EOS_ORG_MEMBERSHIP_HISTORY_TABLE = Table(
    "eos_org_membership_history",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("membership_history_id", Uuid(as_uuid=False), primary_key=True),
    Column("org_membership_id", Uuid(as_uuid=False), nullable=False),
    Column("org_unit_id", Uuid(as_uuid=False), nullable=False),
    Column("event_kind", String(32), nullable=False),
    Column("principal_ref_type", String(32), nullable=False),
    Column("principal_id", String(128), nullable=False),
    Column("membership_kind", String(16), nullable=False),
    Column("membership_status", String(16), nullable=False),
    Column("source_version", Integer, nullable=False),
    Column("membership_valid_from", DateTime(timezone=True), nullable=False),
    Column("membership_valid_to", DateTime(timezone=True), nullable=True),
    Column("effective_at", DateTime(timezone=True), nullable=False),
    Column("actor_subject_id", String(128), nullable=False),
    Column("source_event_id", String(512), nullable=False),
    Column("source_event_hash", String(71), nullable=False),
    Column("correlation_id", String(512), nullable=False),
    Column("causation_id", String(512), nullable=False),
    Column("history_origin", String(16), nullable=False),
    Column("history_completeness", String(32), nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "org_membership_id",
        "source_version",
        name="ux_eos_org_membership_history_version",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "org_membership_id"),
        ("eos_org_membership.tenant_id", "eos_org_membership.org_membership_id"),
        name="fk_eos_org_membership_history_membership",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "org_unit_id"),
        ("eos_org_unit.tenant_id", "eos_org_unit.org_unit_id"),
        name="fk_eos_org_membership_history_unit",
    ),
    CheckConstraint(
        "event_kind IN ('BASELINE_ACTIVE', 'BASELINE_INACTIVE', 'ASSIGNED', "
        "'REVISED', 'ENDED', 'REACTIVATED')",
        name="ck_eos_org_membership_history_event",
    ),
    CheckConstraint(
        "membership_kind IN ('PRIMARY', 'SECONDARY')",
        name="ck_eos_org_membership_history_kind",
    ),
    CheckConstraint(
        "membership_status IN ('ACTIVE', 'INACTIVE')",
        name="ck_eos_org_membership_history_status",
    ),
    CheckConstraint(
        "source_version > 0", name="ck_eos_org_membership_history_source_version"
    ),
    CheckConstraint(
        "membership_valid_to IS NULL OR membership_valid_to >= membership_valid_from",
        name="ck_eos_org_membership_history_period",
    ),
    CheckConstraint(
        "history_origin IN ('LIVE', 'BACKFILL')",
        name="ck_eos_org_membership_history_origin",
    ),
    CheckConstraint(
        "history_completeness IN ('COMPLETE', 'COMPLETE_FROM_FOUNDATION', "
        "'PARTIAL_PRE_FOUNDATION')",
        name="ck_eos_org_membership_history_completeness",
    ),
)
Index(
    "ix_eos_org_membership_history_subject",
    EOS_ORG_MEMBERSHIP_HISTORY_TABLE.c.tenant_id,
    EOS_ORG_MEMBERSHIP_HISTORY_TABLE.c.principal_ref_type,
    EOS_ORG_MEMBERSHIP_HISTORY_TABLE.c.principal_id,
    EOS_ORG_MEMBERSHIP_HISTORY_TABLE.c.effective_at,
    EOS_ORG_MEMBERSHIP_HISTORY_TABLE.c.source_version,
)
Index(
    "ix_eos_org_membership_history_unit",
    EOS_ORG_MEMBERSHIP_HISTORY_TABLE.c.tenant_id,
    EOS_ORG_MEMBERSHIP_HISTORY_TABLE.c.org_unit_id,
    EOS_ORG_MEMBERSHIP_HISTORY_TABLE.c.effective_at,
)


EOS_POSITION_ASSIGNMENT_HISTORY_TABLE = Table(
    "eos_position_assignment_history",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("assignment_history_id", Uuid(as_uuid=False), primary_key=True),
    Column("position_assignment_id", Uuid(as_uuid=False), nullable=False),
    Column("position_id", Uuid(as_uuid=False), nullable=False),
    Column("event_kind", String(32), nullable=False),
    Column("position_type", String(32), nullable=False),
    Column("org_unit_id", Uuid(as_uuid=False), nullable=False),
    Column("principal_ref_type", String(32), nullable=False),
    Column("principal_id", String(128), nullable=False),
    Column("assignment_status", String(16), nullable=False),
    Column("source_version", Integer, nullable=False),
    Column("assignment_valid_from", DateTime(timezone=True), nullable=False),
    Column("assignment_valid_to", DateTime(timezone=True), nullable=True),
    Column("effective_at", DateTime(timezone=True), nullable=False),
    Column("actor_subject_id", String(128), nullable=False),
    Column("source_event_id", String(512), nullable=False),
    Column("source_event_hash", String(71), nullable=False),
    Column("correlation_id", String(512), nullable=False),
    Column("causation_id", String(512), nullable=False),
    Column("history_origin", String(16), nullable=False),
    Column("history_completeness", String(32), nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "position_assignment_id",
        "source_version",
        name="ux_eos_position_assignment_history_version",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "position_assignment_id"),
        (
            "eos_position_assignment.tenant_id",
            "eos_position_assignment.position_assignment_id",
        ),
        name="fk_eos_position_assignment_history_assignment",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "position_id"),
        ("eos_position.tenant_id", "eos_position.position_id"),
        name="fk_eos_position_assignment_history_position",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "org_unit_id"),
        ("eos_org_unit.tenant_id", "eos_org_unit.org_unit_id"),
        name="fk_eos_position_assignment_history_unit",
    ),
    CheckConstraint(
        "event_kind IN ('BASELINE_ACTIVE', 'BASELINE_INACTIVE', 'ASSIGNED', "
        "'ENDED', 'REACTIVATED')",
        name="ck_eos_position_assignment_history_event",
    ),
    CheckConstraint(
        "assignment_status IN ('ACTIVE', 'INACTIVE')",
        name="ck_eos_position_assignment_history_status",
    ),
    CheckConstraint(
        "source_version > 0",
        name="ck_eos_position_assignment_history_source_version",
    ),
    CheckConstraint(
        "assignment_valid_to IS NULL OR assignment_valid_to >= assignment_valid_from",
        name="ck_eos_position_assignment_history_period",
    ),
    CheckConstraint(
        "history_origin IN ('LIVE', 'BACKFILL')",
        name="ck_eos_position_assignment_history_origin",
    ),
    CheckConstraint(
        "history_completeness IN ('COMPLETE', 'COMPLETE_FROM_FOUNDATION', "
        "'PARTIAL_PRE_FOUNDATION')",
        name="ck_eos_position_assignment_history_completeness",
    ),
)
Index(
    "ix_eos_position_assignment_history_principal",
    EOS_POSITION_ASSIGNMENT_HISTORY_TABLE.c.tenant_id,
    EOS_POSITION_ASSIGNMENT_HISTORY_TABLE.c.principal_ref_type,
    EOS_POSITION_ASSIGNMENT_HISTORY_TABLE.c.principal_id,
    EOS_POSITION_ASSIGNMENT_HISTORY_TABLE.c.effective_at,
    EOS_POSITION_ASSIGNMENT_HISTORY_TABLE.c.source_version,
)
Index(
    "ix_eos_position_assignment_history_unit",
    EOS_POSITION_ASSIGNMENT_HISTORY_TABLE.c.tenant_id,
    EOS_POSITION_ASSIGNMENT_HISTORY_TABLE.c.org_unit_id,
    EOS_POSITION_ASSIGNMENT_HISTORY_TABLE.c.position_type,
    EOS_POSITION_ASSIGNMENT_HISTORY_TABLE.c.effective_at,
)


def append_org_unit_history(
    session: Session,
    *,
    unit: Mapping[str, Any],
    event_kind: str,
    actor_subject_id: str,
    effective_at: datetime,
    correlation_id: str | None = None,
    causation_id: str | None = None,
    history_origin: str = "LIVE",
    history_completeness: str = "COMPLETE",
) -> dict[str, Any]:
    return _append_history(
        session,
        table=EOS_ORG_UNIT_HISTORY_TABLE,
        events=EOS_ORG_UNIT_HISTORY_EVENTS,
        namespace="eos.org-unit-history.v1",
        identity_column="org_unit_id",
        history_id_column="unit_history_id",
        snapshot=unit,
        event_kind=event_kind,
        actor_subject_id=actor_subject_id,
        effective_at=effective_at,
        correlation_id=correlation_id,
        causation_id=causation_id,
        history_origin=history_origin,
        history_completeness=history_completeness,
        typed_fields={
            "org_unit_code": unit["org_unit_code"],
            "name": unit["name"],
            "org_unit_type": unit["org_unit_type"],
            "parent_org_unit_id": unit.get("parent_org_unit_id"),
            "org_status": unit["status"],
            "unit_valid_from": unit["effective_from"],
            "unit_valid_to": unit.get("effective_until"),
        },
    )


def append_org_membership_history(
    session: Session,
    *,
    membership: Mapping[str, Any],
    event_kind: str,
    actor_subject_id: str,
    effective_at: datetime,
    correlation_id: str | None = None,
    causation_id: str | None = None,
    history_origin: str = "LIVE",
    history_completeness: str = "COMPLETE",
) -> dict[str, Any]:
    return _append_history(
        session,
        table=EOS_ORG_MEMBERSHIP_HISTORY_TABLE,
        events=EOS_ORG_MEMBERSHIP_HISTORY_EVENTS,
        namespace="eos.org-membership-history.v1",
        identity_column="org_membership_id",
        history_id_column="membership_history_id",
        snapshot=membership,
        event_kind=event_kind,
        actor_subject_id=actor_subject_id,
        effective_at=effective_at,
        correlation_id=correlation_id,
        causation_id=causation_id,
        history_origin=history_origin,
        history_completeness=history_completeness,
        typed_fields={
            "org_unit_id": membership["org_unit_id"],
            "principal_ref_type": membership["principal_ref_type"],
            "principal_id": membership["principal_id"],
            "membership_kind": membership["membership_kind"],
            "membership_status": membership["status"],
            "membership_valid_from": membership["effective_from"],
            "membership_valid_to": membership.get("effective_until"),
        },
    )


def append_position_assignment_history(
    session: Session,
    *,
    assignment: Mapping[str, Any],
    event_kind: str,
    actor_subject_id: str,
    effective_at: datetime,
    correlation_id: str | None = None,
    causation_id: str | None = None,
    history_origin: str = "LIVE",
    history_completeness: str = "COMPLETE",
) -> dict[str, Any]:
    return _append_history(
        session,
        table=EOS_POSITION_ASSIGNMENT_HISTORY_TABLE,
        events=EOS_POSITION_ASSIGNMENT_HISTORY_EVENTS,
        namespace="eos.position-assignment-history.v1",
        identity_column="position_assignment_id",
        history_id_column="assignment_history_id",
        snapshot=assignment,
        event_kind=event_kind,
        actor_subject_id=actor_subject_id,
        effective_at=effective_at,
        correlation_id=correlation_id,
        causation_id=causation_id,
        history_origin=history_origin,
        history_completeness=history_completeness,
        typed_fields={
            "position_id": assignment["position_id"],
            "position_type": assignment["position_type"],
            "org_unit_id": assignment["org_unit_id"],
            "principal_ref_type": assignment["principal_ref_type"],
            "principal_id": assignment["principal_id"],
            "assignment_status": assignment["status"],
            "assignment_valid_from": assignment["effective_from"],
            "assignment_valid_to": assignment.get("effective_until"),
        },
    )


class SqlAlchemyEosOrganizationHistoryRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def list_unit_history(
        self, *, tenant_id: str, org_unit_id: str | None = None
    ) -> list[dict[str, Any]]:
        return self._list(
            EOS_ORG_UNIT_HISTORY_TABLE,
            tenant_id=tenant_id,
            filter_column="org_unit_id",
            filter_value=org_unit_id,
        )

    def list_membership_history(
        self, *, tenant_id: str, principal_id: str | None = None
    ) -> list[dict[str, Any]]:
        return self._list(
            EOS_ORG_MEMBERSHIP_HISTORY_TABLE,
            tenant_id=tenant_id,
            filter_column="principal_id",
            filter_value=principal_id,
        )

    def list_assignment_history(
        self, *, tenant_id: str, principal_id: str | None = None
    ) -> list[dict[str, Any]]:
        return self._list(
            EOS_POSITION_ASSIGNMENT_HISTORY_TABLE,
            tenant_id=tenant_id,
            filter_column="principal_id",
            filter_value=principal_id,
        )

    def _list(
        self,
        table: Table,
        *,
        tenant_id: str,
        filter_column: str,
        filter_value: str | None,
    ) -> list[dict[str, Any]]:
        statement = select(table).where(table.c.tenant_id == str(tenant_id))
        if filter_value is not None:
            statement = statement.where(table.c[filter_column] == str(filter_value))
        statement = statement.order_by(table.c.effective_at, table.c.source_version)
        with self._session_factory() as session:
            return [dict(row) for row in session.execute(statement).mappings()]


def _append_history(
    session: Session,
    *,
    table: Table,
    events: frozenset[str],
    namespace: str,
    identity_column: str,
    history_id_column: str,
    snapshot: Mapping[str, Any],
    event_kind: str,
    actor_subject_id: str,
    effective_at: datetime,
    correlation_id: str | None,
    causation_id: str | None,
    history_origin: str,
    history_completeness: str,
    typed_fields: Mapping[str, Any],
) -> dict[str, Any]:
    normalized_event = str(event_kind).strip().upper()
    origin = str(history_origin).strip().upper()
    completeness = str(history_completeness).strip().upper()
    if normalized_event not in events:
        raise ValueError("event_kind is invalid")
    if origin not in EOS_ORGANIZATION_HISTORY_ORIGINS:
        raise ValueError("history_origin is invalid")
    if completeness not in EOS_ORGANIZATION_HISTORY_COMPLETENESS:
        raise ValueError("history_completeness is invalid")
    if effective_at.tzinfo is None:
        raise ValueError("effective_at must be timezone-aware")

    tenant_id = _required_text("tenant_id", snapshot.get("tenant_id"))
    source_identity = _required_text(identity_column, snapshot.get(identity_column))
    source_version = int(snapshot.get("version", 0))
    if source_version <= 0:
        raise ValueError("source_version must be positive")
    actor = _required_text("actor_subject_id", actor_subject_id)
    instant = effective_at.astimezone(UTC)
    source_event_id = "/".join(
        (
            namespace,
            tenant_id,
            source_identity,
            f"v{source_version}",
            normalized_event,
            instant.isoformat(timespec="microseconds"),
        )
    )
    event_payload = {
        "schema_version": namespace,
        "tenant_id": tenant_id,
        identity_column: source_identity,
        "event_kind": normalized_event,
        "source_version": source_version,
        "effective_at": instant.isoformat(timespec="microseconds"),
        "actor_subject_id": actor,
        "history_origin": origin,
        "history_completeness": completeness,
        "snapshot": {key: _semantic(value) for key, value in typed_fields.items()},
    }
    source_event_hash = semantic_sha256_hash_ref(event_payload)
    history_id = str(uuid.UUID(hex=source_event_hash.removeprefix("sha256:")[:32]))
    record = {
        "tenant_id": tenant_id,
        history_id_column: history_id,
        identity_column: source_identity,
        "event_kind": normalized_event,
        "source_version": source_version,
        "effective_at": instant,
        "actor_subject_id": actor,
        "source_event_id": source_event_id,
        "source_event_hash": source_event_hash,
        "correlation_id": str(correlation_id or source_event_id),
        "causation_id": str(causation_id or source_event_id),
        "history_origin": origin,
        "history_completeness": completeness,
        "recorded_at": datetime.now(UTC),
        **typed_fields,
    }
    existing = (
        session.execute(
            select(table).where(
                table.c.tenant_id == tenant_id,
                table.c[identity_column] == source_identity,
                table.c.source_version == source_version,
            )
        )
        .mappings()
        .one_or_none()
    )
    if existing is not None:
        if existing["source_event_hash"] != source_event_hash:
            raise ValueError("organization history replay semantics conflict")
        return dict(existing)
    session.execute(table.insert().values(**record))
    return record


def _required_text(field_name: str, value: object) -> str:
    normalized = str(value or "").strip()
    if not normalized:
        raise ValueError(f"{field_name} is required")
    return normalized


def _semantic(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError("history timestamps must be timezone-aware")
        return value.astimezone(UTC).isoformat(timespec="microseconds")
    if isinstance(value, uuid.UUID):
        return str(value)
    return value
