from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace

import httpx
import nex_ae_api.temporal_project_intent_activation as temporal
import pytest
from nex_ae_api.business_result_summary import (
    TEMPORAL_READ_RESULT_TYPE,
    BusinessResultSummaryError,
    admit_business_result_summary,
    build_temporal_read_summary,
)
from nex_ae_api.temporal_project_intent_activation import (
    PROJECT_GET_OPERATION,
    PROJECT_LIST_OPERATION,
    PROJECT_PNL_GET_OPERATION,
    PROJECT_PNL_LIST_OPERATION,
    TemporalProjectIntentActivationError,
    TemporalProjectIntentActivator,
)
from nex_ae_api.typed_operation_binding import (
    TYPED_OPERATION_BINDING_FIELD,
    validate_typed_operation_binding,
)
from nex_ae_api.work_intent import validate_work_intent
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TENANT = "VO00"
SUBJECT = "41063541"
COMPANY_ID = "73000000-0000-4000-8000-000000000001"
PROJECT_CODE = "VO00D260001"
NOW = "2026-12-16T01:00:00Z"


class _Authority:
    def resolve_subject_company(self, *, tenant_id, subject_id):
        value = {
            "schema_version": "eos.subject-company-authority.v1",
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "company_id": COMPANY_ID,
            "company_code": "NURI",
            "company_version": 2,
            "membership_id": "73000000-0000-4000-8000-000000000002",
            "membership_version": 3,
            "organization_lineage": [
                {
                    "org_unit_id": "73000000-0000-4000-8000-000000000003",
                    "org_unit_code": "NURI",
                    "org_unit_type": "COMPANY",
                    "version": 4,
                }
            ],
            "effective_at": NOW,
        }
        return {**value, "authority_hash": semantic_sha256_hash_ref(value)}

    def resolve_project_reference(
        self, *, tenant_id, subject_id, selector, project_code, project_name
    ):
        assert (tenant_id, subject_id) == (TENANT, SUBJECT)
        assert project_code == PROJECT_CODE or project_name == "Orion"
        result = {
            "schema_version": "eos.temporal-project-get.v1",
            "operation_id": PROJECT_GET_OPERATION,
            "selector": {
                "schema_version": "project-temporal-selector.v1",
                "mode": selector["mode"],
                "range_start": "2026-12-16T01:00:00.000000Z",
                "range_end": "2026-12-16T01:00:00.000000Z",
                "point_query": True,
                "business_timezone": "Asia/Seoul",
                "status_filter": ["ACTIVE"],
            },
            "item": {
                "project_code": PROJECT_CODE,
                "name": "Orion",
                "status": "ACTIVE",
                "start_date": "2026-01-01",
                "end_date": None,
                "currency": "KRW",
                "membership_role": "MEMBER",
                "authorized_as_of": NOW,
                "decision_ref": "sha256:" + "d" * 64,
            },
            "authority": {"fresh": True, "decided_at": NOW},
            "query_hash": "sha256:" + "a" * 64,
        }
        public = {
            key: value
            for key, value in result.items()
            if key != "result_hash"
        }
        return {**public, "result_hash": semantic_sha256_hash_ref(public)}


def _candidate(operation: str, parameters: dict[str, object]):
    return {
        "schema_version": "p65.intent_candidate.v1",
        "intent_label": operation,
        "suggested_execution_mode": "GENERAL_ANSWER",
        "entity_selectors": [],
        "parameter_candidates": [
            {"name": name, "value": value, "confidence": 0.98}
            for name, value in parameters.items()
        ],
        "clarification": {"required": False, "reasons": [], "questions": []},
        "confidence": 0.98,
    }


def _work_intent(operation: str):
    value = {
        "schema_version": "1.1",
        "work_intent_id": "71000000-0000-4000-8000-000000000003",
        "intent_revision": 1,
        "supersedes_work_intent_id": None,
        "execution_id": "71000000-0000-4000-8000-000000000002",
        "source": {
            "source_type": "PROMPT",
            "source_ref": "AE:INTERACTION:temporal-1",
            "actor_ref": f"OA:SUBJECT:{SUBJECT}",
            "received_at": NOW,
        },
        "execution_mode": "INTERACTIVE",
        "compatibility_execution_mode": "GENERAL_ANSWER",
        "project_ref": None,
        "intent_label": operation,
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
            "parameters": 0.98,
        },
        "provenance": {},
    }
    value["intent_hash"] = semantic_sha256_hash_ref(value)
    return validate_work_intent(value)


@pytest.mark.parametrize(
    ("operation", "parameters", "expected"),
    (
        (
            PROJECT_LIST_OPERATION,
            {"status_filter": "ACTIVE,HOLD", "limit": 25},
            {
                "tenant_id": TENANT,
                "requester_subject_id": SUBJECT,
                "temporal_selector_json": '{"mode":"CURRENT","status_filter":["ACTIVE","INACTIVE"]}',
                "limit": 25,
                "cursor": "__NONE__",
            },
        ),
        (
            PROJECT_GET_OPERATION,
            {"project_name": "Orion", "as_of": "2026-06-30"},
            {
                "tenant_id": TENANT,
                "requester_subject_id": SUBJECT,
                "project_code": PROJECT_CODE,
                "temporal_selector_json": '{"as_of":"2026-06-30","mode":"AS_OF"}',
            },
        ),
        (
            PROJECT_PNL_LIST_OPERATION,
            {"fiscal_year": 2026},
            {
                "tenant_id": TENANT,
                "company_id": COMPANY_ID,
                "requester_subject_id": SUBJECT,
                "temporal_selector_json": '{"fiscal_year":2026,"mode":"FISCAL_YEAR"}',
                "limit": 50,
                "cursor": "__NONE__",
            },
        ),
        (
            PROJECT_PNL_GET_OPERATION,
            {
                "project_code": PROJECT_CODE,
                "fiscal_year": 2026,
                "fiscal_month": 11,
            },
            {
                "tenant_id": TENANT,
                "company_id": COMPANY_ID,
                "requester_subject_id": SUBJECT,
                "project_code": PROJECT_CODE,
                "temporal_selector_json": '{"fiscal_month":11,"fiscal_year":2026,"mode":"FISCAL_MONTH"}',
                "projection_version": "__NONE__",
            },
        ),
    ),
)
def test_temporal_intents_bind_only_trusted_owner_arguments(
    operation: str, parameters: dict[str, object], expected: dict[str, object]
) -> None:
    activated = TemporalProjectIntentActivator(_Authority(), operation).activate(
        candidate=_candidate(operation, parameters),
        work_intent=_work_intent(operation),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )
    binding = validate_typed_operation_binding(
        activated.work_intent[TYPED_OPERATION_BINDING_FIELD]
    )
    assert binding["arguments"] == expected
    assert "decision_ref" not in str(binding)
    context = activated.context_resolver.resolve(
        SimpleNamespace(
            tenant_id=TENANT,
            principal_id=SUBJECT,
            agent_type="IA",
            source_type="IA_PROMPT",
        )
    )
    assert context.project_ref is None
    assert context.context_manifest[0]["kind"] == "EOS_TEMPORAL_STAGE_A_CONTRACT"
    if operation.startswith("FINANCE."):
        assert context.context_manifest[-1]["kind"] == "EOS_SUBJECT_COMPANY_AUTHORITY"


@pytest.mark.parametrize(
    "parameters",
    (
        {"status_filter": "close"},
        {"status_filter": "종료"},
        {"range_start": "2026-12-31", "range_end": "2026-01-01"},
        {"temporal_mode": "AS_OF"},
        {
            "temporal_mode": "FISCAL_YEAR",
            "fiscal_year": 2026,
            "as_of": "2026-12-17",
        },
    ),
)
def test_temporal_intent_ambiguity_requires_clarification(parameters) -> None:
    with pytest.raises(TemporalProjectIntentActivationError) as raised:
        TemporalProjectIntentActivator(_Authority(), PROJECT_LIST_OPERATION).activate(
            candidate=_candidate(PROJECT_LIST_OPERATION, parameters),
            work_intent=_work_intent(PROJECT_LIST_OPERATION),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert raised.value.user_safe is True
    assert raised.value.error_code == "TEMPORAL_PROJECT_CLARIFICATION_REQUIRED"


def test_model_supplied_company_authority_is_rejected() -> None:
    with pytest.raises(TemporalProjectIntentActivationError) as raised:
        TemporalProjectIntentActivator(
            _Authority(), PROJECT_PNL_LIST_OPERATION
        ).activate(
            candidate=_candidate(
                PROJECT_PNL_LIST_OPERATION,
                {"fiscal_year": 2026, "company_id": COMPANY_ID},
            ),
            work_intent=_work_intent(PROJECT_PNL_LIST_OPERATION),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert raised.value.error_code == "TEMPORAL_PROJECT_INTENT_INVALID"


def _owner_project_list() -> dict:
    result = {
        "schema_version": "eos.temporal-project-list.v1",
        "operation_id": PROJECT_LIST_OPERATION,
        "selector": {
            "schema_version": "project-temporal-selector.v1",
            "mode": "CURRENT",
            "range_start": NOW,
            "range_end": NOW,
            "point_query": True,
            "business_timezone": "Asia/Seoul",
            "status_filter": ["ACTIVE"],
        },
        "items": [
            {
                "project_code": PROJECT_CODE,
                "name": "Orion",
                "status": "ACTIVE",
                "start_date": "2026-01-01",
                "end_date": None,
                "currency": "KRW",
                "membership_role": "MEMBER",
                "authorized_as_of": NOW,
                "decision_ref": "sha256:" + "d" * 64,
            }
        ],
        "next_cursor": None,
        "omission_reason_codes": ["INCOMPLETE_LIFECYCLE_EVIDENCE"],
        "authority": {"fresh": True, "decided_at": NOW},
        "query_hash": "sha256:" + "a" * 64,
    }
    result["result_hash"] = semantic_sha256_hash_ref(
        {key: value for key, value in result.items() if key != "result_hash"}
    )
    return result


def test_temporal_workspace_summary_removes_internal_authority_and_is_strict() -> None:
    summary = build_temporal_read_summary(
        operation_id=PROJECT_LIST_OPERATION, owner_result=_owner_project_list()
    )
    assert summary["result_type"] == TEMPORAL_READ_RESULT_TYPE
    assert summary["summary"]["items"][0] == {
        "project_code": PROJECT_CODE,
        "project_name": "Orion",
        "status": "ACTIVE",
        "start_date": "2026-01-01",
        "end_date": None,
        "currency": "KRW",
        "membership_role": "MEMBER",
        "authorized_as_of": NOW,
        "period_label": None,
        "freshness": None,
        "reconciliation_status": None,
        "posted_revenue": None,
        "posted_direct_cost": None,
        "posted_allocated_cost": None,
        "posted_operating_result": None,
    }
    assert "decision_ref" not in str(summary)
    changed = deepcopy(summary)
    changed["summary"]["items"][0]["project_id"] = "private"
    with pytest.raises(BusinessResultSummaryError):
        admit_business_result_summary(changed, strict=True)


def test_http_authority_source_preserves_headers_and_selector_shapes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(200, json={"context": {"company_id": COMPANY_ID}})
        return httpx.Response(200, json={"item": {"project_code": PROJECT_CODE}})

    monkeypatch.setattr(
        temporal,
        "resolve_ae_outbound_service_token",
        lambda _token, *, audience: f"signed:{audience}",
    )
    source = temporal.HttpTemporalProjectAuthoritySource(
        "http://eos.local/", "bootstrap", transport=httpx.MockTransport(handler)
    )

    assert source.resolve_subject_company(
        tenant_id=TENANT, subject_id=SUBJECT
    ) == {"company_id": COMPANY_ID}
    assert source.resolve_project_reference(
        tenant_id=TENANT,
        subject_id=SUBJECT,
        selector={"mode": "CURRENT"},
        project_code=PROJECT_CODE,
        project_name=None,
    )["item"]["project_code"] == PROJECT_CODE
    source.resolve_project_reference(
        tenant_id=TENANT,
        subject_id=SUBJECT,
        selector={"mode": "CURRENT"},
        project_code=None,
        project_name="Orion",
    )
    source.resolve_project_reference(
        tenant_id=TENANT,
        subject_id=SUBJECT,
        selector={"mode": "CURRENT"},
        project_code=None,
        project_name=None,
    )

    assert requests[0].headers["authorization"] == "Bearer signed:nex-eos"
    assert requests[0].headers["x-nex-tenant-id"] == TENANT
    assert b'"project_code"' in requests[1].content
    assert b'"name_query"' in requests[2].content
    assert b'"project_code"' not in requests[3].content
    assert b'"name_query"' not in requests[3].content


@pytest.mark.parametrize(
    ("status", "payload", "expected_code", "retryable", "user_safe"),
    (
        (404, {"error_code": "NOT_FOUND"}, "TEMPORAL_PROJECT_CLARIFICATION_REQUIRED", False, True),
        (500, {"error_code": "EOS_DOWN"}, "EOS_DOWN", True, False),
        (200, [], "TEMPORAL_PROJECT_AUTHORITY_REJECTED", False, False),
    ),
)
def test_http_authority_source_rejects_owner_failures(
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    payload: object,
    expected_code: str,
    retryable: bool,
    user_safe: bool,
) -> None:
    monkeypatch.setattr(
        temporal,
        "resolve_ae_outbound_service_token",
        lambda token, *, audience: token,
    )
    source = temporal.HttpTemporalProjectAuthoritySource(
        "http://eos.local",
        "token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(status, json=payload)
        ),
    )
    with pytest.raises(TemporalProjectIntentActivationError) as raised:
        source.resolve_subject_company(tenant_id=TENANT, subject_id=SUBJECT)
    assert raised.value.error_code == expected_code
    assert raised.value.retryable is retryable
    assert raised.value.user_safe is user_safe


def test_http_authority_source_rejects_transport_and_non_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        temporal,
        "resolve_ae_outbound_service_token",
        lambda token, *, audience: token,
    )

    def disconnected(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    source = temporal.HttpTemporalProjectAuthoritySource(
        "http://eos.local", "token", transport=httpx.MockTransport(disconnected)
    )
    with pytest.raises(TemporalProjectIntentActivationError) as unavailable:
        source.resolve_subject_company(tenant_id=TENANT, subject_id=SUBJECT)
    assert unavailable.value.error_code == "TEMPORAL_PROJECT_AUTHORITY_UNAVAILABLE"
    assert unavailable.value.retryable is True

    malformed = temporal.HttpTemporalProjectAuthoritySource(
        "http://eos.local",
        "token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, content=b"not-json")
        ),
    )
    with pytest.raises(TemporalProjectIntentActivationError) as invalid:
        malformed.resolve_subject_company(tenant_id=TENANT, subject_id=SUBJECT)
    assert invalid.value.error_code == "TEMPORAL_PROJECT_INTENT_INVALID"


def test_temporal_http_activation_configuration_is_fail_closed() -> None:
    assert temporal.build_http_temporal_project_intent_activators({}) == {}
    with pytest.raises(TemporalProjectIntentActivationError) as raised:
        temporal.build_http_temporal_project_intent_activators(
            {"NEX_EOS_BASE_URL": "http://eos.local"}
        )
    assert raised.value.error_code == "TEMPORAL_PROJECT_CONFIGURATION_INCOMPLETE"
    activators = temporal.build_http_temporal_project_intent_activators(
        {
            "NEX_EOS_BASE_URL": "http://eos.local",
            "NEX_AE_TO_EOS_SERVICE_TOKEN": "token",
        }
    )
    assert set(activators) == temporal.TEMPORAL_OPERATIONS
    with pytest.raises(ValueError, match="unsupported"):
        TemporalProjectIntentActivator(_Authority(), "UNKNOWN")


@pytest.mark.parametrize(
    ("parameter_candidates", "expected_code"),
    (
        (None, "TEMPORAL_PROJECT_CLARIFICATION_REQUIRED"),
        (["invalid"], "TEMPORAL_PROJECT_INTENT_INVALID"),
        (
            [
                {"name": "limit", "value": 5, "confidence": 0.9},
                {"name": "limit", "value": 6, "confidence": 0.9},
            ],
            "TEMPORAL_PROJECT_INTENT_INVALID",
        ),
        (
            [{"name": "limit", "value": 5, "confidence": True}],
            "TEMPORAL_PROJECT_INTENT_INVALID",
        ),
    ),
)
def test_temporal_candidate_shape_is_strict(
    parameter_candidates: object, expected_code: str
) -> None:
    candidate = _candidate(PROJECT_LIST_OPERATION, {})
    candidate["parameter_candidates"] = parameter_candidates
    with pytest.raises(TemporalProjectIntentActivationError) as raised:
        TemporalProjectIntentActivator(_Authority(), PROJECT_LIST_OPERATION).activate(
            candidate=candidate,
            work_intent=_work_intent(PROJECT_LIST_OPERATION),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert raised.value.error_code == expected_code


def test_unknown_candidate_parameter_is_ignored_but_work_intent_must_match() -> None:
    candidate = _candidate(PROJECT_LIST_OPERATION, {"untrusted_hint": "ignored"})
    activated = TemporalProjectIntentActivator(
        _Authority(), PROJECT_LIST_OPERATION
    ).activate(
        candidate=candidate,
        work_intent=_work_intent(PROJECT_LIST_OPERATION),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )
    assert activated.work_intent["intent_label"] == PROJECT_LIST_OPERATION
    with pytest.raises(TemporalProjectIntentActivationError):
        TemporalProjectIntentActivator(_Authority(), PROJECT_LIST_OPERATION).activate(
            candidate=candidate,
            work_intent=_work_intent(PROJECT_GET_OPERATION),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )


@pytest.mark.parametrize(
    "execution_request",
    (
        SimpleNamespace(tenant_id="OTHER", principal_id=SUBJECT, agent_type="IA", source_type="IA_PROMPT"),
        SimpleNamespace(tenant_id=TENANT, principal_id="other", agent_type="IA", source_type="IA_PROMPT"),
        SimpleNamespace(tenant_id=TENANT, principal_id=SUBJECT, agent_type="UNKNOWN", source_type="CLAIMED_WORKITEM"),
        SimpleNamespace(tenant_id=TENANT, principal_id=SUBJECT, agent_type="IA", source_type="CLAIMED_WORKITEM"),
        SimpleNamespace(tenant_id=TENANT, principal_id=SUBJECT, agent_type="PA", source_type="IA_PROMPT"),
    ),
)
def test_temporal_context_rejects_execution_scope_drift(execution_request) -> None:
    activated = TemporalProjectIntentActivator(
        _Authority(), PROJECT_LIST_OPERATION
    ).activate(
        candidate=_candidate(PROJECT_LIST_OPERATION, {}),
        work_intent=_work_intent(PROJECT_LIST_OPERATION),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )
    with pytest.raises(TemporalProjectIntentActivationError):
        activated.context_resolver.resolve(execution_request)


def test_temporal_private_validation_helpers_cover_fail_closed_edges() -> None:
    company = dict(_Authority().resolve_subject_company(tenant_id=TENANT, subject_id=SUBJECT))
    for mutation in ("schema", "scope", "hash"):
        changed = deepcopy(company)
        if mutation == "schema":
            changed["extra"] = "forbidden"
        elif mutation == "scope":
            changed["subject_id"] = "other"
        else:
            changed["authority_hash"] = "sha256:" + "0" * 64
        with pytest.raises(TemporalProjectIntentActivationError):
            temporal._validate_company_context(
                changed, tenant_id=TENANT, subject_id=SUBJECT
            )

    invalid_values = (
        lambda: temporal._optional_project_code("bad"),
        lambda: temporal._optional_text("x" * 4, "value", 3),
        lambda: temporal._date_text("as_of", "2026/12/16"),
        lambda: temporal._bounded_int("limit", True, 1, 100),
        lambda: temporal._bounded_int("limit", "many", 1, 100),
        lambda: temporal._bounded_int("limit", 101, 1, 100),
        lambda: temporal._status_filter([]),
        lambda: temporal._status_filter("UNKNOWN"),
    )
    for invoke in invalid_values:
        with pytest.raises(TemporalProjectIntentActivationError):
            invoke()
    assert temporal._optional_text("   ", "value", 3) is None
    assert temporal._status_filter(["ACTIVE", "ACTIVE"]) == ["ACTIVE"]
