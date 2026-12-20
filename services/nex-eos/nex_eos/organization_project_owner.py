from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from .authorization import AuthorizationSubjectDenied
from .organization_historical_authorization import (
    normalize_effective_authorization_revision,
)
from .organization_result_projection import organization_result_projection_hash
from .organization_scope import EosOrganizationScopeService
from .project_temporal_query import (
    EosTemporalProjectCursorCodec,
    EosTemporalProjectQueryService,
    NormalizedProjectTemporalSelector,
    normalize_project_temporal_selector,
)

ORGANIZATION_PROJECT_LIST_SCHEMA = "eos.organization-project-list.v1"
ORGANIZATION_PROJECT_GET_SCHEMA = "eos.organization-project-get.v1"
ORGANIZATION_PROJECT_READ_SCOPE = "project:project:read"
ORGANIZATION_PROJECT_PNL_READ_SCOPE = "project:pnl:read"
ORGANIZATION_PROJECT_OPERATION_SCOPES = frozenset(
    {ORGANIZATION_PROJECT_READ_SCOPE, ORGANIZATION_PROJECT_PNL_READ_SCOPE}
)
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_SCOPE_FIELDS = frozenset(
    {
        "scope_mode",
        "organization_hint",
        "member_hint",
        "roster_time_mode",
        "as_of",
        "period_start",
        "period_end",
        "include_descendants",
    }
)


class EosOrganizationProjectOwnerError(RuntimeError):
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
class EosOrganizationProjectOwnerService:
    query_service: EosTemporalProjectQueryService
    cursor_codec: EosTemporalProjectCursorCodec
    organization_scope: EosOrganizationScopeService
    business_timezone: str = "Asia/Seoul"
    fiscal_year_start_month: int = 1
    maximum_scan: int = 5000
    clock: Any = lambda: datetime.now(UTC)

    def list_projects(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        selector: Mapping[str, Any] | None,
        organization_selector: Mapping[str, Any],
        limit: int,
        cursor: str | None,
        correlation_id: str,
    ) -> dict[str, Any]:
        tenant = _scoped("tenant_id", tenant_id)
        actor = _scoped("subject_id", subject_id)
        page_limit = _bounded_limit(limit)
        expected = None
        server_now = _aware(self.clock())
        if cursor is not None:
            expected = self.cursor_codec.inspect(
                cursor,
                tenant_id=tenant,
                subject_id=actor,
            )
            if str((selector or {}).get("mode") or "CURRENT").upper() == "CURRENT":
                server_now = _aware(expected["snapshot_at"])
        temporal = normalize_project_temporal_selector(
            selector or {},
            business_timezone=self.business_timezone,
            server_now=server_now,
            fiscal_year_start_month=self.fiscal_year_start_month,
        )
        scope = self._resolve_scope(
            tenant_id=tenant,
            actor_subject_id=actor,
            operation_id="PROJECT.PROJECT.LIST",
            temporal=temporal,
            organization_selector=organization_selector,
            current_snapshot_at=server_now,
        )
        authority_revision = self._admit_operation_authority(scope["receipt"])
        if (
            expected is not None
            and expected["authority_revision"] != authority_revision
        ):
            raise EosOrganizationProjectOwnerError(
                "ORGANIZATION_PROJECT_CURSOR_AUTHORITY_CHANGED",
                "Current Project authority changed between pages",
                status_code=409,
            )
        selector_hash = _combined_selector_hash(temporal, scope["receipt"])
        after_project_code = None
        if cursor is not None:
            after_project_code = self.cursor_codec.decode(
                cursor,
                tenant_id=tenant,
                subject_id=actor,
                selector_hash=selector_hash,
                authority_revision=authority_revision,
            )
        subjects = tuple(
            dict.fromkeys(item["subject_id"] for item in scope["authorized_subjects"])
        )
        admitted, diagnostics = self._list_candidates(
            tenant_id=tenant,
            temporal=temporal,
            authorized_subjects=scope["authorized_subjects"],
            subject_ids=subjects,
            after_project_code=after_project_code,
            limit=page_limit,
        )
        has_more = len(admitted) > page_limit
        page = admitted[:page_limit]
        next_cursor = None
        if has_more and page:
            next_cursor = self.cursor_codec.encode(
                tenant_id=tenant,
                subject_id=actor,
                selector_hash=selector_hash,
                authority_revision=authority_revision,
                last_project_code=str(page[-1]["project_code"]),
                selector_mode=temporal.mode,
                snapshot_at=temporal.range_start,
            )
        result = {
            "operation_id": "PROJECT.PROJECT.LIST",
            "scope_mode": "LED_ORGANIZATION",
            "selector": temporal.to_projection(),
            "organization_scope": _scope_projection(scope["receipt"]),
            "items": page,
            "next_cursor": next_cursor,
            "omission_reason_codes": sorted(set(diagnostics)),
            "authority": {
                "current_authorization_revision": authority_revision,
                "organization_scope_receipt_hash": scope["receipt"]["receipt_hash"],
                "fresh": True,
            },
        }
        query = {
            "tenant_id": tenant,
            "subject_id": actor,
            "selector_hash": selector_hash,
            "authority_revision": authority_revision,
            "scope_receipt_hash": scope["receipt"]["receipt_hash"],
            "correlation_id": correlation_id,
            "incoming_cursor_hash": (
                semantic_sha256_hash_ref({"cursor": cursor}) if cursor else None
            ),
        }
        return {
            "schema_version": ORGANIZATION_PROJECT_LIST_SCHEMA,
            **result,
            "query_hash": semantic_sha256_hash_ref(query),
            "projection_hash": organization_result_projection_hash(result),
            "result_hash": semantic_sha256_hash_ref(
                {
                    **result,
                    "projection_hash": organization_result_projection_hash(result),
                }
            ),
        }

    def get_project(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        selector: Mapping[str, Any] | None,
        organization_selector: Mapping[str, Any],
        project_code: str | None,
        name_query: str | None,
        correlation_id: str,
    ) -> dict[str, Any]:
        tenant = _scoped("tenant_id", tenant_id)
        actor = _scoped("subject_id", subject_id)
        server_now = _aware(self.clock())
        temporal = normalize_project_temporal_selector(
            selector or {},
            business_timezone=self.business_timezone,
            server_now=server_now,
            fiscal_year_start_month=self.fiscal_year_start_month,
        )
        scope = self._resolve_scope(
            tenant_id=tenant,
            actor_subject_id=actor,
            operation_id="PROJECT.PROJECT.GET",
            temporal=temporal,
            organization_selector=organization_selector,
            current_snapshot_at=server_now,
        )
        authority_revision = self._admit_operation_authority(scope["receipt"])
        project = self.query_service.resolve_project_reference(
            tenant_id=tenant,
            project_code=project_code,
            name_query=name_query,
        )
        admitted, _diagnostics = self._admit_projects(
            tenant_id=tenant,
            temporal=temporal,
            authorized_subjects=scope["authorized_subjects"],
            subject_ids=tuple(
                dict.fromkeys(
                    item["subject_id"] for item in scope["authorized_subjects"]
                )
            ),
            projects=(project,),
        )
        if not admitted:
            raise EosOrganizationProjectOwnerError(
                "ORGANIZATION_PROJECT_NOT_AUTHORIZED_OR_NOT_FOUND",
                "Project is not available in the admitted organization scope",
                status_code=404,
            )
        item = admitted[0]
        result = {
            "operation_id": "PROJECT.PROJECT.GET",
            "scope_mode": "LED_ORGANIZATION",
            "selector": temporal.to_projection(),
            "organization_scope": _scope_projection(scope["receipt"]),
            "item": item,
            "authority": {
                "current_authorization_revision": authority_revision,
                "organization_scope_receipt_hash": scope["receipt"]["receipt_hash"],
                "fresh": True,
            },
        }
        query = {
            "tenant_id": tenant,
            "subject_id": actor,
            "project_code": item["project_code"],
            "selector_hash": _combined_selector_hash(temporal, scope["receipt"]),
            "scope_receipt_hash": scope["receipt"]["receipt_hash"],
            "correlation_id": correlation_id,
        }
        return {
            "schema_version": ORGANIZATION_PROJECT_GET_SCHEMA,
            **result,
            "query_hash": semantic_sha256_hash_ref(query),
            "projection_hash": organization_result_projection_hash(result),
            "result_hash": semantic_sha256_hash_ref(
                {
                    **result,
                    "projection_hash": organization_result_projection_hash(result),
                }
            ),
        }

    def authorize_projects(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        selector: Mapping[str, Any] | None,
        organization_selector: Mapping[str, Any],
        operation_id: str,
        required_scope: str,
        projects: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        """Admit an owner-service Project set without creating a second grant."""
        tenant = _scoped("tenant_id", tenant_id)
        actor = _scoped("subject_id", subject_id)
        scope_name = str(required_scope or "").strip()
        if scope_name not in ORGANIZATION_PROJECT_OPERATION_SCOPES:
            raise _invalid("required_scope is not an admitted Project read scope")
        observed_at = _aware(self.clock())
        temporal = normalize_project_temporal_selector(
            selector or {},
            business_timezone=self.business_timezone,
            server_now=observed_at,
            fiscal_year_start_month=self.fiscal_year_start_month,
        )
        scope = self._resolve_scope(
            tenant_id=tenant,
            actor_subject_id=actor,
            operation_id=_scoped("operation_id", operation_id),
            temporal=temporal,
            organization_selector=organization_selector,
            current_snapshot_at=observed_at,
        )
        authority_revision = self._admit_operation_authority(
            scope["receipt"], required_scope=scope_name
        )
        subject_ids = tuple(
            dict.fromkeys(
                str(item["subject_id"]) for item in scope["authorized_subjects"]
            )
        )
        admitted, diagnostics = self._admit_projects(
            tenant_id=tenant,
            temporal=temporal,
            authorized_subjects=scope["authorized_subjects"],
            subject_ids=subject_ids,
            projects=projects,
        )
        return {
            "selector": temporal.to_projection(),
            "organization_scope": _scope_projection(scope["receipt"]),
            "organization_receipt": dict(scope["receipt"]),
            "authority_revision": authority_revision,
            "items": admitted,
            "omission_reason_codes": sorted(set(diagnostics)),
        }

    def _resolve_scope(
        self,
        *,
        tenant_id: str,
        actor_subject_id: str,
        operation_id: str,
        temporal: NormalizedProjectTemporalSelector,
        organization_selector: Mapping[str, Any],
        current_snapshot_at: datetime | None = None,
    ) -> dict[str, Any]:
        options = _scope_options(
            organization_selector,
            temporal=temporal,
            current_snapshot_at=current_snapshot_at,
        )
        return self.organization_scope.resolve(
            tenant_id=tenant_id,
            actor_subject_id=actor_subject_id,
            query_semantics={
                "operation_id": operation_id,
                "project_selector": temporal.to_projection(),
            },
            **options,
        )

    def _admit_operation_authority(
        self,
        receipt: Mapping[str, Any],
        *,
        required_scope: str = ORGANIZATION_PROJECT_READ_SCOPE,
    ) -> str:
        source = self.organization_scope.observation_authorizer.authorization_source
        try:
            authority = source.effective_authorization(
                tenant_id=str(receipt["tenant_id"]),
                subject_id=str(receipt["actor_subject_id"]),
            )
        except AuthorizationSubjectDenied as exc:
            raise _denied("ORGANIZATION_PROJECT_SUBJECT_INACTIVE") from exc
        except Exception as exc:
            raise EosOrganizationProjectOwnerError(
                "ORGANIZATION_PROJECT_AUTHORITY_UNAVAILABLE",
                "OA current Project authority is unavailable",
                status_code=503,
                retryable=True,
            ) from exc
        scopes = authority.get("scopes") if isinstance(authority, Mapping) else None
        try:
            revision = normalize_effective_authorization_revision(
                authority.get("revision_hash")
            )
        except (TypeError, ValueError) as exc:
            raise _denied("ORGANIZATION_PROJECT_AUTHORITY_INVALID") from exc
        if (
            authority.get("active") is not True
            or authority.get("tenant_id") != receipt["tenant_id"]
            or authority.get("subject_id") != receipt["actor_subject_id"]
            or not isinstance(scopes, (list, tuple, set, frozenset))
            or required_scope not in scopes
        ):
            raise _denied("ORGANIZATION_PROJECT_SCOPE_DENIED")
        if revision != receipt["oa_current_authority_hash"]:
            raise _denied("ORGANIZATION_PROJECT_AUTHORITY_CHANGED")
        return revision

    def _list_candidates(
        self,
        *,
        tenant_id: str,
        temporal: NormalizedProjectTemporalSelector,
        authorized_subjects: Sequence[Mapping[str, Any]],
        subject_ids: Sequence[str],
        after_project_code: str | None,
        limit: int,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        if not subject_ids:
            return [], []
        admitted: list[dict[str, Any]] = []
        diagnostics: list[str] = []
        scanned = 0
        scan_after = after_project_code
        batch_size = min(max(limit * 2, 100), 500)
        while len(admitted) <= limit:
            projects = self.query_service.list_subject_set_projects_after(
                tenant_id=tenant_id,
                subject_ids=subject_ids,
                after_project_code=scan_after,
                limit=batch_size,
            )
            if not projects:
                break
            scanned += len(projects)
            if scanned > self.maximum_scan:
                raise EosOrganizationProjectOwnerError(
                    "ORGANIZATION_PROJECT_SCAN_LIMIT_EXCEEDED",
                    "Query is too broad; narrow the organization, period, or member",
                    status_code=422,
                )
            page, reasons = self._admit_projects(
                tenant_id=tenant_id,
                temporal=temporal,
                authorized_subjects=authorized_subjects,
                subject_ids=subject_ids,
                projects=projects,
            )
            admitted.extend(page)
            diagnostics.extend(reasons)
            scan_after = str(projects[-1]["project_code"])
            if len(projects) < batch_size or len(admitted) > limit:
                break
        return admitted, diagnostics

    def _admit_projects(
        self,
        *,
        tenant_id: str,
        temporal: NormalizedProjectTemporalSelector,
        authorized_subjects: Sequence[Mapping[str, Any]],
        subject_ids: Sequence[str],
        projects: Sequence[Mapping[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        if not subject_ids or not projects:
            return [], []
        project_ids = tuple(str(item["project_id"]) for item in projects)
        memberships = self.query_service.resolve_subject_project_evidence(
            tenant_id=tenant_id,
            subject_ids=subject_ids,
            project_ids=project_ids,
            selector=temporal,
        )
        lifecycles = self.query_service.resolve_lifecycle_evidence(
            tenant_id=tenant_id,
            projects=projects,
            selector=temporal,
        )
        admitted = []
        diagnostics = []
        for project in projects:
            project_id = str(project["project_id"])
            lifecycle = lifecycles[project_id]
            match = _first_project_match(
                temporal=temporal,
                authorized_subjects=authorized_subjects,
                memberships=memberships,
                project_id=project_id,
                lifecycle=lifecycle,
            )
            if match is None:
                diagnostics.append(str(lifecycle.get("outcome") or "NO_OVERLAP"))
                continue
            admitted.append(_public_project(project, match))
        return admitted, diagnostics


def _scope_options(
    value: Mapping[str, Any],
    *,
    temporal: NormalizedProjectTemporalSelector,
    current_snapshot_at: datetime | None = None,
) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) - _SCOPE_FIELDS:
        raise _invalid("Organization selector shape is invalid")
    if str(value.get("scope_mode") or "").strip().upper() != "LED_ORGANIZATION":
        raise _invalid("scope_mode must be LED_ORGANIZATION")
    requested_mode = str(value.get("roster_time_mode") or "").strip().upper()
    if not requested_mode:
        requested_mode = "AS_OF" if temporal.point_query else "DURING"
    options: dict[str, Any] = {
        "roster_time_mode": requested_mode,
        "organization_hint": value.get("organization_hint"),
        "member_hint": value.get("member_hint"),
        "include_descendants": value.get("include_descendants", True),
    }
    if requested_mode == "CURRENT":
        options["roster_time_mode"] = "AS_OF"
        options["as_of"] = current_snapshot_at or temporal.range_start
    elif requested_mode == "AS_OF":
        options["as_of"] = _optional_time(value.get("as_of")) or temporal.range_start
    elif requested_mode == "DURING":
        options["period_start"] = (
            _optional_time(value.get("period_start")) or temporal.range_start
        )
        options["period_end"] = (
            _optional_time(value.get("period_end")) or temporal.range_end
        )
    else:
        raise _invalid("roster_time_mode is invalid")
    return options


def _first_project_match(
    *,
    temporal: NormalizedProjectTemporalSelector,
    authorized_subjects: Sequence[Mapping[str, Any]],
    memberships: Mapping[tuple[str, str], Mapping[str, Any]],
    project_id: str,
    lifecycle: Mapping[str, Any],
) -> dict[str, Any] | None:
    if lifecycle.get("outcome") != "FOUND":
        return None
    matches = []
    for organization in authorized_subjects:
        subject_id = str(organization["subject_id"])
        membership = memberships.get((subject_id, project_id))
        if membership is None or membership.get("outcome") != "FOUND":
            continue
        instant, state = _first_overlap(
            temporal=temporal,
            organization=organization,
            project_intervals=membership.get("intervals", ()),
            lifecycle_intervals=lifecycle.get("intervals", ()),
        )
        if instant is None or state not in temporal.statuses:
            continue
        matches.append(
            {
                "subject_id": subject_id,
                "member_roles": sorted(
                    {str(item["project_role"]) for item in membership["intervals"]}
                ),
                "authorized_as_of": instant.isoformat(timespec="microseconds"),
                "state": state,
                "membership_evidence_hash": membership["evidence_hash"],
            }
        )
    if not matches:
        return None
    matches.sort(key=lambda item: (item["authorized_as_of"], item["subject_id"]))
    return {
        "state": matches[0]["state"],
        "authorized_as_of": matches[0]["authorized_as_of"],
        "matched_member_count": len({item["subject_id"] for item in matches}),
        "matched_roles": sorted(
            {role for item in matches for role in item["member_roles"]}
        ),
        "evidence_hash": semantic_sha256_hash_ref(matches),
    }


def _first_overlap(
    *,
    temporal: NormalizedProjectTemporalSelector,
    organization: Mapping[str, Any],
    project_intervals: Sequence[Mapping[str, Any]],
    lifecycle_intervals: Sequence[Mapping[str, Any]],
) -> tuple[datetime | None, str | None]:
    if "observation_time" in organization:
        point = _aware(organization["observation_time"])
        if not _selector_contains(temporal, point):
            return None, None
        if not any(_contains(item, point) for item in project_intervals):
            return None, None
        lifecycle = next(
            (item for item in lifecycle_intervals if _contains(item, point)),
            None,
        )
        return (
            (point, str(lifecycle["state"])) if lifecycle is not None else (None, None)
        )
    org_start = _aware(organization["interval_start"])
    org_end = _aware(organization["interval_end"])
    for project in project_intervals:
        for lifecycle in lifecycle_intervals:
            start = max(
                temporal.range_start,
                org_start,
                _aware(project["valid_from"]),
                _aware(lifecycle["valid_from"]),
            )
            ends = [temporal.range_end, org_end]
            for item in (project, lifecycle):
                if item.get("valid_to") is not None:
                    ends.append(_aware(item["valid_to"]))
            if start < min(ends):
                return start, str(lifecycle["state"])
    return None, None


def _contains(interval: Mapping[str, Any], point: datetime) -> bool:
    start = _aware(interval["valid_from"])
    end = interval.get("valid_to")
    if end is not None and _aware(end) == start:
        return point == start
    return start <= point and (end is None or point < _aware(end))


def _selector_contains(
    selector: NormalizedProjectTemporalSelector,
    point: datetime,
) -> bool:
    if selector.point_query:
        return point == selector.range_start
    return selector.range_start <= point < selector.range_end


def _public_project(
    project: Mapping[str, Any], match: Mapping[str, Any]
) -> dict[str, Any]:
    return {
        "project_code": str(project["project_code"]),
        "name": str(project["name"]),
        "status": match["state"],
        "start_date": (
            project["start_date"].isoformat() if project.get("start_date") else None
        ),
        "end_date": (
            project["end_date"].isoformat() if project.get("end_date") else None
        ),
        "currency": str(project["currency"]),
        "matched_member_count": int(match["matched_member_count"]),
        "matched_roles": list(match["matched_roles"]),
        "authorized_as_of": match["authorized_as_of"],
        "organization_project_evidence_hash": match["evidence_hash"],
    }


def _combined_selector_hash(
    temporal: NormalizedProjectTemporalSelector,
    receipt: Mapping[str, Any],
) -> str:
    return semantic_sha256_hash_ref(
        {
            "project_selector": temporal.to_projection(),
            "organization_selector": receipt["selector"],
            "root_org_unit_id": receipt["root_org_unit_id"],
            "roster_digest": receipt["roster_digest"],
        }
    )


def _scope_projection(receipt: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "root_org_unit_code": receipt["root_org_unit_code"],
        "selector": receipt["selector"],
        "selected_member": receipt["selected_member"],
        "authorized_subject_count": receipt["authorized_subject_count"],
        "receipt_hash": receipt["receipt_hash"],
    }


def _scoped(name: str, value: Any) -> str:
    normalized = str(value or "").strip()
    if _SCOPED_ID.fullmatch(normalized) is None:
        raise _invalid(f"{name} is invalid")
    return normalized


def _bounded_limit(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 100:
        raise _invalid("limit must be between 1 and 100")
    return value


def _optional_time(value: Any) -> datetime | None:
    if value is None:
        return None
    return _aware(value)


def _aware(value: Any) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise _invalid("timestamp is invalid") from exc
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("timestamp must be timezone-aware")
    return value.astimezone(UTC)


def _invalid(detail: str) -> EosOrganizationProjectOwnerError:
    return EosOrganizationProjectOwnerError(
        "ORGANIZATION_PROJECT_SELECTOR_INVALID",
        detail,
        status_code=422,
    )


def _denied(reason: str) -> EosOrganizationProjectOwnerError:
    return EosOrganizationProjectOwnerError(
        reason,
        "Current authority does not admit this organization-scoped Project query",
        status_code=403,
    )


__all__ = [
    "ORGANIZATION_PROJECT_GET_SCHEMA",
    "ORGANIZATION_PROJECT_LIST_SCHEMA",
    "ORGANIZATION_PROJECT_OPERATION_SCOPES",
    "ORGANIZATION_PROJECT_PNL_READ_SCOPE",
    "ORGANIZATION_PROJECT_READ_SCOPE",
    "EosOrganizationProjectOwnerError",
    "EosOrganizationProjectOwnerService",
]
