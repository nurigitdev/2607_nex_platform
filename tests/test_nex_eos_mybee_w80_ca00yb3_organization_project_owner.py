from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from nex_eos.authorization import AuthorizationSubjectDenied
from nex_eos.organization_project_owner import (
    ORGANIZATION_PROJECT_PNL_READ_SCOPE,
    EosOrganizationProjectOwnerError,
    EosOrganizationProjectOwnerService,
)
from nex_eos.project_temporal_query import EosTemporalProjectCursorCodec

TENANT = "T001"
LEADER = "leader-001"
NOW = datetime(2026, 12, 16, 3, 4, 5, tzinfo=UTC)
REVISION = "sha256:" + "a" * 64
SECRET = b"w80-ca00yb3-organization-project-owner-secret"


class AuthoritySource:
    def __init__(self) -> None:
        self.scopes = ["tenant:organization:read", "project:project:read"]
        self.revision = REVISION
        self.active = True
        self.failure = None

    def effective_authorization(self, *, tenant_id: str, subject_id: str):
        if self.failure is not None:
            raise self.failure
        return {
            "active": self.active,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": list(self.scopes),
            "revision_hash": self.revision,
        }


class ScopeService:
    def __init__(self, source: AuthoritySource) -> None:
        self.observation_authorizer = SimpleNamespace(authorization_source=source)
        self.requests = []
        self.authorized_override = None

    def resolve(self, **request):
        self.requests.append(request)
        selector = {
            "roster_time_mode": request["roster_time_mode"],
            "observation_time": (
                request["as_of"].isoformat(timespec="microseconds")
                if request["roster_time_mode"] == "AS_OF"
                else None
            ),
            "period_start": (
                request["period_start"].isoformat(timespec="microseconds")
                if request["roster_time_mode"] == "DURING"
                else None
            ),
            "period_end": (
                request["period_end"].isoformat(timespec="microseconds")
                if request["roster_time_mode"] == "DURING"
                else None
            ),
        }
        authorized = (
            self.authorized_override
            if self.authorized_override is not None
            else (
                [
                    {
                        "subject_id": "member-1",
                        "org_unit_id": "org-team",
                        "membership_kind": "PRIMARY",
                        "observation_time": selector["observation_time"],
                        "source_version": 1,
                    },
                    {
                        "subject_id": "member-2",
                        "org_unit_id": "org-team",
                        "membership_kind": "PRIMARY",
                        "observation_time": selector["observation_time"],
                        "source_version": 1,
                    },
                ]
                if request["roster_time_mode"] == "AS_OF"
                else [
                    {
                        "subject_id": "member-1",
                        "org_unit_id": "org-team",
                        "membership_kind": "PRIMARY",
                        "interval_start": selector["period_start"],
                        "interval_end": selector["period_end"],
                        "source_version": 1,
                    },
                    {
                        "subject_id": "member-2",
                        "org_unit_id": "org-team",
                        "membership_kind": "PRIMARY",
                        "interval_start": selector["period_start"],
                        "interval_end": selector["period_end"],
                        "source_version": 1,
                    },
                ]
            )
        )
        return {
            "receipt": {
                "tenant_id": request["tenant_id"],
                "actor_subject_id": request["actor_subject_id"],
                "root_org_unit_id": "org-team",
                "root_org_unit_code": "TEAM-A",
                "oa_current_authority_hash": REVISION,
                "selector": selector,
                "roster_digest": "sha256:" + "b" * 64,
                "selected_member": None,
                "authorized_subject_count": 2,
                "receipt_hash": "sha256:" + "c" * 64,
            },
            "authorized_subjects": authorized,
            "page_receipts": [],
        }


def _project(suffix: int):
    return {
        "tenant_id": TENANT,
        "project_id": f"81000000-0000-4000-8000-{suffix:012d}",
        "project_code": f"T001D26{suffix:04d}",
        "name": f"Project {suffix}",
        "status": "ACTIVE",
        "start_date": None,
        "end_date": None,
        "currency": "KRW",
        "version": 1,
    }


class QueryService:
    def __init__(self) -> None:
        self.projects = [_project(1), _project(2), _project(3)]
        self.subject_set_calls = []
        self.evidence_enabled = True
        self.lifecycle_outcome = "FOUND"

    def list_subject_set_projects_after(self, **request):
        self.subject_set_calls.append(request)
        return [
            item
            for item in self.projects
            if request["after_project_code"] is None
            or item["project_code"] > request["after_project_code"]
        ][: request["limit"]]

    def resolve_project_reference(self, *, project_code=None, name_query=None, **_):
        matches = [
            item
            for item in self.projects
            if item["project_code"] == project_code
            or item["name"].casefold() == str(name_query).casefold()
        ]
        return matches[0]

    def resolve_subject_project_evidence(self, **request):
        if not self.evidence_enabled:
            return {}
        result = {}
        for subject_id in request["subject_ids"]:
            for project_id in request["project_ids"]:
                if subject_id == "member-2" and project_id.endswith("000000000001"):
                    continue
                result[(subject_id, project_id)] = {
                    "outcome": "FOUND",
                    "intervals": [
                        {
                            "valid_from": "2026-01-01T00:00:00.000000+00:00",
                            "valid_to": None,
                            "project_role": "MEMBER",
                        }
                    ],
                    "evidence_hash": "sha256:" + project_id[-1] * 64,
                }
        return result

    def resolve_lifecycle_evidence(self, *, projects, selector, **_):
        return {
            item["project_id"]: {
                "outcome": self.lifecycle_outcome,
                "states": ["ACTIVE"],
                "intervals": [
                    {
                        "valid_from": selector.range_start.isoformat(
                            timespec="microseconds"
                        ),
                        "valid_to": (
                            selector.range_start.isoformat(timespec="microseconds")
                            if selector.point_query
                            else None
                        ),
                        "state": "ACTIVE",
                    }
                ],
                "evidence_hash": "sha256:" + "d" * 64,
            }
            for item in projects
        }


def _service():
    authority = AuthoritySource()
    scope = ScopeService(authority)
    query = QueryService()
    service = EosOrganizationProjectOwnerService(
        query_service=query,
        cursor_codec=EosTemporalProjectCursorCodec(SECRET),
        organization_scope=scope,
        clock=lambda: NOW,
    )
    return authority, scope, query, service


def _organization_selector():
    return {"scope_mode": "LED_ORGANIZATION", "organization_hint": "TEAM-A"}


def test_list_uses_one_set_query_and_pages_without_exposing_subject_ids() -> None:
    _authority, scope, query, service = _service()
    first = service.list_projects(
        tenant_id=TENANT,
        subject_id=LEADER,
        selector={"mode": "CURRENT", "status_filter": ["ACTIVE"]},
        organization_selector=_organization_selector(),
        limit=2,
        cursor=None,
        correlation_id="yb3-list-1",
    )
    second = service.list_projects(
        tenant_id=TENANT,
        subject_id=LEADER,
        selector={"mode": "CURRENT", "status_filter": ["ACTIVE"]},
        organization_selector=_organization_selector(),
        limit=2,
        cursor=first["next_cursor"],
        correlation_id="yb3-list-2",
    )

    assert [item["project_code"] for item in first["items"]] == [
        "T001D260001",
        "T001D260002",
    ]
    assert [item["project_code"] for item in second["items"]] == ["T001D260003"]
    assert first["items"][0]["matched_member_count"] == 1
    assert first["items"][1]["matched_member_count"] == 2
    assert first["organization_scope"]["root_org_unit_code"] == "TEAM-A"
    assert "member-1" not in str(first)
    assert "project_id" not in str(first)
    assert query.subject_set_calls[0]["subject_ids"] == ("member-1", "member-2")
    assert scope.requests[0]["roster_time_mode"] == "AS_OF"


def test_get_applies_independent_organization_and_project_evidence() -> None:
    _authority, _scope, _query, service = _service()
    result = service.get_project(
        tenant_id=TENANT,
        subject_id=LEADER,
        selector={"mode": "CURRENT", "status_filter": ["ACTIVE"]},
        organization_selector=_organization_selector(),
        project_code="T001D260002",
        name_query=None,
        correlation_id="yb3-get",
    )

    assert result["item"]["project_code"] == "T001D260002"
    assert result["item"]["matched_member_count"] == 2
    assert result["authority"]["current_authorization_revision"] == REVISION


def test_date_range_uses_interval_scope_and_temporal_overlap() -> None:
    _authority, scope, _query, service = _service()
    result = service.list_projects(
        tenant_id=TENANT,
        subject_id=LEADER,
        selector={
            "mode": "DATE_RANGE",
            "range_start": "2026-01-01",
            "range_end": "2026-12-01",
            "status_filter": ["ACTIVE"],
        },
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb3-range",
    )

    assert len(result["items"]) == 3
    assert scope.requests[0]["roster_time_mode"] == "DURING"


def test_missing_operation_scope_and_revision_drift_fail_closed() -> None:
    authority, _scope, _query, service = _service()
    authority.scopes = ["tenant:organization:read"]
    with pytest.raises(EosOrganizationProjectOwnerError) as denied:
        service.list_projects(
            tenant_id=TENANT,
            subject_id=LEADER,
            selector={"mode": "CURRENT"},
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb3-denied",
        )
    assert denied.value.error_code == "ORGANIZATION_PROJECT_SCOPE_DENIED"

    authority.scopes.append("project:project:read")
    authority.revision = "sha256:" + "e" * 64
    with pytest.raises(EosOrganizationProjectOwnerError) as changed:
        service.get_project(
            tenant_id=TENANT,
            subject_id=LEADER,
            selector={"mode": "CURRENT"},
            organization_selector=_organization_selector(),
            project_code="T001D260001",
            name_query=None,
            correlation_id="yb3-changed",
        )
    assert changed.value.error_code == "ORGANIZATION_PROJECT_AUTHORITY_CHANGED"


def test_empty_roster_returns_an_empty_page_without_project_scan() -> None:
    _authority, scope, query, service = _service()
    scope.authorized_override = []

    result = service.list_projects(
        tenant_id=TENANT,
        subject_id=LEADER,
        selector={"mode": "CURRENT"},
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb3-empty",
    )

    assert result["items"] == []
    assert query.subject_set_calls == []


def test_detail_fails_closed_when_no_member_project_intersection_exists() -> None:
    _authority, _scope, query, service = _service()
    query.evidence_enabled = False

    with pytest.raises(EosOrganizationProjectOwnerError) as missing:
        service.get_project(
            tenant_id=TENANT,
            subject_id=LEADER,
            selector={"mode": "CURRENT"},
            organization_selector=_organization_selector(),
            project_code="T001D260001",
            name_query=None,
            correlation_id="yb3-not-authorized",
        )

    assert missing.value.status_code == 404
    assert (
        missing.value.error_code == "ORGANIZATION_PROJECT_NOT_AUTHORIZED_OR_NOT_FOUND"
    )


def test_authority_unavailable_and_inactive_subject_fail_closed() -> None:
    authority, _scope, _query, service = _service()
    authority.failure = RuntimeError("oa unavailable")
    with pytest.raises(EosOrganizationProjectOwnerError) as unavailable:
        service.list_projects(
            tenant_id=TENANT,
            subject_id=LEADER,
            selector={"mode": "CURRENT"},
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb3-oa-unavailable",
        )
    assert unavailable.value.status_code == 503
    assert unavailable.value.retryable is True

    authority.failure = None
    authority.active = False
    with pytest.raises(EosOrganizationProjectOwnerError) as inactive:
        service.list_projects(
            tenant_id=TENANT,
            subject_id=LEADER,
            selector={"mode": "CURRENT"},
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb3-inactive",
        )
    assert inactive.value.status_code == 403

    authority.active = True
    authority.failure = AuthorizationSubjectDenied("inactive")
    with pytest.raises(EosOrganizationProjectOwnerError) as denied_subject:
        service.list_projects(
            tenant_id=TENANT,
            subject_id=LEADER,
            selector={"mode": "CURRENT"},
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb3-denied-subject",
        )
    assert denied_subject.value.error_code == "ORGANIZATION_PROJECT_SUBJECT_INACTIVE"


def test_invalid_authority_hash_and_lifecycle_omission_are_typed() -> None:
    authority, _scope, query, service = _service()
    authority.revision = REVISION.removeprefix("sha256:")
    accepted = service.list_projects(
        tenant_id=TENANT,
        subject_id=LEADER,
        selector={"mode": "CURRENT"},
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb3-bare-authority",
    )
    assert accepted["authority"]["current_authorization_revision"] == REVISION

    authority.revision = "not-a-hash"
    with pytest.raises(EosOrganizationProjectOwnerError) as invalid_authority:
        service.list_projects(
            tenant_id=TENANT,
            subject_id=LEADER,
            selector={"mode": "CURRENT"},
            organization_selector=_organization_selector(),
            limit=10,
            cursor=None,
            correlation_id="yb3-invalid-authority",
        )
    assert (
        invalid_authority.value.error_code == "ORGANIZATION_PROJECT_AUTHORITY_INVALID"
    )

    authority.revision = REVISION
    query.lifecycle_outcome = "INCOMPLETE_LIFECYCLE_EVIDENCE"
    result = service.list_projects(
        tenant_id=TENANT,
        subject_id=LEADER,
        selector={"mode": "CURRENT"},
        organization_selector=_organization_selector(),
        limit=10,
        cursor=None,
        correlation_id="yb3-lifecycle-omission",
    )
    assert result["items"] == []
    assert result["omission_reason_codes"] == ["INCOMPLETE_LIFECYCLE_EVIDENCE"]


def test_scan_limit_and_invalid_timestamp_fail_closed() -> None:
    _authority, _scope, _query, service = _service()
    service.maximum_scan = 2
    with pytest.raises(EosOrganizationProjectOwnerError) as broad:
        service.list_projects(
            tenant_id=TENANT,
            subject_id=LEADER,
            selector={"mode": "CURRENT"},
            organization_selector=_organization_selector(),
            limit=1,
            cursor=None,
            correlation_id="yb3-broad",
        )
    assert broad.value.error_code == "ORGANIZATION_PROJECT_SCAN_LIMIT_EXCEEDED"

    with pytest.raises(EosOrganizationProjectOwnerError) as invalid_time:
        service.list_projects(
            tenant_id=TENANT,
            subject_id=LEADER,
            selector={"mode": "CURRENT"},
            organization_selector={
                **_organization_selector(),
                "roster_time_mode": "AS_OF",
                "as_of": "not-a-time",
            },
            limit=10,
            cursor=None,
            correlation_id="yb3-invalid-time",
        )
    assert invalid_time.value.error_code == "ORGANIZATION_PROJECT_SELECTOR_INVALID"


def test_current_roster_alias_and_argument_bounds_are_enforced() -> None:
    authority, scope, _query, service = _service()
    service.list_projects(
        tenant_id=TENANT,
        subject_id=LEADER,
        selector={"mode": "CURRENT"},
        organization_selector={
            **_organization_selector(),
            "roster_time_mode": "CURRENT",
        },
        limit=1,
        cursor=None,
        correlation_id="yb3-current-roster",
    )
    assert scope.requests[-1]["roster_time_mode"] == "AS_OF"

    service.list_projects(
        tenant_id=TENANT,
        subject_id=LEADER,
        selector={
            "mode": "DATE_RANGE",
            "range_start": "2026-01-01",
            "range_end": "2026-02-01",
        },
        organization_selector={
            **_organization_selector(),
            "roster_time_mode": "CURRENT",
        },
        limit=1,
        cursor=None,
        correlation_id="yb3-current-roster-historical-projects",
    )
    assert scope.requests[-1]["as_of"] == NOW

    service.get_project(
        tenant_id=TENANT,
        subject_id=LEADER,
        selector={
            "mode": "FISCAL_MONTH",
            "fiscal_year": 2026,
            "fiscal_month": 12,
        },
        organization_selector={
            **_organization_selector(),
            "roster_time_mode": "CURRENT",
        },
        project_code="T001D260001",
        name_query=None,
        correlation_id="yb3-current-roster-historical-detail",
    )
    assert scope.requests[-1]["as_of"] == NOW

    authority.scopes.append(ORGANIZATION_PROJECT_PNL_READ_SCOPE)
    service.authorize_projects(
        tenant_id=TENANT,
        subject_id=LEADER,
        selector={
            "mode": "DATE_RANGE",
            "range_start": "2026-01-01",
            "range_end": "2026-02-01",
        },
        organization_selector={
            **_organization_selector(),
            "roster_time_mode": "CURRENT",
        },
        operation_id="FINANCE.PROJECT_PNL.READ",
        required_scope=ORGANIZATION_PROJECT_PNL_READ_SCOPE,
        projects=(),
    )
    assert scope.requests[-1]["roster_time_mode"] == "AS_OF"
    assert scope.requests[-1]["as_of"] == NOW

    for request in (
        {"tenant_id": "bad tenant", "limit": 1},
        {"tenant_id": TENANT, "limit": 0},
        {"tenant_id": TENANT, "limit": True},
    ):
        with pytest.raises(EosOrganizationProjectOwnerError):
            service.list_projects(
                tenant_id=request["tenant_id"],
                subject_id=LEADER,
                selector={"mode": "CURRENT"},
                organization_selector=_organization_selector(),
                limit=request["limit"],
                cursor=None,
                correlation_id="yb3-invalid-argument",
            )

    with pytest.raises(EosOrganizationProjectOwnerError) as naive_time:
        service.list_projects(
            tenant_id=TENANT,
            subject_id=LEADER,
            selector={"mode": "CURRENT"},
            organization_selector={
                **_organization_selector(),
                "roster_time_mode": "AS_OF",
                "as_of": datetime(2026, 1, 1),  # noqa: DTZ001 - rejection probe
            },
            limit=10,
            cursor=None,
            correlation_id="yb3-naive-time",
        )
    assert naive_time.value.error_code == "ORGANIZATION_PROJECT_SELECTOR_INVALID"


@pytest.mark.parametrize(
    "organization_selector",
    (
        {},
        {"scope_mode": "SELF"},
        {"scope_mode": "LED_ORGANIZATION", "unknown": True},
        {"scope_mode": "LED_ORGANIZATION", "roster_time_mode": "BAD"},
    ),
)
def test_invalid_organization_selector_fails_closed(organization_selector) -> None:
    _authority, _scope, _query, service = _service()
    with pytest.raises(EosOrganizationProjectOwnerError) as invalid:
        service.list_projects(
            tenant_id=TENANT,
            subject_id=LEADER,
            selector={"mode": "CURRENT"},
            organization_selector=organization_selector,
            limit=10,
            cursor=None,
            correlation_id="yb3-invalid",
        )
    assert invalid.value.error_code == "ORGANIZATION_PROJECT_SELECTOR_INVALID"
