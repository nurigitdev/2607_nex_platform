from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest
from nex_ae_api import electronic_approval_intent_activation as activation
from nex_ae_api.electronic_approval_facade import ElectronicApprovalFacadeError
from nex_ae_api.electronic_approval_intent_activation import (
    ELECTRONIC_APPROVAL_DRAFT_BINDING_FIELD,
    ELECTRONIC_APPROVAL_DRAFT_OPERATION,
    ElectronicApprovalIntentActivationError,
    ElectronicApprovalIntentActivator,
)
from nex_ae_api.product_capability_retirements import (
    ProductCapabilityRetirementProjection,
)
from nex_ae_api.product_domain_intent_activators import (
    build_active_product_domain_intent_activator_registry,
)
from nex_ae_api.work_intent import validate_work_intent
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TENANT = "VO00"
SUBJECT = "employee-8101"
WORK_INTENT = "81000000-0000-4000-8000-000000000001"
EXECUTION = "81000000-0000-4000-8000-000000000002"
DEFINITION = "81000000-0000-4000-8000-000000000003"
NOW = "2026-11-29T08:00:00+00:00"
HASH = "sha256:" + "a" * 64


@dataclass
class EosClient:
    items: list[dict] = field(default_factory=list)
    error: ElectronicApprovalFacadeError | None = None
    calls: list[dict] = field(default_factory=list)

    def request(self, method, path, **kwargs):
        self.calls.append({"method": method, "path": path, **kwargs})
        if self.error is not None:
            raise self.error
        if method == "GET":
            return {"items": self.items}, 200
        command = kwargs["payload"]
        definition = next(
            item for item in self.items if item["definition_id"] == command["definition_id"]
        )
        return {
            "schema_version": "eos_ea_document.v1",
            "document_id": command["document_id"],
            "definition_id": command["definition_id"],
            "document_type_code": definition["document_type_code"],
            "company_id": "81000000-0000-4000-8000-000000000004",
            "owner_subject_id": kwargs["subject_id"],
            "state": "DRAFT",
            "version": 1,
            "current_revision_no": 1,
            "current_revision": {
                "revision_id": command["revision_id"],
                "content_hash": semantic_sha256_hash_ref(command),
            },
        }, 201


def _definition(
    *,
    definition_id: str = DEFINITION,
    display_name: str = "휴가신청서",
    document_type_code: str = "HR.LEAVE.REQUEST",
    aggregate_class: str = "NON_FINANCIAL_APPROVAL",
    project_policy: str = "FORBIDDEN",
) -> dict:
    return {
        "schema_version": "eos_ea_document_definition.v1",
        "tenant_id": TENANT,
        "definition_id": definition_id,
        "document_type_code": document_type_code,
        "display_name_ko": display_name,
        "aggregate_class": aggregate_class,
        "definition_digest": HASH,
        "aliases": [],
        "project_policy": project_policy,
        "template_definition": {
            "template_kind": "FIELD_LIST",
            "title": {"default": display_name, "editable": True, "required": True},
            "fields": [
                {
                    "key": "reason",
                    "label": "사유",
                    "control": "TEXT",
                    "required": True,
                },
                {
                    "key": "period",
                    "label": "기간",
                    "control": "DATE_RANGE",
                    "required": True,
                },
                {
                    "key": "expense",
                    "label": "비용",
                    "control": "MONEY",
                    "required": False,
                },
            ],
        },
        "activation": {"state": "ACTIVE"},
    }


def _candidate(*values: tuple[str, object]) -> dict:
    return {
        "schema_version": "p65.intent_candidate.v1",
        "intent_label": ELECTRONIC_APPROVAL_DRAFT_OPERATION,
        "suggested_execution_mode": "GENERAL_ANSWER",
        "entity_selectors": [],
        "parameter_candidates": [
            {"name": name, "value": value, "confidence": 0.98}
            for name, value in values
        ],
        "clarification": {"required": False, "reasons": [], "questions": []},
        "confidence": 0.98,
    }


def _work_intent() -> dict:
    value = {
        "schema_version": "1.1",
        "work_intent_id": WORK_INTENT,
        "intent_revision": 1,
        "supersedes_work_intent_id": None,
        "execution_id": EXECUTION,
        "source": {
            "source_type": "PROMPT",
            "source_ref": "AE:INTERACTION:electronic-approval-1",
            "actor_ref": f"OA:SUBJECT:{SUBJECT}",
            "received_at": NOW,
        },
        "execution_mode": "INTERACTIVE",
        "compatibility_execution_mode": "GENERAL_ANSWER",
        "project_ref": None,
        "intent_label": ELECTRONIC_APPROVAL_DRAFT_OPERATION,
        "goal": "Answer the admitted user request.",
        "work_class": "QUERY",
        "required_capability_hints": ["AE.CHAT.COMPATIBILITY"],
        "entity_selectors": [],
        "parameter_candidates": [],
        "constraints": [],
        "completion_criteria": [
            {
                "criterion_id": "C1",
                "description": "A direct response is returned.",
                "required": True,
                "result_contract_ref": "contract://nex/ae/general-answer/v1",
            }
        ],
        "clarification": {"status": "NOT_REQUIRED", "reasons": [], "questions": []},
        "confidence": {
            "overall": 0.98,
            "intent": 0.98,
            "entities": None,
            "parameters": None,
        },
        "provenance": {},
    }
    value["intent_hash"] = semantic_sha256_hash_ref(value)
    return validate_work_intent(value)


def _valid_candidate(document_type=("document_type_query", "휴가신청서")) -> dict:
    return _candidate(
        document_type,
        ("company_code", "nvt"),
        ("field_reason", "연차 휴가"),
        ("field_period_start", "2026-12-01"),
        ("field_period_end", "2026-12-02"),
        ("field_expense_amount", "10.50"),
        ("field_expense_currency_code", "usd"),
    )


def test_active_catalog_draft_uses_deterministic_same_eos_command_and_stops_before_submit():
    client = EosClient([_definition()])
    activator = ElectronicApprovalIntentActivator(client)

    first = activator.activate(
        candidate=_valid_candidate(),
        work_intent=_work_intent(),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )
    replay = activator.activate(
        candidate=_valid_candidate(("document_type_code", "HR.LEAVE.REQUEST")),
        work_intent=_work_intent(),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )

    create_calls = [call for call in client.calls if call["method"] == "POST"]
    assert len(create_calls) == 2
    first_command, replay_command = (call["payload"] for call in create_calls)
    assert first_command == replay_command
    assert first_command["company_code"] == "NVT"
    assert first_command["payload"] == {
        "reason": "연차 휴가",
        "period": {"start": "2026-12-01", "end": "2026-12-02"},
        "expense": {"amount": "10.50", "currency_code": "USD"},
    }
    assert all(call["path"] != "/submit" for call in client.calls)
    binding = first.work_intent[ELECTRONIC_APPROVAL_DRAFT_BINDING_FIELD]
    assert binding["document_state"] == "DRAFT"
    assert binding["automatic_submission"] is False
    assert binding == replay.work_intent[ELECTRONIC_APPROVAL_DRAFT_BINDING_FIELD]
    assert first.work_intent["required_capability_hints"] == ["AE.CHAT.COMPATIBILITY"]
    assert first.work_intent["constraints"][0]["constraint_type"] == (
        "EXPLICIT_USER_REVIEW_REQUIRED"
    )


def test_context_is_owner_scoped_and_exposes_only_hash_bound_draft_manifest():
    result = ElectronicApprovalIntentActivator(EosClient([_definition()])).activate(
        candidate=_valid_candidate(),
        work_intent=_work_intent(),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )
    context = result.context_resolver.resolve(
        SimpleNamespace(
            tenant_id=TENANT,
            principal_id=SUBJECT,
            agent_type="IA",
            source_type="IA_PROMPT",
        )
    )
    assert context.context_manifest[0]["kind"] == "ELECTRONIC_APPROVAL_DRAFT"
    assert context.context_manifest[0]["content_hash"] == result.work_intent[
        ELECTRONIC_APPROVAL_DRAFT_BINDING_FIELD
    ]["binding_hash"]
    with pytest.raises(ElectronicApprovalIntentActivationError) as denied:
        result.context_resolver.resolve(
            SimpleNamespace(
                tenant_id="OTHER",
                principal_id=SUBJECT,
                agent_type="IA",
                source_type="IA_PROMPT",
            )
        )
    assert denied.value.error_code == "ELECTRONIC_APPROVAL_CONTEXT_SCOPE_MISMATCH"


@pytest.mark.parametrize(
    ("candidate", "items", "message"),
    [
        (
            _candidate(("company_code", "NVT")),
            [_definition()],
            "문서 유형이 모호",
        ),
        (
            _valid_candidate(),
            [],
            "활성 catalog에서 확인되지 않습니다",
        ),
        (
            _valid_candidate(),
            [
                _definition(),
                _definition(
                    definition_id="81000000-0000-4000-8000-000000000099",
                    document_type_code="HR.LEAVE.REQUEST_ALT",
                ),
            ],
            "여러 항목과 일치",
        ),
        (
            _candidate(
                ("document_type_query", "휴가신청서"),
                ("company_code", "NVT"),
            ),
            [_definition()],
            "필수 항목이 부족",
        ),
        (
            _valid_candidate(),
            [_definition(aggregate_class="AMOUNT_PROPOSAL")],
            "전용 업무 화면",
        ),
    ],
)
def test_ambiguous_inactive_or_incomplete_intent_fails_closed_with_safe_clarification(
    candidate, items, message
):
    with pytest.raises(ElectronicApprovalIntentActivationError) as raised:
        ElectronicApprovalIntentActivator(EosClient(items)).activate(
            candidate=candidate,
            work_intent=_work_intent(),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert raised.value.error_code == "ELECTRONIC_APPROVAL_CLARIFICATION_REQUIRED"
    assert raised.value.user_safe is True
    assert message in raised.value.detail


def test_provider_failure_is_retryable_but_not_user_detail_safe():
    error = ElectronicApprovalFacadeError(
        503, "ae.electronic_approval_unavailable", "private endpoint", True
    )
    with pytest.raises(ElectronicApprovalIntentActivationError) as raised:
        ElectronicApprovalIntentActivator(EosClient(error=error)).activate(
            candidate=_valid_candidate(),
            work_intent=_work_intent(),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert raised.value.retryable is True
    assert raised.value.user_safe is False
    assert "private endpoint" not in raised.value.detail


def test_installed_registry_adds_generic_electronic_approval_activator_without_scenario_data():
    client = EosClient([_definition()])
    registry = build_active_product_domain_intent_activator_registry(
        {},
        product_capability_registry=SimpleNamespace(
            resolve=lambda *_args, **_kwargs: None
        ),
        retirement_projection=ProductCapabilityRetirementProjection(),
        session_factory=object(),
        electronic_approval_client=client,
    )
    registration = registry.resolve(ELECTRONIC_APPROVAL_DRAFT_OPERATION, required=True)
    assert registration is not None
    assert registration.activator.eos_client is client
    assert "tenant" not in registration.source_identity.casefold()
    assert "휴가" not in registration.source_identity


@pytest.mark.parametrize(
    ("parameter_candidates", "expected_code"),
    [
        (None, "ELECTRONIC_APPROVAL_CLARIFICATION_REQUIRED"),
        (["malformed"], "ELECTRONIC_APPROVAL_INTENT_INVALID"),
        ([{"name": "Bad-Name", "value": "x"}], "ELECTRONIC_APPROVAL_INTENT_INVALID"),
        (
            [
                {"name": "company_code", "value": "NVT"},
                {"name": "company_code", "value": "NVT"},
            ],
            "ELECTRONIC_APPROVAL_INTENT_INVALID",
        ),
        (
            [{"name": "unsupported", "value": "x"}],
            "ELECTRONIC_APPROVAL_CLARIFICATION_REQUIRED",
        ),
        (
            [{"name": "document_type_code", "value": True}],
            "ELECTRONIC_APPROVAL_CLARIFICATION_REQUIRED",
        ),
        (
            [
                {"name": "document_type_code", "value": "HR.LEAVE.REQUEST"},
                {"name": "company_code", "value": "?"},
            ],
            "ELECTRONIC_APPROVAL_CLARIFICATION_REQUIRED",
        ),
        (
            [
                {"name": "document_type_code", "value": "HR.LEAVE.REQUEST"},
                {"name": "company_code", "value": "NVT"},
                {"name": "project_code", "value": "invalid"},
            ],
            "ELECTRONIC_APPROVAL_CLARIFICATION_REQUIRED",
        ),
    ],
)
def test_candidate_parameter_rejection_matrix(parameter_candidates, expected_code):
    with pytest.raises(ElectronicApprovalIntentActivationError) as raised:
        activation._candidate_parameters(
            {"parameter_candidates": parameter_candidates}
        )

    assert raised.value.error_code == expected_code
    assert str(raised.value) == raised.value.detail


def test_catalog_alias_matching_ignores_inactive_definitions_and_rejects_incomplete_one():
    inactive = _definition(display_name="휴가원")
    inactive["activation"] = {"state": "INACTIVE"}
    active = _definition()
    active["aliases"] = ["연차 신청"]

    selected = activation._select_active_definition(
        [inactive, active], {"document_type_query": "  연차   신청 "}
    )
    assert selected["definition_id"] == DEFINITION

    incomplete = _definition()
    incomplete.pop("definition_digest")
    with pytest.raises(ElectronicApprovalIntentActivationError) as raised:
        activation._select_active_definition(
            [incomplete], {"document_type_code": "HR.LEAVE.REQUEST"}
        )
    assert raised.value.error_code == "ELECTRONIC_APPROVAL_INTENT_INVALID"


@pytest.mark.parametrize(
    ("mutate_definition", "parameters", "message"),
    [
        (
            lambda value: value.update(template_definition={}),
            {"company_code": "NVT"},
            "template is invalid",
        ),
        (
            lambda value: value["template_definition"]["fields"].append("bad"),
            {"company_code": "NVT"},
            "template field is invalid",
        ),
        (
            lambda value: value["template_definition"]["fields"].append(
                {"key": "Bad-Key", "label": "bad", "control": "TEXT"}
            ),
            {"company_code": "NVT"},
            "field key is invalid",
        ),
        (
            lambda _value: None,
            {
                "company_code": "NVT",
                "field_reason": "휴가",
                "field_period_start": "2026-12-01",
                "field_period_end": "2026-12-02",
                "field_unknown": "x",
            },
            "없는 항목",
        ),
        (
            lambda value: value.update(project_policy="REQUIRED"),
            {
                "company_code": "NVT",
                "field_reason": "휴가",
                "field_period_start": "2026-12-01",
                "field_period_end": "2026-12-02",
            },
            "Project Code가 필요",
        ),
        (
            lambda value: value.update(project_policy="FORBIDDEN"),
            {
                "company_code": "NVT",
                "project_code": "VO00D26000001",
                "field_reason": "휴가",
                "field_period_start": "2026-12-01",
                "field_period_end": "2026-12-02",
            },
            "Project Code를 지정할 수 없습니다",
        ),
        (
            lambda value: value["template_definition"]["title"].update(default=""),
            {
                "company_code": "NVT",
                "field_reason": "휴가",
                "field_period_start": "2026-12-01",
                "field_period_end": "2026-12-02",
            },
            "문서 제목",
        ),
    ],
)
def test_draft_command_rejects_catalog_or_parameter_contract_drift(
    mutate_definition, parameters, message
):
    definition = _definition()
    mutate_definition(definition)
    with pytest.raises(ElectronicApprovalIntentActivationError) as raised:
        activation._draft_command(
            parameters=parameters,
            definition=definition,
            tenant_id=TENANT,
            work_intent_id=WORK_INTENT,
        )
    assert message in raised.value.detail


def test_field_controls_cover_partial_pairs_project_and_number_conversion():
    assert activation._field_parameter_value(
        {"key": "period", "control": "DATE_RANGE"},
        {"field_period_start": "2026-12-01"},
    )[0] is None
    assert activation._field_parameter_value(
        {"key": "expense", "control": "MONEY"},
        {"field_expense_amount": "10"},
    )[0] is None
    assert activation._field_parameter_value(
        {"key": "project_code", "control": "TEXT"},
        {"project_code": "VO00D26000001"},
    )[0] == "VO00D26000001"
    assert activation._field_parameter_value(
        {"key": "headcount", "control": "NUMBER"},
        {"field_headcount": 3},
    )[0] == "3"


@pytest.mark.parametrize(
    "document",
    [
        {"state": "SUBMITTED"},
        {"state": "DRAFT", "document_id": "wrong"},
        {
            "state": "DRAFT",
            "document_id": "document",
            "definition_id": DEFINITION,
            "document_type_code": "HR.LEAVE.REQUEST",
            "current_revision": {},
        },
    ],
)
def test_draft_binding_rejects_inconsistent_eos_response(document):
    command = {"document_id": "document"}
    with pytest.raises(ElectronicApprovalIntentActivationError) as raised:
        activation._draft_binding(
            definition=_definition(), document=document, draft_command=command
        )
    assert raised.value.error_code == "ELECTRONIC_APPROVAL_INTENT_INVALID"


def test_transport_and_catalog_malformed_fail_closed_without_leaking_provider_detail():
    class MalformedCatalogClient:
        def request(self, method, _path, **_kwargs):
            if method == "GET":
                return {"items": ["bad"]}, 200
            raise AssertionError("POST must not be reached")

    with pytest.raises(ElectronicApprovalIntentActivationError) as malformed:
        ElectronicApprovalIntentActivator(MalformedCatalogClient()).activate(
            candidate=_valid_candidate(),
            work_intent=_work_intent(),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert malformed.value.error_code == "ELECTRONIC_APPROVAL_INTENT_INVALID"

    conflict = activation._transport_error(
        ElectronicApprovalFacadeError(409, "private", "private detail", False),
        "safe fallback",
    )
    assert conflict.error_code == "ELECTRONIC_APPROVAL_DRAFT_CONFLICT"
    assert conflict.detail == "safe fallback"
    unavailable = activation._transport_error(
        ElectronicApprovalFacadeError(400, "private", "private detail", False),
        "safe fallback",
    )
    assert unavailable.error_code == "ELECTRONIC_APPROVAL_DRAFT_ACTIVATION_FAILED"
    assert unavailable.retryable is False


def test_activation_rejects_wrong_intent_and_invalid_transport_identity():
    wrong = _work_intent()
    wrong["intent_label"] = "OTHER.OPERATION"
    wrong["intent_hash"] = semantic_sha256_hash_ref(
        {key: value for key, value in wrong.items() if key != "intent_hash"}
    )
    with pytest.raises(ElectronicApprovalIntentActivationError) as mismatch:
        ElectronicApprovalIntentActivator(EosClient([_definition()])).activate(
            candidate=_valid_candidate(),
            work_intent=wrong,
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert mismatch.value.error_code == "ELECTRONIC_APPROVAL_INTENT_INVALID"

    with pytest.raises(ElectronicApprovalIntentActivationError) as invalid_id:
        activation._transport_ids("not-a-uuid")
    assert invalid_id.value.error_code == "ELECTRONIC_APPROVAL_INTENT_INVALID"


def test_valid_project_parameter_is_normalized_and_empty_catalog_query_is_rejected():
    parameters = activation._candidate_parameters(
        {
            "parameter_candidates": [
                {"name": "document_type_code", "value": "HR.LEAVE.REQUEST"},
                {"name": "company_code", "value": "nvt"},
                {"name": "project_code", "value": "vo00d260001"},
            ]
        }
    )
    assert parameters["company_code"] == "NVT"
    assert parameters["project_code"] == "VO00D260001"
    with pytest.raises(ElectronicApprovalIntentActivationError) as raised:
        activation._select_active_definition([_definition()], {})
    assert raised.value.user_safe is True


def test_draft_creation_transport_failure_is_typed_after_catalog_resolution():
    class DraftFailureClient(EosClient):
        def request(self, method, path, **kwargs):
            if method == "POST":
                raise ElectronicApprovalFacadeError(
                    503, "ae.electronic_approval_unavailable", "private detail", True
                )
            return super().request(method, path, **kwargs)

    with pytest.raises(ElectronicApprovalIntentActivationError) as raised:
        ElectronicApprovalIntentActivator(DraftFailureClient([_definition()])).activate(
            candidate=_valid_candidate(),
            work_intent=_work_intent(),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert raised.value.retryable is True
    assert raised.value.detail == "Electronic approval draft creation failed."
