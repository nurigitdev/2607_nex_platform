from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .authorization import AuthorizationSource, AuthorizationSubjectDenied
from .budget_requests import EOS_BUDGET_REQUEST_REVISION_TABLE
from .project_application_approvals import EOS_PROJECT_APP_APPROVAL_TABLE
from .project_applications import (
    EOS_PROJECT_APPLICATION_TABLE,
    EOS_PROJECT_APP_REVISION_TABLE,
    SqlAlchemyEosProjectApplicationRepository,
)
from .project_budget_intents import (
    PROJECT_INITIAL_BUDGET_FINANCE_SCOPE,
    EosProjectBudgetIntentError,
    authority_bind_project_budget_intent,
    project_budget_intent_from_application,
)
from .project_initial_budget_finalizer import (
    EosProjectInitialBudgetFinalizer,
    EosProjectInitialBudgetFinalizerError,
)
from .projects import EOS_PROJECT_TABLE


DETAIL_ADMISSION_SCHEMA_VERSION = "eos_project_initial_budget_detail_admission.v1"


class EosProjectInitialBudgetDetailAdmissionError(RuntimeError):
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


class EosProjectInitialBudgetDetailAdmissionService:
    """Admit exact Account detail beneath one approved ROUGH ceiling."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        applications: SqlAlchemyEosProjectApplicationRepository,
        finalizer: EosProjectInitialBudgetFinalizer,
        authorization_source: AuthorizationSource,
        clock=None,
    ) -> None:
        self._session_factory = session_factory
        self._applications = applications
        self._finalizer = finalizer
        self._authorization_source = authorization_source
        self._clock = clock or (lambda: datetime.now(UTC))

    def admit(
        self,
        *,
        tenant_id: str,
        project_request_code: str,
        detailed_budget_intent: Mapping[str, Any],
        admitted_by: str,
    ) -> dict[str, Any]:
        authorization = self._authorize(tenant_id=tenant_id, subject_id=admitted_by)
        current = self._applications.get_by_request_code(
            tenant_id=tenant_id,
            project_request_code=project_request_code,
        )
        if current is None:
            raise _not_found()
        original_intent = project_budget_intent_from_application(current["payload"])
        if original_intent is None or original_intent["mode"] != "ROUGH":
            raise _conflict("Project application is not awaiting ROUGH Budget detail")
        if current["state"] != "APPROVED":
            raise _conflict("Project must be approved before Budget detail admission")
        if admitted_by == current["applicant_subject_id"]:
            raise _denied("Project applicant cannot admit the same initial Budget detail")

        default_nvt = (
            current["payload"].get("nvt_project_id")
            or current.get("approved_project_id")
        )
        source_hashes = self._source_detail_hashes(
            tenant_id=tenant_id,
            application_id=str(current["application_id"]),
            application_revision=int(current["current_revision"]),
        )
        if source_hashes:
            business_input = dict(detailed_budget_intent)
            if (
                original_intent["context_kind"] == "ANNUAL_MOTHER"
                and business_input.get("requested_posting_policy") is None
            ):
                business_input["requested_posting_policy"] = original_intent[
                    "requested_posting_policy"
                ]
            try:
                replay_intent = authority_bind_project_budget_intent(
                    business_input,
                    context_kind=str(original_intent["context_kind"]),
                )
            except Exception as exc:
                raise _invalid(str(getattr(exc, "detail", exc))) from exc
            admitted = {
                "budget_intent": replay_intent,
                "budget_authority_context": current["payload"][
                    "budget_authority_context"
                ],
            }
        else:
            try:
                admitted = self._applications.admit_budget_intent(
                    tenant_id=tenant_id,
                    company_id=str(current["payload"]["company_id"]),
                    default_nvt_project_id=str(default_nvt),
                    budget_intent=detailed_budget_intent,
                )
            except Exception as exc:
                if isinstance(exc, EosProjectInitialBudgetDetailAdmissionError):
                    raise
                if isinstance(exc, EosProjectBudgetIntentError):
                    raise _invalid(exc.detail) from exc
                if hasattr(exc, "error_code") and hasattr(exc, "status_code"):
                    raise EosProjectInitialBudgetDetailAdmissionError(
                        str(getattr(exc, "error_code")),
                        str(getattr(exc, "detail", exc)),
                        status_code=int(getattr(exc, "status_code")),
                        retryable=bool(getattr(exc, "retryable", False)),
                    ) from exc
                raise
        detailed = admitted["budget_intent"]
        _require_exact_detail(
            original=original_intent,
            detailed=detailed,
            original_context=current["payload"]["budget_authority_context"],
            admitted_context=admitted["budget_authority_context"],
        )
        detail_hash = _detail_admission_hash(
            tenant_id=tenant_id,
            project_request_code=project_request_code,
            application_revision=int(current["current_revision"]),
            original_intent_hash=str(original_intent["intent_hash"]),
            detailed_intent_hash=str(detailed["intent_hash"]),
            finance_subject_id=admitted_by,
            authorization_revision=str(authorization["revision_hash"]),
        )
        admitted_at = _aware(self._clock())
        try:
            with self._session_factory.begin() as session:
                application = _load_application(
                    session,
                    tenant_id=tenant_id,
                    project_request_code=project_request_code,
                )
                revision = _load_revision(session, application)
                approval = _load_approval(session, application)
                _require_unchanged_source(
                    application=application,
                    revision=revision,
                    approval=approval,
                    original_intent_hash=str(original_intent["intent_hash"]),
                )
                _require_active_project(session, application)
                _require_single_detail_semantics(
                    session,
                    tenant_id=tenant_id,
                    application_id=str(application["application_id"]),
                    application_revision=int(application["current_revision"]),
                    detailed_intent_hash=str(detailed["intent_hash"]),
                )
                result = self._finalizer.admit_rough_detail_in_session(
                    session,
                    application=application,
                    revision=revision,
                    approval=approval,
                    detailed_intent=detailed,
                    admitted_by=admitted_by,
                    detail_admission_hash=detail_hash,
                    admitted_at=admitted_at,
                )
        except EosProjectInitialBudgetDetailAdmissionError:
            raise
        except EosProjectInitialBudgetFinalizerError as exc:
            raise EosProjectInitialBudgetDetailAdmissionError(
                exc.error_code,
                exc.detail,
                status_code=exc.status_code,
                retryable=exc.retryable,
            ) from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        return {
            "schema_version": DETAIL_ADMISSION_SCHEMA_VERSION,
            "project_request_code": project_request_code,
            "project_code": str(current["approved_project_code"]),
            "budget_readiness": "BUDGET_APPROVED",
            "spending_authority": (
                "AVAILABLE" if result["bindings"] else "BLOCKED"
            ),
            **result,
        }

    def _source_detail_hashes(
        self,
        *,
        tenant_id: str,
        application_id: str,
        application_revision: int,
    ) -> set[str]:
        try:
            with self._session_factory() as session:
                return _source_detail_hashes(
                    session,
                    tenant_id=tenant_id,
                    application_id=application_id,
                    application_revision=application_revision,
                )
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def _authorize(self, *, tenant_id: str, subject_id: str) -> Mapping[str, Any]:
        try:
            value = self._authorization_source.effective_authorization(
                tenant_id=tenant_id, subject_id=subject_id
            )
        except AuthorizationSubjectDenied as exc:
            raise _denied("OA denied initial Budget detail authority") from exc
        except Exception as exc:
            raise _unavailable("OA initial Budget detail authority is unavailable") from exc
        scopes = value.get("scopes") if isinstance(value, Mapping) else None
        roles = value.get("roles") if isinstance(value, Mapping) else None
        if (
            not isinstance(value, Mapping)
            or value.get("active") is not True
            or value.get("tenant_id") != tenant_id
            or value.get("subject_id") != subject_id
            or not isinstance(scopes, Sequence)
            or isinstance(scopes, (str, bytes))
            or PROJECT_INITIAL_BUDGET_FINANCE_SCOPE not in scopes
            or not isinstance(roles, Sequence)
            or isinstance(roles, (str, bytes))
            or "finance_approver" not in roles
            or not isinstance(value.get("revision_hash"), str)
            or not value["revision_hash"]
        ):
            raise _denied("Fresh finance authority is required for Budget detail")
        return value


def _require_exact_detail(
    *,
    original: Mapping[str, Any],
    detailed: Mapping[str, Any],
    original_context: Mapping[str, Any],
    admitted_context: Mapping[str, Any],
) -> None:
    if detailed["mode"] != "ACCOUNT_DETAILED":
        raise _invalid("ROUGH detail admission requires ACCOUNT_DETAILED mode")
    stable_fields = (
        "context_kind",
        "requested_posting_policy",
        "fiscal_year",
        "effective_from",
        "effective_until",
    )
    if any(detailed[field] != original[field] for field in stable_fields):
        raise _conflict("Budget detail changed the approved ROUGH scope")
    if dict(admitted_context) != dict(original_context):
        raise _conflict("Budget authority context changed after Project approval")
    rough = original["rough"]
    if any(line["currency"] != rough["currency"] for line in detailed["account_lines"]):
        raise _conflict("Budget detail currency differs from the approved ceiling")
    total = sum(
        (Decimal(str(line["amount"])) for line in detailed["account_lines"]),
        Decimal(0),
    )
    if total != Decimal(str(rough["total_amount"])):
        raise _conflict("Budget detail must equal the approved ROUGH ceiling")


def _load_application(
    session: Session, *, tenant_id: str, project_request_code: str
) -> Mapping[str, Any]:
    row = (
        session.execute(
            select(EOS_PROJECT_APPLICATION_TABLE)
            .where(
                EOS_PROJECT_APPLICATION_TABLE.c.tenant_id == tenant_id,
                EOS_PROJECT_APPLICATION_TABLE.c.project_request_code
                == project_request_code,
            )
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise _not_found()
    if row["state"] != "APPROVED":
        raise _conflict("Project application is not approved")
    return dict(row)


def _load_revision(session: Session, application: Mapping[str, Any]) -> dict[str, Any]:
    row = (
        session.execute(
            select(EOS_PROJECT_APP_REVISION_TABLE).where(
                EOS_PROJECT_APP_REVISION_TABLE.c.tenant_id
                == application["tenant_id"],
                EOS_PROJECT_APP_REVISION_TABLE.c.application_id
                == application["application_id"],
                EOS_PROJECT_APP_REVISION_TABLE.c.revision
                == application["current_revision"],
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise _unavailable("Project application revision is unavailable")
    return {**dict(row), "payload": json.loads(str(row["payload_json"]))}


def _load_approval(session: Session, application: Mapping[str, Any]) -> Mapping[str, Any]:
    row = (
        session.execute(
            select(EOS_PROJECT_APP_APPROVAL_TABLE).where(
                EOS_PROJECT_APP_APPROVAL_TABLE.c.tenant_id
                == application["tenant_id"],
                EOS_PROJECT_APP_APPROVAL_TABLE.c.application_id
                == application["application_id"],
                EOS_PROJECT_APP_APPROVAL_TABLE.c.application_revision
                == application["current_revision"],
                EOS_PROJECT_APP_APPROVAL_TABLE.c.state == "APPROVED",
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise _conflict("Final Project committee proof is unavailable")
    return dict(row)


def _require_unchanged_source(
    *,
    application: Mapping[str, Any],
    revision: Mapping[str, Any],
    approval: Mapping[str, Any],
    original_intent_hash: str,
) -> None:
    intent = project_budget_intent_from_application(revision["payload"])
    if (
        intent is None
        or intent["mode"] != "ROUGH"
        or intent["intent_hash"] != original_intent_hash
        or approval["budget_intent_hash"] != original_intent_hash
        or int(approval["application_revision"]) != int(application["current_revision"])
        or not approval.get("composite_approval_hash")
    ):
        raise _conflict("Approved ROUGH Project proof changed before detail admission")


def _require_active_project(session: Session, application: Mapping[str, Any]) -> None:
    row = (
        session.execute(
            select(EOS_PROJECT_TABLE.c.project_code, EOS_PROJECT_TABLE.c.status).where(
                EOS_PROJECT_TABLE.c.tenant_id == application["tenant_id"],
                EOS_PROJECT_TABLE.c.project_id == application["approved_project_id"],
            )
        )
        .mappings()
        .one_or_none()
    )
    if (
        row is None
        or row["status"] != "ACTIVE"
        or row["project_code"] != application["approved_project_code"]
    ):
        raise _conflict("Approved Project is not ACTIVE in the same tenant")


def _require_single_detail_semantics(
    session: Session,
    *,
    tenant_id: str,
    application_id: str,
    application_revision: int,
    detailed_intent_hash: str,
) -> None:
    hashes = _source_detail_hashes(
        session,
        tenant_id=tenant_id,
        application_id=application_id,
        application_revision=application_revision,
    )
    if hashes and hashes != {detailed_intent_hash}:
        raise _conflict("A different initial Budget detail was already admitted")


def _source_detail_hashes(
    session: Session,
    *,
    tenant_id: str,
    application_id: str,
    application_revision: int,
) -> set[str]:
    return set(
        session.execute(
            select(EOS_BUDGET_REQUEST_REVISION_TABLE.c.source_budget_intent_hash).where(
                EOS_BUDGET_REQUEST_REVISION_TABLE.c.tenant_id == tenant_id,
                EOS_BUDGET_REQUEST_REVISION_TABLE.c.source_application_id
                == application_id,
                EOS_BUDGET_REQUEST_REVISION_TABLE.c.source_application_revision
                == application_revision,
                EOS_BUDGET_REQUEST_REVISION_TABLE.c.source_kind
                == "PROJECT_APPLICATION_BUDGET_INTENT",
            )
        ).scalars()
    )


def _detail_admission_hash(**semantic: Any) -> str:
    return semantic_sha256_hash_ref(
        {
            "domain": "EOS-PROJECT-INITIAL-BUDGET-DETAIL-ADMISSION-V1",
            "admission": semantic,
        }
    )


def _aware(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("Detail admission clock must be timezone-aware")
    return value.astimezone(UTC)


def _invalid(detail: str) -> EosProjectInitialBudgetDetailAdmissionError:
    return EosProjectInitialBudgetDetailAdmissionError(
        "EOS_PROJECT_INITIAL_BUDGET_DETAIL_INVALID", detail, status_code=422
    )


def _not_found() -> EosProjectInitialBudgetDetailAdmissionError:
    return EosProjectInitialBudgetDetailAdmissionError(
        "EOS_PROJECT_APPLICATION_NOT_FOUND",
        "Project application was not found",
        status_code=404,
    )


def _denied(detail: str) -> EosProjectInitialBudgetDetailAdmissionError:
    return EosProjectInitialBudgetDetailAdmissionError(
        "EOS_PROJECT_INITIAL_BUDGET_DETAIL_AUTHORIZATION_DENIED",
        detail,
        status_code=403,
    )


def _conflict(detail: str) -> EosProjectInitialBudgetDetailAdmissionError:
    return EosProjectInitialBudgetDetailAdmissionError(
        "EOS_PROJECT_INITIAL_BUDGET_DETAIL_CONFLICT", detail, status_code=409
    )


def _unavailable(
    detail: str = "Initial Budget detail persistence is unavailable",
) -> EosProjectInitialBudgetDetailAdmissionError:
    return EosProjectInitialBudgetDetailAdmissionError(
        "EOS_PROJECT_INITIAL_BUDGET_DETAIL_UNAVAILABLE",
        detail,
        status_code=503,
        retryable=True,
    )


__all__ = [
    "DETAIL_ADMISSION_SCHEMA_VERSION",
    "EosProjectInitialBudgetDetailAdmissionError",
    "EosProjectInitialBudgetDetailAdmissionService",
]
