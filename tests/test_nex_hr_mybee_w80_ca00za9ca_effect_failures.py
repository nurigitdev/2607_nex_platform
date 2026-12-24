"""Owner-source/rollback component tests; no caller-authored entitlement is admitted."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from nex_eos.hr_approval_effects import EosHrEffectSource
from nex_hr.approval_effects import ApprovalEffectError, SqlAlchemyApprovalEffectStore
from nex_hr.owner_authority_client import (
    HrOwnerAuthorityError,
    HttpEosHrAuthorityClient,
)
from nex_hr.verified_approval_effects import VerifiedHrApprovalEffectService
from nex_hr.work_authority import HrWorkAuthorityError, SqlAlchemyWorkAuthorityStore
from nex_runtime.hr_effect_contracts import HrEffectSource
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from test_nex_eos_mybee_document_signoff_finalization import NOW, TENANT
from test_nex_eos_mybee_w80_ca00za9c_terminal_effect import (
    approve,
    effect_rows,
    setup_product,
    submit_document,
)
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import count, hr_database


@pytest.fixture(scope="module")
def approved_source():
    runtime = setup_product()
    approve(runtime, submit_document(runtime))
    try:
        yield EosHrEffectSource(runtime.sessions).get(
            tenant_id=TENANT, effect_id=effect_rows(runtime)[0]["business_operation_id"]
        )
    finally:
        runtime.sessions.kw["bind"].dispose()


@pytest.mark.parametrize(
    "response,status,code",
    [
        (403, 403, "HR_EFFECT_OWNER_DENIED"),
        (404, 404, "HR_EFFECT_OWNER_DENIED"),
        (409, 409, "HR_EFFECT_OWNER_DENIED"),
        (503, 503, "HR_EFFECT_OWNER_DENIED"),
        (500, 502, "HR_EFFECT_OWNER_DENIED"),
        ("bad-json", 502, "HR_EFFECT_SOURCE_INVALID"),
        ("timeout", 503, "HR_EFFECT_OWNER_UNAVAILABLE"),
        ("mismatch", 409, "HR_EFFECT_SOURCE_MISMATCH"),
        ("missing-token", 503, "HR_OWNER_TRUST_UNAVAILABLE"),
    ],
)
def test_owner_effect_transport_does_not_confuse_denial_with_availability(
    approved_source, response, status, code
):
    def reply(request):
        if response == "timeout":
            raise httpx.ReadTimeout("component timeout", request=request)
        if response == "bad-json":
            return httpx.Response(200, content=b"not-json")
        if response == "mismatch":
            return httpx.Response(200, json=approved_source.model_dump(mode="json"))
        return httpx.Response(response, json={})

    client = HttpEosHrAuthorityClient(
        "http://owner.component",
        "" if response == "missing-token" else "component",
        transport=httpx.MockTransport(reply),
    )
    delivery = approved_source.delivery
    if response == "mismatch":
        delivery = delivery.model_copy(update={"event_id": uuid4()})
    with pytest.raises(HrOwnerAuthorityError) as denied:
        client.resolve_effect(delivery)
    assert denied.value.code == code and denied.value.status_code == status


@pytest.mark.parametrize(
    "failure,code,status",
    [
        (
            HrOwnerAuthorityError("OWNER_UNAVAILABLE", "unavailable", 503),
            "OWNER_UNAVAILABLE",
            503,
        ),
        (
            HrWorkAuthorityError("SCHEDULE_REJECTED", "denied", 409),
            "SCHEDULE_REJECTED",
            409,
        ),
        (ValueError("invalid source"), "HR_EFFECT_DELIVERY_INVALID", 422),
    ],
)
def test_verified_service_maps_owner_and_schedule_failure_without_mutation(
    approved_source, failure, code, status
):
    def fail(*args):
        raise failure

    if isinstance(failure, HrOwnerAuthorityError):
        source = SimpleNamespace(resolve_effect=fail)
        store = None
    else:
        source = SimpleNamespace(resolve_effect=lambda _: approved_source)
        store = SimpleNamespace(apply_verified=fail)
    service = VerifiedHrApprovalEffectService(source, store, None)
    with pytest.raises(ApprovalEffectError) as denied:
        service.apply(approved_source.delivery.model_dump(mode="json"))
    assert (denied.value.code, denied.value.status_code) == (code, status)


def test_verified_service_rejects_query_unbound_source_before_store(approved_source):
    delivery = approved_source.delivery.model_copy(update={"event_id": uuid4()})
    service = VerifiedHrApprovalEffectService(
        SimpleNamespace(resolve_effect=lambda _: approved_source), None, None
    )
    with pytest.raises(ApprovalEffectError) as denied:
        service.apply(delivery.model_dump(mode="json"))
    assert denied.value.code == "HR_EFFECT_SOURCE_MISMATCH"


@pytest.mark.parametrize(
    "error,code,status",
    [
        (
            IntegrityError("component insert", {}, Exception("conflict")),
            "HR_EFFECT_PERSISTENCE_CONFLICT",
            409,
        ),
        (
            SQLAlchemyError("component unavailable"),
            "HR_EFFECT_PERSISTENCE_UNAVAILABLE",
            503,
        ),
    ],
)
def test_effect_receipt_insert_failure_rolls_back_exception(
    approved_source, error, code, status, monkeypatch
):
    engine, sessions = hr_database()
    store = SqlAlchemyApprovalEffectStore(sessions)

    def fail(*args):
        raise error

    monkeypatch.setattr(store, "_insert_receipt", fail)
    service = VerifiedHrApprovalEffectService(
        SimpleNamespace(resolve_effect=lambda _: approved_source),
        store,
        SqlAlchemyWorkAuthorityStore(sessions),
        clock=lambda: NOW,
    )
    try:
        with pytest.raises(ApprovalEffectError) as denied:
            service.apply(approved_source.delivery.model_dump(mode="json"))
        assert (denied.value.code, denied.value.status_code) == (code, status)
        assert (
            count(sessions, "hr_approval_effect_receipt")
            == count(sessions, "hr_attendance_exception")
            == 0
        )
    finally:
        engine.dispose()


def test_same_effect_with_changed_event_identity_conflicts_after_durable_commit(
    approved_source,
):
    engine, sessions = hr_database()
    store = SqlAlchemyApprovalEffectStore(sessions)
    service = VerifiedHrApprovalEffectService(
        SimpleNamespace(resolve_effect=lambda _: approved_source),
        store,
        SqlAlchemyWorkAuthorityStore(sessions),
        clock=lambda: NOW,
    )
    try:
        first = service.apply(approved_source.delivery.model_dump(mode="json"))
        changed = HrEffectSource(
            delivery=approved_source.delivery.model_copy(update={"event_id": uuid4()}),
            authority=approved_source.authority,
        )
        service.authority_source = SimpleNamespace(resolve_effect=lambda _: changed)
        with pytest.raises(ApprovalEffectError) as conflict:
            service.apply(changed.delivery.model_dump(mode="json"))
        assert conflict.value.code == "HR_EFFECT_REPLAY_CONFLICT"
        service.authority_source = SimpleNamespace(
            resolve_effect=lambda _: approved_source
        )
        assert service.apply(approved_source.delivery.model_dump(mode="json")) == first
        assert (
            count(sessions, "hr_approval_effect_receipt")
            == count(sessions, "hr_attendance_exception")
            == 1
        )
    finally:
        engine.dispose()
