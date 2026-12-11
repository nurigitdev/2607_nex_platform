from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .approval_instances import (
    ApprovalInstanceInput,
    EosApprovalInstanceError,
    SqlAlchemyEosApprovalInstanceRepository,
)
from .authorization import AuthorizationSource
from .budget_authority_materializer import EosBudgetAuthorityMaterializer
from .budget_books import (
    EOS_BUDGET_BOOK_TABLE,
    EosBudgetBookError,
)
from .budget_requests import (
    EosBudgetRequestError,
    SqlAlchemyEosBudgetRequestRepository,
)
from .budgets import (
    BUDGET_APPROVE_SCOPE,
    BUDGET_COMMIT_OPERATION,
    EosBudgetError,
    load_final_approval_context,
    require_exact_business_approval,
    require_fresh_authorization,
)
from .business_formal_wc import (
    EosBusinessFormalWcAdapter,
    EosBusinessFormalWcError,
)
from .business_transactions import (
    EosBusinessOperationError,
    EosBusinessOperationRequest,
    EosBusinessTransactionCoordinator,
)
from .project_budget_bindings import (
    EosProjectBudgetBindingError,
)

BUDGET_REQUEST_APPROVAL_OPERATION = BUDGET_COMMIT_OPERATION
BUDGET_REQUEST_APPROVAL_START_OPERATION = "FINANCE.BUDGET_REQUEST.APPROVAL.START"
BUDGET_REQUEST_ACTIVATE_OPERATION = "FINANCE.BUDGET_REQUEST.ACTIVATE"
BUDGET_REQUEST_APPROVAL_SCHEMA = "eos_budget_request_approval.v1"
BUDGET_REQUEST_ACTIVATION_SCHEMA = "eos_budget_request_activation.v1"


class EosBudgetRequestApprovalError(RuntimeError):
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


class EosBudgetRequestApprovalService:
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        coordinator: EosBusinessTransactionCoordinator,
        authorization_source: AuthorizationSource,
        approval_instances: SqlAlchemyEosApprovalInstanceRepository,
        wc_adapter: EosBusinessFormalWcAdapter,
        clock=None,
    ) -> None:
        self._session_factory = session_factory
        self._coordinator = coordinator
        self._authorization_source = authorization_source
        self._approval_instances = approval_instances
        self._wc_adapter = wc_adapter
        self._requests = SqlAlchemyEosBudgetRequestRepository(session_factory)
        self._materializer = EosBudgetAuthorityMaterializer(
            session_factory=session_factory,
            coordinator=coordinator,
        )
        self._clock = clock or (lambda: datetime.now(UTC))

    def request_approval(
        self,
        *,
        tenant_id: str,
        request_id: str,
        approval_policy_id: str,
        org_unit_id: str,
        requester_subject_id: str,
    ) -> dict[str, Any]:
        try:
            request = self._requests.get(tenant_id=tenant_id, request_id=request_id)
        except EosBudgetRequestError as exc:
            raise _from_domain(exc) from exc
        revision = request["current_revision"]
        if request["state"] != "SUBMITTED":
            raise _conflict("Only a SUBMITTED Budget request can enter approval")
        if request["requester_subject_id"] != requester_subject_id:
            raise _denied("Only the Budget requester can start approval")
        revision_no = int(revision["revision_no"])
        approval_case_id = _derived_uuid(
            request_id, f"budget-request-approval:{revision_no}"
        )
        operation_id = _derived_uuid(
            request_id, f"budget-request-approval-operation:{revision_no}"
        )
        protected_ref = _request_revision_ref(request_id, revision_no)
        payload_hash = str(revision["revision_hash"])
        try:
            require_fresh_authorization(
                self._authorization_source,
                tenant_id=tenant_id,
                subject_id=requester_subject_id,
                required_scope="finance:budget:submit",
            )
            operation = self._coordinator.execute(
                EosBusinessOperationRequest(
                    tenant_id=tenant_id,
                    business_operation_id=operation_id,
                    idempotency_key=(
                        f"budget-request-approval:{request_id}:{revision_no}"
                    ),
                    operation=BUDGET_REQUEST_APPROVAL_OPERATION,
                    payload_hash=payload_hash,
                ),
                lambda _session: {
                    "business_result_ref": protected_ref,
                    "request_id": request_id,
                    "revision_no": revision_no,
                },
            )
            book = self._load_book(
                tenant_id=tenant_id,
                company_id=request["company_id"],
                budget_book_id=request["budget_book_id"],
                book_version=int(revision["expected_book_version"]),
            )
            intent_hash = semantic_sha256_hash_ref(
                {
                    "schema_version": BUDGET_REQUEST_APPROVAL_SCHEMA,
                    "tenant_id": tenant_id,
                    "request_id": request_id,
                    "revision_no": revision_no,
                    "revision_hash": payload_hash,
                    "approval_policy_id": approval_policy_id,
                    "org_unit_id": org_unit_id,
                    "mother_project_id": str(book["mother_project_id"]),
                    "requester_subject_id": requester_subject_id,
                }
            )
            instance, _created = self._approval_instances.create_or_get_instance(
                ApprovalInstanceInput(
                    tenant_id=tenant_id,
                    approval_instance_id=approval_case_id,
                    idempotency_key=(
                        f"budget-request-approval-instance:{request_id}:{revision_no}"
                    ),
                    approval_policy_id=approval_policy_id,
                    business_operation_id=operation_id,
                    protected_operation_ref=protected_ref,
                    payload_hash=payload_hash,
                    write_intent_hash=intent_hash,
                    requester_ref={"type": "oa.user", "id": requester_subject_id},
                    org_unit_id=org_unit_id,
                    project_id=str(book["mother_project_id"]),
                    correlation_id=request_id,
                    causation_id=operation_id,
                )
            )
            bound = self._requests.bind_approval_case(
                tenant_id=tenant_id,
                request_id=request_id,
                revision_no=revision_no,
                approval_case_id=approval_case_id,
            )
            wc = self._wc_adapter.project_active_stage(
                tenant_id=tenant_id, approval_instance_id=approval_case_id
            )
        except (
            EosApprovalInstanceError,
            EosBusinessFormalWcError,
            EosBudgetError,
            EosBudgetRequestError,
            EosBusinessOperationError,
        ) as exc:
            raise _from_domain(exc) from exc
        return {
            "schema_version": BUDGET_REQUEST_APPROVAL_SCHEMA,
            "tenant_id": tenant_id,
            "request_id": request_id,
            "revision_no": revision_no,
            "approval_case_id": approval_case_id,
            "approval_instance": instance,
            "budget_request": bound,
            "wc_projection": wc,
            "operation": operation.to_public_projection(),
        }

    def finalize(
        self,
        *,
        tenant_id: str,
        request_id: str,
        revision_no: int,
        approval_proof_id: str,
    ) -> dict[str, Any]:
        try:
            request = self._requests.get(tenant_id=tenant_id, request_id=request_id)
        except EosBudgetRequestError as exc:
            raise _from_domain(exc) from exc
        revision = request["current_revision"]
        if int(revision["revision_no"]) != revision_no:
            raise _conflict("Budget request activation revision is stale")
        approval = self._load_approval(tenant_id, approval_proof_id)
        approval_case_id = request.get("approval_case_id")
        if not approval_case_id or str(approval["approval_instance_id"]) != str(
            approval_case_id
        ):
            raise _conflict("Approval proof does not belong to this Budget request")
        try:
            require_exact_business_approval(
                approval,
                operation=BUDGET_REQUEST_APPROVAL_OPERATION,
                payload_hash=str(revision["revision_hash"]),
                protected_operation_ref=_request_revision_ref(request_id, revision_no),
            )
            if request["requester_subject_id"] == approval["decided_by_id"]:
                raise _denied(
                    "Budget requester and final approver must be different principals"
                )
            authorization_revision = require_fresh_authorization(
                self._authorization_source,
                tenant_id=tenant_id,
                subject_id=str(approval["decided_by_id"]),
                required_scope=BUDGET_APPROVE_SCOPE,
            )
        except EosBudgetError as exc:
            raise _from_domain(exc) from exc

        activation_hash = semantic_sha256_hash_ref(
            {
                "schema_version": BUDGET_REQUEST_ACTIVATION_SCHEMA,
                "tenant_id": tenant_id,
                "request_id": request_id,
                "revision_no": revision_no,
                "revision_hash": revision["revision_hash"],
                "approval_proof_id": approval_proof_id,
            }
        )
        operation_id = _derived_uuid(request_id, f"budget-activation:{revision_no}")

        def mutation(session: Session | None) -> Mapping[str, Any]:
            if session is None:
                raise EosBusinessOperationError(
                    "EOS_BUDGET_ACTIVATION_TRANSACTION_REQUIRED",
                    "Budget activation requires an EOS database transaction",
                    status_code=500,
                )
            return self._activate_in_session(
                session,
                tenant_id=tenant_id,
                request_id=request_id,
                revision_no=revision_no,
                approval_proof_id=approval_proof_id,
                approval=approval,
                authorization_revision=authorization_revision,
            )

        try:
            transaction = self._coordinator.execute(
                EosBusinessOperationRequest(
                    tenant_id=tenant_id,
                    business_operation_id=operation_id,
                    idempotency_key=f"budget-request-activation:{request_id}:{revision_no}",
                    operation=BUDGET_REQUEST_APPROVAL_OPERATION,
                    payload_hash=activation_hash,
                ),
                mutation,
            )
        except (
            EosBusinessOperationError,
            EosBudgetError,
            EosBudgetBookError,
            EosBudgetRequestError,
            EosProjectBudgetBindingError,
        ) as exc:
            raise _from_domain(exc) from exc
        return {
            "schema_version": BUDGET_REQUEST_ACTIVATION_SCHEMA,
            **transaction.to_public_projection(),
            "idempotency_disposition": (
                "CREATED" if transaction.created else "REPLAYED"
            ),
        }

    def _activate_in_session(
        self,
        session: Session,
        *,
        tenant_id: str,
        request_id: str,
        revision_no: int,
        approval_proof_id: str,
        approval: Mapping[str, Any],
        authorization_revision: str,
    ) -> Mapping[str, Any]:
        request = self._requests.load_for_activation_in_session(
            session,
            tenant_id=tenant_id,
            request_id=request_id,
            revision_no=revision_no,
        )
        revision = request["current_revision"]
        now = self._clock()
        if request["amendment_kind"] == "POLICY_CHANGE":
            book_result = self._materializer.activate_policy_change(
                session,
                request=request,
                revision=revision,
                approval_proof_id=approval_proof_id,
                approval=approval,
                created_at=now,
            )
            budgets: list[dict[str, Any]] = []
            bindings: list[dict[str, Any]] = []
        else:
            book_result = None
            budgets, bindings = self._materializer.activate_amounts(
                session,
                request=request,
                revision=revision,
                approval_proof_id=approval_proof_id,
                approval=approval,
                created_at=now,
            )
        approved = self._requests.mark_approved_in_session(
            session,
            tenant_id=tenant_id,
            request_id=request_id,
            approval_case_id=str(request["approval_case_id"]),
            decided_at=now,
        )
        return {
            "business_result_ref": _request_revision_ref(request_id, revision_no),
            "request_id": request_id,
            "revision_no": revision_no,
            "state": approved["state"],
            "authorization_revision_hash": authorization_revision,
            "budget_book": book_result,
            "budgets": budgets,
            "bindings": bindings,
        }

    def _load_approval(self, tenant_id: str, proof_id: str) -> Mapping[str, Any]:
        try:
            with self._session_factory() as session:
                approval = load_final_approval_context(
                    session, tenant_id=tenant_id, approval_proof_id=proof_id
                )
        except Exception as exc:
            raise _unavailable("Budget approval persistence is unavailable") from exc
        if approval is None:
            raise _not_found("Final BUSINESS_FORMAL approval proof was not found")
        return approval

    def _load_book(self, **identity: Any) -> Mapping[str, Any]:
        with self._session_factory() as session:
            row = (
                session.execute(
                    select(EOS_BUDGET_BOOK_TABLE).where(
                        EOS_BUDGET_BOOK_TABLE.c.tenant_id == identity["tenant_id"],
                        EOS_BUDGET_BOOK_TABLE.c.company_id == identity["company_id"],
                        EOS_BUDGET_BOOK_TABLE.c.budget_book_id
                        == identity["budget_book_id"],
                        EOS_BUDGET_BOOK_TABLE.c.book_version
                        == identity["book_version"],
                    )
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            raise _not_found("Exact Budget Book revision was not found")
        if row["state"] != "ACTIVE":
            raise _conflict("Budget approval requires an ACTIVE Budget Book")
        return dict(row)


def _derived_uuid(seed: str, purpose: str) -> str:
    try:
        namespace = uuid.UUID(str(seed))
    except ValueError:
        namespace = NAMESPACE_URL
        purpose = f"{seed}:{purpose}"
    return str(uuid5(namespace, purpose))


def _request_revision_ref(request_id: str, revision_no: int) -> str:
    return f"eos.budget-request:{request_id}:revision:{revision_no}"


def _from_domain(exc: Exception) -> EosBudgetRequestApprovalError:
    return EosBudgetRequestApprovalError(
        getattr(exc, "error_code", "EOS_BUDGET_REQUEST_APPROVAL_FAILED"),
        getattr(exc, "detail", str(exc)),
        status_code=getattr(exc, "status_code", 500),
        retryable=getattr(exc, "retryable", False),
    )


def _conflict(detail: str) -> EosBudgetRequestApprovalError:
    return EosBudgetRequestApprovalError(
        "EOS_BUDGET_REQUEST_APPROVAL_CONFLICT", detail, status_code=409
    )


def _denied(detail: str) -> EosBudgetRequestApprovalError:
    return EosBudgetRequestApprovalError(
        "EOS_BUDGET_REQUEST_APPROVAL_DENIED", detail, status_code=403
    )


def _not_found(detail: str) -> EosBudgetRequestApprovalError:
    return EosBudgetRequestApprovalError(
        "EOS_BUDGET_REQUEST_APPROVAL_NOT_FOUND", detail, status_code=404
    )


def _unavailable(detail: str) -> EosBudgetRequestApprovalError:
    return EosBudgetRequestApprovalError(
        "EOS_BUDGET_REQUEST_APPROVAL_UNAVAILABLE",
        detail,
        status_code=503,
        retryable=True,
    )


__all__ = [
    "BUDGET_REQUEST_ACTIVATE_OPERATION",
    "BUDGET_REQUEST_ACTIVATION_SCHEMA",
    "BUDGET_REQUEST_APPROVAL_OPERATION",
    "BUDGET_REQUEST_APPROVAL_SCHEMA",
    "BUDGET_REQUEST_APPROVAL_START_OPERATION",
    "EosBudgetRequestApprovalError",
    "EosBudgetRequestApprovalService",
]
