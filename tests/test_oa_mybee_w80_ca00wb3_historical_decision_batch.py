from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from nex_oa.authorization import OaAuthorizationError
from nex_oa.project_historical_authorization import (
    HISTORICAL_PROJECT_DECISION_BATCH_MAX_ITEMS,
    OaHistoricalProjectAuthorizationDecisionService,
    register_project_historical_authorization_routes,
)
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    SERVICE_SPECS,
    build_service_app,
    issue_mock_service_token,
)

TENANT_ID = "VO00"
SUBJECT_ID = "employee-batch"
DECIDED_AT = datetime(2026, 12, 16, tzinfo=UTC)


class Authority:
    def __init__(self, scopes=("project:project:read", "project:pnl:read")):
        self.scopes = scopes
        self.calls = 0
        self.error: OaAuthorizationError | None = None

    def effective_authorization(self, *, tenant_id: str, subject_id: str):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return {
            "authorization": {
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "scopes": self.scopes,
                "revision_hash": "a" * 64,
            }
        }


class History:
    def __init__(self, outcomes: dict[str, str] | None = None):
        self.outcomes = outcomes or {}
        self.calls: list[dict] = []

    def resolve_evidence(self, **request):
        self.calls.append(request)
        project_code = request["project_code"]
        return {
            "outcome": self.outcomes.get(project_code, "ALIGNED"),
            "historical_project_role": "MEMBER",
            "project_state_at_time": "ACTIVE",
            "membership_interval_from": "2026-01-01T00:00:00+00:00",
            "membership_interval_to": None,
            "membership_source_version": 2,
            "oa_snapshot_ref": f"oa.project-entitlement:{project_code}:v2",
            "oa_snapshot_hash": "sha256:" + "b" * 64,
        }


def _evidence(project_number: int, *, tenant_id=TENANT_ID, subject_id=SUBJECT_ID):
    as_of = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=project_number)
    evidence_ref = (
        "eos.project-membership-history:"
        f"{tenant_id}:project-{project_number}:{subject_id}:v2"
    )
    return {
        "schema_version": "eos.project_membership_point_evidence.v1",
        "tenant_id": tenant_id,
        "project_id": f"aa00a400-0000-4000-8000-{project_number:012d}",
        "subject_id": subject_id,
        "range_start": as_of.isoformat(timespec="microseconds"),
        "range_end": as_of.isoformat(timespec="microseconds"),
        "point_query": True,
        "outcome": "FOUND",
        "intervals": [],
        "maximum_source_version": 2,
        "as_of": as_of.isoformat(timespec="microseconds"),
        "evidence_ref": evidence_ref,
        "evidence_hash": "sha256:" + f"{project_number:064x}",
    }


def _item(project_number: int, **evidence_overrides):
    evidence = _evidence(project_number)
    evidence.update(evidence_overrides)
    return {
        "project_code": f"VO00D26{project_number:04d}",
        "as_of": evidence["as_of"],
        "membership_evidence_ref": evidence["evidence_ref"],
        "membership_evidence_hash": evidence["evidence_hash"],
        "membership_evidence": evidence,
    }


def _request(*items, action="project:project:read"):
    return {
        "tenant_id": TENANT_ID,
        "subject_id": SUBJECT_ID,
        "action": action,
        "temporal_mode": "HISTORICAL_SELF",
        "minimum_source_version": 1,
        "correlation_id": "w80-ca00wb3-batch",
        "items": list(items or (_item(1), _item(2))),
    }


def _service(authority=None, history=None):
    return OaHistoricalProjectAuthorizationDecisionService(
        authorization_source=authority or Authority(),
        entitlement_history=history or History(),
        clock=lambda: DECIDED_AT,
    )


def test_batch_resolves_current_authority_once_and_issues_independent_receipts() -> (
    None
):
    authority = Authority()
    history = History({"VO00D260002": "DIVERGENT_EVIDENCE"})

    result = _service(authority, history).decide_batch(_request())

    assert authority.calls == 1
    assert len(history.calls) == 2
    assert result["current_authorization_revision"] == "sha256:" + "a" * 64
    assert {
        item["current_authorization_revision"] for item in result["decisions"]
    } == {"sha256:" + "a" * 64}
    assert [item["reason_code"] for item in result["decisions"]] == [
        "ALLOW",
        "OA_HISTORY_DIVERGED",
    ]
    assert [item["allowed"] for item in result["decisions"]] == [True, False]
    assert len({item["decision_ref"] for item in result["decisions"]}) == 2
    assert result["batch_ref"].startswith("sha256:")


def test_batch_future_item_is_denied_without_weakening_other_item() -> None:
    history = History()
    future = _item(2)
    future["as_of"] = (DECIDED_AT + timedelta(days=1)).isoformat()
    future["membership_evidence"]["range_start"] = future["as_of"]
    future["membership_evidence"]["range_end"] = future["as_of"]
    future["membership_evidence"]["as_of"] = future["as_of"]

    result = _service(history=history).decide_batch(_request(_item(1), future))

    assert [item["reason_code"] for item in result["decisions"]] == [
        "ALLOW",
        "FUTURE_AS_OF_DENIED",
    ]
    assert len(history.calls) == 1


@pytest.mark.parametrize(
    ("scopes", "error", "reason_code"),
    (
        ((), None, "CURRENT_READ_SCOPE_MISSING"),
        (
            None,
            OaAuthorizationError(
                403, "oa.authorization_membership_inactive", "inactive"
            ),
            "TENANT_MEMBERSHIP_INACTIVE",
        ),
    ),
)
def test_batch_current_authority_revocation_denies_every_item(
    scopes, error, reason_code
) -> None:
    authority = Authority(scopes or ())
    authority.error = error
    history = History()

    result = _service(authority, history).decide_batch(_request())

    assert authority.calls == 1
    assert history.calls == []
    assert {item["reason_code"] for item in result["decisions"]} == {reason_code}


def test_historical_write_batch_is_denied_before_authority_lookup() -> None:
    authority = Authority()
    history = History()

    result = _service(authority, history).decide_batch(
        _request(action="finance:journal:approve")
    )

    assert authority.calls == 0
    assert history.calls == []
    assert {item["reason_code"] for item in result["decisions"]} == {
        "HISTORICAL_WRITE_DENIED"
    }


@pytest.mark.parametrize(
    "mutation",
    (
        lambda request: request.update(items=[]),
        lambda request: request.update(items=[_item(1)] * 101),
        lambda request: request.update(items=[_item(1), _item(1)]),
        lambda request: request["items"][0].update(extra="invalid"),
        lambda request: request["items"][0].update(membership_evidence="invalid"),
        lambda request: request.update(temporal_mode="CURRENT"),
        lambda request: request.update(minimum_source_version=0),
        lambda request: request.update(action="INVALID"),
        lambda request: request.pop("correlation_id"),
    ),
)
def test_batch_contract_rejects_malformed_or_unbounded_requests(mutation) -> None:
    request = _request()
    mutation(request)
    with pytest.raises(OaAuthorizationError) as denied:
        _service().decide_batch(request)
    assert denied.value.error_code == "OA_HISTORICAL_DECISION_INVALID"


def test_cross_tenant_and_cross_subject_evidence_fail_before_history_resolution() -> (
    None
):
    for field, value in (("tenant_id", "OTHER"), ("subject_id", "employee-other")):
        item = _item(1)
        item["membership_evidence"][field] = value
        history = History()
        with pytest.raises(OaAuthorizationError, match="crosses authority scope"):
            _service(history=history).decide_batch(_request(item))
        assert history.calls == []


def test_batch_replay_is_hash_stable_for_same_authority_and_clock() -> None:
    service = _service()
    request = _request()

    first = service.decide_batch(request)
    second = service.decide_batch(request)

    assert first["batch_ref"] == second["batch_ref"]
    assert first["decision_refs"] == second["decision_refs"]


def test_internal_batch_route_requires_service_token_and_returns_no_store() -> None:
    app = build_service_app(SERVICE_SPECS["nex-oa"], include_oa_mock_auth_routes=False)
    register_project_historical_authorization_routes(app, service=_service())
    client = TestClient(app)

    assert (
        client.post(
            "/internal/v1/auth/project-historical-decisions:batch",
            json=_request(),
        ).status_code
        == 401
    )
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-oa",
        scopes=(DEFAULT_SERVICE_SCOPE, "authorization:read"),
    ).access_token
    response = client.post(
        "/internal/v1/auth/project-historical-decisions:batch",
        headers={
            "Authorization": f"Bearer {token}",
            "X-Request-Id": "request-wb3",
        },
        json=_request(),
    )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert response.json()["batch_decision"]["decisions"][0]["allowed"] is True
    assert response.json()["request_id"] == "request-wb3"


def test_internal_batch_route_maps_invalid_request_to_problem_response() -> None:
    app = build_service_app(SERVICE_SPECS["nex-oa"], include_oa_mock_auth_routes=False)
    register_project_historical_authorization_routes(app, service=_service())
    token = issue_mock_service_token(
        service_id="nex-eos",
        audience="nex-oa",
        scopes=(DEFAULT_SERVICE_SCOPE, "authorization:read"),
    ).access_token

    response = TestClient(app).post(
        "/internal/v1/auth/project-historical-decisions:batch",
        headers={"Authorization": f"Bearer {token}"},
        json=_request(*[_item(index + 1) for index in range(101)]),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "OA_HISTORICAL_DECISION_INVALID"
    assert HISTORICAL_PROJECT_DECISION_BATCH_MAX_ITEMS == 100
