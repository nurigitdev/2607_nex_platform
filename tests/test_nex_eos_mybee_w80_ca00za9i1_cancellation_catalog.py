"""Candidate metadata/storage only, not cancellation runtime activation."""

from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest
from nex_eos.electronic_approval_catalog import (
    EosElectronicApprovalCatalogError,
    SqlAlchemyEosElectronicApprovalCatalogRepository,
    candidate_definition_input,
)
from nex_eos.electronic_approval_inventory import (
    ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY,
    GOVERNED_ELECTRONIC_APPROVAL_EXTENSIONS,
    validate_electronic_approval_inventory,
)
from nex_runtime.hr_leave_cancellation_contracts import (
    CANCELLATION_HANDLER,
    CANCELLATION_OPERATION,
    CANCELLATION_SCOPE,
    CANCELLATION_TEMPLATE_FIELDS,
)
from test_nex_eos_mybee_document_signoff_finalization import NOW, TENANT, _runtime
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import policy


def definition_input(*, tenant=TENANT, rules=None):
    rules = rules or policy()
    item = next(
        item
        for item in GOVERNED_ELECTRONIC_APPROVAL_EXTENSIONS
        if item.document_type_code == CANCELLATION_OPERATION
    )
    return replace(
        candidate_definition_input(
            item,
            tenant_id=tenant,
            catalog_version="hr-cancellation-extension-v1",
            actor_subject_id="catalog-owner",
        ),
        handler_key=CANCELLATION_HANDLER,
        oa_action=CANCELLATION_SCOPE,
        approval_policy_ref=str(rules.approval_policy_id),
        template_definition={
            "template_kind": "FIELD_LIST",
            "title": {
                "default": "Leave cancellation",
                "editable": True,
                "required": True,
            },
            "fields": [
                {"key": key, "label": key, "control": control, "required": True}
                for key, control in CANCELLATION_TEMPLATE_FIELDS.items()
            ],
            "handler_policy": rules.model_dump(mode="json"),
        },
    )


@pytest.fixture
def catalog():
    sessions = _runtime()[0]
    try:
        yield SqlAlchemyEosElectronicApprovalCatalogRepository(sessions)
    finally:
        sessions.kw["bind"].dispose()


def test_extension_keeps_frozen_base_and_separate_inactive_metadata(catalog):
    assert len(ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY) == 46
    assert CANCELLATION_OPERATION not in {
        item.document_type_code for item in ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY
    }
    validate_electronic_approval_inventory(
        (
            *ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY,
            *GOVERNED_ELECTRONIC_APPROVAL_EXTENSIONS,
        )
    )
    command = definition_input()
    first = catalog.append_definition(command, created_at=NOW)
    assert catalog.append_definition(command, created_at=NOW) == first
    assert first["template_definition"]["handler_policy"] == policy().model_dump(
        mode="json"
    )
    assert first["activation"]["state"] == "DESIGN_CANDIDATE"
    value = first
    for state in ("REVIEWED", "ADMITTED_INACTIVE"):
        value = catalog.transition(
            tenant_id=TENANT,
            definition_id=first["definition_id"],
            expected_version=value["activation"]["version"],
            target_state=state,
            actor_subject_id="catalog-owner",
            remaining_blockers=(),
            changed_at=NOW,
        )
    with pytest.raises(
        EosElectronicApprovalCatalogError, match="runtime is not admitted"
    ):
        catalog.transition(
            tenant_id=TENANT,
            definition_id=first["definition_id"],
            expected_version=value["activation"]["version"],
            target_state="ACTIVE",
            actor_subject_id="catalog-owner",
            remaining_blockers=(),
            effective_from=NOW - timedelta(days=1),
            changed_at=NOW,
        )
    changed = definition_input(rules=policy(allow_retroactive=True))
    with pytest.raises(EosElectronicApprovalCatalogError):
        catalog.append_definition(replace(changed, definition_id=command.definition_id))
    second = catalog.append_definition(
        replace(changed, definition_version=2, definition_id=str(uuid4()))
    )
    assert second["template_digest"] != first["template_digest"]
    assert second["definition_digest"] != first["definition_digest"]
    assert (
        catalog.get_definition(tenant_id=TENANT, definition_id=first["definition_id"])[
            "template_digest"
        ]
        == first["template_digest"]
    )


@pytest.mark.parametrize(
    "case",
    [
        "handler",
        "action",
        "policy-ref",
        "missing-policy",
        "extra-policy",
        "unsafe-policy",
        "missing-input",
        "wrong-control",
        "optional-input",
    ],
)
def test_candidate_policy_cannot_be_lost_or_replaced_by_user_fields(catalog, case):
    value = definition_input()
    template = deepcopy(value.template_definition)
    if case == "handler":
        value = replace(value, handler_key="unregistered.handler")
    elif case == "action":
        value = replace(value, oa_action="hr:document:submit")
    elif case == "policy-ref":
        value = replace(value, approval_policy_ref="another-policy")
    elif case == "missing-policy":
        template.pop("handler_policy")
    elif case == "extra-policy":
        template["owner_override"] = True
    elif case == "unsafe-policy":
        template["handler_policy"]["require_hr_consent"] = False
    elif case == "missing-input":
        template["fields"].pop()
    elif case == "wrong-control":
        template["fields"][-2]["control"] = "TEXT"
    else:
        template["fields"][-1]["required"] = False
    with pytest.raises(EosElectronicApprovalCatalogError):
        catalog.append_definition(replace(value, template_definition=template))


def test_legacy_template_rejects_owner_policy_and_new_control(catalog):
    item = ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY[0]
    legacy = candidate_definition_input(
        item,
        tenant_id=TENANT,
        catalog_version="legacy-v2",
        actor_subject_id="catalog-owner",
    )
    first = catalog.append_definition(legacy)
    for template in (
        {
            **legacy.template_definition,
            "handler_policy": policy().model_dump(mode="json"),
        },
        {
            **legacy.template_definition,
            "fields": definition_input().template_definition["fields"],
        },
    ):
        with pytest.raises(EosElectronicApprovalCatalogError):
            catalog.append_definition(
                replace(legacy, definition_version=2, template_definition=template)
            )
    with pytest.raises(EosElectronicApprovalCatalogError):
        catalog.append_definition(
            replace(legacy, definition_version=2, handler_key=CANCELLATION_HANDLER)
        )
    assert (
        catalog.get_definition(tenant_id=TENANT, definition_id=first["definition_id"])
        == first
    )
