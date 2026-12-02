"""Typed MyBee consumer for the canonical EOS SpendExecution lifecycle."""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref

CREATE_OPERATION = "FINANCE.SPEND_EXECUTION.CREATE"
GET_OPERATION = "FINANCE.SPEND_EXECUTION.GET"
RECORD_OPERATION = "FINANCE.SPEND_EXECUTION.RECORD"
ATTACH_EVIDENCE_OPERATION = "FINANCE.SPEND_EXECUTION.ATTACH_EVIDENCE"
CREATE_PATH = "/internal/v2/spend-executions"
GET_PATH = "/internal/v2/spend-executions/{execution_id}"
RECORD_PATH = "/internal/v2/spend-executions/{execution_id}:record"
EVIDENCE_PATH = "/internal/v2/spend-executions/{execution_id}:evidence"


class SpendExecutionConsumerError(RuntimeError):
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
class SpendAllocation:
    project_id: str
    project_code: str
    allocated_amount: Decimal


@dataclass(frozen=True)
class SpendEvidence:
    evidence_id: str
    evidence_type: str
    object_ref: str
    display_name: str
    media_type: str
    size_bytes: int
    content_sha256: str
    source_identity: str | None = None
    external_document_no: str | None = None
    issue_date: date | None = None
    evidence_amount: Decimal | None = None
    evidence_currency: str | None = None


@dataclass(frozen=True)
class SpendExecutionDraft:
    tenant_id: str
    execution_id: str
    company_id: str
    envelope_id: str
    recorder_subject_id: str
    execution_date: date
    original_currency: str
    executed_amount: Decimal
    allocations: tuple[SpendAllocation, ...]
    replay_key: str
    approved_document_hash: str
    source_type: str
    source_ref: str | None = None


@dataclass(frozen=True)
class SpendExecutionProviderRequest:
    method: str
    path: str
    operation_id: str
    tenant_id: str
    subject_id: str
    payload: Mapping[str, Any] | None = None


class SpendExecutionProviderTransport(Protocol):
    def send(self, request: SpendExecutionProviderRequest) -> Mapping[str, Any]: ...


class NexSpendExecutionClient:
    def __init__(self, transport: SpendExecutionProviderTransport) -> None:
        self._transport = transport

    def create(self, draft: SpendExecutionDraft) -> Mapping[str, Any]:
        admitted = _draft(draft)
        result = self._transport.send(
            SpendExecutionProviderRequest(
                method="POST",
                path=CREATE_PATH,
                operation_id=CREATE_OPERATION,
                tenant_id=admitted.tenant_id,
                subject_id=admitted.recorder_subject_id,
                payload=MappingProxyType(
                    {
                        "execution_id": admitted.execution_id,
                        "company_id": admitted.company_id,
                        "envelope_id": admitted.envelope_id,
                        "execution_date": admitted.execution_date.isoformat(),
                        "original_currency": admitted.original_currency,
                        "executed_amount": _money_text(admitted.executed_amount),
                        "allocations": [
                            {
                                "project_id": item.project_id,
                                "project_code": item.project_code,
                                "allocated_amount": _money_text(item.allocated_amount),
                            }
                            for item in admitted.allocations
                        ],
                        "replay_key": admitted.replay_key,
                        "approved_document_hash": admitted.approved_document_hash,
                        "source_type": admitted.source_type,
                        "source_ref": admitted.source_ref,
                    }
                ),
            )
        )
        return admit_spend_execution(
            result,
            tenant_id=admitted.tenant_id,
            execution_id=admitted.execution_id,
            recorder_subject_id=admitted.recorder_subject_id,
            expected_states={
                "DRAFT",
                "RECORDED",
                "EVIDENCE_READY",
                "VOUCHER_LINKED",
                "POSTED",
            },
        )

    def record(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        execution_id: str,
    ) -> Mapping[str, Any]:
        return admit_spend_execution(
            self._transport.send(
                SpendExecutionProviderRequest(
                    method="POST",
                    path=RECORD_PATH.format(execution_id=_uuid(execution_id)),
                    operation_id=RECORD_OPERATION,
                    tenant_id=_text(tenant_id, 128),
                    subject_id=_text(subject_id, 128),
                )
            ),
            tenant_id=tenant_id,
            execution_id=execution_id,
            recorder_subject_id=subject_id,
            expected_states={"RECORDED", "EVIDENCE_READY"},
        )

    def attach_evidence(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        execution_id: str,
        evidence: SpendEvidence,
    ) -> Mapping[str, Any]:
        admitted = _evidence(evidence)
        result = self._transport.send(
            SpendExecutionProviderRequest(
                method="POST",
                path=EVIDENCE_PATH.format(execution_id=_uuid(execution_id)),
                operation_id=ATTACH_EVIDENCE_OPERATION,
                tenant_id=_text(tenant_id, 128),
                subject_id=_text(subject_id, 128),
                payload=MappingProxyType(
                    {
                        "evidence_id": admitted.evidence_id,
                        "evidence_type": admitted.evidence_type,
                        "object_ref": admitted.object_ref,
                        "display_name": admitted.display_name,
                        "media_type": admitted.media_type,
                        "size_bytes": admitted.size_bytes,
                        "content_sha256": admitted.content_sha256,
                        "source_identity": admitted.source_identity,
                        "external_document_no": admitted.external_document_no,
                        "issue_date": (
                            admitted.issue_date.isoformat()
                            if admitted.issue_date is not None
                            else None
                        ),
                        "evidence_amount": (
                            _money_text(admitted.evidence_amount)
                            if admitted.evidence_amount is not None
                            else None
                        ),
                        "evidence_currency": admitted.evidence_currency,
                    }
                ),
            )
        )
        return admit_spend_execution(
            result,
            tenant_id=tenant_id,
            execution_id=execution_id,
            recorder_subject_id=subject_id,
            expected_states={"EVIDENCE_READY"},
        )

    def get(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        execution_id: str,
        expected_states: set[str] | frozenset[str],
    ) -> Mapping[str, Any]:
        return admit_spend_execution(
            self._transport.send(
                SpendExecutionProviderRequest(
                    method="GET",
                    path=GET_PATH.format(execution_id=_uuid(execution_id)),
                    operation_id=GET_OPERATION,
                    tenant_id=_text(tenant_id, 128),
                    subject_id=_text(subject_id, 128),
                )
            ),
            tenant_id=tenant_id,
            execution_id=execution_id,
            recorder_subject_id=subject_id,
            expected_states=expected_states,
        )


class HttpSpendExecutionProviderTransport:
    def __init__(
        self,
        *,
        eos_base_url: str,
        service_token: str,
        timeout_seconds: float = 15.0,
    ) -> None:
        parsed = urlparse(eos_base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise _invalid("SpendExecution base URL must use HTTP(S).")
        if not isinstance(service_token, str) or not service_token.strip():
            raise _invalid("SpendExecution service token is required.")
        if timeout_seconds <= 0:
            raise _invalid("SpendExecution timeout must be positive.")
        self._base_url = eos_base_url.rstrip("/") + "/"
        self._service_token = service_token.strip()
        self._timeout_seconds = float(timeout_seconds)

    def send(self, request: SpendExecutionProviderRequest) -> Mapping[str, Any]:
        body = (
            json.dumps(dict(request.payload), separators=(",", ":")).encode("utf-8")
            if request.payload is not None
            else None
        )
        outbound = Request(
            urljoin(self._base_url, request.path.lstrip("/")),
            data=body,
            method=request.method,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {self._service_token}",
                "Content-Type": "application/json",
                "X-NeX-Tenant-Id": request.tenant_id,
                "X-NeX-Subject-Id": request.subject_id,
                "X-NeX-Operation-Id": request.operation_id,
            },
        )
        try:
            with urlopen(
                outbound, timeout=self._timeout_seconds
            ) as response:  # noqa: S310
                payload = json.loads(response.read().decode("utf-8"))
                if not isinstance(payload, Mapping):
                    raise _invalid("EOS SpendExecution response is not an object.")
                return payload
        except HTTPError as exc:
            problem = _problem(exc.read())
            raise SpendExecutionConsumerError(
                str(problem.get("error_code") or "EOS_SPEND_EXECUTION_REJECTED"),
                "EOS rejected the SpendExecution request.",
                status_code=exc.code,
                retryable=bool(problem.get("retryable", exc.code >= 500)),
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise SpendExecutionConsumerError(
                "EOS_SPEND_EXECUTION_UNAVAILABLE",
                "EOS SpendExecution endpoint is unavailable.",
                status_code=503,
                retryable=True,
            ) from exc


def admit_spend_execution(
    value: Mapping[str, Any],
    *,
    tenant_id: str,
    execution_id: str,
    recorder_subject_id: str,
    expected_states: set[str] | frozenset[str],
) -> Mapping[str, Any]:
    if (
        not isinstance(value, Mapping)
        or value.get("schema_version") != "eos_spend_execution.v1"
    ):
        raise _invalid("EOS SpendExecution projection is invalid.")
    projection = dict(value)
    if (
        projection.get("tenant_id") != _text(tenant_id, 128)
        or projection.get("execution_id") != _uuid(execution_id)
        or projection.get("recorder_subject_id") != _text(recorder_subject_id, 128)
        or projection.get("state") not in expected_states
    ):
        raise _conflict("EOS SpendExecution projection binding differs.")
    for field in ("company_id", "envelope_id"):
        _uuid(projection.get(field))
    for field in ("semantic_hash", "approved_document_hash", "project_set_hash"):
        _hash_ref(projection.get(field))
    _money(projection.get("executed_amount"))
    allocations = projection.get("allocations")
    evidence = projection.get("evidence")
    if not isinstance(allocations, list) or not allocations:
        raise _invalid("EOS SpendExecution allocations are missing.")
    if not isinstance(evidence, list):
        raise _invalid("EOS SpendExecution evidence is invalid.")
    if projection["state"] == "EVIDENCE_READY" and not evidence:
        raise _conflict("EVIDENCE_READY SpendExecution has no evidence.")
    for item in allocations:
        if not isinstance(item, Mapping):
            raise _invalid("EOS SpendExecution allocation is invalid.")
        _uuid(item.get("project_id"))
        _text(item.get("project_code"), 11)
        _money(item.get("allocated_amount"))
    for item in evidence:
        if not isinstance(item, Mapping):
            raise _invalid("EOS SpendExecution evidence item is invalid.")
        _uuid(item.get("evidence_id"))
        _hash_ref(item.get("evidence_hash"))
    return MappingProxyType(projection)


def spend_execution_voucher_binding(
    value: Mapping[str, Any], *, project_id: str
) -> Mapping[str, Any]:
    admitted = admit_spend_execution(
        value,
        tenant_id=str(value.get("tenant_id") or ""),
        execution_id=str(value.get("execution_id") or ""),
        recorder_subject_id=str(value.get("recorder_subject_id") or ""),
        expected_states={"EVIDENCE_READY"},
    )
    evidence = admitted["evidence"]
    admitted_project_id = _uuid(project_id)
    project_allocations = [
        item
        for item in admitted["allocations"]
        if item.get("project_id") == admitted_project_id
    ]
    if len(project_allocations) != 1:
        raise _conflict(
            "SpendExecution does not contain one exact VoucherCandidate allocation."
        )
    return MappingProxyType(
        {
            "type": "eos.spend_execution",
            "id": admitted["execution_id"],
            "hash": admitted["semantic_hash"],
            "bound_amount": _money_text(
                _money(project_allocations[0]["allocated_amount"])
            ),
            "evidence_set_hash": spend_evidence_set_hash(
                admitted["execution_id"], evidence
            ),
        }
    )


def spend_evidence_set_hash(
    execution_id: object, evidence: Sequence[Mapping[str, Any]]
) -> str:
    records = sorted(
        (
            {
                "evidence_id": _uuid(item.get("evidence_id")),
                "evidence_hash": _hash_ref(item.get("evidence_hash")),
                "evidence_amount": (
                    _money_text(_money(item.get("evidence_amount")))
                    if item.get("evidence_amount") is not None
                    else None
                ),
                "evidence_currency": (
                    _currency(item.get("evidence_currency"))
                    if item.get("evidence_currency") is not None
                    else None
                ),
            }
            for item in evidence
        ),
        key=lambda item: item["evidence_id"],
    )
    return semantic_sha256_hash_ref(
        {
            "schema_version": "eos_spend_evidence_set.v1",
            "spend_execution_id": _uuid(execution_id),
            "evidence": records,
        }
    )


def _draft(value: SpendExecutionDraft) -> SpendExecutionDraft:
    if not isinstance(value, SpendExecutionDraft):
        raise _invalid("SpendExecution draft type is invalid.")
    amount = _money(value.executed_amount)
    if (
        not value.allocations
        or sum(
            (_money(item.allocated_amount) for item in value.allocations), Decimal(0)
        )
        != amount
    ):
        raise _invalid("SpendExecution allocations must equal executed amount.")
    return SpendExecutionDraft(
        tenant_id=_text(value.tenant_id, 128),
        execution_id=_uuid(value.execution_id),
        company_id=_uuid(value.company_id),
        envelope_id=_uuid(value.envelope_id),
        recorder_subject_id=_text(value.recorder_subject_id, 128),
        execution_date=value.execution_date,
        original_currency=_currency(value.original_currency),
        executed_amount=amount,
        allocations=tuple(
            SpendAllocation(
                project_id=_uuid(item.project_id),
                project_code=_text(item.project_code, 11),
                allocated_amount=_money(item.allocated_amount),
            )
            for item in value.allocations
        ),
        replay_key=_text(value.replay_key, 256),
        approved_document_hash=_hash_ref(value.approved_document_hash),
        source_type=_text(value.source_type, 32),
        source_ref=(
            _text(value.source_ref, 256) if value.source_ref is not None else None
        ),
    )


def _evidence(value: SpendEvidence) -> SpendEvidence:
    if not isinstance(value, SpendEvidence):
        raise _invalid("Spend evidence type is invalid.")
    amount = (
        _money(value.evidence_amount) if value.evidence_amount is not None else None
    )
    currency = (
        _currency(value.evidence_currency)
        if value.evidence_currency is not None
        else None
    )
    if (amount is None) != (currency is None):
        raise _invalid("Spend evidence amount and currency must be paired.")
    content_sha256 = str(value.content_sha256 or "").strip().lower()
    if len(content_sha256) != 64 or any(
        ch not in "0123456789abcdef" for ch in content_sha256
    ):
        raise _invalid("Spend evidence SHA-256 is invalid.")
    if isinstance(value.size_bytes, bool) or value.size_bytes < 0:
        raise _invalid("Spend evidence size is invalid.")
    return SpendEvidence(
        evidence_id=_uuid(value.evidence_id),
        evidence_type=_text(value.evidence_type, 24),
        object_ref=_text(value.object_ref, 256),
        display_name=_text(value.display_name, 512),
        media_type=_text(value.media_type, 192),
        size_bytes=value.size_bytes,
        content_sha256=content_sha256,
        source_identity=(
            _text(value.source_identity, 256)
            if value.source_identity is not None
            else None
        ),
        external_document_no=(
            _text(value.external_document_no, 256)
            if value.external_document_no is not None
            else None
        ),
        issue_date=value.issue_date,
        evidence_amount=amount,
        evidence_currency=currency,
    )


def _uuid(value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise _invalid("Stable identity must be a UUID.") from exc


def _text(value: object, maximum: int) -> str:
    normalized = str(value or "").strip()
    if not normalized or len(normalized) > maximum:
        raise _invalid("Stable text value is invalid.")
    return normalized


def _currency(value: object) -> str:
    normalized = _text(value, 3).upper()
    if len(normalized) != 3 or not normalized.isalpha():
        raise _invalid("Currency code is invalid.")
    return normalized


def _hash_ref(value: object) -> str:
    try:
        return validate_hash_ref(value)
    except (TypeError, ValueError) as exc:
        raise _invalid("SHA-256 hash reference is invalid.") from exc


def _money(value: object) -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.0001"))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise _invalid("Money value is invalid.") from exc
    if amount <= 0:
        raise _invalid("Money value must be positive.")
    return amount


def _money_text(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.0001")), ".4f")


def _problem(value: bytes) -> Mapping[str, Any]:
    try:
        parsed = json.loads(value.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, Mapping) else {}


def _invalid(detail: str) -> SpendExecutionConsumerError:
    return SpendExecutionConsumerError(
        "MYBEE_SPEND_EXECUTION_INVALID", detail, status_code=422
    )


def _conflict(detail: str) -> SpendExecutionConsumerError:
    return SpendExecutionConsumerError(
        "MYBEE_SPEND_EXECUTION_BINDING_MISMATCH", detail, status_code=409
    )


__all__ = (
    "ATTACH_EVIDENCE_OPERATION",
    "CREATE_OPERATION",
    "GET_OPERATION",
    "RECORD_OPERATION",
    "HttpSpendExecutionProviderTransport",
    "NexSpendExecutionClient",
    "SpendAllocation",
    "SpendEvidence",
    "SpendExecutionConsumerError",
    "SpendExecutionDraft",
    "SpendExecutionProviderRequest",
    "SpendExecutionProviderTransport",
    "admit_spend_execution",
    "spend_evidence_set_hash",
    "spend_execution_voucher_binding",
)
