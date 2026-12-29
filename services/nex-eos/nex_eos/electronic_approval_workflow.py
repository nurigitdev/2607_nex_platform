from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import NAMESPACE_URL, uuid5

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref

from .approval_policies import SqlAlchemyEosApprovalPolicyRepository
from .business_proposal_approval import ApprovalCandidateAuthoritySource
from .electronic_approval_catalog import (
    SqlAlchemyEosElectronicApprovalCatalogRepository,
)
from .electronic_approval_documents import (
    ElectronicApprovalDocumentSubmissionInput,
    EosElectronicApprovalDocumentError,
    SqlAlchemyEosElectronicApprovalDocumentRepository,
    electronic_document_subject_hash,
)
from .projects import SqlAlchemyEosProjectRepository
from .scoped_approvals import EosScopedApprovalService, scoped_approval_payload_hash
from .voucher_commands import EosServiceCaller


class ElectronicApprovalWorkflowError(RuntimeError):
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


class ElectronicApprovalDocumentSource(Protocol):
    def get_owner(
        self, *, tenant_id: str, document_id: str, owner_subject_id: str
    ) -> dict[str, Any] | None: ...


class EosElectronicApprovalWorkflowService:
    """Compose non-financial draft review with the canonical approval runtime."""

    def __init__(
        self,
        *,
        documents: SqlAlchemyEosElectronicApprovalDocumentRepository,
        catalog: SqlAlchemyEosElectronicApprovalCatalogRepository,
        policies: SqlAlchemyEosApprovalPolicyRepository,
        candidates: ApprovalCandidateAuthoritySource,
        scoped_approvals: EosScopedApprovalService,
        projects: SqlAlchemyEosProjectRepository,
        authorization_source=None,
    ) -> None:
        self._documents = documents
        self._catalog = catalog
        self._policies = policies
        self._candidates = candidates
        self._scoped_approvals = scoped_approvals
        self._projects = projects
        self._authorization_source = authorization_source

    def preview(
        self,
        *,
        tenant_id: str,
        document_id: str,
        owner_subject_id: str,
        effective_at: datetime,
    ) -> dict[str, Any]:
        at = _instant(effective_at)
        document = self._required_document(
            tenant_id=tenant_id,
            document_id=document_id,
            owner_subject_id=owner_subject_id,
        )
        if document["state"] != "DRAFT":
            raise _conflict("Only a draft document can be previewed")
        definition = self._catalog.get_definition(
            tenant_id=tenant_id,
            definition_id=document["definition_id"],
        )
        if definition is None:
            raise _unavailable("Document definition is unavailable")
        policy_ref = definition.get("approval_policy_ref")
        if not isinstance(policy_ref, str) or not policy_ref:
            raise _unavailable("Document approval policy is unavailable")
        requester_action = _required_text(
            "definition.oa_action", definition.get("oa_action")
        )
        policy = self._policies.get_policy(
            tenant_id=tenant_id,
            approval_policy_id=policy_ref,
        )
        if policy is None or policy.get("status") != "ACTIVE":
            raise _unavailable("Active document approval policy is unavailable")
        stages = _stages(policy)
        project_ids = self._project_ids(document)
        required_stages = []
        for stage in stages:
            candidates: list[dict[str, Any]] = []
            if stage["line_type"] == "APPROVAL":
                candidates = self._eligible_candidates(
                    tenant_id=tenant_id,
                    company_id=document["company_id"],
                    project_ids=project_ids,
                    requester_subject_id=owner_subject_id,
                    stage=stage,
                    effective_at=at,
                )
                from nex_runtime.organization_history_contracts import (
                    HISTORY_DOCUMENT_TYPE,
                    HISTORY_REVIEW_SCOPE,
                )

                if document.get("document_type_code") == HISTORY_DOCUMENT_TYPE:
                    if self._authorization_source is None:
                        raise _unavailable(
                            "Current historical review authority is unavailable"
                        )
                    allowed = []
                    for candidate in candidates:
                        try:
                            authority = (
                                self._authorization_source.effective_authorization(
                                    tenant_id=tenant_id,
                                    subject_id=candidate["subject_id"],
                                )
                            )
                        except Exception as exc:
                            from .authorization import AuthorizationSubjectDenied

                            if isinstance(exc, AuthorizationSubjectDenied):
                                continue
                            raise _unavailable(
                                "Current historical review authority is unavailable"
                            ) from exc
                        if (
                            not isinstance(authority, Mapping)
                            or authority.get("tenant_id") != tenant_id
                            or authority.get("subject_id") != candidate["subject_id"]
                            or not isinstance(
                                authority.get("scopes"), (list, tuple, set, frozenset)
                            )
                        ):
                            raise _unavailable(
                                "Current historical review authority is invalid"
                            )
                        if (
                            authority.get("active") is True
                            and HISTORY_REVIEW_SCOPE in authority["scopes"]
                        ):
                            allowed.append(candidate)
                    candidates = allowed
                if not candidates:
                    raise _unavailable(
                        "No active OA candidate is eligible for stage "
                        f"{stage['stage_order']}"
                    )
            required_stages.append({**stage, "candidates": candidates})
        semantics = {
            "schema_version": "eos_ea_document_approval_preview.v1",
            "tenant_id": tenant_id,
            "document_id": document_id,
            "revision_no": document["current_revision_no"],
            "document_version": document["version"],
            "content_hash": document["current_revision"]["content_hash"],
            "definition_digest": document["current_revision"]["definition_digest"],
            "approval_policy_id": policy["approval_policy_id"],
            "approval_policy_hash": policy["policy_hash"],
            "requester_action": requester_action,
            "candidate_evidence_hash": semantic_sha256_hash_ref(required_stages),
            "effective_at": _wire_instant(at),
        }
        return {
            **semantics,
            "preview_hash": semantic_sha256_hash_ref(semantics),
            "required_stages": required_stages,
        }

    def select_line(
        self,
        *,
        preview: Mapping[str, Any],
        preview_hash: str,
        revision_no: int,
        selected_approvers: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        expected_hash = _hash_ref("preview_hash", preview.get("preview_hash"))
        if _hash_ref("preview_hash", preview_hash) != expected_hash:
            raise _conflict("Approval preview is stale")
        if int(preview.get("revision_no", 0)) != _positive_int(
            "revision_no", revision_no
        ):
            raise _conflict("Approval revision is stale")
        required = preview.get("required_stages")
        if not isinstance(required, list) or not required:
            raise _invalid("Approval preview has no stages")
        selected = _selected(selected_approvers)
        approval_stages = [
            stage
            for stage in required
            if isinstance(stage, Mapping) and stage.get("line_type") == "APPROVAL"
        ]
        if len(selected) != len(approval_stages):
            raise _invalid("Exactly one approver is required for every approval stage")
        selected_by_order = {item["stage_order"]: item for item in selected}
        if len(selected_by_order) != len(selected):
            raise _invalid("Selected approval stages must be unique")
        admitted = []
        consents = []
        for expected_order, stage in enumerate(required, start=1):
            if (
                not isinstance(stage, Mapping)
                or stage.get("stage_order") != expected_order
            ):
                raise _invalid("Approval stages must be contiguous and ordered")
            if stage.get("line_type") == "CONSENT":
                consents.append(
                    {
                        "stage_order": expected_order,
                        "line_type": "CONSENT",
                        "line_order": stage["line_order"],
                        "routing_mode": "AUTHORITY_ROLE",
                        "authority_role": stage["authority_role"],
                    }
                )
                continue
            choice = selected_by_order.get(expected_order)
            if choice is None:
                raise _invalid("Every approval stage requires one selected approver")
            candidates = stage.get("candidates")
            if not isinstance(candidates, list):
                raise _invalid("Approval candidate evidence is malformed")
            candidate = next(
                (
                    item
                    for item in candidates
                    if isinstance(item, Mapping)
                    and item.get("subject_id") == choice["subject_id"]
                ),
                None,
            )
            if candidate is None:
                raise _denied("Selected approver is not in the fresh OA candidate set")
            admitted.append(
                {
                    "stage_order": expected_order,
                    "line_type": "APPROVAL",
                    "line_order": stage["line_order"],
                    "position_type": stage["position_type"],
                    "subject_id": choice["subject_id"],
                    "display_name": candidate["display_name"],
                    "authority_hash": candidate["authority_hash"],
                }
            )
        semantics = {
            "schema_version": "eos_ea_document_approval_line.v1",
            "tenant_id": preview["tenant_id"],
            "document_id": preview["document_id"],
            "revision_no": preview["revision_no"],
            "preview_hash": expected_hash,
            "approval_policy_id": preview["approval_policy_id"],
            "approval_policy_hash": preview["approval_policy_hash"],
            "candidate_evidence_hash": preview["candidate_evidence_hash"],
            "approvers": admitted,
            "consents": consents,
        }
        return {**semantics, "approval_line_hash": semantic_sha256_hash_ref(semantics)}

    def submit(
        self,
        *,
        tenant_id: str,
        document_id: str,
        owner_subject_id: str,
        expected_version: int,
        expected_revision: int,
        content_hash: str,
        effective_at: datetime,
        preview_hash: str,
        selected_approvers: Sequence[Mapping[str, Any]],
        session=None,
    ) -> dict[str, Any]:
        if session is None:
            from nex_runtime.hr_leave_cancellation_contracts import (
                CANCELLATION_OPERATION,
            )

            document = self._required_document(
                tenant_id=tenant_id,
                document_id=document_id,
                owner_subject_id=owner_subject_id,
            )
            if document.get("document_type_code") == CANCELLATION_OPERATION:
                raise _denied("Cancellation requires owner preparation admission")
        preview = self.preview(
            tenant_id=tenant_id,
            document_id=document_id,
            owner_subject_id=owner_subject_id,
            effective_at=effective_at,
        )
        line = self.select_line(
            preview=preview,
            preview_hash=preview_hash,
            revision_no=expected_revision,
            selected_approvers=selected_approvers,
        )
        case_id = _stable_id("case", tenant_id, document_id, expected_revision)
        documents = self._documents
        if session is not None:
            from sqlalchemy.orm import sessionmaker

            documents = SqlAlchemyEosElectronicApprovalDocumentRepository(
                sessionmaker(
                    bind=session.connection(), join_transaction_mode="rollback_only"
                )
            )
        try:
            document = documents.submit(
                ElectronicApprovalDocumentSubmissionInput(
                    tenant_id=tenant_id,
                    document_id=document_id,
                    owner_subject_id=owner_subject_id,
                    expected_version=expected_version,
                    expected_revision=expected_revision,
                    content_hash=content_hash,
                    approval_case_id=case_id,
                    approval_line_hash=line["approval_line_hash"],
                ),
                submitted_at=effective_at,
            )
        except EosElectronicApprovalDocumentError as exc:
            raise ElectronicApprovalWorkflowError(
                exc.error_code,
                exc.detail,
                status_code=exc.status_code,
                retryable=exc.retryable,
            ) from exc
        payload = self._scoped_request(document, preview=preview, line=line)
        caller = EosServiceCaller("nex-eos-product", "nex-eos", ("service:call",))
        approval = (
            self._scoped_approvals.request_case(payload, caller=caller)
            if session is None
            else self._scoped_approvals.request_case_in_session(
                session, payload, caller=caller
            )
        )
        return {**document, "approval_receipt": approval, "approval_line": line}

    def _required_document(
        self, *, tenant_id: str, document_id: str, owner_subject_id: str
    ) -> dict[str, Any]:
        document = self._documents.get_owner(
            tenant_id=tenant_id,
            document_id=document_id,
            owner_subject_id=owner_subject_id,
        )
        if document is None:
            raise _not_found("Electronic approval document was not found")
        return document

    def _project_ids(self, document: Mapping[str, Any]) -> list[str]:
        project_code = document["current_revision"].get("project_code")
        if project_code is None:
            return []
        project = self._projects.get_project_by_code(
            tenant_id=document["tenant_id"],
            project_code=project_code,
            active_only=True,
        )
        if project is None:
            raise _unavailable("Active Project authority is unavailable")
        return [str(project["project_id"])]

    def _eligible_candidates(
        self,
        *,
        tenant_id: str,
        company_id: str,
        project_ids: Sequence[str],
        requester_subject_id: str,
        stage: Mapping[str, Any],
        effective_at: datetime,
    ) -> list[dict[str, Any]]:
        try:
            raw = self._candidates.list_eligible_candidates(
                tenant_id=tenant_id,
                company_id=company_id,
                project_ids=project_ids,
                position_type=str(stage["position_type"]),
                effective_at=effective_at,
                requester_subject_id=requester_subject_id,
            )
        except Exception as exc:
            raise _unavailable("OA approver candidate authority is unavailable") from exc
        result = []
        seen = set()
        for value in raw:
            if not isinstance(value, Mapping) or value.get("active") is not True:
                continue
            subject_id = _required_text("candidate.subject_id", value.get("subject_id"))
            if subject_id in seen or (
                stage.get("separation_policy") == "REQUESTER_EXCLUDED"
                and subject_id == requester_subject_id
            ):
                continue
            if value.get("position_type") != stage["position_type"]:
                continue
            seen.add(subject_id)
            result.append(
                {
                    "subject_id": subject_id,
                    "display_name": _required_text(
                        "candidate.display_name", value.get("display_name")
                    ),
                    "authority_hash": _hash_ref(
                        "candidate.authority_hash", value.get("authority_hash")
                    ),
                }
            )
        return sorted(result, key=lambda item: (item["display_name"], item["subject_id"]))

    def _scoped_request(
        self,
        document: Mapping[str, Any],
        *,
        preview: Mapping[str, Any],
        line: Mapping[str, Any],
    ) -> dict[str, Any]:
        tenant_id = str(document["tenant_id"])
        document_id = str(document["document_id"])
        revision_no = int(document["submitted_revision_no"])
        project_ids = self._project_ids(document)
        subject_hash = electronic_document_subject_hash(
            {**document, "approval_line_hash": line["approval_line_hash"]},
            preview["approval_policy_hash"],
        )
        payload = {
            "schema_version": "eos_scoped_approval_request.v2",
            "tenant_id": tenant_id,
            "business_operation_id": _stable_id(
                "operation", tenant_id, document_id, revision_no
            ),
            "idempotency_key": f"ea-document:{document_id}:revision:{revision_no}:signoff",
            "case": {
                "tenant_id": tenant_id,
                "case_id": document["approval_case_id"],
                "company_id": document["company_id"],
                "purpose": "DOCUMENT_SIGNOFF",
                "scope_type": "PROJECT" if project_ids else "COMPANY",
                "project_ids": project_ids,
                "subject_ref": f"mybee.ea-document:{document_id}:revision:{revision_no}",
                "subject_revision": revision_no,
                "subject_hash": subject_hash,
                "requester_subject_id": document["owner_subject_id"],
                "requester_action": preview["requester_action"],
                "approval_policy_id": preview["approval_policy_id"],
                "correlation_id": f"ea-document:{document_id}:revision:{revision_no}",
                "causation_id": f"ea-document-submit:{document_id}:revision:{revision_no}",
                "expires_at": None,
                "stage_nominations": [
                    {
                        "stage_order": item["stage_order"],
                        "position_type": item["position_type"],
                        "subject_id": item["subject_id"],
                        "authority_hash": item["authority_hash"],
                        "approval_line_hash": line["approval_line_hash"],
                    }
                    for item in line["approvers"]
                ],
            },
        }
        payload["payload_hash"] = scoped_approval_payload_hash(payload)
        return payload


def _stages(policy: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = policy.get("stages")
    if not isinstance(raw, list) or not raw or len(raw) > 9:
        raise _invalid("Approval policy stages are unavailable")
    result = []
    line_counts = {"APPROVAL": 0, "CONSENT": 0}
    for expected, value in enumerate(raw, start=1):
        if not isinstance(value, Mapping) or value.get("stage_order") != expected:
            raise _invalid("Approval policy stages must be contiguous and ordered")
        if value.get("quorum_count") != 1:
            raise _invalid("Electronic approval stages require quorum_count=1")
        routing_mode = str(
            value.get("routing_mode") or "ORGANIZATION_LADDER"
        )
        line_type = str(
            value.get("line_type")
            or ("CONSENT" if routing_mode == "AUTHORITY_ROLE" else "APPROVAL")
        )
        if line_type not in line_counts:
            raise _invalid("Electronic approval stage line type is unsupported")
        line_counts[line_type] += 1
        line_order = int(value.get("line_order") or line_counts[line_type])
        if line_order != line_counts[line_type]:
            raise _invalid("Electronic approval line order must be contiguous")
        if line_counts["APPROVAL"] > 4 or line_counts["CONSENT"] > 5:
            raise _invalid("Electronic approval line limits are exceeded")
        if line_type == "APPROVAL":
            if routing_mode != "ORGANIZATION_LADDER" or value.get(
                "authority_role"
            ) is not None:
                raise _invalid("Electronic approval stage routing is invalid")
            position_type = _required_text(
                "position_type", value.get("position_type")
            )
            authority_role = None
        else:
            if routing_mode != "AUTHORITY_ROLE" or value.get("position_type") is not None:
                raise _invalid("Electronic consent stage routing is invalid")
            position_type = None
            authority_role = _required_text(
                "authority_role", value.get("authority_role")
            )
        result.append(
            {
                "stage_order": expected,
                "line_type": line_type,
                "line_order": line_order,
                "position_type": position_type,
                "routing_mode": routing_mode,
                "authority_role": authority_role,
                "quorum_count": 1,
                "separation_policy": str(value.get("separation_policy")),
            }
        )
    return result


def _selected(values: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise _invalid("selected_approvers must be a list")
    result = []
    for value in values:
        if not isinstance(value, Mapping):
            raise _invalid("selected_approvers entries must be objects")
        result.append(
            {
                "stage_order": _positive_int("stage_order", value.get("stage_order")),
                "subject_id": _required_text("subject_id", value.get("subject_id")),
            }
        )
    return result


def _stable_id(kind: str, tenant_id: str, document_id: str, revision_no: int) -> str:
    return str(
        uuid5(
            NAMESPACE_URL,
            "https://nex-platform.local/eos/electronic-approval/"
            f"{kind}/{tenant_id}/{document_id}/{revision_no}",
        )
    )


def _instant(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("effective_at must be timezone-aware")
    return value.astimezone(UTC)


def _wire_instant(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _positive_int(field: str, value: object) -> int:
    if isinstance(value, bool):
        raise _invalid(f"{field} must be a positive integer")
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise _invalid(f"{field} must be a positive integer") from exc
    if result <= 0:
        raise _invalid(f"{field} must be a positive integer")
    return result


def _required_text(field: str, value: object) -> str:
    result = str(value or "").strip()
    if not result or len(result) > 256:
        raise _invalid(f"{field} is invalid")
    return result


def _hash_ref(field: str, value: object) -> str:
    try:
        return validate_hash_ref(value)
    except ValueError as exc:
        raise _invalid(f"{field} is invalid") from exc


def _invalid(detail: str) -> ElectronicApprovalWorkflowError:
    return ElectronicApprovalWorkflowError(
        "EOS_EA_WORKFLOW_INVALID", detail, status_code=422
    )


def _conflict(detail: str) -> ElectronicApprovalWorkflowError:
    return ElectronicApprovalWorkflowError(
        "EOS_EA_WORKFLOW_CONFLICT", detail, status_code=409
    )


def _denied(detail: str) -> ElectronicApprovalWorkflowError:
    return ElectronicApprovalWorkflowError(
        "EOS_EA_WORKFLOW_AUTHORIZATION_DENIED", detail, status_code=403
    )


def _not_found(detail: str) -> ElectronicApprovalWorkflowError:
    return ElectronicApprovalWorkflowError(
        "EOS_EA_WORKFLOW_NOT_FOUND", detail, status_code=404
    )


def _unavailable(detail: str) -> ElectronicApprovalWorkflowError:
    return ElectronicApprovalWorkflowError(
        "EOS_EA_WORKFLOW_UNAVAILABLE", detail, status_code=503, retryable=True
    )


__all__ = ["ElectronicApprovalWorkflowError", "EosElectronicApprovalWorkflowService"]
