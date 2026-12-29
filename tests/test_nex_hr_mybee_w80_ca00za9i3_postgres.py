"""Real OA/WC/EOS/HR owner commands and signed TLS source; not Compose acceptance."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from nex_eos.hr_approval_effects import (
    EosHrApprovalEffectSource,
    EosHrCancellationSource,
)
from nex_eos.hr_workforce_api import register_hr_workforce_routes
from nex_eos.hr_workforce_authority import EosHrWorkforceAuthorityService
from nex_hr.approval_effects import ApprovalEffectError
from nex_hr.monthly_attendance import MonthlyAttendanceError
from nex_hr.owner_authority_client import HttpEosHrAuthorityClient
from nex_hr.verified_approval_effects import VerifiedHrApprovalEffectService
from nex_runtime.hr_effect_contracts import HR_EFFECT_READ_SCOPE
from nex_runtime.hr_leave_cancellation_contracts import hr_leave_cancellation_identity
from nex_runtime.service_token_admission import ServiceTokenAdmissionRuntime
from sqlalchemy import text
from test_nex_eos_mybee_document_signoff_finalization import COMPANY_ID, TENANT
from test_nex_eos_mybee_w80_ca00za9i2_postgres import (
    _token,
    _verifier,
    approve,
    draft,
    owner_https,
    product,
    submit,
)
from test_nex_eos_mybee_w80_ca00za9i2_postgres import (
    owner_component as _owner_component,
)
from test_nex_eos_mybee_w80_ca00za9i2_postgres import (
    signing_runtime as _signing_runtime,
)
from test_nex_hr_mybee_w80_ca00za9cb_postgres import ISSUER
from test_nex_hr_mybee_w80_ca00za9d7_postgres import (
    ACTIONS,
    author_inputs,
    compose,
    month,
    reconcile,
    set_scopes,
)
from test_nex_hr_mybee_w80_ca00za9d7_postgres import (
    NOW as MONTH_NOW,
)

owner_component = _owner_component
signing_runtime = _signing_runtime
pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9I3_POSTGRES") != "1",
    reason="Explicit isolated four-owner compensation gate is disabled",
)


def approved_source(runtime, p, quantity=100):
    document = draft(
        p,
        targets=[
            {**item, "quantity_minutes": quantity} for item in p.request["targets"]
        ],
    )
    submitted = submit(p, document)
    terminal = approve(runtime, submitted)
    assert (
        runtime.eos.finalizer.ingest_wc_delivery(terminal)["case_state"] == "APPROVED"
    )
    return EosHrCancellationSource(runtime.eos.sessions).get(
        tenant_id=TENANT,
        effect_id=hr_leave_cancellation_identity(TENANT, document["document_id"], 1),
    )


@contextmanager
def consumer(runtime, signing, directory, now):
    directory.mkdir()
    app = FastAPI()
    app.state.service_token_admission = ServiceTokenAdmissionRuntime(
        expected_audience="nex-eos",
        rollout_profile="SIGNED_ONLY",
        signed_verifier=_verifier(signing),
        clock=lambda: 600,
    )
    app.state.eos_hr_approval_effect_source = EosHrApprovalEffectSource(
        runtime.eos.sessions
    )
    register_hr_workforce_routes(app)
    token = _token(
        signing,
        aud="nex-eos",
        sub="service:nex-hr",
        service_id="nex-hr",
        scope="service:call " + HR_EFFECT_READ_SCOPE,
    )
    with owner_https(app, directory) as (address, tls):

        class SignedSource:
            def resolve_effect(self, delivery):
                # Each request owns its TLS pool; one httpx.Client must not close another's.
                return HttpEosHrAuthorityClient(
                    address, token, transport=httpx.HTTPTransport(verify=tls)
                ).resolve_effect(delivery)

        yield VerifiedHrApprovalEffectService(
            SignedSource(),
            runtime.wired.store,
            runtime.wired.schedules,
            clock=lambda: now,
        )


def snapshot(runtime):
    with runtime.owners["nex-hr"][1]() as session:
        return {
            table: [
                dict(row)
                for row in session.execute(
                    text("SELECT * FROM " + table + " ORDER BY 1")
                ).mappings()
            ]
            for table in (
                "hr_leave_balance_event",
                "hr_approval_effect_receipt",
                "hr_attendance_period_close",
                "hr_monthly_attendance_capacity_snapshot",
            )
        }


@pytest.mark.parametrize(
    "days,quantity,expired",
    [(1, 100, False), (1, 300, False), (2, 100, False), (1, 100, True)],
)
def test_actual_signed_compensation_and_concurrent_exact_ack(
    owner_component, signing_runtime, tmp_path, days, quantity, expired
):
    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path, days=days) as p:
        source = approved_source(runtime, p, quantity)
        before = snapshot(runtime)
        at = p.state.now.replace(year=2027) if expired else p.state.now
        with consumer(runtime, signing_runtime, tmp_path / "source", at) as service:
            payload = source.delivery.model_dump(mode="json")
            with ThreadPoolExecutor(max_workers=2) as pool:
                receipts = list(pool.map(lambda _: service.apply(payload), range(2)))
            assert receipts[0] == receipts[1]
            restarted = VerifiedHrApprovalEffectService(
                service.authority_source,
                runtime.wired.store,
                runtime.wired.schedules,
                clock=lambda: p.state.now.replace(year=2027),
            )
            assert restarted.apply(payload) == receipts[0]
        after = snapshot(runtime)
        assert (
            len(after["hr_leave_balance_event"])
            == len(before["hr_leave_balance_event"]) + 2 * days
        )
        assert all(
            row in after["hr_leave_balance_event"]
            for row in before["hr_leave_balance_event"]
        )
        assert (
            len(after["hr_approval_effect_receipt"])
            == len(before["hr_approval_effect_receipt"]) + 1
        )
        assert [
            row["quantity_minutes"]
            for row in after["hr_leave_balance_event"]
            if row["event_kind"] == "USE_REVERSAL"
        ] == [quantity] * days
        if expired:
            from nex_hr.leave_ledger import ledger_rows, proven_balance

            with runtime.owners["nex-hr"][1]() as session:
                events = ledger_rows(
                    session,
                    {
                        "tenant_id": TENANT,
                        "company_id": COMPANY_ID,
                        "employee_ref": "employee-1004",
                    },
                    source.authority.leave_class,
                )
            assert (
                proven_balance(events, lambda: at, source.authority.leave_class)[
                    "usable_minutes"
                ]
                == 0
            )
            assert all(
                row["entitlement_period_end"].year == 2026
                for row in after["hr_approval_effect_receipt"]
            )


def test_actual_multiday_second_insert_failure_rolls_back_all(
    owner_component, signing_runtime, tmp_path, monkeypatch
):
    import nex_hr.leave_ledger as ledger
    from sqlalchemy.exc import SQLAlchemyError

    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path, days=2) as p:
        source = approved_source(runtime, p)
        before = snapshot(runtime)
        insert = ledger.insert_leave_event
        count = 0

        def interrupted(session, event):
            nonlocal count
            count += 1
            if count == 3:
                raise SQLAlchemyError("Injected transport-independent storage failure")
            insert(session, event)

        with consumer(
            runtime, signing_runtime, tmp_path / "source", p.state.now
        ) as service:
            with monkeypatch.context() as patch:
                patch.setattr(ledger, "insert_leave_event", interrupted)
                with pytest.raises(ApprovalEffectError) as error:
                    service.apply(source.delivery.model_dump(mode="json"))
                assert error.value.code == "HR_EFFECT_PERSISTENCE_UNAVAILABLE"
            assert snapshot(runtime) == before
            service.apply(source.delivery.model_dump(mode="json"))


def test_actual_closed_reopen_net_day_staleness_and_immutable_old_close(
    owner_component, signing_runtime, tmp_path
):
    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path) as p:
        source = approved_source(runtime, p, quantity=300)
        set_scopes(runtime, ACTIONS)
        runtime.wired.eos.state.eos_hr_workforce_authority = (
            EosHrWorkforceAuthorityService(
                runtime.eos.sessions, runtime.eos.auth, clock=lambda: MONTH_NOW
            )
        )
        events, source_id = author_inputs(runtime, missing_out=True)
        events.ingest(
            {
                "tenant_id": TENANT,
                "source_id": source_id,
                "source_event_id": "partial-day-out",
                "external_subject_ref": "employee-1004",
                "event_type": "ACCESS_OUT",
                "occurred_at": "2026-11-12T13:00:00+09:00",
                "source_digest": "sha256:" + "2" * 64,
            },
            caller_service_id="nex-hr-attendance-collector",
        )
        commands = compose(runtime)
        old_day = reconcile(commands)
        reconcile(commands, ISSUER)
        preview = month(commands, "preview")
        assert preview["ready_to_close"]
        closed = month(
            commands,
            "close",
            {
                "company_id": COMPANY_ID,
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "operation_id": str(uuid4()),
                "expected_preview_hash": preview["preview_hash"],
            },
        )
        before = snapshot(runtime)
        with consumer(
            runtime, signing_runtime, tmp_path / "source", MONTH_NOW
        ) as service:
            payload = source.delivery.model_dump(mode="json")
            with pytest.raises(ApprovalEffectError) as error:
                service.apply(payload)
            assert error.value.code == "HR_LEAVE_PERIOD_CLOSED"
            assert snapshot(runtime) == before
            month(
                commands,
                "reopen",
                {
                    "company_id": COMPANY_ID,
                    "period_start": "2026-11-01",
                    "period_end": "2026-11-30",
                    "operation_id": str(uuid4()),
                    "expected_close_id": closed["close_id"],
                    "reason": "Approved cancellation correction",
                },
            )
            ack = service.apply(payload)
            assert service.apply(payload) == ack
            with pytest.raises(MonthlyAttendanceError) as error:
                month(commands, "preview")
            assert error.value.code == "PERIOD_LEAVE_EVIDENCE_STALE"
            new_day = reconcile(commands)
            assert new_day["paid_leave_minutes"] == 0
            assert new_day["revision"] == old_day["revision"] + 1
            preview = month(commands, "preview")
            assert not preview["ready_to_close"]
        after = snapshot(runtime)
        assert all(
            row in after["hr_attendance_period_close"]
            for row in before["hr_attendance_period_close"]
        )
        assert (
            after["hr_monthly_attendance_capacity_snapshot"]
            == before["hr_monthly_attendance_capacity_snapshot"]
        )
