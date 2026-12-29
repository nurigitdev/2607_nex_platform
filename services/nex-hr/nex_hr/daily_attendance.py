from __future__ import annotations

from calendar import monthrange
from collections.abc import Callable
from contextlib import AbstractContextManager, contextmanager
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from threading import RLock
from typing import Any, Protocol, Self
from uuid import uuid4

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

DAY_RECONCILE_SCOPE = "hr:attendance-day:reconcile"
DAY_READ_SCOPE = "hr:attendance-day:read"
PAID_LEAVE_CLASSES = frozenset(
    {
        "ANNUAL_LEAVE",
        "HALF_DAY_LEAVE",
        "HOURLY_LEAVE",
        "SUMMER_LEAVE",
        "CONGRATULATORY_LEAVE",
        "OTHER_POLICY_LEAVE",
    }
)
OFFSITE_KINDS = frozenset(
    {"DIRECT_TO_SITE", "BUSINESS_TRIP", "OFFSITE_WORK", "REMOTE_WORK"}
)


class DailyAttendanceError(ValueError):
    def __init__(self, code: str, detail: str, status_code: int = 422) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status_code = status_code


class WorkforceAuthorityResolver(Protocol):
    def resolve(self, tenant_id: str, company_id: str, employee_ref: str, business_date: date, receipt: object | None = None) -> dict[str, Any]: ...


class DailyEvidenceSource(Protocol):
    def collect(self, tenant_id: str, company_id: str, employee_ref: str, business_date: date) -> dict[str, Any]: ...


class DayRevisionStore(Protocol):
    def transaction(self, scope: dict[str, Any]) -> AbstractContextManager[Self]: ...
    def get_by_evidence_hash(self, tenant_id: str, company_id: str, employee_ref: str, business_date: date, evidence_set_hash: str) -> dict[str, Any] | None: ...
    def latest(self, tenant_id: str, company_id: str, employee_ref: str, business_date: date) -> dict[str, Any] | None: ...
    def put(self, value: dict[str, Any]) -> dict[str, Any]: ...


@dataclass
class DailyAttendanceService:
    source: DailyEvidenceSource
    store: DayRevisionStore
    workforce: WorkforceAuthorityResolver
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    serialized: bool = False

    def reconcile(self, payload: dict[str, Any]) -> dict[str, Any]:
        tenant_id = _identity(payload.get("tenant_id"), "tenant_id")
        company_id = _identity(payload.get("company_id"), "company_id")
        employee_ref = _identity(payload.get("employee_ref"), "employee_ref")
        business_date = _date(payload.get("business_date"), "business_date")
        if not self.serialized:
            from .attendance_transactions import bind_source
            scope = {"tenant_id": tenant_id, "company_id": company_id,
                     "period_start": business_date.replace(day=1)}
            with self.store.transaction(scope) as store:
                return replace(self, store=store, source=bind_source(self.source, store), serialized=True).reconcile(payload)
        workforce = self.workforce.resolve(
            tenant_id,
            company_id,
            employee_ref,
            business_date,
            payload.get("workforce_receipt"),
        )
        if workforce.get("active") is not True or not _hash_ref(workforce.get("authority_hash")):
            raise DailyAttendanceError("WORKFORCE_AUTHORITY_DENIED", "employee is outside effective workforce authority", 403)
        evidence = self.source.collect(tenant_id, company_id, employee_ref, business_date)
        _require_evidence(evidence)
        if "business_evidence" in workforce and (
            "window" not in evidence["schedule"]
            or evidence["schedule"]["policy"]["timezone_name"] != workforce["business_evidence"]["business_timezone"]
        ):
            raise DailyAttendanceError("SCHEDULE_OWNER_BINDING_REQUIRED", "Effective schedule window must match owner timezone", 409)
        evidence_set_hash = semantic_sha256_hash_ref(
            _jsonable(
                {
                    "domain": "nex.hr.attendance-day-evidence.v2" if "window" in evidence["schedule"] else "nex.hr.attendance-day-evidence.v1",
                    "workforce": workforce.get("business_evidence", workforce),
                    "evidence": evidence,
                }
            )
        )
        existing = self.store.get_by_evidence_hash(tenant_id, company_id, employee_ref, business_date, evidence_set_hash)
        if existing is not None:
            return {**existing, "replayed": True}
        previous = self.store.latest(tenant_id, company_id, employee_ref, business_date)
        result = _derive(evidence)
        if "business_evidence" in workforce:
            from .attendance_capacity import covers_window
            window = evidence["schedule"]["window"]
            intervals = [item for employee in workforce["business_evidence"]["employees"] for item in employee["intervals"]]
            if not covers_window(intervals, window["scheduled_start"], window["scheduled_end"]):
                result["review_state"] = result["capacity_class"] = "UNRESOLVED"
                result["unresolved_codes"] = sorted({*result["unresolved_codes"], "WORKFORCE_WINDOW_INCOMPLETE"})
        identity = {"tenant_id": tenant_id, "company_id": company_id, "employee_ref": employee_ref, "business_date": business_date, "revision": 1 if previous is None else previous["revision"] + 1, "supersedes_revision_id": None if previous is None else previous["day_revision_id"], "calendar_release_id": evidence["calendar"]["release_id"], "schedule_assignment_id": evidence["schedule"]["assignment"]["assignment_id"], "schedule_policy_id": evidence["schedule"]["policy"]["policy_id"], "workforce_authority_hash": workforce["authority_hash"], "evidence_set_hash": evidence_set_hash}
        value = {**identity, **result, "day_revision_id": str(uuid4()), "operation_id": _identity(payload.get("operation_id"), "operation_id"), "reconciled_at": self.clock()}
        from .leave_cancellation import leave_effect_set_hash
        value["leave_effect_set_hash"] = leave_effect_set_hash(evidence["leave_events"])
        value["semantic_hash"] = semantic_sha256_hash_ref({"domain": "nex.hr.attendance-day-revision.v1", **_jsonable({k: v for k, v in value.items() if k not in {"operation_id", "reconciled_at"}})})
        return {**self.store.put(value), "replayed": False}

    def get_current(self, *, tenant_id: str, company_id: str, employee_ref: str, business_date: str) -> dict[str, Any]:
        result = self.store.latest(_identity(tenant_id, "tenant_id"), _identity(company_id, "company_id"), _identity(employee_ref, "employee_ref"), _date(business_date, "business_date"))
        if result is None: raise DailyAttendanceError("ATTENDANCE_DAY_NOT_FOUND", "attendance day is not reconciled", 404)
        return result


class StaticWorkforceAuthorityResolver:
    def __init__(self, values: dict[tuple[str, str, str, date], dict[str, Any]]) -> None: self.values = values
    def resolve(self, tenant_id, company_id, employee_ref, business_date, receipt=None):
        return deepcopy(self.values.get((tenant_id, company_id, employee_ref, business_date), {"active": False, "authority_hash": "sha256:" + "0" * 64}))


class SignedWorkforceReceiptResolver:
    def resolve(
        self,
        tenant_id: str,
        company_id: str,
        employee_ref: str,
        business_date: date,
        receipt: object | None = None,
    ) -> dict[str, Any]:
        if not isinstance(receipt, dict):
            raise DailyAttendanceError(
                "WORKFORCE_RECEIPT_REQUIRED",
                "EOS workforce authority receipt is required",
                409,
            )
        fields = {
            "tenant_id": _identity(receipt.get("tenant_id"), "tenant_id"),
            "company_id": _identity(receipt.get("company_id"), "company_id"),
            "employee_ref": _identity(receipt.get("employee_ref"), "employee_ref"),
            "business_date": _date(receipt.get("business_date"), "business_date"),
            "active": receipt.get("active") is True,
            "organization_ref": _identity(
                receipt.get("organization_ref"), "organization_ref"
            ),
            "authority_revision": int(receipt.get("authority_revision", 0)),
        }
        if (
            fields["tenant_id"],
            fields["company_id"],
            fields["employee_ref"],
            fields["business_date"],
        ) != (tenant_id, company_id, employee_ref, business_date):
            raise DailyAttendanceError(
                "WORKFORCE_RECEIPT_SCOPE_MISMATCH",
                "workforce receipt is outside the requested scope",
                409,
            )
        if fields["authority_revision"] <= 0:
            raise DailyAttendanceError(
                "WORKFORCE_RECEIPT_INVALID",
                "workforce authority revision must be positive",
            )
        expected = workforce_authority_hash(fields)
        if receipt.get("authority_hash") != expected:
            raise DailyAttendanceError(
                "WORKFORCE_RECEIPT_HASH_MISMATCH",
                "workforce authority receipt hash is invalid",
                409,
            )
        return {**fields, "authority_hash": expected}


def workforce_authority_hash(value: dict[str, Any]) -> str:
    fields = {
        key: value[key]
        for key in (
            "tenant_id",
            "company_id",
            "employee_ref",
            "business_date",
            "active",
            "organization_ref",
            "authority_revision",
        )
    }
    return semantic_sha256_hash_ref(
        {"domain": "nex.hr.eos-workforce-authority.v1", **_jsonable(fields)}
    )


class InMemoryDailyEvidenceSource:
    def __init__(self, values: dict[tuple[str, str, str, date], dict[str, Any]]) -> None: self.values = values
    def collect(self, tenant_id, company_id, employee_ref, business_date): return deepcopy(self.values.get((tenant_id, company_id, employee_ref, business_date), {}))


class InMemoryDayRevisionStore:
    def __init__(self) -> None:
        self.values: list[dict[str, Any]] = []
        self._lock = RLock()
    @contextmanager
    def transaction(self, scope):
        with self._lock: yield self
    def get_by_evidence_hash(self, tenant_id, company_id, employee_ref, business_date, evidence_set_hash): return next((deepcopy(v) for v in self.values if (v["tenant_id"], v["company_id"], v["employee_ref"], v["business_date"], v["evidence_set_hash"]) == (tenant_id, company_id, employee_ref, business_date, evidence_set_hash)), None)
    def latest(self, tenant_id, company_id, employee_ref, business_date):
        values = [v for v in self.values if (v["tenant_id"], v["company_id"], v["employee_ref"], v["business_date"]) == (tenant_id, company_id, employee_ref, business_date)]
        return deepcopy(max(values, key=lambda v: v["revision"])) if values else None
    def put(self, value): self.values.append(deepcopy(value)); return deepcopy(value)


class SqlAlchemyDayRevisionStore:
    def __init__(self, sessions: sessionmaker[Session]) -> None: self._sessions = sessions
    def transaction(self, scope):
        from .attendance_transactions import store_transaction
        return store_transaction(self, scope)
    def get_by_evidence_hash(self, tenant_id, company_id, employee_ref, business_date, evidence_set_hash): return self._one("""SELECT * FROM hr_attendance_day_revision WHERE tenant_id=:tenant_id AND company_id=:company_id AND employee_ref=:employee_ref AND business_date=:business_date AND evidence_set_hash=:evidence_set_hash""", locals())
    def latest(self, tenant_id, company_id, employee_ref, business_date): return self._one("""SELECT * FROM hr_attendance_day_revision WHERE tenant_id=:tenant_id AND company_id=:company_id AND employee_ref=:employee_ref AND business_date=:business_date ORDER BY revision DESC LIMIT 1""", locals())
    def put(self, value):
        try:
            with self._sessions.begin() as session:
                period_start = value["business_date"].replace(day=1)
                period_end = period_start.replace(day=monthrange(period_start.year, period_start.month)[1])
                closed = session.execute(text("""SELECT close_state FROM hr_attendance_period_close
                    WHERE tenant_id=:tenant_id AND company_id=:company_id AND period_start=:period_start AND period_end=:period_end
                    ORDER BY revision DESC LIMIT 1"""), {**value, "period_start": period_start, "period_end": period_end}).scalar_one_or_none()
                if closed == "CLOSED":
                    raise DailyAttendanceError("ATTENDANCE_PERIOD_CLOSED", "Reopen the month before appending a corrected day", 409)
                session.execute(text("""INSERT INTO hr_attendance_day_revision
                    (day_revision_id, operation_id, tenant_id, company_id, employee_ref,
                     business_date, revision, supersedes_revision_id, calendar_release_id,
                     schedule_assignment_id, schedule_policy_id, workforce_authority_hash,
                     evidence_set_hash, presence_class, schedule_class, pay_class,
                     capacity_class, review_state, required_minutes, recognized_minutes,
                     paid_leave_minutes, unpaid_minutes, project_claimable_minutes,
                     non_project_paid_minutes, unresolved_codes, reconciled_at, semantic_hash, leave_effect_set_hash)
                    VALUES (:day_revision_id, :operation_id, :tenant_id, :company_id,
                     :employee_ref, :business_date, :revision, :supersedes_revision_id,
                     :calendar_release_id, :schedule_assignment_id, :schedule_policy_id,
                     :workforce_authority_hash, :evidence_set_hash, :presence_class,
                     :schedule_class, :pay_class, :capacity_class, :review_state,
                     :required_minutes, :recognized_minutes, :paid_leave_minutes,
                     :unpaid_minutes, :project_claimable_minutes,
                     :non_project_paid_minutes, CAST(:unresolved_codes AS jsonb),
                     :reconciled_at, :semantic_hash, :leave_effect_set_hash)"""), {**value, "leave_effect_set_hash": value.get("leave_effect_set_hash"), "unresolved_codes": __import__("json").dumps(value["unresolved_codes"])})
        except IntegrityError as exc: raise DailyAttendanceError("ATTENDANCE_DAY_CONFLICT", "attendance day revision conflicts", 409) from exc
        return deepcopy(value)
    def _one(self, statement, values):
        with self._sessions() as session: row = session.execute(text(statement), values).mappings().one_or_none()
        return dict(row) if row is not None else None


class SqlAlchemyDailyEvidenceSource:
    def __init__(self, sessions: sessionmaker[Session]) -> None: self._sessions = sessions
    def in_session(self, session):
        from .attendance_transactions import BoundSessions
        return type(self)(BoundSessions(session))
    def collect(self, tenant_id, company_id, employee_ref, business_date):
        from .attendance_effect_evidence import collect_day_effects
        from .attendance_schedule import schedule_window
        with self._sessions() as session:
            calendar = session.execute(text("""SELECT r.*, d.calendar_date, d.day_kind, d.required_minutes AS day_required_minutes, d.semantic_hash AS day_semantic_hash FROM hr_work_calendar_release r JOIN hr_work_calendar_day d ON d.release_id=r.release_id WHERE r.tenant_id=:tenant_id AND r.company_id=:company_id AND d.calendar_date=:business_date AND r.effective_from<=:business_date AND r.effective_until>=:business_date ORDER BY r.revision DESC LIMIT 1"""), locals()).mappings().one_or_none()
            assignment = session.execute(text("""SELECT a.* FROM hr_employee_schedule_assignment a WHERE a.tenant_id=:tenant_id AND a.company_id=:company_id AND a.employee_ref=:employee_ref AND a.effective_from<=:business_date AND (a.effective_until IS NULL OR a.effective_until>=:business_date) LIMIT 1"""), locals()).mappings().one_or_none()
            policy = None if assignment is None else session.execute(text("SELECT * FROM hr_work_schedule_policy WHERE policy_id=:policy_id AND tenant_id=:tenant_id AND company_id=:company_id"), {"policy_id": assignment["policy_id"], "tenant_id": tenant_id, "company_id": company_id}).mappings().one_or_none()
            if policy is None or calendar is None: return {"calendar": dict(calendar) if calendar else None, "schedule": None, "events": [], "leave_events": [], "exceptions": []}
            window = schedule_window(business_date, calendar, assignment, policy)
            start, end = window["collection_start"], window["collection_end"]
            params = {"tenant_id": tenant_id, "company_id": company_id, "employee_ref": employee_ref, "start": start, "end": end, "business_date": business_date}
            events = session.execute(text("""SELECT event_id,event_type,occurred_at,semantic_hash,is_late,is_out_of_order FROM hr_attendance_event WHERE tenant_id=:tenant_id AND company_id=:company_id AND employee_ref=:employee_ref AND occurred_at>=:start AND occurred_at<:end ORDER BY occurred_at,event_id"""), params).mappings().all()
            leave, exceptions = collect_day_effects(session, {"tenant_id": tenant_id, "company_id": company_id, "employee_ref": employee_ref}, business_date, window)
        return {"calendar": dict(calendar), "schedule": {"assignment": dict(assignment), "policy": dict(policy), "window": window}, "events": [dict(v) for v in events], "leave_events": [dict(v) for v in leave], "exceptions": [dict(v) for v in exceptions]}


def _derive(evidence):
    if "window" in evidence["schedule"]:
        from .attendance_day_math import derive_scheduled_day
        return derive_scheduled_day(evidence)
    calendar = evidence["calendar"]; policy = evidence["schedule"]["policy"]; events = evidence["events"]; leave = evidence["leave_events"]; exceptions = evidence["exceptions"]
    required = int(calendar["day_required_minutes"] if "day_required_minutes" in calendar else calendar["required_minutes"])
    ins = [v for v in events if v["event_type"] == "ACCESS_IN"]; outs = [v for v in events if v["event_type"] == "ACCESS_OUT"]
    offsite = [v for v in exceptions if v["exception_kind"] in OFFSITE_KINDS]
    paid_leave = sum(int(v["quantity_minutes"]) for v in leave if v["event_kind"] == "USE" and v["leave_class"] in PAID_LEAVE_CLASSES)
    unpaid = sum(int(v["quantity_minutes"]) for v in leave if v["event_kind"] == "USE" and v["leave_class"] == "UNPAID_LEAVE")
    unresolved: list[str] = []
    if ins and outs:
        presence = "ONSITE"; duration = max(0, int((max(v["occurred_at"] for v in outs) - min(v["occurred_at"] for v in ins)).total_seconds() // 60) - int(policy["break_minutes"])); recognized = min(1440, duration)
    elif offsite:
        presence = "APPROVED_OFFSITE"; recognized = min(required, sum(int(v.get("recognized_minutes") or 0) for v in offsite))
    elif events:
        presence = "INCOMPLETE_EVIDENCE"; recognized = 0; unresolved.append("INCOMPLETE_EVIDENCE")
    elif paid_leave + unpaid >= required:
        presence = "NO_EVIDENCE"; recognized = 0
    else:
        presence = "NO_EVIDENCE"; recognized = 0; unresolved.append("ABSENCE_CANDIDATE")
    if required == 0: schedule_class = "NOT_APPLICABLE"
    elif presence in {"NO_EVIDENCE", "INCOMPLETE_EVIDENCE"}: schedule_class = "NOT_APPLICABLE"
    else: schedule_class = "ON_TIME"
    if unpaid: pay_class = "UNPAID"
    elif paid_leave and not recognized: pay_class = "PAID_LEAVE"
    elif recognized: pay_class = "PAID_WORK"
    else: pay_class = "UNRESOLVED"
    project_claimable = min(required, recognized)
    non_project_paid = min(required, paid_leave)
    if unresolved: capacity_class = "UNRESOLVED"; review = "UNRESOLVED"
    elif project_claimable: capacity_class = "PROJECT_CLAIMABLE"; review = "AUTOMATIC"
    elif non_project_paid: capacity_class = "NON_PROJECT_PAID"; review = "AUTOMATIC"
    else: capacity_class = "UNAVAILABLE"; review = "AUTOMATIC"
    return {"presence_class": presence, "schedule_class": schedule_class, "pay_class": pay_class, "capacity_class": capacity_class, "review_state": review, "required_minutes": required, "recognized_minutes": recognized, "paid_leave_minutes": min(1440, paid_leave), "unpaid_minutes": min(1440, unpaid), "project_claimable_minutes": project_claimable, "non_project_paid_minutes": non_project_paid, "unresolved_codes": unresolved}


def _require_evidence(evidence):
    if not isinstance(evidence.get("calendar"), dict): raise DailyAttendanceError("CALENDAR_AUTHORITY_MISSING", "effective calendar is required", 409)
    if not isinstance(evidence.get("schedule"), dict): raise DailyAttendanceError("SCHEDULE_AUTHORITY_MISSING", "effective schedule is required", 409)
def _identity(value, field):
    if not isinstance(value, str) or not value.strip() or value != value.strip(): raise DailyAttendanceError("ATTENDANCE_DAY_FIELD_INVALID", f"{field} is invalid")
    return value
def _date(value, field):
    try: return value if isinstance(value, date) and not isinstance(value, datetime) else date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc: raise DailyAttendanceError("ATTENDANCE_DAY_DATE_INVALID", f"{field} is invalid") from exc
def _hash_ref(value): return isinstance(value, str) and value.startswith("sha256:") and len(value) == 71
def _jsonable(value):
    if isinstance(value, (date, datetime)): return value.isoformat()
    if isinstance(value, dict): return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list): return [_jsonable(v) for v in value]
    return value
