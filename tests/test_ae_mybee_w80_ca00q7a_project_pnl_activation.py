from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace

import pytest
from nex_ae_api.plan_candidate_generation import _bind_step
from nex_ae_api.project_pnl_intent_activation import (
    PROJECT_PNL_RECONCILE_OPERATION,
    ProjectPnlIntentActivationError,
    ProjectPnlIntentActivator,
)
from nex_ae_api.typed_operation_binding import (
    TYPED_OPERATION_BINDING_FIELD,
    TypedOperationBindingError,
    build_typed_operation_binding,
    literal_bindings_for_capability,
    validate_typed_operation_binding,
)
from nex_ae_api.work_intent import validate_work_intent
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TENANT = "VO00"
SUBJECT = "41063541"
PROJECT_ID = "71000000-0000-4000-8000-000000000001"
PROJECT_CODE = "VO00D260001"
EXECUTION_ID = "71000000-0000-4000-8000-000000000002"
WORK_INTENT_ID = "71000000-0000-4000-8000-000000000003"
NOW = "2026-12-09T01:00:00Z"


class _Eos:
    def resolve_active_project(self, *, tenant_id, subject_id, project_code):
        assert (tenant_id, subject_id, project_code) == (
            TENANT,
            SUBJECT,
            PROJECT_CODE,
        )
        return {
            "tenant_id": TENANT,
            "project_id": PROJECT_ID,
            "project_code": PROJECT_CODE,
            "status": "ACTIVE",
            "version": 7,
        }


class _Oa:
    def __init__(self, *, allowed=True, source_version=7):
        self.allowed = allowed
        self.source_version = source_version

    def decide(self, **values):
        return {
            "tenant_id": values["tenant_id"],
            "subject_id": values["subject_id"],
            "project_code": values["project_code"],
            "action": values["action"],
            "allowed": self.allowed,
            "reason_code": "ALLOW" if self.allowed else "DENY",
            "decision_ref": "oa:project-decision:pnl-1",
            "source_version": self.source_version,
        }


def _candidate(**overrides):
    values = {
        "project_code": PROJECT_CODE,
        "fiscal_year": 2026,
        "period_no": 11,
    }
    values.update(overrides)
    return {
        "schema_version": "p65.intent_candidate.v1",
        "intent_label": PROJECT_PNL_RECONCILE_OPERATION,
        "suggested_execution_mode": "GENERAL_ANSWER",
        "entity_selectors": [],
        "parameter_candidates": [
            {"name": name, "value": value, "confidence": 0.99}
            for name, value in values.items()
        ],
        "clarification": {"required": False, "reasons": [], "questions": []},
        "confidence": 0.99,
    }


def _work_intent():
    value = {
        "schema_version": "1.1",
        "work_intent_id": WORK_INTENT_ID,
        "intent_revision": 1,
        "supersedes_work_intent_id": None,
        "execution_id": EXECUTION_ID,
        "source": {
            "source_type": "PROMPT",
            "source_ref": "AE:INTERACTION:pnl-1",
            "actor_ref": f"OA:SUBJECT:{SUBJECT}",
            "received_at": NOW,
        },
        "execution_mode": "INTERACTIVE",
        "compatibility_execution_mode": "GENERAL_ANSWER",
        "project_ref": None,
        "intent_label": PROJECT_PNL_RECONCILE_OPERATION,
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
            "overall": 0.99,
            "intent": 0.99,
            "entities": None,
            "parameters": 0.99,
        },
        "provenance": {},
    }
    value["intent_hash"] = semantic_sha256_hash_ref(value)
    return validate_work_intent(value)


def _activate(*, candidate=None, oa=None):
    return ProjectPnlIntentActivator(eos=_Eos(), oa=oa or _Oa()).activate(
        candidate=candidate or _candidate(),
        work_intent=_work_intent(),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )


def test_q7a_admits_hash_bound_inputs_and_project_neutral_ia_context():
    activated = _activate()
    intent = activated.work_intent
    binding = validate_typed_operation_binding(
        intent[TYPED_OPERATION_BINDING_FIELD]
    )

    assert binding["capability_id"] == PROJECT_PNL_RECONCILE_OPERATION
    assert intent["work_class"] == "REPORTING"
    assert binding["arguments"] == {
        "fiscal_year": 2026,
        "period_no": 11,
        "project_code": PROJECT_CODE,
        "requester_subject_id": SUBJECT,
        "tenant_id": TENANT,
    }
    context = activated.context_resolver.resolve(
        SimpleNamespace(
            tenant_id=TENANT,
            principal_id=SUBJECT,
            agent_type="IA",
            source_type="IA_PROMPT",
        )
    )
    assert context.project_ref is None
    assert context.resolved_entities[0]["resource_ref"]["resource_id"] == PROJECT_ID
    assert [item["kind"] for item in context.context_manifest] == [
        "EOS_PROJECT_RESOLUTION",
        "OA_PROJECT_AUTHORIZATION",
    ]


def test_q7a_preserves_existing_work_intent_constraints():
    intent = _work_intent()
    intent["constraints"] = [
        {
            "constraint_type": "USER_POLICY",
            "description": "Preserve the caller policy.",
        }
    ]
    intent["intent_hash"] = semantic_sha256_hash_ref(
        {key: value for key, value in intent.items() if key != "intent_hash"}
    )

    activated = ProjectPnlIntentActivator(eos=_Eos(), oa=_Oa()).activate(
        candidate=_candidate(),
        work_intent=intent,
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )

    assert [item["constraint_type"] for item in activated.work_intent["constraints"]] == [
        "USER_POLICY",
        "FRESH_PROJECT_REPORT_AUTHORITY",
    ]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value["parameter_candidates"].pop(),
        lambda value: value["parameter_candidates"].append(
            {"name": "project_code", "value": PROJECT_CODE, "confidence": 0.9}
        ),
        lambda value: value["parameter_candidates"][0].update(value="not-a-code"),
        lambda value: value["parameter_candidates"][1].update(value=True),
        lambda value: value["parameter_candidates"][2].update(value=0),
    ],
)
def test_q7a_rejects_missing_duplicate_or_invalid_parameters(mutate):
    candidate = deepcopy(_candidate())
    mutate(candidate)
    with pytest.raises(ProjectPnlIntentActivationError) as raised:
        _activate(candidate=candidate)
    assert raised.value.error_code in {
        "PROJECT_PNL_CLARIFICATION_REQUIRED",
        "PROJECT_PNL_INTENT_INVALID",
    }


@pytest.mark.parametrize("oa", [_Oa(allowed=False), _Oa(source_version=6)])
def test_q7a_rejects_denied_or_stale_oa_authority(oa):
    with pytest.raises(ProjectPnlIntentActivationError) as raised:
        _activate(oa=oa)
    assert raised.value.error_code == "PROJECT_PNL_AUTHORIZATION_DENIED"


def test_q7a_compiler_injects_only_exact_capability_literals():
    intent = _activate().work_intent
    capability = {
        "capability_id": PROJECT_PNL_RECONCILE_OPERATION,
        "capability_version": "1.0.0",
        "allowed_logical_step_types": ["LOCAL_CAPABILITY"],
        "output_contract_ref": "contract://pnl-result",
    }
    bound = _bind_step(
        {
            "step_id": "S1",
            "step_type": "LOCAL_CAPABILITY",
            "title": "Reconcile Project P&L",
            "objective": "Return the authorized Project P&L.",
            "depends_on": [],
            "capability_hint": PROJECT_PNL_RECONCILE_OPERATION,
            "completion_criteria": ["P&L is returned."],
        },
        capability_snapshot={"capabilities": [capability]},
        work_intent=intent,
        agent_context={},
    )
    assert {
        item["target_name"]: item["literal_value"] for item in bound["input_bindings"]
    } == validate_typed_operation_binding(
        intent[TYPED_OPERATION_BINDING_FIELD]
    )["arguments"]
    assert literal_bindings_for_capability(
        intent, capability_id="FINANCE.OTHER.READ"
    ) == ()


def test_q7a_typed_binding_tamper_and_shape_fail_closed():
    binding = build_typed_operation_binding(
        capability_id=PROJECT_PNL_RECONCILE_OPERATION,
        arguments={"project_code": PROJECT_CODE},
    )
    changed = deepcopy(binding)
    changed["arguments"]["project_code"] = "VO00D260002"
    with pytest.raises(TypedOperationBindingError, match="arguments have drifted"):
        validate_typed_operation_binding(changed)
    with pytest.raises(TypedOperationBindingError, match="arguments are invalid"):
        build_typed_operation_binding(
            capability_id=PROJECT_PNL_RECONCILE_OPERATION,
            arguments={},
        )


def test_q7a_context_scope_mismatch_is_denied():
    resolver = _activate().context_resolver
    with pytest.raises(ProjectPnlIntentActivationError):
        resolver.resolve(
            SimpleNamespace(
                tenant_id="OTHER",
                principal_id=SUBJECT,
                agent_type="IA",
                source_type="IA_PROMPT",
            )
        )
