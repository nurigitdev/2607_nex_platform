from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .accounts import EOS_ACCOUNT_TABLE
from .authorization import AuthorizationSubjectDenied
from .journals import EOS_JOURNAL_HEADER_TABLE
from .organization_historical_authorization import (
    normalize_effective_authorization_revision,
)
from .organization_resource_cursor import EosOrganizationResourceCursorCodec
from .organization_result_projection import organization_result_projection_hash
from .organization_scope import EosOrganizationScopeService
from .scoped_approvals import EOS_SCOPED_APPROVAL_CASE_TABLE
from .voucher_candidates import (
    EOS_VOUCHER_CANDIDATE_LINE_TABLE,
    EOS_VOUCHER_CANDIDATE_REVISION_TABLE,
    EOS_VOUCHER_CANDIDATE_TABLE,
)

ORGANIZATION_VOUCHER_LIST_SCHEMA = "eos.organization-voucher-list.v1"
ORGANIZATION_VOUCHER_GET_SCHEMA = "eos.organization-voucher-get.v1"
ORGANIZATION_VOUCHER_READ_SCOPE = "finance:voucher:read"
ORGANIZATION_VOUCHER_STATES = frozenset(
    {
        "SUBMITTED",
        "APPROVED",
        "RETURNED_FOR_CORRECTION",
        "POSTED",
        "WITHDRAWN",
    }
)

_RESOURCE_KIND = "VOUCHER"
_SUBJECT_REF = re.compile(
    r"^eos\.voucher-candidate:"
    r"(?P<candidate_id>[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-"
    r"[89ab][0-9a-f]{3}-[0-9a-f]{12})$",
    re.IGNORECASE,
)
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")


class EosOrganizationVoucherOwnerError(RuntimeError):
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
class OrganizationVoucherPeriod:
    start: datetime
    end: datetime
    states: tuple[str, ...]

    def projection(self) -> dict[str, Any]:
        return {
            "period_start": self.start.isoformat(timespec="microseconds"),
            "period_end": self.end.isoformat(timespec="microseconds"),
            "states": list(self.states),
        }


class SqlAlchemyEosOrganizationVoucherQueryRepository:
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
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.purpose == "ACCOUNTING_POSTING",
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.requester_id.in_(requesters),
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.created_at >= period_start,
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.created_at < period_end,
                EOS_SCOPED_APPROVAL_CASE_TABLE.c.subject_ref.like(
                    "eos.voucher-candidate:%"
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

    def voucher_revisions(
        self,
        *,
        tenant_id: str,
        identities: Sequence[tuple[str, int]],
    ) -> dict[tuple[str, int], dict[str, Any]]:
        normalized = tuple(dict.fromkeys(identities))
        if not normalized or len(normalized) > 5000:
            raise ValueError("voucher identities must contain 1..5000 values")
        candidate_ids = tuple(dict.fromkeys(item[0] for item in normalized))
        statement = (
            select(
                EOS_VOUCHER_CANDIDATE_TABLE.c.candidate_id,
                EOS_VOUCHER_CANDIDATE_TABLE.c.voucher_no,
                EOS_VOUCHER_CANDIDATE_TABLE.c.company_id,
                EOS_VOUCHER_CANDIDATE_TABLE.c.project_code,
                EOS_VOUCHER_CANDIDATE_TABLE.c.preparer_subject_id,
                EOS_VOUCHER_CANDIDATE_TABLE.c.transaction_currency,
                EOS_VOUCHER_CANDIDATE_TABLE.c.recognition_date,
                EOS_VOUCHER_CANDIDATE_TABLE.c.state.label("candidate_state"),
                EOS_VOUCHER_CANDIDATE_TABLE.c.current_revision_no,
                EOS_VOUCHER_CANDIDATE_TABLE.c.document_envelope_id,
                EOS_VOUCHER_CANDIDATE_TABLE.c.spend_execution_id,
                EOS_VOUCHER_CANDIDATE_TABLE.c.evidence_set_hash.label(
                    "candidate_evidence_set_hash"
                ),
                EOS_VOUCHER_CANDIDATE_REVISION_TABLE.c.revision_no,
                EOS_VOUCHER_CANDIDATE_REVISION_TABLE.c.revision_id,
                EOS_VOUCHER_CANDIDATE_REVISION_TABLE.c.candidate_hash,
                EOS_VOUCHER_CANDIDATE_REVISION_TABLE.c.source_evidence_hash,
                EOS_VOUCHER_CANDIDATE_REVISION_TABLE.c.approved_document_hash,
                EOS_VOUCHER_CANDIDATE_REVISION_TABLE.c.attachment_manifest_hash,
                EOS_VOUCHER_CANDIDATE_REVISION_TABLE.c.evidence_set_hash.label(
                    "revision_evidence_set_hash"
                ),
                EOS_VOUCHER_CANDIDATE_REVISION_TABLE.c.created_at.label(
                    "revision_created_at"
                ),
            )
            .join(
                EOS_VOUCHER_CANDIDATE_REVISION_TABLE,
                and_(
                    EOS_VOUCHER_CANDIDATE_REVISION_TABLE.c.tenant_id
                    == EOS_VOUCHER_CANDIDATE_TABLE.c.tenant_id,
                    EOS_VOUCHER_CANDIDATE_REVISION_TABLE.c.candidate_id
                    == EOS_VOUCHER_CANDIDATE_TABLE.c.candidate_id,
                ),
            )
            .where(
                EOS_VOUCHER_CANDIDATE_TABLE.c.tenant_id == tenant_id,
                EOS_VOUCHER_CANDIDATE_TABLE.c.candidate_id.in_(candidate_ids),
            )
        )
        try:
            with self._session_factory() as session:
                rows = [dict(row) for row in session.execute(statement).mappings()]
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        expected = set(normalized)
        return {
            (str(row["candidate_id"]), int(row["revision_no"])): row
            for row in rows
            if (str(row["candidate_id"]), int(row["revision_no"])) in expected
        }

    def voucher_lines(
        self,
        *,
        tenant_id: str,
        identities: Sequence[tuple[str, int]],
    ) -> dict[tuple[str, int], list[dict[str, Any]]]:
        normalized = tuple(dict.fromkeys(identities))
        if not normalized or len(normalized) > 5000:
            raise ValueError("voucher identities must contain 1..5000 values")
        candidate_ids = tuple(dict.fromkeys(item[0] for item in normalized))
        statement = (
            select(
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.candidate_id,
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.revision_no,
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.line_no,
                EOS_ACCOUNT_TABLE.c.account_code,
                EOS_ACCOUNT_TABLE.c.name.label("account_name"),
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.project_code,
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.debit_original,
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.credit_original,
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.original_currency,
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.description,
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.evidence_hash,
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.budget_commitment_id,
            )
            .join(
                EOS_ACCOUNT_TABLE,
                and_(
                    EOS_ACCOUNT_TABLE.c.tenant_id
                    == EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.tenant_id,
                    EOS_ACCOUNT_TABLE.c.account_id
                    == EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.account_id,
                ),
            )
            .where(
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.tenant_id == tenant_id,
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.candidate_id.in_(candidate_ids),
            )
            .order_by(
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.candidate_id,
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.revision_no,
                EOS_VOUCHER_CANDIDATE_LINE_TABLE.c.line_no,
            )
        )
        try:
            with self._session_factory() as session:
                rows = [dict(row) for row in session.execute(statement).mappings()]
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        expected = set(normalized)
        result: dict[tuple[str, int], list[dict[str, Any]]] = {}
        for row in rows:
            identity = (str(row["candidate_id"]), int(row["revision_no"]))
            if identity in expected:
                result.setdefault(identity, []).append(row)
        return result

    def posted_journals(
        self,
        *,
        tenant_id: str,
        identities: Sequence[tuple[str, int]],
    ) -> dict[tuple[str, int], dict[str, Any]]:
        normalized = tuple(dict.fromkeys(identities))
        if not normalized or len(normalized) > 5000:
            raise ValueError("voucher identities must contain 1..5000 values")
        candidate_ids = tuple(dict.fromkeys(item[0] for item in normalized))
        statement = select(
            EOS_JOURNAL_HEADER_TABLE.c.candidate_id,
            EOS_JOURNAL_HEADER_TABLE.c.candidate_revision,
            EOS_JOURNAL_HEADER_TABLE.c.journal_no,
            EOS_JOURNAL_HEADER_TABLE.c.posting_date,
            EOS_JOURNAL_HEADER_TABLE.c.functional_currency,
            EOS_JOURNAL_HEADER_TABLE.c.total_debit_functional,
            EOS_JOURNAL_HEADER_TABLE.c.total_credit_functional,
            EOS_JOURNAL_HEADER_TABLE.c.line_count,
            EOS_JOURNAL_HEADER_TABLE.c.journal_hash,
            EOS_JOURNAL_HEADER_TABLE.c.posted_at,
        ).where(
            EOS_JOURNAL_HEADER_TABLE.c.tenant_id == tenant_id,
            EOS_JOURNAL_HEADER_TABLE.c.candidate_id.in_(candidate_ids),
        )
        try:
            with self._session_factory() as session:
                rows = [dict(row) for row in session.execute(statement).mappings()]
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        expected = set(normalized)
        return {
            (str(row["candidate_id"]), int(row["candidate_revision"])): row
            for row in rows
            if (str(row["candidate_id"]), int(row["candidate_revision"])) in expected
        }


@dataclass
class EosOrganizationVoucherOwnerService:
    repository: SqlAlchemyEosOrganizationVoucherQueryRepository
    organization_scope: EosOrganizationScopeService
    cursor_codec: EosOrganizationResourceCursorCodec
    maximum_scan: int = 5000

    def list_vouchers(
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
            operation_id="FINANCE.VOUCHER.LIST",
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
                last_resource_key=str(last["voucher_no"]),
            )
        result = {
            "operation_id": "FINANCE.VOUCHER.LIST",
            "scope_mode": "LED_ORGANIZATION",
            "resource_period": period.projection(),
            "organization_scope": _scope_projection(scope["receipt"]),
            "items": [_list_projection(item) for item in page],
            "next_cursor": next_cursor,
            "authority": {
                "current_authorization_revision": authority_revision,
                "organization_scope_receipt_hash": scope["receipt"]["receipt_hash"],
                "fresh": True,
            },
        }
        return {
            "schema_version": ORGANIZATION_VOUCHER_LIST_SCHEMA,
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

    def get_voucher(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        resource_selector: Mapping[str, Any],
        organization_selector: Mapping[str, Any],
        voucher_no: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        tenant = _scoped("tenant_id", tenant_id)
        actor = _scoped("subject_id", subject_id)
        number = _scoped("voucher_no", voucher_no)
        period = _resource_period(resource_selector)
        scope = self._resolve_scope(
            tenant_id=tenant,
            subject_id=actor,
            period=period,
            organization_selector=organization_selector,
            operation_id="FINANCE.VOUCHER.GET",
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
                if item["voucher_no"] == number
            ),
            None,
        )
        if match is None:
            raise EosOrganizationVoucherOwnerError(
                "ORGANIZATION_VOUCHER_NOT_AUTHORIZED_OR_NOT_FOUND",
                "Voucher is not available in the admitted organization scope",
                status_code=404,
            )
        result = {
            "operation_id": "FINANCE.VOUCHER.GET",
            "scope_mode": "LED_ORGANIZATION",
            "resource_period": period.projection(),
            "organization_scope": _scope_projection(scope["receipt"]),
            "item": _detail_projection(match),
            "authority": {
                "current_authorization_revision": authority_revision,
                "organization_scope_receipt_hash": scope["receipt"]["receipt_hash"],
                "fresh": True,
            },
        }
        return {
            "schema_version": ORGANIZATION_VOUCHER_GET_SCHEMA,
            **result,
            "query_hash": semantic_sha256_hash_ref(
                {
                    "tenant_id": tenant,
                    "subject_id": actor,
                    "voucher_no": number,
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
        period: OrganizationVoucherPeriod,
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
            raise _denied("ORGANIZATION_VOUCHER_SUBJECT_INACTIVE") from exc
        except Exception as exc:
            raise EosOrganizationVoucherOwnerError(
                "ORGANIZATION_VOUCHER_AUTHORITY_UNAVAILABLE",
                "OA voucher authority is unavailable",
                status_code=503,
                retryable=True,
            ) from exc
        try:
            revision = normalize_effective_authorization_revision(
                authority.get("revision_hash")
            )
        except (AttributeError, TypeError, ValueError) as exc:
            raise _denied("ORGANIZATION_VOUCHER_AUTHORITY_INVALID") from exc
        scopes = authority.get("scopes")
        if (
            authority.get("active") is not True
            or authority.get("tenant_id") != receipt["tenant_id"]
            or authority.get("subject_id") != receipt["actor_subject_id"]
            or not isinstance(scopes, (list, tuple, set, frozenset))
            or ORGANIZATION_VOUCHER_READ_SCOPE not in scopes
        ):
            raise _denied("ORGANIZATION_VOUCHER_SCOPE_DENIED")
        if revision != receipt["oa_current_authority_hash"]:
            raise _denied("ORGANIZATION_VOUCHER_AUTHORITY_CHANGED")
        return revision

    def _admitted_resources(
        self,
        *,
        tenant_id: str,
        period: OrganizationVoucherPeriod,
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
            raise EosOrganizationVoucherOwnerError(
                "ORGANIZATION_VOUCHER_SCAN_LIMIT_EXCEEDED",
                "Voucher query is too broad; narrow the period, organization, or member",
                status_code=422,
            )
        parsed = [(_case_identity(item), item) for item in cases]
        parsed = [(identity, item) for identity, item in parsed if identity is not None]
        if not parsed:
            return []
        identities = [item[0] for item in parsed]
        revisions = self.repository.voucher_revisions(
            tenant_id=tenant_id,
            identities=identities,
        )
        lines = self.repository.voucher_lines(
            tenant_id=tenant_id,
            identities=identities,
        )
        journals = self.repository.posted_journals(
            tenant_id=tenant_id,
            identities=identities,
        )
        admitted: dict[str, dict[str, Any]] = {}
        for identity, case in parsed:
            candidate_id, revision_no = identity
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
            voucher_no = str(row.get("voucher_no") or "").strip()
            if not voucher_no:
                continue
            journal = journals.get(identity)
            state = _voucher_state(str(case["state"]), journal)
            if state not in period.states:
                continue
            voucher_lines = lines.get(identity, [])
            candidate = {
                **row,
                "candidate_id": candidate_id,
                "revision_no": revision_no,
                "state": state,
                "preparer_subject_id": str(case["requester_id"]),
                "submitted_at": _aware(case["created_at"]),
                "decided_at": case.get("decided_at"),
                "lines": voucher_lines,
                "journal": journal,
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
            current = admitted.get(candidate_id)
            if current is None or _order_key(candidate) < _order_key(current):
                admitted[candidate_id] = candidate
        return sorted(admitted.values(), key=_order_key)


def _resource_period(value: Mapping[str, Any]) -> OrganizationVoucherPeriod:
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
    raw_states = (
        value["states"] if "states" in value else sorted(ORGANIZATION_VOUCHER_STATES)
    )
    if not isinstance(raw_states, (list, tuple)) or not raw_states:
        raise _invalid("states must be a non-empty list")
    states = tuple(dict.fromkeys(str(item).strip().upper() for item in raw_states))
    if any(item not in ORGANIZATION_VOUCHER_STATES for item in states):
        raise _invalid("states contains an unsupported voucher state")
    return OrganizationVoucherPeriod(start=start, end=end, states=states)


def _case_identity(value: Mapping[str, Any]) -> tuple[str, int] | None:
    match = _SUBJECT_REF.fullmatch(str(value.get("subject_ref") or ""))
    if match is None:
        return None
    revision = value.get("subject_revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        return None
    return match.group("candidate_id").lower(), revision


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


def _voucher_state(case_state: str, journal: Mapping[str, Any] | None) -> str:
    if journal is not None:
        return "POSTED"
    return {
        "PENDING": "SUBMITTED",
        "APPROVED": "APPROVED",
        "REJECTED": "RETURNED_FOR_CORRECTION",
        "CANCELLED": "WITHDRAWN",
        "EXPIRED": "WITHDRAWN",
    }[case_state]


def _order_key(item: Mapping[str, Any]) -> tuple[float, str]:
    return (-_aware(item["submitted_at"]).timestamp(), str(item["voucher_no"]))


def _list_projection(item: Mapping[str, Any]) -> dict[str, Any]:
    lines = item.get("lines") or ()
    debit = sum((Decimal(str(line["debit_original"])) for line in lines), Decimal(0))
    credit = sum((Decimal(str(line["credit_original"])) for line in lines), Decimal(0))
    journal = item.get("journal")
    return {
        "voucher_no": str(item["voucher_no"]),
        "revision_no": int(item["revision_no"]),
        "state": str(item["state"]),
        "preparer_subject_id": str(item["preparer_subject_id"]),
        "project_code": str(item["project_code"]),
        "recognition_date": item["recognition_date"].isoformat(),
        "currency": str(item["transaction_currency"]),
        "total_debit": format(debit, ".4f"),
        "total_credit": format(credit, ".4f"),
        "submitted_at": _aware(item["submitted_at"]).isoformat(timespec="microseconds"),
        "decided_at": (
            _aware(item["decided_at"]).isoformat(timespec="microseconds")
            if item.get("decided_at") is not None
            else None
        ),
        "journal": (
            {
                "journal_no": str(journal["journal_no"]),
                "posting_date": journal["posting_date"].isoformat(),
                "posted_at": _aware(journal["posted_at"]).isoformat(
                    timespec="microseconds"
                ),
            }
            if journal is not None
            else None
        ),
        "submission_evidence_hash": str(item["submission_evidence_hash"]),
    }


def _detail_projection(item: Mapping[str, Any]) -> dict[str, Any]:
    journal = item.get("journal")
    return {
        **_list_projection(item),
        "candidate_hash": str(item["candidate_hash"]),
        "source_evidence_hash": str(item["source_evidence_hash"]),
        "approved_document_hash": str(item["approved_document_hash"]),
        "attachment_manifest_hash": str(item["attachment_manifest_hash"]),
        "evidence_set_hash": item.get("revision_evidence_set_hash")
        or item.get("candidate_evidence_set_hash"),
        "lines": [
            {
                "line_no": int(line["line_no"]),
                "account_code": str(line["account_code"]),
                "account_name": str(line["account_name"]),
                "project_code": str(line["project_code"]),
                "debit": format(Decimal(str(line["debit_original"])), ".4f"),
                "credit": format(Decimal(str(line["credit_original"])), ".4f"),
                "currency": str(line["original_currency"]),
                "description": line.get("description"),
                "evidence_hash": str(line["evidence_hash"]),
                "budget_committed": line.get("budget_commitment_id") is not None,
            }
            for line in item.get("lines") or ()
        ],
        "journal_lineage": (
            {
                "journal_no": str(journal["journal_no"]),
                "journal_hash": str(journal["journal_hash"]),
                "line_count": int(journal["line_count"]),
                "functional_currency": str(journal["functional_currency"]),
                "total_debit": format(
                    Decimal(str(journal["total_debit_functional"])), ".4f"
                ),
                "total_credit": format(
                    Decimal(str(journal["total_credit_functional"])), ".4f"
                ),
            }
            if journal is not None
            else None
        ),
    }


def _selector_hash(
    period: OrganizationVoucherPeriod, receipt: Mapping[str, Any]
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


def _invalid(detail: str) -> EosOrganizationVoucherOwnerError:
    return EosOrganizationVoucherOwnerError(
        "ORGANIZATION_VOUCHER_SELECTOR_INVALID",
        detail,
        status_code=422,
    )


def _denied(reason: str) -> EosOrganizationVoucherOwnerError:
    return EosOrganizationVoucherOwnerError(
        reason,
        "Current authority does not admit this organization-scoped Voucher query",
        status_code=403,
    )


def _unavailable() -> EosOrganizationVoucherOwnerError:
    return EosOrganizationVoucherOwnerError(
        "ORGANIZATION_VOUCHER_QUERY_UNAVAILABLE",
        "Organization-scoped Voucher query is unavailable",
        status_code=503,
        retryable=True,
    )


__all__ = [
    "ORGANIZATION_VOUCHER_GET_SCHEMA",
    "ORGANIZATION_VOUCHER_LIST_SCHEMA",
    "ORGANIZATION_VOUCHER_READ_SCOPE",
    "ORGANIZATION_VOUCHER_STATES",
    "EosOrganizationVoucherOwnerError",
    "EosOrganizationVoucherOwnerService",
    "OrganizationVoucherPeriod",
    "SqlAlchemyEosOrganizationVoucherQueryRepository",
]
