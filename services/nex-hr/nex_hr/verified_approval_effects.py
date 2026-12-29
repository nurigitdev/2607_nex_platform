from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

from nex_runtime.hr_effect_contracts import (
    HrEffectAck,
    HrEffectDelivery,
    HrEffectSource,
)
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .approval_effects import (
    ApprovalEffectError,
    _exception,
    _leave_event,
)
from .effect_sources import decode_effect_source
from .leave_ledger import (
    insert_leave_event,
    ledger_rows,
    lock_scope,
    period_events,
    resolve_period,
)
from .leave_ledger import require_conservation as _require_conservation
from .owner_authority_client import HrOwnerAuthorityError
from .work_authority import HrWorkAuthorityError, _assignment_semantics


@dataclass
class VerifiedHrApprovalEffectService:
    authority_source: object
    store: object
    schedule_store: object
    clock: object = lambda: datetime.now(UTC)

    def apply(self, payload):
        try:
            delivery = HrEffectDelivery.model_validate(payload)
            source = self.authority_source.resolve_effect(delivery)
            source = decode_effect_source(source)
            if source.delivery != delivery:
                raise ApprovalEffectError(
                    "HR_EFFECT_SOURCE_MISMATCH", "EOS event source differs", 409
                )
            return self.store.apply_verified(
                source, self.schedule_store, self.clock()
            ).model_dump(mode="json")
        except HrOwnerAuthorityError as exc:
            raise ApprovalEffectError(
                exc.code,
                "EOS effect authority was denied or unavailable",
                exc.status_code,
            ) from exc
        except HrWorkAuthorityError as exc:
            raise ApprovalEffectError(
                exc.code, "HR schedule effect authority was rejected", exc.status_code
            ) from exc
        except ApprovalEffectError:
            raise
        except ValueError as exc:
            raise ApprovalEffectError(
                "HR_EFFECT_DELIVERY_INVALID", "Typed effect delivery is invalid", 422
            ) from exc


def apply_verified_source(store, source: HrEffectSource, schedule_store, now):
    from nex_runtime.hr_leave_cancellation_contracts import HrLeaveCancellationSource

    if isinstance(source, HrLeaveCancellationSource):
        from .leave_cancellation import apply_cancellation

        return apply_cancellation(store, source, now)
    authority = source.authority
    delivery = source.delivery
    effect = authority.effect
    effect_id = str(authority.effect_id)
    scope = {
        "tenant_id": authority.tenant_id,
        "company_id": str(authority.company_id),
        "employee_ref": authority.employee_ref,
    }
    try:
        with store._sessions.begin() as session:
            if effect.kind == "LEAVE":
                from .attendance_transactions import lock_months
                from .leave_cancellation import require_open_months

                months = sorted(
                    {
                        effect.reserve_from.replace(day=1),
                        effect.effective_date.replace(day=1),
                    }
                )
                lock_months(session, scope, months)
            lock_scope(
                session,
                scope,
                getattr(effect, "leave_class", effect.kind),
                configure=effect.kind != "LEAVE",
            )
            existing = (
                session.execute(
                    text(
                        "SELECT * FROM hr_approval_effect_receipt WHERE tenant_id=:tenant_id AND effect_id=:effect_id"
                    ),
                    {"tenant_id": authority.tenant_id, "effect_id": effect_id},
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                if (
                    existing["effect_semantic_hash"] != authority.effect_semantic_hash
                    or existing["event_id"] != str(delivery.event_id)
                    or existing["event_payload_hash"] != delivery.event_payload_hash
                ):
                    raise ApprovalEffectError(
                        "HR_EFFECT_REPLAY_CONFLICT",
                        "Effect delivery identity differs",
                        409,
                    )
                return _ack(source, existing["effect_receipt_id"])
            receipt = {
                **scope,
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
                "source_schema_version": authority.schema_version,
                "effect_id": effect_id,
                "event_id": str(delivery.event_id),
                "event_payload_hash": delivery.event_payload_hash,
                "authority_receipt_json": authority.model_dump(mode="json"),
            }
            if effect.kind == "LEAVE":
                require_open_months(session, scope, months)
                events = []
                for kind, day in (
                    ("RESERVE", effect.reserve_from),
                    ("USE", effect.effective_date),
                ):
                    event = _leave_event(
                        {
                            "event_kind": kind,
                            "leave_class": effect.leave_class,
                            "quantity_minutes": effect.quantity_minutes,
                            "effective_date": day,
                        },
                        receipt,
                    )
                    event["leave_event_id"] = str(uuid5(authority.effect_id, kind))
                    events.append(event)
                rows = ledger_rows(session, scope, effect.leave_class)
                period = resolve_period(rows, effect.effective_date)
                receipt.update(
                    leave_class=effect.leave_class,
                    entitlement_period_start=period[0],
                    entitlement_period_end=period[1],
                )
                _require_conservation(
                    [*period_events(rows, period), *events],
                    effect.leave_class,
                )
                store._insert_receipt(session, receipt)
                for event in events:
                    insert_leave_event(session, event)
            elif effect.kind == "EXCEPTION":
                event = _exception(effect.model_dump(exclude={"kind"}), receipt)
                event["exception_id"] = str(uuid5(authority.effect_id, "EXCEPTION"))
                store._insert_receipt(session, receipt)
                session.execute(
                    text("""INSERT INTO hr_attendance_exception
                (exception_id,effect_receipt_id,tenant_id,company_id,employee_ref,exception_kind,effective_from,effective_until,recognized_minutes,approval_proof_ref,semantic_hash,recorded_at)
                VALUES (:exception_id,:effect_receipt_id,:tenant_id,:company_id,:employee_ref,:exception_kind,:effective_from,:effective_until,:recognized_minutes,:approval_proof_ref,:semantic_hash,:recorded_at)"""),
                    event,
                )
            else:
                assignment = _assignment_semantics(
                    {
                        **scope,
                        **effect.model_dump(exclude={"kind"}),
                        "operation_id": effect_id,
                        "source_approval_ref": str(authority.case_id),
                    }
                )
                assignment["assignment_id"] = str(
                    uuid5(authority.effect_id, "SCHEDULE")
                )
                schedule_store.put_assignment_in_session(session, assignment)
                store._insert_receipt(session, receipt)
            return _ack(source, receipt["effect_receipt_id"])
    except (ApprovalEffectError, HrWorkAuthorityError):
        raise
    except IntegrityError as exc:
        raise ApprovalEffectError(
            "HR_EFFECT_PERSISTENCE_CONFLICT", "Effect binding conflicts", 409
        ) from exc
    except SQLAlchemyError as exc:
        raise ApprovalEffectError(
            "HR_EFFECT_PERSISTENCE_UNAVAILABLE",
            "Effect persistence is unavailable",
            503,
        ) from exc


def _ack(source, receipt_id):
    return HrEffectAck(
        event_id=source.delivery.event_id,
        event_payload_hash=source.delivery.event_payload_hash,
        effect_id=source.authority.effect_id,
        effect_semantic_hash=source.authority.effect_semantic_hash,
        effect_receipt_id=receipt_id,
    )
