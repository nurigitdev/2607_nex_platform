from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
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
from .budget_books import (
    BUDGET_BOOK_REVISE_OPERATION,
    EOS_BUDGET_BOOK_TABLE,
    BudgetBookCommitCommand,
    EosBudgetBookError,
    SqlAlchemyEosBudgetBookRepository,
    budget_book_payload_hash,
)
from .budget_requests import (
    EosBudgetRequestError,
    SqlAlchemyEosBudgetRequestRepository,
)
from .budgets import (
    BUDGET_APPROVE_SCOPE,
    BUDGET_COMMIT_OPERATION,
    EOS_BUDGET_TABLE,
    BudgetCommitCommand,
    EosBudgetError,
    SqlAlchemyEosBudgetRepository,
    budget_payload_hash,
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
    EOS_PROJECT_BUDGET_BINDING_TABLE,
    PROJECT_BUDGET_BINDING_COMMIT_OPERATION,
    EosProjectBudgetBindingError,
    ProjectBudgetBindingCommand,
    SqlAlchemyEosProjectBudgetBindingRepository,
    project_budget_binding_payload_hash,
)
from .project_work_codes import EOS_PROJECT_WORK_CODE_SET_TABLE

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
        self._budgets = SqlAlchemyEosBudgetRepository(session_factory)
        self._bindings = SqlAlchemyEosProjectBudgetBindingRepository(session_factory)
        self._books = SqlAlchemyEosBudgetBookRepository(session_factory)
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
                protected_operation_ref=_request_revision_ref(
                    request_id, revision_no
                ),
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
            book_result = self._activate_policy_change(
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
            budgets, bindings = self._activate_amounts(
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

    def _activate_policy_change(
        self,
        session: Session,
        *,
        request: Mapping[str, Any],
        revision: Mapping[str, Any],
        approval_proof_id: str,
        approval: Mapping[str, Any],
        created_at: datetime,
    ) -> dict[str, Any]:
        book = self._book_in_session(session, request, revision)
        next_version = int(book["book_version"]) + 1
        command = BudgetBookCommitCommand(
            tenant_id=request["tenant_id"],
            company_id=request["company_id"],
            business_operation_id=_derived_uuid(
                request["request_id"], f"policy-change:{revision['revision_no']}"
            ),
            idempotency_key=(
                f"budget-policy-change:{request['request_id']}:{revision['revision_no']}"
            ),
            payload_hash="sha256:" + "0" * 64,
            approval_proof_id=approval_proof_id,
            budget_book_id=request["budget_book_id"],
            book_version=next_version,
            fiscal_year=int(book["fiscal_year"]),
            mother_project_id=str(book["mother_project_id"]),
            mother_project_code=str(book["mother_project_code"]),
            posting_policy=str(revision["requested_posting_policy"]),
            effective_from=datetime.fromisoformat(
                str(revision["effective_date"])
            ).date(),
            effective_until=book["effective_until"],
            state="ACTIVE",
            source_ref=_request_revision_ref(
                request["request_id"], int(revision["revision_no"])
            ),
            source_hash=str(revision["revision_hash"]),
        )
        command = replace(command, payload_hash=budget_book_payload_hash(command))
        return self._child_transaction(
            session,
            command=command,
            operation=BUDGET_BOOK_REVISE_OPERATION,
            approval=approval,
            created_at=created_at,
            repository=self._books,
            result_kind="budget_book",
        )

    def _activate_amounts(
        self,
        session: Session,
        *,
        request: Mapping[str, Any],
        revision: Mapping[str, Any],
        approval_proof_id: str,
        approval: Mapping[str, Any],
        created_at: datetime,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        book = self._book_in_session(session, request, revision)
        groups: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
        for line in revision["lines"]:
            groups[(str(line["account_id"]), str(line["currency"]))].append(line)
        budgets: list[dict[str, Any]] = []
        bindings: list[dict[str, Any]] = []
        for (account_id, currency), lines in sorted(groups.items()):
            budget_command = self._budget_command(
                session,
                request=request,
                revision=revision,
                lines=lines,
                account_id=account_id,
                currency=currency,
                approval_proof_id=approval_proof_id,
            )
            budget_result = self._child_transaction(
                session,
                command=budget_command,
                operation=BUDGET_COMMIT_OPERATION,
                approval=approval,
                created_at=created_at,
                repository=self._budgets,
                result_kind="budget",
            )
            budgets.append(budget_result)
            binding_groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
            for line in lines:
                if line["allocation_target"] != "UNALLOCATED_POOL":
                    binding_groups[str(line["project_id"])].append(line)
            for project_id, project_lines in sorted(binding_groups.items()):
                binding_command = self._binding_command(
                    session,
                    request=request,
                    revision=revision,
                    book=book,
                    budget=budget_command,
                    lines=project_lines,
                    project_id=project_id,
                    approval_proof_id=approval_proof_id,
                )
                bindings.append(
                    self._child_transaction(
                        session,
                        command=binding_command,
                        operation=PROJECT_BUDGET_BINDING_COMMIT_OPERATION,
                        approval=approval,
                        created_at=created_at,
                        repository=self._bindings,
                        result_kind="binding",
                    )
                )
        return budgets, bindings

    def _budget_command(
        self,
        session: Session,
        *,
        request: Mapping[str, Any],
        revision: Mapping[str, Any],
        lines: list[Mapping[str, Any]],
        account_id: str,
        currency: str,
        approval_proof_id: str,
    ) -> BudgetCommitCommand:
        current_ids = {str(line["current_budget_id"]) for line in lines if line["current_budget_id"]}
        versions = {int(line["expected_budget_version"]) for line in lines if line["expected_budget_version"]}
        if request["amendment_kind"] == "INITIAL":
            budget_id = _derived_uuid(
                request["budget_book_id"], f"account-budget:{account_id}:{currency}"
            )
            budget_version = 1
            base = Decimal(0)
            if current_ids or versions:
                raise _conflict("INITIAL Budget lines cannot reference prior revisions")
        else:
            if len(current_ids) != 1 or len(versions) != 1:
                raise _conflict("Budget amendment lines require one exact current revision")
            budget_id = next(iter(current_ids))
            budget_version = next(iter(versions)) + 1
            current = self._current_budget(
                session,
                tenant_id=request["tenant_id"],
                company_id=request["company_id"],
                budget_id=budget_id,
                expected_version=budget_version - 1,
            )
            if str(current["account_id"]) != account_id or str(current["approved_currency"]) != currency:
                raise _conflict("Budget amendment changed Account or currency identity")
            base = Decimal(current["approved_functional_amount"])
        amount = base + _signed_total(lines)
        if amount <= 0:
            raise _conflict("Approved Budget revision amount must remain positive")
        operation_id = _derived_uuid(
            request["request_id"],
            f"budget:{revision['revision_no']}:{budget_id}:{budget_version}",
        )
        command = BudgetCommitCommand(
            tenant_id=request["tenant_id"],
            company_id=request["company_id"],
            business_operation_id=operation_id,
            idempotency_key=f"budget-activation:{operation_id}",
            payload_hash="sha256:" + "0" * 64,
            approval_proof_id=approval_proof_id,
            budget_id=budget_id,
            budget_version=budget_version,
            fiscal_year=int(str(revision["effective_date"])[:4]),
            account_id=account_id,
            budget_category=str(lines[0]["account_code"]),
            approved_currency=currency,
            approved_functional_amount=amount,
            source_ref=_request_revision_ref(
                request["request_id"], int(revision["revision_no"])
            ),
            source_hash=str(revision["revision_hash"]),
        )
        return replace(command, payload_hash=budget_payload_hash(command))

    def _binding_command(
        self,
        session: Session,
        *,
        request: Mapping[str, Any],
        revision: Mapping[str, Any],
        book: Mapping[str, Any],
        budget: BudgetCommitCommand,
        lines: list[Mapping[str, Any]],
        project_id: str,
        approval_proof_id: str,
    ) -> ProjectBudgetBindingCommand:
        current_ids = {str(line["current_binding_id"]) for line in lines if line["current_binding_id"]}
        versions = {int(line["expected_binding_version"]) for line in lines if line["expected_binding_version"]}
        if request["amendment_kind"] == "INITIAL" or not current_ids:
            if current_ids or versions:
                raise _conflict("New binding lines cannot contain a partial prior revision")
            binding_id = _derived_uuid(
                budget.budget_id, f"project-budget-binding:{project_id}"
            )
            binding_version = 1
            base = Decimal(0)
        else:
            if len(current_ids) != 1 or len(versions) != 1:
                raise _conflict("Binding amendment requires one exact current revision")
            binding_id = next(iter(current_ids))
            binding_version = next(iter(versions)) + 1
            current = self._current_binding(
                session,
                tenant_id=request["tenant_id"],
                binding_id=binding_id,
                expected_version=binding_version - 1,
            )
            if str(current["project_id"]) != project_id or str(current["budget_id"]) != budget.budget_id:
                raise _conflict("Binding amendment changed Project or Budget identity")
            base = Decimal(current["allocation_limit_amount"])
        amount = base + _signed_total(lines)
        if amount <= 0:
            raise _conflict("Project Budget binding must retain a positive limit")
        work_revision = session.scalar(
            select(EOS_PROJECT_WORK_CODE_SET_TABLE.c.revision)
            .where(
                EOS_PROJECT_WORK_CODE_SET_TABLE.c.tenant_id == request["tenant_id"],
                EOS_PROJECT_WORK_CODE_SET_TABLE.c.project_id == project_id,
                EOS_PROJECT_WORK_CODE_SET_TABLE.c.state == "APPROVED",
            )
            .order_by(EOS_PROJECT_WORK_CODE_SET_TABLE.c.revision.desc())
            .limit(1)
        )
        if work_revision is None:
            raise _conflict("Approved D12 WorkCodeSet revision was not found")
        project_code = str(lines[0]["project_code"])
        if lines[0]["allocation_target"] == "MOTHER_DIRECT" and project_id != str(book["mother_project_id"]):
            raise _conflict("MOTHER_DIRECT must bind the annual Mother Project")
        operation_id = _derived_uuid(
            request["request_id"],
            f"binding:{revision['revision_no']}:{binding_id}:{binding_version}",
        )
        command = ProjectBudgetBindingCommand(
            tenant_id=request["tenant_id"],
            company_id=request["company_id"],
            business_operation_id=operation_id,
            idempotency_key=f"budget-binding-activation:{operation_id}",
            payload_hash="sha256:" + "0" * 64,
            approval_proof_id=approval_proof_id,
            binding_id=binding_id,
            binding_version=binding_version,
            project_id=project_id,
            project_code=project_code,
            budget_id=budget.budget_id,
            budget_version=budget.budget_version,
            allocation_mode="LIMIT_AMOUNT",
            allocation_limit_amount=amount,
            allocation_percent=None,
            approved_work_set_revision=int(work_revision),
            valid_from=datetime.fromisoformat(str(revision["effective_date"])).date(),
            valid_until=None,
        )
        return replace(
            command, payload_hash=project_budget_binding_payload_hash(command)
        )

    def _child_transaction(
        self,
        session: Session,
        *,
        command: Any,
        operation: str,
        approval: Mapping[str, Any],
        created_at: datetime,
        repository: Any,
        result_kind: str,
    ) -> dict[str, Any]:
        def mutation(_session: Session | None) -> Mapping[str, Any]:
            record = repository.create_in_session(
                session, command, approval, created_at=created_at
            )
            return {
                "business_result_ref": _record_ref(result_kind, record),
                result_kind: _wire_record(record),
            }

        result = self._coordinator.execute_in_session(
            session,
            EosBusinessOperationRequest(
                tenant_id=command.tenant_id,
                business_operation_id=command.business_operation_id,
                idempotency_key=command.idempotency_key,
                operation=operation,
                payload_hash=command.payload_hash,
            ),
            mutation,
        )
        return {
            "idempotency_disposition": "CREATED" if result.created else "REPLAYED",
            **result.result[result_kind],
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
            row = session.execute(
                select(EOS_BUDGET_BOOK_TABLE).where(
                    EOS_BUDGET_BOOK_TABLE.c.tenant_id == identity["tenant_id"],
                    EOS_BUDGET_BOOK_TABLE.c.company_id == identity["company_id"],
                    EOS_BUDGET_BOOK_TABLE.c.budget_book_id == identity["budget_book_id"],
                    EOS_BUDGET_BOOK_TABLE.c.book_version == identity["book_version"],
                )
            ).mappings().one_or_none()
        if row is None:
            raise _not_found("Exact Budget Book revision was not found")
        if row["state"] != "ACTIVE":
            raise _conflict("Budget approval requires an ACTIVE Budget Book")
        return dict(row)

    @staticmethod
    def _book_in_session(
        session: Session,
        request: Mapping[str, Any],
        revision: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        row = session.execute(
            select(EOS_BUDGET_BOOK_TABLE).where(
                EOS_BUDGET_BOOK_TABLE.c.tenant_id == request["tenant_id"],
                EOS_BUDGET_BOOK_TABLE.c.company_id == request["company_id"],
                EOS_BUDGET_BOOK_TABLE.c.budget_book_id == request["budget_book_id"],
                EOS_BUDGET_BOOK_TABLE.c.book_version == revision["expected_book_version"],
            ).with_for_update()
        ).mappings().one_or_none()
        if row is None or row["state"] != "ACTIVE":
            raise _conflict("Exact ACTIVE Budget Book revision is required")
        return dict(row)

    @staticmethod
    def _current_budget(
        session: Session,
        *,
        tenant_id: str,
        company_id: str,
        budget_id: str,
        expected_version: int,
    ) -> Mapping[str, Any]:
        rows = list(session.execute(
            select(EOS_BUDGET_TABLE).where(
                EOS_BUDGET_TABLE.c.tenant_id == tenant_id,
                EOS_BUDGET_TABLE.c.company_id == company_id,
                EOS_BUDGET_TABLE.c.budget_id == budget_id,
            ).order_by(EOS_BUDGET_TABLE.c.budget_version.desc()).with_for_update()
        ).mappings())
        if not rows or int(rows[0]["budget_version"]) != expected_version:
            raise _conflict("Budget amendment does not reference the latest revision")
        return rows[0]

    @staticmethod
    def _current_binding(
        session: Session,
        *,
        tenant_id: str,
        binding_id: str,
        expected_version: int,
    ) -> Mapping[str, Any]:
        rows = list(session.execute(
            select(EOS_PROJECT_BUDGET_BINDING_TABLE).where(
                EOS_PROJECT_BUDGET_BINDING_TABLE.c.tenant_id == tenant_id,
                EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_id == binding_id,
            ).order_by(EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_version.desc()).with_for_update()
        ).mappings())
        if not rows or int(rows[0]["binding_version"]) != expected_version:
            raise _conflict("Binding amendment does not reference the latest revision")
        return rows[0]


def _signed_total(lines: list[Mapping[str, Any]]) -> Decimal:
    total = Decimal(0)
    for line in lines:
        amount = Decimal(str(line["amount"]))
        total += amount if line["change_direction"] == "INCREASE" else -amount
    return total


def _derived_uuid(seed: str, purpose: str) -> str:
    try:
        namespace = uuid.UUID(str(seed))
    except ValueError:
        namespace = NAMESPACE_URL
        purpose = f"{seed}:{purpose}"
    return str(uuid5(namespace, purpose))


def _request_revision_ref(request_id: str, revision_no: int) -> str:
    return f"eos.budget-request:{request_id}:revision:{revision_no}"


def _record_ref(kind: str, record: Mapping[str, Any]) -> str:
    if kind == "budget":
        return f"eos.budget:{record['budget_id']}:version:{record['budget_version']}"
    if kind == "binding":
        return f"eos.project-budget-binding:{record['binding_id']}:version:{record['binding_version']}"
    return f"eos.budget-book:{record['budget_book_id']}:version:{record['book_version']}"


def _wire_record(record: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in record.items():
        if isinstance(value, (datetime,)) or hasattr(value, "isoformat") and not isinstance(value, str):
            result[key] = value.isoformat()
        elif isinstance(value, Decimal):
            result[key] = format(value, "f")
        elif isinstance(value, uuid.UUID):
            result[key] = str(value)
        else:
            result[key] = value
    return result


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
