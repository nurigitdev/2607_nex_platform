from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Protocol

from nex_runtime.hr_entitlement_contracts import ENTITLEMENT_SCHEMA
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .leave_ledger import ledger_rows, proven_balance

ATTENDANCE_PROJECTION_READ_SCOPE = "hr:attendance-projection:read"
PAGE_SIZES = frozenset({25, 50, 100})


class AttendanceProjectionError(ValueError):
    def __init__(self, code: str, detail: str, status_code: int = 422) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status_code = status_code


class AttendanceProjectionSource(Protocol):
    def self_days(
        self,
        *,
        tenant_id: str,
        company_id: str,
        employee_ref: str,
        period_start: date,
        period_end: date,
        limit: int,
        offset: int,
    ) -> tuple[list[dict[str, Any]], int]: ...

    def leave_balances(
        self, *, tenant_id: str, company_id: str, employee_ref: str
    ) -> list[dict[str, Any]]: ...

    def unresolved_days(
        self,
        *,
        tenant_id: str,
        company_id: str,
        period_start: date,
        period_end: date,
        limit: int,
        offset: int,
    ) -> tuple[list[dict[str, Any]], int]: ...

    def period_closes(
        self,
        *,
        tenant_id: str,
        company_id: str,
        limit: int,
        offset: int,
    ) -> tuple[list[dict[str, Any]], int]: ...


@dataclass(frozen=True)
class AttendanceProjectionService:
    source: AttendanceProjectionSource

    def self_overview(self, payload: dict[str, Any]) -> dict[str, Any]:
        scope = _scope(payload)
        employee_ref = _identity(payload.get("employee_ref"), "employee_ref")
        page, page_size = _page(payload)
        items, total = self.source.self_days(
            **scope,
            **_interval_selector(payload),
            employee_ref=employee_ref,
            limit=page_size,
            offset=(page - 1) * page_size,
        )
        return {
            "schema_version": "hr.attendance-self-projection.v1",
            **scope,
            "employee_ref": employee_ref,
            "items": [_self_item(item) for item in items],
            "leave_balances": self.source.leave_balances(
                tenant_id=scope["tenant_id"],
                company_id=scope["company_id"],
                employee_ref=employee_ref,
            ),
            **_page_projection(page, page_size, total),
        }

    def review_queue(self, payload: dict[str, Any]) -> dict[str, Any]:
        scope = _scope(payload)
        page, page_size = _page(payload)
        items, total = self.source.unresolved_days(
            **scope, **_interval_selector(payload), limit=page_size, offset=(page - 1) * page_size
        )
        return {
            "schema_version": "hr.attendance-review-projection.v1",
            **scope,
            "items": [_review_item(item) for item in items],
            **_page_projection(page, page_size, total),
        }

    def close_history(self, payload: dict[str, Any]) -> dict[str, Any]:
        tenant_id = _identity(payload.get("tenant_id"), "tenant_id")
        company_id = _identity(payload.get("company_id"), "company_id")
        page, page_size = _page(payload)
        items, total = self.source.period_closes(
            tenant_id=tenant_id,
            company_id=company_id,
            **({"period_start": _date(payload["period_start"], "period_start"), "period_end": _date(payload["period_end"], "period_end")} if "period_start" in payload else {}),
            limit=page_size,
            offset=(page - 1) * page_size,
        )
        return {
            "schema_version": "hr.attendance-period-history.v1",
            "tenant_id": tenant_id,
            "company_id": company_id,
            "items": [_close_item(item) for item in items],
            **_page_projection(page, page_size, total),
        }


class InMemoryAttendanceProjectionSource:
    def __init__(
        self,
        *,
        days: list[dict[str, Any]] | None = None,
        leave: list[dict[str, Any]] | None = None,
        closes: list[dict[str, Any]] | None = None,
    ) -> None:
        self.days = days or []
        self.leave = leave or []
        self.closes = closes or []

    def self_days(self, **values):
        rows = self._days(values, unresolved_only=False)
        return _slice(rows, values["offset"], values["limit"])

    def leave_balances(self, **values):
        rows = [
            item
            for item in self.leave
            if all(item[key] == values[key] for key in ("tenant_id", "company_id", "employee_ref"))
        ]
        return _leave_projection(rows)

    def unresolved_days(self, **values):
        rows = self._days(values, unresolved_only=True)
        return _slice(rows, values["offset"], values["limit"])

    def period_closes(self, **values):
        rows = [
            item
            for item in self.closes
            if item["tenant_id"] == values["tenant_id"]
            and item["company_id"] == values["company_id"]
            and ("period_start" not in values or values["period_start"] <= item["period_start"] <= values["period_end"])
        ]
        rows.sort(key=lambda item: (item["period_start"], item["revision"]), reverse=True)
        return _slice(rows, values["offset"], values["limit"])

    def _days(self, values, *, unresolved_only):
        rows = [
            item
            for item in self.days
            if item["tenant_id"] == values["tenant_id"]
            and item["company_id"] == values["company_id"]
            and values["period_start"] <= item["business_date"] <= values["period_end"]
            and ("employee_ref" not in values or item["employee_ref"] == values["employee_ref"])
            and _authorized_day(item, values)
        ]
        latest = {}
        for item in rows:
            key = item["employee_ref"], item["business_date"]
            if key not in latest or item["revision"] > latest[key]["revision"]:
                latest[key] = item
        return sorted(
            (item for item in latest.values()
             if not unresolved_only or item["review_state"] == "UNRESOLVED"),
            key=lambda item: (-item["business_date"].toordinal(), item["employee_ref"]),
        )


class SqlAlchemyAttendanceProjectionSource:
    def __init__(self, sessions: sessionmaker[Session], *, clock=None) -> None:
        self._sessions = sessions
        self._clock = clock or (lambda: datetime.now(UTC))

    def self_days(self, **values):
        return self._day_query(values, unresolved_only=False)

    def unresolved_days(self, **values):
        return self._day_query(values, unresolved_only=True)

    def leave_balances(self, **values):
        try:
            with self._sessions() as session:
                rows = ledger_rows(session, values)
            classes = sorted({row["leave_class"] for row in rows if row["source_schema_version"] == ENTITLEMENT_SCHEMA})
            return [
                proven_balance([row for row in rows if row["leave_class"] == leave_class], self._clock, leave_class)
                for leave_class in classes
            ]
        except (SQLAlchemyError, KeyError, TypeError, ValueError) as exc:
            raise AttendanceProjectionError(
                "ATTENDANCE_LEAVE_BALANCE_UNAVAILABLE",
                "Verified leave balance is unavailable", 503,
            ) from exc

    def period_closes(self, **values):
        where = "tenant_id=:tenant_id AND company_id=:company_id"
        if "period_start" in values:
            where += " AND period_start BETWEEN :period_start AND :period_end"
        with self._sessions() as session:
            total = session.execute(
                text(f"SELECT count(*) FROM hr_attendance_period_close WHERE {where}"),
                values,
            ).scalar_one()
            rows = session.execute(
                text(
                    f"""SELECT * FROM hr_attendance_period_close WHERE {where}
                    ORDER BY period_start DESC, revision DESC
                    LIMIT :limit OFFSET :offset"""
                ),
                values,
            ).mappings().all()
        return [dict(row) for row in rows], int(total)

    def _day_query(self, values, *, unresolved_only):
        where = """tenant_id=:tenant_id AND company_id=:company_id
            AND business_date BETWEEN :period_start AND :period_end"""
        if "employee_ref" in values:
            where += " AND employee_ref=:employee_ref"
        if "authorized_intervals" in values:
            values = {**values, "authorized_intervals": json.dumps(values["authorized_intervals"])}
            where += """ AND EXISTS (SELECT 1 FROM jsonb_to_recordset(CAST(:authorized_intervals AS jsonb))
                AS permitted(employee_ref text,start_date date,end_date date)
                WHERE permitted.employee_ref=hr_attendance_day_revision.employee_ref
                  AND business_date BETWEEN permitted.start_date AND permitted.end_date)"""
        current = f"""SELECT DISTINCT ON (employee_ref,business_date) *
            FROM hr_attendance_day_revision WHERE {where}
            ORDER BY employee_ref,business_date,revision DESC"""
        current_filter = " WHERE review_state='UNRESOLVED'" if unresolved_only else ""
        with self._sessions() as session:
            total = session.execute(
                text(f"SELECT count(*) FROM ({current}) current_days{current_filter}"), values
            ).scalar_one()
            rows = session.execute(
                text(
                    f"""SELECT * FROM ({current}) current_days{current_filter}
                    ORDER BY business_date DESC,employee_ref
                    LIMIT :limit OFFSET :offset"""
                ),
                values,
            ).mappings().all()
        return [dict(row) for row in rows], int(total)


def _self_item(value):
    return {
        key: value[key]
        for key in (
            "business_date",
            "revision",
            "presence_class",
            "schedule_class",
            "pay_class",
            "capacity_class",
            "review_state",
            "required_minutes",
            "recognized_minutes",
            "paid_leave_minutes",
            "unpaid_minutes",
            "project_claimable_minutes",
            "non_project_paid_minutes",
            "unresolved_codes",
            "semantic_hash",
        )
    }


def _interval_selector(payload):
    return {"authorized_intervals": payload["authorized_intervals"]} if "authorized_intervals" in payload else {}


def _authorized_day(item, values):
    return "authorized_intervals" not in values or any(
        row["employee_ref"] == item["employee_ref"]
        and date.fromisoformat(row["start_date"]) <= item["business_date"] <= date.fromisoformat(row["end_date"])
        for row in values["authorized_intervals"]
    )


def _review_item(value):
    return {
        key: value[key]
        for key in (
            "employee_ref",
            "business_date",
            "revision",
            "presence_class",
            "schedule_class",
            "review_state",
            "unresolved_codes",
            "semantic_hash",
        )
    }


def _close_item(value):
    return {
        key: value[key]
        for key in (
            "close_id",
            "period_start",
            "period_end",
            "revision",
            "close_state",
            "employee_count",
            "unresolved_count",
            "project_claimable_minutes",
            "paid_non_project_minutes",
            "unresolved_minutes",
            "decided_by",
            "recorded_at",
            "semantic_hash",
        )
    }


def _leave_projection(events):
    classes: dict[str, dict[str, int]] = {}
    for item in events:
        leave_class = str(item["leave_class"])
        value = classes.setdefault(leave_class, {"available": 0, "reserved": 0})
        quantity = int(item["quantity_minutes"])
        if item["event_kind"] in {"CREDIT", "ADJUST"}:
            value["available"] += quantity
        elif item["event_kind"] == "USE":
            value["available"] -= quantity
            value["reserved"] -= quantity
        elif item["event_kind"] == "RESERVE":
            value["reserved"] += quantity
        elif item["event_kind"] == "RELEASE":
            value["reserved"] -= quantity
    return [
        {
            "leave_class": leave_class,
            "available_minutes": value["available"],
            "reserved_minutes": value["reserved"],
            "usable_minutes": value["available"] - value["reserved"],
        }
        for leave_class, value in sorted(classes.items())
    ]


def _scope(payload):
    start = _date(payload.get("period_start"), "period_start")
    end = _date(payload.get("period_end"), "period_end")
    if end < start:
        raise AttendanceProjectionError("ATTENDANCE_PROJECTION_RANGE_INVALID", "period is invalid")
    return {
        "tenant_id": _identity(payload.get("tenant_id"), "tenant_id"),
        "company_id": _identity(payload.get("company_id"), "company_id"),
        "period_start": start,
        "period_end": end,
    }


def _page(payload):
    try:
        page = int(payload.get("page", 1))
        page_size = int(payload.get("page_size", 25))
    except (TypeError, ValueError) as exc:
        raise AttendanceProjectionError("ATTENDANCE_PROJECTION_PAGE_INVALID", "page is invalid") from exc
    if page < 1 or page_size not in PAGE_SIZES:
        raise AttendanceProjectionError("ATTENDANCE_PROJECTION_PAGE_INVALID", "page is invalid")
    return page, page_size


def _page_projection(page, page_size, total):
    return {
        "page": page,
        "page_size": page_size,
        "total_count": total,
        "has_previous": page > 1,
        "has_next": page * page_size < total,
    }


def _slice(rows, offset, limit):
    return rows[offset : offset + limit], len(rows)


def _identity(value, field):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise AttendanceProjectionError("ATTENDANCE_PROJECTION_FIELD_INVALID", f"{field} is invalid")
    return value


def _date(value, field):
    try:
        return value if isinstance(value, date) and not isinstance(value, datetime) else date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise AttendanceProjectionError("ATTENDANCE_PROJECTION_DATE_INVALID", f"{field} is invalid") from exc
