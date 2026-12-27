"""Mocked transports validate public composition, not installed acceptance."""

from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.attendance_facade import AttendanceFacadeError, HttpHrAttendanceClient
from nex_ae_api.electronic_approval_facade import ElectronicApprovalFacadeError
from nex_ae_api.hr_setup_facade import SETUP_PATHS, register_hr_setup_facade
from nex_ae_api.service_auth import (
    AeOutboundServiceTokenError,
    resolve_ae_outbound_service_token,
)
from nex_hr.app import create_hr_app
from nex_runtime import issue_mock_service_token, issue_mock_user_token
from nex_runtime.hr_setup_contracts import (
    HR_CATALOG_SCOPE,
    HR_DAY_RECONCILE_SCOPE,
    HR_SETUP_ACTIONS,
    HrCatalogDefinition,
    HrCatalogTransition,
    HrDayReconcile,
)
from test_nex_eos_mybee_w80_ca00za9g_product_commands import (
    day_payload,
    day_response,
    definition,
)
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import bridge
from test_nex_hr_mybee_w80_ca00za9g_setup_commands import seeded_commands


def test_installed_hr_address_and_signed_audience_are_explicit():
    root = Path(__file__).resolve().parents[1]
    compose = yaml.safe_load(
        (root / "deployment/compose/canonical-platform.override.yaml").read_text()
    )
    env = compose["services"]["nex-ae-api"]["environment"]
    assert env["NEX_HR_BASE_URL"] == "https://hr.nex-staging.test:8443"
    assert env["NEX_AE_TO_HR_SERVICE_TOKEN_REF"].startswith("secret://openbao/")
    assert (
        resolve_ae_outbound_service_token(
            None,
            audience="nex-hr",
            environ={
                "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "SIGNED_ONLY",
                "NEX_AE_TO_HR_SERVICE_TOKEN": "unit-token",
            },
        )
        == "unit-token"
    )
    with pytest.raises(AeOutboundServiceTokenError):
        resolve_ae_outbound_service_token(
            None,
            audience="nex-hr",
            environ={"NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "SIGNED_ONLY"},
        )


@pytest.mark.parametrize("failure", ["identity", "shape", "owner-error"])
def test_public_setup_owner_response_fails_closed(failure):
    class HrClient:
        def project(self, *args, **kwargs):
            if failure == "owner-error":
                raise AttendanceFacadeError(
                    503, "unit.owner_unavailable", "Owner unavailable", True
                )
            payload = kwargs["payload"]
            return {
                "schema_version": "hr.setup-command-result.v1",
                "tenant_id": "foreign-tenant" if failure == "identity" else "T100",
                "actor_subject_id": "owner",
                "company_id": payload["company_id"],
                "operation_id": payload["operation_id"],
                "canonical_operation_id": "HR.ATTENDANCE_SOURCE.REGISTER",
                "entity_id": str(uuid4()) if failure == "identity" else "malformed",
                "semantic_hash": "sha256:" + "1" * 64,
                "command_hash": "sha256:" + "2" * 64,
                "authority_revision_hash": "sha256:" + "3" * 64,
                "admission_state": "APPLIED",
                "replayed": False,
            }

    app = FastAPI()
    register_hr_setup_facade(app, hr_client=HrClient())
    token = issue_mock_user_token(
        tenant_id="T100",
        user_id="owner",
        audience="nex-ae-api",
        scopes=("workspace:use", "hr:attendance-source:write"),
    ).access_token
    response = TestClient(app).post(
        "/api/v1/hr/attendance-sources",
        headers={"Authorization": "Bearer " + token},
        json={
            "operation_id": str(uuid4()),
            "company_id": str(uuid4()),
            "source_system": "OPERATOR_IMPORT",
            "caller_service_id": "nex-ae-api",
        },
    )
    assert response.status_code == (503 if failure == "owner-error" else 502)


class EosClient:
    def __init__(self):
        self.calls = []
        self.change = lambda body: body
        self.error = None

    def request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if self.error:
            raise self.error
        payload = kwargs["payload"]
        if "attendance-days" in path:
            body = {
                **day_response(payload),
                "schema_version": "eos.hr-day-command-result.v1",
                "actor_subject_id": kwargs["subject_id"],
                "canonical_operation_id": "HR.ATTENDANCE_DAY.RECONCILE",
            }
        else:
            body = {
                "tenant_id": kwargs["tenant_id"],
                "actor_subject_id": kwargs["subject_id"],
                "company_id": payload["company_id"],
                "definition_id": payload.get(
                    "definition_id", path.rsplit("/", 1)[-1].split(":")[0]
                ),
                "definition_digest": "sha256:" + "1" * 64,
                "template_digest": "sha256:" + "2" * 64,
                "document_type_code": payload.get(
                    "document_type_code", "HR.LEAVE.REQUEST"
                ),
                "handler_key": "nex_hr.approval_effect.v2",
                "activation": {
                    "version": 1,
                    "state": payload.get("target_state", "DESIGN_CANDIDATE"),
                },
                "canonical_operation_id": "HR.DOCUMENT_DEFINITION."
                + ("TRANSITION" if ":transition" in path else "PUBLISH"),
            }
        return self.change(body), 200


def public_api(scopes=None):
    commands, owner, payloads = seeded_commands()
    hr = create_hr_app(environ={})
    hr.state.hr_work_authority_service = commands.work
    hr.state.hr_attendance_event_service = commands.events
    hr.state.hr_authenticated_setup_commands = commands
    service = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-hr",
        scopes=("service:call", *set(HR_SETUP_ACTIONS.values())),
    ).access_token
    app = FastAPI()
    eos = EosClient()
    register_hr_setup_facade(
        app,
        hr_client=HttpHrAttendanceClient(
            "http://hr.unit", service, transport=bridge(hr)
        ),
        eos_client=eos,
    )
    user = issue_mock_user_token(
        tenant_id="T100",
        user_id="operator",
        audience="nex-ae-api",
        scopes=(
            "workspace:use",
            *(
                scopes
                if scopes is not None
                else (
                    *set(HR_SETUP_ACTIONS.values()),
                    HR_CATALOG_SCOPE,
                    HR_DAY_RECONCILE_SCOPE,
                )
            ),
        ),
    ).access_token
    owner.calls.clear()
    return SimpleNamespace(
        api=TestClient(app),
        headers={"Authorization": "Bearer " + user},
        commands=commands,
        owner=owner,
        payloads=payloads,
        eos=eos,
    )


@pytest.mark.parametrize("operation", list(SETUP_PATHS))
def test_public_setup_uses_session_actor_and_existing_hr_handler(operation):
    value = public_api()
    path = "/api/v1/hr" + SETUP_PATHS[operation]
    first = value.api.post(
        path,
        headers={
            **value.headers,
            "X-NeX-Subject-Id": "forged",
            "X-NeX-Tenant-Id": "other",
        },
        json=value.payloads[operation],
    )
    assert first.status_code == 200, first.text
    replay = value.api.post(path, headers=value.headers, json=value.payloads[operation])
    assert (
        replay.status_code == 200
        and replay.json()["entity_id"] == first.json()["entity_id"]
    )
    assert replay.json()["replayed"] and replay.headers["Cache-Control"] == "no-store"
    assert all(
        call["actor_subject_id"] == "operator" and call["tenant_id"] == "T100"
        for call in value.owner.calls
    )
    assert not value.eos.calls


@pytest.mark.parametrize("operation", list(SETUP_PATHS))
def test_setup_requires_explicit_scope_and_forbids_body_authority(operation):
    value = public_api(scopes=[])
    path = "/api/v1/hr" + SETUP_PATHS[operation]
    assert (
        value.api.post(
            path, headers=value.headers, json=value.payloads[operation]
        ).status_code
        == 403
    )
    assert not value.owner.calls
    value = public_api()
    assert (
        value.api.post(
            path,
            headers=value.headers,
            json={**value.payloads[operation], "authority_receipt": {}},
        ).status_code
        == 422
    )
    assert not value.owner.calls


def product_commands(value):
    company = value.payloads["HR.WORK_SCHEDULE.RELEASE"]["company_id"]
    publish = definition(company, {"approval_policy_id": str(uuid4())})
    return (
        ("/api/v1/hr/document-definitions", publish),
        (
            f"/api/v1/hr/document-definitions/{publish['definition_id']}:transition",
            {"company_id": company, "expected_version": 1, "target_state": "REVIEWED"},
        ),
        ("/api/v1/hr/attendance-days:reconcile", day_payload(company)),
    )


@pytest.mark.parametrize("index", [0, 1, 2])
def test_public_catalog_and_day_commands_use_eos_not_direct_hr(index):
    value = public_api()
    path, payload = product_commands(value)[index]
    response = value.api.post(path, headers=value.headers, json=payload)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    method, path, request = value.eos.calls[-1]
    assert method == "POST" and path.startswith("/internal/v1/hr/")
    assert request["tenant_id"] == "T100" and request["subject_id"] == "operator"
    model = (HrCatalogDefinition, HrCatalogTransition, HrDayReconcile)[index]
    assert (
        request["payload"] == model.model_validate(payload).model_dump(mode="json")
        and not value.owner.calls
    )


@pytest.mark.parametrize("index", [0, 1, 2])
def test_public_product_commands_require_scope_and_no_authority_injection(index):
    value = public_api(scopes=[])
    path, payload = product_commands(value)[index]
    assert value.api.post(path, headers=value.headers, json=payload).status_code == 403
    assert not value.eos.calls
    value = public_api()
    path, payload = product_commands(value)[index]
    assert (
        value.api.post(
            path, headers=value.headers, json={**payload, "tenant_id": "other"}
        ).status_code
        == 422
    )
    assert not value.eos.calls


@pytest.mark.parametrize(
    "field",
    [
        "tenant_id",
        "company_id",
        "actor_subject_id",
        "canonical_operation_id",
        "definition_id",
        "definition_digest",
        "template_digest",
        "handler_key",
        "document_type_code",
        "activation",
    ],
)
def test_catalog_reply_cannot_transplant_identity_or_unadmitted_handler(field):
    value = public_api()
    path, payload = product_commands(value)[0]
    value.eos.change = lambda body: {
        **body,
        field: {"version": "1", "state": "ACTIVE"}
        if field == "activation"
        else "invalid",
    }
    assert value.api.post(path, headers=value.headers, json=payload).status_code == 502


@pytest.mark.parametrize(
    "field",
    [
        "tenant_id",
        "company_id",
        "actor_subject_id",
        "operation_id",
        "employee_ref",
        "business_date",
        "revision",
        "replayed",
    ],
)
def test_day_reply_is_typed_and_selector_bound(field):
    value = public_api()
    path, payload = product_commands(value)[2]
    value.eos.change = lambda body: {**body, field: "invalid"}
    assert value.api.post(path, headers=value.headers, json=payload).status_code == 502


@pytest.mark.parametrize("status", [403, 409, 503])
def test_eos_denial_conflict_and_unavailable_remain_typed(status):
    value = public_api()
    path, payload = product_commands(value)[0]
    value.eos.error = ElectronicApprovalFacadeError(
        status, "owner.denied", "Denied or unavailable", status == 503
    )
    response = value.api.post(path, headers=value.headers, json=payload)
    assert response.status_code == status


def test_only_a_browser_user_can_invoke_public_setup():
    value = public_api()
    service = issue_mock_service_token(
        service_id="nex-eos", audience="nex-ae-api", scopes=("service:call",)
    ).access_token
    operation = "HR.WORK_CALENDAR.RELEASE"
    response = value.api.post(
        "/api/v1/hr" + SETUP_PATHS[operation],
        headers={"Authorization": "Bearer " + service},
        json=value.payloads[operation],
    )
    assert response.status_code == 403 and not value.owner.calls
