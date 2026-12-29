"""Real owner DBs and loopback TLS/signed basis read, not installed Compose."""

import os
import socket
import ssl
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from uuid import uuid4

import httpx
import pytest
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from nex_eos.hr_approval_effects import EosHrEffectSource
from nex_eos.hr_leave_cancellation_basis import (
    EosHrCancellationBasisResolver,
    EosHrLeaveBasisError,
    HttpHrLeaveCancellationBasisClient,
)
from nex_eos.hr_workforce_authority import EosHrWorkforceAuthorityService
from nex_hr.approval_effects import ApprovalEffectError
from nex_hr.leave_cancellation_basis import HrLeaveCancellationBasisSource
from nex_runtime.hr_leave_basis_contracts import HrLeaveBasisQuery
from nex_runtime.hr_leave_cancellation_contracts import CANCELLATION_SCOPE
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import text
from test_nex_eos_mybee_document_signoff_finalization import COMPANY_ID, NOW, TENANT
from test_nex_eos_mybee_w80_ca00za9c_terminal_effect import effect_rows, submit_document
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import event
from test_nex_hr_mybee_w80_ca00za9cb_postgres import (
    ISSUER,
    opening,
    public,
)
from test_nex_hr_mybee_w80_ca00za9cb_postgres import (
    owner_component as _owner_component,
)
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
from test_nex_hr_mybee_w80_ca00za9i2a_basis_api import service_token, signed_app
from test_nex_runtime_service_token_admission import signing_runtime as _signing_runtime
from test_platform_mybee_w80_ca00za9c_postgres import persisted_wc_delivery

owner_component = _owner_component
signing_runtime = _signing_runtime

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9I2A_POSTGRES") != "1",
    reason="Explicit four-owner cancellation-basis PostgreSQL gate is disabled",
)


@contextmanager
def owner_https(app, directory):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost"), x509.IPAddress(ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert, private = directory / "owner.pem", directory / "owner.key"
    cert.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    private.chmod(0o600)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            ssl_certfile=str(cert),
            ssl_keyfile=str(private),
            lifespan="off",
            log_level="error",
            access_log=False,
        )
    )
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [listener]}, daemon=True
    )
    thread.start()
    try:
        until = time.monotonic() + 5
        while not server.started and thread.is_alive() and time.monotonic() < until:
            time.sleep(0.01)
        assert server.started
        yield f"https://127.0.0.1:{port}", ssl.create_default_context(cafile=str(cert))
    finally:
        server.should_exit = True
        thread.join(5)
        listener.close()
        private.unlink(missing_ok=True)
        cert.unlink(missing_ok=True)
        assert not thread.is_alive()


def authorize_reader(runtime):
    value = runtime.memberships.get_membership(
        tenant_id=TENANT, subject_id="employee-1004"
    )
    runtime.memberships.replace_authority(
        tenant_id=TENANT,
        subject_id="employee-1004",
        payload={
            "expected_revision": value["membership"]["revision"],
            "roles": ["EMPLOYEE"],
            "scopes": ["document:leave:submit", CANCELLATION_SCOPE],
        },
    )


def approve_original(runtime, *, days=1, candidates=None):
    submitted = submit_document(
        runtime.eos,
        "HR.LEAVE.REQUEST",
        {
            "leave_class": "ANNUAL_LEAVE",
            "leave_dates": {"start": "2026-11-12", "end": f"2026-11-{11 + days:02d}"},
            "quantity_minutes": "300",
        },
        candidates=candidates,
    )
    first = runtime.eos.finalizer.ingest_wc_delivery(
        persisted_wc_delivery(
            runtime.wc,
            runtime.claims,
            runtime.decisions,
            submitted["approval_receipt"]["wc_publication"]["work_item"],
            "approver-2001",
        )
    )
    terminal = runtime.eos.finalizer.ingest_wc_delivery(
        persisted_wc_delivery(
            runtime.wc,
            runtime.claims,
            runtime.decisions,
            first["next_stage_publication"]["work_item"],
            "hr-reviewer",
        )
    )
    assert terminal["case_state"] == "APPROVED"
    return [event(row) for row in effect_rows(runtime.eos)]


def request_for(runtime, messages):
    source = EosHrEffectSource(runtime.eos.sessions)
    original = source.get(
        tenant_id=TENANT, effect_id=messages[0].business_operation_id
    ).authority
    return source, {
        "original_document_id": str(original.document_id),
        "original_document_revision": original.document_revision,
        "original_document_content_hash": original.document_content_hash,
        "targets": [
            {
                "original_effect_id": message.business_operation_id,
                "quantity_minutes": 100,
            }
            for message in messages
        ],
        "reason": "Input for a separate request; this basis read must not issue cancellation",
    }


def facts_snapshot(runtime):
    result = {}
    for service, tables in {
        "nex-hr": [
            "hr_approval_effect_receipt",
            "hr_leave_balance_event",
            "hr_attendance_period_close",
            "hr_monthly_attendance_capacity_snapshot",
        ],
        "nex-eos": [
            "eos_business_operation",
            "eos_outbox",
            "eos_ea_document",
            "eos_ea_document_revision",
        ],
    }.items():
        with runtime.owners[service][1]() as session:
            for table in tables:
                rows = session.scalars(
                    text(
                        f"SELECT to_jsonb(t) FROM {table} t ORDER BY to_jsonb(t)::text"
                    )
                ).all()
                result[table] = semantic_sha256_hash_ref(rows)
    return result


def make_resolver(runtime, address, context, signing_runtime, state):
    client = HttpHrLeaveCancellationBasisClient(
        address,
        service_token(signing_runtime),
        transport=httpx.HTTPTransport(verify=context),
        clock=lambda: state.now,
    )
    source = EosHrEffectSource(runtime.eos.sessions)
    return EosHrCancellationBasisResolver(
        runtime.eos.sessions,
        runtime.eos.auth,
        source,
        client,
        clock=lambda: state.now,
    )


def test_actual_signed_https_pending_applied_multiday_restart_and_revocation(
    owner_component,
    signing_runtime,
    tmp_path,
    record_testsuite_property,
):
    runtime = owner_component
    assert public(runtime, opening()).status_code == 200
    messages = approve_original(runtime, days=2)
    authorize_reader(runtime)
    _, request = request_for(runtime, messages)
    from types import SimpleNamespace

    state = SimpleNamespace(now=NOW + timedelta(hours=2))
    source = HrLeaveCancellationBasisSource(
        runtime.owners["nex-hr"][1], clock=lambda: state.now
    )
    app = signed_app(SimpleNamespace(source=source), signing_runtime)
    with owner_https(app, tmp_path) as (address, context):
        resolver = make_resolver(runtime, address, context, signing_runtime, state)
        before = facts_snapshot(runtime)
        pending = resolver.resolve(
            tenant_id=TENANT, actor_subject_id="employee-1004", request=request
        )
        assert all(item.application_state == "PENDING" for item in pending.targets)
        assert pending.entitlement is None and not pending.months
        assert facts_snapshot(runtime) == before
        runtime.wired.transport.publish(messages[0])
        partial_before = facts_snapshot(runtime)
        partial = resolver.resolve(
            tenant_id=TENANT, actor_subject_id="employee-1004", request=request
        )
        assert {item.application_state for item in partial.targets} == {
            "APPLIED",
            "PENDING",
        }
        assert (
            partial.entitlement is not None
            and facts_snapshot(runtime) == partial_before
        )
        for message in messages[1:]:
            runtime.wired.transport.publish(message)
        before = facts_snapshot(runtime)
        applied = resolver.resolve(
            tenant_id=TENANT, actor_subject_id="employee-1004", request=request
        )
        assert len(applied.targets) == 2 and all(
            item.application_state == "APPLIED" for item in applied.targets
        )
        assert applied.entitlement.period_start.isoformat() == "2026-01-01"
        assert applied.entitlement.period_end.isoformat() == "2026-12-31"
        assert applied.months[0].state == "OPEN"
        assert facts_snapshot(runtime) == before
        runtime.owners["nex-hr"][0].dispose()
        restarted = make_resolver(runtime, address, context, signing_runtime, state)
        state.now += timedelta(seconds=30)
        replay = restarted.resolve(
            tenant_id=TENANT, actor_subject_id="employee-1004", request=request
        )
        assert (
            replay.source_hash == applied.source_hash
            and replay.checked_at > applied.checked_at
        )
        assert facts_snapshot(runtime) == before
        with pytest.raises(EosHrLeaveBasisError) as foreign:
            restarted.resolve(
                tenant_id="foreign-tenant",
                actor_subject_id="employee-1004",
                request=request,
            )
        assert foreign.value.status_code == 403 and facts_snapshot(runtime) == before
        current = runtime.memberships.get_membership(
            tenant_id=TENANT, subject_id="employee-1004"
        )
        runtime.memberships.replace_authority(
            tenant_id=TENANT,
            subject_id="employee-1004",
            payload={
                "expected_revision": current["membership"]["revision"],
                "roles": ["EMPLOYEE"],
                "scopes": ["workspace:use"],
            },
        )
        with pytest.raises(EosHrLeaveBasisError) as denied:
            restarted.resolve(
                tenant_id=TENANT, actor_subject_id="employee-1004", request=request
            )
        assert denied.value.status_code == 403 and facts_snapshot(runtime) == before
    record_testsuite_property(
        "basis_transport", "ACTUAL_LOOPBACK_TLS_SIGNED_COMPONENT_NOT_COMPOSE"
    )
    record_testsuite_property("basis_read_zero_mutation", "PASS")


def test_actual_current_month_close_reopen_and_original_expired_period(
    owner_component,
    signing_runtime,
    tmp_path,
    record_testsuite_property,
):
    from types import SimpleNamespace

    runtime = owner_component
    assert public(runtime, opening()).status_code == 200
    messages = approve_original(runtime)
    for message in messages:
        runtime.wired.transport.publish(message)
    authorize_reader(runtime)
    _, request = request_for(runtime, messages)
    set_scopes(runtime, ACTIONS)
    runtime.wired.eos.state.eos_hr_workforce_authority = EosHrWorkforceAuthorityService(
        runtime.eos.sessions,
        runtime.eos.auth,
        clock=lambda: MONTH_NOW,
    )
    events, source_id = author_inputs(runtime, missing_out=True)
    events.ingest(
        {
            "tenant_id": TENANT,
            "source_id": source_id,
            "source_event_id": "employee-partial-day-out",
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
    assert preview["ready_to_close"], preview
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
    state = SimpleNamespace(now=MONTH_NOW)
    source = HrLeaveCancellationBasisSource(
        runtime.owners["nex-hr"][1], clock=lambda: state.now
    )
    app = signed_app(SimpleNamespace(source=source), signing_runtime)
    with owner_https(app, tmp_path) as (address, context):
        resolver = make_resolver(runtime, address, context, signing_runtime, state)
        before = facts_snapshot(runtime)
        result = resolver.resolve(
            tenant_id=TENANT, actor_subject_id="employee-1004", request=request
        )
        assert (
            result.months[0].state == "CLOSED"
            and result.months[0].close_id == closed["close_id"]
        )
        assert facts_snapshot(runtime) == before
        reopened = month(
            commands,
            "reopen",
            {
                "company_id": COMPANY_ID,
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "operation_id": str(uuid4()),
                "expected_close_id": closed["close_id"],
                "reason": "HR approved correction review",
            },
        )
        before = facts_snapshot(runtime)
        after = resolver.resolve(
            tenant_id=TENANT, actor_subject_id="employee-1004", request=request
        )
        assert (
            after.months[0].state == "REOPENED"
            and after.months[0].revision == reopened["revision"]
        )
        assert (
            after.source_hash != result.source_hash
            and facts_snapshot(runtime) == before
        )
        state.now = datetime(2027, 1, 2, tzinfo=UTC)
        expired = resolver.resolve(
            tenant_id=TENANT, actor_subject_id="employee-1004", request=request
        )
        assert (
            expired.entitlement.period_end.year == 2026
            and facts_snapshot(runtime) == before
        )
    record_testsuite_property("basis_closed_reopened_original_period", "PASS")


def test_actual_postgres_readonly_and_cross_scope_denial(
    owner_component, record_testsuite_property
):
    runtime = owner_component
    assert public(runtime, opening()).status_code == 200
    messages = approve_original(runtime)
    for message in messages:
        runtime.wired.transport.publish(message)
    source, _request = request_for(runtime, messages)
    original = source.get(
        tenant_id=TENANT, effect_id=messages[0].business_operation_id
    ).authority
    query = HrLeaveBasisQuery(
        tenant_id=TENANT,
        company_id=COMPANY_ID,
        employee_ref=original.employee_ref,
        original_document_id=original.document_id,
        original_document_revision=original.document_revision,
        original_document_content_hash=original.document_content_hash,
        leave_class=original.effect.leave_class,
        business_timezone="Asia/Seoul",
        targets=[
            {
                "effect_id": original.effect_id,
                "effect_semantic_hash": original.effect_semantic_hash,
            }
        ],
    )

    class Observed(HrLeaveCancellationBasisSource):
        def _read(self, session, query, checked_at):
            assert session.scalar(text("SHOW transaction_read_only")) == "on"
            assert (
                session.scalar(text("SHOW transaction_isolation")) == "repeatable read"
            )
            return super()._read(session, query, checked_at)

    reader = Observed(
        runtime.owners["nex-hr"][1], clock=lambda: NOW + timedelta(hours=2)
    )
    before = facts_snapshot(runtime)
    assert reader.resolve(query).targets[0].application_state == "APPLIED"
    for changes in (
        {"company_id": str(uuid4())},
        {"employee_ref": "foreign"},
        {"original_document_content_hash": "sha256:" + "b" * 64},
    ):
        with pytest.raises(ApprovalEffectError) as denied:
            reader.resolve(
                HrLeaveBasisQuery.model_validate(
                    {**query.model_dump(mode="json"), **changes}
                )
            )
        assert denied.value.status_code == 409

    class AttemptedWrite(Observed):
        def _read(self, session, query, checked_at):
            result = super()._read(session, query, checked_at)
            session.execute(
                text(
                    "INSERT INTO schema_migrations(version,description) VALUES ('basis_forbidden_write','negative control')"
                )
            )
            return result

    with pytest.raises(ApprovalEffectError) as denied:
        AttemptedWrite(
            runtime.owners["nex-hr"][1], clock=lambda: NOW + timedelta(hours=2)
        ).resolve(query)
    assert denied.value.status_code == 503
    assert facts_snapshot(runtime) == before
    record_testsuite_property("postgres_readonly_repeatable_snapshot", "PASS")
