from __future__ import annotations

import base64
import hashlib
import hmac
import re
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from nex_runtime.semantic_hashes import (
    canonical_json,
    semantic_sha256_hash_ref,
    validate_hash_ref,
)
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .accounting_periods import EOS_ACCOUNTING_PERIOD_TABLE
from .pnl_privacy import (
    PROJECT_PNL_PRIVACY_POLICY_VERSION,
    EosPnlPrivacyError,
    EosProjectPnlPrivacyGuard,
)
from .project_authorization import EosProjectAuthorizationEvidence
from .project_pnl import (
    EOS_PROJECT_PNL_PROJECTION_TABLE,
    EosProjectPnlPersistenceError,
    SqlAlchemyEosProjectPnlRepository,
)
from .project_temporal_owner import (
    HistoricalProjectDecisionBatchSource,
    admit_historical_project_decision_batch,
)
from .project_temporal_query import (
    EosTemporalProjectQueryService,
    NormalizedProjectTemporalSelector,
    normalize_project_temporal_selector,
)
from .projects import EOS_PROJECT_TABLE

TEMPORAL_PROJECT_PNL_LIST_SCHEMA = "eos.temporal-project-pnl-list.v1"
TEMPORAL_PROJECT_PNL_GET_SCHEMA = "eos.temporal-project-pnl-get.v2"
TEMPORAL_PROJECT_PNL_CURSOR_SCHEMA = "eos.temporal-project-pnl-cursor.v1"
PROJECT_PNL_READ_ACTION = "project:pnl:read"

_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_MAX_SCAN = 5000
_MAX_BATCH = 100
_ATTRIBUTABLE_PROJECT_STATES = frozenset({"ACTIVE", "INACTIVE", "CLOSING"})


class EosTemporalProjectPnlError(RuntimeError):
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
class EosTemporalProjectPnlCursorCodec:
    secret: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.secret, bytes) or len(self.secret) < 32:
            raise ValueError("cursor secret must contain at least 32 bytes")

    def encode(
        self,
        *,
        tenant_id: str,
        company_id: str,
        subject_id: str,
        selector_hash: str,
        authority_revision: str,
        last_project_code: str,
        last_period_start: str,
    ) -> str:
        payload = {
            "schema_version": TEMPORAL_PROJECT_PNL_CURSOR_SCHEMA,
            "tenant_id": tenant_id,
            "company_id": company_id,
            "subject_id": subject_id,
            "selector_hash": selector_hash,
            "authority_revision": validate_hash_ref(authority_revision),
            "last_project_code": _project_code(last_project_code),
            "last_period_start": date.fromisoformat(last_period_start).isoformat(),
        }
        body = canonical_json(payload).encode("utf-8")
        signature = hmac.new(self.secret, body, hashlib.sha256).hexdigest()
        envelope = canonical_json({"payload": payload, "signature": signature})
        return base64.urlsafe_b64encode(envelope.encode()).decode().rstrip("=")

    def decode(
        self,
        value: str,
        *,
        tenant_id: str,
        company_id: str,
        subject_id: str,
        selector_hash: str,
    ) -> dict[str, str]:
        try:
            padded = value + "=" * (-len(value) % 4)
            envelope = __import__("json").loads(
                base64.urlsafe_b64decode(padded).decode("utf-8")
            )
            payload = envelope["payload"]
            body = canonical_json(payload).encode("utf-8")
            expected = hmac.new(self.secret, body, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(str(envelope["signature"]), expected):
                raise ValueError("signature mismatch")
            if (
                payload.get("schema_version") != TEMPORAL_PROJECT_PNL_CURSOR_SCHEMA
                or payload.get("tenant_id") != tenant_id
                or payload.get("company_id") != company_id
                or payload.get("subject_id") != subject_id
                or payload.get("selector_hash") != selector_hash
            ):
                raise ValueError("binding mismatch")
            return {
                "authority_revision": validate_hash_ref(payload["authority_revision"]),
                "project_code": _project_code(payload["last_project_code"]),
                "period_start": date.fromisoformat(
                    str(payload["last_period_start"])
                ).isoformat(),
            }
        except (KeyError, TypeError, ValueError, UnicodeDecodeError) as exc:
            raise EosTemporalProjectPnlError(
                "PROJECT_PNL_CURSOR_INVALID",
                "Project P&L cursor is invalid or bound to another query",
                status_code=400,
            ) from exc


class SqlAlchemyEosTemporalProjectPnlRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._pnl = SqlAlchemyEosProjectPnlRepository(session_factory)

    def list_periods(
        self,
        *,
        tenant_id: str,
        company_id: str,
        selector: NormalizedProjectTemporalSelector,
    ) -> tuple[dict[str, Any], ...]:
        temporal_predicate = (
            and_(
                EOS_ACCOUNTING_PERIOD_TABLE.c.start_date <= selector.range_start.date(),
                EOS_ACCOUNTING_PERIOD_TABLE.c.end_date >= selector.range_start.date(),
            )
            if selector.point_query
            else and_(
                EOS_ACCOUNTING_PERIOD_TABLE.c.end_date >= selector.range_start.date(),
                EOS_ACCOUNTING_PERIOD_TABLE.c.start_date < selector.range_end.date(),
            )
        )
        statement = (
            select(EOS_ACCOUNTING_PERIOD_TABLE)
            .where(
                EOS_ACCOUNTING_PERIOD_TABLE.c.tenant_id == tenant_id,
                EOS_ACCOUNTING_PERIOD_TABLE.c.company_id == company_id,
                temporal_predicate,
            )
            .order_by(
                EOS_ACCOUNTING_PERIOD_TABLE.c.start_date,
                EOS_ACCOUNTING_PERIOD_TABLE.c.period_id,
            )
        )
        try:
            with self._session_factory() as session:
                rows = session.execute(statement).mappings().all()
        except SQLAlchemyError as exc:
            raise _unavailable("AccountingPeriod resolution is unavailable") from exc
        return tuple(_period_projection(row) for row in rows)

    def list_latest_candidates(
        self,
        *,
        tenant_id: str,
        company_id: str,
        period_ids: Sequence[str],
        after_project_code: str | None,
        after_period_start: str | None,
        limit: int,
    ) -> tuple[dict[str, Any], ...]:
        if not period_ids:
            return ()
        latest = (
            select(
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.tenant_id.label("tenant_id"),
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.company_id.label("company_id"),
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.project_id.label("project_id"),
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.period_id.label("period_id"),
                func.max(EOS_PROJECT_PNL_PROJECTION_TABLE.c.projection_version).label(
                    "projection_version"
                ),
            )
            .where(
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.tenant_id == tenant_id,
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.company_id == company_id,
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.period_id.in_(period_ids),
            )
            .group_by(
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.tenant_id,
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.company_id,
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.project_id,
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.period_id,
            )
            .subquery()
        )
        statement = (
            select(
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.tenant_id,
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.project_id,
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.period_id,
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.projection_version,
                EOS_PROJECT_TABLE.c.project_code,
                EOS_PROJECT_TABLE.c.name.label("project_name"),
                EOS_PROJECT_TABLE.c.status,
                EOS_PROJECT_TABLE.c.version,
                EOS_PROJECT_TABLE.c.start_date,
                EOS_PROJECT_TABLE.c.end_date,
                EOS_PROJECT_TABLE.c.currency,
                EOS_ACCOUNTING_PERIOD_TABLE.c.fiscal_year,
                EOS_ACCOUNTING_PERIOD_TABLE.c.period_no,
                EOS_ACCOUNTING_PERIOD_TABLE.c.start_date.label("period_start"),
                EOS_ACCOUNTING_PERIOD_TABLE.c.end_date.label("period_end"),
            )
            .join(
                latest,
                and_(
                    latest.c.tenant_id == EOS_PROJECT_PNL_PROJECTION_TABLE.c.tenant_id,
                    latest.c.company_id
                    == EOS_PROJECT_PNL_PROJECTION_TABLE.c.company_id,
                    latest.c.project_id
                    == EOS_PROJECT_PNL_PROJECTION_TABLE.c.project_id,
                    latest.c.period_id == EOS_PROJECT_PNL_PROJECTION_TABLE.c.period_id,
                    latest.c.projection_version
                    == EOS_PROJECT_PNL_PROJECTION_TABLE.c.projection_version,
                ),
            )
            .join(
                EOS_PROJECT_TABLE,
                and_(
                    EOS_PROJECT_TABLE.c.tenant_id
                    == EOS_PROJECT_PNL_PROJECTION_TABLE.c.tenant_id,
                    EOS_PROJECT_TABLE.c.project_id
                    == EOS_PROJECT_PNL_PROJECTION_TABLE.c.project_id,
                ),
            )
            .join(
                EOS_ACCOUNTING_PERIOD_TABLE,
                and_(
                    EOS_ACCOUNTING_PERIOD_TABLE.c.tenant_id
                    == EOS_PROJECT_PNL_PROJECTION_TABLE.c.tenant_id,
                    EOS_ACCOUNTING_PERIOD_TABLE.c.company_id
                    == EOS_PROJECT_PNL_PROJECTION_TABLE.c.company_id,
                    EOS_ACCOUNTING_PERIOD_TABLE.c.period_id
                    == EOS_PROJECT_PNL_PROJECTION_TABLE.c.period_id,
                ),
            )
            .where(
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.tenant_id == tenant_id,
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.company_id == company_id,
                EOS_PROJECT_PNL_PROJECTION_TABLE.c.period_id.in_(period_ids),
            )
        )
        if after_project_code is not None and after_period_start is not None:
            boundary = date.fromisoformat(after_period_start)
            statement = statement.where(
                or_(
                    EOS_PROJECT_TABLE.c.project_code > after_project_code,
                    and_(
                        EOS_PROJECT_TABLE.c.project_code == after_project_code,
                        EOS_ACCOUNTING_PERIOD_TABLE.c.start_date > boundary,
                    ),
                )
            )
        statement = statement.order_by(
            EOS_PROJECT_TABLE.c.project_code,
            EOS_ACCOUNTING_PERIOD_TABLE.c.start_date,
        ).limit(limit)
        try:
            with self._session_factory() as session:
                rows = session.execute(statement).mappings().all()
        except SQLAlchemyError as exc:
            raise _unavailable(
                "Project P&L candidate resolution is unavailable"
            ) from exc
        result = []
        for row in rows:
            try:
                projection = self._pnl.get(
                    tenant_id=tenant_id,
                    company_id=company_id,
                    project_id=str(row["project_id"]),
                    period_id=str(row["period_id"]),
                    projection_version=int(row["projection_version"]),
                )
            except EosProjectPnlPersistenceError as exc:
                raise _unavailable(exc.detail) from exc
            if projection is None:
                raise _unavailable("Project P&L candidate changed during resolution")
            result.append({**dict(row), "projection": projection})
        return tuple(result)

    def get_projection(
        self,
        *,
        tenant_id: str,
        company_id: str,
        project_id: str,
        period_id: str,
        projection_version: int | None,
    ) -> dict[str, Any] | None:
        try:
            return self._pnl.get(
                tenant_id=tenant_id,
                company_id=company_id,
                project_id=project_id,
                period_id=period_id,
                projection_version=projection_version,
            )
        except EosProjectPnlPersistenceError as exc:
            raise _unavailable(exc.detail) from exc


class EosTemporalProjectPnlService:
    def __init__(
        self,
        *,
        repository: SqlAlchemyEosTemporalProjectPnlRepository,
        temporal_projects: EosTemporalProjectQueryService,
        decision_source: HistoricalProjectDecisionBatchSource,
        privacy_guard: EosProjectPnlPrivacyGuard,
        cursor_codec: EosTemporalProjectPnlCursorCodec,
        business_timezone: str = "Asia/Seoul",
        clock: Any = lambda: datetime.now(UTC),
    ) -> None:
        self._repository = repository
        self._projects = temporal_projects
        self._decisions = decision_source
        self._privacy = privacy_guard
        self._cursor = cursor_codec
        self._business_timezone = business_timezone
        self._clock = clock

    def list_project_pnl(
        self,
        *,
        tenant_id: str,
        company_id: str,
        subject_id: str,
        selector: Mapping[str, Any] | None,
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
        limit = _bounded_limit(limit)
        after_code = after_period = expected_revision = None
        if cursor is not None:
            decoded = self._cursor.decode(
                cursor,
                tenant_id=context["tenant_id"],
                company_id=context["company_id"],
                subject_id=context["subject_id"],
                selector_hash=context["selector_hash"],
            )
            after_code = decoded["project_code"]
            after_period = decoded["period_start"]
            expected_revision = decoded["authority_revision"]

        admitted: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any], str]] = []
        decisions_seen: list[dict[str, Any]] = []
        scanned = 0
        scan_code, scan_period = after_code, after_period
        authority_revision = expected_revision
        while len(admitted) <= limit and scanned < _MAX_SCAN:
            candidates = self._repository.list_latest_candidates(
                tenant_id=context["tenant_id"],
                company_id=context["company_id"],
                period_ids=context["period_ids"],
                after_project_code=scan_code,
                after_period_start=scan_period,
                limit=_MAX_BATCH,
            )
            if not candidates:
                break
            scanned += len(candidates)
            enriched = self._evidence_candidates(
                tenant_id=context["tenant_id"],
                subject_id=context["subject_id"],
                candidates=candidates,
            )
            if enriched:
                requests = [item["request"] for item in enriched]
                batch = self._decisions.decide_batch(
                    {
                        "tenant_id": context["tenant_id"],
                        "subject_id": context["subject_id"],
                        "action": PROJECT_PNL_READ_ACTION,
                        "temporal_mode": "HISTORICAL_SELF",
                        "minimum_source_version": 1,
                        "correlation_id": correlation_id,
                        "items": requests,
                    }
                )
                revision, decisions = admit_historical_project_decision_batch(
                    batch,
                    tenant_id=context["tenant_id"],
                    subject_id=context["subject_id"],
                    action=PROJECT_PNL_READ_ACTION,
                    requested_items=requests,
                )
                if authority_revision is not None and revision != authority_revision:
                    raise EosTemporalProjectPnlError(
                        "AUTHORITY_CHANGED",
                        "Project P&L authority changed while the page was resolved",
                        status_code=409,
                    )
                authority_revision = revision
                for candidate, range_evidence, interval_hash, decision in zip(
                    (item["candidate"] for item in enriched),
                    (item["range_evidence"] for item in enriched),
                    (item["authorization_interval_hash"] for item in enriched),
                    decisions,
                    strict=True,
                ):
                    decisions_seen.append(decision)
                    if decision["allowed"] is not True:
                        continue
                    if (
                        decision.get("project_state_at_time")
                        not in context["selector"]["status_filter"]
                    ):
                        continue
                    projection = self._protect(
                        candidate,
                        decision=decision,
                        subject_id=context["subject_id"],
                        historical_version_requested=False,
                    )
                    admitted.append(
                        (candidate, range_evidence, projection, interval_hash)
                    )
            last = candidates[-1]
            scan_code = str(last["project_code"])
            scan_period = last["period_start"].isoformat()
            if len(candidates) < _MAX_BATCH:
                break

        visible = admitted[:limit]
        next_cursor = None
        if len(admitted) > limit and visible and authority_revision is not None:
            last = visible[-1][0]
            next_cursor = self._cursor.encode(
                tenant_id=context["tenant_id"],
                company_id=context["company_id"],
                subject_id=context["subject_id"],
                selector_hash=context["selector_hash"],
                authority_revision=authority_revision,
                last_project_code=str(last["project_code"]),
                last_period_start=last["period_start"].isoformat(),
            )
        items = [self._public_projection(item[0], item[2]) for item in visible]
        result = {
            "operation_id": "FINANCE.PROJECT_PNL.LIST",
            "applied_selector": context["selector"],
            "items": items,
            "next_cursor": next_cursor,
            "authority": _authority_projection(authority_revision, decisions_seen),
        }
        return {
            "schema_version": TEMPORAL_PROJECT_PNL_LIST_SCHEMA,
            **result,
            "query_hash": self._query_hash(
                operation_id="FINANCE.PROJECT_PNL.LIST",
                context=context,
                authority_revision=authority_revision,
                decisions=decisions_seen,
                limit=limit,
                cursor=cursor,
                interval_evidence_hashes=tuple(item[3] for item in visible),
            ),
            "result_hash": semantic_sha256_hash_ref(result),
        }

    def get_project_pnl(
        self,
        *,
        tenant_id: str,
        company_id: str,
        subject_id: str,
        project_code: str,
        selector: Mapping[str, Any] | None,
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
            raise EosTemporalProjectPnlError(
                "PROJECT_PNL_PERIOD_AMBIGUOUS",
                "Project P&L GET requires a selector resolving to one AccountingPeriod",
                status_code=409,
            )
        project_code = _project_code(project_code)
        period = context["periods"][0]
        project = self._projects.resolve_project_reference(
            tenant_id=context["tenant_id"], project_code=project_code
        )
        version = (
            None
            if projection_version is None
            else _positive_int("projection_version", projection_version)
        )
        projection = self._repository.get_projection(
            tenant_id=context["tenant_id"],
            company_id=context["company_id"],
            project_id=str(project["project_id"]),
            period_id=str(period["period_id"]),
            projection_version=version,
        )
        if projection is None:
            raise _not_found()
        selected = {
            "tenant_id": context["tenant_id"],
            "project_id": str(project["project_id"]),
            "period_id": str(period["period_id"]),
            "projection_version": int(projection["projection_version"]),
            "project_code": project_code,
            "project_name": str(project["name"]),
            "status": str(project["status"]),
            "version": int(project["version"]),
            "fiscal_year": int(period["fiscal_year"]),
            "period_no": int(period["period_no"]),
            "period_start": date.fromisoformat(period["start_date"]),
            "period_end": date.fromisoformat(period["end_date"]),
            "projection": projection,
        }
        enriched = self._evidence_candidates(
            tenant_id=context["tenant_id"],
            subject_id=context["subject_id"],
            candidates=(selected,),
            require_full_period=True,
        )
        if not enriched:
            raise _not_found()
        request = enriched[0]["request"]
        batch = self._decisions.decide_batch(
            {
                "tenant_id": context["tenant_id"],
                "subject_id": context["subject_id"],
                "action": PROJECT_PNL_READ_ACTION,
                "temporal_mode": "HISTORICAL_SELF",
                "minimum_source_version": 1,
                "correlation_id": correlation_id,
                "items": [request],
            }
        )
        authority_revision, decisions = admit_historical_project_decision_batch(
            batch,
            tenant_id=context["tenant_id"],
            subject_id=context["subject_id"],
            action=PROJECT_PNL_READ_ACTION,
            requested_items=[request],
        )
        if decisions[0]["allowed"] is not True:
            raise _not_found()
        if (
            decisions[0].get("project_state_at_time")
            not in context["selector"]["status_filter"]
        ):
            raise _not_found()
        protected = self._protect(
            selected,
            decision=decisions[0],
            subject_id=context["subject_id"],
            historical_version_requested=projection_version is not None,
        )
        item = self._public_projection(selected, protected)
        result = {
            "operation_id": "FINANCE.PROJECT_PNL.GET",
            "applied_selector": context["selector"],
            "item": item,
            "authority": _authority_projection(authority_revision, decisions),
        }
        return {
            "schema_version": TEMPORAL_PROJECT_PNL_GET_SCHEMA,
            **result,
            "query_hash": self._query_hash(
                operation_id="FINANCE.PROJECT_PNL.GET",
                context=context,
                authority_revision=authority_revision,
                decisions=decisions,
                limit=1,
                cursor=None,
                project_code=project_code,
                projection_version=projection_version,
                interval_evidence_hashes=(enriched[0]["authorization_interval_hash"],),
            ),
            "result_hash": semantic_sha256_hash_ref(result),
        }

    def _context(
        self,
        *,
        tenant_id: str,
        company_id: str,
        subject_id: str,
        selector: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        tenant_id = _scoped("tenant_id", tenant_id, 128)
        company_id = _uuid("company_id", company_id)
        subject_id = _scoped("subject_id", subject_id, 128)
        now = _aware(self._clock())
        selector_payload = dict(selector or {})
        if not selector_payload:
            try:
                local_year = now.astimezone(ZoneInfo(self._business_timezone)).year
            except ZoneInfoNotFoundError as exc:
                raise _unavailable("Business timezone is invalid") from exc
            selector_payload = {"mode": "FISCAL_YEAR", "fiscal_year": local_year}
        try:
            normalized = normalize_project_temporal_selector(
                selector_payload,
                business_timezone=self._business_timezone,
                server_now=now,
            )
        except Exception as exc:
            if hasattr(exc, "error_code"):
                raise EosTemporalProjectPnlError(
                    exc.error_code,
                    exc.detail,
                    status_code=exc.status_code,
                    retryable=exc.retryable,
                ) from exc
            raise
        periods = self._repository.list_periods(
            tenant_id=tenant_id, company_id=company_id, selector=normalized
        )
        selector_projection = normalized.to_projection()
        selector_hash = semantic_sha256_hash_ref(
            {
                "selector": selector_projection,
                "accounting_period_ids": [item["period_id"] for item in periods],
            }
        )
        return {
            "tenant_id": tenant_id,
            "company_id": company_id,
            "subject_id": subject_id,
            "selector": selector_projection,
            "selector_hash": selector_hash,
            "periods": periods,
            "period_ids": tuple(item["period_id"] for item in periods),
        }

    def _evidence_candidates(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        candidates: Sequence[Mapping[str, Any]],
        require_full_period: bool = False,
    ) -> list[dict[str, Any]]:
        grouped: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
        for candidate in candidates:
            grouped[
                (
                    candidate["period_start"].isoformat(),
                    candidate["period_end"].isoformat(),
                )
            ].append(candidate)
        result: list[dict[str, Any]] = []
        for (period_start, period_end), group in grouped.items():
            start, end = _period_bounds(
                date.fromisoformat(period_start),
                date.fromisoformat(period_end),
                timezone_name=self._business_timezone,
            )
            lifecycle = self._projects.resolve_lifecycle_evidence(
                tenant_id=tenant_id,
                projects=group,
                selector=NormalizedProjectTemporalSelector(
                    "DATE_RANGE",
                    start,
                    end,
                    False,
                    self._business_timezone,
                    tuple(sorted(_ATTRIBUTABLE_PROJECT_STATES | {"CLOSED"})),
                ),
            )
            attributable: dict[tuple[datetime, datetime], list[Mapping[str, Any]]] = (
                defaultdict(list)
            )
            lifecycle_by_project: dict[str, Mapping[str, Any]] = {}
            for candidate in group:
                project_id = str(candidate["project_id"])
                lifecycle_evidence = lifecycle[project_id]
                bounds = _attributable_project_bounds(
                    lifecycle_evidence,
                    period_start=start,
                    period_end=end,
                )
                if bounds is None:
                    if (
                        lifecycle_evidence.get("outcome")
                        == "INCOMPLETE_LIFECYCLE_EVIDENCE"
                    ):
                        raise EosTemporalProjectPnlError(
                            "PROJECT_PNL_LIFECYCLE_EVIDENCE_INCOMPLETE",
                            "Project P&L lifecycle evidence is incomplete.",
                            status_code=503,
                            retryable=True,
                        )
                    continue
                attributable[bounds].append(candidate)
                lifecycle_by_project[project_id] = lifecycle_evidence

            for (scope_start, scope_end), scoped_group in attributable.items():
                project_ids = tuple(str(item["project_id"]) for item in scoped_group)
                ranges = self._projects.resolve_membership_range_evidence(
                    tenant_id=tenant_id,
                    subject_id=subject_id,
                    project_ids=project_ids,
                    range_start=scope_start,
                    range_end=scope_end,
                )
                points = self._projects.resolve_membership_point_evidence_batch(
                    tenant_id=tenant_id,
                    subject_id=subject_id,
                    project_ids=project_ids,
                    as_of=scope_start,
                )
                for candidate in scoped_group:
                    project_id = str(candidate["project_id"])
                    range_evidence = ranges[project_id]
                    if not _fully_contains(
                        range_evidence, start=scope_start, end=scope_end
                    ):
                        if (
                            require_full_period
                            and range_evidence.get("outcome") == "FOUND"
                        ):
                            raise EosTemporalProjectPnlError(
                                "PNL_PERIOD_NOT_FULLY_AUTHORIZED",
                                "Project P&L requires membership for the full "
                                "Project-attributable AccountingPeriod interval",
                                status_code=403,
                            )
                        continue
                    point_evidence = points[project_id]
                    if point_evidence.get("outcome") != "FOUND":
                        continue
                    lifecycle_evidence = lifecycle_by_project[project_id]
                    interval_hash = semantic_sha256_hash_ref(
                        {
                            "project_code": str(candidate["project_code"]),
                            "period_id": str(candidate["period_id"]),
                            "attributable_from": scope_start.isoformat(
                                timespec="microseconds"
                            ),
                            "attributable_to": scope_end.isoformat(
                                timespec="microseconds"
                            ),
                            "lifecycle_evidence_hash": lifecycle_evidence[
                                "evidence_hash"
                            ],
                            "membership_range_evidence_hash": range_evidence[
                                "evidence_hash"
                            ],
                        }
                    )
                    result.append(
                        {
                            "candidate": dict(candidate),
                            "range_evidence": range_evidence,
                            "authorization_interval_hash": interval_hash,
                            "request": {
                                "project_code": str(candidate["project_code"]),
                                "as_of": scope_start.isoformat(timespec="microseconds"),
                                "membership_evidence_ref": point_evidence[
                                    "evidence_ref"
                                ],
                                "membership_evidence_hash": point_evidence[
                                    "evidence_hash"
                                ],
                                "membership_evidence": point_evidence,
                            },
                        }
                    )
        by_key = {
            (
                str(item["candidate"]["project_code"]),
                item["candidate"]["period_start"],
            ): item
            for item in result
        }
        return [
            by_key[(str(item["project_code"]), item["period_start"])]
            for item in candidates
            if (str(item["project_code"]), item["period_start"]) in by_key
        ]

    def _protect(
        self,
        candidate: Mapping[str, Any],
        *,
        decision: Mapping[str, Any],
        subject_id: str,
        historical_version_requested: bool,
    ) -> dict[str, Any]:
        projection = candidate["projection"]
        if projection.get("freshness_status") != "CURRENT":
            raise EosTemporalProjectPnlError(
                "PROJECT_PNL_PROJECTION_STALE",
                "Project P&L projection is not current; explicit reconciliation is required",
                status_code=409,
            )
        evidence = EosProjectAuthorizationEvidence(
            decision_ref=str(decision["decision_ref"]),
            project_code=str(decision["project_code"]),
            project_role=str(decision["historical_project_role"]),
            project_status=str(decision["project_state_at_time"]),
            source_version=int(decision["membership_source_version"]),
            projection_event_hash=str(decision["oa_snapshot_hash"]),
            authorization_revision_hash=str(decision["current_authorization_revision"]),
            decided_at=str(decision["decided_at"]),
        )
        try:
            return self._privacy.protect(
                projection,
                subject_id=subject_id,
                authorization=evidence,
                historical_version_requested=historical_version_requested,
            )
        except EosPnlPrivacyError as exc:
            raise EosTemporalProjectPnlError(
                exc.error_code,
                exc.detail,
                status_code=exc.status_code,
                retryable=exc.retryable,
            ) from exc

    @staticmethod
    def _public_projection(
        candidate: Mapping[str, Any], projection: Mapping[str, Any]
    ) -> dict[str, Any]:
        return project_pnl_public_projection(candidate, projection)

    @staticmethod
    def _query_hash(
        *,
        operation_id: str,
        context: Mapping[str, Any],
        authority_revision: str | None,
        decisions: Sequence[Mapping[str, Any]],
        limit: int,
        cursor: str | None,
        project_code: str | None = None,
        projection_version: int | None = None,
        interval_evidence_hashes: Sequence[str] = (),
    ) -> str:
        return semantic_sha256_hash_ref(
            {
                "operation_id": operation_id,
                "skill_version": "2.0.0" if operation_id.endswith("GET") else "1.0.0",
                "tenant_id": context["tenant_id"],
                "company_id": context["company_id"],
                "requester_subject_id": context["subject_id"],
                "normalized_selector": context["selector"],
                "accounting_period_ids": list(context["period_ids"]),
                "authorization_receipt_hashes": [
                    item["decision_ref"] for item in decisions
                ],
                "authorization_interval_hashes": list(interval_evidence_hashes),
                "authority_revision": authority_revision,
                "privacy_policy_version": PROJECT_PNL_PRIVACY_POLICY_VERSION,
                "sort_order": ["project_code", "period_start"],
                "limit": limit,
                "incoming_cursor_hash": (
                    semantic_sha256_hash_ref({"cursor": cursor}) if cursor else None
                ),
                "project_code": project_code,
                "projection_version": projection_version,
            }
        )


def _attributable_project_bounds(
    evidence: Mapping[str, Any],
    *,
    period_start: datetime,
    period_end: datetime,
) -> tuple[datetime, datetime] | None:
    if evidence.get("outcome") != "FOUND":
        return None
    try:
        validate_hash_ref(evidence.get("evidence_hash"))
    except (TypeError, ValueError) as exc:
        raise EosTemporalProjectPnlError(
            "PROJECT_PNL_LIFECYCLE_EVIDENCE_INVALID",
            "Project P&L lifecycle evidence hash is invalid.",
            status_code=503,
            retryable=True,
        ) from exc
    intervals = evidence.get("intervals")
    if not isinstance(intervals, Sequence) or isinstance(intervals, (str, bytes)):
        raise EosTemporalProjectPnlError(
            "PROJECT_PNL_LIFECYCLE_EVIDENCE_INVALID",
            "Project P&L lifecycle intervals are invalid.",
            status_code=503,
            retryable=True,
        )
    attributable: list[tuple[datetime, datetime]] = []
    for interval in intervals:
        if not isinstance(interval, Mapping):
            raise EosTemporalProjectPnlError(
                "PROJECT_PNL_LIFECYCLE_EVIDENCE_INVALID",
                "Project P&L lifecycle interval is invalid.",
                status_code=503,
                retryable=True,
            )
        if str(interval.get("state")) not in _ATTRIBUTABLE_PROJECT_STATES:
            continue
        start = max(period_start, _aware(interval.get("valid_from")))
        end = min(
            period_end,
            period_end
            if interval.get("valid_to") is None
            else _aware(interval.get("valid_to")),
        )
        if start < end:
            attributable.append((start, end))
    if not attributable:
        return None
    attributable.sort(key=lambda item: item[0])
    start, end = attributable[0]
    for interval_start, interval_end in attributable[1:]:
        if interval_start > end:
            raise EosTemporalProjectPnlError(
                "PROJECT_PNL_LIFECYCLE_EVIDENCE_INVALID",
                "Project P&L attributable lifecycle interval is discontinuous.",
                status_code=503,
                retryable=True,
            )
        end = max(end, interval_end)
    return start, end


def _fully_contains(
    evidence: Mapping[str, Any], *, start: datetime, end: datetime
) -> bool:
    if evidence.get("outcome") != "FOUND" or evidence.get("point_query") is not False:
        return False
    intervals = evidence.get("intervals")
    if not isinstance(intervals, Sequence) or isinstance(intervals, (str, bytes)):
        return False
    cursor = start
    for interval in sorted(intervals, key=lambda item: str(item.get("valid_from"))):
        if interval.get("history_completeness") not in {
            "COMPLETE",
            "COMPLETE_FROM_FOUNDATION",
        }:
            return False
        interval_start = _aware(interval.get("valid_from"))
        interval_end = (
            end
            if interval.get("valid_to") is None
            else _aware(interval.get("valid_to"))
        )
        if interval_end <= cursor:
            continue
        if interval_start > cursor:
            return False
        cursor = max(cursor, interval_end)
        if cursor >= end:
            return True
    return False


def _period_bounds(
    start: date, end: date, *, timezone_name: str
) -> tuple[datetime, datetime]:
    try:
        zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise _unavailable("Business timezone is invalid") from exc
    return (
        datetime.combine(start, time.min, zone).astimezone(UTC),
        datetime.combine(end + timedelta(days=1), time.min, zone).astimezone(UTC),
    )


def _period_projection(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "period_id": str(value["period_id"]),
        "fiscal_year": int(value["fiscal_year"]),
        "period_no": int(value["period_no"]),
        "start_date": value["start_date"].isoformat(),
        "end_date": value["end_date"].isoformat(),
        "state": str(value["state"]),
        "version": int(value["version"]),
    }


def _authority_projection(
    revision: str | None, decisions: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    return {
        "fresh": revision is not None,
        "decided_at": max(
            (str(item["decided_at"]) for item in decisions if item.get("decided_at")),
            default=None,
        ),
    }


def _project_code(value: object) -> str:
    normalized = str(value).strip().upper()
    if _PROJECT_CODE.fullmatch(normalized) is None:
        raise EosTemporalProjectPnlError(
            "PROJECT_PNL_QUERY_INVALID_ARGUMENT",
            "project_code must be an approved 11-character Project Code",
            status_code=400,
        )
    return normalized


def _scoped(name: str, value: object, limit: int) -> str:
    normalized = str(value).strip()
    if len(normalized) > limit or _SCOPED_ID.fullmatch(normalized) is None:
        raise EosTemporalProjectPnlError(
            "PROJECT_PNL_QUERY_INVALID_ARGUMENT",
            f"{name} is invalid",
            status_code=400,
        )
    return normalized


def _uuid(name: str, value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise EosTemporalProjectPnlError(
            "PROJECT_PNL_QUERY_INVALID_ARGUMENT",
            f"{name} must be a UUID",
            status_code=400,
        ) from exc


def _positive_int(name: str, value: object) -> int:
    if isinstance(value, bool):
        raise EosTemporalProjectPnlError(
            "PROJECT_PNL_QUERY_INVALID_ARGUMENT",
            f"{name} must be a positive integer",
            status_code=400,
        )
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise EosTemporalProjectPnlError(
            "PROJECT_PNL_QUERY_INVALID_ARGUMENT",
            f"{name} must be a positive integer",
            status_code=400,
        ) from exc
    if parsed <= 0:
        raise EosTemporalProjectPnlError(
            "PROJECT_PNL_QUERY_INVALID_ARGUMENT",
            f"{name} must be a positive integer",
            status_code=400,
        )
    return parsed


def project_pnl_public_projection(
    candidate: Mapping[str, Any], projection: Mapping[str, Any]
) -> dict[str, Any]:
    """Project the canonical public P&L shape for every admitted read path."""
    return {
        "project_code": candidate["project_code"],
        "project_name": candidate["project_name"],
        "period_id": str(candidate["period_id"]),
        "period_start": candidate["period_start"].isoformat(),
        "period_end": candidate["period_end"].isoformat(),
        "fiscal_year": int(candidate["fiscal_year"]),
        "period_no": int(candidate["period_no"]),
        "currency": projection["functional_currency"],
        "projection_version": projection["projection_version"],
        "watermark": {
            "posting": projection["posting_watermark"],
            "allocation": projection["allocation_watermark"],
            "budget": projection.get("budget_watermark"),
            "as_of": projection["as_of"],
        },
        "freshness": projection["freshness_status"],
        "reconciliation_status": projection["reconciliation_status"],
        "posted_revenue": projection["posted_revenue"],
        "posted_direct_cost": projection["posted_direct_cost"],
        "posted_allocated_cost": projection["posted_allocated_cost"],
        "posted_operating_result": projection["posted_operating_result"],
        "operating_unallocated_cost": projection["operating_unallocated_cost"],
        "planned_budget": projection["planned_budget"],
        "budget_actual": projection["budget_actual"],
        "budget_variance": projection["budget_variance"],
        "approved_not_posted": projection["approved_not_posted"],
        "forecast": projection["forecast"],
    }


def _bounded_limit(value: object) -> int:
    parsed = _positive_int("limit", value)
    if parsed > 100:
        raise EosTemporalProjectPnlError(
            "PROJECT_PNL_QUERY_INVALID_ARGUMENT",
            "limit must not exceed 100",
            status_code=400,
        )
    return parsed


def _aware(value: object) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise _unavailable("Temporal evidence timestamp is malformed") from exc
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _unavailable("Temporal evidence timestamp is malformed")
    return value.astimezone(UTC)


def _not_found() -> EosTemporalProjectPnlError:
    return EosTemporalProjectPnlError(
        "PROJECT_PNL_QUERY_NOT_FOUND",
        "Project P&L projection was not found in the authorized temporal scope",
        status_code=404,
    )


def _unavailable(detail: str) -> EosTemporalProjectPnlError:
    return EosTemporalProjectPnlError(
        "PROJECT_PNL_QUERY_UNAVAILABLE",
        detail,
        status_code=503,
        retryable=True,
    )


__all__ = [
    "TEMPORAL_PROJECT_PNL_GET_SCHEMA",
    "TEMPORAL_PROJECT_PNL_LIST_SCHEMA",
    "EosTemporalProjectPnlCursorCodec",
    "EosTemporalProjectPnlError",
    "EosTemporalProjectPnlService",
    "SqlAlchemyEosTemporalProjectPnlRepository",
    "project_pnl_public_projection",
]
