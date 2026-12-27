from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Protocol
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    and_,
    insert,
    or_,
    select,
    text,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

CALENDAR_WRITE_SCOPE = "hr:work-calendar:write"
CALENDAR_READ_SCOPE = "hr:work-calendar:read"
SCHEDULE_WRITE_SCOPE = "hr:work-schedule:write"
SCHEDULE_READ_SCOPE = "hr:work-schedule:read"
DAY_KINDS = frozenset(
    {"WORKDAY", "WEEKEND", "PUBLIC_HOLIDAY", "COMPANY_HOLIDAY"}
)
SCHEDULE_KINDS = frozenset({"STANDARD", "FLEXIBLE", "SHIFT"})
OVERNIGHT_RULES = frozenset({"START_DATE", "END_DATE"})

metadata = MetaData()
HR_WORK_CALENDAR_RELEASE = Table(
    "hr_work_calendar_release",
    metadata,
    Column("release_id", String, primary_key=True),
    Column("operation_id", String, nullable=False),
    Column("tenant_id", String, nullable=False),
    Column("company_id", String, nullable=False),
    Column("timezone_name", String, nullable=False),
    Column("calendar_year", Integer, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("effective_from", Date, nullable=False),
    Column("effective_until", Date, nullable=False),
    Column("approval_proof_ref", String, nullable=False),
    Column("policy_hash", String, nullable=False),
    Column("semantic_hash", String, nullable=False),
    Column("released_at", DateTime(timezone=True), nullable=False),
)
HR_WORK_CALENDAR_DAY = Table(
    "hr_work_calendar_day",
    metadata,
    Column("release_id", String, primary_key=True),
    Column("calendar_date", Date, primary_key=True),
    Column("day_kind", String, nullable=False),
    Column("required_minutes", Integer, nullable=False),
    Column("label", String),
    Column("semantic_hash", String, nullable=False),
)
HR_WORK_SCHEDULE_POLICY = Table(
    "hr_work_schedule_policy",
    metadata,
    Column("policy_id", String, primary_key=True),
    Column("operation_id", String, nullable=False),
    Column("tenant_id", String, nullable=False),
    Column("company_id", String, nullable=False),
    Column("policy_code", String, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("schedule_kind", String, nullable=False),
    Column("timezone_name", String, nullable=False),
    Column("required_minutes", Integer, nullable=False),
    Column("start_minute", Integer, nullable=False),
    Column("end_minute", Integer, nullable=False),
    Column("core_start_minute", Integer),
    Column("core_end_minute", Integer),
    Column("break_minutes", Integer, nullable=False),
    Column("overnight_rule", String, nullable=False),
    Column("effective_from", Date, nullable=False),
    Column("effective_until", Date),
    Column("approval_proof_ref", String, nullable=False),
    Column("semantic_hash", String, nullable=False),
    Column("released_at", DateTime(timezone=True), nullable=False),
)
HR_EMPLOYEE_SCHEDULE_ASSIGNMENT = Table(
    "hr_employee_schedule_assignment",
    metadata,
    Column("assignment_id", String, primary_key=True),
    Column("operation_id", String, nullable=False),
    Column("tenant_id", String, nullable=False),
    Column("company_id", String, nullable=False),
    Column("employee_ref", String, nullable=False),
    Column("policy_id", String, nullable=False),
    Column("effective_from", Date, nullable=False),
    Column("effective_until", Date),
    Column("source_approval_ref", String, nullable=False),
    Column("semantic_hash", String, nullable=False),
    Column("assigned_at", DateTime(timezone=True), nullable=False),
)


class HrWorkAuthorityError(ValueError):
    def __init__(self, code: str, detail: str, status_code: int = 422) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status_code = status_code


class WorkAuthorityStore(Protocol):
    def put_calendar(self, release: dict[str, Any], days: list[dict[str, Any]]) -> dict[str, Any]: ...

    def get_calendar_operation(self, operation_id: str) -> dict[str, Any] | None: ...

    def resolve_calendar(self, tenant_id: str, company_id: str, on_date: date) -> dict[str, Any] | None: ...

    def put_policy(self, policy: dict[str, Any]) -> dict[str, Any]: ...

    def get_policy_operation(self, operation_id: str) -> dict[str, Any] | None: ...

    def put_assignment(self, assignment: dict[str, Any]) -> dict[str, Any]: ...

    def get_assignment_operation(self, operation_id: str) -> dict[str, Any] | None: ...

    def resolve_schedule(self, tenant_id: str, company_id: str, employee_ref: str, on_date: date) -> dict[str, Any] | None: ...


@dataclass
class WorkAuthorityService:
    store: WorkAuthorityStore

    def release_calendar(self, payload: dict[str, Any]) -> dict[str, Any]:
        release, days = _calendar_semantics(payload)
        existing = self.store.get_calendar_operation(release["operation_id"])
        if existing is not None:
            return _replay(existing, release["semantic_hash"], "CALENDAR_OPERATION_CONFLICT")
        try:
            return self.store.put_calendar(release, days)
        except HrWorkAuthorityError as exc:
            existing = self.store.get_calendar_operation(release["operation_id"])
            if exc.status_code == 409 and existing is not None:
                return _replay(existing, release["semantic_hash"], "CALENDAR_OPERATION_CONFLICT")
            raise

    def get_calendar(self, *, tenant_id: str, company_id: str, on_date: str) -> dict[str, Any]:
        resolved = self.store.resolve_calendar(
            _identity(tenant_id, "tenant_id"),
            _identity(company_id, "company_id"),
            _date(on_date, "on_date"),
        )
        if resolved is None:
            raise HrWorkAuthorityError("CALENDAR_NOT_FOUND", "effective calendar is not released", 404)
        return resolved

    def release_policy(self, payload: dict[str, Any]) -> dict[str, Any]:
        policy = _policy_semantics(payload)
        existing = self.store.get_policy_operation(policy["operation_id"])
        if existing is not None:
            return _replay(existing, policy["semantic_hash"], "SCHEDULE_POLICY_OPERATION_CONFLICT")
        try:
            return self.store.put_policy(policy)
        except HrWorkAuthorityError as exc:
            existing = self.store.get_policy_operation(policy["operation_id"])
            if exc.status_code == 409 and existing is not None:
                return _replay(existing, policy["semantic_hash"], "SCHEDULE_POLICY_OPERATION_CONFLICT")
            raise

    def assign_schedule(self, payload: dict[str, Any]) -> dict[str, Any]:
        assignment = _assignment_semantics(payload)
        existing = self.store.get_assignment_operation(assignment["operation_id"])
        if existing is not None:
            return _replay(existing, assignment["semantic_hash"], "SCHEDULE_ASSIGNMENT_OPERATION_CONFLICT")
        try:
            return self.store.put_assignment(assignment)
        except HrWorkAuthorityError as exc:
            existing = self.store.get_assignment_operation(assignment["operation_id"])
            if exc.status_code == 409 and existing is not None:
                return _replay(existing, assignment["semantic_hash"], "SCHEDULE_ASSIGNMENT_OPERATION_CONFLICT")
            raise

    def get_schedule(self, *, tenant_id: str, company_id: str, employee_ref: str, on_date: str) -> dict[str, Any]:
        resolved = self.store.resolve_schedule(
            _identity(tenant_id, "tenant_id"),
            _identity(company_id, "company_id"),
            _identity(employee_ref, "employee_ref"),
            _date(on_date, "on_date"),
        )
        if resolved is None:
            raise HrWorkAuthorityError("SCHEDULE_NOT_FOUND", "effective employee schedule is not assigned", 404)
        return resolved


class InMemoryWorkAuthorityStore:
    def __init__(self) -> None:
        self.calendars: list[dict[str, Any]] = []
        self.policies: list[dict[str, Any]] = []
        self.assignments: list[dict[str, Any]] = []

    def put_calendar(self, release: dict[str, Any], days: list[dict[str, Any]]) -> dict[str, Any]:
        if any(
            item["tenant_id"] == release["tenant_id"]
            and item["company_id"] == release["company_id"]
            and item["calendar_year"] == release["calendar_year"]
            and item["revision"] == release["revision"]
            for item in self.calendars
        ):
            raise HrWorkAuthorityError("CALENDAR_REVISION_CONFLICT", "calendar revision already exists", 409)
        record = {**release, "days": deepcopy(days), "replayed": False}
        self.calendars.append(deepcopy(record))
        return deepcopy(record)

    def get_calendar_operation(self, operation_id: str) -> dict[str, Any] | None:
        return _find(self.calendars, "operation_id", operation_id)

    def resolve_calendar(self, tenant_id: str, company_id: str, on_date: date) -> dict[str, Any] | None:
        candidates = [
            item for item in self.calendars
            if item["tenant_id"] == tenant_id and item["company_id"] == company_id
            and item["effective_from"] <= on_date <= item["effective_until"]
        ]
        return deepcopy(max(candidates, key=lambda item: item["revision"])) if candidates else None

    def put_policy(self, policy: dict[str, Any]) -> dict[str, Any]:
        if any(
            item["tenant_id"] == policy["tenant_id"] and item["company_id"] == policy["company_id"]
            and item["policy_code"] == policy["policy_code"] and item["revision"] == policy["revision"]
            for item in self.policies
        ):
            raise HrWorkAuthorityError("SCHEDULE_POLICY_REVISION_CONFLICT", "schedule policy revision already exists", 409)
        record = {**policy, "replayed": False}
        self.policies.append(deepcopy(record))
        return deepcopy(record)

    def get_policy_operation(self, operation_id: str) -> dict[str, Any] | None:
        return _find(self.policies, "operation_id", operation_id)

    def put_assignment(self, assignment: dict[str, Any]) -> dict[str, Any]:
        policy = _find(self.policies, "policy_id", assignment["policy_id"])
        if policy is None or (policy["tenant_id"], policy["company_id"]) != (
            assignment["tenant_id"], assignment["company_id"]
        ):
            raise HrWorkAuthorityError("SCHEDULE_POLICY_NOT_FOUND", "schedule policy is outside authority", 404)
        if any(_assignment_overlaps(item, assignment) for item in self.assignments):
            raise HrWorkAuthorityError("SCHEDULE_ASSIGNMENT_OVERLAP", "employee schedule assignment overlaps", 409)
        record = {**assignment, "replayed": False}
        self.assignments.append(deepcopy(record))
        return deepcopy(record)

    def get_assignment_operation(self, operation_id: str) -> dict[str, Any] | None:
        return _find(self.assignments, "operation_id", operation_id)

    def resolve_schedule(self, tenant_id: str, company_id: str, employee_ref: str, on_date: date) -> dict[str, Any] | None:
        assignments = [
            item for item in self.assignments
            if item["tenant_id"] == tenant_id and item["company_id"] == company_id
            and item["employee_ref"] == employee_ref and item["effective_from"] <= on_date
            and (item["effective_until"] is None or on_date <= item["effective_until"])
        ]
        if not assignments:
            return None
        assignment = assignments[0]
        policy = _find(self.policies, "policy_id", assignment["policy_id"])
        return {"assignment": deepcopy(assignment), "policy": policy}


class SqlAlchemyWorkAuthorityStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def put_calendar(self, release: dict[str, Any], days: list[dict[str, Any]]) -> dict[str, Any]:
        try:
            with self._sessions.begin() as session:
                session.execute(insert(HR_WORK_CALENDAR_RELEASE).values(**release))
                session.execute(insert(HR_WORK_CALENDAR_DAY), days)
        except IntegrityError as exc:
            raise HrWorkAuthorityError("CALENDAR_REVISION_CONFLICT", "calendar release conflicts", 409) from exc
        return {**release, "days": days, "replayed": False}

    def get_calendar_operation(self, operation_id: str) -> dict[str, Any] | None:
        with self._sessions() as session:
            row = session.execute(select(HR_WORK_CALENDAR_RELEASE).where(HR_WORK_CALENDAR_RELEASE.c.operation_id == operation_id)).mappings().one_or_none()
            if row is None:
                return None
            days = session.execute(select(HR_WORK_CALENDAR_DAY).where(HR_WORK_CALENDAR_DAY.c.release_id == row["release_id"]).order_by(HR_WORK_CALENDAR_DAY.c.calendar_date)).mappings().all()
        return {**dict(row), "days": [dict(item) for item in days]}

    def resolve_calendar(self, tenant_id: str, company_id: str, on_date: date) -> dict[str, Any] | None:
        with self._sessions() as session:
            row = session.execute(select(HR_WORK_CALENDAR_RELEASE).where(and_(HR_WORK_CALENDAR_RELEASE.c.tenant_id == tenant_id, HR_WORK_CALENDAR_RELEASE.c.company_id == company_id, HR_WORK_CALENDAR_RELEASE.c.effective_from <= on_date, HR_WORK_CALENDAR_RELEASE.c.effective_until >= on_date)).order_by(HR_WORK_CALENDAR_RELEASE.c.revision.desc()).limit(1)).mappings().one_or_none()
            if row is None:
                return None
            days = session.execute(select(HR_WORK_CALENDAR_DAY).where(HR_WORK_CALENDAR_DAY.c.release_id == row["release_id"]).order_by(HR_WORK_CALENDAR_DAY.c.calendar_date)).mappings().all()
        return {**dict(row), "days": [dict(item) for item in days]}

    def put_policy(self, policy: dict[str, Any]) -> dict[str, Any]:
        try:
            with self._sessions.begin() as session:
                session.execute(insert(HR_WORK_SCHEDULE_POLICY).values(**policy))
        except IntegrityError as exc:
            raise HrWorkAuthorityError("SCHEDULE_POLICY_REVISION_CONFLICT", "schedule policy conflicts", 409) from exc
        return {**policy, "replayed": False}

    def get_policy_operation(self, operation_id: str) -> dict[str, Any] | None:
        return self._one(HR_WORK_SCHEDULE_POLICY, HR_WORK_SCHEDULE_POLICY.c.operation_id == operation_id)

    def put_assignment(self, assignment: dict[str, Any]) -> dict[str, Any]:
        try:
            with self._sessions.begin() as session:
                return self.put_assignment_in_session(session, assignment)
        except IntegrityError as exc:
            raise HrWorkAuthorityError("SCHEDULE_ASSIGNMENT_CONFLICT", "schedule assignment conflicts", 409) from exc

    def put_assignment_in_session(self, session: Session, assignment: dict[str, Any]) -> dict[str, Any]:
        if session.get_bind().dialect.name == "postgresql":
            session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                            {"key":semantic_sha256_hash_ref(["hr-schedule",assignment["tenant_id"],assignment["company_id"],assignment["employee_ref"]])})
        policy = session.execute(select(HR_WORK_SCHEDULE_POLICY).where(and_(HR_WORK_SCHEDULE_POLICY.c.policy_id == assignment["policy_id"], HR_WORK_SCHEDULE_POLICY.c.tenant_id == assignment["tenant_id"], HR_WORK_SCHEDULE_POLICY.c.company_id == assignment["company_id"]))).first()
        if policy is None:
            raise HrWorkAuthorityError("SCHEDULE_POLICY_NOT_FOUND", "schedule policy is outside authority", 404)
        table = HR_EMPLOYEE_SCHEDULE_ASSIGNMENT
        predicates = [
            table.c.tenant_id == assignment["tenant_id"],
            table.c.company_id == assignment["company_id"],
            table.c.employee_ref == assignment["employee_ref"],
            or_(table.c.effective_until.is_(None), table.c.effective_until >= assignment["effective_from"]),
        ]
        if assignment["effective_until"] is not None:
            predicates.append(table.c.effective_from <= assignment["effective_until"])
        if session.execute(select(table.c.assignment_id).where(*predicates).limit(1)).first() is not None:
            raise HrWorkAuthorityError("SCHEDULE_ASSIGNMENT_OVERLAP", "employee schedule assignment overlaps", 409)
        session.execute(insert(table).values(**assignment))
        return {**assignment, "replayed": False}

    def get_assignment_operation(self, operation_id: str) -> dict[str, Any] | None:
        return self._one(HR_EMPLOYEE_SCHEDULE_ASSIGNMENT, HR_EMPLOYEE_SCHEDULE_ASSIGNMENT.c.operation_id == operation_id)

    def resolve_schedule(self, tenant_id: str, company_id: str, employee_ref: str, on_date: date) -> dict[str, Any] | None:
        with self._sessions() as session:
            assignment = session.execute(select(HR_EMPLOYEE_SCHEDULE_ASSIGNMENT).where(and_(HR_EMPLOYEE_SCHEDULE_ASSIGNMENT.c.tenant_id == tenant_id, HR_EMPLOYEE_SCHEDULE_ASSIGNMENT.c.company_id == company_id, HR_EMPLOYEE_SCHEDULE_ASSIGNMENT.c.employee_ref == employee_ref, HR_EMPLOYEE_SCHEDULE_ASSIGNMENT.c.effective_from <= on_date, or_(HR_EMPLOYEE_SCHEDULE_ASSIGNMENT.c.effective_until.is_(None), HR_EMPLOYEE_SCHEDULE_ASSIGNMENT.c.effective_until >= on_date))).limit(1)).mappings().one_or_none()
            if assignment is None:
                return None
            policy = session.execute(select(HR_WORK_SCHEDULE_POLICY).where(HR_WORK_SCHEDULE_POLICY.c.policy_id == assignment["policy_id"])).mappings().one()
        return {"assignment": dict(assignment), "policy": dict(policy)}

    def _one(self, table: Table, predicate: Any) -> dict[str, Any] | None:
        with self._sessions() as session:
            row = session.execute(select(table).where(predicate)).mappings().one_or_none()
        return dict(row) if row is not None else None


def _calendar_semantics(payload: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    tenant_id = _identity(payload.get("tenant_id"), "tenant_id")
    company_id = _identity(payload.get("company_id"), "company_id")
    timezone_name = _timezone(payload.get("timezone_name"))
    year = _integer(payload.get("calendar_year"), "calendar_year", 2000, 2200)
    revision = _integer(payload.get("revision"), "revision", 1, 1_000_000)
    effective_from = _date(payload.get("effective_from"), "effective_from")
    effective_until = _date(payload.get("effective_until"), "effective_until")
    if effective_until < effective_from or effective_from.year != year or effective_until.year != year:
        raise HrWorkAuthorityError("CALENDAR_RANGE_INVALID", "calendar range must remain inside calendar_year")
    raw_days = payload.get("days")
    if not isinstance(raw_days, list) or not raw_days:
        raise HrWorkAuthorityError("CALENDAR_DAYS_REQUIRED", "calendar days are required")
    normalized_days: list[dict[str, Any]] = []
    seen: set[date] = set()
    for item in raw_days:
        if not isinstance(item, dict):
            raise HrWorkAuthorityError("CALENDAR_DAY_INVALID", "calendar day must be an object")
        calendar_date = _date(item.get("calendar_date"), "calendar_date")
        kind = _choice(item.get("day_kind"), "day_kind", DAY_KINDS)
        minutes = _integer(item.get("required_minutes", 0), "required_minutes", 0, 1440)
        if calendar_date in seen or not effective_from <= calendar_date <= effective_until:
            raise HrWorkAuthorityError("CALENDAR_DAY_CONFLICT", "calendar day is duplicate or outside release range")
        if kind != "WORKDAY" and minutes != 0:
            raise HrWorkAuthorityError("CALENDAR_DAY_MINUTES_INVALID", "non-workday minutes must be zero")
        seen.add(calendar_date)
        day = {"calendar_date": calendar_date, "day_kind": kind, "required_minutes": minutes, "label": _optional_text(item.get("label"), "label", 120)}
        day["semantic_hash"] = semantic_sha256_hash_ref({"domain": "nex.hr.work-calendar-day.v1", **_jsonable(day)})
        normalized_days.append(day)
    semantics = {"tenant_id": tenant_id, "company_id": company_id, "timezone_name": timezone_name, "calendar_year": year, "revision": revision, "effective_from": effective_from, "effective_until": effective_until, "approval_proof_ref": _identity(payload.get("approval_proof_ref"), "approval_proof_ref"), "policy_hash": _hash_ref(payload.get("policy_hash")), "days": [_jsonable(item) for item in sorted(normalized_days, key=lambda value: value["calendar_date"])]}
    release_id = str(uuid4())
    release = {key: value for key, value in semantics.items() if key != "days"}
    release.update({"release_id": release_id, "operation_id": _identity(payload.get("operation_id"), "operation_id"), "semantic_hash": semantic_sha256_hash_ref({"domain": "nex.hr.work-calendar-release.v1", **_jsonable(semantics)}), "released_at": datetime.now(UTC)})
    return release, [{**item, "release_id": release_id} for item in normalized_days]


def _policy_semantics(payload: dict[str, Any]) -> dict[str, Any]:
    core_start = _optional_minute(payload.get("core_start"), "core_start")
    core_end = _optional_minute(payload.get("core_end"), "core_end")
    if (core_start is None) != (core_end is None):
        raise HrWorkAuthorityError("SCHEDULE_CORE_INVALID", "core start and end must be supplied together")
    effective_from = _date(payload.get("effective_from"), "effective_from")
    effective_until = _optional_date(payload.get("effective_until"), "effective_until")
    if effective_until is not None and effective_until < effective_from:
        raise HrWorkAuthorityError("SCHEDULE_RANGE_INVALID", "effective_until precedes effective_from")
    semantics = {"tenant_id": _identity(payload.get("tenant_id"), "tenant_id"), "company_id": _identity(payload.get("company_id"), "company_id"), "policy_code": _identity(payload.get("policy_code"), "policy_code"), "revision": _integer(payload.get("revision"), "revision", 1, 1_000_000), "schedule_kind": _choice(payload.get("schedule_kind"), "schedule_kind", SCHEDULE_KINDS), "timezone_name": _timezone(payload.get("timezone_name")), "required_minutes": _integer(payload.get("required_minutes"), "required_minutes", 1, 1440), "start_minute": _minute(payload.get("start_time"), "start_time"), "end_minute": _minute(payload.get("end_time"), "end_time"), "core_start_minute": core_start, "core_end_minute": core_end, "break_minutes": _integer(payload.get("break_minutes", 0), "break_minutes", 0, 720), "overnight_rule": _choice(payload.get("overnight_rule", "START_DATE"), "overnight_rule", OVERNIGHT_RULES), "effective_from": effective_from, "effective_until": effective_until, "approval_proof_ref": _identity(payload.get("approval_proof_ref"), "approval_proof_ref")}
    return {**semantics, "policy_id": str(uuid4()), "operation_id": _identity(payload.get("operation_id"), "operation_id"), "semantic_hash": semantic_sha256_hash_ref({"domain": "nex.hr.work-schedule-policy.v1", **_jsonable(semantics)}), "released_at": datetime.now(UTC)}


def _assignment_semantics(payload: dict[str, Any]) -> dict[str, Any]:
    effective_from = _date(payload.get("effective_from"), "effective_from")
    effective_until = _optional_date(payload.get("effective_until"), "effective_until")
    if effective_until is not None and effective_until < effective_from:
        raise HrWorkAuthorityError("SCHEDULE_ASSIGNMENT_RANGE_INVALID", "effective_until precedes effective_from")
    semantics = {"tenant_id": _identity(payload.get("tenant_id"), "tenant_id"), "company_id": _identity(payload.get("company_id"), "company_id"), "employee_ref": _identity(payload.get("employee_ref"), "employee_ref"), "policy_id": _identity(payload.get("policy_id"), "policy_id"), "effective_from": effective_from, "effective_until": effective_until, "source_approval_ref": _identity(payload.get("source_approval_ref"), "source_approval_ref")}
    return {**semantics, "assignment_id": str(uuid4()), "operation_id": _identity(payload.get("operation_id"), "operation_id"), "semantic_hash": semantic_sha256_hash_ref({"domain": "nex.hr.employee-schedule-assignment.v1", **_jsonable(semantics)}), "assigned_at": datetime.now(UTC)}


def _replay(existing: dict[str, Any], semantic_hash: str, code: str) -> dict[str, Any]:
    if existing["semantic_hash"] != semantic_hash:
        raise HrWorkAuthorityError(code, "operation identity was reused with different semantics", 409)
    return {**deepcopy(existing), "replayed": True}


def _assignment_overlaps(existing: dict[str, Any], candidate: dict[str, Any]) -> bool:
    return (existing["tenant_id"], existing["company_id"], existing["employee_ref"]) == (candidate["tenant_id"], candidate["company_id"], candidate["employee_ref"]) and (existing["effective_until"] is None or existing["effective_until"] >= candidate["effective_from"]) and (candidate["effective_until"] is None or existing["effective_from"] <= candidate["effective_until"])


def _find(values: list[dict[str, Any]], field: str, expected: object) -> dict[str, Any] | None:
    return next((deepcopy(item) for item in values if item[field] == expected), None)


def _identity(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > 160:
        raise HrWorkAuthorityError("HR_FIELD_INVALID", f"{field} is invalid")
    return value


def _hash_ref(value: object) -> str:
    value = _identity(value, "policy_hash")
    if not value.startswith("sha256:") or len(value) != 71:
        raise HrWorkAuthorityError("HR_HASH_INVALID", "policy_hash must be a sha256 reference")
    return value


def _date(value: object, field: str) -> date:
    try:
        return value if isinstance(value, date) and not isinstance(value, datetime) else date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise HrWorkAuthorityError("HR_DATE_INVALID", f"{field} must be YYYY-MM-DD") from exc


def _optional_date(value: object, field: str) -> date | None:
    return None if value in (None, "") else _date(value, field)


def _integer(value: object, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        raise HrWorkAuthorityError("HR_INTEGER_INVALID", f"{field} is invalid")
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise HrWorkAuthorityError("HR_INTEGER_INVALID", f"{field} is invalid") from exc
    if result < minimum or result > maximum:
        raise HrWorkAuthorityError("HR_INTEGER_INVALID", f"{field} is outside the admitted range")
    return result


def _choice(value: object, field: str, choices: frozenset[str]) -> str:
    normalized = _identity(value, field).upper()
    if normalized not in choices:
        raise HrWorkAuthorityError("HR_ENUM_INVALID", f"{field} is unsupported")
    return normalized


def _timezone(value: object) -> str:
    normalized = _identity(value, "timezone_name")
    try:
        ZoneInfo(normalized)
    except ZoneInfoNotFoundError as exc:
        raise HrWorkAuthorityError("HR_TIMEZONE_INVALID", "timezone_name is unknown") from exc
    return normalized


def _minute(value: object, field: str) -> int:
    try:
        hour, minute = str(value).split(":", maxsplit=1)
        result = int(hour) * 60 + int(minute)
    except (TypeError, ValueError) as exc:
        raise HrWorkAuthorityError("HR_TIME_INVALID", f"{field} must be HH:MM") from exc
    if not 0 <= result <= 1439 or not 0 <= int(minute) <= 59:
        raise HrWorkAuthorityError("HR_TIME_INVALID", f"{field} must be HH:MM")
    return result


def _optional_minute(value: object, field: str) -> int | None:
    return None if value in (None, "") else _minute(value, field)


def _optional_text(value: object, field: str, maximum: int) -> str | None:
    if value in (None, ""):
        return None
    result = _identity(value, field)
    if len(result) > maximum:
        raise HrWorkAuthorityError("HR_FIELD_INVALID", f"{field} is too long")
    return result


def _jsonable(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value
