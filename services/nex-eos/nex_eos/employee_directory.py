from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from nex_runtime import build_unit_of_work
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
    update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .business_transactions import EOS_METADATA

EOS_EMPLOYEE_PROFILE_STATUSES = frozenset({"ACTIVE", "SUSPENDED"})
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_EMPLOYEE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$")
_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_PHONE = re.compile(r"^[0-9+() -]{8,32}$")

EOS_EMPLOYEE_PROFILE_TABLE = Table(
    "eos_employee_profile",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("subject_id", String(128), primary_key=True),
    Column("employee_id", String(64), nullable=False),
    Column("display_name", String(200), nullable=False),
    Column("org_unit_id", Uuid(as_uuid=False), nullable=False),
    Column("position_name", String(120), nullable=False),
    Column("work_responsibility", String(200), nullable=True),
    Column("email", String(254), nullable=False),
    Column("phone", String(32), nullable=False),
    Column("status", String(16), nullable=False),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id", "employee_id", name="ux_eos_employee_profile_employee"
    ),
    ForeignKeyConstraint(
        ("tenant_id", "org_unit_id"),
        ("eos_org_unit.tenant_id", "eos_org_unit.org_unit_id"),
        name="fk_eos_employee_profile_org",
    ),
    CheckConstraint(
        "status IN ('ACTIVE', 'SUSPENDED')",
        name="ck_eos_employee_profile_status",
    ),
    CheckConstraint("version > 0", name="ck_eos_employee_profile_version"),
)
Index(
    "ix_eos_employee_profile_org",
    EOS_EMPLOYEE_PROFILE_TABLE.c.tenant_id,
    EOS_EMPLOYEE_PROFILE_TABLE.c.org_unit_id,
    EOS_EMPLOYEE_PROFILE_TABLE.c.status,
    EOS_EMPLOYEE_PROFILE_TABLE.c.employee_id,
)


class EosEmployeeDirectoryError(RuntimeError):
    def __init__(self, error_code: str, detail: str, *, status_code: int) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


@dataclass(frozen=True)
class EmployeeProfileInput:
    tenant_id: str
    subject_id: str
    employee_id: str
    display_name: str
    org_unit_id: str
    position_name: str
    email: str
    phone: str
    work_responsibility: str | None = None
    status: str = "ACTIVE"


@dataclass(frozen=True)
class EmployeeProfileDisplayNameUpdate:
    tenant_id: str
    subject_id: str
    expected_version: int
    display_name: str


class SqlAlchemyEosEmployeeDirectoryRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create_or_replay(self, value: EmployeeProfileInput) -> dict[str, Any]:
        record = _record(value)
        try:
            with build_unit_of_work(self._session_factory) as transaction:
                existing = (
                    transaction.db.execute(
                        select(EOS_EMPLOYEE_PROFILE_TABLE).where(
                            EOS_EMPLOYEE_PROFILE_TABLE.c.tenant_id
                            == record["tenant_id"],
                            EOS_EMPLOYEE_PROFILE_TABLE.c.subject_id
                            == record["subject_id"],
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if existing is not None:
                    current = dict(existing)
                    if _semantics(current) != _semantics(record):
                        raise _conflict(
                            "employee profile identity already has different semantics"
                        )
                    return {**current, "replay": True}
                transaction.db.execute(
                    EOS_EMPLOYEE_PROFILE_TABLE.insert().values(**record)
                )
        except EosEmployeeDirectoryError:
            raise
        except IntegrityError as exc:
            raise _conflict(
                "employee number or organization reference conflicts with current state"
            ) from exc
        except SQLAlchemyError as exc:
            raise _persistence_error() from exc
        return {**record, "replay": False}

    def list_profiles(
        self, *, tenant_id: str, include_suspended: bool = False
    ) -> list[dict[str, Any]]:
        statement = select(EOS_EMPLOYEE_PROFILE_TABLE).where(
            EOS_EMPLOYEE_PROFILE_TABLE.c.tenant_id == _scoped("tenant_id", tenant_id)
        )
        if not include_suspended:
            statement = statement.where(EOS_EMPLOYEE_PROFILE_TABLE.c.status == "ACTIVE")
        statement = statement.order_by(EOS_EMPLOYEE_PROFILE_TABLE.c.employee_id)
        try:
            with self._session_factory() as session:
                return [dict(row) for row in session.execute(statement).mappings()]
        except SQLAlchemyError as exc:
            raise _persistence_error() from exc

    def update_display_name(
        self, value: EmployeeProfileDisplayNameUpdate
    ) -> dict[str, Any]:
        tenant_id = _scoped("tenant_id", value.tenant_id)
        subject_id = _scoped("subject_id", value.subject_id)
        expected_version = _positive_version(value.expected_version)
        display_name = _text("display_name", value.display_name, 200)
        try:
            with build_unit_of_work(self._session_factory) as transaction:
                current = (
                    transaction.db.execute(
                        select(EOS_EMPLOYEE_PROFILE_TABLE).where(
                            EOS_EMPLOYEE_PROFILE_TABLE.c.tenant_id == tenant_id,
                            EOS_EMPLOYEE_PROFILE_TABLE.c.subject_id == subject_id,
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if current is None:
                    raise _not_found("employee profile was not found")
                if (
                    str(current["display_name"]) == display_name
                    and int(current["version"])
                    in {expected_version, expected_version + 1}
                ):
                    return {**dict(current), "replay": True}
                if int(current["version"]) != expected_version:
                    raise _conflict("employee profile version is stale")
                next_version = expected_version + 1
                changed = transaction.db.execute(
                    update(EOS_EMPLOYEE_PROFILE_TABLE)
                    .where(
                        EOS_EMPLOYEE_PROFILE_TABLE.c.tenant_id == tenant_id,
                        EOS_EMPLOYEE_PROFILE_TABLE.c.subject_id == subject_id,
                        EOS_EMPLOYEE_PROFILE_TABLE.c.version == expected_version,
                    )
                    .values(
                        display_name=display_name,
                        version=next_version,
                        updated_at=datetime.now(UTC),
                    )
                )
                if changed.rowcount != 1:
                    raise _conflict("employee profile version is stale")
                updated = (
                    transaction.db.execute(
                        select(EOS_EMPLOYEE_PROFILE_TABLE).where(
                            EOS_EMPLOYEE_PROFILE_TABLE.c.tenant_id == tenant_id,
                            EOS_EMPLOYEE_PROFILE_TABLE.c.subject_id == subject_id,
                        )
                    )
                    .mappings()
                    .one()
                )
                return {**dict(updated), "replay": False}
        except EosEmployeeDirectoryError:
            raise
        except SQLAlchemyError as exc:
            raise _persistence_error() from exc

    def get_profile(self, *, tenant_id: str, subject_id: str) -> dict[str, Any] | None:
        try:
            with self._session_factory() as session:
                row = (
                    session.execute(
                        select(EOS_EMPLOYEE_PROFILE_TABLE).where(
                            EOS_EMPLOYEE_PROFILE_TABLE.c.tenant_id
                            == _scoped("tenant_id", tenant_id),
                            EOS_EMPLOYEE_PROFILE_TABLE.c.subject_id
                            == _scoped("subject_id", subject_id),
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
        except SQLAlchemyError as exc:
            raise _persistence_error() from exc
        return dict(row) if row is not None else None


def employee_projection(
    value: dict[str, Any], *, include_contact: bool = False
) -> dict[str, Any]:
    result = {
        key: _wire(item) for key, item in value.items() if key not in {"email", "phone"}
    }
    result["contact"] = (
        {"email": value["email"], "phone": value["phone"]}
        if include_contact
        else {
            "email": _mask_email(value["email"]),
            "phone": _mask_phone(value["phone"]),
        }
    )
    result["contact_redacted"] = not include_contact
    return result


def _record(value: EmployeeProfileInput) -> dict[str, Any]:
    now = datetime.now(UTC)
    email = _text("email", value.email, 254).lower()
    phone = _text("phone", value.phone, 32)
    if _EMAIL.fullmatch(email) is None:
        raise _invalid("email is invalid")
    if _PHONE.fullmatch(phone) is None:
        raise _invalid("phone is invalid")
    status = str(value.status).strip().upper()
    if status not in EOS_EMPLOYEE_PROFILE_STATUSES:
        raise _invalid("status is invalid")
    return {
        "tenant_id": _scoped("tenant_id", value.tenant_id),
        "subject_id": _scoped("subject_id", value.subject_id),
        "employee_id": _employee_id(value.employee_id),
        "display_name": _text("display_name", value.display_name, 200),
        "org_unit_id": _uuid("org_unit_id", value.org_unit_id),
        "position_name": _text("position_name", value.position_name, 120),
        "work_responsibility": _optional_text(
            "work_responsibility", value.work_responsibility, 200
        ),
        "email": email,
        "phone": phone,
        "status": status,
        "version": 1,
        "created_at": now,
        "updated_at": now,
    }


def _semantics(value: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(
        value[key]
        for key in (
            "tenant_id",
            "subject_id",
            "employee_id",
            "display_name",
            "org_unit_id",
            "position_name",
            "work_responsibility",
            "email",
            "phone",
            "status",
            "version",
        )
    )


def _scoped(field: str, value: object) -> str:
    normalized = str(value or "").strip()
    if _SCOPED_ID.fullmatch(normalized) is None:
        raise _invalid(f"{field} is invalid")
    return normalized


def _positive_version(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _invalid("expected_version is invalid")
    return value


def _employee_id(value: object) -> str:
    normalized = str(value or "").strip()
    if _EMPLOYEE_ID.fullmatch(normalized) is None:
        raise _invalid("employee_id is invalid")
    return normalized


def _uuid(field: str, value: object) -> str:
    import uuid

    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _invalid(f"{field} is invalid") from exc


def _text(field: str, value: object, limit: int) -> str:
    normalized = str(value or "").strip()
    if not normalized or len(normalized) > limit:
        raise _invalid(f"{field} is invalid")
    return normalized


def _optional_text(field: str, value: object, limit: int) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip()
    if not normalized:
        return None
    if len(normalized) > limit:
        raise _invalid(f"{field} is invalid")
    return normalized


def _mask_email(value: str) -> str:
    local, _, domain = value.partition("@")
    return f"{local[:1]}***@{domain}"


def _mask_phone(value: str) -> str:
    digits = "".join(character for character in value if character.isdigit())
    return f"***-****-{digits[-4:]}" if len(digits) >= 4 else "***"


def _wire(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value) if hasattr(value, "hex") else value


def _invalid(detail: str) -> EosEmployeeDirectoryError:
    return EosEmployeeDirectoryError(
        "EOS_EMPLOYEE_PROFILE_INVALID", detail, status_code=422
    )


def _conflict(detail: str) -> EosEmployeeDirectoryError:
    return EosEmployeeDirectoryError(
        "EOS_EMPLOYEE_PROFILE_CONFLICT", detail, status_code=409
    )


def _not_found(detail: str) -> EosEmployeeDirectoryError:
    return EosEmployeeDirectoryError(
        "EOS_EMPLOYEE_PROFILE_NOT_FOUND", detail, status_code=404
    )


def _persistence_error() -> EosEmployeeDirectoryError:
    return EosEmployeeDirectoryError(
        "EOS_EMPLOYEE_PROFILE_PERSISTENCE_UNAVAILABLE",
        "employee directory persistence is unavailable",
        status_code=503,
    )
