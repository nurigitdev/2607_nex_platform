from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from nex_runtime.semantic_hashes import canonical_json, semantic_sha256_hash_ref
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .account_catalog import EOS_COMPANY_ACCOUNT_POLICY_TABLE
from .accounts import EOS_ACCOUNT_TABLE
from .authorization import AuthorizationSource, AuthorizationSubjectDenied
from .budget_books import EOS_BUDGET_BOOK_TABLE
from .budget_requests import (
    EOS_BUDGET_REQUEST_REVISION_TABLE,
    EOS_BUDGET_REQUEST_TABLE,
)
from .business_transactions import EOS_METADATA
from .legal_entities import EOS_LEGAL_ENTITY_TABLE
from .organization import EOS_ORG_MEMBERSHIP_TABLE, EOS_ORG_UNIT_TABLE
from .project_budget_bindings import EOS_PROJECT_BUDGET_BINDING_TABLE
from .project_budget_intents import (
    PROJECT_INITIAL_BUDGET_FINANCE_SCOPE,
    EosProjectBudgetIntentError,
    authority_bind_project_budget_intent,
    bind_project_budget_intent_to_application,
    project_budget_intent_from_application,
)
from .projects import (
    EOS_NVT_PROJECT_TABLE,
    EOS_PROJECT_TABLE,
    SqlAlchemyEosProjectRepository,
)

PROJECT_APPLICATION_CREATE_SCOPE = "project:application:create"
PROJECT_APPLICATION_READ_SCOPE = "project:application:read"
PROJECT_APPLICATION_SUBMIT_SCOPE = "project:application:submit"
PROJECT_REFERENCE_RESOLVE_SCOPE = "project:project:read"

PROJECT_APPLICATION_CREATE_OPERATION = "PROJECT.APPLICATION.CREATE"
PROJECT_APPLICATION_REVISE_OPERATION = "PROJECT.APPLICATION.REVISE"
PROJECT_APPLICATION_SUBMIT_OPERATION = "PROJECT.APPLICATION.SUBMIT"
PROJECT_APPLICATION_GET_OPERATION = "PROJECT.APPLICATION.GET"
PROJECT_APPLICATION_LIST_OPERATION = "PROJECT.APPLICATION.LIST"
PROJECT_REFERENCE_RESOLVE_OPERATION = "PROJECT.PROJECT.RESOLVE"
PROJECT_COMPANY_REFERENCE_LIST_OPERATION = "PROJECT.COMPANY_REFERENCE.LIST"
PROJECT_DIRECTORY_CONTEXT_LIST_OPERATION = "PROJECT.DIRECTORY_CONTEXT.LIST"

PROJECT_PURPOSE_TYPES = frozenset({"D", "M", "S", "O", "I", "G"})
PROJECT_APPLICATION_STATES = frozenset({"DRAFT", "SUBMITTED", "APPROVED", "REJECTED"})
PROJECT_APPLICATION_MEMBER_ROLES = frozenset({"OWNER", "MANAGER", "MEMBER", "VIEWER"})
PROJECT_CODE_KINDS = frozenset({"REQUEST", "REGISTRATION"})
PROJECT_SERIAL_MIN = 1
PROJECT_SERIAL_MAX = 9999
PROJECT_APPLICATION_MEMBER_LIMIT = 500
PROJECT_APPLICATION_DEFAULT_NVT_CODE = "DEFAULT"
PROJECT_APPLICATION_DEFAULT_NVT_NAME = "Default NVT Project"
PROJECT_APPLICATION_OVERVIEW_LIMIT = 4000
PROJECT_APPLICATION_ATTACHMENT_MANIFEST_SCHEMA_VERSION = (
    "ae_voucher_attachment_manifest.v1"
)

_SEOUL = ZoneInfo("Asia/Seoul")
_TENANT_CODE = re.compile(r"^[A-Z0-9]{4}$")
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}$")
_REQUEST_CODE = re.compile(r"^[A-Z0-9]{4}R[0-9]{6}$")
_PROJECT_CODE = re.compile(r"^[A-Z0-9]{4}[DMSOIG][0-9]{6}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")


EOS_PROJECT_CODE_COUNTER_TABLE = Table(
    "eos_project_code_counter",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("tenant_code", String(4), nullable=False),
    Column("code_kind", String(16), primary_key=True),
    Column("purpose_type", String(1), primary_key=True),
    Column("code_year", Integer, primary_key=True),
    Column("last_serial", Integer, nullable=False),
    Column("version", Integer, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_code",
        "code_kind",
        "purpose_type",
        "code_year",
        name="ux_eos_project_counter_code_scope",
    ),
    CheckConstraint(
        "code_kind IN ('REQUEST', 'REGISTRATION')",
        name="ck_eos_project_counter_kind",
    ),
    CheckConstraint(
        "(code_kind = 'REQUEST' AND purpose_type = 'R') OR "
        "(code_kind = 'REGISTRATION' AND purpose_type IN ('D', 'M', 'S', 'O', 'I', 'G'))",
        name="ck_eos_project_counter_purpose",
    ),
    CheckConstraint("code_year BETWEEN 0 AND 99", name="ck_eos_project_counter_year"),
    CheckConstraint(
        "last_serial BETWEEN 1 AND 9999", name="ck_eos_project_counter_serial"
    ),
    CheckConstraint("version > 0", name="ck_eos_project_counter_version"),
)

EOS_PROJECT_APPLICATION_TABLE = Table(
    "eos_project_application",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("application_id", Uuid(as_uuid=False), primary_key=True),
    Column("tenant_code", String(4), nullable=False),
    Column("code_year", Integer, nullable=False),
    Column("project_request_code", String(11), nullable=False),
    Column("purpose_type", String(1), nullable=False),
    Column("state", String(16), nullable=False),
    Column("applicant_subject_id", String(128), nullable=False),
    Column("project_owner_subject_id", String(128), nullable=False),
    Column("project_manager_subject_id", String(128), nullable=False),
    Column("current_revision", Integer, nullable=False),
    Column("approved_project_id", Uuid(as_uuid=False), nullable=True),
    Column("approved_project_code", String(64), nullable=True),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("submitted_at", DateTime(timezone=True), nullable=True),
    Column("decided_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint(
        "tenant_id",
        "project_request_code",
        name="ux_eos_project_application_request",
    ),
    UniqueConstraint(
        "project_request_code", name="ux_eos_project_application_code_global"
    ),
    CheckConstraint(
        "length(tenant_code) = 4", name="ck_eos_project_application_tenant_code"
    ),
    CheckConstraint(
        "length(project_request_code) = 11",
        name="ck_eos_project_application_request_code",
    ),
    CheckConstraint(
        "purpose_type IN ('D', 'M', 'S', 'O', 'I', 'G')",
        name="ck_eos_project_application_purpose",
    ),
    CheckConstraint(
        "state IN ('DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED')",
        name="ck_eos_project_application_state",
    ),
    CheckConstraint("current_revision > 0", name="ck_eos_project_application_revision"),
    CheckConstraint("version > 0", name="ck_eos_project_application_version"),
)
Index(
    "ix_eos_project_application_state",
    EOS_PROJECT_APPLICATION_TABLE.c.tenant_id,
    EOS_PROJECT_APPLICATION_TABLE.c.state,
    EOS_PROJECT_APPLICATION_TABLE.c.updated_at,
    EOS_PROJECT_APPLICATION_TABLE.c.application_id,
)

EOS_PROJECT_APP_REVISION_TABLE = Table(
    "eos_project_app_revision",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("application_id", Uuid(as_uuid=False), primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column("request_hash", String(71), nullable=False),
    Column("payload_json", Text, nullable=False),
    Column("created_by_subject_id", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "application_id",
        "request_hash",
        name="ux_eos_project_app_revision_hash",
    ),
    ForeignKeyConstraint(
        ("tenant_id", "application_id"),
        (
            "eos_project_application.tenant_id",
            "eos_project_application.application_id",
        ),
        name="fk_eos_project_app_revision",
    ),
    CheckConstraint("revision > 0", name="ck_eos_project_app_revision_number"),
    CheckConstraint(
        "length(request_hash) = 71", name="ck_eos_project_app_revision_hash"
    ),
)


class EosProjectApplicationError(RuntimeError):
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
class ProjectApplicationMember:
    subject_id: str
    member_role: str = "MEMBER"


@dataclass(frozen=True)
class ProjectApplicationDraft:
    tenant_id: str
    application_id: str
    purpose_type: str
    applicant_subject_id: str
    name: str
    project_owner_subject_id: str
    project_manager_subject_id: str
    initial_members: tuple[ProjectApplicationMember, ...] = ()
    reference_subject_ids: tuple[str, ...] = ()
    parent_project_id: str | None = None
    nvt_project_id: str | None = None
    company_id: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    currency: str = "KRW"
    overview: str = ""
    attachment_manifest: Mapping[str, Any] | None = None
    budget_intent: Mapping[str, Any] | None = None
    budget_authority_context: Mapping[str, Any] | None = None


class SqlAlchemyEosProjectApplicationRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create_draft(
        self,
        value: ProjectApplicationDraft,
        *,
        issued_at: datetime | None = None,
    ) -> dict[str, Any]:
        payload = _draft_payload(value)
        request_hash = semantic_sha256_hash_ref(payload)
        tenant_id = payload["tenant_id"]
        application_id = payload["application_id"]
        try:
            with self._session_factory.begin() as session:
                existing = self._application_by_id(
                    session,
                    tenant_id=tenant_id,
                    application_id=application_id,
                    for_update=True,
                )
                if existing is not None:
                    current = self._projection(session, existing)
                    if (
                        current["request_hash"] == request_hash
                        and current["applicant_subject_id"]
                        == payload["applicant_subject_id"]
                    ):
                        return current
                    raise _conflict(
                        "Project application identity has different semantics"
                    )
                if payload["attachment_manifest"] is not None:
                    raise _invalid(
                        "attachments require a persisted DRAFT Project application"
                    )
                self._require_hierarchy_target(session, payload)
                instant = _instant(issued_at)
                year = instant.astimezone(_SEOUL).year % 100
                request_code = self._allocate_code_in_session(
                    session,
                    tenant_id=tenant_id,
                    tenant_code=payload["tenant_code"],
                    code_kind="REQUEST",
                    purpose_type="R",
                    code_year=year,
                    now=instant,
                )
                record = {
                    "tenant_id": tenant_id,
                    "application_id": application_id,
                    "tenant_code": payload["tenant_code"],
                    "code_year": year,
                    "project_request_code": request_code,
                    "purpose_type": payload["purpose_type"],
                    "state": "DRAFT",
                    "applicant_subject_id": payload["applicant_subject_id"],
                    "project_owner_subject_id": payload["project_owner_subject_id"],
                    "project_manager_subject_id": payload["project_manager_subject_id"],
                    "current_revision": 1,
                    "approved_project_id": None,
                    "approved_project_code": None,
                    "version": 1,
                    "created_at": instant,
                    "updated_at": instant,
                    "submitted_at": None,
                    "decided_at": None,
                }
                session.execute(EOS_PROJECT_APPLICATION_TABLE.insert().values(**record))
                self._insert_revision(
                    session,
                    record=record,
                    payload=payload,
                    request_hash=request_hash,
                    actor_subject_id=payload["applicant_subject_id"],
                    created_at=instant,
                )
                return {
                    **_wire(record),
                    "request_hash": request_hash,
                    "payload": payload,
                    "handoff_readiness": None,
                }
        except EosProjectApplicationError:
            raise
        except IntegrityError as exc:
            raise _conflict(
                "Project application identity, request code, or revision conflicts"
            ) from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def list_active_company_references(
        self, *, tenant_id: str
    ) -> list[dict[str, Any]]:
        tenant = _tenant_code(tenant_id)
        statement = (
            select(
                EOS_LEGAL_ENTITY_TABLE.c.company_id,
                EOS_LEGAL_ENTITY_TABLE.c.company_code,
                EOS_LEGAL_ENTITY_TABLE.c.name,
                EOS_LEGAL_ENTITY_TABLE.c.functional_currency,
            )
            .where(
                EOS_LEGAL_ENTITY_TABLE.c.tenant_id == tenant,
                EOS_LEGAL_ENTITY_TABLE.c.status == "ACTIVE",
            )
            .order_by(
                EOS_LEGAL_ENTITY_TABLE.c.company_code,
                EOS_LEGAL_ENTITY_TABLE.c.company_id,
            )
        )
        try:
            with self._session_factory() as session:
                rows = session.execute(statement).mappings().all()
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        return [dict(row) for row in rows]

    def list_active_directory_contexts(
        self, *, tenant_id: str
    ) -> list[dict[str, Any]]:
        tenant = _tenant_code(tenant_id)
        statement = (
            select(
                EOS_ORG_MEMBERSHIP_TABLE.c.principal_id.label("subject_id"),
                EOS_ORG_UNIT_TABLE.c.org_unit_code.label("department_code"),
                EOS_ORG_UNIT_TABLE.c.name.label("department_name"),
            )
            .select_from(
                EOS_ORG_MEMBERSHIP_TABLE.join(
                    EOS_ORG_UNIT_TABLE,
                    (
                        EOS_ORG_UNIT_TABLE.c.tenant_id
                        == EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id
                    )
                    & (
                        EOS_ORG_UNIT_TABLE.c.org_unit_id
                        == EOS_ORG_MEMBERSHIP_TABLE.c.org_unit_id
                    ),
                )
            )
            .where(
                EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id == tenant,
                EOS_ORG_MEMBERSHIP_TABLE.c.principal_ref_type == "oa.user",
                EOS_ORG_MEMBERSHIP_TABLE.c.membership_kind == "PRIMARY",
                EOS_ORG_MEMBERSHIP_TABLE.c.status == "ACTIVE",
                EOS_ORG_UNIT_TABLE.c.status == "ACTIVE",
            )
            .order_by(
                EOS_ORG_UNIT_TABLE.c.org_unit_code,
                EOS_ORG_MEMBERSHIP_TABLE.c.principal_id,
            )
        )
        try:
            with self._session_factory() as session:
                rows = session.execute(statement).mappings().all()
        except SQLAlchemyError as exc:
            raise _unavailable() from exc
        return [dict(row) for row in rows]

    def resolve_application_defaults(
        self, *, tenant_id: str, applicant_subject_id: str
    ) -> dict[str, str]:
        tenant = _tenant_code(tenant_id)
        applicant = _scoped_id("applicant_subject_id", applicant_subject_id)
        try:
            with self._session_factory.begin() as session:
                company = self._resolve_applicant_company(
                    session,
                    tenant_id=tenant,
                    applicant_subject_id=applicant,
                )
                nvt_project_id = self._resolve_default_nvt_project(
                    session,
                    tenant_id=tenant,
                )
                return {
                    "company_id": str(company["company_id"]),
                    "company_code": str(company["company_code"]),
                    "nvt_project_id": nvt_project_id,
                }
        except EosProjectApplicationError:
            raise
        except IntegrityError as exc:
            raise _conflict("Default Project application authority conflicts") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def admit_budget_intent(
        self,
        *,
        tenant_id: str,
        company_id: str,
        default_nvt_project_id: str,
        budget_intent: Mapping[str, Any],
    ) -> dict[str, Any]:
        tenant = _tenant_code(tenant_id)
        company = _uuid("company_id", company_id)
        default_nvt = _uuid("nvt_project_id", default_nvt_project_id)
        fiscal_year, effective_from = _budget_intent_probe(budget_intent)
        try:
            with self._session_factory() as session:
                latest_book = (
                    session.execute(
                        select(EOS_BUDGET_BOOK_TABLE)
                        .where(
                            EOS_BUDGET_BOOK_TABLE.c.tenant_id == tenant,
                            EOS_BUDGET_BOOK_TABLE.c.company_id == company,
                            EOS_BUDGET_BOOK_TABLE.c.fiscal_year == fiscal_year,
                        )
                        .order_by(EOS_BUDGET_BOOK_TABLE.c.book_version.desc())
                        .limit(1)
                    )
                    .mappings()
                    .one_or_none()
                )
                if latest_book is None:
                    context_kind = "ANNUAL_MOTHER"
                    parent_project_id = None
                    nvt_project_id = default_nvt
                    authority_context = {
                        "schema_version": "eos_project_budget_authority_context.v1",
                        "context_kind": context_kind,
                        "fiscal_year": fiscal_year,
                        "budget_book_status": "PENDING_INITIAL_BOOK",
                        "book_version": None,
                        "mother_project_code": None,
                        "posting_policy": None,
                    }
                else:
                    _require_active_budget_book(latest_book, effective_from)
                    mother = (
                        session.execute(
                            select(EOS_PROJECT_TABLE).where(
                                EOS_PROJECT_TABLE.c.tenant_id == tenant,
                                EOS_PROJECT_TABLE.c.project_id
                                == latest_book["mother_project_id"],
                            )
                        )
                        .mappings()
                        .one_or_none()
                    )
                    if (
                        mother is None
                        or mother["status"] != "ACTIVE"
                        or mother["parent_project_id"] is not None
                        or mother["project_code"] != latest_book["mother_project_code"]
                    ):
                        raise _conflict(
                            "Annual Budget Book Mother Project authority is unavailable"
                        )
                    context_kind = "CHILD_PROJECT"
                    parent_project_id = str(mother["project_id"])
                    nvt_project_id = None
                    authority_context = {
                        "schema_version": "eos_project_budget_authority_context.v1",
                        "context_kind": context_kind,
                        "fiscal_year": fiscal_year,
                        "budget_book_status": "ACTIVE",
                        "book_version": int(latest_book["book_version"]),
                        "mother_project_code": str(latest_book["mother_project_code"]),
                        "posting_policy": str(latest_book["posting_policy"]),
                    }
                business_intent = dict(budget_intent)
                if (
                    context_kind == "ANNUAL_MOTHER"
                    and business_intent.get("requested_posting_policy") is None
                ):
                    business_intent["requested_posting_policy"] = "CHILD_ONLY"
                canonical = authority_bind_project_budget_intent(
                    business_intent,
                    context_kind=context_kind,
                )
                _require_budget_book_covers_intent(latest_book, canonical)
                self._require_company_coa(session, tenant, company, canonical)
                return {
                    "budget_intent": canonical,
                    "budget_authority_context": authority_context,
                    "parent_project_id": parent_project_id,
                    "nvt_project_id": nvt_project_id,
                }
        except EosProjectApplicationError:
            raise
        except EosProjectBudgetIntentError as exc:
            raise _invalid(exc.detail) from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    @staticmethod
    def _require_company_coa(
        session: Session,
        tenant_id: str,
        company_id: str,
        budget_intent: Mapping[str, Any],
    ) -> None:
        if budget_intent["mode"] != "ACCOUNT_DETAILED":
            return
        for line in budget_intent["account_lines"]:
            line_from = date.fromisoformat(line["effective_from"])
            line_until = (
                date.fromisoformat(line["effective_until"])
                if line["effective_until"] is not None
                else None
            )
            row = (
                session.execute(
                    select(
                        EOS_ACCOUNT_TABLE.c.account_id,
                        EOS_ACCOUNT_TABLE.c.status.label("account_status"),
                        EOS_ACCOUNT_TABLE.c.effective_from.label("account_from"),
                        EOS_ACCOUNT_TABLE.c.effective_until.label("account_until"),
                        EOS_COMPANY_ACCOUNT_POLICY_TABLE.c.allowed_currencies,
                        EOS_COMPANY_ACCOUNT_POLICY_TABLE.c.is_postable_leaf,
                        EOS_COMPANY_ACCOUNT_POLICY_TABLE.c.valid_from,
                        EOS_COMPANY_ACCOUNT_POLICY_TABLE.c.valid_until,
                    )
                    .select_from(
                        EOS_ACCOUNT_TABLE.join(
                            EOS_COMPANY_ACCOUNT_POLICY_TABLE,
                            (
                                EOS_COMPANY_ACCOUNT_POLICY_TABLE.c.tenant_id
                                == EOS_ACCOUNT_TABLE.c.tenant_id
                            )
                            & (
                                EOS_COMPANY_ACCOUNT_POLICY_TABLE.c.account_id
                                == EOS_ACCOUNT_TABLE.c.account_id
                            ),
                        )
                    )
                    .where(
                        EOS_ACCOUNT_TABLE.c.tenant_id == tenant_id,
                        EOS_ACCOUNT_TABLE.c.account_code == line["account_code"],
                        EOS_COMPANY_ACCOUNT_POLICY_TABLE.c.company_id == company_id,
                        EOS_COMPANY_ACCOUNT_POLICY_TABLE.c.state == "APPROVED",
                        EOS_COMPANY_ACCOUNT_POLICY_TABLE.c.valid_from <= line_from,
                    )
                    .order_by(
                        EOS_COMPANY_ACCOUNT_POLICY_TABLE.c.valid_from.desc(),
                        EOS_COMPANY_ACCOUNT_POLICY_TABLE.c.rule_revision.desc(),
                    )
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            if row is None or row["account_status"] != "ACTIVE":
                raise _conflict(
                    f"Account {line['account_code']} is not active in Company COA"
                )
            if row["account_from"] > line_from or not _period_covers(
                row["account_until"], line_until
            ):
                raise _conflict(
                    f"Account {line['account_code']} is not effective for Budget period"
                )
            if not row["is_postable_leaf"]:
                raise _conflict(
                    f"Account {line['account_code']} is not a postable leaf"
                )
            if not _period_covers(row["valid_until"], line_until):
                raise _conflict(
                    f"Account {line['account_code']} policy does not cover Budget period"
                )
            allowed = row["allowed_currencies"]
            if (
                not isinstance(allowed, Sequence)
                or isinstance(allowed, (str, bytes))
                or line["currency"] not in allowed
            ):
                raise _conflict(
                    f"Account {line['account_code']} does not allow Budget currency"
                )

    @staticmethod
    def _resolve_applicant_company(
        session: Session,
        *,
        tenant_id: str,
        applicant_subject_id: str,
    ) -> Mapping[str, Any]:
        memberships = (
            session.execute(
                select(EOS_ORG_MEMBERSHIP_TABLE).where(
                    EOS_ORG_MEMBERSHIP_TABLE.c.tenant_id == tenant_id,
                    EOS_ORG_MEMBERSHIP_TABLE.c.principal_ref_type == "oa.user",
                    EOS_ORG_MEMBERSHIP_TABLE.c.principal_id
                    == applicant_subject_id,
                    EOS_ORG_MEMBERSHIP_TABLE.c.membership_kind == "PRIMARY",
                    EOS_ORG_MEMBERSHIP_TABLE.c.status == "ACTIVE",
                )
            )
            .mappings()
            .all()
        )
        if len(memberships) != 1:
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_COMPANY_AUTHORITY_AMBIGUOUS",
                "Applicant must have exactly one ACTIVE PRIMARY organization membership",
                status_code=409,
            )
        unit_id = str(memberships[0]["org_unit_id"])
        visited: set[str] = set()
        company_unit: Mapping[str, Any] | None = None
        while unit_id not in visited:
            visited.add(unit_id)
            unit = (
                session.execute(
                    select(EOS_ORG_UNIT_TABLE).where(
                        EOS_ORG_UNIT_TABLE.c.tenant_id == tenant_id,
                        EOS_ORG_UNIT_TABLE.c.org_unit_id == unit_id,
                        EOS_ORG_UNIT_TABLE.c.status == "ACTIVE",
                    )
                )
                .mappings()
                .one_or_none()
            )
            if unit is None:
                break
            if unit["org_unit_type"] == "COMPANY":
                company_unit = unit
                break
            parent = unit["parent_org_unit_id"]
            if parent is None:
                break
            unit_id = str(parent)
        if company_unit is None:
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_COMPANY_AUTHORITY_MISSING",
                "Applicant organization has no ACTIVE COMPANY ancestor",
                status_code=409,
            )
        companies = (
            session.execute(
                select(EOS_LEGAL_ENTITY_TABLE).where(
                    EOS_LEGAL_ENTITY_TABLE.c.tenant_id == tenant_id,
                    EOS_LEGAL_ENTITY_TABLE.c.company_code
                    == company_unit["org_unit_code"],
                    EOS_LEGAL_ENTITY_TABLE.c.status == "ACTIVE",
                )
            )
            .mappings()
            .all()
        )
        if len(companies) != 1:
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_COMPANY_AUTHORITY_AMBIGUOUS",
                "Applicant COMPANY organization must map to exactly one ACTIVE Legal Entity",
                status_code=409,
            )
        return companies[0]

    @staticmethod
    def _resolve_default_nvt_project(
        session: Session, *, tenant_id: str
    ) -> str:
        now = datetime.now(UTC)
        values = {
            "tenant_id": tenant_id,
            "nvt_project_id": str(
                uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    "https://nex-platform.local/eos/default-nvt/" + tenant_id,
                )
            ),
            "nvt_project_code": PROJECT_APPLICATION_DEFAULT_NVT_CODE,
            "name": PROJECT_APPLICATION_DEFAULT_NVT_NAME,
            "status": "ACTIVE",
            "version": 1,
            "created_at": now,
            "updated_at": now,
        }
        dialect = session.get_bind().dialect.name
        if dialect == "postgresql":
            statement = postgresql_insert(EOS_NVT_PROJECT_TABLE).values(**values)
        elif dialect == "sqlite":
            statement = sqlite_insert(EOS_NVT_PROJECT_TABLE).values(**values)
        else:
            statement = None
        if statement is not None:
            session.execute(
                statement.on_conflict_do_nothing(
                    index_elements=["tenant_id", "nvt_project_code"]
                )
            )
        else:
            existing = session.execute(
                select(EOS_NVT_PROJECT_TABLE.c.nvt_project_id).where(
                    EOS_NVT_PROJECT_TABLE.c.tenant_id == tenant_id,
                    EOS_NVT_PROJECT_TABLE.c.nvt_project_code
                    == PROJECT_APPLICATION_DEFAULT_NVT_CODE,
                )
            ).scalar_one_or_none()
            if existing is None:
                session.execute(EOS_NVT_PROJECT_TABLE.insert().values(**values))
        found = (
            session.execute(
                select(EOS_NVT_PROJECT_TABLE).where(
                    EOS_NVT_PROJECT_TABLE.c.tenant_id == tenant_id,
                    EOS_NVT_PROJECT_TABLE.c.nvt_project_code
                    == PROJECT_APPLICATION_DEFAULT_NVT_CODE,
                )
            )
            .mappings()
            .one_or_none()
        )
        if found is None or found["status"] != "ACTIVE":
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_DEFAULT_NVT_UNAVAILABLE",
                "Tenant default NVT Project is unavailable",
                status_code=409,
            )
        return str(found["nvt_project_id"])

    def revise_draft(
        self,
        value: ProjectApplicationDraft,
        *,
        expected_version: int,
        actor_subject_id: str,
    ) -> dict[str, Any]:
        payload = _draft_payload(value)
        request_hash = semantic_sha256_hash_ref(payload)
        actor = _scoped_id("actor_subject_id", actor_subject_id)
        expected = _positive_int("expected_version", expected_version)
        try:
            with self._session_factory.begin() as session:
                current = self._required_application(
                    session,
                    tenant_id=payload["tenant_id"],
                    application_id=payload["application_id"],
                    for_update=True,
                )
                self._require_applicant(current, actor)
                if current["state"] not in {"DRAFT", "REJECTED"}:
                    raise _conflict(
                        "Only a DRAFT or REJECTED Project application can be revised"
                    )
                if int(current["version"]) != expected:
                    raise _version_conflict()
                current_projection = self._projection(session, current)
                if current_projection["request_hash"] == request_hash:
                    if current["state"] == "REJECTED":
                        raise _conflict(
                            "A rejected Project application requires changed revision semantics"
                        )
                    return current_projection
                _require_project_application_attachment_binding(
                    payload,
                    project_request_code=str(current["project_request_code"]),
                )
                self._require_hierarchy_target(session, payload)
                now = datetime.now(UTC)
                revision = int(current["current_revision"]) + 1
                changed = {
                    "purpose_type": payload["purpose_type"],
                    "project_owner_subject_id": payload["project_owner_subject_id"],
                    "project_manager_subject_id": payload["project_manager_subject_id"],
                    "state": "DRAFT",
                    "current_revision": revision,
                    "approved_project_id": None,
                    "approved_project_code": None,
                    "version": expected + 1,
                    "updated_at": now,
                    "submitted_at": None,
                    "decided_at": None,
                }
                result = session.execute(
                    update(EOS_PROJECT_APPLICATION_TABLE)
                    .where(
                        EOS_PROJECT_APPLICATION_TABLE.c.tenant_id
                        == payload["tenant_id"],
                        EOS_PROJECT_APPLICATION_TABLE.c.application_id
                        == payload["application_id"],
                        EOS_PROJECT_APPLICATION_TABLE.c.version == expected,
                    )
                    .values(**changed)
                )
                if result.rowcount != 1:
                    raise _version_conflict()
                updated = {**dict(current), **changed}
                self._insert_revision(
                    session,
                    record=updated,
                    payload=payload,
                    request_hash=request_hash,
                    actor_subject_id=actor,
                    created_at=now,
                )
                return {
                    **_wire(updated),
                    "request_hash": request_hash,
                    "payload": payload,
                    "handoff_readiness": None,
                }
        except EosProjectApplicationError:
            raise
        except IntegrityError as exc:
            raise _conflict("Project application revision conflicts") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def submit(
        self,
        *,
        tenant_id: str,
        project_request_code: str,
        expected_version: int,
        actor_subject_id: str,
    ) -> dict[str, Any]:
        tenant_id = _tenant_code(tenant_id)
        request_code = _request_code(project_request_code)
        actor = _scoped_id("actor_subject_id", actor_subject_id)
        expected = _positive_int("expected_version", expected_version)
        try:
            with self._session_factory.begin() as session:
                current = self._required_by_request_code(
                    session,
                    tenant_id=tenant_id,
                    request_code=request_code,
                    for_update=True,
                )
                self._require_applicant(current, actor)
                if (
                    current["state"] == "SUBMITTED"
                    and int(current["version"]) == expected + 1
                ):
                    return self._projection(session, current)
                if current["state"] != "DRAFT":
                    raise _conflict("Only a DRAFT Project application can be submitted")
                if int(current["version"]) != expected:
                    raise _version_conflict()
                now = datetime.now(UTC)
                changed = {
                    "state": "SUBMITTED",
                    "version": expected + 1,
                    "submitted_at": now,
                    "updated_at": now,
                }
                result = session.execute(
                    update(EOS_PROJECT_APPLICATION_TABLE)
                    .where(
                        EOS_PROJECT_APPLICATION_TABLE.c.tenant_id == tenant_id,
                        EOS_PROJECT_APPLICATION_TABLE.c.application_id
                        == current["application_id"],
                        EOS_PROJECT_APPLICATION_TABLE.c.version == expected,
                    )
                    .values(**changed)
                )
                if result.rowcount != 1:
                    raise _version_conflict()
                return self._projection(session, {**dict(current), **changed})
        except EosProjectApplicationError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def get_by_request_code(
        self, *, tenant_id: str, project_request_code: str
    ) -> dict[str, Any] | None:
        tenant_id = _tenant_code(tenant_id)
        request_code = _request_code(project_request_code)
        try:
            with self._session_factory() as session:
                row = self._application_by_request_code(
                    session,
                    tenant_id=tenant_id,
                    request_code=request_code,
                )
                return self._projection(session, row) if row is not None else None
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def list_by_applicant(
        self,
        *,
        tenant_id: str,
        applicant_subject_id: str,
        state: str | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        tenant_id = _tenant_code(tenant_id)
        applicant = _scoped_id("applicant_subject_id", applicant_subject_id)
        normalized_state = _optional_application_state(state)
        normalized_cursor = _request_code(cursor) if cursor is not None else None
        normalized_limit = _bounded_limit(limit)
        try:
            with self._session_factory() as session:
                statement = select(EOS_PROJECT_APPLICATION_TABLE).where(
                    EOS_PROJECT_APPLICATION_TABLE.c.tenant_id == tenant_id,
                    EOS_PROJECT_APPLICATION_TABLE.c.applicant_subject_id == applicant,
                )
                if normalized_state is not None:
                    statement = statement.where(
                        EOS_PROJECT_APPLICATION_TABLE.c.state == normalized_state
                    )
                if normalized_cursor is not None:
                    statement = statement.where(
                        EOS_PROJECT_APPLICATION_TABLE.c.project_request_code
                        < normalized_cursor
                    )
                rows = (
                    session.execute(
                        statement.order_by(
                            EOS_PROJECT_APPLICATION_TABLE.c.project_request_code.desc()
                        ).limit(normalized_limit + 1)
                    )
                    .mappings()
                    .all()
                )
                has_more = len(rows) > normalized_limit
                admitted = rows[:normalized_limit]
                return {
                    "schema_version": "eos_project_application_list.v1",
                    "items": [self._projection(session, row) for row in admitted],
                    "next_cursor": (
                        admitted[-1]["project_request_code"] if has_more else None
                    ),
                }
        except EosProjectApplicationError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def list_budget_detail_reviews(
        self,
        *,
        tenant_id: str,
        cursor: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        tenant_id = _tenant_code(tenant_id)
        normalized_cursor = _request_code(cursor) if cursor is not None else None
        normalized_limit = _bounded_limit(limit)
        try:
            with self._session_factory() as session:
                statement = select(EOS_PROJECT_APPLICATION_TABLE).where(
                    EOS_PROJECT_APPLICATION_TABLE.c.tenant_id == tenant_id,
                    EOS_PROJECT_APPLICATION_TABLE.c.state == "APPROVED",
                )
                if normalized_cursor is not None:
                    statement = statement.where(
                        EOS_PROJECT_APPLICATION_TABLE.c.project_request_code
                        < normalized_cursor
                    )
                matched: list[dict[str, Any]] = []
                rows = session.execute(
                    statement.order_by(
                        EOS_PROJECT_APPLICATION_TABLE.c.project_request_code.desc()
                    )
                ).mappings()
                for row in rows:
                    projection = self._projection(session, row)
                    handoff_readiness = projection.get("handoff_readiness")
                    if (
                        isinstance(handoff_readiness, Mapping)
                        and handoff_readiness.get("budget_readiness")
                        == "BUDGET_DETAIL_REQUIRED"
                    ):
                        matched.append(projection)
                        if len(matched) > normalized_limit:
                            break
                has_more = len(matched) > normalized_limit
                admitted = matched[:normalized_limit]
                return {
                    "schema_version": "eos_project_application_list.v1",
                    "items": admitted,
                    "next_cursor": (
                        admitted[-1]["project_request_code"] if has_more else None
                    ),
                }
        except EosProjectApplicationError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def allocate_registration_code(
        self,
        *,
        tenant_id: str,
        purpose_type: str,
        issued_at: datetime | None = None,
    ) -> str:
        tenant_id = _tenant_code(tenant_id)
        purpose = _purpose_type(purpose_type)
        instant = _instant(issued_at)
        year = instant.astimezone(_SEOUL).year % 100
        try:
            with self._session_factory.begin() as session:
                return self._allocate_code_in_session(
                    session,
                    tenant_id=tenant_id,
                    tenant_code=tenant_id,
                    code_kind="REGISTRATION",
                    purpose_type=purpose,
                    code_year=year,
                    now=instant,
                )
        except EosProjectApplicationError:
            raise
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def allocate_registration_code_in_session(
        self,
        session: Session,
        *,
        tenant_id: str,
        purpose_type: str,
        issued_at: datetime | None = None,
    ) -> str:
        """Allocate the S00B registration code in its approval transaction."""

        tenant_id = _tenant_code(tenant_id)
        purpose = _purpose_type(purpose_type)
        instant = _instant(issued_at)
        return self._allocate_code_in_session(
            session,
            tenant_id=tenant_id,
            tenant_code=tenant_id,
            code_kind="REGISTRATION",
            purpose_type=purpose,
            code_year=instant.astimezone(_SEOUL).year % 100,
            now=instant,
        )

    @staticmethod
    def _allocate_code_in_session(
        session: Session,
        *,
        tenant_id: str,
        tenant_code: str,
        code_kind: str,
        purpose_type: str,
        code_year: int,
        now: datetime,
    ) -> str:
        values = {
            "tenant_id": tenant_id,
            "tenant_code": tenant_code,
            "code_kind": code_kind,
            "purpose_type": purpose_type,
            "code_year": code_year,
            "last_serial": PROJECT_SERIAL_MIN,
            "version": 1,
            "updated_at": now,
        }
        dialect = session.get_bind().dialect.name
        if dialect == "postgresql":
            statement = postgresql_insert(EOS_PROJECT_CODE_COUNTER_TABLE).values(
                **values
            )
        elif dialect == "sqlite":
            statement = sqlite_insert(EOS_PROJECT_CODE_COUNTER_TABLE).values(**values)
        else:
            return SqlAlchemyEosProjectApplicationRepository._allocate_locked_fallback(
                session, values
            )
        statement = statement.on_conflict_do_update(
            index_elements=[
                "tenant_id",
                "code_kind",
                "purpose_type",
                "code_year",
            ],
            set_={
                "last_serial": EOS_PROJECT_CODE_COUNTER_TABLE.c.last_serial + 1,
                "version": EOS_PROJECT_CODE_COUNTER_TABLE.c.version + 1,
                "updated_at": now,
            },
            where=EOS_PROJECT_CODE_COUNTER_TABLE.c.last_serial < PROJECT_SERIAL_MAX,
        ).returning(EOS_PROJECT_CODE_COUNTER_TABLE.c.last_serial)
        serial = session.execute(statement).scalar_one_or_none()
        if serial is None:
            raise EosProjectApplicationError(
                "EOS_PROJECT_CODE_EXHAUSTED",
                "Project code serial range 0001..9999 is exhausted for the year",
                status_code=409,
            )
        return _format_code(
            tenant_code=tenant_code,
            code_kind=code_kind,
            purpose_type=purpose_type,
            code_year=code_year,
            serial=int(serial),
        )

    @staticmethod
    def _allocate_locked_fallback(session: Session, values: Mapping[str, Any]) -> str:
        key = {
            field: values[field]
            for field in ("tenant_id", "code_kind", "purpose_type", "code_year")
        }
        current = (
            session.execute(
                select(EOS_PROJECT_CODE_COUNTER_TABLE)
                .where(
                    *(
                        EOS_PROJECT_CODE_COUNTER_TABLE.c[field] == item
                        for field, item in key.items()
                    )
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if current is None:
            session.execute(EOS_PROJECT_CODE_COUNTER_TABLE.insert().values(**values))
            serial = 1
        else:
            serial = int(current["last_serial"]) + 1
            if serial > PROJECT_SERIAL_MAX:
                raise EosProjectApplicationError(
                    "EOS_PROJECT_CODE_EXHAUSTED",
                    "Project code serial range 0001..9999 is exhausted for the year",
                    status_code=409,
                )
            session.execute(
                update(EOS_PROJECT_CODE_COUNTER_TABLE)
                .where(
                    *(
                        EOS_PROJECT_CODE_COUNTER_TABLE.c[field] == item
                        for field, item in key.items()
                    )
                )
                .values(
                    last_serial=serial,
                    version=int(current["version"]) + 1,
                    updated_at=values["updated_at"],
                )
            )
        return _format_code(
            tenant_code=str(values["tenant_code"]),
            code_kind=str(values["code_kind"]),
            purpose_type=str(values["purpose_type"]),
            code_year=int(values["code_year"]),
            serial=serial,
        )

    @staticmethod
    def _insert_revision(
        session: Session,
        *,
        record: Mapping[str, Any],
        payload: Mapping[str, Any],
        request_hash: str,
        actor_subject_id: str,
        created_at: datetime,
    ) -> None:
        session.execute(
            EOS_PROJECT_APP_REVISION_TABLE.insert().values(
                tenant_id=record["tenant_id"],
                application_id=record["application_id"],
                revision=record["current_revision"],
                request_hash=request_hash,
                payload_json=canonical_json(payload),
                created_by_subject_id=actor_subject_id,
                created_at=created_at,
            )
        )

    @staticmethod
    def _application_by_id(
        session: Session,
        *,
        tenant_id: str,
        application_id: str,
        for_update: bool = False,
    ) -> Mapping[str, Any] | None:
        statement = select(EOS_PROJECT_APPLICATION_TABLE).where(
            EOS_PROJECT_APPLICATION_TABLE.c.tenant_id == tenant_id,
            EOS_PROJECT_APPLICATION_TABLE.c.application_id == application_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return session.execute(statement).mappings().one_or_none()

    @staticmethod
    def _application_by_request_code(
        session: Session,
        *,
        tenant_id: str,
        request_code: str,
        for_update: bool = False,
    ) -> Mapping[str, Any] | None:
        statement = select(EOS_PROJECT_APPLICATION_TABLE).where(
            EOS_PROJECT_APPLICATION_TABLE.c.tenant_id == tenant_id,
            EOS_PROJECT_APPLICATION_TABLE.c.project_request_code == request_code,
        )
        if for_update:
            statement = statement.with_for_update()
        return session.execute(statement).mappings().one_or_none()

    def _required_application(
        self, session: Session, **kwargs: Any
    ) -> Mapping[str, Any]:
        row = self._application_by_id(session, **kwargs)
        if row is None:
            raise _not_found()
        return row

    def _required_by_request_code(
        self, session: Session, **kwargs: Any
    ) -> Mapping[str, Any]:
        row = self._application_by_request_code(session, **kwargs)
        if row is None:
            raise _not_found()
        return row

    @staticmethod
    def _projection(session: Session, record: Mapping[str, Any]) -> dict[str, Any]:
        revision = (
            session.execute(
                select(EOS_PROJECT_APP_REVISION_TABLE).where(
                    EOS_PROJECT_APP_REVISION_TABLE.c.tenant_id == record["tenant_id"],
                    EOS_PROJECT_APP_REVISION_TABLE.c.application_id
                    == record["application_id"],
                    EOS_PROJECT_APP_REVISION_TABLE.c.revision
                    == record["current_revision"],
                )
            )
            .mappings()
            .one_or_none()
        )
        if revision is None:
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_CORRUPT",
                "Project application current revision is missing",
                status_code=503,
                retryable=True,
            )
        payload = json.loads(revision["payload_json"])
        handoff_readiness = _project_handoff_readiness(
            session, record, application_payload=payload
        )
        return {
            **_wire(record),
            "request_hash": revision["request_hash"],
            "payload": payload,
            "handoff_readiness": handoff_readiness,
        }

    @staticmethod
    def _require_applicant(record: Mapping[str, Any], actor: str) -> None:
        if record["applicant_subject_id"] != actor:
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_OWNER_DENIED",
                "Only the Project applicant can change this application",
                status_code=403,
            )

    @staticmethod
    def _require_hierarchy_target(session: Session, payload: Mapping[str, Any]) -> None:
        tenant_id = str(payload["tenant_id"])
        parent_project_id = payload["parent_project_id"]
        nvt_project_id = payload["nvt_project_id"]
        if parent_project_id is not None:
            found = session.execute(
                select(EOS_PROJECT_TABLE.c.status).where(
                    EOS_PROJECT_TABLE.c.tenant_id == tenant_id,
                    EOS_PROJECT_TABLE.c.project_id == parent_project_id,
                )
            ).scalar_one_or_none()
            if found is None:
                raise EosProjectApplicationError(
                    "EOS_PROJECT_PARENT_NOT_FOUND",
                    "Parent Project was not found in tenant scope",
                    status_code=404,
                )
            if found != "ACTIVE":
                raise _conflict("Parent Project must be ACTIVE")
        else:
            found = session.execute(
                select(EOS_NVT_PROJECT_TABLE.c.status).where(
                    EOS_NVT_PROJECT_TABLE.c.tenant_id == tenant_id,
                    EOS_NVT_PROJECT_TABLE.c.nvt_project_id == nvt_project_id,
                )
            ).scalar_one_or_none()
            if found is None:
                raise EosProjectApplicationError(
                    "EOS_NVT_PROJECT_NOT_FOUND",
                    "NVTProject was not found in tenant scope",
                    status_code=404,
                )
            if found != "ACTIVE":
                raise _conflict("NVTProject must be ACTIVE")
        company = session.execute(
            select(
                EOS_LEGAL_ENTITY_TABLE.c.status,
                EOS_LEGAL_ENTITY_TABLE.c.effective_from,
            ).where(
                EOS_LEGAL_ENTITY_TABLE.c.tenant_id == tenant_id,
                EOS_LEGAL_ENTITY_TABLE.c.company_id == payload["company_id"],
            )
        ).mappings().one_or_none()
        if company is None:
            raise EosProjectApplicationError(
                "EOS_PROJECT_COMPANY_NOT_FOUND",
                "Project company was not found in tenant scope",
                status_code=404,
            )
        if company["status"] != "ACTIVE":
            raise _conflict("Project company must be ACTIVE")
        start_date = (
            date.fromisoformat(str(payload["start_date"]))
            if payload.get("start_date") is not None
            else None
        )
        if start_date is not None and company["effective_from"] > start_date:
            raise EosProjectApplicationError(
                "EOS_PROJECT_COMPANY_NOT_EFFECTIVE",
                "Project start date must not precede LegalEntity effective date",
                status_code=409,
            )


class EosProjectApplicationService:
    def __init__(
        self,
        repository: SqlAlchemyEosProjectApplicationRepository,
        authorization_source: AuthorizationSource,
        projects: SqlAlchemyEosProjectRepository,
    ) -> None:
        self._repository = repository
        self._authorization_source = authorization_source
        self._projects = projects

    def create_draft(
        self, value: ProjectApplicationDraft, *, requester_subject_id: str
    ) -> dict[str, Any]:
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        if requester != _scoped_id("applicant_subject_id", value.applicant_subject_id):
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_APPLICANT_MISMATCH",
                "Requester must be the Project applicant",
                status_code=403,
            )
        self._authorize(value.tenant_id, requester, PROJECT_APPLICATION_CREATE_SCOPE)
        return self._repository.create_draft(
            self._authority_bound_draft(value, requester=requester)
        )

    def revise_draft(
        self,
        value: ProjectApplicationDraft,
        *,
        expected_version: int,
        requester_subject_id: str,
    ) -> dict[str, Any]:
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        self._authorize(value.tenant_id, requester, PROJECT_APPLICATION_CREATE_SCOPE)
        return self._repository.revise_draft(
            self._authority_bound_draft(value, requester=requester),
            expected_version=expected_version,
            actor_subject_id=requester,
        )

    def _authority_bound_draft(
        self, value: ProjectApplicationDraft, *, requester: str
    ) -> ProjectApplicationDraft:
        defaults = self._repository.resolve_application_defaults(
            tenant_id=value.tenant_id,
            applicant_subject_id=requester,
        )
        parent_project_id = None
        nvt_project_id = defaults["nvt_project_id"]
        budget_intent = None
        budget_authority_context = None
        if value.budget_intent is not None:
            admitted = self._repository.admit_budget_intent(
                tenant_id=value.tenant_id,
                company_id=defaults["company_id"],
                default_nvt_project_id=defaults["nvt_project_id"],
                budget_intent=value.budget_intent,
            )
            parent_project_id = admitted["parent_project_id"]
            nvt_project_id = admitted["nvt_project_id"]
            budget_intent = admitted["budget_intent"]
            budget_authority_context = admitted["budget_authority_context"]
        return replace(
            value,
            applicant_subject_id=requester,
            project_owner_subject_id=requester,
            parent_project_id=parent_project_id,
            nvt_project_id=nvt_project_id,
            company_id=defaults["company_id"],
            budget_intent=budget_intent,
            budget_authority_context=budget_authority_context,
        )

    def submit(
        self,
        *,
        tenant_id: str,
        project_request_code: str,
        expected_version: int,
        requester_subject_id: str,
    ) -> dict[str, Any]:
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        self._authorize(tenant_id, requester, PROJECT_APPLICATION_SUBMIT_SCOPE)
        current = self._repository.get_by_request_code(
            tenant_id=tenant_id,
            project_request_code=project_request_code,
        )
        if current is None:
            raise _not_found()
        self._require_active_project_parties(tenant_id, current["payload"])
        return self._repository.submit(
            tenant_id=tenant_id,
            project_request_code=project_request_code,
            expected_version=expected_version,
            actor_subject_id=requester,
        )

    def get_application(
        self,
        *,
        tenant_id: str,
        project_request_code: str,
        requester_subject_id: str,
    ) -> dict[str, Any]:
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        authorization = self._authorize(
            tenant_id, requester, PROJECT_APPLICATION_READ_SCOPE
        )
        found = self._repository.get_by_request_code(
            tenant_id=tenant_id,
            project_request_code=project_request_code,
        )
        if found is None:
            raise _not_found()
        if (
            found["applicant_subject_id"] != requester
            and "project:application:admin" not in authorization["scopes"]
        ):
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_READ_DENIED",
                "Project application is outside requester scope",
                status_code=403,
            )
        return found

    def list_applications(
        self,
        *,
        tenant_id: str,
        requester_subject_id: str,
        state: str | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        self._authorize(tenant_id, requester, PROJECT_APPLICATION_READ_SCOPE)
        return self._repository.list_by_applicant(
            tenant_id=tenant_id,
            applicant_subject_id=requester,
            state=state,
            cursor=cursor,
            limit=limit,
        )

    def list_budget_detail_reviews(
        self,
        *,
        tenant_id: str,
        requester_subject_id: str,
        cursor: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        self._authorize(tenant_id, requester, PROJECT_INITIAL_BUDGET_FINANCE_SCOPE)
        return self._repository.list_budget_detail_reviews(
            tenant_id=tenant_id,
            cursor=cursor,
            limit=limit,
        )

    def list_company_references(
        self,
        *,
        tenant_id: str,
        requester_subject_id: str,
    ) -> dict[str, Any]:
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        self._authorize(tenant_id, requester, PROJECT_APPLICATION_CREATE_SCOPE)
        return {
            "schema_version": "eos_project_application_company_reference_list.v1",
            "items": self._repository.list_active_company_references(
                tenant_id=tenant_id
            ),
        }

    def list_directory_contexts(
        self,
        *,
        tenant_id: str,
        requester_subject_id: str,
    ) -> dict[str, Any]:
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        self._authorize(tenant_id, requester, PROJECT_APPLICATION_CREATE_SCOPE)
        return {
            "schema_version": "eos_project_application_directory_context_list.v1",
            "items": self._repository.list_active_directory_contexts(
                tenant_id=tenant_id
            ),
        }

    def resolve_project(
        self,
        *,
        tenant_id: str,
        project_code: str,
        requester_subject_id: str,
        active_only: bool = False,
    ) -> dict[str, Any]:
        requester = _scoped_id("requester_subject_id", requester_subject_id)
        self._authorize(tenant_id, requester, PROJECT_REFERENCE_RESOLVE_SCOPE)
        found = self._projects.get_project_by_code(
            tenant_id=tenant_id,
            project_code=project_code,
            active_only=active_only,
        )
        if found is None:
            raise EosProjectApplicationError(
                "EOS_PROJECT_CODE_NOT_FOUND",
                "Project registration code was not found in tenant scope",
                status_code=404,
            )
        return {
            key: item
            for key, item in _wire(found).items()
            if key not in {"project_id", "parent_project_id", "nvt_project_id"}
        }

    def _authorize(
        self, tenant_id: str, subject_id: str, required_scope: str
    ) -> Mapping[str, Any]:
        tenant_id = _tenant_code(tenant_id)
        try:
            value = self._authorization_source.effective_authorization(
                tenant_id=tenant_id,
                subject_id=subject_id,
            )
        except AuthorizationSubjectDenied as exc:
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_AUTHORIZATION_DENIED",
                "OA denied Project application authority",
                status_code=403,
            ) from exc
        except Exception as exc:
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_AUTHORIZATION_UNAVAILABLE",
                "OA Project application authority is unavailable",
                status_code=503,
                retryable=True,
            ) from exc
        if not isinstance(value, Mapping):
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_AUTHORIZATION_UNAVAILABLE",
                "OA Project application authority is malformed",
                status_code=503,
                retryable=True,
            )
        scopes = value.get("scopes")
        if (
            value.get("active") is not True
            or value.get("tenant_id") != tenant_id
            or value.get("subject_id") != subject_id
            or not isinstance(scopes, (list, tuple, set, frozenset))
            or required_scope not in scopes
        ):
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_AUTHORIZATION_DENIED",
                "OA denied Project application authority",
                status_code=403,
            )
        return value

    def _require_active_project_parties(
        self, tenant_id: str, payload: Mapping[str, Any]
    ) -> None:
        tenant_id = _tenant_code(tenant_id)
        members = payload.get("initial_members")
        if not isinstance(members, list):
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_PARTIES_INVALID",
                "Project application parties are malformed",
                status_code=503,
                retryable=True,
            )
        member_subject_ids = {
            item.get("subject_id")
            for item in members
            if isinstance(item, Mapping) and isinstance(item.get("subject_id"), str)
        }
        references = payload.get("reference_subject_ids", [])
        if (
            not isinstance(references, list)
            or any(not isinstance(item, str) for item in references)
            or len(references) > 5
            or len(set(references)) != len(references)
        ):
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_PARTIES_INVALID",
                "Project application references are malformed",
                status_code=503,
                retryable=True,
            )
        if len(member_subject_ids) != len(members):
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_PARTIES_INVALID",
                "Project application parties are malformed",
                status_code=503,
                retryable=True,
            )
        subject_ids = member_subject_ids | set(references)
        for subject_id in sorted(subject_ids):
            try:
                value = self._authorization_source.effective_authorization(
                    tenant_id=tenant_id,
                    subject_id=subject_id,
                )
            except AuthorizationSubjectDenied as exc:
                raise EosProjectApplicationError(
                    "EOS_PROJECT_APPLICATION_PARTY_DENIED",
                    "OA denied an inactive or unknown Project party",
                    status_code=403,
                ) from exc
            except Exception as exc:
                raise EosProjectApplicationError(
                    "EOS_PROJECT_APPLICATION_PARTY_UNAVAILABLE",
                    "OA Project party validation is unavailable",
                    status_code=503,
                    retryable=True,
                ) from exc
            if (
                not isinstance(value, Mapping)
                or value.get("active") is not True
                or value.get("tenant_id") != tenant_id
                or value.get("subject_id") != subject_id
            ):
                raise EosProjectApplicationError(
                    "EOS_PROJECT_APPLICATION_PARTY_DENIED",
                    "OA denied an inactive, unknown, or cross-tenant Project party",
                    status_code=403,
                )


def _draft_payload(value: ProjectApplicationDraft) -> dict[str, Any]:
    tenant_id = _tenant_code(value.tenant_id)
    application_id = _uuid("application_id", value.application_id)
    parent_project_id = _optional_uuid("parent_project_id", value.parent_project_id)
    nvt_project_id = _optional_uuid("nvt_project_id", value.nvt_project_id)
    if (parent_project_id is None) == (nvt_project_id is None):
        raise _invalid("exactly one of parent_project_id or nvt_project_id is required")
    start_date = _optional_date("start_date", value.start_date)
    end_date = _optional_date("end_date", value.end_date)
    if start_date is not None and end_date is not None and end_date < start_date:
        raise _invalid("end_date must not precede start_date")
    owner = _scoped_id("project_owner_subject_id", value.project_owner_subject_id)
    manager = _scoped_id("project_manager_subject_id", value.project_manager_subject_id)
    applicant = _scoped_id("applicant_subject_id", value.applicant_subject_id)
    initial_members = _normalized_initial_members(
        owner=owner,
        manager=manager,
        members=value.initial_members,
    )
    reference_subject_ids = _normalized_reference_subject_ids(
        value.reference_subject_ids,
        requester_subject_id=applicant,
    )
    company_id = _uuid("company_id", value.company_id)
    overview = _optional_bounded_text(
        "overview", value.overview, PROJECT_APPLICATION_OVERVIEW_LIMIT
    )
    attachment_manifest = _project_application_attachment_manifest(
        value.attachment_manifest,
        tenant_id=tenant_id,
        owner_subject_id=owner,
    )
    payload = {
        "schema_version": "eos_project_application_draft.v2",
        "tenant_id": tenant_id,
        "tenant_code": tenant_id,
        "application_id": application_id,
        "purpose_type": _purpose_type(value.purpose_type),
        "applicant_subject_id": applicant,
        "project_owner_subject_id": owner,
        "project_manager_subject_id": manager,
        "initial_members": initial_members,
        "reference_subject_ids": reference_subject_ids,
        "name": _text("name", value.name, 256),
        "parent_project_id": parent_project_id,
        "nvt_project_id": nvt_project_id,
        "company_id": company_id,
        "start_date": start_date.isoformat() if start_date else None,
        "end_date": end_date.isoformat() if end_date else None,
        "currency": _currency(value.currency),
        "overview": overview,
        "attachment_manifest": attachment_manifest,
    }
    if value.budget_intent is None:
        if value.budget_authority_context is not None:
            raise _invalid("budget_authority_context requires budget_intent")
        return payload
    if value.budget_authority_context is None:
        raise _invalid("budget_intent requires authority-derived context")
    try:
        payload = bind_project_budget_intent_to_application(
            payload, value.budget_intent
        )
    except EosProjectBudgetIntentError as exc:
        raise _invalid(exc.detail) from exc
    payload["budget_authority_context"] = _budget_authority_context(
        value.budget_authority_context,
        budget_intent=project_budget_intent_from_application(payload),
    )
    return payload


def _normalized_reference_subject_ids(
    values: tuple[str, ...], *, requester_subject_id: str
) -> list[str]:
    if not isinstance(values, tuple):
        raise _invalid("reference_subject_ids must be a tuple")
    if len(values) > 5:
        raise _invalid("reference_subject_ids cannot exceed 5 subjects")
    result = [_scoped_id("reference_subject_id", item) for item in values]
    if len(set(result)) != len(result):
        raise _invalid("reference_subject_ids must be unique")
    if requester_subject_id in result:
        raise _invalid("Project applicant cannot be a reference recipient")
    return result


def _budget_intent_probe(value: Mapping[str, Any]) -> tuple[int, date]:
    if not isinstance(value, Mapping):
        raise _invalid("budget_intent must be an object")
    if "context_kind" in value or "intent_hash" in value:
        raise _invalid("budget_intent cannot provide authority-owned fields")
    fiscal_year = value.get("fiscal_year")
    if isinstance(fiscal_year, bool) or not isinstance(fiscal_year, int):
        raise _invalid("budget_intent fiscal_year must be an integer")
    raw_effective_from = value.get("effective_from")
    if isinstance(raw_effective_from, datetime):
        raise _invalid("budget_intent.effective_from must be a date")
    if isinstance(raw_effective_from, date):
        effective_from = raw_effective_from
    elif isinstance(raw_effective_from, str):
        try:
            effective_from = date.fromisoformat(raw_effective_from)
        except ValueError as exc:
            raise _invalid("budget_intent.effective_from must be a date") from exc
    else:
        raise _invalid("budget_intent.effective_from must be a date")
    return fiscal_year, effective_from


def _require_active_budget_book(
    book: Mapping[str, Any], effective_from: date
) -> None:
    if book["state"] != "ACTIVE":
        raise _conflict("Annual Budget Book must be ACTIVE")
    if book["effective_from"] > effective_from or (
        book["effective_until"] is not None
        and book["effective_until"] < effective_from
    ):
        raise _conflict("Annual Budget Book is not effective for Budget intent")


def _require_budget_book_covers_intent(
    book: Mapping[str, Any] | None, intent: Mapping[str, Any]
) -> None:
    if book is None:
        return
    intent_until = (
        date.fromisoformat(intent["effective_until"])
        if intent["effective_until"] is not None
        else None
    )
    if not _period_covers(book["effective_until"], intent_until):
        raise _conflict("Annual Budget Book does not cover Budget intent period")


def _period_covers(authority_until: date | None, requested_until: date | None) -> bool:
    if requested_until is None:
        return authority_until is None
    return authority_until is None or authority_until >= requested_until


def _budget_authority_context(
    value: Mapping[str, Any], *, budget_intent: Mapping[str, Any] | None
) -> dict[str, Any]:
    if not isinstance(value, Mapping) or budget_intent is None:
        raise _invalid("budget_authority_context is invalid")
    expected = {
        "schema_version",
        "context_kind",
        "fiscal_year",
        "budget_book_status",
        "book_version",
        "mother_project_code",
        "posting_policy",
    }
    supplied = dict(value)
    if set(supplied) != expected or supplied.get("schema_version") != (
        "eos_project_budget_authority_context.v1"
    ):
        raise _invalid("budget_authority_context fields are invalid")
    if (
        supplied.get("context_kind") != budget_intent["context_kind"]
        or supplied.get("fiscal_year") != budget_intent["fiscal_year"]
    ):
        raise _invalid("budget_authority_context does not match Budget intent")
    if supplied["context_kind"] == "ANNUAL_MOTHER":
        if (
            supplied.get("budget_book_status") != "PENDING_INITIAL_BOOK"
            or supplied.get("book_version") is not None
            or supplied.get("mother_project_code") is not None
            or supplied.get("posting_policy") is not None
        ):
            raise _invalid("Annual Mother Budget authority context is invalid")
    elif (
        supplied.get("budget_book_status") != "ACTIVE"
        or isinstance(supplied.get("book_version"), bool)
        or not isinstance(supplied.get("book_version"), int)
        or supplied["book_version"] <= 0
        or not isinstance(supplied.get("mother_project_code"), str)
        or supplied.get("posting_policy") not in {"CHILD_ONLY", "MOTHER_AND_CHILD"}
    ):
        raise _invalid("Child Project Budget authority context is invalid")
    return json.loads(canonical_json(supplied))


def _project_application_attachment_manifest(
    value: Mapping[str, Any] | None,
    *,
    tenant_id: str,
    owner_subject_id: str,
) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise _invalid("attachment_manifest must be an object")
    expected_fields = {
        "schema_version",
        "tenant_id",
        "attachment_batch_id",
        "owner_subject_ref",
        "conversation_id",
        "interaction_id",
        "attachment_count",
        "total_size_bytes",
        "items",
        "attachment_manifest_hash",
    }
    supplied = dict(value)
    if set(supplied) != expected_fields or supplied.get("schema_version") != (
        PROJECT_APPLICATION_ATTACHMENT_MANIFEST_SCHEMA_VERSION
    ):
        raise _invalid("attachment_manifest fields are invalid")
    owner = supplied.get("owner_subject_ref")
    if owner != {"type": "oa.user", "id": owner_subject_id}:
        raise _invalid("attachment_manifest owner does not match Project owner")
    if supplied.get("tenant_id") != tenant_id:
        raise _invalid("attachment_manifest tenant does not match Project tenant")
    if supplied.get("conversation_id") != supplied.get("interaction_id"):
        raise _invalid("attachment_manifest Project binding is inconsistent")
    items = supplied.get("items")
    count = supplied.get("attachment_count")
    total_size = supplied.get("total_size_bytes")
    if (
        isinstance(count, bool)
        or not isinstance(count, int)
        or not 0 <= count <= 20
        or isinstance(total_size, bool)
        or not isinstance(total_size, int)
        or not 0 <= total_size <= 100 * 1024 * 1024
        or not isinstance(items, Sequence)
        or isinstance(items, (str, bytes))
        or len(items) != count
    ):
        raise _invalid("attachment_manifest totals are invalid")
    if sum(_manifest_item_size(item) for item in items) != total_size:
        raise _invalid("attachment_manifest size does not match its items")
    expected_hash = semantic_sha256_hash_ref(
        {key: item for key, item in supplied.items() if key != "attachment_manifest_hash"}
    )
    if supplied.get("attachment_manifest_hash") != expected_hash:
        raise _invalid("attachment_manifest hash does not match its content")
    return json.loads(canonical_json(supplied))


def _require_project_application_attachment_binding(
    payload: Mapping[str, Any], *, project_request_code: str
) -> None:
    manifest = payload.get("attachment_manifest")
    if manifest is None:
        return
    assert isinstance(manifest, Mapping)
    expected = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            "https://nex-platform.local/ae/project-application-attachment/"
            + str(payload["tenant_id"])
            + "/"
            + project_request_code,
        )
    )
    if manifest.get("conversation_id") != expected:
        raise _invalid("attachment_manifest is not bound to this Project application")


def _manifest_item_size(value: object) -> int:
    if not isinstance(value, Mapping):
        raise _invalid("attachment_manifest item is invalid")
    size = value.get("size_bytes")
    if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= 25 * 1024 * 1024:
        raise _invalid("attachment_manifest item size is invalid")
    return size


def _normalized_initial_members(
    *,
    owner: str,
    manager: str,
    members: object,
) -> list[dict[str, str]]:
    if (
        not isinstance(members, tuple)
        or len(members) > PROJECT_APPLICATION_MEMBER_LIMIT
    ):
        raise _invalid(
            f"initial_members must be a tuple with at most "
            f"{PROJECT_APPLICATION_MEMBER_LIMIT} entries"
        )
    normalized: dict[str, str] = {}
    for item in members:
        if not isinstance(item, ProjectApplicationMember):
            raise _invalid("initial_members entries must be ProjectApplicationMember")
        subject_id = _scoped_id("initial_members.subject_id", item.subject_id)
        role = str(item.member_role).strip().upper()
        if role not in PROJECT_APPLICATION_MEMBER_ROLES:
            raise _invalid(
                "initial_members.member_role must be OWNER, MANAGER, MEMBER, or VIEWER"
            )
        if subject_id in normalized:
            raise _invalid("initial_members contains a duplicate subject")
        normalized[subject_id] = role

    _admit_required_party_role(normalized, owner, "OWNER", "owner")
    if manager != owner:
        _admit_required_party_role(normalized, manager, "MANAGER", "manager")
    return [
        {"subject_id": subject_id, "member_role": normalized[subject_id]}
        for subject_id in sorted(normalized)
    ]


def _admit_required_party_role(
    members: dict[str, str], subject_id: str, role: str, party_name: str
) -> None:
    existing = members.get(subject_id)
    if existing is not None and existing != role:
        raise _invalid(
            f"initial_members {party_name} role conflicts with required {role}"
        )
    members[subject_id] = role


def _format_code(
    *,
    tenant_code: str,
    code_kind: str,
    purpose_type: str,
    code_year: int,
    serial: int,
) -> str:
    marker = "R" if code_kind == "REQUEST" else purpose_type
    code = f"{tenant_code}{marker}{code_year:02d}{serial:04d}"
    validator = _REQUEST_CODE if code_kind == "REQUEST" else _PROJECT_CODE
    if validator.fullmatch(code) is None:
        raise _invalid("generated Project code is invalid")
    return code


def _wire(value: Mapping[str, Any]) -> dict[str, Any]:
    projection: dict[str, Any] = {}
    for key, item in value.items():
        if isinstance(item, datetime):
            projection[key] = (
                item if item.tzinfo is not None else item.replace(tzinfo=UTC)
            ).isoformat()
        elif isinstance(item, date):
            projection[key] = item.isoformat()
        else:
            projection[key] = item
    return projection


def _project_handoff_readiness(
    session: Session,
    application: Mapping[str, Any],
    *,
    application_payload: Mapping[str, Any],
) -> dict[str, Any] | None:
    project_id = application.get("approved_project_id")
    project_code = application.get("approved_project_code")
    if application["state"] != "APPROVED":
        if project_id is not None or project_code is not None:
            raise EosProjectApplicationError(
                "EOS_PROJECT_APPLICATION_CORRUPT",
                "Non-approved Project application has an approved Project binding",
                status_code=503,
                retryable=True,
            )
        return None
    if project_id is None or project_code is None:
        raise EosProjectApplicationError(
            "EOS_PROJECT_APPLICATION_CORRUPT",
            "Approved Project application is missing its Project binding",
            status_code=503,
            retryable=True,
        )
    project = (
        session.execute(
            select(
                EOS_PROJECT_TABLE.c.project_code,
                EOS_PROJECT_TABLE.c.status,
                EOS_PROJECT_TABLE.c.agent_sync_state,
                EOS_PROJECT_TABLE.c.authorization_sync_state,
                EOS_PROJECT_TABLE.c.version,
            ).where(
                EOS_PROJECT_TABLE.c.tenant_id == application["tenant_id"],
                EOS_PROJECT_TABLE.c.project_id == project_id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if project is None or project["project_code"] != project_code:
        raise EosProjectApplicationError(
            "EOS_PROJECT_APPLICATION_CORRUPT",
            "Approved Project application binding does not match the Project SoR",
            status_code=503,
            retryable=True,
        )
    project_status = str(project["status"])
    authorization_sync_state = str(project["authorization_sync_state"])
    agent_sync_state = str(project["agent_sync_state"])
    budget_readiness, blocked_reason, spending_authority = _project_budget_readiness(
        session,
        application=application,
        application_payload=application_payload,
    )
    return {
        "schema_version": "eos_project_handoff_readiness.v1",
        "project_code": str(project_code),
        "project_status": project_status,
        "project_version": int(project["version"]),
        "authorization_sync_state": authorization_sync_state,
        "agent_sync_state": agent_sync_state,
        "budget_readiness": budget_readiness,
        "budget_block_reason": blocked_reason,
        "spending_authority": spending_authority,
        "downstream_ready": (
            project_status == "ACTIVE"
            and authorization_sync_state == "IN_SYNC"
            and agent_sync_state == "IN_SYNC"
        ),
    }


def _project_budget_readiness(
    session: Session,
    *,
    application: Mapping[str, Any],
    application_payload: Mapping[str, Any],
) -> tuple[str, str | None, str]:
    intent = project_budget_intent_from_application(application_payload)
    if intent is None:
        return "LEGACY_NOT_DECLARED", None, "BLOCKED"
    approved_request = session.scalar(
        select(EOS_BUDGET_REQUEST_TABLE.c.request_id)
        .join(
            EOS_BUDGET_REQUEST_REVISION_TABLE,
            (
                EOS_BUDGET_REQUEST_REVISION_TABLE.c.tenant_id
                == EOS_BUDGET_REQUEST_TABLE.c.tenant_id
            )
            & (
                EOS_BUDGET_REQUEST_REVISION_TABLE.c.request_id
                == EOS_BUDGET_REQUEST_TABLE.c.request_id
            )
            & (
                EOS_BUDGET_REQUEST_REVISION_TABLE.c.revision_no
                == EOS_BUDGET_REQUEST_TABLE.c.current_revision_no
            ),
        )
        .where(
            EOS_BUDGET_REQUEST_TABLE.c.tenant_id == application["tenant_id"],
            EOS_BUDGET_REQUEST_TABLE.c.state == "APPROVED",
            EOS_BUDGET_REQUEST_REVISION_TABLE.c.source_application_id
            == application["application_id"],
            EOS_BUDGET_REQUEST_REVISION_TABLE.c.source_application_revision
            == application["current_revision"],
            EOS_BUDGET_REQUEST_REVISION_TABLE.c.source_kind
            == "PROJECT_APPLICATION_BUDGET_INTENT",
        )
        .limit(1)
    )
    if approved_request is not None:
        binding = session.scalar(
            select(EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_id)
            .where(
                EOS_PROJECT_BUDGET_BINDING_TABLE.c.tenant_id
                == application["tenant_id"],
                EOS_PROJECT_BUDGET_BINDING_TABLE.c.project_id
                == application["approved_project_id"],
                EOS_PROJECT_BUDGET_BINDING_TABLE.c.state == "APPROVED",
            )
            .limit(1)
        )
        return (
            "BUDGET_APPROVED",
            None,
            "AVAILABLE" if binding is not None else "BLOCKED",
        )
    if intent["mode"] == "ROUGH":
        return "BUDGET_DETAIL_REQUIRED", None, "BLOCKED"
    return "BUDGET_BLOCKED", "INITIAL_BUDGET_AUTHORITY_MISSING", "BLOCKED"


def _instant(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("issued_at must be a timezone-aware datetime")
    return value.astimezone(UTC)


def _tenant_code(value: object) -> str:
    normalized = str(value).strip().upper() if value is not None else ""
    if _TENANT_CODE.fullmatch(normalized) is None:
        raise _invalid("tenant_id must be the four-character tenant code")
    return normalized


def _request_code(value: object) -> str:
    normalized = str(value).strip().upper() if value is not None else ""
    if _REQUEST_CODE.fullmatch(normalized) is None:
        raise _invalid("project_request_code has invalid syntax")
    return normalized


def _purpose_type(value: object) -> str:
    normalized = str(value).strip().upper() if value is not None else ""
    if normalized not in PROJECT_PURPOSE_TYPES:
        raise _invalid(f"purpose_type must be one of {sorted(PROJECT_PURPOSE_TYPES)}")
    return normalized


def _optional_application_state(value: object) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip().upper()
    if normalized not in PROJECT_APPLICATION_STATES:
        raise _invalid(f"state must be one of {sorted(PROJECT_APPLICATION_STATES)}")
    return normalized


def _uuid(field_name: str, value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _invalid(f"{field_name} must be a UUID") from exc


def _optional_uuid(field_name: str, value: object) -> str | None:
    return None if value is None else _uuid(field_name, value)


def _scoped_id(field_name: str, value: object) -> str:
    normalized = str(value).strip() if value is not None else ""
    if _SCOPED_ID.fullmatch(normalized) is None:
        raise _invalid(f"{field_name} has invalid stable-reference syntax")
    return normalized


def _text(field_name: str, value: object, maximum: int) -> str:
    normalized = str(value).strip() if value is not None else ""
    if not normalized or len(normalized) > maximum:
        raise _invalid(f"{field_name} must contain 1..{maximum} characters")
    return normalized


def _optional_bounded_text(field_name: str, value: object, maximum: int) -> str:
    normalized = str(value).strip() if value is not None else ""
    if len(normalized) > maximum:
        raise _invalid(f"{field_name} must contain at most {maximum} characters")
    return normalized


def _currency(value: object) -> str:
    normalized = str(value).strip().upper() if value is not None else ""
    if _CURRENCY.fullmatch(normalized) is None:
        raise _invalid("currency must be a three-letter uppercase code")
    return normalized


def _optional_date(field_name: str, value: object) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime) or not isinstance(value, date):
        raise _invalid(f"{field_name} must be a date")
    return value


def _positive_int(field_name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _invalid(f"{field_name} must be a positive integer")
    return value


def _bounded_limit(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 100:
        raise _invalid("limit must be an integer between 1 and 100")
    return value


def _invalid(detail: str) -> EosProjectApplicationError:
    return EosProjectApplicationError(
        "EOS_PROJECT_APPLICATION_INVALID", detail, status_code=422
    )


def _conflict(detail: str) -> EosProjectApplicationError:
    return EosProjectApplicationError(
        "EOS_PROJECT_APPLICATION_CONFLICT", detail, status_code=409
    )


def _version_conflict() -> EosProjectApplicationError:
    return EosProjectApplicationError(
        "EOS_PROJECT_APPLICATION_VERSION_CONFLICT",
        "Project application version changed before mutation",
        status_code=409,
    )


def _not_found() -> EosProjectApplicationError:
    return EosProjectApplicationError(
        "EOS_PROJECT_APPLICATION_NOT_FOUND",
        "Project application was not found in tenant scope",
        status_code=404,
    )


def _unavailable() -> EosProjectApplicationError:
    return EosProjectApplicationError(
        "EOS_PROJECT_APPLICATION_PERSISTENCE_FAILED",
        "Project application persistence is unavailable",
        status_code=503,
        retryable=True,
    )
