from __future__ import annotations

from datetime import UTC, datetime

import pytest
from nex_eos import electronic_approval_workflow
from nex_eos.electronic_approval_documents import EosElectronicApprovalDocumentError
from nex_eos.electronic_approval_workflow import (
    ElectronicApprovalWorkflowError,
    EosElectronicApprovalWorkflowService,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TENANT = "VO00"
SUBJECT = "employee-8101"
DOCUMENT_ID = "86000000-0000-4000-8000-000000000001"
COMPANY_ID = "86000000-0000-4000-8000-000000000003"
PROJECT_ID = "86000000-0000-4000-8000-000000000006"
HASH = "sha256:" + "a" * 64
NOW = datetime(2026, 11, 29, 5, 0, tzinfo=UTC)


class Documents:
    def __init__(self, document=None):
        self.document = document or _document()
        self.submissions = []

    def get_owner(self, **_kwargs):
        return self.document

    def submit(self, value, **_kwargs):
        self.submissions.append(value)
        return {
            **self.document,
            "state": "SUBMITTED",
            "submitted_revision_no": value.expected_revision,
            "approval_case_id": value.approval_case_id,
        }


class FailingDocuments(Documents):
    def submit(self, value, **_kwargs):
        raise EosElectronicApprovalDocumentError(
            "EOS_EA_DOCUMENT_CONFLICT", "stale document", status_code=409
        )


class Catalog:
    def __init__(self, definition=None):
        self.definition = definition or {
            "definition_id": "definition-1",
            "approval_policy_ref": "policy-1",
            "oa_action": "document:leave:submit",
        }

    def get_definition(self, **_kwargs):
        return self.definition


class EmptyCatalog:
    def get_definition(self, **_kwargs):
        return None


class Policies:
    def __init__(self, policy=None):
        self.policy = policy or {
            "approval_policy_id": "policy-1",
            "policy_hash": semantic_sha256_hash_ref({"policy": 1}),
            "status": "ACTIVE",
            "stages": [
                {
                    "stage_order": 1,
                    "position_type": "TEAM_LEAD",
                    "quorum_count": 1,
                    "separation_policy": "REQUESTER_EXCLUDED",
                }
            ],
        }

    def get_policy(self, **_kwargs):
        return self.policy


class Candidates:
    def __init__(self, values=None, *, fail=False):
        self.values = values or [
            {
                "subject_id": "manager-1",
                "display_name": "Manager One",
                "position_type": "TEAM_LEAD",
                "authority_hash": semantic_sha256_hash_ref({"authority": 1}),
                "active": True,
            }
        ]
        self.fail = fail

    def list_eligible_candidates(self, **_kwargs):
        if self.fail:
            raise RuntimeError("OA offline")
        return self.values


class ScopedApprovals:
    def __init__(self):
        self.requests = []

    def request_case(self, request, *, caller):
        self.requests.append((request, caller))
        return {"case_id": request["case"]["case_id"], "state": "PENDING"}


class Projects:
    def __init__(self, value=None):
        self.value = value

    def get_project_by_code(self, **_kwargs):
        return self.value


def _service(**overrides):
    dependencies = {
        "documents": Documents(),
        "catalog": Catalog(),
        "policies": Policies(),
        "candidates": Candidates(),
        "scoped_approvals": ScopedApprovals(),
        "projects": Projects(),
    }
    dependencies.update(overrides)
    return EosElectronicApprovalWorkflowService(**dependencies), dependencies


def test_preview_excludes_requester_and_rejects_stale_or_unlisted_selection() -> None:
    candidates = Candidates(
        [
            {
                "subject_id": SUBJECT,
                "display_name": "Requester",
                "position_type": "TEAM_LEAD",
                "authority_hash": semantic_sha256_hash_ref({"authority": 0}),
                "active": True,
            },
            *Candidates().values,
        ]
    )
    service, _ = _service(candidates=candidates)
    preview = service.preview(
        tenant_id=TENANT,
        document_id=DOCUMENT_ID,
        owner_subject_id=SUBJECT,
        effective_at=NOW,
    )
    assert [item["subject_id"] for item in preview["required_stages"][0]["candidates"]] == [
        "manager-1"
    ]
    assert preview["required_stages"][0]["position_type"] == "TEAM_LEAD"

    with pytest.raises(ElectronicApprovalWorkflowError, match="stale") as stale:
        service.select_line(
            preview=preview,
            preview_hash="sha256:" + "0" * 64,
            revision_no=1,
            selected_approvers=[{"stage_order": 1, "subject_id": "manager-1"}],
        )
    assert stale.value.status_code == 409

    with pytest.raises(ElectronicApprovalWorkflowError) as denied:
        service.select_line(
            preview=preview,
            preview_hash=preview["preview_hash"],
            revision_no=1,
            selected_approvers=[{"stage_order": 1, "subject_id": "stranger"}],
        )
    assert denied.value.status_code == 403


def test_project_scoped_submit_resolves_authority_and_publishes_canonical_case() -> None:
    document = _document(project_code="VO00D260001")
    documents = Documents(document)
    scoped = ScopedApprovals()
    service, _ = _service(
        documents=documents,
        scoped_approvals=scoped,
        projects=Projects({"project_id": PROJECT_ID}),
    )
    preview = service.preview(
        tenant_id=TENANT,
        document_id=DOCUMENT_ID,
        owner_subject_id=SUBJECT,
        effective_at=NOW,
    )
    result = service.submit(
        tenant_id=TENANT,
        document_id=DOCUMENT_ID,
        owner_subject_id=SUBJECT,
        expected_version=1,
        expected_revision=1,
        content_hash=HASH,
        effective_at=NOW,
        preview_hash=preview["preview_hash"],
        selected_approvers=[{"stage_order": 1, "subject_id": "manager-1"}],
    )
    request, caller = scoped.requests[0]
    assert result["state"] == "SUBMITTED"
    assert request["case"]["scope_type"] == "PROJECT"
    assert request["case"]["project_ids"] == [PROJECT_ID]
    assert request["case"]["requester_subject_id"] == SUBJECT
    assert request["case"]["requester_action"] == "document:leave:submit"
    assert request["case"]["stage_nominations"][0]["subject_id"] == "manager-1"
    assert caller.subject == "nex-eos-product"


def _document(*, project_code=None):
    return {
        "tenant_id": TENANT,
        "document_id": DOCUMENT_ID,
        "definition_id": "definition-1",
        "company_id": COMPANY_ID,
        "owner_subject_id": SUBJECT,
        "state": "DRAFT",
        "version": 1,
        "current_revision_no": 1,
        "current_revision": {
            "title": "기안서",
            "project_code": project_code,
            "content_hash": HASH,
            "definition_digest": semantic_sha256_hash_ref({"definition": 1}),
        },
    }


@pytest.mark.parametrize(
    ("overrides", "expected_status"),
    [
        ({"documents": Documents({**_document(), "state": "SUBMITTED"})}, 409),
        ({"catalog": EmptyCatalog()}, 503),
        (
            {
                "catalog": Catalog(
                    {
                        "definition_id": "definition-1",
                        "approval_policy_ref": "",
                        "oa_action": "document:leave:submit",
                    }
                )
            },
            503,
        ),
        ({"candidates": Candidates([], fail=True)}, 503),
        (
            {
                "documents": Documents(_document(project_code="VO00D260001")),
                "projects": Projects(None),
            },
            503,
        ),
    ],
)
def test_preview_fails_closed_for_invalid_or_unavailable_authority(
    overrides, expected_status
) -> None:
    service, _ = _service(**overrides)
    with pytest.raises(ElectronicApprovalWorkflowError) as caught:
        service.preview(
            tenant_id=TENANT,
            document_id=DOCUMENT_ID,
            owner_subject_id=SUBJECT,
            effective_at=NOW,
        )
    assert caught.value.status_code == expected_status


@pytest.mark.parametrize(
    "policy",
    [
        {"status": "INACTIVE", "stages": []},
        {"status": "ACTIVE", "approval_policy_id": "p", "policy_hash": HASH, "stages": []},
        {
            "status": "ACTIVE",
            "approval_policy_id": "p",
            "policy_hash": HASH,
            "stages": [{"stage_order": 2, "quorum_count": 1}],
        },
        {
            "status": "ACTIVE",
            "approval_policy_id": "p",
            "policy_hash": HASH,
            "stages": [{"stage_order": 1, "quorum_count": 2}],
        },
    ],
)
def test_policy_shape_and_status_fail_closed(policy) -> None:
    service, _ = _service(policies=Policies(policy))
    with pytest.raises(ElectronicApprovalWorkflowError):
        service.preview(
            tenant_id=TENANT,
            document_id=DOCUMENT_ID,
            owner_subject_id=SUBJECT,
            effective_at=NOW,
        )


def test_leave_policy_composes_organization_approval_and_hr_consent() -> None:
    policy = {
        "status": "ACTIVE",
        "approval_policy_id": "policy-hr-leave-v2",
        "policy_hash": semantic_sha256_hash_ref({"policy": "hr-leave-v2"}),
        "stages": [
            {
                "stage_order": 1,
                "line_type": "APPROVAL",
                "line_order": 1,
                "position_type": "TEAM_LEAD",
                "routing_mode": "ORGANIZATION_LADDER",
                "authority_role": None,
                "quorum_count": 1,
                "separation_policy": "REQUESTER_EXCLUDED",
            },
            {
                "stage_order": 2,
                "line_type": "CONSENT",
                "line_order": 1,
                "position_type": None,
                "routing_mode": "AUTHORITY_ROLE",
                "authority_role": "hr_approver",
                "quorum_count": 1,
                "separation_policy": "REQUESTER_EXCLUDED",
            },
        ],
    }
    service, dependencies = _service(policies=Policies(policy))

    preview = service.preview(
        tenant_id=TENANT,
        document_id=DOCUMENT_ID,
        owner_subject_id=SUBJECT,
        effective_at=NOW,
    )
    line = service.select_line(
        preview=preview,
        preview_hash=preview["preview_hash"],
        revision_no=1,
        selected_approvers=[{"stage_order": 1, "subject_id": "manager-1"}],
    )

    assert [stage["line_type"] for stage in preview["required_stages"]] == [
        "APPROVAL",
        "CONSENT",
    ]
    assert line["approvers"][0]["subject_id"] == "manager-1"
    assert line["consents"] == [
        {
            "stage_order": 2,
            "line_type": "CONSENT",
            "line_order": 1,
            "routing_mode": "AUTHORITY_ROLE",
            "authority_role": "hr_approver",
        }
    ]

    service.submit(
        tenant_id=TENANT,
        document_id=DOCUMENT_ID,
        owner_subject_id=SUBJECT,
        expected_version=1,
        expected_revision=1,
        content_hash=HASH,
        effective_at=NOW,
        preview_hash=preview["preview_hash"],
        selected_approvers=[{"stage_order": 1, "subject_id": "manager-1"}],
    )
    request, _caller = dependencies["scoped_approvals"].requests[0]
    assert [
        nomination["stage_order"]
        for nomination in request["case"]["stage_nominations"]
    ] == [1]


def test_candidate_filtering_and_missing_document_fail_closed() -> None:
    candidates = Candidates(
        [
            "malformed",
            {"subject_id": "inactive", "active": False},
            {
                "subject_id": "wrong-role",
                "display_name": "Wrong",
                "position_type": "CEO",
                "authority_hash": HASH,
                "active": True,
            },
        ]
    )
    service, _ = _service(candidates=candidates)
    with pytest.raises(ElectronicApprovalWorkflowError) as unavailable:
        service.preview(
            tenant_id=TENANT,
            document_id=DOCUMENT_ID,
            owner_subject_id=SUBJECT,
            effective_at=NOW,
        )
    assert unavailable.value.status_code == 503

    missing, _ = _service(documents=Documents(None))
    missing._documents.document = None
    with pytest.raises(ElectronicApprovalWorkflowError) as absent:
        missing.preview(
            tenant_id=TENANT,
            document_id=DOCUMENT_ID,
            owner_subject_id=SUBJECT,
            effective_at=NOW,
        )
    assert absent.value.status_code == 404


def test_selection_shape_and_submission_repository_errors_are_typed() -> None:
    service, _ = _service()
    preview = service.preview(
        tenant_id=TENANT,
        document_id=DOCUMENT_ID,
        owner_subject_id=SUBJECT,
        effective_at=NOW,
    )
    invalid_variants = [
        ({**preview, "revision_no": 2}, [{"stage_order": 1, "subject_id": "manager-1"}]),
        ({**preview, "required_stages": []}, []),
        (preview, []),
        ({**preview, "required_stages": ["bad"]}, [{"stage_order": 1, "subject_id": "manager-1"}]),
        (
            {**preview, "required_stages": [{**preview["required_stages"][0], "candidates": {}}]},
            [{"stage_order": 1, "subject_id": "manager-1"}],
        ),
    ]
    for candidate_preview, selected in invalid_variants:
        with pytest.raises(ElectronicApprovalWorkflowError):
            service.select_line(
                preview=candidate_preview,
                preview_hash=candidate_preview["preview_hash"],
                revision_no=1,
                selected_approvers=selected,
            )

    failing, _ = _service(documents=FailingDocuments())
    fresh = failing.preview(
        tenant_id=TENANT,
        document_id=DOCUMENT_ID,
        owner_subject_id=SUBJECT,
        effective_at=NOW,
    )
    with pytest.raises(ElectronicApprovalWorkflowError) as conflict:
        failing.submit(
            tenant_id=TENANT,
            document_id=DOCUMENT_ID,
            owner_subject_id=SUBJECT,
            expected_version=1,
            expected_revision=1,
            content_hash=HASH,
            effective_at=NOW,
            preview_hash=fresh["preview_hash"],
            selected_approvers=[{"stage_order": 1, "subject_id": "manager-1"}],
        )
    assert conflict.value.status_code == 409


def test_scalar_contract_helpers_reject_ambiguous_values() -> None:
    for values in ("bad", ["bad"]):
        with pytest.raises(ElectronicApprovalWorkflowError):
            electronic_approval_workflow._selected(values)
    for value in (True, 0, "bad"):
        with pytest.raises(ElectronicApprovalWorkflowError):
            electronic_approval_workflow._positive_int("value", value)
    for value in (None, "x" * 257):
        with pytest.raises(ElectronicApprovalWorkflowError):
            electronic_approval_workflow._required_text("value", value)
    with pytest.raises(ElectronicApprovalWorkflowError):
        electronic_approval_workflow._hash_ref("hash", "bad")
    with pytest.raises(ElectronicApprovalWorkflowError):
        electronic_approval_workflow._instant(
            datetime(2026, 11, 29, tzinfo=None)  # noqa: DTZ001 - reject naive input
        )
