from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Protocol
from uuid import uuid4

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import (
    JSON,
    Column,
    Date,
    DateTime,
    Integer,
    String,
    Table,
    insert,
    text,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .work_authority import WorkAuthorityService
from .work_authority import metadata as HR_METADATA

HR_APPROVAL_EFFECT_RECEIPT = Table(
    "hr_approval_effect_receipt",HR_METADATA,
    Column("effect_receipt_id",String,primary_key=True),Column("operation_id",String,nullable=False,unique=True),
    Column("tenant_id",String,nullable=False),Column("company_id",String,nullable=False),Column("employee_ref",String,nullable=False),
    Column("canonical_operation_id",String,nullable=False),Column("approval_case_ref",String,nullable=False),
    Column("approval_revision",Integer,nullable=False),Column("decision",String,nullable=False),Column("approver_ref",String,nullable=False),
    Column("decided_at",DateTime(timezone=True),nullable=False),Column("authority_hash",String,nullable=False),
    Column("effect_semantic_hash",String,nullable=False),Column("materialized_at",DateTime(timezone=True),nullable=False),
    Column("source_schema_version",String,server_default="legacy.v1",nullable=False),
    Column("effect_id",String),Column("event_id",String),Column("event_payload_hash",String),Column("authority_receipt_json",JSON),
    Column("leave_class",String),Column("entitlement_period_start",Date),Column("entitlement_period_end",Date),
    Column("entitlement_source_reference",String),Column("entitlement_source_revision",Integer),
)

APPROVAL_EFFECT_WRITE_SCOPE = "hr:approval-effect:write"
LEAVE_BALANCE_READ_SCOPE = "hr:leave-balance:read"
LEAVE_CLASSES = frozenset(
    {
        "ANNUAL_LEAVE",
        "HALF_DAY_LEAVE",
        "HOURLY_LEAVE",
        "SUMMER_LEAVE",
        "CONGRATULATORY_LEAVE",
        "UNPAID_LEAVE",
        "OTHER_POLICY_LEAVE",
    }
)
LEAVE_EVENT_KINDS = frozenset({"CREDIT", "RESERVE", "USE", "RELEASE", "ADJUST"})
EXCEPTION_KINDS = frozenset(
    {
        "DIRECT_TO_SITE",
        "BUSINESS_TRIP",
        "OFFSITE_WORK",
        "REMOTE_WORK",
        "MISSING_IN",
        "MISSING_OUT",
        "DEVICE_FAILURE",
        "ATTENDANCE_CORRECTION",
    }
)
APPROVAL_OPERATIONS = frozenset(
    {
        "HR.LEAVE.REQUEST",
        "HR.ATTENDANCE.ADJUST",
        "HR.DIRECT_ATTENDANCE.REQUEST",
        "HR.FLEXIBLE_SCHEDULE.REQUEST",
    }
)


class ApprovalEffectError(ValueError):
    def __init__(self, code: str, detail: str, status_code: int = 422) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status_code = status_code


class ApprovalEffectStore(Protocol):
    def get_receipt_operation(self, operation_id: str) -> dict[str, Any] | None: ...
    def put_leave_effect(self, receipt: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]: ...
    def put_exception_effect(self, receipt: dict[str, Any], exception: dict[str, Any]) -> dict[str, Any]: ...
    def put_schedule_effect(self, receipt: dict[str, Any], assignment: dict[str, Any]) -> dict[str, Any]: ...
    def leave_events(self, tenant_id: str, company_id: str, employee_ref: str, leave_class: str) -> list[dict[str, Any]]: ...


@dataclass
class ApprovalEffectService:
    store: ApprovalEffectStore
    work_authority: WorkAuthorityService
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def apply(self, payload: dict[str, Any]) -> dict[str, Any]:
        receipt = _receipt(payload, self.clock())
        existing = self.store.get_receipt_operation(receipt["operation_id"])
        if existing is not None:
            if existing["effect_semantic_hash"] != receipt["effect_semantic_hash"]:
                raise ApprovalEffectError("APPROVAL_EFFECT_OPERATION_CONFLICT", "operation identity was reused with different semantics", 409)
            return {**existing, "replayed": True}
        operation = receipt["canonical_operation_id"]
        effect = payload.get("effect")
        if not isinstance(effect, dict):
            raise ApprovalEffectError("APPROVAL_EFFECT_INVALID", "effect must be an object")
        if operation == "HR.LEAVE.REQUEST":
            event = _leave_event(effect, receipt)
            self._validate_leave_conservation(event)
            return self.store.put_leave_effect(receipt, event)
        if operation in {"HR.ATTENDANCE.ADJUST", "HR.DIRECT_ATTENDANCE.REQUEST"}:
            exception = _exception(effect, receipt)
            return self.store.put_exception_effect(receipt, exception)
        if operation == "HR.FLEXIBLE_SCHEDULE.REQUEST":
            assignment_payload = {
                **effect,
                "operation_id": f"{receipt['operation_id']}:schedule",
                "tenant_id": receipt["tenant_id"],
                "company_id": receipt["company_id"],
                "employee_ref": receipt["employee_ref"],
                "source_approval_ref": receipt["approval_case_ref"],
            }
            assignment = self.work_authority.assign_schedule(assignment_payload)
            return self.store.put_schedule_effect(receipt, assignment)
        raise ApprovalEffectError("APPROVAL_OPERATION_UNSUPPORTED", "approval operation is unsupported")

    def get_leave_balance(self, *, tenant_id: str, company_id: str, employee_ref: str, leave_class: str) -> dict[str, Any]:
        normalized_class = _choice(leave_class, "leave_class", LEAVE_CLASSES)
        events = self.store.leave_events(_identity(tenant_id, "tenant_id"), _identity(company_id, "company_id"), _identity(employee_ref, "employee_ref"), normalized_class)
        return _leave_projection([event for event in events if _date(event["effective_date"],"effective_date") <= self.clock().date()], normalized_class)

    def _validate_leave_conservation(self, candidate: dict[str, Any]) -> None:
        events = self.store.leave_events(candidate["tenant_id"], candidate["company_id"], candidate["employee_ref"], candidate["leave_class"])
        projection = _leave_projection([*events, candidate], candidate["leave_class"])
        if projection["available_minutes"] < 0 or projection["reserved_minutes"] < 0 or projection["usable_minutes"] < 0:
            raise ApprovalEffectError("LEAVE_BALANCE_INSUFFICIENT", "leave effect would violate balance conservation", 409)


class InMemoryApprovalEffectStore:
    def __init__(self) -> None:
        self.receipts: list[dict[str, Any]] = []
        self.leave: list[dict[str, Any]] = []
        self.exceptions: list[dict[str, Any]] = []
        self.schedule_effects: list[dict[str, Any]] = []

    def get_receipt_operation(self, operation_id): return _find(self.receipts, "operation_id", operation_id)
    def put_leave_effect(self, receipt, event): return self._put(receipt, event, self.leave, "leave_event")
    def put_exception_effect(self, receipt, exception): return self._put(receipt, exception, self.exceptions, "attendance_exception")
    def put_schedule_effect(self, receipt, assignment): return self._put(receipt, assignment, self.schedule_effects, "schedule_assignment")
    def leave_events(self, tenant_id, company_id, employee_ref, leave_class): return [deepcopy(v) for v in self.leave if (v["tenant_id"], v["company_id"], v["employee_ref"], v["leave_class"]) == (tenant_id, company_id, employee_ref, leave_class)]
    def _put(self, receipt, effect, target, effect_name):
        self.receipts.append(deepcopy(receipt)); target.append(deepcopy(effect))
        return {**deepcopy(receipt), effect_name: deepcopy(effect), "replayed": False}


class SqlAlchemyApprovalEffectStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get_receipt_operation(self, operation_id):
        return self._one("SELECT * FROM hr_approval_effect_receipt WHERE operation_id = :value", {"value": operation_id})

    def apply_verified(self, source, schedule_store, now):
        from .verified_approval_effects import apply_verified_source
        return apply_verified_source(self, source, schedule_store, now)

    def put_leave_effect(self, receipt, event):
        return self._put(receipt, """INSERT INTO hr_leave_balance_event
            (leave_event_id, effect_receipt_id, tenant_id, company_id, employee_ref,
             leave_class, event_kind, quantity_minutes, effective_date,
             prior_event_ref, semantic_hash, recorded_at)
            VALUES (:leave_event_id, :effect_receipt_id, :tenant_id, :company_id,
             :employee_ref, :leave_class, :event_kind, :quantity_minutes,
             :effective_date, :prior_event_ref, :semantic_hash, :recorded_at)""", event, "leave_event")

    def put_exception_effect(self, receipt, exception):
        return self._put(receipt, """INSERT INTO hr_attendance_exception
            (exception_id, effect_receipt_id, tenant_id, company_id, employee_ref,
             exception_kind, effective_from, effective_until, recognized_minutes,
             approval_proof_ref, semantic_hash, recorded_at)
            VALUES (:exception_id, :effect_receipt_id, :tenant_id, :company_id,
             :employee_ref, :exception_kind, :effective_from, :effective_until,
             :recognized_minutes, :approval_proof_ref, :semantic_hash, :recorded_at)""", exception, "attendance_exception")

    def put_schedule_effect(self, receipt, assignment):
        with self._sessions.begin() as session:
            self._insert_receipt(session, receipt)
        return {**receipt, "schedule_assignment": assignment, "replayed": False}

    def leave_events(self, tenant_id, company_id, employee_ref, leave_class):
        with self._sessions() as session:
            rows = session.execute(text("""SELECT * FROM hr_leave_balance_event
                WHERE tenant_id=:tenant_id AND company_id=:company_id
                  AND employee_ref=:employee_ref AND leave_class=:leave_class
                ORDER BY effective_date, recorded_at, leave_event_id"""), locals()).mappings().all()
        return [dict(row) for row in rows]

    def _put(self, receipt, statement, effect, effect_name):
        try:
            with self._sessions.begin() as session:
                self._insert_receipt(session, receipt)
                session.execute(text(statement), effect)
        except IntegrityError as exc:
            raise ApprovalEffectError("APPROVAL_EFFECT_CONFLICT", "approval effect conflicts", 409) from exc
        return {**receipt, effect_name: effect, "replayed": False}

    @staticmethod
    def _insert_receipt(session: Session, receipt: dict[str, Any]) -> None:
        session.execute(insert(HR_APPROVAL_EFFECT_RECEIPT).values(**receipt))

    def _one(self, statement, values):
        with self._sessions() as session:
            row = session.execute(text(statement), values).mappings().one_or_none()
        return dict(row) if row is not None else None


def approval_authority_hash(receipt: dict[str, Any]) -> str:
    values = {
        key: receipt[key]
        for key in (
            "tenant_id",
            "company_id",
            "employee_ref",
            "canonical_operation_id",
            "approval_case_ref",
            "approval_revision",
            "decision",
            "approver_ref",
            "decided_at",
        )
    }
    values["decided_at"] = _instant(values["decided_at"], "decided_at").isoformat()
    return semantic_sha256_hash_ref(
        {"domain": "nex.hr.approval-authority.v1", **values}
    )


def _receipt(payload: dict[str, Any], now: datetime) -> dict[str, Any]:
    receipt = payload.get("approval_receipt")
    if not isinstance(receipt, dict): raise ApprovalEffectError("APPROVAL_RECEIPT_REQUIRED", "approval_receipt is required")
    decided_at = _instant(receipt.get("decided_at"), "decided_at")
    canonical_operation_id = _choice(payload.get("canonical_operation_id"), "canonical_operation_id", APPROVAL_OPERATIONS)
    decision = _choice(receipt.get("decision"), "decision", frozenset({"APPROVED"}))
    fields = {"tenant_id": _identity(payload.get("tenant_id"), "tenant_id"), "company_id": _identity(payload.get("company_id"), "company_id"), "employee_ref": _identity(payload.get("employee_ref"), "employee_ref"), "canonical_operation_id": canonical_operation_id, "approval_case_ref": _identity(receipt.get("approval_case_ref"), "approval_case_ref"), "approval_revision": _positive_int(receipt.get("approval_revision"), "approval_revision"), "decision": decision, "approver_ref": _identity(receipt.get("approver_ref"), "approver_ref"), "decided_at": decided_at}
    expected = approval_authority_hash(_jsonable(fields))
    if receipt.get("authority_hash") != expected: raise ApprovalEffectError("APPROVAL_RECEIPT_HASH_MISMATCH", "approval receipt hash does not match authority fields", 409)
    effect = payload.get("effect")
    effect_semantic_hash = semantic_sha256_hash_ref({"domain": "nex.hr.approval-effect.v1", "authority_hash": expected, "effect": effect})
    return {**fields, "effect_receipt_id": str(uuid4()), "operation_id": _identity(payload.get("operation_id"), "operation_id"), "authority_hash": expected, "effect_semantic_hash": effect_semantic_hash, "materialized_at": now}


def _leave_event(effect, receipt):
    kinds = LEAVE_EVENT_KINDS
    if receipt.get("source_schema_version") == "eos.hr-leave-cancellation.v1" and receipt.get("canonical_operation_id") == "HR.LEAVE.CANCEL":
        kinds = kinds | {"USE_REVERSAL"}
    kind = _choice(effect.get("event_kind"), "event_kind", kinds)
    quantity = _positive_int(effect.get("quantity_minutes"), "quantity_minutes")
    if kind == "ADJUST" and str(effect.get("adjustment_direction", "CREDIT")).upper() == "DEBIT": quantity *= -1
    semantics = {"tenant_id": receipt["tenant_id"], "company_id": receipt["company_id"], "employee_ref": receipt["employee_ref"], "leave_class": _choice(effect.get("leave_class"), "leave_class", LEAVE_CLASSES), "event_kind": kind, "quantity_minutes": quantity, "effective_date": _date(effect.get("effective_date"), "effective_date"), "prior_event_ref": _optional_identity(effect.get("prior_event_ref"), "prior_event_ref")}
    return {**semantics, "leave_event_id": str(uuid4()), "effect_receipt_id": receipt["effect_receipt_id"], "semantic_hash": semantic_sha256_hash_ref({"domain": "nex.hr.leave-balance-event.v1", **_jsonable(semantics)}), "recorded_at": receipt["materialized_at"]}


def _exception(effect, receipt):
    start = _instant(effect.get("effective_from"), "effective_from"); end = _instant(effect.get("effective_until"), "effective_until")
    if end <= start: raise ApprovalEffectError("ATTENDANCE_EXCEPTION_RANGE_INVALID", "effective_until must follow effective_from")
    recognized = effect.get("recognized_minutes")
    if recognized is not None: recognized = _bounded_int(recognized, "recognized_minutes", 0, 1440)
    semantics = {"tenant_id": receipt["tenant_id"], "company_id": receipt["company_id"], "employee_ref": receipt["employee_ref"], "exception_kind": _choice(effect.get("exception_kind"), "exception_kind", EXCEPTION_KINDS), "effective_from": start, "effective_until": end, "recognized_minutes": recognized, "approval_proof_ref": receipt["approval_case_ref"]}
    return {**semantics, "exception_id": str(uuid4()), "effect_receipt_id": receipt["effect_receipt_id"], "semantic_hash": semantic_sha256_hash_ref({"domain": "nex.hr.attendance-exception.v1", **_jsonable(semantics)}), "recorded_at": receipt["materialized_at"]}


def _leave_projection(events, leave_class):
    available = sum(v["quantity_minutes"] for v in events if v["event_kind"] in {"CREDIT", "ADJUST"}) - sum(v["quantity_minutes"] for v in events if v["event_kind"] == "USE")
    reserved = sum(v["quantity_minutes"] for v in events if v["event_kind"] == "RESERVE") - sum(v["quantity_minutes"] for v in events if v["event_kind"] in {"RELEASE", "USE"})
    reversal = sum(v["quantity_minutes"] for v in events if v["event_kind"] == "USE_REVERSAL")
    available += reversal
    reserved += reversal
    return {"leave_class": leave_class, "available_minutes": available, "reserved_minutes": reserved, "usable_minutes": available - reserved, "event_count": len(events)}


def _find(values, field, expected): return next((deepcopy(v) for v in values if v[field] == expected), None)
def _identity(value, field):
    if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > 160: raise ApprovalEffectError("APPROVAL_EFFECT_FIELD_INVALID", f"{field} is invalid")
    return value
def _optional_identity(value, field): return None if value in (None, "") else _identity(value, field)
def _choice(value, field, choices):
    result = _identity(value, field).upper()
    if result not in choices: raise ApprovalEffectError("APPROVAL_EFFECT_ENUM_INVALID", f"{field} is unsupported")
    return result
def _positive_int(value, field): return _bounded_int(value, field, 1, 10_000_000)
def _bounded_int(value, field, minimum, maximum):
    if isinstance(value, bool): raise ApprovalEffectError("APPROVAL_EFFECT_INTEGER_INVALID", f"{field} is invalid")
    try: result = int(value)
    except (TypeError, ValueError) as exc: raise ApprovalEffectError("APPROVAL_EFFECT_INTEGER_INVALID", f"{field} is invalid") from exc
    if not minimum <= result <= maximum: raise ApprovalEffectError("APPROVAL_EFFECT_INTEGER_INVALID", f"{field} is outside range")
    return result
def _date(value, field):
    try: return value if isinstance(value, date) and not isinstance(value, datetime) else date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc: raise ApprovalEffectError("APPROVAL_EFFECT_DATE_INVALID", f"{field} is invalid") from exc
def _instant(value, field):
    try: result = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc: raise ApprovalEffectError("APPROVAL_EFFECT_TIME_INVALID", f"{field} is invalid") from exc
    if result.tzinfo is None: raise ApprovalEffectError("APPROVAL_EFFECT_TIME_INVALID", f"{field} requires offset")
    return result.astimezone(UTC)
def _jsonable(value):
    if isinstance(value, (date, datetime)): return value.isoformat()
    if isinstance(value, dict): return {k: _jsonable(v) for k, v in value.items()}
    return value
