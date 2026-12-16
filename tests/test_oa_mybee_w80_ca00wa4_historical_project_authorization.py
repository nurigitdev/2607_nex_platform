from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from nex_oa.authorization import OaAuthorizationError
from nex_oa.project_historical_authorization import (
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
SUBJECT_ID = "employee-1"
PROJECT_CODE = "VO00D260001"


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
    def __init__(self, outcome="ALIGNED"):
        self.outcome = outcome
        self.calls = 0

    def resolve_evidence(self, **_request):
        self.calls += 1
        return {
            "outcome": self.outcome,
            "historical_project_role": "MEMBER",
            "project_state_at_time": "CLOSED",
            "membership_interval_from": "2026-01-01T00:00:00+00:00",
            "membership_interval_to": "2026-06-01T00:00:00+00:00",
            "membership_source_version": 3,
            "oa_snapshot_ref": "oa.project-entitlement:event-1:v3",
            "oa_snapshot_hash": "sha256:" + "b" * 64,
        }


def _evidence(as_of: datetime) -> dict:
    return {
        "schema_version": "eos.project_membership_point_evidence.v1",
        "tenant_id": TENANT_ID,
        "project_id": "aa00a400-0000-4000-8000-000000000001",
        "subject_id": SUBJECT_ID,
        "range_start": as_of.isoformat(timespec="microseconds"),
        "range_end": as_of.isoformat(timespec="microseconds"),
        "point_query": True,
        "outcome": "FOUND",
        "intervals": [],
        "maximum_source_version": 3,
        "as_of": as_of.isoformat(timespec="microseconds"),
        "evidence_ref": "eos.project-membership-history:VO00:project:employee:v3",
        "evidence_hash": "sha256:" + "c" * 64,
    }


def _request(as_of: datetime, *, action: str = "project:project:read") -> dict:
    evidence = _evidence(as_of)
    return {
        "tenant_id": TENANT_ID,
        "subject_id": SUBJECT_ID,
        "project_code": PROJECT_CODE,
        "action": action,
        "temporal_mode": "HISTORICAL_SELF",
        "as_of": as_of,
        "membership_evidence_ref": evidence["evidence_ref"],
        "membership_evidence_hash": evidence["evidence_hash"],
        "membership_evidence": evidence,
        "minimum_source_version": 1,
        "correlation_id": "correlation-1",
    }


def _service(
    *, authority: Authority | None = None, history: History | None = None
) -> OaHistoricalProjectAuthorizationDecisionService:
    return OaHistoricalProjectAuthorizationDecisionService(
        authorization_source=authority or Authority(),
        entitlement_history=history or History(),
        clock=lambda: datetime(2026, 12, 16, tzinfo=UTC),
    )


def test_historical_project_read_issues_bounded_hash_receipt() -> None:
    result = _service().decide(_request(datetime(2026, 5, 1, tzinfo=UTC)))

    assert result["decision"] == "ALLOW"
    assert result["allowed"] is True
    assert result["decision_mode"] == "HISTORICAL_SELF"
    assert result["historical_project_role"] == "MEMBER"
    assert result["membership_source_version"] == 3
    assert result["current_authorization_revision"] == "sha256:" + "a" * 64
    assert result["privacy_policy_ref"] is None
    assert result["decision_ref"].startswith("sha256:")
    assert not {
        "access_token",
        "refresh_token",
        "password",
        "raw_prompt",
        "pnl_amounts",
    } & set(result)


def test_pnl_decision_binds_downstream_privacy_policy() -> None:
    result = _service().decide(
        _request(datetime(2026, 5, 1, tzinfo=UTC), action="project:pnl:read")
    )
    assert result["allowed"] is True
    assert result["privacy_policy_ref"] == "project-pnl-privacy.v1"


def test_future_and_historical_write_are_denied_before_authority_lookup() -> None:
    authority = Authority()
    history = History()
    service = _service(authority=authority, history=history)

    future = service.decide(_request(datetime(2027, 1, 1, tzinfo=UTC)))
    write = service.decide(
        _request(
            datetime(2026, 5, 1, tzinfo=UTC),
            action="finance:journal:approve",
        )
    )
    assert future["reason_code"] == "FUTURE_AS_OF_DENIED"
    assert write["reason_code"] == "HISTORICAL_WRITE_DENIED"
    assert authority.calls == 0
    assert history.calls == 0


def test_current_scope_revocation_denies_before_history_lookup() -> None:
    history = History()
    result = _service(authority=Authority(scopes=()), history=history).decide(
        _request(datetime(2026, 5, 1, tzinfo=UTC))
    )
    assert result["reason_code"] == "CURRENT_READ_SCOPE_MISSING"
    assert history.calls == 0


@pytest.mark.parametrize(
    ("error_code", "reason_code"),
    (
        ("oa.authorization_membership_inactive", "TENANT_MEMBERSHIP_INACTIVE"),
        ("oa.authorization_membership_not_found", "SUBJECT_INACTIVE"),
        ("oa.authorization_unavailable", "CURRENT_AUTHORITY_UNAVAILABLE"),
    ),
)
def test_inactive_or_unavailable_current_authority_denies_fail_closed(
    error_code: str, reason_code: str
) -> None:
    authority = Authority()
    authority.error = OaAuthorizationError(403, error_code, "private detail")
    history = History()
    result = _service(authority=authority, history=history).decide(
        _request(datetime(2026, 5, 1, tzinfo=UTC))
    )
    assert result["allowed"] is False
    assert result["reason_code"] == reason_code
    assert history.calls == 0


@pytest.mark.parametrize(
    ("outcome", "reason_code"),
    (
        ("ALIGNED_NOT_MEMBER", "HISTORICAL_MEMBERSHIP_NOT_FOUND"),
        ("MISSING_EOS_EVIDENCE", "HISTORICAL_MEMBERSHIP_NOT_FOUND"),
        ("INCOMPLETE_EOS_EVIDENCE", "HISTORICAL_MEMBERSHIP_INCOMPLETE"),
        ("MISSING_OA_EVIDENCE", "OA_HISTORY_MISSING"),
        ("INCOMPLETE_OA_EVIDENCE", "OA_HISTORY_MISSING"),
        ("STALE_OA_EVIDENCE", "PENDING_ENTITLEMENT_SYNC"),
        ("DIVERGENT_EVIDENCE", "OA_HISTORY_DIVERGED"),
        ("UNKNOWN", "HISTORICAL_PROJECT_STATE_UNPROVEN"),
    ),
)
def test_evidence_outcomes_map_to_stable_denial_reasons(
    outcome: str, reason_code: str
) -> None:
    result = _service(history=History(outcome)).decide(
        _request(datetime(2026, 5, 1, tzinfo=UTC))
    )
    assert result["allowed"] is False
    assert result["reason_code"] == reason_code


@pytest.mark.parametrize(
    "mutation",
    (
        lambda value: value.pop("correlation_id"),
        lambda value: value.update(project_code="invalid"),
        lambda value: value.update(action="INVALID"),
        lambda value: value.update(temporal_mode="CURRENT"),
        lambda value: value.update(membership_evidence="invalid"),
        lambda value: value.update(membership_evidence_hash="invalid"),
        lambda value: value.update(membership_evidence_ref="changed"),
        lambda value: value.update(minimum_source_version=0),
        lambda value: value.update(as_of="not-a-time"),
        lambda value: value.update(tenant_id=" "),
    ),
)
def test_request_contract_rejects_untrusted_or_malformed_authority(mutation) -> None:
    request = _request(datetime(2026, 5, 1, tzinfo=UTC))
    mutation(request)
    with pytest.raises(OaAuthorizationError) as denied:
        _service().decide(request)
    assert denied.value.error_code == "OA_HISTORICAL_DECISION_INVALID"


@pytest.mark.parametrize(
    "authorization",
    (
        {"authorization": "invalid"},
        {
            "authorization": {
                "tenant_id": "OTHER",
                "subject_id": SUBJECT_ID,
                "scopes": ["project:project:read"],
                "revision_hash": "a" * 64,
            }
        },
        {
            "authorization": {
                "tenant_id": TENANT_ID,
                "subject_id": SUBJECT_ID,
                "scopes": "project:project:read",
                "revision_hash": "a" * 64,
            }
        },
    ),
)
def test_malformed_current_authorization_is_denied(authorization) -> None:
    class Source:
        def effective_authorization(self, **_kwargs):
            return authorization

    result = _service(authority=Source()).decide(  # type: ignore[arg-type]
        _request(datetime(2026, 5, 1, tzinfo=UTC))
    )
    assert result["reason_code"] == "CURRENT_AUTHORITY_UNAVAILABLE"


def test_timezone_naive_as_of_is_rejected() -> None:
    request = _request(datetime(2026, 5, 1, tzinfo=UTC))
    request["as_of"] = datetime(2026, 5, 1)  # noqa: DTZ001 - rejection fixture
    with pytest.raises(OaAuthorizationError, match="timezone-aware"):
        _service().decide(request)


def test_internal_route_requires_service_token_and_returns_bounded_decision() -> None:
    app = build_service_app(SERVICE_SPECS["nex-oa"], include_oa_mock_auth_routes=False)
    register_project_historical_authorization_routes(app, service=_service())
    client = TestClient(app)
    payload = _request(datetime(2026, 5, 1, tzinfo=UTC))
    payload["as_of"] = payload["as_of"].isoformat()

    denied = client.post("/internal/v1/auth/project-historical-decisions", json=payload)
    assert denied.status_code == 401

    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-oa",
        scopes=(DEFAULT_SERVICE_SCOPE, "authorization:read"),
    ).access_token
    response = client.post(
        "/internal/v1/auth/project-historical-decisions",
        headers={
            "Authorization": f"Bearer {token}",
            "X-Request-Id": "request-history-1",
            "traceparent": "00-0123456789abcdef0123456789abcdef-0123456789abcdef-01",
        },
        json=payload,
    )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store, max-age=0"
    body = response.json()
    assert body["decision"]["allowed"] is True
    assert body["request_id"] == "request-history-1"
    assert body["trace_id"] == "0123456789abcdef0123456789abcdef"


def test_internal_route_maps_invalid_request_to_problem_response() -> None:
    app = build_service_app(SERVICE_SPECS["nex-oa"], include_oa_mock_auth_routes=False)
    register_project_historical_authorization_routes(app, service=_service())
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-oa",
        scopes=(DEFAULT_SERVICE_SCOPE, "authorization:read"),
    ).access_token

    response = TestClient(app).post(
        "/internal/v1/auth/project-historical-decisions",
        headers={"Authorization": f"Bearer {token}"},
        json={"tenant_id": TENANT_ID},
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "OA_HISTORICAL_DECISION_INVALID"
