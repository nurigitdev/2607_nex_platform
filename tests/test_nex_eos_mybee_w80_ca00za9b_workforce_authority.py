"""Owner repository component tests, not installed signed-service acceptance."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos import (
    EOS_METADATA,
    OrganizationMembershipInput,
    OrgUnitInput,
    PositionAssignmentInput,
    PositionInput,
    SqlAlchemyEosOrganizationRepository,
)
from nex_eos.authorization import AuthorizationSubjectDenied
from nex_eos.employee_directory import (
    EmployeeProfileInput,
    SqlAlchemyEosEmployeeDirectoryRepository,
)
from nex_eos.hr_workforce_api import register_hr_workforce_routes
from nex_eos.hr_workforce_authority import (
    EosHrWorkforceAuthorityService,
    HrWorkforceAuthorityError,
)
from nex_eos.legal_entities import LegalEntityInput, SqlAlchemyEosLegalEntityRepository
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_authority_contracts import (
    HR_COMPANY_ACTIONS,
    HR_SELF_SCOPE,
    HR_TEAM_SCOPE,
    HrRosterQuery,
    HrWorkforceQuery,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BASE = datetime(2026, 10, 1, tzinfo=UTC)
NOW = datetime(2026, 12, 15, tzinfo=UTC)
TENANT = "workforce-component"


class Authorization:
    def __init__(self):
        self.active = True
        self.scopes = [HR_SELF_SCOPE, HR_TEAM_SCOPE, *HR_COMPANY_ACTIONS]
        self.revision = "a" * 64
        self.error = None
        self.overrides = {}

    def effective_authorization(self, *, tenant_id, subject_id):
        if self.error:
            raise self.error
        return {
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "active": self.active,
            "scopes": self.scopes,
            "revision_hash": self.revision,
            **self.overrides,
        }


def prepare_owner(sessions, monkeypatch):
    # Simulated input clock exercises the real append-only writers, not raw history INSERTs.
    clock = [BASE]
    native = datetime

    class Meta(type):
        def __instancecheck__(cls, value):
            return isinstance(value, native)

    class Clock(native, metaclass=Meta):
        @classmethod
        def now(cls, tz=None):
            return clock[0].astimezone(tz)

    monkeypatch.setattr("nex_eos.organization.datetime", Clock)
    org = SqlAlchemyEosOrganizationRepository(sessions)
    employees = SqlAlchemyEosEmployeeDirectoryRepository(sessions)
    company, root, team, other, position, assignment = [str(uuid4()) for _ in range(6)]
    SqlAlchemyEosLegalEntityRepository(sessions).create_legal_entity(
        LegalEntityInput(
            TENANT,
            company,
            "LEGAL-A",
            "Company",
            "KRW",
            "KRW",
            "Asia/Seoul",
            BASE.date(),
        )
    )
    for unit, code, kind, parent in (
        (root, "LEGAL-A", "COMPANY", None),
        (team, "TEAM-A", "TEAM", root),
        (other, "TEAM-B", "TEAM", root),
    ):
        org.create_org_unit(
            OrgUnitInput(
                TENANT, unit, code, code, kind, BASE, parent_org_unit_id=parent
            )
        )
    memberships = {}

    def add(subject, unit, start=BASE, end=None, status="ACTIVE", profile=True):
        mid = str(uuid4())
        org.assign_membership(
            OrganizationMembershipInput(
                TENANT,
                mid,
                unit,
                {"type": "oa.user", "id": subject},
                start,
                effective_until=end,
            )
        )
        memberships[subject] = mid
        if profile:
            employees.create_or_replay(
                EmployeeProfileInput(
                    TENANT,
                    subject,
                    "E-" + subject,
                    "Person",
                    unit,
                    "Member",
                    subject + "@example.test",
                    "010-0000-0000",
                    status=status,
                )
            )

    add("leader", team)
    add("member", team)
    add("outsider", other)
    add("departed", team, end=datetime(2026, 11, 16, tzinfo=UTC), status="SUSPENDED")
    add("joiner", team, start=datetime(2026, 11, 10, tzinfo=UTC))
    org.create_position(PositionInput(TENANT, position, "TEAM_LEAD", team))
    org.assign_position(
        PositionAssignmentInput(
            TENANT, assignment, position, {"type": "oa.user", "id": "leader"}, BASE
        )
    )
    authorization = Authorization()
    runtime = SimpleNamespace(
        sessions=sessions,
        company=company,
        root=root,
        team=team,
        other=other,
        org=org,
        add=add,
        clock=clock,
        assignment=assignment,
        memberships=memberships,
        authorization=authorization,
    )
    runtime.service = EosHrWorkforceAuthorityService(
        sessions, authorization, clock=lambda: NOW
    )
    return runtime


@pytest.fixture
def owner(monkeypatch):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    try:
        yield prepare_owner(sessionmaker(engine, expire_on_commit=False), monkeypatch)
    finally:
        engine.dispose()


def query(owner, scope="COMPANY", **updates):
    values = {
        "company_id": owner.company,
        "scope_kind": scope,
        "action": {
            "SELF": HR_SELF_SCOPE,
            "TEAM": HR_TEAM_SCOPE,
            "COMPANY": "hr:attendance-period:close",
        }[scope],
        "period_start": date(2026, 11, 1),
        "period_end": date(2026, 11, 30),
    }
    return HrRosterQuery(**{**values, **updates})


def resolve(owner, selector=None, actor="leader", tenant=TENANT):
    return owner.service.resolve_roster(
        tenant_id=tenant, actor_subject_id=actor, query=selector or query(owner)
    )


def test_company_roster_preserves_join_leave_and_suspended_target_history(owner):
    result = resolve(owner)
    assert result["history_complete"] and result["period_complete"]
    items = {item["employee_ref"]: item for item in result["items"]}
    assert set(items) == {"leader", "member", "outsider", "departed", "joiner"}
    assert items["departed"]["intervals"][-1]["interval_end"].startswith(
        "2026-11-16T00:00:00"
    )
    assert items["joiner"]["intervals"][0]["interval_start"].startswith(
        "2026-11-10T00:00:00"
    )
    assert not any(
        key in str(result) for key in ("@example.test", "010-0000")
    )


def test_self_and_team_never_expand_to_company(owner):
    assert [
        item["employee_ref"] for item in resolve(owner, query(owner, "SELF"))["items"]
    ] == ["leader"]
    assert {
        item["employee_ref"] for item in resolve(owner, query(owner, "TEAM"))["items"]
    } == {"leader", "member", "departed", "joiner"}
    with pytest.raises(HrWorkforceAuthorityError) as outside:
        resolve(owner, query(owner, "TEAM", employee_ref="outsider"))
    assert outside.value.status_code == 404
    with pytest.raises(HrWorkforceAuthorityError, match="another employee") as denied:
        resolve(owner, query(owner, "SELF", employee_ref="member"))
    assert denied.value.status_code == 403


def test_historical_leadership_does_not_restore_current_authority(owner):
    owner.clock[0] = datetime(2026, 12, 1, tzinfo=UTC)
    owner.org.transition_position_assignment(
        tenant_id=TENANT,
        position_assignment_id=owner.assignment,
        expected_version=1,
        status="INACTIVE",
    )
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(owner, query(owner, "TEAM"))
    assert denied.value.status_code == 403


def test_stable_pages_refresh_authorization_but_bind_the_same_source(owner):
    first = resolve(owner, query(owner, page_size=2))
    owner.service._clock = lambda: NOW + timedelta(seconds=2)
    second = resolve(
        owner, query(owner, page_size=2, page=2, source_hash=first["source_hash"])
    )
    third = resolve(
        owner, query(owner, page_size=2, page=3, source_hash=first["source_hash"])
    )
    assert second["source_hash"] == first["source_hash"] == third["source_hash"]
    assert second["authorization"]["checked_at"] != first["authorization"]["checked_at"]
    assert not third["has_next"]
    assert (
        len(
            {
                item["employee_ref"]
                for page in (first, second, third)
                for item in page["items"]
            }
        )
        == 5
    )
    owner.add("newcomer", owner.team, start=datetime(2026, 11, 20, tzinfo=UTC))
    with pytest.raises(HrWorkforceAuthorityError, match="source changed"):
        resolve(owner, query(owner, page=2, source_hash=first["source_hash"]))


@pytest.mark.parametrize(
    "overrides,status",
    [
        ({"active": False}, 403),
        ({"tenant_id": "other"}, 403),
        ({"subject_id": "other"}, 403),
        ({"scopes": []}, 403),
        ({"revision_hash": "invalid"}, 503),
    ],
)
def test_current_authority_is_validated(owner, overrides, status):
    owner.authorization.overrides = overrides
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(owner)
    assert denied.value.status_code == status


@pytest.mark.parametrize(
    "error,status",
    [(AuthorizationSubjectDenied("inactive"), 403), (TimeoutError("offline"), 503)],
)
def test_inactive_is_denial_not_network_unavailability(owner, error, status):
    owner.authorization.error = error
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(owner)
    assert denied.value.status_code == status


def test_company_tenant_future_and_missing_mapping_fail_closed(owner):
    for selector, tenant, actor, status in (
        (query(owner, company_id=uuid4()), TENANT, "leader", 403),
        (query(owner), "other", "leader", 403),
        (query(owner), TENANT, "departed", 403),
        (
            query(owner, period_start=date(2027, 1, 1), period_end=date(2027, 1, 2)),
            TENANT,
            "leader",
            422,
        ),
    ):
        with pytest.raises(HrWorkforceAuthorityError) as denied:
            resolve(owner, selector, tenant=tenant, actor=actor)
        assert denied.value.status_code == status
    owner.add("unmapped", owner.team, profile=False)
    with pytest.raises(HrWorkforceAuthorityError, match="mapping is incomplete"):
        resolve(owner)


def test_workforce_mapping_is_the_verified_subject_not_a_synthesized_number(owner):
    command = HrWorkforceQuery(
        company_id=owner.company,
        scope_kind="SELF",
        action=HR_SELF_SCOPE,
        business_date=date(2026, 11, 2),
        employee_ref="leader",
    )
    result = owner.service.resolve_workforce(
        tenant_id=TENANT, actor_subject_id="leader", query=command
    )
    assert result["schema_version"] == "eos.hr-workforce-authority.v1"
    assert result["items"][0]["employee_ref"] == "leader"
    with pytest.raises(HrWorkforceAuthorityError) as missing:
        owner.service.resolve_workforce(
            tenant_id=TENANT,
            actor_subject_id="leader",
            query=command.model_copy(
                update={
                    "scope_kind": "COMPANY",
                    "action": "hr:attendance:review",
                    "employee_ref": "missing",
                }
            ),
        )
    assert missing.value.status_code == 404


def test_http_route_requires_separate_service_and_user_authority(owner):
    app = FastAPI()
    app.state.eos_hr_workforce_authority = owner.service
    register_hr_workforce_routes(app)
    client = TestClient(app)
    path = "/internal/v1/hr/attendance-roster:resolve"
    headers = {"X-NeX-Tenant-Id": TENANT, "X-NeX-Subject-Id": "leader"}
    payload = query(owner).model_dump(mode="json")
    assert client.post(path, json=payload, headers=headers).status_code == 401

    def token(
        service="nex-hr", scopes=("service:call", "organization:attendance:resolve")
    ):
        return issue_mock_service_token(
            service_id=service, audience="nex-eos", scopes=scopes
        ).access_token

    headers["Authorization"] = "Bearer " + token()
    response = client.post(path, json=payload, headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"].startswith("no-store")
    owner.authorization.active = False
    denied = client.post(path, json=payload, headers=headers)
    assert denied.status_code == 403 and denied.headers["cache-control"] == "no-store"
    owner.authorization.active = True
    assert (
        client.post(
            path, json={**payload, "actor_subject_id": "outsider"}, headers=headers
        ).status_code
        == 422
    )
    for bearer, status in (
        (token("nex-ae-api"), 403),
        (token(scopes=("service:call",)), 401),
    ):
        assert (
            client.post(
                path,
                json=payload,
                headers={**headers, "Authorization": "Bearer " + bearer},
            ).status_code
            == status
        )
    app.state.eos_hr_workforce_authority = None
    assert client.post(path, json=payload, headers=headers).status_code == 503


def assert_owner_consumer_wire_interop(owner):
    """Actual owner responses over a test transport; not a signed installed E2E."""
    import httpx
    from nex_hr.owner_authority_client import HttpEosHrAuthorityClient

    app = FastAPI()
    app.state.eos_hr_workforce_authority = owner.service
    register_hr_workforce_routes(app)
    api = TestClient(app)

    def bridge(request):
        response = api.post(
            request.url.path, content=request.content, headers=dict(request.headers)
        )
        return httpx.Response(
            response.status_code, content=response.content, headers=response.headers
        )

    token = issue_mock_service_token(
        service_id="nex-hr",
        audience="nex-eos",
        scopes=("service:call", "organization:attendance:resolve"),
    ).access_token
    consumer = HttpEosHrAuthorityClient(
        "http://eos.test",
        token,
        transport=httpx.MockTransport(bridge),
        clock=lambda: NOW,
    )
    pages = consumer.resolve_roster(
        tenant_id=TENANT, actor_subject_id="leader", query=query(owner, page_size=2)
    )
    assert sum(len(page.items) for page in pages) == 5
    workforce = consumer.resolve_workforce(
        tenant_id=TENANT,
        actor_subject_id="leader",
        query=HrWorkforceQuery(
            company_id=owner.company,
            scope_kind="SELF",
            action=HR_SELF_SCOPE,
            business_date=date(2026, 11, 2),
            employee_ref="leader",
        ),
    )
    assert workforce.items[0].employee_ref == "leader"


def test_owner_and_consumer_protocol_interoperate_without_authored_response_fixtures(
    owner,
):
    assert_owner_consumer_wire_interop(owner)


def test_current_period_is_explicitly_incomplete_and_not_close_authority(owner):
    result = resolve(
        owner, query(owner, period_start=NOW.date(), period_end=NOW.date())
    )
    assert not result["period_complete"]
    current_month = resolve(
        owner,
        query(owner, period_start=date(2026, 12, 1), period_end=date(2026, 12, 31)),
    )
    assert not current_month["period_complete"]
    assert datetime.fromisoformat(current_month["observed_until"]) == NOW


def test_current_period_pagination_freezes_observation_not_authorization(owner):
    selector = query(
        owner,
        period_start=NOW.date(),
        period_end=NOW.date(),
        page_size=2,
        observation_time=NOW,
    )
    first = resolve(owner, selector)
    owner.service._clock = lambda: NOW + timedelta(seconds=3)
    second = resolve(
        owner,
        selector.model_copy(update={"page": 2, "source_hash": first["source_hash"]}),
    )
    assert first["source_hash"] == second["source_hash"]
    assert first["observed_until"] == second["observed_until"]
    assert not first["period_complete"]


def test_closed_period_source_does_not_change_when_receipts_are_renewed(owner):
    first = resolve(owner, query(owner, observation_time=NOW))
    owner.service._clock = lambda: NOW + timedelta(seconds=5)
    second = resolve(owner, query(owner, observation_time=NOW + timedelta(seconds=5)))
    assert first["source_hash"] == second["source_hash"]
    assert first["query_hash"] == second["query_hash"]
    assert first["authorization"] != second["authorization"]


def test_team_authority_change_during_resolution_is_not_accepted(owner, monkeypatch):
    original = owner.authorization.effective_authorization
    calls = []

    def changing(**kwargs):
        calls.append(kwargs)
        if len(calls) > 1:
            owner.authorization.revision = "b" * 64
        return original(**kwargs)

    monkeypatch.setattr(owner.authorization, "effective_authorization", changing)
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(owner, query(owner, "TEAM"))
    assert denied.value.code == "HR_AUTHORITY_CHANGED"


def test_empty_malformed_oa_and_unaware_clock_fail_closed(owner):
    owner.authorization.effective_authorization = lambda **kwargs: None
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(owner)
    assert denied.value.status_code == 503
    owner.service._clock = lambda: NOW.replace(tzinfo=None)
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(owner)
    assert denied.value.code == "HR_AUTHORIZATION_CLOCK_INVALID"


def test_component_openapi_is_promoted_without_widening_existing_admin_routes():
    from nex_eos.app import create_eos_app

    app = create_eos_app(environ={})
    assert app.state.eos_hr_workforce_authority is None
    runtime = app.openapi()
    spec = yaml.safe_load(Path("contracts/openapi/nex-eos.openapi.yaml").read_text())
    for path in (
        "/internal/v1/hr/attendance-context:resolve",
        "/internal/v1/hr/workforce:resolve",
        "/internal/v1/hr/attendance-roster:resolve",
    ):
        assert (
            runtime["paths"][path]["post"]["operationId"]
            == spec["paths"][path]["post"]["operationId"]
        )
        assert spec["paths"][path]["post"]["x-nex-caller-service-ids"] == ["nex-hr"]
    for name in (
        "HrAttendanceContext",
        "HrAttendanceContextQuery",
        "HrRosterQuery",
        "HrWorkforceQuery",
        "HrRosterAuthority",
        "CurrentHrAuthorization",
        "WorkforceEmployee",
        "WorkforceInterval",
    ):
        assert (
            spec["components"]["schemas"][name]
            == runtime["components"]["schemas"][name]
        )


def test_pre_foundation_observation_is_not_invented_from_current_directory(owner):
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(
            owner,
            query(owner, period_start=date(2026, 9, 1), period_end=date(2026, 9, 30)),
        )
    assert denied.value.status_code in {404, 409}


@pytest.mark.parametrize("observed", [datetime(2027, 1, 1, tzinfo=UTC), BASE])
def test_observation_boundary_cannot_select_future_or_empty_period(owner, observed):
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(owner, query(owner, observation_time=observed))
    assert denied.value.status_code == 422


def test_membership_transfer_keeps_historical_intervals_not_profile_org(owner):
    transfer = datetime(2026, 11, 15, tzinfo=UTC)
    owner.clock[0] = transfer
    owner.org.transition_membership(
        tenant_id=TENANT,
        org_membership_id=owner.memberships["member"],
        expected_version=1,
        status="INACTIVE",
    )
    owner.org.assign_membership(
        OrganizationMembershipInput(
            TENANT,
            str(uuid4()),
            owner.other,
            {"type": "oa.user", "id": "member"},
            transfer,
        )
    )
    company = resolve(owner)
    intervals = next(
        item["intervals"]
        for item in company["items"]
        if item["employee_ref"] == "member"
    )
    assert {str(item["org_unit_id"]) for item in intervals} == {owner.team, owner.other}
    team = resolve(owner, query(owner, "TEAM"))
    intervals = next(
        item["intervals"] for item in team["items"] if item["employee_ref"] == "member"
    )
    assert all(
        datetime.fromisoformat(item["interval_end"]) <= transfer for item in intervals
    )


def test_current_leadership_of_another_company_is_not_company_authority(owner):
    company, root, position, assignment = [str(uuid4()) for _ in range(4)]
    SqlAlchemyEosLegalEntityRepository(owner.sessions).create_legal_entity(
        LegalEntityInput(
            TENANT,
            company,
            "LEGAL-B",
            "Other company",
            "KRW",
            "KRW",
            "Asia/Seoul",
            BASE.date(),
        )
    )
    owner.org.create_org_unit(
        OrgUnitInput(TENANT, root, "LEGAL-B", "Other company", "COMPANY", BASE)
    )
    owner.org.create_position(PositionInput(TENANT, position, "CEO", root))
    owner.org.assign_position(
        PositionAssignmentInput(
            TENANT, assignment, position, {"type": "oa.user", "id": "leader"}, BASE
        )
    )
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(owner, query(owner, "TEAM", organization_hint="LEGAL-B"))
    assert denied.value.code == "HR_TEAM_COMPANY_DENIED"


def test_roster_limits_and_missing_legal_mapping_fail_closed(owner, monkeypatch):
    monkeypatch.setattr("nex_eos.hr_workforce_authority.MAX_EMPLOYEES", 2)
    with pytest.raises(HrWorkforceAuthorityError, match="Narrow"):
        resolve(owner)
    monkeypatch.setattr(
        SqlAlchemyEosLegalEntityRepository,
        "get_legal_entity",
        lambda *args, **kwargs: None,
    )
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(owner)
    assert denied.value.code == "HR_COMPANY_UNPROVEN"


def test_raw_source_failure_returns_retryable_503(owner, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError

    def unavailable(*args):
        raise SQLAlchemyError("private database detail")

    monkeypatch.setattr(owner.service, "_resolve", unavailable)
    with pytest.raises(HrWorkforceAuthorityError) as denied:
        resolve(owner)
    assert denied.value.status_code == 503
    assert "private database" not in denied.value.detail


@pytest.mark.parametrize("failure", [None, "graph", "cursor", "limit"])
def test_internal_history_pagination_is_bounded_and_consistent(monkeypatch, failure):
    calls = []

    def page(**kwargs):
        calls.append(kwargs)
        return {
            "organization_graph_digests": [
                "graph-b" if len(calls) > 1 and failure == "graph" else "graph-a"
            ],
            "history_completeness": ["COMPLETE"],
            "roster_intervals": [{}],
            "next_roster_cursor": "cursor-a"
            if len(calls) == 1 or failure == "cursor"
            else None,
        }

    if failure == "limit":
        monkeypatch.setattr("nex_eos.hr_workforce_authority.MAX_INTERVALS", 1)
    arguments = (
        SimpleNamespace(resolve_interval_observation=page),
        TENANT,
        "root",
        BASE,
        NOW,
    )
    if failure:
        with pytest.raises(HrWorkforceAuthorityError):
            EosHrWorkforceAuthorityService._collect(*arguments)
    else:
        rows, graphs, completeness = EosHrWorkforceAuthorityService._collect(*arguments)
        assert (
            rows == [{}, {}] and graphs == ["graph-a"] and completeness == {"COMPLETE"}
        )
    assert len(calls) == 2


def test_non_employee_principals_and_non_overlapping_scope_are_excluded(
    owner, monkeypatch
):
    from nex_eos.hr_workforce_authority import _intersect

    row = {
        "principal_id": "member",
        "org_membership_id": "membership",
        "interval_start": BASE.isoformat(),
        "interval_end": (BASE + timedelta(days=1)).isoformat(),
    }
    assert (
        _intersect(
            row,
            [
                {
                    **row,
                    "interval_start": NOW.isoformat(),
                    "interval_end": (NOW + timedelta(days=1)).isoformat(),
                }
            ],
        )
        == []
    )
    original = owner.service._collect

    def with_agent(*args):
        rows, graphs, complete = original(*args)
        return (
            [*rows, {"principal_id": "agent-only", "principal_ref_type": "agent"}],
            graphs,
            complete,
        )

    monkeypatch.setattr(owner.service, "_collect", with_agent)
    assert resolve(owner)["total_count"] == 5
