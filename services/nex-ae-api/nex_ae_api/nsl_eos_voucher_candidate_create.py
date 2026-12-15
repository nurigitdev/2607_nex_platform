from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx
from nex_runtime.semantic_hashes import (
    canonical_json,
    nsl_write_payload_hash_ref,
    semantic_sha256_hash_ref,
    validate_hash_ref,
)

from nex_ae_api.service_auth import (
    AeOutboundServiceTokenError,
    resolve_ae_outbound_service_token,
)

EOS_VOUCHER_CANDIDATE_CREATE_OPERATION = "FINANCE.VOUCHER_CANDIDATE.CREATE_V2"
_CREATE_PATH = "/internal/v2/finance/voucher-candidates"
_GET_PATH = "/internal/v2/finance/voucher-candidates/{candidate_id}"
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_SOURCE_KIND = re.compile(r"^[A-Z][A-Z0-9_]{0,31}$")
_WORK_CODE = re.compile(r"^FL[0-9]{7}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_MONEY = re.compile(r"^(?:0|[1-9][0-9]{0,15})\.[0-9]{4}$")
_COMMAND_FIELDS = frozenset(
    {
        "schema_version",
        "tenant_id",
        "company_id",
        "business_operation_id",
        "idempotency_key",
        "payload_hash",
        "preparer_subject_id",
        "project_ref",
        "business_approval",
        "candidate",
        "trace",
    }
)
_RECEIPT_FIELDS = frozenset(
    {
        "schema_version",
        "tenant_id",
        "business_operation_id",
        "idempotency_key",
        "payload_hash",
        "commit_state",
        "idempotency_disposition",
        "candidate_ref",
        "revision_ref",
        "project_ref",
        "document_envelope_id",
        "committed_at",
        "outbox_event_ref",
    }
)


@dataclass
class EosVoucherCandidateCreateError(RuntimeError):
    error_code: str
    detail: str
    retryable: bool = False
    status_code: int | None = None

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class HttpEosVoucherCandidateCreateAdapter:
    base_url: str
    service_token: str | None = None
    timeout_seconds: float = 20.0
    transport: httpx.BaseTransport | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        url = httpx.URL(self.base_url)
        if url.scheme not in {"http", "https"} or not url.host:
            raise _invalid("EOS base URL must be an absolute HTTP(S) URL.")
        if self.timeout_seconds <= 0:
            raise _invalid("EOS VoucherCandidate timeout must be positive.")

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        if not isinstance(arguments, Mapping) or set(arguments) != {
            "voucher_candidate_command_json"
        }:
            raise _invalid("VoucherCandidate create arguments differ from the contract.")
        raw = arguments.get("voucher_candidate_command_json")
        if not isinstance(raw, str):
            raise _invalid("VoucherCandidate command JSON must be a string.")
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise _invalid("VoucherCandidate command JSON is invalid.") from exc
        command = _admit_command(parsed)
        token = self._token()
        reconciliation = "INITIAL_RESPONSE"
        try:
            receipt = self._post(command, token)
        except EosVoucherCandidateCreateError as exc:
            if not exc.retryable:
                raise
            # An exact replay is the EOS reconciliation contract: the owner service
            # returns its durably stored result without repeating the mutation.
            receipt = self._post(command, token)
            reconciliation = "EXACT_REPLAY_AFTER_UNKNOWN"
        admitted = _admit_receipt(receipt, command)
        candidate = self._get_candidate(
            tenant_id=command["tenant_id"],
            candidate_id=admitted["candidate_ref"]["id"],
            token=token,
        )
        verification = _admit_candidate_projection(candidate, command, admitted)
        envelope: dict[str, Any] = {
            "schema_version": "ae_eos_voucher_candidate_create_execution.v1",
            "operation": EOS_VOUCHER_CANDIDATE_CREATE_OPERATION,
            "tenant_id": command["tenant_id"],
            "business_operation_id": command["business_operation_id"],
            "payload_hash": command["payload_hash"],
            "commit_state": "COMMITTED",
            "reconciliation": reconciliation,
            "receipt": admitted,
            "verification": verification,
        }
        result_hash = semantic_sha256_hash_ref(envelope)
        return {
            "voucher_candidate_result_json": canonical_json(envelope),
            "result_hash": result_hash,
        }

    def _token(self) -> str:
        try:
            return resolve_ae_outbound_service_token(
                self.service_token, audience="nex-eos"
            )
        except AeOutboundServiceTokenError as exc:
            raise EosVoucherCandidateCreateError(
                "ae.nsl_eos_voucher_candidate.service_token_unavailable",
                "EOS VoucherCandidate authentication is unavailable.",
            ) from exc

    def _post(self, command: Mapping[str, Any], token: str) -> Mapping[str, Any]:
        return self._request(
            "POST",
            _CREATE_PATH,
            tenant_id=str(command["tenant_id"]),
            subject_id=str(command["preparer_subject_id"]),
            token=token,
            json_body=dict(command),
        )

    def _get_candidate(
        self, *, tenant_id: str, candidate_id: str, token: str
    ) -> Mapping[str, Any]:
        return self._request(
            "GET",
            _GET_PATH.format(candidate_id=candidate_id),
            tenant_id=tenant_id,
            subject_id=None,
            token=token,
            json_body=None,
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        tenant_id: str,
        subject_id: str | None,
        token: str,
        json_body: Mapping[str, Any] | None,
    ) -> Mapping[str, Any]:
        headers = {
            "Authorization": f"Bearer {token}",
            "X-NeX-Tenant-Id": tenant_id,
        }
        if subject_id is not None:
            headers["X-NeX-Subject-Id"] = subject_id
        try:
            with httpx.Client(
                base_url=self.base_url,
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = client.request(method, path, headers=headers, json=json_body)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            raise EosVoucherCandidateCreateError(
                "ae.nsl_eos_voucher_candidate.commit_state_unknown",
                "EOS VoucherCandidate response was not observed; exact replay is required.",
                retryable=True,
                status_code=503,
            ) from exc
        except httpx.HTTPError as exc:
            raise EosVoucherCandidateCreateError(
                "ae.nsl_eos_voucher_candidate.unavailable",
                "EOS VoucherCandidate transport failed.",
                retryable=True,
                status_code=503,
            ) from exc
        payload = _response_payload(response)
        if response.status_code >= 400:
            raise EosVoucherCandidateCreateError(
                str(payload.get("error_code") or "EOS_VOUCHER_CANDIDATE_REJECTED"),
                str(payload.get("detail") or "EOS rejected the VoucherCandidate request."),
                retryable=bool(payload.get("retryable", response.status_code >= 500)),
                status_code=response.status_code,
            )
        return payload


def _admit_command(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid("VoucherCandidate command must be an object.")
    command = dict(value)
    version = command.get("schema_version")
    expected = set(_COMMAND_FIELDS)
    if version == "eos_voucher_candidate_create.v3":
        expected.add("spend_execution")
    elif version != "eos_voucher_candidate_create.v2":
        raise _invalid("VoucherCandidate command schema is not admitted.")
    if set(command) != expected:
        raise _invalid("VoucherCandidate command fields drifted.")
    _scoped("tenant_id", command["tenant_id"])
    _uuid("company_id", command["company_id"])
    _uuid("business_operation_id", command["business_operation_id"])
    _scoped("preparer_subject_id", command["preparer_subject_id"])
    if not isinstance(command["idempotency_key"], str) or not command[
        "idempotency_key"
    ].strip():
        raise _invalid("VoucherCandidate idempotency key is invalid.")
    project = _mapping("project_ref", command["project_ref"])
    if set(project) != {"type", "id", "code"} or project.get("type") != "eos.project":
        raise _invalid("VoucherCandidate Project reference is invalid.")
    _uuid("project_ref.id", project.get("id"))
    if _PROJECT_CODE.fullmatch(str(project.get("code") or "")) is None:
        raise _invalid("VoucherCandidate Project code is invalid.")
    approval = _mapping("business_approval", command["business_approval"])
    if set(approval) != {
        "envelope_id",
        "approved_document_id",
        "document_revision",
        "approved_document_hash",
        "attachment_manifest_hash",
    }:
        raise _invalid("VoucherCandidate business approval fields drifted.")
    for field_name in ("envelope_id",):
        _uuid(f"business_approval.{field_name}", approval.get(field_name))
    for field_name in ("approved_document_hash", "attachment_manifest_hash"):
        _hash(f"business_approval.{field_name}", approval.get(field_name))
    _scoped(
        "business_approval.approved_document_id",
        approval.get("approved_document_id"),
    )
    if not isinstance(approval.get("document_revision"), int) or approval[
        "document_revision"
    ] < 1:
        raise _invalid("VoucherCandidate business approval revision is invalid.")
    candidate = _mapping("candidate", command["candidate"])
    if set(candidate) != {
        "source_kind",
        "source_record_ref",
        "business_work_code",
        "transaction_currency",
        "recognition_date",
        "lines",
    }:
        raise _invalid("VoucherCandidate accounting fields drifted.")
    if _SOURCE_KIND.fullmatch(str(candidate.get("source_kind") or "")) is None:
        raise _invalid("VoucherCandidate source kind is invalid.")
    _scoped("candidate.source_record_ref", candidate.get("source_record_ref"))
    if _WORK_CODE.fullmatch(str(candidate.get("business_work_code") or "")) is None:
        raise _invalid("VoucherCandidate business work code is invalid.")
    if _CURRENCY.fullmatch(str(candidate.get("transaction_currency") or "")) is None:
        raise _invalid("VoucherCandidate currency is invalid.")
    if not isinstance(candidate.get("recognition_date"), str):
        raise _invalid("VoucherCandidate recognition date is invalid.")
    lines = candidate.get("lines")
    if not isinstance(lines, list) or len(lines) < 2:
        raise _invalid("VoucherCandidate requires at least two accounting lines.")
    for expected_line_no, line in enumerate(lines, start=1):
        _admit_line(line, expected_line_no=expected_line_no, version=version)
    if version.endswith(".v3"):
        _admit_spend(_mapping("spend_execution", command["spend_execution"]))
    trace = _mapping("trace", command["trace"])
    if set(trace) != {"trace_id", "correlation_id", "causation_id"}:
        raise _invalid("VoucherCandidate trace fields drifted.")
    for field_name, raw in trace.items():
        _scoped(f"trace.{field_name}", raw)
    business_payload = {
        key: item
        for key, item in command.items()
        if key not in {"business_operation_id", "idempotency_key", "payload_hash", "trace"}
    }
    if command.get("payload_hash") != nsl_write_payload_hash_ref(business_payload):
        raise _invalid("VoucherCandidate payload hash does not bind the command.")
    return command


def _admit_spend(value: Mapping[str, Any]) -> None:
    if set(value) != {"type", "id", "hash", "bound_amount", "evidence_set_hash"}:
        raise _invalid("VoucherCandidate SpendExecution fields drifted.")
    if value.get("type") != "eos.spend_execution":
        raise _invalid("VoucherCandidate SpendExecution type is invalid.")
    _uuid("spend_execution.id", value.get("id"))
    _hash("spend_execution.hash", value.get("hash"))
    _hash("spend_execution.evidence_set_hash", value.get("evidence_set_hash"))
    if _MONEY.fullmatch(str(value.get("bound_amount") or "")) is None:
        raise _invalid("VoucherCandidate SpendExecution amount is invalid.")


def _admit_line(value: object, *, expected_line_no: int, version: object) -> None:
    line = _mapping("candidate.lines[]", value)
    required = {
        "line_no",
        "account_ref",
        "debit_original",
        "credit_original",
        "source_record_line_ref",
        "description",
        "evidence_hash",
    }
    allowed = set(required)
    if version == "eos_voucher_candidate_create.v3":
        allowed.add("budget_commitment_id")
    if not required <= set(line) or not set(line) <= allowed:
        raise _invalid("VoucherCandidate line fields drifted.")
    if line.get("line_no") != expected_line_no:
        raise _invalid("VoucherCandidate line order is invalid.")
    account = _mapping("candidate.lines[].account_ref", line.get("account_ref"))
    if set(account) != {"type", "id"} or account.get("type") != "eos.account":
        raise _invalid("VoucherCandidate account reference is invalid.")
    _uuid("candidate.lines[].account_ref.id", account.get("id"))
    for field_name in ("debit_original", "credit_original"):
        if _MONEY.fullmatch(str(line.get(field_name) or "")) is None:
            raise _invalid(f"VoucherCandidate {field_name} is invalid.")
    _scoped(
        "candidate.lines[].source_record_line_ref",
        line.get("source_record_line_ref"),
    )
    description = line.get("description")
    if description is not None and (
        not isinstance(description, str) or not description.strip()
    ):
        raise _invalid("VoucherCandidate line description is invalid.")
    _hash("candidate.lines[].evidence_hash", line.get("evidence_hash"))
    if line.get("budget_commitment_id") is not None:
        _uuid("candidate.lines[].budget_commitment_id", line["budget_commitment_id"])


def _admit_receipt(
    value: Mapping[str, Any], command: Mapping[str, Any]
) -> dict[str, Any]:
    receipt = dict(value)
    expected = set(_RECEIPT_FIELDS)
    version = str(command["schema_version"])[-2:]
    if version == "v3":
        expected.add("spend_execution_ref")
    if set(receipt) != expected:
        raise _response_invalid("VoucherCandidate receipt fields drifted.")
    if (
        receipt.get("schema_version")
        != f"eos_voucher_candidate_create_result.{version}"
        or receipt.get("tenant_id") != command["tenant_id"]
        or receipt.get("business_operation_id") != command["business_operation_id"]
        or receipt.get("idempotency_key") != command["idempotency_key"]
        or receipt.get("payload_hash") != command["payload_hash"]
        or receipt.get("commit_state") != "COMMITTED"
        or receipt.get("idempotency_disposition") not in {"CREATED", "REPLAYED"}
        or receipt.get("document_envelope_id")
        != command["business_approval"]["envelope_id"]
        or receipt.get("project_ref") != command["project_ref"]
    ):
        raise _response_invalid("VoucherCandidate receipt lineage differs.")
    candidate = _mapping("candidate_ref", receipt["candidate_ref"])
    revision = _mapping("revision_ref", receipt["revision_ref"])
    _uuid("candidate_ref.id", candidate.get("id"))
    _uuid("revision_ref.id", revision.get("id"))
    _hash("revision_ref.hash", revision.get("hash"))
    if revision.get("revision_no") != 1:
        raise _response_invalid("VoucherCandidate initial revision is invalid.")
    if version == "v3" and receipt.get("spend_execution_ref") != command.get(
        "spend_execution"
    ):
        raise _response_invalid("VoucherCandidate SpendExecution receipt differs.")
    return receipt


def _admit_candidate_projection(
    value: Mapping[str, Any],
    command: Mapping[str, Any],
    receipt: Mapping[str, Any],
) -> dict[str, Any]:
    revision = value.get("revision")
    if (
        value.get("tenant_id") != command["tenant_id"]
        or value.get("candidate_id") != receipt["candidate_ref"]["id"]
        or value.get("company_id") != command["company_id"]
        or value.get("project_id") != command["project_ref"]["id"]
        or value.get("project_code") != command["project_ref"]["code"]
        or value.get("preparer_subject_id") != command["preparer_subject_id"]
        or value.get("document_envelope_id")
        != command["business_approval"]["envelope_id"]
        or value.get("created_business_operation_id")
        != command["business_operation_id"]
        or not isinstance(revision, Mapping)
        or revision.get("revision_id") != receipt["revision_ref"]["id"]
        or revision.get("revision_no") != receipt["revision_ref"]["revision_no"]
        or revision.get("candidate_hash") != receipt["revision_ref"]["hash"]
    ):
        raise _response_invalid("VoucherCandidate verification lineage differs.")
    return {
        "candidate_id": value["candidate_id"],
        "candidate_version": value["version"],
        "revision_id": revision["revision_id"],
        "revision_no": revision["revision_no"],
        "candidate_hash": revision["candidate_hash"],
        "state": value["state"],
    }


def _response_payload(response: httpx.Response) -> Mapping[str, Any]:
    try:
        value = response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise _response_invalid("EOS VoucherCandidate response is not JSON.") from exc
    if not isinstance(value, Mapping):
        raise _response_invalid("EOS VoucherCandidate response must be an object.")
    return value


def _mapping(field_name: str, value: object) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _invalid(f"{field_name} must be an object.")
    return value


def _scoped(field_name: str, value: object) -> str:
    if not isinstance(value, str) or _SCOPED_ID.fullmatch(value) is None:
        raise _invalid(f"{field_name} is invalid.")
    return value


def _uuid(field_name: str, value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _invalid(f"{field_name} must be a UUID.") from exc


def _hash(field_name: str, value: object) -> str:
    try:
        return validate_hash_ref(value)
    except (ValueError, TypeError, AttributeError) as exc:
        raise _invalid(f"{field_name} must be a sha256 hash reference.") from exc


def _invalid(detail: str) -> EosVoucherCandidateCreateError:
    return EosVoucherCandidateCreateError(
        "ae.nsl_eos_voucher_candidate.request_invalid", detail, status_code=422
    )


def _response_invalid(detail: str) -> EosVoucherCandidateCreateError:
    return EosVoucherCandidateCreateError(
        "ae.nsl_eos_voucher_candidate.response_invalid", detail, status_code=502
    )


__all__ = [
    "EOS_VOUCHER_CANDIDATE_CREATE_OPERATION",
    "EosVoucherCandidateCreateError",
    "HttpEosVoucherCandidateCreateAdapter",
]
