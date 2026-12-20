from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos.organization_project_owner import (
    ORGANIZATION_PROJECT_PNL_READ_SCOPE,
    EosOrganizationProjectOwnerError,
    EosOrganizationProjectOwnerService,
)
from nex_eos.organization_project_pnl import (
    EosOrganizationProjectPnlError,
    EosOrganizationProjectPnlService,
)
from nex_eos.organization_resource_cursor import EosOrganizationResourceCursorCodec
from nex_eos.pnl_privacy import EosPnlPrivacyError
from nex_eos.project_pnl_temporal_api import register_project_pnl_temporal_routes
from nex_runtime import DEFAULT_SERVICE_SCOPE, issue_mock_service_token

TENANT = "T001"
COMPANY = "10000000-0000-4000-8000-000000000001"
LEADER = "leader-001"
PERIOD = "20000000-0000-4000-8000-000000000001"
REVISION = "sha256:" + "a" * 64
SECRET = b"w80-ca00yb6-organization-project-pnl-secret"
NOW = datetime(2026, 12, 20, tzinfo=UTC)


def _projection(*, suffix=1, freshness="CURRENT", payroll=False):
    return {
        "tenant_id": TENANT,
        "company_id": COMPANY,
        "project_id": f"30000000-0000-4000-8000-{suffix:012d}",
        "project_code": f"T001D26{suffix:04d}",
        "period_id": PERIOD,
        "projection_id": f"40000000-0000-4000-8000-{suffix:012d}",
        "functional_currency": "KRW",
        "projection_version": 2,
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
        "components": (
            [
                {
                    "line_no": 1,
                    "source_kind": "PAYROLL",
                    "data_classification": "PAYROLL_SENSITIVE",
                }
            ]
            if payroll
            else []
        ),
    }


def _candidate(*, suffix=1, freshness="CURRENT"):
    projection = _projection(suffix=suffix, freshness=freshness)
    return {
        "tenant_id": TENANT,
        "project_id": projection["project_id"],
        "period_id": PERIOD,
        "projection_version": 2,
        "project_code": projection["project_code"],
        "project_name": f"Project {suffix}",
        "status": "ACTIVE",
        "version": 1,
        "start_date": date(2025, 1, 1),
        "end_date": None,
        "currency": "KRW",
        "fiscal_year": 2026,
        "period_no": 1,
        "period_start": date(2026, 1, 1),
        "period_end": date(2026, 1, 31),
        "projection": projection,
    }


class Repository:
    def __init__(self, candidates=()):
        self.candidates = list(candidates)
        self.calls = []
        self.periods = None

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
            boundary = (
                request["after_project_code"],
                date.fromisoformat(request["after_period_start"]),
            )
            candidates = [
                item
                for item in candidates
                if (item["project_code"], item["period_start"]) > boundary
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
                    "projection_version": request["projection_version"]
                    or candidate["projection"]["projection_version"],
                }
        return None


class QueryService:
    def resolve_project_reference(self, *, project_code, **_):
        suffix = int(project_code[-4:])
        candidate = _candidate(suffix=suffix)
        return {
            "project_id": candidate["project_id"],
            "project_code": project_code,
            "name": candidate["project_name"],
            "status": "ACTIVE",
            "version": 1,
            "start_date": candidate["start_date"],
            "end_date": None,
            "currency": "KRW",
        }


class OrganizationProjects:
    def __init__(self) -> None:
        self.query_service = QueryService()
        self.calls = []
        self.allowed_codes = None
        self.revisions = []

    def authorize_projects(self, **request):
        self.calls.append(request)
        assert request["required_scope"] == ORGANIZATION_PROJECT_PNL_READ_SCOPE
        revision = self.revisions.pop(0) if self.revisions else REVISION
        allowed = self.allowed_codes
        items = [
            {
                "project_code": item["project_code"],
                "name": item["project_name"],
                "status": "ACTIVE",
                "organization_project_evidence_hash": "sha256:" + "b" * 64,
            }
            for item in request["projects"]
            if allowed is None or item["project_code"] in allowed
        ]
        return {
            "selector": request["selector"],
            "organization_scope": {
                "root_org_unit_code": "TEAM-A",
                "receipt_hash": "sha256:" + "c" * 64,
            },
            "organization_receipt": {"receipt_hash": "sha256:" + "c" * 64},
            "authority_revision": revision,
            "items": items,
            "omission_reason_codes": [],
        }


class PrivacyGuard:
    def __init__(self) -> None:
        self.calls = []
        self.failure = None

    def protect(self, projection, **request):
        self.calls.append((projection, request))
        if self.failure is not None:
            raise self.failure
        return dict(projection)


def _service(candidates=()):
    repository = Repository(candidates)
    projects = OrganizationProjects()
    privacy = PrivacyGuard()
    service = EosOrganizationProjectPnlService(
        repository=repository,
        organization_projects=projects,
        privacy_guard=privacy,
        cursor_codec=EosOrganizationResourceCursorCodec(SECRET),
        clock=lambda: NOW,
    )
    return repository, projects, privacy, service


def _selector():
    return {"mode": "FISCAL_YEAR", "fiscal_year": 2026}


def _organization_selector():
    return {
        "scope_mode": "LED_ORGANIZATION",
        "organization_hint": "TEAM-A",
        "roster_time_mode": "DURING",
    }


def test_list_reuses_project_authority_privacy_and_stable_pagination() -> None:
    _repository, projects, privacy, service = _service(
        [_candidate(suffix=1), _candidate(suffix=2)]
    )
    first = service.list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=LEADER,
        selector=_selector(),
        organization_selector=_organization_selector(),
        limit=1,
        cursor=None,
        correlation_id="yb6-list-1",
    )
    second = service.list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=LEADER,
        selector=_selector(),
        organization_selector=_organization_selector(),
        limit=1,
        cursor=first["next_cursor"],
        correlation_id="yb6-list-2",
    )

    assert first["items"][0]["project_code"] == "T001D260001"
    assert second["items"][0]["project_code"] == "T001D260002"
    assert first["items"][0]["posted_operating_result"] == "600.0000"
    assert projects.calls[0]["operation_id"] == "FINANCE.PROJECT_PNL.READ"
    assert privacy.calls[0][1]["authorization"].project_role == "LED_ORGANIZATION"
    assert privacy.calls[0][1]["authorization"].authorization_revision_hash == REVISION


def test_get_is_period_specific_and_privacy_protected() -> None:
    _repository, _projects, privacy, service = _service([_candidate(suffix=1)])
    result = service.get_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=LEADER,
        project_code="T001D260001",
        selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
        organization_selector=_organization_selector(),
        correlation_id="yb6-get",
    )

    assert result["item"]["project_code"] == "T001D260001"
    assert result["item"]["watermark"]["posting"] == "posting:2"
    assert privacy.calls[0][1]["historical_version_requested"] is False


def test_unauthorized_project_is_omitted_without_partial_pnl_leak() -> None:
    _repository, projects, _privacy, service = _service(
        [_candidate(suffix=1), _candidate(suffix=2)]
    )
    projects.allowed_codes = {"T001D260001"}
    result = service.list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=LEADER,
        selector=_selector(),
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb6-filter",
    )

    assert [item["project_code"] for item in result["items"]] == ["T001D260001"]
    assert "T001D260002" not in str(result)


def test_privacy_denial_and_stale_projection_fail_the_whole_query() -> None:
    _repository, _projects, privacy, service = _service([_candidate(suffix=1)])
    privacy.failure = EosPnlPrivacyError(
        "SMALL_CELL_SUPPRESSED",
        "small cell",
        status_code=403,
        reason_code="SMALL_CELL_SUPPRESSED",
    )
    with pytest.raises(EosOrganizationProjectPnlError) as denied:
        service.list_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=LEADER,
            selector=_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb6-privacy",
        )
    assert denied.value.error_code == "SMALL_CELL_SUPPRESSED"

    _repository, _projects, _privacy, service = _service(
        [_candidate(suffix=1, freshness="STALE")]
    )
    with pytest.raises(EosOrganizationProjectPnlError) as stale:
        service.list_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=LEADER,
            selector=_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb6-stale",
        )
    assert stale.value.status_code == 409


def test_empty_result_still_requires_fresh_organization_pnl_authority() -> None:
    _repository, projects, privacy, service = _service([])
    result = service.list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=LEADER,
        selector=_selector(),
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb6-empty",
    )

    assert result["items"] == []
    assert projects.calls[0]["required_scope"] == "project:pnl:read"
    assert privacy.calls == []


def test_scan_limit_missing_projection_and_invalid_inputs_fail_closed() -> None:
    repository, _projects, _privacy, service = _service(
        [_candidate(suffix=1), _candidate(suffix=2)]
    )
    service.maximum_scan = 1
    with pytest.raises(EosOrganizationProjectPnlError) as broad:
        service.list_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=LEADER,
            selector=_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb6-broad",
        )
    assert broad.value.error_code == "ORGANIZATION_PROJECT_PNL_SCAN_LIMIT_EXCEEDED"

    repository.candidates = []
    with pytest.raises(EosOrganizationProjectPnlError) as missing:
        service.get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=LEADER,
            project_code="T001D260001",
            selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
            organization_selector=_organization_selector(),
            correlation_id="yb6-missing",
        )
    assert missing.value.status_code == 404

    with pytest.raises(EosOrganizationProjectPnlError):
        service.list_project_pnl(
            tenant_id=TENANT,
            company_id="not-a-uuid",
            subject_id=LEADER,
            selector=_selector(),
            organization_selector=_organization_selector(),
            limit=True,
            cursor=None,
            correlation_id="yb6-invalid",
        )

    with pytest.raises(EosOrganizationProjectPnlError):
        service.list_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=LEADER,
            selector=_selector(),
            organization_selector=_organization_selector(),
            limit=True,
            cursor=None,
            correlation_id="yb6-invalid-limit",
        )


def test_get_rejects_ambiguous_period_unauthorized_project_and_bad_version() -> None:
    repository, projects, _privacy, service = _service([_candidate(suffix=1)])
    repository.periods = (
        {
            "period_id": PERIOD,
            "fiscal_year": 2026,
            "period_no": 1,
            "start_date": "2026-01-01",
            "end_date": "2026-01-31",
            "state": "CLOSED",
            "version": 2,
        },
        {
            "period_id": "20000000-0000-4000-8000-000000000002",
            "fiscal_year": 2026,
            "period_no": 2,
            "start_date": "2026-02-01",
            "end_date": "2026-02-28",
            "state": "CLOSED",
            "version": 2,
        },
    )
    with pytest.raises(EosOrganizationProjectPnlError) as ambiguous:
        service.get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=LEADER,
            project_code="T001D260001",
            selector=_selector(),
            organization_selector=_organization_selector(),
            correlation_id="yb6-ambiguous",
        )
    assert ambiguous.value.status_code == 409

    repository.periods = None
    projects.allowed_codes = set()
    with pytest.raises(EosOrganizationProjectPnlError) as denied:
        service.get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=LEADER,
            project_code="T001D260001",
            selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
            organization_selector=_organization_selector(),
            correlation_id="yb6-get-denied",
        )
    assert denied.value.status_code == 404

    with pytest.raises(EosOrganizationProjectPnlError):
        service.get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=LEADER,
            project_code="bad-project",
            selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
            organization_selector=_organization_selector(),
            projection_version=True,
            correlation_id="yb6-invalid-get",
        )


def test_default_selector_timezone_and_period_authority_drift_are_guarded() -> None:
    _repository, projects, _privacy, service = _service([_candidate(suffix=1)])
    result = service.list_project_pnl(
        tenant_id=TENANT,
        company_id=COMPANY,
        subject_id=LEADER,
        selector=None,
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb6-default",
    )
    assert result["applied_selector"]["mode"] == "FISCAL_YEAR"

    service.business_timezone = "Invalid/Timezone"
    with pytest.raises(EosOrganizationProjectPnlError) as timezone:
        service.list_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=LEADER,
            selector=None,
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb6-timezone",
        )
    assert timezone.value.retryable is True

    service.business_timezone = "Asia/Seoul"
    second = {
        **_candidate(suffix=2),
        "period_id": "20000000-0000-4000-8000-000000000002",
        "period_start": date(2026, 2, 1),
        "period_end": date(2026, 2, 28),
    }
    projects.revisions = [REVISION, "sha256:" + "9" * 64]
    context = {
        "tenant_id": TENANT,
        "company_id": COMPANY,
        "subject_id": LEADER,
        "selector": {
            "range_start": "2026-01-01T00:00:00+00:00",
            "range_end": "2026-03-01T00:00:00+00:00",
            "status_filter": ["ACTIVE"],
        },
        "period_ids": [PERIOD, second["period_id"]],
    }
    with pytest.raises(EosOrganizationProjectPnlError) as drift:
        service._authorize_and_protect(
            context=context,
            candidates=[_candidate(suffix=1), second],
            organization_selector=_organization_selector(),
            historical_version_requested=False,
        )
    assert drift.value.error_code == "ORGANIZATION_PROJECT_PNL_AUTHORITY_CHANGED"


def test_defensive_input_and_unresolved_authority_branches_fail_closed() -> None:
    _repository, projects, _privacy, service = _service([_candidate(suffix=1)])
    with pytest.raises(EosOrganizationProjectPnlError):
        service.list_project_pnl(
            tenant_id="bad tenant",
            company_id=COMPANY,
            subject_id=LEADER,
            selector=_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb6-bad-tenant",
        )

    with pytest.raises(EosOrganizationProjectPnlError):
        service.get_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=LEADER,
            project_code="T001D260001",
            selector={"mode": "FISCAL_MONTH", "fiscal_year": 2026, "fiscal_month": 1},
            organization_selector=_organization_selector(),
            projection_version=True,
            correlation_id="yb6-bad-version",
        )

    service.clock = lambda: "not-a-time"
    with pytest.raises(EosOrganizationProjectPnlError):
        service.list_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=LEADER,
            selector=_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb6-bad-clock",
        )
    service.clock = lambda: datetime(2026, 12, 20)  # noqa: DTZ001
    with pytest.raises(EosOrganizationProjectPnlError):
        service.list_project_pnl(
            tenant_id=TENANT,
            company_id=COMPANY,
            subject_id=LEADER,
            selector=_selector(),
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb6-naive-clock",
        )

    service.clock = lambda: NOW
    service.business_timezone = "Invalid/Timezone"
    context = {
        "tenant_id": TENANT,
        "company_id": COMPANY,
        "subject_id": LEADER,
        "selector": {
            "range_start": "2026-01-01T00:00:00+00:00",
            "range_end": "2026-02-01T00:00:00+00:00",
            "status_filter": ["ACTIVE"],
        },
        "period_ids": [PERIOD],
    }
    with pytest.raises(EosOrganizationProjectPnlError) as timezone:
        service._authorize_and_protect(
            context=context,
            candidates=[_candidate(suffix=1)],
            organization_selector=_organization_selector(),
            historical_version_requested=False,
        )
    assert timezone.value.retryable is True

    service.business_timezone = "Asia/Seoul"
    projects.revisions = [None]
    with pytest.raises(EosOrganizationProjectPnlError) as unresolved:
        service._authorize_and_protect(
            context=context,
            candidates=[_candidate(suffix=1)],
            organization_selector=_organization_selector(),
            historical_version_requested=False,
        )
    assert unresolved.value.retryable is True


def test_project_authority_component_admits_only_registered_read_scopes() -> None:
    service = EosOrganizationProjectOwnerService(
        query_service=SimpleNamespace(),
        cursor_codec=SimpleNamespace(),
        organization_scope=SimpleNamespace(),
        clock=lambda: NOW,
    )
    service._resolve_scope = lambda **_: {
        "receipt": {
            "root_org_unit_code": "TEAM-A",
            "selector": {"roster_time_mode": "DURING"},
            "selected_member": None,
            "authorized_subject_count": 0,
            "receipt_hash": "sha256:" + "c" * 64,
        },
        "authorized_subjects": [],
    }
    service._admit_operation_authority = lambda _receipt, required_scope: REVISION
    service._admit_projects = lambda **_: ([], [])

    admitted = service.authorize_projects(
        tenant_id=TENANT,
        subject_id=LEADER,
        selector=_selector(),
        organization_selector=_organization_selector(),
        operation_id="FINANCE.PROJECT_PNL.READ",
        required_scope=ORGANIZATION_PROJECT_PNL_READ_SCOPE,
        projects=(),
    )
    assert admitted["authority_revision"] == REVISION

    with pytest.raises(EosOrganizationProjectOwnerError):
        service.authorize_projects(
            tenant_id=TENANT,
            subject_id=LEADER,
            selector=_selector(),
            organization_selector=_organization_selector(),
            operation_id="FINANCE.PROJECT_PNL.READ",
            required_scope="project:admin",
            projects=(),
        )


def test_temporal_api_dispatches_led_organization_queries() -> None:
    _repository, _projects, _privacy, service = _service([_candidate(suffix=1)])
    app = FastAPI()
    app.state.eos_project_pnl_temporal_service = None
    app.state.eos_organization_project_pnl = service
    register_project_pnl_temporal_routes(app)
    client = TestClient(app)
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-eos",
        scopes=(DEFAULT_SERVICE_SCOPE,),
    )
    headers = {
        "Authorization": f"Bearer {token.access_token}",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Company-Id": COMPANY,
        "X-NeX-Subject-Id": LEADER,
    }
    listed = client.post(
        "/internal/v2/finance/project-pnl:temporal-list",
        headers=headers,
        json={
            "selector": _selector(),
            "organization_scope": _organization_selector(),
        },
    )
    fetched = client.post(
        "/internal/v2/finance/project-pnl:temporal-get",
        headers=headers,
        json={
            "selector": {
                "mode": "FISCAL_MONTH",
                "fiscal_year": 2026,
                "fiscal_month": 1,
            },
            "organization_scope": _organization_selector(),
            "project_code": "T001D260001",
        },
    )
    invalid = client.post(
        "/internal/v2/finance/project-pnl:temporal-list",
        headers=headers,
        json={"organization_scope": []},
    )

    assert listed.status_code == 200
    assert fetched.status_code == 200
    assert invalid.status_code == 400
    assert listed.headers["cache-control"] == "no-store, max-age=0"
