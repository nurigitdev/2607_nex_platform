"""SQLite corruption probes only; actual authority is verified separately on PG."""

import json
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

import pytest
from nex_hr.approval_effects import ApprovalEffectError
from nex_hr.leave_cancellation_basis import HrLeaveCancellationBasisSource
from nex_runtime.hr_entitlement_contracts import ENTITLEMENT_SCHEMA
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import hr_database
from test_nex_hr_mybee_w80_ca00za9i1_postgres import receipt
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import (
    HASH,
    NOW,
    original_effect,
    uid,
)
from test_nex_runtime_mybee_w80_ca00za9i2a_leave_basis_contracts import (
    ledger_event,
    query_for,
)


def insert(session, table, values):
    values = {
        key: json.dumps(value)
        if isinstance(value, dict)
        else value.isoformat()
        if hasattr(value, "isoformat")
        else value
        for key, value in values.items()
    }
    session.execute(
        text(
            f"INSERT INTO {table} ({','.join(values)}) VALUES ({','.join(':' + key for key in values)})"
        ),
        values,
    )


def seed(sessions, original):
    row = receipt(original)
    row["effect_receipt_id"] = str(
        uuid5(
            NAMESPACE_URL,
            f"nex:hr:effect-receipt:{original.tenant_id}:{original.effect_id}",
        )
    )
    with sessions.begin() as session:
        insert(session, "hr_approval_effect_receipt", row)
        for kind in ("RESERVE", "USE"):
            insert(
                session,
                "hr_leave_balance_event",
                {
                    **ledger_event(original, kind),
                    "effect_receipt_id": row["effect_receipt_id"],
                    "tenant_id": original.tenant_id,
                    "company_id": str(original.company_id),
                    "employee_ref": original.employee_ref,
                    "leave_class": original.effect.leave_class,
                    "prior_event_ref": None,
                    "recorded_at": NOW,
                },
            )
        opening = deepcopy(row)
        authority = {
            "schema_version": ENTITLEMENT_SCHEMA,
            "issuer_service": "nex-hr",
            "command_semantic_hash": HASH,
            "workforce_authority": {"business_timezone": "Asia/Seoul"},
        }
        opening.update(
            effect_receipt_id=str(uid(300)),
            operation_id=str(uid(301)),
            canonical_operation_id="HR.LEAVE_ENTITLEMENT.ISSUE",
            source_schema_version=ENTITLEMENT_SCHEMA,
            authority_receipt_json=authority,
            authority_hash=semantic_sha256_hash_ref(authority),
            effect_semantic_hash=HASH,
            effect_id=str(uuid5(original.effect_id, "CREDIT")),
            entitlement_source_reference="unit-input",
            entitlement_source_revision=1,
        )
        insert(session, "hr_approval_effect_receipt", opening)
        insert(
            session,
            "hr_leave_balance_event",
            {
                **ledger_event(original, "CREDIT"),
                "effect_receipt_id": opening["effect_receipt_id"],
                "tenant_id": original.tenant_id,
                "company_id": str(original.company_id),
                "employee_ref": original.employee_ref,
                "leave_class": original.effect.leave_class,
                "prior_event_ref": None,
                "recorded_at": NOW,
            },
        )


@pytest.fixture
def storage():
    engine, sessions = hr_database()
    with engine.begin() as connection:
        connection.execute(
            text("""CREATE TABLE IF NOT EXISTS hr_attendance_period_close (
            tenant_id TEXT,company_id TEXT,period_start DATE,period_end DATE,
            close_id TEXT,close_state TEXT,revision INTEGER,semantic_hash TEXT)""")
        )
    source = HrLeaveCancellationBasisSource(sessions, clock=lambda: NOW)
    try:
        yield SimpleNamespace(engine=engine, sessions=sessions, source=source)
    finally:
        engine.dispose()


def snapshot(storage):
    with storage.sessions() as session:
        return [
            session.scalar(text("SELECT count(*) FROM " + name))
            for name in (
                "hr_approval_effect_receipt",
                "hr_leave_balance_event",
                "hr_attendance_period_close",
            )
        ]


def test_pending_and_applied_source_reads_without_any_write(storage):
    query = query_for()
    pending = storage.source.resolve(query)
    assert pending.targets[0].application_state == "PENDING" and snapshot(storage) == [
        0,
        0,
        0,
    ]
    seed(storage.sessions, original_effect())
    before = snapshot(storage)
    result = storage.source.resolve(query)
    assert result.targets[0].application_state == "APPLIED"
    assert result.entitlement.period_start.isoformat() == "2026-01-01"
    assert storage.source.resolve(query) == result
    assert snapshot(storage) == before


@pytest.mark.parametrize("state", ["CLOSED", "REOPENED"])
def test_latest_month_revision_not_earlier_close_is_returned(storage, state):
    original = original_effect()
    seed(storage.sessions, original)
    with storage.sessions.begin() as session:
        for revision, item in enumerate(("CLOSED", state), 1):
            insert(
                session,
                "hr_attendance_period_close",
                {
                    "tenant_id": original.tenant_id,
                    "company_id": str(original.company_id),
                    "period_start": "2026-11-01",
                    "period_end": "2026-11-30",
                    "close_id": f"unit-close-{revision}",
                    "revision": revision,
                    "close_state": item,
                    "semantic_hash": HASH,
                },
            )
    before = snapshot(storage)
    result = storage.source.resolve(query_for(original))
    assert result.months[0].state == state and result.months[0].revision == 2
    assert snapshot(storage) == before


@pytest.mark.parametrize(
    "case",
    [
        "receipt-hash",
        "receipt-company",
        "receipt-case",
        "receipt-decision",
        "ledger-receipt",
        "ledger-kind",
        "ledger-prior",
        "ledger-hash",
        "ledger-missing",
        "entitlement-missing",
        "entitlement-hash",
        "entitlement-timezone",
        "credit-scope",
        "overlapping-close",
        "bad-observation",
        "expired-observation",
        "cross-period",
    ],
)
def test_invalid_or_missing_facts_are_never_reported_as_applied_open(storage, case):
    original = original_effect()
    seed(storage.sessions, original)
    query = query_for(original)
    with storage.sessions.begin() as session:
        if case.startswith("receipt-"):
            field, value = {
                "receipt-hash": ("authority_hash", "bad"),
                "receipt-company": ("company_id", "foreign"),
                "receipt-case": ("approval_case_ref", "foreign"),
                "receipt-decision": ("decision", "REJECTED"),
            }[case]
            session.execute(
                text(
                    f"UPDATE hr_approval_effect_receipt SET {field}=:value WHERE effect_id=:id"
                ),
                {"value": value, "id": str(original.effect_id)},
            )
        elif case.startswith("ledger-"):
            if case == "ledger-missing":
                session.execute(
                    text("DELETE FROM hr_leave_balance_event WHERE event_kind='USE'")
                )
            else:
                field, value = {
                    "ledger-receipt": ("effect_receipt_id", "foreign"),
                    "ledger-kind": ("event_kind", "CREDIT"),
                    "ledger-prior": ("prior_event_ref", "foreign"),
                    "ledger-hash": ("semantic_hash", HASH),
                }[case]
                session.execute(
                    text(
                        f"UPDATE hr_leave_balance_event SET {field}=:value WHERE event_kind='USE'"
                    ),
                    {"value": value},
                )
        elif case == "entitlement-missing":
            session.execute(
                text(
                    "DELETE FROM hr_approval_effect_receipt WHERE canonical_operation_id='HR.LEAVE_ENTITLEMENT.ISSUE'"
                )
            )
        elif case in {"entitlement-hash", "entitlement-timezone"}:
            raw = session.scalar(
                text(
                    "SELECT authority_receipt_json FROM hr_approval_effect_receipt WHERE effect_receipt_id=:id"
                ),
                {"id": str(uid(300))},
            )
            authority = json.loads(raw)
            authority["workforce_authority"]["business_timezone"] = "UTC"
            session.execute(
                text(
                    "UPDATE hr_approval_effect_receipt SET authority_receipt_json=:raw,authority_hash=:hash WHERE effect_receipt_id=:id"
                ),
                {
                    "raw": json.dumps(authority),
                    "hash": semantic_sha256_hash_ref(authority)
                    if case.endswith("timezone")
                    else HASH,
                    "id": str(uid(300)),
                },
            )
        elif case == "credit-scope":
            session.execute(
                text(
                    "UPDATE hr_leave_balance_event SET employee_ref='foreign' WHERE event_kind='CREDIT'"
                )
            )
        elif case == "overlapping-close":
            insert(
                session,
                "hr_attendance_period_close",
                {
                    "tenant_id": original.tenant_id,
                    "company_id": str(original.company_id),
                    "period_start": "2026-11-01",
                    "period_end": "2026-11-15",
                    "close_id": "partial",
                    "close_state": "CLOSED",
                    "revision": 1,
                    "semantic_hash": HASH,
                },
            )
        elif case == "bad-observation":
            storage.source._clock = lambda: NOW.replace(tzinfo=None)
        elif case == "expired-observation":
            times = iter((NOW, NOW + timedelta(seconds=60)))
            storage.source._clock = lambda: next(times)
        elif case == "cross-period":
            other = original_effect(index=1)
            row = receipt(other)
            row.update(
                effect_receipt_id=str(
                    uuid5(
                        NAMESPACE_URL,
                        f"nex:hr:effect-receipt:{other.tenant_id}:{other.effect_id}",
                    )
                ),
                entitlement_period_start="2026-02-01",
            )
            insert(session, "hr_approval_effect_receipt", row)
            for kind in ("RESERVE", "USE"):
                insert(
                    session,
                    "hr_leave_balance_event",
                    {
                        **ledger_event(other, kind),
                        "effect_receipt_id": row["effect_receipt_id"],
                        "tenant_id": other.tenant_id,
                        "company_id": str(other.company_id),
                        "employee_ref": other.employee_ref,
                        "leave_class": other.effect.leave_class,
                        "prior_event_ref": None,
                        "recorded_at": NOW,
                    },
                )
            query = query_for(original, other)
    before = snapshot(storage)
    with pytest.raises(ApprovalEffectError) as denied:
        storage.source.resolve(query)
    assert denied.value.status_code == 409
    assert snapshot(storage) == before


def test_storage_outage_is_not_an_open_month(storage, monkeypatch):
    def unavailable(*args, **kwargs):
        raise SQLAlchemyError("private database detail")

    monkeypatch.setattr(storage.source, "_read", unavailable)
    with pytest.raises(ApprovalEffectError) as failure:
        storage.source.resolve(query_for())
    assert failure.value.status_code == 503 and "private" not in failure.value.detail


@pytest.mark.parametrize("status", [409, 503])
def test_typed_owner_failure_is_preserved_without_fallback(
    storage, monkeypatch, status
):
    original = ApprovalEffectError(
        "HR_LEAVE_BASIS_DEPENDENCY", "Owner dependency refused", status
    )

    def refused(*args):
        raise original

    monkeypatch.setattr(storage.source, "_read", refused)
    with pytest.raises(ApprovalEffectError) as failure:
        storage.source.resolve(query_for())
    assert failure.value is original
