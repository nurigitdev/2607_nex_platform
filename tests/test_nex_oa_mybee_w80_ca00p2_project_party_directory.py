from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_oa.tenant_user_administration import (
    OaTenantUserAdministrationService,
    register_tenant_user_administration_routes,
)
from nex_runtime import issue_mock_service_token

TENANT = "VO00"
APPLICANT = "employee-1001"


@dataclass
class OaDirectoryRepository:
    has_scope: bool = True

    def actor_has_scope(self, **_: Any) -> bool:
        return self.has_scope

    def list_active_user_identities(self, **_: Any):
        return [
            {"subject_id": APPLICANT, "account_id": "1001", "display_name": "신청자"},
            {"subject_id": "employee-1002", "account_id": "1002", "display_name": "PM"},
        ]


def test_oa_directory_requires_current_actor_authority() -> None:
    repository = OaDirectoryRepository()
    service = OaTenantUserAdministrationService(repository, object())
    app = FastAPI()
    register_tenant_user_administration_routes(app, service=service)
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-oa")
    headers = {
        "Authorization": f"Bearer {token.access_token}",
        "X-NeX-Actor-Tenant-Id": TENANT,
        "X-NeX-Actor-Subject-Id": APPLICANT,
    }
    response = TestClient(app).get(
        f"/internal/v1/tenants/{TENANT}/project-application-directory",
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["items"][1]["account_id"] == "1002"

    repository.has_scope = False
    denied = TestClient(app).get(
        f"/internal/v1/tenants/{TENANT}/project-application-directory",
        headers=headers,
    )
    assert denied.status_code == 403

