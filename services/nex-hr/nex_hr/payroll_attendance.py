"""Prepare unsigned payroll facts for the later purpose-bound signed delivery."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from nex_runtime.hr_authority_contracts import (
    HR_PAYROLL_ATTENDANCE_SCOPE,
    HrAttendanceContext,
    HrAttendanceContextQuery,
)
from nex_runtime.hr_payroll_attendance_contracts import (
    HrPayrollAttendanceQuery,
    HrPayrollAttendanceSummary,
)
from nex_runtime.semantic_hashes import validate_hash_ref
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from .monthly_attendance import (
    TOTAL_FIELDS,
    closed_month_semantic_hash,
    monthly_snapshot_semantic_hash,
)
from .owner_authority_client import HrOwnerAuthorityError


class PayrollAttendanceError(ValueError):
    def __init__(self, code, detail, status_code):
        super().__init__(detail)
        self.code, self.detail, self.status_code = code, detail, status_code


@dataclass(frozen=True)
class PreparedPayrollAttendance:
    summary: HrPayrollAttendanceSummary
    context: HrAttendanceContext


@dataclass
class AuthenticatedPayrollAttendanceReader:
    owner_client: object
    store: object
    clock: object = lambda: datetime.now(UTC)

    def prepare(self, *, tenant_id, actor_subject_id, payload):
        if not all(
            isinstance(v, str) and v and v == v.strip() and len(v) <= 128
            for v in (tenant_id, actor_subject_id)
        ):
            raise PayrollAttendanceError(
                "HR_PAYROLL_ACTOR_REQUIRED", "Authenticated actor is required", 403
            )
        try:
            query = HrPayrollAttendanceQuery.model_validate(payload)
        except ValidationError as exc:
            raise PayrollAttendanceError(
                "HR_PAYROLL_QUERY_INVALID", "Payroll selector is invalid", 422
            ) from exc
        context = self._context(tenant_id, actor_subject_id, query)
        try:
            basis = self.store.get_snapshot_basis(
                tenant_id,
                str(query.company_id),
                query.employee_ref,
                query.period_start,
                query.period_end,
            )
        except SQLAlchemyError as exc:
            raise PayrollAttendanceError(
                "HR_PAYROLL_SOURCE_UNAVAILABLE", "Monthly source is unavailable", 503
            ) from exc
        if basis is None:
            raise PayrollAttendanceError(
                "HR_PAYROLL_SNAPSHOT_NOT_FOUND",
                "Approved monthly snapshot is absent",
                404,
            )
        try:
            summary = self._summary(basis, tenant_id, query)
        except (KeyError, TypeError, ValueError) as exc:
            if isinstance(exc, PayrollAttendanceError):
                raise
            raise PayrollAttendanceError(
                "HR_PAYROLL_SOURCE_INVALID", "Monthly source binding is invalid", 409
            ) from exc
        self._fresh(context)
        return PreparedPayrollAttendance(summary, context)

    def _context(self, tenant, actor, query):
        try:
            value = self.owner_client.resolve_context(
                tenant_id=tenant,
                actor_subject_id=actor,
                query=HrAttendanceContextQuery(
                    scope_kind="COMPANY", action=HR_PAYROLL_ATTENDANCE_SCOPE
                ),
            )
            context = HrAttendanceContext.model_validate(
                value.model_dump(mode="json")
                if isinstance(value, HrAttendanceContext)
                else value
            )
        except HrOwnerAuthorityError as exc:
            raise PayrollAttendanceError(
                "HR_PAYROLL_AUTHORITY_DENIED"
                if exc.status_code == 403
                else "HR_PAYROLL_AUTHORITY_UNAVAILABLE",
                "Current owner authority denied or unavailable",
                403 if exc.status_code == 403 else 503,
            ) from exc
        except ValidationError as exc:
            raise PayrollAttendanceError(
                "HR_PAYROLL_AUTHORITY_INVALID", "Current owner context is invalid", 503
            ) from exc
        if (
            context.tenant_id != tenant
            or context.actor_subject_id != actor
            or context.company_id != query.company_id
            or context.scope_kind != "COMPANY"
            or context.action != HR_PAYROLL_ATTENDANCE_SCOPE
        ):
            raise PayrollAttendanceError(
                "HR_PAYROLL_COMPANY_DENIED", "Current company authority differs", 403
            )
        self._fresh(context)
        return context

    def _fresh(self, context):
        now = self.clock()
        if not isinstance(now, datetime) or now.tzinfo is None:
            raise PayrollAttendanceError(
                "HR_PAYROLL_CLOCK_INVALID", "Aware clock required", 503
            )
        auth = context.authorization
        if (
            auth.checked_at > now + timedelta(seconds=5)
            or auth.expires_at <= now
            or auth.expires_at - auth.checked_at > timedelta(seconds=60)
        ):
            raise PayrollAttendanceError(
                "HR_PAYROLL_AUTHORITY_STALE", "Fresh authority required", 403
            )

    @staticmethod
    def _summary(basis, tenant, query):
        close, snapshot = basis["close"], basis["snapshot"]
        if close["close_state"] != "CLOSED":
            raise PayrollAttendanceError(
                "HR_PAYROLL_PERIOD_NOT_CLOSED", "Latest month is not closed", 409
            )
        if snapshot is None:
            raise PayrollAttendanceError(
                "HR_PAYROLL_SNAPSHOT_NOT_FOUND",
                "Approved monthly snapshot is absent",
                404,
            )
        expected = {
            "tenant_id": tenant,
            "company_id": str(query.company_id),
            "period_start": query.period_start.isoformat(),
            "period_end": query.period_end.isoformat(),
        }
        for row in (close, snapshot):
            if any(str(row[key]) != value for key, value in expected.items()):
                raise ValueError("Monthly identity differs")
            if any(type(row[key]) is not int or row[key] < 0 for key in TOTAL_FIELDS):
                raise ValueError("Monthly totals are invalid")
            validate_hash_ref(row["semantic_hash"])
        for key in (
            "roster_hash",
            "daily_revision_set_hash",
            "policy_hash",
            "authority_hash",
        ):
            validate_hash_ref(close[key])
        validate_hash_ref(snapshot["day_revision_set_hash"])
        if (
            snapshot["employee_ref"] != query.employee_ref
            or snapshot["close_id"] != close["close_id"]
            or type(close["revision"]) is not int
            or close["revision"] <= 0
            or type(snapshot["close_revision"]) is not int
            or snapshot["close_revision"] != close["revision"]
            or type(close["unresolved_count"]) is not int
            or close["unresolved_count"] != 0
            or type(close["employee_count"]) is not int
            or close["employee_count"] < 1
            or close["unresolved_minutes"] != 0
            or snapshot["unresolved_minutes"] != 0
            or snapshot["completeness_state"] != "COMPLETE"
            or closed_month_semantic_hash(close) != close["semantic_hash"]
            or monthly_snapshot_semantic_hash(snapshot) != snapshot["semantic_hash"]
        ):
            raise ValueError("Monthly source semantics differ")
        if (
            query.expected_snapshot_hash is not None
            and query.expected_snapshot_hash != snapshot["semantic_hash"]
        ):
            raise PayrollAttendanceError(
                "HR_PAYROLL_SNAPSHOT_CHANGED", "Approved snapshot changed", 409
            )
        return HrPayrollAttendanceSummary.from_facts(
            {
                **expected,
                "schema_version": "hr.payroll-attendance-summary.v1",
                "employee_ref": query.employee_ref,
                "close_id": close["close_id"],
                "close_revision": close["revision"],
                "close_hash": close["semantic_hash"],
                "snapshot_id": snapshot["snapshot_id"],
                "snapshot_hash": snapshot["semantic_hash"],
                "day_revision_set_hash": snapshot["day_revision_set_hash"],
                "policy_hash": close["policy_hash"],
                **{
                    key: snapshot[key]
                    for key in (
                        "scheduled_regular_minutes",
                        "recognized_regular_work_minutes",
                        "paid_non_project_minutes",
                        "paid_leave_minutes",
                        "approved_overtime_minutes",
                        "completeness_state",
                        "unresolved_minutes",
                    )
                },
                "unpaid_classified_minutes": snapshot["unpaid_absence_minutes"],
            }
        )
