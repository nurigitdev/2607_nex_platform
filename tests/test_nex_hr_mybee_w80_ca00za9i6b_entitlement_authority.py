"""Current-point and historical authority are separate; components, not E2E."""

import json
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from nex_hr.approval_effects import ApprovalEffectError, SqlAlchemyApprovalEffectStore
from nex_hr.leave_entitlements import (
    HrLeaveEntitlementService,
    ManualHrEntitlementAuthoritySource,
)
from nex_hr.owner_authority_client import HrOwnerAuthorityError
from nex_runtime.hr_entitlement_contracts import HrEntitlementCommand
from sqlalchemy import text
from test_nex_eos_mybee_w80_ca00za9h4c_current_setup import (
    current_owner as _current_owner,
)
from test_nex_eos_mybee_w80_ca00za9h4c_current_setup import (
    target,
)
from test_nex_hr_mybee_w80_ca00za9b_owner_authority_client import NOW, response_for
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import count, hr_database
from test_nex_hr_mybee_w80_ca00za9cb_entitlements import (
    command,
    execute,
)
from test_nex_hr_mybee_w80_ca00za9cb_entitlements import (
    runtime as _runtime,
)

current_owner = _current_owner
runtime = _runtime


@pytest.mark.parametrize(
    "zone,observed,day",
    [
        ("Asia/Seoul", NOW + timedelta(hours=16), "2026-12-16"),
        ("America/Los_Angeles", NOW, "2026-12-14"),
    ],
)
def test_context_precedes_only_correct_local_day_without_historical_fallback(
    runtime, monkeypatch, zone, observed, day
):
    import test_nex_hr_mybee_w80_ca00za9b_owner_authority_client as inputs

    monkeypatch.setattr(inputs, "NOW", observed)
    calls = []

    def handle(request):
        calls.append(request.url.path)
        data = json.loads(request.content)
        body = response_for(request)
        body["business_timezone"] = zone
        if request.url.path.endswith("/workforce:resolve"):
            # The first wrong date fails exactly like a newly installed company.
            if data["business_date"] != day:
                return httpx.Response(404)
            body["observed_until"] = observed.isoformat()
            body["history_complete"] = False
            body["period_complete"] = False
            body["items"][0]["intervals"][0].update(
                interval_start=datetime.combine(
                    datetime.fromisoformat(day).date(), time.min, ZoneInfo(zone)
                )
                .astimezone(UTC)
                .isoformat(),
                interval_end=observed.isoformat(),
            )
        return httpx.Response(200, json=body)

    runtime.service.clock = lambda: observed
    runtime.service.authority_source = ManualHrEntitlementAuthoritySource(
        replace(
            runtime.client,
            clock=lambda: observed,
            transport=httpx.MockTransport(handle),
        )
    )
    result = execute(runtime, command(effective_date=day))
    assert calls == [
        "/internal/v1/hr/attendance-context:resolve",
        "/internal/v1/hr/workforce:resolve",
    ]
    with runtime.sessions() as session:
        receipt = json.loads(
            session.scalar(
                text(
                    "SELECT authority_receipt_json FROM hr_approval_effect_receipt WHERE effect_id=:id"
                ),
                {"id": result["leave_event_id"]},
            )
        )
    basis = receipt["workforce_authority"]
    assert basis["history_complete"] is False
    assert basis["current_context_authority"]["business_timezone"] == zone
    assert basis["period_start"] == day


@pytest.mark.parametrize(
    "failure", ["incomplete", "revision", "expired", "unavailable"]
)
def test_historical_effective_day_still_requires_complete_fresh_authority(
    runtime, failure
):
    seen = []

    def handle(request):
        data = json.loads(request.content)
        body = response_for(request)
        seen.append(data)
        if data.get("business_date") == "2026-12-01":
            if failure == "unavailable":
                return httpx.Response(503)
            if failure == "incomplete":
                body["history_complete"] = False
            elif failure == "revision":
                body["authorization"]["revision_hash"] = "sha256:" + "b" * 64
            elif failure == "expired":
                body["authorization"]["expires_at"] = NOW.isoformat()
        return httpx.Response(200, json=body)

    runtime.service.authority_source = ManualHrEntitlementAuthoritySource(
        replace(runtime.client, transport=httpx.MockTransport(handle))
    )
    with pytest.raises(ApprovalEffectError):
        execute(runtime, command(effective_date="2026-12-01"))
    assert [data.get("business_date") for data in seen] == [
        None,
        "2026-12-15",
        "2026-12-01",
    ]
    assert count(runtime.sessions, "hr_leave_balance_event") == 0


@pytest.mark.parametrize("boundary", ["context", "workforce"])
@pytest.mark.parametrize(
    "field,value",
    [
        ("tenant_id", "OTHER"),
        ("actor_subject_id", "OTHER"),
        ("company_id", uuid4()),
        ("action", "hr:leave-entitlement:adjust"),
        ("scope_kind", "TEAM"),
    ],
)
def test_source_refuses_mismatched_typed_owner_bindings(
    runtime, monkeypatch, boundary, field, value
):
    client = runtime.service.authority_source.owner_client
    method = "resolve_context" if boundary == "context" else "resolve_workforce"
    original = getattr(type(client), method)

    def changed(self, **kwargs):
        return original(self, **kwargs).model_copy(update={field: value})

    monkeypatch.setattr(type(client), method, changed)
    with pytest.raises(ApprovalEffectError) as denied:
        execute(runtime, command())
    assert denied.value.code == "HR_ENTITLEMENT_AUTHORITY_UNPROVEN"
    assert count(runtime.sessions, "hr_leave_balance_event") == 0


@pytest.mark.parametrize("boundary", ["context", "workforce"])
@pytest.mark.parametrize("fault", ["future", "expired", "long", "old"])
def test_source_refuses_stale_typed_owner_points(runtime, monkeypatch, boundary, fault):
    client = runtime.service.authority_source.owner_client
    method = "resolve_context" if boundary == "context" else "resolve_workforce"
    original = getattr(type(client), method)

    def changed(self, **kwargs):
        result = original(self, **kwargs)
        checked, expiry = NOW, NOW + timedelta(seconds=60)
        if fault == "future":
            checked, expiry = NOW + timedelta(seconds=6), NOW + timedelta(seconds=66)
        elif fault == "expired":
            expiry = NOW
        elif fault == "long":
            expiry = NOW + timedelta(seconds=61)
        else:
            checked, expiry = NOW - timedelta(seconds=61), NOW - timedelta(seconds=1)
        auth = result.authorization.model_copy(
            update={"checked_at": checked, "expires_at": expiry}
        )
        updates = {"authorization": auth}
        if boundary == "workforce":
            updates["observed_until"] = checked
        return result.model_copy(update=updates)

    monkeypatch.setattr(type(client), method, changed)
    with pytest.raises(ApprovalEffectError):
        execute(runtime, command())
    assert count(runtime.sessions, "hr_leave_balance_event") == 0


@pytest.mark.parametrize(
    "fault",
    [
        "oa_revision",
        "timezone",
        "empty",
        "employee",
        "point",
        "local_day",
        "empty_interval",
        "old_point",
    ],
)
def test_current_point_requires_exact_identity_revision_and_nonempty_membership(
    runtime, monkeypatch, fault
):
    client = runtime.service.authority_source.owner_client
    original = type(client).resolve_workforce

    def changed(self, **kwargs):
        result = original(self, **kwargs)
        if fault == "oa_revision":
            return result.model_copy(
                update={
                    "authorization": result.authorization.model_copy(
                        update={"revision_hash": "sha256:" + "b" * 64}
                    )
                }
            )
        if fault == "timezone":
            return result.model_copy(update={"business_timezone": "UTC"})
        if fault == "empty":
            return result.model_copy(update={"items": ()})
        if fault == "employee":
            return result.model_copy(
                update={
                    "items": (
                        result.items[0].model_copy(update={"employee_ref": "OTHER"}),
                    )
                }
            )
        if fault == "point":
            return result.model_copy(
                update={"observed_until": NOW - timedelta(seconds=1)}
            )
        if fault in {"local_day", "old_point"}:
            point = (
                NOW - timedelta(days=1)
                if fault == "local_day"
                else NOW - timedelta(seconds=60)
            )
            return result.model_copy(
                update={
                    "observed_until": point,
                    "authorization": result.authorization.model_copy(
                        update={
                            "checked_at": point,
                            "expires_at": NOW + timedelta(seconds=1),
                        }
                    ),
                }
            )
        interval = (
            result.items[0].intervals[0].model_copy(update={"interval_start": NOW})
        )
        return result.model_copy(
            update={
                "items": (
                    result.items[0].model_copy(update={"intervals": (interval,)}),
                )
            }
        )

    monkeypatch.setattr(type(client), "resolve_workforce", changed)
    with pytest.raises(ApprovalEffectError):
        execute(runtime, command())
    assert count(runtime.sessions, "hr_leave_balance_event") == 0


def test_real_owner_current_employee_can_issue_adjust_and_restart_replay(current_owner):
    owner = current_owner
    subject = target(owner)
    day = owner.point.astimezone(ZoneInfo("Asia/Seoul")).date()
    engine, sessions = hr_database()
    try:

        def service():
            return HrLeaveEntitlementService(
                SqlAlchemyApprovalEffectStore(sessions),
                ManualHrEntitlementAuthoritySource(owner.hr_client),
                clock=lambda: owner.point,
            )

        payload = command(
            company_id=owner.company,
            employee_ref=subject,
            effective_date=day.isoformat(),
            period_start=day.isoformat(),
            period_end=(day + timedelta(days=30)).isoformat(),
        )

        def apply(payload, operation="ISSUE", tenant=None):
            return service().execute(
                operation,
                tenant_id=tenant or owner.tenant,
                actor_subject_id="custodian",
                payload=payload,
            )

        first = apply(payload)
        assert apply(payload) == {**first, "replayed": True}
        adjustment = command(
            **{
                **payload,
                "command_id": str(uuid4()),
                "source_kind": "CORRECTION",
                "prior_event_id": first["leave_event_id"],
                "source_reference": "reviewed-adjustment",
                "quantity_minutes": -50,
            }
        )
        corrected = apply(adjustment, "ADJUST")
        assert apply(adjustment, "ADJUST") == {**corrected, "replayed": True}
        assert count(sessions, "hr_leave_balance_event") == 2
        with pytest.raises(ApprovalEffectError):
            apply(payload, tenant="OTHER")
        with pytest.raises(ApprovalEffectError):
            apply({**payload, "company_id": str(uuid4())})
        member = owner.memberships.get_membership(
            tenant_id=owner.tenant, subject_id="custodian"
        )["membership"]
        owner.memberships.replace_authority(
            tenant_id=owner.tenant,
            subject_id="custodian",
            payload={
                "expected_revision": member["revision"],
                "roles": member["roles"],
                "scopes": ["workspace:use"],
            },
        )
        with pytest.raises(ApprovalEffectError) as denied:
            apply(payload)
        assert denied.value.status_code == 403
        assert count(sessions, "hr_leave_balance_event") == 2
    finally:
        engine.dispose()


def test_real_current_point_does_not_manufacture_past_employee_history(current_owner):
    owner = current_owner
    subject = target(owner)
    day = owner.point.astimezone(ZoneInfo("Asia/Seoul")).date()
    with pytest.raises(HrOwnerAuthorityError):
        ManualHrEntitlementAuthoritySource(owner.hr_client).resolve(
            tenant=owner.tenant,
            actor="custodian",
            action="hr:leave-entitlement:issue",
            command=HrEntitlementCommand.model_validate(
                command(
                    company_id=owner.company,
                    employee_ref=subject,
                    effective_date=(day - timedelta(days=30)).isoformat(),
                    period_start=(day - timedelta(days=31)).isoformat(),
                    period_end=day.isoformat(),
                )
            ),
            now=owner.point,
        )
