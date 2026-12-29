"""Strict wire-consumer tests use MockTransport, not installed acceptance."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from nex_hr.app import create_hr_app
from nex_hr.owner_authority_client import (
    HrOwnerAuthorityError,
    HttpEosHrAuthorityClient,
    build_hr_owner_authority_client,
)
from nex_runtime.canonical_platform_trust import CANONICAL_PLATFORM_TRUST_GRANTS
from nex_runtime.hr_authority_contracts import (
    HrRosterQuery,
    HrWorkforceQuery,
    hr_authority_query_hash,
)
from pydantic import ValidationError

NOW = datetime(2026, 12, 15, tzinfo=UTC)
COMPANY = uuid4()
HASH = "sha256:" + "a" * 64


def selector(**updates):
    return HrRosterQuery(
        **{
            "company_id": COMPANY,
            "scope_kind": "COMPANY",
            "action": "hr:attendance-period:close",
            "period_start": date(2026, 11, 1),
            "period_end": date(2026, 11, 30),
            **updates,
        }
    )


def response_for(request, *, total=1):
    data = json.loads(request.content)
    if request.url.path.endswith("/attendance-context:resolve"):
        return {
            "schema_version": "eos.hr-attendance-context.v1",
            "tenant_id": request.headers["X-NeX-Tenant-Id"],
            "actor_subject_id": request.headers["X-NeX-Subject-Id"],
            "company_id": str(COMPANY),
            "company_code": "COMPONENT",
            "company_name": "Component company",
            "business_timezone": "Asia/Seoul",
            "employee_id": "COMPONENT-HR",
            "display_name": "Component operator",
            "scope_kind": data["scope_kind"],
            "action": data["action"],
            "authorization": {
                "revision_hash": HASH,
                "checked_at": NOW.isoformat(),
                "expires_at": (NOW + timedelta(seconds=60)).isoformat(),
                "company_authority_hash": HASH,
            },
        }
    workforce = request.url.path.endswith("/workforce:resolve")
    query = (
        HrWorkforceQuery.model_validate(data).roster_query()
        if workforce
        else HrRosterQuery.model_validate(data)
    )
    start = datetime.combine(
        query.period_start, time.min, ZoneInfo("Asia/Seoul")
    ).astimezone(UTC)
    end = datetime.combine(
        query.period_end + timedelta(days=1), time.min, ZoneInfo("Asia/Seoul")
    ).astimezone(UTC)
    observed = min(end, query.observation_time or NOW)
    offset = (query.page - 1) * query.page_size
    return {
        "schema_version": "eos.hr-workforce-authority.v1"
        if workforce
        else "eos.hr-roster-authority.v1",
        "tenant_id": request.headers["X-NeX-Tenant-Id"],
        "actor_subject_id": request.headers["X-NeX-Subject-Id"],
        "company_id": str(query.company_id),
        "scope_kind": query.scope_kind,
        "action": query.action,
        "period_start": query.period_start.isoformat(),
        "period_end": query.period_end.isoformat(),
        "business_timezone": "Asia/Seoul",
        "observed_until": observed.isoformat(),
        "query_hash": hr_authority_query_hash(
            request.headers["X-NeX-Tenant-Id"],
            request.headers["X-NeX-Subject-Id"],
            query,
        ),
        "source_hash": HASH,
        "history_complete": True,
        "period_complete": observed == end,
        "authorization": {
            "revision_hash": HASH,
            "checked_at": NOW.isoformat(),
            "expires_at": (NOW + timedelta(seconds=60)).isoformat(),
            "company_authority_hash": HASH,
        },
        "page": query.page,
        "page_size": query.page_size,
        "total_count": total,
        "has_next": query.page * query.page_size < total,
        "items": [
            {
                "employee_ref": query.employee_ref
                or ("actor" if query.scope_kind == "SELF" else f"subject-{index}"),
                "employee_id": f"E-{index}",
                "profile_version": 1,
                "intervals": [
                    {
                        "org_unit_id": str(uuid4()),
                        "membership_id": str(uuid4()),
                        "source_version": 1,
                        "interval_start": start.isoformat(),
                        "interval_end": observed.isoformat(),
                        "source_event_hash": HASH,
                    }
                ],
            }
            for index in range(offset, min(offset + query.page_size, total))
        ],
    }


def client(handler, token="component-service-token"):
    return HttpEosHrAuthorityClient(
        "http://eos.test",
        token,
        transport=httpx.MockTransport(handler),
        clock=lambda: NOW,
    )


def collect(consumer, query=None, **options):
    return consumer.resolve_roster(
        tenant_id="tenant",
        actor_subject_id="actor",
        query=query or selector(),
        **options,
    )


def test_paginated_collection_preserves_signed_header_and_freezes_observation():
    calls = []

    def handle(request):
        assert request.headers["Authorization"] == "Bearer component-service-token"
        assert request.headers["Cache-Control"] == "no-store"
        calls.append(json.loads(request.content))
        return httpx.Response(200, json=response_for(request, total=5))

    pages = collect(client(handle), selector(page_size=2))
    assert [page.page for page in pages] == [1, 2, 3]
    assert all(
        call["observation_time"] == calls[0]["observation_time"] for call in calls
    )
    assert calls[1]["source_hash"] == calls[2]["source_hash"] == HASH
    assert sum(len(page.items) for page in pages) == 5


def test_workforce_uses_canonical_subject_and_strict_typed_contract():
    consumer = client(lambda request: httpx.Response(200, json=response_for(request)))
    query = HrWorkforceQuery(
        company_id=COMPANY,
        scope_kind="SELF",
        action="hr:attendance:self:read",
        business_date=date(2026, 11, 2),
        employee_ref="actor",
    )
    value = consumer.resolve_workforce(
        tenant_id="tenant", actor_subject_id="actor", query=query
    )
    assert value.items[0].employee_ref == "actor"
    assert value.schema_version == "eos.hr-workforce-authority.v1"


@pytest.mark.parametrize(
    "path,value",
    [
        (("tenant_id",), "other"),
        (("actor_subject_id",), "other"),
        (("company_id",), str(uuid4())),
        (("scope_kind",), "TEAM"),
        (("action",), "hr:attendance:team:read"),
        (("period_start",), "2026-10-01"),
        (("period_end",), "2026-12-01"),
        (("schema_version",), "eos.hr-workforce-authority.v1"),
        (("query_hash",), "sha256:" + "b" * 64),
        (("source_hash",), "invalid"),
        (("page",), 2),
        (("page_size",), 25),
        (("items",), []),
        (("has_next",), True),
        (("history_complete",), "true"),
        (("business_timezone",), "Not/AZone"),
        (("observed_until",), "2026-12-20T00:00:00Z"),
        (("authorization", "checked_at"), "2026-12-16T00:00:00Z"),
        (("authorization", "expires_at"), NOW.isoformat()),
        (("authorization", "expires_at"), (NOW + timedelta(seconds=61)).isoformat()),
        (("items", 0, "email"), "private@example.test"),
        (("items", 0, "intervals", 0, "interval_start"), "2026-01-01T00:00:00Z"),
        (("items", 0, "intervals", 0, "interval_end"), "2026-12-02T00:00:00Z"),
        (("items", 0, "intervals", 0, "interval_end"), "2026-10-01T00:00:00Z"),
        (("observed_until",), "2026-11-30T00:00:00"),
    ],
)
def test_malformed_or_unbound_owner_responses_fail_closed(path, value):
    def handle(request):
        result = response_for(request)
        target = result
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        return httpx.Response(200, json=result)

    with pytest.raises(HrOwnerAuthorityError) as denied:
        collect(client(handle))
    assert denied.value.status_code == 502


@pytest.mark.parametrize(
    "status,expected",
    [
        (403, 403),
        (404, 404),
        (409, 409),
        (422, 422),
        (503, 503),
        (500, 502),
        (302, 502),
        (401, 502),
    ],
)
def test_denied_and_unavailable_are_not_conflated_or_retried(status, expected):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(
            status, json={"private_upstream_detail": "must not escape"}
        )

    with pytest.raises(HrOwnerAuthorityError) as denied:
        collect(client(handle))
    assert denied.value.status_code == expected
    assert "private_upstream_detail" not in str(denied.value)
    assert len(calls) == 1


def test_missing_token_timeout_and_invalid_json_have_no_fallback():
    def handle(request):
        raise httpx.ReadTimeout("offline", request=request)

    for consumer, status in (
        (client(handle), 503),
        (client(handle, token=""), 503),
        (client(lambda _: httpx.Response(200, text="not-json")), 502),
    ):
        with pytest.raises(HrOwnerAuthorityError) as denied:
            collect(consumer)
        assert denied.value.status_code == status


@pytest.mark.parametrize("change", ["history_complete", "period_complete", "empty"])
def test_authoritative_use_rejects_partial_history_period_or_empty_roster(change):
    query = (
        selector(period_start=NOW.date(), period_end=NOW.date())
        if change == "period_complete"
        else selector()
    )

    def handle(request):
        result = response_for(request, total=0 if change == "empty" else 1)
        if change == "history_complete":
            result["history_complete"] = False
        return httpx.Response(200, json=result)

    consumer = client(handle)
    with pytest.raises(HrOwnerAuthorityError) as denied:
        collect(consumer, query)
    assert denied.value.status_code == 409
    assert collect(consumer, query, require_complete=False)


@pytest.mark.parametrize("change", ["revision", "source", "duplicate", "count"])
def test_pagination_refuses_mixed_authority_or_duplicate_subjects(change):
    def handle(request):
        result = response_for(request, total=2)
        if result["page"] == 2:
            if change == "revision":
                result["authorization"]["revision_hash"] = "sha256:" + "b" * 64
            if change == "source":
                result["source_hash"] = "sha256:" + "b" * 64
            if change == "duplicate":
                result["items"][0]["employee_ref"] = "subject-0"
            if change == "count":
                result["total_count"] = 3
                result["has_next"] = True
        return httpx.Response(200, json=result)

    with pytest.raises(HrOwnerAuthorityError):
        collect(client(handle), selector(page_size=1))


def test_collection_limit_and_continuation_cannot_be_bypassed():
    consumer = client(
        lambda request: httpx.Response(200, json=response_for(request, total=501))
    )
    with pytest.raises(HrOwnerAuthorityError, match="Narrow"):
        collect(consumer)
    with pytest.raises(HrOwnerAuthorityError, match="first"):
        collect(consumer, selector(page=2, source_hash=HASH))


def test_builder_never_synthesizes_a_token_and_hr_has_no_eos_repository_import():
    assert build_hr_owner_authority_client({}) is None
    assert create_hr_app(environ={}).state.hr_owner_authority_client is None
    built = build_hr_owner_authority_client(
        {
            "NEX_HR_TO_EOS_SERVICE_TOKEN": "secret-for-test",
            "NEX_EOS_BASE_URL": "https://eos.test",
        }
    )
    assert built.base_url == "https://eos.test"
    assert "secret-for-test" not in repr(built)
    grant = next(
        grant
        for grant in CANONICAL_PLATFORM_TRUST_GRANTS
        if grant.environment_name == "NEX_HR_TO_EOS_SERVICE_TOKEN"
    )
    assert grant.scopes == ("service:call", "organization:attendance:resolve", "electronic-approval-effect:read")


@pytest.mark.parametrize(
    "update",
    [
        {"scope_kind": "TEAM"},
        {"period_end": date(2026, 10, 1)},
        {"page": 2},
        {"page_size": 101},
        {"organization_hint": "TEAM"},
        {"observation_time": "2026-01-01T00:00:00"},
        {"authority_receipt": {}},
    ],
)
def test_query_contract_rejects_ambiguous_or_caller_authored_authority(update):
    with pytest.raises(ValidationError):
        selector(**update)


def test_query_hash_excludes_pagination_and_observation_horizon_not_identity():
    query = selector()
    expected = hr_authority_query_hash("tenant", "actor", query)
    assert expected == hr_authority_query_hash(
        "tenant",
        "actor",
        query.model_copy(update={"page": 2, "page_size": 1, "source_hash": HASH}),
    )
    assert expected != hr_authority_query_hash("tenant", "other", query)
    assert expected == hr_authority_query_hash(
        "tenant", "actor", query.model_copy(update={"observation_time": NOW})
    )


def test_workforce_rejects_multiple_matches_even_with_valid_owner_response_shape():
    consumer = client(
        lambda request: httpx.Response(200, json=response_for(request, total=2))
    )
    query = HrWorkforceQuery(
        company_id=COMPANY,
        scope_kind="SELF",
        action="hr:attendance:self:read",
        business_date=date(2026, 11, 2),
        employee_ref="actor",
    )
    with pytest.raises(HrOwnerAuthorityError) as denied:
        consumer.resolve_workforce(
            tenant_id="tenant", actor_subject_id="actor", query=query
        )
    assert denied.value.code == "HR_WORKFORCE_RESPONSE_INVALID"
