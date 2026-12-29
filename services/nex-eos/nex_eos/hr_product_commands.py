"""Existing EOS catalog/workforce handlers and EOS-only HR day transport."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

import httpx
from nex_runtime.hr_authority_contracts import (
    HrAttendanceContextQuery,
    HrWorkforceQuery,
)
from nex_runtime.hr_effect_contracts import HR_EFFECT_HANDLER
from nex_runtime.hr_setup_contracts import (
    HR_CATALOG_SCOPE,
    HR_DAY_RECONCILE_SCOPE,
    HrCatalogDefinition,
    HrCatalogTransition,
    HrDayReconcile,
    HrDayReconciliationResult,
)

from .electronic_approval_catalog import (
    EosElectronicApprovalCatalogError,
    _definition_payload,
    candidate_definition_input,
    catalog_transition_is_replay,
)
from .electronic_approval_inventory import ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY
from .hr_approval_effects import require_effect_template


class HrProductCommandError(ValueError):
    def __init__(self, code, detail, status_code=422):
        super().__init__(detail)
        self.code, self.detail, self.status_code = code, detail, status_code


@dataclass
class EosHrProductCommands:
    workforce: object
    catalog: object
    policies: object
    hr_base_url: str
    service_token: str = field(repr=False)
    transport: object = field(default=None, repr=False)
    clock: object = lambda: datetime.now(UTC)

    def _context(self, tenant, actor, company):
        context = self.workforce.resolve_context(
            tenant_id=tenant,
            actor_subject_id=actor,
            query=HrAttendanceContextQuery(
                scope_kind="COMPANY", action=HR_CATALOG_SCOPE
            ),
        )
        if context["company_id"] != str(company):
            raise HrProductCommandError(
                "HR_CATALOG_COMPANY_DENIED", "Current company authority differs", 403
            )
        return context

    def _policy(self, tenant, policy_id, operation, at):
        value = self.policies.get_policy(
            tenant_id=tenant, approval_policy_id=str(policy_id)
        )
        if (
            value is None
            or value["status"] != "ACTIVE"
            or value["approval_domain"] != "BUSINESS_FORMAL"
            or not value["stages"]
            or value["selector"]["project_id"] is not None
            or value["selector"]["account_id"] is not None
            or value["selector"]["transaction_type"]
            not in (None, "DOCUMENT_SIGNOFF", operation)
            or datetime.fromisoformat(value["effective_from"].replace("Z", "+00:00"))
            > at
            or (
                value["effective_until"] is not None
                and datetime.fromisoformat(
                    value["effective_until"].replace("Z", "+00:00")
                )
                <= at
            )
        ):
            raise HrProductCommandError(
                "HR_CATALOG_POLICY_DENIED",
                "A current Tenant HR BUSINESS_FORMAL policy is required",
                409,
            )

    def publish(self, *, tenant_id, actor_subject_id, payload):
        command = HrCatalogDefinition.model_validate(payload)
        self._context(tenant_id, actor_subject_id, command.company_id)
        self._policy(
            tenant_id,
            command.approval_policy_ref,
            command.document_type_code,
            self.clock(),
        )
        inventory = next(
            item
            for item in ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY
            if item.document_type_code == command.document_type_code
        )
        value = replace(
            candidate_definition_input(
                inventory,
                tenant_id=tenant_id,
                catalog_version=command.catalog_version,
                actor_subject_id=actor_subject_id,
            ),
            definition_id=str(command.definition_id),
            definition_version=command.definition_version,
            template_definition=command.template_definition,
            renderer_compatibility_version=command.renderer_compatibility_version,
            handler_key=HR_EFFECT_HANDLER,
            oa_action="hr:document:submit",
            approval_policy_ref=str(command.approval_policy_ref),
            activation_blockers=(),
        )
        require_effect_template(_definition_payload(value))
        result = self.catalog.append_definition(value)
        if result["definition_id"] != str(command.definition_id):
            raise HrProductCommandError(
                "HR_CATALOG_IDENTITY_CONFLICT",
                "Definition version belongs to another identity",
                409,
            )
        return {
            **result,
            "company_id": str(command.company_id),
            "actor_subject_id": actor_subject_id,
            "canonical_operation_id": "HR.DOCUMENT_DEFINITION.PUBLISH",
        }

    def transition(self, definition_id, *, tenant_id, actor_subject_id, payload):
        return self._transition(definition_id, tenant_id=tenant_id, actor_subject_id=actor_subject_id, payload=payload)

    def transition_cancellation(self, definition_id, *, tenant_id, actor_subject_id, payload):
        return self._transition(definition_id, tenant_id=tenant_id, actor_subject_id=actor_subject_id, payload=payload, cancellation=True)

    def publish_cancellation(self, *, tenant_id, actor_subject_id, payload):
        from nex_runtime.hr_leave_cancellation_contracts import (
            CANCELLATION_HANDLER,
            CANCELLATION_OPERATION,
            CANCELLATION_SCOPE,
        )
        from nex_runtime.hr_leave_cancellation_entry_contracts import (
            HrCancellationCatalogDefinition,
        )

        from .electronic_approval_inventory import (
            GOVERNED_ELECTRONIC_APPROVAL_EXTENSIONS,
        )
        command = HrCancellationCatalogDefinition.model_validate(payload)
        self._context(tenant_id, actor_subject_id, command.company_id)
        self._policy(tenant_id, command.approval_policy_ref, CANCELLATION_OPERATION, self.clock())
        value = replace(candidate_definition_input(next(item for item in GOVERNED_ELECTRONIC_APPROVAL_EXTENSIONS if item.document_type_code == CANCELLATION_OPERATION),
            tenant_id=tenant_id, catalog_version=command.catalog_version, actor_subject_id=actor_subject_id),
            definition_id=str(command.definition_id), definition_version=command.definition_version,
            template_definition=command.template_definition, renderer_compatibility_version=command.renderer_compatibility_version,
            handler_key=CANCELLATION_HANDLER, oa_action=CANCELLATION_SCOPE, approval_policy_ref=str(command.approval_policy_ref), activation_blockers=())
        result = self.catalog.append_definition(value)
        if result["definition_id"] != str(command.definition_id):
            raise HrProductCommandError("HR_CATALOG_IDENTITY_CONFLICT", "Definition version belongs to another identity", 409)
        return {**result, "company_id": str(command.company_id), "actor_subject_id": actor_subject_id, "canonical_operation_id": "HR.LEAVE_CANCELLATION_DEFINITION.PUBLISH"}

    def _transition(self, definition_id, *, tenant_id, actor_subject_id, payload, cancellation=False):
        command = HrCatalogTransition.model_validate(payload)
        self._context(tenant_id, actor_subject_id, command.company_id)
        value = self.catalog.get_definition(
            tenant_id=tenant_id, definition_id=str(definition_id)
        )
        if value is None:
            raise HrProductCommandError(
                "HR_CATALOG_DEFINITION_NOT_FOUND",
                "Definition is outside Tenant authority",
                404,
            )
        from nex_runtime.hr_leave_cancellation_contracts import CANCELLATION_HANDLER
        if value["handler_key"] != (CANCELLATION_HANDLER if cancellation else HR_EFFECT_HANDLER):
            raise HrProductCommandError(
                "HR_CATALOG_HANDLER_DENIED",
                "Only admitted typed HR definitions are managed here",
                403,
            )
        if cancellation:
            from .hr_leave_cancellation import require_cancellation_definition
            if value["activation"]["state"] in {"ADMITTED_INACTIVE", "ACTIVE"}:
                require_cancellation_definition(self.catalog._session_factory, tenant_id, str(definition_id))
        else:
            require_effect_template(value)
        self._policy(
            tenant_id,
            value["approval_policy_ref"],
            value["document_type_code"],
            command.effective_from or self.clock(),
        )
        kwargs = dict(
            tenant_id=tenant_id,
            definition_id=str(definition_id),
            expected_version=command.expected_version,
            target_state=command.target_state,
            actor_subject_id=actor_subject_id,
            remaining_blockers=(),
            effective_from=command.effective_from,
            effective_until=command.effective_until,
        )
        replayed = self._same_transition(value, command, actor_subject_id)
        if not replayed:
            try:
                value = self.catalog.transition(**kwargs)
            except EosElectronicApprovalCatalogError:
                latest = self.catalog.get_definition(
                    tenant_id=tenant_id, definition_id=str(definition_id)
                )
                if latest is None or not self._same_transition(
                    latest, command, actor_subject_id
                ):
                    raise
                value, replayed = latest, True
        return {
            **value,
            "company_id": str(command.company_id),
            "actor_subject_id": actor_subject_id,
            "canonical_operation_id": "HR.LEAVE_CANCELLATION_DEFINITION.TRANSITION" if cancellation else "HR.DOCUMENT_DEFINITION.TRANSITION",
            "replayed": replayed,
        }

    @staticmethod
    def _same_transition(value, command, actor):
        return catalog_transition_is_replay(value, command, actor)

    def reconcile(self, *, tenant_id, actor_subject_id, payload):
        command = HrDayReconcile.model_validate(payload)
        self.workforce.resolve_workforce(
            tenant_id=tenant_id,
            actor_subject_id=actor_subject_id,
            query=HrWorkforceQuery(
                company_id=command.company_id,
                scope_kind="COMPANY",
                action=HR_DAY_RECONCILE_SCOPE,
                employee_ref=command.employee_ref,
                business_date=command.business_date,
            ),
        )
        if not self.service_token.strip() or not self.hr_base_url.strip():
            raise HrProductCommandError(
                "HR_DAY_OWNER_UNAVAILABLE",
                "Signed HR dependency is not configured",
                503,
            )
        try:
            with httpx.Client(
                transport=self.transport, timeout=30, follow_redirects=False
            ) as client:
                response = client.post(
                    self.hr_base_url.rstrip("/")
                    + "/internal/v1/attendance-days:reconcile",
                    json=command.model_dump(mode="json"),
                    headers={
                        "Authorization": "Bearer " + self.service_token,
                        "X-NeX-Tenant-Id": tenant_id,
                        "X-NeX-Subject-Id": actor_subject_id,
                        "Cache-Control": "no-store",
                    },
                )
            body = response.json()
        except httpx.HTTPError as exc:
            raise HrProductCommandError(
                "HR_DAY_OWNER_UNAVAILABLE", "HR reconciliation is unavailable", 503
            ) from exc
        except ValueError as exc:
            raise HrProductCommandError(
                "HR_DAY_OWNER_RESPONSE_INVALID", "HR response is not JSON", 502
            ) from exc
        if not isinstance(body, dict):
            raise HrProductCommandError(
                "HR_DAY_OWNER_RESPONSE_INVALID", "HR response is malformed", 502
            )
        if response.status_code != 200:
            raise HrProductCommandError(
                "HR_DAY_OWNER_DENIED",
                "HR reconciliation denied or unavailable",
                response.status_code
                if response.status_code in {403, 404, 409, 422, 503}
                else 502,
            )
        if (
            body.get("tenant_id") != tenant_id
            or body.get("company_id") != str(command.company_id)
            or body.get("employee_ref") != command.employee_ref
            or body.get("business_date") != command.business_date.isoformat()
        ):
            raise HrProductCommandError(
                "HR_DAY_OWNER_RESPONSE_INVALID", "HR response is not request-bound", 502
            )
        try:
            return HrDayReconciliationResult(
                schema_version="eos.hr-day-command-result.v1",
                tenant_id=tenant_id,
                actor_subject_id=actor_subject_id,
                canonical_operation_id="HR.ATTENDANCE_DAY.RECONCILE",
                **command.model_dump(),
                **{
                    key: body[key]
                    for key in (
                        "day_revision_id",
                        "revision",
                        "semantic_hash",
                        "evidence_set_hash",
                        "replayed",
                    )
                },
            ).model_dump(mode="json")
        except (KeyError, ValueError) as exc:
            raise HrProductCommandError(
                "HR_DAY_OWNER_RESPONSE_INVALID", "HR result contract is invalid", 502
            ) from exc
