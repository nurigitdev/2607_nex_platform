"""Consistent, read-only original-leave facts from existing HR owner tables."""

import json
from calendar import monthrange
from datetime import UTC, datetime, timedelta
from uuid import uuid5

from nex_runtime.hr_effect_contracts import HrEffectAuthority
from nex_runtime.hr_entitlement_contracts import ENTITLEMENT_SCHEMA
from nex_runtime.hr_leave_basis_contracts import (
    HrLeaveBasisEntitlement,
    HrLeaveBasisMonth,
    HrLeaveBasisQuery,
    HrLeaveBasisResult,
    HrLeaveBasisTarget,
    leave_basis_months,
    leave_basis_source_hash,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import bindparam, text
from sqlalchemy.exc import SQLAlchemyError

from .approval_effects import ApprovalEffectError


class HrLeaveCancellationBasisSource:
    def __init__(self, sessions, *, clock=lambda: datetime.now(UTC)):
        self._sessions, self._clock = sessions, clock

    def resolve(self, query):
        query = HrLeaveBasisQuery.model_validate(query)
        try:
            with self._sessions() as session:
                # No per-target transactions or cross-owner database access.
                options = (
                    {"isolation_level": "REPEATABLE READ", "postgresql_readonly": True}
                    if session.get_bind().dialect.name == "postgresql"
                    else {}
                )
                session.connection(execution_options=options)
                if options:
                    session.execute(text("SET LOCAL statement_timeout = '3000ms'"))
                checked_at = _instant(self._clock())
                result = self._read(session, query, checked_at)
                if _instant(self._clock()) >= result.expires_at:
                    raise ValueError("Owner read observation expired")
                session.rollback()
                return result
        except ApprovalEffectError:
            raise
        except SQLAlchemyError as exc:
            raise ApprovalEffectError(
                "HR_LEAVE_BASIS_UNAVAILABLE",
                "Original leave facts are unavailable",
                503,
            ) from exc
        except (ValueError, KeyError, TypeError) as exc:
            raise ApprovalEffectError(
                "HR_LEAVE_BASIS_INVALID", "Stored original leave facts are invalid", 409
            ) from exc

    def read_originals(self, session, query):
        """Read original facts in the caller's transaction, without a new snapshot."""
        scope = {
            "tenant": query.tenant_id,
            "company": str(query.company_id),
            "employee": query.employee_ref,
            "leave_class": query.leave_class,
        }
        receipts = (
            session.execute(
                text(
                    "SELECT * FROM hr_approval_effect_receipt WHERE tenant_id=:tenant AND effect_id IN :ids"
                ).bindparams(bindparam("ids", expanding=True)),
                {
                    "tenant": query.tenant_id,
                    "ids": [str(item.effect_id) for item in query.targets],
                },
            )
            .mappings()
            .all()
        )
        by_id = {row["effect_id"]: row for row in receipts}
        event_ids = [
            str(uuid5(item.effect_id, kind))
            for item in query.targets
            if str(item.effect_id) in by_id
            for kind in ("RESERVE", "USE")
        ]
        events = (
            (
                session.execute(
                    text(
                        "SELECT * FROM hr_leave_balance_event WHERE leave_event_id IN :ids"
                    ).bindparams(bindparam("ids", expanding=True)),
                    {"ids": event_ids},
                )
                .mappings()
                .all()
            )
            if event_ids
            else []
        )
        by_event = {row["leave_event_id"]: row for row in events}
        targets, periods = [], set()
        for selector in query.targets:
            receipt = by_id.get(str(selector.effect_id))
            if receipt is None:
                targets.append(
                    HrLeaveBasisTarget(selector=selector, application_state="PENDING")
                )
                continue
            original = HrEffectAuthority.model_validate(
                _json(receipt["authority_receipt_json"])
            )
            if (
                receipt["source_schema_version"] != "eos.hr-approved-effect.v2"
                or receipt["canonical_operation_id"] != "HR.LEAVE.REQUEST"
                or receipt["decision"] != "APPROVED"
                or receipt["effect_semantic_hash"] != selector.effect_semantic_hash
                or receipt["authority_hash"] != selector.effect_semantic_hash
                or receipt["operation_id"] != str(selector.effect_id)
                or receipt["approval_case_ref"] != str(original.case_id)
                or receipt["approval_revision"] != original.document_revision
                or receipt["approver_ref"] != original.decisions[-1].decided_by
                or _instant(receipt["decided_at"]) != original.decided_at
                or any(
                    receipt[key] != value
                    for key, value in (
                        ("tenant_id", query.tenant_id),
                        ("company_id", str(query.company_id)),
                        ("employee_ref", query.employee_ref),
                        ("leave_class", query.leave_class),
                    )
                )
            ):
                raise ValueError("Original receipt scope or decision differs")
            periods.add(
                (
                    _day(receipt["entitlement_period_start"]),
                    _day(receipt["entitlement_period_end"]),
                )
            )
            pair = {}
            for kind in ("RESERVE", "USE"):
                row = by_event[str(uuid5(selector.effect_id, kind))]
                if (
                    row["effect_receipt_id"] != receipt["effect_receipt_id"]
                    or row["prior_event_ref"] is not None
                    or row["event_kind"] != kind
                    or any(
                        row[key] != receipt[key]
                        for key in (
                            "tenant_id",
                            "company_id",
                            "employee_ref",
                            "leave_class",
                        )
                    )
                ):
                    raise ValueError("Original ledger receipt differs")
                pair[kind.lower()] = _event(row)
            targets.append(
                HrLeaveBasisTarget(
                    selector=selector,
                    application_state="APPLIED",
                    original=original,
                    effect_receipt_id=receipt["effect_receipt_id"],
                    materialized_at=_instant(receipt["materialized_at"]),
                    **pair,
                )
            )
        if len(periods) > 1:
            raise ValueError("Cross-period cancellation basis is not admitted")
        entitlement = None
        if periods:
            start, end = periods.pop()
            opening = (
                session.execute(
                    text("""SELECT * FROM hr_approval_effect_receipt
                WHERE tenant_id=:tenant AND company_id=:company AND employee_ref=:employee
                AND leave_class=:leave_class AND entitlement_period_start=:start
                AND entitlement_period_end=:end AND canonical_operation_id='HR.LEAVE_ENTITLEMENT.ISSUE'
                LIMIT 2"""),
                    {**scope, "start": start, "end": end},
                )
                .mappings()
                .all()
            )
            if len(opening) != 1:
                raise ValueError("Exactly one original entitlement opening is required")
            receipt = opening[0]
            authority = _json(receipt["authority_receipt_json"])
            if (
                receipt["source_schema_version"] != ENTITLEMENT_SCHEMA
                or authority["issuer_service"] != "nex-hr"
                or authority["schema_version"] != ENTITLEMENT_SCHEMA
                or authority["command_semantic_hash"] != receipt["effect_semantic_hash"]
                or receipt["authority_hash"] != semantic_sha256_hash_ref(authority)
                or authority["workforce_authority"]["business_timezone"]
                != query.business_timezone
            ):
                raise ValueError("Original entitlement authority differs")
            credit = (
                session.execute(
                    text(
                        "SELECT * FROM hr_leave_balance_event WHERE leave_event_id=:id"
                    ),
                    {"id": receipt["effect_id"]},
                )
                .mappings()
                .one()
            )
            if (
                credit["effect_receipt_id"] != receipt["effect_receipt_id"]
                or credit["prior_event_ref"] is not None
                or any(
                    credit[key] != receipt[key]
                    for key in (
                        "tenant_id",
                        "company_id",
                        "employee_ref",
                        "leave_class",
                    )
                )
            ):
                raise ValueError("Original entitlement credit differs")
            entitlement = {
                "period_start": start,
                "period_end": end,
                "opening_receipt_id": receipt["effect_receipt_id"],
                "opening_authority_hash": receipt["authority_hash"],
                "opening_effect_hash": receipt["effect_semantic_hash"],
                "source_reference": receipt["entitlement_source_reference"],
                "source_revision": receipt["entitlement_source_revision"],
                "credit": _event(credit),
            }
        return targets, entitlement

    def _read(self, session, query, checked_at):
        targets, entitlement = self.read_originals(session, query)
        from zoneinfo import ZoneInfo

        months = []
        for start in leave_basis_months(
            targets, checked_at.astimezone(ZoneInfo(query.business_timezone)).date()
        ):
            end = start.replace(day=monthrange(start.year, start.month)[1])
            overlap = session.scalar(
                text("""SELECT 1 FROM hr_attendance_period_close
                WHERE tenant_id=:tenant AND company_id=:company AND period_start<=:end
                AND period_end>=:start AND (period_start<>:start OR period_end<>:end) LIMIT 1"""),
                {
                    "tenant": query.tenant_id,
                    "company": str(query.company_id),
                    "start": start,
                    "end": end,
                },
            )
            if overlap is not None:
                raise ValueError(
                    "Non-calendar close overlap cannot be reported as OPEN"
                )
            latest = (
                session.execute(
                    text("""SELECT close_id,close_state,revision,semantic_hash
                FROM hr_attendance_period_close WHERE tenant_id=:tenant AND company_id=:company
                AND period_start=:start AND period_end=:end ORDER BY revision DESC LIMIT 1"""),
                    {
                        "tenant": query.tenant_id,
                        "company": str(query.company_id),
                        "start": start,
                        "end": end,
                    },
                )
                .mappings()
                .one_or_none()
            )
            months.append(
                dict(
                    period_start=start,
                    period_end=end,
                    state="OPEN" if latest is None else latest["close_state"],
                    **(
                        {}
                        if latest is None
                        else {
                            key: latest[key]
                            for key in ("close_id", "revision", "semantic_hash")
                        }
                    ),
                )
            )
        provisional = HrLeaveBasisResult.model_construct(
            query=query,
            query_hash=query.semantic_hash,
            checked_at=checked_at,
            expires_at=checked_at + timedelta(seconds=60),
            targets=tuple(targets),
            entitlement=HrLeaveBasisEntitlement.model_validate(entitlement)
            if entitlement is not None
            else None,
            months=tuple(HrLeaveBasisMonth.model_validate(value) for value in months),
        ).model_dump(mode="json", warnings=False)
        provisional["source_hash"] = leave_basis_source_hash(provisional)
        return HrLeaveBasisResult.model_validate(provisional)


def _json(value):
    return json.loads(value) if isinstance(value, str) else value


def _instant(value):
    result = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(result, datetime) or result.tzinfo is None:
        raise ValueError("An aware observation instant is required")
    return result.astimezone(UTC)


def _day(value):
    from datetime import date

    return date.fromisoformat(value) if isinstance(value, str) else value


def _event(row):
    return {
        key: row[key]
        for key in (
            "leave_event_id",
            "event_kind",
            "quantity_minutes",
            "effective_date",
            "semantic_hash",
        )
    }
