from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from nex_eos.cost_source_pools import EosCostSourcePoolError
from nex_eos.pnl_privacy import EosPnlPrivacyError
from nex_eos.project_authorization import EosProjectAuthorizationError
from nex_eos.project_pnl import (
    EosProjectPnlPersistenceError,
    ProjectPnlProjectionDraft,
    build_project_pnl_records,
)
from nex_eos.project_pnl_projector import EosProjectPnlProjectorError
from nex_eos.project_pnl_reconcile import (
    PROJECT_PNL_RECONCILE_ACTION,
    PROJECT_PNL_RECONCILE_OPERATION,
    PROJECT_PNL_RECONCILE_SCHEMA,
    DirectJournalComponent,
    EosProjectPnlReconcileError,
    EosProjectPnlReconcileService,
    ProjectPeriodAuthority,
    SqlAlchemyEosProjectPnlReconcileSource,
)
from nex_eos.project_pnl_reconcile_api import (
    _has_request_body,
    register_project_pnl_reconcile_routes,
)
from sqlalchemy.exc import SQLAlchemyError

TENANT = "VO00"
COMPANY = "81000000-0000-4000-8000-000000000001"
PROJECT = "81000000-0000-4000-8000-000000000002"
PERIOD = "81000000-0000-4000-8000-000000000003"
PROJECT_CODE = "VO00D260701"
SUBJECT = "employee-701"
POSTED_AT = datetime(2026, 12, 7, 1, 2, 3, tzinfo=UTC)


class _Source:
    def __init__(self, authority: ProjectPeriodAuthority) -> None:
        self.authority = authority
        self.calls: list[dict] = []

    def resolve(self, **kwargs):
        self.calls.append(kwargs)
        return self.authority


class _Pools:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def admit(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "pool_id": f"pool-{kwargs['journal_line_no']}",
            "journal_id": kwargs["journal_id"],
            "journal_line_no": kwargs["journal_line_no"],
            "source_kind": kwargs["payload"]["source_kind"],
            "source_hash": "sha256:" + "1" * 64,
            "idempotency_disposition": "CREATED",
        }


class _Repository:
    def __init__(self, latest=None) -> None:
        self.latest = latest
        self.calls: list[dict] = []

    def get(self, **kwargs):
        self.calls.append(kwargs)
        return self.latest


class _Projector:
    def __init__(self) -> None:
        self.preview_calls = []
        self.rebuild_calls = []

    def preview(self, request):
        self.preview_calls.append(request)
        return _draft(request), ()

    def rebuild(self, request):
        self.rebuild_calls.append(request)
        header, _ = build_project_pnl_records(_draft(request), ())
        return dict(header)


class _Authorizer:
    def __init__(self, failure: Exception | None = None) -> None:
        self.failure = failure
        self.calls: list[dict] = []

    def authorize(self, **kwargs):
        self.calls.append(kwargs)
        if self.failure is not None:
            raise self.failure
        return SimpleNamespace(project_code=PROJECT_CODE)


class _Privacy:
    def __init__(self, failure: Exception | None = None) -> None:
        self.failure = failure
        self.calls: list[dict] = []

    def protect(self, projection, **kwargs):
        self.calls.append(kwargs)
        if self.failure is not None:
            raise self.failure
        return {**projection, "privacy": "PROTECTED"}


class _Result:
    def __init__(self, rows) -> None:
        self.rows = rows

    def mappings(self):
        return self.rows


class _Session:
    def __init__(self, outcomes) -> None:
        self.outcomes = iter(outcomes)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, _statement):
        outcome = next(self.outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return _Result(outcome)


class _SessionFactory:
    def __init__(self, *outcomes) -> None:
        self.outcomes = outcomes

    def __call__(self):
        return _Session(self.outcomes)


def _authority(*, components=True) -> ProjectPeriodAuthority:
    values = (
        DirectJournalComponent(
            journal_id="81000000-0000-4000-8000-000000000004",
            journal_line_no=1,
            account_category="EXPENSE",
            posted_at=POSTED_AT,
        ),
        DirectJournalComponent(
            journal_id="81000000-0000-4000-8000-000000000005",
            journal_line_no=2,
            account_category="REVENUE",
            posted_at=POSTED_AT,
        ),
    )
    return ProjectPeriodAuthority(
        tenant_id=TENANT,
        company_id=COMPANY,
        project_id=PROJECT,
        project_code=PROJECT_CODE,
        project_status="ACTIVE",
        period_id=PERIOD,
        fiscal_year=2026,
        period_no=12,
        functional_currency="KRW",
        components=values if components else (),
    )


def _draft(request) -> ProjectPnlProjectionDraft:
    return ProjectPnlProjectionDraft(
        tenant_id=request.tenant_id,
        company_id=request.company_id,
        projection_id=(
            f"81000000-0000-4000-8000-{request.projection_version:012d}"
        ),
        project_id=request.project_id,
        project_code=request.project_code,
        period_id=request.period_id,
        projection_version=request.projection_version,
        functional_currency=request.functional_currency,
        as_of=request.as_of,
        posting_watermark=f"posting-{request.projection_version}",
        posting_watermark_at=request.as_of,
        allocation_watermark=f"allocation-{request.projection_version}",
        allocation_watermark_at=request.as_of,
        reconciliation_status="VERIFIED",
        freshness_status="CURRENT",
        staleness_seconds=0,
        data_classification="CONFIDENTIAL_FINANCIAL",
    )


def _service(*, authority=None, latest=None, authorization_failure=None):
    source = _Source(authority or _authority())
    pools = _Pools()
    projector = _Projector()
    repository = _Repository(latest)
    authorizer = _Authorizer(authorization_failure)
    privacy = _Privacy()
    service = EosProjectPnlReconcileService(
        source=source,
        source_pool_service=pools,
        projector=projector,
        repository=repository,
        project_authorizer=authorizer,
        privacy_guard=privacy,
    )
    return service, source, pools, projector, repository, authorizer, privacy


def _reconcile(service):
    return service.reconcile(
        tenant_id=TENANT,
        project_code=PROJECT_CODE,
        fiscal_year=2026,
        period_no=12,
        requester_subject_id=SUBJECT,
        correlation_id="q7a-correlation",
    )


def test_reconcile_admits_direct_sources_and_creates_protected_projection():
    service, source, pools, projector, _, authorizer, privacy = _service()

    result = _reconcile(service)

    assert result["schema_version"] == PROJECT_PNL_RECONCILE_SCHEMA
    assert result["operation"] == PROJECT_PNL_RECONCILE_OPERATION
    assert result["disposition"] == "CREATED"
    assert result["project_code"] == PROJECT_CODE
    assert result["accounting_period"]["period_no"] == 12
    assert result["projection"]["privacy"] == "PROTECTED"
    assert source.calls[0]["project_code"] == PROJECT_CODE
    assert [call["payload"] for call in pools.calls] == [
        {
            "schema_version": "eos_cost_source_pool_admit.v1",
            "source_kind": "OTHER",
            "allocation_mode": "DIRECT",
        },
        {
            "schema_version": "eos_cost_source_pool_admit.v1",
            "source_kind": "REVENUE",
            "allocation_mode": "DIRECT",
        },
    ]
    assert projector.rebuild_calls[0].projection_version == 1
    assert projector.rebuild_calls[0].as_of == POSTED_AT
    assert authorizer.calls[0]["action"] == PROJECT_PNL_RECONCILE_ACTION
    assert privacy.calls[0]["historical_version_requested"] is False


def test_reconcile_returns_exact_replay_without_new_projection():
    request = SimpleNamespace(
        tenant_id=TENANT,
        company_id=COMPANY,
        project_id=PROJECT,
        project_code=PROJECT_CODE,
        period_id=PERIOD,
        projection_version=1,
        functional_currency="KRW",
        as_of=POSTED_AT,
    )
    header, _ = build_project_pnl_records(_draft(request), ())
    service, _, pools, actual_projector, _, _, _ = _service(latest=dict(header))

    result = _reconcile(service)

    assert result["disposition"] == "EXACT_REPLAY"
    assert len(pools.calls) == 2
    assert actual_projector.rebuild_calls == []
    assert len(actual_projector.preview_calls) == 1


def test_reconcile_appends_revision_when_existing_projection_is_stale():
    prior_request = SimpleNamespace(
        tenant_id=TENANT,
        company_id=COMPANY,
        project_id=PROJECT,
        project_code=PROJECT_CODE,
        period_id=PERIOD,
        projection_version=1,
        functional_currency="KRW",
        as_of=POSTED_AT,
    )
    prior, _ = build_project_pnl_records(_draft(prior_request), ())
    prior["projection_hash"] = "sha256:" + "0" * 64
    service, _, _, projector, _, _, _ = _service(latest=prior)

    result = _reconcile(service)

    assert result["disposition"] == "CREATED"
    assert projector.rebuild_calls[0].projection_version == 2
    assert projector.rebuild_calls[0].as_of > POSTED_AT


def test_reconcile_denies_before_mutating_source_pools():
    denied = EosProjectAuthorizationError(
        "PROJECT_AUTHORIZATION_DENIED",
        "denied",
        status_code=403,
    )
    service, _, pools, projector, _, _, _ = _service(
        authorization_failure=denied
    )

    with pytest.raises(EosProjectPnlReconcileError) as raised:
        _reconcile(service)

    assert raised.value.error_code == "PROJECT_AUTHORIZATION_DENIED"
    assert raised.value.status_code == 403
    assert pools.calls == []
    assert projector.rebuild_calls == []


def test_sql_source_resolves_project_period_and_direct_components():
    authority = {
        "company_id": COMPANY,
        "project_id": PROJECT,
        "project_code": PROJECT_CODE,
        "project_status": "ACTIVE",
        "period_id": PERIOD,
        "fiscal_year": 2026,
        "period_no": 12,
        "functional_currency": "KRW",
    }
    components = [
        {
            "journal_id": "81000000-0000-4000-8000-000000000004",
            "line_no": 1,
            "account_category": "EXPENSE",
            "posted_at": POSTED_AT,
        }
    ]
    source = SqlAlchemyEosProjectPnlReconcileSource(
        _SessionFactory([authority], components)
    )

    resolved = source.resolve(
        tenant_id=TENANT,
        project_code=PROJECT_CODE,
        fiscal_year=2026,
        period_no=12,
    )

    assert resolved.project_id == PROJECT
    assert resolved.company_id == COMPANY
    assert resolved.components[0].journal_line_no == 1


@pytest.mark.parametrize(
    ("rows", "error_code", "status_code"),
    (
        ([], "PROJECT_PNL_RECONCILE_SCOPE_NOT_FOUND", 404),
        ([{}, {}], "PROJECT_PNL_RECONCILE_SCOPE_AMBIGUOUS", 409),
    ),
)
def test_sql_source_rejects_missing_or_ambiguous_scope(rows, error_code, status_code):
    source = SqlAlchemyEosProjectPnlReconcileSource(_SessionFactory(rows))

    with pytest.raises(EosProjectPnlReconcileError) as raised:
        source.resolve(
            tenant_id=TENANT,
            project_code=PROJECT_CODE,
            fiscal_year=2026,
            period_no=12,
        )

    assert raised.value.error_code == error_code
    assert raised.value.status_code == status_code


def test_sql_source_maps_database_failure_to_retryable_unavailable():
    source = SqlAlchemyEosProjectPnlReconcileSource(
        _SessionFactory(SQLAlchemyError("database unavailable"))
    )

    with pytest.raises(EosProjectPnlReconcileError) as raised:
        source.resolve(
            tenant_id=TENANT,
            project_code=PROJECT_CODE,
            fiscal_year=2026,
            period_no=12,
        )

    assert raised.value.error_code == "PROJECT_PNL_RECONCILE_SOURCE_UNAVAILABLE"
    assert raised.value.status_code == 503
    assert raised.value.retryable is True


@pytest.mark.parametrize(
    ("dependency", "failure"),
    (
        (
            "_source_pool_service",
            EosCostSourcePoolError(
                "SOURCE_POOL_CONFLICT", "conflict", status_code=409
            ),
        ),
        (
            "_repository",
            EosProjectPnlPersistenceError(
                "PROJECT_PNL_UNAVAILABLE", "unavailable", status_code=503
            ),
        ),
        (
            "_privacy_guard",
            EosPnlPrivacyError(
                "PROJECT_PNL_PRIVACY_DENIED", "denied", status_code=403
            ),
        ),
        (
            "_projector",
            EosProjectPnlProjectorError(
                "PROJECT_PNL_PROJECTOR_FAILED", "failed", status_code=503
            ),
        ),
    ),
)
def test_reconcile_maps_dependency_failures(dependency, failure):
    service, *_ = _service()
    method = {
        "_source_pool_service": "admit",
        "_repository": "get",
        "_privacy_guard": "protect",
        "_projector": "rebuild",
    }[dependency]
    setattr(
        service,
        dependency,
        SimpleNamespace(
            **{method: lambda *args, **kwargs: (_ for _ in ()).throw(failure)}
        ),
    )

    with pytest.raises(EosProjectPnlReconcileError) as raised:
        _reconcile(service)

    assert raised.value.error_code == failure.error_code
    assert raised.value.status_code == failure.status_code


def test_reconcile_requires_source_or_existing_projection():
    service, *_ = _service(authority=_authority(components=False))

    with pytest.raises(EosProjectPnlReconcileError) as raised:
        _reconcile(service)

    assert raised.value.error_code == "PROJECT_PNL_RECONCILE_NO_ELIGIBLE_SOURCE"
    assert raised.value.status_code == 404


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("tenant_id", "bad space"),
        ("project_code", "not-a-project"),
        ("fiscal_year", 1899),
        ("period_no", 0),
        ("requester_subject_id", ""),
    ),
)
def test_reconcile_rejects_malformed_scope(field, value):
    service, *_ = _service()
    request = {
        "tenant_id": TENANT,
        "project_code": PROJECT_CODE,
        "fiscal_year": 2026,
        "period_no": 12,
        "requester_subject_id": SUBJECT,
        "correlation_id": "q7a-correlation",
    }
    request[field] = value

    with pytest.raises(EosProjectPnlReconcileError) as raised:
        service.reconcile(**request)

    assert raised.value.error_code == "PROJECT_PNL_RECONCILE_INVALID_ARGUMENT"
    assert raised.value.status_code == 400


def test_route_enforces_trust_shape_status_and_no_store(monkeypatch):
    results = iter(
        (
            {"disposition": "CREATED"},
            {"disposition": "EXACT_REPLAY"},
        )
    )
    monkeypatch.setattr(
        "nex_eos.project_pnl_reconcile_api.admit_service_token_from_request",
        lambda *_args, **_kwargs: SimpleNamespace(subject="nex-ae-api"),
    )
    app = FastAPI()
    app.state.eos_project_pnl_reconcile_service = SimpleNamespace(
        reconcile=lambda **_kwargs: next(results)
    )
    register_project_pnl_reconcile_routes(app)
    headers = {
        "Authorization": "Bearer signed-service-token",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": SUBJECT,
        "X-NeX-Correlation-Id": "q7a-route",
    }
    path = (
        f"/internal/v2/finance/projects/by-code/{PROJECT_CODE}/pnl/2026/12"
        ":reconcile"
    )
    with TestClient(app) as client:
        created = client.post(path, headers=headers)
        replay = client.post(path, headers=headers)
        query_denied = client.post(f"{path}?project_id=bad", headers=headers)
        body_denied = client.post(path, headers=headers, json={})

    assert created.status_code == 201
    assert replay.status_code == 200
    assert query_denied.status_code == 400
    assert body_denied.status_code == 400
    assert query_denied.json()["error_code"] == (
        "PROJECT_PNL_RECONCILE_SHAPE_DENIED"
    )
    for response in (created, replay, query_denied, body_denied):
        assert response.headers["cache-control"] == "no-store, max-age=0"
        assert response.headers["pragma"] == "no-cache"


def test_route_maps_token_denial_dependency_and_domain_errors(monkeypatch):
    app = FastAPI()
    register_project_pnl_reconcile_routes(app)
    headers = {
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": SUBJECT,
        "X-NeX-Correlation-Id": "q7a-route-errors",
    }
    path = (
        f"/internal/v2/finance/projects/by-code/{PROJECT_CODE}/pnl/2026/12"
        ":reconcile"
    )
    monkeypatch.setattr(
        "nex_eos.project_pnl_reconcile_api.admit_service_token_from_request",
        lambda *_args, **_kwargs: JSONResponse(
            {"error_code": "TOKEN_DENIED"}, status_code=401
        ),
    )
    with TestClient(app) as client:
        denied = client.post(path, headers=headers)
    assert denied.status_code == 401
    assert denied.headers["cache-control"] == "no-store, max-age=0"

    monkeypatch.setattr(
        "nex_eos.project_pnl_reconcile_api.admit_service_token_from_request",
        lambda *_args, **_kwargs: SimpleNamespace(subject="nex-ae-api"),
    )
    with TestClient(app) as client:
        unavailable = client.post(path, headers=headers)
        app.state.eos_project_pnl_reconcile_service = SimpleNamespace(
            reconcile=lambda **_kwargs: (_ for _ in ()).throw(
                EosProjectPnlReconcileError(
                    "PROJECT_PNL_RECONCILE_SCOPE_NOT_FOUND",
                    "not found",
                    status_code=404,
                )
            )
        )
        rejected = client.post(path, headers=headers)
    assert unavailable.status_code == 503
    assert unavailable.json()["retryable"] is True
    assert rejected.status_code == 404
    assert rejected.json()["error_code"] == (
        "PROJECT_PNL_RECONCILE_SCOPE_NOT_FOUND"
    )


def test_route_request_body_helper_is_fail_closed():
    assert _has_request_body(SimpleNamespace(headers={})) is False
    assert _has_request_body(SimpleNamespace(headers={"content-length": "0"})) is False
    assert _has_request_body(SimpleNamespace(headers={"content-length": "bad"})) is True
    assert _has_request_body(
        SimpleNamespace(headers={"transfer-encoding": "chunked"})
    ) is True
