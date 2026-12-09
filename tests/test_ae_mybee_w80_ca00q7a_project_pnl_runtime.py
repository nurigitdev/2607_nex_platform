from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime
from decimal import Decimal

import pytest
import test_nex_eos_mybee_project_pnl as pnl_fixture
import test_ae_mybee_w70_cp_m1_e2e_fx_01a5_installed_runtime as runtime_fixture
from mybee_ax.integrations import (
    NexProjectPnlReconcileClient,
    ProjectPnlReconcileConsumerError,
)
from nex_ae_api import nsl_eos_project_pnl_reconcile as adapter_module
from nex_ae_api import mybee_m1_skill_runtime as skill_runtime_module
from nex_ae_api import m1_installed_skill_runtime as installed_runtime_module
from nex_ae_api.m1_installed_skill_runtime import M1InstalledSkillRuntime
from nex_ae_api.mybee_m1_skill_runtime import build_mybee_m1_verified_skill_catalog
from nex_ae_api.nsl_eos_project_pnl_reconcile import (
    EosProjectPnlReconcileAdapterError,
    HttpEosProjectPnlReconcileAdapter,
)
from nex_ae_api.service_auth import AeOutboundServiceTokenError
from nex_ae_api.product_runtime_profile import load_verified_product_runtime_config
from nex_ae_api.step_executors import LocalSkillExecutorDependencies
from nex_eos.project_pnl import build_project_pnl_records
from nex_ae_api.multi_step_engine import StepExecutionContext

TENANT = pnl_fixture.TENANT
PROJECT_CODE = "W601D260001"
SUBJECT = "employee-pnl-reader"
COMPONENT_FIELDS = {
    "line_no",
    "classification",
    "rollup_class",
    "source_kind",
    "account_id",
    "work_code",
    "functional_amount",
    "confirmed",
    "source_ref",
    "source_hash",
    "data_classification",
    "component_hash",
}


def _response() -> dict:
    projection, components = build_project_pnl_records(
        pnl_fixture._draft(), pnl_fixture._components()
    )
    projection.pop("created_at")
    projection = _json_value(
        {
            "schema_version": "eos_project_pnl_projection.v1",
            **projection,
            "components": [
                {key: value for key, value in item.items() if key in COMPONENT_FIELDS}
                for item in components
            ],
        }
    )
    return {
        "schema_version": "eos_project_pnl_reconcile.v1",
        "operation": "FINANCE.PROJECT_PNL.RECONCILE",
        "disposition": "CREATED",
        "tenant_id": TENANT,
        "company_id": pnl_fixture.COMPANY_ID,
        "project_id": pnl_fixture.PROJECT_ID,
        "project_code": PROJECT_CODE,
        "accounting_period": {
            "period_id": pnl_fixture.PERIOD_ID,
            "fiscal_year": 2026,
            "period_no": 11,
        },
        "direct_source_pools": [
            {
                "pool_id": "61000000-0000-4000-8000-000000000001",
                "journal_id": "61000000-0000-4000-8000-000000000002",
                "journal_line_no": 1,
                "source_kind": "OTHER",
                "source_hash": "sha256:" + "8" * 64,
                "disposition": "CREATED",
            }
        ],
        "projection": projection,
    }


def _json_value(value):
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if isinstance(value, Decimal):
        return format(value, ".4f")
    if isinstance(value, datetime):
        return value.isoformat()
    return value


class _Transport:
    def __init__(self, response=None) -> None:
        self.response = response or _response()
        self.requests = []

    def send(self, request):
        self.requests.append(request)
        return self.response


def test_strict_client_builds_canonical_request_and_admits_projection() -> None:
    transport = _Transport()
    result = NexProjectPnlReconcileClient(transport).reconcile(
        tenant_id=TENANT,
        project_code=PROJECT_CODE,
        fiscal_year=2026,
        period_no=11,
        subject_id=SUBJECT,
        correlation_id="w80-ca00q7a-client",
    )

    request = transport.requests[0]
    assert request.method == "POST"
    assert request.path == (
        "/internal/v2/finance/projects/by-code/W601D260001/pnl/2026/11:reconcile"
    )
    assert request.tenant_id == TENANT
    assert request.subject_id == SUBJECT
    assert result["projection"]["posted_operating_result"] == "600.0000"
    assert result["result_hash"].startswith("sha256:")


@pytest.mark.parametrize(
    ("mutate", "field"),
    (
        (lambda value: value.update(tenant_id="OTHER"), "tenant_id"),
        (lambda value: value.update(operation="FINANCE.PROJECT_PNL.GET"), "operation"),
        (lambda value: value.update(extra="drift"), "response"),
        (
            lambda value: value["accounting_period"].update(period_no=12),
            "accounting_period",
        ),
        (
            lambda value: value["direct_source_pools"][0].update(
                source_hash="not-a-hash"
            ),
            "source_hash",
        ),
    ),
)
def test_strict_client_rejects_contract_and_scope_drift(mutate, field) -> None:
    response = deepcopy(_response())
    mutate(response)

    with pytest.raises(ProjectPnlReconcileConsumerError) as raised:
        NexProjectPnlReconcileClient(_Transport(response)).reconcile(
            tenant_id=TENANT,
            project_code=PROJECT_CODE,
            fiscal_year=2026,
            period_no=11,
            subject_id=SUBJECT,
            correlation_id="w80-ca00q7a-drift",
        )

    assert raised.value.error_code == "EOS_PROJECT_PNL_RECONCILE_CONTRACT_DRIFT"
    assert field in raised.value.detail
    assert raised.value.retryable is True


def test_nsl_adapter_passes_actual_principal_and_returns_bounded_json(monkeypatch) -> None:
    calls = []

    class _Client:
        def __init__(self, _transport) -> None:
            pass

        def reconcile(self, **values):
            calls.append(values)
            return {**_response(), "result_hash": "sha256:" + "9" * 64}

    monkeypatch.setattr(adapter_module, "NexProjectPnlReconcileClient", _Client)
    monkeypatch.setattr(
        adapter_module,
        "resolve_ae_outbound_service_token",
        lambda *_args, **_kwargs: "resolved-token",
    )
    result = HttpEosProjectPnlReconcileAdapter(
        base_url="https://eos.example"
    )(
        {
            "tenant_id": TENANT,
            "requester_subject_id": SUBJECT,
            "project_code": PROJECT_CODE,
            "fiscal_year": 2026,
            "period_no": 11,
        }
    )

    assert calls == [
        {
            "tenant_id": TENANT,
            "project_code": PROJECT_CODE,
            "fiscal_year": 2026,
            "period_no": 11,
            "subject_id": SUBJECT,
            "correlation_id": f"project-pnl:{TENANT}:{PROJECT_CODE}:2026:11",
        }
    ]
    assert json.loads(result["project_pnl_result_json"])["tenant_id"] == TENANT
    assert result["result_hash"] == "sha256:" + "9" * 64


def test_nsl_adapter_fails_closed_for_shape_auth_and_provider(monkeypatch) -> None:
    adapter = HttpEosProjectPnlReconcileAdapter(
        base_url="https://eos.example", service_token="token"
    )
    with pytest.raises(EosProjectPnlReconcileAdapterError) as malformed:
        adapter({"tenant_id": TENANT})
    assert malformed.value.error_code == "ae.nsl_eos_project_pnl.arguments_invalid"

    monkeypatch.setattr(
        adapter_module,
        "resolve_ae_outbound_service_token",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AeOutboundServiceTokenError(
                "ae.outbound_service_token_missing", "token unavailable"
            )
        ),
    )
    arguments = {
        "tenant_id": TENANT,
        "requester_subject_id": SUBJECT,
        "project_code": PROJECT_CODE,
        "fiscal_year": 2026,
        "period_no": 11,
    }
    with pytest.raises(EosProjectPnlReconcileAdapterError) as auth:
        adapter(arguments)
    assert auth.value.error_code == "ae.nsl_eos_project_pnl.service_token_unavailable"

    class _RejectedClient:
        def __init__(self, _transport) -> None:
            pass

        def reconcile(self, **_values):
            raise ProjectPnlReconcileConsumerError(
                "EOS_PROJECT_PNL_RECONCILE_UNAVAILABLE",
                "private provider detail",
                status_code=503,
                retryable=True,
            )

    monkeypatch.setattr(
        adapter_module, "resolve_ae_outbound_service_token", lambda *_a, **_k: "token"
    )
    monkeypatch.setattr(
        adapter_module, "NexProjectPnlReconcileClient", _RejectedClient
    )
    with pytest.raises(EosProjectPnlReconcileAdapterError) as rejected:
        adapter(arguments)
    assert rejected.value.error_code == "ae.nsl_eos_project_pnl.rejected"
    assert rejected.value.retryable is True
    assert "private provider detail" not in rejected.value.detail


def test_installed_signed_skill_executes_exact_typed_inputs(monkeypatch, tmp_path) -> None:
    root = runtime_fixture.ROOT
    environment = {
        **runtime_fixture._environment(),
        "NEX_AE_M1_SIGNED_SKILL_LOCK": str(
            root / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v5.json"
        ),
        "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(
            root
            / "deployment/environments/ae-product-capability-registry.mybee-m1.v6.json"
        ),
        "NEX_AE_PRODUCT_TOOL_CATALOG_PATH": str(
            root / "domains/mybee/skills/m1_checkpoint/tool_catalog.v3.json"
        ),
        "NEX_AE_NSL_STATE_ROOT": str(tmp_path),
    }
    runtime = M1InstalledSkillRuntime(
        runtime_fixture._sessions(),
        catalog=build_mybee_m1_verified_skill_catalog(environment),
        config=load_verified_product_runtime_config(environment),
    )
    selection = runtime._catalog.select("FINANCE.PROJECT_PNL.RECONCILE")
    input_values = {
        "tenant_id": runtime_fixture.TENANT,
        "requester_subject_id": "employee-pnl-reader",
        "project_code": "V101D260001",
        "fiscal_year": 2026,
        "period_no": 11,
    }
    context = StepExecutionContext(
        job={"tenant_id": runtime_fixture.TENANT},
        attempt={"attempt_no": 1},
        step={
            "agent_execution_id": runtime_fixture.EXECUTION_ID,
            "executable_step_id": runtime_fixture.STEP_ID,
            "required_capability": "FINANCE.PROJECT_PNL.RECONCILE",
            "output_contract_ref": selection.release_skill.output_contract_ref,
            "skill_binding": {
                "skill_id": selection.release_skill.skill_id,
                "exact_skill_version": selection.release_skill.skill_version,
                "skill_semantic_hash": selection.release_skill.semantic_hash,
                "trust_policy_id": selection.release_skill.trust_policy_id,
            },
            "compiled_input_bindings": [
                {
                    "target_name": name,
                    "binding_type": "LITERAL",
                    "value": value,
                }
                for name, value in input_values.items()
            ],
        },
        dependency_results=(),
        existing_result=None,
    )
    monkeypatch.setattr(
        installed_runtime_module,
        "_execution_context",
        lambda *_args, **_values: {
            "context_ref": "AE:AGENT_CONTEXT:pnl:1",
            "context_hash": "sha256:" + "a" * 64,
            "principal_id": "employee-pnl-reader",
            "agent_id": "66666666-6666-4666-8666-666666666666",
            "project_id": "11111111-1111-4111-8111-111111111114",
            "correlation_id": "w80-ca00q7a-runtime",
            "work_intent": {"intent_label": "FINANCE.PROJECT_PNL.RECONCILE"},
        },
    )
    runtime._oa = type(
        "Authority",
        (),
        {
            "effective_authorization": staticmethod(
                lambda **_values: {
                    "roles": ["project_member"],
                    "scopes": ["finance:report:read"],
                    "org_scope_refs": [],
                    "revision_hash": "sha256:" + "b" * 64,
                }
            )
        },
    )()
    calls = []

    def handler(arguments):
        calls.append(dict(arguments))
        response = _response()
        return {
            "project_pnl_result_json": json.dumps(
                response,
                sort_keys=True,
            ),
            "result_hash": "sha256:" + "c" * 64,
        }

    monkeypatch.setattr(
        skill_runtime_module,
        "HttpEosProjectPnlReconcileAdapter",
        lambda **_values: handler,
    )
    bindings = runtime_fixture._Bindings()
    result = runtime.initial(
        context,
        LocalSkillExecutorDependencies(
            artifact_gateway=runtime_fixture._Gateway(),
            binding_repository=bindings,
            request_builder=lambda **_values: {},
            backend=runtime,
            result_mapper=lambda value: value,
        ),
    )

    assert result.state == "SUCCEEDED"
    assert calls == [input_values]
    assert result.result_payload["result_hash"] == "sha256:" + "c" * 64
    assert result.result_payload["business_summary"]["summary"] == {
        "outcome": "RECONCILED_AND_VERIFIED",
        "project_code": PROJECT_CODE,
        "fiscal_year": 2026,
        "period_no": 11,
        "functional_currency": "KRW",
        "posted_revenue": "1000.0000",
        "posted_direct_cost": "100.0000",
        "posted_allocated_cost": "300.0000",
        "posted_operating_result": "600.0000",
        "reconciliation_status": "VERIFIED",
        "freshness_status": "CURRENT",
        "projection_version": 1,
        "projection_hash": _response()["projection"]["projection_hash"],
        "direct_source_pool_count": 1,
    }
    assert bindings.states == ["REQUEST_BOUND", "RUNNING", "SUCCEEDED"]
