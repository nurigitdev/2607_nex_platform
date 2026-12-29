"""Bounded owner read facts, never cancellation approval or a quota reservation."""

from calendar import monthrange
from datetime import UTC, date, timedelta
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, Field, field_validator, model_validator

from .hr_authority_contracts import AuthorityModel
from .hr_effect_contracts import HrEffectAuthority
from .hr_leave_cancellation_contracts import (
    HashRef,
    HrLeaveCancellationBasis,
    Identity,
    PositiveRevision,
)
from .semantic_hashes import semantic_sha256_hash_ref

LEAVE_BASIS_SCOPE = "hr:leave-cancellation-basis:read"
LEAVE_BASIS_OPERATION = "HR.LEAVE_CANCELLATION_BASIS.RESOLVE"
LEAVE_BASIS_PATH = "/internal/v1/leave-cancellation-basis:resolve"


class HrLeaveBasisSelector(AuthorityModel):
    effect_id: UUID
    effect_semantic_hash: HashRef


class HrLeaveBasisQuery(AuthorityModel):
    tenant_id: Identity
    company_id: UUID
    employee_ref: Identity
    original_document_id: UUID
    original_document_revision: PositiveRevision
    original_document_content_hash: HashRef
    leave_class: str = Field(min_length=1, max_length=64)
    business_timezone: str = Field(min_length=1, max_length=64)
    targets: tuple[HrLeaveBasisSelector, ...] = Field(min_length=1, max_length=366)

    timezone_exists = field_validator("business_timezone")(
        HrLeaveCancellationBasis.timezone_exists.__func__
    )

    @field_validator("targets")
    @classmethod
    def order_targets(cls, values):
        if len({value.effect_id for value in values}) != len(values):
            raise ValueError("Duplicate original effect selector")
        return tuple(sorted(values, key=lambda value: str(value.effect_id)))

    @property
    def semantic_hash(self):
        return semantic_sha256_hash_ref(
            {
                "domain": "hr.leave-cancellation-basis-query.v1",
                "query": self.model_dump(mode="json"),
            }
        )


class HrLeaveBasisEvent(AuthorityModel):
    leave_event_id: UUID
    event_kind: Literal["RESERVE", "USE", "CREDIT"]
    effective_date: date
    quantity_minutes: int = Field(strict=True, gt=0)
    semantic_hash: HashRef

    def require_binding(self, query, leave_class):
        expected = semantic_sha256_hash_ref(
            {
                "domain": "nex.hr.leave-balance-event.v1",
                "tenant_id": query.tenant_id,
                "company_id": str(query.company_id),
                "employee_ref": query.employee_ref,
                "leave_class": leave_class,
                "event_kind": self.event_kind,
                "quantity_minutes": self.quantity_minutes,
                "effective_date": self.effective_date.isoformat(),
                "prior_event_ref": None,
            }
        )
        if self.semantic_hash != expected:
            raise ValueError("Original ledger event hash differs")


class HrLeaveBasisTarget(AuthorityModel):
    selector: HrLeaveBasisSelector
    application_state: Literal["PENDING", "APPLIED"]
    original: HrEffectAuthority | None = None
    effect_receipt_id: UUID | None = None
    materialized_at: AwareDatetime | None = None
    reserve: HrLeaveBasisEvent | None = None
    use: HrLeaveBasisEvent | None = None

    @field_validator("original", mode="before")
    @classmethod
    def revalidate_original(cls, value):
        return (
            value.model_dump(mode="json")
            if isinstance(value, HrEffectAuthority)
            else value
        )

    @model_validator(mode="after")
    def application_shape(self):
        fields = (
            self.original,
            self.effect_receipt_id,
            self.materialized_at,
            self.reserve,
            self.use,
        )
        if self.application_state == "PENDING":
            if any(value is not None for value in fields):
                raise ValueError("Pending original has no proven HR application")
            return self
        if any(value is None for value in fields):
            raise ValueError("Applied original requires receipt and ledger pair")
        original = self.original
        if (
            original.canonical_operation_id != "HR.LEAVE.REQUEST"
            or original.effect_id != self.selector.effect_id
            or original.effect_semantic_hash != self.selector.effect_semantic_hash
            or self.effect_receipt_id
            != uuid5(
                NAMESPACE_URL,
                f"nex:hr:effect-receipt:{original.tenant_id}:{original.effect_id}",
            )
            or self.materialized_at < original.decided_at
            or self.reserve.leave_event_id != uuid5(original.effect_id, "RESERVE")
            or self.use.leave_event_id != uuid5(original.effect_id, "USE")
            or self.reserve.event_kind != "RESERVE"
            or self.use.event_kind != "USE"
            or self.reserve.effective_date != original.effect.reserve_from
            or self.use.effective_date != original.effect.effective_date
            or self.reserve.quantity_minutes != original.effect.quantity_minutes
            or self.use.quantity_minutes != original.effect.quantity_minutes
        ):
            raise ValueError("Original application identity differs")
        return self


class HrLeaveBasisEntitlement(AuthorityModel):
    period_start: date
    period_end: date
    opening_receipt_id: UUID
    opening_authority_hash: HashRef
    opening_effect_hash: HashRef
    source_reference: Identity
    source_revision: PositiveRevision
    credit: HrLeaveBasisEvent

    @model_validator(mode="after")
    def period_shape(self):
        if (
            not 0 <= (self.period_end - self.period_start).days <= 365
            or self.credit.event_kind != "CREDIT"
            or not self.period_start <= self.credit.effective_date <= self.period_end
        ):
            raise ValueError("Proven original entitlement period differs")
        return self


class HrLeaveBasisMonth(AuthorityModel):
    period_start: date
    period_end: date
    state: Literal["OPEN", "CLOSED", "REOPENED"]
    close_id: Identity | None = None
    revision: PositiveRevision | None = None
    semantic_hash: HashRef | None = None

    @model_validator(mode="after")
    def month_shape(self):
        if self.period_start.day != 1 or self.period_end != self.period_start.replace(
            day=monthrange(self.period_start.year, self.period_start.month)[1]
        ):
            raise ValueError("Affected month must be a whole calendar month")
        facts = (self.close_id, self.revision, self.semantic_hash)
        if (self.state == "OPEN" and any(value is not None for value in facts)) or (
            self.state != "OPEN" and any(value is None for value in facts)
        ):
            raise ValueError("Month state requires its latest immutable close")
        return self


def leave_basis_months(targets, day):
    return sorted(
        {
            date(value.year, value.month, 1)
            for item in targets
            if item.application_state == "APPLIED"
            for value in (
                item.original.effect.effective_date,
                max(
                    item.original.effect.reserve_from,
                    min(day, item.original.effect.effective_date),
                ),
            )
        }
    )


class HrLeaveBasisResult(AuthorityModel):
    schema_version: Literal["hr.leave-cancellation-basis.v1"] = (
        "hr.leave-cancellation-basis.v1"
    )
    query: HrLeaveBasisQuery
    query_hash: HashRef
    checked_at: AwareDatetime
    expires_at: AwareDatetime
    targets: tuple[HrLeaveBasisTarget, ...] = Field(min_length=1, max_length=366)
    entitlement: HrLeaveBasisEntitlement | None
    months: tuple[HrLeaveBasisMonth, ...] = Field(max_length=13)
    source_hash: HashRef

    @field_validator("checked_at", "expires_at")
    @classmethod
    def utc(cls, value):
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def read_binding(self):
        if (
            not timedelta(0)
            < self.expires_at - self.checked_at
            <= timedelta(seconds=60)
            or self.query_hash != self.query.semantic_hash
            or tuple(item.selector for item in self.targets) != self.query.targets
        ):
            raise ValueError("Basis query, target ordering or lifetime differs")
        applied = [item for item in self.targets if item.application_state == "APPLIED"]
        if bool(applied) != (self.entitlement is not None):
            raise ValueError("Applied original requires proven entitlement")
        for item in applied:
            original = item.original
            if (
                (original.tenant_id, original.company_id, original.employee_ref)
                != (
                    self.query.tenant_id,
                    self.query.company_id,
                    self.query.employee_ref,
                )
                or original.document_id != self.query.original_document_id
                or original.document_revision != self.query.original_document_revision
                or original.document_content_hash
                != self.query.original_document_content_hash
                or original.effect.leave_class != self.query.leave_class
                or not self.entitlement.period_start
                <= original.effect.reserve_from
                <= original.effect.effective_date
                <= self.entitlement.period_end
                or item.materialized_at > self.checked_at
            ):
                raise ValueError("Original receipt is outside basis scope or period")
            item.reserve.require_binding(self.query, self.query.leave_class)
            item.use.require_binding(self.query, self.query.leave_class)
        if applied:
            self.entitlement.credit.require_binding(self.query, self.query.leave_class)
        day = self.checked_at.astimezone(ZoneInfo(self.query.business_timezone)).date()
        if [item.period_start for item in self.months] != leave_basis_months(
            self.targets, day
        ):
            raise ValueError("Affected month observations differ")
        if self.source_hash != leave_basis_source_hash(self.model_dump(mode="json")):
            raise ValueError("Basis source hash differs")
        return self


def leave_basis_source_hash(body):
    return semantic_sha256_hash_ref(
        {
            "domain": "hr.leave-cancellation-basis-facts.v1",
            "facts": {
                key: value
                for key, value in body.items()
                if key not in {"source_hash", "checked_at", "expires_at"}
            },
        }
    )
