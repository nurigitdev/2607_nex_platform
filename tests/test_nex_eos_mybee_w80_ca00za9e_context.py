"""Restricted attendance labels reuse EOS current employee/company repositories."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos.employee_directory import SqlAlchemyEosEmployeeDirectoryRepository
from nex_eos.hr_workforce_api import register_hr_workforce_routes
from nex_eos.hr_workforce_authority import HrWorkforceAuthorityError
from nex_eos.legal_entities import SqlAlchemyEosLegalEntityRepository
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_authority_contracts import HrAttendanceContextQuery
from sqlalchemy.exc import SQLAlchemyError
from test_nex_eos_mybee_w80_ca00za9b_workforce_authority import (
    TENANT,
    owner,  # noqa: F401
)


def test_current_context_is_minimal_actor_bound_and_has_no_creation_authority(request):
    runtime = request.getfixturevalue("owner")
    query = HrAttendanceContextQuery(
        scope_kind="SELF", action="hr:attendance:self:read"
    )
    value = runtime.service.resolve_context(
        tenant_id=TENANT, actor_subject_id="leader", query=query
    )
    assert value["employee_id"] == "E-leader" and value["display_name"] == "Person"
    assert value["company_code"] == "LEGAL-A"
    assert all(key not in str(value) for key in ("phone", "email", "project:create"))
    app = FastAPI()
    app.state.eos_hr_workforce_authority = runtime.service
    register_hr_workforce_routes(app)
    for caller, expected in (("nex-hr", 200), ("nex-ae-api", 403)):
        token = issue_mock_service_token(
            service_id=caller,
            audience="nex-eos",
            scopes=("service:call", "organization:attendance:resolve"),
        ).access_token
        response = TestClient(app).post(
            "/internal/v1/hr/attendance-context:resolve",
            json=query.model_dump(),
            headers={
                "Authorization": "Bearer " + token,
                "X-NeX-Tenant-Id": TENANT,
                "X-NeX-Subject-Id": "leader",
            },
        )
        assert response.status_code == expected
    runtime.authorization.active = False
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        runtime.service.resolve_context(
            tenant_id=TENANT, actor_subject_id="leader", query=query
        )
    assert denied.value.status_code == 403


@pytest.mark.parametrize(
    "case,status",
    [
        ("missing", 403),
        ("inactive", 403),
        ("mapping", 409),
        ("company", 409),
        ("storage", 503),
        ("shape", 503),
    ],
)
def test_context_missing_mapping_and_outage_do_not_fall_back(
    request, monkeypatch, case, status
):
    runtime = request.getfixturevalue("owner")
    query = HrAttendanceContextQuery(
        scope_kind="SELF", action="hr:attendance:self:read"
    )
    actor = "missing" if case == "missing" else "leader"
    native = SqlAlchemyEosEmployeeDirectoryRepository.get_profile
    valid = native(SqlAlchemyEosEmployeeDirectoryRepository(runtime.sessions), tenant_id=TENANT, subject_id="leader")
    if case in {"inactive", "mapping", "storage", "shape"}:

        def profile(self, **kwargs):
            if case == "storage":
                raise SQLAlchemyError("component storage")
            value = valid if case == "mapping" else native(self, **kwargs)
            if case == "inactive":
                return {**value, "status": "SUSPENDED"}
            if case == "shape":
                return {**value, "display_name": ""}
            return {**value, "subject_id": "leader"}

        monkeypatch.setattr(
            SqlAlchemyEosEmployeeDirectoryRepository, "get_profile", profile
        )
        if case == "mapping":
            actor = "outsider-no-membership"
    if case == "company":
        monkeypatch.setattr(
            SqlAlchemyEosLegalEntityRepository, "get_legal_entity", lambda *a, **k: None
        )
    with pytest.raises(HrWorkforceAuthorityError) as rejected:
        runtime.service.resolve_context(
            tenant_id=TENANT, actor_subject_id=actor, query=query
        )
    assert rejected.value.status_code == status
