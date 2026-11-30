from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .accounting_periods import EOS_ACCOUNTING_PERIOD_TABLE
from .approved_documents import EOS_APPROVED_DOCUMENT_TABLE
from .business_proposals import (
    EOS_BUSINESS_PROPOSAL_REVISION_TABLE,
    EOS_BUSINESS_PROPOSAL_TABLE,
)
from .journals import EOS_JOURNAL_HEADER_TABLE
from .legal_entities import EOS_PROJECT_COMPANY_BINDING_TABLE
from .pnl_privacy import EosPnlPrivacyError, EosProjectPnlPrivacyGuard
from .project_authorization import (
    EosProjectAuthorizationError,
    EosProjectAuthorizationGate,
)
from .project_pnl import (
    EOS_PROJECT_PNL_PROJECTION_TABLE,
    EosProjectPnlPersistenceError,
    SqlAlchemyEosProjectPnlRepository,
)
from .projects import EOS_PROJECT_TABLE
from .spend_executions import EOS_SPEND_ALLOCATION_TABLE, EOS_SPEND_EXECUTION_TABLE
from .voucher_candidates import EOS_VOUCHER_CANDIDATE_TABLE

PROJECT_EXPENSE_READ_ACTION = "project:pnl:read"
PROJECT_EXPENSE_QUERY_SCHEMA = "eos_project_expense_query.v1"

_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_BUSINESS_NUMBER = re.compile(
    r"^[A-Z0-9]{4}-[A-Z0-9]{4}-(?:BP|SE|VC|JE)-[0-9]{4}-[0-9]{6}$"
)
_ACTIVE_EXECUTION_STATES = frozenset(
    {"RECORDED", "EVIDENCE_READY", "VOUCHER_LINKED", "POSTED"}
)
_UNPOSTED_EXECUTION_STATES = frozenset(
    {"RECORDED", "EVIDENCE_READY", "VOUCHER_LINKED"}
)


class EosProjectExpenseQueryError(RuntimeError):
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


class SqlAlchemyEosProjectExpenseQueryRepository:
    """Builds a read-only Project expense lineage from existing EOS SoRs."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def resolve_scope(
        self, *, tenant_id: str, project_code: str
    ) -> dict[str, str] | None:
        try:
            with self._session_factory() as session:
                rows = list(
                    session.execute(
                        select(
                            EOS_PROJECT_TABLE.c.project_id,
                            EOS_PROJECT_TABLE.c.project_code,
                            EOS_PROJECT_TABLE.c.name,
                            EOS_PROJECT_COMPANY_BINDING_TABLE.c.company_id,
                        )
                        .join(
                            EOS_PROJECT_COMPANY_BINDING_TABLE,
                            and_(
                                EOS_PROJECT_COMPANY_BINDING_TABLE.c.tenant_id
                                == EOS_PROJECT_TABLE.c.tenant_id,
                                EOS_PROJECT_COMPANY_BINDING_TABLE.c.project_id
                                == EOS_PROJECT_TABLE.c.project_id,
                            ),
                        )
                        .where(
                            EOS_PROJECT_TABLE.c.tenant_id == tenant_id,
                            EOS_PROJECT_TABLE.c.project_code == project_code,
                            EOS_PROJECT_COMPANY_BINDING_TABLE.c.state == "APPROVED",
                        )
                        .order_by(EOS_PROJECT_COMPANY_BINDING_TABLE.c.valid_from.desc())
                        .limit(2)
                    ).mappings()
                )
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        if not rows:
            return None
        if len(rows) > 1 and rows[0]["company_id"] != rows[1]["company_id"]:
            raise EosProjectExpenseQueryError(
                "PROJECT_EXPENSE_COMPANY_BINDING_AMBIGUOUS",
                "Project has more than one active LegalEntity binding",
                status_code=409,
            )
        row = rows[0]
        return {
            "project_id": str(row["project_id"]),
            "project_code": str(row["project_code"]),
            "project_name": str(row["name"]),
            "company_id": str(row["company_id"]),
        }

    def read(
        self,
        *,
        tenant_id: str,
        project_id: str,
        project_code: str,
        company_id: str,
        fiscal_year: int | None,
        period_no: int | None,
        business_number: str | None,
    ) -> dict[str, Any]:
        try:
            with self._session_factory() as session:
                period = self._period(
                    session,
                    tenant_id=tenant_id,
                    company_id=company_id,
                    project_id=project_id,
                    fiscal_year=fiscal_year,
                    period_no=period_no,
                )
                proposals = self._proposals(
                    session,
                    tenant_id=tenant_id,
                    company_id=company_id,
                    project_code=project_code,
                )
                executions = self._executions(
                    session,
                    tenant_id=tenant_id,
                    company_id=company_id,
                    project_id=project_id,
                )
        except EosProjectExpenseQueryError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

        return {
            "period": period,
            "operational_amounts": _operational_amounts(proposals, executions),
            "lineage": _lineage(proposals, executions, business_number),
        }

    @staticmethod
    def _period(
        session: Session,
        *,
        tenant_id: str,
        company_id: str,
        project_id: str,
        fiscal_year: int | None,
        period_no: int | None,
    ) -> dict[str, Any] | None:
        if (fiscal_year is None) != (period_no is None):
            raise EosProjectExpenseQueryError(
                "PROJECT_EXPENSE_PERIOD_INCOMPLETE",
                "fiscal_year and period_no must be supplied together",
                status_code=400,
            )
        statement = (
            select(
                EOS_ACCOUNTING_PERIOD_TABLE.c.period_id,
                EOS_ACCOUNTING_PERIOD_TABLE.c.fiscal_year,
                EOS_ACCOUNTING_PERIOD_TABLE.c.period_no,
                EOS_ACCOUNTING_PERIOD_TABLE.c.start_date,
                EOS_ACCOUNTING_PERIOD_TABLE.c.end_date,
                EOS_ACCOUNTING_PERIOD_TABLE.c.state,
            )
            .join(
                EOS_PROJECT_PNL_PROJECTION_TABLE,
                and_(
                    EOS_PROJECT_PNL_PROJECTION_TABLE.c.tenant_id
                    == EOS_ACCOUNTING_PERIOD_TABLE.c.tenant_id,
                    EOS_PROJECT_PNL_PROJECTION_TABLE.c.company_id
                    == EOS_ACCOUNTING_PERIOD_TABLE.c.company_id,
                    EOS_PROJECT_PNL_PROJECTION_TABLE.c.period_id
                    == EOS_ACCOUNTING_PERIOD_TABLE.c.period_id,
                ),
            )
            .where(
                EOS_ACCOUNTING_PERIOD_TABLE.c.tenant_id == tenant_id,
                EOS_ACCOUNTING_PERIOD_TABLE.c.company_id == company_id,
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.project_id == project_id,
            )
        )
        if fiscal_year is not None:
            statement = statement.where(
                EOS_ACCOUNTING_PERIOD_TABLE.c.fiscal_year == fiscal_year,
                EOS_ACCOUNTING_PERIOD_TABLE.c.period_no == period_no,
            )
        row = (
            session.execute(
                statement.order_by(
                    EOS_ACCOUNTING_PERIOD_TABLE.c.fiscal_year.desc(),
                    EOS_ACCOUNTING_PERIOD_TABLE.c.period_no.desc(),
                    EOS_PROJECT_PNL_PROJECTION_TABLE.c.projection_version.desc(),
                ).limit(1)
            )
            .mappings()
            .one_or_none()
        )
        if row is None and fiscal_year is not None:
            raise EosProjectExpenseQueryError(
                "PROJECT_EXPENSE_PERIOD_NOT_FOUND",
                "Project P&L projection was not found for the requested period",
                status_code=404,
            )
        if row is None:
            return None
        return {
            "period_id": str(row["period_id"]),
            "fiscal_year": int(row["fiscal_year"]),
            "period_no": int(row["period_no"]),
            "start_date": row["start_date"].isoformat(),
            "end_date": row["end_date"].isoformat(),
            "state": str(row["state"]),
        }

    @staticmethod
    def _proposals(
        session: Session,
        *,
        tenant_id: str,
        company_id: str,
        project_code: str,
    ) -> list[dict[str, Any]]:
        rows = session.execute(
            select(
                EOS_BUSINESS_PROPOSAL_TABLE.c.proposal_no,
                EOS_BUSINESS_PROPOSAL_TABLE.c.state,
                EOS_BUSINESS_PROPOSAL_TABLE.c.approved_envelope_id,
                EOS_BUSINESS_PROPOSAL_REVISION_TABLE.c.scope_type,
                EOS_BUSINESS_PROPOSAL_REVISION_TABLE.c.project_codes,
                EOS_APPROVED_DOCUMENT_TABLE.c.approved_amount,
                EOS_APPROVED_DOCUMENT_TABLE.c.approved_currency,
                EOS_APPROVED_DOCUMENT_TABLE.c.state.label("envelope_state"),
            )
            .join(
                EOS_BUSINESS_PROPOSAL_REVISION_TABLE,
                and_(
                    EOS_BUSINESS_PROPOSAL_REVISION_TABLE.c.tenant_id
                    == EOS_BUSINESS_PROPOSAL_TABLE.c.tenant_id,
                    EOS_BUSINESS_PROPOSAL_REVISION_TABLE.c.proposal_id
                    == EOS_BUSINESS_PROPOSAL_TABLE.c.proposal_id,
                    EOS_BUSINESS_PROPOSAL_REVISION_TABLE.c.revision_no
                    == EOS_BUSINESS_PROPOSAL_TABLE.c.current_revision_no,
                ),
            )
            .outerjoin(
                EOS_APPROVED_DOCUMENT_TABLE,
                and_(
                    EOS_APPROVED_DOCUMENT_TABLE.c.tenant_id
                    == EOS_BUSINESS_PROPOSAL_TABLE.c.tenant_id,
                    EOS_APPROVED_DOCUMENT_TABLE.c.envelope_id
                    == EOS_BUSINESS_PROPOSAL_TABLE.c.approved_envelope_id,
                ),
            )
            .where(
                EOS_BUSINESS_PROPOSAL_TABLE.c.tenant_id == tenant_id,
                EOS_BUSINESS_PROPOSAL_TABLE.c.company_id == company_id,
                EOS_BUSINESS_PROPOSAL_TABLE.c.state == "APPROVED",
            )
            .order_by(EOS_BUSINESS_PROPOSAL_TABLE.c.proposal_no)
        ).mappings()
        return [
            dict(row)
            for row in rows
            if project_code in tuple(row["project_codes"] or ())
        ]

    @staticmethod
    def _executions(
        session: Session,
        *,
        tenant_id: str,
        company_id: str,
        project_id: str,
    ) -> list[dict[str, Any]]:
        rows = session.execute(
            select(
                EOS_SPEND_EXECUTION_TABLE.c.envelope_id,
                EOS_SPEND_EXECUTION_TABLE.c.spend_execution_no,
                EOS_SPEND_EXECUTION_TABLE.c.state.label("execution_state"),
                EOS_SPEND_EXECUTION_TABLE.c.original_currency,
                EOS_SPEND_ALLOCATION_TABLE.c.allocated_amount,
                EOS_VOUCHER_CANDIDATE_TABLE.c.voucher_no,
                EOS_VOUCHER_CANDIDATE_TABLE.c.state.label("voucher_state"),
                EOS_JOURNAL_HEADER_TABLE.c.journal_no,
                EOS_JOURNAL_HEADER_TABLE.c.posted_at,
            )
            .join(
                EOS_SPEND_ALLOCATION_TABLE,
                and_(
                    EOS_SPEND_ALLOCATION_TABLE.c.tenant_id
                    == EOS_SPEND_EXECUTION_TABLE.c.tenant_id,
                    EOS_SPEND_ALLOCATION_TABLE.c.execution_id
                    == EOS_SPEND_EXECUTION_TABLE.c.execution_id,
                ),
            )
            .outerjoin(
                EOS_VOUCHER_CANDIDATE_TABLE,
                and_(
                    EOS_VOUCHER_CANDIDATE_TABLE.c.tenant_id
                    == EOS_SPEND_EXECUTION_TABLE.c.tenant_id,
                    EOS_VOUCHER_CANDIDATE_TABLE.c.spend_execution_id
                    == EOS_SPEND_EXECUTION_TABLE.c.execution_id,
                ),
            )
            .outerjoin(
                EOS_JOURNAL_HEADER_TABLE,
                and_(
                    EOS_JOURNAL_HEADER_TABLE.c.tenant_id
                    == EOS_VOUCHER_CANDIDATE_TABLE.c.tenant_id,
                    EOS_JOURNAL_HEADER_TABLE.c.company_id
                    == EOS_VOUCHER_CANDIDATE_TABLE.c.company_id,
                    EOS_JOURNAL_HEADER_TABLE.c.candidate_id
                    == EOS_VOUCHER_CANDIDATE_TABLE.c.candidate_id,
                ),
            )
            .where(
                EOS_SPEND_EXECUTION_TABLE.c.tenant_id == tenant_id,
                EOS_SPEND_EXECUTION_TABLE.c.company_id == company_id,
                EOS_SPEND_ALLOCATION_TABLE.c.project_id == project_id,
            )
            .order_by(
                EOS_SPEND_EXECUTION_TABLE.c.spend_execution_no,
                EOS_VOUCHER_CANDIDATE_TABLE.c.voucher_no,
            )
        ).mappings()
        return [dict(row) for row in rows]


class EosProjectExpenseQueryService:
    def __init__(
        self,
        *,
        repository: SqlAlchemyEosProjectExpenseQueryRepository,
        pnl_repository: SqlAlchemyEosProjectPnlRepository,
        project_authorizer: EosProjectAuthorizationGate,
        privacy_guard: EosProjectPnlPrivacyGuard,
    ) -> None:
        self._repository = repository
        self._pnl_repository = pnl_repository
        self._project_authorizer = project_authorizer
        self._privacy_guard = privacy_guard

    def get(
        self,
        *,
        tenant_id: str,
        project_code: str,
        requester_subject_id: str,
        correlation_id: str,
        fiscal_year: int | None = None,
        period_no: int | None = None,
        business_number: str | None = None,
    ) -> dict[str, Any]:
        tenant = _scoped_id("tenant_id", tenant_id)
        code = _project_code(project_code)
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        correlation = _scoped_id("correlation_id", correlation_id)
        year = _optional_bounded_int("fiscal_year", fiscal_year, 1900, 9999)
        period = _optional_bounded_int("period_no", period_no, 1, 99)
        number = _optional_business_number(business_number)
        scope = self._repository.resolve_scope(tenant_id=tenant, project_code=code)
        if scope is None:
            raise EosProjectExpenseQueryError(
                "PROJECT_EXPENSE_NOT_FOUND",
                "Project was not found in tenant scope",
                status_code=404,
            )
        try:
            authority = self._project_authorizer.authorize(
                tenant_id=tenant,
                subject_id=requester,
                project_id=scope["project_id"],
                action=PROJECT_EXPENSE_READ_ACTION,
                correlation_id=correlation,
                expected_project_code=code,
            )
        except EosProjectAuthorizationError as exc:
            raise EosProjectExpenseQueryError(
                exc.error_code,
                exc.detail,
                status_code=exc.status_code,
                retryable=exc.retryable,
            ) from exc
        result = self._repository.read(
            tenant_id=tenant,
            project_id=scope["project_id"],
            project_code=code,
            company_id=scope["company_id"],
            fiscal_year=year,
            period_no=period,
            business_number=number,
        )
        accounting = None
        selected_period = result["period"]
        if selected_period is not None:
            try:
                projection = self._pnl_repository.get(
                    tenant_id=tenant,
                    company_id=scope["company_id"],
                    project_id=scope["project_id"],
                    period_id=selected_period["period_id"],
                )
                if projection is None:
                    raise EosProjectExpenseQueryError(
                        "PROJECT_EXPENSE_PNL_NOT_FOUND",
                        "Project P&L projection was not found",
                        status_code=404,
                    )
                protected = self._privacy_guard.protect(
                    projection,
                    subject_id=requester,
                    authorization=authority,
                    historical_version_requested=False,
                )
            except EosProjectPnlPersistenceError as exc:
                raise EosProjectExpenseQueryError(
                    exc.error_code,
                    exc.detail,
                    status_code=exc.status_code,
                ) from exc
            except EosPnlPrivacyError as exc:
                raise EosProjectExpenseQueryError(
                    exc.error_code,
                    exc.detail,
                    status_code=exc.status_code,
                    retryable=exc.retryable,
                ) from exc
            accounting = _accounting_projection(protected)
            selected_period = {
                key: value
                for key, value in selected_period.items()
                if key != "period_id"
            }
        return {
            "schema_version": PROJECT_EXPENSE_QUERY_SCHEMA,
            "project_code": code,
            "project_name": scope["project_name"],
            "period": selected_period,
            "operational_amounts": result["operational_amounts"],
            "accounting_actuals": accounting,
            "lineage": result["lineage"],
            "search": {"business_number": number},
        }


def _operational_amounts(
    proposals: list[dict[str, Any]], executions: list[dict[str, Any]]
) -> list[dict[str, str | int]]:
    totals: dict[str, dict[str, Decimal | int]] = defaultdict(
        lambda: {
            "approved_amount": Decimal(0),
            "available_approval_amount": Decimal(0),
            "executed_unposted_amount": Decimal(0),
            "shared_approval_count": 0,
        }
    )
    execution_by_envelope: dict[str, Decimal] = defaultdict(Decimal)
    for item in executions:
        state = str(item["execution_state"])
        currency = str(item["original_currency"])
        amount = Decimal(str(item["allocated_amount"]))
        if state in _ACTIVE_EXECUTION_STATES:
            execution_by_envelope[str(item["envelope_id"])] += amount
        if state in _UNPOSTED_EXECUTION_STATES:
            totals[currency]["executed_unposted_amount"] += amount
    for item in proposals:
        if item["envelope_state"] != "ACTIVE" or item["approved_amount"] is None:
            continue
        currency = str(item["approved_currency"])
        if item["scope_type"] != "PROJECT":
            totals[currency]["shared_approval_count"] += 1
            continue
        amount = Decimal(str(item["approved_amount"]))
        used = execution_by_envelope.get(str(item["approved_envelope_id"]), Decimal(0))
        totals[currency]["approved_amount"] += amount
        totals[currency]["available_approval_amount"] += max(amount - used, Decimal(0))
    return [
        {
            "currency": currency,
            "approved_amount": _money(values["approved_amount"]),
            "available_approval_amount": _money(values["available_approval_amount"]),
            "executed_unposted_amount": _money(values["executed_unposted_amount"]),
            "shared_approval_count": int(values["shared_approval_count"]),
        }
        for currency, values in sorted(totals.items())
    ]


def _lineage(
    proposals: list[dict[str, Any]],
    executions: list[dict[str, Any]],
    business_number: str | None,
) -> list[dict[str, Any]]:
    proposal_by_envelope = {
        str(item["approved_envelope_id"]): item
        for item in proposals
        if item["approved_envelope_id"] is not None
    }
    items: list[dict[str, Any]] = []
    execution_envelopes: set[str] = set()
    for execution in executions:
        envelope = str(execution["envelope_id"])
        execution_envelopes.add(envelope)
        proposal = proposal_by_envelope.get(envelope)
        item = {
            "proposal_no": proposal["proposal_no"] if proposal else None,
            "spend_execution_no": execution["spend_execution_no"],
            "voucher_no": execution["voucher_no"],
            "journal_no": execution["journal_no"],
            "state": execution["execution_state"],
            "amount": _money(execution["allocated_amount"]),
            "currency": execution["original_currency"],
            "posted_at": (
                execution["posted_at"].isoformat()
                if execution["posted_at"] is not None
                else None
            ),
        }
        if _matches_number(item, business_number):
            items.append(item)
    for envelope, proposal in proposal_by_envelope.items():
        if envelope in execution_envelopes:
            continue
        item = {
            "proposal_no": proposal["proposal_no"],
            "spend_execution_no": None,
            "voucher_no": None,
            "journal_no": None,
            "state": "APPROVED",
            "amount": _money(proposal["approved_amount"]),
            "currency": proposal["approved_currency"],
            "posted_at": None,
        }
        if _matches_number(item, business_number):
            items.append(item)
    return items


def _matches_number(item: Mapping[str, Any], number: str | None) -> bool:
    if number is None:
        return True
    return number in {
        item.get("proposal_no"),
        item.get("spend_execution_no"),
        item.get("voucher_no"),
        item.get("journal_no"),
    }


def _accounting_projection(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "currency": value["functional_currency"],
        "posted_direct_amount": value["posted_direct_cost"],
        "allocated_amount": value["posted_allocated_cost"],
        "unallocated_amount": value["operating_unallocated_cost"],
        "posted_revenue": value["posted_revenue"],
        "operating_result": value["posted_operating_result"],
        "freshness_status": value["freshness_status"],
        "reconciliation_status": value["reconciliation_status"],
        "as_of": value["as_of"],
    }


def _project_code(value: Any) -> str:
    text = str(value).strip().upper()
    if _PROJECT_CODE.fullmatch(text) is None:
        raise _invalid("project_code has an invalid format")
    return text


def _scoped_id(name: str, value: Any) -> str:
    text = str(value).strip()
    if _SCOPED_ID.fullmatch(text) is None:
        raise _invalid(f"{name} has an invalid format")
    return text


def _optional_business_number(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().upper()
    if _BUSINESS_NUMBER.fullmatch(text) is None:
        raise _invalid("business_number has an invalid format")
    return text


def _optional_bounded_int(name: str, value: Any, minimum: int, maximum: int) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise _invalid(f"{name} has an invalid value")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(f"{name} has an invalid value") from exc
    if parsed < minimum or parsed > maximum:
        raise _invalid(f"{name} has an invalid value")
    return parsed


def _money(value: Any) -> str:
    return format(Decimal(str(value)).quantize(Decimal("0.0001")), ".4f")


def _invalid(detail: str) -> EosProjectExpenseQueryError:
    return EosProjectExpenseQueryError(
        "PROJECT_EXPENSE_INVALID_ARGUMENT", detail, status_code=400
    )


def _unavailable() -> EosProjectExpenseQueryError:
    return EosProjectExpenseQueryError(
        "PROJECT_EXPENSE_QUERY_UNAVAILABLE",
        "Project expense query is unavailable",
        status_code=503,
        retryable=True,
    )


__all__ = (
    "PROJECT_EXPENSE_QUERY_SCHEMA",
    "EosProjectExpenseQueryError",
    "EosProjectExpenseQueryService",
    "SqlAlchemyEosProjectExpenseQueryRepository",
)
