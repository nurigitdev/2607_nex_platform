from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .budget_books import (
    BUDGET_BOOK_CREATE_OPERATION,
    BUDGET_BOOK_REVISE_OPERATION,
    EOS_BUDGET_BOOK_TABLE,
    BudgetBookCommitCommand,
    SqlAlchemyEosBudgetBookRepository,
    budget_book_payload_hash,
)
from .budget_requests import EosBudgetRequestError
from .budgets import (
    BUDGET_COMMIT_OPERATION,
    EOS_BUDGET_TABLE,
    BudgetCommitCommand,
    SqlAlchemyEosBudgetRepository,
    budget_payload_hash,
)
from .business_transactions import (
    EosBusinessOperationRequest,
    EosBusinessTransactionCoordinator,
)
from .project_budget_bindings import (
    EOS_PROJECT_BUDGET_BINDING_TABLE,
    PROJECT_BUDGET_BINDING_COMMIT_OPERATION,
    ProjectBudgetBindingCommand,
    SqlAlchemyEosProjectBudgetBindingRepository,
    project_budget_binding_payload_hash,
)
from .project_work_codes import EOS_PROJECT_WORK_CODE_SET_TABLE


@dataclass(frozen=True)
class ProjectBudgetBindingAuthority:
    kind: str
    ref: str
    hash: str


class EosBudgetAuthorityMaterializer:
    """Materialize approved Budget authority inside an owning EOS transaction."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        coordinator: EosBusinessTransactionCoordinator,
    ) -> None:
        self._coordinator = coordinator
        self._budgets = SqlAlchemyEosBudgetRepository(session_factory)
        self._bindings = SqlAlchemyEosProjectBudgetBindingRepository(session_factory)
        self._books = SqlAlchemyEosBudgetBookRepository(session_factory)

    def activate_policy_change(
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
                f"budget-policy-change:{request['request_id']}:"
                f"{revision['revision_no']}"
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

    def create_initial_book(
        self,
        session: Session,
        *,
        command: BudgetBookCommitCommand,
        approval: Mapping[str, Any],
        created_at: datetime,
    ) -> dict[str, Any]:
        if (
            command.book_version != 1
            or command.operation != BUDGET_BOOK_CREATE_OPERATION
        ):
            raise _conflict("Initial Budget Book must use revision 1")
        return self._child_transaction(
            session,
            command=command,
            operation=BUDGET_BOOK_CREATE_OPERATION,
            approval=approval,
            created_at=created_at,
            repository=self._books,
            result_kind="budget_book",
        )

    def activate_amounts(
        self,
        session: Session,
        *,
        request: Mapping[str, Any],
        revision: Mapping[str, Any],
        approval_proof_id: str,
        approval: Mapping[str, Any],
        created_at: datetime,
        binding_authority: ProjectBudgetBindingAuthority | None = None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        book = self._book_in_session(session, request, revision)
        groups: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
        for line in revision["lines"]:
            groups[(str(line["account_id"]), str(line["currency"]))].append(line)
        budgets: list[dict[str, Any]] = []
        bindings: list[dict[str, Any]] = []
        for (account_id, currency), lines in sorted(groups.items()):
            child_initial = (
                binding_authority is not None
                and binding_authority.kind == "PROJECT_COMMITTEE_INITIAL"
                and request["amendment_kind"] == "INITIAL"
                and all(
                    line["allocation_target"] == "CHILD_PROJECT" for line in lines
                )
            )
            if child_initial:
                budget_command, budget_record = self._approved_budget_reference(
                    session,
                    request=request,
                    account_id=account_id,
                    currency=currency,
                )
                budget_result = {
                    "idempotency_disposition": "REUSED",
                    **_wire_record(budget_record),
                }
            else:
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
                    binding_authority=binding_authority,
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
        current_ids = {
            str(line["current_budget_id"])
            for line in lines
            if line["current_budget_id"]
        }
        versions = {
            int(line["expected_budget_version"])
            for line in lines
            if line["expected_budget_version"]
        }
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
                raise _conflict(
                    "Budget amendment lines require one exact current revision"
                )
            budget_id = next(iter(current_ids))
            budget_version = next(iter(versions)) + 1
            current = self._current_budget(
                session,
                tenant_id=request["tenant_id"],
                company_id=request["company_id"],
                budget_id=budget_id,
                expected_version=budget_version - 1,
            )
            if (
                str(current["account_id"]) != account_id
                or str(current["approved_currency"]) != currency
            ):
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

    @staticmethod
    def _approved_budget_reference(
        session: Session,
        *,
        request: Mapping[str, Any],
        account_id: str,
        currency: str,
    ) -> tuple[BudgetCommitCommand, Mapping[str, Any]]:
        budget_id = _derived_uuid(
            request["budget_book_id"], f"account-budget:{account_id}:{currency}"
        )
        row = (
            session.execute(
                select(EOS_BUDGET_TABLE)
                .where(
                    EOS_BUDGET_TABLE.c.tenant_id == request["tenant_id"],
                    EOS_BUDGET_TABLE.c.company_id == request["company_id"],
                    EOS_BUDGET_TABLE.c.budget_id == budget_id,
                    EOS_BUDGET_TABLE.c.account_id == account_id,
                    EOS_BUDGET_TABLE.c.approved_currency == currency,
                    EOS_BUDGET_TABLE.c.state == "APPROVED",
                )
                .order_by(EOS_BUDGET_TABLE.c.budget_version.desc())
                .limit(1)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise _conflict(
                "Child Project initial allocation requires an approved Account Budget"
            )
        record = dict(row)
        command = BudgetCommitCommand(
            tenant_id=str(record["tenant_id"]),
            company_id=str(record["company_id"]),
            business_operation_id=str(record["business_operation_id"]),
            idempotency_key=f"approved-budget-reference:{budget_id}",
            payload_hash=str(record["budget_hash"]),
            approval_proof_id=str(record["approved_proof"]),
            budget_id=budget_id,
            budget_version=int(record["budget_version"]),
            fiscal_year=int(record["fiscal_year"]),
            account_id=account_id,
            budget_category=str(record["budget_category"]),
            approved_currency=currency,
            approved_functional_amount=Decimal(record["approved_functional_amount"]),
            source_ref=str(record["source_ref"]),
            source_hash=str(record["source_hash"]),
        )
        return command, record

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
        binding_authority: ProjectBudgetBindingAuthority | None = None,
    ) -> ProjectBudgetBindingCommand:
        current_ids = {
            str(line["current_binding_id"])
            for line in lines
            if line["current_binding_id"]
        }
        versions = {
            int(line["expected_binding_version"])
            for line in lines
            if line["expected_binding_version"]
        }
        if request["amendment_kind"] == "INITIAL" or not current_ids:
            if current_ids or versions:
                raise _conflict(
                    "New binding lines cannot contain a partial prior revision"
                )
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
            if (
                str(current["project_id"]) != project_id
                or str(current["budget_id"]) != budget.budget_id
            ):
                raise _conflict("Binding amendment changed Project or Budget identity")
            base = Decimal(current["allocation_limit_amount"])
        amount = base + _signed_total(lines)
        if amount <= 0:
            raise _conflict("Project Budget binding must retain a positive limit")

        if binding_authority is None:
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
            authority_kind = "D12_WORK_SET"
            authority_ref = None
            authority_hash = None
        else:
            if binding_authority.kind != "PROJECT_COMMITTEE_INITIAL":
                raise _conflict("Initial binding authority kind is unsupported")
            work_revision = None
            authority_kind = binding_authority.kind
            authority_ref = binding_authority.ref
            authority_hash = binding_authority.hash

        project_code = str(lines[0]["project_code"])
        if lines[0]["allocation_target"] == "MOTHER_DIRECT" and project_id != str(
            book["mother_project_id"]
        ):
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
            approved_work_set_revision=(
                None if work_revision is None else int(work_revision)
            ),
            valid_from=datetime.fromisoformat(str(revision["effective_date"])).date(),
            valid_until=None,
            authority_basis_kind=authority_kind,
            authority_basis_ref=authority_ref,
            authority_basis_hash=authority_hash,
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

    @staticmethod
    def _book_in_session(
        session: Session,
        request: Mapping[str, Any],
        revision: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        row = (
            session.execute(
                select(EOS_BUDGET_BOOK_TABLE)
                .where(
                    EOS_BUDGET_BOOK_TABLE.c.tenant_id == request["tenant_id"],
                    EOS_BUDGET_BOOK_TABLE.c.company_id == request["company_id"],
                    EOS_BUDGET_BOOK_TABLE.c.budget_book_id == request["budget_book_id"],
                    EOS_BUDGET_BOOK_TABLE.c.book_version
                    == revision["expected_book_version"],
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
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
        rows = list(
            session.execute(
                select(EOS_BUDGET_TABLE)
                .where(
                    EOS_BUDGET_TABLE.c.tenant_id == tenant_id,
                    EOS_BUDGET_TABLE.c.company_id == company_id,
                    EOS_BUDGET_TABLE.c.budget_id == budget_id,
                )
                .order_by(EOS_BUDGET_TABLE.c.budget_version.desc())
                .with_for_update()
            ).mappings()
        )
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
        rows = list(
            session.execute(
                select(EOS_PROJECT_BUDGET_BINDING_TABLE)
                .where(
                    EOS_PROJECT_BUDGET_BINDING_TABLE.c.tenant_id == tenant_id,
                    EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_id == binding_id,
                )
                .order_by(EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_version.desc())
                .with_for_update()
            ).mappings()
        )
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
        return (
            f"eos.project-budget-binding:{record['binding_id']}:"
            f"version:{record['binding_version']}"
        )
    return (
        f"eos.budget-book:{record['budget_book_id']}:"
        f"version:{record['book_version']}"
    )


def _wire_record(record: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in record.items():
        if isinstance(value, datetime) or (
            hasattr(value, "isoformat") and not isinstance(value, str)
        ):
            result[key] = value.isoformat()
        elif isinstance(value, Decimal):
            result[key] = format(value, "f")
        elif isinstance(value, uuid.UUID):
            result[key] = str(value)
        else:
            result[key] = value
    return result


def _conflict(detail: str) -> EosBudgetRequestError:
    return EosBudgetRequestError("EOS_BUDGET_REQUEST_CONFLICT", detail, status_code=409)


__all__ = [
    "EosBudgetAuthorityMaterializer",
    "ProjectBudgetBindingAuthority",
]
