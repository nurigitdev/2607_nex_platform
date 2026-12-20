from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref

from .project_temporal_query import (
    EosTemporalProjectCursorCodec,
    EosTemporalProjectQueryService,
)

TEMPORAL_PROJECT_LIST_SCHEMA = "eos.temporal-project-list.v1"
TEMPORAL_PROJECT_GET_SCHEMA = "eos.temporal-project-get.v1"
_PENDING_AUTHORITY_REVISION = "sha256:" + "0" * 64


class HistoricalProjectDecisionBatchSource(Protocol):
    def decide_batch(self, request: Mapping[str, Any]) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class HttpOaHistoricalProjectDecisionBatchSource:
    base_url: str
    service_token: str
    timeout_seconds: float = 10.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        url = httpx.URL(self.base_url)
        if (
            url.scheme not in {"http", "https"}
            or not url.host
            or bool(url.username)
            or bool(url.password)
            or url.query
            or url.fragment
        ):
            raise ValueError("OA base URL is invalid")
        if not self.service_token:
            raise ValueError("OA service token is required")
        if (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, (int, float))
            or self.timeout_seconds <= 0
        ):
            raise ValueError("OA timeout must be positive")

    def decide_batch(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        try:
            with httpx.Client(
                transport=self.transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
            ) as client:
                response = client.post(
                    self.base_url.rstrip("/")
                    + "/internal/v1/auth/project-historical-decisions:batch",
                    json=dict(request),
                    headers={
                        "Authorization": f"Bearer {self.service_token}",
                        "Accept": "application/json",
                        "Cache-Control": "no-store, max-age=0",
                        "X-Service-ID": "nex-eos",
                        "X-NeX-Tenant-Id": str(request["tenant_id"]),
                        "X-NeX-Subject-Id": str(request["subject_id"]),
                        "X-Request-ID": str(request["correlation_id"]),
                    },
                )
        except httpx.HTTPError as exc:
            raise EosTemporalProjectOwnerError(
                "TEMPORAL_PROJECT_AUTHORITY_UNAVAILABLE",
                "OA historical Project authorization is unavailable",
                status_code=503,
                retryable=True,
            ) from exc
        try:
            body = response.json()
        except ValueError as exc:
            raise _authority_invalid() from exc
        if response.status_code != 200:
            detail = body.get("detail") if isinstance(body, Mapping) else None
            raise EosTemporalProjectOwnerError(
                "TEMPORAL_PROJECT_AUTHORITY_REJECTED",
                str(detail or "OA rejected the historical Project authorization"),
                status_code=response.status_code,
                retryable=response.status_code >= 500,
            )
        if (
            not isinstance(body, Mapping)
            or body.get("response_schema_version")
            != "oa.project_historical_decision_batch_response.v1"
            or not isinstance(body.get("batch_decision"), Mapping)
        ):
            raise _authority_invalid()
        return dict(body["batch_decision"])


class EosTemporalProjectOwnerError(RuntimeError):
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


class EosTemporalProjectOwnerService:
    def __init__(
        self,
        *,
        query_service: EosTemporalProjectQueryService,
        cursor_codec: EosTemporalProjectCursorCodec,
        decision_source: HistoricalProjectDecisionBatchSource,
        business_timezone: str = "Asia/Seoul",
        fiscal_year_start_month: int = 1,
        clock: Any = lambda: datetime.now(UTC),
        organization_owner: Any | None = None,
    ) -> None:
        self._query = query_service
        self._cursor_codec = cursor_codec
        self._decisions = decision_source
        self._business_timezone = business_timezone
        self._fiscal_year_start_month = fiscal_year_start_month
        self._clock = clock
        self._organization_owner = organization_owner

    def list_projects(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        selector: Mapping[str, Any] | None,
        limit: int,
        cursor: str | None,
        correlation_id: str,
        organization_scope: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if organization_scope is not None:
            if self._organization_owner is None:
                raise EosTemporalProjectOwnerError(
                    "ORGANIZATION_PROJECT_QUERY_UNAVAILABLE",
                    "Organization-scoped Project query is not configured",
                    status_code=503,
                    retryable=True,
                )
            return self._organization_owner.list_projects(
                tenant_id=tenant_id,
                subject_id=subject_id,
                selector=selector,
                organization_selector=organization_scope,
                limit=limit,
                cursor=cursor,
                correlation_id=correlation_id,
            )
        expected_revision = None
        if cursor is not None:
            expected_revision = self._cursor_codec.inspect(
                cursor, tenant_id=tenant_id, subject_id=subject_id
            )["authority_revision"]
        server_now = _aware(self._clock())
        candidates = self._query.list_candidates(
            tenant_id=tenant_id,
            subject_id=subject_id,
            selector_payload=selector,
            business_timezone=self._business_timezone,
            authority_revision=expected_revision or _PENDING_AUTHORITY_REVISION,
            server_now=server_now,
            fiscal_year_start_month=self._fiscal_year_start_month,
            limit=limit,
            cursor=cursor,
        )
        if not candidates["items"]:
            return self._list_result(
                tenant_id=tenant_id,
                subject_id=subject_id,
                candidates=candidates,
                decisions=(),
                authority_revision=expected_revision,
                correlation_id=correlation_id,
                next_cursor=None,
            )
        requests = self._decision_items(
            tenant_id=tenant_id,
            subject_id=subject_id,
            candidates=candidates["items"],
            statuses=candidates["selector"]["status_filter"],
        )
        batch = self._authorize(
            tenant_id=tenant_id,
            subject_id=subject_id,
            action="project:project:read",
            items=requests,
            correlation_id=correlation_id,
        )
        authority_revision, decisions = admit_historical_project_decision_batch(
            batch,
            tenant_id=tenant_id,
            subject_id=subject_id,
            action="project:project:read",
            requested_items=requests,
        )
        if expected_revision is not None and authority_revision != expected_revision:
            raise EosTemporalProjectOwnerError(
                "TEMPORAL_PROJECT_CURSOR_AUTHORITY_CHANGED",
                "current Project authority changed between pages",
                status_code=409,
            )
        if expected_revision is None:
            refreshed = self._query.list_candidates(
                tenant_id=tenant_id,
                subject_id=subject_id,
                selector_payload=selector,
                business_timezone=self._business_timezone,
                authority_revision=authority_revision,
                server_now=server_now,
                fiscal_year_start_month=self._fiscal_year_start_month,
                limit=limit,
            )
            if _candidate_bindings(refreshed) != _candidate_bindings(candidates):
                raise EosTemporalProjectOwnerError(
                    "TEMPORAL_PROJECT_CANDIDATE_CHANGED",
                    "Project evidence changed while authorization was evaluated",
                    status_code=409,
                    retryable=True,
                )
            candidates = refreshed
        return self._list_result(
            tenant_id=tenant_id,
            subject_id=subject_id,
            candidates=candidates,
            decisions=decisions,
            authority_revision=authority_revision,
            correlation_id=correlation_id,
            next_cursor=candidates["next_cursor"],
        )

    def get_project(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        selector: Mapping[str, Any] | None,
        project_code: str | None,
        name_query: str | None,
        correlation_id: str,
        organization_scope: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if organization_scope is not None:
            if self._organization_owner is None:
                raise EosTemporalProjectOwnerError(
                    "ORGANIZATION_PROJECT_QUERY_UNAVAILABLE",
                    "Organization-scoped Project query is not configured",
                    status_code=503,
                    retryable=True,
                )
            return self._organization_owner.get_project(
                tenant_id=tenant_id,
                subject_id=subject_id,
                selector=selector,
                organization_selector=organization_scope,
                project_code=project_code,
                name_query=name_query,
                correlation_id=correlation_id,
            )
        candidates = self._query.get_candidate(
            tenant_id=tenant_id,
            subject_id=subject_id,
            selector_payload=selector,
            business_timezone=self._business_timezone,
            server_now=_aware(self._clock()),
            project_code=project_code,
            name_query=name_query,
            fiscal_year_start_month=self._fiscal_year_start_month,
        )
        if candidates["item"] is None:
            raise EosTemporalProjectOwnerError(
                "TEMPORAL_PROJECT_NOT_AUTHORIZED_OR_NOT_FOUND",
                "Project is not available for the requested period",
                status_code=404,
            )
        requests = self._decision_items(
            tenant_id=tenant_id,
            subject_id=subject_id,
            candidates=(candidates["item"],),
            statuses=candidates["selector"]["status_filter"],
        )
        batch = self._authorize(
            tenant_id=tenant_id,
            subject_id=subject_id,
            action="project:project:read",
            items=requests,
            correlation_id=correlation_id,
        )
        authority_revision, decisions = admit_historical_project_decision_batch(
            batch,
            tenant_id=tenant_id,
            subject_id=subject_id,
            action="project:project:read",
            requested_items=requests,
        )
        decision = decisions[0]
        if decision["allowed"] is not True:
            raise EosTemporalProjectOwnerError(
                "TEMPORAL_PROJECT_NOT_AUTHORIZED_OR_NOT_FOUND",
                "Project is not available for the requested period",
                status_code=404,
            )
        item = _public_item(candidates["item"], decision)
        query = {
            "operation_id": "PROJECT.PROJECT.GET",
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "selector_hash": candidates["selector_hash"],
            "decision_ref": decision["decision_ref"],
            "authority_revision": authority_revision,
        }
        result = {
            "operation_id": "PROJECT.PROJECT.GET",
            "selector": candidates["selector"],
            "item": item,
            "authority": _authority_projection(authority_revision, decisions),
        }
        return {
            "schema_version": TEMPORAL_PROJECT_GET_SCHEMA,
            **result,
            "query_hash": semantic_sha256_hash_ref(query),
            "result_hash": semantic_sha256_hash_ref(result),
        }

    def _decision_items(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        candidates: Sequence[Mapping[str, Any]],
        statuses: Sequence[str],
    ) -> list[dict[str, Any]]:
        result = []
        for candidate in candidates:
            point = _decision_point(candidate, statuses=statuses)
            project = candidate["project"]
            evidence = self._query.resolve_membership_point_evidence(
                tenant_id=tenant_id,
                project_id=str(project["project_id"]),
                subject_id=subject_id,
                as_of=point,
            )
            result.append(
                {
                    "project_code": str(project["project_code"]),
                    "as_of": point.isoformat(timespec="microseconds"),
                    "membership_evidence_ref": evidence["evidence_ref"],
                    "membership_evidence_hash": evidence["evidence_hash"],
                    "membership_evidence": evidence,
                }
            )
        return result

    def _authorize(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        action: str,
        items: Sequence[Mapping[str, Any]],
        correlation_id: str,
    ) -> Mapping[str, Any]:
        return self._decisions.decide_batch(
            {
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "action": action,
                "temporal_mode": "HISTORICAL_SELF",
                "minimum_source_version": 1,
                "correlation_id": correlation_id,
                "items": [dict(item) for item in items],
            }
        )

    def _list_result(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        candidates: Mapping[str, Any],
        decisions: Sequence[Mapping[str, Any]],
        authority_revision: str | None,
        correlation_id: str,
        next_cursor: str | None,
    ) -> dict[str, Any]:
        by_code = {str(item["project_code"]): item for item in decisions}
        items = [
            _public_item(candidate, by_code[str(candidate["project"]["project_code"])])
            for candidate in candidates["items"]
            if by_code.get(str(candidate["project"]["project_code"]), {}).get(
                "allowed"
            )
            is True
        ]
        reason_codes = {
            str(item.get("reason_code"))
            for item in decisions
            if item.get("allowed") is not True
        }
        reason_codes.update(
            str(item.get("reason_code"))
            for item in candidates.get("diagnostics", ())
            if item.get("reason_code")
        )
        query = {
            "operation_id": "PROJECT.PROJECT.LIST",
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "selector_hash": candidates["selector_hash"],
            "authority_revision": authority_revision,
            "decision_refs": [item["decision_ref"] for item in decisions],
            "correlation_id": correlation_id,
        }
        result = {
            "operation_id": "PROJECT.PROJECT.LIST",
            "selector": candidates["selector"],
            "items": items,
            "next_cursor": next_cursor,
            "omission_reason_codes": sorted(reason_codes),
            "authority": _authority_projection(authority_revision, decisions),
        }
        return {
            "schema_version": TEMPORAL_PROJECT_LIST_SCHEMA,
            **result,
            "query_hash": semantic_sha256_hash_ref(query),
            "result_hash": semantic_sha256_hash_ref(result),
        }


def admit_historical_project_decision_batch(
    value: Mapping[str, Any],
    *,
    tenant_id: str,
    subject_id: str,
    action: str,
    requested_items: Sequence[Mapping[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    decisions = value.get("decisions")
    revision = value.get("current_authorization_revision")
    if (
        value.get("batch_schema_version")
        != "oa.project_historical_decision_batch.v1"
        or value.get("tenant_id") != tenant_id
        or value.get("subject_id") != subject_id
        or value.get("action") != action
        or value.get("temporal_mode") != "HISTORICAL_SELF"
        or not isinstance(decisions, Sequence)
        or isinstance(decisions, (str, bytes))
        or len(decisions) != len(requested_items)
    ):
        raise _authority_invalid()
    if revision is None:
        reasons = {str(item.get("reason_code")) for item in decisions}
        if reasons <= {"SUBJECT_INACTIVE", "TENANT_MEMBERSHIP_INACTIVE"}:
            raise EosTemporalProjectOwnerError(
                "TEMPORAL_PROJECT_SUBJECT_INACTIVE",
                "current subject authority is inactive",
                status_code=403,
            )
        raise _authority_invalid()
    try:
        revision = validate_hash_ref(revision)
        validate_hash_ref(value.get("batch_ref"))
    except ValueError as exc:
        raise _authority_invalid() from exc
    admitted = []
    for decision, requested in zip(decisions, requested_items, strict=True):
        if not isinstance(decision, Mapping):
            raise _authority_invalid()
        try:
            decision_ref = validate_hash_ref(decision.get("decision_ref"))
        except ValueError as exc:
            raise _authority_invalid() from exc
        if (
            decision.get("tenant_id") != tenant_id
            or decision.get("subject_id") != subject_id
            or decision.get("action") != action
            or decision.get("project_code") != requested["project_code"]
            or decision.get("as_of") != requested["as_of"]
            or decision.get("membership_evidence_ref")
            != requested["membership_evidence_ref"]
            or decision.get("membership_evidence_hash")
            != requested["membership_evidence_hash"]
            or decision.get("current_authorization_revision") != revision
            or not isinstance(decision.get("allowed"), bool)
        ):
            raise _authority_invalid()
        admitted.append({**dict(decision), "decision_ref": decision_ref})
    return revision, admitted


def _decision_point(
    candidate: Mapping[str, Any], *, statuses: Sequence[str]
) -> datetime:
    membership = candidate["membership_evidence"]
    lifecycle = candidate["lifecycle_evidence"]
    range_start = _aware(membership["range_start"])
    range_end = _aware(membership["range_end"])
    if membership["point_query"] is True:
        return range_start
    states = set(statuses)
    for member_interval in membership["intervals"]:
        for lifecycle_interval in lifecycle.get("intervals", ()):
            if lifecycle_interval.get("state") not in states:
                continue
            start = max(
                range_start,
                _aware(member_interval["valid_from"]),
                _aware(lifecycle_interval["valid_from"]),
            )
            ends = [range_end]
            if member_interval.get("valid_to") is not None:
                ends.append(_aware(member_interval["valid_to"]))
            if lifecycle_interval.get("valid_to") is not None:
                ends.append(_aware(lifecycle_interval["valid_to"]))
            if start < min(ends):
                return start
    raise EosTemporalProjectOwnerError(
        "TEMPORAL_PROJECT_POINT_EVIDENCE_UNAVAILABLE",
        "no deterministic authorization instant exists inside the requested overlap",
        status_code=409,
    )


def _candidate_bindings(value: Mapping[str, Any]) -> tuple[tuple[str, str, str], ...]:
    return tuple(
        (
            str(item["project"]["project_code"]),
            str(item["membership_evidence"]["evidence_hash"]),
            str(item["lifecycle_evidence"]["evidence_hash"]),
        )
        for item in value["items"]
    )


def _public_item(
    candidate: Mapping[str, Any], decision: Mapping[str, Any]
) -> dict[str, Any]:
    project = candidate["project"]
    return {
        "project_code": project["project_code"],
        "name": project["name"],
        "status": decision.get("project_state_at_time"),
        "start_date": project["start_date"],
        "end_date": project["end_date"],
        "currency": project["currency"],
        "membership_role": decision.get("historical_project_role"),
        "authorized_as_of": decision["as_of"],
        "decision_ref": decision["decision_ref"],
    }


def _authority_projection(
    revision: str | None, decisions: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    decided_at = max(
        (str(item["decided_at"]) for item in decisions if item.get("decided_at")),
        default=None,
    )
    return {
        "current_authorization_revision": revision,
        "decided_at": decided_at,
        "fresh": revision is not None,
    }


def _aware(value: object) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise EosTemporalProjectOwnerError(
                "TEMPORAL_PROJECT_EVIDENCE_INVALID",
                "temporal Project evidence timestamp is invalid",
                status_code=503,
                retryable=True,
            ) from exc
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise EosTemporalProjectOwnerError(
            "TEMPORAL_PROJECT_EVIDENCE_INVALID",
            "temporal Project evidence timestamp is invalid",
            status_code=503,
            retryable=True,
        )
    return value.astimezone(UTC)


def _authority_invalid() -> EosTemporalProjectOwnerError:
    return EosTemporalProjectOwnerError(
        "TEMPORAL_PROJECT_AUTHORITY_RESPONSE_INVALID",
        "OA historical Project authorization response is invalid",
        status_code=503,
        retryable=True,
    )


__all__ = [
    "TEMPORAL_PROJECT_GET_SCHEMA",
    "TEMPORAL_PROJECT_LIST_SCHEMA",
    "EosTemporalProjectOwnerError",
    "EosTemporalProjectOwnerService",
    "HistoricalProjectDecisionBatchSource",
    "HttpOaHistoricalProjectDecisionBatchSource",
    "admit_historical_project_decision_batch",
]
