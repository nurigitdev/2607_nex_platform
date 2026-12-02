from __future__ import annotations

import re
from pathlib import Path

from run_migrations import load_migrations

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / (
    "database/nex-ae-api/migrations/"
    "2520_ae_spend_evidence_review_resume.sql"
)


def _sql() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def test_migration_admits_spend_review_on_generalized_product_envelopes() -> None:
    sql = _sql()

    assert sql.count("'SPEND_EVIDENCE_SUBMITTED'") >= 5
    assert sql.count("'REQUESTER_SPEND_EVIDENCE_REVIEW'") >= 3
    for required in (
        "ck_ae_external_event_type",
        "ck_ae_external_event_family",
        "ck_ae_external_event_shape",
        "ae_product_prep_wait_binding_expected_event_type_check",
        "ae_product_prep_wait_binding_authority_kind_check",
        "ck_ae_product_prep_wait_authority",
        "ae_product_prep_event_binding_authority_kind_check",
    ):
        assert required in sql

    assert (
        "WHEN 'SPEND_EVIDENCE_SUBMITTED' THEN 'PRODUCT_PREPARATION'" in sql
    )
    assert (
        "authority_kind = 'REQUESTER_SPEND_EVIDENCE_REVIEW'" in sql
        and "expected_event_type = 'SPEND_EVIDENCE_SUBMITTED'" in sql
    )


def test_migration_preserves_existing_event_and_authority_admission() -> None:
    sql = _sql()

    for value in (
        "WORK_RESULT_SUBMITTED",
        "NSL_APPROVAL_DECIDED",
        "PROPOSAL_REVIEW_SUBMITTED",
        "BUSINESS_APPROVAL_CHANGED",
        "VOUCHER_REVIEW_SUBMITTED",
        "ACCOUNTING_APPROVAL_CHANGED",
        "REQUESTER_PROPOSAL_REVIEW",
        "BUSINESS_FORMAL",
        "REQUESTER_VOUCHER_REVIEW",
        "ACCOUNTING_REVIEW",
    ):
        assert f"'{value}'" in sql


def test_migration_reuses_existing_tables_and_queues() -> None:
    compact = " ".join(_sql().lower().split())

    assert "create table" not in compact
    assert "create queue" not in compact
    assert "alter table ae_external_event_inbox" in compact
    assert "alter table ae_product_prep_wait_binding" in compact
    assert "alter table ae_product_prep_event_binding" in compact


def test_migration_inventory_admits_2520_after_2519() -> None:
    versions = [item.version for item in load_migrations("nex-ae-api")]
    previous = versions.index("2519_ae_product_wait_active_authority")

    assert versions[previous + 1] == "2520_ae_spend_evidence_review_resume"
    assert versions == sorted(versions)
    assert "'2520_ae_spend_evidence_review_resume'" in _sql()
    assert _sql().strip().endswith("COMMIT;")


def test_migration_identifiers_fit_postgresql_limit() -> None:
    identifiers = re.findall(
        r"(?:CONSTRAINT|FUNCTION)\s+([a-z][a-z0-9_]*)",
        _sql(),
        flags=re.IGNORECASE,
    )

    assert identifiers
    assert max(len(value.encode("utf-8")) for value in identifiers) <= 63
