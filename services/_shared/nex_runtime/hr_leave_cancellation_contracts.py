"""Cancellation DTOs and deterministic identities; these do not grant authority."""

from datetime import UTC, date, timedelta
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, Field, StrictBool, field_validator, model_validator

from .hr_authority_contracts import HASH_PATTERN, AuthorityModel, CurrentHrAuthorization
from .hr_effect_contracts import ApprovedHrDecision, HrEffectAuthority, HrEffectDelivery
from .semantic_hashes import semantic_sha256_hash_ref

CANCELLATION_OPERATION = "HR.LEAVE.CANCEL"
CANCELLATION_SCHEMA = "eos.hr-leave-cancellation.v1"
CANCELLATION_HANDLER = "nex_hr.leave_cancellation.v1"
CANCELLATION_SCOPE = "hr:leave:cancel"
CANCELLATION_RETRY_SCOPE = "hr:leave-cancellation:retry"
CANCELLATION_TEMPLATE_FIELDS = {
    "original_document_id": "TEXT",
    "original_document_revision": "NUMBER",
    "original_document_content_hash": "TEXT",
    "targets": "LEAVE_CANCELLATION_TARGETS",
    "reason": "MULTILINE_TEXT",
}
Identity = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^\S(?:.*\S)?$")]
HashRef = Annotated[str, Field(pattern=HASH_PATTERN)]
PositiveRevision = Annotated[int, Field(strict=True, gt=0)]
Minutes = Annotated[int, Field(strict=True, gt=0, le=1440)]


def hr_leave_cancellation_identity(tenant_id, document_id, revision):
    return uuid5(
        NAMESPACE_URL,
        semantic_sha256_hash_ref(
            {
                "domain": "nex.hr.leave-cancellation.effect.v1",
                "tenant_id": tenant_id,
                "document_id": str(UUID(str(document_id))),
                "document_revision": revision,
            }
        ),
    )


def hr_leave_cancellation_event_identity(effect_id, original_effect_id, kind):
    if kind not in {"RELEASE", "USE_REVERSAL"}:
        raise ValueError("Unsupported cancellation ledger kind")
    return uuid5(UUID(str(effect_id)), f"{kind}:{UUID(str(original_effect_id))}")


class HrLeaveCancellationPolicy(AuthorityModel):
    schema_version: Literal["hr.leave-cancellation-policy.v1"] = (
        "hr.leave-cancellation-policy.v1"
    )
    policy_id: UUID
    version: PositiveRevision
    approval_policy_id: UUID
    effective_from: AwareDatetime
    effective_until: AwareDatetime | None = None
    allow_retroactive: StrictBool = False
    requester_mode: Literal["ORIGINAL_ACTIVE_EMPLOYEE"] = "ORIGINAL_ACTIVE_EMPLOYEE"
    closed_period_mode: Literal["EXPLICIT_REOPEN_REQUIRED"] = "EXPLICIT_REOPEN_REQUIRED"
    entitlement_period_mode: Literal["ORIGINAL_ONLY"] = "ORIGINAL_ONLY"
    require_hr_consent: Literal[True] = True

    @field_validator("effective_from", "effective_until")
    @classmethod
    def utc(cls, value):
        return None if value is None else value.astimezone(UTC)

    @field_validator("require_hr_consent", mode="before")
    @classmethod
    def mandatory_consent(cls, value):
        if value is not True:
            raise ValueError("Independent HR consent is mandatory")
        return value

    @model_validator(mode="after")
    def ordered(self):
        if (
            self.effective_until is not None
            and self.effective_until <= self.effective_from
        ):
            raise ValueError("Cancellation policy period is invalid")
        return self

    @property
    def semantic_hash(self):
        return semantic_sha256_hash_ref(
            {"domain": self.schema_version, "policy": self.model_dump(mode="json")}
        )


class HrLeaveCancellationSelection(AuthorityModel):
    original_effect_id: UUID
    quantity_minutes: Minutes


class HrLeaveCancellationRequest(AuthorityModel):
    original_document_id: UUID
    original_document_revision: PositiveRevision
    original_document_content_hash: HashRef
    targets: tuple[HrLeaveCancellationSelection, ...] = Field(
        min_length=1, max_length=366
    )
    reason: str = Field(min_length=1, max_length=1000, pattern=r"^\S(?:[\s\S]*\S)?$")

    @field_validator("targets")
    @classmethod
    def ordered_targets(cls, values):
        if len({item.original_effect_id for item in values}) != len(values):
            raise ValueError("Duplicate cancellation target")
        return tuple(sorted(values, key=lambda item: str(item.original_effect_id)))


class HrLeaveCancellationTarget(AuthorityModel):
    original: HrEffectAuthority
    original_reserve_event_id: UUID
    original_use_event_id: UUID
    quantity_minutes: Minutes
    committed_cancelled_minutes: int = Field(strict=True, ge=0, le=1440)

    @field_validator("original", mode="before")
    @classmethod
    def revalidate_original(cls, value):
        return (
            value.model_dump(mode="json")
            if isinstance(value, HrEffectAuthority)
            else value
        )

    @model_validator(mode="after")
    def original_bound(self):
        original = self.original
        if (
            original.canonical_operation_id != "HR.LEAVE.REQUEST"
            or original.effect.kind != "LEAVE"
        ):
            raise ValueError("A proven v2 leave effect is required")
        if (
            self.original_reserve_event_id != uuid5(original.effect_id, "RESERVE")
            or self.original_use_event_id != uuid5(original.effect_id, "USE")
            or self.quantity_minutes + self.committed_cancelled_minutes
            > original.effect.quantity_minutes
        ):
            raise ValueError("Original identity or remaining quantity differs")
        return self


class HrLeaveCancellationCompensation(HrLeaveCancellationTarget):
    release_event_id: UUID
    use_reversal_event_id: UUID
    release_effective_date: date
    use_reversal_effective_date: date


class HrLeaveCancellationBasis(AuthorityModel):
    tenant_id: Identity
    company_id: UUID
    employee_ref: Identity
    original_document_id: UUID
    original_document_revision: PositiveRevision
    original_document_content_hash: HashRef
    leave_class: str = Field(min_length=1, max_length=64)
    entitlement_period_start: date
    entitlement_period_end: date
    business_timezone: str = Field(min_length=1, max_length=64)
    policy: HrLeaveCancellationPolicy
    policy_hash: HashRef
    approval_policy_version: PositiveRevision
    approval_policy_hash: HashRef
    approval_line_hash: HashRef

    @field_validator("business_timezone")
    @classmethod
    def timezone_exists(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown company timezone") from exc
        return value

    def require_targets(self, targets, at):
        if (
            not 0
            <= (self.entitlement_period_end - self.entitlement_period_start).days
            <= 365
            or self.policy_hash != self.policy.semantic_hash
            or at < self.policy.effective_from
            or (
                self.policy.effective_until is not None
                and at >= self.policy.effective_until
            )
            or len({item.original.effect_id for item in targets}) != len(targets)
        ):
            raise ValueError("Cancellation policy, period or target set differs")
        for item in targets:
            original = item.original
            if (
                (original.tenant_id, original.company_id, original.employee_ref)
                != (self.tenant_id, self.company_id, self.employee_ref)
                or original.document_id != self.original_document_id
                or original.document_revision != self.original_document_revision
                or original.document_content_hash != self.original_document_content_hash
                or original.effect.leave_class != self.leave_class
                or not self.entitlement_period_start
                <= original.effect.reserve_from
                <= original.effect.effective_date
                <= self.entitlement_period_end
                or original.decided_at > at
            ):
                raise ValueError("Original leave is outside cancellation authority")


class HrLeaveCancellationPreview(HrLeaveCancellationBasis):
    schema_version: Literal["eos.hr-leave-cancellation-preview.v1"] = (
        "eos.hr-leave-cancellation-preview.v1"
    )
    actor_subject_id: Identity
    request: HrLeaveCancellationRequest
    targets: tuple[HrLeaveCancellationTarget, ...] = Field(min_length=1, max_length=366)
    authorization: CurrentHrAuthorization
    blocking_codes: tuple[
        Literal["PERIOD_CLOSED", "ORIGINAL_EFFECT_PENDING", "RETROACTIVE_DISABLED"], ...
    ] = ()
    ready_to_submit: StrictBool
    preview_hash: HashRef

    @field_validator("blocking_codes")
    @classmethod
    def ordered_codes(cls, values):
        return tuple(sorted(values))

    @field_validator("targets")
    @classmethod
    def ordered_targets(cls, values):
        return tuple(sorted(values, key=lambda item: str(item.original.effect_id)))

    @model_validator(mode="after")
    def bound(self):
        self.require_targets(self.targets, self.authorization.checked_at)
        if (
            self.actor_subject_id != self.employee_ref
            or (
                self.request.original_document_id,
                self.request.original_document_revision,
                self.request.original_document_content_hash,
            )
            != (
                self.original_document_id,
                self.original_document_revision,
                self.original_document_content_hash,
            )
            or [
                (item.original_effect_id, item.quantity_minutes)
                for item in self.request.targets
            ]
            != [
                (item.original.effect_id, item.quantity_minutes)
                for item in self.targets
            ]
            or self.authorization.expires_at - self.authorization.checked_at
            > timedelta(seconds=60)
            or self.ready_to_submit != (not self.blocking_codes)
            or len(set(self.blocking_codes)) != len(self.blocking_codes)
        ):
            raise ValueError("Preview does not match owner/request/current authority")
        day = self.authorization.checked_at.astimezone(
            ZoneInfo(self.business_timezone)
        ).date()
        if (
            not self.policy.allow_retroactive
            and any(item.original.effect.effective_date <= day for item in self.targets)
            and "RETROACTIVE_DISABLED" not in self.blocking_codes
        ):
            raise ValueError("Same-day/past cancellation requires explicit policy")
        body = self.model_dump(mode="json", exclude={"preview_hash", "authorization"})
        body["authorization"] = self.authorization.model_dump(
            mode="json", exclude={"checked_at", "expires_at"}
        )
        if self.preview_hash != semantic_sha256_hash_ref(
            {"domain": self.schema_version, "preview": body}
        ):
            raise ValueError("Preview hash differs")
        return self


class HrLeaveCancellationDecision(ApprovedHrDecision):
    stage_order: PositiveRevision
    decided_by: Identity
    line_type: Literal["APPROVAL", "CONSENT"]
    authority_role: str | None = Field(default=None, min_length=1, max_length=128)


class HrLeaveCancellationAuthority(HrLeaveCancellationBasis):
    schema_version: Literal["eos.hr-leave-cancellation.v1"] = CANCELLATION_SCHEMA
    canonical_operation_id: Literal["HR.LEAVE.CANCEL"] = CANCELLATION_OPERATION
    handler_key: Literal["nex_hr.leave_cancellation.v1"] = CANCELLATION_HANDLER
    effect_id: UUID
    document_id: UUID
    document_revision: PositiveRevision
    document_content_hash: HashRef
    definition_id: UUID
    definition_digest: HashRef
    case_id: UUID
    reason_hash: HashRef
    decided_at: AwareDatetime
    decisions: tuple[HrLeaveCancellationDecision, ...] = Field(
        min_length=2, max_length=9
    )
    targets: tuple[HrLeaveCancellationCompensation, ...] = Field(
        min_length=1, max_length=366
    )
    effect_semantic_hash: HashRef

    @field_validator("decided_at")
    @classmethod
    def utc(cls, value):
        return value.astimezone(UTC)

    @field_validator("targets")
    @classmethod
    def ordered_targets(cls, values):
        return tuple(sorted(values, key=lambda item: str(item.original.effect_id)))

    @model_validator(mode="after")
    def bound(self):
        self.require_targets(self.targets, self.decided_at)
        if (
            self.document_id == self.original_document_id
            or self.effect_id
            != hr_leave_cancellation_identity(
                self.tenant_id, self.document_id, self.document_revision
            )
            or [item.stage_order for item in self.decisions]
            != list(range(1, len(self.decisions) + 1))
            or any(item.decided_by == self.employee_ref for item in self.decisions)
            or not any(item.line_type == "APPROVAL" for item in self.decisions)
            or not any(
                item.line_type == "CONSENT" and item.authority_role == "hr_approver"
                for item in self.decisions
            )
        ):
            raise ValueError(
                "Cancellation identity or independent decision lineage differs"
            )
        day = self.decided_at.astimezone(ZoneInfo(self.business_timezone)).date()
        for item in self.targets:
            leave = item.original.effect
            if (
                (not self.policy.allow_retroactive and leave.effective_date <= day)
                or item.release_effective_date
                != max(leave.reserve_from, min(day, leave.effective_date))
                or item.use_reversal_effective_date != leave.effective_date
                or item.release_event_id
                != hr_leave_cancellation_event_identity(
                    self.effect_id, item.original.effect_id, "RELEASE"
                )
                or item.use_reversal_event_id
                != hr_leave_cancellation_event_identity(
                    self.effect_id, item.original.effect_id, "USE_REVERSAL"
                )
            ):
                raise ValueError("Cancellation compensation dates or identities differ")
        body = self.model_dump(mode="json", exclude={"effect_semantic_hash"})
        if self.effect_semantic_hash != semantic_sha256_hash_ref(
            {"domain": self.schema_version, "authority": body}
        ):
            raise ValueError("Cancellation authority hash differs")
        return self


class HrLeaveCancellationSource(AuthorityModel):
    delivery: HrEffectDelivery
    authority: HrLeaveCancellationAuthority

    @model_validator(mode="after")
    def bound(self):
        reference = self.delivery.event_payload
        if (
            self.authority.tenant_id != self.delivery.tenant_id
            or self.authority.effect_id != reference.effect_id
            or self.authority.effect_semantic_hash != reference.effect_semantic_hash
        ):
            raise ValueError("Cancellation source and delivery differ")
        return self
