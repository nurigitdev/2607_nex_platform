from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from .approval_lines import ApprovalLineEntryInput

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")
_REVISION_HASH = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")


class ApprovalLineCandidateSource(Protocol):
    def list_eligible_candidates(
        self,
        *,
        tenant_id: str,
        company_id: str,
        project_ids: Sequence[str],
        position_type: str,
        effective_at: datetime,
        requester_subject_id: str | None = None,
    ) -> Sequence[Mapping[str, Any]]: ...


class ApprovalLineEffectiveAuthorizationSource(Protocol):
    def effective_authorization(
        self,
        *,
        tenant_id: str,
        subject_id: str,
    ) -> Mapping[str, Any]: ...


class EosApprovalLineAuthorityError(RuntimeError):
    def __init__(self, error_code: str, detail: str, *, status_code: int) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


@dataclass(frozen=True)
class ApprovalLinePrincipalSelection:
    line_type: str
    line_order: int
    subject_id: str
    manual_change_reason: str


@dataclass(frozen=True)
class ApprovalLineReferenceSelection:
    subject_id: str
    manual_change_reason: str | None = None


@dataclass(frozen=True)
class ApprovalLineAuthorityRequest:
    tenant_id: str
    company_id: str
    project_ids: Sequence[str]
    requester_subject_id: str
    policy: Mapping[str, Any]
    effective_at: datetime
    principal_selections: Sequence[ApprovalLinePrincipalSelection] = ()
    references: Sequence[ApprovalLineReferenceSelection] = ()


@dataclass(frozen=True)
class ApprovalLineAuthorityResolution:
    tenant_id: str
    requester_subject_id: str
    requester_authority_hash: str
    policy_id: str
    policy_version: int
    policy_hash: str
    entries: tuple[ApprovalLineEntryInput, ...]
    candidate_sets: tuple[dict[str, Any], ...]
    resolved_at: datetime
    resolution_hash: str

    def projection(self) -> dict[str, Any]:
        return {
            "schema_version": "eos_approval_line_authority_resolution.v1",
            "tenant_id": self.tenant_id,
            "requester_subject_id": self.requester_subject_id,
            "requester_authority_hash": self.requester_authority_hash,
            "policy_ref": {
                "id": self.policy_id,
                "version": self.policy_version,
                "hash": self.policy_hash,
            },
            "entries": [_entry_projection(entry) for entry in self.entries],
            "candidate_sets": list(self.candidate_sets),
            "resolved_at": _wire_time(self.resolved_at),
            "resolution_hash": self.resolution_hash,
        }


class EosApprovalLineAuthorityService:
    def __init__(
        self,
        *,
        organization_candidates: ApprovalLineCandidateSource,
        role_candidates: ApprovalLineCandidateSource,
        effective_authorization: ApprovalLineEffectiveAuthorizationSource,
    ) -> None:
        self._organization_candidates = organization_candidates
        self._role_candidates = role_candidates
        self._effective_authorization = effective_authorization

    def resolve(
        self, request: ApprovalLineAuthorityRequest
    ) -> ApprovalLineAuthorityResolution:
        if not isinstance(request, ApprovalLineAuthorityRequest):
            raise _invalid("request must be ApprovalLineAuthorityRequest")
        tenant = _scoped_id("tenant_id", request.tenant_id)
        company = _scoped_id("company_id", request.company_id)
        requester = _scoped_id("requester_subject_id", request.requester_subject_id)
        effective_at = _instant(request.effective_at)
        projects = _project_ids(request.project_ids)
        policy_id, policy_version, policy_hash, stages = _policy(request.policy)
        selections = _principal_selections(request.principal_selections)
        references = _references(request.references)
        requester_authority = self._subject_authority(
            tenant_id=tenant,
            subject_id=requester,
        )
        requester_hash = approval_subject_authority_hash(requester_authority)
        entries: list[ApprovalLineEntryInput] = []
        candidate_sets: list[dict[str, Any]] = []
        consumed_selections: set[tuple[str, int]] = set()
        blocking_subjects: set[str] = {requester}

        for stage in stages:
            line_type = stage["line_type"]
            line_order = stage["line_order"]
            key = (line_type, line_order)
            selection = selections.get(key)
            if line_type == "APPROVAL":
                raw_candidates = self._organization_candidates.list_eligible_candidates(
                    tenant_id=tenant,
                    company_id=company,
                    project_ids=projects,
                    position_type=stage["position_type"],
                    effective_at=effective_at,
                    requester_subject_id=requester,
                )
                candidates = _candidates(
                    raw_candidates,
                    tenant_id=tenant,
                    expected_role=stage["position_type"],
                    excluded_subjects=blocking_subjects,
                )
                chosen = _choose_candidate(candidates, selection)
                if selection is not None:
                    consumed_selections.add(key)
                blocking_subjects.add(chosen["subject_id"])
                entries.append(
                    ApprovalLineEntryInput(
                        line_type="APPROVAL",
                        line_order=line_order,
                        execution_order=stage["execution_order"],
                        routing_mode="ORGANIZATION_LADDER",
                        position_type=stage["position_type"],
                        principal_ref=chosen["subject_id"],
                        authority_hash=chosen["authority_hash"],
                        manually_changed=selection is not None,
                        manual_change_reason=(
                            selection.manual_change_reason
                            if selection is not None
                            else None
                        ),
                    )
                )
            else:
                raw_candidates = self._role_candidates.list_eligible_candidates(
                    tenant_id=tenant,
                    company_id=company,
                    project_ids=projects,
                    position_type=stage["authority_role"],
                    effective_at=effective_at,
                    requester_subject_id=requester,
                )
                candidates = _candidates(
                    raw_candidates,
                    tenant_id=tenant,
                    expected_role=stage["authority_role"],
                    excluded_subjects=blocking_subjects,
                )
                if not candidates:
                    raise _unavailable("No active consent authority is available")
                if selection is not None:
                    chosen = _choose_candidate(candidates, selection)
                    consumed_selections.add(key)
                    blocking_subjects.add(chosen["subject_id"])
                    entries.append(
                        ApprovalLineEntryInput(
                            line_type="CONSENT",
                            line_order=line_order,
                            execution_order=stage["execution_order"],
                            routing_mode="DIRECT_PRINCIPAL",
                            principal_ref=chosen["subject_id"],
                            authority_role=stage["authority_role"],
                            authority_hash=chosen["authority_hash"],
                            manually_changed=True,
                            manual_change_reason=selection.manual_change_reason,
                        )
                    )
                else:
                    pool_evidence = {
                        "schema_version": "eos_approval_role_pool_authority.v1",
                        "tenant_id": tenant,
                        "authority_role": stage["authority_role"],
                        "candidates": [
                            {
                                "subject_id": item["subject_id"],
                                "authority_hash": item["authority_hash"],
                            }
                            for item in candidates
                        ],
                    }
                    entries.append(
                        ApprovalLineEntryInput(
                            line_type="CONSENT",
                            line_order=line_order,
                            execution_order=stage["execution_order"],
                            routing_mode="AUTHORITY_ROLE",
                            authority_role=stage["authority_role"],
                            authority_hash=semantic_sha256_hash_ref(pool_evidence),
                        )
                    )
            candidate_sets.append(
                {
                    "line_type": line_type,
                    "line_order": line_order,
                    "candidates": candidates,
                }
            )

        unused = sorted(set(selections) - consumed_selections)
        if unused:
            raise _invalid(f"principal selection does not match policy: {unused[0]}")
        for line_order, reference in enumerate(references, start=1):
            if reference.subject_id in blocking_subjects:
                raise _denied("Reference recipient duplicates a blocking principal")
            authority = self._subject_authority(
                tenant_id=tenant,
                subject_id=reference.subject_id,
            )
            entries.append(
                ApprovalLineEntryInput(
                    line_type="REFERENCE",
                    line_order=line_order,
                    routing_mode="REFERENCE",
                    principal_ref=reference.subject_id,
                    mandatory=False,
                    manually_changed=reference.manual_change_reason is not None,
                    manual_change_reason=reference.manual_change_reason,
                    authority_hash=approval_subject_authority_hash(authority),
                )
            )
            blocking_subjects.add(reference.subject_id)

        resolved_at = effective_at
        semantic = {
            "schema_version": "eos_approval_line_authority_resolution.v1",
            "tenant_id": tenant,
            "requester_subject_id": requester,
            "requester_authority_hash": requester_hash,
            "policy_ref": {
                "id": policy_id,
                "version": policy_version,
                "hash": policy_hash,
            },
            "entries": [_entry_projection(entry) for entry in entries],
            "candidate_sets": candidate_sets,
            "resolved_at": _wire_time(resolved_at),
        }
        return ApprovalLineAuthorityResolution(
            tenant_id=tenant,
            requester_subject_id=requester,
            requester_authority_hash=requester_hash,
            policy_id=policy_id,
            policy_version=policy_version,
            policy_hash=policy_hash,
            entries=tuple(entries),
            candidate_sets=tuple(candidate_sets),
            resolved_at=resolved_at,
            resolution_hash=semantic_sha256_hash_ref(semantic),
        )

    def _subject_authority(self, *, tenant_id: str, subject_id: str) -> dict[str, Any]:
        try:
            value = dict(
                self._effective_authorization.effective_authorization(
                    tenant_id=tenant_id,
                    subject_id=subject_id,
                )
            )
        except Exception as exc:
            raise _unavailable("OA effective authorization is unavailable") from exc
        if value.get("active") is not True:
            raise _denied("Subject is not active")
        if value.get("tenant_id") != tenant_id or value.get("subject_id") != subject_id:
            raise _denied("OA authority identity does not match the requested subject")
        revision_hash = str(value.get("revision_hash") or "")
        if not _REVISION_HASH.fullmatch(revision_hash):
            raise _unavailable("OA effective authorization revision is malformed")
        roles = value.get("roles")
        scopes = value.get("scopes")
        if (
            isinstance(roles, (str, bytes))
            or not isinstance(roles, Sequence)
            or isinstance(scopes, (str, bytes))
            or not isinstance(scopes, Sequence)
        ):
            raise _unavailable("OA effective authorization is malformed")
        return {
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "roles": sorted(str(item) for item in roles),
            "scopes": sorted(str(item) for item in scopes),
            "revision_hash": revision_hash,
        }


def _policy(value: Mapping[str, Any]) -> tuple[str, int, str, list[dict[str, Any]]]:
    if not isinstance(value, Mapping):
        raise _invalid("policy must be an object")
    policy_id = _scoped_id("approval_policy_id", value.get("approval_policy_id"))
    version = _positive_int("policy_version", value.get("version"))
    policy_hash = _hash_ref("policy_hash", value.get("policy_hash"))
    raw_stages = value.get("stages")
    if isinstance(raw_stages, (str, bytes)) or not isinstance(raw_stages, Sequence):
        raise _invalid("policy stages must be a sequence")
    stages: list[dict[str, Any]] = []
    for expected_order, raw in enumerate(raw_stages, start=1):
        if not isinstance(raw, Mapping):
            raise _invalid("policy stage must be an object")
        execution_order = _positive_int("execution_order", raw.get("execution_order"))
        if execution_order != expected_order:
            raise _invalid("policy execution order must be contiguous")
        line_type = str(raw.get("line_type") or "").strip().upper()
        if line_type not in {"APPROVAL", "CONSENT"}:
            raise _invalid("policy line type is invalid")
        line_order = _positive_int("line_order", raw.get("line_order"))
        position_type = raw.get("position_type")
        authority_role = raw.get("authority_role")
        if line_type == "APPROVAL":
            if position_type is None or authority_role is not None:
                raise _invalid("approval policy stage is malformed")
            position_type = _scoped_id("position_type", position_type)
        else:
            if authority_role is None or position_type is not None:
                raise _invalid("consent policy stage is malformed")
            authority_role = _scoped_id("authority_role", authority_role)
        stages.append(
            {
                "execution_order": execution_order,
                "line_type": line_type,
                "line_order": line_order,
                "position_type": position_type,
                "authority_role": authority_role,
            }
        )
    if not stages:
        raise _invalid("policy must contain blocking stages")
    return policy_id, version, policy_hash, stages


def _principal_selections(
    values: Sequence[ApprovalLinePrincipalSelection],
) -> dict[tuple[str, int], ApprovalLinePrincipalSelection]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise _invalid("principal selections must be a sequence")
    result: dict[tuple[str, int], ApprovalLinePrincipalSelection] = {}
    for value in values:
        if not isinstance(value, ApprovalLinePrincipalSelection):
            raise _invalid("principal selection is malformed")
        line_type = str(value.line_type).strip().upper()
        if line_type not in {"APPROVAL", "CONSENT"}:
            raise _invalid("principal selection line type is invalid")
        normalized = ApprovalLinePrincipalSelection(
            line_type=line_type,
            line_order=_positive_int("line_order", value.line_order),
            subject_id=_scoped_id("subject_id", value.subject_id),
            manual_change_reason=_text(
                "manual_change_reason", value.manual_change_reason, 1000
            ),
        )
        key = (normalized.line_type, normalized.line_order)
        if key in result:
            raise _invalid("principal selection line identity must be unique")
        result[key] = normalized
    return result


def _references(
    values: Sequence[ApprovalLineReferenceSelection],
) -> tuple[ApprovalLineReferenceSelection, ...]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise _invalid("references must be a sequence")
    if len(values) > 5:
        raise _invalid("reference line exceeds 5 entries")
    result: list[ApprovalLineReferenceSelection] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, ApprovalLineReferenceSelection):
            raise _invalid("reference selection is malformed")
        subject_id = _scoped_id("reference.subject_id", value.subject_id)
        if subject_id in seen:
            raise _invalid("reference recipients must be unique")
        seen.add(subject_id)
        result.append(
            ApprovalLineReferenceSelection(
                subject_id=subject_id,
                manual_change_reason=(
                    _text("manual_change_reason", value.manual_change_reason, 1000)
                    if value.manual_change_reason is not None
                    else None
                ),
            )
        )
    return tuple(result)


def _candidates(
    values: Sequence[Mapping[str, Any]],
    *,
    tenant_id: str,
    expected_role: str,
    excluded_subjects: set[str],
) -> list[dict[str, Any]]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise _unavailable("OA candidate response is malformed")
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, Mapping) or value.get("active") is not True:
            continue
        subject_id = _scoped_id("candidate.subject_id", value.get("subject_id"))
        role = value.get("authority_role", value.get("position_type"))
        if (
            str(role) != expected_role
            or subject_id in excluded_subjects
            or subject_id in seen
        ):
            continue
        seen.add(subject_id)
        result.append(
            {
                "subject_id": subject_id,
                "display_name": _text(
                    "candidate.display_name", value.get("display_name"), 256
                ),
                "authority_role": expected_role,
                "tenant_id": tenant_id,
                "authority_hash": _hash_ref(
                    "candidate.authority_hash", value.get("authority_hash")
                ),
            }
        )
    return sorted(result, key=lambda item: (item["display_name"], item["subject_id"]))


def _choose_candidate(
    candidates: Sequence[Mapping[str, Any]],
    selection: ApprovalLinePrincipalSelection | None,
) -> Mapping[str, Any]:
    if selection is not None:
        match = next(
            (item for item in candidates if item["subject_id"] == selection.subject_id),
            None,
        )
        if match is None:
            raise _denied("Selected principal is not in the fresh candidate set")
        return match
    if len(candidates) != 1:
        raise _unavailable("Approval authority is missing or ambiguous")
    return candidates[0]


def approval_subject_authority_hash(value: Mapping[str, Any]) -> str:
    return semantic_sha256_hash_ref(
        {"domain": "EOS-APPROVAL-SUBJECT-AUTHORITY-V1", **dict(value)}
    )


def _entry_projection(value: ApprovalLineEntryInput) -> dict[str, Any]:
    return {
        "line_type": value.line_type,
        "line_order": value.line_order,
        "execution_order": value.execution_order,
        "routing_mode": value.routing_mode,
        "position_type": value.position_type,
        "principal_ref": value.principal_ref,
        "authority_role": value.authority_role,
        "mandatory": value.mandatory,
        "manually_changed": value.manually_changed,
        "manual_change_reason": value.manual_change_reason,
        "authority_hash": value.authority_hash,
    }


def _project_ids(values: Sequence[str]) -> tuple[str, ...]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise _invalid("project_ids must be a sequence")
    result = tuple(_scoped_id("project_id", value) for value in values)
    if len(result) != len(set(result)):
        raise _invalid("project_ids must be unique")
    return result


def _scoped_id(field: str, value: object) -> str:
    normalized = str(value).strip() if value is not None else ""
    if not _SCOPED_ID.fullmatch(normalized):
        raise _invalid(f"{field} has invalid scoped identity syntax")
    return normalized


def _hash_ref(field: str, value: object) -> str:
    normalized = str(value).strip() if value is not None else ""
    if not _HASH_REF.fullmatch(normalized):
        raise _invalid(f"{field} must be a sha256 hash reference")
    return normalized


def _positive_int(field: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise _invalid(f"{field} must be a positive integer")
    return value


def _text(field: str, value: object, maximum: int) -> str:
    normalized = str(value).strip() if value is not None else ""
    if not normalized or len(normalized) > maximum:
        raise _invalid(f"{field} must contain 1..{maximum} characters")
    return normalized


def _instant(value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("effective_at must be timezone-aware")
    return value.astimezone(UTC)


def _wire_time(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _invalid(detail: str) -> EosApprovalLineAuthorityError:
    return EosApprovalLineAuthorityError(
        "EOS_APPROVAL_LINE_AUTHORITY_INVALID", detail, status_code=422
    )


def _denied(detail: str) -> EosApprovalLineAuthorityError:
    return EosApprovalLineAuthorityError(
        "EOS_APPROVAL_LINE_AUTHORITY_DENIED", detail, status_code=403
    )


def _unavailable(detail: str) -> EosApprovalLineAuthorityError:
    return EosApprovalLineAuthorityError(
        "EOS_APPROVAL_LINE_AUTHORITY_UNAVAILABLE", detail, status_code=503
    )
