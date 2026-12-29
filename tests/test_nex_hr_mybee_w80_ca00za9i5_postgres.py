"""Actual four-owner races and process loss; component, not installed acceptance."""

import multiprocessing
import os
import ssl
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Event
from time import monotonic
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from nex_eos.hr_approval_effects import EosHrApprovalEffectSource
from nex_eos.hr_workforce_api import register_hr_workforce_routes
from nex_eos.hr_workforce_authority import EosHrWorkforceAuthorityService
from nex_hr.approval_effects import ApprovalEffectError, SqlAlchemyApprovalEffectStore
from nex_hr.monthly_attendance import MonthlyAttendanceError
from nex_hr.owner_authority_client import HttpEosHrAuthorityClient
from nex_hr.verified_approval_effects import VerifiedHrApprovalEffectService
from nex_runtime.hr_effect_contracts import HR_EFFECT_READ_SCOPE, HrEffectDelivery
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from nex_runtime.service_token_admission import ServiceTokenAdmissionRuntime
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from test_nex_eos_mybee_document_signoff_finalization import COMPANY_ID, TENANT
from test_nex_eos_mybee_w80_ca00za9i2_postgres import (
    _token,
    _verifier,
    owner_https,
    product,
)
from test_nex_eos_mybee_w80_ca00za9i2_postgres import (
    owner_component as _owner_component,
)
from test_nex_eos_mybee_w80_ca00za9i2_postgres import (
    signing_runtime as _signing_runtime,
)
from test_nex_hr_mybee_w80_ca00za9cb_postgres import ISSUER, opening, public
from test_nex_hr_mybee_w80_ca00za9d7_postgres import (
    ACTIONS,
    MONTH,
    author_inputs,
    compose,
    month,
    reconcile,
    set_scopes,
)
from test_nex_hr_mybee_w80_ca00za9d7_postgres import NOW as MONTH_NOW
from test_nex_hr_mybee_w80_ca00za9i3_postgres import (
    approved_source,
    consumer,
    snapshot,
)

owner_component = _owner_component
signing_runtime = _signing_runtime
pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9I5_POSTGRES") != "1",
    reason="Explicit isolated four-owner concurrency gate is disabled",
)


def outcome(command):
    try:
        return "OK", command()
    except (ApprovalEffectError, MonthlyAttendanceError) as exc:
        return exc.code, None


def lock_key(kind):
    if kind == "month":
        return semantic_sha256_hash_ref(
            ["hr-attendance-month", TENANT, COMPANY_ID, "2026-11-01"]
        )
    return semantic_sha256_hash_ref(
        ["hr-effect", TENANT, COMPANY_ID, "employee-1004", "ANNUAL_LEAVE"]
    )


def locked_race(engine, key, first, second, record):
    """Pause after a real lock, then prove the contender blocks in PostgreSQL."""
    held, attempted, release = Event(), Event(), Event()
    role, pids = ContextVar("i5_lock_role", default=None), {}

    def before(connection, cursor, statement, parameters, context, many):
        if (
            "pg_advisory_xact_lock" in statement
            and parameters.get("key") == key
            and role.get() == "second"
        ):
            pids["second"] = connection.connection.driver_connection.info.backend_pid
            attempted.set()

    def after(connection, cursor, statement, parameters, context, many):
        if (
            "pg_advisory_xact_lock" in statement
            and parameters.get("key") == key
            and role.get() == "first"
            and not held.is_set()
        ):
            pids["first"] = connection.connection.driver_connection.info.backend_pid
            held.set()
            assert release.wait(20), "Contender failed to reach the real lock"

    def run(role, command):
        token = current_role.set(role)
        try:
            return outcome(command)
        finally:
            current_role.reset(token)

    current_role = role
    event.listen(engine, "before_cursor_execute", before)
    event.listen(engine, "after_cursor_execute", after)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(run, "first", first)
            try:
                assert held.wait(10), "First owner command did not acquire its lock"
                b = pool.submit(run, "second", second)
                assert attempted.wait(10), "Second command did not attempt the lock"
                deadline = monotonic() + 5
                blocked = False
                while monotonic() < deadline:
                    with engine.connect() as connection:
                        blocked = connection.scalar(
                            text("SELECT :first = ANY(pg_blocking_pids(:second))"),
                            pids,
                        )
                    if blocked:
                        break
                    release.wait(0.01)
                assert blocked and not b.done(), "No actual PostgreSQL contention"
                record("actual_postgres_blocking_observed", True)
            finally:
                release.set()
            return a.result(timeout=30), b.result(timeout=30)
    finally:
        event.remove(engine, "before_cursor_execute", before)
        event.remove(engine, "after_cursor_execute", after)


def prepare_month(runtime):
    set_scopes(runtime, ACTIONS)
    runtime.wired.eos.state.eos_hr_workforce_authority = EosHrWorkforceAuthorityService(
        runtime.eos.sessions, runtime.eos.auth, clock=lambda: MONTH_NOW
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
    reconcile(commands)
    reconcile(commands, ISSUER)
    preview = month(commands, "preview")
    assert preview["ready_to_close"]
    return commands, {
        **MONTH,
        "operation_id": uuid4().hex,
        "expected_preview_hash": preview["preview_hash"],
    }


@pytest.mark.parametrize("cancel_first", [True, False])
def test_actual_cancel_versus_month_close_is_serialized(
    owner_component, signing_runtime, tmp_path, record_testsuite_property, cancel_first
):
    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path) as p:
        source = approved_source(runtime, p)
        commands, close_request = prepare_month(runtime)
        before = snapshot(runtime)
        with consumer(
            runtime, signing_runtime, tmp_path / "source", MONTH_NOW
        ) as apply:
            cancel = lambda: apply.apply(source.delivery.model_dump(mode="json"))
            close = lambda: month(commands, "close", close_request)
            first, second = locked_race(
                runtime.owners["nex-hr"][0],
                lock_key("month"),
                cancel if cancel_first else close,
                close if cancel_first else cancel,
                record_testsuite_property,
            )
            assert first[0] == "OK"
            assert second[0] == (
                "PERIOD_LEAVE_EVIDENCE_STALE"
                if cancel_first
                else "HR_LEAVE_PERIOD_CLOSED"
            )
            after = snapshot(runtime)
            if cancel_first:
                assert (
                    len(after["hr_leave_balance_event"])
                    == len(before["hr_leave_balance_event"]) + 2
                )
                assert (
                    after["hr_attendance_period_close"]
                    == before["hr_attendance_period_close"]
                )
                assert (
                    after["hr_monthly_attendance_capacity_snapshot"]
                    == before["hr_monthly_attendance_capacity_snapshot"]
                )
                assert apply.apply(source.delivery.model_dump(mode="json")) == first[1]
            else:
                assert (
                    after["hr_leave_balance_event"] == before["hr_leave_balance_event"]
                )
                assert (
                    after["hr_approval_effect_receipt"]
                    == before["hr_approval_effect_receipt"]
                )
                assert len(after["hr_attendance_period_close"]) == 1
                assert (
                    month(compose(runtime), "close", close_request)["close_id"]
                    == first[1]["close_id"]
                )


@pytest.mark.parametrize("cancel_first", [True, False])
def test_actual_cancel_versus_entitlement_debit_conserves_balance(
    owner_component, signing_runtime, tmp_path, record_testsuite_property, cancel_first
):
    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path) as p:
        source = approved_source(runtime, p)
        before = snapshot(runtime)
        credit = next(
            row
            for row in before["hr_leave_balance_event"]
            if row["event_kind"] == "CREDIT"
        )
        correction = opening(
            source_kind="CORRECTION",
            prior_event_id=credit["leave_event_id"],
            source_reference="competing-entitlement-correction",
            quantity_minutes=-400,
        )
        with consumer(
            runtime, signing_runtime, tmp_path / "source", p.state.now
        ) as apply:
            cancel = lambda: apply.apply(source.delivery.model_dump(mode="json"))

            def adjust():
                reply = public(runtime, correction, "adjust")
                assert reply.status_code == (200 if cancel_first else 409), reply.text
                return reply.json()

            results = locked_race(
                runtime.owners["nex-hr"][0],
                lock_key("ledger"),
                cancel if cancel_first else adjust,
                adjust if cancel_first else cancel,
                record_testsuite_property,
            )
            assert [result[0] for result in results] == ["OK", "OK"]
            if not cancel_first:
                assert results[0][1]["error_code"] == "LEAVE_BALANCE_INSUFFICIENT"
            else:
                replay = public(runtime, correction, "adjust")
                assert replay.status_code == 200 and replay.json()["replayed"]
            after = snapshot(runtime)
            assert all(
                row in after["hr_leave_balance_event"]
                for row in before["hr_leave_balance_event"]
            )
            assert sum(
                row["event_kind"] == "ADJUST" for row in after["hr_leave_balance_event"]
            ) == int(cancel_first)
            assert (
                sum(
                    row["quantity_minutes"]
                    for row in after["hr_leave_balance_event"]
                    if row["event_kind"] == "USE_REVERSAL"
                )
                == 100
            )
            assert apply.apply(source.delivery.model_dump(mode="json"))[
                "effect_id"
            ] == str(source.authority.effect_id)


@pytest.mark.parametrize("original_first", [True, False])
def test_actual_original_redelivery_and_distinct_cancellations_do_not_duplicate(
    owner_component,
    signing_runtime,
    tmp_path,
    record_testsuite_property,
    original_first,
):
    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path) as p:
        first_source = approved_source(runtime, p, 100)
        second_source = approved_source(runtime, p, 200)
        before = snapshot(runtime)
        with consumer(
            runtime, signing_runtime, tmp_path / "source", p.state.now
        ) as apply:
            original_delivery = HrEffectDelivery.model_validate(
                {
                    key: getattr(p.messages[0], key)
                    for key in HrEffectDelivery.model_fields
                }
            ).model_dump(mode="json")
            original = lambda: apply.apply(original_delivery)
            cancel = lambda: apply.apply(first_source.delivery.model_dump(mode="json"))
            results = locked_race(
                runtime.owners["nex-hr"][0],
                lock_key("month"),
                original if original_first else cancel,
                cancel if original_first else original,
                record_testsuite_property,
            )
            assert [row[0] for row in results] == ["OK", "OK"]
            with ThreadPoolExecutor(max_workers=3) as pool:
                receipts = list(
                    pool.map(
                        lambda _: apply.apply(
                            second_source.delivery.model_dump(mode="json")
                        ),
                        range(3),
                    )
                )
            assert receipts[0] == receipts[1] == receipts[2]
            after = snapshot(runtime)
            assert (
                len(after["hr_approval_effect_receipt"])
                == len(before["hr_approval_effect_receipt"]) + 2
            )
            assert (
                len(after["hr_leave_balance_event"])
                == len(before["hr_leave_balance_event"]) + 4
            )
            assert all(
                row in after["hr_leave_balance_event"]
                for row in before["hr_leave_balance_event"]
            )
            assert (
                sum(
                    row["quantity_minutes"]
                    for row in after["hr_leave_balance_event"]
                    if row["event_kind"] == "USE_REVERSAL"
                )
                == 300
            )


@contextmanager
def process_source(runtime, signing, directory):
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
    with owner_https(app, directory) as (address, _tls):
        yield address, token, str(directory / "owner.pem")


def process_apply(pipe, database_url, address, token, certificate, now, payload, crash):
    engine = create_engine(database_url)
    try:
        source = HttpEosHrAuthorityClient(
            address,
            token,
            transport=httpx.HTTPTransport(
                verify=ssl.create_default_context(cafile=certificate)
            ),
        )
        service = VerifiedHrApprovalEffectService(
            source,
            SqlAlchemyApprovalEffectStore(sessionmaker(engine)),
            None,
            clock=lambda: now,
        )
        receipt = service.apply(payload)
        if crash:
            os._exit(73)  # Deliberate loss after durable commit and before ACK.
        pipe.send(("OK", receipt))
    except ApprovalEffectError as exc:
        pipe.send((type(exc).__name__, getattr(exc, "code", "UNEXPECTED")))
    finally:
        engine.dispose()
        pipe.close()


def run_process(runtime, source, now, payload, *, crash):
    context = multiprocessing.get_context("spawn")
    parent, child = context.Pipe(duplex=False)
    process = context.Process(
        target=process_apply,
        args=(
            child,
            runtime.owners["nex-hr"][0].url.render_as_string(hide_password=False),
            *source,
            now,
            payload,
            crash,
        ),
    )
    process.start()
    child.close()
    try:
        process.join(30)
        assert not process.is_alive(), "Bounded replacement process did not exit"
        assert process.exitcode == (73 if crash else 0)
        if crash:
            with pytest.raises(EOFError):
                parent.recv()
            return None
        assert parent.poll(1), "Replacement process returned no ACK"
        result, receipt = parent.recv()
        assert result == "OK", (result, receipt)
        return receipt
    finally:
        if process.is_alive():
            process.terminate()
            process.join(5)
        parent.close()
        process.close()


def test_actual_process_loss_after_commit_and_fresh_process_exact_replay(
    owner_component, signing_runtime, tmp_path, record_testsuite_property
):
    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path, days=2) as p:
        approved = approved_source(runtime, p)
        before = snapshot(runtime)
        with process_source(
            runtime, signing_runtime, tmp_path / "process-source"
        ) as source:
            payload = approved.delivery.model_dump(mode="json")
            run_process(runtime, source, p.state.now, payload, crash=True)
            committed = snapshot(runtime)
            assert (
                len(committed["hr_leave_balance_event"])
                == len(before["hr_leave_balance_event"]) + 4
            )
            assert (
                len(committed["hr_approval_effect_receipt"])
                == len(before["hr_approval_effect_receipt"]) + 1
            )
            ack = run_process(runtime, source, p.state.now, payload, crash=False)
            assert (
                run_process(runtime, source, p.state.now, payload, crash=False) == ack
            )
            assert snapshot(runtime) == committed
            assert ack["effect_id"] == str(approved.authority.effect_id)
            record_testsuite_property("fresh_process_replays", 2)
            record_testsuite_property("post_commit_pre_ack_exit", 73)
