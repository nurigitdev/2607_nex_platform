from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.project_application_facade import (
    _project_subject_directory,
    register_project_application_facade_routes,
)
from nex_runtime import issue_mock_user_token

TENANT = "VO00"
APPLICANT = "employee-1001"


def test_ae_directory_intersects_oa_identity_and_eos_org_authority() -> None:
    projected = _project_subject_directory(
        {
            "schema_version": "oa_project_application_directory.v1",
            "items": [
                {
                    "subject_id": APPLICANT,
                    "account_id": "1001",
                    "display_name": "신청자",
                },
                {
                    "subject_id": "without-org",
                    "account_id": "1999",
                    "display_name": "조직없음",
                },
            ],
        },
        {
            "schema_version": "eos_project_application_directory_context_list.v1",
            "items": [
                {
                    "subject_id": APPLICANT,
                    "department_code": "DEV",
                    "department_name": "개발팀",
                },
                {
                    "subject_id": "without-oa",
                    "department_code": "FIN",
                    "department_name": "재무팀",
                },
            ],
        },
    )
    assert projected == {
        "schema_version": "ae_project_application_subject_directory.v1",
        "items": [
            {
                "subject_id": APPLICANT,
                "account_id": "1001",
                "display_name": "신청자",
                "department_code": "DEV",
                "department_name": "개발팀",
            }
        ],
    }


class FakeEosDirectory:
    def request(self, method: str, path: str, **_: Any):
        assert method == "GET"
        assert path.endswith("directory-contexts")
        return {
            "schema_version": "eos_project_application_directory_context_list.v1",
            "items": [
                {
                    "subject_id": APPLICANT,
                    "department_code": "DEV",
                    "department_name": "개발팀",
                }
            ],
        }, 200


class FakeOaDirectory:
    def request(self, **_: Any):
        return {
            "schema_version": "oa_project_application_directory.v1",
            "items": [
                {
                    "subject_id": APPLICANT,
                    "account_id": "1001",
                    "display_name": "신청자",
                }
            ],
        }, 200


def test_ae_browser_directory_route_uses_authenticated_owner_scope() -> None:
    app = FastAPI()
    register_project_application_facade_routes(
        app,
        eos_client=FakeEosDirectory(),
        oa_directory_client=FakeOaDirectory(),
    )
    token = issue_mock_user_token(tenant_id=TENANT, user_id=APPLICANT)
    response = TestClient(app).get(
        "/api/v1/project-application-references/subjects",
        headers={"Authorization": f"Bearer {token.access_token}"},
    )
    assert response.status_code == 200
    assert response.json()["items"][0]["department_name"] == "개발팀"
