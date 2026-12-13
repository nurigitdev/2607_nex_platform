from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from nex_runtime import problem_response

from .approval_policies import (
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    EosApprovalPolicyError,
    SqlAlchemyEosApprovalPolicyRepository,
)
from .organization_api import _admit_admin
from .tenant_business_foundation import TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE

_FEDERATED_CONTEXT_HEADER = "X-NEX-Federated-Operator-Context"


def register_approval_policy_administration_routes(app: FastAPI) -> None:
    @app.post(
        "/internal/v1/admin/tenants/{tenant_id}/approval-policies",
        response_model=None,
        operation_id="TENANT.APPROVAL_POLICY.REGISTER",
    )
    def register_approval_policy(
        tenant_id: str,
        payload: dict[str, Any],
        request: Request,
        authorization: str | None = Header(default=None),
        operator_context: str | None = Header(
            default=None, alias=_FEDERATED_CONTEXT_HEADER
        ),
    ):
        admitted = _admit_admin(
            request,
            authorization,
            operator_context,
            tenant_id=tenant_id,
            required_scope=TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE,
        )
        if isinstance(admitted, JSONResponse):
            return admitted
        repository = _repository(request)
        if isinstance(repository, JSONResponse):
            return repository
        try:
            result = repository.register_policy(_policy_input(tenant_id, payload))
        except EosApprovalPolicyError as exc:
            return problem_response(
                request,
                status_code=exc.status_code,
                error_code=exc.error_code,
                title="Tenant approval policy registration failed",
                detail=exc.detail,
                retryable=exc.status_code >= 500,
            )
        return JSONResponse(result, 200)


def _repository(
    request: Request,
) -> SqlAlchemyEosApprovalPolicyRepository | JSONResponse:
    value = getattr(request.app.state, "eos_approval_policies", None)
    if isinstance(value, SqlAlchemyEosApprovalPolicyRepository):
        return value
    return problem_response(
        request,
        status_code=503,
        error_code="EOS_APPROVAL_POLICY_UNAVAILABLE",
        title="Tenant approval policy unavailable",
        detail="EOS approval policy persistence is not configured.",
        retryable=True,
    )


def _policy_input(tenant_id: str, payload: Mapping[str, Any]) -> ApprovalPolicyInput:
    stages = payload.get("stages")
    if isinstance(stages, (str, bytes)) or not isinstance(stages, Sequence):
        raise _invalid("stages must be an array")
    return ApprovalPolicyInput(
        tenant_id=tenant_id,
        approval_policy_id=_text(payload, "approval_policy_id"),
        policy_key=_text(payload, "policy_key"),
        version=_integer(payload, "version", default=1),
        name=_text(payload, "name"),
        approval_domain=_text(payload, "approval_domain"),
        risk_level=_optional_text(payload, "risk_level"),
        minimum_amount=_optional_decimal(payload, "minimum_amount"),
        maximum_amount=_optional_decimal(payload, "maximum_amount"),
        project_id=_optional_text(payload, "project_id"),
        account_id=_optional_text(payload, "account_id"),
        transaction_type=_optional_text(payload, "transaction_type"),
        status=_optional_text(payload, "status") or "ACTIVE",
        effective_from=_timestamp(payload, "effective_from"),
        effective_until=(
            _timestamp(payload, "effective_until")
            if payload.get("effective_until") is not None
            else None
        ),
        stages=tuple(_stage(value) for value in stages),
    )


def _stage(value: object) -> ApprovalPolicyStageInput:
    if not isinstance(value, Mapping):
        raise _invalid("stages must contain objects")
    return ApprovalPolicyStageInput(
        position_type=_optional_text(value, "position_type"),
        quorum_count=_integer(value, "quorum_count", default=1),
        separation_policy=(
            _optional_text(value, "separation_policy") or "REQUESTER_EXCLUDED"
        ),
        routing_mode=(
            _optional_text(value, "routing_mode") or "ORGANIZATION_LADDER"
        ),
        authority_role=_optional_text(value, "authority_role"),
        line_type=_optional_text(value, "line_type"),
        line_order=(
            _integer(value, "line_order", default=0)
            if value.get("line_order") is not None
            else None
        ),
    )


def _text(value: Mapping[str, Any], field: str) -> str:
    normalized = str(value.get(field) or "").strip()
    if not normalized:
        raise _invalid(f"{field} is required")
    return normalized


def _optional_text(value: Mapping[str, Any], field: str) -> str | None:
    if value.get(field) is None:
        return None
    return _text(value, field)


def _integer(value: Mapping[str, Any], field: str, *, default: int) -> int:
    raw = value.get(field, default)
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise _invalid(f"{field} must be an integer")
    return raw


def _optional_decimal(value: Mapping[str, Any], field: str) -> Decimal | None:
    raw = value.get(field)
    if raw is None:
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise _invalid(f"{field} must be a decimal") from exc


def _timestamp(value: Mapping[str, Any], field: str) -> datetime:
    raw = _text(value, field)
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise _invalid(f"{field} must be an ISO 8601 timestamp") from exc


def _invalid(detail: str) -> EosApprovalPolicyError:
    return EosApprovalPolicyError(
        "EOS_APPROVAL_POLICY_INVALID", detail, status_code=422
    )


__all__ = ["register_approval_policy_administration_routes"]
