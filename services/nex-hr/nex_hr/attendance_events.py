from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Callable, Protocol
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

ATTENDANCE_SOURCE_WRITE_SCOPE = "hr:attendance-source:write"
ATTENDANCE_EVENT_INGEST_SCOPE = "hr:attendance-event:ingest"
ATTENDANCE_EVENT_READ_SCOPE = "hr:attendance-event:read"
EVENT_TYPES = frozenset({"ACCESS_IN", "ACCESS_OUT"})
MAX_FUTURE_SKEW = timedelta(minutes=5)
LATE_AFTER = timedelta(hours=24)


class AttendanceEventError(ValueError):
    def __init__(self, code: str, detail: str, status_code: int = 422) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status_code = status_code


class AttendanceEventStore(Protocol):
    def put_source(self, value: dict[str, Any]) -> dict[str, Any]: ...
    def get_source_operation(self, operation_id: str) -> dict[str, Any] | None: ...
    def get_source(self, tenant_id: str, source_id: str) -> dict[str, Any] | None: ...
    def put_mapping(self, value: dict[str, Any]) -> dict[str, Any]: ...
    def get_mapping_operation(self, operation_id: str) -> dict[str, Any] | None: ...
    def resolve_employee(self, tenant_id: str, source_id: str, external_subject_ref: str, occurred_at: datetime) -> str | None: ...
    def get_event(self, tenant_id: str, source_id: str, source_event_id: str) -> dict[str, Any] | None: ...
    def latest_occurred_at(self, tenant_id: str, source_id: str, employee_ref: str) -> datetime | None: ...
    def put_event(self, value: dict[str, Any]) -> dict[str, Any]: ...
    def put_quarantine(self, value: dict[str, Any]) -> dict[str, Any]: ...
    def list_events(self, tenant_id: str, employee_ref: str, start_at: datetime, end_at: datetime) -> list[dict[str, Any]]: ...


@dataclass
class AttendanceEventService:
    store: AttendanceEventStore
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def register_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        value = _source(payload, self.clock())
        existing = self.store.get_source_operation(value["operation_id"])
        if existing is not None:
            return _replay(existing, value["semantic_hash"], "ATTENDANCE_SOURCE_OPERATION_CONFLICT")
        try:
            return self.store.put_source(value)
        except AttendanceEventError as exc:
            existing = self.store.get_source_operation(value["operation_id"])
            if exc.status_code == 409 and existing is not None:
                return _replay(existing, value["semantic_hash"], "ATTENDANCE_SOURCE_OPERATION_CONFLICT")
            raise

    def map_identity(self, payload: dict[str, Any]) -> dict[str, Any]:
        value = _mapping(payload, self.clock())
        source = self.store.get_source(value["tenant_id"], value["source_id"])
        if source is None or source["company_id"] != value["company_id"]:
            raise AttendanceEventError("ATTENDANCE_SOURCE_NOT_FOUND", "attendance source is outside authority", 404)
        existing = self.store.get_mapping_operation(value["operation_id"])
        if existing is not None:
            return _replay(existing, value["semantic_hash"], "ATTENDANCE_IDENTITY_OPERATION_CONFLICT")
        try:
            return self.store.put_mapping(value)
        except AttendanceEventError as exc:
            existing = self.store.get_mapping_operation(value["operation_id"])
            if exc.status_code == 409 and existing is not None:
                return _replay(existing, value["semantic_hash"], "ATTENDANCE_IDENTITY_OPERATION_CONFLICT")
            raise

    def ingest(self, payload: dict[str, Any], *, caller_service_id: str) -> dict[str, Any]:
        now = self.clock()
        identity = _event_identity(payload)
        digest = semantic_sha256_hash_ref({"domain": "nex.hr.attendance-event-payload.v1", "payload": payload})
        source = self.store.get_source(identity["tenant_id"], identity["source_id"])
        if source is None or source["status"] != "ACTIVE":
            return self._quarantine(identity, digest, "SOURCE_UNAVAILABLE", caller_service_id, now)
        if source["caller_service_id"] != caller_service_id:
            return self._quarantine(identity, digest, "SOURCE_CALLER_MISMATCH", caller_service_id, now)
        try:
            event_type = _choice(payload.get("event_type"), "event_type", EVENT_TYPES)
            occurred_at = _instant(payload.get("occurred_at"), "occurred_at")
            source_digest = _hash_ref(payload.get("source_digest"), "source_digest")
        except AttendanceEventError as exc:
            return self._quarantine(identity, digest, exc.code, caller_service_id, now)
        if occurred_at > now + MAX_FUTURE_SKEW:
            return self._quarantine(identity, digest, "EVENT_TIME_IN_FUTURE", caller_service_id, now)
        employee_ref = self.store.resolve_employee(identity["tenant_id"], identity["source_id"], _identity(payload.get("external_subject_ref"), "external_subject_ref"), occurred_at)
        if employee_ref is None:
            return self._quarantine(identity, digest, "EMPLOYEE_MAPPING_NOT_FOUND", caller_service_id, now)
        semantics = {**identity, "company_id": source["company_id"], "employee_ref": employee_ref, "event_type": event_type, "site_ref": _optional_identity(payload.get("site_ref"), "site_ref") or source.get("site_ref"), "occurred_at": occurred_at, "source_digest": source_digest}
        semantic_hash = semantic_sha256_hash_ref({"domain": "nex.hr.attendance-event.v1", **_jsonable(semantics)})
        existing = self.store.get_event(identity["tenant_id"], identity["source_id"], identity["source_event_id"])
        if existing is not None:
            if existing["semantic_hash"] == semantic_hash:
                return {**existing, "admission_state": "ADMITTED", "replayed": True}
            self._quarantine(identity, digest, "EVENT_SEMANTIC_REPLAY_CONFLICT", caller_service_id, now, existing_event_id=existing["event_id"])
            raise AttendanceEventError("EVENT_SEMANTIC_REPLAY_CONFLICT", "source event identity was reused with different semantics", 409)
        latest = self.store.latest_occurred_at(identity["tenant_id"], identity["source_id"], employee_ref)
        event = {**semantics, "event_id": str(uuid4()), "received_at": now, "semantic_hash": semantic_hash, "is_late": now - occurred_at > LATE_AFTER, "is_out_of_order": latest is not None and occurred_at < latest}
        return {**self.store.put_event(event), "admission_state": "ADMITTED", "replayed": False}

    def list_employee_events(self, *, tenant_id: str, employee_ref: str, start_at: str, end_at: str) -> list[dict[str, Any]]:
        start = _instant(start_at, "start_at")
        end = _instant(end_at, "end_at")
        if end <= start:
            raise AttendanceEventError("ATTENDANCE_EVENT_RANGE_INVALID", "end_at must follow start_at")
        return self.store.list_events(_identity(tenant_id, "tenant_id"), _identity(employee_ref, "employee_ref"), start, end)

    def _quarantine(self, identity: dict[str, str], digest: str, reason: str, caller: str, observed_at: datetime, *, existing_event_id: str | None = None) -> dict[str, Any]:
        record = {"quarantine_id": str(uuid4()), **identity, "company_id": None, "reason_code": reason, "payload_digest": digest, "existing_event_id": existing_event_id, "observed_at": observed_at, "caller_service_id": caller}
        return {**self.store.put_quarantine(record), "admission_state": "QUARANTINED"}


class InMemoryAttendanceEventStore:
    def __init__(self) -> None:
        self.sources: list[dict[str, Any]] = []
        self.mappings: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.quarantine: list[dict[str, Any]] = []

    def put_source(self, value): self.sources.append(deepcopy(value)); return {**deepcopy(value), "replayed": False}
    def get_source_operation(self, operation_id): return _find(self.sources, "operation_id", operation_id)
    def get_source(self, tenant_id, source_id): return next((deepcopy(v) for v in self.sources if v["tenant_id"] == tenant_id and v["source_id"] == source_id), None)
    def put_mapping(self, value): self.mappings.append(deepcopy(value)); return {**deepcopy(value), "replayed": False}
    def get_mapping_operation(self, operation_id): return _find(self.mappings, "operation_id", operation_id)
    def resolve_employee(self, tenant_id, source_id, external_subject_ref, occurred_at):
        candidates = [v for v in self.mappings if v["tenant_id"] == tenant_id and v["source_id"] == source_id and v["external_subject_ref"] == external_subject_ref and v["effective_from"] <= occurred_at and (v["effective_until"] is None or occurred_at < v["effective_until"])]
        return max(candidates, key=lambda v: v["effective_from"])["employee_ref"] if candidates else None
    def get_event(self, tenant_id, source_id, source_event_id): return next((deepcopy(v) for v in self.events if (v["tenant_id"], v["source_id"], v["source_event_id"]) == (tenant_id, source_id, source_event_id)), None)
    def latest_occurred_at(self, tenant_id, source_id, employee_ref):
        values = [v["occurred_at"] for v in self.events if (v["tenant_id"], v["source_id"], v["employee_ref"]) == (tenant_id, source_id, employee_ref)]
        return max(values) if values else None
    def put_event(self, value): self.events.append(deepcopy(value)); return deepcopy(value)
    def put_quarantine(self, value): self.quarantine.append(deepcopy(value)); return deepcopy(value)
    def list_events(self, tenant_id, employee_ref, start_at, end_at):
        return [
            {key: deepcopy(item) for key, item in value.items() if key != "source_digest"}
            for value in self.events
            if value["tenant_id"] == tenant_id
            and value["employee_ref"] == employee_ref
            and start_at <= value["occurred_at"] < end_at
        ]


class SqlAlchemyAttendanceEventStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def put_source(self, value: dict[str, Any]) -> dict[str, Any]:
        self._insert(
            """INSERT INTO hr_attendance_source
               (source_id, operation_id, tenant_id, company_id, source_system,
                caller_service_id, site_ref, timezone_name, status, authority_ref,
                semantic_hash, registered_at)
               VALUES (:source_id, :operation_id, :tenant_id, :company_id,
                :source_system, :caller_service_id, :site_ref, :timezone_name,
                :status, :authority_ref, :semantic_hash, :registered_at)""",
            value,
            "ATTENDANCE_SOURCE_CONFLICT",
        )
        return {**value, "replayed": False}

    def get_source_operation(self, operation_id: str) -> dict[str, Any] | None:
        return self._one(
            "SELECT * FROM hr_attendance_source WHERE operation_id = :value",
            {"value": operation_id},
        )

    def get_source(self, tenant_id: str, source_id: str) -> dict[str, Any] | None:
        return self._one(
            """SELECT * FROM hr_attendance_source
               WHERE tenant_id = :tenant_id AND source_id = :source_id""",
            {"tenant_id": tenant_id, "source_id": source_id},
        )

    def put_mapping(self, value: dict[str, Any]) -> dict[str, Any]:
        self._insert(
            """INSERT INTO hr_attendance_identity_mapping
               (mapping_id, operation_id, tenant_id, company_id, source_id,
                external_subject_ref, employee_ref, effective_from,
                effective_until, authority_ref, semantic_hash, mapped_at)
               VALUES (:mapping_id, :operation_id, :tenant_id, :company_id,
                :source_id, :external_subject_ref, :employee_ref,
                :effective_from, :effective_until, :authority_ref,
                :semantic_hash, :mapped_at)""",
            value,
            "ATTENDANCE_IDENTITY_CONFLICT",
        )
        return {**value, "replayed": False}

    def get_mapping_operation(self, operation_id: str) -> dict[str, Any] | None:
        return self._one(
            """SELECT * FROM hr_attendance_identity_mapping
               WHERE operation_id = :value""",
            {"value": operation_id},
        )

    def resolve_employee(
        self,
        tenant_id: str,
        source_id: str,
        external_subject_ref: str,
        occurred_at: datetime,
    ) -> str | None:
        row = self._one(
            """SELECT employee_ref FROM hr_attendance_identity_mapping
               WHERE tenant_id = :tenant_id AND source_id = :source_id
                 AND external_subject_ref = :external_subject_ref
                 AND effective_from <= :occurred_at
                 AND (effective_until IS NULL OR effective_until > :occurred_at)
               ORDER BY effective_from DESC LIMIT 1""",
            {
                "tenant_id": tenant_id,
                "source_id": source_id,
                "external_subject_ref": external_subject_ref,
                "occurred_at": occurred_at,
            },
        )
        return str(row["employee_ref"]) if row is not None else None

    def get_event(
        self, tenant_id: str, source_id: str, source_event_id: str
    ) -> dict[str, Any] | None:
        return self._one(
            """SELECT * FROM hr_attendance_event
               WHERE tenant_id = :tenant_id AND source_id = :source_id
                 AND source_event_id = :source_event_id""",
            {
                "tenant_id": tenant_id,
                "source_id": source_id,
                "source_event_id": source_event_id,
            },
        )

    def latest_occurred_at(
        self, tenant_id: str, source_id: str, employee_ref: str
    ) -> datetime | None:
        row = self._one(
            """SELECT max(occurred_at) AS occurred_at
               FROM hr_attendance_event
               WHERE tenant_id = :tenant_id AND source_id = :source_id
                 AND employee_ref = :employee_ref""",
            {
                "tenant_id": tenant_id,
                "source_id": source_id,
                "employee_ref": employee_ref,
            },
        )
        return row.get("occurred_at") if row is not None else None

    def put_event(self, value: dict[str, Any]) -> dict[str, Any]:
        self._insert(
            """INSERT INTO hr_attendance_event
               (event_id, tenant_id, company_id, source_id, source_event_id,
                employee_ref, event_type, site_ref, occurred_at, received_at,
                source_digest, semantic_hash, is_late, is_out_of_order)
               VALUES (:event_id, :tenant_id, :company_id, :source_id,
                :source_event_id, :employee_ref, :event_type, :site_ref,
                :occurred_at, :received_at, :source_digest, :semantic_hash,
                :is_late, :is_out_of_order)""",
            value,
            "ATTENDANCE_EVENT_CONFLICT",
        )
        return deepcopy(value)

    def put_quarantine(self, value: dict[str, Any]) -> dict[str, Any]:
        self._insert(
            """INSERT INTO hr_attendance_event_quarantine
               (quarantine_id, tenant_id, company_id, source_id,
                source_event_id, reason_code, payload_digest, existing_event_id,
                observed_at, caller_service_id)
               VALUES (:quarantine_id, :tenant_id, :company_id, :source_id,
                :source_event_id, :reason_code, :payload_digest,
                :existing_event_id, :observed_at, :caller_service_id)""",
            value,
            "ATTENDANCE_QUARANTINE_CONFLICT",
        )
        return deepcopy(value)

    def list_events(
        self,
        tenant_id: str,
        employee_ref: str,
        start_at: datetime,
        end_at: datetime,
    ) -> list[dict[str, Any]]:
        with self._sessions() as session:
            rows = session.execute(
                text(
                    """SELECT event_id, tenant_id, company_id, source_id,
                              employee_ref, event_type, site_ref, occurred_at,
                              received_at, semantic_hash, is_late, is_out_of_order
                       FROM hr_attendance_event
                       WHERE tenant_id = :tenant_id
                         AND employee_ref = :employee_ref
                         AND occurred_at >= :start_at AND occurred_at < :end_at
                       ORDER BY occurred_at, event_id"""
                ),
                {
                    "tenant_id": tenant_id,
                    "employee_ref": employee_ref,
                    "start_at": start_at,
                    "end_at": end_at,
                },
            ).mappings().all()
        return [dict(row) for row in rows]

    def _insert(self, statement: str, values: dict[str, Any], code: str) -> None:
        try:
            with self._sessions.begin() as session:
                session.execute(text(statement), values)
        except IntegrityError as exc:
            raise AttendanceEventError(code, "attendance evidence conflicts", 409) from exc

    def _one(
        self, statement: str, values: dict[str, Any]
    ) -> dict[str, Any] | None:
        with self._sessions() as session:
            row = session.execute(text(statement), values).mappings().one_or_none()
        return dict(row) if row is not None else None


def _source(payload: dict[str, Any], now: datetime) -> dict[str, Any]:
    semantics = {"tenant_id": _identity(payload.get("tenant_id"), "tenant_id"), "company_id": _identity(payload.get("company_id"), "company_id"), "source_system": _identity(payload.get("source_system"), "source_system"), "caller_service_id": _identity(payload.get("caller_service_id"), "caller_service_id"), "site_ref": _optional_identity(payload.get("site_ref"), "site_ref"), "timezone_name": _timezone(payload.get("timezone_name")), "status": _choice(payload.get("status", "ACTIVE"), "status", frozenset({"ACTIVE", "INACTIVE"})), "authority_ref": _identity(payload.get("authority_ref"), "authority_ref")}
    return {**semantics, "source_id": str(uuid4()), "operation_id": _identity(payload.get("operation_id"), "operation_id"), "semantic_hash": semantic_sha256_hash_ref({"domain": "nex.hr.attendance-source.v1", **semantics}), "registered_at": now}


def _mapping(payload: dict[str, Any], now: datetime) -> dict[str, Any]:
    effective_from = _instant(payload.get("effective_from"), "effective_from")
    effective_until = _optional_instant(payload.get("effective_until"), "effective_until")
    if effective_until is not None and effective_until <= effective_from:
        raise AttendanceEventError("ATTENDANCE_MAPPING_RANGE_INVALID", "effective_until must follow effective_from")
    semantics = {"tenant_id": _identity(payload.get("tenant_id"), "tenant_id"), "company_id": _identity(payload.get("company_id"), "company_id"), "source_id": _identity(payload.get("source_id"), "source_id"), "external_subject_ref": _identity(payload.get("external_subject_ref"), "external_subject_ref"), "employee_ref": _identity(payload.get("employee_ref"), "employee_ref"), "effective_from": effective_from, "effective_until": effective_until, "authority_ref": _identity(payload.get("authority_ref"), "authority_ref")}
    return {**semantics, "mapping_id": str(uuid4()), "operation_id": _identity(payload.get("operation_id"), "operation_id"), "semantic_hash": semantic_sha256_hash_ref({"domain": "nex.hr.attendance-identity-mapping.v1", **_jsonable(semantics)}), "mapped_at": now}


def _event_identity(payload: dict[str, Any]) -> dict[str, str]:
    return {"tenant_id": _identity(payload.get("tenant_id"), "tenant_id"), "source_id": _identity(payload.get("source_id"), "source_id"), "source_event_id": _identity(payload.get("source_event_id"), "source_event_id")}


def _replay(existing: dict[str, Any], semantic_hash: str, code: str) -> dict[str, Any]:
    if existing["semantic_hash"] != semantic_hash:
        raise AttendanceEventError(code, "operation identity was reused with different semantics", 409)
    return {**deepcopy(existing), "replayed": True}


def _find(values: list[dict[str, Any]], field: str, expected: object) -> dict[str, Any] | None:
    return next((deepcopy(value) for value in values if value[field] == expected), None)


def _identity(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > 160:
        raise AttendanceEventError("ATTENDANCE_FIELD_INVALID", f"{field} is invalid")
    return value


def _optional_identity(value: object, field: str) -> str | None:
    return None if value in (None, "") else _identity(value, field)


def _choice(value: object, field: str, choices: frozenset[str]) -> str:
    normalized = _identity(value, field).upper()
    if normalized not in choices:
        raise AttendanceEventError("ATTENDANCE_ENUM_INVALID", f"{field} is unsupported")
    return normalized


def _instant(value: object, field: str) -> datetime:
    try:
        result = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise AttendanceEventError("ATTENDANCE_TIME_INVALID", f"{field} must be an ISO-8601 timestamp") from exc
    if result.tzinfo is None:
        raise AttendanceEventError("ATTENDANCE_TIME_INVALID", f"{field} must include an offset")
    return result.astimezone(UTC)


def _optional_instant(value: object, field: str) -> datetime | None:
    return None if value in (None, "") else _instant(value, field)


def _timezone(value: object) -> str:
    normalized = _identity(value, "timezone_name")
    try: ZoneInfo(normalized)
    except ZoneInfoNotFoundError as exc: raise AttendanceEventError("ATTENDANCE_TIMEZONE_INVALID", "timezone is unknown") from exc
    return normalized


def _hash_ref(value: object, field: str) -> str:
    normalized = _identity(value, field)
    if not normalized.startswith("sha256:") or len(normalized) != 71:
        raise AttendanceEventError("ATTENDANCE_HASH_INVALID", f"{field} must be a sha256 reference")
    return normalized


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime): return value.isoformat()
    if isinstance(value, dict): return {key: _jsonable(item) for key, item in value.items()}
    return value
