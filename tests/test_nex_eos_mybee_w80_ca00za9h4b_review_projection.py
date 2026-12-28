"""Public component review with actual OA/WC/EOS, not installed/live proof."""

from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from nex_eos import ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY, candidate_definition_input
from nex_eos.document_signoff import (
    EOS_DOCUMENT_SIGNOFF_CONTEXT_TABLE,
    EosDocumentSignoffError,
    _review_lines,
)
from nex_eos.electronic_approval_catalog import EOS_EA_DOCUMENT_DEFINITION_TABLE
from nex_eos.electronic_approval_documents import (
    EOS_EA_DOCUMENT_REVISION_TABLE,
)
from nex_eos.scoped_approvals import EOS_SCOPED_APPROVAL_CASE_TABLE
from sqlalchemy import func, select, update
from test_nex_eos_mybee_w80_ca00za9h2_history_admission import (
    call,
    create_draft,
    service_headers,
    submit,
)
from test_nex_eos_mybee_w80_ca00za9h4a_requester_authority import build_owner


@pytest.fixture
def owner():
    runtime = build_owner()
    try:
        yield runtime
    finally:
        runtime.engine.dispose()


def submitted(owner, draft=None):
    if draft is None:
        draft, _ = create_draft(owner)
    document = submit(owner, draft)
    inbox = call(owner, "GET", "/api/v1/approval-gates", actor="reviewer")
    assert inbox.status_code == 200, inbox.text
    assert inbox.json()["returned_count"] == 1
    gate = inbox.json()["gates"][0]
    return document, gate["gate_id"]


def display(owner, document, tenant=None):
    return owner.eos.get(
        f"/internal/v2/finance/document-signoff-cases/{document['approval_case_id']}/review-display",
        headers=service_headers(
            "nex-ae-api", "nex-eos", tenant or owner.tenant, "nex-ae-api"
        ),
    )


def test_public_review_uses_immutable_electronic_revision_without_financial_context(
    owner,
):
    document, gate_id = submitted(owner)
    first = display(owner, document)
    assert first.status_code == 200, first.text
    assert first.json() == display(owner, document).json()
    assert first.json()["approved_document_id"] is None
    assert first.json()["document_revision"] == document["submitted_revision_no"]
    assert "source kind: CUSTODIAN_LEDGER" in first.json()["content"]
    assert "{" not in first.json()["content"]
    projection = call(
        owner,
        "GET",
        f"/api/v1/approval-gates/{gate_id}/user-projection",
        actor="reviewer",
    )
    assert projection.status_code == 200, projection.text
    assert projection.json()["title"] == document["current_revision"]["title"]
    assert "CUSTODIAN_LEDGER" in projection.json()["summary"]
    with owner.sessions() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(EOS_DOCUMENT_SIGNOFF_CONTEXT_TABLE)
            )
            == 0
        )


def test_review_remains_owner_tenant_and_fresh_permission_scoped(owner):
    document, gate_id = submitted(owner)
    path = f"/api/v1/approval-gates/{gate_id}/user-projection"
    assert display(owner, document, tenant="OTHER").status_code == 404
    assert call(owner, "GET", path, actor="worker").status_code in (403, 404)
    current = owner.memberships.get_membership(
        tenant_id=owner.tenant, subject_id="reviewer"
    )["membership"]
    owner.memberships.replace_authority(
        tenant_id=owner.tenant,
        subject_id="reviewer",
        payload={
            "expected_revision": current["revision"],
            "roles": current["roles"],
            "scopes": [
                scope
                for scope in current["scopes"]
                if not scope.startswith("approval:")
            ],
        },
    )
    assert call(owner, "GET", path, actor="reviewer").status_code in (403, 404)


def test_minimal_attachment_manifest_has_stable_gate_scoped_presentation_ids(owner):
    draft, _ = create_draft(owner)
    attachment = {
        "object_ref": "private-tenant-evidence/object-for-review",
        "content_hash": "sha256:" + "a" * 64,
        "size": 42,
        "media_type": "application/pdf",
    }
    response = call(
        owner,
        "PATCH",
        f"/api/v1/electronic-approval/documents/{draft['document_id']}",
        {
            "company_id": owner.company,
            "definition_id": draft["definition_id"],
            "revision_id": str(uuid4()),
            "title": draft["current_revision"]["title"],
            "project_code": None,
            "payload": draft["current_revision"]["payload"],
            "attachment_manifest": [attachment],
            "expected_version": draft["version"],
            "expected_revision": draft["current_revision_no"],
        },
    )
    assert response.status_code == 200, response.text
    document, gate_id = submitted(owner, response.json())
    result = display(owner, document).json()
    assert result["document_revision"] == 2
    assert result["attachments"][0].items() >= attachment.items()
    assert result["attachments"] == display(owner, document).json()["attachments"]
    detail = call(owner, "GET", f"/api/v1/approval-gates/{gate_id}", actor="reviewer")
    assert detail.status_code == 200, detail.text
    manifest = detail.json()["gate"]["attachment_manifest"]
    assert manifest["attachment_count"] == 1 and manifest["state"] == "LOCKED"
    assert attachment["object_ref"] not in detail.text
    assert manifest["items"][0]["content_route"].startswith(
        f"/api/v1/approval-gates/{gate_id}/attachments/"
    )


@pytest.mark.parametrize(
    "corruption",
    [
        "case_hash",
        "case_owner",
        "case_company",
        "payload",
        "title",
        "manifest",
        "revision",
        "template",
    ],
)
def test_corrupted_component_storage_cannot_change_the_reviewed_content(
    owner, corruption
):
    document, _gate = submitted(owner)
    # Negative at-rest corruption in disposable SQLite only, never installed input.
    with owner.sessions.begin() as session:
        if corruption.startswith("case_"):
            field, value = {
                "case_hash": ("subject_hash", "sha256:" + "0" * 64),
                "case_owner": ("requester_id", "different-owner"),
                "case_company": ("company_id", str(uuid4())),
            }[corruption]
            session.execute(
                update(EOS_SCOPED_APPROVAL_CASE_TABLE)
                .where(
                    EOS_SCOPED_APPROVAL_CASE_TABLE.c.tenant_id == owner.tenant,
                    EOS_SCOPED_APPROVAL_CASE_TABLE.c.case_id
                    == document["approval_case_id"],
                )
                .values(**{field: value})
            )
        elif corruption == "template":
            definition = (
                session.execute(
                    select(EOS_EA_DOCUMENT_DEFINITION_TABLE).where(
                        EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_id
                        == document["definition_id"],
                    )
                )
                .mappings()
                .one()
            )
            template = deepcopy(definition["template_definition"])
            template["fields"][0]["label"] = "Changed label"
            session.execute(
                update(EOS_EA_DOCUMENT_DEFINITION_TABLE)
                .where(
                    EOS_EA_DOCUMENT_DEFINITION_TABLE.c.definition_id
                    == document["definition_id"],
                )
                .values(template_definition=template)
            )
        else:
            field, value = {
                "payload": ("payload", {"history_input": "changed source"}),
                "title": ("title", "Changed title"),
                "manifest": ("attachment_manifest", [{"object_ref": "changed object"}]),
                "revision": ("revision_no", 3),
            }[corruption]
            session.execute(
                update(EOS_EA_DOCUMENT_REVISION_TABLE)
                .where(
                    EOS_EA_DOCUMENT_REVISION_TABLE.c.document_id
                    == document["document_id"],
                )
                .values(**{field: value})
            )
    response = display(owner, document)
    assert response.status_code in (409, 503), response.text


def test_draft_has_no_review_case_and_legacy_financial_context_does_not_get_inferred(
    owner,
):
    draft, _ = create_draft(owner)
    unknown = {**draft, "approval_case_id": str(uuid4())}
    assert display(owner, unknown).status_code == 404


def ordinary_document_draft(owner, details="Plain business note"):
    item = next(
        item
        for item in ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY
        if item.document_type_code == "GENERAL.MEMO.PROPOSE"
    )
    definition = owner.catalog.append_definition(
        replace(
            candidate_definition_input(
                item,
                tenant_id=owner.tenant,
                catalog_version="component-generic-input",
                actor_subject_id="custodian",
            ),
            handler_key="eos.electronic_approval_document.v1",
            oa_action="document:submit",
            approval_policy_ref=owner.policy,
            activation_blockers=(),
        )
    )
    for state in ("REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"):
        definition = owner.catalog.transition(
            tenant_id=owner.tenant,
            definition_id=definition["definition_id"],
            expected_version=definition["activation"]["version"],
            target_state=state,
            actor_subject_id="custodian",
            remaining_blockers=(),
            effective_from=datetime.now(UTC) - timedelta(days=1)
            if state == "ACTIVE"
            else None,
        )
    current = owner.memberships.get_membership(
        tenant_id=owner.tenant, subject_id="custodian"
    )["membership"]
    owner.memberships.replace_authority(
        tenant_id=owner.tenant,
        subject_id="custodian",
        payload={
            "expected_revision": current["revision"],
            "roles": current["roles"],
            "scopes": sorted(set(current["scopes"]) | {"document:submit"}),
        },
    )
    owner.scopes["custodian"] = (*owner.scopes["custodian"], "document:submit")
    draft = call(
        owner,
        "POST",
        "/api/v1/electronic-approval/documents",
        {
            "company_id": owner.company,
            "definition_id": definition["definition_id"],
            "document_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "title": "Ordinary non-financial memo",
            "project_code": None,
            "payload": {"details": details},
        },
    )
    assert draft.status_code == 201, draft.text
    return draft.json()


@pytest.mark.parametrize("details", ["Plain business note", "123"])
def test_ordinary_nonfinancial_document_uses_the_same_public_review_path(
    owner, details
):
    document, gate_id = submitted(owner, ordinary_document_draft(owner, details))
    review = display(owner, document)
    assert review.status_code == 200, review.text
    assert details in review.json()["content"]
    projection = call(
        owner,
        "GET",
        f"/api/v1/approval-gates/{gate_id}/user-projection",
        actor="reviewer",
    )
    assert projection.status_code == 200, projection.text
    assert projection.json()["title"] == "Ordinary non-financial memo"


@pytest.mark.parametrize(
    "value,expected",
    [("plain", "value: plain"), (None, "value: -"), ([], "value:"), ({}, "value:")],
)
def test_typed_review_text_is_readable_and_bounded(value, expected):
    assert _review_lines("value", value) == [expected]
    nested = "leaf"
    for _ in range(14):
        nested = [nested]
    with pytest.raises(EosDocumentSignoffError, match="nesting"):
        _review_lines("value", nested)
