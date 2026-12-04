from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.project_application_facade import (
    register_project_application_facade_routes,
)
from nex_runtime import issue_mock_user_token

NVT_ID = "47e623c0-2bb4-4c63-ac4f-2026eef209da"


@dataclass
class FakeEos:
    body: dict[str, Any]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def request(self, method, path, **kwargs):
        self.calls.append({"method": method, "path": path, **kwargs})
        return self.body, 200


def _headers() -> dict[str, str]:
    token = issue_mock_user_token(tenant_id="VO00", user_id="employee-1")
    return {"Authorization": f"Bearer {token.access_token}"}


def test_nvt_reference_route_is_session_bound_and_display_safe() -> None:
    source = FakeEos(
        {
            "items": [
                {
                    "tenant_id": "VO00",
                    "nvt_project_id": NVT_ID,
                    "nvt_project_code": "NVT0",
                    "name": "NVT Platform",
                    "status": "ACTIVE",
                    "request_hash": f"sha256:{'a' * 64}",
                }
            ]
        }
    )
    app = FastAPI()
    register_project_application_facade_routes(app, eos_client=source)
    response = TestClient(app).get(
        "/api/v1/project-application-references/nvt-projects", headers=_headers()
    )

    assert response.status_code == 200
    assert response.json() == {
        "schema_version": "ae_project_application_nvt_reference_list.v1",
        "items": [
            {
                "nvt_project_id": NVT_ID,
                "nvt_project_code": "NVT0",
                "name": "NVT Platform",
            }
        ],
    }
    assert source.calls == [
        {
            "method": "GET",
            "path": "/internal/v1/nvt-projects",
            "tenant_id": "VO00",
            "subject_id": "employee-1",
            "request_id": source.calls[0]["request_id"],
            "trace_id": source.calls[0]["trace_id"],
            "params": {"status": "ACTIVE", "limit": 100, "offset": 0},
            "payload": None,
        }
    ]
    assert "request_hash" not in response.text
    assert "tenant_id" not in response.text


def test_nvt_reference_route_rejects_non_active_or_malformed_items() -> None:
    app = FastAPI()
    register_project_application_facade_routes(
        app,
        eos_client=FakeEos(
            {
                "items": [
                    {
                        "nvt_project_id": NVT_ID,
                        "nvt_project_code": "NVT0",
                        "name": "NVT Platform",
                        "status": "INACTIVE",
                    }
                ]
            }
        ),
    )
    response = TestClient(app).get(
        "/api/v1/project-application-references/nvt-projects", headers=_headers()
    )
    assert response.status_code == 502
    assert response.json()["error_code"] == "ae.project_application_response_invalid"
