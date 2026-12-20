from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api import prompts
from nex_ae_api.organization_resource_read import (
    AeOrganizationResourceReadError,
    HttpEosOrganizationResourceReadClient,
    _resource_item,
    _user_projection,
    register_organization_resource_read_routes,
)
from nex_ae_api.project_temporal_read import _project_list
from nex_ae_api.temporal_project_intent_activation import (
    BUSINESS_PROPOSAL_GET_OPERATION,
    BUSINESS_PROPOSAL_LIST_OPERATION,
    FINANCE_VOUCHER_GET_OPERATION,
    FINANCE_VOUCHER_LIST_OPERATION,
    PROJECT_GET_OPERATION,
    PROJECT_LIST_OPERATION,
    PROJECT_PNL_LIST_OPERATION,
    TEMPORAL_OPERATIONS,
    TemporalProjectIntentActivationError,
    TemporalProjectIntentActivator,
    _activate_work_intent,
    _optional_bool,
    _organization_scope,
    _required_reference,
    _resource_selector,
    _selector,
    _timestamp_text,
)
from nex_ae_api.typed_operation_binding import TYPED_OPERATION_BINDING_FIELD
from nex_ae_api.work_intent import validate_work_intent
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TENANT = "VO00"
SUBJECT = "41063541"
COMPANY_ID = "73000000-0000-4000-8000-000000000001"
NOW = "2026-12-20T01:00:00Z"
HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64


class _Authority:
    def resolve_subject_company(self, *, tenant_id, subject_id):
        value = {
            "schema_version": "eos.subject-company-authority.v1",
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "company_id": COMPANY_ID,
            "company_code": "NURI",
            "company_version": 1,
            "membership_id": "73000000-0000-4000-8000-000000000002",
            "membership_version": 1,
            "organization_lineage": [],
            "effective_at": NOW,
        }
        return {**value, "authority_hash": semantic_sha256_hash_ref(value)}

    def resolve_project_reference(self, **_kwargs):
        raise AssertionError("Project resolution is not used by list operations")


def _candidate(operation: str, values: dict[str, object]):
    return {
        "intent_label": operation,
        "parameter_candidates": [
            {"name": name, "value": value, "confidence": 0.98}
            for name, value in values.items()
        ],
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
            "source_ref": "AE:INTERACTION:yb8-1",
            "actor_ref": f"OA:SUBJECT:{SUBJECT}",
            "received_at": NOW,
        },
        "execution_mode": "INTERACTIVE",
        "compatibility_execution_mode": "GENERAL_ANSWER",
        "project_ref": None,
        "intent_label": operation,
        "goal": "Answer the admitted request.",
        "work_class": "QUERY",
        "required_capability_hints": ["AE.CHAT.COMPATIBILITY"],
        "entity_selectors": [],
        "parameter_candidates": [],
        "constraints": [],
        "completion_criteria": [
            {
                "criterion_id": "C1",
                "description": "Return a result.",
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
    ("operation", "identity_name"),
    (
        (BUSINESS_PROPOSAL_LIST_OPERATION, None),
        (BUSINESS_PROPOSAL_GET_OPERATION, "proposal_no"),
        (FINANCE_VOUCHER_LIST_OPERATION, None),
        (FINANCE_VOUCHER_GET_OPERATION, "voucher_no"),
    ),
)
def test_organization_resource_intents_bind_only_business_selectors(
    operation: str, identity_name: str | None
) -> None:
    values: dict[str, object] = {
        "scope_mode": "LED_ORGANIZATION",
        "organization_hint": "기술연구소",
        "member_hint": "장수빈",
        "roster_time_mode": "DURING",
        "range_start": "2026-11-01",
        "range_end": "2026-11-30",
        "resource_states": "SUBMITTED,APPROVED",
    }
    if identity_name is not None:
        values[identity_name] = (
            "BP-2026-0001" if "proposal" in identity_name else "VC-2026-0001"
        )
    result = TemporalProjectIntentActivator(_Authority(), operation).activate(
        candidate=_candidate(operation, values),
        work_intent=_work_intent(operation),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )
    arguments = result.work_intent[TYPED_OPERATION_BINDING_FIELD]["arguments"]
    assert "resource_selector_json" in arguments
    assert "organization_scope_json" in arguments
    assert "organization_id" not in str(arguments)
    assert "receipt" not in str(arguments)
    context = result.context_resolver.resolve(
        SimpleNamespace(
            tenant_id=TENANT,
            principal_id=SUBJECT,
            agent_type="IA",
            source_type="IA_PROMPT",
        )
    )
    assert context.context_manifest[-1]["kind"] == "EOS_ORGANIZATION_SCOPE_SELECTOR"


def test_self_compatibility_and_organization_clarification_are_fail_closed() -> None:
    self_result = TemporalProjectIntentActivator(
        _Authority(), PROJECT_LIST_OPERATION
    ).activate(
        candidate=_candidate(PROJECT_LIST_OPERATION, {"scope_mode": "SELF"}),
        work_intent=_work_intent(PROJECT_LIST_OPERATION),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )
    arguments = self_result.work_intent[TYPED_OPERATION_BINDING_FIELD]["arguments"]
    assert "organization_scope_json" not in arguments

    with pytest.raises(TemporalProjectIntentActivationError) as raised:
        TemporalProjectIntentActivator(
            _Authority(), BUSINESS_PROPOSAL_LIST_OPERATION
        ).activate(
            candidate=_candidate(
                BUSINESS_PROPOSAL_LIST_OPERATION,
                {"range_start": "2026-01-01", "range_end": "2026-12-31"},
            ),
            work_intent=_work_intent(BUSINESS_PROPOSAL_LIST_OPERATION),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert raised.value.user_safe is True
    assert len(TEMPORAL_OPERATIONS) == 8


def _scope():
    return {
        "root_org_unit_code": "RND",
        "selector": {"scope_mode": "LED_ORGANIZATION", "roster_time_mode": "CURRENT"},
        "selected_member": {"account": "41063541", "display_name": "장수빈"},
        "authorized_subject_count": 4,
        "receipt_hash": HASH_A,
    }


def _proposal_owner():
    return {
        "schema_version": "eos.organization-proposal-list.v1",
        "operation_id": BUSINESS_PROPOSAL_LIST_OPERATION,
        "scope_mode": "LED_ORGANIZATION",
        "resource_period": {
            "period_start": "2026-11-01T00:00:00+00:00",
            "period_end": "2026-12-01T00:00:00+00:00",
            "states": ["SUBMITTED", "APPROVED"],
        },
        "organization_scope": _scope(),
        "items": [
            {
                "proposal_no": "BP-2026-0001",
                "revision_no": 1,
                "document_type": "EXPENSE_PROPOSAL",
                "title": "11월 비용 품의",
                "state": "APPROVED",
                "project_codes": ["VO00D260001"],
                "requested_amount": "100000.0000",
                "currency": "KRW",
                "submitted_at": "2026-11-10T01:00:00+00:00",
                "decided_at": "2026-11-11T01:00:00+00:00",
                "submission_evidence_hash": HASH_A,
            }
        ],
        "next_cursor": None,
        "authority": {
            "current_authorization_revision": HASH_A,
            "organization_scope_receipt_hash": HASH_B,
            "fresh": True,
        },
        "query_hash": HASH_A,
        "result_hash": HASH_B,
    }


def test_public_facade_uses_session_scope_and_removes_authority_receipts(
    monkeypatch,
) -> None:
    captured: list[dict[str, object]] = []

    class Client:
        def read(self, **kwargs):
            captured.append(kwargs)
            return {
                "schema_version": "ae.organization-resource-read.v1",
                "operation_id": BUSINESS_PROPOSAL_LIST_OPERATION,
                "items": [],
            }

    monkeypatch.setattr(
        "nex_ae_api.organization_resource_read.authorize_ae_facade_route_request",
        lambda *_args, **_kwargs: SimpleNamespace(
            browser_context=SimpleNamespace(tenant_id=TENANT, user_id=SUBJECT)
        ),
    )
    app = FastAPI()
    register_organization_resource_read_routes(app, eos_client=Client())
    response = TestClient(app).post(
        "/api/v2/business-proposals:temporal-list",
        json={
            "resource_selector": {
                "period_start": "2026-11-01T00:00:00+00:00",
                "period_end": "2026-12-01T00:00:00+00:00",
            },
            "organization_scope": {
                "scope_mode": "LED_ORGANIZATION",
                "roster_time_mode": "CURRENT",
            },
        },
    )
    assert response.status_code == 200
    assert captured[0]["tenant_id"] == TENANT
    assert captured[0]["subject_id"] == SUBJECT


def test_http_projection_is_user_safe_and_workspace_ready(monkeypatch) -> None:
    monkeypatch.setattr(
        "nex_ae_api.organization_resource_read.resolve_ae_outbound_service_token",
        lambda _token, *, audience: f"token:{audience}",
    )
    client = HttpEosOrganizationResourceReadClient(
        "https://eos.internal",
        "service-token",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=_proposal_owner())
        ),
    )
    result = client.read(
        operation_id=BUSINESS_PROPOSAL_LIST_OPERATION,
        tenant_id=TENANT,
        subject_id=SUBJECT,
        request_id="yb8",
        payload={
            "resource_selector": _proposal_owner()["resource_period"],
            "organization_scope": {
                "scope_mode": "LED_ORGANIZATION",
                "roster_time_mode": "CURRENT",
            },
        },
    )
    assert result["items"][0]["title"] == "11월 비용 품의"
    assert "receipt_hash" not in str(result["organization_scope"])
    assert "submission_evidence_hash" not in str(result)
    assert (
        result["workspace_summary"]["summary"]["items"][0]["resource_kind"]
        == "BUSINESS_PROPOSAL"
    )


def test_http_resource_client_fails_closed_across_transport_and_response_drift(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        "nex_ae_api.organization_resource_read.resolve_ae_outbound_service_token",
        lambda _token, *, audience: f"token:{audience}",
    )
    client = HttpEosOrganizationResourceReadClient(
        "https://eos.internal",
        "service-token",
        transport=httpx.MockTransport(
            lambda request: (_ for _ in ()).throw(
                httpx.ConnectError("unavailable", request=request)
            )
        ),
    )
    with pytest.raises(ValueError, match="unsupported"):
        client.read(
            operation_id="UNKNOWN.OPERATION",
            tenant_id=TENANT,
            subject_id=SUBJECT,
            request_id="yb8-unsupported",
            payload={},
        )
    with pytest.raises(AeOrganizationResourceReadError) as unavailable:
        client.read(
            operation_id=BUSINESS_PROPOSAL_LIST_OPERATION,
            tenant_id=TENANT,
            subject_id=SUBJECT,
            request_id="yb8-unavailable",
            payload={},
        )
    assert unavailable.value.retryable is True

    responses = iter(
        (
            httpx.Response(200, content=b"not-json"),
            httpx.Response(200, json=[]),
            httpx.Response(503, json={"error_code": "eos.degraded"}),
            httpx.Response(200, json={"schema_version": "wrong"}),
        )
    )
    client = HttpEosOrganizationResourceReadClient(
        "https://eos.internal",
        "service-token",
        transport=httpx.MockTransport(lambda _request: next(responses)),
    )
    for expected in (
        "ae.organization_resource_response_invalid",
        "ae.organization_resource_response_invalid",
        "eos.degraded",
        "ae.organization_resource_response_invalid",
    ):
        with pytest.raises(AeOrganizationResourceReadError) as raised:
            client.read(
                operation_id=BUSINESS_PROPOSAL_LIST_OPERATION,
                tenant_id=TENANT,
                subject_id=SUBJECT,
                request_id="yb8-invalid",
                payload={},
            )
        assert raised.value.error_code == expected


def test_public_facade_preserves_auth_problem_and_owner_failure(monkeypatch) -> None:
    class Client:
        def read(self, **_kwargs):
            raise AeOrganizationResourceReadError(
                "ae.organization_resource_unavailable",
                "Unavailable.",
                retryable=True,
            )

    app = FastAPI()
    register_organization_resource_read_routes(app, eos_client=Client())
    browser = TestClient(app)

    monkeypatch.setattr(
        "nex_ae_api.organization_resource_read.authorize_ae_facade_route_request",
        lambda *_args, **_kwargs: SimpleNamespace(browser_context=None),
    )
    denied = browser.post(
        "/api/v2/business-proposals:temporal-list",
        json={"resource_selector": {}, "organization_scope": {}},
    )
    assert denied.status_code == 403

    monkeypatch.setattr(
        "nex_ae_api.organization_resource_read.authorize_ae_facade_route_request",
        lambda *_args, **_kwargs: SimpleNamespace(
            browser_context=SimpleNamespace(tenant_id=TENANT, user_id=SUBJECT)
        ),
    )
    failed = browser.post(
        "/api/v2/business-proposals:temporal-list",
        json={"resource_selector": {}, "organization_scope": {}},
    )
    assert failed.status_code == 503
    assert failed.json()["error_code"] == "ae.organization_resource_unavailable"


def test_organization_project_projection_hides_receipts_and_evidence() -> None:
    selector = {
        "schema_version": "project-temporal-selector.v1",
        "mode": "CURRENT",
        "range_start": NOW,
        "range_end": NOW,
        "point_query": True,
        "business_timezone": "Asia/Seoul",
        "status_filter": ["ACTIVE"],
    }
    result = _project_list(
        {
            "schema_version": "eos.organization-project-list.v1",
            "operation_id": PROJECT_LIST_OPERATION,
            "scope_mode": "LED_ORGANIZATION",
            "selector": selector,
            "organization_scope": _scope(),
            "items": [
                {
                    "project_code": "VO00D260001",
                    "name": "Orion",
                    "status": "ACTIVE",
                    "start_date": "2026-01-01",
                    "end_date": None,
                    "currency": "KRW",
                    "matched_member_count": 2,
                    "matched_roles": ["MEMBER"],
                    "authorized_as_of": NOW,
                    "organization_project_evidence_hash": HASH_A,
                }
            ],
            "next_cursor": None,
            "omission_reason_codes": [],
            "authority": {"fresh": True},
            "query_hash": HASH_A,
            "result_hash": HASH_B,
        }
    )
    assert result["items"][0]["matched_member_count"] == 2
    assert "receipt_hash" not in str(result)
    assert "evidence_hash" not in str(result)


def test_active_prompt_v22_covers_all_eight_operations_and_no_internal_authority() -> (
    None
):
    seed = next(
        item
        for item in prompts.AE_PROMPT_SEEDS
        if item.binding_key == prompts.AE_INTENT_RESOLUTION_BINDING
    )
    assert seed.version == "v22"
    assert len(seed.metadata["temporal_project_reads"]) == 8
    assert "BUSINESS.PROPOSAL.LIST" in seed.content
    assert "FINANCE.VOUCHER.GET" in seed.content
    assert "Never emit organization UUID" in seed.content
    assert "roster_period_start" in seed.content


def test_pnl_organization_intent_keeps_company_authority_server_derived() -> None:
    result = TemporalProjectIntentActivator(
        _Authority(), PROJECT_PNL_LIST_OPERATION
    ).activate(
        candidate=_candidate(
            PROJECT_PNL_LIST_OPERATION,
            {
                "scope_mode": "LED_ORGANIZATION",
                "roster_time_mode": "DURING",
                "fiscal_year": 2026,
            },
        ),
        work_intent=_work_intent(PROJECT_PNL_LIST_OPERATION),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )
    arguments = result.work_intent[TYPED_OPERATION_BINDING_FIELD]["arguments"]
    assert arguments["company_id"] == COMPANY_ID
    assert "organization_scope_json" in arguments


@pytest.mark.parametrize(
    ("value", "default", "expected"),
    (
        (None, True, True),
        ("", False, False),
        (True, False, True),
        ("yes", False, True),
        ("0", True, False),
    ),
)
def test_organization_selector_boolean_contract(
    value: object, default: bool, expected: bool
) -> None:
    assert _optional_bool(value, default=default) is expected


def test_organization_selector_rejects_invalid_boolean_and_reference() -> None:
    with pytest.raises(TemporalProjectIntentActivationError):
        _optional_bool("sometimes", default=True)
    with pytest.raises(TemporalProjectIntentActivationError):
        _required_reference(None, "proposal_no")
    with pytest.raises(TemporalProjectIntentActivationError):
        _required_reference("invalid value", "proposal_no")
    assert _required_reference("BP-2026/0001", "proposal_no") == "BP-2026/0001"


def test_resource_period_and_timestamp_boundaries_are_fail_closed() -> None:
    with pytest.raises(TemporalProjectIntentActivationError):
        _resource_selector({"range_start": "2026-01-01"})
    with pytest.raises(TemporalProjectIntentActivationError):
        _resource_selector({"range_start": "2026-02-01", "range_end": "2026-01-01"})
    with pytest.raises(TemporalProjectIntentActivationError):
        _resource_selector(
            {
                "range_start": "2026-01-01",
                "range_end": "2026-01-31",
                "resource_states": [],
            }
        )
    selector = _resource_selector(
        {
            "range_start": "2026-01-01",
            "range_end": "2026-01-31",
            "resource_states": ["submitted", "submitted", "approved"],
        }
    )
    assert selector["states"] == ["SUBMITTED", "APPROVED"]
    assert _timestamp_text("2026-01-01T05:00:00+00:00", end_boundary=True).endswith(
        "+00:00"
    )
    assert _timestamp_text("2026-01-31", end_boundary=True).startswith("2026-02-01")


def test_temporal_selector_modes_cover_current_and_historical_periods() -> None:
    assert _selector({}) == {"mode": "CURRENT"}
    assert _selector({"as_of": "2026-01-31"})["mode"] == "AS_OF"
    assert _selector({"fiscal_year": 2026})["fiscal_year"] == 2026
    assert _selector({"fiscal_year": 2026, "fiscal_month": 12})["fiscal_month"] == 12
    with pytest.raises(TemporalProjectIntentActivationError):
        _selector({"temporal_mode": "UNKNOWN"})
    with pytest.raises(TemporalProjectIntentActivationError):
        _selector({"temporal_mode": "DATE_RANGE", "range_start": "2026-01-01"})


def test_organization_scope_current_as_of_and_during_contracts() -> None:
    selector = _selector({"fiscal_year": 2026})
    current = _organization_scope(
        {"scope_mode": "LED_ORGANIZATION", "include_descendants": "false"},
        selector=selector,
        required=False,
    )
    assert current == {
        "scope_mode": "LED_ORGANIZATION",
        "roster_time_mode": "CURRENT",
        "include_descendants": False,
    }
    as_of = _organization_scope(
        {
            "scope_mode": "LED_ORGANIZATION",
            "roster_time_mode": "AS_OF",
            "as_of": "2026-01-31",
        },
        selector=selector,
        required=False,
    )
    assert as_of["as_of"] == "2026-01-31T23:59:59+00:00"
    during_year = _organization_scope(
        {"scope_mode": "LED_ORGANIZATION", "roster_time_mode": "DURING"},
        selector=selector,
        required=False,
    )
    assert during_year["period_end"] == "2027-01-01T00:00:00+00:00"
    during_month = _organization_scope(
        {"scope_mode": "LED_ORGANIZATION", "roster_time_mode": "DURING"},
        selector=_selector({"fiscal_year": 2026, "fiscal_month": 12}),
        required=False,
    )
    assert during_month["period_end"] == "2027-01-01T00:00:00+00:00"
    explicit = _organization_scope(
        {
            "scope_mode": "LED_ORGANIZATION",
            "roster_period_start": "2026-12-20T09:29:55Z",
            "roster_period_end": "2026-12-20T09:30:00Z",
        },
        selector=_selector({"range_start": "2026-12-01", "range_end": "2026-12-20"}),
        required=False,
    )
    assert explicit["period_start"] == "2026-12-20T09:29:55.000000+00:00"
    assert explicit["period_end"] == "2026-12-20T09:30:00.000000+00:00"
    assert explicit["roster_time_mode"] == "DURING"


@pytest.mark.parametrize(
    "parameters",
    (
        {
            "scope_mode": "LED_ORGANIZATION",
            "roster_as_of": "2026-12-20T09:30:00Z",
            "roster_period_start": "2026-12-20T09:29:55Z",
            "roster_period_end": "2026-12-20T09:30:00Z",
        },
        {
            "scope_mode": "LED_ORGANIZATION",
            "roster_time_mode": "CURRENT",
            "roster_period_start": "2026-12-20T09:29:55Z",
            "roster_period_end": "2026-12-20T09:30:00Z",
        },
    ),
)
def test_explicit_roster_time_rejects_conflicting_modes(
    parameters: dict[str, object],
) -> None:
    with pytest.raises(TemporalProjectIntentActivationError):
        _organization_scope(
            parameters,
            selector=_selector(
                {"range_start": "2026-12-01", "range_end": "2026-12-20"}
            ),
            required=False,
        )


@pytest.mark.parametrize(
    "parameters",
    (
        {"scope_mode": "SELF"},
        {"scope_mode": "UNKNOWN"},
        {"scope_mode": "LED_ORGANIZATION", "roster_time_mode": "LATER"},
        {"scope_mode": "LED_ORGANIZATION", "roster_time_mode": "AS_OF"},
    ),
)
def test_required_organization_scope_rejects_incomplete_selectors(
    parameters: dict[str, object],
) -> None:
    with pytest.raises(TemporalProjectIntentActivationError):
        _organization_scope(parameters, selector={"mode": "CURRENT"}, required=True)


def test_work_intent_activation_rejects_invalid_constraint_storage() -> None:
    work_intent = dict(_work_intent(PROJECT_LIST_OPERATION))
    work_intent["constraints"] = "not-a-list"
    with pytest.raises(TemporalProjectIntentActivationError):
        _activate_work_intent(
            work_intent,
            capability_id=PROJECT_LIST_OPERATION,
            arguments={"tenant_id": TENANT},
        )


def test_resource_projection_supports_voucher_detail_and_rejects_malformed_items() -> (
    None
):
    voucher = _resource_item(
        FINANCE_VOUCHER_GET_OPERATION,
        {
            "voucher_no": "VC-2026-0001",
            "journal": {"journal_no": "J-1", "secret": "drop"},
            "journal_lineage": {
                "journal_no": "J-1",
                "line_count": 2,
                "private": "drop",
            },
            "lines": [
                {
                    "line_no": 1,
                    "account_code": "811100",
                    "account_name": "복리후생비",
                    "debit": "10000.0000",
                    "private": "drop",
                },
                "drop",
            ],
        },
    )
    assert voucher["journal"] == {
        "journal_no": "J-1",
        "posting_date": None,
        "posted_at": None,
    }
    assert len(voucher["lines"]) == 1
    assert "private" not in str(voucher)
    with pytest.raises(AeOrganizationResourceReadError):
        _resource_item(PROJECT_GET_OPERATION, "invalid")


@pytest.mark.parametrize(
    "mutation",
    (
        {"operation_id": FINANCE_VOUCHER_LIST_OPERATION},
        {"authority": {"fresh": False}},
        {"items": "invalid"},
    ),
)
def test_user_projection_rejects_mismatched_or_stale_owner_results(
    mutation: dict[str, object],
) -> None:
    value = _proposal_owner()
    value.update(mutation)
    with pytest.raises((AeOrganizationResourceReadError, ValueError)):
        _user_projection(BUSINESS_PROPOSAL_LIST_OPERATION, value)
