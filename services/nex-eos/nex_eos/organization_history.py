from __future__ import annotations

import base64
import binascii
import json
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
    and_,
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


class EosOrganizationHistoryError(RuntimeError):
    def __init__(self, error_code: str, detail: str, *, status_code: int) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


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

    def backfill_current_projection(
        self, *, tenant_id: str | None = None
    ) -> dict[str, Any]:
        from .organization import (
            EOS_ORG_MEMBERSHIP_TABLE,
            EOS_ORG_UNIT_TABLE,
            EOS_POSITION_ASSIGNMENT_TABLE,
            EOS_POSITION_TABLE,
        )

        tenant = str(tenant_id or "").strip() or None
        counts = {
            "org_units": {"scanned": 0, "inserted": 0, "replayed": 0},
            "memberships": {"scanned": 0, "inserted": 0, "replayed": 0},
            "position_assignments": {"scanned": 0, "inserted": 0, "replayed": 0},
        }
        earliest: datetime | None = None
        with self._session_factory.begin() as session:
            units = select(EOS_ORG_UNIT_TABLE).order_by(
                EOS_ORG_UNIT_TABLE.c.tenant_id,
                EOS_ORG_UNIT_TABLE.c.org_unit_id,
            )
            memberships = select(EOS_ORG_MEMBERSHIP_TABLE).order_by(
                EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id,
                EOS_ORG_MEMBERSHIP_TABLE.c.org_membership_id,
            )
            assignments = (
                select(
                    EOS_POSITION_ASSIGNMENT_TABLE,
                    EOS_POSITION_TABLE.c.position_type,
                    EOS_POSITION_TABLE.c.org_unit_id,
                )
                .select_from(
                    EOS_POSITION_ASSIGNMENT_TABLE.join(
                        EOS_POSITION_TABLE,
                        and_(
                            EOS_POSITION_TABLE.c.tenant_id
                            == EOS_POSITION_ASSIGNMENT_TABLE.c.tenant_id,
                            EOS_POSITION_TABLE.c.position_id
                            == EOS_POSITION_ASSIGNMENT_TABLE.c.position_id,
                        ),
                    )
                )
                .order_by(
                    EOS_POSITION_ASSIGNMENT_TABLE.c.tenant_id,
                    EOS_POSITION_ASSIGNMENT_TABLE.c.position_assignment_id,
                )
            )
            if tenant is not None:
                units = units.where(EOS_ORG_UNIT_TABLE.c.tenant_id == tenant)
                memberships = memberships.where(
                    EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id == tenant
                )
                assignments = assignments.where(
                    EOS_POSITION_ASSIGNMENT_TABLE.c.tenant_id == tenant
                )

            for unit in session.execute(units).mappings():
                counts["org_units"]["scanned"] += 1
                effective_at = _ensure_aware(unit["updated_at"])
                earliest = _earliest(earliest, effective_at)
                inserted = self._needs_backfill(
                    session,
                    table=EOS_ORG_UNIT_HISTORY_TABLE,
                    identity_column="org_unit_id",
                    snapshot=unit,
                )
                if inserted:
                    append_org_unit_history(
                        session,
                        unit=unit,
                        event_kind=f"BASELINE_{unit['status']}",
                        actor_subject_id="system:organization-history-backfill",
                        effective_at=effective_at,
                        history_origin="BACKFILL",
                        history_completeness="PARTIAL_PRE_FOUNDATION",
                    )
                counts["org_units"]["inserted" if inserted else "replayed"] += 1

            for membership in session.execute(memberships).mappings():
                counts["memberships"]["scanned"] += 1
                effective_at = _ensure_aware(membership["updated_at"])
                earliest = _earliest(earliest, effective_at)
                inserted = self._needs_backfill(
                    session,
                    table=EOS_ORG_MEMBERSHIP_HISTORY_TABLE,
                    identity_column="org_membership_id",
                    snapshot=membership,
                )
                if inserted:
                    append_org_membership_history(
                        session,
                        membership=membership,
                        event_kind=f"BASELINE_{membership['status']}",
                        actor_subject_id="system:organization-history-backfill",
                        effective_at=effective_at,
                        history_origin="BACKFILL",
                        history_completeness="PARTIAL_PRE_FOUNDATION",
                    )
                counts["memberships"]["inserted" if inserted else "replayed"] += 1

            for assignment in session.execute(assignments).mappings():
                counts["position_assignments"]["scanned"] += 1
                effective_at = _ensure_aware(assignment["updated_at"])
                earliest = _earliest(earliest, effective_at)
                inserted = self._needs_backfill(
                    session,
                    table=EOS_POSITION_ASSIGNMENT_HISTORY_TABLE,
                    identity_column="position_assignment_id",
                    snapshot=assignment,
                )
                if inserted:
                    append_position_assignment_history(
                        session,
                        assignment=assignment,
                        event_kind=f"BASELINE_{assignment['status']}",
                        actor_subject_id="system:organization-history-backfill",
                        effective_at=effective_at,
                        history_origin="BACKFILL",
                        history_completeness="PARTIAL_PRE_FOUNDATION",
                    )
                counts["position_assignments"][
                    "inserted" if inserted else "replayed"
                ] += 1

        report_body = {
            "schema_version": "eos.organization-history-backfill-report.v1",
            "tenant_id": tenant,
            "counts": counts,
            "earliest_proven_at": (
                earliest.isoformat(timespec="microseconds") if earliest else None
            ),
            "history_origin": "BACKFILL",
            "history_completeness": "PARTIAL_PRE_FOUNDATION",
        }
        return {
            **report_body,
            "report_hash": semantic_sha256_hash_ref(report_body),
        }

    def resolve_observation(
        self,
        *,
        tenant_id: str,
        root_org_unit_id: str,
        observation_time: datetime,
        include_descendants: bool = True,
        membership_kinds: tuple[str, ...] = ("PRIMARY", "SECONDARY"),
        roster_limit: int = 100,
        roster_cursor: str | None = None,
    ) -> dict[str, Any]:
        tenant = _required_text("tenant_id", tenant_id)
        root_id = _required_text("root_org_unit_id", root_org_unit_id)
        at = _ensure_aware(observation_time)
        if at > datetime.now(UTC):
            raise EosOrganizationHistoryError(
                "HISTORICAL_ORGANIZATION_FUTURE_TIME",
                "Organization history cannot be observed in the future",
                status_code=422,
            )
        kinds = tuple(dict.fromkeys(str(item).strip().upper() for item in membership_kinds))
        if not kinds or any(item not in {"PRIMARY", "SECONDARY"} for item in kinds):
            raise EosOrganizationHistoryError(
                "HISTORICAL_ORGANIZATION_SELECTOR_INVALID",
                "membership_kinds must contain PRIMARY or SECONDARY",
                status_code=422,
            )
        if (
            isinstance(roster_limit, bool)
            or not isinstance(roster_limit, int)
            or not 1 <= roster_limit <= 100
        ):
            raise EosOrganizationHistoryError(
                "HISTORICAL_ORGANIZATION_SELECTOR_INVALID",
                "roster_limit must be between 1 and 100",
                status_code=422,
            )
        cursor_key = _decode_roster_cursor(roster_cursor)

        with self._session_factory() as session:
            self._require_no_partial_gap(session, tenant_id=tenant, observed_at=at)
            unit_rows = self._latest_at(
                session,
                EOS_ORG_UNIT_HISTORY_TABLE,
                tenant_id=tenant,
                identity_column="org_unit_id",
                observed_at=at,
            )
            membership_rows = self._latest_at(
                session,
                EOS_ORG_MEMBERSHIP_HISTORY_TABLE,
                tenant_id=tenant,
                identity_column="org_membership_id",
                observed_at=at,
            )
            assignment_rows = self._latest_at(
                session,
                EOS_POSITION_ASSIGNMENT_HISTORY_TABLE,
                tenant_id=tenant,
                identity_column="position_assignment_id",
                observed_at=at,
            )

        active_units = {
            str(row["org_unit_id"]): row
            for row in unit_rows.values()
            if _effective_at(
                row,
                status_field="org_status",
                from_field="unit_valid_from",
                to_field="unit_valid_to",
                observed_at=at,
            )
        }
        root = active_units.get(root_id)
        if root is None:
            if any(str(row["org_unit_id"]) == root_id for row in unit_rows.values()):
                raise EosOrganizationHistoryError(
                    "HISTORICAL_ORGANIZATION_NOT_EFFECTIVE",
                    "Organization unit is not effective at the observation time",
                    status_code=404,
                )
            raise EosOrganizationHistoryError(
                "HISTORICAL_ORGANIZATION_NOT_FOUND",
                "Organization unit has no admitted history at the observation time",
                status_code=404,
            )

        ancestors: list[Mapping[str, Any]] = []
        current = root
        visited = {root_id}
        while current["parent_org_unit_id"] is not None:
            parent_id = str(current["parent_org_unit_id"])
            if parent_id in visited or len(visited) > 32:
                raise EosOrganizationHistoryError(
                    "HISTORICAL_ORG_LINEAGE_UNPROVEN",
                    "Organization ancestry is cyclic or exceeds the supported depth",
                    status_code=409,
                )
            parent = active_units.get(parent_id)
            if parent is None:
                raise EosOrganizationHistoryError(
                    "HISTORICAL_ORG_LINEAGE_UNPROVEN",
                    "Organization parent identity is not proven at the observation time",
                    status_code=409,
                )
            ancestors.append(parent)
            visited.add(parent_id)
            current = parent

        scope_ids = {root_id}
        if include_descendants:
            frontier = [root_id]
            while frontier:
                parent_id = frontier.pop(0)
                children = sorted(
                    str(row["org_unit_id"])
                    for row in active_units.values()
                    if row["parent_org_unit_id"] is not None
                    and str(row["parent_org_unit_id"]) == parent_id
                    and str(row["org_unit_id"]) not in scope_ids
                )
                scope_ids.update(children)
                frontier.extend(children)

        scoped_units = sorted(
            (active_units[item] for item in scope_ids),
            key=lambda row: (str(row["org_unit_code"]), str(row["org_unit_id"])),
        )
        full_roster = sorted(
            (
                row
                for row in membership_rows.values()
                if str(row["org_unit_id"]) in scope_ids
                and row["membership_kind"] in kinds
                and _effective_at(
                    row,
                    status_field="membership_status",
                    from_field="membership_valid_from",
                    to_field="membership_valid_to",
                    observed_at=at,
                )
            ),
            key=lambda row: (
                str(row["org_unit_id"]),
                str(row["principal_id"]),
                str(row["membership_kind"]),
                str(row["org_membership_id"]),
            ),
        )
        if cursor_key is not None:
            full_roster = [
                row for row in full_roster if _roster_key(row) > cursor_key
            ]
        roster = full_roster[:roster_limit]
        next_roster_cursor = (
            _encode_roster_cursor(_roster_key(roster[-1]))
            if len(full_roster) > roster_limit and roster
            else None
        )
        leadership = sorted(
            (
                row
                for row in assignment_rows.values()
                if str(row["org_unit_id"]) in scope_ids
                and _effective_at(
                    row,
                    status_field="assignment_status",
                    from_field="assignment_valid_from",
                    to_field="assignment_valid_to",
                    observed_at=at,
                )
            ),
            key=lambda row: (
                str(row["org_unit_id"]),
                str(row["position_type"]),
                str(row["principal_id"]),
            ),
        )
        evidence_rows = [*scoped_units, *ancestors, *roster, *leadership]
        completeness = sorted(
            {str(row["history_completeness"]) for row in evidence_rows}
        )
        evidence_body = {
            "schema_version": "eos.organization-history-observation.v1",
            "tenant_id": tenant,
            "root_org_unit_id": root_id,
            "observation_time": at.isoformat(timespec="microseconds"),
            "include_descendants": include_descendants,
            "membership_kinds": list(kinds),
            "roster_limit": roster_limit,
            "roster_cursor": roster_cursor,
            "next_roster_cursor": next_roster_cursor,
            "root": _wire_history(root),
            "ancestors": [_wire_history(row) for row in ancestors],
            "subtree_units": [_wire_history(row) for row in scoped_units],
            "roster": [_wire_history(row) for row in roster],
            "leadership": [_wire_history(row) for row in leadership],
            "history_completeness": completeness,
        }
        return {
            **evidence_body,
            "evidence_hash": semantic_sha256_hash_ref(evidence_body),
        }

    @staticmethod
    def _latest_at(
        session: Session,
        table: Table,
        *,
        tenant_id: str,
        identity_column: str,
        observed_at: datetime,
    ) -> dict[str, Mapping[str, Any]]:
        rows = session.execute(
            select(table)
            .where(
                table.c.tenant_id == tenant_id,
                table.c.effective_at <= observed_at,
            )
            .order_by(
                table.c[identity_column],
                table.c.effective_at,
                table.c.source_version,
            )
        ).mappings()
        return {str(row[identity_column]): row for row in rows}

    @staticmethod
    def _require_no_partial_gap(
        session: Session, *, tenant_id: str, observed_at: datetime
    ) -> None:
        boundaries = (
            (
                EOS_ORG_UNIT_HISTORY_TABLE,
                "unit_valid_from",
                "unit_valid_to",
            ),
            (
                EOS_ORG_MEMBERSHIP_HISTORY_TABLE,
                "membership_valid_from",
                "membership_valid_to",
            ),
            (
                EOS_POSITION_ASSIGNMENT_HISTORY_TABLE,
                "assignment_valid_from",
                "assignment_valid_to",
            ),
        )
        for table, from_field, to_field in boundaries:
            rows = session.execute(
                select(table).where(
                    table.c.tenant_id == tenant_id,
                    table.c.history_completeness == "PARTIAL_PRE_FOUNDATION",
                    table.c.effective_at > observed_at,
                )
            ).mappings()
            for row in rows:
                valid_from = _ensure_aware(row[from_field])
                valid_to = row[to_field]
                if valid_from <= observed_at and (
                    valid_to is None or _ensure_aware(valid_to) > observed_at
                ):
                    raise EosOrganizationHistoryError(
                        "HISTORICAL_ORGANIZATION_EVIDENCE_INCOMPLETE",
                        "Organization evidence is incomplete before the admitted baseline",
                        status_code=409,
                    )

    @staticmethod
    def _needs_backfill(
        session: Session,
        *,
        table: Table,
        identity_column: str,
        snapshot: Mapping[str, Any],
    ) -> bool:
        existing = session.execute(
            select(table.c[identity_column]).where(
                table.c.tenant_id == snapshot["tenant_id"],
                table.c[identity_column] == snapshot[identity_column],
                table.c.source_version == snapshot["version"],
            )
        ).first()
        return existing is None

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


def _ensure_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _earliest(current: datetime | None, candidate: datetime) -> datetime:
    return candidate if current is None or candidate < current else current


def _effective_at(
    row: Mapping[str, Any],
    *,
    status_field: str,
    from_field: str,
    to_field: str,
    observed_at: datetime,
) -> bool:
    if row[status_field] != "ACTIVE":
        return False
    valid_from = _ensure_aware(row[from_field])
    valid_to = row[to_field]
    return valid_from <= observed_at and (
        valid_to is None or _ensure_aware(valid_to) > observed_at
    )


def _wire_history(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: (
            _ensure_aware(value).isoformat(timespec="microseconds")
            if isinstance(value, datetime)
            else str(value)
            if isinstance(value, uuid.UUID)
            else value
        )
        for key, value in row.items()
    }


def _semantic(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC).isoformat(timespec="microseconds")
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


def _roster_key(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row["org_unit_id"]),
        str(row["principal_id"]),
        str(row["membership_kind"]),
        str(row["org_membership_id"]),
    )


def _encode_roster_cursor(key: tuple[str, str, str, str]) -> str:
    payload = json.dumps(key, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def _decode_roster_cursor(value: str | None) -> tuple[str, str, str, str] | None:
    if value is None:
        return None
    try:
        normalized = str(value).strip()
        if not normalized or len(normalized) > 2048:
            raise ValueError
        padded = normalized + "=" * (-len(normalized) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if (
            not isinstance(decoded, list)
            or len(decoded) != 4
            or any(not isinstance(item, str) or not item for item in decoded)
        ):
            raise ValueError
        return tuple(decoded)  # type: ignore[return-value]
    except (
        ValueError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        binascii.Error,
    ) as exc:
        raise EosOrganizationHistoryError(
            "HISTORICAL_ORGANIZATION_SELECTOR_INVALID",
            "roster_cursor is invalid",
            status_code=422,
        ) from exc
