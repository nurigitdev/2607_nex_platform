"""Typed source input, not caller-supplied historical authority."""

from datetime import UTC
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)

HISTORY_DOCUMENT_TYPE = "ORGANIZATION.HISTORY_ADMISSION.PROPOSE"
HISTORY_HANDLER = "eos.organization-history-admission.v1"
HISTORY_MANAGE_SCOPE = "tenant:organization-history:manage"
HISTORY_SUBMIT_SCOPE = "tenant:organization-history:submit"
HISTORY_REVIEW_SCOPE = "tenant:organization-history:admit"
HISTORY_READ_SCOPE = "tenant:organization-history:read"
HISTORY_PAYLOAD_FIELD = "history_input"
HISTORY_PAYLOAD_LIMIT = 10000
Reference = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^\S+$")]


class HistoryModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class HistoryInterval(HistoryModel):
    valid_from: AwareDatetime
    valid_until: AwareDatetime

    @field_validator("valid_from", "valid_until")
    @classmethod
    def utc_instant(cls, value):
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def ordered(self):
        if self.valid_until <= self.valid_from:
            raise ValueError("history intervals must be non-empty and half-open")
        return self


class OrganizationHistoryFact(HistoryInterval):
    org_unit_id: UUID
    parent_org_unit_id: UUID | None = None
    org_unit_type: Literal["COMPANY", "GROUP", "TEAM", "PART"]
    status: Literal["ACTIVE", "INACTIVE"] = "ACTIVE"


class MembershipHistoryFact(HistoryInterval):
    source_record_ref: Reference
    org_unit_id: UUID
    subject_id: Reference
    membership_kind: Literal["PRIMARY", "SECONDARY"] = "PRIMARY"


class LeadershipHistoryFact(HistoryInterval):
    source_record_ref: Reference
    org_unit_id: UUID
    subject_id: Reference
    position_type: Literal["PART_LEAD", "TEAM_LEAD", "GROUP_LEAD", "CEO"]


class OrganizationHistoryInput(HistoryInterval):
    schema_version: Literal["eos.organization-history-input.v1"]
    source_kind: Literal["CUSTODIAN_LEDGER", "ORGANIZATION_CHANGE_RECORD"]
    source_ref: Annotated[str, Field(min_length=1, max_length=512)]
    custodian_attestation: Annotated[str, Field(min_length=12, max_length=2000)]
    root_org_unit_id: UUID
    supersedes_document_id: UUID | None = None
    population_subject_ids: Annotated[
        list[Reference], Field(min_length=1, max_length=100)
    ]
    organizations: Annotated[
        list[OrganizationHistoryFact], Field(min_length=1, max_length=100)
    ]
    memberships: Annotated[
        list[MembershipHistoryFact], Field(min_length=1, max_length=100)
    ]
    leadership: Annotated[list[LeadershipHistoryFact], Field(max_length=100)] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def bounded_facts(self):
        population = set(self.population_subject_ids)
        if len(population) != len(self.population_subject_ids):
            raise ValueError("historical population identities must be unique")
        if {item.subject_id for item in self.memberships} != population:
            raise ValueError(
                "every claimed population identity requires membership evidence"
            )
        for items in (self.memberships, self.leadership):
            if len({item.source_record_ref for item in items}) != len(items):
                raise ValueError(
                    "source record references must be unique per fact kind"
                )
        for item in (*self.organizations, *self.memberships, *self.leadership):
            if item.valid_from < self.valid_from or item.valid_until > self.valid_until:
                raise ValueError(
                    "facts must be bounded by the claimed observation interval"
                )
        if any(item.subject_id not in population for item in self.leadership):
            raise ValueError(
                "leadership identity must be part of the claimed population"
            )
        return self


class HistoricalPopulationCoverage(HistoryModel):
    scope: Literal["EXPLICIT_POPULATION", "COMPANY_ROSTER"]
    primary_membership_windows: Literal["EXHAUSTIVE"]


class OrganizationHistoryInputV2(OrganizationHistoryInput):
    schema_version: Literal["eos.organization-history-input.v2"]
    coverage: HistoricalPopulationCoverage

    @model_validator(mode="after")
    def primary_population(self):
        if {
            item.subject_id
            for item in self.memberships
            if item.membership_kind == "PRIMARY"
        } != set(self.population_subject_ids):
            raise ValueError(
                "exhaustive population requires PRIMARY membership evidence"
            )
        return self


HistorySourceInput = Annotated[
    OrganizationHistoryInput | OrganizationHistoryInputV2,
    Field(discriminator="schema_version"),
]
HISTORY_SOURCE_INPUT_ADAPTER = TypeAdapter(HistorySourceInput)


class HistoryDefinitionCommand(HistoryModel):
    company_id: UUID
    definition_id: UUID
    approval_policy_id: UUID
    catalog_version: Annotated[str, Field(min_length=1, max_length=64)]
    definition_version: Annotated[int, Field(strict=True, ge=1)]


class HistoryDefinitionTransition(HistoryModel):
    company_id: UUID
    expected_version: Annotated[int, Field(strict=True, ge=1)]
    target_state: Literal["REVIEWED", "ADMITTED_INACTIVE", "ACTIVE", "RETIRED"]
    effective_from: AwareDatetime | None = None
    effective_until: AwareDatetime | None = None


class HistoryDraftCommand(HistoryModel):
    company_id: UUID
    definition_id: UUID
    document_id: UUID
    revision_id: UUID
    title: Annotated[str, Field(min_length=1, max_length=300)]
    source_input: HistorySourceInput


class HistoryRevisionCommand(HistoryDraftCommand):
    expected_version: Annotated[int, Field(strict=True, ge=1)]
    expected_revision: Annotated[int, Field(strict=True, ge=1)]


def history_document_template():
    return {
        "template_kind": "FIELD_LIST",
        "title": {
            "default": "Organization history source review",
            "editable": True,
            "required": True,
        },
        "fields": [
            {
                "key": HISTORY_PAYLOAD_FIELD,
                "label": "Historical source input",
                "control": "MULTILINE_TEXT",
                "required": True,
            }
        ],
    }
