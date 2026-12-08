from __future__ import annotations

import copy
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import RLock
from typing import Any, Protocol
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from nex_wc.approvals import ApprovalWorkItemRepository, validate_approval_work_item
from nex_wc.authorization import (
    AuthorizationSource,
    AuthorizationSubjectDenied,
    require_active_scope,
)

_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")


@dataclass
class ApprovalClaimError(Exception):
    error_code: str
    detail: str
    status_code: int = 400
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


class ApprovalClaimRepository(Protocol):
    def create_or_get(
        self, claim: Mapping[str, Any]
    ) -> tuple[dict[str, Any], bool]: ...

    def get(
        self, *, tenant_id: str, approval_work_item_id: str
    ) -> dict[str, Any] | None: ...


class InMemoryApprovalClaimRepository:
    def __init__(self) -> None:
        self._records: dict[tuple[str, str], dict[str, Any]] = {}
        self._commands: dict[tuple[str, str], tuple[str, str]] = {}
        self._lock = RLock()

    def create_or_get(
        self, claim: Mapping[str, Any]
    ) -> tuple[dict[str, Any], bool]:
        record = _validate_claim(claim)
        key = (record["tenant_id"], record["approval_work_item_id"])
        command_key = (record["tenant_id"], record["client_command_id"])
        with self._lock:
            existing = self._records.get(key)
            if existing is not None:
                _require_same_claimant(existing, record)
                return copy.deepcopy(existing), False
            if command_key in self._commands:
                raise _claim_conflict("Claim command identity is already in use.")
            self._records[key] = copy.deepcopy(record)
            self._commands[command_key] = key
            return copy.deepcopy(record), True

    def get(
        self, *, tenant_id: str, approval_work_item_id: str
    ) -> dict[str, Any] | None:
        with self._lock:
            value = self._records.get((tenant_id, approval_work_item_id))
            return None if value is None else copy.deepcopy(value)


class SqlAlchemyApprovalClaimRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create_or_get(
        self, claim: Mapping[str, Any]
    ) -> tuple[dict[str, Any], bool]:
        record = _validate_claim(claim)
        try:
            with self._session_factory() as session:
                inserted = session.execute(text(_INSERT_SQL), record)
                saved = _load(
                    session,
                    tenant_id=record["tenant_id"],
                    approval_work_item_id=record["approval_work_item_id"],
                )
                if saved is None:
                    raise ApprovalClaimError(
                        "wc.approval_claim_write_conflict",
                        "Approval claim could not be reloaded after insertion.",
                        409,
                        True,
                    )
                _require_same_claimant(saved, record)
                session.commit()
                return saved, inserted.rowcount == 1
        except ApprovalClaimError:
            raise
        except IntegrityError as exc:
            raise _claim_conflict("Approval claim identity conflicts.") from exc
        except SQLAlchemyError as exc:
            raise ApprovalClaimError(
                "wc.approval_claim_unavailable",
                "WC approval claim persistence is unavailable.",
                503,
                True,
            ) from exc

    def get(
        self, *, tenant_id: str, approval_work_item_id: str
    ) -> dict[str, Any] | None:
        try:
            with self._session_factory() as session:
                return _load(
                    session,
                    tenant_id=tenant_id,
                    approval_work_item_id=approval_work_item_id,
                )
        except SQLAlchemyError as exc:
            raise ApprovalClaimError(
                "wc.approval_claim_unavailable",
                "WC approval claim persistence is unavailable.",
                503,
                True,
            ) from exc


class ApprovalClaimService:
    def __init__(
        self,
        work_items: ApprovalWorkItemRepository,
        claims: ApprovalClaimRepository,
        *,
        authorization_source: AuthorizationSource,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._work_items = work_items
        self._claims = claims
        self._authorization_source = authorization_source
        self._id_factory = id_factory or (lambda: str(uuid4()))
        self._clock = clock or (lambda: datetime.now(UTC))

    def claim(
        self,
        *,
        tenant_id: str,
        approval_work_item_id: str,
        claimed_by: str,
        client_command_id: str,
    ) -> dict[str, Any]:
        tenant = _scoped("tenant_id", tenant_id)
        work_item_id = _uuid("approval_work_item_id", approval_work_item_id)
        principal = _scoped("claimed_by", claimed_by)
        command_id = _uuid("client_command_id", client_command_id)
        item = self._work_items.get(
            tenant_id=tenant,
            approval_work_item_id=work_item_id,
        )
        if item is None:
            raise ApprovalClaimError(
                "wc.approval_claim_not_found",
                "Approval work item was not found.",
                404,
            )
        admitted = validate_approval_work_item(item)
        if admitted["state"] != "PENDING":
            raise _claim_conflict("Only a pending approval may be claimed.")
        if admitted.get("routing_mode") != "AUTHORITY_ROLE_POOL":
            raise ApprovalClaimError(
                "wc.approval_claim_not_required",
                "Approval work item does not use role-pool routing.",
                409,
            )
        if admitted.get("requester_subject_ref") == principal:
            raise _claim_denied("Approval requester cannot claim the same work item.")
        evidence = self._authorize(admitted, principal)
        now = self._clock()
        if not isinstance(now, datetime) or now.tzinfo is None:
            raise ApprovalClaimError(
                "wc.approval_claim_unavailable",
                "WC approval claim clock is invalid.",
                503,
                True,
            )
        record = {
            "tenant_id": tenant,
            "approval_work_item_id": work_item_id,
            "claim_id": _uuid("claim_id", self._id_factory()),
            "claimed_by": principal,
            "client_command_id": command_id,
            "authority_role_ref": str(admitted["required_authority_role_ref"]),
            "oa_decision_ref": evidence["oa_decision_ref"],
            "authorization_revision_hash": evidence[
                "authorization_revision_hash"
            ],
            "authorization_checked_at": evidence["authorization_checked_at"],
            "claimed_at": now.astimezone(UTC),
        }
        saved, created = self._claims.create_or_get(record)
        return {"claim": saved, "created": created}

    def _authorize(
        self, item: Mapping[str, Any], principal: str
    ) -> dict[str, Any]:
        try:
            authority = self._authorization_source.effective_authorization(
                tenant_id=str(item["tenant_id"]),
                subject_id=principal,
            )
            revision = require_active_scope(
                authority, required_scope="approval:decide"
            )
        except AuthorizationSubjectDenied as exc:
            raise _claim_denied(str(exc)) from exc
        except Exception as exc:
            raise ApprovalClaimError(
                "wc.approval_claim_authorization_unavailable",
                "OA effective authorization is unavailable.",
                503,
                True,
            ) from exc
        if (
            authority.get("tenant_id") != item["tenant_id"]
            or authority.get("subject_id") != principal
        ):
            raise _claim_denied("OA authorization identity does not match claimant.")
        required_role = str(item["required_authority_role_ref"])
        roles = authority.get("roles")
        if not isinstance(roles, (list, tuple)) or required_role.casefold() not in {
            str(role).casefold() for role in roles
        }:
            raise _claim_denied("Claimant does not hold the required authority role.")
        revision_hash = str(revision).lower()
        if not revision_hash.startswith("sha256:"):
            revision_hash = f"sha256:{revision_hash}"
        if not _HASH_REF.fullmatch(revision_hash):
            raise _claim_denied("OA authorization revision hash is malformed.")
        checked_at = self._clock()
        if not isinstance(checked_at, datetime) or checked_at.tzinfo is None:
            raise ApprovalClaimError(
                "wc.approval_claim_unavailable",
                "WC approval claim clock is invalid.",
                503,
                True,
            )
        return {
            "oa_decision_ref": str(
                authority.get("decision_ref")
                or f"oa-authz:{revision_hash.removeprefix('sha256:')}"
            ),
            "authorization_revision_hash": revision_hash,
            "authorization_checked_at": checked_at.astimezone(UTC),
        }


def _validate_claim(value: Mapping[str, Any]) -> dict[str, Any]:
    fields = {
        "tenant_id",
        "approval_work_item_id",
        "claim_id",
        "claimed_by",
        "client_command_id",
        "authority_role_ref",
        "oa_decision_ref",
        "authorization_revision_hash",
        "authorization_checked_at",
        "claimed_at",
    }
    if not isinstance(value, Mapping) or set(value) != fields:
        raise ApprovalClaimError(
            "wc.approval_claim_invalid", "Approval claim fields are invalid.", 422
        )
    record = dict(value)
    record["tenant_id"] = _scoped("tenant_id", record["tenant_id"])
    record["approval_work_item_id"] = _uuid(
        "approval_work_item_id", record["approval_work_item_id"]
    )
    record["claim_id"] = _uuid("claim_id", record["claim_id"])
    record["client_command_id"] = _uuid(
        "client_command_id", record["client_command_id"]
    )
    for field in (
        "claimed_by",
        "authority_role_ref",
        "oa_decision_ref",
    ):
        record[field] = _scoped(field, record[field])
    if not _HASH_REF.fullmatch(str(record["authorization_revision_hash"])):
        raise ApprovalClaimError(
            "wc.approval_claim_invalid",
            "Approval claim authorization hash is invalid.",
            422,
        )
    for field in ("authorization_checked_at", "claimed_at"):
        value_at = record[field]
        if not isinstance(value_at, datetime) or value_at.tzinfo is None:
            raise ApprovalClaimError(
                "wc.approval_claim_invalid",
                f"Approval claim {field} is invalid.",
                422,
            )
        record[field] = value_at.astimezone(UTC)
    return record


def _load(
    session: Session, *, tenant_id: str, approval_work_item_id: str
) -> dict[str, Any] | None:
    row = (
        session.execute(
            text(_SELECT_SQL),
            {
                "tenant_id": tenant_id,
                "approval_work_item_id": approval_work_item_id,
            },
        )
        .mappings()
        .first()
    )
    return None if row is None else _validate_claim(dict(row))


def _require_same_claimant(
    existing: Mapping[str, Any], candidate: Mapping[str, Any]
) -> None:
    if existing.get("claimed_by") != candidate.get("claimed_by"):
        raise _claim_conflict(
            "Approval role-pool work item is already assigned to another principal."
        )


def _scoped(field: str, value: object) -> str:
    text_value = str(value or "").strip()
    if not text_value or len(text_value) > 128 or any(
        character.isspace() for character in text_value
    ):
        raise ApprovalClaimError(
            "wc.approval_claim_invalid", f"Approval claim {field} is invalid.", 422
        )
    return text_value


def _uuid(field: str, value: object) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ApprovalClaimError(
            "wc.approval_claim_invalid",
            f"Approval claim {field} must be a UUID.",
            422,
        ) from exc


def _claim_conflict(detail: str) -> ApprovalClaimError:
    return ApprovalClaimError("wc.approval_claim_conflict", detail, 409)


def _claim_denied(detail: str) -> ApprovalClaimError:
    return ApprovalClaimError("wc.approval_claim_authorization_denied", detail, 403)


_INSERT_SQL = """
INSERT INTO wc_approval_claim (
    tenant_id, approval_work_item_id, claim_id, claimed_by,
    client_command_id, authority_role_ref, oa_decision_ref,
    authorization_revision_hash, authorization_checked_at, claimed_at
) VALUES (
    :tenant_id, :approval_work_item_id, :claim_id, :claimed_by,
    :client_command_id, :authority_role_ref, :oa_decision_ref,
    :authorization_revision_hash, :authorization_checked_at, :claimed_at
)
ON CONFLICT (tenant_id, approval_work_item_id) DO NOTHING
"""

_SELECT_SQL = """
SELECT tenant_id, approval_work_item_id, claim_id, claimed_by,
       client_command_id, authority_role_ref, oa_decision_ref,
       authorization_revision_hash, authorization_checked_at, claimed_at
FROM wc_approval_claim
WHERE tenant_id = :tenant_id
  AND approval_work_item_id = :approval_work_item_id
"""


__all__ = [
    "ApprovalClaimError",
    "ApprovalClaimService",
    "InMemoryApprovalClaimRepository",
    "SqlAlchemyApprovalClaimRepository",
]
