"""Fault/arithmetic vectors only; isolated PG tests prove real owner decisions."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from nex_hr.approval_effects import (
    ApprovalEffectError,
    SqlAlchemyApprovalEffectStore,
    _leave_event,
)
from nex_hr.effect_sources import decode_effect_source
from nex_hr.leave_cancellation import net_day_leave, receipt_for
from nex_hr.leave_ledger import ledger_rows, proven_balance, require_conservation
from nex_hr.verified_approval_effects import VerifiedHrApprovalEffectService
from nex_runtime.hr_effect_contracts import HrEffectDelivery, HrEffectReference
from nex_runtime.hr_leave_cancellation_contracts import (
    HrLeaveCancellationAuthority,
    HrLeaveCancellationSource,
    hr_leave_cancellation_event_identity,
    hr_leave_cancellation_identity,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import text
from test_nex_hr_mybee_w80_ca00za9i2a_basis_source import insert, seed
from test_nex_hr_mybee_w80_ca00za9i2a_basis_source import storage as _storage
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import (
    NOW,
    authority_body,
    original_effect,
    policy,
    reseal,
)

storage = _storage


def source_for(body=None, *, quantity=240, identity=None):
    body = body or authority_body()
    body["document_id"] = str(identity or uuid4())
    effect_id = hr_leave_cancellation_identity(
        body["tenant_id"], body["document_id"], body["document_revision"]
    )
    body["effect_id"] = str(effect_id)
    for target in body["targets"]:
        target["quantity_minutes"] = quantity
        for key, kind in (
            ("release_event_id", "RELEASE"),
            ("use_reversal_event_id", "USE_REVERSAL"),
        ):
            target[key] = str(
                hr_leave_cancellation_event_identity(
                    effect_id, target["original"]["effect_id"], kind
                )
            )
    authority = HrLeaveCancellationAuthority.model_validate(reseal(body))
    ref = HrEffectReference(
        tenant_id=authority.tenant_id,
        business_operation_id=effect_id,
        effect_id=effect_id,
        effect_semantic_hash=authority.effect_semantic_hash,
    )
    delivery = HrEffectDelivery(
        event_id=uuid4(),
        tenant_id=authority.tenant_id,
        business_operation_id=effect_id,
        event_type="HR.APPROVAL_EFFECT_APPROVED.v1",
        event_payload=ref,
        event_payload_hash=semantic_sha256_hash_ref(ref.model_dump(mode="json")),
    )
    return HrLeaveCancellationSource(authority=authority, delivery=delivery)


def service(storage, source, clock=lambda: NOW):
    class VectorStore(SqlAlchemyApprovalEffectStore):
        # SQLite's DateTime adapter drops offsets; this fault fixture keeps PG wire values.
        _insert_receipt = staticmethod(
            lambda session, receipt: insert(
                session, "hr_approval_effect_receipt", receipt
            )
        )

    return VerifiedHrApprovalEffectService(
        SimpleNamespace(resolve_effect=lambda _: source),
        VectorStore(storage.sessions),
        None,
        clock=clock,
    )


def scope(authority):
    return {
        "tenant_id": authority.tenant_id,
        "company_id": str(authority.company_id),
        "employee_ref": authority.employee_ref,
    }


def rows(storage):
    with storage.sessions() as session:
        return (
            session.execute(
                text("SELECT * FROM hr_leave_balance_event ORDER BY leave_event_id")
            )
            .mappings()
            .all()
        )


@pytest.mark.parametrize("quantity", [1, 240, 480])
@pytest.mark.parametrize("expired", [False, True])
def test_compensation_replay_and_original_period_only(storage, quantity, expired):
    seed(storage.sessions, original_effect())
    source = source_for(quantity=quantity)
    original = [dict(row) for row in rows(storage)]
    current = NOW.replace(year=2027) if expired else NOW
    consumer = service(storage, source, clock=lambda: current)
    ack = consumer.apply(source.delivery.model_dump(mode="json"))
    assert consumer.apply(source.delivery.model_dump(mode="json")) == ack
    assert len(rows(storage)) == 5
    assert all(dict(row) in rows(storage) for row in original)
    with storage.sessions() as session:
        events = ledger_rows(
            session, scope(source.authority), source.authority.leave_class
        )
        require_conservation(events, source.authority.leave_class)
        balance = proven_balance(events, lambda: current, source.authority.leave_class)
        assert balance["usable_minutes"] == (0 if expired else 2400 + quantity)
        projected = net_day_leave(
            session,
            scope(source.authority),
            source.authority.targets[0].use_reversal_effective_date,
            [
                {
                    "leave_event_id": str(
                        source.authority.targets[0].original_use_event_id
                    ),
                    "semantic_hash": "original",
                    "quantity_minutes": 480,
                }
            ],
        )
        assert projected[0]["quantity_minutes"] == 480 - quantity
        assert projected[0]["cancellations"]


def test_hr_does_not_trust_eos_prior_counter(storage):
    seed(storage.sessions, original_effect())
    first = source_for(quantity=300)
    service(storage, first).apply(first.delivery.model_dump(mode="json"))
    before = rows(storage)
    second = source_for(quantity=200)
    with pytest.raises(ApprovalEffectError, match="already cancelled") as error:
        service(storage, second).apply(second.delivery.model_dump(mode="json"))
    assert error.value.code == "HR_LEAVE_CANCELLATION_EXCEEDS_ORIGINAL"
    assert rows(storage) == before


def test_new_cancel_closed_but_exact_ack_survives_close(storage):
    seed(storage.sessions, original_effect())
    source = source_for()
    consumer = service(storage, source)
    ack = consumer.apply(source.delivery.model_dump(mode="json"))
    with storage.sessions.begin() as session:
        insert(
            session,
            "hr_attendance_period_close",
            {
                "tenant_id": source.authority.tenant_id,
                "company_id": str(source.authority.company_id),
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "close_id": "unit-close",
                "close_state": "CLOSED",
                "revision": 1,
                "semantic_hash": "unit",
            },
        )
    assert consumer.apply(source.delivery.model_dump(mode="json")) == ack
    second = source_for(quantity=1)
    with pytest.raises(ApprovalEffectError) as error:
        service(storage, second).apply(second.delivery.model_dump(mode="json"))
    assert error.value.code == "HR_LEAVE_PERIOD_CLOSED"


@pytest.mark.parametrize(
    "fault", ["receipt", "event", "missing", "extra", "original", "period"]
)
def test_corrupt_stored_compensation_is_never_balance_or_day_evidence(storage, fault):
    seed(storage.sessions, original_effect())
    source = source_for()
    service(storage, source).apply(source.delivery.model_dump(mode="json"))
    identity = receipt_for(source.authority, NOW)["effect_receipt_id"]
    with storage.sessions.begin() as session:
        if fault == "receipt":
            session.execute(
                text(
                    "UPDATE hr_approval_effect_receipt SET authority_hash='bad' WHERE effect_receipt_id=:id"
                ),
                {"id": identity},
            )
        elif fault == "period":
            session.execute(
                text(
                    "UPDATE hr_approval_effect_receipt SET entitlement_period_start='2026-02-01' WHERE effect_receipt_id=:id"
                ),
                {"id": identity},
            )
        elif fault == "original":
            session.execute(
                text(
                    "UPDATE hr_leave_balance_event SET semantic_hash='bad' WHERE event_kind='USE'"
                )
            )
        elif fault == "missing":
            session.execute(
                text(
                    "DELETE FROM hr_leave_balance_event WHERE effect_receipt_id=:id AND event_kind='RELEASE'"
                ),
                {"id": identity},
            )
        else:
            session.execute(
                text(
                    "UPDATE hr_leave_balance_event SET quantity_minutes=1 WHERE effect_receipt_id=:id AND event_kind='RELEASE'"
                ),
                {"id": identity},
            )
    with pytest.raises(ApprovalEffectError), storage.sessions() as session:
        ledger_rows(session, scope(source.authority), source.authority.leave_class)


@pytest.mark.parametrize(
    "value",
    [None, [], {}, {"authority": []}, {"authority": {"schema_version": "unknown"}}],
)
def test_unknown_source_never_falls_back_to_v2(value):
    with pytest.raises(ValueError):
        decode_effect_source(value)


def test_legacy_reversal_is_not_admitted_and_net_used_must_stay_positive():
    with pytest.raises(ApprovalEffectError):
        _leave_event({"event_kind": "USE_REVERSAL"}, {})
    event = {
        "event_kind": "USE_REVERSAL",
        "quantity_minutes": 1,
        "effective_date": NOW.date(),
    }
    with pytest.raises(ApprovalEffectError):
        require_conservation([event], "ANNUAL_LEAVE")


def test_pending_original_and_delivery_conflict_rollback(storage):
    source = source_for()
    with pytest.raises(ApprovalEffectError):
        service(storage, source).apply(source.delivery.model_dump(mode="json"))
    assert rows(storage) == []
    seed(storage.sessions, original_effect())
    service(storage, source).apply(source.delivery.model_dump(mode="json"))
    altered = source.model_copy(
        update={"delivery": source.delivery.model_copy(update={"event_id": uuid4()})}
    )
    with pytest.raises(ApprovalEffectError) as error:
        service(storage, altered).apply(altered.delivery.model_dump(mode="json"))
    assert error.value.code == "HR_EFFECT_REPLAY_CONFLICT"


@pytest.mark.parametrize(
    "leave_class",
    [
        "ANNUAL_LEAVE",
        "HALF_DAY_LEAVE",
        "HOURLY_LEAVE",
        "SUMMER_LEAVE",
        "CONGRATULATORY_LEAVE",
        "UNPAID_LEAVE",
        "OTHER_POLICY_LEAVE",
    ],
)
def test_explicit_retroactive_policy_and_each_admitted_class(storage, leave_class):
    from datetime import timedelta

    from nex_runtime.hr_effect_contracts import HrEffectAuthority

    raw = original_effect().model_dump(mode="json", exclude={"effect_semantic_hash"})
    raw["effect"]["leave_class"] = leave_class
    raw["effect_semantic_hash"] = semantic_sha256_hash_ref(raw)
    original = HrEffectAuthority.model_validate(raw)
    seed(storage.sessions, original)
    at = NOW + timedelta(days=20)
    source = source_for(
        authority_body(
            originals=[original], rules=policy(allow_retroactive=True), decided_at=at
        ),
        quantity=480,
    )
    service(storage, source, clock=lambda: at).apply(
        source.delivery.model_dump(mode="json")
    )
    with storage.sessions() as session:
        net = net_day_leave(
            session,
            scope(source.authority),
            original.effect.effective_date,
            [
                {
                    "leave_event_id": str(
                        source.authority.targets[0].original_use_event_id
                    ),
                    "semantic_hash": "original",
                    "quantity_minutes": 480,
                }
            ],
        )
        assert net[0]["quantity_minutes"] == 0


@pytest.mark.parametrize(
    "fault",
    ["future", "no-opening", "different-original", "different-period", "overlap"],
)
def test_apply_rejects_unproven_authority_without_mutation(storage, fault):
    seed(storage.sessions, original_effect())
    source = source_for()
    with storage.sessions.begin() as session:
        if fault == "no-opening":
            session.execute(
                text(
                    "DELETE FROM hr_approval_effect_receipt WHERE canonical_operation_id='HR.LEAVE_ENTITLEMENT.ISSUE'"
                )
            )
        elif fault == "different-original":
            session.execute(
                text(
                    "UPDATE hr_leave_balance_event SET quantity_minutes=1 WHERE event_kind='USE'"
                )
            )
        elif fault == "different-period":
            session.execute(
                text(
                    "UPDATE hr_approval_effect_receipt SET entitlement_period_end='2026-11-30'"
                )
            )
        elif fault == "overlap":
            insert(
                session,
                "hr_attendance_period_close",
                {
                    "tenant_id": source.authority.tenant_id,
                    "company_id": str(source.authority.company_id),
                    "period_start": "2026-11-02",
                    "period_end": "2026-11-30",
                    "close_id": "overlap",
                    "close_state": "CLOSED",
                    "revision": 1,
                    "semantic_hash": "unit",
                },
            )
    before = rows(storage)
    from datetime import timedelta

    clock = (lambda: NOW - timedelta(seconds=1)) if fault == "future" else (lambda: NOW)
    with pytest.raises(ApprovalEffectError):
        service(storage, source, clock=clock).apply(
            source.delivery.model_dump(mode="json")
        )
    assert rows(storage) == before


def test_corrupted_cumulative_and_day_orphan_are_fail_closed(storage):
    from nex_hr.leave_cancellation import compensation_events

    seed(storage.sessions, original_effect())
    first = source_for(quantity=300)
    service(storage, first).apply(first.delivery.model_dump(mode="json"))
    with storage.sessions() as session:
        with pytest.raises(ValueError, match="no matching"):
            net_day_leave(
                session,
                scope(first.authority),
                first.authority.targets[0].use_reversal_effective_date,
                [],
            )
        with pytest.raises(ValueError, match="exceeds"):
            net_day_leave(
                session,
                scope(first.authority),
                first.authority.targets[0].use_reversal_effective_date,
                [
                    {
                        "leave_event_id": str(
                            first.authority.targets[0].original_use_event_id
                        ),
                        "semantic_hash": "original",
                        "quantity_minutes": 1,
                    }
                ],
            )
    second = source_for(quantity=300)
    row = receipt_for(second.authority, NOW, second.delivery)
    with storage.sessions.begin() as session:
        insert(session, "hr_approval_effect_receipt", row)
        for event in compensation_events(second.authority, row):
            insert(session, "hr_leave_balance_event", event)
    with pytest.raises(ApprovalEffectError), storage.sessions() as session:
        ledger_rows(session, scope(first.authority), first.authority.leave_class)


@pytest.mark.parametrize("fault", ["integrity", "unavailable"])
def test_storage_failure_is_typed_and_rolls_back(storage, fault, monkeypatch):
    import nex_hr.leave_ledger as ledger
    from sqlalchemy.exc import IntegrityError, SQLAlchemyError

    seed(storage.sessions, original_effect())
    source = source_for()
    before = rows(storage)

    def failed(*_):
        if fault == "integrity":
            raise IntegrityError("unit", {}, Exception("unit"))
        raise SQLAlchemyError("unit")

    monkeypatch.setattr(ledger, "insert_leave_event", failed)
    with pytest.raises(ApprovalEffectError) as error:
        service(storage, source).apply(source.delivery.model_dump(mode="json"))
    assert error.value.code == (
        "HR_EFFECT_PERSISTENCE_CONFLICT"
        if fault == "integrity"
        else "HR_EFFECT_PERSISTENCE_UNAVAILABLE"
    )
    assert rows(storage) == before
