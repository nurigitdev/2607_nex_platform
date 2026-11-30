from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKeyConstraint,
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
from .legal_entities import EOS_LEGAL_ENTITY_TABLE

BUSINESS_NUMBER_SCHEMA = "eos_business_number.v1"
BUSINESS_NUMBER_KINDS = frozenset(
    {
        "BUSINESS_PROPOSAL",
        "SPEND_EXECUTION",
        "VOUCHER_CANDIDATE",
        "POSTED_JOURNAL",
    }
)
BUSINESS_NUMBER_MARKERS = {
    "BUSINESS_PROPOSAL": "BP",
    "SPEND_EXECUTION": "SE",
    "VOUCHER_CANDIDATE": "VC",
    "POSTED_JOURNAL": "JE",
}
BUSINESS_NUMBER_YEAR_BASIS = {
    "BUSINESS_PROPOSAL": "CALENDAR_YEAR",
    "SPEND_EXECUTION": "CALENDAR_YEAR",
    "VOUCHER_CANDIDATE": "CALENDAR_YEAR",
    "POSTED_JOURNAL": "FISCAL_YEAR",
}
BUSINESS_NUMBER_SERIAL_MAX = 999_999

_NUMBERING_CODE = re.compile(r"^[A-Z0-9]{4}$")
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_BUSINESS_NUMBER = re.compile(
    r"^[A-Z0-9]{4}-[A-Z0-9]{4}-(?:BP|SE|VC|JE)-[0-9]{4}-[0-9]{6}$"
)


EOS_NUMBER_TENANT_TABLE = Table(
    "eos_number_tenant",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("tenant_code", String(4), nullable=False),
    Column("profile_hash", String(71), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("tenant_code", name="ux_eos_number_tenant_code"),
    CheckConstraint("length(tenant_code) = 4", name="ck_eos_number_tenant_code"),
)

EOS_NUMBER_ENTITY_TABLE = Table(
    "eos_number_entity",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("company_id", Uuid(as_uuid=False), primary_key=True),
    Column("entity_code", String(4), nullable=False),
    Column("business_timezone", String(64), nullable=False),
    Column("profile_hash", String(71), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id", "entity_code", name="ux_eos_number_entity_code"
    ),
    ForeignKeyConstraint(
        ("tenant_id",),
        ("eos_number_tenant.tenant_id",),
        name="fk_eos_number_entity_tenant",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "company_id"),
        ("eos_legal_entity.tenant_id", "eos_legal_entity.company_id"),
        name="fk_eos_number_entity_company",
    ),
    CheckConstraint("length(entity_code) = 4", name="ck_eos_number_entity_code"),
)

EOS_NUMBER_COUNTER_TABLE = Table(
    "eos_number_counter",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("company_id", Uuid(as_uuid=False), primary_key=True),
    Column("number_kind", String(32), primary_key=True),
    Column("counter_year", Integer, primary_key=True),
    Column("last_serial", BigInteger, nullable=False),
    Column("version", Integer, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ("tenant_id", "company_id"),
        ("eos_number_entity.tenant_id", "eos_number_entity.company_id"),
        name="fk_eos_number_counter_entity",
    ),
    CheckConstraint(
        "number_kind IN ('BUSINESS_PROPOSAL', 'SPEND_EXECUTION', "
        "'VOUCHER_CANDIDATE', 'POSTED_JOURNAL')",
        name="ck_eos_number_counter_kind",
    ),
    CheckConstraint(
        "counter_year BETWEEN 2000 AND 9999", name="ck_eos_number_counter_year"
    ),
    CheckConstraint(
        "last_serial BETWEEN 1 AND 999999", name="ck_eos_number_counter_serial"
    ),
    CheckConstraint("version > 0", name="ck_eos_number_counter_version"),
)

EOS_NUMBER_ISSUE_TABLE = Table(
    "eos_number_issue",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("company_id", Uuid(as_uuid=False), primary_key=True),
    Column("number_kind", String(32), primary_key=True),
    Column("issuance_key", String(256), primary_key=True),
    Column("semantic_hash", String(71), nullable=False),
    Column("counter_year", Integer, nullable=False),
    Column("serial", BigInteger, nullable=False),
    Column("business_number", String(24), nullable=False),
    Column("issued_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "company_id",
        "business_number",
        name="ux_eos_number_issue_number",
    ),
    UniqueConstraint(
        "tenant_id",
        "company_id",
        "number_kind",
        "counter_year",
        "serial",
        name="ux_eos_number_issue_serial",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "company_id", "number_kind", "counter_year"),
        (
            "eos_number_counter.tenant_id",
            "eos_number_counter.company_id",
            "eos_number_counter.number_kind",
            "eos_number_counter.counter_year",
        ),
        name="fk_eos_number_issue_counter",
    ),
    CheckConstraint(
        "number_kind IN ('BUSINESS_PROPOSAL', 'SPEND_EXECUTION', "
        "'VOUCHER_CANDIDATE', 'POSTED_JOURNAL')",
        name="ck_eos_number_issue_kind",
    ),
    CheckConstraint(
        "counter_year BETWEEN 2000 AND 9999", name="ck_eos_number_issue_year"
    ),
    CheckConstraint(
        "serial BETWEEN 1 AND 999999", name="ck_eos_number_issue_serial"
    ),
    CheckConstraint(
        "length(business_number) = 24", name="ck_eos_number_issue_shape"
    ),
)


class EosBusinessNumberError(RuntimeError):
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
class BusinessNumberProfileInput:
    tenant_id: str
    company_id: str
    tenant_code: str
    entity_code: str
    business_timezone: str


class EosBusinessNumberService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock or (lambda: datetime.now(UTC))

    def register_profile(
        self,
        value: BusinessNumberProfileInput,
        *,
        created_at: datetime | None = None,
    ) -> dict[str, Any]:
        record = _profile_record(value, created_at or self._clock())
        try:
            with self._session_factory.begin() as session:
                company = session.execute(
                    select(EOS_LEGAL_ENTITY_TABLE).where(
                        EOS_LEGAL_ENTITY_TABLE.c.tenant_id == record["tenant_id"],
                        EOS_LEGAL_ENTITY_TABLE.c.company_id == record["company_id"],
                    )
                ).mappings().one_or_none()
                if company is None or company["status"] != "ACTIVE":
                    raise EosBusinessNumberError(
                        "EOS_NUMBER_COMPANY_NOT_ACTIVE",
                        "Numbering profile requires an active LegalEntity",
                        status_code=409,
                    )
                tenant = session.execute(
                    select(EOS_NUMBER_TENANT_TABLE).where(
                        EOS_NUMBER_TENANT_TABLE.c.tenant_id == record["tenant_id"]
                    )
                ).mappings().one_or_none()
                if tenant is None:
                    session.execute(
                        EOS_NUMBER_TENANT_TABLE.insert().values(
                            tenant_id=record["tenant_id"],
                            tenant_code=record["tenant_code"],
                            profile_hash=record["tenant_profile_hash"],
                            created_at=record["created_at"],
                        )
                    )
                elif (
                    tenant["tenant_code"] != record["tenant_code"]
                    or tenant["profile_hash"] != record["tenant_profile_hash"]
                ):
                    raise _conflict("Tenant numbering code is already bound")
                existing = session.execute(
                    select(EOS_NUMBER_ENTITY_TABLE).where(
                        EOS_NUMBER_ENTITY_TABLE.c.tenant_id == record["tenant_id"],
                        EOS_NUMBER_ENTITY_TABLE.c.company_id == record["company_id"],
                    )
                ).mappings().one_or_none()
                entity_record = _entity_record(record)
                if existing is not None:
                    if _entity_semantics(existing) == _entity_semantics(entity_record):
                        return _profile_projection(tenant or record, existing)
                    raise _conflict("LegalEntity numbering profile has different semantics")
                session.execute(EOS_NUMBER_ENTITY_TABLE.insert().values(**entity_record))
        except EosBusinessNumberError:
            raise
        except IntegrityError as exc:
            raise _conflict("Numbering code or LegalEntity profile already exists") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        return _profile_projection(record, entity_record)

    def issue(
        self,
        *,
        tenant_id: str,
        company_id: str,
        number_kind: str,
        issuance_key: str,
        semantic_hash: str,
        issued_at: datetime | None = None,
        fiscal_year: int | None = None,
    ) -> dict[str, Any]:
        try:
            with self._session_factory.begin() as session:
                return self.issue_in_session(
                    session,
                    tenant_id=tenant_id,
                    company_id=company_id,
                    number_kind=number_kind,
                    issuance_key=issuance_key,
                    semantic_hash=semantic_hash,
                    issued_at=issued_at,
                    fiscal_year=fiscal_year,
                )
        except EosBusinessNumberError:
            raise
        except IntegrityError as exc:
            raise _conflict("Business number identity or sequence already exists") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def issue_in_session(
        self,
        session: Session,
        *,
        tenant_id: str,
        company_id: str,
        number_kind: str,
        issuance_key: str,
        semantic_hash: str,
        issued_at: datetime | None = None,
        fiscal_year: int | None = None,
    ) -> dict[str, Any]:
        tenant_id = _scoped_id("tenant_id", tenant_id)
        company_id = _uuid_text("company_id", company_id)
        number_kind = _number_kind(number_kind)
        issuance_key = _scoped_id("issuance_key", issuance_key)
        semantic_hash = _hash_ref("semantic_hash", semantic_hash)
        instant = _instant(issued_at or self._clock())
        existing = session.execute(
            select(EOS_NUMBER_ISSUE_TABLE).where(
                EOS_NUMBER_ISSUE_TABLE.c.tenant_id == tenant_id,
                EOS_NUMBER_ISSUE_TABLE.c.company_id == company_id,
                EOS_NUMBER_ISSUE_TABLE.c.number_kind == number_kind,
                EOS_NUMBER_ISSUE_TABLE.c.issuance_key == issuance_key,
            )
        ).mappings().one_or_none()
        if existing is not None:
            if existing["semantic_hash"] != semantic_hash:
                raise _conflict("Business number replay has different semantics")
            return _issue_projection(existing)
        entity = session.execute(
            select(
                EOS_NUMBER_ENTITY_TABLE,
                EOS_NUMBER_TENANT_TABLE.c.tenant_code,
            )
            .join(
                EOS_NUMBER_TENANT_TABLE,
                EOS_NUMBER_TENANT_TABLE.c.tenant_id
                == EOS_NUMBER_ENTITY_TABLE.c.tenant_id,
            )
            .where(
                EOS_NUMBER_ENTITY_TABLE.c.tenant_id == tenant_id,
                EOS_NUMBER_ENTITY_TABLE.c.company_id == company_id,
            )
            .with_for_update()
        ).mappings().one_or_none()
        if entity is None:
            raise EosBusinessNumberError(
                "EOS_NUMBER_PROFILE_NOT_FOUND",
                "Business numbering profile was not found",
                status_code=409,
            )
        counter_year = _counter_year(
            number_kind=number_kind,
            business_timezone=str(entity["business_timezone"]),
            issued_at=instant,
            fiscal_year=fiscal_year,
        )
        counter = session.execute(
            select(EOS_NUMBER_COUNTER_TABLE)
            .where(
                EOS_NUMBER_COUNTER_TABLE.c.tenant_id == tenant_id,
                EOS_NUMBER_COUNTER_TABLE.c.company_id == company_id,
                EOS_NUMBER_COUNTER_TABLE.c.number_kind == number_kind,
                EOS_NUMBER_COUNTER_TABLE.c.counter_year == counter_year,
            )
            .with_for_update()
        ).mappings().one_or_none()
        if counter is None:
            serial = 1
            session.execute(
                EOS_NUMBER_COUNTER_TABLE.insert().values(
                    tenant_id=tenant_id,
                    company_id=company_id,
                    number_kind=number_kind,
                    counter_year=counter_year,
                    last_serial=serial,
                    version=1,
                    updated_at=instant,
                )
            )
        else:
            serial = int(counter["last_serial"]) + 1
            if serial > BUSINESS_NUMBER_SERIAL_MAX:
                raise EosBusinessNumberError(
                    "EOS_NUMBER_SEQUENCE_EXHAUSTED",
                    "Annual business number sequence is exhausted",
                    status_code=409,
                )
            session.execute(
                update(EOS_NUMBER_COUNTER_TABLE)
                .where(
                    EOS_NUMBER_COUNTER_TABLE.c.tenant_id == tenant_id,
                    EOS_NUMBER_COUNTER_TABLE.c.company_id == company_id,
                    EOS_NUMBER_COUNTER_TABLE.c.number_kind == number_kind,
                    EOS_NUMBER_COUNTER_TABLE.c.counter_year == counter_year,
                    EOS_NUMBER_COUNTER_TABLE.c.version == counter["version"],
                )
                .values(
                    last_serial=serial,
                    version=int(counter["version"]) + 1,
                    updated_at=instant,
                )
            )
        business_number = format_business_number(
            tenant_code=str(entity["tenant_code"]),
            entity_code=str(entity["entity_code"]),
            number_kind=number_kind,
            counter_year=counter_year,
            serial=serial,
        )
        record = {
            "tenant_id": tenant_id,
            "company_id": company_id,
            "number_kind": number_kind,
            "issuance_key": issuance_key,
            "semantic_hash": semantic_hash,
            "counter_year": counter_year,
            "serial": serial,
            "business_number": business_number,
            "issued_at": instant,
        }
        session.execute(EOS_NUMBER_ISSUE_TABLE.insert().values(**record))
        return _issue_projection(record)


def format_business_number(
    *,
    tenant_code: str,
    entity_code: str,
    number_kind: str,
    counter_year: int,
    serial: int,
) -> str:
    tenant = _numbering_code("tenant_code", tenant_code)
    entity = _numbering_code("entity_code", entity_code)
    kind = _number_kind(number_kind)
    year = _year("counter_year", counter_year)
    serial_value = _serial(serial)
    value = (
        f"{tenant}-{entity}-{BUSINESS_NUMBER_MARKERS[kind]}-"
        f"{year:04d}-{serial_value:06d}"
    )
    if _BUSINESS_NUMBER.fullmatch(value) is None:  # pragma: no cover - invariant
        raise _invalid("generated business number is invalid")
    return value


def _profile_record(
    value: BusinessNumberProfileInput, created_at: datetime
) -> dict[str, Any]:
    tenant_id = _scoped_id("tenant_id", value.tenant_id)
    company_id = _uuid_text("company_id", value.company_id)
    tenant_code = _numbering_code("tenant_code", value.tenant_code)
    entity_code = _numbering_code("entity_code", value.entity_code)
    timezone = _timezone(value.business_timezone)
    instant = _instant(created_at)
    tenant_profile_hash = semantic_sha256_hash_ref(
        {
            "domain": "EOS-NUMBER-TENANT-V1",
            "tenant_id": tenant_id,
            "tenant_code": tenant_code,
        }
    )
    profile_hash = semantic_sha256_hash_ref(
        {
            "domain": "EOS-NUMBER-ENTITY-V1",
            "tenant_id": tenant_id,
            "company_id": company_id,
            "tenant_code": tenant_code,
            "entity_code": entity_code,
            "business_timezone": timezone,
        }
    )
    return {
        "tenant_id": tenant_id,
        "company_id": company_id,
        "tenant_code": tenant_code,
        "entity_code": entity_code,
        "business_timezone": timezone,
        "tenant_profile_hash": tenant_profile_hash,
        "profile_hash": profile_hash,
        "created_at": instant,
    }


def _entity_record(record: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: record[key]
        for key in (
            "tenant_id",
            "company_id",
            "entity_code",
            "business_timezone",
            "profile_hash",
            "created_at",
        )
    }


def _entity_semantics(record: Mapping[str, Any]) -> tuple[object, ...]:
    return tuple(
        record[key]
        for key in ("tenant_id", "company_id", "entity_code", "business_timezone")
    )


def _profile_projection(
    tenant: Mapping[str, Any], entity: Mapping[str, Any]
) -> dict[str, Any]:
    return {
        "schema_version": BUSINESS_NUMBER_SCHEMA,
        "tenant_id": str(entity["tenant_id"]),
        "company_id": str(entity["company_id"]),
        "tenant_code": str(tenant["tenant_code"]),
        "entity_code": str(entity["entity_code"]),
        "business_timezone": str(entity["business_timezone"]),
        "profile_hash": str(entity["profile_hash"]),
    }


def _issue_projection(record: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": BUSINESS_NUMBER_SCHEMA,
        "tenant_id": str(record["tenant_id"]),
        "company_id": str(record["company_id"]),
        "number_kind": str(record["number_kind"]),
        "year_basis": BUSINESS_NUMBER_YEAR_BASIS[str(record["number_kind"])],
        "counter_year": int(record["counter_year"]),
        "serial": int(record["serial"]),
        "business_number": str(record["business_number"]),
        "semantic_hash": str(record["semantic_hash"]),
        "issued_at": _stored_instant(record["issued_at"]).isoformat(),
    }


def _counter_year(
    *,
    number_kind: str,
    business_timezone: str,
    issued_at: datetime,
    fiscal_year: int | None,
) -> int:
    if number_kind == "POSTED_JOURNAL":
        if fiscal_year is None:
            raise _invalid("fiscal_year is required for PostedJournal numbers")
        return _year("fiscal_year", fiscal_year)
    if fiscal_year is not None:
        raise _invalid("fiscal_year is only valid for PostedJournal numbers")
    return issued_at.astimezone(ZoneInfo(business_timezone)).year


def _numbering_code(field_name: str, value: object) -> str:
    normalized = str(value).strip().upper() if value is not None else ""
    if _NUMBERING_CODE.fullmatch(normalized) is None:
        raise _invalid(f"{field_name} must be four uppercase letters or digits")
    return normalized


def _number_kind(value: object) -> str:
    normalized = str(value).strip().upper() if value is not None else ""
    if normalized not in BUSINESS_NUMBER_KINDS:
        raise _invalid("number_kind is invalid")
    return normalized


def _year(field_name: str, value: object) -> int:
    if isinstance(value, bool):
        raise _invalid(f"{field_name} must be a four-digit year")
    try:
        normalized = int(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(f"{field_name} must be a four-digit year") from exc
    if normalized < 2000 or normalized > 9999 or str(normalized) != str(value):
        raise _invalid(f"{field_name} must be a four-digit year")
    return normalized


def _serial(value: object) -> int:
    if isinstance(value, bool):
        raise _invalid("serial must be between 1 and 999999")
    try:
        normalized = int(value)
    except (TypeError, ValueError) as exc:
        raise _invalid("serial must be between 1 and 999999") from exc
    if (
        normalized < 1
        or normalized > BUSINESS_NUMBER_SERIAL_MAX
        or str(normalized) != str(value)
    ):
        raise _invalid("serial must be between 1 and 999999")
    return normalized


def _scoped_id(field_name: str, value: object) -> str:
    normalized = value.strip() if isinstance(value, str) else ""
    if _SCOPED_ID.fullmatch(normalized) is None:
        raise _invalid(f"{field_name} has invalid stable-reference syntax")
    return normalized


def _uuid_text(field_name: str, value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _invalid(f"{field_name} must be a UUID") from exc


def _hash_ref(field_name: str, value: object) -> str:
    try:
        return validate_hash_ref(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(f"{field_name} must be a sha256 reference") from exc


def _timezone(value: object) -> str:
    normalized = str(value).strip() if value is not None else ""
    try:
        ZoneInfo(normalized)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise _invalid("business_timezone is invalid") from exc
    return normalized


def _instant(value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("issued_at must be a timezone-aware datetime")
    return value.astimezone(UTC)


def _stored_instant(value: object) -> datetime:
    if not isinstance(value, datetime):
        raise _invalid("stored issued_at must be a datetime")
    return (value if value.tzinfo is not None else value.replace(tzinfo=UTC)).astimezone(
        UTC
    )


def _invalid(detail: str) -> EosBusinessNumberError:
    return EosBusinessNumberError(
        "EOS_BUSINESS_NUMBER_INVALID", detail, status_code=422
    )


def _conflict(detail: str) -> EosBusinessNumberError:
    return EosBusinessNumberError(
        "EOS_BUSINESS_NUMBER_CONFLICT", detail, status_code=409
    )


def _unavailable() -> EosBusinessNumberError:
    return EosBusinessNumberError(
        "EOS_BUSINESS_NUMBER_UNAVAILABLE",
        "Business number persistence is unavailable",
        status_code=503,
        retryable=True,
    )


__all__ = (
    "BUSINESS_NUMBER_KINDS",
    "BUSINESS_NUMBER_MARKERS",
    "BUSINESS_NUMBER_SCHEMA",
    "BUSINESS_NUMBER_SERIAL_MAX",
    "BUSINESS_NUMBER_YEAR_BASIS",
    "EOS_NUMBER_COUNTER_TABLE",
    "EOS_NUMBER_ENTITY_TABLE",
    "EOS_NUMBER_ISSUE_TABLE",
    "EOS_NUMBER_TENANT_TABLE",
    "BusinessNumberProfileInput",
    "EosBusinessNumberError",
    "EosBusinessNumberService",
    "format_business_number",
)
