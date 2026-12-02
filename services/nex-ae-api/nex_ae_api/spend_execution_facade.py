from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from mybee_ax.integrations import (
    HttpBusinessApprovalProviderTransport,
    HttpSpendExecutionProviderTransport,
    NexBusinessApprovalClient,
    NexSpendExecutionClient,
    SpendAllocation,
    SpendEvidence,
    SpendExecutionConsumerError,
    SpendExecutionDraft,
)
from mybee_ax.integrations.nex_business_approval_client import (
    BusinessApprovalConsumerError,
)
from nex_runtime import DEFAULT_USER_SCOPE, SERVICE_SPECS, problem_response

from nex_ae_api.oa_session_client import OaUserSessionClient
from nex_ae_api.product_planning_runtime import ProductPlanningRuntimeError
from nex_ae_api.product_preparation_persistence import (
    ProductPreparationPersistenceError,
)
from nex_ae_api.route_auth import authorize_ae_facade_route_request
from nex_ae_api.service_auth import (
    AeOutboundServiceTokenError,
    resolve_ae_outbound_service_token,
)

DEFAULT_EOS_BASE_URL = f"http://127.0.0.1:{SERVICE_SPECS['nex-eos'].default_port}"
SPEND_REVIEW_AUTHORITY_KIND = "REQUESTER_SPEND_EVIDENCE_REVIEW"


def register_spend_execution_facade_routes(
    app: FastAPI,
    *,
    business_approvals: NexBusinessApprovalClient | None = None,
    spend_executions: NexSpendExecutionClient | None = None,
    oa_session_client: OaUserSessionClient | None = None,
    session_mode: str | None = None,
    review_admission_attempts: int = 61,
    review_admission_interval_seconds: float = 0.25,
    sleeper: Callable[[float], None] = time.sleep,
) -> None:
    if (business_approvals is None) != (spend_executions is None):
        raise ValueError("Spend facade clients must be supplied together.")
    if review_admission_attempts < 1 or review_admission_interval_seconds < 0:
        raise ValueError("Spend review admission retry policy is invalid.")

    @app.post("/api/v1/spend-executions:record-evidence", response_model=None)
    def record_spend_execution_evidence(
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        auth = authorize_ae_facade_route_request(
            request,
            authorization,
            required_user_scopes=(DEFAULT_USER_SCOPE,),
            oa_session_client=oa_session_client,
            session_mode=session_mode,
        )
        if isinstance(auth, JSONResponse):
            return auth
        browser = auth.browser_context
        if browser is None:
            return problem_response(
                request,
                status_code=403,
                error_code="ae.spend_execution_browser_session_required",
                title="AE spend execution browser session required",
                detail="Spend execution requires an authenticated user.",
                retryable=False,
            )
        try:
            proposal_id, envelope_id, execution_id = _identities(payload)
            approvals, spend = (
                (business_approvals, spend_executions)
                if business_approvals is not None and spend_executions is not None
                else _clients()
            )
            proposal = approvals.get_proposal(
                tenant_id=browser.tenant_id,
                subject_id=browser.user_id,
                proposal_id=proposal_id,
                expected_states={"APPROVED"},
            )
            envelope = approvals.get_approved_document_for_proposal(
                proposal=proposal,
                envelope_id=envelope_id,
            )
            allocations = _allocations(payload.get("allocations"))
            executed_amount = sum(
                (item.allocated_amount for item in allocations), Decimal(0)
            )
            draft = SpendExecutionDraft(
                tenant_id=browser.tenant_id,
                execution_id=execution_id,
                company_id=str(proposal["company_id"]),
                envelope_id=envelope_id,
                recorder_subject_id=browser.user_id,
                execution_date=_date(payload.get("execution_date")),
                original_currency=str(envelope["approved_currency"]),
                executed_amount=executed_amount,
                allocations=allocations,
                replay_key=f"spend-execution:{envelope_id}:{execution_id}",
                approved_document_hash=str(envelope["payload_hash"]),
                source_type=_text(payload.get("source_type"), 32),
                source_ref=_optional_text(payload.get("source_ref"), 256),
            )
            evidence = _evidence(
                payload.get("evidence"),
                default_amount=executed_amount,
                default_currency=str(envelope["approved_currency"]),
            )
            receipt = spend.create(draft)
            if receipt["state"] == "DRAFT":
                receipt = spend.record(
                    tenant_id=browser.tenant_id,
                    subject_id=browser.user_id,
                    execution_id=execution_id,
                )
            if receipt["state"] in {"RECORDED", "EVIDENCE_READY"}:
                receipt = spend.attach_evidence(
                    tenant_id=browser.tenant_id,
                    subject_id=browser.user_id,
                    execution_id=execution_id,
                    evidence=evidence,
                )
            else:
                _require_exact_persisted_evidence(receipt, evidence)
            authority_receipt = _stable_authority_receipt(receipt)
            admission = getattr(request.app.state, "ae_product_review_events", None)
            if admission is None:
                raise _unavailable("Product review admission is unavailable.")
            resume = _admit_product_review(
                admission=admission,
                tenant_id=browser.tenant_id,
                requester_ref=browser.user_id,
                authority_ref=f"eos.approved-document:{envelope_id}",
                receipt=authority_receipt,
                attempts=review_admission_attempts,
                interval_seconds=review_admission_interval_seconds,
                sleeper=sleeper,
            )
        except (
            BusinessApprovalConsumerError,
            SpendExecutionConsumerError,
            ProductPlanningRuntimeError,
            ProductPreparationPersistenceError,
            ValueError,
            TypeError,
            InvalidOperation,
        ) as exc:
            return _problem(request, exc)
        return JSONResponse(
            status_code=200,
            content={
                "schema_version": "ae.spend_execution_review_receipt.v1",
                "spend_execution": authority_receipt,
                "product_resume": dict(resume),
                "content_included": False,
            },
        )


def _clients() -> tuple[NexBusinessApprovalClient, NexSpendExecutionClient]:
    try:
        token = resolve_ae_outbound_service_token(
            os.getenv("NEX_AE_TO_EOS_SERVICE_TOKEN") or None,
            audience="nex-eos",
        )
    except AeOutboundServiceTokenError as exc:
        raise _unavailable("EOS service trust is unavailable.") from exc
    base_url = os.getenv("NEX_EOS_BASE_URL", DEFAULT_EOS_BASE_URL).rstrip("/")
    return (
        NexBusinessApprovalClient(
            HttpBusinessApprovalProviderTransport(
                eos_base_url=base_url,
                service_token=token,
                timeout_seconds=20,
            )
        ),
        NexSpendExecutionClient(
            HttpSpendExecutionProviderTransport(
                eos_base_url=base_url,
                service_token=token,
                timeout_seconds=20,
            )
        ),
    )


def _admit_product_review(
    *,
    admission: Any,
    tenant_id: str,
    requester_ref: str,
    authority_ref: str,
    receipt: Mapping[str, Any],
    attempts: int,
    interval_seconds: float,
    sleeper: Callable[[float], None],
) -> dict[str, Any]:
    for attempt in range(attempts):
        result = admission.ingest(
            tenant_id=tenant_id,
            requester_ref=requester_ref,
            authority_kind=SPEND_REVIEW_AUTHORITY_KIND,
            authority_ref=authority_ref,
            receipt=receipt,
        )
        if result.get("matched") is True:
            return dict(result)
        if attempt + 1 < attempts:
            sleeper(interval_seconds)
    raise SpendExecutionConsumerError(
        "ae.spend_execution_review_wait_pending",
        "Product spend-evidence review wait is not ready.",
        status_code=409,
        retryable=True,
    )


def _identities(payload: Mapping[str, Any]) -> tuple[str, str, str]:
    required = {
        "proposal_id",
        "envelope_id",
        "execution_id",
        "execution_date",
        "source_type",
        "source_ref",
        "allocations",
        "evidence",
    }
    if set(payload) != required:
        raise ValueError("Spend execution request fields are invalid.")
    from uuid import UUID

    return tuple(
        str(UUID(_text(payload[field], 64)))
        for field in ("proposal_id", "envelope_id", "execution_id")
    )


def _allocations(value: object) -> tuple[SpendAllocation, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError("Spend allocations are required.")
    result: list[SpendAllocation] = []
    for item in value:
        if not isinstance(item, Mapping) or set(item) != {
            "project_id",
            "project_code",
            "allocated_amount",
        }:
            raise ValueError("Spend allocation fields are invalid.")
        result.append(
            SpendAllocation(
                project_id=_text(item["project_id"], 64),
                project_code=_text(item["project_code"], 11),
                allocated_amount=Decimal(str(item["allocated_amount"])),
            )
        )
    return tuple(result)


def _evidence(
    value: object, *, default_amount: Decimal, default_currency: str
) -> SpendEvidence:
    required = {
        "evidence_id",
        "evidence_type",
        "object_ref",
        "display_name",
        "media_type",
        "size_bytes",
        "content_sha256",
        "source_identity",
        "external_document_no",
        "issue_date",
        "evidence_amount",
        "evidence_currency",
    }
    if not isinstance(value, Mapping) or set(value) != required:
        raise ValueError("Spend evidence fields are invalid.")
    amount = value.get("evidence_amount")
    currency = value.get("evidence_currency")
    return SpendEvidence(
        evidence_id=_text(value["evidence_id"], 64),
        evidence_type=_text(value["evidence_type"], 24),
        object_ref=_text(value["object_ref"], 256),
        display_name=_text(value["display_name"], 512),
        media_type=_text(value["media_type"], 192),
        size_bytes=_integer(value["size_bytes"]),
        content_sha256=_text(value["content_sha256"], 64),
        source_identity=_optional_text(value.get("source_identity"), 256),
        external_document_no=_optional_text(value.get("external_document_no"), 256),
        issue_date=(
            _date(value["issue_date"]) if value.get("issue_date") is not None else None
        ),
        evidence_amount=(
            Decimal(str(amount)) if amount is not None else default_amount
        ),
        evidence_currency=(
            _text(currency, 3).upper() if currency is not None else default_currency
        ),
    )


def _date(value: object) -> date:
    if not isinstance(value, str):
        raise ValueError("Date value is required.")
    return date.fromisoformat(value)


def _require_exact_persisted_evidence(
    projection: Mapping[str, Any], expected: SpendEvidence
) -> None:
    evidence = projection.get("evidence")
    if not isinstance(evidence, list) or len(evidence) != 1:
        raise _conflict("Linked SpendExecution evidence differs from the replay.")
    observed = evidence[0]
    if not isinstance(observed, Mapping) or (
        str(observed.get("evidence_id")) != expected.evidence_id
        or observed.get("evidence_type") != expected.evidence_type
        or observed.get("object_ref") != expected.object_ref
        or observed.get("display_name") != expected.display_name
        or observed.get("media_type") != expected.media_type
        or int(observed.get("size_bytes", -1)) != expected.size_bytes
        or observed.get("content_sha256") != expected.content_sha256
        or observed.get("source_identity") != expected.source_identity
        or observed.get("external_document_no") != expected.external_document_no
        or str(observed.get("issue_date") or "")
        != (expected.issue_date.isoformat() if expected.issue_date else "")
        or str(observed.get("evidence_amount") or "")
        != (format(expected.evidence_amount, ".4f") if expected.evidence_amount else "")
        or observed.get("evidence_currency") != expected.evidence_currency
    ):
        raise _conflict("Linked SpendExecution evidence differs from the replay.")


def _stable_authority_receipt(projection: Mapping[str, Any]) -> dict[str, Any]:
    fields = (
        "schema_version",
        "tenant_id",
        "execution_id",
        "company_id",
        "envelope_id",
        "recorder_subject_id",
        "executed_amount",
        "original_currency",
        "semantic_hash",
        "approved_document_hash",
        "project_set_hash",
        "allocations",
        "evidence",
    )
    return {**{field: projection[field] for field in fields}, "state": "EVIDENCE_READY"}


def _text(value: object, maximum: int) -> str:
    normalized = str(value or "").strip()
    if not normalized or len(normalized) > maximum:
        raise ValueError("Stable text value is invalid.")
    return normalized


def _optional_text(value: object, maximum: int) -> str | None:
    return None if value is None else _text(value, maximum)


def _integer(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("Integer value is invalid.")
    result = int(value)
    if result < 0:
        raise ValueError("Integer value is invalid.")
    return result


def _problem(request: Request, exc: Exception) -> JSONResponse:
    status_code = int(getattr(exc, "status_code", 422))
    retryable = bool(getattr(exc, "retryable", False))
    if isinstance(
        exc, (ProductPlanningRuntimeError, ProductPreparationPersistenceError)
    ):
        status_code = 503 if retryable else 409
    return problem_response(
        request,
        status_code=status_code,
        error_code=str(getattr(exc, "error_code", "ae.spend_execution_invalid")),
        title="AE spend execution request failed",
        detail=str(getattr(exc, "detail", str(exc))),
        retryable=retryable,
    )


def _unavailable(detail: str) -> SpendExecutionConsumerError:
    return SpendExecutionConsumerError(
        "ae.spend_execution_unavailable",
        detail,
        status_code=503,
        retryable=True,
    )


def _conflict(detail: str) -> SpendExecutionConsumerError:
    return SpendExecutionConsumerError(
        "ae.spend_execution_replay_conflict",
        detail,
        status_code=409,
    )


__all__ = ("register_spend_execution_facade_routes",)
