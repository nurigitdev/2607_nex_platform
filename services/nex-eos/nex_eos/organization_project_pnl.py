from __future__ import annotations

import re
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from .organization_project_owner import (
    ORGANIZATION_PROJECT_PNL_READ_SCOPE,
    EosOrganizationProjectOwnerService,
)
from .organization_resource_cursor import EosOrganizationResourceCursorCodec
from .organization_result_projection import organization_result_projection_hash
from .pnl_privacy import EosPnlPrivacyError, EosProjectPnlPrivacyGuard
from .project_authorization import EosProjectAuthorizationEvidence
from .project_pnl_temporal import (
    SqlAlchemyEosTemporalProjectPnlRepository,
    project_pnl_public_projection,
)
from .project_temporal_query import normalize_project_temporal_selector

ORGANIZATION_PROJECT_PNL_LIST_SCHEMA = "eos.organization-project-pnl-list.v1"
ORGANIZATION_PROJECT_PNL_GET_SCHEMA = "eos.organization-project-pnl-get.v1"

_RESOURCE_KIND = "PROJECT_PNL"
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_MAX_SCAN = 5000
_BATCH_SIZE = 500


class EosOrganizationProjectPnlError(RuntimeError):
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


@dataclass
class EosOrganizationProjectPnlService:
    repository: SqlAlchemyEosTemporalProjectPnlRepository
    organization_projects: EosOrganizationProjectOwnerService
    privacy_guard: EosProjectPnlPrivacyGuard
    cursor_codec: EosOrganizationResourceCursorCodec
    business_timezone: str = "Asia/Seoul"
    fiscal_year_start_month: int = 1
    maximum_scan: int = _MAX_SCAN
    clock: Any = lambda: datetime.now(UTC)

    def list_project_pnl(
        self,
        *,
        tenant_id: str,
        company_id: str,
        subject_id: str,
        selector: Mapping[str, Any] | None,
        organization_selector: Mapping[str, Any],
        limit: int,
        cursor: str | None,
        correlation_id: str,
    ) -> dict[str, Any]:
        context = self._context(
            tenant_id=tenant_id,
            company_id=company_id,
            subject_id=subject_id,
            selector=selector,
        )
        page_limit = _limit(limit)
        candidates = self._all_candidates(context)
        admitted, authority = self._authorize_and_protect(
            context=context,
            candidates=candidates,
            organization_selector=organization_selector,
            historical_version_requested=False,
        )
        selector_hash = semantic_sha256_hash_ref(
            {
                "selector": context["selector"],
                "accounting_period_ids": list(context["period_ids"]),
                "organization_receipt_hashes": authority["receipt_hashes"],
            }
        )
        after = None
        if cursor is not None:
            after = self.cursor_codec.decode(
                cursor,
                tenant_id=context["tenant_id"],
                subject_id=context["subject_id"],
                resource_kind=_RESOURCE_KIND,
                selector_hash=selector_hash,
                authority_revision=authority["authority_revision"],
            )
        ordered = sorted(admitted, key=_order_key)
        if after is not None:
            ordered = [
                item
                for item in ordered
                if _order_key(item) > (after[0].date(), after[1])
            ]
        has_more = len(ordered) > page_limit
        page = ordered[:page_limit]
        next_cursor = None
        if has_more and page:
            last = page[-1]
            next_cursor = self.cursor_codec.encode(
                tenant_id=context["tenant_id"],
                subject_id=context["subject_id"],
                resource_kind=_RESOURCE_KIND,
                selector_hash=selector_hash,
                authority_revision=authority["authority_revision"],
                last_occurred_at=datetime.combine(
                    last["period_start"], time.min, tzinfo=UTC
                ),
                last_resource_key=str(last["project_code"]),
            )
        result = {
            "operation_id": "FINANCE.PROJECT_PNL.LIST",
            "scope_mode": "LED_ORGANIZATION",
            "applied_selector": context["selector"],
            "organization_scope": authority["organization_scope"],
            "items": [item["public_projection"] for item in page],
            "next_cursor": next_cursor,
            "authority": {
                "current_authorization_revision": authority["authority_revision"],
                "organization_scope_receipt_hashes": authority["receipt_hashes"],
                "fresh": True,
            },
        }
        return {
            "schema_version": ORGANIZATION_PROJECT_PNL_LIST_SCHEMA,
            **result,
            "query_hash": semantic_sha256_hash_ref(
                {
                    "tenant_id": context["tenant_id"],
                    "company_id": context["company_id"],
                    "subject_id": context["subject_id"],
                    "selector_hash": selector_hash,
                    "correlation_id": correlation_id,
                    "cursor_hash": (
                        semantic_sha256_hash_ref({"cursor": cursor}) if cursor else None
                    ),
                }
            ),
            "projection_hash": organization_result_projection_hash(result),
            "result_hash": semantic_sha256_hash_ref(
                {
                    **result,
                    "projection_hash": organization_result_projection_hash(result),
                }
            ),
        }

    def get_project_pnl(
        self,
        *,
        tenant_id: str,
        company_id: str,
        subject_id: str,
        project_code: str,
        selector: Mapping[str, Any] | None,
        organization_selector: Mapping[str, Any],
        correlation_id: str,
        projection_version: int | None = None,
    ) -> dict[str, Any]:
        context = self._context(
            tenant_id=tenant_id,
            company_id=company_id,
            subject_id=subject_id,
            selector=selector,
        )
        if len(context["periods"]) != 1:
            raise EosOrganizationProjectPnlError(
                "ORGANIZATION_PROJECT_PNL_PERIOD_AMBIGUOUS",
                "Organization Project P&L GET requires one AccountingPeriod",
                status_code=409,
            )
        code = _project(project_code)
        project = self.organization_projects.query_service.resolve_project_reference(
            tenant_id=context["tenant_id"], project_code=code
        )
        period = context["periods"][0]
        version = _optional_version(projection_version)
        projection = self.repository.get_projection(
            tenant_id=context["tenant_id"],
            company_id=context["company_id"],
            project_id=str(project["project_id"]),
            period_id=str(period["period_id"]),
            projection_version=version,
        )
        if projection is None:
            raise _not_found()
        candidate = {
            "tenant_id": context["tenant_id"],
            "project_id": str(project["project_id"]),
            "period_id": str(period["period_id"]),
            "projection_version": int(projection["projection_version"]),
            "project_code": code,
            "project_name": str(project["name"]),
            "status": str(project["status"]),
            "version": int(project["version"]),
            "start_date": project.get("start_date"),
            "end_date": project.get("end_date"),
            "currency": str(project["currency"]),
            "fiscal_year": int(period["fiscal_year"]),
            "period_no": int(period["period_no"]),
            "period_start": date.fromisoformat(period["start_date"]),
            "period_end": date.fromisoformat(period["end_date"]),
            "projection": projection,
        }
        admitted, authority = self._authorize_and_protect(
            context=context,
            candidates=[candidate],
            organization_selector=organization_selector,
            historical_version_requested=projection_version is not None,
        )
        if not admitted:
            raise _not_found()
        result = {
            "operation_id": "FINANCE.PROJECT_PNL.GET",
            "scope_mode": "LED_ORGANIZATION",
            "applied_selector": context["selector"],
            "organization_scope": authority["organization_scope"],
            "item": admitted[0]["public_projection"],
            "authority": {
                "current_authorization_revision": authority["authority_revision"],
                "organization_scope_receipt_hashes": authority["receipt_hashes"],
                "fresh": True,
            },
        }
        return {
            "schema_version": ORGANIZATION_PROJECT_PNL_GET_SCHEMA,
            **result,
            "query_hash": semantic_sha256_hash_ref(
                {
                    "tenant_id": context["tenant_id"],
                    "company_id": context["company_id"],
                    "subject_id": context["subject_id"],
                    "project_code": code,
                    "selector": context["selector"],
                    "projection_version": projection_version,
                    "receipt_hashes": authority["receipt_hashes"],
                    "correlation_id": correlation_id,
                }
            ),
            "projection_hash": organization_result_projection_hash(result),
            "result_hash": semantic_sha256_hash_ref(
                {
                    **result,
                    "projection_hash": organization_result_projection_hash(result),
                }
            ),
        }

    def _context(
        self,
        *,
        tenant_id: str,
        company_id: str,
        subject_id: str,
        selector: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        tenant = _scoped("tenant_id", tenant_id)
        company = _uuid("company_id", company_id)
        actor = _scoped("subject_id", subject_id)
        now = _aware(self.clock())
        payload = dict(selector or {})
        if not payload:
            try:
                local_year = now.astimezone(ZoneInfo(self.business_timezone)).year
            except ZoneInfoNotFoundError as exc:
                raise _unavailable("Business timezone is invalid") from exc
            payload = {"mode": "FISCAL_YEAR", "fiscal_year": local_year}
        normalized = normalize_project_temporal_selector(
            payload,
            business_timezone=self.business_timezone,
            server_now=now,
            fiscal_year_start_month=self.fiscal_year_start_month,
        )
        periods = self.repository.list_periods(
            tenant_id=tenant, company_id=company, selector=normalized
        )
        return {
            "tenant_id": tenant,
            "company_id": company,
            "subject_id": actor,
            "selector": normalized.to_projection(),
            "periods": periods,
            "period_ids": tuple(item["period_id"] for item in periods),
        }

    def _all_candidates(self, context: Mapping[str, Any]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        after_code = after_period = None
        while True:
            batch = self.repository.list_latest_candidates(
                tenant_id=context["tenant_id"],
                company_id=context["company_id"],
                period_ids=context["period_ids"],
                after_project_code=after_code,
                after_period_start=after_period,
                limit=_BATCH_SIZE,
            )
            if not batch:
                break
            result.extend(batch)
            if len(result) > self.maximum_scan:
                raise EosOrganizationProjectPnlError(
                    "ORGANIZATION_PROJECT_PNL_SCAN_LIMIT_EXCEEDED",
                    "P&L query is too broad; narrow the organization or period",
                    status_code=422,
                )
            last = batch[-1]
            after_code = str(last["project_code"])
            after_period = last["period_start"].isoformat()
            if len(batch) < _BATCH_SIZE:
                break
        return result

    def _authorize_and_protect(
        self,
        *,
        context: Mapping[str, Any],
        candidates: Sequence[Mapping[str, Any]],
        organization_selector: Mapping[str, Any],
        historical_version_requested: bool,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        grouped: dict[tuple[date, date], list[Mapping[str, Any]]] = defaultdict(list)
        for candidate in candidates:
            grouped[(candidate["period_start"], candidate["period_end"])].append(
                candidate
            )
        if not grouped:
            normalized = context["selector"]
            authorization = self.organization_projects.authorize_projects(
                tenant_id=context["tenant_id"],
                subject_id=context["subject_id"],
                selector={
                    "mode": "DATE_RANGE",
                    "range_start": normalized["range_start"],
                    "range_end": normalized["range_end"],
                    "status_filter": normalized["status_filter"],
                },
                organization_selector=organization_selector,
                operation_id="FINANCE.PROJECT_PNL.LIST",
                required_scope=ORGANIZATION_PROJECT_PNL_READ_SCOPE,
                projects=(),
            )
            return [], _authority(authorization)

        protected: list[dict[str, Any]] = []
        authority_revision = None
        receipt_hashes: list[str] = []
        organization_scope = None
        observed_at = _aware(self.clock())
        for (period_start, period_end), group in sorted(grouped.items()):
            authority_projects = tuple(
                {
                    **candidate,
                    "name": str(candidate["project_name"]),
                }
                for candidate in group
            )
            authorization = self.organization_projects.authorize_projects(
                tenant_id=context["tenant_id"],
                subject_id=context["subject_id"],
                selector=_period_selector(
                    period_start,
                    period_end,
                    timezone_name=self.business_timezone,
                ),
                organization_selector=organization_selector,
                operation_id="FINANCE.PROJECT_PNL.READ",
                required_scope=ORGANIZATION_PROJECT_PNL_READ_SCOPE,
                projects=authority_projects,
            )
            if (
                authority_revision is not None
                and authorization["authority_revision"] != authority_revision
            ):
                raise EosOrganizationProjectPnlError(
                    "ORGANIZATION_PROJECT_PNL_AUTHORITY_CHANGED",
                    "P&L authority changed while the result set was resolved",
                    status_code=409,
                )
            authority_revision = authorization["authority_revision"]
            organization_scope = authorization["organization_scope"]
            receipt_hash = str(authorization["organization_receipt"]["receipt_hash"])
            receipt_hashes.append(receipt_hash)
            by_code = {
                str(item["project_code"]): item for item in authorization["items"]
            }
            for candidate in group:
                project_authority = by_code.get(str(candidate["project_code"]))
                if project_authority is None:
                    continue
                projection = candidate["projection"]
                if projection.get("freshness_status") != "CURRENT":
                    raise EosOrganizationProjectPnlError(
                        "ORGANIZATION_PROJECT_PNL_PROJECTION_STALE",
                        "Project P&L projection requires explicit reconciliation",
                        status_code=409,
                    )
                evidence_hash = str(
                    project_authority["organization_project_evidence_hash"]
                )
                evidence = EosProjectAuthorizationEvidence(
                    decision_ref=semantic_sha256_hash_ref(
                        {
                            "organization_receipt_hash": receipt_hash,
                            "organization_project_evidence_hash": evidence_hash,
                            "project_code": candidate["project_code"],
                            "period_start": period_start.isoformat(),
                            "period_end": period_end.isoformat(),
                        }
                    ),
                    project_code=str(candidate["project_code"]),
                    project_role="LED_ORGANIZATION",
                    project_status=str(project_authority["status"]),
                    source_version=1,
                    projection_event_hash=evidence_hash,
                    authorization_revision_hash=str(authority_revision),
                    decided_at=observed_at.isoformat(timespec="microseconds"),
                )
                try:
                    guarded = self.privacy_guard.protect(
                        projection,
                        subject_id=context["subject_id"],
                        authorization=evidence,
                        historical_version_requested=historical_version_requested,
                        observed_at=observed_at,
                    )
                except EosPnlPrivacyError as exc:
                    raise EosOrganizationProjectPnlError(
                        exc.error_code,
                        exc.detail,
                        status_code=exc.status_code,
                        retryable=exc.retryable,
                    ) from exc
                protected.append(
                    {
                        **candidate,
                        "public_projection": project_pnl_public_projection(
                            candidate, guarded
                        ),
                    }
                )
        if authority_revision is None or organization_scope is None:
            raise _unavailable("Organization P&L authority was not resolved")
        return protected, {
            "authority_revision": authority_revision,
            "receipt_hashes": sorted(set(receipt_hashes)),
            "organization_scope": organization_scope,
        }


def _authority(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "authority_revision": value["authority_revision"],
        "receipt_hashes": [value["organization_receipt"]["receipt_hash"]],
        "organization_scope": value["organization_scope"],
    }


def _period_selector(start: date, end: date, *, timezone_name: str) -> dict[str, Any]:
    try:
        timezone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise _unavailable("Business timezone is invalid") from exc
    return {
        "mode": "DATE_RANGE",
        "range_start": datetime.combine(start, time.min, timezone).isoformat(),
        "range_end": datetime.combine(
            end + timedelta(days=1), time.min, timezone
        ).isoformat(),
    }


def _order_key(value: Mapping[str, Any]) -> tuple[date, str]:
    return value["period_start"], str(value["project_code"])


def _scoped(name: str, value: Any) -> str:
    normalized = str(value or "").strip()
    if _SCOPED_ID.fullmatch(normalized) is None:
        raise _invalid(f"{name} is invalid")
    return normalized


def _project(value: Any) -> str:
    normalized = str(value or "").strip().upper()
    if _PROJECT_CODE.fullmatch(normalized) is None:
        raise _invalid("project_code is invalid")
    return normalized


def _uuid(name: str, value: Any) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise _invalid(f"{name} must be a UUID") from exc


def _limit(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 100:
        raise _invalid("limit must be between 1 and 100")
    return value


def _optional_version(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _invalid("projection_version must be a positive integer")
    return value


def _aware(value: Any) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise _invalid("timestamp is invalid") from exc
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("timestamp must be timezone-aware")
    return value.astimezone(UTC)


def _invalid(detail: str) -> EosOrganizationProjectPnlError:
    return EosOrganizationProjectPnlError(
        "ORGANIZATION_PROJECT_PNL_INVALID",
        detail,
        status_code=422,
    )


def _not_found() -> EosOrganizationProjectPnlError:
    return EosOrganizationProjectPnlError(
        "ORGANIZATION_PROJECT_PNL_NOT_AUTHORIZED_OR_NOT_FOUND",
        "Project P&L was not found in the admitted organization scope",
        status_code=404,
    )


def _unavailable(detail: str) -> EosOrganizationProjectPnlError:
    return EosOrganizationProjectPnlError(
        "ORGANIZATION_PROJECT_PNL_UNAVAILABLE",
        detail,
        status_code=503,
        retryable=True,
    )


__all__ = [
    "ORGANIZATION_PROJECT_PNL_GET_SCHEMA",
    "ORGANIZATION_PROJECT_PNL_LIST_SCHEMA",
    "EosOrganizationProjectPnlError",
    "EosOrganizationProjectPnlService",
]
