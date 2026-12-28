"""Governed source review reuses immutable electronic documents and WC decisions."""

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from itertools import pairwise

from nex_runtime.organization_history_contracts import (
    HISTORY_DOCUMENT_TYPE,
    HISTORY_HANDLER,
    HISTORY_MANAGE_SCOPE,
    HISTORY_PAYLOAD_FIELD,
    HISTORY_PAYLOAD_LIMIT,
    HISTORY_READ_SCOPE,
    HISTORY_REVIEW_SCOPE,
    HISTORY_SOURCE_INPUT_ADAPTER,
    HISTORY_SUBMIT_SCOPE,
    history_document_template,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from .accounting_approval import EOS_SCOPED_APPROVAL_DECISION_TABLE
from .authorization import AuthorizationSubjectDenied
from .electronic_approval_catalog import (
    candidate_definition_input,
    catalog_transition_is_replay,
)
from .electronic_approval_documents import (
    EOS_EA_DOCUMENT_TABLE,
    ElectronicApprovalDocumentRevisionInput,
    _revision_payload,
    electronic_document_decision_receipt_hash,
    electronic_document_subject_hash,
)
from .electronic_approval_inventory import GOVERNED_ELECTRONIC_APPROVAL_EXTENSIONS
from .electronic_approval_workflow import _stages
from .employee_directory import SqlAlchemyEosEmployeeDirectoryRepository
from .organization import EOS_ORG_UNIT_TABLE, SqlAlchemyEosOrganizationRepository
from .organization_historical_authorization import (
    normalize_effective_authorization_revision,
)
from .organization_history import _organization_ancestors
from .scoped_approvals import EOS_SCOPED_APPROVAL_CASE_TABLE


class HistoryAdmissionError(ValueError):
    def __init__(self, code, detail, status_code=409):
        super().__init__(detail)
        self.error_code, self.detail, self.status_code = code, detail, status_code
        self.retryable = status_code == 503


def require_history_definition(definition):
    if (
        definition["document_type_code"] != HISTORY_DOCUMENT_TYPE
        or definition["handler_key"] != HISTORY_HANDLER
        or definition["oa_action"] != HISTORY_SUBMIT_SCOPE
        or definition["template_definition"] != history_document_template()
    ):
        raise ValueError(
            "Organization history definition must use the typed handler/template"
        )


def parse_history_payload(payload):
    if set(payload) != {HISTORY_PAYLOAD_FIELD}:
        raise ValueError("Only the typed history input is accepted")
    raw = payload[HISTORY_PAYLOAD_FIELD]
    if not isinstance(raw, str) or len(raw) > HISTORY_PAYLOAD_LIMIT:
        raise ValueError("Historical input exceeds the admitted document bound")
    return HISTORY_SOURCE_INPUT_ADAPTER.validate_json(raw)


def history_payload(source):
    raw = source.model_dump_json()
    if len(raw) > HISTORY_PAYLOAD_LIMIT:
        raise ValueError("Historical input exceeds the admitted document bound")
    return {HISTORY_PAYLOAD_FIELD: raw}


def validate_history_source(session, *, tenant, company, source, now):
    if source.valid_until > now:
        raise HistoryAdmissionError(
            "EOS_HISTORY_FUTURE_DENIED",
            "Future source intervals are not historical",
            422,
        )
    if source.supersedes_document_id is not None:
        previous = session.scalar(
            select(EOS_EA_DOCUMENT_TABLE.c.document_id).where(
                EOS_EA_DOCUMENT_TABLE.c.tenant_id == tenant,
                EOS_EA_DOCUMENT_TABLE.c.company_id == str(company),
                EOS_EA_DOCUMENT_TABLE.c.document_id
                == str(source.supersedes_document_id),
                EOS_EA_DOCUMENT_TABLE.c.document_type_code == HISTORY_DOCUMENT_TYPE,
                EOS_EA_DOCUMENT_TABLE.c.state == "APPROVED",
            )
        )
        if previous is None:
            raise HistoryAdmissionError(
                "EOS_HISTORY_PREDECESSOR_UNPROVEN",
                "Correction requires an approved same-company source",
            )
    root = (
        session.execute(
            select(EOS_ORG_UNIT_TABLE).where(
                EOS_ORG_UNIT_TABLE.c.tenant_id == tenant,
                EOS_ORG_UNIT_TABLE.c.org_unit_id == str(source.root_org_unit_id),
            )
        )
        .mappings()
        .one_or_none()
    )
    # Resolve the company by its owner mapping, never by a supplied name.
    from .legal_entities import EOS_LEGAL_ENTITY_TABLE

    legal = (
        session.execute(
            select(EOS_LEGAL_ENTITY_TABLE).where(
                EOS_LEGAL_ENTITY_TABLE.c.tenant_id == tenant,
                EOS_LEGAL_ENTITY_TABLE.c.company_id == str(company),
            )
        )
        .mappings()
        .one_or_none()
    )
    if (
        root is None
        or legal is None
        or root["org_unit_type"] != "COMPANY"
        or root["org_unit_code"] != legal["company_code"]
    ):
        raise HistoryAdmissionError(
            "EOS_HISTORY_COMPANY_DENIED",
            "Stable source root does not resolve to this company",
            403,
        )
    unit_ids = {str(item.org_unit_id) for item in source.organizations}
    known = set(
        session.scalars(
            select(EOS_ORG_UNIT_TABLE.c.org_unit_id).where(
                EOS_ORG_UNIT_TABLE.c.tenant_id == tenant,
                EOS_ORG_UNIT_TABLE.c.org_unit_id.in_(unit_ids),
            )
        )
    )
    if known != unit_ids:
        raise HistoryAdmissionError(
            "EOS_HISTORY_IDENTITY_UNPROVEN",
            "Every source unit requires a stable Tenant identity",
        )
    employees = SqlAlchemyEosEmployeeDirectoryRepository(
        sessionmaker(bind=session.connection(), join_transaction_mode="rollback_only")
    )
    if any(
        employees.get_profile(tenant_id=tenant, subject_id=subject) is None
        for subject in source.population_subject_ids
    ):
        raise HistoryAdmissionError(
            "EOS_HISTORY_IDENTITY_UNPROVEN",
            "Every historical person requires a stable employee identity",
        )
    boundaries = sorted(
        {
            source.valid_from,
            source.valid_until,
            *(
                at
                for item in (
                    *source.organizations,
                    *source.memberships,
                    *source.leadership,
                )
                for at in (item.valid_from, item.valid_until)
            ),
        }
    )
    for start, _end in pairwise(boundaries):
        active = {}
        seen = set()
        for unit in source.organizations:
            if unit.valid_from <= start < unit.valid_until:
                key = str(unit.org_unit_id)
                if key in seen:
                    raise HistoryAdmissionError(
                        "EOS_HISTORY_CONFLICT", "Overlapping unit facts are ambiguous"
                    )
                seen.add(key)
                if (key == str(source.root_org_unit_id)) != (
                    unit.org_unit_type == "COMPANY"
                ):
                    raise HistoryAdmissionError(
                        "EOS_HISTORY_COMPANY_DENIED",
                        "Only the stable source root may represent this company",
                        403,
                    )
                if unit.status == "ACTIVE":
                    active[key] = {
                        "org_unit_id": key,
                        "parent_org_unit_id": str(unit.parent_org_unit_id)
                        if unit.parent_org_unit_id
                        else None,
                    }
        root_fact = active.get(str(source.root_org_unit_id))
        if root_fact is None or root_fact["parent_org_unit_id"] is not None:
            raise HistoryAdmissionError(
                "EOS_HISTORY_COVERAGE_INCOMPLETE",
                "Source root must cover the complete claimed interval",
            )
        for fact in source.organizations:
            if fact.valid_from <= start < fact.valid_until and fact.status == "ACTIVE":
                node = active[str(fact.org_unit_id)]
                chain = _organization_ancestors(active, node)
                if str(source.root_org_unit_id) not in {
                    node["org_unit_id"],
                    *(item["org_unit_id"] for item in chain),
                }:
                    raise HistoryAdmissionError(
                        "EOS_HISTORY_COMPANY_DENIED",
                        "Source graph leaves the reviewed company",
                        403,
                    )
        primaries = set()
        for fact in (*source.memberships, *source.leadership):
            if fact.valid_from <= start < fact.valid_until:
                if str(fact.org_unit_id) not in active:
                    raise HistoryAdmissionError(
                        "EOS_HISTORY_COVERAGE_INCOMPLETE",
                        "Membership/leadership lacks a proven active organization",
                    )
                if getattr(fact, "membership_kind", None) == "PRIMARY":
                    if fact.subject_id in primaries:
                        raise HistoryAdmissionError(
                            "EOS_HISTORY_CONFLICT", "Primary membership overlaps"
                        )
                    primaries.add(fact.subject_id)


def require_history_reviewer(
    session, *, document, authorization, actor, now, case, stage
):
    if document is None or document["document_type_code"] != HISTORY_DOCUMENT_TYPE:
        return
    if HISTORY_REVIEW_SCOPE not in authorization.get("scopes", []):
        raise HistoryAdmissionError(
            "EOS_HISTORY_REVIEW_DENIED",
            "Current history-review authority is required",
            403,
        )
    current_company(
        session,
        tenant=document["tenant_id"],
        actor=actor,
        company=document["company_id"],
        now=now,
    )
    if stage.get("line_type", "APPROVAL") == "APPROVAL":
        scoped = sessionmaker(
            bind=session.connection(), join_transaction_mode="rollback_only"
        )
        assignments = SqlAlchemyEosOrganizationRepository(
            scoped
        ).resolve_active_leadership_assignments(
            tenant_id=document["tenant_id"],
            subject_id=actor,
            effective_at=now,
        )
        if case["target_role_ref"] not in {
            item["position_type"] for item in assignments
        }:
            raise HistoryAdmissionError(
                "EOS_HISTORY_REVIEW_DENIED",
                "Current EOS leadership must match the policy stage",
                403,
            )
    definition = document["current_revision"]
    source = parse_history_payload(definition["payload"])
    validate_history_source(
        session,
        tenant=document["tenant_id"],
        company=document["company_id"],
        source=source,
        now=now,
    )


def current_company(session, *, tenant, actor, company, now):
    scoped = sessionmaker(
        bind=session.connection(), join_transaction_mode="rollback_only"
    )
    profile = SqlAlchemyEosEmployeeDirectoryRepository(scoped).get_profile(
        tenant_id=tenant, subject_id=actor
    )
    if profile is None or profile["status"] != "ACTIVE":
        raise HistoryAdmissionError(
            "EOS_HISTORY_ACTOR_DENIED", "Active employee identity is required", 403
        )
    context = SqlAlchemyEosOrganizationRepository(
        scoped
    ).resolve_subject_company_context(
        tenant_id=tenant,
        subject_id=actor,
        effective_at=now,
    )
    if context["company_id"] != str(company):
        raise HistoryAdmissionError(
            "EOS_HISTORY_COMPANY_DENIED", "Current company authority differs", 403
        )


class EosOrganizationHistoryAdmissionService:
    def __init__(
        self,
        sessions,
        authorization,
        *,
        catalog,
        documents,
        policies,
        clock=lambda: datetime.now(UTC),
    ):
        self.sessions, self.authorization = sessions, authorization
        self.catalog, self.documents, self.policies = catalog, documents, policies
        self.clock = clock

    def authorize(self, tenant, actor, scope, company):
        try:
            value = self.authorization.effective_authorization(
                tenant_id=tenant, subject_id=actor
            )
        except AuthorizationSubjectDenied as exc:
            raise HistoryAdmissionError(
                "EOS_HISTORY_ACTOR_DENIED", "OA denied current actor", 403
            ) from exc
        except Exception as exc:
            raise HistoryAdmissionError(
                "EOS_HISTORY_AUTHORIZATION_UNAVAILABLE", "OA authority unavailable", 503
            ) from exc
        if (
            not isinstance(value, Mapping)
            or value.get("tenant_id") != tenant
            or value.get("subject_id") != actor
            or value.get("active") is not True
            or not isinstance(value.get("scopes"), (list, tuple, set, frozenset))
            or scope not in value.get("scopes", [])
        ):
            raise HistoryAdmissionError(
                "EOS_HISTORY_ACTION_DENIED",
                "Current explicit history action is required",
                403,
            )
        try:
            revision = normalize_effective_authorization_revision(
                value.get("revision_hash")
            )
        except ValueError as exc:
            raise HistoryAdmissionError(
                "EOS_HISTORY_AUTHORIZATION_INVALID", "OA revision is invalid", 503
            ) from exc
        with self.sessions() as session:
            current_company(
                session, tenant=tenant, actor=actor, company=company, now=self.clock()
            )
        return revision

    def policy(self, tenant, policy_id):
        value = self.policies.get_policy(
            tenant_id=tenant, approval_policy_id=str(policy_id)
        )
        now = self.clock()
        if (
            value is None
            or value["status"] != "ACTIVE"
            or value["approval_domain"] != "BUSINESS_FORMAL"
            or value["selector"]["project_id"] is not None
            or value["selector"]["account_id"] is not None
            or value["selector"]["transaction_type"]
            not in (None, "DOCUMENT_SIGNOFF", HISTORY_DOCUMENT_TYPE)
        ):
            raise HistoryAdmissionError(
                "EOS_HISTORY_POLICY_DENIED",
                "Current company document-signoff policy is required",
            )
        stages = _stages(value)
        if not any(item["line_type"] == "APPROVAL" for item in stages) or any(
            item["separation_policy"] != "REQUESTER_EXCLUDED" for item in stages
        ):
            raise HistoryAdmissionError(
                "EOS_HISTORY_POLICY_DENIED",
                "Independent human approval is required at every blocking stage",
            )
        for key, predicate in (
            ("effective_from", lambda at: at > now),
            ("effective_until", lambda at: at <= now),
        ):
            if value[key] is not None and predicate(
                datetime.fromisoformat(value[key].replace("Z", "+00:00"))
            ):
                raise HistoryAdmissionError(
                    "EOS_HISTORY_POLICY_DENIED",
                    "Review policy is not currently effective",
                )
        return value

    def publish(self, *, tenant_id, actor_subject_id, command):
        self.authorize(
            tenant_id, actor_subject_id, HISTORY_MANAGE_SCOPE, command.company_id
        )
        self.policy(tenant_id, command.approval_policy_id)
        item = next(
            item
            for item in GOVERNED_ELECTRONIC_APPROVAL_EXTENSIONS
            if item.document_type_code == HISTORY_DOCUMENT_TYPE
        )
        definition = replace(
            candidate_definition_input(
                item,
                tenant_id=tenant_id,
                catalog_version=command.catalog_version,
                actor_subject_id=actor_subject_id,
            ),
            definition_id=str(command.definition_id),
            definition_version=command.definition_version,
            template_definition=history_document_template(),
            handler_key=HISTORY_HANDLER,
            oa_action=HISTORY_SUBMIT_SCOPE,
            approval_policy_ref=str(command.approval_policy_id),
            activation_blockers=(),
        )
        result = self.catalog.append_definition(definition)
        if result["definition_id"] != str(command.definition_id):
            raise HistoryAdmissionError(
                "EOS_HISTORY_DEFINITION_CONFLICT",
                "Definition version belongs to another identity",
            )
        return self.response(
            result,
            tenant_id,
            actor_subject_id,
            command.company_id,
            "PUBLISH_DEFINITION",
        )

    def transition(self, definition_id, *, tenant_id, actor_subject_id, command):
        self.authorize(
            tenant_id, actor_subject_id, HISTORY_MANAGE_SCOPE, command.company_id
        )
        value = self.catalog.get_definition(
            tenant_id=tenant_id, definition_id=str(definition_id)
        )
        if value is None:
            raise HistoryAdmissionError(
                "EOS_HISTORY_DEFINITION_NOT_FOUND", "Definition not found", 404
            )
        require_history_definition(value)
        self.policy(tenant_id, value["approval_policy_ref"])
        result = (
            value
            if catalog_transition_is_replay(value, command, actor_subject_id)
            else self.catalog.transition(
                tenant_id=tenant_id,
                definition_id=str(definition_id),
                expected_version=command.expected_version,
                target_state=command.target_state,
                actor_subject_id=actor_subject_id,
                remaining_blockers=(),
                effective_from=command.effective_from,
                effective_until=command.effective_until,
            )
        )
        return self.response(
            result,
            tenant_id,
            actor_subject_id,
            command.company_id,
            "TRANSITION_DEFINITION",
        )

    def draft(self, *, tenant_id, actor_subject_id, command):
        self.authorize(
            tenant_id, actor_subject_id, HISTORY_SUBMIT_SCOPE, command.company_id
        )
        definition = self.catalog.get_definition(
            tenant_id=tenant_id, definition_id=str(command.definition_id)
        )
        if definition is None:
            raise HistoryAdmissionError(
                "EOS_HISTORY_DEFINITION_NOT_FOUND", "Definition not found", 404
            )
        require_history_definition(definition)
        self.policy(tenant_id, definition["approval_policy_ref"])
        with self.sessions() as session:
            validate_history_source(
                session,
                tenant=tenant_id,
                company=command.company_id,
                source=command.source_input,
                now=self.clock(),
            )
        value = ElectronicApprovalDocumentRevisionInput(
            tenant_id,
            str(command.document_id),
            str(command.revision_id),
            str(command.definition_id),
            str(command.company_id),
            actor_subject_id,
            command.title,
            history_payload(command.source_input),
        )
        if hasattr(command, "expected_revision"):
            previous = self.documents.get_owner(
                tenant_id=tenant_id,
                document_id=str(command.document_id),
                owner_subject_id=actor_subject_id,
            )
            if (
                previous is not None
                and previous["state"] == "DRAFT"
                and previous["current_revision"]["revision_id"]
                == str(command.revision_id)
                and previous["version"] == command.expected_version + 1
                and previous["current_revision_no"] == command.expected_revision + 1
            ):
                expected = _revision_payload(value, definition=definition)
                if (
                    previous["current_revision"]["content_hash"]
                    != expected["content_hash"]
                ):
                    raise HistoryAdmissionError(
                        "EOS_HISTORY_REVISION_CONFLICT",
                        "Revision replay changes immutable content",
                    )
                return self.response(
                    previous, tenant_id, actor_subject_id, command.company_id, "REVISE"
                )
            result = self.documents.revise_draft(
                value,
                expected_version=command.expected_version,
                expected_revision=command.expected_revision,
                actor_subject_id=actor_subject_id,
            )
        else:
            result = self.documents.create_draft(value)
        return self.response(
            result,
            tenant_id,
            actor_subject_id,
            command.company_id,
            "REVISE" if hasattr(command, "expected_revision") else "PROPOSE",
        )

    def get(self, document_id, *, tenant_id, actor_subject_id):
        # Resolve Tenant-scoped identity first, then fresh authority before content.
        with self.sessions() as session:
            row = (
                session.execute(
                    select(EOS_EA_DOCUMENT_TABLE).where(
                        EOS_EA_DOCUMENT_TABLE.c.tenant_id == tenant_id,
                        EOS_EA_DOCUMENT_TABLE.c.document_id == str(document_id),
                        EOS_EA_DOCUMENT_TABLE.c.document_type_code
                        == HISTORY_DOCUMENT_TYPE,
                    )
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            raise HistoryAdmissionError(
                "EOS_HISTORY_NOT_FOUND", "Historical review not found", 404
            )
        access_revision = self.authorize(
            tenant_id, actor_subject_id, HISTORY_READ_SCOPE, row["company_id"]
        )
        document = self.documents.get_owner(
            tenant_id=tenant_id,
            document_id=str(document_id),
            owner_subject_id=row["owner_subject_id"],
        )
        definition = self.catalog.get_definition(
            tenant_id=tenant_id, definition_id=document["definition_id"]
        )
        require_history_definition(definition)
        source = parse_history_payload(document["current_revision"]["payload"])
        authority = None
        if document["state"] == "APPROVED":
            with self.sessions() as session:
                authority = self.approved_authority(
                    session, document, definition, source
                )
        return {
            **self.response(
                document, tenant_id, actor_subject_id, row["company_id"], "GET"
            ),
            "source_input": source.model_dump(mode="json"),
            "admission": authority,
            "current_access_revision": access_revision,
            "bearer_grant": False,
            "write_allowed": False,
        }

    @staticmethod
    def approved_authority(session, document, definition, source):
        case = (
            session.execute(
                select(EOS_SCOPED_APPROVAL_CASE_TABLE).where(
                    EOS_SCOPED_APPROVAL_CASE_TABLE.c.tenant_id == document["tenant_id"],
                    EOS_SCOPED_APPROVAL_CASE_TABLE.c.case_id
                    == document["approval_case_id"],
                )
            )
            .mappings()
            .one_or_none()
        )
        decisions = (
            session.execute(
                select(EOS_SCOPED_APPROVAL_DECISION_TABLE)
                .where(
                    EOS_SCOPED_APPROVAL_DECISION_TABLE.c.tenant_id
                    == document["tenant_id"],
                    EOS_SCOPED_APPROVAL_DECISION_TABLE.c.case_id
                    == document["approval_case_id"],
                )
                .order_by(EOS_SCOPED_APPROVAL_DECISION_TABLE.c.stage_order)
            )
            .mappings()
            .all()
        )
        revision = document["current_revision"]
        recomputed = _revision_payload(
            ElectronicApprovalDocumentRevisionInput(
                document["tenant_id"],
                document["document_id"],
                revision["revision_id"],
                document["definition_id"],
                document["company_id"],
                document["owner_subject_id"],
                revision["title"],
                revision["payload"],
                project_code=revision["project_code"],
                attachment_manifest=revision["attachment_manifest"],
            ),
            definition=definition,
        )
        if any(
            recomputed[key] != revision[key]
            for key in (
                "payload_hash",
                "content_hash",
                "attachment_manifest_hash",
                "definition_digest",
                "template_digest",
            )
        ):
            raise HistoryAdmissionError(
                "EOS_HISTORY_AUTHORITY_CONFLICT",
                "Immutable source content hashes differ",
            )
        if (
            case is None
            or case["state"] != "APPROVED"
            or case["purpose"] != "DOCUMENT_SIGNOFF"
            or str(case["company_id"]) != document["company_id"]
            or case["requester_id"] != document["owner_subject_id"]
            or case["subject_ref"]
            != f"mybee.ea-document:{document['document_id']}:revision:{document['submitted_revision_no']}"
            or case["subject_revision"] != document["current_revision_no"]
            or document["submitted_revision_no"] != document["current_revision_no"]
            or document["submitted_content_hash"] != revision["content_hash"]
            or definition["definition_digest"] != revision["definition_digest"]
            or case["subject_hash"]
            != electronic_document_subject_hash(document, case["approval_policy_hash"])
        ):
            raise HistoryAdmissionError(
                "EOS_HISTORY_AUTHORITY_CONFLICT",
                "Approved source/case/revision binding differs",
            )
        if (
            len(decisions) != case["stage_count"]
            or [item["stage_order"] for item in decisions]
            != list(range(1, case["stage_count"] + 1))
            or any(
                item["decision"] != "APPROVE"
                or item["decided_by"] == document["owner_subject_id"]
                for item in decisions
            )
        ):
            raise HistoryAdmissionError(
                "EOS_HISTORY_AUTHORITY_CONFLICT",
                "Complete independent approval decisions are required",
            )
        if document[
            "approval_receipt_hash"
        ] != electronic_document_decision_receipt_hash(
            document["tenant_id"],
            document["approval_case_id"],
            decisions[-1]["decision_hash"],
            "APPROVED",
        ):
            raise HistoryAdmissionError(
                "EOS_HISTORY_AUTHORITY_CONFLICT", "Final decision receipt differs"
            )
        body = {
            "schema_version": "eos.organization-history-admission.v1",
            "tenant_id": document["tenant_id"],
            "company_id": document["company_id"],
            "document_id": document["document_id"],
            "document_revision": document["current_revision_no"],
            "document_content_hash": revision["content_hash"],
            "definition_digest": revision["definition_digest"],
            "case_id": document["approval_case_id"],
            "policy_hash": case["approval_policy_hash"],
            "source_hash": semantic_sha256_hash_ref(source.model_dump(mode="json")),
            "decision_chain_hash": semantic_sha256_hash_ref(
                [item["decision_hash"] for item in decisions]
            ),
            "admitted_at": document["decided_at"]
            .replace(tzinfo=UTC)
            .isoformat(timespec="microseconds")
            if document["decided_at"].tzinfo is None
            else document["decided_at"]
            .astimezone(UTC)
            .isoformat(timespec="microseconds"),
            "bearer_grant": False,
            "write_allowed": False,
        }
        return {**body, "admission_hash": semantic_sha256_hash_ref(body)}

    @staticmethod
    def response(result, tenant, actor, company, action):
        return {
            **result,
            "tenant_id": tenant,
            "actor_subject_id": actor,
            "company_id": str(company),
            "canonical_operation_id": "ORGANIZATION.HISTORY_ADMISSION." + action,
        }
