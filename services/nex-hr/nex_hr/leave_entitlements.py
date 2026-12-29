from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from nex_runtime.hr_authority_contracts import (
    HrAttendanceContextQuery,
    HrWorkforceQuery,
)
from nex_runtime.hr_entitlement_contracts import (
    ENTITLEMENT_ACTIONS,
    ENTITLEMENT_SCHEMA,
    HrEntitlementCommand,
    HrEntitlementResult,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .approval_effects import (
    HR_APPROVAL_EFFECT_RECEIPT,
    LEAVE_CLASSES,
    ApprovalEffectError,
    _choice,
    _date,
    _identity,
    _leave_event,
)
from .leave_ledger import (
    insert_leave_event,
    ledger_rows,
    lock_scope,
    period_events,
    period_key,
    proven_balance,
    require_conservation,
)
from .owner_authority_client import HrOwnerAuthorityError


@dataclass
class ManualHrEntitlementAuthoritySource:
    owner_client: object

    def resolve(self, *, tenant, actor, action, command, now):
        context = self.owner_client.resolve_context(
            tenant_id=tenant,
            actor_subject_id=actor,
            query=HrAttendanceContextQuery(scope_kind="COMPANY", action=action),
        )
        auth = context.authorization
        if (
            context.tenant_id != tenant
            or context.actor_subject_id != actor
            or context.company_id != command.company_id
            or context.action != action
            or context.scope_kind != "COMPANY"
            or auth.checked_at > now + timedelta(seconds=5)
            or auth.expires_at <= now
            or auth.expires_at - auth.checked_at > timedelta(seconds=60)
        ):
            raise ApprovalEffectError(
                "HR_ENTITLEMENT_AUTHORITY_UNPROVEN",
                "Fresh current company authority is required",
                403,
            )
        local_day = now.astimezone(ZoneInfo(context.business_timezone)).date()
        query = HrWorkforceQuery(
            company_id=command.company_id,
            scope_kind="COMPANY",
            action=action,
            business_date=local_day,
            employee_ref=command.employee_ref,
        )
        value = self.owner_client.resolve_workforce(
            tenant_id=tenant,
            actor_subject_id=actor,
            query=query,
            require_complete=False,
        )
        point = value.observed_until
        if value.authorization.revision_hash != auth.revision_hash:
            raise ApprovalEffectError(
                "HR_ENTITLEMENT_AUTHORITY_CHANGED",
                "OA authority changed during source resolution",
                409,
            )
        # ISSUE/ADJUST require a current employee point, not full-day attendance.
        if (
            value.tenant_id != tenant
            or value.actor_subject_id != actor
            or value.company_id != command.company_id
            or value.action != action
            or value.scope_kind != "COMPANY"
            or value.business_timezone != context.business_timezone
            or len(value.items) != 1
            or value.items[0].employee_ref != command.employee_ref
            or point != value.authorization.checked_at
            or point.astimezone(ZoneInfo(context.business_timezone)).date() != local_day
            or value.authorization.checked_at > now + timedelta(seconds=5)
            or value.authorization.expires_at <= now
            or value.authorization.expires_at - value.authorization.checked_at
            > timedelta(seconds=60)
            or not now - timedelta(seconds=60) < point <= now + timedelta(seconds=5)
            or not any(
                item.interval_start < point == item.interval_end
                for item in value.items[0].intervals
            )
        ):
            raise ApprovalEffectError(
                "HR_ENTITLEMENT_AUTHORITY_UNPROVEN",
                "Fresh current employee/company point authority is required",
                409,
            )
        result = value.model_dump(mode="json")
        result["current_context_authority"] = context.model_dump(mode="json")
        if command.effective_date < local_day:
            historical = self.owner_client.resolve_workforce(
                tenant_id=tenant,
                actor_subject_id=actor,
                query=query.model_copy(
                    update={"business_date": command.effective_date}
                ),
                require_complete=True,
            )
            if (
                historical.authorization.revision_hash
                != value.authorization.revision_hash
            ):
                raise ApprovalEffectError(
                    "HR_ENTITLEMENT_AUTHORITY_CHANGED",
                    "OA authority changed during source resolution",
                    409,
                )
            result["effective_date_authority"] = historical.model_dump(mode="json")
        return result


@dataclass
class HrLeaveEntitlementService:
    store: object
    authority_source: ManualHrEntitlementAuthoritySource
    clock: object = lambda: datetime.now(UTC)

    def execute(self, operation, *, tenant_id, actor_subject_id, payload):
        try:
            command = HrEntitlementCommand.model_validate(payload)
            expected = {"ISSUE": "OPENING_BALANCE", "ADJUST": "CORRECTION"}
            if operation not in expected or command.source_kind != expected[operation]:
                raise ApprovalEffectError(
                    "HR_ENTITLEMENT_OPERATION_INVALID",
                    "Source kind differs from operation",
                    422,
                )
            tenant = _identity(tenant_id, "tenant_id")
            actor = _identity(actor_subject_id, "actor_subject_id")
            now = self.clock()
            if not isinstance(now, datetime) or now.tzinfo is None:
                raise ApprovalEffectError(
                    "HR_ENTITLEMENT_CLOCK_INVALID",
                    "Aware HR clock is required",
                    503,
                )
            now = now.astimezone(UTC)
            workforce = self.authority_source.resolve(
                tenant=tenant,
                actor=actor,
                action=ENTITLEMENT_ACTIONS[operation],
                command=command,
                now=now,
            )
            return self._commit(tenant, actor, operation, command, workforce, now)
        except HrOwnerAuthorityError as exc:
            raise ApprovalEffectError(
                exc.code,
                "Current owner authority was denied or unavailable",
                exc.status_code,
            ) from exc
        except ApprovalEffectError:
            raise
        except ValueError as exc:
            raise ApprovalEffectError(
                "HR_ENTITLEMENT_COMMAND_INVALID",
                "Typed entitlement command is invalid",
                422,
            ) from exc

    def _commit(self, tenant, actor, operation, command, workforce, now):
        scope = {
            "tenant_id": tenant,
            "company_id": str(command.company_id),
            "employee_ref": command.employee_ref,
        }
        semantics = {
            "domain": "nex.hr.entitlement-command.v1",
            "tenant_id": tenant,
            "actor_subject_id": actor,
            "operation": operation,
            "command": command.model_dump(mode="json"),
        }
        semantic_hash = semantic_sha256_hash_ref(semantics)
        operation_id = uuid5(
            NAMESPACE_URL, f"nex:hr:entitlement:{tenant}:{command.command_id}"
        )
        table = HR_APPROVAL_EFFECT_RECEIPT
        try:
            with self.store._sessions.begin() as session:
                lock_scope(session, scope, command.leave_class)
                decision_time = self.clock()
                expiry = datetime.fromisoformat(
                    workforce["authorization"]["expires_at"]
                )
                if decision_time.tzinfo is None or decision_time >= expiry:
                    raise ApprovalEffectError(
                        "HR_ENTITLEMENT_AUTHORITY_STALE",
                        "Current authority expired while waiting for the ledger lock",
                        403,
                    )
                now = decision_time.astimezone(UTC)
                existing = (
                    session.execute(
                        select(table).where(
                            table.c.tenant_id == tenant,
                            table.c.operation_id == str(operation_id),
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if existing is not None:
                    if (
                        existing["source_schema_version"] != ENTITLEMENT_SCHEMA
                        or existing["effect_semantic_hash"] != semantic_hash
                    ):
                        raise ApprovalEffectError(
                            "HR_ENTITLEMENT_REPLAY_CONFLICT",
                            "Command identity or requester differs",
                            409,
                        )
                    return _result(existing, command, True)
                rows = ledger_rows(session, scope, command.leave_class)
                period = (command.period_start, command.period_end)
                self._require_prior(operation, command, rows, period)
                authority = {
                    "schema_version": ENTITLEMENT_SCHEMA,
                    "issuer_service": "nex-hr",
                    "decision_kind": "MANUAL_HR_OWNER_DECISION",
                    **semantics,
                    "workforce_authority": workforce,
                    "decided_at": now.isoformat(),
                    "command_semantic_hash": semantic_hash,
                }
                receipt = {
                    **scope,
                    "effect_receipt_id": str(uuid5(operation_id, "receipt")),
                    "operation_id": str(operation_id),
                    "canonical_operation_id": "HR.LEAVE_ENTITLEMENT." + operation,
                    "approval_case_ref": f"hr:entitlement-decision:{operation_id}",
                    "approval_revision": 1,
                    "decision": "APPROVED",
                    "approver_ref": actor,
                    "decided_at": now,
                    "authority_hash": semantic_sha256_hash_ref(authority),
                    "effect_semantic_hash": semantic_hash,
                    "materialized_at": now,
                    "source_schema_version": ENTITLEMENT_SCHEMA,
                    "effect_id": str(uuid5(operation_id, "leave-event")),
                    "authority_receipt_json": authority,
                    "leave_class": command.leave_class,
                    "entitlement_period_start": command.period_start,
                    "entitlement_period_end": command.period_end,
                    "entitlement_source_reference": command.source_reference,
                    "entitlement_source_revision": command.source_revision,
                }
                event = _leave_event(
                    {
                        "event_kind": "CREDIT" if operation == "ISSUE" else "ADJUST",
                        "adjustment_direction": "DEBIT"
                        if command.quantity_minutes < 0
                        else "CREDIT",
                        "quantity_minutes": abs(command.quantity_minutes),
                        "effective_date": command.effective_date,
                        "leave_class": command.leave_class,
                        "prior_event_ref": str(command.prior_event_id)
                        if command.prior_event_id
                        else None,
                    },
                    receipt,
                )
                event["leave_event_id"] = receipt["effect_id"]
                require_conservation(
                    [*period_events(rows, period), event], command.leave_class
                )
                self.store._insert_receipt(session, receipt)
                insert_leave_event(session, event)
                return _result(receipt, command, False)
        except ApprovalEffectError:
            raise
        except IntegrityError as exc:
            raise ApprovalEffectError(
                "HR_ENTITLEMENT_CONFLICT",
                "Source or opening identity already exists",
                409,
            ) from exc
        except SQLAlchemyError as exc:
            raise ApprovalEffectError(
                "HR_ENTITLEMENT_UNAVAILABLE",
                "Entitlement persistence is unavailable",
                503,
            ) from exc

    @staticmethod
    def _require_prior(operation, command, rows, period):
        proven = [
            row for row in rows if row["source_schema_version"] == ENTITLEMENT_SCHEMA
        ]
        if operation == "ISSUE":
            if any(
                row["event_kind"] == "CREDIT"
                and period_key(row)[0] <= period[1]
                and period[0] <= period_key(row)[1]
                for row in proven
            ):
                raise ApprovalEffectError(
                    "HR_ENTITLEMENT_PERIOD_CONFLICT",
                    "Opening entitlement periods overlap",
                    409,
                )
        else:
            prior = next(
                (
                    row
                    for row in proven
                    if row["leave_event_id"] == str(command.prior_event_id)
                ),
                None,
            )
            if (
                prior is None
                or period_key(prior) != period
                or _date(prior["effective_date"], "effective_date")
                > command.effective_date
            ):
                raise ApprovalEffectError(
                    "HR_ENTITLEMENT_PRIOR_UNPROVEN",
                    "Matching prior authoritative event is required",
                    409,
                )

    def get_balance(self, *, tenant_id, company_id, employee_ref, leave_class):
        leave_class = _choice(leave_class, "leave_class", LEAVE_CLASSES)
        scope = {
            "tenant_id": _identity(tenant_id, "tenant_id"),
            "company_id": _identity(company_id, "company_id"),
            "employee_ref": _identity(employee_ref, "employee_ref"),
        }
        try:
            with self.store._sessions() as session:
                rows = ledger_rows(session, scope, leave_class)
            return proven_balance(rows, self.clock, leave_class)
        except SQLAlchemyError as exc:
            raise ApprovalEffectError(
                "HR_ENTITLEMENT_UNAVAILABLE",
                "Entitlement balance is unavailable",
                503,
            ) from exc
        except (KeyError, TypeError, ValueError) as exc:
            raise ApprovalEffectError(
                "HR_ENTITLEMENT_SOURCE_INVALID",
                "Stored entitlement authority is invalid",
                503,
            ) from exc


def _result(receipt, command, replayed):
    return HrEntitlementResult(
        tenant_id=receipt["tenant_id"],
        company_id=receipt["company_id"],
        employee_ref=receipt["employee_ref"],
        command_id=command.command_id,
        canonical_operation_id=receipt["canonical_operation_id"],
        effect_receipt_id=receipt["effect_receipt_id"],
        leave_event_id=receipt["effect_id"],
        effect_semantic_hash=receipt["effect_semantic_hash"],
        replayed=replayed,
    ).model_dump(mode="json")
