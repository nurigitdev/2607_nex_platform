"""Component transport/atomicity tests, not signed installed acceptance."""

from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos.hr_approval_effects import EosHrEffectSource
from nex_eos.hr_outbox_transport import HttpHrApprovalEffectTransport
from nex_eos.hr_workforce_api import register_hr_workforce_routes
from nex_eos.outbox_publication import (
    EosOutboxEvent,
    EosOutboxPublicationError,
    SqlAlchemyEosOutboxPublisher,
)
from nex_hr.app import create_hr_app
from nex_hr.approval_effects import (
    ApprovalEffectError,
    SqlAlchemyApprovalEffectStore,
)
from nex_hr.owner_authority_client import HttpEosHrAuthorityClient
from nex_hr.verified_approval_effects import (
    VerifiedHrApprovalEffectService,
    _require_conservation,
)
from nex_hr.work_authority import (
    SqlAlchemyWorkAuthorityStore,
    WorkAuthorityService,
    metadata,
)
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_effect_contracts import HR_EFFECT_EVENT_TYPE, HrEffectDelivery
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from test_nex_eos_mybee_document_signoff_finalization import COMPANY_ID, NOW, TENANT
from test_nex_eos_mybee_w80_ca00za9c_terminal_effect import (
    approve,
    effect_rows,
    setup_product,
    submit_document,
)


def hr_database():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(text("""CREATE TABLE hr_attendance_period_close (
            tenant_id TEXT,company_id TEXT,period_start DATE,period_end DATE,
            close_id TEXT,close_state TEXT,revision INTEGER,semantic_hash TEXT)"""))
        connection.execute(
            text("""CREATE TABLE hr_attendance_exception (
        exception_id TEXT PRIMARY KEY,effect_receipt_id TEXT,tenant_id TEXT,company_id TEXT,employee_ref TEXT,
        exception_kind TEXT,effective_from TIMESTAMP,effective_until TIMESTAMP,recognized_minutes INTEGER,
        approval_proof_ref TEXT,semantic_hash TEXT,recorded_at TIMESTAMP)""")
        )
        connection.execute(
            text("""CREATE TABLE hr_leave_balance_event (
        leave_event_id TEXT PRIMARY KEY,effect_receipt_id TEXT,tenant_id TEXT,company_id TEXT,employee_ref TEXT,
        leave_class TEXT,event_kind TEXT,quantity_minutes INTEGER,effective_date DATE,prior_event_ref TEXT,
        semantic_hash TEXT,recorded_at TIMESTAMP)""")
        )
    return engine, sessionmaker(engine, expire_on_commit=False)


def _token(service, audience, scope):
    return issue_mock_service_token(
        service_id=service, audience=audience, scopes=("service:call", scope)
    ).access_token


def bridge(app):
    api = TestClient(app)

    def send(request):
        response = api.request(
            request.method,
            request.url.path,
            content=request.content,
            headers=dict(request.headers),
        )
        return httpx.Response(
            response.status_code, headers=response.headers, content=response.content
        )

    return httpx.MockTransport(send)


def wire(runtime, hr_sessions):
    eos = FastAPI()
    eos.state.eos_hr_approval_effect_source = EosHrEffectSource(runtime.sessions)
    register_hr_workforce_routes(eos)
    client = HttpEosHrAuthorityClient(
        "http://eos.test",
        _token("nex-hr", "nex-eos", "electronic-approval-effect:read"),
        transport=bridge(eos),
    )
    store = SqlAlchemyApprovalEffectStore(hr_sessions)
    schedules = SqlAlchemyWorkAuthorityStore(hr_sessions)
    service = VerifiedHrApprovalEffectService(
        client, store, schedules, clock=lambda: NOW + timedelta(minutes=10)
    )
    hr = create_hr_app(environ={})
    hr.state.hr_verified_approval_effect_service = service
    transport = HttpHrApprovalEffectTransport(
        base_url="http://hr.test",
        service_token=_token("nex-eos", "nex-hr", "hr:approval-effect:write"),
        transport=bridge(hr),
    )
    return SimpleNamespace(
        client=client,
        store=store,
        schedules=schedules,
        service=service,
        app=hr,
        transport=transport,
        eos=eos,
    )


def event(row):
    return EosOutboxEvent(
        **{key: row[key] for key in EosOutboxEvent.__dataclass_fields__}
    )


def count(sessions, table):
    with sessions() as session:
        return session.scalar(text(f"SELECT count(*) FROM {table}"))


@pytest.mark.parametrize(
    "operation,exception_kind",
    [
        ("HR.DIRECT_ATTENDANCE.REQUEST", "DIRECT_TO_SITE"),
        ("HR.DIRECT_ATTENDANCE.REQUEST", "BUSINESS_TRIP"),
        ("HR.DIRECT_ATTENDANCE.REQUEST", "REMOTE_WORK"),
        ("HR.ATTENDANCE.ADJUST", "MISSING_IN"),
        ("HR.ATTENDANCE.ADJUST", "MISSING_OUT"),
        ("HR.ATTENDANCE.ADJUST", "DEVICE_FAILURE"),
        ("HR.ATTENDANCE.ADJUST", "ATTENDANCE_CORRECTION"),
    ],
)
def test_owner_http_cycle_has_durable_ack_replay_and_no_private_document_body(
    operation, exception_kind
):
    runtime = setup_product()
    approve(
        runtime,
        submit_document(
            runtime,
            operation,
            {
                "exception_kind": exception_kind,
                "effective_from": "2026-11-12T09:00:00+09:00",
                "effective_until": "2026-11-12T18:00:00+09:00",
                "recognized_minutes": "420",
            },
        ),
    )
    engine, sessions = hr_database()
    try:
        wired = wire(runtime, sessions)
        message = event(effect_rows(runtime)[0])
        first = wired.transport.publish(message)
        second = wired.transport.publish(message)
        assert first == second
        assert (
            count(sessions, "hr_approval_effect_receipt")
            == count(sessions, "hr_attendance_exception")
            == 1
        )
        assert "recognized_minutes" not in first.receipt_ref
        runtime.auth.active = False
        assert wired.transport.publish(message) == first
        with sessions() as session:
            stored = json.loads(
                session.scalar(
                    text(
                        "SELECT authority_receipt_json FROM hr_approval_effect_receipt"
                    )
                )
            )
        assert (
            stored["document_content_hash"]
            and stored["definition_digest"]
            and len(stored["decisions"]) == 2
        )
        assert stored["canonical_operation_id"] == operation
        assert stored["effect"]["exception_kind"] == exception_kind
        with sessions() as session:
            row = session.execute(
                text(
                    "SELECT exception_kind,recognized_minutes FROM hr_attendance_exception"
                )
            ).one()
            assert tuple(row) == (exception_kind, 420)
    finally:
        engine.dispose()
        runtime.sessions.kw["bind"].dispose()


def test_ack_loss_keeps_pending_until_replay_then_published():
    runtime = setup_product()
    approve(runtime, submit_document(runtime))
    engine, sessions = hr_database()
    try:
        wired = wire(runtime, sessions)

        class LostAck:
            calls = 0

            def publish(self, message):
                result = wired.transport.publish(message)
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("lost ack after HR commit")
                return result

        sink = LostAck()
        publisher = SqlAlchemyEosOutboxPublisher(
            runtime.sessions, clock=lambda: NOW + timedelta(days=1)
        )

        # Ignore the unrelated generic submission event; it is not an HR event.
        class Routed:
            def publish(self, message):
                if message.event_type == HR_EFFECT_EVENT_TYPE:
                    return sink.publish(message)
                from nex_eos.outbox_publication import EosOutboxPublishReceipt

                return EosOutboxPublishReceipt(
                    message.event_id,
                    message.event_payload_hash,
                    "component-submission-ack",
                )

        results = [publisher.publish_next(Routed(), tenant_id=TENANT) for _ in range(2)]
        pending = next(value for value in results if value.error_code)
        assert (
            pending.delivery_state == "PENDING"
            and count(sessions, "hr_attendance_exception") == 1
        )
        assert publisher.publish_next(Routed(), tenant_id=TENANT) is None
        publisher = SqlAlchemyEosOutboxPublisher(
            runtime.sessions, clock=lambda: NOW + timedelta(days=1, seconds=3)
        )
        assert (
            publisher.publish_next(Routed(), tenant_id=TENANT).delivery_state
            == "PUBLISHED"
        )
        assert count(sessions, "hr_attendance_exception") == 1
    finally:
        engine.dispose()


def test_legacy_hash_receipt_cannot_enter_installed_endpoint():
    app = create_hr_app(environ={"NEX_PROFILE": "test"})
    response = TestClient(app).post(
        "/internal/v1/approval-effects",
        json={"approval_receipt": {}, "effect": {}},
        headers={
            "Authorization": "Bearer "
            + _token("nex-eos", "nex-hr", "hr:approval-effect:write")
        },
    )
    assert response.status_code == 503
    assert app.state.hr_component_compatibility_enabled is False


def test_flexible_assignment_and_receipt_share_rollback_boundary(monkeypatch):
    runtime = setup_product()
    engine, sessions = hr_database()
    try:
        wired = wire(runtime, sessions)
        authority = WorkAuthorityService(wired.schedules)
        policy = authority.release_policy(
            {
                "operation_id": "component-policy",
                "tenant_id": TENANT,
                "company_id": COMPANY_ID,
                "policy_code": "FLEX",
                "revision": 1,
                "schedule_kind": "FLEXIBLE",
                "timezone_name": "Asia/Seoul",
                "required_minutes": 420,
                "start_time": "10:00",
                "end_time": "18:00",
                "break_minutes": 60,
                "effective_from": "2026-11-01",
                "approval_proof_ref": "component-policy-input",
            }
        )
        approve(
            runtime,
            submit_document(
                runtime,
                "HR.FLEXIBLE_SCHEDULE.REQUEST",
                {
                    "policy_id": policy["policy_id"],
                    "effective_from": "2026-11-12",
                    "effective_until": "2026-11-20",
                },
            ),
        )
        message = event(effect_rows(runtime)[0])
        original = wired.store._insert_receipt

        def fail(*args):
            raise ValueError("failure after assignment before receipt")

        monkeypatch.setattr(wired.store, "_insert_receipt", fail)
        with pytest.raises(ApprovalEffectError):
            wired.service.apply(
                HrEffectDelivery.model_validate(
                    {
                        key: getattr(message, key)
                        for key in HrEffectDelivery.model_fields
                    }
                ).model_dump(mode="json")
            )
        assert count(sessions, "hr_employee_schedule_assignment") == 0
        monkeypatch.setattr(wired.store, "_insert_receipt", original)
        wired.transport.publish(message)
        assert (
            count(sessions, "hr_employee_schedule_assignment")
            == count(sessions, "hr_approval_effect_receipt")
            == 1
        )
    finally:
        engine.dispose()


def test_as_of_conservation_never_spends_future_entitlement_early():
    credit = {
        "effective_date": date(2026, 12, 1),
        "event_kind": "CREDIT",
        "quantity_minutes": 600,
    }
    reserve = {
        "effective_date": date(2026, 11, 1),
        "event_kind": "RESERVE",
        "quantity_minutes": 300,
    }
    use = {
        "effective_date": date(2026, 11, 20),
        "event_kind": "USE",
        "quantity_minutes": 300,
    }
    with pytest.raises(ApprovalEffectError):
        _require_conservation([credit, reserve, use], "ANNUAL_LEAVE")
    _require_conservation(
        [{**credit, "effective_date": date(2026, 10, 1)}, reserve, use], "ANNUAL_LEAVE"
    )


def test_legacy_credit_cannot_be_used_as_installed_entitlement():
    from nex_hr.approval_effects import ApprovalEffectService, approval_authority_hash
    from test_nex_hr_mybee_w80_ca00za5_approval_effects import _leave, _payload

    runtime = setup_product()
    approve(
        runtime,
        submit_document(
            runtime,
            "HR.LEAVE.REQUEST",
            {
                "leave_class": "ANNUAL_LEAVE",
                "leave_dates": {"start": "2026-11-12", "end": "2026-11-12"},
                "quantity_minutes": "300",
            },
        ),
    )
    engine, sessions = hr_database()
    try:
        wired = wire(runtime, sessions)
        legacy = _payload(
            "unproven-opening",
            "HR.LEAVE.REQUEST",
            _leave("CREDIT", 600, effective_date="2026-11-01"),
        )
        legacy.update(
            tenant_id=TENANT, company_id=COMPANY_ID, employee_ref="employee-1004"
        )
        legacy["approval_receipt"]["authority_hash"] = approval_authority_hash(
            {**legacy, **legacy["approval_receipt"]}
        )
        ApprovalEffectService(wired.store, WorkAuthorityService(wired.schedules)).apply(
            legacy
        )
        message = event(effect_rows(runtime)[0])
        with pytest.raises(EosOutboxPublicationError) as rejected:
            wired.transport.publish(message)
        assert rejected.value.error_code == "HR_LEAVE_ENTITLEMENT_UNPROVEN"
        assert (
            count(sessions, "hr_approval_effect_receipt")
            == count(sessions, "hr_leave_balance_event")
            == 1
        )
    finally:
        engine.dispose()
