from __future__ import annotations

import json
from zoneinfo import ZoneInfo

from nex_runtime.hr_entitlement_contracts import ENTITLEMENT_SCHEMA
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import text

from .approval_effects import ApprovalEffectError, _date, _leave_projection


def lock_scope(session, scope, leave_class, *, configure=True):
    if session.get_bind().dialect.name == "postgresql":
        if configure:
            session.connection(execution_options={"isolation_level": "READ COMMITTED"})
        key = semantic_sha256_hash_ref(
            [
                "hr-effect",
                scope["tenant_id"],
                scope["company_id"],
                scope["employee_ref"],
                leave_class,
            ]
        )
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
            {"key": key},
        )


def ledger_rows(session, scope, leave_class=None):
    rows = [
        dict(row)
        for row in session.execute(
            text("""SELECT e.*,r.source_schema_version,r.entitlement_period_start,
            r.entitlement_period_end,r.entitlement_source_reference,
            r.entitlement_source_revision,r.authority_receipt_json
            FROM hr_leave_balance_event e JOIN hr_approval_effect_receipt r
            ON r.effect_receipt_id=e.effect_receipt_id
            WHERE e.tenant_id=:tenant_id AND e.company_id=:company_id
            AND e.employee_ref=:employee_ref
            AND (CAST(:leave_class AS TEXT) IS NULL OR e.leave_class=:leave_class)"""),
            {**scope, "leave_class": leave_class},
        ).mappings()
    ]
    from .leave_cancellation import validate_ledger_cancellations

    validate_ledger_cancellations(session, rows)
    return rows


def period_key(row):
    return (
        _date(row["entitlement_period_start"], "period_start"),
        _date(row["entitlement_period_end"], "period_end"),
    )


def resolve_period(rows, day):
    periods = {
        period_key(row)
        for row in rows
        if row["source_schema_version"] == ENTITLEMENT_SCHEMA
        and row["event_kind"] == "CREDIT"
        and period_key(row)[0] <= day <= period_key(row)[1]
    }
    if len(periods) != 1:
        raise ApprovalEffectError(
            "HR_LEAVE_ENTITLEMENT_UNPROVEN",
            "Exactly one authoritative entitlement period is required",
            409,
        )
    return periods.pop()


def period_events(rows, period):
    return [
        row
        for row in rows
        if row["source_schema_version"]
        in {
            ENTITLEMENT_SCHEMA,
            "eos.hr-approved-effect.v2",
            "eos.hr-leave-cancellation.v1",
        }
        and row["entitlement_period_start"] is not None
        and period_key(row) == period
    ]


def proven_balance(rows, clock, leave_class):
    proven = [row for row in rows if row["source_schema_version"] == ENTITLEMENT_SCHEMA]
    observed = clock()
    if proven:
        authority = proven[0]["authority_receipt_json"]
        authority = json.loads(authority) if isinstance(authority, str) else authority
        observed = observed.astimezone(
            ZoneInfo(authority["workforce_authority"]["business_timezone"])
        )
    day = observed.date()
    applicable = [
        row for row in proven if period_key(row)[0] <= day <= period_key(row)[1]
    ]
    period = resolve_period(rows, day) if applicable else None
    events = period_events(rows, period) if period is not None else []
    balance = _leave_projection(
        [
            row
            for row in events
            if _date(row["effective_date"], "effective_date") <= day
        ],
        leave_class,
    )
    return {**balance, "as_of": day.isoformat(), "basis": "PROVEN_ENTITLEMENT_ONLY"}


def require_conservation(events, leave_class):
    for day in sorted(
        {_date(row["effective_date"], "effective_date") for row in events}
    ):
        balance = _leave_projection(
            [
                row
                for row in events
                if _date(row["effective_date"], "effective_date") <= day
            ],
            leave_class,
        )
        relevant = [
            row
            for row in events
            if _date(row["effective_date"], "effective_date") <= day
        ]
        net_used = sum(
            row["quantity_minutes"] for row in relevant if row["event_kind"] == "USE"
        ) - sum(
            row["quantity_minutes"]
            for row in relevant
            if row["event_kind"] == "USE_REVERSAL"
        )
        if net_used < 0 or any(
            balance[field] < 0
            for field in ("available_minutes", "reserved_minutes", "usable_minutes")
        ):
            raise ApprovalEffectError(
                "LEAVE_BALANCE_INSUFFICIENT",
                "Effective-dated leave conservation failed",
                409,
            )


def insert_leave_event(session, event):
    session.execute(
        text("""INSERT INTO hr_leave_balance_event
        (leave_event_id,effect_receipt_id,tenant_id,company_id,employee_ref,
         leave_class,event_kind,quantity_minutes,effective_date,prior_event_ref,
         semantic_hash,recorded_at)
        VALUES (:leave_event_id,:effect_receipt_id,:tenant_id,:company_id,:employee_ref,
         :leave_class,:event_kind,:quantity_minutes,:effective_date,:prior_event_ref,
         :semantic_hash,:recorded_at)"""),
        event,
    )
