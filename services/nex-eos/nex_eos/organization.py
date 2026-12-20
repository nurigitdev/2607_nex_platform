from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from nex_runtime import build_unit_of_work
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import (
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
    or_,
    select,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .business_transactions import EOS_METADATA
from .legal_entities import EOS_LEGAL_ENTITY_TABLE
from .organization_history import (
    append_org_membership_history,
    append_org_unit_history,
    append_position_assignment_history,
)

EOS_ORG_UNIT_TYPES = frozenset({"PART", "TEAM", "GROUP", "COMPANY"})
EOS_POSITION_TYPES = frozenset(
    {"PART_LEAD", "TEAM_LEAD", "GROUP_LEAD", "CEO", "CHAIRMAN"}
)
EOS_ORGANIZATION_STATUSES = frozenset({"ACTIVE", "INACTIVE"})
EOS_ORG_MEMBERSHIP_KINDS = frozenset({"PRIMARY", "SECONDARY"})

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

EOS_ORG_UNIT_TABLE = Table(
    "eos_org_unit",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("org_unit_id", Uuid(as_uuid=False), primary_key=True),
    Column("org_unit_code", String(64), nullable=False),
    Column("name", String(256), nullable=False),
    Column("org_unit_type", String(16), nullable=False),
    Column("parent_org_unit_id", Uuid(as_uuid=False), nullable=True),
    Column("status", String(16), nullable=False),
    Column("effective_from", DateTime(timezone=True), nullable=False),
    Column("effective_until", DateTime(timezone=True), nullable=True),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("tenant_id", "org_unit_code", name="ux_eos_org_unit_code"),
    ForeignKeyConstraint(
        ("tenant_id", "parent_org_unit_id"),
        ("eos_org_unit.tenant_id", "eos_org_unit.org_unit_id"),
        name="fk_eos_org_unit_parent",
    ),
)
EOS_POSITION_TABLE = Table(
    "eos_position",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("position_id", Uuid(as_uuid=False), primary_key=True),
    Column("position_type", String(32), nullable=False),
    Column("org_unit_id", Uuid(as_uuid=False), nullable=False),
    Column("status", String(16), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "org_unit_id",
        "position_type",
        name="ux_eos_position_type",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "org_unit_id"),
        ("eos_org_unit.tenant_id", "eos_org_unit.org_unit_id"),
        name="fk_eos_position_org_unit",
    ),
)
EOS_POSITION_ASSIGNMENT_TABLE = Table(
    "eos_position_assignment",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("position_assignment_id", Uuid(as_uuid=False), primary_key=True),
    Column("position_id", Uuid(as_uuid=False), nullable=False),
    Column("principal_ref_type", String(32), nullable=False),
    Column("principal_id", String(128), nullable=False),
    Column("effective_from", DateTime(timezone=True), nullable=False),
    Column("effective_until", DateTime(timezone=True), nullable=True),
    Column("status", String(16), nullable=False),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ("tenant_id", "position_id"),
        ("eos_position.tenant_id", "eos_position.position_id"),
        name="fk_eos_pos_assignment_position",
    ),
)
EOS_ORG_MEMBERSHIP_TABLE = Table(
    "eos_org_membership",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("org_membership_id", Uuid(as_uuid=False), primary_key=True),
    Column("org_unit_id", Uuid(as_uuid=False), nullable=False),
    Column("principal_ref_type", String(32), nullable=False),
    Column("principal_id", String(128), nullable=False),
    Column("membership_kind", String(16), nullable=False),
    Column("status", String(16), nullable=False),
    Column("effective_from", DateTime(timezone=True), nullable=False),
    Column("effective_until", DateTime(timezone=True), nullable=True),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ("tenant_id", "org_unit_id"),
        ("eos_org_unit.tenant_id", "eos_org_unit.org_unit_id"),
        name="fk_eos_org_membership_unit",
    ),
)
Index(
    "ux_eos_org_membership_primary",
    EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id,
    EOS_ORG_MEMBERSHIP_TABLE.c.principal_ref_type,
    EOS_ORG_MEMBERSHIP_TABLE.c.principal_id,
    unique=True,
    sqlite_where=and_(
        EOS_ORG_MEMBERSHIP_TABLE.c.status == "ACTIVE",
        EOS_ORG_MEMBERSHIP_TABLE.c.membership_kind == "PRIMARY",
    ),
    postgresql_where=and_(
        EOS_ORG_MEMBERSHIP_TABLE.c.status == "ACTIVE",
        EOS_ORG_MEMBERSHIP_TABLE.c.membership_kind == "PRIMARY",
    ),
)
Index(
    "ux_eos_org_membership_active",
    EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id,
    EOS_ORG_MEMBERSHIP_TABLE.c.org_unit_id,
    EOS_ORG_MEMBERSHIP_TABLE.c.principal_ref_type,
    EOS_ORG_MEMBERSHIP_TABLE.c.principal_id,
    EOS_ORG_MEMBERSHIP_TABLE.c.membership_kind,
    unique=True,
    sqlite_where=EOS_ORG_MEMBERSHIP_TABLE.c.status == "ACTIVE",
    postgresql_where=EOS_ORG_MEMBERSHIP_TABLE.c.status == "ACTIVE",
)
Index(
    "ix_eos_org_membership_unit",
    EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id,
    EOS_ORG_MEMBERSHIP_TABLE.c.org_unit_id,
    EOS_ORG_MEMBERSHIP_TABLE.c.status,
)
Index(
    "ux_eos_pos_assignment_active",
    EOS_POSITION_ASSIGNMENT_TABLE.c.tenant_id,
    EOS_POSITION_ASSIGNMENT_TABLE.c.position_id,
    unique=True,
    sqlite_where=EOS_POSITION_ASSIGNMENT_TABLE.c.status == "ACTIVE",
    postgresql_where=EOS_POSITION_ASSIGNMENT_TABLE.c.status == "ACTIVE",
)
Index(
    "ix_eos_pos_assignment_principal",
    EOS_POSITION_ASSIGNMENT_TABLE.c.tenant_id,
    EOS_POSITION_ASSIGNMENT_TABLE.c.principal_ref_type,
    EOS_POSITION_ASSIGNMENT_TABLE.c.principal_id,
    EOS_POSITION_ASSIGNMENT_TABLE.c.status,
)


class EosOrganizationError(RuntimeError):
    def __init__(self, error_code: str, detail: str, *, status_code: int) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


@dataclass(frozen=True)
class OrgUnitInput:
    tenant_id: str
    org_unit_id: str
    org_unit_code: str
    name: str
    org_unit_type: str
    effective_from: datetime
    parent_org_unit_id: str | None = None
    effective_until: datetime | None = None
    status: str = "ACTIVE"
    version: int = 1


@dataclass(frozen=True)
class PositionInput:
    tenant_id: str
    position_id: str
    position_type: str
    org_unit_id: str
    status: str = "ACTIVE"


@dataclass(frozen=True)
class PositionAssignmentInput:
    tenant_id: str
    position_assignment_id: str
    position_id: str
    principal_ref: dict[str, str]
    effective_from: datetime
    effective_until: datetime | None = None
    status: str = "ACTIVE"
    version: int = 1


@dataclass(frozen=True)
class OrganizationMembershipInput:
    tenant_id: str
    org_membership_id: str
    org_unit_id: str
    principal_ref: dict[str, str]
    effective_from: datetime
    effective_until: datetime | None = None
    membership_kind: str = "PRIMARY"
    status: str = "ACTIVE"
    version: int = 1


class SqlAlchemyEosOrganizationRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create_org_unit(
        self,
        value: OrgUnitInput,
        *,
        actor_subject_id: str = "system:organization-bootstrap",
        correlation_id: str | None = None,
        causation_id: str | None = None,
    ) -> dict[str, Any]:
        record = _org_unit_record(value)
        with self._transaction() as transaction:
            replay = _exact_create_replay(
                transaction.db,
                EOS_ORG_UNIT_TABLE,
                id_column="org_unit_id",
                record=record,
                semantic_fields=(
                    "org_unit_code",
                    "name",
                    "org_unit_type",
                    "parent_org_unit_id",
                    "status",
                    "effective_from",
                    "effective_until",
                    "version",
                ),
            )
            if replay is not None:
                return replay
            if value.parent_org_unit_id is not None:
                _require_reference(
                    transaction.db,
                    EOS_ORG_UNIT_TABLE,
                    tenant_id=record["tenant_id"],
                    id_column="org_unit_id",
                    reference_id=record["parent_org_unit_id"],
                    error_code="EOS_ORG_PARENT_NOT_FOUND",
                )
            self._insert(transaction.db, EOS_ORG_UNIT_TABLE, record)
            append_org_unit_history(
                transaction.db,
                unit=record,
                event_kind="CREATED",
                actor_subject_id=actor_subject_id,
                effective_at=record["created_at"],
                correlation_id=correlation_id,
                causation_id=causation_id,
            )
        return dict(record)

    def create_position(self, value: PositionInput) -> dict[str, Any]:
        record = _position_record(value)
        with self._transaction() as transaction:
            replay = _exact_create_replay(
                transaction.db,
                EOS_POSITION_TABLE,
                id_column="position_id",
                record=record,
                semantic_fields=("position_type", "org_unit_id", "status"),
            )
            if replay is not None:
                return replay
            _require_active_reference(
                transaction.db,
                EOS_ORG_UNIT_TABLE,
                tenant_id=record["tenant_id"],
                id_column="org_unit_id",
                reference_id=record["org_unit_id"],
                error_code="EOS_ORG_UNIT_NOT_FOUND",
            )
            self._insert(transaction.db, EOS_POSITION_TABLE, record)
        return dict(record)

    def assign_position(
        self,
        value: PositionAssignmentInput,
        *,
        actor_subject_id: str = "system:organization-bootstrap",
        correlation_id: str | None = None,
        causation_id: str | None = None,
    ) -> dict[str, Any]:
        record = _assignment_record(value)
        with self._transaction() as transaction:
            replay = _exact_create_replay(
                transaction.db,
                EOS_POSITION_ASSIGNMENT_TABLE,
                id_column="position_assignment_id",
                record=record,
                semantic_fields=(
                    "position_id",
                    "principal_ref_type",
                    "principal_id",
                    "effective_from",
                    "effective_until",
                    "status",
                    "version",
                ),
            )
            if replay is not None:
                return replay
            position = (
                transaction.db.execute(
                    select(EOS_POSITION_TABLE).where(
                        EOS_POSITION_TABLE.c.tenant_id == record["tenant_id"],
                        EOS_POSITION_TABLE.c.position_id == record["position_id"],
                        EOS_POSITION_TABLE.c.status == "ACTIVE",
                    )
                )
                .mappings()
                .one_or_none()
            )
            if position is None:
                raise EosOrganizationError(
                    "EOS_POSITION_NOT_FOUND",
                    "Referenced active organization record was not found in tenant scope",
                    status_code=422,
                )
            if record["status"] == "ACTIVE":
                duplicate = transaction.db.execute(
                    select(EOS_POSITION_ASSIGNMENT_TABLE.c.position_assignment_id)
                    .where(
                        EOS_POSITION_ASSIGNMENT_TABLE.c.tenant_id
                        == record["tenant_id"],
                        EOS_POSITION_ASSIGNMENT_TABLE.c.position_id
                        == record["position_id"],
                        EOS_POSITION_ASSIGNMENT_TABLE.c.status == "ACTIVE",
                    )
                    .limit(1)
                ).scalar_one_or_none()
                if duplicate is not None:
                    raise EosOrganizationError(
                        "EOS_ACTIVE_POSITION_ASSIGNED",
                        "Position already has an active assignment",
                        status_code=409,
                    )
            self._insert(transaction.db, EOS_POSITION_ASSIGNMENT_TABLE, record)
            append_position_assignment_history(
                transaction.db,
                assignment={
                    **record,
                    "position_type": position["position_type"],
                    "org_unit_id": position["org_unit_id"],
                },
                event_kind="ASSIGNED" if record["status"] == "ACTIVE" else "ENDED",
                actor_subject_id=actor_subject_id,
                effective_at=record["created_at"],
                correlation_id=correlation_id,
                causation_id=causation_id,
            )
        return dict(record)

    def assign_membership(
        self,
        value: OrganizationMembershipInput,
        *,
        actor_subject_id: str = "system:organization-bootstrap",
        correlation_id: str | None = None,
        causation_id: str | None = None,
    ) -> dict[str, Any]:
        record = _membership_record(value)
        with self._transaction() as transaction:
            replay = _exact_create_replay(
                transaction.db,
                EOS_ORG_MEMBERSHIP_TABLE,
                id_column="org_membership_id",
                record=record,
                semantic_fields=(
                    "org_unit_id",
                    "principal_ref_type",
                    "principal_id",
                    "membership_kind",
                    "status",
                    "effective_from",
                    "effective_until",
                    "version",
                ),
            )
            if replay is not None:
                return replay
            _require_active_reference(
                transaction.db,
                EOS_ORG_UNIT_TABLE,
                tenant_id=record["tenant_id"],
                id_column="org_unit_id",
                reference_id=record["org_unit_id"],
                error_code="EOS_ORG_UNIT_NOT_FOUND",
            )
            self._insert(transaction.db, EOS_ORG_MEMBERSHIP_TABLE, record)
            append_org_membership_history(
                transaction.db,
                membership=record,
                event_kind="ASSIGNED" if record["status"] == "ACTIVE" else "ENDED",
                actor_subject_id=actor_subject_id,
                effective_at=record["created_at"],
                correlation_id=correlation_id,
                causation_id=causation_id,
            )
        return dict(record)

    def organization_snapshot(self, *, tenant_id: str) -> dict[str, Any]:
        tenant = _scoped_id("tenant_id", tenant_id)
        try:
            with self._session_factory() as session:
                units = (
                    session.execute(
                        select(EOS_ORG_UNIT_TABLE)
                        .where(EOS_ORG_UNIT_TABLE.c.tenant_id == tenant)
                        .order_by(
                            EOS_ORG_UNIT_TABLE.c.parent_org_unit_id,
                            EOS_ORG_UNIT_TABLE.c.org_unit_code,
                        )
                    )
                    .mappings()
                    .all()
                )
                positions = (
                    session.execute(
                        select(EOS_POSITION_TABLE)
                        .where(EOS_POSITION_TABLE.c.tenant_id == tenant)
                        .order_by(
                            EOS_POSITION_TABLE.c.org_unit_id,
                            EOS_POSITION_TABLE.c.position_type,
                        )
                    )
                    .mappings()
                    .all()
                )
                memberships = (
                    session.execute(
                        select(EOS_ORG_MEMBERSHIP_TABLE)
                        .where(EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id == tenant)
                        .order_by(
                            EOS_ORG_MEMBERSHIP_TABLE.c.org_unit_id,
                            EOS_ORG_MEMBERSHIP_TABLE.c.principal_id,
                        )
                    )
                    .mappings()
                    .all()
                )
                assignments = (
                    session.execute(
                        select(EOS_POSITION_ASSIGNMENT_TABLE)
                        .where(EOS_POSITION_ASSIGNMENT_TABLE.c.tenant_id == tenant)
                        .order_by(
                            EOS_POSITION_ASSIGNMENT_TABLE.c.position_id,
                            EOS_POSITION_ASSIGNMENT_TABLE.c.principal_id,
                        )
                    )
                    .mappings()
                    .all()
                )
        except SQLAlchemyError as exc:
            raise EosOrganizationError(
                "EOS_ORGANIZATION_QUERY_FAILED",
                "Organization query is unavailable",
                status_code=503,
            ) from exc
        return {
            "tenant_id": tenant,
            "org_units": [_wire(row) for row in units],
            "positions": [_wire(row) for row in positions],
            "memberships": [_wire(row) for row in memberships],
            "position_assignments": [_wire(row) for row in assignments],
        }

    def resolve_subject_company_context(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        effective_at: datetime,
    ) -> dict[str, Any]:
        """Resolve one authoritative Company from an active primary membership."""

        tenant = _scoped_id("tenant_id", tenant_id)
        subject = _scoped_id("subject_id", subject_id)
        at = _aware_datetime("effective_at", effective_at)
        try:
            with self._session_factory() as session:
                memberships = (
                    session.execute(
                        select(EOS_ORG_MEMBERSHIP_TABLE).where(
                            EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id == tenant,
                            EOS_ORG_MEMBERSHIP_TABLE.c.principal_ref_type == "oa.user",
                            EOS_ORG_MEMBERSHIP_TABLE.c.principal_id == subject,
                            EOS_ORG_MEMBERSHIP_TABLE.c.membership_kind == "PRIMARY",
                            EOS_ORG_MEMBERSHIP_TABLE.c.status == "ACTIVE",
                            EOS_ORG_MEMBERSHIP_TABLE.c.effective_from <= at,
                            or_(
                                EOS_ORG_MEMBERSHIP_TABLE.c.effective_until.is_(None),
                                EOS_ORG_MEMBERSHIP_TABLE.c.effective_until > at,
                            ),
                        )
                    )
                    .mappings()
                    .all()
                )
                if len(memberships) != 1:
                    raise EosOrganizationError(
                        "EOS_SUBJECT_COMPANY_AUTHORITY_AMBIGUOUS",
                        "Subject must have exactly one effective primary organization membership",
                        status_code=409,
                    )
                membership = memberships[0]
                unit_id = str(membership["org_unit_id"])
                visited: set[str] = set()
                company_unit = None
                lineage: list[dict[str, Any]] = []
                while unit_id not in visited:
                    visited.add(unit_id)
                    unit = (
                        session.execute(
                            select(EOS_ORG_UNIT_TABLE).where(
                                EOS_ORG_UNIT_TABLE.c.tenant_id == tenant,
                                EOS_ORG_UNIT_TABLE.c.org_unit_id == unit_id,
                                EOS_ORG_UNIT_TABLE.c.status == "ACTIVE",
                                EOS_ORG_UNIT_TABLE.c.effective_from <= at,
                                or_(
                                    EOS_ORG_UNIT_TABLE.c.effective_until.is_(None),
                                    EOS_ORG_UNIT_TABLE.c.effective_until > at,
                                ),
                            )
                        )
                        .mappings()
                        .one_or_none()
                    )
                    if unit is None:
                        break
                    lineage.append(
                        {
                            "org_unit_id": str(unit["org_unit_id"]),
                            "org_unit_code": str(unit["org_unit_code"]),
                            "org_unit_type": str(unit["org_unit_type"]),
                            "version": int(unit["version"]),
                        }
                    )
                    if unit["org_unit_type"] == "COMPANY":
                        company_unit = unit
                        break
                    parent = unit["parent_org_unit_id"]
                    if parent is None:
                        break
                    unit_id = str(parent)
                if company_unit is None:
                    raise EosOrganizationError(
                        "EOS_SUBJECT_COMPANY_AUTHORITY_MISSING",
                        "Subject organization has no effective Company ancestor",
                        status_code=409,
                    )
                companies = (
                    session.execute(
                        select(EOS_LEGAL_ENTITY_TABLE).where(
                            EOS_LEGAL_ENTITY_TABLE.c.tenant_id == tenant,
                            EOS_LEGAL_ENTITY_TABLE.c.company_code
                            == company_unit["org_unit_code"],
                            EOS_LEGAL_ENTITY_TABLE.c.status == "ACTIVE",
                            EOS_LEGAL_ENTITY_TABLE.c.effective_from <= at.date(),
                        )
                    )
                    .mappings()
                    .all()
                )
        except EosOrganizationError:
            raise
        except SQLAlchemyError as exc:
            raise EosOrganizationError(
                "EOS_SUBJECT_COMPANY_QUERY_FAILED",
                "Subject Company authority is unavailable",
                status_code=503,
            ) from exc
        if len(companies) != 1:
            raise EosOrganizationError(
                "EOS_SUBJECT_COMPANY_AUTHORITY_AMBIGUOUS",
                "Organization Company must map to exactly one active LegalEntity",
                status_code=409,
            )
        company = companies[0]
        authority = {
            "schema_version": "eos.subject-company-authority.v1",
            "tenant_id": tenant,
            "subject_id": subject,
            "company_id": str(company["company_id"]),
            "company_code": str(company["company_code"]),
            "company_version": int(company["version"]),
            "membership_id": str(membership["org_membership_id"]),
            "membership_version": int(membership["version"]),
            "organization_lineage": lineage,
            "effective_at": at.isoformat(timespec="microseconds"),
        }
        return {**authority, "authority_hash": semantic_sha256_hash_ref(authority)}

    def revise_org_unit(
        self,
        *,
        tenant_id: str,
        org_unit_id: str,
        expected_version: int,
        name: str | None = None,
        parent_org_unit_id: str | None = None,
        status: str | None = None,
        actor_subject_id: str = "system:organization-administration",
        correlation_id: str | None = None,
        causation_id: str | None = None,
    ) -> dict[str, Any]:
        tenant = _scoped_id("tenant_id", tenant_id)
        unit_id = _uuid("org_unit_id", org_unit_id)
        expected = _version(expected_version)
        with self._transaction() as transaction:
            current = (
                transaction.db.execute(
                    select(EOS_ORG_UNIT_TABLE).where(
                        EOS_ORG_UNIT_TABLE.c.tenant_id == tenant,
                        EOS_ORG_UNIT_TABLE.c.org_unit_id == unit_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if current is None:
                raise EosOrganizationError(
                    "EOS_ORG_UNIT_NOT_FOUND",
                    "Organization unit was not found in tenant scope",
                    status_code=404,
                )
            if int(current["version"]) != expected:
                raise EosOrganizationError(
                    "EOS_ORGANIZATION_VERSION_CONFLICT",
                    "Organization unit revision is stale",
                    status_code=409,
                )
            changed_parent = False
            changed_status = False
            now = datetime.now(UTC)
            values: dict[str, Any] = {
                "version": expected + 1,
                "updated_at": now,
            }
            if name is not None:
                normalized_name = _text("name", name, 256)
                values["name"] = normalized_name
            if parent_org_unit_id is not None:
                parent_id = _uuid("parent_org_unit_id", parent_org_unit_id)
                _require_active_reference(
                    transaction.db,
                    EOS_ORG_UNIT_TABLE,
                    tenant_id=tenant,
                    id_column="org_unit_id",
                    reference_id=parent_id,
                    error_code="EOS_ORG_PARENT_NOT_FOUND",
                )
                _require_acyclic_parent(transaction.db, tenant, unit_id, parent_id)
                values["parent_org_unit_id"] = parent_id
                changed_parent = parent_id != current["parent_org_unit_id"]
            if status is not None:
                next_status = _choice("status", status, EOS_ORGANIZATION_STATUSES)
                if next_status == "INACTIVE":
                    _require_unit_can_deactivate(transaction.db, tenant, unit_id)
                values["status"] = next_status
                changed_status = next_status != current["status"]
                if changed_status and next_status == "INACTIVE":
                    values["effective_until"] = now
                elif changed_status:
                    values["effective_from"] = now
                    values["effective_until"] = None
            update_result = transaction.db.execute(
                EOS_ORG_UNIT_TABLE.update()
                .where(
                    EOS_ORG_UNIT_TABLE.c.tenant_id == tenant,
                    EOS_ORG_UNIT_TABLE.c.org_unit_id == unit_id,
                    EOS_ORG_UNIT_TABLE.c.version == expected,
                )
                .values(**values)
            )
            if update_result.rowcount != 1:
                raise EosOrganizationError(
                    "EOS_ORGANIZATION_VERSION_CONFLICT",
                    "Organization unit revision lost a concurrent update",
                    status_code=409,
                )
            updated = (
                transaction.db.execute(
                    select(EOS_ORG_UNIT_TABLE).where(
                        EOS_ORG_UNIT_TABLE.c.tenant_id == tenant,
                        EOS_ORG_UNIT_TABLE.c.org_unit_id == unit_id,
                    )
                )
                .mappings()
                .one()
            )
            event_kind = (
                "REPARENTED"
                if changed_parent
                else "STATUS_CHANGED"
                if changed_status
                else "REVISED"
            )
            append_org_unit_history(
                transaction.db,
                unit=updated,
                event_kind=event_kind,
                actor_subject_id=actor_subject_id,
                effective_at=now,
                correlation_id=correlation_id,
                causation_id=causation_id,
            )
        return _wire(updated)

    def transition_membership(
        self,
        *,
        tenant_id: str,
        org_membership_id: str,
        expected_version: int,
        status: str,
        actor_subject_id: str = "system:organization-administration",
        correlation_id: str | None = None,
        causation_id: str | None = None,
    ) -> dict[str, Any]:
        return self._transition_record(
            table=EOS_ORG_MEMBERSHIP_TABLE,
            id_column="org_membership_id",
            tenant_id=tenant_id,
            record_id=org_membership_id,
            expected_version=expected_version,
            status=status,
            not_found_code="EOS_ORG_MEMBERSHIP_NOT_FOUND",
            actor_subject_id=actor_subject_id,
            correlation_id=correlation_id,
            causation_id=causation_id,
        )

    def transition_position_assignment(
        self,
        *,
        tenant_id: str,
        position_assignment_id: str,
        expected_version: int,
        status: str,
        actor_subject_id: str = "system:organization-administration",
        correlation_id: str | None = None,
        causation_id: str | None = None,
    ) -> dict[str, Any]:
        return self._transition_record(
            table=EOS_POSITION_ASSIGNMENT_TABLE,
            id_column="position_assignment_id",
            tenant_id=tenant_id,
            record_id=position_assignment_id,
            expected_version=expected_version,
            status=status,
            not_found_code="EOS_POSITION_ASSIGNMENT_NOT_FOUND",
            actor_subject_id=actor_subject_id,
            correlation_id=correlation_id,
            causation_id=causation_id,
        )

    def _transition_record(
        self,
        *,
        table: Table,
        id_column: str,
        tenant_id: str,
        record_id: str,
        expected_version: int,
        status: str,
        not_found_code: str,
        actor_subject_id: str,
        correlation_id: str | None,
        causation_id: str | None,
    ) -> dict[str, Any]:
        tenant = _scoped_id("tenant_id", tenant_id)
        item_id = _uuid(id_column, record_id)
        expected = _version(expected_version)
        next_status = _choice("status", status, EOS_ORGANIZATION_STATUSES)
        with self._transaction() as transaction:
            current = (
                transaction.db.execute(
                    select(table).where(
                        table.c.tenant_id == tenant,
                        table.c[id_column] == item_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if current is None:
                raise EosOrganizationError(
                    not_found_code,
                    "Organization assignment was not found in tenant scope",
                    status_code=404,
                )
            if int(current["version"]) != expected:
                raise EosOrganizationError(
                    "EOS_ORGANIZATION_VERSION_CONFLICT",
                    "Organization assignment revision is stale",
                    status_code=409,
                )
            if current["status"] == next_status:
                raise EosOrganizationError(
                    "EOS_ORGANIZATION_NO_CHANGE",
                    "Organization assignment transition does not change state",
                    status_code=409,
                )
            now = datetime.now(UTC)
            values: dict[str, Any] = {
                "status": next_status,
                "version": expected + 1,
                "updated_at": now,
            }
            if next_status == "INACTIVE":
                values["effective_until"] = now
            else:
                values["effective_from"] = now
                values["effective_until"] = None
            update_result = transaction.db.execute(
                table.update()
                .where(
                    table.c.tenant_id == tenant,
                    table.c[id_column] == item_id,
                    table.c.version == expected,
                )
                .values(**values)
            )
            if update_result.rowcount != 1:
                raise EosOrganizationError(
                    "EOS_ORGANIZATION_VERSION_CONFLICT",
                    "Organization assignment transition lost a concurrent update",
                    status_code=409,
                )
            updated = (
                transaction.db.execute(
                    select(table).where(
                        table.c.tenant_id == tenant,
                        table.c[id_column] == item_id,
                    )
                )
                .mappings()
                .one()
            )
            event_kind = "ENDED" if next_status == "INACTIVE" else "REACTIVATED"
            if table is EOS_ORG_MEMBERSHIP_TABLE:
                append_org_membership_history(
                    transaction.db,
                    membership=updated,
                    event_kind=event_kind,
                    actor_subject_id=actor_subject_id,
                    effective_at=now,
                    correlation_id=correlation_id,
                    causation_id=causation_id,
                )
            else:
                position = (
                    transaction.db.execute(
                        select(EOS_POSITION_TABLE).where(
                            EOS_POSITION_TABLE.c.tenant_id == tenant,
                            EOS_POSITION_TABLE.c.position_id
                            == updated["position_id"],
                        )
                    )
                    .mappings()
                    .one()
                )
                append_position_assignment_history(
                    transaction.db,
                    assignment={
                        **updated,
                        "position_type": position["position_type"],
                        "org_unit_id": position["org_unit_id"],
                    },
                    event_kind=event_kind,
                    actor_subject_id=actor_subject_id,
                    effective_at=now,
                    correlation_id=correlation_id,
                    causation_id=causation_id,
                )
        return _wire(updated)

    def effective_assignment(
        self,
        *,
        tenant_id: str,
        position_id: str,
        effective_at: datetime,
    ) -> dict[str, Any] | None:
        normalized_tenant = _scoped_id("tenant_id", tenant_id)
        normalized_position = _uuid("position_id", position_id)
        at = _aware_datetime("effective_at", effective_at)
        with self._session_factory() as session:
            row = (
                session.execute(
                    select(EOS_POSITION_ASSIGNMENT_TABLE).where(
                        EOS_POSITION_ASSIGNMENT_TABLE.c.tenant_id == normalized_tenant,
                        EOS_POSITION_ASSIGNMENT_TABLE.c.position_id
                        == normalized_position,
                        EOS_POSITION_ASSIGNMENT_TABLE.c.status == "ACTIVE",
                        EOS_POSITION_ASSIGNMENT_TABLE.c.effective_from <= at,
                        or_(
                            EOS_POSITION_ASSIGNMENT_TABLE.c.effective_until.is_(None),
                            EOS_POSITION_ASSIGNMENT_TABLE.c.effective_until > at,
                        ),
                    )
                )
                .mappings()
                .one_or_none()
            )
        return dict(row) if row is not None else None

    def resolve_active_approver_assignment(
        self,
        *,
        tenant_id: str,
        org_unit_id: str,
        position_type: str,
        effective_at: datetime,
    ) -> dict[str, Any] | None:
        normalized_tenant = _scoped_id("tenant_id", tenant_id)
        normalized_org_unit = _uuid("org_unit_id", org_unit_id)
        normalized_position_type = _choice(
            "position_type", position_type, EOS_POSITION_TYPES
        )
        at = _aware_datetime("effective_at", effective_at)
        statement = (
            select(
                EOS_POSITION_TABLE.c.position_id,
                EOS_POSITION_TABLE.c.position_type,
                EOS_POSITION_TABLE.c.org_unit_id,
                EOS_POSITION_ASSIGNMENT_TABLE.c.position_assignment_id,
                EOS_POSITION_ASSIGNMENT_TABLE.c.principal_ref_type,
                EOS_POSITION_ASSIGNMENT_TABLE.c.principal_id,
                EOS_POSITION_ASSIGNMENT_TABLE.c.version.label(
                    "position_assignment_version"
                ),
                EOS_ORG_UNIT_TABLE.c.version.label("org_unit_version"),
            )
            .select_from(
                EOS_POSITION_TABLE.join(
                    EOS_ORG_UNIT_TABLE,
                    and_(
                        EOS_ORG_UNIT_TABLE.c.tenant_id
                        == EOS_POSITION_TABLE.c.tenant_id,
                        EOS_ORG_UNIT_TABLE.c.org_unit_id
                        == EOS_POSITION_TABLE.c.org_unit_id,
                    ),
                ).join(
                    EOS_POSITION_ASSIGNMENT_TABLE,
                    and_(
                        EOS_POSITION_ASSIGNMENT_TABLE.c.tenant_id
                        == EOS_POSITION_TABLE.c.tenant_id,
                        EOS_POSITION_ASSIGNMENT_TABLE.c.position_id
                        == EOS_POSITION_TABLE.c.position_id,
                    ),
                )
            )
            .where(
                EOS_POSITION_TABLE.c.tenant_id == normalized_tenant,
                EOS_POSITION_TABLE.c.org_unit_id == normalized_org_unit,
                EOS_POSITION_TABLE.c.position_type == normalized_position_type,
                EOS_POSITION_TABLE.c.status == "ACTIVE",
                EOS_ORG_UNIT_TABLE.c.status == "ACTIVE",
                EOS_ORG_UNIT_TABLE.c.effective_from <= at,
                or_(
                    EOS_ORG_UNIT_TABLE.c.effective_until.is_(None),
                    EOS_ORG_UNIT_TABLE.c.effective_until > at,
                ),
                EOS_POSITION_ASSIGNMENT_TABLE.c.status == "ACTIVE",
                EOS_POSITION_ASSIGNMENT_TABLE.c.effective_from <= at,
                or_(
                    EOS_POSITION_ASSIGNMENT_TABLE.c.effective_until.is_(None),
                    EOS_POSITION_ASSIGNMENT_TABLE.c.effective_until > at,
                ),
            )
            .limit(1)
        )
        try:
            with self._session_factory() as session:
                row = session.execute(statement).mappings().one_or_none()
        except SQLAlchemyError as exc:
            raise EosOrganizationError(
                "EOS_ORGANIZATION_QUERY_FAILED",
                "Organization query is unavailable",
                status_code=503,
            ) from exc
        return dict(row) if row is not None else None

    def resolve_active_leadership_assignments(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        effective_at: datetime,
    ) -> list[dict[str, Any]]:
        tenant = _scoped_id("tenant_id", tenant_id)
        subject = _scoped_id("subject_id", subject_id)
        at = _aware_datetime("effective_at", effective_at)
        statement = (
            select(
                EOS_POSITION_ASSIGNMENT_TABLE.c.position_assignment_id,
                EOS_POSITION_ASSIGNMENT_TABLE.c.version.label(
                    "position_assignment_version"
                ),
                EOS_POSITION_ASSIGNMENT_TABLE.c.principal_ref_type,
                EOS_POSITION_ASSIGNMENT_TABLE.c.principal_id,
                EOS_POSITION_TABLE.c.position_id,
                EOS_POSITION_TABLE.c.position_type,
                EOS_ORG_UNIT_TABLE.c.org_unit_id,
                EOS_ORG_UNIT_TABLE.c.org_unit_code,
                EOS_ORG_UNIT_TABLE.c.name.label("org_unit_name"),
                EOS_ORG_UNIT_TABLE.c.version.label("org_unit_version"),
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
                ).join(
                    EOS_ORG_UNIT_TABLE,
                    and_(
                        EOS_ORG_UNIT_TABLE.c.tenant_id
                        == EOS_POSITION_TABLE.c.tenant_id,
                        EOS_ORG_UNIT_TABLE.c.org_unit_id
                        == EOS_POSITION_TABLE.c.org_unit_id,
                    ),
                )
            )
            .where(
                EOS_POSITION_ASSIGNMENT_TABLE.c.tenant_id == tenant,
                EOS_POSITION_ASSIGNMENT_TABLE.c.principal_ref_type == "oa.user",
                EOS_POSITION_ASSIGNMENT_TABLE.c.principal_id == subject,
                EOS_POSITION_ASSIGNMENT_TABLE.c.status == "ACTIVE",
                EOS_POSITION_ASSIGNMENT_TABLE.c.effective_from <= at,
                or_(
                    EOS_POSITION_ASSIGNMENT_TABLE.c.effective_until.is_(None),
                    EOS_POSITION_ASSIGNMENT_TABLE.c.effective_until > at,
                ),
                EOS_POSITION_TABLE.c.status == "ACTIVE",
                EOS_ORG_UNIT_TABLE.c.status == "ACTIVE",
                EOS_ORG_UNIT_TABLE.c.effective_from <= at,
                or_(
                    EOS_ORG_UNIT_TABLE.c.effective_until.is_(None),
                    EOS_ORG_UNIT_TABLE.c.effective_until > at,
                ),
            )
            .order_by(
                EOS_POSITION_TABLE.c.position_type,
                EOS_ORG_UNIT_TABLE.c.org_unit_code,
                EOS_POSITION_ASSIGNMENT_TABLE.c.position_assignment_id,
            )
        )
        try:
            with self._session_factory() as session:
                return [dict(row) for row in session.execute(statement).mappings()]
        except SQLAlchemyError as exc:
            raise EosOrganizationError(
                "EOS_ORGANIZATION_QUERY_FAILED",
                "Current leadership query is unavailable",
                status_code=503,
            ) from exc

    def resolve_active_approver_assignment_in_ancestry(
        self,
        *,
        tenant_id: str,
        scope_subject_id: str,
        position_type: str,
        effective_at: datetime,
    ) -> dict[str, Any] | None:
        normalized_tenant = _scoped_id("tenant_id", tenant_id)
        normalized_subject = _scoped_id("scope_subject_id", scope_subject_id)
        normalized_position_type = _choice(
            "position_type", position_type, EOS_POSITION_TYPES
        )
        at = _aware_datetime("effective_at", effective_at)
        try:
            with self._session_factory() as session:
                membership = (
                    session.execute(
                        select(EOS_ORG_MEMBERSHIP_TABLE).where(
                            EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id == normalized_tenant,
                            EOS_ORG_MEMBERSHIP_TABLE.c.principal_ref_type == "oa.user",
                            EOS_ORG_MEMBERSHIP_TABLE.c.principal_id
                            == normalized_subject,
                            EOS_ORG_MEMBERSHIP_TABLE.c.membership_kind == "PRIMARY",
                            EOS_ORG_MEMBERSHIP_TABLE.c.status == "ACTIVE",
                            EOS_ORG_MEMBERSHIP_TABLE.c.effective_from <= at,
                            or_(
                                EOS_ORG_MEMBERSHIP_TABLE.c.effective_until.is_(None),
                                EOS_ORG_MEMBERSHIP_TABLE.c.effective_until > at,
                            ),
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if membership is None:
                    return None
                current_org_unit_id = str(membership["org_unit_id"])
                visited: set[str] = set()
                depth = 0
                while current_org_unit_id:
                    if current_org_unit_id in visited or depth > 32:
                        raise EosOrganizationError(
                            "EOS_ORGANIZATION_ANCESTRY_INVALID",
                            "Organization ancestry is cyclic or exceeds the supported depth",
                            status_code=409,
                        )
                    visited.add(current_org_unit_id)
                    unit = (
                        session.execute(
                            select(EOS_ORG_UNIT_TABLE).where(
                                EOS_ORG_UNIT_TABLE.c.tenant_id == normalized_tenant,
                                EOS_ORG_UNIT_TABLE.c.org_unit_id == current_org_unit_id,
                                EOS_ORG_UNIT_TABLE.c.status == "ACTIVE",
                                EOS_ORG_UNIT_TABLE.c.effective_from <= at,
                                or_(
                                    EOS_ORG_UNIT_TABLE.c.effective_until.is_(None),
                                    EOS_ORG_UNIT_TABLE.c.effective_until > at,
                                ),
                            )
                        )
                        .mappings()
                        .one_or_none()
                    )
                    if unit is None:
                        return None
                    assignment = (
                        session.execute(
                            select(
                                EOS_POSITION_TABLE.c.position_id,
                                EOS_POSITION_TABLE.c.position_type,
                                EOS_POSITION_TABLE.c.org_unit_id,
                                EOS_POSITION_ASSIGNMENT_TABLE.c.position_assignment_id,
                                EOS_POSITION_ASSIGNMENT_TABLE.c.principal_ref_type,
                                EOS_POSITION_ASSIGNMENT_TABLE.c.principal_id,
                                EOS_POSITION_ASSIGNMENT_TABLE.c.version.label(
                                    "position_assignment_version"
                                ),
                                EOS_ORG_UNIT_TABLE.c.version.label("org_unit_version"),
                            )
                            .select_from(
                                EOS_POSITION_TABLE.join(
                                    EOS_POSITION_ASSIGNMENT_TABLE,
                                    and_(
                                        EOS_POSITION_ASSIGNMENT_TABLE.c.tenant_id
                                        == EOS_POSITION_TABLE.c.tenant_id,
                                        EOS_POSITION_ASSIGNMENT_TABLE.c.position_id
                                        == EOS_POSITION_TABLE.c.position_id,
                                    ),
                                ).join(
                                    EOS_ORG_UNIT_TABLE,
                                    and_(
                                        EOS_ORG_UNIT_TABLE.c.tenant_id
                                        == EOS_POSITION_TABLE.c.tenant_id,
                                        EOS_ORG_UNIT_TABLE.c.org_unit_id
                                        == EOS_POSITION_TABLE.c.org_unit_id,
                                    ),
                                )
                            )
                            .where(
                                EOS_POSITION_TABLE.c.tenant_id == normalized_tenant,
                                EOS_POSITION_TABLE.c.org_unit_id == current_org_unit_id,
                                EOS_POSITION_TABLE.c.position_type
                                == normalized_position_type,
                                EOS_POSITION_TABLE.c.status == "ACTIVE",
                                EOS_POSITION_ASSIGNMENT_TABLE.c.status == "ACTIVE",
                                EOS_POSITION_ASSIGNMENT_TABLE.c.effective_from <= at,
                                or_(
                                    EOS_POSITION_ASSIGNMENT_TABLE.c.effective_until.is_(
                                        None
                                    ),
                                    EOS_POSITION_ASSIGNMENT_TABLE.c.effective_until
                                    > at,
                                ),
                            )
                        )
                        .mappings()
                        .one_or_none()
                    )
                    if assignment is not None:
                        return {
                            **dict(assignment),
                            "scope_membership_id": str(membership["org_membership_id"]),
                            "scope_membership_version": int(membership["version"]),
                            "ancestry_depth": depth,
                        }
                    parent = unit["parent_org_unit_id"]
                    current_org_unit_id = str(parent) if parent is not None else ""
                    depth += 1
        except EosOrganizationError:
            raise
        except SQLAlchemyError as exc:
            raise EosOrganizationError(
                "EOS_ORGANIZATION_QUERY_FAILED",
                "Organization ancestry query is unavailable",
                status_code=503,
            ) from exc
        return None

    def _transaction(self):
        return build_unit_of_work(self._session_factory)

    @staticmethod
    def _insert(session: Session, table: Table, record: dict[str, Any]) -> None:
        try:
            session.execute(table.insert().values(**record))
        except IntegrityError as exc:
            raise EosOrganizationError(
                "EOS_ORGANIZATION_CONFLICT",
                "Organization record conflicts with existing state",
                status_code=409,
            ) from exc
        except SQLAlchemyError as exc:
            raise EosOrganizationError(
                "EOS_ORGANIZATION_PERSISTENCE_FAILED",
                "Organization persistence is unavailable",
                status_code=503,
            ) from exc


def _org_unit_record(value: OrgUnitInput) -> dict[str, Any]:
    now = datetime.now(UTC)
    start, end = _period(value.effective_from, value.effective_until)
    return {
        "tenant_id": _scoped_id("tenant_id", value.tenant_id),
        "org_unit_id": _uuid("org_unit_id", value.org_unit_id),
        "org_unit_code": _code(value.org_unit_code),
        "name": _text("name", value.name, 256),
        "org_unit_type": _choice(
            "org_unit_type", value.org_unit_type, EOS_ORG_UNIT_TYPES
        ),
        "parent_org_unit_id": (
            _uuid("parent_org_unit_id", value.parent_org_unit_id)
            if value.parent_org_unit_id is not None
            else None
        ),
        "status": _choice("status", value.status, EOS_ORGANIZATION_STATUSES),
        "effective_from": start,
        "effective_until": end,
        "version": _version(value.version),
        "created_at": now,
        "updated_at": now,
    }


def _position_record(value: PositionInput) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "tenant_id": _scoped_id("tenant_id", value.tenant_id),
        "position_id": _uuid("position_id", value.position_id),
        "position_type": _choice(
            "position_type", value.position_type, EOS_POSITION_TYPES
        ),
        "org_unit_id": _uuid("org_unit_id", value.org_unit_id),
        "status": _choice("status", value.status, EOS_ORGANIZATION_STATUSES),
        "created_at": now,
        "updated_at": now,
    }


def _assignment_record(value: PositionAssignmentInput) -> dict[str, Any]:
    now = datetime.now(UTC)
    start, end = _period(value.effective_from, value.effective_until)
    ref_type, principal_id = _principal_ref(value.principal_ref)
    return {
        "tenant_id": _scoped_id("tenant_id", value.tenant_id),
        "position_assignment_id": _uuid(
            "position_assignment_id", value.position_assignment_id
        ),
        "position_id": _uuid("position_id", value.position_id),
        "principal_ref_type": ref_type,
        "principal_id": principal_id,
        "effective_from": start,
        "effective_until": end,
        "status": _choice("status", value.status, EOS_ORGANIZATION_STATUSES),
        "version": _version(value.version),
        "created_at": now,
        "updated_at": now,
    }


def _membership_record(value: OrganizationMembershipInput) -> dict[str, Any]:
    now = datetime.now(UTC)
    start, end = _period(value.effective_from, value.effective_until)
    ref_type, principal_id = _principal_ref(value.principal_ref)
    return {
        "tenant_id": _scoped_id("tenant_id", value.tenant_id),
        "org_membership_id": _uuid("org_membership_id", value.org_membership_id),
        "org_unit_id": _uuid("org_unit_id", value.org_unit_id),
        "principal_ref_type": ref_type,
        "principal_id": principal_id,
        "membership_kind": _choice(
            "membership_kind", value.membership_kind, EOS_ORG_MEMBERSHIP_KINDS
        ),
        "status": _choice("status", value.status, EOS_ORGANIZATION_STATUSES),
        "effective_from": start,
        "effective_until": end,
        "version": _version(value.version),
        "created_at": now,
        "updated_at": now,
    }


def _require_reference(
    session: Session,
    table: Table,
    *,
    tenant_id: str,
    id_column: str,
    reference_id: str,
    error_code: str,
) -> None:
    found = session.execute(
        select(table.c[id_column]).where(
            table.c.tenant_id == tenant_id,
            table.c[id_column] == reference_id,
        )
    ).scalar_one_or_none()
    if found is None:
        raise EosOrganizationError(
            error_code,
            "Referenced organization record was not found in tenant scope",
            status_code=422,
        )


def _exact_create_replay(
    session: Session,
    table: Table,
    *,
    id_column: str,
    record: dict[str, Any],
    semantic_fields: tuple[str, ...],
) -> dict[str, Any] | None:
    existing = (
        session.execute(
            select(table).where(
                table.c.tenant_id == record["tenant_id"],
                table.c[id_column] == record[id_column],
            )
        )
        .mappings()
        .one_or_none()
    )
    if existing is None:
        return None
    if all(
        _semantic_value(existing[field]) == _semantic_value(record[field])
        for field in semantic_fields
    ):
        return dict(existing)
    raise EosOrganizationError(
        "EOS_ORGANIZATION_CONFLICT",
        "Organization create replay differs from existing semantics",
        status_code=409,
    )


def _semantic_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return (value.replace(tzinfo=UTC) if value.tzinfo is None else value).astimezone(
            UTC
        )
    return str(value) if isinstance(value, uuid.UUID) else value


def _require_active_reference(
    session: Session,
    table: Table,
    *,
    tenant_id: str,
    id_column: str,
    reference_id: str,
    error_code: str,
) -> None:
    found = session.execute(
        select(table.c[id_column]).where(
            table.c.tenant_id == tenant_id,
            table.c[id_column] == reference_id,
            table.c.status == "ACTIVE",
        )
    ).scalar_one_or_none()
    if found is None:
        raise EosOrganizationError(
            error_code,
            "Referenced active organization record was not found in tenant scope",
            status_code=422,
        )


def _require_acyclic_parent(
    session: Session, tenant_id: str, org_unit_id: str, parent_org_unit_id: str
) -> None:
    if org_unit_id == parent_org_unit_id:
        raise _invalid("parent_org_unit_id", "must not reference itself")
    visited = {org_unit_id}
    candidate: str | None = parent_org_unit_id
    while candidate is not None:
        if candidate in visited:
            raise _invalid("parent_org_unit_id", "would create an organization cycle")
        visited.add(candidate)
        candidate = session.execute(
            select(EOS_ORG_UNIT_TABLE.c.parent_org_unit_id).where(
                EOS_ORG_UNIT_TABLE.c.tenant_id == tenant_id,
                EOS_ORG_UNIT_TABLE.c.org_unit_id == candidate,
            )
        ).scalar_one_or_none()


def _require_unit_can_deactivate(
    session: Session, tenant_id: str, org_unit_id: str
) -> None:
    active_child = session.execute(
        select(EOS_ORG_UNIT_TABLE.c.org_unit_id)
        .where(
            EOS_ORG_UNIT_TABLE.c.tenant_id == tenant_id,
            EOS_ORG_UNIT_TABLE.c.parent_org_unit_id == org_unit_id,
            EOS_ORG_UNIT_TABLE.c.status == "ACTIVE",
        )
        .limit(1)
    ).scalar_one_or_none()
    active_membership = session.execute(
        select(EOS_ORG_MEMBERSHIP_TABLE.c.org_membership_id)
        .where(
            EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id == tenant_id,
            EOS_ORG_MEMBERSHIP_TABLE.c.org_unit_id == org_unit_id,
            EOS_ORG_MEMBERSHIP_TABLE.c.status == "ACTIVE",
        )
        .limit(1)
    ).scalar_one_or_none()
    active_position = session.execute(
        select(EOS_POSITION_TABLE.c.position_id)
        .where(
            EOS_POSITION_TABLE.c.tenant_id == tenant_id,
            EOS_POSITION_TABLE.c.org_unit_id == org_unit_id,
            EOS_POSITION_TABLE.c.status == "ACTIVE",
        )
        .limit(1)
    ).scalar_one_or_none()
    if any((active_child, active_membership, active_position)):
        raise EosOrganizationError(
            "EOS_ORG_UNIT_NOT_EMPTY",
            "Active children, memberships, or positions must be closed first",
            status_code=409,
        )


def _wire(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, dict):
        return {key: _wire(item) for key, item in value.items()}
    if hasattr(value, "items"):
        return {key: _wire(item) for key, item in value.items()}
    return value


def _principal_ref(value: object) -> tuple[str, str]:
    if not isinstance(value, dict) or set(value) != {"type", "id"}:
        raise _invalid("principal_ref", "must contain exactly type and id")
    if value.get("type") != "oa.user":
        raise _invalid("principal_ref.type", "must be oa.user")
    return "oa.user", _scoped_id("principal_ref.id", value.get("id"))


def _period(start: datetime, end: datetime | None) -> tuple[datetime, datetime | None]:
    normalized_start = _aware_datetime("effective_from", start)
    normalized_end = _aware_datetime("effective_until", end) if end else None
    if normalized_end is not None and normalized_end <= normalized_start:
        raise _invalid("effective_until", "must be later than effective_from")
    return normalized_start, normalized_end


def _aware_datetime(field_name: str, value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid(field_name, "must be a timezone-aware datetime")
    return value.astimezone(UTC)


def _uuid(field_name: str, value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _invalid(field_name, "must be a UUID") from exc


def _scoped_id(field_name: str, value: object) -> str:
    normalized = str(value).strip() if value is not None else ""
    if not _SCOPED_ID.fullmatch(normalized):
        raise _invalid(field_name, "has invalid stable-reference syntax")
    return normalized


def _code(value: object) -> str:
    normalized = str(value).strip() if value is not None else ""
    if not _CODE.fullmatch(normalized):
        raise _invalid("org_unit_code", "has invalid code syntax")
    return normalized


def _text(field_name: str, value: object, maximum: int) -> str:
    normalized = str(value).strip() if value is not None else ""
    if not normalized or len(normalized) > maximum:
        raise _invalid(field_name, f"must contain 1..{maximum} characters")
    return normalized


def _choice(field_name: str, value: object, allowed: frozenset[str]) -> str:
    normalized = str(value).strip().upper() if value is not None else ""
    if normalized not in allowed:
        raise _invalid(field_name, f"must be one of {sorted(allowed)}")
    return normalized


def _version(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _invalid("version", "must be a positive integer")
    return value


def _invalid(field_name: str, detail: str) -> EosOrganizationError:
    return EosOrganizationError(
        "EOS_ORGANIZATION_INVALID",
        f"{field_name} {detail}",
        status_code=422,
    )
