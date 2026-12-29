"""Read-only receipt/frozen-month facts; no recovery grant or ledger mutation."""

from calendar import monthrange
from datetime import UTC, datetime, timedelta

from nex_runtime.hr_effect_contracts import HrEffectDelivery
from nex_runtime.hr_leave_basis_contracts import HrLeaveBasisMonth
from nex_runtime.hr_leave_cancellation_contracts import HrLeaveCancellationSource
from nex_runtime.hr_leave_cancellation_entry_contracts import (
    HrCancellationEffectInspection,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import bindparam, text
from sqlalchemy.exc import SQLAlchemyError

from .approval_effects import ApprovalEffectError
from .effect_sources import decode_effect_source
from .leave_cancellation import require_originals, validate_stored


class HrCancellationInspectionSource:
    def __init__(self, sessions, authority_source, *, clock=lambda: datetime.now(UTC)):
        self._sessions, self._authority_source, self._clock = (
            sessions,
            authority_source,
            clock,
        )

    def inspect(self, payload):
        delivery = HrEffectDelivery.model_validate(payload)
        source = decode_effect_source(self._authority_source.resolve_effect(delivery))
        if (
            not isinstance(source, HrLeaveCancellationSource)
            or source.delivery != delivery
        ):
            raise ApprovalEffectError(
                "HR_CANCELLATION_INSPECTION_DENIED",
                "Cancellation owner source differs",
                409,
            )
        authority = source.authority
        scope = {"tenant": authority.tenant_id, "company": str(authority.company_id)}
        try:
            with self._sessions() as session:
                if session.get_bind().dialect.name == "postgresql":
                    session.connection(
                        execution_options={
                            "isolation_level": "REPEATABLE READ",
                            "postgresql_readonly": True,
                        }
                    )
                    session.execute(text("SET LOCAL statement_timeout = '3000ms'"))
                at = self._clock()
                stored = (
                    session.execute(
                        text(
                            "SELECT * FROM hr_approval_effect_receipt WHERE tenant_id=:tenant AND effect_id=:id"
                        ),
                        {**scope, "id": str(authority.effect_id)},
                    )
                    .mappings()
                    .one_or_none()
                )
                if stored is not None and (
                    validate_stored(session, stored) != authority
                    or stored["event_id"] != str(delivery.event_id)
                    or stored["event_payload_hash"] != delivery.event_payload_hash
                ):
                    raise ValueError("Applied HR cancellation differs")
                ids = [str(item.original.effect_id) for item in authority.targets]
                original_ids = session.scalars(
                    text(
                        "SELECT effect_id FROM hr_approval_effect_receipt WHERE tenant_id=:tenant AND effect_id IN :ids"
                    ).bindparams(bindparam("ids", expanding=True)),
                    {**scope, "ids": ids},
                ).all()
                original_state = (
                    "APPLIED" if len(original_ids) == len(ids) else "PENDING"
                )
                if original_state == "APPLIED":
                    require_originals(session, authority, at)
                months = []
                for start in sorted(
                    {
                        day.replace(day=1)
                        for item in authority.targets
                        for day in (
                            item.release_effective_date,
                            item.use_reversal_effective_date,
                        )
                    }
                ):
                    end = start.replace(day=monthrange(start.year, start.month)[1])
                    args = {**scope, "start": start, "end": end}
                    if (
                        session.scalar(
                            text("""SELECT 1 FROM hr_attendance_period_close WHERE tenant_id=:tenant AND company_id=:company
                        AND period_start<=:end AND period_end>=:start AND (period_start<>:start OR period_end<>:end) LIMIT 1"""),
                            args,
                        )
                        is not None
                    ):
                        raise ValueError("Non-calendar close overlap")
                    latest = (
                        session.execute(
                            text("""SELECT close_id,close_state,revision,semantic_hash FROM hr_attendance_period_close
                        WHERE tenant_id=:tenant AND company_id=:company AND period_start=:start AND period_end=:end ORDER BY revision DESC LIMIT 1"""),
                            args,
                        )
                        .mappings()
                        .one_or_none()
                    )
                    months.append(
                        {
                            "period_start": start,
                            "period_end": end,
                            "state": "OPEN"
                            if latest is None
                            else latest["close_state"],
                            **(
                                {}
                                if latest is None
                                else {
                                    key: latest[key]
                                    for key in ("close_id", "revision", "semantic_hash")
                                }
                            ),
                        }
                    )
                body = HrCancellationEffectInspection.model_construct(
                    delivery=delivery,
                    application_state="PENDING" if stored is None else "APPLIED",
                    effect_receipt_id=None
                    if stored is None
                    else stored["effect_receipt_id"],
                    original_application_state=original_state,
                    months=tuple(HrLeaveBasisMonth.model_validate(m) for m in months),
                    retry_ready=stored is not None
                    or (
                        original_state == "APPLIED"
                        and not any(m["state"] == "CLOSED" for m in months)
                    ),
                    checked_at=at,
                    expires_at=at + timedelta(seconds=60),
                ).model_dump(mode="json", warnings=False)
                body["source_hash"] = semantic_sha256_hash_ref(
                    {
                        "domain": "hr.leave-cancellation-effect-inspection.v1",
                        "inspection": body,
                    }
                )
                result = HrCancellationEffectInspection.model_validate(body)
                if not at <= self._clock() < result.expires_at:
                    raise ValueError("Inspection expired")
                session.rollback()
                return result
        except ApprovalEffectError:
            raise
        except SQLAlchemyError as exc:
            raise ApprovalEffectError(
                "HR_CANCELLATION_INSPECTION_UNAVAILABLE",
                "HR inspection is unavailable",
                503,
            ) from exc
        except (KeyError, ValueError, TypeError) as exc:
            raise ApprovalEffectError(
                "HR_CANCELLATION_INSPECTION_INVALID",
                "HR inspection facts are invalid",
                409,
            ) from exc
