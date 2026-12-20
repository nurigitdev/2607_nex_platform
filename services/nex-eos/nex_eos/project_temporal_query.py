from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from nex_runtime.semantic_hashes import canonical_json, semantic_sha256_hash_ref
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .business_transactions import EOS_OUTBOX_TABLE
from .project_lifecycle_events import PROJECT_LIFECYCLE_EVENT_TYPE
from .project_membership_history import (
    EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE,
    SqlAlchemyEosProjectMembershipHistoryRepository,
)
from .projects import EOS_PROJECT_TABLE

TEMPORAL_PROJECT_SELECTOR_SCHEMA = "project-temporal-selector.v1"
TEMPORAL_PROJECT_CANDIDATE_SCHEMA = "eos.temporal-project-candidates.v1"
TEMPORAL_PROJECT_CURSOR_SCHEMA = "eos.temporal-project-candidate-cursor.v1"
TEMPORAL_PROJECT_QUERY_MODES = frozenset(
    {"CURRENT", "AS_OF", "DATE_RANGE", "FISCAL_YEAR", "FISCAL_MONTH"}
)
TEMPORAL_PROJECT_STATUS_ALIASES = {
    "ACTIVE": "ACTIVE",
    "HOLD": "INACTIVE",
    "INACTIVE": "INACTIVE",
    "CLOSING": "CLOSING",
    "CLOSED": "CLOSED",
}
TEMPORAL_PROJECT_DEFAULT_STATUSES = ("ACTIVE", "INACTIVE", "CLOSING")

_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_HASH_REF = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")
_SELECTOR_FIELDS = frozenset(
    {
        "mode",
        "as_of",
        "range_start",
        "range_end",
        "fiscal_year",
        "fiscal_month",
        "status_filter",
    }
)


class EosTemporalProjectQueryError(RuntimeError):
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
class NormalizedProjectTemporalSelector:
    mode: str
    range_start: datetime
    range_end: datetime
    point_query: bool
    business_timezone: str
    statuses: tuple[str, ...]

    def to_projection(self) -> dict[str, Any]:
        return {
            "schema_version": TEMPORAL_PROJECT_SELECTOR_SCHEMA,
            "mode": self.mode,
            "range_start": _iso(self.range_start),
            "range_end": _iso(self.range_end),
            "point_query": self.point_query,
            "business_timezone": self.business_timezone,
            "status_filter": list(self.statuses),
        }


class EosTemporalProjectCursorCodec:
    def __init__(self, secret: bytes) -> None:
        if not isinstance(secret, bytes) or len(secret) < 32:
            raise ValueError("cursor secret must contain at least 32 bytes")
        self._secret = secret

    def encode(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        selector_hash: str,
        authority_revision: str,
        last_project_code: str,
        selector_mode: str,
        snapshot_at: datetime,
    ) -> str:
        payload = {
            "schema_version": TEMPORAL_PROJECT_CURSOR_SCHEMA,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "selector_hash": selector_hash,
            "authority_revision": authority_revision,
            "last_project_code": last_project_code,
            "selector_mode": selector_mode,
            "snapshot_at": _iso(snapshot_at),
        }
        body = canonical_json(payload).encode("utf-8")
        signature = hmac.new(self._secret, body, hashlib.sha256).hexdigest()
        envelope = canonical_json({"payload": payload, "signature": signature})
        return (
            base64.urlsafe_b64encode(envelope.encode("utf-8"))
            .decode("ascii")
            .rstrip("=")
        )

    def decode(
        self,
        value: str,
        *,
        tenant_id: str,
        subject_id: str,
        selector_hash: str,
        authority_revision: str,
    ) -> str:
        payload = self._decode_payload(value)
        self._require_base_binding(
            payload,
            tenant_id=tenant_id,
            subject_id=subject_id,
            authority_revision=authority_revision,
        )
        if payload.get("selector_hash") != selector_hash:
            raise _invalid(
                "TEMPORAL_PROJECT_CURSOR_BINDING_DRIFT",
                "cursor authority or query binding changed",
            )
        return _project_code(payload.get("last_project_code"))

    def decode_current_snapshot(
        self,
        value: str,
        *,
        tenant_id: str,
        subject_id: str,
        authority_revision: str,
    ) -> datetime:
        payload = self._decode_payload(value)
        self._require_base_binding(
            payload,
            tenant_id=tenant_id,
            subject_id=subject_id,
            authority_revision=authority_revision,
        )
        if payload.get("selector_mode") != "CURRENT":
            raise _invalid(
                "TEMPORAL_PROJECT_CURSOR_BINDING_DRIFT",
                "cursor selector mode changed",
            )
        return _aware(payload.get("snapshot_at"))

    def inspect(
        self,
        value: str,
        *,
        tenant_id: str,
        subject_id: str,
    ) -> dict[str, Any]:
        """Verify an opaque cursor before the fresh authority revision is known."""

        payload = self._decode_payload(value)
        if (
            payload.get("schema_version") != TEMPORAL_PROJECT_CURSOR_SCHEMA
            or payload.get("tenant_id") != tenant_id
            or payload.get("subject_id") != subject_id
        ):
            raise _invalid(
                "TEMPORAL_PROJECT_CURSOR_BINDING_DRIFT",
                "cursor authority or query binding changed",
            )
        return {
            "authority_revision": _hash(
                "authority_revision", payload.get("authority_revision")
            ),
            "selector_hash": _hash("selector_hash", payload.get("selector_hash")),
            "last_project_code": _project_code(payload.get("last_project_code")),
            "selector_mode": str(payload.get("selector_mode") or ""),
            "snapshot_at": _aware(payload.get("snapshot_at")),
        }

    def _decode_payload(self, value: str) -> dict[str, Any]:
        try:
            padded = value + "=" * (-len(value) % 4)
            envelope = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
            payload = envelope["payload"]
            supplied = envelope["signature"]
            body = canonical_json(payload).encode("utf-8")
            expected = hmac.new(self._secret, body, hashlib.sha256).hexdigest()
        except (
            ValueError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
        ) as exc:
            raise _invalid(
                "TEMPORAL_PROJECT_CURSOR_INVALID", "cursor is invalid"
            ) from exc
        if (
            not isinstance(payload, dict)
            or not isinstance(supplied, str)
            or not hmac.compare_digest(supplied, expected)
        ):
            raise _invalid("TEMPORAL_PROJECT_CURSOR_INVALID", "cursor is invalid")
        return payload

    @staticmethod
    def _require_base_binding(
        payload: Mapping[str, Any],
        *,
        tenant_id: str,
        subject_id: str,
        authority_revision: str,
    ) -> None:
        expected_binding = {
            "schema_version": TEMPORAL_PROJECT_CURSOR_SCHEMA,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "authority_revision": authority_revision,
        }
        if any(
            payload.get(key) != expected_value
            for key, expected_value in expected_binding.items()
        ):
            raise _invalid(
                "TEMPORAL_PROJECT_CURSOR_BINDING_DRIFT",
                "cursor authority or query binding changed",
            )


class SqlAlchemyEosTemporalProjectQueryRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._membership_history = SqlAlchemyEosProjectMembershipHistoryRepository(
            session_factory
        )

    def resolve_project_reference(
        self,
        *,
        tenant_id: str,
        project_code: str | None = None,
        name_query: str | None = None,
    ) -> dict[str, Any]:
        tenant_id = _scoped("tenant_id", tenant_id, maximum=128)
        if (project_code is None) == (name_query is None):
            raise _invalid(
                "TEMPORAL_PROJECT_REFERENCE_INVALID",
                "exactly one Project Code or name query is required",
            )
        statement = select(EOS_PROJECT_TABLE).where(
            EOS_PROJECT_TABLE.c.tenant_id == tenant_id
        )
        if project_code is not None:
            statement = statement.where(
                EOS_PROJECT_TABLE.c.project_code == _project_code(project_code)
            )
        else:
            normalized_name = _text("name_query", name_query, maximum=256)
            statement = statement.where(
                func.lower(EOS_PROJECT_TABLE.c.name) == normalized_name.casefold()
            )
        try:
            with self._session_factory() as session:
                rows = (
                    session.execute(
                        statement.order_by(EOS_PROJECT_TABLE.c.project_code).limit(2)
                    )
                    .mappings()
                    .all()
                )
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        if not rows:
            raise EosTemporalProjectQueryError(
                "TEMPORAL_PROJECT_NOT_FOUND",
                "Project was not found in tenant scope",
                status_code=404,
            )
        if len(rows) > 1:
            raise EosTemporalProjectQueryError(
                "PROJECT_NAME_AMBIGUOUS",
                "Project name resolves to multiple Projects",
                status_code=409,
            )
        return dict(rows[0])

    def list_subject_projects_after(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        after_project_code: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        statement = (
            select(EOS_PROJECT_TABLE)
            .join(
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE,
                (EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.tenant_id == tenant_id)
                & (
                    EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.project_id
                    == EOS_PROJECT_TABLE.c.project_id
                )
                & (EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.subject_id == subject_id),
            )
            .where(EOS_PROJECT_TABLE.c.tenant_id == tenant_id)
            .distinct()
        )
        if after_project_code is not None:
            statement = statement.where(
                EOS_PROJECT_TABLE.c.project_code > after_project_code
            )
        statement = statement.order_by(EOS_PROJECT_TABLE.c.project_code).limit(limit)
        try:
            with self._session_factory() as session:
                return [dict(row) for row in session.execute(statement).mappings()]
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def list_subject_set_projects_after(
        self,
        *,
        tenant_id: str,
        subject_ids: Sequence[str],
        after_project_code: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        subjects = tuple(dict.fromkeys(str(value) for value in subject_ids))
        if not subjects or len(subjects) > 500:
            raise ValueError("subject_ids must contain 1..500 unique values")
        statement = (
            select(EOS_PROJECT_TABLE)
            .join(
                EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE,
                (EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.tenant_id == tenant_id)
                & (
                    EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.project_id
                    == EOS_PROJECT_TABLE.c.project_id
                )
                & EOS_PROJECT_MEMBERSHIP_HISTORY_TABLE.c.subject_id.in_(subjects),
            )
            .where(EOS_PROJECT_TABLE.c.tenant_id == tenant_id)
            .distinct()
        )
        if after_project_code is not None:
            statement = statement.where(
                EOS_PROJECT_TABLE.c.project_code > after_project_code
            )
        statement = statement.order_by(EOS_PROJECT_TABLE.c.project_code).limit(limit)
        try:
            with self._session_factory() as session:
                return [dict(row) for row in session.execute(statement).mappings()]
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def resolve_membership_evidence(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        project_ids: Sequence[str],
        selector: NormalizedProjectTemporalSelector,
    ) -> dict[str, dict[str, Any]]:
        return self._membership_history.resolve_candidate_evidence(
            tenant_id=tenant_id,
            subject_id=subject_id,
            project_ids=project_ids,
            range_start=selector.range_start,
            range_end=selector.range_end,
            point_query=selector.point_query,
        )

    def resolve_membership_point_evidence(
        self,
        *,
        tenant_id: str,
        project_id: str,
        subject_id: str,
        as_of: datetime,
    ) -> dict[str, Any]:
        return self._membership_history.resolve_point_evidence(
            tenant_id=tenant_id,
            project_id=project_id,
            subject_id=subject_id,
            as_of=as_of,
        )

    def resolve_membership_range_evidence(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        project_ids: Sequence[str],
        range_start: datetime,
        range_end: datetime,
    ) -> dict[str, dict[str, Any]]:
        return self._membership_history.resolve_candidate_evidence(
            tenant_id=tenant_id,
            subject_id=subject_id,
            project_ids=project_ids,
            range_start=range_start,
            range_end=range_end,
            point_query=False,
        )

    def resolve_membership_point_evidence_batch(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        project_ids: Sequence[str],
        as_of: datetime,
    ) -> dict[str, dict[str, Any]]:
        return self._membership_history.resolve_candidate_point_evidence(
            tenant_id=tenant_id,
            subject_id=subject_id,
            project_ids=project_ids,
            as_of=as_of,
        )

    def resolve_subject_project_evidence(
        self,
        *,
        tenant_id: str,
        subject_ids: Sequence[str],
        project_ids: Sequence[str],
        selector: NormalizedProjectTemporalSelector,
    ) -> dict[tuple[str, str], dict[str, Any]]:
        return self._membership_history.resolve_subject_project_evidence(
            tenant_id=tenant_id,
            subject_ids=subject_ids,
            project_ids=project_ids,
            range_start=selector.range_start,
            range_end=selector.range_end,
            point_query=selector.point_query,
        )

    def resolve_lifecycle_evidence(
        self,
        *,
        tenant_id: str,
        projects: Sequence[Mapping[str, Any]],
        selector: NormalizedProjectTemporalSelector,
    ) -> dict[str, dict[str, Any]]:
        project_ids = tuple(str(project["project_id"]) for project in projects)
        if not project_ids:
            return {}
        statement = (
            select(EOS_OUTBOX_TABLE)
            .where(
                EOS_OUTBOX_TABLE.c.tenant_id == tenant_id,
                EOS_OUTBOX_TABLE.c.event_type == PROJECT_LIFECYCLE_EVENT_TYPE,
                EOS_OUTBOX_TABLE.c.event_payload["project_id"]
                .as_string()
                .in_(project_ids),
            )
            .order_by(EOS_OUTBOX_TABLE.c.created_at, EOS_OUTBOX_TABLE.c.event_id)
        )
        try:
            with self._session_factory() as session:
                rows = [dict(row) for row in session.execute(statement).mappings()]
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        grouped: dict[str, list[dict[str, Any]]] = {
            project_id: [] for project_id in project_ids
        }
        for row in rows:
            payload = row.get("event_payload")
            if (
                isinstance(payload, Mapping)
                and str(payload.get("project_id")) in grouped
            ):
                grouped[str(payload["project_id"])].append(row)
        return {
            str(project["project_id"]): _lifecycle_evidence(
                project=project,
                events=grouped[str(project["project_id"])],
                selector=selector,
            )
            for project in projects
        }


class EosTemporalProjectQueryService:
    def __init__(
        self,
        *,
        repository: SqlAlchemyEosTemporalProjectQueryRepository,
        cursor_codec: EosTemporalProjectCursorCodec,
        maximum_scan: int = 5000,
    ) -> None:
        if maximum_scan < 100:
            raise ValueError("maximum_scan must be at least 100")
        self._repository = repository
        self._cursor_codec = cursor_codec
        self._maximum_scan = maximum_scan

    def resolve_project_reference(self, **request: Any) -> dict[str, Any]:
        return self._repository.resolve_project_reference(**request)

    def resolve_membership_point_evidence(self, **request: Any) -> dict[str, Any]:
        return self._repository.resolve_membership_point_evidence(**request)

    def resolve_membership_range_evidence(
        self, **request: Any
    ) -> dict[str, dict[str, Any]]:
        return self._repository.resolve_membership_range_evidence(**request)

    def resolve_membership_point_evidence_batch(
        self, **request: Any
    ) -> dict[str, dict[str, Any]]:
        return self._repository.resolve_membership_point_evidence_batch(**request)

    def resolve_lifecycle_evidence(
        self,
        *,
        tenant_id: str,
        projects: Sequence[Mapping[str, Any]],
        selector: NormalizedProjectTemporalSelector,
    ) -> dict[str, dict[str, Any]]:
        return self._repository.resolve_lifecycle_evidence(
            tenant_id=tenant_id,
            projects=projects,
            selector=selector,
        )

    def list_subject_set_projects_after(self, **request: Any) -> list[dict[str, Any]]:
        return self._repository.list_subject_set_projects_after(**request)

    def resolve_subject_project_evidence(
        self, **request: Any
    ) -> dict[tuple[str, str], dict[str, Any]]:
        return self._repository.resolve_subject_project_evidence(**request)

    def get_candidate(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        selector_payload: Mapping[str, Any] | None,
        business_timezone: str,
        server_now: datetime,
        project_code: str | None = None,
        name_query: str | None = None,
        fiscal_year_start_month: int = 1,
    ) -> dict[str, Any]:
        tenant_id = _scoped("tenant_id", tenant_id, maximum=128)
        subject_id = _scoped("subject_id", subject_id, maximum=128)
        selector = normalize_project_temporal_selector(
            selector_payload or {},
            business_timezone=business_timezone,
            server_now=server_now,
            fiscal_year_start_month=fiscal_year_start_month,
        )
        project = self._repository.resolve_project_reference(
            tenant_id=tenant_id,
            project_code=project_code,
            name_query=name_query,
        )
        project_id = str(project["project_id"])
        membership = self._repository.resolve_membership_evidence(
            tenant_id=tenant_id,
            subject_id=subject_id,
            project_ids=(project_id,),
            selector=selector,
        )[project_id]
        lifecycle = self._repository.resolve_lifecycle_evidence(
            tenant_id=tenant_id,
            projects=(project,),
            selector=selector,
        )[project_id]
        candidate = None
        if (
            membership["outcome"] == "FOUND"
            and lifecycle["outcome"] == "FOUND"
            and set(lifecycle["states"]) & set(selector.statuses)
        ):
            candidate = {
                "project": _project_projection(project),
                "membership_evidence": membership,
                "lifecycle_evidence": lifecycle,
            }
        return {
            "schema_version": TEMPORAL_PROJECT_CANDIDATE_SCHEMA,
            "selector": selector.to_projection(),
            "selector_hash": semantic_sha256_hash_ref(selector.to_projection()),
            "item": candidate,
            "diagnostics": (
                []
                if candidate is not None
                else [{"reason_code": str(lifecycle["outcome"])}]
            ),
        }

    def list_candidates(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        selector_payload: Mapping[str, Any] | None,
        business_timezone: str,
        authority_revision: str,
        server_now: datetime,
        fiscal_year_start_month: int = 1,
        limit: int = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        tenant_id = _scoped("tenant_id", tenant_id, maximum=128)
        subject_id = _scoped("subject_id", subject_id, maximum=128)
        authority_revision = _hash("authority_revision", authority_revision)
        limit = _bounded_int("limit", limit, minimum=1, maximum=100)
        selector_request = selector_payload or {}
        current_mode_requested = (
            str(selector_request.get("mode") or "CURRENT").strip().upper() == "CURRENT"
        )
        selector_now = server_now
        if cursor is not None and current_mode_requested:
            selector_now = self._cursor_codec.decode_current_snapshot(
                cursor,
                tenant_id=tenant_id,
                subject_id=subject_id,
                authority_revision=authority_revision,
            )
        selector = normalize_project_temporal_selector(
            selector_request,
            business_timezone=business_timezone,
            server_now=selector_now,
            fiscal_year_start_month=fiscal_year_start_month,
        )
        selector_projection = selector.to_projection()
        selector_hash = semantic_sha256_hash_ref(selector_projection)
        after_project_code = None
        if cursor is not None:
            after_project_code = self._cursor_codec.decode(
                cursor,
                tenant_id=tenant_id,
                subject_id=subject_id,
                selector_hash=selector_hash,
                authority_revision=authority_revision,
            )

        admitted: list[dict[str, Any]] = []
        diagnostics: list[dict[str, str]] = []
        scanned = 0
        scan_after = after_project_code
        batch_size = min(max(limit * 2, 100), 500)
        while len(admitted) <= limit:
            projects = self._repository.list_subject_projects_after(
                tenant_id=tenant_id,
                subject_id=subject_id,
                after_project_code=scan_after,
                limit=batch_size,
            )
            if not projects:
                break
            scanned += len(projects)
            if scanned > self._maximum_scan:
                raise _invalid(
                    "TEMPORAL_PROJECT_SCAN_LIMIT_EXCEEDED",
                    "query is too broad; use a narrower period or status filter",
                )
            project_ids = [str(project["project_id"]) for project in projects]
            memberships = self._repository.resolve_membership_evidence(
                tenant_id=tenant_id,
                subject_id=subject_id,
                project_ids=project_ids,
                selector=selector,
            )
            lifecycles = self._repository.resolve_lifecycle_evidence(
                tenant_id=tenant_id,
                projects=projects,
                selector=selector,
            )
            for project in projects:
                project_id = str(project["project_id"])
                membership = memberships[project_id]
                lifecycle = lifecycles[project_id]
                if membership["outcome"] != "FOUND":
                    continue
                if lifecycle["outcome"] != "FOUND":
                    diagnostics.append(
                        {
                            "reason_code": str(lifecycle["outcome"]),
                            "project_code_hash": semantic_sha256_hash_ref(
                                {"project_code": str(project["project_code"])}
                            ),
                        }
                    )
                    continue
                if not set(lifecycle["states"]) & set(selector.statuses):
                    continue
                admitted.append(
                    {
                        "project": _project_projection(project),
                        "membership_evidence": membership,
                        "lifecycle_evidence": lifecycle,
                    }
                )
                if len(admitted) > limit:
                    break
            scan_after = str(projects[-1]["project_code"])
            if len(projects) < batch_size or len(admitted) > limit:
                break

        has_more = len(admitted) > limit
        page = admitted[:limit]
        next_cursor = None
        if has_more and page:
            next_cursor = self._cursor_codec.encode(
                tenant_id=tenant_id,
                subject_id=subject_id,
                selector_hash=selector_hash,
                authority_revision=authority_revision,
                last_project_code=str(page[-1]["project"]["project_code"]),
                selector_mode=selector.mode,
                snapshot_at=selector.range_start,
            )
        query_identity = {
            "operation_id": "PROJECT.PROJECT.LIST",
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "selector_hash": selector_hash,
            "authority_revision": authority_revision,
            "limit": limit,
            "incoming_cursor_hash": (
                semantic_sha256_hash_ref({"cursor": cursor}) if cursor else None
            ),
        }
        return {
            "schema_version": TEMPORAL_PROJECT_CANDIDATE_SCHEMA,
            "selector": selector_projection,
            "selector_hash": selector_hash,
            "query_hash": semantic_sha256_hash_ref(query_identity),
            "items": page,
            "next_cursor": next_cursor,
            "diagnostics": diagnostics[:100],
        }


def normalize_project_temporal_selector(
    payload: Mapping[str, Any],
    *,
    business_timezone: str,
    server_now: datetime,
    fiscal_year_start_month: int = 1,
) -> NormalizedProjectTemporalSelector:
    if not isinstance(payload, Mapping) or set(payload) - _SELECTOR_FIELDS:
        raise _invalid("TEMPORAL_PROJECT_SELECTOR_INVALID", "selector shape is invalid")
    try:
        timezone = ZoneInfo(str(business_timezone))
    except ZoneInfoNotFoundError as exc:
        raise _invalid(
            "TEMPORAL_PROJECT_TIMEZONE_INVALID", "business timezone is invalid"
        ) from exc
    now = _aware(server_now)
    mode = str(payload.get("mode") or "CURRENT").strip().upper()
    if mode not in TEMPORAL_PROJECT_QUERY_MODES:
        raise _invalid("TEMPORAL_PROJECT_SELECTOR_INVALID", "selector mode is invalid")
    statuses = _statuses(payload.get("status_filter"))
    fiscal_year_start_month = _bounded_int(
        "fiscal_year_start_month", fiscal_year_start_month, minimum=1, maximum=12
    )

    if mode == "CURRENT":
        _require_absent(
            payload,
            "as_of",
            "range_start",
            "range_end",
            "fiscal_year",
            "fiscal_month",
        )
        point = now
        return NormalizedProjectTemporalSelector(
            mode, point, point, True, timezone.key, statuses
        )
    if mode == "AS_OF":
        _require_absent(
            payload, "range_start", "range_end", "fiscal_year", "fiscal_month"
        )
        point = _temporal_value("as_of", payload.get("as_of"), timezone)
        if point > now:
            raise _invalid(
                "TEMPORAL_PROJECT_FUTURE_AS_OF_DENIED", "as_of cannot be in the future"
            )
        return NormalizedProjectTemporalSelector(
            mode, point, point, True, timezone.key, statuses
        )
    if mode == "DATE_RANGE":
        _require_absent(payload, "as_of", "fiscal_year", "fiscal_month")
        start = _temporal_value("range_start", payload.get("range_start"), timezone)
        end = _temporal_value("range_end", payload.get("range_end"), timezone)
        if end <= start:
            raise _invalid(
                "TEMPORAL_PROJECT_SELECTOR_CONFLICT",
                "range_end must be later than range_start",
            )
        return NormalizedProjectTemporalSelector(
            mode, start, end, False, timezone.key, statuses
        )
    _require_absent(payload, "as_of", "range_start", "range_end")
    year = _bounded_int(
        "fiscal_year", payload.get("fiscal_year"), minimum=2000, maximum=9999
    )
    month = 1
    if mode == "FISCAL_MONTH":
        month = _bounded_int(
            "fiscal_month", payload.get("fiscal_month"), minimum=1, maximum=12
        )
    elif payload.get("fiscal_month") is not None:
        raise _invalid(
            "TEMPORAL_PROJECT_SELECTOR_INVALID",
            "fiscal_month is not valid for FISCAL_YEAR",
        )
    start_year, start_month = _shift_month(year, fiscal_year_start_month, month - 1)
    start = datetime(start_year, start_month, 1, tzinfo=timezone).astimezone(UTC)
    span = 12 if mode == "FISCAL_YEAR" else 1
    end_year, end_month = _shift_month(start_year, start_month, span)
    end = datetime(end_year, end_month, 1, tzinfo=timezone).astimezone(UTC)
    return NormalizedProjectTemporalSelector(
        mode, start, end, False, timezone.key, statuses
    )


def _lifecycle_evidence(
    *,
    project: Mapping[str, Any],
    events: Sequence[Mapping[str, Any]],
    selector: NormalizedProjectTemporalSelector,
) -> dict[str, Any]:
    project_id = str(project["project_id"])
    project_code = str(project["project_code"])
    if selector.mode == "CURRENT":
        semantics = {
            "tenant_id": str(project["tenant_id"]),
            "project_id": project_id,
            "project_code": project_code,
            "outcome": "FOUND",
            "states": [str(project["status"])],
            "source": "CURRENT_PROJECT_PROJECTION",
            "project_version": int(project["version"]),
            "intervals": [
                {
                    "valid_from": _iso(selector.range_start),
                    "valid_to": _iso(selector.range_start),
                    "state": str(project["status"]),
                }
            ],
        }
        return {**semantics, "evidence_hash": semantic_sha256_hash_ref(semantics)}
    verified: list[dict[str, Any]] = []
    for event in events:
        payload = event.get("event_payload")
        if not isinstance(payload, Mapping) or semantic_sha256_hash_ref(
            payload
        ) != event.get("event_payload_hash"):
            raise EosTemporalProjectQueryError(
                "TEMPORAL_PROJECT_LIFECYCLE_EVIDENCE_DRIFT",
                "Project lifecycle evidence hash is invalid",
                status_code=503,
                retryable=True,
            )
        if (
            payload.get("project_id") != project_id
            or payload.get("project_code") != project_code
        ):
            raise EosTemporalProjectQueryError(
                "TEMPORAL_PROJECT_LIFECYCLE_EVIDENCE_DRIFT",
                "Project lifecycle evidence binding is invalid",
                status_code=503,
                retryable=True,
            )
        verified.append(dict(payload))
    verified.sort(
        key=lambda item: (_aware(item["occurred_at"]), int(item["project_version"]))
    )
    if not verified:
        semantics = {
            "tenant_id": str(project["tenant_id"]),
            "project_id": project_id,
            "project_code": project_code,
            "outcome": "INCOMPLETE_LIFECYCLE_EVIDENCE",
            "states": [],
            "source": "PROJECT_LIFECYCLE_OUTBOX",
            "maximum_project_version": 0,
            "intervals": [],
        }
        return {**semantics, "evidence_hash": semantic_sha256_hash_ref(semantics)}
    intervals: list[tuple[datetime, datetime | None, str]] = []
    for index, payload in enumerate(verified):
        if index and payload["previous_state"] != verified[index - 1]["current_state"]:
            raise EosTemporalProjectQueryError(
                "TEMPORAL_PROJECT_LIFECYCLE_EVIDENCE_DRIFT",
                "Project lifecycle evidence sequence is not continuous",
                status_code=503,
                retryable=True,
            )
        start = _aware(payload["occurred_at"])
        end = (
            _aware(verified[index + 1]["occurred_at"])
            if index + 1 < len(verified)
            else None
        )
        intervals.append((start, end, str(payload["current_state"])))
    states = sorted(
        {
            state
            for start, end, state in intervals
            if (
                start <= selector.range_start
                and (end is None or selector.range_start < end)
                if selector.point_query
                else start < selector.range_end
                and (end is None or selector.range_start < end)
            )
        }
    )
    semantics = {
        "tenant_id": str(project["tenant_id"]),
        "project_id": project_id,
        "project_code": project_code,
        "outcome": "FOUND" if states else "OUTSIDE_PROJECT_LIFECYCLE",
        "states": states,
        "source": "PROJECT_LIFECYCLE_OUTBOX",
        "maximum_project_version": max(
            int(item["project_version"]) for item in verified
        ),
        "intervals": [
            {
                "valid_from": _iso(start),
                "valid_to": _iso(end) if end is not None else None,
                "state": state,
            }
            for start, end, state in intervals
            if (
                start <= selector.range_start
                and (end is None or selector.range_start < end)
                if selector.point_query
                else start < selector.range_end
                and (end is None or selector.range_start < end)
            )
        ],
    }
    return {**semantics, "evidence_hash": semantic_sha256_hash_ref(semantics)}


def _project_projection(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "project_id": str(value["project_id"]),
        "project_code": str(value["project_code"]),
        "name": str(value["name"]),
        "status": str(value["status"]),
        "start_date": value["start_date"].isoformat()
        if value.get("start_date")
        else None,
        "end_date": value["end_date"].isoformat() if value.get("end_date") else None,
        "currency": str(value["currency"]),
        "version": int(value["version"]),
    }


def _statuses(value: Any) -> tuple[str, ...]:
    if value is None:
        return TEMPORAL_PROJECT_DEFAULT_STATUSES
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or not value:
        raise _invalid(
            "TEMPORAL_PROJECT_STATUS_INVALID",
            "status_filter must be a non-empty array",
        )
    result = []
    for raw in value:
        key = str(raw).strip().upper()
        if key == "CLOSE" or key not in TEMPORAL_PROJECT_STATUS_ALIASES:
            raise _invalid(
                (
                    "PROJECT_STATUS_AMBIGUOUS"
                    if key == "CLOSE"
                    else "TEMPORAL_PROJECT_STATUS_INVALID"
                ),
                "Project status is ambiguous or invalid",
            )
        result.append(TEMPORAL_PROJECT_STATUS_ALIASES[key])
    return tuple(dict.fromkeys(result))


def _temporal_value(field: str, value: Any, timezone: ZoneInfo) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise _invalid(
                "TEMPORAL_PROJECT_SELECTOR_INVALID", f"{field} must be timezone-aware"
            )
        return value.astimezone(UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone).astimezone(
            UTC
        )
    if not isinstance(value, str) or not value.strip():
        raise _invalid("TEMPORAL_PROJECT_SELECTOR_INVALID", f"{field} is required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed_date = date.fromisoformat(value)
        except ValueError as exc:
            raise _invalid(
                "TEMPORAL_PROJECT_SELECTOR_INVALID", f"{field} must be ISO-8601"
            ) from exc
        return datetime(
            parsed_date.year,
            parsed_date.month,
            parsed_date.day,
            tzinfo=timezone,
        ).astimezone(UTC)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=timezone)
    return parsed.astimezone(UTC)


def _require_absent(payload: Mapping[str, Any], *fields: str) -> None:
    if any(payload.get(field) is not None for field in fields):
        raise _invalid(
            "TEMPORAL_PROJECT_SELECTOR_CONFLICT",
            "selector contains fields from another mode",
        )


def _shift_month(year: int, month: int, offset: int) -> tuple[int, int]:
    absolute = year * 12 + (month - 1) + offset
    return absolute // 12, absolute % 12 + 1


def _aware(value: Any) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise _invalid(
                "TEMPORAL_PROJECT_SELECTOR_INVALID", "timestamp is invalid"
            ) from exc
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise _invalid(
            "TEMPORAL_PROJECT_SELECTOR_INVALID", "timestamp must be timezone-aware"
        )
    return value.astimezone(UTC)


def _scoped(field: str, value: Any, *, maximum: int) -> str:
    text = str(value).strip()
    if len(text) > maximum or _SCOPED_ID.fullmatch(text) is None:
        raise _invalid("TEMPORAL_PROJECT_ARGUMENT_INVALID", f"{field} is invalid")
    return text


def _text(field: str, value: Any, *, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise _invalid("TEMPORAL_PROJECT_ARGUMENT_INVALID", f"{field} is invalid")
    return value.strip()


def _project_code(value: Any) -> str:
    text = str(value).strip().upper()
    if _PROJECT_CODE.fullmatch(text) is None:
        raise _invalid("TEMPORAL_PROJECT_ARGUMENT_INVALID", "project_code is invalid")
    return text


def _hash(field: str, value: Any) -> str:
    text = str(value).strip()
    if _HASH_REF.fullmatch(text) is None:
        raise _invalid("TEMPORAL_PROJECT_ARGUMENT_INVALID", f"{field} is invalid")
    return text if text.startswith("sha256:") else f"sha256:{text}"


def _bounded_int(field: str, value: Any, *, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        raise _invalid("TEMPORAL_PROJECT_ARGUMENT_INVALID", f"{field} is invalid")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(
            "TEMPORAL_PROJECT_ARGUMENT_INVALID", f"{field} is invalid"
        ) from exc
    if parsed < minimum or parsed > maximum:
        raise _invalid(
            "TEMPORAL_PROJECT_ARGUMENT_INVALID",
            f"{field} is outside {minimum}..{maximum}",
        )
    return parsed


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _invalid(error_code: str, detail: str) -> EosTemporalProjectQueryError:
    return EosTemporalProjectQueryError(error_code, detail, status_code=400)


def _unavailable() -> EosTemporalProjectQueryError:
    return EosTemporalProjectQueryError(
        "TEMPORAL_PROJECT_QUERY_UNAVAILABLE",
        "Temporal Project query persistence is unavailable",
        status_code=503,
        retryable=True,
    )
