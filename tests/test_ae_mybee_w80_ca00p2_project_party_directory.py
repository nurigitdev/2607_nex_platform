from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api import project_application_facade
from nex_ae_api.project_application_facade import (
    HttpOaProjectApplicationDirectoryClient,
    ProjectApplicationFacadeError,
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


def test_oa_directory_http_client_forwards_authority_context(monkeypatch) -> None:
    observed: dict[str, Any] = {}

    def get(url: str, **kwargs: Any) -> httpx.Response:
        observed.update({"url": url, **kwargs})
        return httpx.Response(
            200,
            json={
                "schema_version": "oa_project_application_directory.v1",
                "items": [],
            },
        )

    monkeypatch.setattr(
        project_application_facade,
        "resolve_ae_outbound_service_token",
        lambda *_args, **_kwargs: "service-token",
    )
    monkeypatch.setattr(httpx, "get", get)

    body, status = HttpOaProjectApplicationDirectoryClient(
        base_url="https://oa.test/",
        timeout_seconds=7,
    ).request(
        tenant_id=TENANT,
        subject_id=APPLICANT,
        request_id="request-1",
        trace_id="a" * 32,
    )

    assert status == 200
    assert body["items"] == []
    assert observed["url"].endswith(
        f"/internal/v1/tenants/{TENANT}/project-application-directory"
    )
    assert observed["headers"]["Authorization"] == "Bearer service-token"
    assert observed["headers"]["X-NeX-Actor-Subject-Id"] == APPLICANT
    assert observed["params"] == {"limit": 500}
    assert observed["timeout"] == 7


def test_oa_directory_http_client_preserves_typed_denial(monkeypatch) -> None:
    monkeypatch.setattr(
        project_application_facade,
        "resolve_ae_outbound_service_token",
        lambda *_args, **_kwargs: "service-token",
    )
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *_args, **_kwargs: httpx.Response(
            403,
            json={
                "error_code": "oa.project_application_directory_denied",
                "detail": "Directory access denied.",
                "retryable": False,
            },
        ),
    )

    with pytest.raises(ProjectApplicationFacadeError) as exc_info:
        HttpOaProjectApplicationDirectoryClient().request(
            tenant_id=TENANT,
            subject_id=APPLICANT,
            request_id="request-1",
            trace_id="a" * 32,
        )

    assert exc_info.value.status_code == 403
    assert exc_info.value.error_code == "oa.project_application_directory_denied"
    assert exc_info.value.retryable is False


def test_oa_directory_http_client_maps_transport_failure(monkeypatch) -> None:
    monkeypatch.setattr(
        project_application_facade,
        "resolve_ae_outbound_service_token",
        lambda *_args, **_kwargs: "service-token",
    )

    def unavailable(*_args: Any, **_kwargs: Any) -> httpx.Response:
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "get", unavailable)
    with pytest.raises(ProjectApplicationFacadeError) as exc_info:
        HttpOaProjectApplicationDirectoryClient().request(
            tenant_id=TENANT,
            subject_id=APPLICANT,
            request_id="request-1",
            trace_id="a" * 32,
        )
    assert exc_info.value.status_code == 503
    assert exc_info.value.error_code == "ae.project_application_directory_unavailable"
    assert exc_info.value.retryable is True


@pytest.mark.parametrize(
    ("identity_body", "organization_body"),
    (
        (
            {"schema_version": "unknown.v1", "items": []},
            {
                "schema_version": "eos_project_application_directory_context_list.v1",
                "items": [],
            },
        ),
        (
            {"schema_version": "oa_project_application_directory.v1", "items": []},
            {"schema_version": "unknown.v1", "items": []},
        ),
        (
            {"schema_version": "oa_project_application_directory.v1", "items": "bad"},
            {
                "schema_version": "eos_project_application_directory_context_list.v1",
                "items": [],
            },
        ),
        (
            {"schema_version": "oa_project_application_directory.v1", "items": []},
            {
                "schema_version": "eos_project_application_directory_context_list.v1",
                "items": "bad",
            },
        ),
        (
            {"schema_version": "oa_project_application_directory.v1", "items": [None]},
            {
                "schema_version": "eos_project_application_directory_context_list.v1",
                "items": [],
            },
        ),
        (
            {
                "schema_version": "oa_project_application_directory.v1",
                "items": [
                    {"subject_id": APPLICANT, "account_id": "1", "display_name": "A"},
                    {"subject_id": APPLICANT, "account_id": "2", "display_name": "B"},
                ],
            },
            {
                "schema_version": "eos_project_application_directory_context_list.v1",
                "items": [],
            },
        ),
        (
            {"schema_version": "oa_project_application_directory.v1", "items": []},
            {
                "schema_version": "eos_project_application_directory_context_list.v1",
                "items": [None],
            },
        ),
    ),
)
def test_project_subject_directory_rejects_malformed_authority(
    identity_body: dict[str, Any], organization_body: dict[str, Any]
) -> None:
    with pytest.raises(ProjectApplicationFacadeError):
        _project_subject_directory(identity_body, organization_body)


def test_directory_route_requires_user_browser_context(monkeypatch) -> None:
    app = FastAPI()
    register_project_application_facade_routes(
        app,
        eos_client=FakeEosDirectory(),
        oa_directory_client=FakeOaDirectory(),
    )
    client = TestClient(app)
    assert client.get("/api/v1/project-application-references/subjects").status_code == 401

    monkeypatch.setattr(
        project_application_facade,
        "authorize_ae_facade_route_request",
        lambda *_args, **_kwargs: SimpleNamespace(browser_context=None),
    )
    response = client.get(
        "/api/v1/project-application-references/subjects",
        headers={"Authorization": "Bearer isolated-authority"},
    )
    assert response.status_code == 403
    assert response.json()["error_code"] == (
        "ae.project_application_browser_session_required"
    )


def test_directory_route_maps_authority_source_failure() -> None:
    class UnavailableOa:
        def request(self, **_: Any):
            raise ProjectApplicationFacadeError(
                503,
                "ae.project_application_directory_unavailable",
                "Directory unavailable.",
                True,
            )

    app = FastAPI()
    register_project_application_facade_routes(
        app,
        eos_client=FakeEosDirectory(),
        oa_directory_client=UnavailableOa(),
    )
    token = issue_mock_user_token(tenant_id=TENANT, user_id=APPLICANT)
    response = TestClient(app).get(
        "/api/v1/project-application-references/subjects",
        headers={"Authorization": f"Bearer {token.access_token}"},
    )
    assert response.status_code == 503
    assert response.json()["error_code"] == (
        "ae.project_application_directory_unavailable"
    )
