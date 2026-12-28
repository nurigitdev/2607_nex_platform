"""Explicit historical provenance; never manufacture LIVE membership identities."""

from collections.abc import Mapping
from datetime import UTC
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictBool, TypeAdapter, model_validator

from .hr_authority_contracts import (
    HASH_PATTERN,
    AuthorityModel,
    HrRosterAuthority,
    WorkforceEmployee,
)
from .semantic_hashes import semantic_sha256_hash_ref


class HistoricalAdmissionProof(AuthorityModel):
    schema_version: Literal["eos.organization-history-admission.v1"]
    tenant_id: str
    company_id: UUID
    document_id: UUID
    document_revision: int = Field(strict=True, gt=0)
    document_content_hash: str = Field(pattern=HASH_PATTERN)
    definition_digest: str = Field(pattern=HASH_PATTERN)
    case_id: UUID
    policy_hash: str = Field(pattern=HASH_PATTERN)
    source_hash: str = Field(pattern=HASH_PATTERN)
    decision_chain_hash: str = Field(pattern=HASH_PATTERN)
    admitted_at: AwareDatetime
    bearer_grant: Literal[False]
    write_allowed: Literal[False]
    admission_hash: str = Field(pattern=HASH_PATTERN)

    @model_validator(mode="before")
    @classmethod
    def forbid_grants(cls, value):
        if isinstance(value, Mapping) and (
            value.get("bearer_grant") is not False
            or value.get("write_allowed") is not False
        ):
            raise ValueError("historical evidence is not a bearer or write grant")
        return value

    @model_validator(mode="after")
    def require_hash(self):
        body = self.model_dump(mode="json", exclude={"admission_hash"})
        body["admitted_at"] = self.admitted_at.astimezone(UTC).isoformat(
            timespec="microseconds"
        )
        if self.admission_hash != semantic_sha256_hash_ref(body):
            raise ValueError("historical admission hash differs")
        return self


class LiveMembershipSource(AuthorityModel):
    source_kind: Literal["LIVE_HISTORY"]
    membership_id: UUID
    source_version: int = Field(strict=True, gt=0)
    source_event_hash: str = Field(pattern=HASH_PATTERN)


class GovernedMembershipSource(AuthorityModel):
    source_kind: Literal["GOVERNED_HISTORY"]
    document_id: UUID
    document_revision: int = Field(strict=True, gt=0)
    source_record_ref: str = Field(min_length=1, max_length=128)
    record_hash: str = Field(pattern=HASH_PATTERN)
    admission_hash: str = Field(pattern=HASH_PATTERN)


class HistoricalWorkforceInterval(AuthorityModel):
    org_unit_id: UUID
    interval_start: AwareDatetime
    interval_end: AwareDatetime
    sources: list[
        Annotated[
            LiveMembershipSource | GovernedMembershipSource,
            Field(discriminator="source_kind"),
        ]
    ] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def require_sources(self):
        if self.interval_end <= self.interval_start:
            raise ValueError("effective interval must be ordered")
        hashes = [
            semantic_sha256_hash_ref(item.model_dump(mode="json"))
            for item in self.sources
        ]
        if len(set(hashes)) != len(hashes):
            raise ValueError("duplicate interval source")
        return self


class HistoricalWorkforceEmployee(WorkforceEmployee):
    intervals: list[HistoricalWorkforceInterval] = Field(min_length=1)


class WorkforceCoverage(AuthorityModel):
    interval_start: AwareDatetime
    interval_end: AwareDatetime
    complete: StrictBool
    evidence_digest: str = Field(pattern=HASH_PATTERN)

    @model_validator(mode="after")
    def require_interval(self):
        if self.interval_end <= self.interval_start:
            raise ValueError("coverage interval must be ordered")
        return self


class HrHistoricalRosterAuthority(HrRosterAuthority):
    schema_version: Literal[
        "eos.hr-roster-authority.v2", "eos.hr-workforce-authority.v2"
    ]
    items: list[HistoricalWorkforceEmployee]
    source_admissions: list[HistoricalAdmissionProof] = Field(
        min_length=1, max_length=100
    )
    coverage: WorkforceCoverage
    display_name_basis: Literal["CURRENT_DIRECTORY"]

    @model_validator(mode="after")
    def require_provenance(self):
        proofs = {
            (item.document_id, item.document_revision, item.admission_hash): item
            for item in self.source_admissions
        }
        if len(proofs) != len(self.source_admissions):
            raise ValueError("duplicate source admission")
        if any(
            item.tenant_id != self.tenant_id or item.company_id != self.company_id
            for item in self.source_admissions
        ):
            raise ValueError("historical proof identity differs")
        if (
            self.coverage.complete != self.history_complete
            or self.coverage.interval_end != self.observed_until
            or self.coverage.evidence_digest != self.source_hash
        ):
            raise ValueError("coverage and receipt differ")
        for item in self.items:
            for interval in item.intervals:
                for source in interval.sources:
                    if (
                        isinstance(source, GovernedMembershipSource)
                        and (
                            source.document_id,
                            source.document_revision,
                            source.admission_hash,
                        )
                        not in proofs
                    ):
                        raise ValueError("interval lacks its source admission")
        return self


HR_ROSTER_RECEIPT_ADAPTER = TypeAdapter(HrRosterAuthority | HrHistoricalRosterAuthority)


def validate_hr_roster_receipt(value):
    return HR_ROSTER_RECEIPT_ADAPTER.validate_python(value)


def workforce_source_revision(interval):
    if isinstance(interval, HistoricalWorkforceInterval):
        return max(
            item.document_revision
            if isinstance(item, GovernedMembershipSource)
            else item.source_version
            for item in interval.sources
        )
    return interval.source_version
