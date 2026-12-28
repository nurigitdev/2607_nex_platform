from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from .authorization import AuthorizationSource, AuthorizationSubjectDenied
from .organization import SqlAlchemyEosOrganizationRepository
from .organization_history import SqlAlchemyEosOrganizationHistoryRepository

ORGANIZATION_HISTORY_READ_SCOPE = "tenant:organization:read"
ORGANIZATION_OBSERVATION_RECEIPT_SCHEMA = (
    "eos.organization-observation-receipt.v1"
)
ORGANIZATION_INTERVAL_OBSERVATION_RECEIPT_SCHEMA = (
    "eos.organization-interval-observation-receipt.v1"
)
_HASH = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")


def normalize_effective_authorization_revision(value: object) -> str:
    """Normalize OA's legacy bare digest and canonical hash reference."""
    if not isinstance(value, str) or _HASH.fullmatch(value) is None:
        raise ValueError("authorization revision must be a SHA-256 digest")
    return value if value.startswith("sha256:") else f"sha256:{value}"


class EosOrganizationObservationAuthorizationError(RuntimeError):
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
class EosOrganizationObservationAuthorizationService:
    authorization_source: AuthorizationSource
    organization: SqlAlchemyEosOrganizationRepository
    history: SqlAlchemyEosOrganizationHistoryRepository
    required_scope: str = ORGANIZATION_HISTORY_READ_SCOPE
    ttl_seconds: int = 60
    clock: Any = field(default_factory=lambda: lambda: datetime.now(UTC))

    def authorize_and_resolve(
        self,
        *,
        tenant_id: str,
        actor_subject_id: str,
        observation_time: datetime,
        query_semantics: Mapping[str, Any],
        include_descendants: bool = True,
        membership_kinds: tuple[str, ...] = ("PRIMARY", "SECONDARY"),
        roster_limit: int = 100,
        roster_cursor: str | None = None,
        organization_hint: str | None = None,
    ) -> dict[str, Any]:
        now = self._now()
        authority = self._current_authority(
            tenant_id=tenant_id,
            subject_id=actor_subject_id,
        )
        leadership = self._current_leadership(
            tenant_id=tenant_id,
            subject_id=actor_subject_id,
            effective_at=now,
            organization_hint=organization_hint,
        )
        evidence = self.history.resolve_observation(
            tenant_id=tenant_id,
            root_org_unit_id=str(leadership["org_unit_id"]),
            observation_time=observation_time,
            include_descendants=include_descendants,
            membership_kinds=membership_kinds,
            roster_limit=roster_limit,
            roster_cursor=roster_cursor,
        )
        query_body = {
            "tenant_id": tenant_id,
            "actor_subject_id": actor_subject_id,
            "observation_time": evidence["observation_time"],
            "root_org_unit_id": str(leadership["org_unit_id"]),
            "query_semantics": dict(query_semantics),
        }
        query_digest = semantic_sha256_hash_ref(query_body)
        graph_digest = semantic_sha256_hash_ref(
            {
                "root": evidence["root"],
                "ancestors": evidence["ancestors"],
                "subtree_units": evidence["subtree_units"],
            }
        )
        roster_digest = semantic_sha256_hash_ref(
            [
                {
                    "org_unit_id": item["org_unit_id"],
                    "principal_ref_type": item["principal_ref_type"],
                    "principal_id": item["principal_id"],
                    "membership_kind": item["membership_kind"],
                    "source_version": item["source_version"],
                }
                for item in evidence["roster"]
            ]
        )
        receipt_body = {
            "schema_version": ORGANIZATION_OBSERVATION_RECEIPT_SCHEMA,
            "tenant_id": tenant_id,
            "actor_subject_id": actor_subject_id,
            "authorization_time": now.isoformat(timespec="microseconds"),
            "observation_time": evidence["observation_time"],
            "scope_kind": "CURRENT_LEADERSHIP_SUBTREE",
            "current_leadership_position_type": leadership["position_type"],
            "current_leadership_assignment_ref": str(
                leadership["position_assignment_id"]
            ),
            "current_leadership_assignment_version": int(
                leadership["position_assignment_version"]
            ),
            "root_org_unit_id": str(leadership["org_unit_id"]),
            "root_org_unit_code": str(leadership["org_unit_code"]),
            "oa_current_authority_hash": authority["authority_hash"],
            "organization_graph_digest": graph_digest,
            "roster_digest": roster_digest,
            "roster_count": len(evidence["roster"]),
            "history_completeness": evidence["history_completeness"],
            "query_digest": query_digest,
            "issued_at": now.isoformat(timespec="microseconds"),
            "expires_at": (now + timedelta(seconds=self.ttl_seconds)).isoformat(
                timespec="microseconds"
            ),
            "bearer_grant": False,
            "write_allowed": False,
        }
        receipt = {
            **receipt_body,
            "receipt_hash": semantic_sha256_hash_ref(receipt_body),
        }
        return {"receipt": receipt, "evidence": evidence}

    def authorize_and_resolve_interval(
        self,
        *,
        tenant_id: str,
        actor_subject_id: str,
        period_start: datetime,
        period_end: datetime,
        query_semantics: Mapping[str, Any],
        include_descendants: bool = True,
        membership_kinds: tuple[str, ...] = ("PRIMARY", "SECONDARY"),
        roster_limit: int = 100,
        roster_cursor: str | None = None,
        organization_hint: str | None = None,
    ) -> dict[str, Any]:
        now = self._now()
        authority = self._current_authority(
            tenant_id=tenant_id,
            subject_id=actor_subject_id,
        )
        leadership = self._current_leadership(
            tenant_id=tenant_id,
            subject_id=actor_subject_id,
            effective_at=now,
            organization_hint=organization_hint,
        )
        evidence = self.history.resolve_interval_observation(
            tenant_id=tenant_id,
            root_org_unit_id=str(leadership["org_unit_id"]),
            period_start=period_start,
            period_end=period_end,
            include_descendants=include_descendants,
            membership_kinds=membership_kinds,
            roster_limit=roster_limit,
            roster_cursor=roster_cursor,
        )
        query_body = {
            "tenant_id": tenant_id,
            "actor_subject_id": actor_subject_id,
            "period_start": evidence["period_start"],
            "period_end": evidence["period_end"],
            "root_org_unit_id": str(leadership["org_unit_id"]),
            "query_semantics": dict(query_semantics),
        }
        query_digest = semantic_sha256_hash_ref(query_body)
        roster_digest = semantic_sha256_hash_ref(
            [
                {
                    "org_unit_id": item["org_unit_id"],
                    "principal_ref_type": item["principal_ref_type"],
                    "principal_id": item["principal_id"],
                    "membership_kind": item["membership_kind"],
                    "source_version": item["source_version"],
                    "interval_start": item["interval_start"],
                    "interval_end": item["interval_end"],
                    "organization_graph_digest": item[
                        "organization_graph_digest"
                    ],
                }
                for item in evidence["roster_intervals"]
            ]
        )
        receipt_body = {
            "schema_version": ORGANIZATION_INTERVAL_OBSERVATION_RECEIPT_SCHEMA,
            "tenant_id": tenant_id,
            "actor_subject_id": actor_subject_id,
            "authorization_time": now.isoformat(timespec="microseconds"),
            "period_start": evidence["period_start"],
            "period_end": evidence["period_end"],
            "scope_kind": "CURRENT_LEADERSHIP_SUBTREE_INTERVAL",
            "current_leadership_position_type": leadership["position_type"],
            "current_leadership_assignment_ref": str(
                leadership["position_assignment_id"]
            ),
            "current_leadership_assignment_version": int(
                leadership["position_assignment_version"]
            ),
            "root_org_unit_id": str(leadership["org_unit_id"]),
            "root_org_unit_code": str(leadership["org_unit_code"]),
            "oa_current_authority_hash": authority["authority_hash"],
            "organization_graph_digests": evidence["organization_graph_digests"],
            "roster_digest": roster_digest,
            "roster_interval_count": len(evidence["roster_intervals"]),
            "history_completeness": evidence["history_completeness"],
            "query_digest": query_digest,
            "issued_at": now.isoformat(timespec="microseconds"),
            "expires_at": (now + timedelta(seconds=self.ttl_seconds)).isoformat(
                timespec="microseconds"
            ),
            "bearer_grant": False,
            "write_allowed": False,
        }
        receipt = {
            **receipt_body,
            "receipt_hash": semantic_sha256_hash_ref(receipt_body),
        }
        return {"receipt": receipt, "evidence": evidence}

    def resolve_current_scope(
        self, *, tenant_id, actor_subject_id, organization_hint=None
    ):
        now = self._now()
        authority = self._current_authority(
            tenant_id=tenant_id, subject_id=actor_subject_id
        )
        leadership = self._current_leadership(
            tenant_id=tenant_id,
            subject_id=actor_subject_id,
            effective_at=now,
            organization_hint=organization_hint,
        )
        return {
            "root_org_unit_id": str(leadership["org_unit_id"]),
            "current_leadership_assignment_ref": str(
                leadership["position_assignment_id"]
            ),
            "current_leadership_assignment_version": int(
                leadership["position_assignment_version"]
            ),
            "oa_current_authority_hash": authority["authority_hash"],
        }

    def consume_receipt(
        self,
        receipt: Mapping[str, Any],
        *,
        expected_query_digest: str,
    ) -> dict[str, Any]:
        admitted = dict(receipt)
        receipt_hash = admitted.pop("receipt_hash", None)
        if (
            admitted.get("schema_version")
            not in {
                ORGANIZATION_OBSERVATION_RECEIPT_SCHEMA,
                ORGANIZATION_INTERVAL_OBSERVATION_RECEIPT_SCHEMA,
            }
            or admitted.get("bearer_grant") is not False
            or admitted.get("write_allowed") is not False
            or admitted.get("query_digest") != expected_query_digest
            or receipt_hash != semantic_sha256_hash_ref(admitted)
        ):
            raise _denied("ORGANIZATION_OBSERVATION_RECEIPT_INVALID")
        now = self._now()
        expires_at = _timestamp(admitted.get("expires_at"))
        if expires_at <= now:
            raise _denied("ORGANIZATION_OBSERVATION_RECEIPT_EXPIRED")
        authority = self._current_authority(
            tenant_id=str(admitted["tenant_id"]),
            subject_id=str(admitted["actor_subject_id"]),
        )
        if authority["authority_hash"] != admitted["oa_current_authority_hash"]:
            raise _denied("ORGANIZATION_OBSERVATION_AUTHORITY_CHANGED")
        leadership = self._current_leadership(
            tenant_id=str(admitted["tenant_id"]),
            subject_id=str(admitted["actor_subject_id"]),
            effective_at=now,
            root_org_unit_id=str(admitted["root_org_unit_id"]),
        )
        if (
            str(leadership["position_assignment_id"])
            != admitted["current_leadership_assignment_ref"]
            or int(leadership["position_assignment_version"])
            != admitted["current_leadership_assignment_version"]
            or str(leadership["org_unit_id"]) != admitted["root_org_unit_id"]
        ):
            raise _denied("ORGANIZATION_OBSERVATION_LEADERSHIP_CHANGED")
        return {**admitted, "receipt_hash": receipt_hash}

    def _current_authority(
        self, *, tenant_id: str, subject_id: str
    ) -> dict[str, str]:
        try:
            value = self.authorization_source.effective_authorization(
                tenant_id=tenant_id,
                subject_id=subject_id,
            )
        except AuthorizationSubjectDenied as exc:
            raise _denied("ORGANIZATION_OBSERVATION_SUBJECT_INACTIVE") from exc
        except Exception as exc:
            raise EosOrganizationObservationAuthorizationError(
                "ORGANIZATION_OBSERVATION_AUTHORITY_UNAVAILABLE",
                "OA current authorization is unavailable",
                status_code=503,
                retryable=True,
            ) from exc
        scopes = value.get("scopes") if isinstance(value, Mapping) else None
        revision = value.get("revision_hash") if isinstance(value, Mapping) else None
        if (
            not isinstance(value, Mapping)
            or value.get("active") is not True
            or value.get("tenant_id") != tenant_id
            or value.get("subject_id") != subject_id
            or not isinstance(scopes, (list, tuple, set, frozenset))
            or self.required_scope not in scopes
            or not isinstance(revision, str)
            or _HASH.fullmatch(revision) is None
        ):
            raise _denied("ORGANIZATION_OBSERVATION_CURRENT_SCOPE_DENIED")
        return {"authority_hash": normalize_effective_authorization_revision(revision)}

    def _current_leadership(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        effective_at: datetime,
        organization_hint: str | None = None,
        root_org_unit_id: str | None = None,
    ) -> Mapping[str, Any]:
        assignments = self.organization.resolve_active_leadership_assignments(
            tenant_id=tenant_id,
            subject_id=subject_id,
            effective_at=effective_at,
        )
        if not assignments:
            raise _denied("ORGANIZATION_OBSERVATION_CURRENT_LEADERSHIP_MISSING")
        if root_org_unit_id is not None:
            assignments = [
                item
                for item in assignments
                if str(item["org_unit_id"]) == str(root_org_unit_id)
            ]
        elif organization_hint is not None:
            hint = str(organization_hint).strip().casefold()
            assignments = [
                item
                for item in assignments
                if hint
                in {
                    str(item["org_unit_code"]).casefold(),
                    str(item["org_unit_name"]).casefold(),
                }
            ]
        if not assignments:
            raise _denied("ORGANIZATION_OBSERVATION_CURRENT_LEADERSHIP_MISSING")
        if len(assignments) != 1:
            choices = ", ".join(
                sorted(
                    f"{item['org_unit_code']}:{item['org_unit_name']}"
                    for item in assignments
                )
            )
            raise EosOrganizationObservationAuthorizationError(
                "ORGANIZATION_OBSERVATION_CURRENT_LEADERSHIP_AMBIGUOUS",
                "Current leadership resolves to more than one organization scope: "
                + choices,
                status_code=409,
            )
        return assignments[0]

    def _now(self) -> datetime:
        value = self.clock()
        if not isinstance(value, datetime) or value.tzinfo is None:
            raise EosOrganizationObservationAuthorizationError(
                "ORGANIZATION_OBSERVATION_CLOCK_INVALID",
                "Authorization clock must be timezone-aware",
                status_code=500,
            )
        return value.astimezone(UTC)


def _timestamp(value: object) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise _denied("ORGANIZATION_OBSERVATION_RECEIPT_INVALID") from exc
    if parsed.tzinfo is None:
        raise _denied("ORGANIZATION_OBSERVATION_RECEIPT_INVALID")
    return parsed.astimezone(UTC)


def _denied(reason: str) -> EosOrganizationObservationAuthorizationError:
    return EosOrganizationObservationAuthorizationError(
        reason,
        "Current authority does not admit this historical organization observation",
        status_code=403,
    )
