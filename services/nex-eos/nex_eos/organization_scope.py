from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from .organization_historical_authorization import (
    EosOrganizationObservationAuthorizationService,
)
from .organization_history import EosOrganizationHistoryError

ORGANIZATION_SCOPE_SELECTOR_SCHEMA = "eos.organization-scope-selector.v1"
ORGANIZATION_SCOPE_RECEIPT_SCHEMA = "eos.organization-scope-receipt.v1"
ORGANIZATION_SCOPE_TIME_MODES = frozenset({"CURRENT", "AS_OF", "DURING"})
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")


class OrganizationMemberIdentitySource(Protocol):
    def resolve_candidates(
        self,
        *,
        tenant_id: str,
        member_hint: str,
    ) -> Mapping[str, Any]: ...


class EosOrganizationScopeError(RuntimeError):
    def __init__(
        self,
        error_code: str,
        detail: str,
        *,
        status_code: int,
        retryable: bool = False,
        safe_candidates: Sequence[Mapping[str, str]] = (),
    ) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        self.retryable = retryable
        self.safe_candidates = tuple(dict(item) for item in safe_candidates)
        super().__init__(detail)


@dataclass
class EosOrganizationScopeService:
    observation_authorizer: EosOrganizationObservationAuthorizationService
    identity_source: OrganizationMemberIdentitySource | None = None
    page_size: int = 100
    max_total_subjects: int = 500
    max_member_scan_entries: int = 5000
    clock: Any = field(default_factory=lambda: lambda: datetime.now(UTC))

    def resolve(
        self,
        *,
        tenant_id: str,
        actor_subject_id: str,
        query_semantics: Mapping[str, Any],
        roster_time_mode: str = "CURRENT",
        as_of: datetime | None = None,
        period_start: datetime | None = None,
        period_end: datetime | None = None,
        organization_hint: str | None = None,
        member_hint: str | None = None,
        include_descendants: bool = True,
        membership_kinds: tuple[str, ...] = ("PRIMARY", "SECONDARY"),
    ) -> dict[str, Any]:
        tenant = _scoped("tenant_id", tenant_id)
        actor = _scoped("actor_subject_id", actor_subject_id)
        mode = str(roster_time_mode).strip().upper()
        if mode not in ORGANIZATION_SCOPE_TIME_MODES:
            raise _invalid("roster_time_mode is invalid")
        now = self._now()
        selector = _selector(
            mode=mode,
            now=now,
            as_of=as_of,
            period_start=period_start,
            period_end=period_end,
            organization_hint=organization_hint,
            member_hint=member_hint,
            include_descendants=include_descendants,
            membership_kinds=membership_kinds,
        )
        identity = self._identity_candidates(
            tenant_id=tenant,
            member_hint=selector["member_hint"],
        )
        page_query = {
            "business_query": dict(query_semantics),
            "organization_scope_selector": selector,
        }
        try:
            collected = self._collect_pages(
                tenant_id=tenant,
                actor_subject_id=actor,
                query_semantics=page_query,
                selector=selector,
            )
        except EosOrganizationHistoryError as exc:
            raise EosOrganizationScopeError(
                exc.error_code,
                exc.detail,
                status_code=exc.status_code,
                retryable=getattr(exc, "retryable", False),
            ) from exc
        authorized_subjects = _authorized_subjects(
            mode=mode,
            evidences=collected["evidences"],
        )
        selected_member = None
        if identity is not None:
            selected_member, authorized_subjects = _select_member(
                identity,
                authorized_subjects,
            )
        elif len({item["subject_id"] for item in authorized_subjects}) > (
            self.max_total_subjects
        ):
            raise EosOrganizationScopeError(
                "ORGANIZATION_SCOPE_TOO_BROAD",
                "Organization scope exceeds the admitted subject bound; narrow the "
                "organization, period, or member selector",
                status_code=422,
            )

        aggregate_query_digest = semantic_sha256_hash_ref(
            {
                "tenant_id": tenant,
                "actor_subject_id": actor,
                "query_semantics": dict(query_semantics),
                "selector": selector,
            }
        )
        roster_digest = semantic_sha256_hash_ref(authorized_subjects)
        page_receipts = collected["page_receipts"]
        expires_at = min(str(item["expires_at"]) for item in page_receipts)
        receipt_body = {
            "schema_version": ORGANIZATION_SCOPE_RECEIPT_SCHEMA,
            "selector_schema_version": ORGANIZATION_SCOPE_SELECTOR_SCHEMA,
            "tenant_id": tenant,
            "actor_subject_id": actor,
            "selector": selector,
            "root_org_unit_id": collected["stable"]["root_org_unit_id"],
            "root_org_unit_code": collected["stable"]["root_org_unit_code"],
            "current_leadership_assignment_ref": collected["stable"][
                "current_leadership_assignment_ref"
            ],
            "current_leadership_assignment_version": collected["stable"][
                "current_leadership_assignment_version"
            ],
            "oa_current_authority_hash": collected["stable"][
                "oa_current_authority_hash"
            ],
            "page_receipt_hashes": [
                str(item["receipt_hash"]) for item in page_receipts
            ],
            "page_query_digests": [
                str(item["query_digest"]) for item in page_receipts
            ],
            "page_evidence_hashes": collected["page_evidence_hashes"],
            "page_count": len(page_receipts),
            "authorized_subject_count": len(
                {item["subject_id"] for item in authorized_subjects}
            ),
            "authorized_interval_count": len(authorized_subjects),
            "roster_digest": roster_digest,
            "identity_resolution_hash": (
                identity["resolution_hash"] if identity is not None else None
            ),
            "selected_member": selected_member,
            "query_digest": aggregate_query_digest,
            "issued_at": now.isoformat(timespec="microseconds"),
            "expires_at": expires_at,
            "bearer_grant": False,
            "write_allowed": False,
        }
        receipt = {
            **receipt_body,
            "receipt_hash": semantic_sha256_hash_ref(receipt_body),
        }
        return {
            "receipt": receipt,
            "page_receipts": page_receipts,
            "authorized_subjects": authorized_subjects,
        }

    def consume(
        self,
        receipt: Mapping[str, Any],
        *,
        page_receipts: Sequence[Mapping[str, Any]],
        expected_query_digest: str,
    ) -> dict[str, Any]:
        admitted = dict(receipt)
        receipt_hash = admitted.pop("receipt_hash", None)
        if (
            admitted.get("schema_version") != ORGANIZATION_SCOPE_RECEIPT_SCHEMA
            or admitted.get("bearer_grant") is not False
            or admitted.get("write_allowed") is not False
            or admitted.get("query_digest") != expected_query_digest
            or receipt_hash != semantic_sha256_hash_ref(admitted)
        ):
            raise _receipt_denied("ORGANIZATION_SCOPE_RECEIPT_INVALID")
        if _timestamp(admitted.get("expires_at")) <= self._now():
            raise _receipt_denied("ORGANIZATION_SCOPE_RECEIPT_EXPIRED")
        expected_hashes = admitted.get("page_receipt_hashes")
        expected_queries = admitted.get("page_query_digests")
        if (
            not isinstance(expected_hashes, list)
            or not isinstance(expected_queries, list)
            or len(page_receipts) != admitted.get("page_count")
            or len(expected_hashes) != len(page_receipts)
            or len(expected_queries) != len(page_receipts)
        ):
            raise _receipt_denied("ORGANIZATION_SCOPE_RECEIPT_INVALID")
        for index, page_receipt in enumerate(page_receipts):
            if page_receipt.get("receipt_hash") != expected_hashes[index]:
                raise _receipt_denied("ORGANIZATION_SCOPE_RECEIPT_INVALID")
            self.observation_authorizer.consume_receipt(
                page_receipt,
                expected_query_digest=str(expected_queries[index]),
            )
        return {**admitted, "receipt_hash": receipt_hash}

    def _collect_pages(
        self,
        *,
        tenant_id: str,
        actor_subject_id: str,
        query_semantics: Mapping[str, Any],
        selector: Mapping[str, Any],
    ) -> dict[str, Any]:
        cursor = None
        cursors: list[str | None] = []
        page_receipts: list[dict[str, Any]] = []
        evidences: list[dict[str, Any]] = []
        evidence_hashes: list[str] = []
        stable: dict[str, Any] | None = None
        seen_cursors: set[str] = set()
        scanned = 0
        while True:
            result = self._resolve_page(
                tenant_id=tenant_id,
                actor_subject_id=actor_subject_id,
                query_semantics=query_semantics,
                selector=selector,
                cursor=cursor,
            )
            receipt = dict(result["receipt"])
            evidence = dict(result["evidence"])
            stable = _stable_receipt(stable, receipt)
            cursors.append(cursor)
            page_receipts.append(receipt)
            evidences.append(evidence)
            evidence_hashes.append(str(evidence["evidence_hash"]))
            entries = _evidence_entries(evidence)
            scanned += len(entries)
            scan_bound = (
                self.max_member_scan_entries
                if selector["member_hint"] is not None
                else self.max_total_subjects
            )
            if scanned > scan_bound:
                raise EosOrganizationScopeError(
                    "ORGANIZATION_SCOPE_TOO_BROAD",
                    "Organization scope exceeds the admitted scan bound; narrow the "
                    "organization, period, or member selector",
                    status_code=422,
                )
            next_cursor = evidence.get("next_roster_cursor")
            if next_cursor is None:
                break
            next_cursor = str(next_cursor)
            if not next_cursor or next_cursor in seen_cursors:
                raise _receipt_denied("ORGANIZATION_SCOPE_CURSOR_DRIFT")
            seen_cursors.add(next_cursor)
            cursor = next_cursor

        for index, original_cursor in enumerate(cursors):
            replay = self._resolve_page(
                tenant_id=tenant_id,
                actor_subject_id=actor_subject_id,
                query_semantics=query_semantics,
                selector=selector,
                cursor=original_cursor,
            )
            _stable_receipt(stable, replay["receipt"])
            if replay["evidence"].get("evidence_hash") != evidence_hashes[index]:
                raise _receipt_denied("ORGANIZATION_SCOPE_HISTORY_DRIFT")
        return {
            "stable": stable,
            "page_receipts": page_receipts,
            "evidences": evidences,
            "page_evidence_hashes": evidence_hashes,
        }

    def _resolve_page(
        self,
        *,
        tenant_id: str,
        actor_subject_id: str,
        query_semantics: Mapping[str, Any],
        selector: Mapping[str, Any],
        cursor: str | None,
    ) -> dict[str, Any]:
        common = {
            "tenant_id": tenant_id,
            "actor_subject_id": actor_subject_id,
            "query_semantics": query_semantics,
            "include_descendants": selector["include_descendants"],
            "membership_kinds": tuple(selector["membership_kinds"]),
            "roster_limit": self.page_size,
            "roster_cursor": cursor,
            "organization_hint": selector["organization_hint"],
        }
        if selector["roster_time_mode"] == "DURING":
            return self.observation_authorizer.authorize_and_resolve_interval(
                **common,
                period_start=_timestamp(selector["period_start"]),
                period_end=_timestamp(selector["period_end"]),
            )
        return self.observation_authorizer.authorize_and_resolve(
            **common,
            observation_time=_timestamp(selector["observation_time"]),
        )

    def _identity_candidates(
        self,
        *,
        tenant_id: str,
        member_hint: str | None,
    ) -> dict[str, Any] | None:
        if member_hint is None:
            return None
        if self.identity_source is None:
            raise EosOrganizationScopeError(
                "ORGANIZATION_MEMBER_IDENTITY_UNAVAILABLE",
                "Trusted member identity resolution is unavailable",
                status_code=503,
            )
        raw = self.identity_source.resolve_candidates(
            tenant_id=tenant_id,
            member_hint=member_hint,
        )
        candidates = raw.get("candidates") if isinstance(raw, Mapping) else None
        if raw.get("tenant_id") != tenant_id or not isinstance(candidates, Sequence):
            raise EosOrganizationScopeError(
                "ORGANIZATION_MEMBER_IDENTITY_INVALID",
                "Trusted member identity resolution returned an invalid contract",
                status_code=503,
            )
        normalized = sorted(
            (_identity_candidate(item) for item in candidates),
            key=lambda item: (
                item["employee_id"],
                item["display_name"],
                item["subject_id"],
            ),
        )
        resolution_body = {
            "tenant_id": tenant_id,
            "member_hint": member_hint,
            "candidates": normalized,
            "source_revision": raw.get("source_revision"),
        }
        return {
            **resolution_body,
            "resolution_hash": semantic_sha256_hash_ref(resolution_body),
        }

    def _now(self) -> datetime:
        value = self.clock()
        if not isinstance(value, datetime) or value.tzinfo is None:
            raise EosOrganizationScopeError(
                "ORGANIZATION_SCOPE_CLOCK_INVALID",
                "Organization scope clock must be timezone-aware",
                status_code=500,
            )
        return value.astimezone(UTC)


def _selector(
    *,
    mode: str,
    now: datetime,
    as_of: datetime | None,
    period_start: datetime | None,
    period_end: datetime | None,
    organization_hint: str | None,
    member_hint: str | None,
    include_descendants: bool,
    membership_kinds: tuple[str, ...],
) -> dict[str, Any]:
    kinds = tuple(dict.fromkeys(str(item).strip().upper() for item in membership_kinds))
    if not kinds or any(item not in {"PRIMARY", "SECONDARY"} for item in kinds):
        raise _invalid("membership_kinds is invalid")
    if not isinstance(include_descendants, bool):
        raise _invalid("include_descendants must be boolean")
    normalized_hint = _optional_hint("organization_hint", organization_hint)
    normalized_member = _optional_hint("member_hint", member_hint)
    observation_time = None
    start = None
    end = None
    if mode == "CURRENT":
        if as_of is not None or period_start is not None or period_end is not None:
            raise _invalid("CURRENT does not accept historical time fields")
        observation_time = now
    elif mode == "AS_OF":
        if as_of is None or period_start is not None or period_end is not None:
            raise _invalid("AS_OF requires only as_of")
        observation_time = _aware("as_of", as_of)
        if observation_time > now:
            raise _invalid("as_of cannot be in the future")
    else:
        if as_of is not None or period_start is None or period_end is None:
            raise _invalid("DURING requires period_start and period_end")
        start = _aware("period_start", period_start)
        end = _aware("period_end", period_end)
        if start >= end or end > now:
            raise _invalid("DURING interval is invalid")
    return {
        "schema_version": ORGANIZATION_SCOPE_SELECTOR_SCHEMA,
        "roster_time_mode": mode,
        "observation_time": _wire_time(observation_time),
        "period_start": _wire_time(start),
        "period_end": _wire_time(end),
        "organization_hint": normalized_hint,
        "member_hint": normalized_member,
        "include_descendants": include_descendants,
        "membership_kinds": list(kinds),
    }


def _stable_receipt(
    expected: Mapping[str, Any] | None,
    receipt: Mapping[str, Any],
) -> dict[str, Any]:
    fields = (
        "tenant_id",
        "actor_subject_id",
        "current_leadership_assignment_ref",
        "current_leadership_assignment_version",
        "root_org_unit_id",
        "root_org_unit_code",
        "oa_current_authority_hash",
        "query_digest",
    )
    current = {field: receipt.get(field) for field in fields}
    if expected is not None and any(expected[field] != current[field] for field in fields):
        raise _receipt_denied("ORGANIZATION_SCOPE_AUTHORITY_DRIFT")
    return current


def _evidence_entries(evidence: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = evidence.get("roster_intervals", evidence.get("roster"))
    if not isinstance(value, list) or any(not isinstance(item, Mapping) for item in value):
        raise _receipt_denied("ORGANIZATION_SCOPE_EVIDENCE_INVALID")
    return value


def _authorized_subjects(
    *,
    mode: str,
    evidences: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    items: dict[tuple[str, ...], dict[str, Any]] = {}
    for evidence in evidences:
        for row in _evidence_entries(evidence):
            subject_id = _scoped("principal_id", row.get("principal_id"))
            if mode == "DURING":
                item = {
                    "subject_id": subject_id,
                    "org_unit_id": str(row["org_unit_id"]),
                    "membership_kind": str(row["membership_kind"]),
                    "interval_start": str(row["interval_start"]),
                    "interval_end": str(row["interval_end"]),
                    "source_version": int(row["source_version"]),
                }
            else:
                item = {
                    "subject_id": subject_id,
                    "org_unit_id": str(row["org_unit_id"]),
                    "membership_kind": str(row["membership_kind"]),
                    "observation_time": str(evidence["observation_time"]),
                    "source_version": int(row["source_version"]),
                }
            key = tuple(str(item[field]) for field in sorted(item))
            items[key] = item
    return sorted(items.values(), key=lambda item: tuple(str(item[key]) for key in sorted(item)))


def _select_member(
    identity: Mapping[str, Any],
    authorized_subjects: list[dict[str, Any]],
) -> tuple[dict[str, str], list[dict[str, Any]]]:
    roster_ids = {item["subject_id"] for item in authorized_subjects}
    matches = [
        item for item in identity["candidates"] if item["subject_id"] in roster_ids
    ]
    safe = [
        {"employee_id": item["employee_id"], "display_name": item["display_name"]}
        for item in matches
    ]
    if not matches:
        raise EosOrganizationScopeError(
            "ORGANIZATION_MEMBER_NOT_IN_SCOPE",
            "No trusted member candidate belongs to the selected organization scope",
            status_code=404,
        )
    if len(matches) != 1:
        raise EosOrganizationScopeError(
            "ORGANIZATION_MEMBER_AMBIGUOUS",
            "More than one trusted member candidate belongs to the organization scope",
            status_code=409,
            safe_candidates=safe,
        )
    selected = matches[0]
    return (
        {
            "employee_id": selected["employee_id"],
            "display_name": selected["display_name"],
        },
        [
            item
            for item in authorized_subjects
            if item["subject_id"] == selected["subject_id"]
        ],
    )


def _identity_candidate(value: Any) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise _invalid("identity candidate is invalid")
    return {
        "subject_id": _scoped("subject_id", value.get("subject_id")),
        "employee_id": _bounded("employee_id", value.get("employee_id"), 64),
        "display_name": _bounded("display_name", value.get("display_name"), 200),
    }


def _scoped(name: str, value: Any) -> str:
    normalized = str(value or "").strip()
    if _SCOPED_ID.fullmatch(normalized) is None:
        raise _invalid(f"{name} is invalid")
    return normalized


def _bounded(name: str, value: Any, maximum: int) -> str:
    normalized = str(value or "").strip()
    if not normalized or len(normalized) > maximum:
        raise _invalid(f"{name} is invalid")
    return normalized


def _optional_hint(name: str, value: str | None) -> str | None:
    if value is None:
        return None
    return _bounded(name, value, 200)


def _aware(name: str, value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid(f"{name} must be timezone-aware")
    return value.astimezone(UTC)


def _wire_time(value: datetime | None) -> str | None:
    return value.isoformat(timespec="microseconds") if value is not None else None


def _timestamp(value: object) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise _receipt_denied("ORGANIZATION_SCOPE_RECEIPT_INVALID") from exc
    if parsed.tzinfo is None:
        raise _receipt_denied("ORGANIZATION_SCOPE_RECEIPT_INVALID")
    return parsed.astimezone(UTC)


def _invalid(detail: str) -> EosOrganizationScopeError:
    return EosOrganizationScopeError(
        "ORGANIZATION_SCOPE_SELECTOR_INVALID",
        detail,
        status_code=422,
    )


def _receipt_denied(reason: str) -> EosOrganizationScopeError:
    return EosOrganizationScopeError(
        reason,
        "Organization scope authority evidence is no longer admissible",
        status_code=403,
    )
