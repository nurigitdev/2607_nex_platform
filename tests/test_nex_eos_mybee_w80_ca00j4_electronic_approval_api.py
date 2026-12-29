from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos import electronic_approval_api
from nex_eos.electronic_approval_api import register_electronic_approval_routes
from nex_eos.electronic_approval_workflow import ElectronicApprovalWorkflowError
from nex_runtime import DEFAULT_SERVICE_SCOPE, issue_mock_service_token

TENANT = "VO00"
SUBJECT = "employee-8101"
DOCUMENT_ID = "86000000-0000-4000-8000-000000000001"
DEFINITION_ID = "86000000-0000-4000-8000-000000000002"
COMPANY_ID = "86000000-0000-4000-8000-000000000003"
HASH = "sha256:" + "a" * 64


@dataclass
class Catalog:
    values: list[dict[str, Any]] = field(default_factory=lambda: [{"definition_id": DEFINITION_ID, "document_type_code": "GENERAL.MEMO.PROPOSE"}])

    def list_active(self, **kwargs):
        assert kwargs["tenant_id"] == TENANT
        return self.values

    def get_definition(self, **_kwargs):
        return self.values[0] if self.values else None


@dataclass
class Documents:
    calls: list[tuple[str, Any]] = field(default_factory=list)

    def create_draft(self, value):
        self.calls.append(("create", value))
        return _document()

    def revise_draft(self, value, **kwargs):
        self.calls.append(("revise", (value, kwargs)))
        return {**_document(), "version": 2, "current_revision_no": 2}

    def get_owner(self, **_kwargs):
        return _document()

    def list_owner(self, **kwargs):
        self.calls.append(("list", kwargs))
        return [_document()]

    def cancel_draft(self, **kwargs):
        self.calls.append(("cancel", kwargs))
        return {**_document(), "state": "CANCELLED"}


class MissingDocuments(Documents):
    def get_owner(self, **_kwargs):
        return None


@dataclass
class Workflow:
    calls: list[tuple[str, Any]] = field(default_factory=list)
    error: ElectronicApprovalWorkflowError | None = None

    def preview(self, **kwargs):
        self.calls.append(("preview", kwargs))
        if self.error:
            raise self.error
        return _preview()

    def select_line(self, **kwargs):
        self.calls.append(("select", kwargs))
        return {"approval_line_hash": HASH}

    def submit(self, **kwargs):
        self.calls.append(("submit", kwargs))
        return {**_document(), "state": "SUBMITTED"}


class Companies:
    def resolve_active_legal_entity(self, **kwargs):
        assert kwargs["selector_value"] == "NVT"
        return {"company_id": COMPANY_ID}


class MissingCompanies:
    def resolve_active_legal_entity(self, **_kwargs):
        return None


def _client(*, catalog=None, documents=None, workflow=None):
    app = FastAPI()
    app.state.eos_electronic_approval_catalog = catalog if catalog is not None else Catalog()
    app.state.eos_electronic_approval_documents = documents if documents is not None else Documents()
    app.state.eos_electronic_approval_workflow = workflow if workflow is not None else Workflow()
    app.state.eos_legal_entities = Companies()
    register_electronic_approval_routes(app)
    token = issue_mock_service_token(
        service_id="nex-ae-api", audience="nex-eos", scopes=(DEFAULT_SERVICE_SCOPE,)
    )
    return TestClient(app), {
        "Authorization": f"Bearer {token.access_token}",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": SUBJECT,
    }


def test_catalog_and_owner_document_routes_are_service_protected() -> None:
    client, headers = _client()
    assert client.get(
        "/internal/v1/electronic-approval/catalog",
        headers={"X-NeX-Tenant-Id": TENANT},
    ).status_code == 401
    catalog = client.get(
        "/internal/v1/electronic-approval/catalog?renderer_version=1", headers=headers
    )
    documents = client.get(
        "/internal/v1/electronic-approval/documents?states=DRAFT", headers=headers
    )
    assert catalog.json()["items"][0]["definition_id"] == DEFINITION_ID
    assert documents.json()["items"][0]["owner_subject_id"] == SUBJECT
    assert client.get(
        f"/internal/v1/electronic-approval/catalog/{DEFINITION_ID}", headers=headers
    ).status_code == 200
    assert client.get(
        f"/internal/v1/electronic-approval/documents/{DOCUMENT_ID}", headers=headers
    ).status_code == 200


def test_create_resolves_user_facing_company_code_and_revision_contract() -> None:
    repository = Documents()
    client, headers = _client(documents=repository)
    response = client.post(
        "/internal/v1/electronic-approval/documents",
        headers=headers,
        json={
            "document_id": DOCUMENT_ID,
            "revision_id": "86000000-0000-4000-8000-000000000004",
            "definition_id": DEFINITION_ID,
            "company_code": "NVT",
            "title": "휴가신청서",
            "project_code": None,
            "payload": {"details": "연차 휴가"},
            "attachment_manifest": [],
        },
    )
    assert response.status_code == 201
    value = repository.calls[0][1]
    assert value.company_id == COMPANY_ID
    assert value.owner_subject_id == SUBJECT


def test_revise_preview_select_submit_and_cancel_preserve_owner_context() -> None:
    repository = Documents()
    workflow = Workflow()
    client, headers = _client(documents=repository, workflow=workflow)
    revision = {
        "revision_id": "86000000-0000-4000-8000-000000000005",
        "definition_id": DEFINITION_ID,
        "company_id": COMPANY_ID,
        "title": "수정 기안",
        "payload": {"details": "변경"},
        "attachment_manifest": [],
        "expected_version": 1,
        "expected_revision": 1,
    }
    assert client.patch(
        f"/internal/v1/electronic-approval/documents/{DOCUMENT_ID}", headers=headers, json=revision
    ).status_code == 200
    body = {"effective_at": datetime.now(UTC).isoformat(), "preview_hash": HASH, "revision_no": 1, "selected_approvers": [{"stage_order": 1, "subject_id": "manager-1"}]}
    assert client.post(f"/internal/v1/electronic-approval/documents/{DOCUMENT_ID}:preview-approval", headers=headers, json=body).status_code == 200
    assert client.post(f"/internal/v1/electronic-approval/documents/{DOCUMENT_ID}:select-approval-line", headers=headers, json=body).status_code == 200
    submitted = client.post(
        f"/internal/v1/electronic-approval/documents/{DOCUMENT_ID}:submit",
        headers=headers,
        json={**body, "expected_version": 1, "expected_revision": 1, "content_hash": HASH},
    )
    assert submitted.json()["state"] == "SUBMITTED"
    cancelled = client.post(
        f"/internal/v1/electronic-approval/documents/{DOCUMENT_ID}:cancel",
        headers=headers, json={"expected_version": 1},
    )
    assert cancelled.json()["state"] == "CANCELLED"
    assert workflow.calls[0][1]["owner_subject_id"] == SUBJECT


def test_safe_failures_hide_missing_resources_and_map_workflow_errors() -> None:
    client, headers = _client(catalog=Catalog([]))
    assert client.get(
        f"/internal/v1/electronic-approval/catalog/{DEFINITION_ID}", headers=headers
    ).status_code == 404
    missing_document_client, missing_document_headers = _client(
        documents=MissingDocuments()
    )
    assert missing_document_client.get(
        f"/internal/v1/electronic-approval/documents/{DOCUMENT_ID}",
        headers=missing_document_headers,
    ).status_code == 404

    workflow = Workflow(
        error=ElectronicApprovalWorkflowError(
            "EOS_EA_WORKFLOW_UNAVAILABLE", "OA unavailable", status_code=503, retryable=True
        )
    )
    failed_client, failed_headers = _client(workflow=workflow)
    failed = failed_client.post(
        f"/internal/v1/electronic-approval/documents/{DOCUMENT_ID}:preview-approval",
        headers=failed_headers, json={"effective_at": datetime.now(UTC).isoformat()},
    )
    assert failed.status_code == 503
    assert failed.json()["retryable"] is True


def test_api_helpers_fail_closed_for_malformed_browser_payloads() -> None:
    invalid_values = [None, True, 0, "bad"]
    for value in invalid_values:
        with pytest.raises(electronic_approval_api.ElectronicApprovalApiError):
            electronic_approval_api._positive_int("version", value)
    for value in (None, "bad", [1]):
        with pytest.raises(electronic_approval_api.ElectronicApprovalApiError):
            electronic_approval_api._mapping("payload", value)
    for value in (None, ["bad"], {}):
        with pytest.raises(electronic_approval_api.ElectronicApprovalApiError):
            electronic_approval_api._object_list("items", value)
    for value in (None, "2026-11-29", "not-a-date"):
        if value is None:
            expected = "ISO timestamp"
        elif value == "2026-11-29":
            expected = "timezone"
        else:
            expected = "ISO timestamp"
        with pytest.raises(electronic_approval_api.ElectronicApprovalApiError, match=expected):
            electronic_approval_api._instant(value)
    assert electronic_approval_api._optional_text(None) is None
    assert electronic_approval_api._optional_text(" VO00D260001 ") == "VO00D260001"
    with pytest.raises(electronic_approval_api.ElectronicApprovalApiError):
        electronic_approval_api._optional_text(123)


def test_company_resolution_accepts_internal_identity_and_fails_closed() -> None:
    client, headers = _client()
    direct = client.post(
        "/internal/v1/electronic-approval/documents",
        headers=headers,
        json={
            "document_id": DOCUMENT_ID,
            "revision_id": "86000000-0000-4000-8000-000000000004",
            "definition_id": DEFINITION_ID,
            "company_id": COMPANY_ID,
            "title": "기안서",
            "payload": {},
        },
    )
    assert direct.status_code == 201

    missing_code = client.post(
        "/internal/v1/electronic-approval/documents",
        headers=headers,
        json={"document_id": DOCUMENT_ID, "payload": {}},
    )
    assert missing_code.status_code == 422

    app = FastAPI()
    app.state.eos_electronic_approval_documents = Documents()
    app.state.eos_legal_entities = MissingCompanies()
    register_electronic_approval_routes(app)
    missing_client = TestClient(app)
    missing = missing_client.post(
        "/internal/v1/electronic-approval/documents",
        headers=headers,
        json={"company_code": "UNKNOWN", "payload": {}},
    )
    assert missing.status_code == 422

    unavailable_app = FastAPI()
    unavailable_app.state.eos_electronic_approval_documents = Documents()
    register_electronic_approval_routes(unavailable_app)
    unavailable = TestClient(unavailable_app).post(
        "/internal/v1/electronic-approval/documents",
        headers=headers,
        json={"company_code": "NVT", "payload": {}},
    )
    assert unavailable.status_code == 503


def test_missing_runtime_dependency_returns_retryable_unavailable() -> None:
    app = FastAPI()
    register_electronic_approval_routes(app)
    token = issue_mock_service_token(
        service_id="nex-ae-api", audience="nex-eos", scopes=(DEFAULT_SERVICE_SCOPE,)
    )
    response = TestClient(app).get(
        "/internal/v1/electronic-approval/catalog",
        headers={
            "Authorization": f"Bearer {token.access_token}",
            "X-NeX-Tenant-Id": TENANT,
        },
    )
    assert response.status_code == 503
    assert response.json()["retryable"] is True


def test_canonical_openapi_specs_admit_eos_and_same_origin_ae_routes() -> None:
    root = Path(__file__).resolve().parents[1]
    eos = yaml.safe_load((root / "contracts/openapi/nex-eos.openapi.yaml").read_text())
    ae = yaml.safe_load((root / "contracts/openapi/nex-ae-api.openapi.yaml").read_text())
    assert eos["paths"]["/internal/v1/electronic-approval/documents"]["post"][
        "operationId"
    ] == "GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.CREATE"
    assert eos["paths"][
        "/internal/v1/electronic-approval/documents/{document_id}:submit"
    ]["post"]["operationId"] == "GENERAL.ELECTRONIC_APPROVAL_DOCUMENT.SUBMIT"
    assert ae["paths"]["/api/v1/electronic-approval/catalog"]["get"][
        "operationId"
    ] == "listAeElectronicApprovalCatalog"
    assert ae["paths"][
        "/api/v1/electronic-approval/documents/{document_id}:submit"
    ]["post"]["operationId"] == "submitAeElectronicApprovalDocument"


def _document():
    return {
        "schema_version": "eos_ea_document.v1",
        "tenant_id": TENANT,
        "document_id": DOCUMENT_ID,
        "definition_id": DEFINITION_ID,
        "document_type_code": "GENERAL.MEMO.PROPOSE",
        "company_id": COMPANY_ID,
        "owner_subject_id": SUBJECT,
        "state": "DRAFT",
        "version": 1,
        "current_revision_no": 1,
        "current_revision": {
            "revision_id": "86000000-0000-4000-8000-000000000004",
            "title": "기안서",
            "project_code": None,
            "payload": {"details": "업무 협조"},
            "content_hash": HASH,
        },
    }


def _preview():
    return {
        "preview_hash": HASH,
        "document_id": DOCUMENT_ID,
        "revision_no": 1,
        "document_version": 1,
        "required_stages": [],
    }
