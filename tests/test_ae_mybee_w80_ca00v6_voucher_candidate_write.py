from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from jsonschema import Draft202012Validator
from mybee_ax.integrations import load_m1_signed_skill_release
from nex_ae_api import m1_installed_skill_runtime as installed_runtime
from nex_ae_api import nsl_eos_voucher_candidate_create as candidate_write
from nex_ae_api import product_runtime_profile
from nex_ae_api.mybee_m1_skill_runtime import (
    build_mybee_m1_runtime_admission,
    build_mybee_m1_verified_skill_catalog,
)
from nex_ae_api.nsl_eos_voucher_candidate_create import (
    EosVoucherCandidateCreateError,
    HttpEosVoucherCandidateCreateAdapter,
)
from nex_ae_api.product_skill_catalog import ProductOperationAdapterContext
from nex_runtime.semantic_hashes import (
    nsl_write_payload_hash_ref,
    semantic_sha256_hash_ref,
)

ROOT = Path(__file__).resolve().parents[1]
SIGNED_RELEASE = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v8.json"
REGISTRY = ROOT / "deployment/environments/ae-product-capability-registry.mybee-m1.v9.json"
ADMISSION = ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v9.json"
ACTIVATION = ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v9.json"
ROLLBACK = ROOT / "deployment/locks/ae-mybee-w80-ca00v6-write-wave-rollback.v1.json"
CAPABILITY = "FINANCE.VOUCHER_CANDIDATE.CREATE_V2"


def _environment() -> dict[str, str]:
    return {
        "NEX_AE_M1_SIGNED_SKILL_LOCK": str(SIGNED_RELEASE),
        "NEX_AE_M1_REPOSITORY_ROOT": str(ROOT),
        "NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH": str(REGISTRY),
    }


def _command(*, spend_bound: bool = False) -> dict:
    business = {
        "schema_version": (
            "eos_voucher_candidate_create.v3"
            if spend_bound
            else "eos_voucher_candidate_create.v2"
        ),
        "tenant_id": "VO00",
        "company_id": "74000000-0000-4000-8000-000000000001",
        "preparer_subject_id": "employee-001",
        "project_ref": {
            "type": "eos.project",
            "id": "74000000-0000-4000-8000-000000000002",
            "code": "VO00D260001",
        },
        "business_approval": {
            "envelope_id": "74000000-0000-4000-8000-000000000003",
            "approved_document_id": "proposal-001",
            "document_revision": 1,
            "approved_document_hash": "sha256:" + "1" * 64,
            "attachment_manifest_hash": "sha256:" + "2" * 64,
        },
        "candidate": {
            "source_kind": "EXPENSE",
            "source_record_ref": "expense-001",
            "business_work_code": "FL0004009",
            "transaction_currency": "KRW",
            "recognition_date": "2026-12-15",
            "lines": [
                {
                    "line_no": 1,
                    "account_ref": {
                        "type": "eos.account",
                        "id": "74000000-0000-4000-8000-000000000004",
                    },
                    "debit_original": "10000.0000",
                    "credit_original": "0.0000",
                    "source_record_line_ref": "expense-001:1",
                    "description": "meal",
                    "evidence_hash": "sha256:" + "3" * 64,
                },
                {
                    "line_no": 2,
                    "account_ref": {
                        "type": "eos.account",
                        "id": "74000000-0000-4000-8000-000000000005",
                    },
                    "debit_original": "0.0000",
                    "credit_original": "10000.0000",
                    "source_record_line_ref": "expense-001:2",
                    "description": "cash",
                    "evidence_hash": "sha256:" + "3" * 64,
                },
            ],
        },
    }
    if spend_bound:
        business["spend_execution"] = {
            "type": "eos.spend_execution",
            "id": "74000000-0000-4000-8000-000000000006",
            "hash": "sha256:" + "4" * 64,
            "bound_amount": "10000.0000",
            "evidence_set_hash": "sha256:" + "5" * 64,
        }
    return {
        **business,
        "business_operation_id": "74000000-0000-4000-8000-000000000007",
        "idempotency_key": "voucher-candidate:expense-001:v1",
        "payload_hash": nsl_write_payload_hash_ref(business),
        "trace": {
            "trace_id": "trace-001",
            "correlation_id": "correlation-001",
            "causation_id": "causation-001",
        },
    }


def _receipt(command: dict, *, replay: bool = False) -> dict:
    spend_bound = command["schema_version"].endswith(".v3")
    result = {
        "schema_version": (
            "eos_voucher_candidate_create_result.v3"
            if spend_bound
            else "eos_voucher_candidate_create_result.v2"
        ),
        "tenant_id": command["tenant_id"],
        "business_operation_id": command["business_operation_id"],
        "idempotency_key": command["idempotency_key"],
        "payload_hash": command["payload_hash"],
        "commit_state": "COMMITTED",
        "idempotency_disposition": "REPLAYED" if replay else "CREATED",
        "candidate_ref": {
            "type": "eos.voucher_candidate",
            "id": "74000000-0000-4000-8000-000000000008",
            **({"number": "VO00-V-2026-0001"} if spend_bound else {}),
        },
        "revision_ref": {
            "type": "eos.voucher_candidate_revision",
            "id": "74000000-0000-4000-8000-000000000009",
            "revision_no": 1,
            "hash": "sha256:" + "6" * 64,
        },
        "project_ref": command["project_ref"],
        "document_envelope_id": command["business_approval"]["envelope_id"],
        "committed_at": "2026-12-15T18:00:00Z",
        "outbox_event_ref": {
            "type": "eos.outbox_event",
            "id": "74000000-0000-4000-8000-000000000010",
        },
    }
    if spend_bound:
        result["spend_execution_ref"] = command["spend_execution"]
    return result


def _rehash(command: dict) -> dict:
    business = {
        key: item
        for key, item in command.items()
        if key not in {"business_operation_id", "idempotency_key", "payload_hash", "trace"}
    }
    command["payload_hash"] = nsl_write_payload_hash_ref(business)
    return command


def _projection(command: dict, receipt: dict) -> dict:
    return {
        "tenant_id": command["tenant_id"],
        "candidate_id": receipt["candidate_ref"]["id"],
        "company_id": command["company_id"],
        "project_id": command["project_ref"]["id"],
        "project_code": command["project_ref"]["code"],
        "preparer_subject_id": command["preparer_subject_id"],
        "document_envelope_id": command["business_approval"]["envelope_id"],
        "created_business_operation_id": command["business_operation_id"],
        "version": 1,
        "state": "DRAFT",
        "revision": {
            "revision_id": receipt["revision_ref"]["id"],
            "revision_no": 1,
            "candidate_hash": receipt["revision_ref"]["hash"],
        },
    }


def test_signed_release_and_runtime_activate_exact_first_write() -> None:
    release = load_m1_signed_skill_release(SIGNED_RELEASE, repository_root=ROOT)
    admission = json.loads(ADMISSION.read_text(encoding="utf-8"))
    activation = json.loads(ACTIVATION.read_text(encoding="utf-8"))
    rollback = json.loads(ROLLBACK.read_text(encoding="utf-8"))

    assert len(release.skills) == 11
    skill = release.skill_for_capability(CAPABILITY)
    assert skill.operation_semantics == "WRITE"
    assert skill.oa_action == "finance:voucher-candidate:create"
    assert build_mybee_m1_runtime_admission(_environment()) == admission
    assert activation["runtime_admission_hash"] == admission["content_hash"]
    assert rollback["removed_capabilities"] == [CAPABILITY]
    assert admission["remote_provider_required"] is False
    assert admission["database_migration_required"] is False


def test_verified_catalog_builds_exact_voucher_candidate_owner_adapter() -> None:
    selection = build_mybee_m1_verified_skill_catalog(_environment()).select(CAPABILITY)
    adapters = selection.build_adapters(
        ProductOperationAdapterContext(
            environ={
                "NEX_EOS_BASE_URL": "https://eos.test",
                "NEX_AE_TO_EOS_SERVICE_TOKEN": "service-token",
            }
        )
    )
    assert set(adapters.tool_handlers) == {CAPABILITY}
    assert isinstance(
        adapters.tool_handlers[CAPABILITY], HttpEosVoucherCandidateCreateAdapter
    )


def test_installed_runtime_executes_owner_write_and_records_lineage(monkeypatch) -> None:
    command = _command()
    receipt = _receipt(command)
    verification = {
        "candidate_id": receipt["candidate_ref"]["id"],
        "candidate_version": 1,
        "revision_id": receipt["revision_ref"]["id"],
        "revision_no": 1,
        "candidate_hash": receipt["revision_ref"]["hash"],
        "state": "DRAFT",
    }
    envelope = {
        "schema_version": "ae_eos_voucher_candidate_create_execution.v1",
        "operation": CAPABILITY,
        "tenant_id": "VO00",
        "business_operation_id": command["business_operation_id"],
        "payload_hash": command["payload_hash"],
        "commit_state": "COMMITTED",
        "reconciliation": "INITIAL_RESPONSE",
        "receipt": receipt,
        "verification": verification,
    }
    payload = {
        "voucher_candidate_result_json": json.dumps(envelope),
        "result_hash": candidate_write.semantic_sha256_hash_ref(envelope),
    }
    selection = SimpleNamespace(
        release_skill=SimpleNamespace(
            skill_id="MYBEE.D04.VOUCHER_CANDIDATE_CREATE",
            skill_version="1.0.0",
            semantic_hash="sha256:" + "a" * 64,
            trust_policy_id="policy:test",
        ),
        verified_skill=SimpleNamespace(
            skill=SimpleNamespace(
                required_tools=(
                    SimpleNamespace(required_scope="finance:voucher-candidate:create"),
                )
            )
        ),
        capability=SimpleNamespace(
            capability={
                "local_skill_binding": {
                    "runtime_contract_ref": "contract://test/write"
                }
            }
        ),
        build_adapters=lambda _context: SimpleNamespace(
            tool_handlers={CAPABILITY: lambda _inputs: payload}
        ),
    )
    runtime = object.__new__(installed_runtime.M1InstalledSkillRuntime)
    runtime._sessions = object()
    runtime._oa = SimpleNamespace(
        effective_authorization=lambda **_kwargs: {
            "scopes": ["finance:voucher-candidate:create"],
            "roles": [],
            "revision_hash": "sha256:" + "b" * 64,
            "org_scope_refs": [],
        }
    )
    runtime._config = SimpleNamespace(
        eos_base_url="https://eos.test", ae_to_eos_service_token="token"
    )
    runtime._catalog = SimpleNamespace(release_hash="sha256:" + "c" * 64)
    monkeypatch.setattr(
        installed_runtime,
        "_execution_context",
        lambda *_args, **_kwargs: {
            "context_ref": "AE:AGENT_CONTEXT:ctx:1",
            "context_hash": "sha256:" + "d" * 64,
            "principal_id": "employee-001",
            "agent_id": "ia-001",
            "project_id": command["project_ref"]["id"],
            "correlation_id": "correlation-001",
            "work_intent": {},
        },
    )
    monkeypatch.setattr(
        installed_runtime,
        "principal_document",
        lambda **_kwargs: {"roles": [], "scopes": []},
    )
    monkeypatch.setattr(installed_runtime, "_context_projection", lambda **_kwargs: {})
    binding_calls: list[tuple[str, dict]] = []
    repository = SimpleNamespace(
        bind_request=lambda **_kwargs: {
            "binding": {
                "nsl_execution_id": "74000000-0000-4000-8000-000000000011"
            }
        },
        mark_invocation_started=lambda **kwargs: binding_calls.append(("start", kwargs)),
        mark_result_terminal=lambda **kwargs: binding_calls.append(("terminal", kwargs)),
    )
    dependencies = SimpleNamespace(
        artifact_gateway=SimpleNamespace(
            resolve_verified=lambda **_kwargs: {"artifact_ref": "artifact:test"}
        ),
        binding_repository=repository,
    )
    context = SimpleNamespace(
        job={"tenant_id": "VO00"},
        step={
            "agent_execution_id": "74000000-0000-4000-8000-000000000012",
            "executable_step_id": "74000000-0000-4000-8000-000000000013",
            "output_contract_ref": "contract://test/result",
            "compiled_input_bindings": [
                {
                    "target_name": "voucher_candidate_command_json",
                    "binding_type": "LITERAL",
                    "value": json.dumps(command),
                }
            ],
        },
        dependency_results=(),
    )

    outcome = runtime._execute_voucher_candidate_create(
        context, dependencies, selection
    )

    assert outcome.state == "SUCCEEDED"
    assert outcome.business_operation_id == command["business_operation_id"]
    assert outcome.external_refs[0].endswith(verification["candidate_id"])
    assert [name for name, _ in binding_calls] == ["start", "terminal"]


@pytest.mark.parametrize(
    ("case", "expected_detail"),
    [
        ("DENIED", "OA denied VoucherCandidate create authority"),
        ("MISSING_INPUT", "VoucherCandidate Skill input contract differs"),
        ("MALFORMED_JSON", "VoucherCandidate command JSON is invalid"),
        ("LINEAGE_DRIFT", "VoucherCandidate authority lineage differs"),
    ],
)
def test_installed_runtime_fails_closed_before_owner_mutation(
    monkeypatch, case: str, expected_detail: str
) -> None:
    command = _command()
    if case == "LINEAGE_DRIFT":
        command["preparer_subject_id"] = "employee-other"
    bindings = [
        {
            "target_name": (
                "unexpected_command_json"
                if case == "MISSING_INPUT"
                else "voucher_candidate_command_json"
            ),
            "binding_type": "LITERAL",
            "value": "{" if case == "MALFORMED_JSON" else json.dumps(command),
        }
    ]
    selection = SimpleNamespace(
        verified_skill=SimpleNamespace(
            skill=SimpleNamespace(
                required_tools=(
                    SimpleNamespace(required_scope="finance:voucher-candidate:create"),
                )
            )
        )
    )
    runtime = object.__new__(installed_runtime.M1InstalledSkillRuntime)
    runtime._sessions = object()
    runtime._oa = SimpleNamespace(
        effective_authorization=lambda **_kwargs: {
            "scopes": (
                [] if case == "DENIED" else ["finance:voucher-candidate:create"]
            )
        }
    )
    monkeypatch.setattr(
        installed_runtime,
        "_execution_context",
        lambda *_args, **_kwargs: {
            "principal_id": "employee-001",
            "project_id": _command()["project_ref"]["id"],
        },
    )
    context = SimpleNamespace(
        job={"tenant_id": "VO00"},
        step={
            "agent_execution_id": "74000000-0000-4000-8000-000000000012",
            "compiled_input_bindings": bindings,
        },
        dependency_results=(),
    )

    with pytest.raises(installed_runtime.P5StepExecutorError, match=expected_detail):
        runtime._execute_voucher_candidate_create(
            context, SimpleNamespace(), selection
        )


@pytest.mark.parametrize("spend_bound", [False, True])
def test_adapter_creates_and_verifies_v2_and_v3(spend_bound: bool) -> None:
    command = _command(spend_bound=spend_bound)
    receipt = _receipt(command)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-NeX-Tenant-Id"] == "VO00"
        if request.method == "POST":
            assert request.headers["X-NeX-Subject-Id"] == "employee-001"
            assert json.loads(request.content) == command
            return httpx.Response(201, json=receipt)
        return httpx.Response(200, json=_projection(command, receipt))

    result = HttpEosVoucherCandidateCreateAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(handler),
    )({"voucher_candidate_command_json": json.dumps(command)})
    envelope = json.loads(result["voucher_candidate_result_json"])
    assert envelope["reconciliation"] == "INITIAL_RESPONSE"
    assert envelope["verification"]["candidate_id"] == receipt["candidate_ref"]["id"]


def test_adapter_recovers_unknown_commit_with_exact_replay() -> None:
    command = _command(spend_bound=True)
    replay = _receipt(command, replay=True)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        if request.method == "POST":
            calls += 1
            if calls == 1:
                raise httpx.ReadTimeout("response lost", request=request)
            return httpx.Response(200, json=replay)
        return httpx.Response(200, json=_projection(command, replay))

    result = HttpEosVoucherCandidateCreateAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(handler),
    )({"voucher_candidate_command_json": json.dumps(command)})
    envelope = json.loads(result["voucher_candidate_result_json"])
    assert calls == 2
    assert envelope["reconciliation"] == "EXACT_REPLAY_AFTER_UNKNOWN"
    assert envelope["receipt"]["idempotency_disposition"] == "REPLAYED"


def test_adapter_rejects_payload_hash_and_cross_tenant_projection() -> None:
    command = _command()
    command["payload_hash"] = "sha256:" + "f" * 64
    adapter = HttpEosVoucherCandidateCreateAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(lambda _request: httpx.Response(500)),
    )
    with pytest.raises(EosVoucherCandidateCreateError) as exc_info:
        adapter({"voucher_candidate_command_json": json.dumps(command)})
    assert exc_info.value.error_code == "ae.nsl_eos_voucher_candidate.request_invalid"


@pytest.mark.parametrize(
    "value",
    [
        None,
        {},
        {"voucher_candidate_command_json": 3},
        {"voucher_candidate_command_json": "{"},
    ],
)
def test_adapter_rejects_malformed_argument_envelopes(value: object) -> None:
    adapter = HttpEosVoucherCandidateCreateAdapter(
        base_url="https://eos.test", service_token="service-token"
    )
    with pytest.raises(EosVoucherCandidateCreateError):
        adapter(value)  # type: ignore[arg-type]


def test_adapter_configuration_and_error_text_are_bounded() -> None:
    assert str(EosVoucherCandidateCreateError("code", "detail")) == "detail"
    with pytest.raises(EosVoucherCandidateCreateError):
        HttpEosVoucherCandidateCreateAdapter(base_url="relative", service_token="x")
    with pytest.raises(EosVoucherCandidateCreateError):
        HttpEosVoucherCandidateCreateAdapter(
            base_url="https://eos.test", service_token="x", timeout_seconds=0
        )


def _invalid_command_cases() -> list[dict]:
    cases: list[dict] = []
    value = _command()
    value["schema_version"] = "unsupported"
    cases.append(value)
    value = _command()
    value["extra"] = True
    cases.append(value)
    for field, invalid in (
        ("tenant_id", "bad tenant"),
        ("company_id", "bad"),
        ("business_operation_id", "bad"),
        ("preparer_subject_id", "bad subject"),
        ("idempotency_key", ""),
    ):
        value = _command()
        value[field] = invalid
        cases.append(value)
    value = _command()
    value["project_ref"] = []
    cases.append(value)
    value = _command()
    value["project_ref"]["type"] = "other"
    cases.append(value)
    value = _command()
    value["project_ref"]["id"] = "bad"
    cases.append(value)
    value = _command()
    value["project_ref"]["code"] = "BAD"
    cases.append(value)
    value = _command()
    value["business_approval"]["extra"] = True
    cases.append(value)
    value = _command()
    value["business_approval"]["envelope_id"] = "bad"
    cases.append(value)
    value = _command()
    value["business_approval"]["approved_document_hash"] = "bad"
    cases.append(value)
    value = _command()
    value["business_approval"]["approved_document_id"] = "bad id"
    cases.append(value)
    value = _command()
    value["business_approval"]["document_revision"] = 0
    cases.append(value)
    value = _command()
    value["candidate"]["extra"] = True
    cases.append(value)
    for field, invalid in (
        ("source_kind", "bad"),
        ("source_record_ref", "bad ref"),
        ("business_work_code", "BAD"),
        ("transaction_currency", "krw"),
        ("recognition_date", None),
    ):
        value = _command()
        value["candidate"][field] = invalid
        cases.append(value)
    value = _command()
    value["candidate"]["lines"] = []
    cases.append(value)
    value = _command()
    value["candidate"]["lines"][0].pop("line_no")
    cases.append(value)
    value = _command()
    value["candidate"]["lines"][0]["line_no"] = 2
    cases.append(value)
    value = _command()
    value["candidate"]["lines"][0]["account_ref"] = []
    cases.append(value)
    value = _command()
    value["candidate"]["lines"][0]["account_ref"]["type"] = "bad"
    cases.append(value)
    value = _command()
    value["candidate"]["lines"][0]["debit_original"] = "1"
    cases.append(value)
    value = _command()
    value["candidate"]["lines"][0]["source_record_line_ref"] = "bad ref"
    cases.append(value)
    value = _command()
    value["candidate"]["lines"][0]["description"] = ""
    cases.append(value)
    value = _command()
    value["candidate"]["lines"][0]["evidence_hash"] = "bad"
    cases.append(value)
    value = _command(spend_bound=True)
    value["spend_execution"]["extra"] = True
    cases.append(value)
    value = _command(spend_bound=True)
    value["spend_execution"]["type"] = "bad"
    cases.append(value)
    value = _command(spend_bound=True)
    value["spend_execution"]["bound_amount"] = "1"
    cases.append(value)
    value = _command()
    value["trace"] = {}
    cases.append(value)
    value = _command()
    value["trace"]["trace_id"] = "bad trace"
    cases.append(value)
    return cases


@pytest.mark.parametrize("command", _invalid_command_cases())
def test_command_admission_fails_closed_for_contract_drift(command: dict) -> None:
    with pytest.raises(EosVoucherCandidateCreateError):
        candidate_write._admit_command(_rehash(command))


def test_v3_line_accepts_but_validates_budget_commitment_identity() -> None:
    command = _command(spend_bound=True)
    command["candidate"]["lines"][0]["budget_commitment_id"] = "bad"
    with pytest.raises(EosVoucherCandidateCreateError):
        candidate_write._admit_command(_rehash(command))


@pytest.mark.parametrize(
    "mutation",
    [
        lambda value: value.update(extra=True),
        lambda value: value.update(schema_version="bad"),
        lambda value: value.update(tenant_id="OTHER"),
        lambda value: value["candidate_ref"].update(id="bad"),
        lambda value: value["revision_ref"].update(id="bad"),
        lambda value: value["revision_ref"].update(hash="bad"),
        lambda value: value["revision_ref"].update(revision_no=2),
    ],
)
def test_receipt_admission_rejects_owner_result_drift(mutation) -> None:
    command = _command()
    receipt = _receipt(command)
    mutation(receipt)
    with pytest.raises(EosVoucherCandidateCreateError):
        candidate_write._admit_receipt(receipt, command)


def test_spend_receipt_must_bind_exact_execution() -> None:
    command = _command(spend_bound=True)
    receipt = _receipt(command)
    receipt["spend_execution_ref"] = {**receipt["spend_execution_ref"], "id": "bad"}
    with pytest.raises(EosVoucherCandidateCreateError):
        candidate_write._admit_receipt(receipt, command)


def test_candidate_projection_must_bind_owner_receipt() -> None:
    command = _command()
    receipt = _receipt(command)
    projection = _projection(command, receipt)
    projection["tenant_id"] = "OTHER"
    with pytest.raises(EosVoucherCandidateCreateError):
        candidate_write._admit_candidate_projection(projection, command, receipt)


@pytest.mark.parametrize(
    ("status", "payload", "expected_code"),
    [
        (403, {"error_code": "EOS_DENIED", "detail": "denied"}, "EOS_DENIED"),
        (503, {}, "EOS_VOUCHER_CANDIDATE_REJECTED"),
    ],
)
def test_http_rejection_is_typed(status: int, payload: dict, expected_code: str) -> None:
    command = _command()
    adapter = HttpEosVoucherCandidateCreateAdapter(
        base_url="https://eos.test",
        service_token="service-token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(status, json=payload)
        ),
    )
    with pytest.raises(EosVoucherCandidateCreateError) as exc_info:
        adapter({"voucher_candidate_command_json": json.dumps(command)})
    assert exc_info.value.error_code == expected_code


def test_non_json_response_is_rejected() -> None:
    response = httpx.Response(200, text="not-json")
    with pytest.raises(EosVoucherCandidateCreateError):
        candidate_write._response_payload(response)


def test_v3_and_execution_schemas_are_valid_draft_2020_12() -> None:
    for relative in (
        "contracts/schemas/service/nex_eos/voucher_candidate_create.v3.schema.json",
        "contracts/schemas/service/nex_eos/voucher_candidate_create_result.v3.schema.json",
        "contracts/schemas/service/nex_ae/voucher_candidate_create_execution.v1.schema.json",
    ):
        Draft202012Validator.check_schema(
            json.loads((ROOT / relative).read_text(encoding="utf-8"))
        )


def test_canonical_deployment_promotes_v8_release_and_v9_runtime() -> None:
    compose = (ROOT / "deployment/compose/canonical-platform.override.yaml").read_text(
        encoding="utf-8"
    )
    assert compose.count("ae-mybee-m1-signed-skill-checkpoint.v8.json") == 2
    assert compose.count("ae-mybee-m1-runtime-admission.v9.json") == 2
    assert compose.count("ae-mybee-m1-runtime-activation.v9.json") == 2
    assert compose.count("ae-product-capability-registry.mybee-m1.v9.json") == 2
    assert compose.count("tool_catalog.v6.json") == 2


def test_v9_runtime_activation_admits_versioned_v8_rollback() -> None:
    admission = json.loads(ADMISSION.read_text(encoding="utf-8"))
    activation = json.loads(ACTIVATION.read_text(encoding="utf-8"))

    product_runtime_profile._verify_activation_lock(
        activation,
        admission=admission,
        repository_root=ROOT,
    )

    activation["rollback_target"]["runtime_admission_hash"] = "sha256:" + "0" * 64
    with pytest.raises(ValueError, match="versioned rollback receipt is not admitted"):
        product_runtime_profile._verify_activation_lock(
            activation,
            admission=admission,
            repository_root=ROOT,
        )


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("database_rollback_required", True),
        ("process_topology_change_required", True),
        ("schema_version", "unsupported"),
    ),
)
def test_v9_runtime_rollback_rejects_unsafe_or_unknown_receipt(
    field: str, value: object
) -> None:
    activation = json.loads(ACTIVATION.read_text(encoding="utf-8"))
    receipt = json.loads(ROLLBACK.read_text(encoding="utf-8"))
    receipt[field] = value

    with pytest.raises(ValueError, match="rollback receipt is not admitted"):
        product_runtime_profile._verify_rollback_receipt(
            receipt,
            rollback=activation["rollback_target"],
            repository_root=ROOT,
        )


@pytest.mark.parametrize(
    ("reference", "message"),
    (
        ("", "reference is invalid"),
        ("deployment/locks/missing.json", "target is unavailable"),
    ),
)
def test_v9_runtime_rollback_rejects_invalid_target_reference(
    reference: str, message: str
) -> None:
    activation = json.loads(ACTIVATION.read_text(encoding="utf-8"))
    receipt = json.loads(ROLLBACK.read_text(encoding="utf-8"))
    receipt["target_runtime_admission_ref"] = reference

    with pytest.raises(ValueError, match=message):
        product_runtime_profile._verify_rollback_receipt(
            receipt,
            rollback=activation["rollback_target"],
            repository_root=ROOT,
        )


def test_v9_runtime_rollback_rejects_target_hash_and_lineage_drift(
    tmp_path: Path,
) -> None:
    activation = json.loads(ACTIVATION.read_text(encoding="utf-8"))
    receipt = json.loads(ROLLBACK.read_text(encoding="utf-8"))
    rollback_target = deepcopy(activation["rollback_target"])
    drifted_hash = "sha256:" + "0" * 64
    receipt["target_runtime_admission_hash"] = drifted_hash
    rollback_target["runtime_admission_hash"] = drifted_hash
    with pytest.raises(ValueError, match="target hash has drifted"):
        product_runtime_profile._verify_rollback_receipt(
            receipt,
            rollback=rollback_target,
            repository_root=ROOT,
        )

    target_admission = json.loads(
        (ROOT / "deployment/locks/ae-mybee-m1-runtime-admission.v8.json").read_text(
            encoding="utf-8"
        )
    )
    target_activation = json.loads(
        (ROOT / "deployment/locks/ae-mybee-m1-runtime-activation.v8.json").read_text(
            encoding="utf-8"
        )
    )
    target_activation["runtime_admission_hash"] = drifted_hash
    target_activation["content_hash"] = semantic_sha256_hash_ref(
        {
            key: value
            for key, value in target_activation.items()
            if key != "content_hash"
        }
    )
    (tmp_path / "admission.json").write_text(
        json.dumps(target_admission), encoding="utf-8"
    )
    (tmp_path / "activation.json").write_text(
        json.dumps(target_activation), encoding="utf-8"
    )
    receipt = json.loads(ROLLBACK.read_text(encoding="utf-8"))
    receipt.update(
        target_runtime_admission_ref="admission.json",
        target_runtime_activation_ref="activation.json",
        target_runtime_activation_hash=target_activation["content_hash"],
    )
    with pytest.raises(ValueError, match="target lineage has drifted"):
        product_runtime_profile._verify_rollback_receipt(
            receipt,
            rollback=activation["rollback_target"],
            repository_root=tmp_path,
        )
