from __future__ import annotations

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

PERIOD_PREVIEW_SCOPE = "hr:attendance-period:preview"
PERIOD_CLOSE_SCOPE = "hr:attendance-period:close"
PERIOD_REOPEN_SCOPE = "hr:attendance-period:reopen"
CAPACITY_READ_SCOPE = "hr:attendance-capacity:read"
PERIOD_ACTIONS = frozenset(
    {
        "HR.ATTENDANCE_PERIOD.PREVIEW_CLOSE",
        "HR.ATTENDANCE_PERIOD.CLOSE",
        "HR.ATTENDANCE_PERIOD.REOPEN",
        "HR.ATTENDANCE_CAPACITY.GET",
    }
)
TOTAL_FIELDS = (
    "scheduled_regular_minutes",
    "recognized_regular_work_minutes",
    "project_claimable_minutes",
    "paid_non_project_minutes",
    "paid_leave_minutes",
    "unpaid_absence_minutes",
    "approved_overtime_minutes",
    "unresolved_minutes",
)


class MonthlyAttendanceError(ValueError):
    def __init__(self, code: str, detail: str, status_code: int = 422) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status_code = status_code


class MonthlyAttendanceEvidenceSource(Protocol):
    def collect(
        self,
        tenant_id: str,
        company_id: str,
        employee_refs: tuple[str, ...],
        period_start: date,
        period_end: date,
    ) -> dict[str, Any]: ...


class MonthlyAttendanceStore(Protocol):
    def transaction(self, scope: dict[str, Any]) -> AbstractContextManager[Self]: ...

    def get_operation(self, operation_id: str) -> dict[str, Any] | None: ...

    def latest_close(
        self,
        tenant_id: str,
        company_id: str,
        period_start: date,
        period_end: date,
    ) -> dict[str, Any] | None: ...

    def put_close(
        self, close: dict[str, Any], snapshots: list[dict[str, Any]]
    ) -> dict[str, Any]: ...

    def get_capacity(
        self,
        tenant_id: str,
        company_id: str,
        employee_ref: str,
        period_start: date,
        period_end: date,
    ) -> dict[str, Any] | None: ...

    def get_snapshot_basis(
        self, tenant_id: str, company_id: str, employee_ref: str,
        period_start: date, period_end: date,
    ) -> dict[str, Any] | None: ...


@dataclass
class MonthlyAttendanceService:
    source: MonthlyAttendanceEvidenceSource
    store: MonthlyAttendanceStore
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    authority_binding_hash: str | None = None
    roster_binding_hash: str | None = None
    roster_basis: dict[str, Any] | None = None
    confirmed_preview_hash: str | None = None
    expected_close_id: str | None = None
    serialized: bool = False

    def preview(self, payload: dict[str, Any]) -> dict[str, Any]:
        scope = self._scope(payload, "HR.ATTENDANCE_PERIOD.PREVIEW_CLOSE")
        if not self.serialized:
            from .attendance_transactions import bind_source
            with self.store.transaction(scope) as store:
                return replace(self, store=store, source=bind_source(self.source, store), serialized=True).preview(payload)
        return self._preview_scope(scope)

    def close(self, payload: dict[str, Any]) -> dict[str, Any]:
        operation_id = _identity(payload.get("operation_id"), "operation_id")
        scope = self._scope(payload, "HR.ATTENDANCE_PERIOD.CLOSE")
        if not self.serialized:
            from .attendance_transactions import bind_source
            with self.store.transaction(scope) as store:
                return replace(self, store=store, source=bind_source(self.source, store), serialized=True).close(payload)
        existing = self.store.get_operation(operation_id)
        if existing is not None and self.confirmed_preview_hash is not None:
            if any(existing[key] != scope[key] for key in ("tenant_id", "company_id", "period_start", "period_end")) or existing["decided_by"] != scope["actor_ref"] or existing["close_state"] != "CLOSED" or preview_hash(existing) != self.confirmed_preview_hash:
                raise MonthlyAttendanceError("ATTENDANCE_PERIOD_OPERATION_CONFLICT", "Persisted close differs from confirmed request", 409)
            return {**existing, "replayed": True}
        preview = self._preview_scope(scope)
        if self.confirmed_preview_hash is not None and preview["preview_hash"] != self.confirmed_preview_hash:
            raise MonthlyAttendanceError("ATTENDANCE_PREVIEW_STALE", "Preview changed before close", 409)
        if not preview["ready_to_close"]:
            raise MonthlyAttendanceError(
                "ATTENDANCE_PERIOD_UNRESOLVED",
                "attendance period has unresolved employee-day evidence",
                409,
            )
        policy_hash = preview["policy_hash"] if self.roster_basis is not None else _hash_ref(payload.get("policy_hash"), "policy_hash")
        existing = self.store.get_operation(operation_id)
        if existing is not None:
            expected = {
                "tenant_id": scope["tenant_id"],
                "company_id": scope["company_id"],
                "period_start": scope["period_start"],
                "period_end": scope["period_end"],
                "close_state": "CLOSED",
                "roster_hash": preview["roster_hash"],
                "daily_revision_set_hash": preview["daily_revision_set_hash"],
                "policy_hash": policy_hash,
                "authority_hash": scope["authority_hash"],
                "employee_count": preview["employee_count"],
                "unresolved_count": preview["unresolved_count"],
                **preview["totals"],
                "decided_by": scope["actor_ref"],
            }
            if any(existing.get(key) != value for key, value in expected.items()):
                raise MonthlyAttendanceError(
                    "ATTENDANCE_PERIOD_OPERATION_CONFLICT",
                    "operation identity was reused with different close semantics",
                    409,
                )
            return {**existing, "replayed": True}
        latest = self.store.latest_close(
            scope["tenant_id"],
            scope["company_id"],
            scope["period_start"],
            scope["period_end"],
        )
        if latest is not None and latest["close_state"] == "CLOSED":
            raise MonthlyAttendanceError(
                "ATTENDANCE_PERIOD_ALREADY_CLOSED",
                "attendance period must be reopened before another close revision",
                409,
            )
        revision = 1 if latest is None else int(latest["revision"]) + 1
        close_semantics = {
            "tenant_id": scope["tenant_id"],
            "company_id": scope["company_id"],
            "period_start": scope["period_start"],
            "period_end": scope["period_end"],
            "revision": revision,
            "supersedes_close_id": None if latest is None else latest["close_id"],
            "close_state": "CLOSED",
            "roster_hash": preview["roster_hash"],
            "daily_revision_set_hash": preview["daily_revision_set_hash"],
            "policy_hash": policy_hash,
            "authority_hash": scope["authority_hash"],
            "employee_count": preview["employee_count"],
            "unresolved_count": preview["unresolved_count"],
            **preview["totals"],
            "decided_by": scope["actor_ref"],
            "decision_reason": None,
        }
        semantic_hash = closed_month_semantic_hash(close_semantics)
        close_id = str(uuid4())
        now = self.clock()
        close = {
            **close_semantics,
            "close_id": close_id,
            "operation_id": operation_id,
            "recorded_at": now,
            "semantic_hash": semantic_hash,
        }
        snapshots = [
            _closed_snapshot(item, close_id=close_id, close_revision=revision)
            for item in preview["employee_snapshots"]
        ]
        return {**self.store.put_close(close, snapshots), "replayed": False}

    def reopen(self, payload: dict[str, Any]) -> dict[str, Any]:
        operation_id = _identity(payload.get("operation_id"), "operation_id")
        scope = self._scope(payload, "HR.ATTENDANCE_PERIOD.REOPEN")
        if not self.serialized:
            from .attendance_transactions import bind_source
            with self.store.transaction(scope) as store:
                return replace(self, store=store, source=bind_source(self.source, store), serialized=True).reopen(payload)
        reason = _identity(payload.get("reason"), "reason", max_length=1000)
        existing = self.store.get_operation(operation_id)
        if existing is not None:
            expected = {
                "tenant_id": scope["tenant_id"],
                "company_id": scope["company_id"],
                "period_start": scope["period_start"],
                "period_end": scope["period_end"],
                "close_state": "REOPENED",
                "authority_hash": scope["authority_hash"],
                "decided_by": scope["actor_ref"],
                "decision_reason": reason,
            }
            if self.expected_close_id is not None and existing["supersedes_close_id"] != self.expected_close_id:
                raise MonthlyAttendanceError("ATTENDANCE_PERIOD_OPERATION_CONFLICT", "Reopen target differs from persisted request", 409)
            if any(existing.get(key) != value for key, value in expected.items()):
                raise MonthlyAttendanceError(
                    "ATTENDANCE_PERIOD_OPERATION_CONFLICT",
                    "operation identity was reused with different reopen semantics",
                    409,
                )
            return {**existing, "replayed": True}
        latest = self.store.latest_close(
            scope["tenant_id"],
            scope["company_id"],
            scope["period_start"],
            scope["period_end"],
        )
        if latest is None or latest["close_state"] != "CLOSED":
            raise MonthlyAttendanceError(
                "ATTENDANCE_PERIOD_NOT_CLOSED",
                "only the latest closed period may be reopened",
                409,
            )
        if self.expected_close_id is not None and latest["close_id"] != self.expected_close_id:
            raise MonthlyAttendanceError("ATTENDANCE_REOPEN_STALE", "Latest close changed before reopen", 409)
        semantics = {
            key: latest[key]
            for key in (
                "tenant_id",
                "company_id",
                "period_start",
                "period_end",
                "roster_hash",
                "daily_revision_set_hash",
                "policy_hash",
                "employee_count",
                "unresolved_count",
                *TOTAL_FIELDS,
            )
        }
        semantics.update(
            {
                "revision": int(latest["revision"]) + 1,
                "supersedes_close_id": latest["close_id"],
                "close_state": "REOPENED",
                "authority_hash": scope["authority_hash"],
                "decided_by": scope["actor_ref"],
                "decision_reason": reason,
            }
        )
        semantic_hash = semantic_sha256_hash_ref(
            {"domain": "nex.hr.attendance-period-close.v1", **_jsonable(semantics)}
        )
        close = {
            **semantics,
            "close_id": str(uuid4()),
            "operation_id": operation_id,
            "recorded_at": self.clock(),
            "semantic_hash": semantic_hash,
        }
        return {**self.store.put_close(close, []), "replayed": False}

    def get_capacity(self, payload: dict[str, Any]) -> dict[str, Any]:
        scope = self._scope(
            payload, "HR.ATTENDANCE_CAPACITY.GET", require_roster=False
        )
        employee_ref = _identity(payload.get("employee_ref"), "employee_ref")
        permitted = set(scope["permitted_employee_refs"])
        if employee_ref not in permitted:
            raise MonthlyAttendanceError(
                "ATTENDANCE_CAPACITY_AUTHORITY_DENIED",
                "employee is outside the admitted capacity projection",
                403,
            )
        value = self.store.get_capacity(
            scope["tenant_id"],
            scope["company_id"],
            employee_ref,
            scope["period_start"],
            scope["period_end"],
        )
        if value is None:
            raise MonthlyAttendanceError(
                "ATTENDANCE_CAPACITY_NOT_FOUND",
                "closed monthly capacity snapshot was not found",
                404,
            )
        return {
            key: value[key]
            for key in (
                "tenant_id",
                "company_id",
                "employee_ref",
                "period_start",
                "period_end",
                "close_revision",
                *TOTAL_FIELDS,
                "day_revision_set_hash",
                "completeness_state",
                "semantic_hash",
            )
        }

    def _scope(
        self, payload: dict[str, Any], action: str, *, require_roster: bool = True
    ) -> dict[str, Any]:
        tenant_id = _identity(payload.get("tenant_id"), "tenant_id")
        company_id = _identity(payload.get("company_id"), "company_id")
        period_start = _date(payload.get("period_start"), "period_start")
        period_end = _date(payload.get("period_end"), "period_end")
        if period_end < period_start or period_start.day != 1:
            raise MonthlyAttendanceError(
                "ATTENDANCE_PERIOD_RANGE_INVALID",
                "period must start on day one and end on or after its start",
            )
        authority = _authority_receipt(
            payload.get("authority_receipt"),
            action=action,
            tenant_id=tenant_id,
            company_id=company_id,
            now=self.clock(),
        )
        roster = (
            _roster_receipt(
                payload.get("roster_receipt"),
                tenant_id=tenant_id,
                company_id=company_id,
                period_start=period_start,
                period_end=period_end,
            )
            if require_roster
            else {"employee_refs": (), "roster_hash": None}
        )
        return {
            "tenant_id": tenant_id,
            "company_id": company_id,
            "period_start": period_start,
            "period_end": period_end,
            "employee_refs": roster["employee_refs"],
            "permitted_employee_refs": authority["permitted_employee_refs"],
            "roster_hash": self.roster_binding_hash or roster["roster_hash"],
            "authority_hash": self.authority_binding_hash or authority["authority_hash"],
            "actor_ref": authority["actor_ref"],
        }

    def _preview_scope(self, scope: dict[str, Any]) -> dict[str, Any]:
        evidence = self.source.collect(
            scope["tenant_id"],
            scope["company_id"],
            scope["employee_refs"],
            scope["period_start"],
            scope["period_end"],
        )
        required_days = _required_days(evidence.get("required_days"))
        employee_days = None
        roster_hash = scope["roster_hash"]
        incomplete_employees = set()
        if self.roster_basis is not None:
            from .attendance_capacity import employee_requirements
            employee_days, roster_hash, incomplete_employees = employee_requirements(scope, evidence, self.roster_basis)
        rows = evidence.get("day_revisions")
        if not isinstance(rows, list):
            raise MonthlyAttendanceError(
                "ATTENDANCE_PERIOD_EVIDENCE_INVALID",
                "day revision evidence must be a list",
                409,
            )
        current = {
            (row["employee_ref"], _date(row["business_date"], "business_date")): row
            for row in rows
        }
        if employee_days is not None:
            for (employee, day), row in current.items():
                expected = employee_days.get(employee, {}).get(day)
                if expected is not None and (
                    int(row["required_minutes"]) != expected
                    or int(row["project_claimable_minutes"]) + int(row["non_project_paid_minutes"]) + int(row["unpaid_minutes"]) > expected
                ):
                    raise MonthlyAttendanceError("PERIOD_DAY_SOURCE_MISMATCH", "Day revision differs from effective capacity authority", 409)
        snapshots = [
            _employee_preview(
                tenant_id=scope["tenant_id"],
                company_id=scope["company_id"],
                employee_ref=employee_ref,
                period_start=scope["period_start"],
                period_end=scope["period_end"],
                required_days=required_days if employee_days is None else employee_days[employee_ref],
                current=current,
                force_unresolved=employee_ref in incomplete_employees,
            )
            for employee_ref in scope["employee_refs"]
            if employee_days is None or employee_ref in employee_days
        ]
        totals = {field: sum(item[field] for item in snapshots) for field in TOTAL_FIELDS}
        unresolved = sum(1 for item in snapshots if item["completeness_state"] != "COMPLETE")
        revision_hashes = sorted(
            row["semantic_hash"]
            for row in current.values()
            if row["employee_ref"] in scope["employee_refs"]
            and (employee_days is None or _date(row["business_date"], "business_date") in employee_days.get(row["employee_ref"], {}))
        )
        result = {
            "tenant_id": scope["tenant_id"],
            "company_id": scope["company_id"],
            "period_start": scope["period_start"],
            "period_end": scope["period_end"],
            "roster_hash": roster_hash,
            "daily_revision_set_hash": semantic_sha256_hash_ref(
                {
                    "domain": "nex.hr.attendance-period-day-set.v1",
                    "revision_hashes": revision_hashes,
                }
            ),
            "employee_count": len(snapshots),
            "unresolved_count": unresolved,
            "ready_to_close": unresolved == 0,
            "totals": totals,
            "employee_snapshots": snapshots,
        }
        result["policy_hash"] = semantic_sha256_hash_ref({"domain": "nex.hr.released-attendance-policy-set.v1", "roster_policy_binding": roster_hash})
        result["preview_hash"] = preview_hash(result)
        return result


class InMemoryMonthlyAttendanceEvidenceSource:
    def __init__(self, required_dates: tuple[date, ...], rows: list[dict[str, Any]]) -> None:
        self.required_days = [
            {"business_date": item, "required_minutes": 480}
            for item in required_dates
        ]
        self.rows = rows

    def collect(self, tenant_id, company_id, employee_refs, period_start, period_end):
        return {
            **({"calendar_days": deepcopy(self.calendar_days), "schedules": deepcopy(self.schedules)} if hasattr(self, "calendar_days") else {}),
            "required_days": deepcopy(self.required_days),
            "day_revisions": [
                deepcopy(row)
                for row in self.rows
                if row["tenant_id"] == tenant_id
                and row["company_id"] == company_id
                and row["employee_ref"] in employee_refs
                and period_start <= row["business_date"] <= period_end
            ],
        }


class InMemoryMonthlyAttendanceStore:
    def __init__(self) -> None:
        self.closes: list[dict[str, Any]] = []
        self._lock = RLock()
        self.snapshots: list[dict[str, Any]] = []

    def get_operation(self, operation_id):
        value = next((deepcopy(v) for v in self.closes if v["operation_id"] == operation_id), None)
        return None if value is None else {**value, "snapshots": deepcopy([item for item in self.snapshots if item["close_id"] == value["close_id"]])}

    @contextmanager
    def transaction(self, scope):
        with self._lock: yield self

    def latest_close(self, tenant_id, company_id, period_start, period_end):
        values = [
            item
            for item in self.closes
            if (
                item["tenant_id"],
                item["company_id"],
                item["period_start"],
                item["period_end"],
            )
            == (tenant_id, company_id, period_start, period_end)
        ]
        return deepcopy(max(values, key=lambda value: value["revision"])) if values else None

    def put_close(self, close, snapshots):
        self.closes.append(deepcopy(close))
        self.snapshots.extend(deepcopy(snapshots))
        return {**deepcopy(close), "snapshots": deepcopy(snapshots)}

    def get_capacity(self, tenant_id, company_id, employee_ref, period_start, period_end):
        latest = self.latest_close(tenant_id, company_id, period_start, period_end)
        if latest is None or latest["close_state"] != "CLOSED":
            return None
        values = [
            item
            for item in self.snapshots
            if (
                item["tenant_id"],
                item["company_id"],
                item["employee_ref"],
                item["period_start"],
                item["period_end"],
            )
            == (tenant_id, company_id, employee_ref, period_start, period_end)
            and item["close_id"] == latest["close_id"]
        ]
        return deepcopy(max(values, key=lambda value: value["close_revision"])) if values else None

    def get_snapshot_basis(self, tenant_id, company_id, employee_ref, period_start, period_end):
        with self._lock:
            close = self.latest_close(tenant_id, company_id, period_start, period_end)
            if close is None:
                return None
            snapshot = self.get_capacity(tenant_id, company_id, employee_ref, period_start, period_end)
            return {"close": close, "snapshot": snapshot}


class SqlAlchemyMonthlyAttendanceEvidenceSource:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def in_session(self, session):
        from .attendance_transactions import BoundSessions
        return type(self)(BoundSessions(session))

    def collect(self, tenant_id, company_id, employee_refs, period_start, period_end):
        if not employee_refs:
            return {"required_days": [], "day_revisions": []}
        with self._sessions() as session:
            required = session.execute(
                text(
                    """SELECT DISTINCT ON (d.calendar_date)
                        d.calendar_date AS business_date, d.required_minutes,
                        d.calendar_date, d.required_minutes AS day_required_minutes,
                        d.semantic_hash, r.release_id, r.effective_from,
                        r.effective_until, r.timezone_name
                    FROM hr_work_calendar_day d
                    JOIN hr_work_calendar_release r ON r.release_id=d.release_id
                    WHERE r.tenant_id=:tenant_id AND r.company_id=:company_id
                      AND d.calendar_date BETWEEN :period_start AND :period_end
                      AND d.calendar_date BETWEEN r.effective_from AND r.effective_until
                    ORDER BY d.calendar_date, r.revision DESC"""
                ),
                locals(),
            ).mappings().all()
            schedules = session.execute(text("""SELECT to_jsonb(a) AS assignment,to_jsonb(p) AS policy
                FROM hr_employee_schedule_assignment a JOIN hr_work_schedule_policy p
                ON p.policy_id=a.policy_id AND p.tenant_id=a.tenant_id AND p.company_id=a.company_id
                WHERE a.tenant_id=:tenant_id AND a.company_id=:company_id
                AND a.employee_ref=ANY(:employee_refs) AND a.effective_from<=:period_end
                AND (a.effective_until IS NULL OR a.effective_until>=:period_start)
                ORDER BY a.employee_ref,a.effective_from,a.assignment_id"""),
                {"tenant_id": tenant_id, "company_id": company_id, "employee_refs": list(employee_refs),
                 "period_start": period_start, "period_end": period_end}).mappings().all()
            rows = session.execute(
                text(
                    """SELECT DISTINCT ON (employee_ref, business_date) d.*,
                    EXISTS (SELECT 1 FROM hr_approval_effect_receipt r
                        WHERE r.tenant_id=d.tenant_id AND r.company_id=d.company_id
                        AND r.employee_ref=d.employee_ref
                        AND r.source_schema_version='eos.hr-leave-cancellation.v1'
                        AND r.entitlement_period_start<=d.business_date
                        AND r.entitlement_period_end>=d.business_date) AS has_leave_cancellation
                    FROM hr_attendance_day_revision d
                    WHERE tenant_id=:tenant_id AND company_id=:company_id
                      AND employee_ref = ANY(:employee_refs)
                      AND business_date BETWEEN :period_start AND :period_end
                    ORDER BY employee_ref, business_date, revision DESC"""
                ),
                {
                    "tenant_id": tenant_id,
                    "company_id": company_id,
                    "employee_refs": list(employee_refs),
                    "period_start": period_start,
                    "period_end": period_end,
                },
            ).mappings().all()
            from .attendance_transactions import BoundSessions
            from .daily_attendance import SqlAlchemyDailyEvidenceSource
            from .leave_cancellation import leave_effect_set_hash
            source = SqlAlchemyDailyEvidenceSource(BoundSessions(session))
            checked_rows = []
            for row in rows:
                value = dict(row)
                if value.pop("has_leave_cancellation"):
                    day = source.collect(tenant_id, company_id, row["employee_ref"], row["business_date"])
                    events = day["leave_events"]
                    if any("cancellations" in item for item in events) and row["leave_effect_set_hash"] != leave_effect_set_hash(events):
                        raise MonthlyAttendanceError("PERIOD_LEAVE_EVIDENCE_STALE", "Reconcile cancelled leave before closing the month", 409)
                checked_rows.append(value)
        return {
            "required_days": [dict(row) for row in required if row["required_minutes"] > 0],
            "calendar_days": [dict(row) for row in required],
            "schedules": [dict(row) for row in schedules],
            "day_revisions": checked_rows,
        }


class SqlAlchemyMonthlyAttendanceStore:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def get_operation(self, operation_id):
        value = self._one(
            "SELECT * FROM hr_attendance_period_close WHERE operation_id=:operation_id",
            {"operation_id": operation_id},
        )
        if value is not None:
            with self._sessions() as session:
                value["snapshots"] = [dict(row) for row in session.execute(text("SELECT * FROM hr_monthly_attendance_capacity_snapshot WHERE close_id=:close_id ORDER BY employee_ref"), value).mappings().all()]
        return value

    def transaction(self, scope):
        from .attendance_transactions import store_transaction
        return store_transaction(self, scope)

    def latest_close(self, tenant_id, company_id, period_start, period_end):
        return self._one(
            """SELECT * FROM hr_attendance_period_close
            WHERE tenant_id=:tenant_id AND company_id=:company_id
              AND period_start=:period_start AND period_end=:period_end
            ORDER BY revision DESC LIMIT 1""",
            locals(),
        )

    def put_close(self, close, snapshots):
        try:
            with self._sessions.begin() as session:
                session.execute(
                    text(
                        """INSERT INTO hr_attendance_period_close
                        (close_id,operation_id,tenant_id,company_id,period_start,
                         period_end,revision,supersedes_close_id,close_state,
                         roster_hash,daily_revision_set_hash,policy_hash,
                         authority_hash,employee_count,unresolved_count,
                         scheduled_regular_minutes,recognized_regular_work_minutes,
                         project_claimable_minutes,paid_non_project_minutes,
                         paid_leave_minutes,unpaid_absence_minutes,
                         approved_overtime_minutes,unresolved_minutes,decided_by,
                         decision_reason,recorded_at,semantic_hash)
                        VALUES
                        (:close_id,:operation_id,:tenant_id,:company_id,:period_start,
                         :period_end,:revision,:supersedes_close_id,:close_state,
                         :roster_hash,:daily_revision_set_hash,:policy_hash,
                         :authority_hash,:employee_count,:unresolved_count,
                         :scheduled_regular_minutes,:recognized_regular_work_minutes,
                         :project_claimable_minutes,:paid_non_project_minutes,
                         :paid_leave_minutes,:unpaid_absence_minutes,
                         :approved_overtime_minutes,:unresolved_minutes,:decided_by,
                         :decision_reason,:recorded_at,:semantic_hash)"""
                    ),
                    close,
                )
                for snapshot in snapshots:
                    session.execute(
                        text(
                            """INSERT INTO hr_monthly_attendance_capacity_snapshot
                            (snapshot_id,close_id,tenant_id,company_id,employee_ref,
                             period_start,period_end,close_revision,
                             scheduled_regular_minutes,recognized_regular_work_minutes,
                             project_claimable_minutes,paid_non_project_minutes,
                             paid_leave_minutes,unpaid_absence_minutes,
                             approved_overtime_minutes,unresolved_minutes,
                             day_revision_set_hash,completeness_state,semantic_hash)
                            VALUES
                            (:snapshot_id,:close_id,:tenant_id,:company_id,:employee_ref,
                             :period_start,:period_end,:close_revision,
                             :scheduled_regular_minutes,:recognized_regular_work_minutes,
                             :project_claimable_minutes,:paid_non_project_minutes,
                             :paid_leave_minutes,:unpaid_absence_minutes,
                             :approved_overtime_minutes,:unresolved_minutes,
                             :day_revision_set_hash,:completeness_state,:semantic_hash)"""
                        ),
                        snapshot,
                    )
        except IntegrityError as exc:
            raise MonthlyAttendanceError(
                "ATTENDANCE_PERIOD_CONFLICT",
                "attendance period close conflicts with existing authority",
                409,
            ) from exc
        return {**deepcopy(close), "snapshots": deepcopy(snapshots)}

    def get_capacity(self, tenant_id, company_id, employee_ref, period_start, period_end):
        return self._one(
            """SELECT s.* FROM hr_monthly_attendance_capacity_snapshot s
            JOIN hr_attendance_period_close c ON c.close_id=s.close_id
            WHERE s.tenant_id=:tenant_id AND s.company_id=:company_id
              AND s.employee_ref=:employee_ref
              AND s.period_start=:period_start AND s.period_end=:period_end
              AND c.close_state='CLOSED'
              AND NOT EXISTS (
                  SELECT 1 FROM hr_attendance_period_close newer
                  WHERE newer.tenant_id=c.tenant_id AND newer.company_id=c.company_id
                    AND newer.period_start=c.period_start AND newer.period_end=c.period_end
                    AND newer.revision>c.revision
              )
            ORDER BY s.close_revision DESC LIMIT 1""",
            locals(),
        )

    def get_snapshot_basis(self, tenant_id, company_id, employee_ref, period_start, period_end):
        return self._one(
            """SELECT to_jsonb(c) AS close, to_jsonb(s) AS snapshot
            FROM hr_attendance_period_close c
            LEFT JOIN hr_monthly_attendance_capacity_snapshot s
              ON s.close_id=c.close_id AND s.tenant_id=c.tenant_id
             AND s.company_id=c.company_id AND s.period_start=c.period_start
             AND s.period_end=c.period_end AND s.employee_ref=:employee_ref
            WHERE c.tenant_id=:tenant_id AND c.company_id=:company_id
              AND c.period_start=:period_start AND c.period_end=:period_end
            ORDER BY c.revision DESC LIMIT 1""",
            locals(),
        )

    def _one(self, statement, values):
        with self._sessions() as session:
            row = session.execute(text(statement), values).mappings().one_or_none()
        return dict(row) if row is not None else None


def period_authority_hash(value: dict[str, Any]) -> str:
    fields = {
        key: value[key]
        for key in (
            "tenant_id",
            "company_id",
            "canonical_operation_id",
            "actor_ref",
            "active",
            "authority_revision",
            "issued_at",
            "expires_at",
            "permitted_employee_refs",
        )
    }
    fields["permitted_employee_refs"] = sorted(set(fields["permitted_employee_refs"]))
    return semantic_sha256_hash_ref(
        {"domain": "nex.hr.attendance-period-authority.v1", **_jsonable(fields)}
    )


def preview_hash(value):
    fields = {key: _jsonable(value[key]) for key in ("tenant_id", "company_id", "period_start", "period_end", "roster_hash", "daily_revision_set_hash", "policy_hash", "employee_count", "unresolved_count")}
    totals = value.get("totals", value)
    return semantic_sha256_hash_ref({"domain": "nex.hr.confirmed-month-preview.v1", **fields,
                                   "totals": {key: totals[key] for key in TOTAL_FIELDS}})


def roster_authority_hash(value: dict[str, Any]) -> str:
    fields = {
        key: value[key]
        for key in (
            "tenant_id",
            "company_id",
            "period_start",
            "period_end",
            "employee_refs",
            "authority_revision",
        )
    }
    fields["employee_refs"] = sorted(set(fields["employee_refs"]))
    return semantic_sha256_hash_ref(
        {"domain": "nex.hr.attendance-period-roster.v1", **_jsonable(fields)}
    )


def _authority_receipt(value, *, action, tenant_id, company_id, now):
    if not isinstance(value, dict):
        raise MonthlyAttendanceError("PERIOD_AUTHORITY_REQUIRED", "authority_receipt is required", 403)
    fields = {
        "tenant_id": _identity(value.get("tenant_id"), "tenant_id"),
        "company_id": _identity(value.get("company_id"), "company_id"),
        "canonical_operation_id": _choice(
            value.get("canonical_operation_id"), "canonical_operation_id", PERIOD_ACTIONS
        ),
        "actor_ref": _identity(value.get("actor_ref"), "actor_ref"),
        "active": value.get("active") is True,
        "authority_revision": _positive_int(value.get("authority_revision"), "authority_revision"),
        "issued_at": _instant(value.get("issued_at"), "issued_at"),
        "expires_at": _instant(value.get("expires_at"), "expires_at"),
        "permitted_employee_refs": _identity_list(
            value.get("permitted_employee_refs"), "permitted_employee_refs"
        ),
    }
    if (fields["tenant_id"], fields["company_id"], fields["canonical_operation_id"]) != (
        tenant_id,
        company_id,
        action,
    ):
        raise MonthlyAttendanceError(
            "PERIOD_AUTHORITY_SCOPE_MISMATCH", "authority receipt is outside requested scope", 403
        )
    if not fields["active"] or fields["issued_at"] > now or fields["expires_at"] <= now:
        raise MonthlyAttendanceError(
            "PERIOD_AUTHORITY_STALE", "fresh active period authority is required", 403
        )
    expected = period_authority_hash(fields)
    if value.get("authority_hash") != expected:
        raise MonthlyAttendanceError(
            "PERIOD_AUTHORITY_HASH_MISMATCH", "authority receipt hash is invalid", 409
        )
    return {**fields, "authority_hash": expected}


def _roster_receipt(value, *, tenant_id, company_id, period_start, period_end):
    if not isinstance(value, dict):
        raise MonthlyAttendanceError("PERIOD_ROSTER_REQUIRED", "roster_receipt is required", 409)
    fields = {
        "tenant_id": _identity(value.get("tenant_id"), "tenant_id"),
        "company_id": _identity(value.get("company_id"), "company_id"),
        "period_start": _date(value.get("period_start"), "period_start"),
        "period_end": _date(value.get("period_end"), "period_end"),
        "employee_refs": _identity_list(value.get("employee_refs"), "employee_refs"),
        "authority_revision": _positive_int(value.get("authority_revision"), "authority_revision"),
    }
    if (fields["tenant_id"], fields["company_id"], fields["period_start"], fields["period_end"]) != (
        tenant_id,
        company_id,
        period_start,
        period_end,
    ):
        raise MonthlyAttendanceError(
            "PERIOD_ROSTER_SCOPE_MISMATCH", "roster receipt is outside requested scope", 409
        )
    expected = roster_authority_hash(fields)
    if value.get("roster_hash") != expected:
        raise MonthlyAttendanceError(
            "PERIOD_ROSTER_HASH_MISMATCH", "roster receipt hash is invalid", 409
        )
    return {**fields, "roster_hash": expected}


def _employee_preview(
    *, tenant_id, company_id, employee_ref, period_start, period_end, required_days, current, force_unresolved=False
):
    rows = [
        current[(employee_ref, day)]
        for day in required_days
        if (employee_ref, day) in current
    ]
    missing_days = [day for day in required_days if required_days[day] > 0 and (employee_ref, day) not in current]
    totals = {field: 0 for field in TOTAL_FIELDS}
    totals["scheduled_regular_minutes"] = sum(required_days.values())
    hashes: list[str] = []
    unresolved = bool(missing_days) or force_unresolved
    for row in rows:
        regular = 0 if row["capacity_class"] == "OVERTIME_SEPARATE" else int(row["recognized_minutes"])
        totals["recognized_regular_work_minutes"] += regular
        totals["project_claimable_minutes"] += int(row["project_claimable_minutes"])
        totals["paid_non_project_minutes"] += int(row["non_project_paid_minutes"])
        totals["paid_leave_minutes"] += int(row["paid_leave_minutes"])
        totals["unpaid_absence_minutes"] += int(row["unpaid_minutes"])
        if row["capacity_class"] == "OVERTIME_SEPARATE":
            totals["approved_overtime_minutes"] += int(row["recognized_minutes"])
        if row["review_state"] == "UNRESOLVED":
            unresolved = True
            totals["unresolved_minutes"] += max(
                0,
                int(row["required_minutes"])
                - int(row["project_claimable_minutes"])
                - int(row["non_project_paid_minutes"])
                - int(row["unpaid_minutes"]),
            )
        hashes.append(row["semantic_hash"])
    totals["unresolved_minutes"] += sum(required_days[day] for day in missing_days)
    values = {
        "tenant_id": tenant_id,
        "company_id": company_id,
        "employee_ref": employee_ref,
        "period_start": period_start,
        "period_end": period_end,
        **totals,
        "day_revision_set_hash": semantic_sha256_hash_ref(
            {"domain": "nex.hr.employee-month-day-set.v1", "revision_hashes": sorted(hashes)}
        ),
        "completeness_state": "UNRESOLVED" if unresolved else "COMPLETE",
    }
    values["semantic_hash"] = semantic_sha256_hash_ref(
        {"domain": "nex.hr.monthly-capacity-preview.v1", **_jsonable(values)}
    )
    return values


def _closed_snapshot(value, *, close_id, close_revision):
    result = {
        **value,
        "snapshot_id": str(uuid4()),
        "close_id": close_id,
        "close_revision": close_revision,
    }
    result["semantic_hash"] = monthly_snapshot_semantic_hash(result)
    return result


def closed_month_semantic_hash(value):
    fields = (
        "tenant_id", "company_id", "period_start", "period_end", "revision",
        "supersedes_close_id", "close_state", "roster_hash", "daily_revision_set_hash",
        "policy_hash", "authority_hash", "employee_count", "unresolved_count",
        *TOTAL_FIELDS, "decided_by", "decision_reason",
    )
    return semantic_sha256_hash_ref({
        "domain": "nex.hr.attendance-period-close.v1",
        **_jsonable({key: value[key] for key in fields}),
    })


def monthly_snapshot_semantic_hash(value):
    fields = ("tenant_id", "company_id", "employee_ref", "period_start", "period_end",
              *TOTAL_FIELDS, "day_revision_set_hash", "completeness_state")
    preview = _jsonable({key: value[key] for key in fields})
    # The frozen v1 snapshot includes its preview hash, not its own final hash.
    preview_hash = semantic_sha256_hash_ref({"domain": "nex.hr.monthly-capacity-preview.v1", **preview})
    return semantic_sha256_hash_ref({
        "domain": "nex.hr.monthly-capacity-snapshot.v1", **preview,
        "semantic_hash": preview_hash, "close_id": value["close_id"],
        "close_revision": value["close_revision"],
    })


def _identity(value, field, *, max_length=160):
    if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > max_length:
        raise MonthlyAttendanceError("ATTENDANCE_PERIOD_FIELD_INVALID", f"{field} is invalid")
    return value


def _required_days(value):
    if not isinstance(value, list):
        raise MonthlyAttendanceError(
            "ATTENDANCE_PERIOD_EVIDENCE_INVALID",
            "required day evidence must be a list",
            409,
        )
    result: dict[date, int] = {}
    for item in value:
        if not isinstance(item, dict):
            raise MonthlyAttendanceError(
                "ATTENDANCE_PERIOD_EVIDENCE_INVALID",
                "required day item must be an object",
                409,
            )
        day = _date(item.get("business_date"), "business_date")
        try:
            minutes = int(item.get("required_minutes"))
        except (TypeError, ValueError) as exc:
            raise MonthlyAttendanceError(
                "ATTENDANCE_PERIOD_EVIDENCE_INVALID",
                "required day minutes are invalid",
                409,
            ) from exc
        if not 0 < minutes <= 1440 or day in result:
            raise MonthlyAttendanceError(
                "ATTENDANCE_PERIOD_EVIDENCE_INVALID",
                "required day evidence is conflicting",
                409,
            )
        result[day] = minutes
    return dict(sorted(result.items()))


def _identity_list(value, field):
    if not isinstance(value, list):
        raise MonthlyAttendanceError("ATTENDANCE_PERIOD_FIELD_INVALID", f"{field} must be a list")
    result = tuple(sorted({_identity(item, field) for item in value}))
    if not result:
        raise MonthlyAttendanceError("ATTENDANCE_PERIOD_FIELD_INVALID", f"{field} may not be empty")
    return result


def _choice(value, field, choices):
    result = _identity(value, field).upper()
    if result not in choices:
        raise MonthlyAttendanceError("ATTENDANCE_PERIOD_ENUM_INVALID", f"{field} is unsupported")
    return result


def _date(value, field):
    try:
        return value if isinstance(value, date) and not isinstance(value, datetime) else date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise MonthlyAttendanceError("ATTENDANCE_PERIOD_DATE_INVALID", f"{field} is invalid") from exc


def _instant(value, field):
    try:
        result = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise MonthlyAttendanceError("ATTENDANCE_PERIOD_TIME_INVALID", f"{field} is invalid") from exc
    if result.tzinfo is None:
        raise MonthlyAttendanceError("ATTENDANCE_PERIOD_TIME_INVALID", f"{field} requires offset")
    return result.astimezone(UTC)


def _positive_int(value, field):
    if isinstance(value, bool):
        raise MonthlyAttendanceError("ATTENDANCE_PERIOD_INTEGER_INVALID", f"{field} is invalid")
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise MonthlyAttendanceError("ATTENDANCE_PERIOD_INTEGER_INVALID", f"{field} is invalid") from exc
    if result <= 0:
        raise MonthlyAttendanceError("ATTENDANCE_PERIOD_INTEGER_INVALID", f"{field} must be positive")
    return result


def _hash_ref(value, field):
    if not isinstance(value, str) or not value.startswith("sha256:") or len(value) != 71:
        raise MonthlyAttendanceError("ATTENDANCE_PERIOD_HASH_INVALID", f"{field} is invalid")
    return value


def _jsonable(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value
