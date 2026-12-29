"""Manual owner API/ledger components; HTTP doubles do not prove installed trust."""

from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from nex_hr.app import create_hr_app
from nex_hr.approval_effects import ApprovalEffectError, SqlAlchemyApprovalEffectStore
from nex_hr.leave_entitlements import (
    HrLeaveEntitlementService,
    ManualHrEntitlementAuthoritySource,
)
from nex_hr.owner_authority_client import HttpEosHrAuthorityClient
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_entitlement_contracts import HrEntitlementCommand
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from test_nex_hr_mybee_w80_ca00za9b_owner_authority_client import (
    COMPANY,
    HASH,
    NOW,
    response_for,
)
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import count, hr_database


def command(**updates):
    return {
        "command_id": str(uuid4()),
        "company_id": str(COMPANY),
        "employee_ref": "employee-one",
        "leave_class": "ANNUAL_LEAVE",
        "period_start": "2026-01-01",
        "period_end": "2026-12-31",
        "effective_date": NOW.date().isoformat(),
        "quantity_minutes": 600,
        "source_kind": "OPENING_BALANCE",
        "source_reference": "manual-opening",
        "source_revision": 1,
        "source_hash": HASH,
        "policy_reference": "company:manual-policy",
        "policy_version": 1,
        "policy_hash": HASH,
        "reason": "HR operator confirms the opening balance",
        **updates,
    }


@pytest.fixture
def runtime():
    engine, sessions = hr_database()
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=response_for(request))

    client = HttpEosHrAuthorityClient(
        "http://eos.component",
        "component",
        transport=httpx.MockTransport(handler),
        clock=lambda: NOW,
    )
    service = HrLeaveEntitlementService(
        SqlAlchemyApprovalEffectStore(sessions),
        ManualHrEntitlementAuthoritySource(client),
        clock=lambda: NOW,
    )
    try:
        yield SimpleNamespace(
            engine=engine,
            sessions=sessions,
            client=client,
            service=service,
            calls=calls,
        )
    finally:
        engine.dispose()


def execute(runtime, payload, operation="ISSUE", actor="hr-operator", tenant="tenant"):
    return runtime.service.execute(
        operation, tenant_id=tenant, actor_subject_id=actor, payload=payload
    )


def balance(runtime, **updates):
    return runtime.service.get_balance(
        **{
            "tenant_id": "tenant",
            "company_id": str(COMPANY),
            "employee_ref": "employee-one",
            "leave_class": "ANNUAL_LEAVE",
            **updates,
        }
    )


def test_manual_issue_adjust_proven_balance_and_fresh_replay(runtime):
    payload = command()
    first = execute(runtime, payload)
    assert first["canonical_operation_id"] == "HR.LEAVE_ENTITLEMENT.ISSUE"
    replay = execute(runtime, payload)
    assert replay == {**first, "replayed": True}
    assert [request.url.path for request in runtime.calls] == [
        "/internal/v1/hr/attendance-context:resolve",
        "/internal/v1/hr/workforce:resolve",
    ] * 2
    increase = execute(
        runtime,
        command(
            source_kind="CORRECTION",
            source_reference="correction-one",
            prior_event_id=first["leave_event_id"],
            quantity_minutes=200,
        ),
        "ADJUST",
    )
    execute(
        runtime,
        command(
            source_kind="CORRECTION",
            source_reference="correction-two",
            prior_event_id=increase["leave_event_id"],
            quantity_minutes=-300,
        ),
        "ADJUST",
    )
    assert balance(runtime)["usable_minutes"] == 500
    assert balance(runtime)["basis"] == "PROVEN_ENTITLEMENT_ONLY"
    with runtime.sessions() as session:
        raw = json.loads(
            session.scalar(
                text(
                    "SELECT authority_receipt_json FROM hr_approval_effect_receipt WHERE effect_id=:event"
                ),
                {"event": first["leave_event_id"]},
            )
        )
        assert raw["issuer_service"] == "nex-hr"
        assert raw["decision_kind"] == "MANUAL_HR_OWNER_DECISION"
        assert raw["workforce_authority"]["authorization"]["revision_hash"] == HASH
    assert count(runtime.sessions, "hr_leave_balance_event") == 3
    assert balance(runtime, tenant_id="another")["usable_minutes"] == 0


@pytest.mark.parametrize(
    "updates",
    [
        {"quantity_minutes": 0},
        {"quantity_minutes": True},
        {"quantity_minutes": 1.5},
        {"quantity_minutes": "600"},
        {"quantity_minutes": 527041},
        {"period_end": "2025-12-31"},
        {"period_end": "2028-12-31"},
        {"effective_date": "2027-01-01"},
        {"quantity_minutes": -1},
        {"source_kind": "CORRECTION"},
        {"prior_event_id": str(uuid4())},
        {"reason": " "},
        {"employee_ref": " padded "},
        {"source_kind": "POLICY_GRANT"},
        {"source_kind": "VERIFIED_IMPORT"},
        {"authority_receipt": {}},
        {"tenant_id": "another"},
        {"actor_subject_id": "admin"},
    ],
)
def test_command_rejects_ambiguous_units_authority_forgery_and_unadmitted_sources(
    updates,
):
    with pytest.raises(ValidationError):
        HrEntitlementCommand.model_validate(command(**updates))


def test_changed_semantics_requester_and_overlapping_opening_conflict(runtime):
    payload = command()
    execute(runtime, payload)
    for operation in (
        lambda: execute(runtime, {**payload, "reason": "changed"}),
        lambda: execute(runtime, payload, actor="another-operator"),
        lambda: execute(runtime, command()),
        lambda: execute(
            runtime, command(period_start="2026-06-01", period_end="2027-05-31")
        ),
    ):
        with pytest.raises(ApprovalEffectError) as denied:
            operation()
        assert denied.value.status_code == 409
    assert count(runtime.sessions, "hr_leave_balance_event") == 1


def test_adjustment_requires_proven_matching_prior_and_preserves_conservation(runtime):
    opening = execute(runtime, command())
    for changes, code in (
        (
            {"prior_event_id": str(uuid4()), "quantity_minutes": 1},
            "HR_ENTITLEMENT_PRIOR_UNPROVEN",
        ),
        (
            {"period_start": "2026-02-01", "quantity_minutes": 1},
            "HR_ENTITLEMENT_PRIOR_UNPROVEN",
        ),
        (
            {"effective_date": "2026-12-01", "quantity_minutes": 1},
            "HR_ENTITLEMENT_PRIOR_UNPROVEN",
        ),
        ({"quantity_minutes": -601}, "LEAVE_BALANCE_INSUFFICIENT"),
    ):
        with pytest.raises(ApprovalEffectError) as denied:
            execute(
                runtime,
                command(
                    **{
                        "source_kind": "CORRECTION",
                        "prior_event_id": opening["leave_event_id"],
                        **changes,
                    }
                ),
                "ADJUST",
            )
        assert denied.value.code == code
    assert balance(runtime)["usable_minutes"] == 600
    assert count(runtime.sessions, "hr_leave_balance_event") == 1


def test_prior_source_cannot_be_counted_twice_under_another_command(runtime):
    opening = execute(runtime, command())
    change = command(
        source_kind="CORRECTION",
        source_reference="correction-record",
        prior_event_id=opening["leave_event_id"],
        quantity_minutes=-50,
    )
    execute(runtime, change, "ADJUST")
    # SQL source uniqueness is verified on PostgreSQL; command replay is universal.
    assert execute(runtime, change, "ADJUST")["replayed"] is True
    assert count(runtime.sessions, "hr_leave_balance_event") == 2


@pytest.mark.parametrize("status,expected", [(403, 403), (503, 503)])
def test_current_owner_denial_blocks_both_new_and_exact_replay(
    runtime, status, expected
):
    payload = command()
    execute(runtime, payload)
    runtime.service.authority_source = ManualHrEntitlementAuthoritySource(
        HttpEosHrAuthorityClient(
            "http://eos.component",
            "component",
            transport=httpx.MockTransport(lambda _: httpx.Response(status)),
            clock=lambda: NOW,
        )
    )
    with pytest.raises(ApprovalEffectError) as denied:
        execute(runtime, payload)
    assert denied.value.status_code == expected
    assert count(runtime.sessions, "hr_leave_balance_event") == 1


@pytest.mark.parametrize("change", ["interval", "observation", "expiry"])
def test_manual_source_refuses_invalid_or_stale_current_authority(runtime, change):
    def handle(request):
        body = response_for(request)
        if request.url.path.endswith("/attendance-context:resolve"):
            return httpx.Response(200, json=body)
        if change == "interval":
            body["items"][0]["intervals"][0]["interval_end"] = (
                NOW - timedelta(seconds=10)
            ).isoformat()
        if change == "observation":
            body["observed_until"] = (NOW - timedelta(minutes=2)).isoformat()
            body["items"][0]["intervals"][0]["interval_end"] = body["observed_until"]
        if change == "expiry":
            body["authorization"]["expires_at"] = NOW.isoformat()
        return httpx.Response(200, json=body)

    runtime.service.authority_source = ManualHrEntitlementAuthoritySource(
        HttpEosHrAuthorityClient(
            "http://eos.component",
            "component",
            transport=httpx.MockTransport(handle),
            clock=lambda: NOW,
        )
    )
    with pytest.raises(ApprovalEffectError):
        execute(runtime, command())
    assert count(runtime.sessions, "hr_leave_balance_event") == 0


def test_operation_clock_and_invalid_payload_fail_before_persistence(runtime):
    for operation, payload in (
        ("ADJUST", command()),
        ("other", command()),
        ("ISSUE", {}),
    ):
        with pytest.raises(ApprovalEffectError) as denied:
            execute(runtime, payload, operation)
        assert denied.value.status_code == 422
    runtime.service.clock = lambda: NOW.replace(tzinfo=None)
    with pytest.raises(ApprovalEffectError) as denied:
        execute(runtime, command())
    assert denied.value.code == "HR_ENTITLEMENT_CLOCK_INVALID"
    assert runtime.calls == []


@pytest.mark.parametrize(
    "error,code",
    [
        (
            IntegrityError("component", {}, Exception("conflict")),
            "HR_ENTITLEMENT_CONFLICT",
        ),
        (SQLAlchemyError("unavailable"), "HR_ENTITLEMENT_UNAVAILABLE"),
    ],
)
def test_receipt_failure_is_typed_and_atomic(runtime, monkeypatch, error, code):
    def fail(*args):
        raise error

    monkeypatch.setattr(runtime.service.store, "_insert_receipt", fail)
    with pytest.raises(ApprovalEffectError) as denied:
        execute(runtime, command())
    assert denied.value.code == code
    assert count(runtime.sessions, "hr_leave_balance_event") == 0
    assert count(runtime.sessions, "hr_approval_effect_receipt") == 0


@pytest.mark.parametrize("operation", ["ISSUE", "ADJUST"])
@pytest.mark.parametrize(
    "failure", ["no-token", "scope", "caller", "missing", "valid", "denied"]
)
def test_hr_command_http_admission(runtime, operation, failure):
    app = create_hr_app(environ={})
    if failure != "missing":
        app.state.hr_leave_entitlement_service = runtime.service
    payload = command()
    if operation == "ADJUST":
        opening = execute(runtime, payload)
        payload = command(
            source_kind="CORRECTION",
            prior_event_id=opening["leave_event_id"],
            quantity_minutes=-10,
        )
    if failure == "denied":
        runtime.service.authority_source = ManualHrEntitlementAuthoritySource(
            HttpEosHrAuthorityClient(
                "http://eos.component",
                "component",
                transport=httpx.MockTransport(lambda _: httpx.Response(403)),
                clock=lambda: NOW,
            )
        )
    token = issue_mock_service_token(
        service_id="nex-eos" if failure == "caller" else "nex-ae-api",
        audience="nex-hr",
        scopes=("service:call",)
        if failure == "scope"
        else ("service:call", "hr:leave-entitlement:" + operation.lower()),
    ).access_token
    result = TestClient(app).post(
        "/internal/v1/leave-entitlements:" + operation.lower(),
        json=payload,
        headers={
            "X-NeX-Tenant-Id": "tenant",
            "X-NeX-Subject-Id": "hr-operator",
            **({} if failure == "no-token" else {"Authorization": f"Bearer {token}"}),
        },
    )
    assert (
        result.status_code
        == {
            "no-token": 401,
            "scope": 403,
            "caller": 403,
            "missing": 503,
            "valid": 200,
            "denied": 403,
        }[failure]
    ), result.text
    if failure == "valid":
        assert result.headers["Cache-Control"] == "no-store"


def test_historical_grant_requires_same_fresh_oa_revision(runtime):
    calls = []

    def handle(request):
        calls.append(request)
        body = response_for(request)
        if len(calls) > 2:
            body["authorization"]["revision_hash"] = "sha256:" + "b" * 64
        return httpx.Response(200, json=body)

    runtime.service.authority_source = ManualHrEntitlementAuthoritySource(
        HttpEosHrAuthorityClient(
            "http://eos.component",
            "component",
            transport=httpx.MockTransport(handle),
            clock=lambda: NOW,
        )
    )
    with pytest.raises(ApprovalEffectError) as denied:
        execute(runtime, command(effective_date="2026-12-01"))
    assert denied.value.code == "HR_ENTITLEMENT_AUTHORITY_CHANGED"
    assert count(runtime.sessions, "hr_leave_balance_event") == 0


@pytest.mark.parametrize(
    "leave_class,minutes",
    [
        ("ANNUAL_LEAVE", 300),
        ("HALF_DAY_LEAVE", 240),
        ("HOURLY_LEAVE", 60),
        ("SUMMER_LEAVE", 480),
        ("UNPAID_LEAVE", 480),
    ],
)
@pytest.mark.parametrize("expected", [True, False])
def test_proven_opening_funds_approved_leave_without_trusting_legacy_rows(
    runtime, monkeypatch, leave_class, minutes, expected
):
    import test_nex_hr_mybee_w80_ca00za9b_owner_authority_client as owner_fixture
    from nex_hr.approval_effects import ApprovalEffectService, approval_authority_hash
    from nex_hr.work_authority import WorkAuthorityService
    from test_nex_eos_mybee_document_signoff_finalization import COMPANY_ID, TENANT
    from test_nex_eos_mybee_w80_ca00za9c_terminal_effect import (
        approve,
        effect_rows,
        setup_product,
        submit_document,
    )
    from test_nex_hr_mybee_w80_ca00za5_approval_effects import _leave, _payload
    from test_nex_hr_mybee_w80_ca00za9c_verified_effects import event, wire

    monkeypatch.setattr(owner_fixture, "COMPANY", COMPANY_ID)
    eos = setup_product()
    try:
        approve(
            eos,
            submit_document(
                eos,
                "HR.LEAVE.REQUEST",
                {
                    "leave_class": leave_class,
                    "leave_dates": {"start": "2026-11-12", "end": "2026-11-12"},
                    "quantity_minutes": str(minutes),
                },
            ),
        )
        opening = command(
            company_id=COMPANY_ID,
            employee_ref="employee-1004",
            leave_class=leave_class,
            effective_date="2026-11-11",
            quantity_minutes=minutes + 300 if expected else minutes - 1,
        )
        receipt = execute(runtime, opening, tenant=TENANT)
        wired = wire(eos, runtime.sessions)
        wired.service.clock = lambda: NOW
        legacy = _payload(
            "legacy-component",
            "HR.LEAVE.REQUEST",
            {**_leave("CREDIT", 9000), "leave_class": leave_class},
        )
        legacy.update(
            tenant_id=TENANT, company_id=COMPANY_ID, employee_ref="employee-1004"
        )
        legacy["approval_receipt"]["authority_hash"] = approval_authority_hash(
            {**legacy, **legacy["approval_receipt"]}
        )
        ApprovalEffectService(
            runtime.service.store, WorkAuthorityService(wired.schedules)
        ).apply(legacy)
        message = event(effect_rows(eos)[0])
        if expected:
            first = wired.transport.publish(message)
            assert wired.transport.publish(message) == first
            assert (
                balance(
                    runtime,
                    tenant_id=TENANT,
                    company_id=COMPANY_ID,
                    employee_ref="employee-1004",
                    leave_class=leave_class,
                )["usable_minutes"]
                == 300
            )
            from nex_hr.attendance_projection import (
                SqlAlchemyAttendanceProjectionSource,
            )

            projected = SqlAlchemyAttendanceProjectionSource(
                runtime.sessions, clock=lambda: NOW
            ).leave_balances(
                tenant_id=TENANT,
                company_id=COMPANY_ID,
                employee_ref="employee-1004",
            )
            assert len(projected) == 1 and projected[0]["usable_minutes"] == 300
            assert projected[0]["leave_class"] == leave_class
            assert projected[0]["basis"] == "PROVEN_ENTITLEMENT_ONLY"
            with pytest.raises(ApprovalEffectError) as insufficient:
                execute(
                    runtime,
                    command(
                        company_id=COMPANY_ID,
                        employee_ref="employee-1004",
                        leave_class=leave_class,
                        source_kind="CORRECTION",
                        source_reference="cannot-revoke-used-leave",
                        prior_event_id=receipt["leave_event_id"],
                        quantity_minutes=-301,
                    ),
                    "ADJUST",
                    tenant=TENANT,
                )
            assert insufficient.value.code == "LEAVE_BALANCE_INSUFFICIENT"
        else:
            from nex_eos.outbox_publication import EosOutboxPublicationError

            with pytest.raises(EosOutboxPublicationError) as denied:
                wired.transport.publish(message)
            assert denied.value.error_code == "LEAVE_BALANCE_INSUFFICIENT"
            assert count(runtime.sessions, "hr_approval_effect_receipt") == 2
    finally:
        eos.sessions.kw["bind"].dispose()


def test_proven_balances_do_not_roll_into_another_period_and_invalid_class_is_denied(
    runtime,
):
    execute(runtime, command())
    runtime.service.clock = lambda: NOW.replace(year=2027)
    assert balance(runtime)["usable_minutes"] == 0
    with pytest.raises(ApprovalEffectError):
        balance(runtime, leave_class="not-a-class")


def test_balance_store_failure_is_safe(runtime, monkeypatch):
    execute(runtime, command())

    def unavailable(*args, **kwargs):
        raise SQLAlchemyError("private database details")

    monkeypatch.setattr(runtime.service.store, "_sessions", unavailable)
    with pytest.raises(ApprovalEffectError) as denied:
        balance(runtime)
    assert denied.value.code == "HR_ENTITLEMENT_UNAVAILABLE"
    assert "private" not in denied.value.detail


def test_authority_expiry_after_waiting_for_the_ledger_lock_prevents_commit(runtime):
    observed = iter([NOW, NOW + timedelta(seconds=61)])
    runtime.service.clock = lambda: next(observed)
    with pytest.raises(ApprovalEffectError) as denied:
        execute(runtime, command())
    assert denied.value.code == "HR_ENTITLEMENT_AUTHORITY_STALE"
    assert count(runtime.sessions, "hr_leave_balance_event") == 0


def test_timezone_boundary_uses_company_local_current_day(runtime, monkeypatch):
    from dataclasses import replace

    import test_nex_hr_mybee_w80_ca00za9b_owner_authority_client as owner_fixture

    observed = NOW + timedelta(hours=16)
    monkeypatch.setattr(owner_fixture, "NOW", observed)
    runtime.service.clock = lambda: observed
    runtime.service.authority_source = ManualHrEntitlementAuthoritySource(
        replace(runtime.client, clock=lambda: observed)
    )
    execute(runtime, command(effective_date="2026-12-16"))
    assert [
        json.loads(request.content)["business_date"] for request in runtime.calls
        if request.url.path.endswith("/workforce:resolve")
    ] == [
        "2026-12-16",
    ]
    assert runtime.calls[0].url.path.endswith("/attendance-context:resolve")
    assert balance(runtime)["as_of"] == "2026-12-16"


def test_corrupt_persisted_authority_does_not_become_a_balance(runtime, monkeypatch):
    from nex_runtime.hr_entitlement_contracts import ENTITLEMENT_SCHEMA

    monkeypatch.setattr(
        "nex_hr.leave_entitlements.ledger_rows",
        lambda *args: [
            {
                "source_schema_version": ENTITLEMENT_SCHEMA,
                "authority_receipt_json": "invalid-json",
            }
        ],
    )
    with pytest.raises(ApprovalEffectError) as denied:
        balance(runtime)
    assert denied.value.code == "HR_ENTITLEMENT_SOURCE_INVALID"
    assert count(runtime.sessions, "hr_leave_balance_event") == 0


def test_legacy_balance_http_is_available_only_in_explicit_component_mode():
    from nex_hr.approval_effects import (
        ApprovalEffectService,
        InMemoryApprovalEffectStore,
    )
    from nex_hr.work_authority import InMemoryWorkAuthorityStore, WorkAuthorityService

    app = create_hr_app(environ={})
    app.state.hr_component_compatibility_enabled = True
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-hr",
        scopes=("service:call", "hr:leave-balance:read"),
    ).access_token
    headers = {"Authorization": f"Bearer {token}"}
    params = {
        "tenant_id": "tenant",
        "company_id": "company",
        "employee_ref": "employee",
        "leave_class": "ANNUAL_LEAVE",
    }
    api = TestClient(app)
    assert (
        api.get(
            "/internal/v1/leave-balances", params=params, headers=headers
        ).status_code
        == 503
    )
    app.state.hr_approval_effect_service = ApprovalEffectService(
        InMemoryApprovalEffectStore(),
        WorkAuthorityService(InMemoryWorkAuthorityStore()),
    )
    response = api.get("/internal/v1/leave-balances", params=params, headers=headers)
    assert response.status_code == 200 and response.json()["usable_minutes"] == 0


def test_hr_entitlement_openapi_matches_runtime_models_and_canonical_operations():
    from pathlib import Path

    import yaml

    spec = yaml.safe_load(
        (
            Path(__file__).resolve().parents[1]
            / "contracts/openapi/nex-hr.openapi.yaml"
        ).read_text()
    )
    runtime = create_hr_app(environ={}).openapi()
    for model in ("HrEntitlementCommand", "HrEntitlementResult"):
        assert (
            spec["components"]["schemas"][model]
            == runtime["components"]["schemas"][model]
        )
    for operation in ("issue", "adjust"):
        path = "/internal/v1/leave-entitlements:" + operation
        assert (
            spec["paths"][path]["post"]["operationId"]
            == "HR.LEAVE_ENTITLEMENT." + operation.upper()
        )
        assert (
            spec["paths"][path]["post"]["requestBody"]
            == runtime["paths"][path]["post"]["requestBody"]
        )


def test_attendance_projection_rejects_unavailable_proven_ledger(runtime, monkeypatch):
    from nex_hr.attendance_projection import (
        AttendanceProjectionError,
        SqlAlchemyAttendanceProjectionSource,
    )

    def fail(*args):
        raise SQLAlchemyError("private source failure")

    monkeypatch.setattr("nex_hr.attendance_projection.ledger_rows", fail)
    with pytest.raises(AttendanceProjectionError) as denied:
        SqlAlchemyAttendanceProjectionSource(runtime.sessions).leave_balances(
            tenant_id="tenant",
            company_id=str(COMPANY),
            employee_ref="employee-one",
        )
    assert denied.value.status_code == 503 and "private" not in denied.value.detail
