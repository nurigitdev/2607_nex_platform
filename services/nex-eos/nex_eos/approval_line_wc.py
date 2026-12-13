from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from nex_runtime.semantic_hashes import canonical_json, semantic_sha256_hash_ref

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_HASH_REF = re.compile(r"^sha256:[0-9a-f]{64}$")
_TERMINAL_STATES = frozenset({"APPROVED", "REJECTED", "CANCELLED"})


class ApprovalLineRevisionSource(Protocol):
    def get(
        self, *, tenant_id: str, line_revision_id: str
    ) -> Mapping[str, Any] | None: ...


class ApprovalLineProgressSource(Protocol):
    def load_progress(
        self, *, tenant_id: str, line_revision_id: str
    ) -> Mapping[str, Any]: ...


class ApprovalLineWcClient(Protocol):
    def create_or_get(self, work_item: Mapping[str, Any]) -> Mapping[str, Any]: ...


class EosApprovalLineWcError(RuntimeError):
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
class ApprovalLineWcRoutingRequest:
    tenant_id: str
    line_revision_id: str
    business_operation_id: str
    protected_request_ref: str
    title: str
    display_safe_summary: Mapping[str, Any]
    target_org_scope_ref: str
    target_project_scope_ref: str
    created_at: datetime
    expires_at: datetime | None = None


class EosApprovalLineWcRouter:
    def __init__(
        self,
        *,
        line_revisions: ApprovalLineRevisionSource,
        progress: ApprovalLineProgressSource | None,
        wc_client: ApprovalLineWcClient,
    ) -> None:
        self._line_revisions = line_revisions
        self._progress = progress
        self._wc_client = wc_client

    def route(self, request: ApprovalLineWcRoutingRequest) -> dict[str, Any]:
        admitted, frozen = self._admit(request)
        if self._progress is None:
            raise _unavailable("Approval line progress is unavailable")
        try:
            progress = dict(
                self._progress.load_progress(
                    tenant_id=admitted["tenant_id"],
                    line_revision_id=admitted["line_revision_id"],
                )
            )
        except EosApprovalLineWcError:
            raise
        except Exception as exc:
            raise _unavailable("Approval line progress is unavailable") from exc
        state, active_order = _progress(progress, frozen)

        references = tuple(
            self._publish(
                _work_item(
                    request=admitted,
                    revision=frozen,
                    entry=entry,
                    participation="REFERENCE",
                )
            )
            for entry in frozen["entries"]
            if entry["line_type"] == "REFERENCE"
        )
        active_gate = None
        if state == "PENDING":
            entry = next(
                (
                    item
                    for item in frozen["entries"]
                    if item.get("execution_order") == active_order
                ),
                None,
            )
            if entry is None or entry["line_type"] == "REFERENCE":
                raise _conflict("Active execution order has no frozen blocking entry")
            active_gate = self._publish(
                _work_item(
                    request=admitted,
                    revision=frozen,
                    entry=entry,
                    participation="DECISION",
                )
            )

        semantic = {
            "schema_version": "eos_approval_line_wc_route.v1",
            "tenant_id": admitted["tenant_id"],
            "line_revision_id": admitted["line_revision_id"],
            "line_revision_hash": frozen["semantic_hash"],
            "state": state,
            "active_execution_order": active_order,
            "active_gate": active_gate,
            "references": references,
        }
        return {**semantic, "route_hash": semantic_sha256_hash_ref(semantic)}

    def route_references(
        self, request: ApprovalLineWcRoutingRequest
    ) -> dict[str, Any]:
        admitted, frozen = self._admit(request)
        references = tuple(
            self._publish(
                _work_item(
                    request=admitted,
                    revision=frozen,
                    entry=entry,
                    participation="REFERENCE",
                )
            )
            for entry in frozen["entries"]
            if entry["line_type"] == "REFERENCE"
        )
        semantic = {
            "schema_version": "eos_approval_line_wc_reference_route.v1",
            "tenant_id": admitted["tenant_id"],
            "line_revision_id": admitted["line_revision_id"],
            "line_revision_hash": frozen["semantic_hash"],
            "references": references,
        }
        return {**semantic, "route_hash": semantic_sha256_hash_ref(semantic)}

    def _admit(
        self, request: ApprovalLineWcRoutingRequest
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        admitted = _request(request)
        try:
            revision = self._line_revisions.get(
                tenant_id=admitted["tenant_id"],
                line_revision_id=admitted["line_revision_id"],
            )
        except Exception as exc:
            raise _unavailable(
                "Approval line revision persistence is unavailable"
            ) from exc
        if revision is None:
            raise _not_found("Approval line revision was not found")
        return admitted, _revision(revision, admitted)

    def _publish(self, work_item: Mapping[str, Any]) -> dict[str, Any]:
        try:
            result = self._wc_client.create_or_get(work_item)
        except EosApprovalLineWcError:
            raise
        except Exception as exc:
            raise _unavailable("WC participation delivery is unavailable") from exc
        if not isinstance(result, Mapping):
            raise _unavailable("WC participation delivery response is malformed")
        saved = result.get("work_item")
        created = result.get("created")
        if not isinstance(saved, Mapping) or not isinstance(created, bool):
            raise _unavailable("WC participation delivery response is malformed")
        for field in (
            "tenant_id",
            "approval_work_item_id",
            "source_ref",
            "semantic_hash",
            "routing_mode",
        ):
            if saved.get(field) != work_item.get(field):
                raise _unavailable("WC participation delivery lineage is malformed")
        return {
            "work_item": dict(saved),
            "created": created,
        }


def deterministic_approval_line_work_item_id(
    *, tenant_id: str, line_revision_id: str, line_type: str, line_order: int
) -> str:
    return str(
        uuid5(
            NAMESPACE_URL,
            "https://nex-platform.local/wc/approval-line/"
            f"{tenant_id}/{line_revision_id}/{line_type}/{line_order}",
        )
    )


def _request(value: object) -> dict[str, Any]:
    if not isinstance(value, ApprovalLineWcRoutingRequest):
        raise _invalid("request must be ApprovalLineWcRoutingRequest")
    created_at = _instant("created_at", value.created_at)
    expires_at = (
        _instant("expires_at", value.expires_at)
        if value.expires_at is not None
        else None
    )
    if expires_at is not None and expires_at <= created_at:
        raise _invalid("expires_at must follow created_at")
    if not isinstance(value.display_safe_summary, Mapping):
        raise _invalid("display_safe_summary must be an object")
    summary = canonical_json(dict(value.display_safe_summary))
    if len(summary) > 2000:
        raise _invalid("display_safe_summary exceeds 2000 characters")
    return {
        "tenant_id": _scoped("tenant_id", value.tenant_id),
        "line_revision_id": _uuid("line_revision_id", value.line_revision_id),
        "business_operation_id": _scoped(
            "business_operation_id", value.business_operation_id
        ),
        "protected_request_ref": _bounded(
            "protected_request_ref", value.protected_request_ref, 512
        ),
        "title": _bounded("title", value.title, 300),
        "display_safe_summary": summary,
        "target_org_scope_ref": _scoped(
            "target_org_scope_ref", value.target_org_scope_ref
        ),
        "target_project_scope_ref": _scoped(
            "target_project_scope_ref", value.target_project_scope_ref
        ),
        "created_at": created_at,
        "expires_at": expires_at,
    }


def _revision(value: Mapping[str, Any], request: Mapping[str, Any]) -> dict[str, Any]:
    if value.get("tenant_id") != request["tenant_id"]:
        raise _conflict("Approval line revision tenant does not match")
    if str(value.get("line_revision_id")) != request["line_revision_id"]:
        raise _conflict("Approval line revision identity does not match")
    requester = _scoped("requester_subject_id", value.get("requester_subject_id"))
    semantic_hash = _hash("semantic_hash", value.get("semantic_hash"))
    raw_entries = value.get("entries")
    if not isinstance(raw_entries, list):
        raise _conflict("Approval line revision entries are malformed")
    entries = tuple(_entry(item) for item in raw_entries)
    if not entries:
        raise _conflict("Approval line revision has no entries")
    return {
        **dict(value),
        "requester_subject_id": requester,
        "semantic_hash": semantic_hash,
        "entries": entries,
    }


def _entry(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _conflict("Approval line entry is malformed")
    line_type = str(value.get("line_type") or "")
    routing_mode = str(value.get("routing_mode") or "")
    line_order = _positive("line_order", value.get("line_order"))
    execution_order = value.get("execution_order")
    if execution_order is not None:
        execution_order = _positive("execution_order", execution_order)
    principal = value.get("principal_ref")
    authority_role = value.get("authority_role")
    position_type = value.get("position_type")
    if line_type == "APPROVAL":
        valid = (
            routing_mode == "ORGANIZATION_LADDER"
            and principal is not None
            and position_type is not None
            and authority_role is None
            and execution_order is not None
        )
    elif line_type == "CONSENT":
        valid = (
            routing_mode in {"DIRECT_PRINCIPAL", "AUTHORITY_ROLE"}
            and authority_role is not None
            and execution_order is not None
            and ((routing_mode == "DIRECT_PRINCIPAL") == (principal is not None))
        )
    elif line_type == "REFERENCE":
        valid = (
            routing_mode == "REFERENCE"
            and principal is not None
            and authority_role is None
            and execution_order is None
        )
    else:
        valid = False
    if not valid:
        raise _conflict("Approval line entry routing is malformed")
    return {
        **dict(value),
        "line_type": line_type,
        "line_order": line_order,
        "execution_order": execution_order,
        "routing_mode": routing_mode,
        "principal_ref": (
            _scoped("principal_ref", principal) if principal is not None else None
        ),
        "authority_role": (
            _scoped("authority_role", authority_role)
            if authority_role is not None
            else None
        ),
        "position_type": (
            _scoped("position_type", position_type)
            if position_type is not None
            else None
        ),
        "authority_hash": _hash("authority_hash", value.get("authority_hash")),
    }


def _progress(
    value: Mapping[str, Any], revision: Mapping[str, Any]
) -> tuple[str, int | None]:
    if value.get("line_revision_hash") != revision["semantic_hash"]:
        raise _conflict("Approval line progress revision hash does not match")
    state = str(value.get("state") or "")
    active = value.get("active_execution_order")
    if state == "PENDING":
        return state, _positive("active_execution_order", active)
    if state in _TERMINAL_STATES and active is None:
        return state, None
    raise _conflict("Approval line progress state is malformed")


def _work_item(
    *,
    request: Mapping[str, Any],
    revision: Mapping[str, Any],
    entry: Mapping[str, Any],
    participation: str,
) -> dict[str, Any]:
    line_type = str(entry["line_type"])
    line_order = int(entry["line_order"])
    source_ref = (
        f"eos.approval-line:{request['line_revision_id']}:"
        f"{line_type.lower()}:{line_order}"
    )
    if participation == "REFERENCE":
        wc_routing = "REFERENCE"
        target = entry["principal_ref"]
        role = None
    elif line_type == "APPROVAL":
        wc_routing = "LEGACY_TARGETS"
        target = entry["principal_ref"]
        role = None
    elif entry["routing_mode"] == "DIRECT_PRINCIPAL":
        wc_routing = "DIRECT_PRINCIPAL"
        target = entry["principal_ref"]
        role = entry["authority_role"]
    else:
        wc_routing = "AUTHORITY_ROLE_POOL"
        target = None
        role = entry["authority_role"]
    semantic = {
        "schema_version": "eos_approval_line_wc_binding.v1",
        "tenant_id": request["tenant_id"],
        "line_revision_id": request["line_revision_id"],
        "line_revision_hash": revision["semantic_hash"],
        "requester_subject_id": revision["requester_subject_id"],
        "entry": dict(entry),
        "business_operation_id": request["business_operation_id"],
        "protected_request_ref": request["protected_request_ref"],
    }
    return {
        "schema_version": "wc_approval_work_item.v1",
        "tenant_id": request["tenant_id"],
        "approval_work_item_id": deterministic_approval_line_work_item_id(
            tenant_id=request["tenant_id"],
            line_revision_id=request["line_revision_id"],
            line_type=line_type,
            line_order=line_order,
        ),
        "approval_domain": "BUSINESS_FORMAL",
        "source_ref": source_ref,
        "semantic_hash": semantic_sha256_hash_ref(semantic),
        "title": request["title"],
        "display_safe_summary": request["display_safe_summary"],
        "approval_provider_type": "EOS",
        "approval_target_ref": source_ref,
        "routing_mode": wc_routing,
        "required_authority_role_ref": role,
        "requester_subject_ref": revision["requester_subject_id"],
        "target_approver_ref": target,
        "target_role_ref": role or entry.get("position_type"),
        "target_org_scope_ref": request["target_org_scope_ref"],
        "target_project_scope_ref": request["target_project_scope_ref"],
        "agent_execution_id": None,
        "executable_step_id": None,
        "nsl_execution_id": None,
        "business_operation_id": request["business_operation_id"],
        "approval_request_id": None,
        "protected_request_ref": request["protected_request_ref"],
        "resume_target_ref": f"eos.approval-line:{request['line_revision_id']}",
        "state": "PENDING",
        "created_at": _wire_time(request["created_at"]),
        "expires_at": (
            _wire_time(request["expires_at"])
            if request["expires_at"] is not None
            else None
        ),
        "version": 1,
    }


def _scoped(field: str, value: object) -> str:
    normalized = str(value).strip() if value is not None else ""
    if not _SCOPED_ID.fullmatch(normalized):
        raise _invalid(f"{field} has invalid scoped identity syntax")
    return normalized


def _uuid(field: str, value: object) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise _invalid(f"{field} must be a UUID") from exc


def _hash(field: str, value: object) -> str:
    normalized = str(value or "")
    if not _HASH_REF.fullmatch(normalized):
        raise _conflict(f"{field} is malformed")
    return normalized


def _positive(field: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise _conflict(f"{field} must be a positive integer")
    return value


def _bounded(field: str, value: object, maximum: int) -> str:
    normalized = str(value).strip() if value is not None else ""
    if not normalized or len(normalized) > maximum:
        raise _invalid(f"{field} must contain 1..{maximum} characters")
    return normalized


def _instant(field: str, value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid(f"{field} must be timezone-aware")
    return value.astimezone(UTC)


def _wire_time(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _invalid(detail: str) -> EosApprovalLineWcError:
    return EosApprovalLineWcError(
        "EOS_APPROVAL_LINE_WC_INVALID", detail, status_code=422
    )


def _not_found(detail: str) -> EosApprovalLineWcError:
    return EosApprovalLineWcError(
        "EOS_APPROVAL_LINE_WC_NOT_FOUND", detail, status_code=404
    )


def _conflict(detail: str) -> EosApprovalLineWcError:
    return EosApprovalLineWcError(
        "EOS_APPROVAL_LINE_WC_CONFLICT", detail, status_code=409
    )


def _unavailable(detail: str) -> EosApprovalLineWcError:
    return EosApprovalLineWcError(
        "EOS_APPROVAL_LINE_WC_UNAVAILABLE",
        detail,
        status_code=503,
        retryable=True,
    )
