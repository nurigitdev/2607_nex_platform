from __future__ import annotations

import hashlib
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from nex_runtime.semantic_hashes import hash_ref_from_sha256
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

EOS_PROJECT_MEMBERSHIP_HISTORY_EVENTS = frozenset(
    {
        "BASELINE_ACTIVE",
        "BASELINE_REMOVED",
        "ADDED",
        "ROLE_CHANGED",
        "REMOVED",
        "REACTIVATED",
    }
)
EOS_PROJECT_MEMBERSHIP_HISTORY_ORIGINS = frozenset({"LIVE", "BACKFILL"})
EOS_PROJECT_MEMBERSHIP_HISTORY_COMPLETENESS = frozenset(
    {"COMPLETE", "COMPLETE_FROM_FOUNDATION", "PARTIAL_PRE_FOUNDATION"}
)

EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE = Table(
    "eos_project_membership_history",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("membership_history_id", Uuid(as_uuid=False), primary_key=True),
    Column("project_membership_id", Uuid(as_uuid=False), nullable=False),
    Column("project_id", Uuid(as_uuid=False), nullable=False),
    Column("subject_id", String(128), nullable=False),
    Column("event_kind", String(32), nullable=False),
    Column("member_role", String(32), nullable=False),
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
        "project_membership_id",
        "source_version",
        name="ux_eos_project_membership_history_version",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "project_membership_id"),
        ("eos_project_member.tenant_id", "eos_project_member.project_membership_id"),
        name="fk_eos_project_membership_history_membership",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "project_id"),
        ("eos_project.tenant_id", "eos_project.project_id"),
        name="fk_eos_project_membership_history_project",
    ),
    CheckConstraint(
        "event_kind IN ('BASELINE_ACTIVE', 'BASELINE_REMOVED', 'ADDED', "
        "'ROLE_CHANGED', 'REMOVED', 'REACTIVATED')",
        name="ck_eos_project_membership_history_event",
    ),
    CheckConstraint(
        "member_role IN ('OWNER', 'MANAGER', 'MEMBER', 'VIEWER')",
        name="ck_eos_project_membership_history_role",
    ),
    CheckConstraint(
        "membership_status IN ('ACTIVE', 'REMOVED')",
        name="ck_eos_project_membership_history_status",
    ),
    CheckConstraint(
        "source_version > 0",
        name="ck_eos_project_membership_history_source_version",
    ),
    CheckConstraint(
        "membership_valid_to IS NULL OR membership_valid_to >= membership_valid_from",
        name="ck_eos_project_membership_history_period",
    ),
    CheckConstraint(
        "history_origin IN ('LIVE', 'BACKFILL')",
        name="ck_eos_project_membership_history_origin",
    ),
    CheckConstraint(
        "history_completeness IN ('COMPLETE', 'COMPLETE_FROM_FOUNDATION', "
        "'PARTIAL_PRE_FOUNDATION')",
        name="ck_eos_project_membership_history_completeness",
    ),
)
Index(
    "ix_eos_project_membership_history_subject",
    EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.tenant_id,
    EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.subject_id,
    EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.effective_at,
    EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.source_version,
)
Index(
    "ix_eos_project_membership_history_project",
    EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.tenant_id,
    EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.project_id,
    EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.effective_at,
    EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.source_version,
)


def append_project_membership_history(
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
    event_kind = str(event_kind).strip().upper()
    history_origin = str(history_origin).strip().upper()
    history_completeness = str(history_completeness).strip().upper()
    if event_kind not in EOS_PROJECT_MEMBERSHIP_HISTORY_EVENTS:
        raise ValueError("event_kind is invalid")
    if history_origin not in EOS_PROJECT_MEMBERSHIP_HISTORY_ORIGINS:
        raise ValueError("history_origin is invalid")
    if history_completeness not in EOS_PROJECT_MEMBERSHIP_HISTORY_COMPLETENESS:
        raise ValueError("history_completeness is invalid")
    if effective_at.tzinfo is None:
        raise ValueError("effective_at must be timezone-aware")

    tenant_id = str(membership["tenant_id"])
    project_membership_id = str(membership["project_membership_id"])
    source_version = int(membership["version"])
    source_event_id = _source_event_id(
        membership=membership,
        event_kind=event_kind,
        effective_at=effective_at,
    )
    source_event_hash = hash_ref_from_sha256(
        hashlib.sha256(source_event_id.encode("utf-8")).hexdigest()
    )
    digest = source_event_hash.removeprefix("sha256:")
    membership_history_id = str(uuid.UUID(hex=digest[:32]))
    record = {
        "tenant_id": tenant_id,
        "membership_history_id": membership_history_id,
        "project_membership_id": project_membership_id,
        "project_id": str(membership["project_id"]),
        "subject_id": str(membership["subject_id"]),
        "event_kind": event_kind,
        "member_role": str(membership["member_role"]),
        "membership_status": str(membership["status"]),
        "source_version": source_version,
        "membership_valid_from": membership["valid_from"],
        "membership_valid_to": membership.get("valid_to"),
        "effective_at": effective_at,
        "actor_subject_id": str(actor_subject_id),
        "source_event_id": source_event_id,
        "source_event_hash": source_event_hash,
        "correlation_id": str(correlation_id or source_event_id),
        "causation_id": str(causation_id or source_event_id),
        "history_origin": history_origin,
        "history_completeness": history_completeness,
        "recorded_at": datetime.now(UTC),
    }
    existing = (
        session.execute(
            select(EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE).where(
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.tenant_id == tenant_id,
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.project_membership_id
                == project_membership_id,
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.source_version == source_version,
            )
        )
        .mappings()
        .one_or_none()
    )
    if existing is not None:
        if existing["source_event_hash"] != source_event_hash:
            raise ValueError("membership history replay semantics conflict")
        return dict(existing)
    session.execute(EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.insert().values(**record))
    return record


class SqlAlchemyEosProjectMembershipHistoryRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def list_history(
        self,
        *,
        tenant_id: str,
        project_id: str | None = None,
        subject_id: str | None = None,
    ) -> list[dict[str, Any]]:
        statement = select(EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE).where(
            EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.tenant_id == tenant_id
        )
        if project_id is not None:
            statement = statement.where(
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.project_id == project_id
            )
        if subject_id is not None:
            statement = statement.where(
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.subject_id == subject_id
            )
        statement = statement.order_by(
            EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.effective_at,
            EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.source_version,
        )
        with self._session_factory() as session:
            return [dict(row) for row in session.execute(statement).mappings()]

    def backfill_current_projection(self) -> int:
        from .project_memberships import EOS_PROJECT_MEMBER_TABLE

        inserted = 0
        with self._session_factory.begin() as session:
            memberships = session.execute(
                select(EOS_PROJECT_MEMBER_TABLE).order_by(
                    EOS_PROJECT_MEMBER_TABLE.c.tenant_id,
                    EOS_PROJECT_MEMBER_TABLE.c.project_membership_id,
                )
            ).mappings()
            for membership in memberships:
                existing = session.execute(
                    select(
                        EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.membership_history_id
                    ).where(
                        EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.tenant_id
                        == membership["tenant_id"],
                        EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.project_membership_id
                        == membership["project_membership_id"],
                    )
                ).first()
                if existing is not None:
                    continue
                removed = membership["status"] == "REMOVED"
                completeness = (
                    "COMPLETE_FROM_FOUNDATION"
                    if int(membership["version"]) == 1
                    or (removed and int(membership["version"]) == 2)
                    else "PARTIAL_PRE_FOUNDATION"
                )
                append_project_membership_history(
                    session,
                    membership=membership,
                    event_kind="BASELINE_REMOVED" if removed else "BASELINE_ACTIVE",
                    actor_subject_id=(
                        membership["removed_by_subject_id"]
                        if removed
                        else membership["created_by_subject_id"]
                    ),
                    effective_at=_ensure_aware(
                        membership["valid_to"] if removed else membership["valid_from"]
                    ),
                    history_origin="BACKFILL",
                    history_completeness=completeness,
                )
                inserted += 1
        return inserted


def _source_event_id(
    *,
    membership: Mapping[str, Any],
    event_kind: str,
    effective_at: datetime,
) -> str:
    timestamp = effective_at.astimezone(UTC).isoformat(timespec="microseconds")
    return "/".join(
        (
            "eos.project-membership-history.v1",
            str(membership["tenant_id"]),
            str(membership["project_membership_id"]),
            f"v{int(membership['version'])}",
            event_kind,
            str(membership["member_role"]),
            str(membership["status"]),
            timestamp,
        )
    )


def _ensure_aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
