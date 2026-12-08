from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from nex_eos.business_voucher_drafts import (
    EosBusinessVoucherDraftError,
    EosBusinessVoucherDraftService,
    _currency,
    _evidence_additions,
    _optional_text,
    _sha256_digest,
)
from nex_eos.voucher_candidates import EosVoucherCandidateError
from nex_eos.spend_executions import SpendEvidenceInput
from nex_eos.voucher_candidates import (
    select_revision_evidence,
    spend_evidence_set_hash,
)

ROOT = Path(__file__).resolve().parents[1]
TENANT = "VO00"
CANDIDATE_ID = "95000000-0000-4000-8000-000000000001"
ENVELOPE_ID = "95000000-0000-4000-8000-000000000002"
EXECUTION_ID = "95000000-0000-4000-8000-000000000003"
OLD_EVIDENCE_ID = "95000000-0000-4000-8000-000000000004"
NEW_EVIDENCE_ID = "95000000-0000-4000-8000-000000000005"
HASH = "sha256:" + "a" * 64
NOW = datetime(2026, 12, 8, 1, 2, 3, tzinfo=UTC)


def _evidence(evidence_id: str, digit: str) -> dict[str, object]:
    return {
        "evidence_id": evidence_id,
        "evidence_hash": "sha256:" + digit * 64,
        "evidence_amount": None,
        "evidence_currency": None,
        "display_name": f"receipt-{digit}.pdf",
        "media_type": "application/pdf",
        "size_bytes": 10,
        "content_sha256": digit * 64,
        "object_ref": f"objref:ae:voucher:{digit * 64}",
    }


def test_migration_extends_revision_without_mutating_immutable_history() -> None:
    sql = (
        ROOT
        / "database/nex-eos/migrations/2565_eos_voucher_revision_evidence_snapshot.sql"
    ).read_text(encoding="utf-8")
    compact = " ".join(sql.split())
    assert "ALTER TABLE eos_voucher_candidate_revision" in compact
    assert "evidence_set_hash VARCHAR(71)" in compact
    assert "evidence_snapshot JSONB" in compact
    assert "CREATE TABLE" not in compact
    assert "UPDATE eos_voucher_candidate_revision" not in compact
    assert "2565_eos_voucher_revision_evidence_snapshot" in compact


def test_revision_snapshot_selects_exact_evidence_and_preserves_legacy_binding() -> None:
    old = _evidence(OLD_EVIDENCE_ID, "b")
    new = _evidence(NEW_EVIDENCE_ID, "c")
    all_evidence = [old, new]
    old_hash = spend_evidence_set_hash(EXECUTION_ID, [old])
    current_hash = spend_evidence_set_hash(EXECUTION_ID, all_evidence)

    assert select_revision_evidence(
        EXECUTION_ID,
        {
            "evidence_set_hash": old_hash,
            "evidence_snapshot": [
                {
                    "evidence_id": OLD_EVIDENCE_ID,
                    "evidence_hash": old["evidence_hash"],
                }
            ],
        },
        all_evidence,
    ) == [old]
    assert select_revision_evidence(
        EXECUTION_ID,
        {},
        all_evidence,
        legacy_evidence_set_hash=current_hash,
    ) == all_evidence


@pytest.mark.parametrize(
    ("revision", "evidence", "message"),
    [
        ({"evidence_set_hash": HASH, "evidence_snapshot": None}, [], "invalid"),
        (
            {"evidence_set_hash": HASH, "evidence_snapshot": ["invalid"]},
            [],
            "invalid",
        ),
        (
            {
                "evidence_set_hash": HASH,
                "evidence_snapshot": [
                    {"evidence_id": OLD_EVIDENCE_ID, "evidence_hash": HASH}
                ],
            },
            [_evidence(OLD_EVIDENCE_ID, "b")],
            "lineage differs",
        ),
    ],
)
def test_revision_snapshot_rejects_malformed_or_drifted_bindings(
    revision, evidence, message
) -> None:
    with pytest.raises(EosVoucherCandidateError, match=message):
        select_revision_evidence(EXECUTION_ID, revision, evidence)


def test_revision_snapshot_rejects_duplicate_missing_and_set_hash_drift() -> None:
    old = _evidence(OLD_EVIDENCE_ID, "b")
    binding = {
        "evidence_id": OLD_EVIDENCE_ID,
        "evidence_hash": old["evidence_hash"],
    }
    for snapshot in ([binding, binding], [{**binding, "evidence_id": NEW_EVIDENCE_ID}]):
        with pytest.raises(EosVoucherCandidateError, match="lineage differs"):
            select_revision_evidence(
                EXECUTION_ID,
                {"evidence_set_hash": HASH, "evidence_snapshot": snapshot},
                [old],
            )
    with pytest.raises(EosVoucherCandidateError, match="lineage differs"):
        select_revision_evidence(
            EXECUTION_ID,
            {"evidence_set_hash": HASH, "evidence_snapshot": [binding]},
            [old],
        )


class Coordinator:
    def execute(self, _request, mutation):
        return mutation(object())


class Candidates:
    def __init__(self, candidate):
        self.candidate = candidate
        self.revision_input = None

    def get(self, **_kwargs):
        return self.candidate

    def append_revision_in_session(self, _session, value):
        self.revision_input = value
        return {"revision": {"revision_no": 2, "candidate_hash": HASH}}


class SpendExecutions:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.old = _evidence(OLD_EVIDENCE_ID, "b")
        self.new = _evidence(NEW_EVIDENCE_ID, "c")

    def resolve_evidence(self, *, tenant_id, value):
        assert tenant_id == TENANT
        assert isinstance(value, SpendEvidenceInput)
        self.calls.append("resolve")
        return {
            **self.new,
            "schema_version": "eos_spend_evidence.v1",
            "evidence_type": "RECEIPT",
            "source_identity": None,
            "external_document_no": None,
            "issue_date": None,
            "evidence_amount": None,
            "evidence_currency": None,
            "storage_owner": "nex-ae-api",
            "object_version_ref": "version-2",
            "source_fingerprint": "sha256:" + "d" * 64,
        }

    def append_correction_evidence_in_session(self, _session, **kwargs):
        assert kwargs["execution_id"] == EXECUTION_ID
        self.calls.append("append")
        return {"evidence": [self.old, self.new]}


def _service(state: str = "RETURNED_FOR_CORRECTION"):
    candidate = {
        "preparer_subject_id": "employee-1",
        "state": state,
        "document_envelope_id": ENVELOPE_ID,
        "spend_execution_id": EXECUTION_ID,
    }
    candidates = Candidates(candidate)
    spend = SpendExecutions()
    service = EosBusinessVoucherDraftService(
        coordinator=Coordinator(),
        candidates=candidates,
        candidate_reviews=SimpleNamespace(
            require_latest_return_event_in_session=lambda *_args, **_kwargs: None
        ),
        create_service=SimpleNamespace(),
        validation_service=SimpleNamespace(),
        scoped_approvals=SimpleNamespace(),
        approval_policies=SimpleNamespace(),
        approved_documents=SimpleNamespace(
            get=lambda **_kwargs: {"usable": True, "remaining_amount": "1000"}
        ),
        projects=SimpleNamespace(),
        accounts=SimpleNamespace(
            get_effective_account_by_code=lambda **_kwargs: {
                "account_id": "95000000-0000-4000-8000-000000000006"
            }
        ),
        spend_executions=spend,
        clock=lambda: NOW,
    )
    service.get_owner = lambda **_kwargs: {"state": "DRAFT"}
    return service, candidates, spend


def _payload() -> dict[str, object]:
    return {
        "client_command_id": "95000000-0000-4000-8000-000000000007",
        "expected_version": 3,
        "expected_revision": 1,
        "expected_candidate_hash": HASH,
        "recognition_date": "2026-12-08",
        "lines": [
            {
                "account_code": "TRAVEL",
                "debit_original": "100",
                "credit_original": "0",
                "source_record_line_ref": "line-1",
                "evidence_hash": "sha256:" + "b" * 64,
            },
            {
                "account_code": "CASH",
                "debit_original": "0",
                "credit_original": "100",
                "source_record_line_ref": "line-2",
                "evidence_hash": "sha256:" + "b" * 64,
            },
        ],
        "evidence_additions": [
            {
                "evidence_id": NEW_EVIDENCE_ID,
                "evidence_type": "RECEIPT",
                "object_ref": "objref:ae:voucher:" + "c" * 64,
                "display_name": "corrected-receipt.pdf",
                "media_type": "application/pdf",
                "size_bytes": 10,
                "content_sha256": "c" * 64,
                "source_identity": None,
                "external_document_no": None,
                "issue_date": None,
                "evidence_amount": None,
                "evidence_currency": None,
            }
        ],
    }


def test_revision_evidence_projection_preserves_unbound_candidates_and_fails_closed_without_repository() -> None:
    service, _candidates, _spend = _service()
    assert service._spend_evidence({"spend_execution_id": None}) == []

    service._spend_executions = None
    with pytest.raises(EosBusinessVoucherDraftError, match="projection is unavailable"):
        service._spend_evidence(
            {
                "tenant_id": TENANT,
                "spend_execution_id": EXECUTION_ID,
            }
        )


def test_returned_candidate_appends_evidence_and_revision_in_one_mutation() -> None:
    service, candidates, spend = _service()

    assert service.revise(
        tenant_id=TENANT,
        subject_id="employee-1",
        candidate_id=CANDIDATE_ID,
        payload=_payload(),
    ) == {"state": "DRAFT"}

    assert spend.calls == ["resolve", "append"]
    assert candidates.revision_input.evidence_set_hash == spend_evidence_set_hash(
        EXECUTION_ID, [spend.old, spend.new]
    )


def test_evidence_amendment_is_rejected_outside_correction_state() -> None:
    service, _candidates, spend = _service("DRAFT")
    with pytest.raises(EosBusinessVoucherDraftError, match="only after accounting"):
        service.revise(
            tenant_id=TENANT,
            subject_id="employee-1",
            candidate_id=CANDIDATE_ID,
            payload=_payload(),
        )
    assert spend.calls == []


def test_evidence_amendment_requires_spend_binding_and_repository() -> None:
    service, _candidates, _spend = _service()
    service._candidates.candidate["spend_execution_id"] = None
    with pytest.raises(EosBusinessVoucherDraftError, match="requires a SpendExecution"):
        service.revise(
            tenant_id=TENANT,
            subject_id="employee-1",
            candidate_id=CANDIDATE_ID,
            payload=_payload(),
        )
    service, _candidates, _spend = _service()
    service._spend_executions = None
    with pytest.raises(EosBusinessVoucherDraftError, match="persistence is unavailable"):
        service.revise(
            tenant_id=TENANT,
            subject_id="employee-1",
            candidate_id=CANDIDATE_ID,
            payload=_payload(),
        )


def test_evidence_parser_rejects_partial_money_pair() -> None:
    service, _candidates, _spend = _service()
    payload = _payload()
    payload["evidence_additions"][0]["evidence_amount"] = "100"  # type: ignore[index]
    with pytest.raises(EosBusinessVoucherDraftError, match="supplied together"):
        service.revise(
            tenant_id=TENANT,
            subject_id="employee-1",
            candidate_id=CANDIDATE_ID,
            payload=payload,
        )


@pytest.mark.parametrize(
    "value",
    [
        "not-a-list",
        [],
        ["not-an-object"],
        [
            {
                "evidence_id": NEW_EVIDENCE_ID,
                "evidence_type": "RECEIPT",
                "object_ref": "objref:ae:voucher:" + "c" * 64,
                "display_name": "receipt.pdf",
                "media_type": "application/pdf",
                "size_bytes": -1,
                "content_sha256": "c" * 64,
            }
        ],
    ],
)
def test_evidence_addition_parser_rejects_malformed_values(value) -> None:
    with pytest.raises(EosBusinessVoucherDraftError):
        _evidence_additions(value)


def test_evidence_scalar_admission_covers_optional_and_rejection_branches() -> None:
    assert _currency("currency", "krw") == "KRW"
    assert _sha256_digest("digest", "A" * 64) == "a" * 64
    assert _optional_text("source", " supplier ", 20) == "supplier"
    assert _optional_text("source", None, 20) is None
    with pytest.raises(EosBusinessVoucherDraftError):
        _currency("currency", "K1")
    with pytest.raises(EosBusinessVoucherDraftError):
        _sha256_digest("digest", "short")
    with pytest.raises(EosBusinessVoucherDraftError):
        _sha256_digest("digest", "z" * 64)


def test_identifiers_are_valid_uuid_shapes() -> None:
    for value in (
        CANDIDATE_ID,
        ENVELOPE_ID,
        EXECUTION_ID,
        OLD_EVIDENCE_ID,
        NEW_EVIDENCE_ID,
    ):
        assert str(UUID(value)) == value
