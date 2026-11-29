from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from nex_eos import (
    ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY,
    EOS_METADATA,
    ElectronicApprovalDefinitionInput,
    EosElectronicApprovalCatalogError,
    EosElectronicApprovalCatalogService,
    SqlAlchemyEosElectronicApprovalCatalogRepository,
    candidate_definition_input,
)
from run_migrations import load_migrations
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "VO00"
NOW = datetime(2026, 11, 29, 10, 0, tzinfo=UTC)


@pytest.fixture
def catalog():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    repository = SqlAlchemyEosElectronicApprovalCatalogRepository(factory)
    yield repository, EosElectronicApprovalCatalogService(repository)
    engine.dispose()


def _ready_definition(*, tenant_id: str = TENANT) -> ElectronicApprovalDefinitionInput:
    candidate = candidate_definition_input(
        ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[0],
        tenant_id=tenant_id,
        catalog_version="2026.11",
        actor_subject_id="catalog-admin",
    )
    return replace(
        candidate,
        definition_id=str(uuid.uuid4()),
        activation_blockers=(),
        handler_key="eos.electronic_approval_document.v1",
        oa_action="document:leave:submit",
        approval_policy_ref="approval-policy:hr-leave:v1",
    )


def _advance_to_inactive(repository, definition):
    current = definition
    for target in ("REVIEWED", "ADMITTED_INACTIVE"):
        current = repository.transition(
            tenant_id=current["tenant_id"],
            definition_id=current["definition_id"],
            expected_version=current["activation"]["version"],
            target_state=target,
            actor_subject_id="operator",
            remaining_blockers=(),
            changed_at=NOW,
        )
    return current


def test_seed_inventory_persists_46_inactive_immutable_definitions(catalog) -> None:
    repository, service = catalog
    seeded = service.seed_candidate_inventory(
        tenant_id=TENANT,
        catalog_version="2026.11",
        actor_subject_id="catalog-admin",
        created_at=NOW,
    )
    replay = service.seed_candidate_inventory(
        tenant_id=TENANT,
        catalog_version="2026.11",
        actor_subject_id="catalog-admin",
        created_at=NOW + timedelta(minutes=1),
    )

    assert len(seeded) == len(replay) == 46
    assert [item["definition_digest"] for item in replay] == [
        item["definition_digest"] for item in seeded
    ]
    assert {item["activation"]["state"] for item in seeded} == {"DESIGN_CANDIDATE"}
    assert (
        repository.list_active(
            tenant_id=TENANT,
            renderer_compatibility_version=1,
            at=NOW,
        )
        == []
    )
    assert len(repository.list_definitions(tenant_id=TENANT)) == 46
    assert (
        len(
            repository.list_definitions(
                tenant_id=TENANT, document_type_code="HR.LEAVE.REQUEST"
            )
        )
        == 1
    )

    leave = next(
        item for item in seeded if item["document_type_code"] == "HR.LEAVE.REQUEST"
    )
    fields = {item["key"]: item for item in leave["template_definition"]["fields"]}
    assert "project_code" not in fields
    assert "requested_amount" not in fields
    assert fields["details"]["required"] is True
    assert leave["template_definition"]["title"]["default"] == "휴가신청서"
    assert leave["template_digest"].startswith("sha256:")


def test_catalog_enforces_ordered_activation_and_retirement(catalog) -> None:
    repository, _service = catalog
    created = repository.append_definition(_ready_definition(), created_at=NOW)
    definition_id = created["definition_id"]

    reviewed = repository.transition(
        tenant_id=TENANT,
        definition_id=definition_id,
        expected_version=1,
        target_state="REVIEWED",
        actor_subject_id="reviewer",
        remaining_blockers=(),
        changed_at=NOW + timedelta(minutes=1),
    )
    assert reviewed["activation"]["version"] == 2
    admitted = repository.transition(
        tenant_id=TENANT,
        definition_id=definition_id,
        expected_version=2,
        target_state="ADMITTED_INACTIVE",
        actor_subject_id="operator",
        changed_at=NOW + timedelta(minutes=2),
    )
    assert admitted["activation"]["state"] == "ADMITTED_INACTIVE"
    active = repository.transition(
        tenant_id=TENANT,
        definition_id=definition_id,
        expected_version=3,
        target_state="ACTIVE",
        actor_subject_id="operator",
        effective_from=NOW + timedelta(minutes=3),
        changed_at=NOW + timedelta(minutes=3),
    )
    assert active["activation"]["state"] == "ACTIVE"
    assert (
        repository.transition(
            tenant_id=TENANT,
            definition_id=definition_id,
            expected_version=4,
            target_state="ACTIVE",
            actor_subject_id="operator",
        )
        == active
    )
    assert [
        item["definition_id"]
        for item in repository.list_active(
            tenant_id=TENANT,
            renderer_compatibility_version=1,
            at=NOW + timedelta(minutes=4),
        )
    ] == [definition_id]

    retired = repository.transition(
        tenant_id=TENANT,
        definition_id=definition_id,
        expected_version=4,
        target_state="RETIRED",
        actor_subject_id="operator",
        changed_at=NOW + timedelta(days=1),
    )
    assert retired["activation"]["state"] == "RETIRED"
    assert (
        repository.list_active(
            tenant_id=TENANT,
            renderer_compatibility_version=1,
            at=NOW + timedelta(days=2),
        )
        == []
    )
    assert (
        repository.get_definition(tenant_id=TENANT, definition_id=definition_id)[
            "definition_id"
        ]
        == definition_id
    )
    assert (
        repository.get_definition(tenant_id=TENANT, definition_id=str(uuid.uuid4()))
        is None
    )


def test_catalog_rejects_blocked_unbound_and_out_of_order_activation(catalog) -> None:
    repository, _service = catalog
    blocked = repository.append_definition(
        candidate_definition_input(
            ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[0],
            tenant_id=TENANT,
            catalog_version="2026.11",
            actor_subject_id="catalog-admin",
        ),
        created_at=NOW,
    )
    definition_id = blocked["definition_id"]

    with pytest.raises(EosElectronicApprovalCatalogError) as skipped:
        repository.transition(
            tenant_id=TENANT,
            definition_id=definition_id,
            expected_version=1,
            target_state="ACTIVE",
            actor_subject_id="operator",
            effective_from=NOW,
        )
    assert skipped.value.error_code == "EA_DOCUMENT_CATALOG_TRANSITION_INVALID"

    reviewed = repository.transition(
        tenant_id=TENANT,
        definition_id=definition_id,
        expected_version=1,
        target_state="REVIEWED",
        actor_subject_id="reviewer",
    )
    assert reviewed["activation"]["activation_blockers"]
    with pytest.raises(EosElectronicApprovalCatalogError) as blockers:
        repository.transition(
            tenant_id=TENANT,
            definition_id=definition_id,
            expected_version=2,
            target_state="ADMITTED_INACTIVE",
            actor_subject_id="operator",
        )
    assert blockers.value.error_code == "EA_DOCUMENT_CATALOG_ADMISSION_DENIED"

    unbound = repository.append_definition(
        replace(
            candidate_definition_input(
                ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[1],
                tenant_id=TENANT,
                catalog_version="2026.11",
                actor_subject_id="catalog-admin",
            ),
            activation_blockers=(),
        ),
        created_at=NOW,
    )
    unbound_id = unbound["definition_id"]
    repository.transition(
        tenant_id=TENANT,
        definition_id=unbound_id,
        expected_version=1,
        target_state="REVIEWED",
        actor_subject_id="reviewer",
        remaining_blockers=(),
    )
    repository.transition(
        tenant_id=TENANT,
        definition_id=unbound_id,
        expected_version=2,
        target_state="ADMITTED_INACTIVE",
        actor_subject_id="operator",
    )
    with pytest.raises(EosElectronicApprovalCatalogError, match="handler_key"):
        repository.transition(
            tenant_id=TENANT,
            definition_id=unbound_id,
            expected_version=3,
            target_state="ACTIVE",
            actor_subject_id="operator",
            effective_from=NOW,
        )


@pytest.mark.parametrize(
    ("missing_field", "message"),
    (
        ("handler_key", "handler_key"),
        ("oa_action", "oa_action"),
        ("approval_policy_ref", "approval_policy_ref"),
    ),
)
def test_activation_requires_all_runtime_bindings(
    catalog, missing_field, message
) -> None:
    repository, _service = catalog
    definition = repository.append_definition(
        replace(
            _ready_definition(tenant_id=f"VO-{missing_field}"),
            **{missing_field: None},
        ),
        created_at=NOW,
    )
    definition = _advance_to_inactive(repository, definition)
    with pytest.raises(EosElectronicApprovalCatalogError, match=message):
        repository.transition(
            tenant_id=definition["tenant_id"],
            definition_id=definition["definition_id"],
            expected_version=definition["activation"]["version"],
            target_state="ACTIVE",
            actor_subject_id="operator",
            effective_from=NOW,
        )


def test_activation_filters_renderer_time_and_rejects_invalid_interval(catalog) -> None:
    repository, _service = catalog
    value = replace(_ready_definition(), renderer_compatibility_version=2)
    definition = _advance_to_inactive(
        repository, repository.append_definition(value, created_at=NOW)
    )
    with pytest.raises(EosElectronicApprovalCatalogError, match="effective_from"):
        repository.transition(
            tenant_id=TENANT,
            definition_id=definition["definition_id"],
            expected_version=3,
            target_state="ACTIVE",
            actor_subject_id="operator",
        )
    active = repository.transition(
        tenant_id=TENANT,
        definition_id=definition["definition_id"],
        expected_version=3,
        target_state="ACTIVE",
        actor_subject_id="operator",
        effective_from=NOW + timedelta(hours=1),
    )
    assert (
        repository.list_active(
            tenant_id=TENANT,
            renderer_compatibility_version=1,
            at=NOW + timedelta(hours=2),
        )
        == []
    )
    assert (
        repository.list_active(
            tenant_id=TENANT, renderer_compatibility_version=2, at=NOW
        )
        == []
    )
    assert (
        repository.list_active(
            tenant_id=TENANT,
            renderer_compatibility_version=2,
            at=NOW + timedelta(hours=2),
        )[0]["definition_id"]
        == active["definition_id"]
    )
    with pytest.raises(EosElectronicApprovalCatalogError, match="effective_until"):
        repository.transition(
            tenant_id=TENANT,
            definition_id=definition["definition_id"],
            expected_version=4,
            target_state="RETIRED",
            actor_subject_id="operator",
            effective_until=NOW,
        )


def test_active_transition_rejects_new_blocker_and_naive_time(catalog) -> None:
    repository, _service = catalog
    definition = _advance_to_inactive(
        repository, repository.append_definition(_ready_definition(), created_at=NOW)
    )
    with pytest.raises(EosElectronicApprovalCatalogError, match="blockers"):
        repository.transition(
            tenant_id=TENANT,
            definition_id=definition["definition_id"],
            expected_version=3,
            target_state="ACTIVE",
            actor_subject_id="operator",
            remaining_blockers=("POLICY_PENDING",),
            effective_from=NOW,
        )
    with pytest.raises(EosElectronicApprovalCatalogError, match="timezone-aware"):
        repository.transition(
            tenant_id=TENANT,
            definition_id=definition["definition_id"],
            expected_version=3,
            target_state="ACTIVE",
            actor_subject_id="operator",
            effective_from=datetime(2026, 11, 29, 10, 0),
        )


def test_catalog_rejects_conflict_stale_version_and_second_active_version(
    catalog,
) -> None:
    repository, _service = catalog
    first_input = _ready_definition()
    first = repository.append_definition(first_input, created_at=NOW)
    with pytest.raises(EosElectronicApprovalCatalogError) as semantic_conflict:
        repository.append_definition(
            replace(
                first_input,
                definition_id=str(uuid.uuid4()),
                aliases=("HR.TIMEOFF.REQUEST",),
            ),
            created_at=NOW,
        )
    assert semantic_conflict.value.error_code == "EA_DOCUMENT_CATALOG_CONFLICT"

    with pytest.raises(EosElectronicApprovalCatalogError) as stale:
        repository.transition(
            tenant_id=TENANT,
            definition_id=first["definition_id"],
            expected_version=2,
            target_state="REVIEWED",
            actor_subject_id="reviewer",
        )
    assert stale.value.error_code == "EA_DOCUMENT_CATALOG_VERSION_CONFLICT"
    with pytest.raises(EosElectronicApprovalCatalogError) as missing:
        repository.transition(
            tenant_id=TENANT,
            definition_id=str(uuid.uuid4()),
            expected_version=1,
            target_state="REVIEWED",
            actor_subject_id="reviewer",
        )
    assert missing.value.status_code == 404

    second_input = replace(
        first_input,
        definition_id=str(uuid.uuid4()),
        definition_version=2,
        catalog_version="2026.12",
    )
    second = repository.append_definition(second_input, created_at=NOW)
    for definition in (first, second):
        current = definition
        for target in ("REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"):
            if target == "ACTIVE" and definition is second:
                with pytest.raises(EosElectronicApprovalCatalogError) as duplicate:
                    repository.transition(
                        tenant_id=TENANT,
                        definition_id=current["definition_id"],
                        expected_version=current["activation"]["version"],
                        target_state=target,
                        actor_subject_id="operator",
                        remaining_blockers=(),
                        effective_from=NOW,
                    )
                assert duplicate.value.error_code == "EA_DOCUMENT_CATALOG_CONFLICT"
                break
            current = repository.transition(
                tenant_id=TENANT,
                definition_id=current["definition_id"],
                expected_version=current["activation"]["version"],
                target_state=target,
                actor_subject_id="operator",
                remaining_blockers=(),
                effective_from=NOW if target == "ACTIVE" else None,
            )


@pytest.mark.parametrize(
    "mutate",
    (
        lambda value: replace(value, display_name_ko="다른 이름"),
        lambda value: replace(value, project_policy="OPTIONAL"),
        lambda value: replace(
            value,
            template_definition={**value.template_definition, "script": "alert(1)"},
        ),
        lambda value: replace(
            value,
            template_definition={
                **value.template_definition,
                "fields": [
                    {
                        "key": "project_code",
                        "label": "Project",
                        "control": "PROJECT",
                        "required": False,
                    },
                    *value.template_definition["fields"],
                ],
            },
        ),
        lambda value: replace(value, aliases=("HR.LEAVE.REQUEST", "HR.LEAVE.REQUEST")),
        lambda value: replace(value, activation_blockers=("bad",)),
    ),
)
def test_catalog_rejects_inventory_template_alias_and_blocker_drift(
    catalog, mutate
) -> None:
    repository, _service = catalog
    base = candidate_definition_input(
        ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[0],
        tenant_id=TENANT,
        catalog_version="2026.11",
        actor_subject_id="catalog-admin",
    )
    with pytest.raises(EosElectronicApprovalCatalogError):
        repository.append_definition(mutate(base), created_at=NOW)


@pytest.mark.parametrize(
    ("inventory_index", "mutate_fields"),
    (
        (
            1,
            lambda fields: [
                {**item, "required": False} if item["key"] == "project_code" else item
                for item in fields
            ],
        ),
        (
            5,
            lambda fields: [
                (
                    {**item, "required": False}
                    if item["key"] == "requested_amount"
                    else item
                )
                for item in fields
            ],
        ),
        (
            0,
            lambda fields: [
                {
                    "key": "requested_amount",
                    "label": "금액",
                    "control": "MONEY",
                    "required": False,
                },
                *fields,
            ],
        ),
    ),
)
def test_catalog_template_must_match_project_and_amount_inventory_policy(
    catalog, inventory_index, mutate_fields
) -> None:
    repository, _service = catalog
    base = candidate_definition_input(
        ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[inventory_index],
        tenant_id=TENANT,
        catalog_version="2026.11",
        actor_subject_id="catalog-admin",
    )
    template = {
        **base.template_definition,
        "fields": mutate_fields(base.template_definition["fields"]),
    }
    with pytest.raises(EosElectronicApprovalCatalogError):
        repository.append_definition(
            replace(
                base, definition_id=str(uuid.uuid4()), template_definition=template
            ),
            created_at=NOW,
        )


@pytest.mark.parametrize(
    ("template", "accepted"),
    (
        ({"template_kind": "SCRIPT", "title": {}, "fields": []}, False),
        (
            {"template_kind": "FIELD_LIST", "title": {}, "fields": []},
            False,
        ),
        (
            {
                "template_kind": "FIELD_LIST",
                "title": {"default": "휴가", "editable": True, "required": True},
                "fields": [],
            },
            False,
        ),
        (
            {
                "template_kind": "FIELD_LIST",
                "title": {"default": "휴가", "editable": True, "required": True},
                "fields": ["not-a-field"],
            },
            False,
        ),
        (
            {
                "template_kind": "FIELD_LIST",
                "title": {"default": "휴가", "editable": True, "required": True},
                "fields": [
                    {
                        "key": "Bad",
                        "label": "Bad",
                        "control": "TEXT",
                        "required": True,
                    }
                ],
            },
            False,
        ),
        (
            {
                "template_kind": "FIELD_LIST",
                "title": {"default": "휴가", "editable": True, "required": True},
                "fields": [
                    {
                        "key": "same",
                        "label": "One",
                        "control": "TEXT",
                        "required": True,
                    },
                    {
                        "key": "same",
                        "label": "Two",
                        "control": "TEXT",
                        "required": True,
                    },
                ],
            },
            False,
        ),
        (
            {
                "template_kind": "FIELD_LIST",
                "title": {"default": "휴가", "editable": True, "required": True},
                "fields": [
                    {
                        "key": "choice",
                        "label": "선택",
                        "control": "SELECT",
                        "required": True,
                    }
                ],
            },
            False,
        ),
        (
            {
                "template_kind": "FIELD_LIST",
                "title": {"default": "휴가", "editable": True, "required": True},
                "fields": [
                    {
                        "key": "choice",
                        "label": "선택",
                        "control": "SELECT",
                        "required": True,
                        "options": ["A", "B"],
                    }
                ],
            },
            True,
        ),
        (
            {
                "template_kind": "FIELD_LIST",
                "title": {"default": "휴가", "editable": True, "required": True},
                "fields": [
                    {
                        "key": "details",
                        "label": "내용",
                        "control": "TEXT",
                        "required": True,
                        "options": ["NO"],
                    }
                ],
            },
            False,
        ),
    ),
)
def test_catalog_template_language_is_fail_closed(catalog, template, accepted) -> None:
    repository, _service = catalog
    base = candidate_definition_input(
        ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[0],
        tenant_id=TENANT,
        catalog_version="2026.11",
        actor_subject_id="catalog-admin",
    )
    candidate = replace(
        base, definition_id=str(uuid.uuid4()), template_definition=template
    )
    if accepted:
        created = repository.append_definition(candidate, created_at=NOW)
        assert created["template_definition"]["fields"][0]["options"] == ["A", "B"]
    else:
        with pytest.raises(EosElectronicApprovalCatalogError):
            repository.append_definition(candidate, created_at=NOW)


@pytest.mark.parametrize(
    "change",
    (
        {"document_type_code": "HR.UNKNOWN.REQUEST"},
        {"definition_id": "not-a-uuid"},
        {"definition_version": 0},
        {"renderer_compatibility_version": False},
        {"created_by_subject_id": " bad"},
        {"handler_key": " bad"},
        {"aliases": ("bad",)},
        {"activation_blockers": "NOT_A_SEQUENCE"},
    ),
)
def test_catalog_rejects_invalid_definition_inputs(catalog, change) -> None:
    repository, _service = catalog
    base = candidate_definition_input(
        ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[0],
        tenant_id=TENANT,
        catalog_version="2026.11",
        actor_subject_id="catalog-admin",
    )
    with pytest.raises(EosElectronicApprovalCatalogError):
        repository.append_definition(replace(base, **change), created_at=NOW)


@pytest.mark.parametrize(
    "template_change",
    (
        {
            "title": {"default": "", "editable": True, "required": True},
        },
        {
            "title": {"default": "휴가", "editable": 1, "required": True},
        },
        {
            "fields": [
                {
                    "key": "details",
                    "label": "내용",
                    "control": "UNKNOWN",
                    "required": True,
                }
            ]
        },
    ),
)
def test_catalog_rejects_invalid_template_scalar_values(
    catalog, template_change
) -> None:
    repository, _service = catalog
    base = candidate_definition_input(
        ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[0],
        tenant_id=TENANT,
        catalog_version="2026.11",
        actor_subject_id="catalog-admin",
    )
    template = {**base.template_definition, **template_change}
    with pytest.raises(EosElectronicApprovalCatalogError):
        repository.append_definition(
            replace(
                base, definition_id=str(uuid.uuid4()), template_definition=template
            ),
            created_at=NOW,
        )


def test_catalog_maps_repository_failures_to_retryable_unavailable() -> None:
    class BrokenFactory:
        def __call__(self):
            raise SQLAlchemyError("offline")

        def begin(self):
            raise SQLAlchemyError("offline")

    repository = SqlAlchemyEosElectronicApprovalCatalogRepository(BrokenFactory())
    value = _ready_definition()
    with pytest.raises(EosElectronicApprovalCatalogError) as append_error:
        repository.append_definition(value, created_at=NOW)
    assert append_error.value.retryable is True
    with pytest.raises(EosElectronicApprovalCatalogError) as get_error:
        repository.get_definition(tenant_id=TENANT, definition_id=value.definition_id)
    assert get_error.value.status_code == 503
    with pytest.raises(EosElectronicApprovalCatalogError):
        repository.list_definitions(tenant_id=TENANT)
    with pytest.raises(EosElectronicApprovalCatalogError):
        repository.list_active(tenant_id=TENANT, renderer_compatibility_version=1)


def test_catalog_migration_uses_short_table_names() -> None:
    migrations = load_migrations("nex-eos")
    migration = next(
        item
        for item in migrations
        if item.version == "2553_eos_electronic_approval_catalog"
    )
    sql = migration.sql
    assert "eos_ea_doc_definition" in sql
    assert "eos_ea_doc_activation" in sql
    assert "WHERE state = 'ACTIVE'" in sql
    assert "Electronic approval definitions are immutable" in sql
