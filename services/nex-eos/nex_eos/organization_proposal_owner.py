from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .authorization import AuthorizationSubjectDenied
from .business_proposals import (
    BUSINESS_PROPOSAL_STATES,
    EOS_BUSINESS_PROPOSAL_REVISION_TABLE,
    EOS_BUSINESS_PROPOSAL_TABLE,
)
from .organization_historical_authorization import (
    normalize_effective_authorization_revision,
)
from .organization_resource_cursor import EosOrganizationResourceCursorCodec
from .organization_result_projection import organization_result_projection_hash
from .organization_scope import EosOrganizationScopeService
from .scoped_approvals import EOS_SCOPED_APPROVAL_CASE_TABLE

ORGANIZATION_PROPOSAL_LIST_SCHEMA = "eos.organization-proposal-list.v1"
ORGANIZATION_PROPOSAL_GET_SCHEMA = "eos.organization-proposal-get.v1"
ORGANIZATION_PROPOSAL_READ_SCOPE = "business:proposal:read"
_RESOURCE_KIND = "BUSINESS_PROPOSAL"
_SUBJECT_REF = re.compile(
    r"^mybee\.business-proposal:"
    r"(?P<proposal_id>[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-"
    r"[89ab][0-9a-f]{3}-[0-9a-f]{12}):revision:(?P<revision>[1-9][0-9]*)$",
    re.IGNORECASE,
)
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_CASE_STATES = frozenset({"PENDING", "APPROVED", "REJECTED", "CANCELLED", "EXPIRED"})


class EosOrganizationProposalOwnerError(RuntimeError):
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
class OrganizationResourcePeriod:
    start: datetime
    end: datetime
    states: tuple[str, ...]

    def projection(self) -> dict[str, Any]:
        return {
            "period_start": self.start.isoformat(timespec="microseconds"),
            "period_end": self.end.isoformat(timespec="microseconds"),
            "states": list(self.states),
        }


class SqlAlchemyEosOrganizationProposalQueryRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def submitted_cases(
        self,
        *,
        tenant_id: str,
        requester_ids: Sequence[str],
        period_start: datetime,
        period_end: datetime,
        maximum_scan: int,
    ) -> list[dict[str, Any]]:
        requesters = tuple(dict.fromkeys(str(item) for item in requester_ids))
        if not requesters or len(requesters) > 500:
            raise ValueError("requester_ids must contain 1..500 unique values")
        statement = (
            select(EOS_SCOPED_APPROVAL_CASE_TABLE)
            .where(
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.tenant_id == tenant_id,
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.purpose == "DOCUMENT_SIGNOFF",
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.requester_id.in_(requesters),
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.created_at >= period_start,
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.created_at < period_end,
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.subject_ref.like(
                    "mybee.business-proposal:%"
                ),
            )
            .order_by(
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.created_at.desc(),
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.case_id,
            )
            .limit(maximum_scan + 1)
        )
        try:
            with self._session_factory() as session:
                return [dict(row) for row in session.execute(statement).mappings()]
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def proposal_revisions(
        self,
        *,
        tenant_id: str,
        identities: Sequence[tuple[str, int]],
    ) -> dict[tuple[str, int], dict[str, Any]]:
        normalized = tuple(dict.fromkeys(identities))
        if not normalized or len(normalized) > 5000:
            raise ValueError("proposal identities must contain 1..5000 values")
        proposal_ids = tuple(dict.fromkeys(item[0] for item in normalized))
        statement = (
            select(
                EOS_BUSINESS_PROPOSAL_TABLE,
                EOS_BUSINESS_PROPOSAL_REVISION_TABLE,
            )
            .join(
                EOS_BUSINESS_PROPOSAL_REVISION_TABLE,
                and_(
                    EOS_BUSINESS_PROPOSAL_REVISION_TABLE.c.tenant_id
                    == EOS_BUSINESS_PROPOSAL_TABLE.c.tenant_id,
                    EOS_BUSINESS_PROPOSAL_REVISION_TABLE.c.proposal_id
                    == EOS_BUSINESS_PROPOSAL_TABLE.c.proposal_id,
                ),
            )
            .where(
                EOS_BUSINESS_PROPOSAL_TABLE.c.tenant_id == tenant_id,
                EOS_BUSINESS_PROPOSAL_TABLE.c.proposal_id.in_(proposal_ids),
            )
        )
        try:
            with self._session_factory() as session:
                rows = [dict(row) for row in session.execute(statement).mappings()]
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        expected = set(normalized)
        return {
            (str(row["proposal_id"]), int(row["revision_no"])): row
            for row in rows
            if (str(row["proposal_id"]), int(row["revision_no"])) in expected
        }


@dataclass
class EosOrganizationProposalOwnerService:
    repository: SqlAlchemyEosOrganizationProposalQueryRepository
    organization_scope: EosOrganizationScopeService
    cursor_codec: EosOrganizationResourceCursorCodec
    maximum_scan: int = 5000

    def list_proposals(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        resource_selector: Mapping[str, Any],
        organization_selector: Mapping[str, Any],
        limit: int,
        cursor: str | None,
        correlation_id: str,
    ) -> dict[str, Any]:
        tenant = _scoped("tenant_id", tenant_id)
        actor = _scoped("subject_id", subject_id)
        period = _resource_period(resource_selector)
        page_limit = _limit(limit)
        scope = self._resolve_scope(
            tenant_id=tenant,
            subject_id=actor,
            period=period,
            organization_selector=organization_selector,
            operation_id="BUSINESS.PROPOSAL.LIST",
        )
        authority_revision = self._admit_authority(scope["receipt"])
        selector_hash = _selector_hash(period, scope["receipt"])
        after = None
        if cursor is not None:
            after = self.cursor_codec.decode(
                cursor,
                tenant_id=tenant,
                subject_id=actor,
                resource_kind=_RESOURCE_KIND,
                selector_hash=selector_hash,
                authority_revision=authority_revision,
            )
        resources = self._admitted_resources(
            tenant_id=tenant,
            period=period,
            scope=scope,
        )
        if after is not None:
            resources = [
                item
                for item in resources
                if _order_key(item) > (-after[0].timestamp(), after[1])
            ]
        has_more = len(resources) > page_limit
        page = resources[:page_limit]
        next_cursor = None
        if has_more and page:
            last = page[-1]
            next_cursor = self.cursor_codec.encode(
                tenant_id=tenant,
                subject_id=actor,
                resource_kind=_RESOURCE_KIND,
                selector_hash=selector_hash,
                authority_revision=authority_revision,
                last_occurred_at=_aware(last["submitted_at"]),
                last_resource_key=str(last["proposal_no"]),
            )
        items = [_list_projection(item) for item in page]
        result = {
            "operation_id": "BUSINESS.PROPOSAL.LIST",
            "scope_mode": "LED_ORGANIZATION",
            "resource_period": period.projection(),
            "organization_scope": _scope_projection(scope["receipt"]),
            "items": items,
            "next_cursor": next_cursor,
            "authority": {
                "current_authorization_revision": authority_revision,
                "organization_scope_receipt_hash": scope["receipt"]["receipt_hash"],
                "fresh": True,
            },
        }
        return {
            "schema_version": ORGANIZATION_PROPOSAL_LIST_SCHEMA,
            **result,
            "query_hash": semantic_sha256_hash_ref(
                {
                    "tenant_id": tenant,
                    "subject_id": actor,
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

    def get_proposal(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        resource_selector: Mapping[str, Any],
        organization_selector: Mapping[str, Any],
        proposal_no: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        tenant = _scoped("tenant_id", tenant_id)
        actor = _scoped("subject_id", subject_id)
        number = _scoped("proposal_no", proposal_no)
        period = _resource_period(resource_selector)
        scope = self._resolve_scope(
            tenant_id=tenant,
            subject_id=actor,
            period=period,
            organization_selector=organization_selector,
            operation_id="BUSINESS.PROPOSAL.GET",
        )
        authority_revision = self._admit_authority(scope["receipt"])
        match = next(
            (
                item
                for item in self._admitted_resources(
                    tenant_id=tenant,
                    period=period,
                    scope=scope,
                )
                if item["proposal_no"] == number
            ),
            None,
        )
        if match is None:
            raise EosOrganizationProposalOwnerError(
                "ORGANIZATION_PROPOSAL_NOT_AUTHORIZED_OR_NOT_FOUND",
                "Proposal is not available in the admitted organization scope",
                status_code=404,
            )
        item = _detail_projection(match)
        result = {
            "operation_id": "BUSINESS.PROPOSAL.GET",
            "scope_mode": "LED_ORGANIZATION",
            "resource_period": period.projection(),
            "organization_scope": _scope_projection(scope["receipt"]),
            "item": item,
            "authority": {
                "current_authorization_revision": authority_revision,
                "organization_scope_receipt_hash": scope["receipt"]["receipt_hash"],
                "fresh": True,
            },
        }
        return {
            "schema_version": ORGANIZATION_PROPOSAL_GET_SCHEMA,
            **result,
            "query_hash": semantic_sha256_hash_ref(
                {
                    "tenant_id": tenant,
                    "subject_id": actor,
                    "proposal_no": number,
                    "selector_hash": _selector_hash(period, scope["receipt"]),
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

    def _resolve_scope(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        period: OrganizationResourcePeriod,
        organization_selector: Mapping[str, Any],
        operation_id: str,
    ) -> dict[str, Any]:
        if not isinstance(organization_selector, Mapping):
            raise _invalid("organization_scope is required")
        allowed = {
            "scope_mode",
            "organization_hint",
            "member_hint",
            "roster_time_mode",
            "as_of",
            "period_start",
            "period_end",
            "include_descendants",
        }
        if set(organization_selector) - allowed:
            raise _invalid("organization_scope contains unknown fields")
        if str(organization_selector.get("scope_mode") or "").upper() != (
            "LED_ORGANIZATION"
        ):
            raise _invalid("scope_mode must be LED_ORGANIZATION")
        mode = str(organization_selector.get("roster_time_mode") or "CURRENT").upper()
        options: dict[str, Any] = {
            "roster_time_mode": mode,
            "organization_hint": organization_selector.get("organization_hint"),
            "member_hint": organization_selector.get("member_hint"),
            "include_descendants": organization_selector.get(
                "include_descendants", True
            ),
        }
        if mode == "AS_OF":
            options["as_of"] = _aware(organization_selector.get("as_of"))
        elif mode == "DURING":
            options["period_start"] = _aware(
                organization_selector.get("period_start") or period.start
            )
            options["period_end"] = _aware(
                organization_selector.get("period_end") or period.end
            )
        elif mode != "CURRENT":
            raise _invalid("roster_time_mode is invalid")
        return self.organization_scope.resolve(
            tenant_id=tenant_id,
            actor_subject_id=subject_id,
            query_semantics={
                "operation_id": operation_id,
                "resource_period": period.projection(),
            },
            **options,
        )

    def _admit_authority(self, receipt: Mapping[str, Any]) -> str:
        source = self.organization_scope.observation_authorizer.authorization_source
        try:
            authority = source.effective_authorization(
                tenant_id=str(receipt["tenant_id"]),
                subject_id=str(receipt["actor_subject_id"]),
            )
        except AuthorizationSubjectDenied as exc:
            raise _denied("ORGANIZATION_PROPOSAL_SUBJECT_INACTIVE") from exc
        except Exception as exc:
            raise EosOrganizationProposalOwnerError(
                "ORGANIZATION_PROPOSAL_AUTHORITY_UNAVAILABLE",
                "OA proposal authority is unavailable",
                status_code=503,
                retryable=True,
            ) from exc
        try:
            revision = normalize_effective_authorization_revision(
                authority.get("revision_hash")
            )
        except (AttributeError, TypeError, ValueError) as exc:
            raise _denied("ORGANIZATION_PROPOSAL_AUTHORITY_INVALID") from exc
        scopes = authority.get("scopes")
        if (
            authority.get("active") is not True
            or authority.get("tenant_id") != receipt["tenant_id"]
            or authority.get("subject_id") != receipt["actor_subject_id"]
            or not isinstance(scopes, (list, tuple, set, frozenset))
            or ORGANIZATION_PROPOSAL_READ_SCOPE not in scopes
        ):
            raise _denied("ORGANIZATION_PROPOSAL_SCOPE_DENIED")
        if revision != receipt["oa_current_authority_hash"]:
            raise _denied("ORGANIZATION_PROPOSAL_AUTHORITY_CHANGED")
        return revision

    def _admitted_resources(
        self,
        *,
        tenant_id: str,
        period: OrganizationResourcePeriod,
        scope: Mapping[str, Any],
    ) -> list[dict[str, Any]]:
        authorized_subjects = scope["authorized_subjects"]
        subject_ids = tuple(
            dict.fromkeys(str(item["subject_id"]) for item in authorized_subjects)
        )
        if not subject_ids:
            return []
        cases = self.repository.submitted_cases(
            tenant_id=tenant_id,
            requester_ids=subject_ids,
            period_start=period.start,
            period_end=period.end,
            maximum_scan=self.maximum_scan,
        )
        if len(cases) > self.maximum_scan:
            raise EosOrganizationProposalOwnerError(
                "ORGANIZATION_PROPOSAL_SCAN_LIMIT_EXCEEDED",
                "Proposal query is too broad; narrow the period, organization, or member",
                status_code=422,
            )
        parsed = [(_case_identity(item), item) for item in cases]
        parsed = [(identity, item) for identity, item in parsed if identity is not None]
        if not parsed:
            return []
        revisions = self.repository.proposal_revisions(
            tenant_id=tenant_id,
            identities=[item[0] for item in parsed],
        )
        admitted: dict[str, dict[str, Any]] = {}
        for identity, case in parsed:
            proposal_id, revision_no = identity
            row = revisions.get(identity)
            if row is None or int(case["subject_revision"]) != revision_no:
                continue
            if not _submission_in_roster(
                requester_id=str(case["requester_id"]),
                submitted_at=_aware(case["created_at"]),
                authorized_subjects=authorized_subjects,
                roster_mode=str(scope["receipt"]["selector"]["roster_time_mode"]),
            ):
                continue
            state = _proposal_state(str(case["state"]))
            if state not in period.states:
                continue
            candidate = {
                **row,
                "proposal_id": proposal_id,
                "revision_no": revision_no,
                "state": state,
                "submitted_at": _aware(case["created_at"]),
                "decided_at": case.get("decided_at"),
                "submission_evidence_hash": semantic_sha256_hash_ref(
                    {
                        "case_hash": case["case_hash"],
                        "case_state": case["state"],
                        "subject_revision": case["subject_revision"],
                        "submitted_at": _aware(case["created_at"]).isoformat(
                            timespec="microseconds"
                        ),
                    }
                ),
            }
            current = admitted.get(proposal_id)
            if current is None or _order_key(candidate) < _order_key(current):
                admitted[proposal_id] = candidate
        return sorted(admitted.values(), key=_order_key)


def _resource_period(value: Mapping[str, Any]) -> OrganizationResourcePeriod:
    if not isinstance(value, Mapping) or set(value) - {
        "period_start",
        "period_end",
        "states",
    }:
        raise _invalid("resource_selector shape is invalid")
    start = _aware(value.get("period_start"))
    end = _aware(value.get("period_end"))
    if end <= start:
        raise _invalid("period_end must be later than period_start")
    raw_states = value.get("states") or sorted(BUSINESS_PROPOSAL_STATES)
    if not isinstance(raw_states, (list, tuple)) or not raw_states:
        raise _invalid("states must be a non-empty list")
    states = tuple(dict.fromkeys(str(item).strip().upper() for item in raw_states))
    if any(item not in BUSINESS_PROPOSAL_STATES for item in states):
        raise _invalid("states contains an unsupported proposal state")
    return OrganizationResourcePeriod(start=start, end=end, states=states)


def _case_identity(value: Mapping[str, Any]) -> tuple[str, int] | None:
    match = _SUBJECT_REF.fullmatch(str(value.get("subject_ref") or ""))
    if match is None:
        return None
    return match.group("proposal_id").lower(), int(match.group("revision"))


def _submission_in_roster(
    *,
    requester_id: str,
    submitted_at: datetime,
    authorized_subjects: Sequence[Mapping[str, Any]],
    roster_mode: str,
) -> bool:
    candidates = [
        item for item in authorized_subjects if item.get("subject_id") == requester_id
    ]
    if roster_mode == "CURRENT":
        return bool(candidates)
    for item in candidates:
        if "observation_time" in item:
            if submitted_at <= _aware(item["observation_time"]):
                return True
        elif (
            _aware(item["interval_start"])
            <= submitted_at
            < _aware(item["interval_end"])
        ):
            return True
    return False


def _proposal_state(case_state: str) -> str:
    return {
        "PENDING": "SUBMITTED",
        "APPROVED": "APPROVED",
        "REJECTED": "REJECTED",
        "CANCELLED": "WITHDRAWN",
        "EXPIRED": "WITHDRAWN",
    }[case_state]


def _order_key(item: Mapping[str, Any]) -> tuple[float, str]:
    return (-_aware(item["submitted_at"]).timestamp(), str(item["proposal_no"]))


def _list_projection(item: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "proposal_no": str(item["proposal_no"]),
        "revision_no": int(item["revision_no"]),
        "document_type": str(item["document_type"]),
        "title": str(item["title"]),
        "state": str(item["state"]),
        "project_codes": list(item["project_codes"]),
        "requested_amount": str(item["requested_amount"]),
        "currency": str(item["original_currency"]),
        "submitted_at": _aware(item["submitted_at"]).isoformat(timespec="microseconds"),
        "decided_at": (
            _aware(item["decided_at"]).isoformat(timespec="microseconds")
            if item.get("decided_at") is not None
            else None
        ),
        "submission_evidence_hash": item["submission_evidence_hash"],
    }


def _detail_projection(item: Mapping[str, Any]) -> dict[str, Any]:
    return {
        **_list_projection(item),
        "work_code": str(item["work_code"]),
        "content": "\n\n".join(
            value
            for value in (
                str(item["purpose"]).strip(),
                str(item["business_justification"]).strip(),
            )
            if value
        ),
        "transaction_type": str(item["transaction_type"]),
        "valid_from": _aware(item["valid_from"]).isoformat(timespec="microseconds"),
        "valid_until": (
            _aware(item["valid_until"]).isoformat(timespec="microseconds")
            if item.get("valid_until") is not None
            else None
        ),
        "attachment_count": len(item.get("attachment_manifest") or ()),
        "attachment_manifest_hash": str(item["attachment_manifest_hash"]),
        "content_hash": str(item["content_hash"]),
    }


def _selector_hash(
    period: OrganizationResourcePeriod, receipt: Mapping[str, Any]
) -> str:
    return semantic_sha256_hash_ref(
        {
            "resource_period": period.projection(),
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


def _aware(value: Any) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise _invalid("timestamp is invalid") from exc
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("timestamp must be timezone-aware")
    return value.astimezone(UTC)


def _scoped(name: str, value: Any) -> str:
    normalized = str(value or "").strip()
    if _SCOPED_ID.fullmatch(normalized) is None:
        raise _invalid(f"{name} is invalid")
    return normalized


def _limit(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 100:
        raise _invalid("limit must be between 1 and 100")
    return value


def _invalid(detail: str) -> EosOrganizationProposalOwnerError:
    return EosOrganizationProposalOwnerError(
        "ORGANIZATION_PROPOSAL_SELECTOR_INVALID",
        detail,
        status_code=422,
    )


def _denied(reason: str) -> EosOrganizationProposalOwnerError:
    return EosOrganizationProposalOwnerError(
        reason,
        "Current authority does not admit this organization-scoped proposal query",
        status_code=403,
    )


def _unavailable() -> EosOrganizationProposalOwnerError:
    return EosOrganizationProposalOwnerError(
        "ORGANIZATION_PROPOSAL_QUERY_UNAVAILABLE",
        "Organization-scoped proposal query is unavailable",
        status_code=503,
        retryable=True,
    )


__all__ = [
    "ORGANIZATION_PROPOSAL_GET_SCHEMA",
    "ORGANIZATION_PROPOSAL_LIST_SCHEMA",
    "ORGANIZATION_PROPOSAL_READ_SCOPE",
    "EosOrganizationProposalOwnerError",
    "EosOrganizationProposalOwnerService",
    "OrganizationResourcePeriod",
    "SqlAlchemyEosOrganizationProposalQueryRepository",
]
