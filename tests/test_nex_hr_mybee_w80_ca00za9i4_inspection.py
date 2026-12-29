"""Read/admission fault vectors only; actual owner authority is tested separately."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_hr.approval_effects import ApprovalEffectError
from nex_hr.leave_cancellation_basis_api import (
    register_leave_cancellation_inspection_routes,
)
from nex_hr.leave_cancellation_inspection import HrCancellationInspectionSource
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_leave_cancellation_entry_contracts import (
    HR_CANCELLATION_INSPECT_PATH,
    HR_CANCELLATION_INSPECT_SCOPE,
)
from nex_runtime.service_token_admission import ServiceTokenAdmissionRuntime
from test_nex_hr_mybee_w80_ca00za9i2a_basis_source import storage as _storage
from test_nex_hr_mybee_w80_ca00za9i3_cancellation import (
    insert,
    original_effect,
    seed,
    service,
    source_for,
)
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import NOW
from test_nex_runtime_service_token_admission import _token, _verifier
from test_nex_runtime_service_token_admission import signing_runtime as _signing_runtime

storage = _storage
signing_runtime = _signing_runtime


def source(storage, value):
    return HrCancellationInspectionSource(
        storage.sessions,
        SimpleNamespace(resolve_effect=lambda _: value),
        clock=lambda: NOW,
    )


@pytest.mark.parametrize("applied", [False, True])
@pytest.mark.parametrize("closed", [False, True])
def test_frozen_month_and_exact_applied_receipt_not_worker_date(
    storage, applied, closed
):
    value = source_for()
    seed(storage.sessions, original_effect())
    if applied:
        service(storage, value).apply(value.delivery.model_dump(mode="json"))
    if closed:
        with storage.sessions.begin() as session:
            insert(
                session,
                "hr_attendance_period_close",
                {
                    "tenant_id": value.authority.tenant_id,
                    "company_id": str(value.authority.company_id),
                    "period_start": "2026-11-01",
                    "period_end": "2026-11-30",
                    "close_id": "unit-close",
                    "close_state": "CLOSED",
                    "revision": 1,
                    "semantic_hash": "sha256:" + "a" * 64,
                },
            )
    reader = source(storage, value)
    reader._clock = lambda: NOW.replace(year=2027)
    from sqlalchemy import text

    def inventory():
        with storage.sessions() as session:
            return tuple(
                session.scalar(text("SELECT count(*) FROM " + table))
                for table in (
                    "hr_leave_balance_event",
                    "hr_approval_effect_receipt",
                    "hr_attendance_period_close",
                )
            )

    before = inventory()
    result = reader.inspect(value.delivery)
    assert result.retry_ready == (applied or not closed)
    assert result.application_state == ("APPLIED" if applied else "PENDING")
    assert result.months[0].period_start.year == 2026
    assert result.months[0].state == ("CLOSED" if closed else "OPEN")
    assert reader.inspect(value.delivery) == result
    assert inventory() == before


def test_missing_original_is_pending_and_never_retry_ready(storage):
    value = source_for()
    result = source(storage, value).inspect(value.delivery)
    assert not result.retry_ready and result.original_application_state == "PENDING"


def signed_app(storage, signing):
    value = source_for()
    app = FastAPI()
    app.state.service_token_admission = ServiceTokenAdmissionRuntime(
        expected_audience="nex-hr",
        rollout_profile="SIGNED_ONLY",
        signed_verifier=_verifier(signing),
        clock=lambda: 600,
    )
    app.state.hr_leave_cancellation_inspection_source = source(storage, value)
    register_leave_cancellation_inspection_routes(app)
    return TestClient(app), value


@pytest.mark.parametrize(
    "case",
    [
        "pass",
        "missing",
        "mock",
        "wrong-service",
        "scope",
        "source-missing",
        "source-error",
    ],
)
def test_only_signed_eos_can_read_inspection(storage, signing_runtime, case):
    api, value = signed_app(storage, signing_runtime)
    claims = {
        "aud": "nex-hr",
        "sub": "service:nex-eos",
        "service_id": "nex-eos",
        "scope": "service:call " + HR_CANCELLATION_INSPECT_SCOPE,
    }
    if case == "scope":
        claims["scope"] = "service:call"
    if case == "wrong-service":
        claims.update(sub="service:nex-ae-api", service_id="nex-ae-api")
    token = _token(signing_runtime, **claims)
    if case == "mock":
        token = issue_mock_service_token(
            service_id="nex-eos",
            audience="nex-hr",
            scopes=("service:call", HR_CANCELLATION_INSPECT_SCOPE),
        ).access_token
    if case == "source-missing":
        api.app.state.hr_leave_cancellation_inspection_source = None
    if case == "source-error":

        def failed(_):
            raise ApprovalEffectError("UNIT_INSPECTION_FAILED", "denied", 409)

        api.app.state.hr_leave_cancellation_inspection_source.inspect = failed
    reply = api.post(
        HR_CANCELLATION_INSPECT_PATH,
        json=value.delivery.model_dump(mode="json"),
        headers={} if case == "missing" else {"Authorization": "Bearer " + token},
    )
    assert (
        reply.status_code
        == {
            "pass": 200,
            "missing": 401,
            "mock": 401,
            "wrong-service": 403,
            "scope": 403,
            "source-missing": 503,
            "source-error": 409,
        }[case]
    ), reply.text
    assert reply.headers["Cache-Control"] == "no-store"


def test_invalid_inspection_and_expired_read_fail_closed(storage):
    value = source_for()
    seed(storage.sessions, original_effect())
    reader = source(storage, value)
    clock = iter([NOW, NOW + timedelta(minutes=2)])
    reader._clock = lambda: next(clock)
    with pytest.raises(ApprovalEffectError):
        reader.inspect(value.delivery)


def test_inspection_never_accepts_a_different_delivery(storage):
    from uuid import uuid4

    value = source_for()
    with pytest.raises(ApprovalEffectError, match="source differs"):
        source(storage, value).inspect(
            value.delivery.model_copy(update={"event_id": uuid4()})
        )


def test_read_only_postgres_snapshot_and_timeout_fail_closed():
    from unittest.mock import MagicMock

    from sqlalchemy.exc import SQLAlchemyError

    value = source_for()
    session = MagicMock()
    session.get_bind.return_value.dialect.name = "postgresql"
    session.execute.side_effect = SQLAlchemyError("private DSN must not escape")
    sessions = MagicMock()
    sessions.return_value.__enter__.return_value = session
    reader = HrCancellationInspectionSource(
        sessions, SimpleNamespace(resolve_effect=lambda _: value), clock=lambda: NOW
    )
    with pytest.raises(ApprovalEffectError) as caught:
        reader.inspect(value.delivery)
    assert caught.value.status_code == 503 and "private" not in str(caught.value)
    session.connection.assert_called_once_with(
        execution_options={
            "isolation_level": "REPEATABLE READ",
            "postgresql_readonly": True,
        }
    )
    assert "3000ms" in str(session.execute.call_args.args[0])


def test_non_calendar_period_is_not_treated_as_open(storage):
    value = source_for()
    with storage.sessions.begin() as session:
        insert(
            session,
            "hr_attendance_period_close",
            {
                "tenant_id": value.authority.tenant_id,
                "company_id": str(value.authority.company_id),
                "period_start": "2026-11-02",
                "period_end": "2026-11-30",
                "close_id": "invalid-calendar-unit",
                "close_state": "CLOSED",
                "revision": 1,
                "semantic_hash": "sha256:" + "a" * 64,
            },
        )
    with pytest.raises(ApprovalEffectError) as caught:
        source(storage, value).inspect(value.delivery)
    assert caught.value.status_code == 409


def test_tampered_applied_ack_cannot_report_restored_success(storage):
    from uuid import uuid4

    from sqlalchemy import text

    value = source_for()
    seed(storage.sessions, original_effect())
    service(storage, value).apply(value.delivery.model_dump(mode="json"))
    # SQLite fault injection only; PostgreSQL immutable guards are tested separately.
    with storage.sessions.begin() as session:
        session.execute(
            text(
                "UPDATE hr_approval_effect_receipt SET event_id=:id WHERE effect_id=:effect"
            ),
            {"id": str(uuid4()), "effect": str(value.authority.effect_id)},
        )
    with pytest.raises(ApprovalEffectError):
        source(storage, value).inspect(value.delivery)


@pytest.mark.parametrize("failure", ["owner", "value"])
def test_inspection_route_sanitizes_owner_contract_failures(
    storage, signing_runtime, failure
):
    from nex_hr.owner_authority_client import HrOwnerAuthorityError

    api, value = signed_app(storage, signing_runtime)

    def failed(_):
        raise (
            HrOwnerAuthorityError("OWNER_DENIED", "private source", 403)
            if failure == "owner"
            else ValueError("private source")
        )

    api.app.state.hr_leave_cancellation_inspection_source.inspect = failed
    token = _token(
        signing_runtime,
        aud="nex-hr",
        sub="service:nex-eos",
        service_id="nex-eos",
        scope="service:call " + HR_CANCELLATION_INSPECT_SCOPE,
    )
    response = api.post(
        HR_CANCELLATION_INSPECT_PATH,
        headers={"Authorization": "Bearer " + token},
        json=value.delivery.model_dump(mode="json"),
    )
    assert response.status_code == (403 if failure == "owner" else 409)
    assert (
        "private" not in response.text
        and response.headers["Cache-Control"] == "no-store"
    )
