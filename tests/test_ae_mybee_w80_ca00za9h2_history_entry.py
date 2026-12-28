"""Transport rejection tests are not installed historical-authority evidence."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.organization_history_admission_facade import (
    PREFIX,
    register_organization_history_admission_facade,
)
from nex_runtime import issue_mock_service_token, issue_mock_user_token


@pytest.mark.parametrize(
    "malformed",
    [
        "tenant_id",
        "actor_subject_id",
        "canonical_operation_id",
        "company_id",
        "definition_id",
        "status",
    ],
)
def test_owner_response_binding_cannot_be_forged(malformed):
    company, definition, policy = (str(uuid4()) for _ in range(3))

    class InvalidOwner:
        def request(self, method, path, **kwargs):
            result = {
                "tenant_id": kwargs["tenant_id"],
                "actor_subject_id": kwargs["subject_id"],
                "company_id": company,
                "definition_id": definition,
                "canonical_operation_id": "ORGANIZATION.HISTORY_ADMISSION.PUBLISH_DEFINITION",
            }
            if malformed != "status":
                result[malformed] = "not-the-request-value"
            return result, 201 if malformed == "status" else 200

    app = FastAPI()
    register_organization_history_admission_facade(app, eos_client=InvalidOwner())
    token = issue_mock_user_token(
        tenant_id="T200",
        user_id="owner",
        audience="nex-ae-api",
        scopes=("workspace:use", "tenant:organization-history:manage"),
    )
    response = TestClient(app).post(
        PREFIX + "/definitions",
        headers={"Authorization": "Bearer " + token.access_token},
        json={
            "company_id": company,
            "definition_id": definition,
            "approval_policy_id": policy,
            "catalog_version": "input",
            "definition_version": 1,
        },
    )
    assert response.status_code == 502


def test_service_identity_is_not_a_browser_authority():
    app = FastAPI()
    register_organization_history_admission_facade(app)
    token = issue_mock_service_token(
        service_id="nex-ag", audience="nex-ae-api", scopes=("service:call",)
    )
    response = TestClient(app).get(
        PREFIX + "/" + str(uuid4()),
        headers={"Authorization": "Bearer " + token.access_token},
    )
    assert response.status_code == 403


def test_unauthenticated_history_request_never_calls_owner():
    app = FastAPI()
    register_organization_history_admission_facade(app)
    assert TestClient(app).get(PREFIX + "/" + str(uuid4())).status_code == 401
