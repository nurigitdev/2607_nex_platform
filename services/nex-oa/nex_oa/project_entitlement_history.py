from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from nex_runtime import PERSISTENCE_MODE_POSTGRES, ServicePersistenceRuntime
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .authorization import OaAuthorizationError
from .project_entitlements import PROJECT_ROLES, PROJECT_STATUSES

HISTORICAL_ENTITLEMENT_EVIDENCE_SCHEMA = "oa.project_entitlement_historical_evidence.v1"

_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")


class SqlAlchemyOaProjectEntitlementHistoryRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def resolve_evidence(
        self,
        *,
        tenant_id: str,
        project_code: str,
        subject_id: str,
        as_of: datetime,
        eos_evidence: Mapping[str, Any],
        minimum_source_version: int = 1,
    ) -> dict[str, Any]:
        try:
            with self._session_factory() as session:
                rows = (
                    session.execute(
                        text(
                            "SELECT tenant_id, event_id, project_code, "
                            "source_project_id, source_version, event_payload_hash, "
                            "event_payload, inbox_state, received_at, applied_at "
                            "FROM oa_project_entitlement_inbox "
                            "WHERE tenant_id = :tenant_id "
                            "AND project_code = :project_code "
                            "ORDER BY source_version"
                        ),
                        {
                            "tenant_id": tenant_id,
                            "project_code": project_code,
                        },
                    )
                    .mappings()
                    .all()
                )
        except SQLAlchemyError as exc:
            raise OaAuthorizationError(
                503,
                "OA_PROJECT_HISTORY_UNAVAILABLE",
                "Historical Project entitlement evidence is unavailable.",
            ) from exc
        return resolve_historical_entitlement_evidence(
            snapshots=rows,
            tenant_id=tenant_id,
            project_code=project_code,
            subject_id=subject_id,
            as_of=as_of,
            eos_evidence=eos_evidence,
            minimum_source_version=minimum_source_version,
        )


class InMemoryOaProjectEntitlementHistoryRepository:
    def __init__(self, inbox: Any) -> None:
        self._inbox = inbox

    def resolve_evidence(self, **request: Any) -> dict[str, Any]:
        rows = []
        for event in getattr(self._inbox, "events", {}).values():
            rows.append(
                {
                    **dict(event),
                    "inbox_state": "APPLIED",
                    "received_at": event["occurred_at"],
                    "applied_at": event["occurred_at"],
                }
            )
        return resolve_historical_entitlement_evidence(
            snapshots=rows,
            **request,
        )


def build_project_entitlement_history_repository_for_runtime(
    runtime: ServicePersistenceRuntime,
    *,
    inbox: Any,
) -> (
    SqlAlchemyOaProjectEntitlementHistoryRepository
    | InMemoryOaProjectEntitlementHistoryRepository
):
    if (
        runtime.mode == PERSISTENCE_MODE_POSTGRES
        and runtime.api_session_factory is not None
    ):
        return SqlAlchemyOaProjectEntitlementHistoryRepository(
            runtime.api_session_factory
        )
    return InMemoryOaProjectEntitlementHistoryRepository(inbox)


def resolve_historical_entitlement_evidence(
    *,
    snapshots: Sequence[Mapping[str, Any]],
    tenant_id: str,
    project_code: str,
    subject_id: str,
    as_of: datetime,
    eos_evidence: Mapping[str, Any],
    minimum_source_version: int = 1,
) -> dict[str, Any]:
    tenant_id = _scoped("tenant_id", tenant_id, maximum=128)
    subject_id = _scoped("subject_id", subject_id, maximum=128)
    if _PROJECT_CODE.fullmatch(project_code) is None:
        raise ValueError("project_code is invalid")
    as_of = _aware(as_of)
    if (
        isinstance(minimum_source_version, bool)
        or not isinstance(minimum_source_version, int)
        or minimum_source_version <= 0
    ):
        raise ValueError("minimum_source_version must be positive")

    eos = _admit_eos_evidence(
        eos_evidence,
        tenant_id=tenant_id,
        subject_id=subject_id,
        as_of=as_of,
    )
    admitted: list[dict[str, Any]] = []
    invalid_snapshot = False
    for row in snapshots:
        try:
            snapshot = _admit_snapshot(
                row, tenant_id=tenant_id, project_code=project_code
            )
        except (KeyError, TypeError, ValueError):
            try:
                invalid_snapshot = (
                    invalid_snapshot or _aware(row.get("received_at")) <= as_of
                )
            except ValueError:
                invalid_snapshot = True
            continue
        if snapshot["occurred_at"] <= as_of:
            admitted.append(snapshot)

    selected = max(admitted, key=lambda item: item["source_version"], default=None)
    outcome = "ALIGNED"
    reason_code = "HISTORICAL_ENTITLEMENT_ALIGNED"
    historical_role: str | None = None
    if eos["outcome"] == "INVALID_EVIDENCE":
        outcome = "INCOMPLETE_EOS_EVIDENCE"
        reason_code = "EOS_MEMBERSHIP_EVIDENCE_INVALID"
    elif eos["outcome"] == "MISSING_EVIDENCE":
        outcome = "MISSING_EOS_EVIDENCE"
        reason_code = "EOS_MEMBERSHIP_EVIDENCE_MISSING"
    elif any(
        interval["history_completeness"] == "PARTIAL_PRE_FOUNDATION"
        for interval in eos["intervals"]
    ):
        outcome = "INCOMPLETE_EOS_EVIDENCE"
        reason_code = "EOS_MEMBERSHIP_HISTORY_INCOMPLETE"
    elif selected is None:
        outcome = (
            "INCOMPLETE_OA_EVIDENCE" if invalid_snapshot else "MISSING_OA_EVIDENCE"
        )
        reason_code = (
            "OA_ENTITLEMENT_SNAPSHOT_INVALID"
            if invalid_snapshot
            else "OA_ENTITLEMENT_SNAPSHOT_MISSING"
        )
    elif selected["source_version"] < minimum_source_version:
        outcome = "STALE_OA_EVIDENCE"
        reason_code = "OA_ENTITLEMENT_SNAPSHOT_STALE"
    elif selected["source_project_id"] != eos["project_id"]:
        outcome = "DIVERGENT_EVIDENCE"
        reason_code = "PROJECT_IDENTITY_DIVERGED"
    else:
        oa_role = selected["members"].get(subject_id)
        eos_role = (
            eos["intervals"][0]["project_role"]
            if eos["outcome"] == "FOUND" and eos["intervals"]
            else None
        )
        if eos_role is None and oa_role is None:
            outcome = "ALIGNED_NOT_MEMBER"
            reason_code = "SUBJECT_NOT_MEMBER_AT_TIME"
        elif eos_role is None or oa_role is None or eos_role != oa_role:
            outcome = "DIVERGENT_EVIDENCE"
            reason_code = "MEMBERSHIP_ROLE_DIVERGED"
        else:
            historical_role = eos_role

    semantics = {
        "tenant_id": tenant_id,
        "project_code": project_code,
        "subject_id": subject_id,
        "as_of": _iso(as_of),
        "outcome": outcome,
        "reason_code": reason_code,
        "historical_project_role": historical_role,
        "membership_interval_from": (
            eos["intervals"][0]["valid_from"] if historical_role is not None else None
        ),
        "membership_interval_to": (
            eos["intervals"][0]["valid_to"] if historical_role is not None else None
        ),
        "membership_source_version": (
            eos["intervals"][0]["source_version"]
            if historical_role is not None
            else None
        ),
        "project_state_at_time": (
            selected["project_status"] if selected is not None else None
        ),
        "eos_evidence_ref": eos.get("evidence_ref"),
        "eos_evidence_hash": eos.get("evidence_hash"),
        "oa_snapshot_ref": (selected["snapshot_ref"] if selected is not None else None),
        "oa_snapshot_hash": (
            selected["event_payload_hash"] if selected is not None else None
        ),
        "oa_source_version": (
            selected["source_version"] if selected is not None else None
        ),
    }
    return {
        "schema_version": HISTORICAL_ENTITLEMENT_EVIDENCE_SCHEMA,
        **semantics,
        "evidence_hash": semantic_sha256_hash_ref(semantics),
    }


def _admit_eos_evidence(
    value: Mapping[str, Any], *, tenant_id: str, subject_id: str, as_of: datetime
) -> dict[str, Any]:
    try:
        semantics = {
            "tenant_id": value["tenant_id"],
            "project_id": value["project_id"],
            "subject_id": value["subject_id"],
            "range_start": value["range_start"],
            "range_end": value["range_end"],
            "point_query": value["point_query"],
            "outcome": value["outcome"],
            "intervals": value["intervals"],
            "maximum_source_version": value["maximum_source_version"],
        }
        evidence_hash = validate_hash_ref(value["evidence_hash"])
        if semantic_sha256_hash_ref(semantics) != evidence_hash:
            raise ValueError("EOS evidence hash is invalid")
        if value["tenant_id"] != tenant_id or value["subject_id"] != subject_id:
            raise ValueError("EOS evidence authority binding is invalid")
        if value["point_query"] is not True or value.get("as_of") != _iso(as_of):
            raise ValueError("EOS point evidence time binding is invalid")
        intervals = value["intervals"]
        if not isinstance(intervals, list):
            raise TypeError("EOS evidence intervals are invalid")
        for interval in intervals:
            if (
                not isinstance(interval, Mapping)
                or interval.get("project_role") not in PROJECT_ROLES
                or interval.get("history_completeness")
                not in {
                    "COMPLETE",
                    "COMPLETE_FROM_FOUNDATION",
                    "PARTIAL_PRE_FOUNDATION",
                }
            ):
                raise ValueError("EOS evidence interval is invalid")
        if value["outcome"] not in {
            "FOUND",
            "OUTSIDE_MEMBERSHIP",
            "MISSING_EVIDENCE",
        }:
            raise ValueError("EOS evidence outcome is invalid")
        return {
            **dict(value),
            "evidence_hash": evidence_hash,
            "intervals": [dict(item) for item in intervals],
        }
    except (KeyError, TypeError, ValueError):
        return {
            "outcome": "INVALID_EVIDENCE",
            "intervals": [],
            "project_id": None,
            "evidence_ref": None,
            "evidence_hash": None,
        }


def _admit_snapshot(
    row: Mapping[str, Any], *, tenant_id: str, project_code: str
) -> dict[str, Any]:
    payload = row.get("event_payload")
    if isinstance(payload, str):
        payload = json.loads(payload)
    if not isinstance(payload, Mapping):
        raise TypeError("snapshot payload is invalid")
    payload = dict(payload)
    event_payload_hash = validate_hash_ref(row.get("event_payload_hash"))
    if semantic_sha256_hash_ref(payload) != event_payload_hash:
        raise ValueError("snapshot hash is invalid")
    required = {
        "schema_version",
        "tenant_id",
        "project_id",
        "project_code",
        "project_status",
        "source_version",
        "members",
        "correlation_id",
        "causation_id",
        "occurred_at",
    }
    if set(payload) != required:
        raise ValueError("snapshot payload is incomplete")
    source_version = int(payload["source_version"])
    if (
        payload["schema_version"] != "eos.project_entitlement_snapshot.v1"
        or payload["tenant_id"] != tenant_id
        or payload["project_code"] != project_code
        or row.get("tenant_id") != tenant_id
        or row.get("project_code") != project_code
        or str(row.get("source_project_id")) != str(payload["project_id"])
        or int(row.get("source_version", 0)) != source_version
        or source_version <= 0
        or payload["project_status"] not in PROJECT_STATUSES
        or row.get("inbox_state") != "APPLIED"
    ):
        raise ValueError("snapshot binding is invalid")
    members = payload["members"]
    if not isinstance(members, list) or not members:
        raise ValueError("snapshot member set is incomplete")
    admitted_members: dict[str, str] = {}
    for member in members:
        if (
            not isinstance(member, Mapping)
            or set(member) != {"subject_id", "project_role"}
            or member["project_role"] not in PROJECT_ROLES
        ):
            raise ValueError("snapshot member is invalid")
        subject = _scoped("subject_id", member["subject_id"], maximum=128)
        if subject in admitted_members:
            raise ValueError("snapshot member is duplicated")
        admitted_members[subject] = str(member["project_role"])
    event_id = str(row["event_id"])
    return {
        "source_project_id": str(payload["project_id"]),
        "source_version": source_version,
        "project_status": str(payload["project_status"]),
        "members": admitted_members,
        "occurred_at": _aware(payload["occurred_at"]),
        "event_payload_hash": event_payload_hash,
        "snapshot_ref": f"oa.project-entitlement:{event_id}:v{source_version}",
    }


def _scoped(field: str, value: object, *, maximum: int) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > maximum
        or _SCOPED_ID.fullmatch(value) is None
    ):
        raise ValueError(f"{field} is invalid")
    return value


def _aware(value: object) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds")
