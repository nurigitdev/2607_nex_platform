from __future__ import annotations

import base64
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import nex_eos.project_pnl_temporal as temporal_module
import pytest
import test_nex_eos_mybee_project_pnl as pnl_fixture
import yaml
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from nex_eos.pnl_privacy import EosPnlPrivacyError
from nex_eos.project_pnl_temporal import (
    EosTemporalProjectPnlCursorCodec,
    EosTemporalProjectPnlError,
    EosTemporalProjectPnlService,
    SqlAlchemyEosTemporalProjectPnlRepository,
)
from nex_eos.project_pnl_temporal_api import register_project_pnl_temporal_routes
from nex_eos.project_temporal_query import NormalizedProjectTemporalSelector
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TENANT = "T001"
COMPANY = "10000000-0000-4000-8000-000000000001"
SUBJECT = "employee-001"
PERIOD = "20000000-0000-4000-8000-000000000001"
REVISION = "sha256:" + "a" * 64
NOW = datetime(2026, 12, 16, 3, 4, 5, tzinfo=UTC)


def _projection(*, version=2, freshness="CURRENT"):
    return {
        "tenant_id": TENANT,
        "company_id": COMPANY,
        "project_id": "30000000-0000-4000-8000-000000000001",
        "project_code": "T001D260001",
        "period_id": PERIOD,
        "projection_id": "40000000-0000-4000-8000-000000000001",
        "functional_currency": "KRW",
        "projection_version": version,
        "posting_watermark": "posting:2",
        "allocation_watermark": "allocation:2",
        "budget_watermark": "budget:2",
        "as_of": "2026-12-01T00:00:00+00:00",
        "freshness_status": freshness,
        "reconciliation_status": "VERIFIED",
        "posted_revenue": "1000.0000",
        "posted_direct_cost": "250.0000",
        "posted_allocated_cost": "150.0000",
        "posted_operating_result": "600.0000",
        "operating_unallocated_cost": "25.0000",
        "planned_budget": "800.0000",
        "budget_actual": "400.0000",
        "budget_variance": "400.0000",
        "approved_not_posted": "20.0000",
        "forecast": "900.0000",
        "components": [],
    }


def _candidate(*, suffix=1, freshness="CURRENT"):
    code = f"T001D26{suffix:04d}"
    projection = {
        **_projection(freshness=freshness),
        "project_id": f"30000000-0000-4000-8000-{suffix:012d}",
        "project_code": code,
    }
    return {
        "tenant_id": TENANT,
        "project_id": projection["project_id"],
        "period_id": PERIOD,
        "projection_version": 2,
        "project_code": code,
        "project_name": f"Project {suffix}",
        "status": "ACTIVE",
        "version": 1,
        "fiscal_year": 2026,
        "period_no": 1,
        "period_start": date(2026, 1, 1),
        "period_end": date(2026, 1, 31),
        "projection": projection,
    }


class FakeRepository:
    def __init__(self, candidates=(), periods=None):
        self.candidates = list(candidates)
        self.periods = periods
        self.calls = []

    def list_periods(self, **request):
        self.calls.append(("periods", request))
        return self.periods or (
            {
                "period_id": PERIOD,
                "fiscal_year": 2026,
                "period_no": 1,
                "start_date": "2026-01-01",
                "end_date": "2026-01-31",
                "state": "CLOSED",
                "version": 2,
            },
        )

    def list_latest_candidates(self, **request):
        self.calls.append(("candidates", request))
        candidates = self.candidates
        if request["after_project_code"] is not None:
            candidates = [
                item
                for item in candidates
                if (item["project_code"], item["period_start"])
                > (
                    request["after_project_code"],
                    date.fromisoformat(request["after_period_start"]),
                )
            ]
        return tuple(candidates[: request["limit"]])

    def get_projection(self, **request):
        for candidate in self.candidates:
            if (
                candidate["project_id"] == request["project_id"]
                and candidate["period_id"] == request["period_id"]
            ):
                return {
                    **candidate["projection"],
                    "projection_version": (
                        request["projection_version"]
                        or candidate["projection"]["projection_version"]
                    ),
                }
        return None


class FakeTemporalProjects:
    def __init__(
        self,
        *,
        complete=True,
        point_found=True,
        activation_offset_days=-1,
        closure_offset_days=None,
        lifecycle_outcome="FOUND",
        lifecycle_hash="sha256:" + "a" * 64,
        membership_offset_days=None,
    ):
        self.complete = complete
        self.point_found = point_found
        self.activation_offset_days = activation_offset_days
        self.closure_offset_days = closure_offset_days
        self.lifecycle_outcome = lifecycle_outcome
        self.lifecycle_hash = lifecycle_hash
        self.membership_offset_days = membership_offset_days
        self.range_requests = []
        self.point_requests = []

    def resolve_project_reference(self, **request):
        return {
            "project_id": "30000000-0000-4000-8000-000000000001",
            "project_code": request["project_code"],
            "name": "Project 1",
            "status": "ACTIVE",
            "version": 1,
        }

    def resolve_lifecycle_evidence(self, **request):
        selector = request["selector"]
        activated_at = selector.range_start + timedelta(
            days=self.activation_offset_days
        )
        intervals = []
        if self.lifecycle_outcome == "FOUND":
            closed_at = (
                selector.range_start + timedelta(days=self.closure_offset_days)
                if self.closure_offset_days is not None
                else None
            )
            intervals.append(
                {
                    "valid_from": activated_at.isoformat(),
                    "valid_to": closed_at.isoformat() if closed_at else None,
                    "state": "ACTIVE",
                }
            )
            if closed_at is not None:
                intervals.append(
                    {
                        "valid_from": closed_at.isoformat(),
                        "valid_to": None,
                        "state": "CLOSED",
                    }
                )
        return {
            str(project["project_id"]): {
                "outcome": self.lifecycle_outcome,
                "intervals": intervals,
                "evidence_hash": self.lifecycle_hash,
            }
            for project in request["projects"]
        }

    def resolve_membership_range_evidence(self, **request):
        self.range_requests.append(request)
        start = request["range_start"]
        end = request["range_end"]
        return {
            project_id: {
                "outcome": "FOUND" if self.point_found else "OUTSIDE_MEMBERSHIP",
                "point_query": False,
                "intervals": [
                    {
                        "valid_from": (
                            start + timedelta(days=self.membership_offset_days)
                            if self.membership_offset_days is not None
                            else start
                            if self.complete
                            else start + timedelta(days=1)
                        ).isoformat(),
                        "valid_to": end.isoformat(),
                        "project_role": "MEMBER",
                        "history_completeness": "COMPLETE",
                    }
                ],
                "evidence_hash": "sha256:" + "b" * 64,
            }
            for project_id in request["project_ids"]
        }

    def resolve_membership_point_evidence_batch(self, **request):
        self.point_requests.append(request)
        return {
            project_id: {
                "tenant_id": request["tenant_id"],
                "project_id": project_id,
                "subject_id": request["subject_id"],
                "range_start": request["as_of"].isoformat(timespec="microseconds"),
                "range_end": request["as_of"].isoformat(timespec="microseconds"),
                "point_query": True,
                "outcome": "FOUND",
                "intervals": [],
                "maximum_source_version": 1,
                "as_of": request["as_of"].isoformat(timespec="microseconds"),
                "evidence_ref": f"eos.membership:{project_id}:v1",
                "evidence_hash": "sha256:" + "c" * 64,
            }
            for project_id in request["project_ids"]
        }


class FakeDecisions:
    def __init__(self, *, revision=REVISION, deny=(), project_state="ACTIVE"):
        self.revision = revision
        self.deny = set(deny)
        self.project_state = project_state
        self.requests = []

    def decide_batch(self, request):
        self.requests.append(request)
        decisions = []
        for item in request["items"]:
            allowed = item["project_code"] not in self.deny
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
                "project_state_at_time": self.project_state if allowed else None,
                "membership_interval_from": item["as_of"] if allowed else None,
                "membership_interval_to": None,
                "membership_source_version": 1 if allowed else None,
                "membership_evidence_ref": item["membership_evidence_ref"],
                "membership_evidence_hash": item["membership_evidence_hash"],
                "oa_snapshot_ref": "oa.snapshot:1" if allowed else None,
                "oa_snapshot_hash": "sha256:" + "d" * 64 if allowed else None,
                "current_authorization_revision": self.revision,
                "privacy_policy_ref": "project-pnl-privacy.v1",
                "reason_code": "ALLOW" if allowed else "OA_HISTORY_DIVERGED",
                "correlation_id": request["correlation_id"],
                "decided_at": "2026-12-16T03:04:06.000000+00:00",
                "allowed": allowed,
            }
            decision["decision_ref"] = semantic_sha256_hash_ref(decision)
            decisions.append(decision)
        semantics = {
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
        }
        return {
            **semantics,
            "decisions": decisions,
            "batch_ref": semantic_sha256_hash_ref(semantics),
        }


class FakePrivacy:
    def __init__(self, failure=None):
        self.calls = []
        self.failure = failure

    def protect(self, projection, **request):
        self.calls.append((projection, request))
        if self.failure is not None:
            raise self.failure
        return dict(projection)


def _service(
    *, candidates=(), complete=True, decisions=None, periods=None, privacy=None,
    point_found=True, timezone="Asia/Seoul", temporal=None
):
    return EosTemporalProjectPnlService(
        repository=FakeRepository(candidates, periods=periods),
        temporal_projects=temporal
        or FakeTemporalProjects(complete=complete, point_found=point_found),
        decision_source=decisions or FakeDecisions(),
        privacy_guard=privacy or FakePrivacy(),
        cursor_codec=EosTemporalProjectPnlCursorCodec(b"x" * 32),
        business_timezone=timezone,
        clock=lambda: NOW,
    )


def test_list_requires_full_period_membership_and_exposes_no_internal_identity():
    result = _service(candidates=[_candidate()]).list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        limit=10,
        cursor=None,
        correlation_id="wb5-list",
    )

    assert result["operation_id"] == "FINANCE.PROJECT_PNL.LIST"
    assert result["items"][0]["project_code"] == "T001D260001"
    assert result["items"][0]["posted_operating_result"] == "600.0000"
    assert result["authority"] == {
        "fresh": True,
        "decided_at": "2026-12-16T03:04:06.000000+00:00",
    }
    assert "project_id" not in str(result)
    assert "membership_evidence" not in str(result)
    assert "authorization_revision" not in str(result)


def test_list_omits_incomplete_period_and_does_not_call_oa():
    decisions = FakeDecisions()
    result = _service(
        candidates=[_candidate()], complete=False, decisions=decisions
    ).list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        limit=10,
        cursor=None,
        correlation_id="wb5-incomplete",
    )

    assert result["items"] == []
    assert decisions.requests == []


def test_get_reports_partial_period_membership_without_implicit_reconcile():
    with pytest.raises(EosTemporalProjectPnlError) as raised:
        _service(candidates=[_candidate()], complete=False).get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            project_code="T001D260001",
            selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
            correlation_id="wb5-partial-period",
        )

    assert raised.value.error_code == "PNL_PERIOD_NOT_FULLY_AUTHORIZED"
    assert raised.value.status_code == 403


def test_get_allows_initial_member_for_project_attributable_partial_period():
    temporal = FakeTemporalProjects(activation_offset_days=10)
    result = _service(candidates=[_candidate()], temporal=temporal).get_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        project_code="T001D260001",
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        correlation_id="wb9a-project-inception",
    )

    assert result["item"]["project_code"] == "T001D260001"
    expected_start = datetime(2026, 1, 10, 15, tzinfo=UTC)
    assert temporal.range_requests[0]["range_start"] == expected_start
    assert temporal.point_requests[0]["as_of"] == expected_start


def test_get_denies_member_who_joined_after_mid_period_project_activation():
    temporal = FakeTemporalProjects(
        activation_offset_days=10,
        membership_offset_days=1,
    )

    with pytest.raises(EosTemporalProjectPnlError) as raised:
        _service(candidates=[_candidate()], temporal=temporal).get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            project_code="T001D260001",
            selector={
                "mode": "FISCAL_MONTH",
                "fiscal_year": 2026,
                "fiscal_month": 1,
            },
            correlation_id="wb9a-late-member",
        )

    assert raised.value.error_code == "PNL_PERIOD_NOT_FULLY_AUTHORIZED"
    assert raised.value.status_code == 403


def test_get_limits_authorization_to_project_closure_boundary():
    temporal = FakeTemporalProjects(closure_offset_days=14)
    result = _service(candidates=[_candidate()], temporal=temporal).get_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        project_code="T001D260001",
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        correlation_id="wb9a-project-closure",
    )

    assert result["item"]["project_code"] == "T001D260001"
    assert temporal.range_requests[0]["range_end"] == datetime(
        2026, 1, 14, 15, tzinfo=UTC
    )


def test_get_fails_closed_for_incomplete_lifecycle_evidence():
    temporal = FakeTemporalProjects(
        lifecycle_outcome="INCOMPLETE_LIFECYCLE_EVIDENCE"
    )

    with pytest.raises(EosTemporalProjectPnlError) as raised:
        _service(candidates=[_candidate()], temporal=temporal).get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            project_code="T001D260001",
            selector={
                "mode": "FISCAL_MONTH",
                "fiscal_year": 2026,
                "fiscal_month": 1,
            },
            correlation_id="wb9a-incomplete-lifecycle",
        )

    assert raised.value.error_code == "PROJECT_PNL_LIFECYCLE_EVIDENCE_INCOMPLETE"
    assert raised.value.status_code == 503
    assert raised.value.retryable is True


def test_get_query_hash_binds_lifecycle_authorization_interval():
    first = _service(
        candidates=[_candidate()],
        temporal=FakeTemporalProjects(lifecycle_hash="sha256:" + "1" * 64),
    ).get_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        project_code="T001D260001",
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        correlation_id="wb9a-lifecycle-hash-1",
    )
    second = _service(
        candidates=[_candidate()],
        temporal=FakeTemporalProjects(lifecycle_hash="sha256:" + "2" * 64),
    ).get_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        project_code="T001D260001",
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        correlation_id="wb9a-lifecycle-hash-2",
    )

    assert first["query_hash"] != second["query_hash"]


def test_list_and_get_apply_status_filter_to_historical_authority_state():
    service = _service(
        candidates=[_candidate()],
        decisions=FakeDecisions(project_state="CLOSED"),
    )
    selector = {
        "mode": "FISCAL_MONTH",
        "fiscal_year": 2026,
        "fiscal_month": 1,
        "status_filter": ["ACTIVE"],
    }
    listed = service.list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        selector=selector,
        limit=10,
        cursor=None,
        correlation_id="wb5-status-list",
    )
    assert listed["items"] == []

    with pytest.raises(EosTemporalProjectPnlError) as raised:
        service.get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            project_code="T001D260001",
            selector=selector,
            correlation_id="wb5-status-get",
        )
    assert raised.value.status_code == 404


def test_list_rejects_stale_projection_without_reconcile_side_effect():
    with pytest.raises(EosTemporalProjectPnlError) as raised:
        _service(candidates=[_candidate(freshness="STALE")]).list_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            selector={
                "mode": "FISCAL_MONTH",
                "fiscal_year": 2026,
                "fiscal_month": 1,
            },
            limit=10,
            cursor=None,
            correlation_id="wb5-stale",
        )
    assert raised.value.error_code == "PROJECT_PNL_PROJECTION_STALE"


def test_list_cursor_is_bound_to_subject_company_selector_and_authority():
    service = _service(candidates=[_candidate(suffix=1), _candidate(suffix=2)])
    first = service.list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        limit=1,
        cursor=None,
        correlation_id="wb5-page-1",
    )
    assert first["next_cursor"]
    second = service.list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        limit=1,
        cursor=first["next_cursor"],
        correlation_id="wb5-page-2",
    )
    assert [item["project_code"] for item in second["items"]] == ["T001D260002"]

    with pytest.raises(EosTemporalProjectPnlError) as raised:
        service.list_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id="another-user",
            selector={
                "mode": "FISCAL_MONTH",
                "fiscal_year": 2026,
                "fiscal_month": 1,
            },
            limit=1,
            cursor=first["next_cursor"],
            correlation_id="wb5-page-cross-subject",
        )
    assert raised.value.error_code == "PROJECT_PNL_CURSOR_INVALID"


def test_get_requires_one_period_and_preserves_explicit_version_privacy_signal():
    service = _service(candidates=[_candidate()])
    result = service.get_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        project_code="T001D260001",
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        projection_version=1,
        correlation_id="wb5-get",
    )
    assert result["schema_version"] == "eos.temporal-project-pnl-get.v2"
    assert result["item"]["projection_version"] == 1


def test_temporal_pnl_api_is_service_token_protected(monkeypatch):
    monkeypatch.setattr(
        "nex_eos.project_pnl_temporal_api.admit_service_token_from_request",
        lambda *args, **kwargs: SimpleNamespace(),
    )
    app = FastAPI()
    register_project_pnl_temporal_routes(app)
    app.state.eos_project_pnl_temporal_service = _service(candidates=[_candidate()])
    response = TestClient(app).post(
        "/internal/v2/finance/project-pnl:temporal-get",
        headers={
            "Authorization": "Bearer service-token",
            "X-NeX-Tenant-Id": TENANT,
            "X-NeX-Company-Id": COMPANY,
            "X-NeX-Subject-Id": SUBJECT,
            "X-Request-ID": "wb5-api",
        },
        json={
            "project_code": "T001D260001",
            "selector": {
                "mode": "FISCAL_MONTH",
                "fiscal_year": 2026,
                "fiscal_month": 1,
            },
        },
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert response.json()["operation_id"] == "FINANCE.PROJECT_PNL.GET"


def test_openapi_and_schemas_freeze_temporal_pnl_contract() -> None:
    root = Path(__file__).resolve().parents[1]
    spec = yaml.safe_load(
        (root / "contracts/openapi/nex-eos.openapi.yaml").read_text(encoding="utf-8")
    )
    list_operation = spec["paths"][
        "/internal/v2/finance/project-pnl:temporal-list"
    ]["post"]
    get_operation = spec["paths"][
        "/internal/v2/finance/project-pnl:temporal-get"
    ]["post"]
    for operation in (list_operation, get_operation):
        assert operation["x-nex-business-scope"] == "project:pnl:read"
        assert operation["x-nex-temporal-membership-rule"] == (
            "FULL_ACCOUNTING_PERIOD_CONTAINMENT"
        )
        assert operation["x-nex-implicit-reconcile"] is False
        assert operation["x-nex-side-effect-free"] is True
    response_schema = json.loads(
        (
            root
            / "contracts/schemas/service/nex_eos/project_pnl_temporal_response.v1.schema.json"
        ).read_text(encoding="utf-8")
    )
    assert response_schema["additionalProperties"] is False
    assert "project_id" not in response_schema["$defs"]["item"]["properties"]
    assert "authorization_revision" not in response_schema["properties"]["authority"][
        "properties"
    ]


def test_sqlalchemy_repository_selects_period_and_latest_projection() -> None:
    runtime = pnl_fixture._runtime()
    runtime.repository.append(pnl_fixture._draft(), pnl_fixture._components())
    runtime.repository.append(
        pnl_fixture._draft(
            projection_id="76000000-0000-4000-8000-000000000099",
            projection_version=2,
        ),
        pnl_fixture._components(),
    )
    repository = SqlAlchemyEosTemporalProjectPnlRepository(runtime.sessions)
    point = NormalizedProjectTemporalSelector(
        "AS_OF",
        datetime(2026, 11, 15, tzinfo=UTC),
        datetime(2026, 11, 15, tzinfo=UTC),
        True,
        "Asia/Seoul",
        ("ACTIVE",),
    )
    periods = repository.list_periods(
        tenant_id=pnl_fixture.TENANT,
        company_id=pnl_fixture.COMPANY_ID,
        selector=point,
    )
    assert periods[0]["period_id"] == pnl_fixture.PERIOD_ID
    candidates = repository.list_latest_candidates(
        tenant_id=pnl_fixture.TENANT,
        company_id=pnl_fixture.COMPANY_ID,
        period_ids=(pnl_fixture.PERIOD_ID,),
        after_project_code=None,
        after_period_start=None,
        limit=10,
    )
    assert len(candidates) == 1
    assert candidates[0]["projection_version"] == 2
    assert candidates[0]["projection"]["projection_version"] == 2
    assert repository.list_latest_candidates(
        tenant_id=pnl_fixture.TENANT,
        company_id=pnl_fixture.COMPANY_ID,
        period_ids=(),
        after_project_code=None,
        after_period_start=None,
        limit=10,
    ) == ()
    assert repository.list_latest_candidates(
        tenant_id=pnl_fixture.TENANT,
        company_id=pnl_fixture.COMPANY_ID,
        period_ids=(pnl_fixture.PERIOD_ID,),
        after_project_code="W601D260001",
        after_period_start="2026-11-01",
        limit=10,
    ) == ()
    assert repository.get_projection(
        tenant_id=pnl_fixture.TENANT,
        company_id=pnl_fixture.COMPANY_ID,
        project_id=pnl_fixture.PROJECT_ID,
        period_id=pnl_fixture.PERIOD_ID,
        projection_version=1,
    )["projection_version"] == 1
    runtime.engine.dispose()


def test_cursor_rejects_short_secret_and_tampering() -> None:
    with pytest.raises(ValueError, match="at least 32"):
        EosTemporalProjectPnlCursorCodec(b"short")
    codec = EosTemporalProjectPnlCursorCodec(b"z" * 32)
    value = codec.encode(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        selector_hash="sha256:" + "1" * 64,
        authority_revision=REVISION,
        last_project_code="T001D260001",
        last_period_start="2026-01-01",
    )
    with pytest.raises(EosTemporalProjectPnlError) as raised:
        codec.decode(
            value[:-1] + ("A" if value[-1] != "A" else "B"),
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            selector_hash="sha256:" + "1" * 64,
        )
    assert raised.value.error_code == "PROJECT_PNL_CURSOR_INVALID"

    padded = value + "=" * (-len(value) % 4)
    envelope = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    envelope["payload"]["subject_id"] = "tampered-user"
    forged = base64.urlsafe_b64encode(
        json.dumps(envelope, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")
    with pytest.raises(EosTemporalProjectPnlError):
        codec.decode(
            forged,
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            selector_hash="sha256:" + "1" * 64,
        )


def test_list_filters_oa_denial_and_missing_point_evidence() -> None:
    denied = _service(
        candidates=[_candidate()],
        decisions=FakeDecisions(deny={"T001D260001"}),
    ).list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        limit=10,
        cursor=None,
        correlation_id="wb5-denied",
    )
    assert denied["items"] == []
    no_point = _service(
        candidates=[_candidate()], point_found=False
    ).list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        limit=10,
        cursor=None,
        correlation_id="wb5-no-point",
    )
    assert no_point["items"] == []


def test_cursor_fails_closed_when_authority_changes_between_pages() -> None:
    candidates = [_candidate(suffix=1), _candidate(suffix=2)]
    first = _service(candidates=candidates).list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        limit=1,
        cursor=None,
        correlation_id="wb5-authority-1",
    )
    with pytest.raises(EosTemporalProjectPnlError) as raised:
        _service(
            candidates=candidates,
            decisions=FakeDecisions(revision="sha256:" + "f" * 64),
        ).list_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            selector={
                "mode": "FISCAL_MONTH",
                "fiscal_year": 2026,
                "fiscal_month": 1,
            },
            limit=1,
            cursor=first["next_cursor"],
            correlation_id="wb5-authority-2",
        )
    assert raised.value.error_code == "AUTHORITY_CHANGED"


def test_get_rejects_ambiguous_missing_denied_and_privacy_failure() -> None:
    two_periods = (
        {
            "period_id": PERIOD,
            "fiscal_year": 2026,
            "period_no": 1,
            "start_date": "2026-01-01",
            "end_date": "2026-01-31",
            "state": "CLOSED",
            "version": 1,
        },
        {
            "period_id": "20000000-0000-4000-8000-000000000002",
            "fiscal_year": 2026,
            "period_no": 2,
            "start_date": "2026-02-01",
            "end_date": "2026-02-28",
            "state": "CLOSED",
            "version": 1,
        },
    )
    with pytest.raises(EosTemporalProjectPnlError) as ambiguous:
        _service(candidates=[_candidate()], periods=two_periods).get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            project_code="T001D260001",
            selector={"mode": "FISCAL_YEAR", "fiscal_year": 2026},
            correlation_id="wb5-ambiguous",
        )
    assert ambiguous.value.error_code == "PROJECT_PNL_PERIOD_AMBIGUOUS"

    missing_service = _service(candidates=[])
    with pytest.raises(EosTemporalProjectPnlError) as missing:
        missing_service.get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            project_code="T001D260001",
            selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
            correlation_id="wb5-missing",
        )
    assert missing.value.status_code == 404

    with pytest.raises(EosTemporalProjectPnlError) as denied:
        _service(
            candidates=[_candidate()],
            decisions=FakeDecisions(deny={"T001D260001"}),
        ).get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            project_code="T001D260001",
            selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
            correlation_id="wb5-denied-get",
        )
    assert denied.value.status_code == 404

    privacy = FakePrivacy(
        EosPnlPrivacyError(
            "PAYROLL_PRIVACY_DENIED",
            "denied",
            status_code=403,
            reason_code="SMALL_CELL_SUPPRESSED",
        )
    )
    with pytest.raises(EosTemporalProjectPnlError) as protected:
        _service(candidates=[_candidate()], privacy=privacy).get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            project_code="T001D260001",
            selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
            correlation_id="wb5-privacy",
        )
    assert protected.value.error_code == "PAYROLL_PRIVACY_DENIED"


@pytest.mark.parametrize(
    ("kwargs", "error_code"),
    [
        ({"tenant_id": "bad space"}, "PROJECT_PNL_QUERY_INVALID_ARGUMENT"),
        ({"company_id": "bad"}, "PROJECT_PNL_QUERY_INVALID_ARGUMENT"),
        ({"subject_id": ""}, "PROJECT_PNL_QUERY_INVALID_ARGUMENT"),
        ({"limit": True}, "PROJECT_PNL_QUERY_INVALID_ARGUMENT"),
        ({"limit": "bad"}, "PROJECT_PNL_QUERY_INVALID_ARGUMENT"),
        ({"limit": 0}, "PROJECT_PNL_QUERY_INVALID_ARGUMENT"),
        ({"limit": 101}, "PROJECT_PNL_QUERY_INVALID_ARGUMENT"),
    ],
)
def test_list_validates_scope_and_limit(kwargs, error_code) -> None:
    request = {
        "tenant_id": TENANT,
        "company_id": COMPANY,
        "subject_id": SUBJECT,
        "selector": {"mode": "FISCAL_YEAR", "fiscal_year": 2026},
        "limit": 10,
        "cursor": None,
        "correlation_id": "wb5-invalid",
    }
    request.update(kwargs)
    with pytest.raises(EosTemporalProjectPnlError) as raised:
        _service(candidates=[_candidate()]).list_project_pnl(**request)
    assert raised.value.error_code == error_code


def test_default_selector_and_selector_error_are_deterministic() -> None:
    result = _service(candidates=[]).list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=SUBJECT,
        selector=None,
        limit=10,
        cursor=None,
        correlation_id="wb5-default",
    )
    assert result["applied_selector"]["mode"] == "FISCAL_YEAR"
    with pytest.raises(EosTemporalProjectPnlError) as invalid:
        _service(candidates=[]).list_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            selector={"mode": "BAD"},
            limit=10,
            cursor=None,
            correlation_id="wb5-invalid-selector",
        )
    assert invalid.value.error_code == "TEMPORAL_PROJECT_SELECTOR_INVALID"
    with pytest.raises(EosTemporalProjectPnlError) as timezone_error:
        _service(candidates=[], timezone="Invalid/Timezone").list_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=SUBJECT,
            selector=None,
            limit=10,
            cursor=None,
            correlation_id="wb5-invalid-timezone",
        )
    assert timezone_error.value.status_code == 503


@pytest.mark.parametrize(
    "evidence",
    [
        {"outcome": "MISSING_EVIDENCE", "point_query": False, "intervals": []},
        {"outcome": "FOUND", "point_query": True, "intervals": []},
        {"outcome": "FOUND", "point_query": False, "intervals": "bad"},
        {
            "outcome": "FOUND",
            "point_query": False,
            "intervals": [
                {
                    "valid_from": "2026-01-01T00:00:00+00:00",
                    "valid_to": None,
                    "history_completeness": "PARTIAL_PRE_FOUNDATION",
                }
            ],
        },
    ],
)
def test_full_period_containment_rejects_unproven_evidence(evidence) -> None:
    assert temporal_module._fully_contains(
        evidence,
        start=datetime(2026, 1, 1, tzinfo=UTC),
        end=datetime(2026, 2, 1, tzinfo=UTC),
    ) is False


def test_full_period_containment_skips_old_intervals_and_rejects_trailing_gap() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    end = datetime(2026, 2, 1, tzinfo=UTC)
    evidence = {
        "outcome": "FOUND",
        "point_query": False,
        "intervals": [
            {
                "valid_from": "2025-01-01T00:00:00+00:00",
                "valid_to": "2025-02-01T00:00:00+00:00",
                "history_completeness": "COMPLETE",
            },
            {
                "valid_from": start.isoformat(),
                "valid_to": "2026-01-20T00:00:00+00:00",
                "history_completeness": "COMPLETE",
            },
        ],
    }
    assert temporal_module._fully_contains(evidence, start=start, end=end) is False
    with pytest.raises(EosTemporalProjectPnlError):
        temporal_module._period_bounds(
            date(2026, 1, 1), date(2026, 1, 31), timezone_name="Bad/Timezone"
        )
    with pytest.raises(EosTemporalProjectPnlError):
        temporal_module._aware("not-a-timestamp")
    with pytest.raises(EosTemporalProjectPnlError):
        temporal_module._aware(datetime.fromisoformat("2026-01-01T00:00:00"))
    with pytest.raises(EosTemporalProjectPnlError):
        temporal_module._project_code("bad")


@pytest.mark.parametrize(
    "evidence",
    [
        {"outcome": "OUTSIDE_PROJECT_LIFECYCLE", "intervals": []},
        {
            "outcome": "FOUND",
            "evidence_hash": "sha256:" + "a" * 64,
            "intervals": [
                {
                    "valid_from": "2026-01-01T00:00:00+00:00",
                    "valid_to": None,
                    "state": "CLOSED",
                }
            ],
        },
        {
            "outcome": "FOUND",
            "evidence_hash": "sha256:" + "a" * 64,
            "intervals": [
                {
                    "valid_from": "2025-01-01T00:00:00+00:00",
                    "valid_to": "2025-02-01T00:00:00+00:00",
                    "state": "ACTIVE",
                }
            ],
        },
    ],
)
def test_project_attributable_bounds_omit_unattributable_lifecycle(evidence) -> None:
    assert (
        temporal_module._attributable_project_bounds(
            evidence,
            period_start=datetime(2026, 1, 1, tzinfo=UTC),
            period_end=datetime(2026, 2, 1, tzinfo=UTC),
        )
        is None
    )


@pytest.mark.parametrize(
    "evidence",
    [
        {"outcome": "FOUND", "evidence_hash": "bad", "intervals": []},
        {
            "outcome": "FOUND",
            "evidence_hash": "sha256:" + "a" * 64,
            "intervals": "bad",
        },
        {
            "outcome": "FOUND",
            "evidence_hash": "sha256:" + "a" * 64,
            "intervals": ["bad"],
        },
        {
            "outcome": "FOUND",
            "evidence_hash": "sha256:" + "a" * 64,
            "intervals": [
                {
                    "valid_from": "2026-01-01T00:00:00+00:00",
                    "valid_to": "2026-01-10T00:00:00+00:00",
                    "state": "ACTIVE",
                },
                {
                    "valid_from": "2026-01-11T00:00:00+00:00",
                    "valid_to": None,
                    "state": "ACTIVE",
                },
            ],
        },
    ],
)
def test_project_attributable_bounds_reject_invalid_lifecycle(evidence) -> None:
    with pytest.raises(EosTemporalProjectPnlError) as raised:
        temporal_module._attributable_project_bounds(
            evidence,
            period_start=datetime(2026, 1, 1, tzinfo=UTC),
            period_end=datetime(2026, 2, 1, tzinfo=UTC),
        )

    assert raised.value.status_code == 503
    assert raised.value.retryable is True


def test_project_attributable_bounds_merge_contiguous_active_states() -> None:
    evidence = {
        "outcome": "FOUND",
        "evidence_hash": "sha256:" + "a" * 64,
        "intervals": [
            {
                "valid_from": "2025-12-20T00:00:00+00:00",
                "valid_to": "2026-01-15T00:00:00+00:00",
                "state": "ACTIVE",
            },
            {
                "valid_from": "2026-01-15T00:00:00+00:00",
                "valid_to": None,
                "state": "CLOSING",
            },
        ],
    }

    assert temporal_module._attributable_project_bounds(
        evidence,
        period_start=datetime(2026, 1, 1, tzinfo=UTC),
        period_end=datetime(2026, 2, 1, tzinfo=UTC),
    ) == (
        datetime(2026, 1, 1, tzinfo=UTC),
        datetime(2026, 2, 1, tzinfo=UTC),
    )


def test_api_invalid_shape_and_missing_service_are_no_store(monkeypatch) -> None:
    monkeypatch.setattr(
        "nex_eos.project_pnl_temporal_api.admit_service_token_from_request",
        lambda *args, **kwargs: SimpleNamespace(),
    )
    app = FastAPI()
    register_project_pnl_temporal_routes(app)
    client = TestClient(app)
    headers = {
        "Authorization": "Bearer service-token",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Company-Id": COMPANY,
        "X-NeX-Subject-Id": SUBJECT,
    }
    invalid = client.post(
        "/internal/v2/finance/project-pnl:temporal-list",
        headers=headers,
        json={"unexpected": True},
    )
    assert invalid.status_code == 400
    unavailable = client.post(
        "/internal/v2/finance/project-pnl:temporal-get",
        headers=headers,
        json={
            "project_code": "T001D260001",
            "selector": {"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        },
    )
    assert unavailable.status_code == 503
    assert unavailable.headers["cache-control"] == "no-store, max-age=0"


def test_api_list_success_validation_and_admission_failure(monkeypatch) -> None:
    monkeypatch.setattr(
        "nex_eos.project_pnl_temporal_api.admit_service_token_from_request",
        lambda *args, **kwargs: SimpleNamespace(),
    )
    app = FastAPI()
    register_project_pnl_temporal_routes(app)
    app.state.eos_project_pnl_temporal_service = _service(candidates=[_candidate()])
    client = TestClient(app)
    headers = {
        "Authorization": "Bearer service-token",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Company-Id": COMPANY,
        "X-NeX-Subject-Id": SUBJECT,
    }
    success = client.post(
        "/internal/v2/finance/project-pnl:temporal-list",
        headers=headers,
        json={
            "selector": {"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1}
        },
    )
    assert success.status_code == 200
    invalid_list = client.post(
        "/internal/v2/finance/project-pnl:temporal-list",
        headers=headers,
        json={"selector": "bad"},
    )
    assert invalid_list.status_code == 400
    invalid_get = client.post(
        "/internal/v2/finance/project-pnl:temporal-get",
        headers=headers,
        json={"project_code": 1},
    )
    assert invalid_get.status_code == 400

    monkeypatch.setattr(
        "nex_eos.project_pnl_temporal_api.admit_service_token_from_request",
        lambda *args, **kwargs: JSONResponse(
            {"error_code": "AUTH_DENIED"}, status_code=401
        ),
    )
    rejected = client.post(
        "/internal/v2/finance/project-pnl:temporal-list",
        headers=headers,
        json={},
    )
    assert rejected.status_code == 401
    assert rejected.headers["cache-control"] == "no-store, max-age=0"

