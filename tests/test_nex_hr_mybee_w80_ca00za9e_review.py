"""Focused authority/interval component tests, not installed acceptance."""

from dataclasses import replace
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from nex_hr.app import create_hr_app
from nex_hr.attendance_projection import (
    AttendanceProjectionError,
    AttendanceProjectionService,
    InMemoryAttendanceProjectionSource,
)
from nex_hr.attendance_review import AuthenticatedAttendanceReview
from nex_hr.owner_authority_client import HrOwnerAuthorityError
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_authority_contracts import HrAttendanceContextQuery
from sqlalchemy.exc import SQLAlchemyError
from test_nex_hr_mybee_w80_ca00za8_attendance_projection import _day
from test_nex_hr_mybee_w80_ca00za9d1_authority_composition import (
    COMPANY,
    DAY,
    EMPLOYEE,
    NOW,
    TENANT,
    wire_runtime,
)
from test_nex_hr_mybee_w80_ca00za9d1_authority_composition import (
    invoke as reconcile_day,
)


def test_presentation_only_label_does_not_change_existing_day_business_identity():
    commands, _ = wire_runtime()
    first = reconcile_day(commands)
    native = commands.owner_client.transport.handle_request

    def send(request):
        value = native(request).json()
        for item in value["items"]:
            item["display_name"] = "Different presentation label"
        return httpx.Response(200, json=value)

    commands.owner_client = replace(
        commands.owner_client, transport=httpx.MockTransport(send)
    )
    replay = reconcile_day(commands)
    assert replay["day_revision_id"] == first["day_revision_id"] and replay["replayed"]


def prepare():
    commands, calls = wire_runtime()
    source = InMemoryAttendanceProjectionSource(
        days=[
            {
                **_day(subject, day, review_state="UNRESOLVED"),
                "tenant_id": TENANT,
                "company_id": str(COMPANY),
            }
            for subject, day in (
                (EMPLOYEE, DAY),
                (EMPLOYEE, date(2026, 10, 31)),
                ("outsider", DAY),
            )
        ]
    )
    return AuthenticatedAttendanceReview(
        commands.owner_client, AttendanceProjectionService(source), clock=lambda: NOW
    ), calls


def selector(**updates):
    return {
        "company_id": str(COMPANY),
        "period_start": "2026-11-01",
        "period_end": "2026-11-30",
        "scope_kind": "TEAM",
        "action": "hr:attendance:team:read",
        **updates,
    }


def invoke(review, method="review_queue", payload=None, actor="actor"):
    return review.invoke(
        method,
        tenant_id=TENANT,
        actor_subject_id=actor,
        payload=selector() if payload is None else payload,
    )


def test_roster_filters_before_count_and_pagination_and_minimizes_labels():
    review, calls = prepare()
    result = invoke(review)
    assert result["total_count"] == 1
    assert {item["employee_ref"] for item in result["items"]} == {EMPLOYEE}
    assert result["items"][0]["employee_id"]
    assert not any(
        key in str(result)
        for key in ("raw_event_payload", "interval_start", "authorization", "phone")
    )
    assert calls and calls[0].headers["X-NeX-Subject-Id"] == "actor"
    assert invoke(review, "roster")["items"][0]["employee_ref"] == EMPLOYEE


def test_self_owner_and_company_history_have_distinct_authority():
    review, _ = prepare()
    result = invoke(
        review,
        "self_overview",
        selector(
            scope_kind="SELF", action="hr:attendance:self:read", employee_ref=EMPLOYEE
        ),
        actor=EMPLOYEE,
    )
    assert result["total_count"] == 1
    native = review.owner_client.transport.handle_request

    def send(request):
        if request.url.path.endswith("attendance-context:resolve"):
            return httpx.Response(
                200, json=context_value(action="hr:attendance-period:close")
            )
        return native(request)

    review.owner_client = replace(
        review.owner_client, transport=httpx.MockTransport(send)
    )
    assert (
        invoke(
            review,
            "close_history",
            selector(scope_kind="COMPANY", action="hr:attendance-period:close"),
        )["items"]
        == []
    )


@pytest.mark.parametrize(
    "method,payload",
    [
        ("self_overview", selector()),
        ("review_queue", selector(scope_kind="SELF", action="hr:attendance:self:read")),
        ("roster", selector(scope_kind="SELF", action="hr:attendance:self:read")),
        ("close_history", selector()),
        (
            "review_queue",
            selector(scope_kind="COMPANY", action="hr:attendance-period:close"),
        ),
        ("review_queue", selector(authority_receipt={})),
        ("review_queue", selector(company_id="bad")),
        ("review_queue", selector(page_size=5)),
        ("review_queue", selector(employee_intervals=[])),
        ("review_queue", selector(scope_kind="COMPANY", action="wrong")),
    ],
)
def test_unadmitted_selectors_and_scope_never_broaden(method, payload):
    review, _ = prepare()
    with pytest.raises(AttendanceProjectionError):
        invoke(review, method, payload)


@pytest.mark.parametrize(
    "problem,expected",
    [
        ("incomplete", 409),
        ("expired", 403),
        ("denied", 403),
        ("unavailable", 503),
        ("storage", 503),
    ],
)
def test_current_authority_history_freshness_and_storage_fail_closed(problem, expected):
    review, _ = prepare()
    if problem in {"incomplete", "expired"}:
        native = review.owner_client.resolve_roster

        class Owner:
            def resolve_roster(self, **kwargs):
                pages = native(**kwargs)
                if problem == "incomplete":
                    return tuple(
                        item.model_copy(update={"history_complete": False})
                        for item in pages
                    )
                review.clock = lambda: NOW + timedelta(seconds=61)
                return pages

        review.owner_client = Owner()
    elif problem == "storage":

        def fail(**kwargs):
            raise SQLAlchemyError("component storage fault")

        review.projection.source.unresolved_days = fail
    else:

        def fail(**kwargs):
            raise HrOwnerAuthorityError("denied", "component authority", expected)

        review.owner_client = type(
            "Owner", (), {"resolve_roster": staticmethod(fail)}
        )()
    with pytest.raises(AttendanceProjectionError) as rejected:
        invoke(review)
    assert rejected.value.status_code == expected


def context_value(**updates):
    return {
        "schema_version": "eos.hr-attendance-context.v1",
        "tenant_id": TENANT,
        "actor_subject_id": "actor",
        "scope_kind": "COMPANY",
        "action": "hr:attendance:review",
        "company_id": str(COMPANY),
        "company_code": "INPUT",
        "company_name": "Input company",
        "business_timezone": "Asia/Seoul",
        "employee_id": "E-actor",
        "display_name": "검토자",
        "authorization": {
            "revision_hash": "sha256:" + "a" * 64,
            "company_authority_hash": "sha256:" + "c" * 64,
            "checked_at": NOW.isoformat(),
            "expires_at": (NOW + timedelta(seconds=60)).isoformat(),
        },
        **updates,
    }


@pytest.mark.parametrize(
    "change",
    [
        None,
        {"tenant_id": "other"},
        {"actor_subject_id": "other"},
        {"scope_kind": "TEAM"},
        {"business_timezone": "wrong/zone"},
        {"authorization": {}},
        {"action": "hr:attendance-period:close"},
    ],
)
def test_context_is_bound_and_does_not_return_authority_to_browser(change):
    review, _ = prepare()
    value = context_value(**(change or {}))
    review.owner_client = replace(
        review.owner_client,
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=value)),
    )
    query = {"scope_kind": "COMPANY", "action": "hr:attendance:review"}
    if change:
        with pytest.raises(AttendanceProjectionError):
            invoke(review, "context", query)
    else:
        result = invoke(review, "context", query)
        assert result["company_code"] == "INPUT" and result["display_name"] == "검토자"
        assert "authorization" not in result and "actor_subject_id" not in result
    with pytest.raises(ValueError):
        HrAttendanceContextQuery(scope_kind="SELF", action="hr:attendance:review")


def test_projection_http_requires_installed_review_not_raw_service_fallback():
    review, _ = prepare()
    app = create_hr_app(environ={})
    app.state.hr_attendance_projection_service = review.projection
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-hr",
        scopes=("service:call", "hr:attendance-projection:read"),
    ).access_token
    headers = {
        "Authorization": "Bearer " + token,
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": "actor",
    }
    api = TestClient(app)
    path = "/internal/v1/attendance-projections/review"
    assert api.post(path, json=selector(), headers=headers).status_code == 503
    app.state.hr_authenticated_attendance_review = review
    response = api.post(path, json=selector(), headers=headers)
    assert (
        response.status_code == 200 and response.headers["cache-control"] == "no-store"
    )
    assert (
        api.post(path, json=selector(tenant_id="other"), headers=headers).status_code
        == 403
    )
