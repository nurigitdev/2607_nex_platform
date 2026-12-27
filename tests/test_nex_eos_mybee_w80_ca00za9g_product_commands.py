"""Real owner repositories with unit authority/transport, not installed proof."""

import json
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos import EOS_METADATA
from nex_eos.approval_policies import (
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    EosApprovalPolicyError,
    SqlAlchemyEosApprovalPolicyRepository,
)
from nex_eos.electronic_approval_catalog import (
    EosElectronicApprovalCatalogError,
    SqlAlchemyEosElectronicApprovalCatalogRepository,
)
from nex_eos.hr_product_api import register_hr_product_routes
from nex_eos.hr_product_commands import EosHrProductCommands, HrProductCommandError
from nex_eos.hr_workforce_authority import HrWorkforceAuthorityError
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_setup_contracts import HR_CATALOG_SCOPE, HR_DAY_RECONCILE_SCOPE
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from test_nex_hr_mybee_w80_ca00za9g_setup_commands import NOW


@pytest.mark.parametrize(
    "failure,status",
    [
        ("missing", 503),
        ("caller", 403),
        ("unauthenticated", 401),
        ("storage", 503),
        ("value", 422),
        ("catalog", 409),
        ("policy", 409),
    ],
)
def test_product_command_api_rejects_missing_authority_and_dependency_failures(
    product, failure, status
):
    service, _, company, policy = product
    app = FastAPI()
    register_hr_product_routes(app)
    if failure != "missing":
        app.state.eos_hr_product_commands = service
    if failure in {"storage", "value", "catalog", "policy"}:

        def failed(**kwargs):
            raise {
                "storage": SQLAlchemyError("private connection detail"),
                "value": ValueError("private malformed storage"),
                "catalog": EosElectronicApprovalCatalogError(
                    "UNIT_CATALOG_CONFLICT", "catalog conflict", status_code=409
                ),
                "policy": EosApprovalPolicyError(
                    "UNIT_POLICY_CONFLICT", "policy conflict", status_code=409
                ),
            }[failure]

        service.publish = failed
    token = issue_mock_service_token(
        service_id="nex-wc" if failure == "caller" else "nex-ae-api",
        audience="nex-eos",
        scopes=("service:call", HR_CATALOG_SCOPE),
    ).access_token
    headers = {
        "Authorization": "Bearer "
        + ("invalid" if failure == "unauthenticated" else token),
        "X-NeX-Tenant-Id": "T100",
        "X-NeX-Subject-Id": "admin",
    }
    response = TestClient(app).post(
        "/internal/v1/hr/document-definitions",
        headers=headers,
        json=definition(company, policy),
    )
    assert response.status_code == status, response.text
    assert "private" not in response.text


@pytest.fixture
def product():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    EOS_METADATA.create_all(engine)
    sessions = sessionmaker(bind=engine)
    catalog = SqlAlchemyEosElectronicApprovalCatalogRepository(sessions)
    policies = SqlAlchemyEosApprovalPolicyRepository(sessions)
    policy = policies.register_policy(
        ApprovalPolicyInput(
            tenant_id="T100",
            approval_policy_id=str(uuid4()),
            policy_key="HR_POLICY",
            name="HR policy",
            approval_domain="BUSINESS_FORMAL",
            effective_from=NOW - timedelta(days=10),
            stages=(ApprovalPolicyStageInput(position_type="TEAM_LEAD"),),
        )
    )
    company = str(uuid4())
    authority = SimpleNamespace(denied=False, calls=[])

    def resolve(**kwargs):
        authority.calls.append(kwargs)
        if authority.denied:
            raise HrWorkforceAuthorityError("HR_CURRENT_SCOPE_DENIED", "denied", 403)
        return {"company_id": company}

    authority.resolve_context = authority.resolve_workforce = resolve
    service = EosHrProductCommands(
        authority,
        catalog,
        policies,
        "https://hr.unit",
        "unit-service-token",
        clock=lambda: NOW,
    )
    yield service, authority, company, policy
    engine.dispose()


def definition(company, policy, operation="HR.LEAVE.REQUEST"):
    fields = (
        {
            "leave_class": "SELECT",
            "leave_dates": "DATE_RANGE",
            "quantity_minutes": "NUMBER",
        }
        if operation == "HR.LEAVE.REQUEST"
        else {"policy_id": "TEXT", "effective_from": "DATE"}
        if operation == "HR.FLEXIBLE_SCHEDULE.REQUEST"
        else {
            "exception_kind": "SELECT",
            "effective_from": "TEXT",
            "effective_until": "TEXT",
            "recognized_minutes": "NUMBER",
        }
    )
    return {
        "company_id": company,
        "definition_id": str(uuid4()),
        "document_type_code": operation,
        "catalog_version": "unit-input-v1",
        "definition_version": 2,
        "approval_policy_ref": policy["approval_policy_id"],
        "template_definition": {
            "template_kind": "FIELD_LIST",
            "title": {"default": "HR document", "editable": True, "required": True},
            "fields": [
                {
                    "key": key,
                    "label": key,
                    "control": control,
                    "required": True,
                    **({"options": ["ANNUAL_LEAVE"]} if control == "SELECT" else {}),
                }
                for key, control in fields.items()
            ],
        },
    }


def publish(service, payload):
    return service.publish(tenant_id="T100", actor_subject_id="admin", payload=payload)


def transition(service, company, value, target, **kwargs):
    payload = {
        "company_id": company,
        "expected_version": value["activation"]["version"],
        "target_state": target,
        **kwargs,
    }
    return service.transition(
        value["definition_id"],
        tenant_id="T100",
        actor_subject_id="admin",
        payload=payload,
    ), payload


@pytest.mark.parametrize(
    "operation",
    [
        "HR.LEAVE.REQUEST",
        "HR.FLEXIBLE_SCHEDULE.REQUEST",
        "HR.DIRECT_ATTENDANCE.REQUEST",
        "HR.ATTENDANCE.ADJUST",
    ],
)
def test_catalog_publication_activation_and_exact_replay_use_existing_store(
    product, operation
):
    service, owner, company, policy = product
    payload = definition(company, policy, operation)
    value = publish(service, payload)
    assert value["definition_digest"] == publish(service, payload)["definition_digest"]
    assert value["handler_key"] == "nex_hr.approval_effect.v2"
    assert (
        value["oa_action"] == "hr:document:submit"
        and value["activation"]["state"] == "DESIGN_CANDIDATE"
    )
    for state in ("REVIEWED", "ADMITTED_INACTIVE", "ACTIVE", "RETIRED"):
        dates = (
            {"effective_from": (NOW - timedelta(days=1)).isoformat()}
            if state in {"ACTIVE", "RETIRED"}
            else {}
        )
        if state == "RETIRED":
            dates["effective_until"] = (NOW + timedelta(days=1)).isoformat()
        value, command = transition(service, company, value, state, **dates)
        replay = service.transition(
            value["definition_id"],
            tenant_id="T100",
            actor_subject_id="admin",
            payload=command,
        )
        assert replay["replayed"] and replay["activation"] == value["activation"]
    owner.denied = True
    with pytest.raises(HrWorkforceAuthorityError):
        service.transition(
            value["definition_id"],
            tenant_id="T100",
            actor_subject_id="admin",
            payload=command,
        )
    assert len(service.catalog.list_definitions(tenant_id="T100")) == 1


@pytest.mark.parametrize(
    "mutation", ["company", "policy", "template", "handler", "authority", "operation"]
)
def test_invalid_catalog_input_has_no_definition_mutation(product, mutation):
    service, _, company, policy = product
    payload = definition(company, policy)
    payload.update(
        {
            "company": {"company_id": str(uuid4())},
            "policy": {"approval_policy_ref": str(uuid4())},
            "template": {"template_definition": {"title": "bad", "fields": []}},
            "handler": {"handler_key": "forged"},
            "authority": {"actor_subject_id": "other"},
            "operation": {"document_type_code": "HR.PAYROLL.WRITE"},
        }[mutation]
    )
    with pytest.raises((ValueError, EosElectronicApprovalCatalogError)):
        publish(service, payload)
    assert not service.catalog.list_definitions(tenant_id="T100")


def test_transition_rejects_missing_scope_invalid_cas_and_other_tenant(product):
    service, _, company, policy = product
    value = publish(service, definition(company, policy))
    command = {
        "company_id": company,
        "expected_version": 999,
        "target_state": "REVIEWED",
    }
    with pytest.raises(EosElectronicApprovalCatalogError):
        service.transition(
            value["definition_id"],
            tenant_id="T100",
            actor_subject_id="admin",
            payload=command,
        )
    with pytest.raises(HrProductCommandError):
        service.transition(
            str(uuid4()), tenant_id="T100", actor_subject_id="admin", payload=command
        )
    with pytest.raises(HrProductCommandError):
        service.transition(
            value["definition_id"],
            tenant_id="T200",
            actor_subject_id="admin",
            payload=command,
        )


def day_payload(company):
    return {
        "operation_id": str(uuid4()),
        "company_id": company,
        "employee_ref": "employee",
        "business_date": "2026-12-24",
    }


def day_response(command, **changes):
    return {
        "tenant_id": "T100",
        **command,
        "day_revision_id": str(uuid4()),
        "revision": 1,
        "evidence_set_hash": "sha256:" + "e" * 64,
        "semantic_hash": "sha256:" + "f" * 64,
        "replayed": False,
        **changes,
    }


def test_eos_day_command_preserves_signed_caller_and_request_binding(product):
    service, owner, company, _ = product
    command = day_payload(company)
    reply = day_response(command)
    calls = []

    def send(request):
        calls.append(request)
        return httpx.Response(200, json=reply)

    service.transport = httpx.MockTransport(send)
    result = service.reconcile(
        tenant_id="T100", actor_subject_id="admin", payload=command
    )
    assert result["day_revision_id"] == reply["day_revision_id"]
    assert owner.calls[-1]["query"].action == HR_DAY_RECONCILE_SCOPE
    assert calls[0].headers["X-NeX-Subject-Id"] == "admin"
    assert calls[0].headers["Authorization"] == "Bearer unit-service-token"
    assert json.loads(calls[0].content) == command and "unit-service-token" not in repr(
        service
    )


@pytest.mark.parametrize(
    "kind",
    [
        "network",
        "json",
        "list",
        "tenant",
        "company",
        "employee",
        "date",
        "403",
        "503",
        "500",
        "token",
        "missing_revision",
        "invalid_revision",
    ],
)
def test_day_transport_failures_do_not_claim_a_reconciled_day(product, kind):
    service, _, company, _ = product
    command = day_payload(company)

    def send(request):
        if kind == "network":
            raise httpx.ConnectError("private address")
        if kind == "json":
            return httpx.Response(200, content=b"not-json")
        if kind == "list":
            return httpx.Response(200, json=[])
        body = day_response(command)
        if kind == "missing_revision":
            del body["revision"]
        if kind == "invalid_revision":
            body["revision"] = "invalid"
        for selector, field in (
            ("tenant", "tenant_id"),
            ("company", "company_id"),
            ("employee", "employee_ref"),
            ("date", "business_date"),
        ):
            if kind == selector:
                body[field] = "other"
        return httpx.Response(int(kind) if kind.isdigit() else 200, json=body)

    service.transport = httpx.MockTransport(send)
    if kind == "token":
        service.service_token = ""
    with pytest.raises(HrProductCommandError) as error:
        service.reconcile(tenant_id="T100", actor_subject_id="admin", payload=command)
    assert error.value.status_code in {403, 502, 503} and "private" not in str(
        error.value
    )


def test_eos_routes_require_bounded_service_scope_and_fresh_human_authority(product):
    service, owner, company, policy = product
    app = FastAPI()
    register_hr_product_routes(app)
    app.state.eos_hr_product_commands = service
    api = TestClient(app)
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-eos",
        scopes=("service:call", HR_CATALOG_SCOPE),
    ).access_token
    headers = {
        "Authorization": "Bearer " + token,
        "X-NeX-Tenant-Id": "T100",
        "X-NeX-Subject-Id": "admin",
    }
    payload = definition(company, policy)
    result = api.post(
        "/internal/v1/hr/document-definitions", headers=headers, json=payload
    )
    assert result.status_code == 200, result.text
    value = result.json()
    result = api.post(
        f"/internal/v1/hr/document-definitions/{value['definition_id']}:transition",
        headers=headers,
        json={"company_id": company, "expected_version": 1, "target_state": "REVIEWED"},
    )
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    owner.denied = True
    assert (
        api.post(
            "/internal/v1/hr/document-definitions", headers=headers, json=payload
        ).status_code
        == 403
    )
