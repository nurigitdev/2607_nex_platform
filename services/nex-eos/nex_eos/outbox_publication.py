from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from nex_runtime.hr_effect_contracts import HR_EFFECT_EVENT_TYPE
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref
from sqlalchemy import Select, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .business_transactions import EOS_OUTBOX_TABLE
from .project_entitlement_events import PROJECT_ENTITLEMENT_EVENT_TYPE
from .project_lifecycle_events import PROJECT_LIFECYCLE_EVENT_TYPE
from .projects import EOS_PROJECT_TABLE

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")

Clock = Callable[[], datetime]


class EosOutboxPublicationError(RuntimeError):
    def __init__(self, error_code: str, detail: str, *, retryable: bool) -> None:
        self.error_code = error_code
        self.detail = detail
        self.retryable = retryable
        super().__init__(detail)


@dataclass(frozen=True)
class EosOutboxEvent:
    outbox_id: str
    tenant_id: str
    event_id: str
    business_operation_id: str
    event_type: str
    event_payload: dict[str, object]
    event_payload_hash: str


@dataclass(frozen=True)
class EosOutboxPublishReceipt:
    event_id: str
    event_payload_hash: str
    receipt_ref: str


@dataclass(frozen=True)
class EosOutboxPublicationResult:
    outbox_id: str
    event_id: str
    event_payload_hash: str
    delivery_state: str
    attempt_count: int
    retry_required: bool
    receipt_ref: str | None
    error_code: str | None


class EosOutboxTransport(Protocol):
    def publish(self, event: EosOutboxEvent) -> EosOutboxPublishReceipt: ...


class SqlAlchemyEosOutboxPublisher:
    """Publish one pending event while keeping business execution out of retry."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        clock: Clock | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock or (lambda: datetime.now(UTC))

    def publish_next(
        self,
        transport: EosOutboxTransport,
        *,
        tenant_id: str | None = None,
    ) -> EosOutboxPublicationResult | None:
        publish = getattr(transport, "publish", None)
        if not callable(publish):
            raise _invalid("EOS outbox transport must expose publish().")
        normalized_tenant = _optional_tenant(tenant_id)
        session = self._session_factory()
        try:
            with session.begin():
                observed_clock = self._clock()
                row = (
                    session.execute(
                        _claim_statement(
                            session, tenant_id=normalized_tenant, at=observed_clock
                        )
                    )
                    .mappings()
                    .first()
                )
                if row is None:
                    return None
                attempted_at = _aware_datetime(observed_clock)
                attempt_count = _attempt_count(row["attempt_count"]) + 1
                try:
                    event = _event_from_row(row)
                except EosOutboxPublicationError as exc:
                    if row["event_type"] != HR_EFFECT_EVENT_TYPE:
                        raise
                    event = EosOutboxEvent(
                        str(row["outbox_id"]),
                        str(row["tenant_id"]),
                        str(row["event_id"]),
                        str(row["business_operation_id"]),
                        HR_EFFECT_EVENT_TYPE,
                        {},
                        str(row["event_payload_hash"]),
                    )
                    return _record_failure(
                        session,
                        event,
                        attempt_count,
                        attempted_at,
                        exc.error_code,
                        False,
                    )
                try:
                    receipt = publish(event)
                except EosOutboxPublicationError as exc:
                    if event.event_type == HR_EFFECT_EVENT_TYPE:
                        return _record_failure(
                            session,
                            event,
                            attempt_count,
                            attempted_at,
                            exc.error_code,
                            exc.retryable,
                        )
                    _record_attempt(
                        session,
                        event,
                        attempt_count=attempt_count,
                        attempted_at=attempted_at,
                        published_at=None,
                    )
                    if not exc.retryable:
                        _record_project_authorization_failure(session, event)
                    return _result(
                        event,
                        delivery_state="PENDING",
                        attempt_count=attempt_count,
                        retry_required=exc.retryable,
                        receipt_ref=None,
                        error_code=exc.error_code,
                    )
                except (OSError, RuntimeError):
                    if event.event_type == HR_EFFECT_EVENT_TYPE:
                        return _record_failure(
                            session,
                            event,
                            attempt_count,
                            attempted_at,
                            "EOS_OUTBOX_ACK_UNCONFIRMED",
                            True,
                        )
                    _record_attempt(
                        session,
                        event,
                        attempt_count=attempt_count,
                        attempted_at=attempted_at,
                        published_at=None,
                    )
                    return _result(
                        event,
                        delivery_state="PENDING",
                        attempt_count=attempt_count,
                        retry_required=True,
                        receipt_ref=None,
                        error_code="EOS_OUTBOX_ACK_UNCONFIRMED",
                    )
                try:
                    normalized_receipt = _receipt(receipt, event)
                except EosOutboxPublicationError:
                    if event.event_type == HR_EFFECT_EVENT_TYPE:
                        return _record_failure(
                            session,
                            event,
                            attempt_count,
                            attempted_at,
                            "EOS_OUTBOX_ACK_UNCONFIRMED",
                            True,
                        )
                    _record_attempt(
                        session,
                        event,
                        attempt_count=attempt_count,
                        attempted_at=attempted_at,
                        published_at=None,
                    )
                    return _result(
                        event,
                        delivery_state="PENDING",
                        attempt_count=attempt_count,
                        retry_required=True,
                        receipt_ref=None,
                        error_code="EOS_OUTBOX_ACK_UNCONFIRMED",
                    )
                _record_attempt(
                    session,
                    event,
                    attempt_count=attempt_count,
                    attempted_at=attempted_at,
                    published_at=attempted_at,
                )
                _record_project_agent_sync(session, event)
                _record_project_authorization_sync(session, event)
                return _result(
                    event,
                    delivery_state="PUBLISHED",
                    attempt_count=attempt_count,
                    retry_required=False,
                    receipt_ref=normalized_receipt.receipt_ref,
                    error_code=None,
                )
        except EosOutboxPublicationError:
            raise
        except (TypeError, ValueError) as exc:
            raise _invalid("EOS outbox persisted event is malformed.") from exc
        except SQLAlchemyError as exc:
            raise EosOutboxPublicationError(
                "EOS_OUTBOX_PERSISTENCE_UNAVAILABLE",
                "EOS outbox publication state is unavailable.",
                retryable=True,
            ) from exc
        finally:
            session.close()


def _claim_statement(
    session: Session,
    *,
    tenant_id: str | None,
    at: datetime | None = None,
) -> Select[tuple[object, ...]]:
    statement = (
        select(EOS_OUTBOX_TABLE)
        .where(EOS_OUTBOX_TABLE.c.delivery_state == "PENDING")
        .where(
            or_(
                EOS_OUTBOX_TABLE.c.next_attempt_at.is_(None),
                EOS_OUTBOX_TABLE.c.next_attempt_at <= (at or datetime.now(UTC)),
            )
        )
        .order_by(EOS_OUTBOX_TABLE.c.created_at, EOS_OUTBOX_TABLE.c.outbox_id)
        .limit(1)
    )
    if tenant_id is not None:
        statement = statement.where(EOS_OUTBOX_TABLE.c.tenant_id == tenant_id)
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        statement = statement.with_for_update(skip_locked=True)
    return statement


def _record_failure(session, event, attempts, now, error_code, retryable):
    recovery = session.scalar(select(EOS_OUTBOX_TABLE.c.recovery_history).where(EOS_OUTBOX_TABLE.c.outbox_id == event.outbox_id, EOS_OUTBOX_TABLE.c.tenant_id == event.tenant_id))
    blocked = not retryable or attempts >= 5 or bool(recovery)
    state = "BLOCKED" if blocked else "PENDING"
    result = session.execute(
        EOS_OUTBOX_TABLE.update()
        .where(
            EOS_OUTBOX_TABLE.c.outbox_id == event.outbox_id,
            EOS_OUTBOX_TABLE.c.tenant_id == event.tenant_id,
            EOS_OUTBOX_TABLE.c.delivery_state == "PENDING",
        )
        .values(
            delivery_state=state,
            attempt_count=attempts,
            updated_at=now,
            last_error_code=error_code,
            next_attempt_at=None
            if blocked
            else now + timedelta(seconds=min(300, 2**attempts)),
            blocked_at=now if blocked else None,
        )
    )
    if int(result.rowcount or 0) != 1:
        raise EosOutboxPublicationError(
            "EOS_OUTBOX_CLAIM_CONFLICT", "Outbox delivery claim changed", retryable=True
        )
    return _result(
        event,
        delivery_state=state,
        attempt_count=attempts,
        retry_required=not blocked,
        receipt_ref=None,
        error_code=error_code,
    )


def _event_from_row(row: object) -> EosOutboxEvent:
    try:
        values = dict(row)  # type: ignore[arg-type]
        payload = values["event_payload"]
        if not isinstance(payload, dict):
            raise TypeError
        payload_hash = validate_hash_ref(values["event_payload_hash"])
        if semantic_sha256_hash_ref(payload) != payload_hash:
            raise ValueError
        return EosOutboxEvent(
            outbox_id=_uuid("outbox_id", values["outbox_id"]),
            tenant_id=_tenant(values["tenant_id"]),
            event_id=_uuid("event_id", values["event_id"]),
            business_operation_id=_uuid(
                "business_operation_id", values["business_operation_id"]
            ),
            event_type=_event_type(values["event_type"]),
            event_payload=dict(payload),
            event_payload_hash=payload_hash,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise _invalid("EOS outbox event is malformed or has drifted.") from exc


def _receipt(
    value: object,
    event: EosOutboxEvent,
) -> EosOutboxPublishReceipt:
    if not isinstance(value, EosOutboxPublishReceipt):
        raise _invalid("EOS outbox transport receipt is invalid.")
    if _uuid("receipt event_id", value.event_id) != event.event_id:
        raise _invalid("EOS outbox transport receipt event binding is invalid.")
    try:
        payload_hash = validate_hash_ref(value.event_payload_hash)
    except ValueError as exc:
        raise _invalid("EOS outbox transport receipt hash is invalid.") from exc
    if payload_hash != event.event_payload_hash:
        raise _invalid("EOS outbox transport receipt hash binding is invalid.")
    if (
        not isinstance(value.receipt_ref, str)
        or not 1 <= len(value.receipt_ref) <= 512
        or value.receipt_ref.strip() != value.receipt_ref
        or not value.receipt_ref.isprintable()
    ):
        raise _invalid("EOS outbox transport receipt reference is invalid.")
    return EosOutboxPublishReceipt(
        event_id=event.event_id,
        event_payload_hash=payload_hash,
        receipt_ref=value.receipt_ref,
    )


def _record_attempt(
    session: Session,
    event: EosOutboxEvent,
    *,
    attempt_count: int,
    attempted_at: datetime,
    published_at: datetime | None,
) -> None:
    delivery_state = "PUBLISHED" if published_at is not None else "PENDING"
    result = session.execute(
        EOS_OUTBOX_TABLE.update()
        .where(
            EOS_OUTBOX_TABLE.c.outbox_id == event.outbox_id,
            EOS_OUTBOX_TABLE.c.tenant_id == event.tenant_id,
            EOS_OUTBOX_TABLE.c.delivery_state == "PENDING",
        )
        .values(
            delivery_state=delivery_state,
            attempt_count=attempt_count,
            updated_at=attempted_at,
            published_at=published_at,
            next_attempt_at=None,
            last_error_code=None,
            blocked_at=None,
        )
    )
    if int(result.rowcount or 0) != 1:
        raise EosOutboxPublicationError(
            "EOS_OUTBOX_CLAIM_CONFLICT",
            "EOS outbox publication claim changed before completion.",
            retryable=True,
        )


def _record_project_agent_sync(session: Session, event: EosOutboxEvent) -> None:
    if event.event_type != PROJECT_LIFECYCLE_EVENT_TYPE:
        return
    payload = event.event_payload
    try:
        project_id = _uuid("project_id", payload["project_id"])
        project_version = _project_version(payload["project_version"])
        project_state = _project_state(payload["current_state"])
    except (KeyError, TypeError, ValueError) as exc:
        raise _invalid("Project lifecycle outbox payload is malformed.") from exc
    result = session.execute(
        EOS_PROJECT_TABLE.update()
        .where(
            EOS_PROJECT_TABLE.c.tenant_id == event.tenant_id,
            EOS_PROJECT_TABLE.c.project_id == project_id,
            EOS_PROJECT_TABLE.c.version == project_version,
            EOS_PROJECT_TABLE.c.status == project_state,
            EOS_PROJECT_TABLE.c.agent_sync_state == "PENDING",
        )
        .values(agent_sync_state="IN_SYNC")
    )
    if int(result.rowcount or 0) != 1:
        raise EosOutboxPublicationError(
            "EOS_PROJECT_AGENT_SYNC_CONFLICT",
            "Project state changed before Project Agent acknowledgement.",
            retryable=True,
        )


def _record_project_authorization_sync(session: Session, event: EosOutboxEvent) -> None:
    if event.event_type != PROJECT_ENTITLEMENT_EVENT_TYPE:
        return
    project_id, source_version = _project_entitlement_identity(event)
    result = session.execute(
        EOS_PROJECT_TABLE.update()
        .where(
            EOS_PROJECT_TABLE.c.tenant_id == event.tenant_id,
            EOS_PROJECT_TABLE.c.project_id == project_id,
            EOS_PROJECT_TABLE.c.authorization_version == source_version,
            EOS_PROJECT_TABLE.c.authorization_sync_state.in_(("PENDING", "FAILED")),
        )
        .values(authorization_sync_state="IN_SYNC")
    )
    if int(result.rowcount or 0) != 1:
        current = (
            session.execute(
                select(
                    EOS_PROJECT_TABLE.c.authorization_version,
                    EOS_PROJECT_TABLE.c.authorization_sync_state,
                ).where(
                    EOS_PROJECT_TABLE.c.tenant_id == event.tenant_id,
                    EOS_PROJECT_TABLE.c.project_id == project_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if current is not None and (
            int(current["authorization_version"]) > source_version
            or (
                int(current["authorization_version"]) == source_version
                and current["authorization_sync_state"] == "IN_SYNC"
            )
        ):
            return
        raise EosOutboxPublicationError(
            "EOS_PROJECT_AUTHORIZATION_SYNC_CONFLICT",
            "Project state changed before OA authorization acknowledgement.",
            retryable=True,
        )


def _record_project_authorization_failure(
    session: Session, event: EosOutboxEvent
) -> None:
    if event.event_type != PROJECT_ENTITLEMENT_EVENT_TYPE:
        return
    project_id, source_version = _project_entitlement_identity(event)
    session.execute(
        EOS_PROJECT_TABLE.update()
        .where(
            EOS_PROJECT_TABLE.c.tenant_id == event.tenant_id,
            EOS_PROJECT_TABLE.c.project_id == project_id,
            EOS_PROJECT_TABLE.c.authorization_version == source_version,
            EOS_PROJECT_TABLE.c.authorization_sync_state == "PENDING",
        )
        .values(authorization_sync_state="FAILED")
    )


def _project_entitlement_identity(event: EosOutboxEvent) -> tuple[str, int]:
    try:
        project_id = _uuid("project_id", event.event_payload["project_id"])
        source_version = _project_version(event.event_payload["source_version"])
    except (KeyError, TypeError, ValueError) as exc:
        raise _invalid("Project entitlement outbox payload is malformed.") from exc
    return project_id, source_version


def _result(
    event: EosOutboxEvent,
    *,
    delivery_state: str,
    attempt_count: int,
    retry_required: bool,
    receipt_ref: str | None,
    error_code: str | None,
) -> EosOutboxPublicationResult:
    return EosOutboxPublicationResult(
        outbox_id=event.outbox_id,
        event_id=event.event_id,
        event_payload_hash=event.event_payload_hash,
        delivery_state=delivery_state,
        attempt_count=attempt_count,
        retry_required=retry_required,
        receipt_ref=receipt_ref,
        error_code=error_code,
    )


def _optional_tenant(value: object) -> str | None:
    return None if value is None else _tenant(value)


def _tenant(value: object) -> str:
    if not isinstance(value, str) or _SCOPED_ID.fullmatch(value) is None:
        raise _invalid("tenant_id has an invalid format.")
    return value


def _event_type(value: object) -> str:
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 128
        or value.strip() != value
        or not value.isprintable()
    ):
        raise _invalid("event_type has an invalid format.")
    return value


def _uuid(field_name: str, value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise _invalid(f"{field_name} must be a UUID.") from exc


def _attempt_count(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _invalid("EOS outbox attempt_count is invalid.")
    return value


def _project_version(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _invalid("Project lifecycle version is invalid.")
    return value


def _project_state(value: object) -> str:
    if value not in {"ACTIVE", "INACTIVE", "CLOSING", "CLOSED"}:
        raise _invalid("Project lifecycle state is invalid.")
    return str(value)


def _aware_datetime(value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("EOS outbox clock must return a timezone-aware datetime.")
    return value


def _invalid(detail: str) -> EosOutboxPublicationError:
    return EosOutboxPublicationError(
        "EOS_OUTBOX_PUBLICATION_INVALID",
        detail,
        retryable=False,
    )
