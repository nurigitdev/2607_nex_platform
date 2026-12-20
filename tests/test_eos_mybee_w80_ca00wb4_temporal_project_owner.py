from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos.project_temporal_api import register_project_temporal_routes
from nex_eos.project_temporal_owner import (
    EosTemporalProjectOwnerError,
    EosTemporalProjectOwnerService,
    HttpOaHistoricalProjectDecisionBatchSource,
)
from nex_eos.project_temporal_query import EosTemporalProjectCursorCodec
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TENANT = "T001"
SUBJECT = "employee-001"
REVISION = "sha256:" + "a" * 64
OLD_REVISION = "sha256:" + "b" * 64
SECRET = b"w80-ca00wb4-temporal-project-cursor-secret"
NOW = datetime(2026, 12, 16, 3, 4, 5, tzinfo=UTC)


def _candidate(*, suffix: int, member_from: str = "2026-01-01T00:00:00+00:00"):
    code = f"T001D26{suffix:04d}"
    return {
        "project": {
            "project_id": f"a1000000-0000-4000-8000-{suffix:012d}",
            "project_code": code,
            "name": f"Project {suffix}",
            "status": "ACTIVE",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
            "currency": "KRW",
            "version": 1,
        },
        "membership_evidence": {
            "range_start": "2026-01-01T00:00:00+00:00",
            "range_end": "2027-01-01T00:00:00+00:00",
            "point_query": False,
            "outcome": "FOUND",
            "intervals": [
                {
                    "valid_from": member_from,
                    "valid_to": None,
                    "project_role": "MEMBER",
                }
            ],
            "evidence_hash": "sha256:" + f"{suffix:x}" * 64,
        },
        "lifecycle_evidence": {
            "outcome": "FOUND",
            "states": ["ACTIVE"],
            "intervals": [
                {
                    "valid_from": "2026-02-01T00:00:00+00:00",
                    "valid_to": None,
                    "state": "ACTIVE",
                }
            ],
            "evidence_hash": "sha256:" + f"{suffix + 2:x}" * 64,
        },
    }


class FakeQuery:
    def __init__(self, candidates=None):
        self.candidates = list(candidates or [])
        self.list_calls = []
        self.point_calls = []

    def list_candidates(self, **request):
        self.list_calls.append(request)
        selector = {
            "schema_version": "project-temporal-selector.v1",
            "mode": "DATE_RANGE",
            "range_start": "2026-01-01T00:00:00.000000+00:00",
            "range_end": "2027-01-01T00:00:00.000000+00:00",
            "point_query": False,
            "business_timezone": "Asia/Seoul",
            "status_filter": ["ACTIVE"],
        }
        return {
            "schema_version": "eos.temporal-project-candidates.v1",
            "selector": selector,
            "selector_hash": semantic_sha256_hash_ref(selector),
            "query_hash": "sha256:" + "d" * 64,
            "items": self.candidates,
            "next_cursor": None,
            "diagnostics": [{"reason_code": "INCOMPLETE_LIFECYCLE_EVIDENCE"}],
        }

    def get_candidate(self, **request):
        result = self.list_candidates(**request)
        return {
            **result,
            "item": self.candidates[0] if self.candidates else None,
        }

    def resolve_membership_point_evidence(self, **request):
        self.point_calls.append(request)
        semantics = {
            "tenant_id": request["tenant_id"],
            "project_id": request["project_id"],
            "subject_id": request["subject_id"],
            "range_start": request["as_of"].isoformat(timespec="microseconds"),
            "range_end": request["as_of"].isoformat(timespec="microseconds"),
            "point_query": True,
            "outcome": "FOUND",
            "intervals": [],
            "maximum_source_version": 1,
        }
        return {
            "schema_version": "eos.project_membership_point_evidence.v1",
            **semantics,
            "as_of": request["as_of"].isoformat(timespec="microseconds"),
            "evidence_ref": "eos.project-membership-history:T001:project:subject:v1",
            "evidence_hash": semantic_sha256_hash_ref(semantics),
        }


class FakeDecisions:
    def __init__(self, *, denied=(), revision=REVISION):
        self.denied = set(denied)
        self.revision = revision
        self.requests = []

    def decide_batch(self, request):
        self.requests.append(request)
        decisions = []
        for item in request["items"]:
            allowed = item["project_code"] not in self.denied
            decision = {
                "decision_schema_version": "oa.project_historical_decision.v1",
                "decision": "ALLOW" if allowed else "DENY",
                "decision_mode": "HISTORICAL_SELF",
                "tenant_id": request["tenant_id"],
                "subject_id": request["subject_id"],
                "project_code": item["project_code"],
                "action": request["action"],
                "as_of": item["as_of"],
                "historical_project_role": "MEMBER" if allowed else None,
                "project_state_at_time": "ACTIVE" if allowed else None,
                "membership_interval_from": item["as_of"] if allowed else None,
                "membership_interval_to": None,
                "membership_source_version": 1 if allowed else None,
                "membership_evidence_ref": item["membership_evidence_ref"],
                "membership_evidence_hash": item["membership_evidence_hash"],
                "oa_snapshot_ref": "oa.snapshot:1" if allowed else None,
                "oa_snapshot_hash": "sha256:" + "c" * 64 if allowed else None,
                "current_authorization_revision": self.revision,
                "privacy_policy_ref": None,
                "reason_code": "ALLOW" if allowed else "OA_HISTORY_DIVERGED",
                "correlation_id": request["correlation_id"],
                "decided_at": "2026-12-16T03:04:06.000000+00:00",
            }
            decision["allowed"] = allowed
            decision["decision_ref"] = semantic_sha256_hash_ref(decision)
            decisions.append(decision)
        return {
            "batch_schema_version": "oa.project_historical_decision_batch.v1",
            "tenant_id": request["tenant_id"],
            "subject_id": request["subject_id"],
            "action": request["action"],
            "temporal_mode": "HISTORICAL_SELF",
            "minimum_source_version": 1,
            "current_authorization_revision": self.revision,
            "decision_refs": [item["decision_ref"] for item in decisions],
            "correlation_id": request["correlation_id"],
            "decided_at": "2026-12-16T03:04:06.000000+00:00",
            "decisions": decisions,
            "batch_ref": "sha256:" + "e" * 64,
        }


def _owner(query, decisions):
    return EosTemporalProjectOwnerService(
        query_service=query,
        cursor_codec=EosTemporalProjectCursorCodec(SECRET),
        decision_source=decisions,
        clock=lambda: NOW,
    )


def test_list_uses_one_oa_batch_filters_denials_and_emits_no_internal_identity():
    query = FakeQuery([_candidate(suffix=1), _candidate(suffix=2)])
    decisions = FakeDecisions(denied={"T001D260002"})

    result = _owner(query, decisions).list_projects(
        tenant_id=TENANT,
        subject_id=SUBJECT,
        selector={
            "mode": "DATE_RANGE",
            "range_start": "2026-01-01",
            "range_end": "2027-01-01",
            "status_filter": ["ACTIVE"],
        },
        limit=10,
        cursor=None,
        correlation_id="wb4-list",
    )

    assert [item["project_code"] for item in result["items"]] == ["T001D260001"]
    assert result["omission_reason_codes"] == [
        "INCOMPLETE_LIFECYCLE_EVIDENCE",
        "OA_HISTORY_DIVERGED",
    ]
    assert len(decisions.requests) == 1
    assert len(query.list_calls) == 2
    assert query.point_calls[0]["as_of"] == datetime(2026, 2, 1, tzinfo=UTC)
    assert "project_id" not in str(result)
    assert "membership_evidence" not in str(result)
    assert result["authority"]["current_authorization_revision"] == REVISION
    assert result["query_hash"].startswith("sha256:")
    assert result["result_hash"].startswith("sha256:")


def test_get_returns_project_code_projection_and_denial_is_not_found():
    query = FakeQuery([_candidate(suffix=1)])
    result = _owner(query, FakeDecisions()).get_project(
        tenant_id=TENANT,
        subject_id=SUBJECT,
        selector={"mode": "CURRENT", "status_filter": ["ACTIVE"]},
        project_code="T001D260001",
        name_query=None,
        correlation_id="wb4-get",
    )
    assert result["item"]["project_code"] == "T001D260001"
    assert "project_id" not in str(result)

    with pytest.raises(EosTemporalProjectOwnerError) as denied:
        _owner(query, FakeDecisions(denied={"T001D260001"})).get_project(
            tenant_id=TENANT,
            subject_id=SUBJECT,
            selector={"mode": "CURRENT", "status_filter": ["ACTIVE"]},
            project_code="T001D260001",
            name_query=None,
            correlation_id="wb4-get-denied",
        )
    assert denied.value.status_code == 404


def test_cursor_rejects_changed_current_authority_revision():
    codec = EosTemporalProjectCursorCodec(SECRET)
    cursor = codec.encode(
        tenant_id=TENANT,
        subject_id=SUBJECT,
        selector_hash="sha256:" + "f" * 64,
        authority_revision=OLD_REVISION,
        last_project_code="T001D260001",
        selector_mode="DATE_RANGE",
        snapshot_at=NOW,
    )
    query = FakeQuery([_candidate(suffix=2)])

    with pytest.raises(EosTemporalProjectOwnerError) as changed:
        _owner(query, FakeDecisions(revision=REVISION)).list_projects(
            tenant_id=TENANT,
            subject_id=SUBJECT,
            selector={"mode": "DATE_RANGE", "range_start": "2026-01-01", "range_end": "2027-01-01"},
            limit=10,
            cursor=cursor,
            correlation_id="wb4-cursor",
        )
    assert changed.value.error_code == "TEMPORAL_PROJECT_CURSOR_AUTHORITY_CHANGED"


def test_empty_candidate_list_does_not_call_oa_or_leak_hidden_count():
    query = FakeQuery([])
    decisions = FakeDecisions()
    result = _owner(query, decisions).list_projects(
        tenant_id=TENANT,
        subject_id=SUBJECT,
        selector=None,
        limit=10,
        cursor=None,
        correlation_id="wb4-empty",
    )
    assert result["items"] == []
    assert result["authority"]["fresh"] is False
    assert decisions.requests == []
    assert "total" not in result


def test_http_oa_batch_source_admits_canonical_response_and_fails_closed():
    request = {
        "tenant_id": TENANT,
        "subject_id": SUBJECT,
        "action": "project:project:read",
        "temporal_mode": "HISTORICAL_SELF",
        "minimum_source_version": 1,
        "correlation_id": "wb4-http",
        "items": [],
    }

    def handler(http_request: httpx.Request) -> httpx.Response:
        assert http_request.headers["x-service-id"] == "nex-eos"
        return httpx.Response(
            200,
            json={
                "response_schema_version": "oa.project_historical_decision_batch_response.v1",
                "batch_decision": {"batch_schema_version": "oa.project_historical_decision_batch.v1"},
            },
        )

    source = HttpOaHistoricalProjectDecisionBatchSource(
        base_url="https://oa.internal",
        service_token="signed-token",
        transport=httpx.MockTransport(handler),
    )
    assert source.decide_batch(request)["batch_schema_version"].endswith(".v1")

    malformed = HttpOaHistoricalProjectDecisionBatchSource(
        base_url="https://oa.internal",
        service_token="signed-token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, json={"unexpected": True})
        ),
    )
    with pytest.raises(EosTemporalProjectOwnerError) as invalid:
        malformed.decide_batch(request)
    assert invalid.value.status_code == 503


def test_http_oa_batch_source_maps_rejection_and_network_failure():
    request = {
        "tenant_id": TENANT,
        "subject_id": SUBJECT,
        "action": "project:project:read",
        "temporal_mode": "HISTORICAL_SELF",
        "minimum_source_version": 1,
        "correlation_id": "wb4-http-errors",
        "items": [],
    }
    rejected = HttpOaHistoricalProjectDecisionBatchSource(
        base_url="https://oa.internal",
        service_token="signed-token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(
                403, json={"detail": "service principal denied"}
            )
        ),
    )
    with pytest.raises(EosTemporalProjectOwnerError) as denial:
        rejected.decide_batch(request)
    assert denial.value.status_code == 403
    assert denial.value.retryable is False

    def network_failure(_request):
        raise httpx.ConnectError("offline")

    unavailable = HttpOaHistoricalProjectDecisionBatchSource(
        base_url="https://oa.internal",
        service_token="signed-token",
        transport=httpx.MockTransport(network_failure),
    )
    with pytest.raises(EosTemporalProjectOwnerError) as failure:
        unavailable.decide_batch(request)
    assert failure.value.retryable is True


def test_temporal_api_routes_validate_shape_and_use_owner_handler(monkeypatch):
    monkeypatch.setattr(
        "nex_eos.project_temporal_api.admit_service_token_from_request",
        lambda *_args, **_kwargs: SimpleNamespace(subject="nex-ae-api"),
    )
    app = FastAPI()
    register_project_temporal_routes(app)
    client = TestClient(app)
    headers = {
        "Authorization": "Bearer service-token",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": SUBJECT,
        "X-Request-ID": "wb4-api",
    }

    unavailable = client.post(
        "/internal/v2/projects:temporal-list", json={}, headers=headers
    )
    assert unavailable.status_code == 503
    app.state.eos_project_temporal_owner = _owner(
        FakeQuery([_candidate(suffix=1)]), FakeDecisions()
    )

    invalid = client.post(
        "/internal/v2/projects:temporal-list",
        json={"tenant_id": "browser-supplied"},
        headers=headers,
    )
    assert invalid.status_code == 400
    listed = client.post(
        "/internal/v2/projects:temporal-list",
        json={"selector": {"mode": "CURRENT"}, "limit": 10},
        headers=headers,
    )
    assert listed.status_code == 200
    assert listed.json()["items"][0]["project_code"] == "T001D260001"
    assert listed.headers["cache-control"] == "no-store, max-age=0"

    invalid_get = client.post(
        "/internal/v2/projects:temporal-get",
        json={"selector": "CURRENT", "project_code": "T001D260001"},
        headers=headers,
    )
    assert invalid_get.status_code == 400
    detail = client.post(
        "/internal/v2/projects:temporal-get",
        json={"selector": {"mode": "CURRENT"}, "project_code": "T001D260001"},
        headers=headers,
    )
    assert detail.status_code == 200
    assert detail.json()["operation_id"] == "PROJECT.PROJECT.GET"


def test_temporal_api_maps_organization_scope_rejection_without_retry(monkeypatch):
    monkeypatch.setattr(
        "nex_eos.project_temporal_api.admit_service_token_from_request",
        lambda *_args, **_kwargs: SimpleNamespace(subject="nex-ae-api"),
    )
    app = FastAPI()
    register_project_temporal_routes(app)
    owner = _owner(FakeQuery([_candidate(suffix=1)]), FakeDecisions())

    def reject_scope(**_kwargs):
        from nex_eos.organization_scope import EosOrganizationScopeError

        raise EosOrganizationScopeError(
            "ORGANIZATION_SCOPE_SELECTOR_INVALID",
            "DURING interval is invalid",
            status_code=422,
        )

    monkeypatch.setattr(owner, "list_projects", reject_scope)
    app.state.eos_project_temporal_owner = owner
    response = TestClient(app).post(
        "/internal/v2/projects:temporal-list",
        json={"selector": {"mode": "CURRENT"}},
        headers={
            "Authorization": "Bearer service-token",
            "X-NeX-Tenant-Id": TENANT,
            "X-NeX-Subject-Id": SUBJECT,
        },
    )

    assert response.status_code == 422
    assert response.json()["error_code"] == "ORGANIZATION_SCOPE_SELECTOR_INVALID"
    assert response.json()["retryable"] is False
