from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from fastapi import FastAPI, Header, Request, Response
from nex_runtime import problem_response, request_id_from_headers, trace_id_from_headers
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref

from .authorization import OaAuthorizationError
from .project_entitlements import (
    EffectiveAuthorizationSource,
    authorize_project_decision_route,
)

HISTORICAL_PROJECT_DECISION_SCHEMA = "oa.project_historical_decision.v1"
HISTORICAL_PROJECT_DECISION_RESPONSE_SCHEMA = (
    "oa.project_historical_decision_response.v1"
)
HISTORICAL_PROJECT_DECISION_BATCH_SCHEMA = "oa.project_historical_decision_batch.v1"
HISTORICAL_PROJECT_DECISION_BATCH_RESPONSE_SCHEMA = (
    "oa.project_historical_decision_batch_response.v1"
)
HISTORICAL_PROJECT_DECISION_BATCH_MAX_ITEMS = 100
HISTORICAL_PROJECT_DECISION_MODE = "HISTORICAL_SELF"
HISTORICAL_PROJECT_READ_ACTIONS = frozenset(
    {"project:project:read", "project:pnl:read"}
)
PROJECT_PNL_PRIVACY_POLICY_REF = "project-pnl-privacy.v1"

_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_ACTION = re.compile(r"^[a-z][a-z0-9_-]*(?::[a-z0-9_-]+){1,4}$")


class HistoricalEntitlementEvidenceSource(Protocol):
    def resolve_evidence(self, **request: Any) -> Mapping[str, Any]: ...


@dataclass
class OaHistoricalProjectAuthorizationDecisionService:
    authorization_source: EffectiveAuthorizationSource
    entitlement_history: HistoricalEntitlementEvidenceSource
    clock: Any = field(default_factory=lambda: lambda: datetime.now(UTC))

    def decide(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        request = _admit_request(payload)
        decided_at = _aware(self.clock())
        if request["as_of"] > decided_at:
            return _receipt(
                request,
                allowed=False,
                reason_code="FUTURE_AS_OF_DENIED",
                effective=None,
                evidence=None,
                decided_at=decided_at,
            )
        if request["action"] not in HISTORICAL_PROJECT_READ_ACTIONS:
            return _receipt(
                request,
                allowed=False,
                reason_code="HISTORICAL_WRITE_DENIED",
                effective=None,
                evidence=None,
                decided_at=decided_at,
            )
        try:
            authorization = self.authorization_source.effective_authorization(
                tenant_id=request["tenant_id"],
                subject_id=request["subject_id"],
            )
            effective = _effective_authorization(authorization, request)
        except OaAuthorizationError as exc:
            return _receipt(
                request,
                allowed=False,
                reason_code=_authority_denial_reason(exc),
                effective=None,
                evidence=None,
                decided_at=decided_at,
            )
        if request["action"] not in effective["scopes"]:
            return _receipt(
                request,
                allowed=False,
                reason_code="CURRENT_READ_SCOPE_MISSING",
                effective=effective,
                evidence=None,
                decided_at=decided_at,
            )
        evidence = dict(
            self.entitlement_history.resolve_evidence(
                tenant_id=request["tenant_id"],
                project_code=request["project_code"],
                subject_id=request["subject_id"],
                as_of=request["as_of"],
                eos_evidence=request["membership_evidence"],
                minimum_source_version=request["minimum_source_version"],
            )
        )
        allowed, reason_code = _evaluate_evidence(evidence)
        return _receipt(
            request,
            allowed=allowed,
            reason_code=reason_code,
            effective=effective,
            evidence=evidence,
            decided_at=decided_at,
        )

    def decide_batch(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        batch = _admit_batch_request(payload)
        requests = batch["requests"]
        decided_at = _aware(self.clock())
        effective: Mapping[str, Any] | None = None
        authority_denial: str | None = None
        if batch["action"] in HISTORICAL_PROJECT_READ_ACTIONS:
            try:
                authorization = self.authorization_source.effective_authorization(
                    tenant_id=batch["tenant_id"],
                    subject_id=batch["subject_id"],
                )
                effective = _effective_authorization(authorization, requests[0])
            except OaAuthorizationError as exc:
                authority_denial = _authority_denial_reason(exc)

        decisions: list[dict[str, Any]] = []
        for request in requests:
            if request["as_of"] > decided_at:
                decisions.append(
                    _receipt(
                        request,
                        allowed=False,
                        reason_code="FUTURE_AS_OF_DENIED",
                        effective=None,
                        evidence=None,
                        decided_at=decided_at,
                    )
                )
                continue
            if request["action"] not in HISTORICAL_PROJECT_READ_ACTIONS:
                decisions.append(
                    _receipt(
                        request,
                        allowed=False,
                        reason_code="HISTORICAL_WRITE_DENIED",
                        effective=None,
                        evidence=None,
                        decided_at=decided_at,
                    )
                )
                continue
            if authority_denial is not None:
                decisions.append(
                    _receipt(
                        request,
                        allowed=False,
                        reason_code=authority_denial,
                        effective=None,
                        evidence=None,
                        decided_at=decided_at,
                    )
                )
                continue
            if effective is None or request["action"] not in effective["scopes"]:
                decisions.append(
                    _receipt(
                        request,
                        allowed=False,
                        reason_code="CURRENT_READ_SCOPE_MISSING",
                        effective=effective,
                        evidence=None,
                        decided_at=decided_at,
                    )
                )
                continue
            evidence = dict(
                self.entitlement_history.resolve_evidence(
                    tenant_id=request["tenant_id"],
                    project_code=request["project_code"],
                    subject_id=request["subject_id"],
                    as_of=request["as_of"],
                    eos_evidence=request["membership_evidence"],
                    minimum_source_version=request["minimum_source_version"],
                )
            )
            allowed, reason_code = _evaluate_evidence(evidence)
            decisions.append(
                _receipt(
                    request,
                    allowed=allowed,
                    reason_code=reason_code,
                    effective=effective,
                    evidence=evidence,
                    decided_at=decided_at,
                )
            )

        semantics = {
            "batch_schema_version": HISTORICAL_PROJECT_DECISION_BATCH_SCHEMA,
            "tenant_id": batch["tenant_id"],
            "subject_id": batch["subject_id"],
            "action": batch["action"],
            "temporal_mode": HISTORICAL_PROJECT_DECISION_MODE,
            "minimum_source_version": batch["minimum_source_version"],
            "current_authorization_revision": (
                effective.get("revision_hash") if effective else None
            ),
            "decision_refs": [decision["decision_ref"] for decision in decisions],
            "correlation_id": batch["correlation_id"],
            "decided_at": _iso(decided_at),
        }
        return {
            **semantics,
            "decisions": decisions,
            "batch_ref": semantic_sha256_hash_ref(semantics),
        }


def register_project_historical_authorization_routes(
    app: FastAPI, *, service: OaHistoricalProjectAuthorizationDecisionService
) -> None:
    @app.post("/internal/v1/auth/project-historical-decisions", response_model=None)
    def decide_project_historical_authorization(
        payload: dict[str, Any],
        request: Request,
        response: Response,
        authorization: str | None = Header(default=None),
    ):
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        auth_problem = authorize_project_decision_route(request, authorization)
        if auth_problem is not None:
            return auth_problem
        try:
            decision = service.decide(payload)
        except OaAuthorizationError as exc:
            return problem_response(
                request,
                status_code=exc.status_code,
                error_code=exc.error_code,
                title="Historical Project authorization request failed",
                detail=exc.detail,
                type_uri=(
                    "https://nex-platform.local/problems/"
                    "project-historical-authorization"
                ),
            )
        return {
            "response_schema_version": HISTORICAL_PROJECT_DECISION_RESPONSE_SCHEMA,
            "service_id": "nex-oa",
            "decision": decision,
            "request_id": request_id_from_headers(request),
            "trace_id": trace_id_from_headers(request),
        }

    @app.post(
        "/internal/v1/auth/project-historical-decisions:batch",
        response_model=None,
    )
    def decide_project_historical_authorization_batch(
        payload: dict[str, Any],
        request: Request,
        response: Response,
        authorization: str | None = Header(default=None),
    ):
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        auth_problem = authorize_project_decision_route(request, authorization)
        if auth_problem is not None:
            return auth_problem
        try:
            decision = service.decide_batch(payload)
        except OaAuthorizationError as exc:
            return problem_response(
                request,
                status_code=exc.status_code,
                error_code=exc.error_code,
                title="Historical Project batch authorization request failed",
                detail=exc.detail,
                type_uri=(
                    "https://nex-platform.local/problems/"
                    "project-historical-batch-authorization"
                ),
            )
        return {
            "response_schema_version": (
                HISTORICAL_PROJECT_DECISION_BATCH_RESPONSE_SCHEMA
            ),
            "service_id": "nex-oa",
            "batch_decision": decision,
            "request_id": request_id_from_headers(request),
            "trace_id": trace_id_from_headers(request),
        }


def _admit_request(payload: Mapping[str, Any]) -> dict[str, Any]:
    required = {
        "tenant_id",
        "subject_id",
        "project_code",
        "action",
        "temporal_mode",
        "as_of",
        "membership_evidence_ref",
        "membership_evidence_hash",
        "membership_evidence",
        "minimum_source_version",
        "correlation_id",
    }
    if set(payload) != required:
        raise OaAuthorizationError(
            400,
            "OA_HISTORICAL_DECISION_INVALID",
            "Historical Project decision request is incomplete.",
        )
    tenant_id = _scoped("tenant_id", payload["tenant_id"], maximum=128)
    subject_id = _scoped("subject_id", payload["subject_id"], maximum=128)
    project_code = str(payload["project_code"])
    action = str(payload["action"])
    if _PROJECT_CODE.fullmatch(project_code) is None:
        raise _invalid("project_code is invalid")
    if _ACTION.fullmatch(action) is None:
        raise _invalid("action is invalid")
    if payload["temporal_mode"] != HISTORICAL_PROJECT_DECISION_MODE:
        raise _invalid("temporal_mode is invalid")
    membership_evidence = payload["membership_evidence"]
    if not isinstance(membership_evidence, Mapping):
        raise _invalid("membership_evidence must be an object")
    try:
        evidence_hash = validate_hash_ref(payload["membership_evidence_hash"])
    except ValueError as exc:
        raise _invalid("membership_evidence_hash is invalid") from exc
    evidence_ref = _scoped(
        "membership_evidence_ref",
        payload["membership_evidence_ref"],
        maximum=512,
    )
    if (
        membership_evidence.get("evidence_ref") != evidence_ref
        or membership_evidence.get("evidence_hash") != evidence_hash
    ):
        raise _invalid("membership evidence binding is invalid")
    minimum_source_version = payload["minimum_source_version"]
    if (
        isinstance(minimum_source_version, bool)
        or not isinstance(minimum_source_version, int)
        or minimum_source_version <= 0
    ):
        raise _invalid("minimum_source_version is invalid")
    return {
        "tenant_id": tenant_id,
        "subject_id": subject_id,
        "project_code": project_code,
        "action": action,
        "temporal_mode": HISTORICAL_PROJECT_DECISION_MODE,
        "as_of": _aware(payload["as_of"]),
        "membership_evidence_ref": evidence_ref,
        "membership_evidence_hash": evidence_hash,
        "membership_evidence": dict(membership_evidence),
        "minimum_source_version": minimum_source_version,
        "correlation_id": _scoped(
            "correlation_id", payload["correlation_id"], maximum=256
        ),
    }


def _admit_batch_request(payload: Mapping[str, Any]) -> dict[str, Any]:
    required = {
        "tenant_id",
        "subject_id",
        "action",
        "temporal_mode",
        "minimum_source_version",
        "correlation_id",
        "items",
    }
    if not isinstance(payload, Mapping) or set(payload) != required:
        raise _invalid("Historical Project batch decision request is incomplete")
    tenant_id = _scoped("tenant_id", payload["tenant_id"], maximum=128)
    subject_id = _scoped("subject_id", payload["subject_id"], maximum=128)
    action = str(payload["action"])
    if _ACTION.fullmatch(action) is None:
        raise _invalid("action is invalid")
    if payload["temporal_mode"] != HISTORICAL_PROJECT_DECISION_MODE:
        raise _invalid("temporal_mode is invalid")
    minimum_source_version = payload["minimum_source_version"]
    if (
        isinstance(minimum_source_version, bool)
        or not isinstance(minimum_source_version, int)
        or minimum_source_version <= 0
    ):
        raise _invalid("minimum_source_version is invalid")
    correlation_id = _scoped("correlation_id", payload["correlation_id"], maximum=256)
    items = payload["items"]
    if (
        isinstance(items, (str, bytes))
        or not isinstance(items, Sequence)
        or not 1 <= len(items) <= HISTORICAL_PROJECT_DECISION_BATCH_MAX_ITEMS
    ):
        raise _invalid(
            "items must contain between 1 and "
            f"{HISTORICAL_PROJECT_DECISION_BATCH_MAX_ITEMS} decisions"
        )
    requests: list[dict[str, Any]] = []
    identities: set[tuple[str, str]] = set()
    item_fields = {
        "project_code",
        "as_of",
        "membership_evidence_ref",
        "membership_evidence_hash",
        "membership_evidence",
    }
    for item in items:
        if not isinstance(item, Mapping) or set(item) != item_fields:
            raise _invalid("batch item shape is invalid")
        evidence = item["membership_evidence"]
        if not isinstance(evidence, Mapping):
            raise _invalid("membership_evidence must be an object")
        if (
            evidence.get("tenant_id") != tenant_id
            or evidence.get("subject_id") != subject_id
        ):
            raise _invalid("batch membership evidence crosses authority scope")
        request = _admit_request(
            {
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "project_code": item["project_code"],
                "action": action,
                "temporal_mode": HISTORICAL_PROJECT_DECISION_MODE,
                "as_of": item["as_of"],
                "membership_evidence_ref": item["membership_evidence_ref"],
                "membership_evidence_hash": item["membership_evidence_hash"],
                "membership_evidence": evidence,
                "minimum_source_version": minimum_source_version,
                "correlation_id": correlation_id,
            }
        )
        identity = (request["project_code"], _iso(request["as_of"]))
        if identity in identities:
            raise _invalid("batch contains a duplicate Project decision")
        identities.add(identity)
        requests.append(request)
    return {
        "tenant_id": tenant_id,
        "subject_id": subject_id,
        "action": action,
        "minimum_source_version": minimum_source_version,
        "correlation_id": correlation_id,
        "requests": requests,
    }


def _effective_authorization(
    value: Mapping[str, Any], request: Mapping[str, Any]
) -> dict[str, Any]:
    authorization = value.get("authorization", value)
    if not isinstance(authorization, Mapping):
        raise OaAuthorizationError(
            503,
            "OA_HISTORICAL_AUTHORITY_UNAVAILABLE",
            "Current authorization is malformed.",
        )
    scopes = authorization.get("scopes")
    revision_hash = authorization.get("revision_hash")
    if (
        authorization.get("tenant_id") != request["tenant_id"]
        or authorization.get("subject_id") != request["subject_id"]
        or isinstance(scopes, (str, bytes))
        or not isinstance(scopes, Sequence)
        or any(not isinstance(item, str) or not item for item in scopes)
        or not isinstance(revision_hash, str)
        or re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", revision_hash) is None
    ):
        raise OaAuthorizationError(
            503,
            "OA_HISTORICAL_AUTHORITY_UNAVAILABLE",
            "Current authorization is malformed.",
        )
    if not revision_hash.startswith("sha256:"):
        revision_hash = "sha256:" + revision_hash
    return {"scopes": frozenset(scopes), "revision_hash": revision_hash}


def _evaluate_evidence(evidence: Mapping[str, Any]) -> tuple[bool, str]:
    outcome = evidence.get("outcome")
    mapping = {
        "ALIGNED_NOT_MEMBER": "HISTORICAL_MEMBERSHIP_NOT_FOUND",
        "MISSING_EOS_EVIDENCE": "HISTORICAL_MEMBERSHIP_NOT_FOUND",
        "INCOMPLETE_EOS_EVIDENCE": "HISTORICAL_MEMBERSHIP_INCOMPLETE",
        "MISSING_OA_EVIDENCE": "OA_HISTORY_MISSING",
        "INCOMPLETE_OA_EVIDENCE": "OA_HISTORY_MISSING",
        "STALE_OA_EVIDENCE": "PENDING_ENTITLEMENT_SYNC",
        "DIVERGENT_EVIDENCE": "OA_HISTORY_DIVERGED",
    }
    if outcome == "ALIGNED":
        return True, "ALLOW"
    return False, mapping.get(str(outcome), "HISTORICAL_PROJECT_STATE_UNPROVEN")


def _receipt(
    request: Mapping[str, Any],
    *,
    allowed: bool,
    reason_code: str,
    effective: Mapping[str, Any] | None,
    evidence: Mapping[str, Any] | None,
    decided_at: datetime,
) -> dict[str, Any]:
    interval_from = evidence.get("membership_interval_from") if evidence else None
    interval_to = evidence.get("membership_interval_to") if evidence else None
    semantics = {
        "decision_schema_version": HISTORICAL_PROJECT_DECISION_SCHEMA,
        "decision": "ALLOW" if allowed else "DENY",
        "decision_mode": HISTORICAL_PROJECT_DECISION_MODE,
        "tenant_id": request["tenant_id"],
        "subject_id": request["subject_id"],
        "project_code": request["project_code"],
        "action": request["action"],
        "as_of": _iso(request["as_of"]),
        "historical_project_role": (
            evidence.get("historical_project_role") if evidence else None
        ),
        "project_state_at_time": (
            evidence.get("project_state_at_time") if evidence else None
        ),
        "membership_interval_from": interval_from,
        "membership_interval_to": interval_to,
        "membership_source_version": (
            evidence.get("membership_source_version") if evidence else None
        ),
        "membership_evidence_ref": request["membership_evidence_ref"],
        "membership_evidence_hash": request["membership_evidence_hash"],
        "oa_snapshot_ref": evidence.get("oa_snapshot_ref") if evidence else None,
        "oa_snapshot_hash": evidence.get("oa_snapshot_hash") if evidence else None,
        "current_authorization_revision": (
            effective.get("revision_hash") if effective else None
        ),
        "privacy_policy_ref": (
            PROJECT_PNL_PRIVACY_POLICY_REF
            if request["action"] == "project:pnl:read"
            else None
        ),
        "reason_code": reason_code,
        "correlation_id": request["correlation_id"],
        "decided_at": _iso(decided_at),
    }
    return {
        **semantics,
        "allowed": allowed,
        "decision_ref": semantic_sha256_hash_ref(semantics),
    }


def _authority_denial_reason(exc: OaAuthorizationError) -> str:
    code = str(exc.error_code).lower()
    if "inactive" in code or "disabled" in code:
        return "TENANT_MEMBERSHIP_INACTIVE"
    if "not_found" in code:
        return "SUBJECT_INACTIVE"
    return "CURRENT_AUTHORITY_UNAVAILABLE"


def _scoped(field: str, value: object, *, maximum: int) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > maximum
        or _SCOPED_ID.fullmatch(value) is None
    ):
        raise _invalid(f"{field} is invalid")
    return value


def _aware(value: object) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise _invalid("as_of must be an ISO-8601 timestamp") from exc
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("as_of must be timezone-aware")
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _invalid(detail: str) -> OaAuthorizationError:
    return OaAuthorizationError(400, "OA_HISTORICAL_DECISION_INVALID", detail)
