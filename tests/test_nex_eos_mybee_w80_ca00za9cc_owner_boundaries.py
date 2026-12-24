"""Owner API/repository fault tests; component tokens are not installed trust."""

from __future__ import annotations

from dataclasses import asdict
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_nex_eos_mybee_w80_ca00q1_employee_directory as employee_components
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos.employee_directory import (
    EmployeeProfileDisplayNameUpdate,
    EosEmployeeDirectoryError,
    SqlAlchemyEosEmployeeDirectoryRepository,
    employee_projection,
)
from nex_eos.hr_approval_effects import EosHrEffectError
from nex_eos.hr_workforce_api import register_hr_workforce_routes
from nex_eos.hr_workforce_authority import HrWorkforceAuthorityError
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_authority_contracts import HR_WORKFORCE_SERVICE_SCOPE
from nex_runtime.hr_effect_contracts import HR_EFFECT_READ_SCOPE
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from test_nex_eos_mybee_w80_ca00q1_employee_directory import (
    _client,
    _headers,
    _profile,
)


@pytest.fixture
def repositories():
    yield from employee_components.repositories.__wrapped__()


@pytest.mark.parametrize(
    "field,value",
    [
        ("phone", "not-a-phone"),
        ("status", "UNKNOWN"),
        ("tenant_id", "bad tenant"),
        ("employee_id", "!"),
        ("org_unit_id", "not-a-uuid"),
        ("display_name", ""),
        ("work_responsibility", "x" * 201),
    ],
)
def test_employee_command_rejects_invalid_identity_and_contact(
    repositories, field, value
):
    _, repo = repositories
    with pytest.raises(EosEmployeeDirectoryError) as failure:
        repo.create_or_replay(_profile(**{field: value}))
    assert failure.value.status_code == 422
    assert repo.list_profiles(tenant_id="VO00") == []


def test_employee_source_uniqueness_optional_values_and_suspension(repositories):
    _, repo = repositories
    first = repo.create_or_replay(_profile(work_responsibility=" "))
    assert first["work_responsibility"] is None
    with pytest.raises(EosEmployeeDirectoryError) as conflict:
        repo.create_or_replay(_profile(subject_id="other", work_responsibility=None))
    assert conflict.value.status_code == 409
    repo.create_or_replay(
        _profile(subject_id="suspended", employee_id="EMP-2", status="SUSPENDED")
    )
    assert len(repo.list_profiles(tenant_id="VO00")) == 1
    assert len(repo.list_profiles(tenant_id="VO00", include_suspended=True)) == 2
    value = employee_projection({**first, "phone": "1", "opaque_id": uuid4()})
    assert value["contact"]["phone"] == "***"
    assert isinstance(value["opaque_id"], str)


@pytest.mark.parametrize("method", ["create", "list", "get", "update"])
def test_employee_persistence_outage_is_typed(method):
    def unavailable():
        raise SQLAlchemyError("component database outage")

    repo = SqlAlchemyEosEmployeeDirectoryRepository(unavailable)
    with pytest.raises(EosEmployeeDirectoryError) as failure:
        if method == "create":
            repo.create_or_replay(_profile())
        elif method == "list":
            repo.list_profiles(tenant_id="VO00")
        elif method == "get":
            repo.get_profile(tenant_id="VO00", subject_id="missing")
        else:
            repo.update_display_name(
                EmployeeProfileDisplayNameUpdate("VO00", "missing", 1, "Name")
            )
    assert failure.value.error_code == "EOS_EMPLOYEE_PROFILE_PERSISTENCE_UNAVAILABLE"
    assert failure.value.status_code == 503


@pytest.mark.parametrize("version", [True, 0, "1"])
def test_employee_revision_requires_positive_integer(repositories, version):
    _, repo = repositories
    with pytest.raises(EosEmployeeDirectoryError) as failure:
        repo.update_display_name(
            EmployeeProfileDisplayNameUpdate("VO00", "missing", version, "Name")
        )
    assert failure.value.status_code == 422


def test_employee_missing_and_raced_update_are_not_success(repositories, monkeypatch):
    _, repo = repositories
    command = EmployeeProfileDisplayNameUpdate("VO00", "subject-1", 1, "Changed")
    with pytest.raises(EosEmployeeDirectoryError) as missing:
        repo.update_display_name(command)
    assert missing.value.status_code == 404
    repo.create_or_replay(_profile())
    native = Session.execute

    def execute(session, statement, *args, **kwargs):
        if getattr(statement, "is_update", False):
            return SimpleNamespace(rowcount=0)
        return native(session, statement, *args, **kwargs)

    monkeypatch.setattr(Session, "execute", execute)
    with pytest.raises(EosEmployeeDirectoryError) as raced:
        repo.update_display_name(command)
    assert raced.value.status_code == 409
    assert repo.get_profile(tenant_id="VO00", subject_id="subject-1")["version"] == 1


@pytest.mark.parametrize(
    "method,suffix",
    [("post", ""), ("get", ""), ("get", "/member"), ("patch", "/member")],
)
def test_employee_api_requires_admission_and_configured_repository(
    repositories, method, suffix
):
    _, repo = repositories
    client = _client(repo)
    path = "/internal/v1/admin/tenants/VO00/employee-directory" + suffix
    kwargs = {"json": {}} if method in {"post", "patch"} else {}
    invoke = getattr(client, method)
    assert (
        invoke(
            path,
            headers={"X-NeX-Tenant-Id": "owner-test", "X-NeX-Subject-Id": "operator"},
            **kwargs,
        ).status_code
        == 401
    )
    client.app.state.eos_employee_directory = None
    scope = (
        "tenant:organization:admin"
        if method in {"post", "patch"}
        else "tenant:organization:read"
    )
    assert invoke(path, headers=_headers(scope), **kwargs).status_code == 503


def test_employee_api_validation_and_owner_error_mapping(repositories, monkeypatch):
    _, repo = repositories
    client = _client(repo)
    path = "/internal/v1/admin/tenants/VO00/employee-directory"
    headers = _headers("tenant:organization:admin", "tenant:organization:read")
    payload = asdict(_profile())
    payload["contact"] = {"email": payload.pop("email"), "phone": payload.pop("phone")}
    for invalid in ({}, {**payload, "contact": None}, {**payload, "display_name": ""}):
        assert client.post(path, json=invalid, headers=headers).status_code == 422
    assert client.post(path, json=payload, headers=headers).status_code == 201
    no_optional = {**payload, "subject_id": "no-optional", "employee_id": "EMP-3"}
    no_optional.pop("work_responsibility")
    assert client.post(path, json=no_optional, headers=headers).status_code == 201
    assert client.get(path + "/missing", headers=headers).status_code == 404
    assert (
        client.patch(
            path + "/subject-1", json={"display_name": "Name"}, headers=headers
        ).status_code
        == 422
    )
    assert (
        client.patch(
            path + "/subject-1",
            json={"display_name": "", "expected_version": 1},
            headers=headers,
        ).status_code
        == 422
    )

    def fail(**kwargs):
        raise EosEmployeeDirectoryError(
            "EOS_EMPLOYEE_PROFILE_PERSISTENCE_UNAVAILABLE",
            "unavailable",
            status_code=503,
        )

    monkeypatch.setattr(repo, "list_profiles", fail)
    response = client.get(path, headers=headers)
    assert response.status_code == 503 and response.json()["retryable"] is True


def _hr_client(*, source=None, workforce=None):
    app = FastAPI()
    app.state.environ = {
        "NEX_PROFILE": "test",
        "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "TEST_MOCK",
    }
    app.state.eos_hr_approval_effect_source = source
    app.state.eos_hr_workforce_authority = workforce
    register_hr_workforce_routes(app)
    return TestClient(app)


def _hr_headers(service="nex-hr"):
    token = issue_mock_service_token(
        service_id=service,
        audience="nex-eos",
        scopes=("service:call", HR_WORKFORCE_SERVICE_SCOPE, HR_EFFECT_READ_SCOPE),
    )
    return {
        "Authorization": "Bearer " + token.access_token,
        "X-NeX-Tenant-Id": "owner-test",
        "X-NeX-Subject-Id": "operator",
    }


@pytest.mark.parametrize("method", ["resolve_workforce", "resolve_roster", "effect"])
def test_hr_owner_routes_deny_other_services_and_missing_dependencies(method):
    client = _hr_client()
    if method == "effect":
        path, body = "/internal/v1/hr/approval-effects/" + str(uuid4()), None
    elif method == "resolve_workforce":
        path = "/internal/v1/hr/workforce:resolve"
        body = {
            "company_id": str(uuid4()),
            "scope_kind": "SELF",
            "action": "hr:attendance:self:read",
            "business_date": "2026-12-01",
            "employee_ref": "operator",
        }
    else:
        path = "/internal/v1/hr/attendance-roster:resolve"
        body = {
            "company_id": str(uuid4()),
            "scope_kind": "COMPANY",
            "action": "hr:attendance-period:close",
            "period_start": "2026-12-01",
            "period_end": "2026-12-02",
        }
    invoke = client.get if body is None else client.post
    kwargs = {} if body is None else {"json": body}
    assert (
        invoke(
            path,
            headers={"X-NeX-Tenant-Id": "owner-test", "X-NeX-Subject-Id": "operator"},
            **kwargs,
        ).status_code
        == 401
    )
    assert invoke(path, headers=_hr_headers("nex-ae-api"), **kwargs).status_code == 403
    response = invoke(path, headers=_hr_headers(), **kwargs)
    assert (
        response.status_code == 503 and response.headers["cache-control"] == "no-store"
    )


def test_hr_effect_route_preserves_owner_denial_and_safe_response():
    effect_id = uuid4()

    class Source:
        def get(self, **values):
            assert values == {"tenant_id": "owner-test", "effect_id": effect_id}
            raise EosHrEffectError("HR_EFFECT_NOT_FOUND", "not found", 404)

    client = _hr_client(source=Source())
    response = client.get(
        "/internal/v1/hr/approval-effects/" + str(effect_id), headers=_hr_headers()
    )
    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"


def test_hr_workforce_route_maps_typed_authority_failure():
    class Source:
        def resolve_workforce(self, **values):
            raise HrWorkforceAuthorityError(
                "HR_AUTHORITY_DENIED", "authority denied", 403
            )

    response = _hr_client(workforce=Source()).post(
        "/internal/v1/hr/workforce:resolve",
        headers=_hr_headers(),
        json={
            "company_id": str(uuid4()),
            "scope_kind": "COMPANY",
            "action": "hr:attendance-period:close",
            "business_date": "2026-12-01",
            "employee_ref": "operator",
        },
    )
    assert response.status_code == 403
    assert response.headers["cache-control"] == "no-store"
