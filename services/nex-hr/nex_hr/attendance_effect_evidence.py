"""Read immutable, proven HR effects without reviving legacy hash-only facts."""

import json
from datetime import date, datetime
from uuid import uuid5

from nex_runtime.hr_effect_contracts import HrEffectAuthority
from sqlalchemy import text

from .approval_effects import _date, _exception, _instant, _leave_event
from .daily_attendance import DailyAttendanceError


def validate_event(row, scope, kind):
    try:
        raw = row["authority_receipt_json"]
        authority = HrEffectAuthority.model_validate(
            json.loads(raw) if isinstance(raw, str) else raw
        )
        if (
            (authority.tenant_id, str(authority.company_id), authority.employee_ref)
            != (scope["tenant_id"], scope["company_id"], scope["employee_ref"])
            or str(authority.effect_id) != row["approved_effect_id"]
            or authority.effect_semantic_hash != row["effect_semantic_hash"]
            or authority.effect.kind != kind
        ):
            raise ValueError("Stored effect differs from its owner scope")
        receipt = {
            **scope,
            "approval_case_ref": str(authority.case_id),
            "effect_receipt_id": row["effect_receipt_id"],
            "materialized_at": authority.decided_at,
        }
        effect = authority.effect.model_dump(exclude={"kind"})
        if kind == "LEAVE":
            expected = _leave_event({**effect, "event_kind": "USE"}, receipt)
            fields = (
                "leave_event_id",
                "leave_class",
                "event_kind",
                "quantity_minutes",
                "effective_date",
                "semantic_hash",
            )
        else:
            expected = _exception(effect, receipt)
            fields = (
                "exception_id",
                "exception_kind",
                "effective_from",
                "effective_until",
                "recognized_minutes",
                "semantic_hash",
            )
        normalized = dict(row)
        for key, value in expected.items():
            if isinstance(value, datetime):
                normalized[key] = _instant(row[key], key)
            elif isinstance(value, date):
                normalized[key] = _date(row[key], key)
        id_key = "leave_event_id" if kind == "LEAVE" else "exception_id"
        expected[id_key] = str(
            uuid5(authority.effect_id, "USE" if kind == "LEAVE" else "EXCEPTION")
        )
        if any(
            normalized.get(key) != value
            for key, value in expected.items()
            if key != "recorded_at"
        ):
            raise ValueError("Stored event differs from approved semantics")
        return {
            **{key: normalized[key] for key in fields},
            "decided_at": authority.decided_at,
            "proven_authority_hash": authority.effect_semantic_hash,
        }
    except (ValueError, KeyError, TypeError) as exc:
        raise DailyAttendanceError(
            "ATTENDANCE_EFFECT_SOURCE_INVALID", "Stored approved effect is invalid", 409
        ) from exc


def collect_day_effects(session, scope, day, window):
    parameters = {
        **scope,
        "business_date": day,
        "start": window["scheduled_start"],
        "end": window["scheduled_end"],
    }
    sources = "r.authority_receipt_json,r.effect_id AS approved_effect_id,r.effect_semantic_hash"
    leave = (
        session.execute(
            text(f"""SELECT e.*,{sources} FROM hr_leave_balance_event e
        JOIN hr_approval_effect_receipt r ON r.effect_receipt_id=e.effect_receipt_id
        WHERE e.tenant_id=:tenant_id AND e.company_id=:company_id AND e.employee_ref=:employee_ref
        AND r.source_schema_version='eos.hr-approved-effect.v2'
        AND e.event_kind='USE' AND e.effective_date=:business_date
        ORDER BY e.leave_event_id"""),
            parameters,
        )
        .mappings()
        .all()
    )
    exceptions = (
        session.execute(
            text(f"""SELECT e.*,{sources} FROM hr_attendance_exception e
        JOIN hr_approval_effect_receipt r ON r.effect_receipt_id=e.effect_receipt_id
        WHERE e.tenant_id=:tenant_id AND e.company_id=:company_id AND e.employee_ref=:employee_ref
        AND r.source_schema_version='eos.hr-approved-effect.v2'
        AND e.effective_from<:end AND e.effective_until>:start
        ORDER BY e.exception_id"""),
            parameters,
        )
        .mappings()
        .all()
    )
    from .leave_cancellation import net_day_leave

    try:
        net_leave = net_day_leave(
            session, scope, day, [validate_event(row, scope, "LEAVE") for row in leave]
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise DailyAttendanceError(
            "ATTENDANCE_EFFECT_SOURCE_INVALID",
            "Stored cancellation lineage is invalid",
            409,
        ) from exc
    return (
        net_leave,
        [validate_event(row, scope, "EXCEPTION") for row in exceptions],
    )
