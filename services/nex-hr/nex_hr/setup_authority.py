"""Compose current owner authority around existing immutable setup commands."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from nex_runtime import SERVICE_SPECS
from nex_runtime.hr_authority_contracts import (
    HrAttendanceContextQuery,
    HrWorkforceQuery,
)
from nex_runtime.hr_setup_contracts import (
    HR_SETUP_ACTIONS,
    HR_SETUP_MODELS,
    HrSetupResult,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy.exc import SQLAlchemyError

from .attendance_events import AttendanceEventError
from .owner_authority_client import HrOwnerAuthorityError
from .work_authority import HrWorkAuthorityError


class HrSetupError(ValueError):
    def __init__(self, code, detail, status_code=422):
        super().__init__(detail)
        self.code, self.detail, self.status_code = code, detail, status_code


@dataclass
class AuthenticatedHrSetupCommands:
    owner_client: object
    work: object
    events: object
    clock: object = lambda: datetime.now(UTC)

    def execute(self, operation, *, tenant_id, actor_subject_id, payload):
        try:
            if not all(
                isinstance(v, str) and v and v == v.strip()
                for v in (tenant_id, actor_subject_id)
            ):
                raise HrSetupError(
                    "HR_SETUP_ACTOR_REQUIRED",
                    "Authenticated actor context is required",
                    403,
                )
            command = HR_SETUP_MODELS[operation].model_validate(payload)
            action = HR_SETUP_ACTIONS[operation]
            context = self.owner_client.resolve_context(
                tenant_id=tenant_id,
                actor_subject_id=actor_subject_id,
                query=HrAttendanceContextQuery(scope_kind="COMPANY", action=action),
            )
            now = self.clock()
            if (
                now.tzinfo is None
                or context.tenant_id != tenant_id
                or context.actor_subject_id != actor_subject_id
                or context.action != action
                or context.scope_kind != "COMPANY"
                or context.company_id != command.company_id
            ):
                raise HrSetupError(
                    "HR_SETUP_COMPANY_DENIED",
                    "Command is outside current company authority",
                    403,
                )
            auth = context.authorization
            if (
                auth.checked_at > now + timedelta(seconds=5)
                or auth.expires_at <= now
                or auth.expires_at - auth.checked_at > timedelta(seconds=60)
            ):
                raise HrSetupError(
                    "HR_SETUP_AUTHORITY_STALE", "Fresh owner authority is required", 403
                )
            if hasattr(command, "employee_ref"):
                query = HrWorkforceQuery(
                    company_id=command.company_id,
                    scope_kind="COMPANY",
                    action=action,
                    business_date=now.astimezone(
                        ZoneInfo(context.business_timezone)
                    ).date(),
                    employee_ref=command.employee_ref,
                )
                workforce = self.owner_client.resolve_workforce(
                    tenant_id=tenant_id,
                    actor_subject_id=actor_subject_id,
                    query=query,
                    require_complete=False,
                )
                # Setup needs a current point, not full-day attendance coverage.
                point = workforce.observed_until
                point_auth = workforce.authorization
                point_now = self.clock()
                if (
                    point_auth.revision_hash != auth.revision_hash
                    or point != point_auth.checked_at
                    or point > point_now + timedelta(seconds=5)
                    or point <= point_now - timedelta(seconds=60)
                    or point_auth.expires_at <= point_now
                    or point_auth.expires_at - point_auth.checked_at
                    > timedelta(seconds=60)
                    or point.astimezone(ZoneInfo(context.business_timezone)).date()
                    != query.business_date
                    or len(workforce.items) != 1
                    or workforce.items[0].employee_ref != command.employee_ref
                    or not any(
                        interval.interval_start < point == interval.interval_end
                        for interval in workforce.items[0].intervals
                    )
                ):
                    raise HrSetupError(
                        "HR_SETUP_EMPLOYEE_DENIED",
                        "Fresh current employee membership is required",
                        403,
                    )
            value = command.model_dump(mode="json")
            if operation == "HR.WORK_CALENDAR.RELEASE":
                value["days"] = sorted(
                    value["days"], key=lambda day: day["calendar_date"]
                )
            digest = semantic_sha256_hash_ref(
                {
                    "domain": "nex.hr.administrative-setup-command.v1",
                    "tenant_id": tenant_id,
                    "actor_subject_id": actor_subject_id,
                    "operation": operation,
                    "timezone_name": context.business_timezone,
                    "command": value,
                }
            )
            authority_ref = "hr-admin-command:" + digest
            value.update(tenant_id=tenant_id, timezone_name=context.business_timezone)
            if self.clock() >= auth.expires_at:
                raise HrSetupError(
                    "HR_SETUP_AUTHORITY_STALE",
                    "Authority expired before setup commit",
                    403,
                )
            if operation == "HR.WORK_CALENDAR.RELEASE":
                result = self.work.release_calendar(
                    {
                        **value,
                        "approval_proof_ref": authority_ref,
                        "policy_hash": digest,
                    }
                )
                key = "release_id"
            elif operation == "HR.WORK_SCHEDULE.RELEASE":
                result = self.work.release_policy(
                    {**value, "approval_proof_ref": authority_ref}
                )
                key = "policy_id"
            elif operation == "HR.WORK_SCHEDULE.ASSIGN":
                result = self.work.assign_schedule(
                    {**value, "source_approval_ref": authority_ref}
                )
                key = "assignment_id"
            elif operation == "HR.ATTENDANCE_SOURCE.REGISTER":
                if command.caller_service_id not in SERVICE_SPECS:
                    raise HrSetupError(
                        "HR_SETUP_SOURCE_CALLER_INVALID",
                        "Source must name a registered owner service",
                    )
                result = self.events.register_source(
                    {**value, "authority_ref": authority_ref}
                )
                key = "source_id"
            elif operation == "HR.ATTENDANCE_SOURCE.MAP_IDENTITY":
                result = self.events.map_identity(
                    {**value, "authority_ref": authority_ref}
                )
                key = "mapping_id"
            else:
                source = self.events.store.get_source(tenant_id, str(command.source_id))
                if source is None or source["company_id"] != str(command.company_id):
                    raise HrSetupError(
                        "HR_SETUP_SOURCE_DENIED",
                        "Source is outside current company authority",
                        403,
                    )
                event = {
                    k: v
                    for k, v in value.items()
                    if k not in {"operation_id", "company_id", "timezone_name"}
                }
                result = self.events.ingest(event, caller_service_id="nex-ae-api")
                key = (
                    "quarantine_id"
                    if result["admission_state"] == "QUARANTINED"
                    else "event_id"
                )
            return HrSetupResult(
                schema_version="hr.setup-command-result.v1",
                tenant_id=tenant_id,
                company_id=command.company_id,
                actor_subject_id=actor_subject_id,
                operation_id=command.operation_id,
                canonical_operation_id=operation,
                entity_id=result[key],
                semantic_hash=result.get("semantic_hash", result.get("payload_digest")),
                command_hash=digest,
                authority_revision_hash=auth.revision_hash,
                admission_state="QUARANTINED" if key == "quarantine_id" else "APPLIED",
                replayed=result.get("replayed", False),
            ).model_dump(mode="json")
        except (HrSetupError, HrWorkAuthorityError, AttendanceEventError):
            raise
        except HrOwnerAuthorityError as exc:
            raise HrSetupError(
                exc.code,
                "Current owner authority denied or unavailable",
                exc.status_code,
            ) from exc
        except SQLAlchemyError as exc:
            raise HrSetupError(
                "HR_SETUP_UNAVAILABLE", "HR setup persistence is unavailable", 503
            ) from exc
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise HrSetupError(
                "HR_SETUP_COMMAND_INVALID", "Typed HR setup command is invalid"
            ) from exc
