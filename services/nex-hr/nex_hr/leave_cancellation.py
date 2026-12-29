"""Atomic, original-period compensation and validated cancellation read lineage."""

from calendar import monthrange
from collections import Counter
from uuid import NAMESPACE_URL, uuid5

from nex_runtime.hr_leave_basis_contracts import (
    HrLeaveBasisEntitlement,
    HrLeaveBasisQuery,
)
from nex_runtime.hr_leave_cancellation_contracts import (
    CANCELLATION_SCHEMA,
    HrLeaveCancellationAuthority,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .approval_effects import ApprovalEffectError, _date, _leave_event
from .attendance_transactions import lock_months
from .leave_cancellation_basis import HrLeaveCancellationBasisSource, _instant, _json


def require_open_months(session, scope, months):
    for start in months:
        end = start.replace(day=monthrange(start.year, start.month)[1])
        args = {**scope, "start": start, "end": end}
        overlap = session.scalar(
            text("""SELECT 1 FROM hr_attendance_period_close
            WHERE tenant_id=:tenant_id AND company_id=:company_id
            AND period_start<=:end AND period_end>=:start
            AND (period_start<>:start OR period_end<>:end) LIMIT 1"""),
            args,
        )
        state = session.scalar(
            text("""SELECT close_state FROM hr_attendance_period_close
            WHERE tenant_id=:tenant_id AND company_id=:company_id
            AND period_start=:start AND period_end=:end ORDER BY revision DESC LIMIT 1"""),
            args,
        )
        if overlap is not None or state == "CLOSED":
            raise ApprovalEffectError(
                "HR_LEAVE_PERIOD_CLOSED", "Explicit month reopen is required", 409
            )


def receipt_for(authority, now, delivery=None):
    effect_id = str(authority.effect_id)
    return {
        "tenant_id": authority.tenant_id,
        "company_id": str(authority.company_id),
        "employee_ref": authority.employee_ref,
        "effect_receipt_id": str(
            uuid5(
                NAMESPACE_URL,
                f"nex:hr:effect-receipt:{authority.tenant_id}:{effect_id}",
            )
        ),
        "operation_id": effect_id,
        "canonical_operation_id": authority.canonical_operation_id,
        "approval_case_ref": str(authority.case_id),
        "approval_revision": authority.document_revision,
        "decision": "APPROVED",
        "approver_ref": authority.decisions[-1].decided_by,
        "decided_at": authority.decided_at,
        "authority_hash": authority.effect_semantic_hash,
        "effect_semantic_hash": authority.effect_semantic_hash,
        "materialized_at": now,
        "source_schema_version": CANCELLATION_SCHEMA,
        "effect_id": effect_id,
        "authority_receipt_json": authority.model_dump(mode="json"),
        "leave_class": authority.leave_class,
        "entitlement_period_start": authority.entitlement_period_start,
        "entitlement_period_end": authority.entitlement_period_end,
        **(
            {
                "event_id": str(delivery.event_id),
                "event_payload_hash": delivery.event_payload_hash,
            }
            if delivery is not None
            else {}
        ),
    }


def compensation_events(authority, receipt):
    events = []
    for target in authority.targets:
        for kind, day, identity, prior in (
            (
                "RELEASE",
                target.release_effective_date,
                target.release_event_id,
                target.original_reserve_event_id,
            ),
            (
                "USE_REVERSAL",
                target.use_reversal_effective_date,
                target.use_reversal_event_id,
                target.original_use_event_id,
            ),
        ):
            event = _leave_event(
                {
                    "event_kind": kind,
                    "leave_class": authority.leave_class,
                    "quantity_minutes": target.quantity_minutes,
                    "effective_date": day,
                    "prior_event_ref": str(prior),
                },
                receipt,
            )
            events.append({**event, "leave_event_id": str(identity)})
    return events


def require_originals(session, authority, now):
    query = HrLeaveBasisQuery.model_validate(
        {
            **authority.model_dump(
                mode="json",
                include={
                    "tenant_id",
                    "company_id",
                    "employee_ref",
                    "original_document_id",
                    "original_document_revision",
                    "original_document_content_hash",
                    "leave_class",
                    "business_timezone",
                },
            ),
            "targets": [
                {
                    "effect_id": str(item.original.effect_id),
                    "effect_semantic_hash": item.original.effect_semantic_hash,
                }
                for item in authority.targets
            ],
        }
    )
    targets, raw = HrLeaveCancellationBasisSource(None).read_originals(session, query)
    if raw is None:
        raise ValueError("Original entitlement is not proven")
    entitlement = HrLeaveBasisEntitlement.model_validate(raw)
    entitlement.credit.require_binding(query, authority.leave_class)
    if (entitlement.period_start, entitlement.period_end) != (
        authority.entitlement_period_start,
        authority.entitlement_period_end,
    ):
        raise ValueError("Original entitlement period differs")
    for applied, target in zip(targets, authority.targets, strict=True):
        if (
            applied.application_state != "APPLIED"
            or applied.original != target.original
            or applied.materialized_at > _instant(now)
        ):
            raise ValueError("Original HR application differs or is not yet applied")
        applied.reserve.require_binding(query, authority.leave_class)
        applied.use.require_binding(query, authority.leave_class)


def validate_stored(session, row):
    authority = HrLeaveCancellationAuthority.model_validate(
        _json(row["authority_receipt_json"])
    )
    expected = receipt_for(authority, _instant(row["materialized_at"]))
    for key, value in expected.items():
        actual = row[key]
        if key == "authority_receipt_json":
            actual = _json(actual)
        elif key in {"decided_at", "materialized_at"}:
            actual = _instant(actual)
        elif key in {"entitlement_period_start", "entitlement_period_end"}:
            actual = _date(actual, key)
        if actual != value:
            raise ValueError("Cancellation receipt differs from its authority")
    if _instant(row["materialized_at"]) < authority.decided_at:
        raise ValueError("Cancellation application predates decision")
    require_originals(session, authority, row["materialized_at"])
    rows = (
        session.execute(
            text("SELECT * FROM hr_leave_balance_event WHERE effect_receipt_id=:id"),
            {"id": row["effect_receipt_id"]},
        )
        .mappings()
        .all()
    )
    events = compensation_events(authority, expected)
    by_id = {event["leave_event_id"]: event for event in rows}
    if len(rows) != len(events):
        raise ValueError("Incomplete cancellation compensation batch")
    for event in events:
        actual = by_id[event["leave_event_id"]]
        for key, value in event.items():
            candidate = actual[key]
            if key == "effective_date":
                candidate = _date(candidate, key)
            elif key == "recorded_at":
                candidate = _instant(candidate)
            if candidate != value:
                raise ValueError("Stored compensation differs")
    return authority


def validate_ledger_cancellations(session, rows):
    ids = sorted(
        {
            row["effect_receipt_id"]
            for row in rows
            if row["source_schema_version"] == CANCELLATION_SCHEMA
        }
    )
    totals = Counter()
    try:
        for identity in ids:
            row = (
                session.execute(
                    text(
                        "SELECT * FROM hr_approval_effect_receipt WHERE effect_receipt_id=:id"
                    ),
                    {"id": identity},
                )
                .mappings()
                .one()
            )
            authority = validate_stored(session, row)
            for target in authority.targets:
                totals[str(target.original.effect_id)] += target.quantity_minutes
                if (
                    totals[str(target.original.effect_id)]
                    > target.original.effect.quantity_minutes
                ):
                    raise ValueError("Cumulative cancellation exceeds original")
    except (ValueError, KeyError, TypeError) as exc:
        raise ApprovalEffectError(
            "HR_LEAVE_CANCELLATION_SOURCE_INVALID",
            "Stored cancellation lineage is invalid",
            409,
        ) from exc


def apply_cancellation(store, source, now):
    from .leave_ledger import (
        insert_leave_event,
        ledger_rows,
        lock_scope,
        period_events,
        require_conservation,
    )
    from .verified_approval_effects import _ack

    authority, delivery = source.authority, source.delivery
    receipt = receipt_for(authority, now, delivery)
    scope = {key: receipt[key] for key in ("tenant_id", "company_id", "employee_ref")}
    months = sorted(
        {
            day.replace(day=1)
            for target in authority.targets
            for day in (
                target.release_effective_date,
                target.use_reversal_effective_date,
            )
        }
    )
    try:
        with store._sessions.begin() as session:
            lock_months(session, scope, months)
            lock_scope(session, scope, authority.leave_class, configure=False)
            existing = (
                session.execute(
                    text(
                        "SELECT * FROM hr_approval_effect_receipt WHERE tenant_id=:tenant_id AND effect_id=:effect_id"
                    ),
                    receipt,
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                if any(
                    existing[key] != receipt[key]
                    for key in (
                        "event_id",
                        "event_payload_hash",
                        "effect_semantic_hash",
                    )
                ):
                    raise ApprovalEffectError(
                        "HR_EFFECT_REPLAY_CONFLICT",
                        "Cancellation delivery identity differs",
                        409,
                    )
                validate_stored(session, existing)
                return _ack(source, existing["effect_receipt_id"])
            require_open_months(session, scope, months)
            if _instant(now) < authority.decided_at:
                raise ValueError("Cancellation decision is in the future")
            require_originals(session, authority, now)
            rows = ledger_rows(session, scope, authority.leave_class)
            period = (
                authority.entitlement_period_start,
                authority.entitlement_period_end,
            )
            events = period_events(rows, period)
            for target in authority.targets:
                prior = sum(
                    row["quantity_minutes"]
                    for row in events
                    if row["event_kind"] == "USE_REVERSAL"
                    and row["prior_event_ref"] == str(target.original_use_event_id)
                )
                if (
                    prior + target.quantity_minutes
                    > target.original.effect.quantity_minutes
                ):
                    raise ApprovalEffectError(
                        "HR_LEAVE_CANCELLATION_EXCEEDS_ORIGINAL",
                        "Original leave is already cancelled",
                        409,
                    )
            compensation = compensation_events(authority, receipt)
            require_conservation([*events, *compensation], authority.leave_class)
            store._insert_receipt(session, receipt)
            for event in compensation:
                insert_leave_event(session, event)
            return _ack(source, receipt["effect_receipt_id"])
    except ApprovalEffectError:
        raise
    except (ValueError, KeyError, TypeError) as exc:
        raise ApprovalEffectError(
            "HR_LEAVE_CANCELLATION_SOURCE_INVALID",
            "Original cancellation authority differs",
            409,
        ) from exc
    except IntegrityError as exc:
        raise ApprovalEffectError(
            "HR_EFFECT_PERSISTENCE_CONFLICT", "Cancellation conflicts", 409
        ) from exc
    except SQLAlchemyError as exc:
        raise ApprovalEffectError(
            "HR_EFFECT_PERSISTENCE_UNAVAILABLE",
            "Cancellation persistence is unavailable",
            503,
        ) from exc


def net_day_leave(session, scope, day, originals):
    receipts = (
        session.execute(
            text("""SELECT * FROM hr_approval_effect_receipt
        WHERE tenant_id=:tenant_id AND company_id=:company_id AND employee_ref=:employee_ref
        AND source_schema_version=:schema AND entitlement_period_start<=:day
        AND entitlement_period_end>=:day ORDER BY effect_receipt_id LIMIT 4097"""),
            {**scope, "schema": CANCELLATION_SCHEMA, "day": day},
        )
        .mappings()
        .all()
    )
    if len(receipts) > 4096:
        raise ValueError("Cancellation evidence bound exceeded")
    reversals = {}
    for row in receipts:
        authority = validate_stored(session, row)
        for target in authority.targets:
            if target.use_reversal_effective_date == day:
                reversals.setdefault(str(target.original_use_event_id), []).append(
                    {
                        "quantity_minutes": target.quantity_minutes,
                        "effect_semantic_hash": authority.effect_semantic_hash,
                        "effect_receipt_id": row["effect_receipt_id"],
                        "leave_event_id": str(target.use_reversal_event_id),
                    }
                )
    result = []
    for original in originals:
        lineage = reversals.pop(original["leave_event_id"], [])
        if not lineage:
            result.append(original)
            continue
        quantity = original["quantity_minutes"] - sum(
            item["quantity_minutes"] for item in lineage
        )
        if quantity < 0:
            raise ValueError("Cancellation exceeds original day leave")
        semantics = {
            "original_semantic_hash": original["semantic_hash"],
            "cancellations": lineage,
            "quantity_minutes": quantity,
        }
        result.append(
            {
                **original,
                **semantics,
                "semantic_hash": semantic_sha256_hash_ref(
                    {"domain": "nex.hr.net-approved-leave.v1", **semantics}
                ),
            }
        )
    if reversals:
        raise ValueError("Cancellation has no matching original day event")
    return result


def leave_effect_set_hash(events):
    return semantic_sha256_hash_ref(
        {
            "domain": "nex.hr.attendance-leave-set.v1",
            "events": sorted(
                [
                    {
                        "leave_event_id": item["leave_event_id"],
                        "semantic_hash": item["semantic_hash"],
                    }
                    for item in events
                ],
                key=lambda item: item["leave_event_id"],
            ),
        }
    )
