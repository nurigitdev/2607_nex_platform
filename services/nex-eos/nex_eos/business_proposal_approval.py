from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref, validate_hash_ref

from .approval_line_authority import (
    ApprovalLineAuthorityRequest,
    ApprovalLinePrincipalSelection,
    ApprovalLineReferenceSelection,
    EosApprovalLineAuthorityError,
    EosApprovalLineAuthorityService,
)
from .approval_lines import (
    ApprovalLineRevisionInput,
    EosApprovalLineError,
    SqlAlchemyEosApprovalLineRevisionRepository,
)
from .approval_policies import ApprovalPolicySelection

_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,255}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_MONEY_QUANTUM = Decimal("0.01")
_BUSINESS_APPROVAL_LADDER = (
    "PART_LEAD",
    "TEAM_LEAD",
    "GROUP_LEAD",
    "CEO",
)


class BusinessProposalSource(Protocol):
    def get(
        self,
        *,
        tenant_id: str,
        proposal_id: str,
        requester_subject_id: str | None = None,
    ) -> dict[str, Any] | None: ...


class LegalEntitySource(Protocol):
    def get_legal_entity(
        self,
        *,
        tenant_id: str,
        company_id: str,
        effective_on: date | None = None,
        active_only: bool = False,
    ) -> dict[str, Any] | None: ...


class FxRateSource(Protocol):
    def resolve_rate(
        self,
        *,
        tenant_id: str,
        company_id: str,
        purpose: str,
        base_currency: str,
        quote_currency: str,
        desired_rate_date: date,
        as_of: datetime | None = None,
    ) -> dict[str, Any]: ...


class ApprovalPolicySource(Protocol):
    def resolve_policy(
        self, selection: ApprovalPolicySelection
    ) -> dict[str, Any] | None: ...


class ApprovalCandidateAuthoritySource(Protocol):
    def list_eligible_candidates(
        self,
        *,
        tenant_id: str,
        company_id: str,
        project_ids: Sequence[str],
        position_type: str,
        effective_at: datetime,
        requester_subject_id: str | None = None,
    ) -> Sequence[Mapping[str, Any]]: ...


class ApprovalRequesterAuthoritySource(Protocol):
    def get_requester_authority(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        effective_at: datetime | None = None,
    ) -> Mapping[str, Any]: ...


class EffectiveAuthorizationSource(Protocol):
    def effective_authorization(
        self,
        *,
        tenant_id: str,
        subject_id: str,
    ) -> Mapping[str, Any]: ...


class ApprovalOrganizationSource(Protocol):
    def resolve_active_approver_assignment_in_ancestry(
        self,
        *,
        tenant_id: str,
        scope_subject_id: str,
        position_type: str,
        effective_at: datetime,
    ) -> Mapping[str, Any] | None: ...


class HttpOaApprovalCandidateAuthoritySource:
    def __init__(
        self,
        *,
        base_url: str,
        service_token: str,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._service_token = service_token.strip()
        self._timeout_seconds = timeout_seconds

    def list_eligible_candidates(
        self,
        *,
        tenant_id: str,
        company_id: str,
        project_ids: Sequence[str],
        position_type: str,
        effective_at: datetime,
        requester_subject_id: str | None = None,
    ) -> Sequence[Mapping[str, Any]]:
        del company_id, project_ids, effective_at, requester_subject_id
        if not self._service_token:
            raise RuntimeError("OA service token is not configured")
        query = urlencode({"position_type": position_type, "limit": 100})
        request = Request(
            f"{self._base_url}/internal/v1/identity/memberships/tenants/"
            f"{quote(tenant_id, safe='')}/approver-candidates?{query}",
            method="GET",
            headers={
                "Authorization": f"Bearer {self._service_token}",
                "Accept": "application/json",
                "Cache-Control": "no-store, max-age=0",
                "Pragma": "no-cache",
            },
        )
        try:
            with urlopen(request, timeout=self._timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("OA approver candidate request failed") from exc
        if not isinstance(payload, Mapping) or not isinstance(payload.get("items"), list):
            raise TypeError("OA approver candidate response is malformed")
        return payload["items"]

    def get_requester_authority(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        effective_at: datetime | None = None,
    ) -> Mapping[str, Any]:
        del effective_at
        if not self._service_token:
            raise RuntimeError("OA service token is not configured")
        request = Request(
            f"{self._base_url}/internal/v1/identity/memberships/tenants/"
            f"{quote(tenant_id, safe='')}/subjects/{quote(subject_id, safe='')}",
            method="GET",
            headers={
                "Authorization": f"Bearer {self._service_token}",
                "Accept": "application/json",
                "Cache-Control": "no-store, max-age=0",
                "Pragma": "no-cache",
            },
        )
        try:
            with urlopen(request, timeout=self._timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (
            HTTPError,
            URLError,
            TimeoutError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise RuntimeError("OA requester authority request failed") from exc
        if not isinstance(payload, Mapping) or not isinstance(
            payload.get("membership"), Mapping
        ):
            raise TypeError("OA requester authority response is malformed")
        membership = payload["membership"]
        roles = membership.get("roles")
        scopes = membership.get("scopes")
        subject_snapshot = payload.get("subject_registry_snapshot")
        subject = (
            subject_snapshot.get("subject")
            if isinstance(subject_snapshot, Mapping)
            else None
        )
        if not isinstance(roles, list) or not isinstance(scopes, list):
            raise TypeError("OA requester authority roles or scopes are malformed")
        if not isinstance(subject, Mapping):
            raise TypeError("OA requester authority subject is malformed")
        authority = {
            "schema_version": "oa_requester_leadership_authority.v1",
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "display_name": _bounded(
                "subject.display_name", subject.get("display_name"), 256
            ),
            "membership_revision": membership.get("revision"),
            "status": membership.get("status"),
            "roles": sorted(str(item) for item in roles),
            "scopes": sorted(str(item) for item in scopes),
        }
        return {
            **authority,
            "authority_hash": semantic_sha256_hash_ref(authority),
        }


class EosOrganizationApprovalAuthoritySource:
    """Resolve leadership from EOS while retaining OA as identity authority."""

    def __init__(
        self,
        organization: ApprovalOrganizationSource,
        oa_authority: ApprovalRequesterAuthoritySource,
        *,
        effective_authorization_source: EffectiveAuthorizationSource | None = None,
        clock=None,
    ) -> None:
        self._organization = organization
        self._oa_authority = oa_authority
        self._effective_authorization_source = effective_authorization_source
        self._clock = clock or (lambda: datetime.now(UTC))

    def list_eligible_candidates(
        self,
        *,
        tenant_id: str,
        company_id: str,
        project_ids: Sequence[str],
        position_type: str,
        effective_at: datetime,
        requester_subject_id: str | None = None,
    ) -> Sequence[Mapping[str, Any]]:
        del company_id, project_ids
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        assignment = self._organization.resolve_active_approver_assignment_in_ancestry(
            tenant_id=tenant_id,
            scope_subject_id=requester,
            position_type=position_type,
            effective_at=effective_at,
        )
        if assignment is None or assignment.get("principal_ref_type") != "oa.user":
            return ()
        subject_id = _scoped_id("candidate.subject_id", assignment.get("principal_id"))
        authority = self._oa_authority.get_requester_authority(
            tenant_id=tenant_id,
            subject_id=subject_id,
            effective_at=effective_at,
        )
        if authority.get("status") != "ACTIVE":
            return ()
        scopes = authority.get("scopes")
        if (
            not isinstance(scopes, Sequence)
            or isinstance(scopes, (str, bytes))
            or "approval:decide" not in scopes
        ):
            return ()
        evidence = {
            "schema_version": "eos_organization_approval_candidate_authority.v1",
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "position_type": position_type,
            "position_id": str(assignment.get("position_id")),
            "position_assignment_id": str(
                assignment.get("position_assignment_id")
            ),
            "position_assignment_version": int(
                assignment.get("position_assignment_version", 0)
            ),
            "org_unit_id": str(assignment.get("org_unit_id")),
            "org_unit_version": int(assignment.get("org_unit_version", 0)),
            "scope_membership_id": str(assignment.get("scope_membership_id")),
            "scope_membership_version": int(
                assignment.get("scope_membership_version", 0)
            ),
            "oa_authority_hash": _hash_ref(
                "oa_authority_hash", authority.get("authority_hash")
            ),
        }
        return (
            {
                "subject_id": subject_id,
                "display_name": _bounded(
                    "candidate.display_name", authority.get("display_name"), 256
                ),
                "position_type": position_type,
                "active": True,
                "authority_hash": semantic_sha256_hash_ref(evidence),
            },
        )

    def get_requester_authority(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        effective_at: datetime | None = None,
    ) -> Mapping[str, Any]:
        at = _instant(effective_at)
        authority = dict(
            self._oa_authority.get_requester_authority(
                tenant_id=tenant_id,
                subject_id=subject_id,
                effective_at=at,
            )
        )
        leadership_positions = self._leadership_positions(
            tenant_id=tenant_id,
            subject_id=subject_id,
            effective_at=at,
        )
        evidence = {
            key: value for key, value in authority.items() if key != "authority_hash"
        }
        evidence["leadership_position_types"] = leadership_positions
        return {
            **evidence,
            "authority_hash": semantic_sha256_hash_ref(evidence),
        }

    def effective_authorization(
        self,
        *,
        tenant_id: str,
        subject_id: str,
    ) -> Mapping[str, Any]:
        if self._effective_authorization_source is None:
            raise RuntimeError("OA effective authorization source is not configured")
        authority = dict(
            self._effective_authorization_source.effective_authorization(
                tenant_id=tenant_id,
                subject_id=subject_id,
            )
        )
        effective_at = self._clock()
        if not isinstance(effective_at, datetime) or effective_at.tzinfo is None:
            raise TypeError("organization authority clock must be timezone-aware")
        authority["leadership_position_types"] = self._leadership_positions(
            tenant_id=tenant_id,
            subject_id=subject_id,
            effective_at=effective_at.astimezone(UTC),
        )
        return authority

    def _leadership_positions(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        effective_at: datetime,
    ) -> list[str]:
        positions: list[str] = []
        for position_type in _BUSINESS_APPROVAL_LADDER:
            assignment = (
                self._organization.resolve_active_approver_assignment_in_ancestry(
                    tenant_id=tenant_id,
                    scope_subject_id=subject_id,
                    position_type=position_type,
                    effective_at=effective_at,
                )
            )
            if (
                assignment is not None
                and assignment.get("principal_ref_type") == "oa.user"
                and str(assignment.get("principal_id")) == subject_id
            ):
                positions.append(position_type)
        return positions


class EosBusinessProposalApprovalError(RuntimeError):
    def __init__(
        self,
        error_code: str,
        detail: str,
        *,
        status_code: int,
        retryable: bool = False,
    ) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        self.retryable = retryable
        super().__init__(detail)


@dataclass(frozen=True)
class ApprovalLineSelectionInput:
    preview_hash: str
    proposal_id: str
    revision_no: int
    selected_approvers: Sequence[Mapping[str, Any]]
    selected_consents: Sequence[Mapping[str, Any]] = ()
    selected_references: Sequence[Mapping[str, Any]] = ()


class EosBusinessProposalApprovalService:
    def __init__(
        self,
        proposals: BusinessProposalSource,
        companies: LegalEntitySource,
        fx_rates: FxRateSource,
        policies: ApprovalPolicySource,
        candidates: ApprovalCandidateAuthoritySource,
        requester_authority: ApprovalRequesterAuthoritySource | None = None,
        line_authority: EosApprovalLineAuthorityService | None = None,
        line_revisions: SqlAlchemyEosApprovalLineRevisionRepository | None = None,
    ) -> None:
        self._proposals = proposals
        self._companies = companies
        self._fx_rates = fx_rates
        self._policies = policies
        self._candidates = candidates
        self._requester_authority = requester_authority
        self._line_authority = line_authority
        self._line_revisions = line_revisions

    def preview(
        self,
        *,
        tenant_id: str,
        proposal_id: str,
        requester_subject_id: str,
        effective_at: datetime,
        risk_level: str | None = None,
    ) -> dict[str, Any]:
        tenant = _scoped_id("tenant_id", tenant_id)
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        at = _instant(effective_at)
        proposal = self._proposals.get(
            tenant_id=tenant,
            proposal_id=proposal_id,
            requester_subject_id=requester,
        )
        if proposal is None:
            raise _not_found("Business proposal was not found for its requester")
        if proposal.get("state") not in {"DRAFT", "REJECTED"}:
            raise _conflict("Only an editable business proposal can be previewed")
        revision = _revision(proposal)
        company = self._companies.get_legal_entity(
            tenant_id=tenant,
            company_id=str(proposal["company_id"]),
            effective_on=at.date(),
            active_only=True,
        )
        if company is None:
            raise _unavailable("Active LegalEntity is unavailable")
        functional_currency = _currency(
            "functional_currency", company.get("functional_currency")
        )
        normalized = self._normalize_amount(
            tenant_id=tenant,
            company_id=str(proposal["company_id"]),
            revision=revision,
            functional_currency=functional_currency,
            effective_at=at,
        )
        policy = self._resolve_consistent_policy(
            tenant_id=tenant,
            revision=revision,
            normalized_amount=Decimal(normalized["normalized_amount"]),
            risk_level=_optional_scoped_id("risk_level", risk_level),
            effective_at=at,
        )
        if self._line_authority is not None:
            return self._generic_preview(
                tenant_id=tenant,
                proposal=proposal,
                revision=revision,
                requester_subject_id=requester,
                policy=policy,
                normalized=normalized,
                effective_at=at,
                risk_level=_optional_scoped_id("risk_level", risk_level),
            )
        stages = _stages(policy)
        stages, requester_authority = self._requester_relative_stages(
            tenant_id=tenant,
            requester_subject_id=requester,
            stages=stages,
            effective_at=at,
        )
        candidate_stages: list[dict[str, Any]] = []
        project_ids = tuple(str(item) for item in revision["project_ids"])
        for stage in stages:
            eligible = self._eligible_candidates(
                tenant_id=tenant,
                company_id=str(proposal["company_id"]),
                project_ids=project_ids,
                requester_subject_id=requester,
                stage=stage,
                effective_at=at,
            )
            if not eligible:
                raise _unavailable(
                    f"No active OA candidate is eligible for stage {stage['stage_order']}"
                )
            candidate_stages.append({**stage, "candidates": eligible})
        candidate_evidence_hash = semantic_sha256_hash_ref(candidate_stages)
        line_preview = {
            "schema_version": "eos_approval_line_preview.v1",
            "approval": [
                {
                    "line_type": "APPROVAL",
                    "line_order": stage["stage_order"],
                    "execution_order": stage["stage_order"],
                    "routing_mode": "ORGANIZATION_LADDER",
                    "mandatory": True,
                    "position_type": stage["position_type"],
                    "authority_role": None,
                    "reason_code": "ORGANIZATION_HIERARCHY",
                    "candidates": stage["candidates"],
                }
                for stage in candidate_stages
            ],
            "consent": [],
            "reference": [],
            "limits": {"approval": 4, "consent": 5, "reference": 5},
        }
        preview_semantics = {
            "schema_version": "eos_business_proposal_approval_preview.v1",
            "tenant_id": tenant,
            "proposal_id": str(proposal["proposal_id"]),
            "revision_no": int(revision["revision_no"]),
            "proposal_version": int(proposal["version"]),
            "content_hash": _hash_ref("content_hash", revision.get("content_hash")),
            "policy_selection_input_hash": _hash_ref(
                "policy_selection_input_hash",
                revision.get("policy_selection_input_hash"),
            ),
            "normalized_amount_evidence": normalized,
            "risk_level": _optional_scoped_id("risk_level", risk_level),
            "approval_policy_id": str(policy["approval_policy_id"]),
            "approval_policy_hash": _hash_ref(
                "approval_policy_hash", policy.get("policy_hash")
            ),
            "requester_authority": requester_authority,
            "candidate_evidence_hash": candidate_evidence_hash,
            "line_preview_hash": semantic_sha256_hash_ref(line_preview),
            "effective_at": _wire_instant(at),
        }
        return {
            **preview_semantics,
            "preview_hash": semantic_sha256_hash_ref(preview_semantics),
            "approval_policy": policy,
            "required_stages": candidate_stages,
            "lines": line_preview,
        }

    def _generic_preview(
        self,
        *,
        tenant_id: str,
        proposal: Mapping[str, Any],
        revision: Mapping[str, Any],
        requester_subject_id: str,
        policy: Mapping[str, Any],
        normalized: Mapping[str, Any],
        effective_at: datetime,
        risk_level: str | None,
    ) -> dict[str, Any]:
        try:
            resolution = self._line_authority.resolve(
                ApprovalLineAuthorityRequest(
                    tenant_id=tenant_id,
                    company_id=str(proposal["company_id"]),
                    project_ids=tuple(str(item) for item in revision["project_ids"]),
                    requester_subject_id=requester_subject_id,
                    policy=policy,
                    effective_at=effective_at,
                )
            )
        except EosApprovalLineAuthorityError as exc:
            raise _authority_error(exc) from exc
        candidate_sets = [dict(item) for item in resolution.candidate_sets]
        entries = tuple(resolution.entries)
        approval_candidates = {
            int(item["line_order"]): list(item["candidates"])
            for item in candidate_sets
            if item["line_type"] == "APPROVAL"
        }
        approval_entries = [entry for entry in entries if entry.line_type == "APPROVAL"]
        required_stages = [
            {
                "stage_order": stage_order,
                "line_order": entry.line_order,
                "line_type": entry.line_type,
                "position_type": entry.position_type,
                "quorum_count": 1,
                "separation_policy": "REQUESTER_EXCLUDED",
                "candidates": approval_candidates[entry.line_order],
            }
            for stage_order, entry in enumerate(approval_entries, start=1)
        ]
        line_preview = {
            "schema_version": "eos_approval_line_preview.v1",
            "approval": [
                _preview_entry(entry, candidate_sets)
                for entry in entries
                if entry.line_type == "APPROVAL"
            ],
            "consent": [
                _preview_entry(entry, candidate_sets)
                for entry in entries
                if entry.line_type == "CONSENT"
            ],
            "reference": [],
            "limits": {"approval": 4, "consent": 5, "reference": 5},
        }
        candidate_evidence_hash = semantic_sha256_hash_ref(candidate_sets)
        preview_semantics = {
            "schema_version": "eos_business_proposal_approval_preview.v2",
            "tenant_id": tenant_id,
            "company_id": str(proposal["company_id"]),
            "requester_subject_id": requester_subject_id,
            "project_ids": [str(item) for item in revision["project_ids"]],
            "proposal_id": str(proposal["proposal_id"]),
            "revision_no": int(revision["revision_no"]),
            "proposal_version": int(proposal["version"]),
            "content_hash": _hash_ref("content_hash", revision.get("content_hash")),
            "policy_selection_input_hash": _hash_ref(
                "policy_selection_input_hash",
                revision.get("policy_selection_input_hash"),
            ),
            "normalized_amount_evidence": dict(normalized),
            "risk_level": risk_level,
            "approval_policy_id": str(policy["approval_policy_id"]),
            "approval_policy_version": _positive_int(
                "approval_policy.version", policy.get("version")
            ),
            "approval_policy_hash": _hash_ref(
                "approval_policy_hash", policy.get("policy_hash")
            ),
            "requester_authority": {
                "schema_version": "eos_requester_three_line_authority.v1",
                "authority_hash": resolution.requester_authority_hash,
            },
            "candidate_evidence_hash": candidate_evidence_hash,
            "authority_resolution_hash": resolution.resolution_hash,
            "line_preview_hash": semantic_sha256_hash_ref(line_preview),
            "effective_at": _wire_instant(effective_at),
        }
        return {
            **preview_semantics,
            "preview_hash": semantic_sha256_hash_ref(preview_semantics),
            "approval_policy": dict(policy),
            "required_stages": required_stages,
            "lines": line_preview,
        }

    def select_line(
        self,
        *,
        preview: Mapping[str, Any],
        selection: ApprovalLineSelectionInput,
    ) -> dict[str, Any]:
        if not isinstance(preview, Mapping):
            raise _invalid("preview must be an object")
        if not isinstance(selection, ApprovalLineSelectionInput):
            raise _invalid("selection must be ApprovalLineSelectionInput")
        preview_hash = _hash_ref("preview_hash", preview.get("preview_hash"))
        if _hash_ref("selection.preview_hash", selection.preview_hash) != preview_hash:
            raise _conflict("Approval preview is stale")
        if str(preview.get("proposal_id")) != str(selection.proposal_id):
            raise _conflict("Approval selection proposal does not match its preview")
        if int(preview.get("revision_no", 0)) != _positive_int(
            "revision_no", selection.revision_no
        ):
            raise _conflict("Approval selection revision does not match its preview")
        if self._line_authority is not None:
            return self._select_generic_line(preview=preview, selection=selection)
        required = preview.get("required_stages")
        if not isinstance(required, list) or not required:
            raise _invalid("preview.required_stages must be a non-empty list")
        selected = _selected_approvers(selection.selected_approvers)
        if len(selected) != len(required):
            raise _invalid("Exactly one approver must be selected for every stage")
        admitted: list[dict[str, Any]] = []
        for expected_order, stage in enumerate(required, start=1):
            if (
                not isinstance(stage, Mapping)
                or stage.get("stage_order") != expected_order
            ):
                raise _invalid("Preview stages are malformed or unordered")
            choice = selected[expected_order - 1]
            if choice["stage_order"] != expected_order:
                raise _invalid("Selected approvers must be contiguous and ordered")
            candidates = stage.get("candidates")
            if not isinstance(candidates, list):
                raise _invalid("Preview candidate evidence is malformed")
            match = next(
                (
                    item
                    for item in candidates
                    if isinstance(item, Mapping)
                    and item.get("subject_id") == choice["subject_id"]
                ),
                None,
            )
            if match is None:
                raise _denied("Selected approver is not in the fresh OA candidate set")
            admitted.append(
                {
                    "stage_order": expected_order,
                    "position_type": str(stage["position_type"]),
                    "subject_id": choice["subject_id"],
                    "display_name": str(match["display_name"]),
                    "authority_hash": _hash_ref(
                        "authority_hash", match.get("authority_hash")
                    ),
                }
            )
        semantics = {
            "schema_version": "eos_business_proposal_approval_line.v1",
            "tenant_id": str(preview["tenant_id"]),
            "proposal_id": str(preview["proposal_id"]),
            "revision_no": int(preview["revision_no"]),
            "preview_hash": preview_hash,
            "approval_policy_id": str(preview["approval_policy_id"]),
            "approval_policy_hash": _hash_ref(
                "approval_policy_hash", preview.get("approval_policy_hash")
            ),
            "candidate_evidence_hash": _hash_ref(
                "candidate_evidence_hash", preview.get("candidate_evidence_hash")
            ),
            "approvers": admitted,
        }
        return {**semantics, "approval_line_hash": semantic_sha256_hash_ref(semantics)}

    def _select_generic_line(
        self,
        *,
        preview: Mapping[str, Any],
        selection: ApprovalLineSelectionInput,
    ) -> dict[str, Any]:
        if self._line_revisions is None:
            raise _unavailable("Approval line revision persistence is unavailable")
        policy = preview.get("approval_policy")
        if not isinstance(policy, Mapping):
            raise _invalid("preview.approval_policy is unavailable")
        principal_selections = _generic_principal_selections(preview, selection)
        references = _generic_reference_selections(selection.selected_references)
        try:
            resolution = self._line_authority.resolve(
                ApprovalLineAuthorityRequest(
                    tenant_id=str(preview["tenant_id"]),
                    company_id=str(preview["company_id"]),
                    project_ids=tuple(str(item) for item in preview["project_ids"]),
                    requester_subject_id=str(preview["requester_subject_id"]),
                    policy=policy,
                    effective_at=_instant_from_wire(preview.get("effective_at")),
                    principal_selections=principal_selections,
                    references=references,
                )
            )
            frozen = self._line_revisions.freeze(
                ApprovalLineRevisionInput(
                    tenant_id=str(preview["tenant_id"]),
                    line_revision_id=business_proposal_approval_line_revision_id(
                        str(preview["proposal_id"]), int(preview["revision_no"])
                    ),
                    idempotency_key=(
                        "business-proposal:"
                        f"{preview['proposal_id']}:revision:{preview['revision_no']}:line"
                    ),
                    document_kind="BUSINESS_PROPOSAL",
                    document_id=str(preview["proposal_id"]),
                    document_revision=int(preview["revision_no"]),
                    document_hash=_hash_ref(
                        "content_hash", preview.get("content_hash")
                    ),
                    approval_policy_id=str(preview["approval_policy_id"]),
                    policy_version=int(preview["approval_policy_version"]),
                    policy_hash=_hash_ref(
                        "approval_policy_hash", preview.get("approval_policy_hash")
                    ),
                    requester_subject_id=str(preview["requester_subject_id"]),
                    requester_org_authority_hash=resolution.requester_authority_hash,
                    entries=resolution.entries,
                    created_by=str(preview["requester_subject_id"]),
                )
            )
        except EosApprovalLineAuthorityError as exc:
            raise _authority_error(exc) from exc
        except EosApprovalLineError as exc:
            raise EosBusinessProposalApprovalError(
                exc.error_code,
                exc.detail,
                status_code=exc.status_code,
                retryable=exc.status_code == 503,
            ) from exc
        candidate_sets = [dict(item) for item in resolution.candidate_sets]
        approvers = [
            _legacy_approver(stage_order, entry, candidate_sets)
            for stage_order, entry in enumerate(
                (
                    item
                    for item in resolution.entries
                    if item.line_type == "APPROVAL"
                ),
                start=1,
            )
        ]
        semantics = {
            "schema_version": "eos_business_proposal_approval_line.v2",
            "tenant_id": str(preview["tenant_id"]),
            "proposal_id": str(preview["proposal_id"]),
            "revision_no": int(preview["revision_no"]),
            "preview_hash": str(preview["preview_hash"]),
            "approval_policy_id": str(preview["approval_policy_id"]),
            "approval_policy_hash": str(preview["approval_policy_hash"]),
            "candidate_evidence_hash": str(preview["candidate_evidence_hash"]),
            "line_revision_id": frozen["line_revision_id"],
            "line_revision_hash": frozen["semantic_hash"],
            "approvers": approvers,
            "entries": frozen["entries"],
            "replay": bool(frozen.get("replay")),
        }
        return {**semantics, "approval_line_hash": frozen["semantic_hash"]}

    def _requester_relative_stages(
        self,
        *,
        tenant_id: str,
        requester_subject_id: str,
        stages: Sequence[Mapping[str, Any]],
        effective_at: datetime,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        if self._requester_authority is None:
            return [dict(stage) for stage in stages], {
                "schema_version": "eos_requester_relative_approval_route.v1",
                "resolution": "COMPATIBILITY_UNAVAILABLE",
                "requester_position_type": None,
                "authority_hash": None,
            }
        try:
            authority = self._requester_authority.get_requester_authority(
                tenant_id=tenant_id,
                subject_id=requester_subject_id,
                effective_at=effective_at,
            )
        except Exception as exc:
            if isinstance(exc, EosBusinessProposalApprovalError):
                raise
            raise _unavailable("OA requester leadership authority is unavailable") from exc
        if authority.get("status") != "ACTIVE":
            raise _denied("Requester membership is not active")
        roles = authority.get("leadership_position_types", authority.get("roles"))
        if not isinstance(roles, Sequence) or isinstance(roles, (str, bytes)):
            raise _unavailable("OA requester leadership authority is malformed")
        leadership = sorted(
            {
                str(role)
                for role in roles
                if str(role) in _BUSINESS_APPROVAL_LADDER
            },
            key=_BUSINESS_APPROVAL_LADDER.index,
        )
        requester_position = leadership[-1] if leadership else None
        retained = [dict(stage) for stage in stages]
        if requester_position is not None:
            requester_rank = _BUSINESS_APPROVAL_LADDER.index(requester_position)
            retained = [
                dict(stage)
                for stage in stages
                if _BUSINESS_APPROVAL_LADDER.index(str(stage["position_type"]))
                > requester_rank
            ]
        if not retained:
            raise _denied(
                "Approval policy does not provide an authority above the requester"
            )
        normalized = [
            {**stage, "stage_order": order}
            for order, stage in enumerate(retained, start=1)
        ]
        evidence = {
            "schema_version": "eos_requester_relative_approval_route.v1",
            "resolution": "OA_MEMBERSHIP",
            "requester_position_type": requester_position,
            "membership_revision": _positive_int(
                "requester_authority.membership_revision",
                authority.get("membership_revision"),
            ),
            "authority_hash": _hash_ref(
                "requester_authority.authority_hash",
                authority.get("authority_hash"),
            ),
            "policy_route": [str(stage["position_type"]) for stage in stages],
            "executable_route": [
                str(stage["position_type"]) for stage in normalized
            ],
        }
        return normalized, evidence

    def _normalize_amount(
        self,
        *,
        tenant_id: str,
        company_id: str,
        revision: Mapping[str, Any],
        functional_currency: str,
        effective_at: datetime,
    ) -> dict[str, Any]:
        original_currency = _currency(
            "original_currency", revision.get("original_currency")
        )
        original_amount = _money("requested_amount", revision.get("requested_amount"))
        if original_currency == functional_currency:
            evidence = {
                "schema_version": "eos_business_proposal_amount_normalization.v1",
                "original_amount": _amount_text(original_amount),
                "original_currency": original_currency,
                "functional_currency": functional_currency,
                "normalized_amount": _amount_text(original_amount),
                "conversion_kind": "IDENTITY",
                "rate_snapshot_id": None,
                "rate_snapshot_hash": None,
            }
        else:
            try:
                snapshot = self._fx_rates.resolve_rate(
                    tenant_id=tenant_id,
                    company_id=company_id,
                    purpose="TRANSACTION",
                    base_currency=original_currency,
                    quote_currency=functional_currency,
                    desired_rate_date=effective_at.date(),
                    as_of=effective_at,
                )
            except Exception as exc:
                if isinstance(exc, EosBusinessProposalApprovalError):
                    raise
                raise _unavailable("Trusted FX RateSnapshot is unavailable") from exc
            rate = _positive_decimal("normalized_rate", snapshot.get("normalized_rate"))
            quote_unit = _positive_decimal("quote_unit", snapshot.get("quote_unit"))
            normalized_amount = (original_amount * rate / quote_unit).quantize(
                _MONEY_QUANTUM, rounding=ROUND_HALF_UP
            )
            evidence = {
                "schema_version": "eos_business_proposal_amount_normalization.v1",
                "original_amount": _amount_text(original_amount),
                "original_currency": original_currency,
                "functional_currency": functional_currency,
                "normalized_amount": _amount_text(normalized_amount),
                "conversion_kind": "FX_SNAPSHOT",
                "rate_snapshot_id": str(snapshot.get("rate_snapshot_id")),
                "rate_snapshot_hash": _hash_ref(
                    "snapshot_hash", snapshot.get("snapshot_hash")
                ),
                "rate": _amount_text(rate),
                "quote_unit": _amount_text(quote_unit),
                "selected_rate_date": str(snapshot.get("selected_rate_date")),
            }
        return {**evidence, "calculation_hash": semantic_sha256_hash_ref(evidence)}

    def _resolve_consistent_policy(
        self,
        *,
        tenant_id: str,
        revision: Mapping[str, Any],
        normalized_amount: Decimal,
        risk_level: str | None,
        effective_at: datetime,
    ) -> dict[str, Any]:
        project_ids = tuple(str(item) for item in revision["project_ids"])
        selectors: tuple[str | None, ...] = project_ids or (None,)
        resolved: list[dict[str, Any]] = []
        for project_id in selectors:
            policy = self._policies.resolve_policy(
                ApprovalPolicySelection(
                    tenant_id=tenant_id,
                    approval_domain="BUSINESS_FORMAL",
                    risk_level=risk_level,
                    amount=normalized_amount,
                    transaction_type=str(revision["transaction_type"]),
                    effective_at=effective_at,
                    project_id=project_id,
                )
            )
            if policy is None:
                raise _unavailable("No active approval policy matches the proposal")
            resolved.append(policy)
        hashes = {
            _hash_ref("policy_hash", item.get("policy_hash")) for item in resolved
        }
        if len(hashes) != 1:
            raise _conflict(
                "Project-set proposal does not resolve to one approval policy"
            )
        return resolved[0]

    def _eligible_candidates(
        self,
        *,
        tenant_id: str,
        company_id: str,
        project_ids: Sequence[str],
        requester_subject_id: str,
        stage: Mapping[str, Any],
        effective_at: datetime,
    ) -> list[dict[str, Any]]:
        try:
            raw = self._candidates.list_eligible_candidates(
                tenant_id=tenant_id,
                company_id=company_id,
                project_ids=project_ids,
                position_type=str(stage["position_type"]),
                effective_at=effective_at,
                requester_subject_id=requester_subject_id,
            )
        except Exception as exc:
            if isinstance(exc, EosBusinessProposalApprovalError):
                raise
            raise _unavailable(
                "OA approver candidate authority is unavailable"
            ) from exc
        eligible: list[dict[str, Any]] = []
        seen: set[str] = set()
        for value in raw:
            if not isinstance(value, Mapping) or value.get("active") is not True:
                continue
            subject_id = _scoped_id("candidate.subject_id", value.get("subject_id"))
            if subject_id in seen or (
                stage.get("separation_policy") == "REQUESTER_EXCLUDED"
                and subject_id == requester_subject_id
            ):
                continue
            if str(value.get("position_type")) != str(stage["position_type"]):
                continue
            seen.add(subject_id)
            eligible.append(
                {
                    "subject_id": subject_id,
                    "display_name": _bounded(
                        "candidate.display_name", value.get("display_name"), 256
                    ),
                    "position_type": str(stage["position_type"]),
                    "authority_hash": _hash_ref(
                        "candidate.authority_hash", value.get("authority_hash")
                    ),
                }
            )
        return sorted(
            eligible, key=lambda item: (item["display_name"], item["subject_id"])
        )


def business_proposal_approval_line_revision_id(
    proposal_id: str, revision_no: int
) -> str:
    proposal = _scoped_id("proposal_id", proposal_id)
    revision = _positive_int("revision_no", revision_no)
    return str(
        uuid5(
            NAMESPACE_URL,
            "https://nex-platform.local/eos/business-proposal/approval-line/"
            f"{proposal}/{revision}",
        )
    )


def _preview_entry(entry, candidate_sets: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    candidates = next(
        (
            list(item["candidates"])
            for item in candidate_sets
            if item["line_type"] == entry.line_type
            and int(item["line_order"]) == entry.line_order
        ),
        [],
    )
    return {
        "line_type": entry.line_type,
        "line_order": entry.line_order,
        "execution_order": entry.execution_order,
        "routing_mode": entry.routing_mode,
        "mandatory": entry.mandatory,
        "position_type": entry.position_type,
        "authority_role": entry.authority_role,
        "reason_code": (
            "ORGANIZATION_HIERARCHY"
            if entry.line_type == "APPROVAL"
            else "FUNCTIONAL_AUTHORITY"
        ),
        "candidates": candidates,
    }


def _generic_principal_selections(
    preview: Mapping[str, Any], selection: ApprovalLineSelectionInput
) -> tuple[ApprovalLinePrincipalSelection, ...]:
    lines = preview.get("lines")
    if not isinstance(lines, Mapping):
        raise _invalid("preview.lines is unavailable")
    approval_lines = lines.get("approval")
    consent_lines = lines.get("consent")
    if not isinstance(approval_lines, list) or not isinstance(consent_lines, list):
        raise _invalid("preview approval lines are malformed")
    selected_approvers = _selected_approvers(selection.selected_approvers)
    if len(selected_approvers) != len(approval_lines):
        raise _invalid("Exactly one approver must be selected for every stage")
    result: list[ApprovalLinePrincipalSelection] = []
    for stage_order, (selected, line) in enumerate(
        zip(selected_approvers, approval_lines, strict=True), start=1
    ):
        if selected["stage_order"] != stage_order or not isinstance(line, Mapping):
            raise _invalid("Selected approvers must be contiguous and ordered")
        candidates = line.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise _invalid("Preview approval candidates are malformed")
        chosen = next(
            (
                item
                for item in candidates
                if isinstance(item, Mapping)
                and item.get("subject_id") == selected["subject_id"]
            ),
            None,
        )
        if chosen is None:
            raise _denied("Selected approver is not in the fresh OA candidate set")
        if selected["subject_id"] != candidates[0].get("subject_id"):
            reason = _bounded(
                "manual_change_reason",
                next(
                    (
                        item.get("manual_change_reason")
                        for item in selection.selected_approvers
                        if isinstance(item, Mapping)
                        and int(item.get("stage_order", 0)) == stage_order
                    ),
                    None,
                ),
                1000,
            )
            result.append(
                ApprovalLinePrincipalSelection(
                    line_type="APPROVAL",
                    line_order=int(line["line_order"]),
                    subject_id=selected["subject_id"],
                    manual_change_reason=reason,
                )
            )
    consent_selections = _selected_consents(selection.selected_consents)
    consent_by_order = {item["line_order"]: item for item in consent_selections}
    known_consent_orders = {
        int(item["line_order"])
        for item in consent_lines
        if isinstance(item, Mapping)
    }
    if set(consent_by_order) - known_consent_orders:
        raise _invalid("Selected consent does not match the approval policy")
    for line in consent_lines:
        if not isinstance(line, Mapping):
            raise _invalid("Preview consent line is malformed")
        selected = consent_by_order.get(int(line["line_order"]))
        if selected is None:
            continue
        candidates = line.get("candidates")
        if not isinstance(candidates, list) or not any(
            isinstance(item, Mapping)
            and item.get("subject_id") == selected["subject_id"]
            for item in candidates
        ):
            raise _denied("Selected consenter is not in the fresh OA candidate set")
        result.append(
            ApprovalLinePrincipalSelection(
                line_type="CONSENT",
                line_order=int(line["line_order"]),
                subject_id=selected["subject_id"],
                manual_change_reason=selected["manual_change_reason"],
            )
        )
    return tuple(result)


def _selected_consents(values: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise _invalid("selected_consents must be a list")
    result: list[dict[str, Any]] = []
    seen: set[int] = set()
    for value in values:
        if not isinstance(value, Mapping):
            raise _invalid("selected_consents entries must be objects")
        line_order = _positive_int("line_order", value.get("line_order"))
        if line_order in seen:
            raise _invalid("selected_consents line_order must be unique")
        seen.add(line_order)
        result.append(
            {
                "line_order": line_order,
                "subject_id": _scoped_id("subject_id", value.get("subject_id")),
                "manual_change_reason": _bounded(
                    "manual_change_reason", value.get("manual_change_reason"), 1000
                ),
            }
        )
    return result


def _generic_reference_selections(
    values: Sequence[Mapping[str, Any]],
) -> tuple[ApprovalLineReferenceSelection, ...]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise _invalid("selected_references must be a list")
    result: list[ApprovalLineReferenceSelection] = []
    for value in values:
        if not isinstance(value, Mapping):
            raise _invalid("selected_references entries must be objects")
        reason = value.get("manual_change_reason")
        result.append(
            ApprovalLineReferenceSelection(
                subject_id=_scoped_id("reference.subject_id", value.get("subject_id")),
                manual_change_reason=(
                    _bounded("manual_change_reason", reason, 1000)
                    if reason is not None
                    else None
                ),
            )
        )
    return tuple(result)


def _legacy_approver(
    stage_order: int,
    entry,
    candidate_sets: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    candidates = next(
        (
            item["candidates"]
            for item in candidate_sets
            if item["line_type"] == "APPROVAL"
            and int(item["line_order"]) == entry.line_order
        ),
        (),
    )
    chosen = next(
        (
            item
            for item in candidates
            if item.get("subject_id") == entry.principal_ref
        ),
        None,
    )
    if chosen is None:
        raise _unavailable("Frozen approver candidate evidence is unavailable")
    return {
        "stage_order": stage_order,
        "position_type": str(entry.position_type),
        "subject_id": str(entry.principal_ref),
        "display_name": str(chosen["display_name"]),
        "authority_hash": str(entry.authority_hash),
    }


def _instant_from_wire(value: object) -> datetime:
    if not isinstance(value, str):
        raise _invalid("preview.effective_at is malformed")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise _invalid("preview.effective_at is malformed") from exc
    return _instant(parsed)


def _authority_error(
    exc: EosApprovalLineAuthorityError,
) -> EosBusinessProposalApprovalError:
    return EosBusinessProposalApprovalError(
        exc.error_code,
        exc.detail,
        status_code=exc.status_code,
        retryable=exc.status_code == 503,
    )


def _revision(proposal: Mapping[str, Any]) -> Mapping[str, Any]:
    revision = proposal.get("current_revision")
    if not isinstance(revision, Mapping):
        raise _invalid("Business proposal revision is unavailable")
    return revision


def _stages(policy: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = policy.get("stages")
    if not isinstance(raw, list) or not raw or len(raw) > 4:
        raise _invalid("Approval policy stages are unavailable")
    stages: list[dict[str, Any]] = []
    positions: list[int] = []
    for expected, value in enumerate(raw, start=1):
        if (
            not isinstance(value, Mapping)
            or int(value.get("stage_order", 0)) != expected
        ):
            raise _invalid("Approval policy stages must be contiguous and ordered")
        if int(value.get("quorum_count", 0)) != 1:
            raise _invalid("Business proposal stages require quorum_count=1")
        if (
            str(value.get("line_type") or "APPROVAL") != "APPROVAL"
            or str(value.get("routing_mode") or "ORGANIZATION_LADDER")
            != "ORGANIZATION_LADDER"
            or value.get("authority_role") is not None
            or int(value.get("line_order") or expected) != expected
        ):
            raise _invalid(
                "Business proposal approval stages must use the approval line"
            )
        position_type = _scoped_id("position_type", value.get("position_type"))
        if position_type not in _BUSINESS_APPROVAL_LADDER:
            raise _invalid("Business proposal approval stages must end at CEO")
        positions.append(_BUSINESS_APPROVAL_LADDER.index(position_type))
        stages.append(
            {
                "stage_order": expected,
                "position_type": position_type,
                "quorum_count": 1,
                "separation_policy": str(value.get("separation_policy")),
            }
        )
    if positions != sorted(set(positions)):
        raise _invalid("Approval policy stages must follow the leadership ladder")
    return stages


def _selected_approvers(values: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise _invalid("selected_approvers must be a list")
    result: list[dict[str, Any]] = []
    for value in values:
        if not isinstance(value, Mapping):
            raise _invalid("selected_approvers entries must be objects")
        result.append(
            {
                "stage_order": _positive_int("stage_order", value.get("stage_order")),
                "subject_id": _scoped_id("subject_id", value.get("subject_id")),
            }
        )
    return result


def _instant(value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("effective_at must be timezone-aware")
    return value.astimezone(UTC)


def _currency(field: str, value: object) -> str:
    result = str(value or "").strip().upper()
    if not _CURRENCY.fullmatch(result):
        raise _invalid(f"{field} must be an ISO currency code")
    return result


def _money(field: str, value: object) -> Decimal:
    try:
        result = Decimal(str(value)).quantize(_MONEY_QUANTUM, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise _invalid(f"{field} must be a monetary amount") from exc
    if not result.is_finite() or result <= 0:
        raise _invalid(f"{field} must be positive")
    return result


def _positive_decimal(field: str, value: object) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise _invalid(f"{field} must be a decimal") from exc
    if not result.is_finite() or result <= 0:
        raise _invalid(f"{field} must be positive")
    return result


def _amount_text(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _positive_int(field: str, value: object) -> int:
    if isinstance(value, bool):
        raise _invalid(f"{field} must be a positive integer")
    try:
        result = int(value)
    except (ValueError, TypeError) as exc:
        raise _invalid(f"{field} must be a positive integer") from exc
    if result <= 0:
        raise _invalid(f"{field} must be a positive integer")
    return result


def _scoped_id(field: str, value: object) -> str:
    result = str(value or "").strip()
    if not _SCOPED_ID.fullmatch(result):
        raise _invalid(f"{field} is invalid")
    return result


def _optional_scoped_id(field: str, value: object) -> str | None:
    if value is None:
        return None
    return _scoped_id(field, value)


def _bounded(field: str, value: object, maximum: int) -> str:
    result = str(value or "").strip()
    if not result or len(result) > maximum:
        raise _invalid(f"{field} is invalid")
    return result


def _hash_ref(field: str, value: object) -> str:
    try:
        return validate_hash_ref(value)
    except ValueError as exc:
        raise _invalid(f"{field} is invalid") from exc


def _wire_instant(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _invalid(detail: str) -> EosBusinessProposalApprovalError:
    return EosBusinessProposalApprovalError(
        "BUSINESS_PROPOSAL_APPROVAL_INVALID", detail, status_code=422
    )


def _not_found(detail: str) -> EosBusinessProposalApprovalError:
    return EosBusinessProposalApprovalError(
        "BUSINESS_PROPOSAL_APPROVAL_NOT_FOUND", detail, status_code=404
    )


def _conflict(detail: str) -> EosBusinessProposalApprovalError:
    return EosBusinessProposalApprovalError(
        "BUSINESS_PROPOSAL_APPROVAL_CONFLICT", detail, status_code=409
    )


def _denied(detail: str) -> EosBusinessProposalApprovalError:
    return EosBusinessProposalApprovalError(
        "BUSINESS_PROPOSAL_APPROVAL_DENIED", detail, status_code=403
    )


def _unavailable(detail: str) -> EosBusinessProposalApprovalError:
    return EosBusinessProposalApprovalError(
        "BUSINESS_PROPOSAL_APPROVAL_UNAVAILABLE",
        detail,
        status_code=503,
        retryable=True,
    )
