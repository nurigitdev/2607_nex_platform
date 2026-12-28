"""Real current OA/EOS component authority; stored-close E2E is installed H.4."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from nex_hr.attendance_projection import (
    AttendanceProjectionError,
    AttendanceProjectionService,
    InMemoryAttendanceProjectionSource,
)
from nex_hr.attendance_review import AuthenticatedAttendanceReview
from nex_hr.owner_authority_client import HrOwnerAuthorityError
from sqlalchemy.exc import SQLAlchemyError
from test_nex_eos_mybee_w80_ca00za9h2_history_admission import PREFIX, call
from test_nex_eos_mybee_w80_ca00za9h3_history_resolution import (
    approve_source,
    historical_input,
)
from test_nex_eos_mybee_w80_ca00za9h4c_current_setup import (
    current_owner,  # noqa: F401
)

ACTIONS = (
    "hr:attendance:review",
    "hr:attendance-period:preview",
    "hr:attendance-period:close",
    "hr:attendance-period:reopen",
)


def review_for(runtime):
    calls, reads = [], []
    native = runtime.hr_client.transport.handle_request

    def send(request):
        calls.append(request.url.path)
        return native(request)

    class Source(InMemoryAttendanceProjectionSource):
        def period_closes(self, **values):
            reads.append(values)
            return super().period_closes(**values)

    review = AuthenticatedAttendanceReview(
        replace(runtime.hr_client, transport=httpx.MockTransport(send)),
        AttendanceProjectionService(Source()),
        clock=lambda: runtime.point,
    )
    _, query = historical_input(runtime)
    return review, query.model_dump(mode="json"), calls, reads


def invoke(runtime, review, payload, *, actor="custodian", tenant=None):
    return review.invoke(
        "close_history",
        tenant_id=tenant or runtime.tenant,
        actor_subject_id=actor,
        payload=payload,
    )


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("source_state", ["MISSING", "RETIRED"])
def test_stored_history_authorizes_current_company_without_consuming_old_source(
    request, action, source_state
):
    runtime = request.getfixturevalue("current_owner")
    source, query = historical_input(runtime)
    if source_state == "RETIRED":
        _, definition = approve_source(runtime, source)
        retired = call(
            runtime,
            "POST",
            PREFIX + f"/definitions/{definition['definition_id']}:transition",
            {
                "company_id": runtime.company,
                "expected_version": definition["activation"]["version"],
                "target_state": "RETIRED",
                "effective_until": datetime.now(UTC).isoformat(),
            },
        )
        assert retired.status_code == 200, retired.text
    review, payload, calls, reads = review_for(runtime)
    result = invoke(runtime, review, {**payload, "action": action, "page_size": 25})
    assert result["company_id"] == runtime.company and result["items"] == []
    assert calls == ["/internal/v1/hr/attendance-context:resolve"]
    assert len(reads) == 1 and reads[0]["tenant_id"] == runtime.tenant
    assert reads[0]["company_id"] == runtime.company
    assert reads[0]["period_start"] == query.period_start
    assert reads[0]["period_end"] == query.period_end
    with pytest.raises(HrOwnerAuthorityError) as refused:
        runtime.hr_client.resolve_roster(
            tenant_id=runtime.tenant,
            actor_subject_id="custodian",
            query=query,
            require_complete=False,
        )
    assert refused.value.status_code == (409 if source_state == "RETIRED" else 404)


@pytest.mark.parametrize("case", ["company", "tenant", "revoked", "self", "action"])
def test_current_authority_and_company_cannot_be_replaced_by_history_input(
    request, case
):
    runtime = request.getfixturevalue("current_owner")
    source, _ = historical_input(runtime)
    approve_source(runtime, source)
    review, payload, _calls, reads = review_for(runtime)
    tenant = None
    if case == "company":
        payload["company_id"] = str(uuid4())
    elif case == "tenant":
        tenant = "OTHER"
    elif case == "revoked":
        assert invoke(runtime, review, payload)["items"] == []
        reads.clear()
        membership = runtime.memberships.get_membership(
            tenant_id=runtime.tenant, subject_id="custodian"
        )["membership"]
        runtime.memberships.replace_authority(
            tenant_id=runtime.tenant,
            subject_id="custodian",
            payload={
                "expected_revision": membership["revision"],
                "roles": ["employee"],
                "scopes": ["workspace:use"],
            },
        )
    elif case == "self":
        payload.update(scope_kind="SELF", action="hr:attendance:self:read")
    else:
        payload["action"] = "hr:attendance-capacity:read"
    with pytest.raises(AttendanceProjectionError) as denied:
        invoke(runtime, review, payload, tenant=tenant)
    assert denied.value.status_code in {403, 404}
    assert not reads


@pytest.mark.parametrize("case", ["expired", "unavailable", "malformed", "storage"])
def test_audit_read_has_no_authority_cache_or_error_fallback(request, case):
    runtime = request.getfixturevalue("current_owner")
    review, payload, _calls, reads = review_for(runtime)
    original = review.owner_client
    if case == "expired":
        class Expiring:
            def resolve_context(self, **values):
                result = original.resolve_context(**values)
                review.clock = lambda: runtime.point + timedelta(seconds=61)
                return result

        review.owner_client = Expiring()
    elif case == "storage":
        def fail(**_values):
            raise SQLAlchemyError("storage unavailable")

        review.projection.source.period_closes = fail
    else:
        def respond(_request):
            return httpx.Response(503) if case == "unavailable" else httpx.Response(200, json={})

        review.owner_client = replace(
            original, transport=httpx.MockTransport(respond)
        )
    with pytest.raises(AttendanceProjectionError) as denied:
        invoke(runtime, review, payload)
    assert denied.value.status_code == {
        "expired": 403, "unavailable": 503, "malformed": 502, "storage": 503
    }[case]
    assert not reads
