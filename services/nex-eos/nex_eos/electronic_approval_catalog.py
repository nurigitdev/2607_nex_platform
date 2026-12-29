from __future__ import annotations

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from nex_runtime.hr_leave_cancellation_contracts import (
    CANCELLATION_HANDLER,
    CANCELLATION_OPERATION,
    CANCELLATION_SCOPE,
    CANCELLATION_TEMPLATE_FIELDS,
    HrLeaveCancellationPolicy,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    and_,
    or_,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .business_transactions import EOS_METADATA
from .electronic_approval_inventory import (
    DOCUMENT_ACTIVATION_STATES,
    DOCUMENT_AGGREGATE_CLASSES,
    DOCUMENT_AMOUNT_POLICIES,
    DOCUMENT_PRIVACY_CLASSES,
    DOCUMENT_PROJECT_POLICIES,
    ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY,
    ElectronicApprovalInventoryItem,
)

DOCUMENT_TEMPLATE_CONTROLS = frozenset(
    {
        "TEXT",
        "MULTILINE_TEXT",
        "DATE",
        "DATE_RANGE",
        "NUMBER",
        "MONEY",
        "SELECT",
        "EMPLOYEE",
        "COMPANY",
        "PROJECT",
    }
)
_TRANSITIONS = {
    "DESIGN_CANDIDATE": "REVIEWED",
    "REVIEWED": "ADMITTED_INACTIVE",
    "ADMITTED_INACTIVE": "ACTIVE",
    "ACTIVE": "RETIRED",
}
_SCOPED_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,191}$")
_TYPE_CODE = re.compile(r"^[A-Z][A-Z0-9_]*\.[A-Z][A-Z0-9_]*\.[A-Z][A-Z0-9_]*$")
_FIELD_KEY = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_BLOCKER = re.compile(r"^[A-Z][A-Z0-9_]{1,127}$")


EOS_EA_DOCUMENT_DEFINITION_TABLE = Table(
    "eos_ea_doc_definition",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("definition_id", Uuid(as_uuid=False), primary_key=True),
    Column("document_type_code", String(192), nullable=False),
    Column("catalog_version", String(64), nullable=False),
    Column("definition_version", Integer, nullable=False),
    Column("display_name_ko", String(120), nullable=False),
    Column("aggregate_class", String(32), nullable=False),
    Column("domain_owner", String(64), nullable=False),
    Column("amount_policy", String(24), nullable=False),
    Column("project_policy", String(16), nullable=False),
    Column("privacy_classification", String(32), nullable=False),
    Column("current_contract", String(64), nullable=False),
    Column("template_definition", JSON, nullable=False),
    Column("template_digest", String(71), nullable=False),
    Column("renderer_compatibility_version", Integer, nullable=False),
    Column("handler_key", String(192), nullable=True),
    Column("oa_action", String(192), nullable=True),
    Column("approval_policy_ref", String(192), nullable=True),
    Column("aliases", JSON, nullable=False),
    Column("definition_digest", String(71), nullable=False),
    Column("created_by_subject_id", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "document_type_code",
        "definition_version",
        name="ux_eos_ea_doc_definition_version",
    ),
    CheckConstraint(
        "definition_version > 0 AND renderer_compatibility_version > 0",
        name="ck_eos_ea_doc_definition_version",
    ),
)
Index(
    "ix_eos_ea_doc_definition_lookup",
    EOS_EA_DOCUMENT_DEFINITION_TABLE.c.tenant_id,
    EOS_EA_DOCUMENT_DEFINITION_TABLE.c.document_type_code,
    EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_version,
)

EOS_EA_DOCUMENT_ACTIVATION_TABLE = Table(
    "eos_ea_doc_activation",
    EOS_METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("definition_id", Uuid(as_uuid=False), primary_key=True),
    Column("document_type_code", String(192), nullable=False),
    Column("state", String(24), nullable=False),
    Column("activation_blockers", JSON, nullable=False),
    Column("effective_from", DateTime(timezone=True), nullable=True),
    Column("effective_until", DateTime(timezone=True), nullable=True),
    Column("version", Integer, nullable=False),
    Column("updated_by_subject_id", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ("tenant_id", "definition_id"),
        (
            "eos_ea_doc_definition.tenant_id",
            "eos_ea_doc_definition.definition_id",
        ),
        name="fk_eos_ea_doc_activation_definition",
        ondelete="RESTRICT",
    ),
    CheckConstraint("version > 0", name="ck_eos_ea_doc_activation_version"),
)
Index(
    "ux_eos_ea_doc_one_active_version",
    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.tenant_id,
    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.document_type_code,
    unique=True,
    postgresql_where=EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.state == "ACTIVE",
    sqlite_where=EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.state == "ACTIVE",
)
Index(
    "ix_eos_ea_doc_activation_lookup",
    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.tenant_id,
    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.state,
    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.document_type_code,
)


class EosElectronicApprovalCatalogError(RuntimeError):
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
class ElectronicApprovalDefinitionInput:
    tenant_id: str
    definition_id: str
    document_type_code: str
    catalog_version: str
    definition_version: int
    display_name_ko: str
    aggregate_class: str
    domain_owner: str
    amount_policy: str
    project_policy: str
    privacy_classification: str
    current_contract: str
    template_definition: Mapping[str, Any]
    renderer_compatibility_version: int
    created_by_subject_id: str
    activation_blockers: Sequence[str]
    handler_key: str | None = None
    oa_action: str | None = None
    approval_policy_ref: str | None = None
    aliases: Sequence[str] = ()


class SqlAlchemyEosElectronicApprovalCatalogRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def append_definition(
        self,
        value: ElectronicApprovalDefinitionInput,
        *,
        created_at: datetime | None = None,
    ) -> dict[str, Any]:
        payload = _definition_payload(value)
        now = _instant(created_at)
        try:
            with self._session_factory.begin() as session:
                existing = (
                    session.execute(
                        select(EOS_EA_DOCUMENT_DEFINITION_TABLE).where(
                            EOS_EA_DOCUMENT_DEFINITION_TABLE.c.tenant_id
                            == payload["tenant_id"],
                            EOS_EA_DOCUMENT_DEFINITION_TABLE.c.document_type_code
                            == payload["document_type_code"],
                            EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_version
                            == payload["definition_version"],
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if existing is not None:
                    if existing["definition_digest"] != payload["definition_digest"]:
                        raise _conflict("Definition version has different semantics")
                    return self._projection(session, dict(existing))
                session.execute(
                    EOS_EA_DOCUMENT_DEFINITION_TABLE.insert().values(
                        **payload,
                        created_at=now,
                    )
                )
                session.execute(
                    EOS_EA_DOCUMENT_ACTIVATION_TABLE.insert().values(
                        tenant_id=payload["tenant_id"],
                        definition_id=payload["definition_id"],
                        document_type_code=payload["document_type_code"],
                        state="DESIGN_CANDIDATE",
                        activation_blockers=list(value.activation_blockers),
                        effective_from=None,
                        effective_until=None,
                        version=1,
                        updated_by_subject_id=payload["created_by_subject_id"],
                        created_at=now,
                        updated_at=now,
                    )
                )
                return self._projection(session, {**payload, "created_at": now})
        except EosElectronicApprovalCatalogError:
            raise
        except IntegrityError as exc:
            raise _conflict("Definition identity conflicts") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def get_definition(
        self,
        *,
        tenant_id: str,
        definition_id: str,
    ) -> dict[str, Any] | None:
        tenant = _scoped("tenant_id", tenant_id)
        identity = _uuid("definition_id", definition_id)
        try:
            with self._session_factory() as session:
                row = (
                    session.execute(
                        select(EOS_EA_DOCUMENT_DEFINITION_TABLE).where(
                            EOS_EA_DOCUMENT_DEFINITION_TABLE.c.tenant_id == tenant,
                            EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_id
                            == identity,
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                return None if row is None else self._projection(session, dict(row))
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def list_definitions(
        self,
        *,
        tenant_id: str,
        document_type_code: str | None = None,
    ) -> list[dict[str, Any]]:
        tenant = _scoped("tenant_id", tenant_id)
        statement = select(EOS_EA_DOCUMENT_DEFINITION_TABLE).where(
            EOS_EA_DOCUMENT_DEFINITION_TABLE.c.tenant_id == tenant
        )
        if document_type_code is not None:
            statement = statement.where(
                EOS_EA_DOCUMENT_DEFINITION_TABLE.c.document_type_code
                == _type_code(document_type_code)
            )
        statement = statement.order_by(
            EOS_EA_DOCUMENT_DEFINITION_TABLE.c.document_type_code,
            EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_version,
        )
        try:
            with self._session_factory() as session:
                return [
                    self._projection(session, dict(row))
                    for row in session.execute(statement).mappings()
                ]
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def transition(
        self,
        *,
        tenant_id: str,
        definition_id: str,
        expected_version: int,
        target_state: str,
        actor_subject_id: str,
        remaining_blockers: Sequence[str] | None = None,
        effective_from: datetime | None = None,
        effective_until: datetime | None = None,
        changed_at: datetime | None = None,
    ) -> dict[str, Any]:
        tenant = _scoped("tenant_id", tenant_id)
        identity = _uuid("definition_id", definition_id)
        expected = _positive_int("expected_version", expected_version)
        target = _activation_state(target_state)
        actor = _scoped("actor_subject_id", actor_subject_id)
        now = _instant(changed_at)
        try:
            with self._session_factory.begin() as session:
                activation = (
                    session.execute(
                        select(EOS_EA_DOCUMENT_ACTIVATION_TABLE)
                        .where(
                            EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.tenant_id == tenant,
                            EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.definition_id
                            == identity,
                        )
                        .with_for_update()
                    )
                    .mappings()
                    .one_or_none()
                )
                if activation is None:
                    raise _not_found()
                current = dict(activation)
                if current["version"] != expected:
                    raise _version_conflict()
                if current["state"] == target:
                    definition = self._definition(session, tenant, identity)
                    return _catalog_projection(definition, current)
                if _TRANSITIONS.get(current["state"]) != target:
                    raise _invalid_transition(current["state"], target)
                blockers = (
                    list(current["activation_blockers"])
                    if remaining_blockers is None
                    else _blockers(remaining_blockers)
                )
                definition = self._definition(session, tenant, identity)
                start = _optional_instant(effective_from)
                finish = _optional_instant(effective_until)
                if target == "ADMITTED_INACTIVE" and blockers:
                    raise _admission_denied("Activation blockers remain")
                if target == "ACTIVE":
                    _require_activation_ready(definition, blockers, start)
                if target == "RETIRED":
                    start = _project_instant(current["effective_from"])
                    finish = finish or now
                if finish is not None and (start is None or finish <= start):
                    raise _invalid("effective_until", "must be after effective_from")
                values = {
                    "state": target,
                    "activation_blockers": blockers,
                    "effective_from": start,
                    "effective_until": finish,
                    "version": expected + 1,
                    "updated_by_subject_id": actor,
                    "updated_at": now,
                }
                session.execute(
                    update(EOS_EA_DOCUMENT_ACTIVATION_TABLE)
                    .where(
                        EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.tenant_id == tenant,
                        EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.definition_id == identity,
                        EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.version == expected,
                    )
                    .values(**values)
                )
                return self._projection(session, definition)
        except EosElectronicApprovalCatalogError:
            raise
        except IntegrityError as exc:
            raise _conflict("Another active definition already exists") from exc
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def list_active(
        self,
        *,
        tenant_id: str,
        renderer_compatibility_version: int,
        at: datetime | None = None,
    ) -> list[dict[str, Any]]:
        tenant = _scoped("tenant_id", tenant_id)
        renderer = _positive_int(
            "renderer_compatibility_version", renderer_compatibility_version
        )
        instant = _instant(at)
        statement = (
            select(
                EOS_EA_DOCUMENT_DEFINITION_TABLE,
                *[
                    column.label(f"activation_{column.name}")
                    for column in EOS_EA_DOCUMENT_ACTIVATION_TABLE.c
                    if column.name not in {"tenant_id", "definition_id"}
                ],
            )
            .join(
                EOS_EA_DOCUMENT_ACTIVATION_TABLE,
                and_(
                    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.tenant_id
                    == EOS_EA_DOCUMENT_DEFINITION_TABLE.c.tenant_id,
                    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.definition_id
                    == EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_id,
                ),
            )
            .where(
                EOS_EA_DOCUMENT_DEFINITION_TABLE.c.tenant_id == tenant,
                EOS_EA_DOCUMENT_DEFINITION_TABLE.c.renderer_compatibility_version
                <= renderer,
                EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.state == "ACTIVE",
                EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.effective_from <= instant,
                or_(
                    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.effective_until.is_(None),
                    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.effective_until > instant,
                ),
            )
            .order_by(EOS_EA_DOCUMENT_DEFINITION_TABLE.c.display_name_ko)
        )
        try:
            with self._session_factory() as session:
                projections = []
                for row in session.execute(statement).mappings():
                    mapped = dict(row)
                    definition = {
                        column.name: mapped[column.name]
                        for column in EOS_EA_DOCUMENT_DEFINITION_TABLE.c
                    }
                    activation = {
                        "tenant_id": definition["tenant_id"],
                        "definition_id": definition["definition_id"],
                        **{
                            column.name: mapped[f"activation_{column.name}"]
                            for column in EOS_EA_DOCUMENT_ACTIVATION_TABLE.c
                            if column.name not in {"tenant_id", "definition_id"}
                        },
                    }
                    projections.append(_catalog_projection(definition, activation))
                return projections
        except SQLAlchemyError as exc:
            raise _unavailable() from exc

    def _definition(
        self, session: Session, tenant_id: str, definition_id: str
    ) -> dict[str, Any]:
        row = (
            session.execute(
                select(EOS_EA_DOCUMENT_DEFINITION_TABLE).where(
                    EOS_EA_DOCUMENT_DEFINITION_TABLE.c.tenant_id == tenant_id,
                    EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_id == definition_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise _not_found()
        return dict(row)

    def _projection(
        self, session: Session, definition: dict[str, Any]
    ) -> dict[str, Any]:
        activation = (
            session.execute(
                select(EOS_EA_DOCUMENT_ACTIVATION_TABLE).where(
                    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.tenant_id
                    == definition["tenant_id"],
                    EOS_EA_DOCUMENT_ACTIVATION_TABLE.c.definition_id
                    == definition["definition_id"],
                )
            )
            .mappings()
            .one()
        )
        return _catalog_projection(definition, dict(activation))


class EosElectronicApprovalCatalogService:
    def __init__(
        self, repository: SqlAlchemyEosElectronicApprovalCatalogRepository
    ) -> None:
        self._repository = repository

    def seed_candidate_inventory(
        self,
        *,
        tenant_id: str,
        catalog_version: str,
        actor_subject_id: str,
        created_at: datetime | None = None,
    ) -> list[dict[str, Any]]:
        return [
            self._repository.append_definition(
                candidate_definition_input(
                    item,
                    tenant_id=tenant_id,
                    catalog_version=catalog_version,
                    actor_subject_id=actor_subject_id,
                ),
                created_at=created_at,
            )
            for item in ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY
        ]


def candidate_definition_input(
    item: ElectronicApprovalInventoryItem,
    *,
    tenant_id: str,
    catalog_version: str,
    actor_subject_id: str,
) -> ElectronicApprovalDefinitionInput:
    tenant = _scoped("tenant_id", tenant_id)
    version = _scoped("catalog_version", catalog_version)
    actor = _scoped("actor_subject_id", actor_subject_id)
    identity = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"nex-eos:ea-doc:{tenant}:{item.document_type_code}:1",
        )
    )
    return ElectronicApprovalDefinitionInput(
        tenant_id=tenant,
        definition_id=identity,
        document_type_code=item.document_type_code,
        catalog_version=version,
        definition_version=1,
        display_name_ko=item.display_name_ko,
        aggregate_class=item.aggregate_class,
        domain_owner=item.domain_owner,
        amount_policy=item.amount_policy,
        project_policy=item.project_policy,
        privacy_classification=item.privacy_classification,
        current_contract=item.current_contract,
        template_definition=_candidate_template(item),
        renderer_compatibility_version=1,
        created_by_subject_id=actor,
        activation_blockers=item.activation_blockers,
    )


def _candidate_template(item: ElectronicApprovalInventoryItem) -> dict[str, Any]:
    fields: list[dict[str, Any]] = []
    if item.project_policy != "FORBIDDEN":
        fields.append(
            {
                "key": "project_code",
                "label": "Project Code",
                "control": "PROJECT",
                "required": item.project_policy == "REQUIRED",
            }
        )
    if item.amount_policy != "FORBIDDEN":
        fields.append(
            {
                "key": "requested_amount",
                "label": "금액",
                "control": "MONEY",
                "required": item.amount_policy == "REQUIRED",
            }
        )
    fields.append(
        {
            "key": "details",
            "label": "내용",
            "control": "MULTILINE_TEXT",
            "required": True,
        }
    )
    return {
        "template_kind": "FIELD_LIST",
        "title": {
            "default": item.display_name_ko,
            "editable": True,
            "required": True,
        },
        "fields": fields,
    }


def _definition_payload(value: ElectronicApprovalDefinitionInput) -> dict[str, Any]:
    payload = {
        "tenant_id": _scoped("tenant_id", value.tenant_id),
        "definition_id": _uuid("definition_id", value.definition_id),
        "document_type_code": _type_code(value.document_type_code),
        "catalog_version": _scoped("catalog_version", value.catalog_version),
        "definition_version": _positive_int(
            "definition_version", value.definition_version
        ),
        "display_name_ko": _text("display_name_ko", value.display_name_ko, 120),
        "aggregate_class": _member(
            "aggregate_class", value.aggregate_class, DOCUMENT_AGGREGATE_CLASSES
        ),
        "domain_owner": _scoped("domain_owner", value.domain_owner),
        "amount_policy": _member(
            "amount_policy", value.amount_policy, DOCUMENT_AMOUNT_POLICIES
        ),
        "project_policy": _member(
            "project_policy", value.project_policy, DOCUMENT_PROJECT_POLICIES
        ),
        "privacy_classification": _member(
            "privacy_classification",
            value.privacy_classification,
            DOCUMENT_PRIVACY_CLASSES,
        ),
        "current_contract": _scoped("current_contract", value.current_contract),
        "template_definition": _template(
            value.template_definition,
            cancellation=value.document_type_code == CANCELLATION_OPERATION,
        ),
        "renderer_compatibility_version": _positive_int(
            "renderer_compatibility_version",
            value.renderer_compatibility_version,
        ),
        "handler_key": _optional_scoped("handler_key", value.handler_key),
        "oa_action": _optional_scoped("oa_action", value.oa_action),
        "approval_policy_ref": _optional_scoped(
            "approval_policy_ref", value.approval_policy_ref
        ),
        "aliases": _aliases(value.aliases),
        "created_by_subject_id": _scoped(
            "created_by_subject_id", value.created_by_subject_id
        ),
    }
    if payload["document_type_code"] == CANCELLATION_OPERATION:
        policy = payload["template_definition"]["handler_policy"]
        if (
            payload["handler_key"] != CANCELLATION_HANDLER
            or payload["oa_action"] != CANCELLATION_SCOPE
            or payload["approval_policy_ref"] != policy["approval_policy_id"]
        ):
            raise _invalid(
                "handler_policy",
                "must bind the cancellation handler/action/approval policy",
            )
    elif payload["handler_key"] == CANCELLATION_HANDLER:
        raise _invalid("handler_key", "cancellation handler requires its own operation")
    _require_inventory_compatibility(payload)
    payload["template_digest"] = semantic_sha256_hash_ref(
        {
            "domain": "EOS-EA-DOCUMENT-TEMPLATE-V1",
            "template": payload["template_definition"],
        }
    )
    payload["definition_digest"] = semantic_sha256_hash_ref(
        {"domain": "EOS-EA-DOCUMENT-DEFINITION-V1", **payload}
    )
    _blockers(value.activation_blockers)
    return payload


def _require_inventory_compatibility(payload: Mapping[str, Any]) -> None:
    from .electronic_approval_inventory import GOVERNED_ELECTRONIC_APPROVAL_EXTENSIONS

    expected = next(
        (
            item
            for item in (
                *ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY,
                *GOVERNED_ELECTRONIC_APPROVAL_EXTENSIONS,
            )
            if item.document_type_code == payload["document_type_code"]
        ),
        None,
    )
    if expected is None:
        raise _invalid("document_type_code", "is not admitted by the inventory")
    for field in (
        "display_name_ko",
        "aggregate_class",
        "domain_owner",
        "amount_policy",
        "project_policy",
        "privacy_classification",
        "current_contract",
    ):
        if payload[field] != getattr(expected, field):
            raise _invalid(field, "does not match the admitted inventory")
    field_map = {item["key"]: item for item in payload["template_definition"]["fields"]}
    if expected.project_policy == "REQUIRED" and not field_map.get(
        "project_code", {}
    ).get("required"):
        raise _invalid("template_definition", "must require Project Code")
    if expected.project_policy == "FORBIDDEN" and "project_code" in field_map:
        raise _invalid("template_definition", "must forbid Project Code")
    if expected.amount_policy == "REQUIRED" and not field_map.get(
        "requested_amount", {}
    ).get("required"):
        raise _invalid("template_definition", "must require amount")
    if expected.amount_policy == "FORBIDDEN" and "requested_amount" in field_map:
        raise _invalid("template_definition", "must forbid amount")


def _template(value: Mapping[str, Any], *, cancellation=False) -> dict[str, Any]:
    keys = {
        "template_kind",
        "title",
        "fields",
    } | ({"handler_policy"} if cancellation else set())
    if not isinstance(value, Mapping) or set(value) != keys:
        raise _invalid("template_definition", "has invalid root keys")
    if value.get("template_kind") != "FIELD_LIST":
        raise _invalid("template_definition", "has unsupported template kind")
    title = value.get("title")
    if not isinstance(title, Mapping) or set(title) != {
        "default",
        "editable",
        "required",
    }:
        raise _invalid("template_definition.title", "is invalid")
    normalized_title = {
        "default": _text("template title", title.get("default"), 300),
        "editable": _boolean("template title editable", title.get("editable")),
        "required": _boolean("template title required", title.get("required")),
    }
    raw_fields = value.get("fields")
    if not isinstance(raw_fields, list) or not raw_fields or len(raw_fields) > 64:
        raise _invalid("template_definition.fields", "must be a non-empty list")
    fields = []
    keys: set[str] = set()
    for raw in raw_fields:
        if not isinstance(raw, Mapping) or not set(raw).issubset(
            {"key", "label", "control", "required", "options"}
        ):
            raise _invalid("template field", "has invalid keys")
        key = raw.get("key")
        if not isinstance(key, str) or _FIELD_KEY.fullmatch(key) is None:
            raise _invalid("template field key", "is invalid")
        if key in keys:
            raise _invalid("template field key", "is duplicated")
        keys.add(key)
        control = _member(
            "template field control",
            raw.get("control"),
            DOCUMENT_TEMPLATE_CONTROLS
            | ({"LEAVE_CANCELLATION_TARGETS"} if cancellation else set()),
        )
        field = {
            "key": key,
            "label": _text("template field label", raw.get("label"), 120),
            "control": control,
            "required": _boolean("template field required", raw.get("required")),
        }
        options = raw.get("options")
        if control == "SELECT":
            if not isinstance(options, list) or not options or len(options) > 100:
                raise _invalid("template field options", "are required for SELECT")
            field["options"] = [_text("template option", item, 120) for item in options]
        elif options is not None:
            raise _invalid("template field options", "are allowed only for SELECT")
        fields.append(field)
    result = {
        "template_kind": "FIELD_LIST",
        "title": normalized_title,
        "fields": fields,
    }
    if cancellation:
        field_map = {item["key"]: item for item in fields}
        if set(field_map) != set(CANCELLATION_TEMPLATE_FIELDS) or any(
            field_map[key]["control"] != control or not field_map[key]["required"]
            for key, control in CANCELLATION_TEMPLATE_FIELDS.items()
        ):
            raise _invalid(
                "template_definition", "must contain only typed cancellation inputs"
            )
        try:
            result["handler_policy"] = HrLeaveCancellationPolicy.model_validate(
                value["handler_policy"]
            ).model_dump(mode="json")
        except ValueError as exc:
            raise _invalid(
                "handler_policy", "must be a valid immutable cancellation policy"
            ) from exc
    return result


def _require_activation_ready(
    definition: Mapping[str, Any], blockers: list[str], effective_from: datetime | None
) -> None:
    if (
        definition["document_type_code"] == CANCELLATION_OPERATION
        or definition["handler_key"] == CANCELLATION_HANDLER
    ):
        if definition["renderer_compatibility_version"] < 2:
            raise _admission_denied("Cancellation runtime is not admitted without the version-2 renderer")
        if definition["document_type_code"] != CANCELLATION_OPERATION or definition["handler_key"] != CANCELLATION_HANDLER or definition["oa_action"] != CANCELLATION_SCOPE:
            raise _admission_denied("Cancellation operation/handler/action differs")
        try:
            policy = HrLeaveCancellationPolicy.model_validate(definition["template_definition"]["handler_policy"])
            if str(policy.approval_policy_id) != definition["approval_policy_ref"]:
                raise ValueError("Policy binding differs")
        except (ValueError, KeyError, TypeError) as exc:
            raise _admission_denied("Cancellation policy is not admitted") from exc
    if blockers:
        raise _admission_denied("Activation blockers remain")
    if effective_from is None:
        raise _admission_denied("effective_from is required")
    for field in ("handler_key", "oa_action", "approval_policy_ref"):
        if not definition[field]:
            raise _admission_denied(f"{field} is required")
    from nex_runtime.hr_effect_contracts import HR_EFFECT_HANDLER, HR_EFFECT_OPERATIONS

    if definition["handler_key"] == HR_EFFECT_HANDLER:
        if definition["document_type_code"] not in HR_EFFECT_OPERATIONS:
            raise _admission_denied("Typed HR handler operation is not admitted")
        from .hr_approval_effects import require_effect_template

        try:
            require_effect_template(dict(definition))
        except ValueError as exc:
            raise _admission_denied("Typed HR effect template is incomplete") from exc
    from nex_runtime.organization_history_contracts import (
        HISTORY_DOCUMENT_TYPE,
        HISTORY_HANDLER,
    )

    if (
        definition["handler_key"] == HISTORY_HANDLER
        or definition["document_type_code"] == HISTORY_DOCUMENT_TYPE
    ):
        from .organization_history_admission import require_history_definition

        try:
            require_history_definition(definition)
        except ValueError as exc:
            raise _admission_denied(
                "Typed organization history definition differs"
            ) from exc


def catalog_transition_is_replay(value, command, actor):
    current = value["activation"]

    def instant(value):
        return (
            None
            if value is None
            else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        )

    return (
        current["version"] == command.expected_version + 1
        and current["state"] == command.target_state
        and current["updated_by_subject_id"] == actor
        and (
            command.target_state not in {"ACTIVE", "RETIRED"}
            or (
                instant(current["effective_from"]) == command.effective_from
                and instant(current["effective_until"]) == command.effective_until
            )
        )
    )


def _catalog_projection(
    definition: Mapping[str, Any], activation: Mapping[str, Any]
) -> dict[str, Any]:
    projection = {
        "schema_version": "eos_ea_document_definition.v1",
        **{
            key: definition[key]
            for key in (
                "tenant_id",
                "definition_id",
                "document_type_code",
                "catalog_version",
                "definition_version",
                "display_name_ko",
                "aggregate_class",
                "domain_owner",
                "amount_policy",
                "project_policy",
                "privacy_classification",
                "current_contract",
                "template_definition",
                "template_digest",
                "renderer_compatibility_version",
                "handler_key",
                "oa_action",
                "approval_policy_ref",
                "aliases",
                "definition_digest",
                "created_by_subject_id",
                "created_at",
            )
        },
        "activation": {
            key: activation[key]
            for key in (
                "state",
                "activation_blockers",
                "effective_from",
                "effective_until",
                "version",
                "updated_by_subject_id",
                "created_at",
                "updated_at",
            )
        },
    }
    projection["created_at"] = _project_instant(projection["created_at"])
    for field in ("effective_from", "effective_until", "created_at", "updated_at"):
        projection["activation"][field] = _project_instant(
            projection["activation"][field]
        )
    return projection


def _aliases(values: Sequence[str]) -> list[str]:
    aliases = [_type_code(value) for value in values]
    if len(aliases) != len(set(aliases)):
        raise _invalid("aliases", "must be unique")
    return aliases


def _blockers(values: Sequence[str]) -> list[str]:
    if isinstance(values, (str, bytes)):
        raise _invalid("activation_blockers", "must be a sequence")
    blockers = list(values)
    if len(blockers) != len(set(blockers)) or any(
        not isinstance(item, str) or _BLOCKER.fullmatch(item) is None
        for item in blockers
    ):
        raise _invalid("activation_blockers", "are invalid")
    return blockers


def _member(field: str, value: Any, allowed: frozenset[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise _invalid(field, "is invalid")
    return value


def _type_code(value: Any) -> str:
    if not isinstance(value, str) or _TYPE_CODE.fullmatch(value) is None:
        raise _invalid("document_type_code", "is invalid")
    return value


def _activation_state(value: Any) -> str:
    return _member("target_state", value, DOCUMENT_ACTIVATION_STATES)


def _scoped(field: str, value: Any) -> str:
    if not isinstance(value, str) or _SCOPED_ID.fullmatch(value) is None:
        raise _invalid(field, "is invalid")
    return value


def _optional_scoped(field: str, value: Any) -> str | None:
    return None if value is None else _scoped(field, value)


def _uuid(field: str, value: Any) -> str:
    try:
        parsed = uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise _invalid(field, "must be a UUID") from exc
    return str(parsed)


def _text(field: str, value: Any, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise _invalid(field, "is invalid")
    return value.strip()


def _boolean(field: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise _invalid(field, "must be boolean")
    return value


def _positive_int(field: str, value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise _invalid(field, "must be a positive integer")
    return value


def _instant(value: datetime | None) -> datetime:
    return _optional_instant(value) or datetime.now(UTC)


def _optional_instant(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _invalid("datetime", "must be timezone-aware")
    return value.astimezone(UTC)


def _project_instant(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _invalid(field: str, detail: str) -> EosElectronicApprovalCatalogError:
    return EosElectronicApprovalCatalogError(
        "EA_DOCUMENT_CATALOG_INVALID",
        f"{field} {detail}",
        status_code=422,
    )


def _conflict(detail: str) -> EosElectronicApprovalCatalogError:
    return EosElectronicApprovalCatalogError(
        "EA_DOCUMENT_CATALOG_CONFLICT", detail, status_code=409
    )


def _version_conflict() -> EosElectronicApprovalCatalogError:
    return EosElectronicApprovalCatalogError(
        "EA_DOCUMENT_CATALOG_VERSION_CONFLICT",
        "Activation version is stale",
        status_code=409,
    )


def _invalid_transition(current: str, target: str) -> EosElectronicApprovalCatalogError:
    return EosElectronicApprovalCatalogError(
        "EA_DOCUMENT_CATALOG_TRANSITION_INVALID",
        f"Cannot transition from {current} to {target}",
        status_code=409,
    )


def _admission_denied(detail: str) -> EosElectronicApprovalCatalogError:
    return EosElectronicApprovalCatalogError(
        "EA_DOCUMENT_CATALOG_ADMISSION_DENIED", detail, status_code=409
    )


def _not_found() -> EosElectronicApprovalCatalogError:
    return EosElectronicApprovalCatalogError(
        "EA_DOCUMENT_CATALOG_NOT_FOUND", "Definition was not found", status_code=404
    )


def _unavailable() -> EosElectronicApprovalCatalogError:
    return EosElectronicApprovalCatalogError(
        "EA_DOCUMENT_CATALOG_UNAVAILABLE",
        "Electronic approval catalog is unavailable",
        status_code=503,
        retryable=True,
    )


__all__ = (
    "DOCUMENT_TEMPLATE_CONTROLS",
    "EOS_EA_DOCUMENT_ACTIVATION_TABLE",
    "EOS_EA_DOCUMENT_DEFINITION_TABLE",
    "ElectronicApprovalDefinitionInput",
    "EosElectronicApprovalCatalogError",
    "EosElectronicApprovalCatalogService",
    "SqlAlchemyEosElectronicApprovalCatalogRepository",
    "candidate_definition_input",
)
