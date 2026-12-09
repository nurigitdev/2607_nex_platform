from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .accounting_periods import EOS_ACCOUNTING_PERIOD_TABLE
from .accounts import EOS_ACCOUNT_TABLE
from .cost_source_pools import (
    EosCostSourcePoolError,
    EosCostSourcePoolService,
)
from .journals import EOS_JOURNAL_HEADER_TABLE, EOS_JOURNAL_LINE_TABLE
from .legal_entities import (
    EOS_LEGAL_ENTITY_TABLE,
    EOS_PROJECT_COMPANY_BINDING_TABLE,
)
from .pnl_privacy import EosPnlPrivacyError, EosProjectPnlPrivacyGuard
from .project_authorization import (
    EosProjectAuthorizationError,
    EosProjectAuthorizationGate,
)
from .project_pnl import (
    EosProjectPnlPersistenceError,
    SqlAlchemyEosProjectPnlRepository,
    build_project_pnl_records,
)
from .project_pnl_projector import (
    EosProjectPnlProjector,
    EosProjectPnlProjectorError,
    ProjectPnlRebuildRequest,
)
from .projects import EOS_PROJECT_TABLE

PROJECT_PNL_RECONCILE_OPERATION = "FINANCE.PROJECT_PNL.RECONCILE"
PROJECT_PNL_RECONCILE_SCHEMA = "eos_project_pnl_reconcile.v1"
PROJECT_PNL_RECONCILE_ACTION = "finance:report:read"

_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")


class EosProjectPnlReconcileError(RuntimeError):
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
class DirectJournalComponent:
    journal_id: str
    journal_line_no: int
    account_category: str
    posted_at: Any


@dataclass(frozen=True)
class ProjectPeriodAuthority:
    tenant_id: str
    company_id: str
    project_id: str
    project_code: str
    project_status: str
    period_id: str
    fiscal_year: int
    period_no: int
    functional_currency: str
    components: tuple[DirectJournalComponent, ...]


class SqlAlchemyEosProjectPnlReconcileSource:
    """Resolves Project/period authority and directly attributed Journal lines."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def resolve(
        self,
        *,
        tenant_id: str,
        project_code: str,
        fiscal_year: int,
        period_no: int,
    ) -> ProjectPeriodAuthority:
        try:
            with self._session_factory() as session:
                authority_rows = list(
                    session.execute(
                        _authority_statement(
                            tenant_id=tenant_id,
                            project_code=project_code,
                            fiscal_year=fiscal_year,
                            period_no=period_no,
                        )
                    ).mappings()
                )
                if len(authority_rows) != 1:
                    if not authority_rows:
                        raise EosProjectPnlReconcileError(
                            "PROJECT_PNL_RECONCILE_SCOPE_NOT_FOUND",
                            "Project Code and accounting period did not resolve to one approved company scope",
                            status_code=404,
                        )
                    raise EosProjectPnlReconcileError(
                        "PROJECT_PNL_RECONCILE_SCOPE_AMBIGUOUS",
                        "Project Code and accounting period resolve to more than one company scope",
                        status_code=409,
                    )
                authority = authority_rows[0]
                component_rows = session.execute(
                    _component_statement(
                        tenant_id=tenant_id,
                        company_id=str(authority["company_id"]),
                        project_id=str(authority["project_id"]),
                        period_id=str(authority["period_id"]),
                    )
                ).mappings()
                components = tuple(
                    DirectJournalComponent(
                        journal_id=str(row["journal_id"]),
                        journal_line_no=int(row["line_no"]),
                        account_category=str(row["account_category"]),
                        posted_at=row["posted_at"],
                    )
                    for row in component_rows
                )
        except EosProjectPnlReconcileError:
            raise
        except SQLAlchemyError as exc:
            raise EosProjectPnlReconcileError(
                "PROJECT_PNL_RECONCILE_SOURCE_UNAVAILABLE",
                "Project P&L reconciliation source is unavailable",
                status_code=503,
                retryable=True,
            ) from exc
        return ProjectPeriodAuthority(
            tenant_id=tenant_id,
            company_id=str(authority["company_id"]),
            project_id=str(authority["project_id"]),
            project_code=str(authority["project_code"]),
            project_status=str(authority["project_status"]),
            period_id=str(authority["period_id"]),
            fiscal_year=int(authority["fiscal_year"]),
            period_no=int(authority["period_no"]),
            functional_currency=str(authority["functional_currency"]),
            components=components,
        )


class EosProjectPnlReconcileService:
    """Admit direct Journal facts, rebuild P&L, and return a protected projection."""

    def __init__(
        self,
        *,
        source: SqlAlchemyEosProjectPnlReconcileSource,
        source_pool_service: EosCostSourcePoolService,
        projector: EosProjectPnlProjector,
        repository: SqlAlchemyEosProjectPnlRepository,
        project_authorizer: EosProjectAuthorizationGate,
        privacy_guard: EosProjectPnlPrivacyGuard,
    ) -> None:
        self._source = source
        self._source_pool_service = source_pool_service
        self._projector = projector
        self._repository = repository
        self._project_authorizer = project_authorizer
        self._privacy_guard = privacy_guard

    def reconcile(
        self,
        *,
        tenant_id: str,
        project_code: str,
        fiscal_year: int,
        period_no: int,
        requester_subject_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        tenant = _scoped_id("tenant_id", tenant_id, limit=128)
        code = _project_code(project_code)
        year = _bounded_int("fiscal_year", fiscal_year, 1900, 9999)
        period = _bounded_int("period_no", period_no, 1, 99)
        requester = _scoped_id(
            "requester_subject_id", requester_subject_id, limit=128
        )
        correlation = _scoped_id("correlation_id", correlation_id, limit=128)
        authority = self._source.resolve(
            tenant_id=tenant,
            project_code=code,
            fiscal_year=year,
            period_no=period,
        )
        try:
            authorization = self._project_authorizer.authorize(
                tenant_id=tenant,
                subject_id=requester,
                project_id=authority.project_id,
                action=PROJECT_PNL_RECONCILE_ACTION,
                correlation_id=correlation,
                expected_project_code=code,
            )
        except EosProjectAuthorizationError as exc:
            raise _mapped_error(exc) from exc

        admitted = self._admit_direct_components(authority)
        latest = self._latest(authority)
        if not authority.components and latest is None:
            raise EosProjectPnlReconcileError(
                "PROJECT_PNL_RECONCILE_NO_ELIGIBLE_SOURCE",
                "No directly attributed revenue or expense Journal line exists for the requested Project and period",
                status_code=404,
            )
        projection, disposition = self._project(authority, latest)
        try:
            protected = self._privacy_guard.protect(
                projection,
                subject_id=requester,
                authorization=authorization,
                historical_version_requested=False,
            )
        except EosPnlPrivacyError as exc:
            raise _mapped_error(exc) from exc
        return {
            "schema_version": PROJECT_PNL_RECONCILE_SCHEMA,
            "operation": PROJECT_PNL_RECONCILE_OPERATION,
            "disposition": disposition,
            "tenant_id": tenant,
            "company_id": authority.company_id,
            "project_id": authority.project_id,
            "project_code": authority.project_code,
            "accounting_period": {
                "period_id": authority.period_id,
                "fiscal_year": authority.fiscal_year,
                "period_no": authority.period_no,
            },
            "direct_source_pools": [
                {
                    "pool_id": str(item["pool_id"]),
                    "journal_id": str(item["journal_id"]),
                    "journal_line_no": int(item["journal_line_no"]),
                    "source_kind": str(item["source_kind"]),
                    "source_hash": str(item["source_hash"]),
                    "disposition": str(item["idempotency_disposition"]),
                }
                for item in admitted
            ],
            "projection": protected,
        }

    def _admit_direct_components(
        self, authority: ProjectPeriodAuthority
    ) -> tuple[dict[str, Any], ...]:
        admitted: list[dict[str, Any]] = []
        for component in authority.components:
            source_kind = (
                "REVENUE" if component.account_category == "REVENUE" else "OTHER"
            )
            try:
                admitted.append(
                    self._source_pool_service.admit(
                        tenant_id=authority.tenant_id,
                        company_id=authority.company_id,
                        journal_id=component.journal_id,
                        journal_line_no=component.journal_line_no,
                        payload={
                            "schema_version": "eos_cost_source_pool_admit.v1",
                            "source_kind": source_kind,
                            "allocation_mode": "DIRECT",
                        },
                    )
                )
            except EosCostSourcePoolError as exc:
                raise _mapped_error(exc) from exc
        return tuple(admitted)

    def _latest(
        self, authority: ProjectPeriodAuthority
    ) -> Mapping[str, Any] | None:
        try:
            return self._repository.get(
                tenant_id=authority.tenant_id,
                company_id=authority.company_id,
                project_id=authority.project_id,
                period_id=authority.period_id,
            )
        except EosProjectPnlPersistenceError as exc:
            raise _mapped_error(exc) from exc

    def _project(
        self,
        authority: ProjectPeriodAuthority,
        latest: Mapping[str, Any] | None,
    ) -> tuple[dict[str, Any], str]:
        source_boundary = max(
            (item.posted_at for item in authority.components),
            default=None,
        )
        if latest is not None:
            latest_boundary = _projection_time(latest)
            if source_boundary is None or source_boundary <= latest_boundary:
                replay_request = _request(
                    authority,
                    version=int(latest["projection_version"]),
                    as_of=latest_boundary,
                )
                expected = self._preview(replay_request)
                if expected["projection_hash"] == latest.get("projection_hash"):
                    return dict(latest), "EXACT_REPLAY"
            boundary = max(
                source_boundary or latest_boundary,
                latest_boundary + timedelta(microseconds=1),
            )
            version = int(latest["projection_version"]) + 1
        else:
            if source_boundary is None:
                raise EosProjectPnlReconcileError(
                    "PROJECT_PNL_RECONCILE_NO_ELIGIBLE_SOURCE",
                    "Project P&L cannot be initialized without an eligible source",
                    status_code=404,
                )
            boundary = source_boundary
            version = 1
        request = _request(authority, version=version, as_of=boundary)
        try:
            return self._projector.rebuild(request), "CREATED"
        except EosProjectPnlProjectorError as exc:
            raise _mapped_error(exc) from exc
        except EosProjectPnlPersistenceError as exc:
            if exc.status_code == 409:
                converged = self._latest(authority)
                if converged is not None:
                    expected = self._preview(request)
                    if expected["projection_hash"] == converged.get("projection_hash"):
                        return dict(converged), "EXACT_REPLAY"
            raise _mapped_error(exc) from exc

    def _preview(self, request: ProjectPnlRebuildRequest) -> dict[str, Any]:
        try:
            draft, components = self._projector.preview(request)
            header, _ = build_project_pnl_records(draft, components)
            return header
        except (EosProjectPnlProjectorError, EosProjectPnlPersistenceError) as exc:
            raise _mapped_error(exc) from exc


def _authority_statement(
    *, tenant_id: str, project_code: str, fiscal_year: int, period_no: int
):
    project = EOS_PROJECT_TABLE
    binding = EOS_PROJECT_COMPANY_BINDING_TABLE
    period = EOS_ACCOUNTING_PERIOD_TABLE
    return (
        select(
            project.c.project_id,
            project.c.project_code,
            project.c.status.label("project_status"),
            EOS_LEGAL_ENTITY_TABLE.c.functional_currency,
            binding.c.company_id,
            period.c.period_id,
            period.c.fiscal_year,
            period.c.period_no,
        )
        .join(
            binding,
            and_(
                binding.c.tenant_id == project.c.tenant_id,
                binding.c.project_id == project.c.project_id,
            ),
        )
        .join(
            period,
            and_(
                period.c.tenant_id == binding.c.tenant_id,
                period.c.company_id == binding.c.company_id,
                binding.c.valid_from <= period.c.end_date,
                (binding.c.valid_until.is_(None))
                | (binding.c.valid_until > period.c.start_date),
            ),
        )
        .join(
            EOS_LEGAL_ENTITY_TABLE,
            and_(
                EOS_LEGAL_ENTITY_TABLE.c.tenant_id == binding.c.tenant_id,
                EOS_LEGAL_ENTITY_TABLE.c.company_id == binding.c.company_id,
            ),
        )
        .where(
            project.c.tenant_id == tenant_id,
            project.c.project_code == project_code,
            project.c.status.in_(("ACTIVE", "CLOSING")),
            binding.c.state == "APPROVED",
            period.c.fiscal_year == fiscal_year,
            period.c.period_no == period_no,
        )
        .order_by(binding.c.valid_from.desc())
        .limit(2)
    )


def _component_statement(
    *, tenant_id: str, company_id: str, project_id: str, period_id: str
):
    header = EOS_JOURNAL_HEADER_TABLE
    line = EOS_JOURNAL_LINE_TABLE
    account = EOS_ACCOUNT_TABLE
    return (
        select(
            header.c.journal_id,
            line.c.line_no,
            account.c.category.label("account_category"),
            header.c.posted_at,
        )
        .join(
            line,
            and_(
                line.c.tenant_id == header.c.tenant_id,
                line.c.company_id == header.c.company_id,
                line.c.journal_id == header.c.journal_id,
            ),
        )
        .join(
            account,
            and_(
                account.c.tenant_id == line.c.tenant_id,
                account.c.account_id == line.c.account_id,
            ),
        )
        .where(
            header.c.tenant_id == tenant_id,
            header.c.company_id == company_id,
            header.c.period_id == period_id,
            header.c.state == "POSTED",
            line.c.project_id == project_id,
            account.c.category.in_(("EXPENSE", "REVENUE")),
        )
        .order_by(header.c.posted_at, header.c.journal_id, line.c.line_no)
    )


def _request(
    authority: ProjectPeriodAuthority, *, version: int, as_of: Any
) -> ProjectPnlRebuildRequest:
    return ProjectPnlRebuildRequest(
        tenant_id=authority.tenant_id,
        company_id=authority.company_id,
        project_id=authority.project_id,
        project_code=authority.project_code,
        period_id=authority.period_id,
        projection_version=version,
        functional_currency=authority.functional_currency,
        as_of=as_of,
        evaluated_at=as_of,
    )


def _projection_time(projection: Mapping[str, Any]):
    from datetime import datetime

    value = projection.get("as_of")
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _project_code(value: Any) -> str:
    text = str(value).strip().upper()
    if not _PROJECT_CODE.fullmatch(text):
        raise _invalid("project_code", "must be a canonical 11-character Project Code")
    return text


def _scoped_id(name: str, value: Any, *, limit: int) -> str:
    text = str(value).strip()
    if len(text) > limit or not _SCOPED_ID.fullmatch(text):
        raise _invalid(name, f"must contain 1..{limit} scoped characters")
    return text


def _bounded_int(name: str, value: Any, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        raise _invalid(name, "must be an integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(name, "must be an integer") from exc
    if parsed < minimum or parsed > maximum:
        raise _invalid(name, f"must be between {minimum} and {maximum}")
    return parsed


def _mapped_error(exc: Any) -> EosProjectPnlReconcileError:
    return EosProjectPnlReconcileError(
        str(getattr(exc, "error_code", "PROJECT_PNL_RECONCILE_FAILED")),
        str(getattr(exc, "detail", str(exc))),
        status_code=int(getattr(exc, "status_code", 503)),
        retryable=bool(getattr(exc, "retryable", False)),
    )


def _invalid(name: str, detail: str) -> EosProjectPnlReconcileError:
    return EosProjectPnlReconcileError(
        "PROJECT_PNL_RECONCILE_INVALID_ARGUMENT",
        f"{name} {detail}",
        status_code=400,
    )
