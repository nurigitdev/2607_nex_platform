from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from .approval_line_wc import (
    ApprovalLineWcRoutingRequest,
    EosApprovalLineWcError,
    EosApprovalLineWcRouter,
)
from .approval_lines import (
    EosApprovalLineError,
    SqlAlchemyEosApprovalLineRevisionRepository,
)
from .business_proposal_approval import business_proposal_approval_line_revision_id
from .business_proposals import (
    BusinessProposalSubmissionInput,
    EosBusinessProposalError,
    SqlAlchemyEosBusinessProposalRepository,
)
from .scoped_approvals import EosScopedApprovalService, scoped_approval_payload_hash
from .voucher_commands import EosServiceCaller


class EosBusinessProposalLifecycleService:
    """Compose proposal submission with the canonical scoped approval runtime."""

    def __init__(
        self,
        *,
        proposals: SqlAlchemyEosBusinessProposalRepository,
        scoped_approvals: EosScopedApprovalService,
        line_revisions: SqlAlchemyEosApprovalLineRevisionRepository | None = None,
        reference_router: EosApprovalLineWcRouter | None = None,
    ) -> None:
        self._proposals = proposals
        self._scoped_approvals = scoped_approvals
        self._line_revisions = line_revisions
        self._reference_router = reference_router

    def submit(
        self,
        submission: BusinessProposalSubmissionInput,
        *,
        submitted_at: datetime,
    ) -> dict[str, Any]:
        proposal = self._proposals.submit(submission, submitted_at=submitted_at)
        return self._ensure_approval(proposal, routed_at=submitted_at)

    def resume(
        self,
        *,
        tenant_id: str,
        proposal_id: str,
        requester_subject_id: str,
        expected_revision: int,
        expected_preview_hash: str,
        selected_approvers: list[Mapping[str, Any]],
        selected_consents: Sequence[Mapping[str, Any]] = (),
        selected_references: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        proposal = self._proposals.get(
            tenant_id=tenant_id,
            proposal_id=proposal_id,
            requester_subject_id=requester_subject_id,
        )
        if proposal is None:
            raise _conflict("Business proposal replay identity was not found")
        if proposal["state"] not in {"SUBMITTED", "APPROVED", "REJECTED"}:
            raise _conflict("Business proposal is not an admitted submission replay")
        if int(proposal.get("submitted_revision_no") or 0) != expected_revision:
            raise _conflict("Business proposal replay revision conflicts")
        if proposal.get("approval_preview_hash") != expected_preview_hash:
            raise _conflict("Business proposal replay preview conflicts")
        line_revision = self._load_line_revision(proposal)
        if line_revision is None:
            persisted_line = proposal.get("approval_line")
            if (
                not isinstance(persisted_line, list)
                or not _same_selection(persisted_line, selected_approvers)
                or selected_consents
                or selected_references
            ):
                raise _conflict("Business proposal replay approval line conflicts")
        elif not _same_generic_selection(
            line_revision,
            selected_approvers=selected_approvers,
            selected_consents=selected_consents,
            selected_references=selected_references,
        ):
            raise _conflict("Business proposal replay approval line conflicts")
        return self._ensure_approval(proposal, line_revision=line_revision)

    def _ensure_approval(
        self,
        proposal: Mapping[str, Any],
        *,
        line_revision: Mapping[str, Any] | None = None,
        routed_at: datetime | None = None,
    ) -> dict[str, Any]:
        line_revision = line_revision or self._load_line_revision(proposal)
        payload = _scoped_request(proposal, line_revision=line_revision)
        approval = self._scoped_approvals.request_case(
            payload,
            caller=EosServiceCaller(
                "nex-eos-product",
                "nex-eos",
                ("service:call",),
            ),
        )
        case = approval["scoped_approval_case"]
        bound = self._proposals.bind_approval_case(
            tenant_id=proposal["tenant_id"],
            proposal_id=proposal["proposal_id"],
            revision_no=proposal["submitted_revision_no"],
            approval_case_id=case["case_id"],
        )
        reference_receipt = self._route_references(
            bound,
            line_revision=line_revision,
            routed_at=routed_at,
        )
        return {
            **bound,
            "approval_receipt": approval,
            "approval_line_revision": (
                dict(line_revision) if line_revision is not None else None
            ),
            "reference_delivery_receipt": reference_receipt,
        }

    def _load_line_revision(
        self, proposal: Mapping[str, Any]
    ) -> dict[str, Any] | None:
        if self._line_revisions is None:
            return None
        revision_no = int(proposal.get("submitted_revision_no") or 0)
        if revision_no <= 0:
            return None
        try:
            return self._line_revisions.get(
                tenant_id=str(proposal["tenant_id"]),
                line_revision_id=business_proposal_approval_line_revision_id(
                    str(proposal["proposal_id"]), revision_no
                ),
            )
        except EosApprovalLineError as exc:
            raise _conflict(exc.detail) from exc

    def _route_references(
        self,
        proposal: Mapping[str, Any],
        *,
        line_revision: Mapping[str, Any] | None,
        routed_at: datetime | None,
    ) -> dict[str, Any] | None:
        if line_revision is None or not any(
            item.get("line_type") == "REFERENCE"
            for item in line_revision.get("entries", ())
        ):
            return None
        if self._reference_router is None:
            raise _conflict("Business proposal reference routing is unavailable")
        revision = proposal["current_revision"]
        created_at = _reference_routing_time(proposal, routed_at=routed_at)
        project_codes = revision.get("project_codes")
        project_scope = (
            str(project_codes[0])
            if isinstance(project_codes, list) and project_codes
            else f"proposal:{proposal['proposal_id']}"
        )
        try:
            return self._reference_router.route_references(
                ApprovalLineWcRoutingRequest(
                    tenant_id=str(proposal["tenant_id"]),
                    line_revision_id=str(line_revision["line_revision_id"]),
                    business_operation_id=_stable_id(
                        "reference",
                        str(proposal["tenant_id"]),
                        str(proposal["proposal_id"]),
                        int(proposal["submitted_revision_no"]),
                    ),
                    protected_request_ref=(
                        "eos.business-proposal:"
                        f"{proposal['proposal_id']}:revision:"
                        f"{proposal['submitted_revision_no']}"
                    ),
                    title=str(revision["title"]),
                    display_safe_summary={
                        "proposal_no": proposal.get("proposal_no"),
                        "title": revision["title"],
                        "project_codes": list(revision.get("project_codes", ())),
                        "requested_amount": str(revision["requested_amount"]),
                        "currency": revision["original_currency"],
                    },
                    target_org_scope_ref=str(proposal["company_id"]),
                    target_project_scope_ref=project_scope,
                    created_at=created_at.astimezone(UTC),
                )
            )
        except EosApprovalLineWcError as exc:
            raise _conflict(exc.detail) from exc


def _reference_routing_time(
    proposal: Mapping[str, Any], *, routed_at: datetime | None
) -> datetime:
    value: object = routed_at if routed_at is not None else proposal.get("submitted_at")
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise _conflict(
                "Business proposal reference routing time is unavailable"
            ) from exc
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _conflict("Business proposal reference routing time is unavailable")
    return value.astimezone(UTC)


def _scoped_request(
    proposal: Mapping[str, Any],
    *,
    line_revision: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    revision = proposal["current_revision"]
    revision_no = int(proposal["submitted_revision_no"])
    proposal_id = str(proposal["proposal_id"])
    tenant_id = str(proposal["tenant_id"])
    case_id = _stable_id("case", tenant_id, proposal_id, revision_no)
    operation_id = _stable_id("operation", tenant_id, proposal_id, revision_no)
    envelope_id = _stable_id("envelope", tenant_id, proposal_id, revision_no)
    approval_line = proposal.get("approval_line")
    if not isinstance(approval_line, list) or not approval_line:
        raise _conflict("Submitted business proposal has no admitted approval line")
    subject_hash = semantic_sha256_hash_ref(
        {
            "schema_version": "eos_business_proposal_signoff_subject.v1",
            "tenant_id": tenant_id,
            "proposal_id": proposal_id,
            "revision_no": revision_no,
            "content_hash": revision["content_hash"],
            "attachment_manifest_hash": revision["attachment_manifest_hash"],
            "approval_policy_hash": proposal["approval_policy_hash"],
            "approval_line_hash": proposal["approval_line_hash"],
            "normalization_hash": proposal["normalization_hash"],
        }
    )
    purpose = str(revision["purpose"]).strip()
    justification = str(revision["business_justification"]).strip()
    content = (
        purpose
        if purpose == justification
        else "\n\n".join(value for value in (purpose, justification) if value)
    )
    context = {
        "schema_version": "eos_document_signoff_context.v3",
        "envelope_id": envelope_id,
        "approved_document_id": proposal_id,
        "document_revision": revision_no,
        "document_type": revision["document_type"],
        "work_code": revision["work_code"],
        "document_content_hash": revision["content_hash"],
        "attachment_manifest_hash": revision["attachment_manifest_hash"],
        "approved_amount": revision["requested_amount"],
        "approved_currency": revision["original_currency"],
        "tolerance_policy_hash": None,
        "valid_from": revision["valid_from"],
        "valid_until": revision["valid_until"],
        "subject_hash": subject_hash,
        "allowed_project_codes": list(revision["project_codes"]),
        "display_snapshot": {
            "schema_version": "eos_document_signoff_display_snapshot.v1",
            "title": revision["title"],
            "content": content,
            "attachments": [
                {
                    key: item[key]
                    for key in (
                        "attachment_batch_id",
                        "attachment_id",
                        "display_name",
                        "object_ref",
                        "size",
                        "media_type",
                        "content_hash",
                    )
                }
                for item in revision["attachment_manifest"]
                if all(
                    key in item
                    for key in (
                        "attachment_batch_id",
                        "attachment_id",
                        "display_name",
                    )
                )
            ],
        },
    }
    if revision["scope_type"] == "COMPANY":
        context = {
            key: value
            for key, value in context.items()
            if key != "allowed_project_codes"
        }
        context.pop("display_snapshot")
        context["schema_version"] = "eos_document_signoff_context.v1"
    nominations = _stage_nominations(
        approval_line,
        line_revision=line_revision,
        approval_line_hash=str(proposal["approval_line_hash"]),
    )
    payload: dict[str, Any] = {
        "schema_version": "eos_scoped_approval_request.v2",
        "tenant_id": tenant_id,
        "business_operation_id": operation_id,
        "idempotency_key": (
            f"business-proposal:{proposal_id}:revision:{revision_no}:signoff"
        ),
        "case": {
            "tenant_id": tenant_id,
            "case_id": case_id,
            "company_id": proposal["company_id"],
            "purpose": "DOCUMENT_SIGNOFF",
            "scope_type": revision["scope_type"],
            "project_ids": list(revision["project_ids"]),
            "subject_ref": (
                f"mybee.business-proposal:{proposal_id}:revision:{revision_no}"
            ),
            "subject_revision": revision_no,
            "subject_hash": subject_hash,
            "requester_subject_id": proposal["requester_subject_id"],
            "approval_policy_id": proposal["approval_policy_id"],
            "correlation_id": f"proposal:{proposal_id}:revision:{revision_no}",
            "causation_id": f"proposal-submit:{proposal_id}:revision:{revision_no}",
            "expires_at": revision["valid_until"],
            "stage_nominations": nominations,
            "document_signoff_context": context,
        },
    }
    payload["payload_hash"] = scoped_approval_payload_hash(payload)
    return payload


def _stage_nominations(
    approval_line: Sequence[Mapping[str, Any]],
    *,
    line_revision: Mapping[str, Any] | None,
    approval_line_hash: str,
) -> list[dict[str, Any]]:
    if line_revision is None:
        return [
            {
                "stage_order": item["stage_order"],
                "position_type": item["position_type"],
                "subject_id": item["subject_id"],
                "authority_hash": item["authority_hash"],
                "approval_line_hash": approval_line_hash,
            }
            for item in approval_line
        ]
    if line_revision.get("semantic_hash") != approval_line_hash:
        raise _conflict("Business proposal line revision hash conflicts")
    entries = line_revision.get("entries")
    if not isinstance(entries, list):
        raise _conflict("Business proposal line revision is malformed")
    nominations: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, Mapping) or entry.get("line_type") == "REFERENCE":
            continue
        if entry.get("line_type") == "APPROVAL":
            nominations.append(
                {
                    "stage_order": int(entry["execution_order"]),
                    "position_type": str(entry["position_type"]),
                    "subject_id": str(entry["principal_ref"]),
                    "authority_hash": str(entry["authority_hash"]),
                    "approval_line_hash": approval_line_hash,
                }
            )
        elif entry.get("routing_mode") == "DIRECT_PRINCIPAL":
            nominations.append(
                {
                    "stage_order": int(entry["execution_order"]),
                    "line_order": int(entry["line_order"]),
                    "line_type": "CONSENT",
                    "routing_mode": "DIRECT_PRINCIPAL",
                    "authority_role": str(entry["authority_role"]),
                    "subject_id": str(entry["principal_ref"]),
                    "authority_hash": str(entry["authority_hash"]),
                    "approval_line_hash": approval_line_hash,
                }
            )
    return nominations


def _stable_id(kind: str, tenant_id: str, proposal_id: str, revision_no: int) -> str:
    return str(
        uuid5(
            NAMESPACE_URL,
            "https://nex-platform.local/eos/business-proposal/"
            f"{kind}/{tenant_id}/{proposal_id}/{revision_no}",
        )
    )


def _same_selection(
    persisted_line: list[Mapping[str, Any]],
    requested_line: list[Mapping[str, Any]],
) -> bool:
    if len(persisted_line) != len(requested_line):
        return False
    return all(
        int(persisted.get("stage_order", 0)) == index
        and int(requested.get("stage_order", 0)) == index
        and persisted.get("subject_id") == requested.get("subject_id")
        for index, (persisted, requested) in enumerate(
            zip(persisted_line, requested_line, strict=True), start=1
        )
    )


def _same_generic_selection(
    line_revision: Mapping[str, Any],
    *,
    selected_approvers: Sequence[Mapping[str, Any]],
    selected_consents: Sequence[Mapping[str, Any]],
    selected_references: Sequence[Mapping[str, Any]],
) -> bool:
    entries = line_revision.get("entries")
    if not isinstance(entries, list):
        return False
    approval_subjects = [
        str(item.get("principal_ref"))
        for item in entries
        if isinstance(item, Mapping) and item.get("line_type") == "APPROVAL"
    ]
    requested_approvers = [
        str(item.get("subject_id"))
        for item in selected_approvers
        if isinstance(item, Mapping)
    ]
    direct_consent = {
        int(item["line_order"]): str(item["principal_ref"])
        for item in entries
        if isinstance(item, Mapping)
        and item.get("line_type") == "CONSENT"
        and item.get("routing_mode") == "DIRECT_PRINCIPAL"
    }
    requested_consent = {
        int(item.get("line_order", 0)): str(item.get("subject_id"))
        for item in selected_consents
        if isinstance(item, Mapping)
    }
    reference_subjects = [
        str(item.get("principal_ref"))
        for item in entries
        if isinstance(item, Mapping) and item.get("line_type") == "REFERENCE"
    ]
    requested_references = [
        str(item.get("subject_id"))
        for item in selected_references
        if isinstance(item, Mapping)
    ]
    return (
        approval_subjects == requested_approvers
        and direct_consent == requested_consent
        and reference_subjects == requested_references
    )


def _conflict(detail: str) -> EosBusinessProposalError:
    return EosBusinessProposalError(
        "BUSINESS_PROPOSAL_CONFLICT",
        detail,
        status_code=409,
    )


__all__ = ["EosBusinessProposalLifecycleService"]
