from __future__ import annotations

import hashlib
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from nex_runtime.semantic_hashes import (
    hash_ref_from_sha256,
    semantic_sha256_hash_ref,
)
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

    def resolve_point_evidence(
        self,
        *,
        tenant_id: str,
        project_id: str,
        subject_id: str,
        as_of: datetime,
    ) -> dict[str, Any]:
        as_of = _ensure_aware(as_of)
        evidence = self.resolve_range_evidence(
            tenant_id=tenant_id,
            project_id=project_id,
            subject_id=subject_id,
            range_start=as_of,
            range_end=as_of,
            point_query=True,
        )
        return {
            **evidence,
            "schema_version": "eos.project_membership_point_evidence.v1",
            "as_of": _iso(as_of),
        }

    def resolve_range_evidence(
        self,
        *,
        tenant_id: str,
        project_id: str,
        subject_id: str,
        range_start: datetime,
        range_end: datetime,
        point_query: bool = False,
    ) -> dict[str, Any]:
        range_start = _ensure_aware(range_start)
        range_end = _ensure_aware(range_end)
        if range_end < range_start or (range_end == range_start and not point_query):
            raise ValueError("range_end must be later than range_start")
        rows = self.list_history(
            tenant_id=tenant_id,
            project_id=project_id,
            subject_id=subject_id,
        )
        return _range_evidence_from_rows(
            tenant_id=tenant_id,
            project_id=project_id,
            subject_id=subject_id,
            rows=rows,
            range_start=range_start,
            range_end=range_end,
            point_query=point_query,
        )

    def resolve_candidate_evidence(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        project_ids: Sequence[str],
        range_start: datetime,
        range_end: datetime,
        point_query: bool = False,
    ) -> dict[str, dict[str, Any]]:
        """Resolve one bounded subject/project set without an N+1 history scan."""

        range_start = _ensure_aware(range_start)
        range_end = _ensure_aware(range_end)
        if range_end < range_start or (range_end == range_start and not point_query):
            raise ValueError("range_end must be later than range_start")
        normalized_ids = tuple(dict.fromkeys(str(value) for value in project_ids))
        if not normalized_ids or len(normalized_ids) > 500:
            raise ValueError("project_ids must contain 1..500 unique values")
        statement = (
            select(EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE)
            .where(
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.tenant_id == tenant_id,
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.subject_id == subject_id,
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.project_id.in_(normalized_ids),
            )
            .order_by(
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.project_id,
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.effective_at,
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.source_version,
            )
        )
        with self._session_factory() as session:
            rows = [dict(row) for row in session.execute(statement).mappings()]
        grouped: dict[str, list[dict[str, Any]]] = {
            project_id: [] for project_id in normalized_ids
        }
        for row in rows:
            grouped[str(row["project_id"])].append(row)
        return {
            project_id: _range_evidence_from_rows(
                tenant_id=tenant_id,
                project_id=project_id,
                subject_id=subject_id,
                rows=grouped[project_id],
                range_start=range_start,
                range_end=range_end,
                point_query=point_query,
            )
            for project_id in normalized_ids
        }

    def resolve_candidate_point_evidence(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        project_ids: Sequence[str],
        as_of: datetime,
    ) -> dict[str, dict[str, Any]]:
        as_of = _ensure_aware(as_of)
        evidence = self.resolve_candidate_evidence(
            tenant_id=tenant_id,
            subject_id=subject_id,
            project_ids=project_ids,
            range_start=as_of,
            range_end=as_of,
            point_query=True,
        )
        return {
            project_id: {
                **item,
                "schema_version": "eos.project_membership_point_evidence.v1",
                "as_of": _iso(as_of),
            }
            for project_id, item in evidence.items()
        }

    def resolve_subject_project_evidence(
        self,
        *,
        tenant_id: str,
        subject_ids: Sequence[str],
        project_ids: Sequence[str],
        range_start: datetime,
        range_end: datetime,
        point_query: bool = False,
    ) -> dict[tuple[str, str], dict[str, Any]]:
        """Resolve a bounded subject/Project set in one history query."""

        range_start = _ensure_aware(range_start)
        range_end = _ensure_aware(range_end)
        if range_end < range_start or (range_end == range_start and not point_query):
            raise ValueError("range_end must be later than range_start")
        subjects = tuple(dict.fromkeys(str(value) for value in subject_ids))
        projects = tuple(dict.fromkeys(str(value) for value in project_ids))
        if not subjects or len(subjects) > 500:
            raise ValueError("subject_ids must contain 1..500 unique values")
        if not projects or len(projects) > 500:
            raise ValueError("project_ids must contain 1..500 unique values")
        statement = (
            select(EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE)
            .where(
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.tenant_id == tenant_id,
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.subject_id.in_(subjects),
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.project_id.in_(projects),
            )
            .order_by(
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.subject_id,
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.project_id,
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.effective_at,
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.source_version,
            )
        )
        with self._session_factory() as session:
            rows = [dict(row) for row in session.execute(statement).mappings()]
        grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for row in rows:
            key = (str(row["subject_id"]), str(row["project_id"]))
            grouped.setdefault(key, []).append(row)
        return {
            key: _range_evidence_from_rows(
                tenant_id=tenant_id,
                project_id=key[1],
                subject_id=key[0],
                rows=group_rows,
                range_start=range_start,
                range_end=range_end,
                point_query=point_query,
            )
            for key, group_rows in grouped.items()
        }


def _range_evidence_from_rows(
    *,
    tenant_id: str,
    project_id: str,
    subject_id: str,
    rows: list[dict[str, Any]],
    range_start: datetime,
    range_end: datetime,
    point_query: bool,
) -> dict[str, Any]:
    intervals = _reconstruct_intervals(rows)
    matched = [
        interval
        for interval in intervals
        if (
            _contains(interval, range_start)
            if point_query
            else _overlaps(interval, range_start=range_start, range_end=range_end)
        )
    ]
    if not rows:
        outcome = "MISSING_EVIDENCE"
    elif matched:
        outcome = "FOUND"
    else:
        outcome = "OUTSIDE_MEMBERSHIP"
    semantics = {
        "tenant_id": tenant_id,
        "project_id": project_id,
        "subject_id": subject_id,
        "range_start": _iso(range_start),
        "range_end": _iso(range_end),
        "point_query": point_query,
        "outcome": outcome,
        "intervals": matched,
        "maximum_source_version": max(
            (int(row["source_version"]) for row in rows), default=0
        ),
    }
    evidence_hash = semantic_sha256_hash_ref(semantics)
    return {
        "schema_version": "eos.project_membership_range_evidence.v1",
        **semantics,
        "evidence_ref": (
            "eos.project-membership-history:"
            f"{tenant_id}:{project_id}:{subject_id}:"
            f"v{semantics['maximum_source_version']}"
        ),
        "evidence_hash": evidence_hash,
    }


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


def _reconstruct_intervals(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    intervals: list[dict[str, Any]] = []
    active: dict[str, Any] | None = None
    for row in rows:
        event_kind = str(row["event_kind"])
        effective_at = _ensure_aware(row["effective_at"])
        if event_kind == "BASELINE_REMOVED":
            intervals.append(
                _interval(
                    row,
                    start=_ensure_aware(row["membership_valid_from"]),
                    end=_ensure_aware(row["membership_valid_to"]),
                )
            )
            active = None
            continue
        if event_kind in {"BASELINE_ACTIVE", "ADDED", "REACTIVATED"}:
            active = {
                "row": row,
                "start": _ensure_aware(row["membership_valid_from"]),
            }
            continue
        if event_kind == "ROLE_CHANGED":
            if active is None:
                raise ValueError("role change history lacks an active interval")
            intervals.append(
                _interval(active["row"], start=active["start"], end=effective_at)
            )
            active = {"row": row, "start": effective_at}
            continue
        if event_kind == "REMOVED":
            if active is None:
                raise ValueError("removal history lacks an active interval")
            intervals.append(
                _interval(active["row"], start=active["start"], end=effective_at)
            )
            active = None
            continue
        raise ValueError("membership history contains an unsupported event")
    if active is not None:
        intervals.append(_interval(active["row"], start=active["start"], end=None))
    return intervals


def _interval(
    row: Mapping[str, Any], *, start: datetime, end: datetime | None
) -> dict[str, Any]:
    return {
        "valid_from": _iso(start),
        "valid_to": _iso(end) if end is not None else None,
        "project_role": str(row["member_role"]),
        "source_version": int(row["source_version"]),
        "history_completeness": str(row["history_completeness"]),
        "source_event_id": str(row["source_event_id"]),
        "source_event_hash": str(row["source_event_hash"]),
    }


def _contains(interval: Mapping[str, Any], point: datetime) -> bool:
    start = datetime.fromisoformat(str(interval["valid_from"]))
    end_value = interval["valid_to"]
    end = datetime.fromisoformat(str(end_value)) if end_value is not None else None
    return start <= point and (end is None or point < end)


def _overlaps(
    interval: Mapping[str, Any], *, range_start: datetime, range_end: datetime
) -> bool:
    start = datetime.fromisoformat(str(interval["valid_from"]))
    end_value = interval["valid_to"]
    end = datetime.fromisoformat(str(end_value)) if end_value is not None else None
    return start < range_end and (end is None or range_start < end)


def _iso(value: datetime) -> str:
    return _ensure_aware(value).astimezone(UTC).isoformat(timespec="microseconds")
