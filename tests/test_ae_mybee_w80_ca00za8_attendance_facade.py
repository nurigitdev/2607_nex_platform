from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.attendance_facade import register_attendance_facade_routes
from nex_runtime import issue_mock_user_token


@dataclass
class FakeHrAttendanceClient:
    calls: list[dict[str, Any]] = field(default_factory=list)

    def project(self, path: str, **kwargs) -> dict[str, Any]:
        self.calls.append({"path": path, **kwargs})
        return {
            "schema_version": "test.v1",
            "items": [],
            "page": 1,
            "page_size": 25,
            "total_count": 0,
            "has_previous": False,
            "has_next": False,
        }


def _headers(*scopes: str, user_id: str = "employee-1") -> dict[str, str]:
    token = issue_mock_user_token(
        tenant_id="VO00",
        user_id=user_id,
        audience="nex-ae-api",
        scopes=("workspace:use", "hr:attendance:self:read", *scopes),
    ).access_token
    return {"Authorization": f"Bearer {token}"}


def _client() -> tuple[TestClient, FakeHrAttendanceClient]:
    app = FastAPI()
    source = FakeHrAttendanceClient()
    register_attendance_facade_routes(app, hr_client=source)
    return TestClient(app), source


def test_self_facade_binds_employee_to_authenticated_browser_identity() -> None:
    client, source = _client()
    response = client.get(
        "/api/v1/hr/attendance/self",
        params={
            "company_id": "NURI",
            "period_start": "2027-04-01",
            "period_end": "2027-04-30",
        },
        headers=_headers(user_id="employee-41063541"),
    )

    assert response.status_code == 200
    assert source.calls[0]["payload"]["employee_ref"] == "employee-41063541"
    assert source.calls[0]["payload"]["tenant_id"] == "VO00"
    assert source.calls[0]["subject_id"] == "employee-41063541"


def test_operator_projection_requires_current_hr_authority_before_forwarding() -> None:
    client, source = _client()
    params = {
        "company_id": "NURI",
        "period_start": "2027-04-01",
        "period_end": "2027-04-30",
    }
    denied = client.get(
        "/api/v1/hr/attendance/review", params=params, headers=_headers()
    )
    accepted = client.get(
        "/api/v1/hr/attendance/review",
        params=params,
        headers=_headers("hr:attendance:review"),
    )

    assert denied.status_code == 403
    assert accepted.status_code == 200
    assert len(source.calls) == 1
    assert "employee_ref" not in source.calls[0]["payload"]


def test_close_history_requires_session_and_operator_scope() -> None:
    client, source = _client()
    anonymous = client.get(
        "/api/v1/hr/attendance/period-closes", params={"company_id": "NURI", "period_start": "2027-04-01", "period_end": "2027-04-30"}
    )
    accepted = client.get(
        "/api/v1/hr/attendance/period-closes",
        params={"company_id": "NURI", "page_size": 50, "period_start": "2027-04-01", "period_end": "2027-04-30"},
        headers=_headers("hr:attendance-period:close"),
    )

    assert anonymous.status_code == 401
    assert accepted.status_code == 200
    assert source.calls[0]["payload"] == {
        "tenant_id": "VO00",
        "company_id": "NURI",
        "page": 1,
        "page_size": 50,
        "period_start": "2027-04-01",
        "period_end": "2027-04-30",
        "scope_kind": "COMPANY",
        "action": "hr:attendance-period:close",
    }

