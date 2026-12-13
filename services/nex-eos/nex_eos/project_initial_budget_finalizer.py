from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid5

from nex_runtime.semantic_hashes import validate_hash_ref
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .budget_authority_materializer import (
    EosBudgetAuthorityMaterializer,
    ProjectBudgetBindingAuthority,
)
from .budget_books import (
    EOS_BUDGET_BOOK_TABLE,
    BudgetBookCommitCommand,
    budget_book_payload_hash,
)
from .budget_requests import (
    BudgetRequestLineInput,
    BudgetRequestRevisionInput,
    SqlAlchemyEosBudgetRequestRepository,
)
from .business_transactions import EosBusinessTransactionCoordinator
from .project_budget_intents import (
    PROJECT_INITIAL_BUDGET_FINANCE_SCOPE,
    project_budget_intent_from_application,
)


class EosProjectInitialBudgetFinalizerError(RuntimeError):
    def __init__(
        self,
        error_code: str,
        detail: str,
        *,
        status_code: int = 409,
        retryable: bool = False,
    ) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        self.retryable = retryable
        super().__init__(detail)


class EosProjectInitialBudgetFinalizer:
    """Finalize exact detailed initial Budget authority with Project activation."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        coordinator: EosBusinessTransactionCoordinator,
    ) -> None:
        self._requests = SqlAlchemyEosBudgetRequestRepository(session_factory)
        self._materializer = EosBudgetAuthorityMaterializer(
            session_factory=session_factory,
            coordinator=coordinator,
        )

    def finalize_in_session(
        self,
        session: Session,
        *,
        application: Mapping[str, Any],
        revision: Mapping[str, Any],
        approval: Mapping[str, Any],
        admitted: Mapping[str, Any],
        finance_authorization: Mapping[str, Any],
        decision_hashes: Sequence[str],
        project_id: str,
        project_code: str,
        finalized_at: datetime,
    ) -> dict[str, Any]:
        payload = revision["payload"]
        intent = project_budget_intent_from_application(payload)
        if intent is None:
            return {"budget_readiness": "LEGACY_NOT_DECLARED"}
        if intent["mode"] == "ROUGH":
            return {"budget_readiness": "BUDGET_DETAIL_REQUIRED"}

        self._require_composite_authority(
            application=application,
            revision=revision,
            approval=approval,
            admitted=admitted,
            finance_authorization=finance_authorization,
            decision_hashes=decision_hashes,
            intent=intent,
        )
        authority_ref = (
            f"eos.project-application-approval:{approval['approval_case_id']}:"
            f"revision:{approval['application_revision']}"
        )
        authority_hash = str(approval["composite_approval_hash"])
        approval_context = {
            "decided_by_id": str(admitted["decided_by"]),
            "approval_proof_ref": authority_ref,
            "authority_kind": "PROJECT_COMMITTEE_INITIAL",
            "authority_basis_ref": authority_ref,
            "authority_basis_hash": authority_hash,
        }
        authority = ProjectBudgetBindingAuthority(
            kind="PROJECT_COMMITTEE_INITIAL",
            ref=authority_ref,
            hash=authority_hash,
        )
        authority_context = payload["budget_authority_context"]
        book, book_result = self._resolve_or_create_book(
            session,
            application=application,
            revision=revision,
            intent=intent,
            authority_context=authority_context,
            project_id=project_id,
            project_code=project_code,
            authority_ref=authority_ref,
            authority_hash=authority_hash,
            approval=approval_context,
            finalized_at=finalized_at,
        )
        request_input = self._request_input(
            application=application,
            revision=revision,
            intent=intent,
            budget_book_id=str(book["budget_book_id"]),
            book_version=int(book["book_version"]),
            project_code=project_code,
        )
        request = self._requests.create_initial_approved_in_session(
            session,
            request_input,
            approval_case_id=str(approval["approval_case_id"]),
            created_at=finalized_at,
        )
        budgets, bindings = self._materializer.activate_amounts(
            session,
            request=request,
            revision=request["current_revision"],
            approval_proof_id=str(approval["approval_case_id"]),
            approval=approval_context,
            created_at=finalized_at,
            binding_authority=authority,
        )
        return {
            "budget_readiness": "BUDGET_APPROVED",
            "budget_book": book_result,
            "budget_request_id": request["request_id"],
            "budget_request_revision_hash": request["current_revision"][
                "revision_hash"
            ],
            "budgets": budgets,
            "bindings": bindings,
        }

    def admit_rough_detail_in_session(
        self,
        session: Session,
        *,
        application: Mapping[str, Any],
        revision: Mapping[str, Any],
        approval: Mapping[str, Any],
        detailed_intent: Mapping[str, Any],
        admitted_by: str,
        detail_admission_hash: str,
        admitted_at: datetime,
    ) -> dict[str, Any]:
        """Activate exact detail under the original ROUGH committee proof."""
        authority_ref = (
            f"eos.project-application-approval:{approval['approval_case_id']}:"
            f"detail-admission:{detailed_intent['intent_hash'].removeprefix('sha256:')}"
        )
        approval_context = {
            "decided_by_id": admitted_by,
            "approval_proof_ref": authority_ref,
            "authority_kind": "PROJECT_COMMITTEE_INITIAL",
            "authority_basis_ref": authority_ref,
            "authority_basis_hash": detail_admission_hash,
        }
        authority = ProjectBudgetBindingAuthority(
            kind="PROJECT_COMMITTEE_INITIAL",
            ref=authority_ref,
            hash=detail_admission_hash,
        )
        detailed_payload = {
            **dict(revision["payload"]),
            "budget_intent": dict(detailed_intent),
        }
        detailed_revision = {**dict(revision), "payload": detailed_payload}
        project_id = str(application["approved_project_id"])
        project_code = str(application["approved_project_code"])
        book, book_result = self._resolve_or_create_book(
            session,
            application=application,
            revision=detailed_revision,
            intent=detailed_intent,
            authority_context=revision["payload"]["budget_authority_context"],
            project_id=project_id,
            project_code=project_code,
            authority_ref=authority_ref,
            authority_hash=detail_admission_hash,
            approval=approval_context,
            finalized_at=admitted_at,
        )
        request_input = self._request_input(
            application=application,
            revision=detailed_revision,
            intent=detailed_intent,
            budget_book_id=str(book["budget_book_id"]),
            book_version=int(book["book_version"]),
            project_code=project_code,
        )
        request = self._requests.create_initial_approved_in_session(
            session,
            request_input,
            approval_case_id=str(approval["approval_case_id"]),
            created_at=admitted_at,
        )
        budgets, bindings = self._materializer.activate_amounts(
            session,
            request=request,
            revision=request["current_revision"],
            approval_proof_id=str(approval["approval_case_id"]),
            approval=approval_context,
            created_at=admitted_at,
            binding_authority=authority,
        )
        return {
            "budget_readiness": "BUDGET_APPROVED",
            "detail_admission_hash": detail_admission_hash,
            "budget_book": book_result,
            "budget_request_id": request["request_id"],
            "budget_request_revision_hash": request["current_revision"][
                "revision_hash"
            ],
            "budgets": budgets,
            "bindings": bindings,
        }

    def _resolve_or_create_book(
        self,
        session: Session,
        *,
        application: Mapping[str, Any],
        revision: Mapping[str, Any],
        intent: Mapping[str, Any],
        authority_context: Mapping[str, Any],
        project_id: str,
        project_code: str,
        authority_ref: str,
        authority_hash: str,
        approval: Mapping[str, Any],
        finalized_at: datetime,
    ) -> tuple[Mapping[str, Any], Mapping[str, Any] | None]:
        tenant_id = str(application["tenant_id"])
        company_id = str(revision["payload"]["company_id"])
        if intent["context_kind"] == "ANNUAL_MOTHER":
            if authority_context != {
                "schema_version": "eos_project_budget_authority_context.v1",
                "context_kind": "ANNUAL_MOTHER",
                "fiscal_year": int(intent["fiscal_year"]),
                "budget_book_status": "PENDING_INITIAL_BOOK",
                "book_version": None,
                "mother_project_code": None,
                "posting_policy": None,
            }:
                raise _conflict("Annual Mother Budget authority context changed")
            budget_book_id = _derived_uuid(
                str(application["application_id"]), "initial-budget-book"
            )
            operation_id = _derived_uuid(budget_book_id, "initial-budget-book-commit")
            command = BudgetBookCommitCommand(
                tenant_id=tenant_id,
                company_id=company_id,
                business_operation_id=operation_id,
                idempotency_key=f"project-initial-budget-book:{budget_book_id}",
                payload_hash="sha256:" + "0" * 64,
                approval_proof_id=str(application["application_id"]),
                budget_book_id=budget_book_id,
                book_version=1,
                fiscal_year=int(intent["fiscal_year"]),
                mother_project_id=project_id,
                mother_project_code=project_code,
                posting_policy=str(intent["requested_posting_policy"]),
                effective_from=date.fromisoformat(intent["effective_from"]),
                effective_until=(
                    None
                    if intent["effective_until"] is None
                    else date.fromisoformat(intent["effective_until"])
                ),
                state="ACTIVE",
                source_ref=authority_ref,
                source_hash=authority_hash,
            )
            command = replace(command, payload_hash=budget_book_payload_hash(command))
            result = self._materializer.create_initial_book(
                session,
                command=command,
                approval=approval,
                created_at=finalized_at,
            )
            return result, result

        row = (
            session.execute(
                select(EOS_BUDGET_BOOK_TABLE)
                .where(
                    EOS_BUDGET_BOOK_TABLE.c.tenant_id == tenant_id,
                    EOS_BUDGET_BOOK_TABLE.c.company_id == company_id,
                    EOS_BUDGET_BOOK_TABLE.c.fiscal_year == int(intent["fiscal_year"]),
                    EOS_BUDGET_BOOK_TABLE.c.book_version
                    == authority_context["book_version"],
                    EOS_BUDGET_BOOK_TABLE.c.mother_project_code
                    == authority_context["mother_project_code"],
                    EOS_BUDGET_BOOK_TABLE.c.posting_policy
                    == authority_context["posting_policy"],
                    EOS_BUDGET_BOOK_TABLE.c.state == "ACTIVE",
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise _conflict("Exact active annual Budget Book revision is unavailable")
        return dict(row), None

    @staticmethod
    def _request_input(
        *,
        application: Mapping[str, Any],
        revision: Mapping[str, Any],
        intent: Mapping[str, Any],
        budget_book_id: str,
        book_version: int,
        project_code: str,
    ) -> BudgetRequestRevisionInput:
        application_id = str(application["application_id"])
        approval_revision = int(application["current_revision"])
        application_revision = approval_revision
        request_id = _derived_uuid(
            application_id,
            f"initial-budget-request:{application_revision}:{intent['intent_hash']}",
        )
        lines = tuple(
            BudgetRequestLineInput(
                allocation_target=(
                    "CHILD_PROJECT"
                    if intent["context_kind"] == "CHILD_PROJECT"
                    else str(line["partition_intent"])
                ),
                change_direction="INCREASE",
                project_code=project_code,
                account_code=str(line["account_code"]),
                currency=str(line["currency"]),
                amount=Decimal(str(line["amount"])),
            )
            for line in intent["account_lines"]
        )
        return BudgetRequestRevisionInput(
            tenant_id=str(application["tenant_id"]),
            request_id=request_id,
            revision_id=_derived_uuid(request_id, "revision:1"),
            company_id=str(revision["payload"]["company_id"]),
            budget_book_id=budget_book_id,
            amendment_kind="INITIAL",
            requester_subject_id=str(application["applicant_subject_id"]),
            expected_book_version=book_version,
            effective_date=date.fromisoformat(intent["effective_from"]),
            rationale=str(intent["rationale"]),
            lines=lines,
            attachment_manifest=_budget_attachments(revision["payload"]),
            source_lineage={
                "source_kind": "PROJECT_APPLICATION_BUDGET_INTENT",
                "source_application_id": application_id,
                "source_project_request_code": str(application["project_request_code"]),
                "source_application_revision": approval_revision,
                "source_application_request_hash": str(revision["request_hash"]),
                "source_budget_intent_hash": str(intent["intent_hash"]),
                "authority_kind": "PROJECT_COMMITTEE_INITIAL",
            },
        )

    @staticmethod
    def _require_composite_authority(
        *,
        application: Mapping[str, Any],
        revision: Mapping[str, Any],
        approval: Mapping[str, Any],
        admitted: Mapping[str, Any],
        finance_authorization: Mapping[str, Any],
        decision_hashes: Sequence[str],
        intent: Mapping[str, Any],
    ) -> None:
        if (
            int(approval["application_revision"])
            != int(application["current_revision"])
            or str(approval["budget_intent_hash"]) != str(intent["intent_hash"])
            or not approval.get("composite_approval_hash")
            or admitted["decision"] != "APPROVE"
            or int(admitted["stage_order"]) != int(approval["stage_count"])
            or len(decision_hashes) != int(approval["stage_count"])
            or len(set(decision_hashes)) != len(decision_hashes)
        ):
            raise _conflict("Initial Budget composite approval lineage differs")
        scopes = set(finance_authorization.get("scopes", ()))
        roles = set(finance_authorization.get("roles", ()))
        if (
            finance_authorization.get("active") is not True
            or finance_authorization.get("tenant_id") != application["tenant_id"]
            or finance_authorization.get("approval_case_id")
            != approval["approval_case_id"]
            or finance_authorization.get("line_type") != "CONSENT"
            or finance_authorization.get("decision_hash") not in decision_hashes
            or PROJECT_INITIAL_BUDGET_FINANCE_SCOPE not in scopes
            or "finance_approver" not in roles
        ):
            raise _conflict(
                "Admitted finance consent authority is required for initial Budget"
            )


def _budget_attachments(payload: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    manifest = payload.get("attachment_manifest")
    if not isinstance(manifest, Mapping):
        return ()
    items = manifest.get("items")
    if not isinstance(items, list):
        raise _conflict("Project application attachment manifest is malformed")
    return tuple(
        {
            "object_ref": str(item["object_ref"]),
            "size": int(item["size_bytes"]),
            "media_type": str(item["media_type"]),
            "content_hash": _attachment_content_hash_ref(item["content_sha256"]),
        }
        for item in items
    )


def _attachment_content_hash_ref(value: object) -> str:
    normalized = str(value).strip()
    if len(normalized) == 64 and all(character in "0123456789abcdef" for character in normalized):
        normalized = f"sha256:{normalized}"
    try:
        return validate_hash_ref(normalized)
    except (TypeError, ValueError) as exc:
        raise _conflict("Project application attachment content hash is malformed") from exc


def _derived_uuid(seed: str, purpose: str) -> str:
    return str(uuid5(uuid.UUID(str(seed)), purpose))


def _conflict(detail: str) -> EosProjectInitialBudgetFinalizerError:
    return EosProjectInitialBudgetFinalizerError(
        "EOS_PROJECT_INITIAL_BUDGET_CONFLICT", detail
    )


__all__ = [
    "EosProjectInitialBudgetFinalizer",
    "EosProjectInitialBudgetFinalizerError",
]
